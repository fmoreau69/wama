"""Synchroniser deux sons (`common/utils/sound_sync`) : des écarts CONNUS, retrouvés à travers deux micros différents, et
des sons sans rapport pour lesquels la brique doit dire qu'elle ne sait pas."""
import os
import subprocess
import tempfile

import numpy as np
from django.test import SimpleTestCase

from wama.common.utils import sound_sync
from wama.common.utils.sound_sync import NO_COMMON, RATE, REPEATS, TOO_SHORT, match_sounds


def syllables(seconds, seed):
    """Des salves irrégulières, de hauteurs et de forces variées : ce que deux micros entendent d'une conversation."""
    rng = np.random.default_rng(seed)
    wave, at = np.zeros(int(seconds * RATE), np.float32), 0.2
    while at < seconds - 0.5:
        length = rng.uniform(0.06, 0.3)
        count = int(length * RATE)
        pitch, clock = rng.uniform(110, 260), np.arange(count) / RATE
        burst = sum(np.sin(2 * np.pi * pitch * h * clock + rng.uniform(0, 6)) / h for h in range(1, 12))
        burst = (burst + rng.normal(0, 0.4, count)) * np.hanning(count) * rng.uniform(0.2, 1)
        wave[int(at * RATE):int(at * RATE) + count] += burst.astype(np.float32)
        at += length + rng.uniform(0.02, 0.5)
    return wave


def other_mic(wave, seed, noise=0.2, gain=0.2):
    """Le même son par un autre micro : plus sourd, plus faible, avec un écho et du bruit."""
    rng = np.random.default_rng(seed)
    heard = np.convolve(wave, [0.25, 0.5, 0.25], 'same')
    late = int(0.031 * RATE)
    heard[late:] += 0.4 * heard[:-late]
    return ((heard + rng.normal(0, noise * heard.std(), len(heard))) * gain).astype(np.float32)


def drifting(wave, ppm):
    """Le même son enregistré par une horloge plus rapide de `ppm` millionièmes."""
    ratio = 1 + ppm * 1e-6
    return np.interp(np.arange(int(len(wave) * ratio)) / ratio, np.arange(len(wave)), wave).astype(np.float32)


class TwoSoundsOfTheSameMomentTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.scene = syllables(120, seed=3)

    def test_the_offset_is_found_whichever_device_started_first(self):
        camera = other_mic(self.scene[int(12.345 * RATE):], seed=4)
        found = match_sounds(camera, self.scene)
        self.assertAlmostEqual(12.345, found['offset'], delta=0.001)
        self.assertTrue(found['fine'])
        self.assertAlmostEqual(-12.345, match_sounds(self.scene, camera)['offset'], delta=0.001)

    def test_two_recordings_that_only_overlap_in_part(self):
        found = match_sounds(other_mic(self.scene[:80 * RATE], seed=5), self.scene[45 * RATE:])
        self.assertAlmostEqual(-45.0, found['offset'], delta=0.001)

    def test_a_clip_of_a_few_seconds_is_found_in_a_long_sound(self):
        found = match_sounds(other_mic(self.scene[70 * RATE:75 * RATE], seed=6), self.scene)
        self.assertAlmostEqual(70.0, found['offset'], delta=0.001)

    def test_two_clocks_that_drift_apart_are_measured_and_the_far_end_still_falls_right(self):
        ppm = 120.0
        found = match_sounds(other_mic(self.scene, seed=7), drifting(self.scene, ppm))
        self.assertAlmostEqual(ppm, found['drift_ppm'], delta=5)
        at = 110.0
        self.assertAlmostEqual(at * (1 + ppm * 1e-6), found['offset'] + at * (1 + found['drift_ppm'] * 1e-6),
                               delta=0.001)

    def test_no_drift_is_told_from_a_common_time_too_short_to_show_it(self):
        self.assertEqual(0.0, match_sounds(other_mic(self.scene[:12 * RATE], seed=8), self.scene)['drift_ppm'])

    def test_the_pairs_take_the_form_every_reader_of_a_time_match_expects(self):
        """La forme d'`align_pulses` : l'instant de la référence, celui de l'autre, leur écart, le rapport des durées."""
        pairs = match_sounds(self.scene, self.scene[5 * RATE:])['pairs']
        self.assertGreater(len(pairs), 3)
        self.assertIsNone(pairs[0]['ratio'])
        for one, following in zip(pairs, pairs[1:]):
            self.assertLess(one['time'], following['time'])
            self.assertAlmostEqual(1.0, following['ratio'], places=2)
        for one in pairs:
            self.assertAlmostEqual(-5.0, one['offset'], delta=0.001)
            self.assertAlmostEqual(one['other_time'], one['time'] + one['offset'], places=9)

    def test_neither_sound_is_modified(self):
        first, second = self.scene.copy(), self.scene[RATE:].copy()
        match_sounds(first, second)
        self.assertTrue(np.array_equal(first, self.scene) and np.array_equal(second, self.scene[RATE:]))


class ItSaysWhenItCannotTellTest(SimpleTestCase):

    def assertUnknown(self, found, reason):
        self.assertEqual((None, reason, []), (found['offset'], found['reason'], found['pairs']))

    def test_sounds_of_different_moments_give_no_offset(self):
        for seed in range(10, 16):
            with self.subTest(seed=seed):
                self.assertUnknown(match_sounds(syllables(40, seed), syllables(70, seed + 50)), NO_COMMON)

    def test_a_sound_that_repeats_gives_no_offset(self):
        loop = np.tile(syllables(2.0, seed=20), 30)
        self.assertUnknown(match_sounds(other_mic(loop[:20 * RATE], seed=21), loop), REPEATS)

    def test_a_silent_or_very_brief_sound_gives_no_offset(self):
        scene = syllables(30, seed=22)
        self.assertUnknown(match_sounds(np.zeros(20 * RATE, np.float32), scene), TOO_SHORT)
        self.assertUnknown(match_sounds(scene[:RATE // 2], scene), TOO_SHORT)


class FilesAreReadOnTheAxisOfTheirMediaTest(SimpleTestCase):
    """Un son de vidéo qui commence après son image garde ce retard : l'écart se dit sur l'axe du MÉDIA."""

    def test_a_video_whose_sound_starts_late(self):
        import soundfile
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        scene, late = syllables(24, seed=30), 1.5
        with tempfile.TemporaryDirectory() as folder:
            recorder, video = os.path.join(folder, 'recorder.wav'), os.path.join(folder, 'camera.mkv')
            soundfile.write(recorder, scene, RATE)
            subprocess.run([get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=64x64:r=10:d=20',
                            '-itsoffset', str(late), '-ss', '3', '-t', '18', '-i', recorder, '-map', '0:v', '-map', '1:a',
                            '-c:v', 'mpeg4', '-c:a', 'pcm_s16le', video], check=True)
            # À l'instant `late` de la vidéo on entend l'instant 3 de l'enregistreur. Par petites tranches : la
            # jointure entre deux lectures ne déplace rien.
            whole, sound_sync._READ_S = sound_sync._READ_S, 5.0
            try:
                found = match_sounds(video, recorder)
            finally:
                sound_sync._READ_S = whole
        self.assertAlmostEqual(3 - late, found['offset'], delta=0.002)
