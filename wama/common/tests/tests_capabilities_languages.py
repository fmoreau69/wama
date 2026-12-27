"""
Invariants des chantiers « capacités de moteur » et « langues de l'assistant » (2026-08-20/21).

POURQUOI VERSIONNÉ. Ces invariants ont d'abord été vérifiés par des suites de session écrites
dans le scratchpad (~190 contrôles). Le crash hôte du 21/08 a vidé ce dossier : elles ont validé
le travail sur le moment, puis ont cessé d'exister — le code était commité, les tests non.
Un test qui ne survit pas à la session ne protège rien, il rassure son auteur. Même constat, le
même jour, sur la brique mémoire (`tests_memory.py`) : la leçon est prise deux fois.

Convention du dépôt : `TestCase` Django, base de TEST — aucune dépendance aux données réelles,
et aucun risque pour elles (les suites de session, elles, modifiaient le profil du compte vif
pour le restaurer ensuite : ça marchait, mais ça n'aurait pas dû être la norme).
"""
from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.backends.base import BaseModelBackend
from wama.common.services.assistant_engine import WAMA_SYSTEM_PROMPT, _language_instruction
from wama.common.tts.constants import KOKORO_LANG_MAP, KOKORO_VOICE_MAP, LANGUAGE_NAMES_EN
from wama.common.tts.voices import (
    code_langue, est_repli, kokoro_voice, kokoro_voices, langue_de_voix, voix_pour,
)
from wama.common.utils.model_capabilities import (
    CANONICAL_CAPABILITIES, is_canonical_key, supports_timestamps_for,
)

User = get_user_model()


class ContratCapacitesTest(TestCase):
    """Les `supports_*` vivent au contrat COMMUN — pas dans un contrat métier."""

    FLAGS = ('supports_diarization', 'supports_timestamps', 'supports_hotwords',
             'supports_streaming', 'supports_cloning')

    def test_contrat_commun_porte_les_flags(self):
        for flag in self.FLAGS:
            self.assertIs(getattr(BaseModelBackend, flag), False,
                          f"{flag} doit exister au contrat commun, défaut False")
        self.assertIsNone(BaseModelBackend.timestamp_languages)

    def test_stt_herite_sans_redeclarer(self):
        """Le contrat STT ne doit PAS re-poser les flags : ce serait rouvrir la divergence."""
        from wama.common.backends.speech_to_text_base import SpeechToTextBackend
        for flag in self.FLAGS:
            self.assertNotIn(flag, SpeechToTextBackend.__dict__,
                             f"{flag} redéclaré dans SpeechToTextBackend — doit être hérité")

    def test_moteurs_asr_conservent_leurs_capacites(self):
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        from wama.common.backends.vibevoice_asr_hf_backend import VibeVoiceHFBackend
        from wama.common.backends.whisper_backend import WhisperBackend
        self.assertTrue(WhisperBackend.supports_timestamps)
        self.assertTrue(WhisperBackend.supports_hotwords)
        self.assertFalse(WhisperBackend.supports_diarization)   # pyannote = post-traitement
        self.assertTrue(VibeVoiceHFBackend.supports_diarization)  # native, elle
        self.assertTrue(QwenASRBackend.supports_timestamps)

    def test_tts_declarent_leur_clonage(self):
        from wama.common.backends.bark_backend import BarkBackend
        from wama.common.backends.coqui_backend import CoquiBackend
        from wama.common.backends.higgs_backend import HiggsAudioBackend
        from wama.common.backends.kokoro_backend import KokoroBackend
        self.assertTrue(CoquiBackend.supports_cloning)
        self.assertTrue(HiggsAudioBackend.supports_cloning)
        self.assertFalse(BarkBackend.supports_cloning)
        self.assertFalse(KokoroBackend.supports_cloning)

    def test_every_music_engine_sets_the_duration_unless_it_says_otherwise(self):
        """2026-12-06 (Fabien : « grise le curseur Durée ») : the composer's duration greys under
        YuE2, whose song lasts as long as its lyrics — said once on the music contract, taken back
        by the one engine that does not set it. Every engine on the music contract is found by its
        source (a new one cannot slip past), and an engine of another family affirms nothing."""
        import importlib
        import re
        from pathlib import Path

        from wama.common import backends
        from wama.common.backends.kokoro_backend import KokoroBackend
        from wama.common.utils.model_capabilities import apply_engine_flags
        engines = {}
        for source in sorted(Path(backends.__file__).parent.glob('*_backend.py')):
            for name in re.findall(r'^class (\w+)\(MusicGenerationBackend\)', source.read_text('utf-8'), re.M):
                module = importlib.import_module(f'{backends.__name__}.{source.stem}')
                engines[name] = getattr(module, name)
        self.assertGreaterEqual(len(engines), 4, sorted(engines))
        for name, cls in engines.items():
            with self.subTest(engine=name):
                self.assertIs(name != 'YuE2Backend', apply_engine_flags({}, cls)['supports_duration'])
        self.assertNotIn('supports_duration', apply_engine_flags({}, KokoroBackend))


class BorneLangueTest(TestCase):
    """`timestamp_languages` : une capacité peut être restreinte à certaines langues."""

    def test_cle_canonique(self):
        self.assertTrue(is_canonical_key('timestamp_languages'))
        self.assertIn('timestamp_languages', CANONICAL_CAPABILITIES)

    def test_borne_derivee_du_mapping_pas_ecrite_a_la_main(self):
        """Les 8 langues rabattues sur le pipeline anglais DOIVENT être couvertes.

        Une liste manuelle aurait dit ['en'] et se serait trompée sur 8 langues.
        """
        from wama.common.backends.kokoro_backend import KokoroBackend
        attendu = sorted(l for l, c in KOKORO_LANG_MAP.items() if c in ('a', 'b'))
        self.assertEqual(sorted(KokoroBackend.timestamp_languages), attendu)
        self.assertIn('en', KokoroBackend.timestamp_languages)
        self.assertIn('de', KokoroBackend.timestamp_languages)   # repli anglais
        self.assertNotIn('fr', KokoroBackend.timestamp_languages)  # pipeline propre 'f'

    def test_helper_respecte_la_borne(self):
        kokoro = {'supports_timestamps': True, 'timestamp_languages': ['en']}
        self.assertTrue(supports_timestamps_for(kokoro, 'en'))
        self.assertFalse(supports_timestamps_for(kokoro, 'fr'))
        # Borne absente = toutes les langues (rétrocompatible).
        self.assertTrue(supports_timestamps_for({'supports_timestamps': True}, 'fr'))
        self.assertFalse(supports_timestamps_for({}, 'fr'))


class DeclarationLanguesTest(TestCase):
    """Les langues d'un moteur TTS se déclarent à UN seul endroit (réalignement 2026-08-29).

    Avant : la liste vivait dans `synthesizer/utils/model_config.py` **et** en dur dans
    `model_registry._discover_synthesizer_models`. Les deux avaient divergé sur 2 moteurs, et
    seule la copie du registre atteignait le catalogue — l'autre était donc fausse SANS
    CONSOMMATEUR pour s'en apercevoir. *Un doublon inerte vieillit en silence.* Ces invariants
    existent pour que la prochaine divergence soit ROUGE, pas invisible.
    """

    def _config(self):
        from wama.synthesizer.utils.model_config import SYNTHESIZER_MODELS
        return SYNTHESIZER_MODELS

    def test_tous_les_moteurs_declarent_leurs_langues(self):
        for key, spec in self._config().items():
            langues = spec.get('languages')
            self.assertTrue(langues, f"{key} ne déclare aucune langue")
            self.assertEqual(len(langues), len(set(langues)), f"{key} : doublon de langue")

    def test_la_decouverte_LIT_la_declaration_au_lieu_de_la_reecrire(self):
        """Le registre DÉCOUVRE, il ne redéclare pas — même geste que `platform_ref`.

        Contrôle par le TEXTE de la découverte : une liste de codes ISO réécrite en dur y
        serait le retour de la divergence. On vérifie qu'aucun `languages=[...]` littéral n'y
        subsiste et que les 4 moteurs passent par `_synth_languages`.
        """
        import inspect

        from wama.model_manager.services.model_registry import ModelRegistry
        source = inspect.getsource(ModelRegistry._discover_synthesizer_models)
        for key in self._config():
            self.assertIn(f"_synth_languages('{key}')", source,
                          f"{key} : la découverte doit LIRE model_config, pas redéclarer")
        self.assertNotIn("languages=['en'", source)
        self.assertNotIn("'en', 'es', 'fr'", source)

    def test_bark_a_un_prompt_de_voix_pour_CHAQUE_langue_offerte(self):
        """Défaut mesuré le 29/08 : `nl`/`cs` étaient offertes et pointaient sur
        `v2/nl_speaker_0`/`v2/cs_speaker_0`, qui n'existent pas chez Suno. Une langue proposée
        sans prompt mène à un fichier absent — l'utilisateur essuie l'écart, pas le registre.
        """
        from wama.common.tts.constants import BARK_LANG_DEFAULTS
        declarees = set(self._config()['bark']['languages'])
        self.assertEqual(declarees, set(BARK_LANG_DEFAULTS),
                         'langues bark et prompts de voix désalignés')

    def test_kokoro_declare_ses_langues_PROPRES_pas_ses_replis(self):
        """`_LANGUES_PROPRES` (voices.py) et le catalogue disent le même ensemble."""
        from wama.common.tts.voices import _LANGUES_PROPRES
        self.assertEqual(set(self._config()['kokoro']['languages']),
                         set(_LANGUES_PROPRES))


class ReplideLangueTest(TestCase):
    """`fallback_languages` : la 3ᵉ valeur — ni gérée, ni refusée."""

    def test_cle_canonique(self):
        self.assertTrue(is_canonical_key('fallback_languages'))
        self.assertIn('fallback_languages', CANONICAL_CAPABILITIES)

    def test_defaut_du_contrat_commun_est_ABSENT(self):
        """Le repli est l'exception : un moteur qui n'en a pas ne déclare rien."""
        self.assertIsNone(BaseModelBackend.fallback_languages)

    def test_kokoro_derive_son_repli_du_mapping(self):
        from wama.common.backends.kokoro_backend import KokoroBackend
        attendu = sorted(l for l, c in KOKORO_LANG_MAP.items()
                         if c in ('a', 'b') and l != 'en')
        self.assertEqual(sorted(KokoroBackend.fallback_languages), attendu)
        self.assertIn('de', KokoroBackend.fallback_languages)
        self.assertNotIn('en', KokoroBackend.fallback_languages)  # l'anglais est PROPRE

    def test_repli_et_langues_gerees_sont_DISJOINTS(self):
        """Sans quoi le catalogue dirait d'une même langue qu'elle est servie ET empruntée —
        et l'UI la marquerait ⚠ tout en la déclarant native."""
        from wama.common.backends.kokoro_backend import KokoroBackend
        from wama.synthesizer.utils.model_config import SYNTHESIZER_MODELS
        gerees = set(SYNTHESIZER_MODELS['kokoro']['languages'])
        self.assertEqual(gerees & set(KokoroBackend.fallback_languages), set())

    def test_le_repli_couvre_ce_que_est_repli_annonce(self):
        """`est_repli()` existait pour « que l'UI puisse le DIRE » sans avoir de lecteur.
        Le lecteur est désormais `WamaModelCaps.langFilter` via cette capacité : les deux
        doivent parler du même ensemble."""
        from wama.common.backends.kokoro_backend import KokoroBackend
        for langue in KokoroBackend.fallback_languages:
            self.assertTrue(est_repli(langue), f"{langue} déclarée en repli mais non vue ainsi")


class ResolutionVoixTest(TestCase):
    """`common/tts/voices.py` remplace deux calculs qui vivaient en miroir."""

    def test_aller_couvre_toute_la_table(self):
        for langue in KOKORO_LANG_MAP:
            for masculin in (False, True):
                code = KOKORO_LANG_MAP[langue]
                attendu = (KOKORO_VOICE_MAP.get((code, masculin))
                           or KOKORO_VOICE_MAP.get((code, False), 'af_heart'))
                self.assertEqual(voix_pour(langue, masculin), attendu, langue)

    def test_retour_couvre_toutes_les_voix(self):
        """Cas limite mis au jour par ce test : le code `'b'` (anglais BRITANNIQUE) n'a
        AUCUN antécédent dans `KOKORO_LANG_MAP` — aucune langue WAMA ne s'y mappe, donc
        `voix_pour()` ne rend jamais `bf_emma`/`bm_george`. Mais `langue_de_voix()` peut en
        recevoir une (voix choisie à la main) : elle rend alors `'en'`, ce qui est juste —
        l'anglais britannique EST de l'anglais. L'aller-retour n'est donc pas l'identité sur
        ce code-là, et c'est voulu.
        """
        codes_atteignables = set(KOKORO_LANG_MAP.values())
        for voix in set(KOKORO_VOICE_MAP.values()):
            langue, masculin = langue_de_voix(voix)
            self.assertEqual(masculin, len(voix) > 1 and voix[1] == 'm')
            if voix[:1] in codes_atteignables:
                self.assertEqual(KOKORO_LANG_MAP.get(langue), voix[:1])
            else:
                self.assertEqual(langue, 'en', f"{voix} : repli anglais attendu")

    def test_langue_inconnue_retombe_sur_anglais(self):
        self.assertEqual(code_langue('xx'), 'a')

    def test_repli_visible(self):
        for langue in ('de', 'nl', 'pl', 'tr', 'ru', 'cs', 'ar', 'ko'):
            self.assertTrue(est_repli(langue), f"{langue} est rabattue sur l'anglais")
        for langue in ('fr', 'en', 'es', 'it', 'pt', 'ja', 'zh-cn'):
            self.assertFalse(est_repli(langue))

    def test_kokoro_offers_one_voice_per_served_language_and_gender_without_duplicates(self):
        voices = kokoro_voices()
        values = [v['value'] for v in voices]
        self.assertEqual(len(values), len(set(values)), 'doublon de voix')
        self.assertEqual({'ff_siwis'}, {v['value'] for v in voices if v['language'] == 'fr'},
                         "le français n'a qu'une voix")
        self.assertTrue(all(v['gender'] in ('female', 'male') and v['label'] for v in voices))
        self.assertGreater(len(voices), 3)

    def test_a_chosen_kokoro_voice_is_said_and_a_common_preset_follows_the_language(self):
        self.assertEqual('am_adam', kokoro_voice('fr', 'am_adam'), 'la voix choisie prime')
        self.assertEqual(voix_pour('en', True), kokoro_voice('en', 'male_1'))
        self.assertEqual(voix_pour('fr'), kokoro_voice('fr', 'phonon_noemie'),
                         "la voix d'un autre moteur ne se dit pas : celle de la langue")


class LangueAssistantTest(TestCase):
    """La langue de réponse vient du PROFIL, plus du code."""

    def test_gabarit_sans_langue_en_dur(self):
        self.assertIn('{LANGUE}', WAMA_SYSTEM_PROMPT)
        self.assertNotIn('in French', WAMA_SYSTEM_PROMPT)

    def test_les_DEUX_prompts_portent_le_marqueur(self):
        """Piège : un `.replace` sur le seul prompt système laisserait `{LANGUE}` littéral
        dans le prompt d'outils — le LLM le recevrait tel quel."""
        from wama.common.services.assistant_engine import WAMA_TOOLS_PROMPT
        self.assertIn('{LANGUE}', WAMA_TOOLS_PROMPT)

    def test_sans_utilisateur_reste_le_comportement_historique(self):
        self.assertEqual(_language_instruction(None), 'French')

    def test_suit_le_profil(self):
        user = User.objects.create_user('sonde_langues', password='x')  # base de TEST
        for langue, attendu in (('fr', 'French'), ('en', 'English'), ('ja', 'Japanese')):
            user.profile.preferred_language = langue
            user.profile.save(update_fields=['preferred_language'])
            user.refresh_from_db()
            self.assertEqual(_language_instruction(user), attendu)
            rendu = WAMA_SYSTEM_PROMPT.replace('{LANGUE}', _language_instruction(user))
            self.assertNotIn('{LANGUE}', rendu)

    def test_zh_cn_resolu(self):
        """`zh-cn` est le code employé par WAMA ; la table ne connaissait que `zh`,
        et Higgs injectait donc « Zh-Cn » dans son prompt."""
        self.assertEqual(LANGUAGE_NAMES_EN.get('zh-cn'), 'Chinese')


class VendoringTest(TestCase):
    """Assets 3D : locaux, complets, et résolvables par le navigateur."""

    def test_importmap_est_locale_et_complete(self):
        from django.template.loader import render_to_string
        rendu = render_to_string('common/_three_importmap.html')
        self.assertIn('"three"', rendu)
        self.assertIn('"three/addons/"', rendu)
        self.assertIn('"talkinghead"', rendu)
        # Règle WAMA : aucun CDN au runtime.
        bloc = rendu.split('<script type="importmap">')[1].split('</script>')[0]
        self.assertNotIn('http://', bloc)
        self.assertNotIn('https://', bloc)

    def test_modules_requis_a_l_execution_presents(self):
        """`lipsync-<lang>.mjs` est chargé par un `import()` DYNAMIQUE : son absence ne casse
        pas le chargement mais la PREMIÈRE PHRASE PRONONCÉE."""
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR) / 'wama' / 'static' / 'vendors'
        # ⚠ `three.core.js` : depuis r170 le build est SCINDÉ — `three.module.js` n'est qu'une
        # façade qui fait `import './three.core.js'`. Il manquait sur disque du 21/08 au 13/09 :
        # TOUT import de `three` (TalkingHead, visionneuse 3D) tombait en 404 sur ce fichier, et
        # cette garde, qui ne demandait que la façade, disait vert. Mesuré en montant l'aperçu 3D.
        for rel in ('three-0.180.0/build/three.module.js',
                    'three-0.180.0/build/three.core.js',
                    'three-0.180.0/addons/loaders/GLTFLoader.js',
                    'three-0.180.0/addons/loaders/FBXLoader.js',
                    'three-0.180.0/addons/loaders/OBJLoader.js',
                    'three-0.180.0/addons/loaders/STLLoader.js',
                    'three-0.180.0/addons/loaders/PLYLoader.js',
                    'three-0.180.0/addons/controls/OrbitControls.js',
                    'three-0.180.0/addons/libs/fflate.module.js',   # dépendance TRANSITIVE
                    'talkinghead-1.7/talkinghead.mjs',
                    'talkinghead-1.7/lipsync-fr.mjs',
                    'talkinghead-1.7/lipsync-en.mjs',
                    # Chargé par `audioWorklet.addModule` en MODE FLUX (2026-10-28) : absent, la
                    # voix de l'avatar au fil de l'eau échoue au premier mot.
                    'talkinghead-1.7/playback-worklet.js'):
            self.assertTrue((base / rel).exists(), f"{rel} manquant — relancer update_vendors.sh")


class AutoriteDuMoteurSurLeClonageTest(TestCase):
    """Le catalogue ne contredit JAMAIS un moteur qui se résout et DÉCLARE son clonage.

    Les deux gardes plus haut contrôlent la DÉCLARATION (la classe) et le TEXTE de la
    découverte. Aucune ne comparait le CATALOGUE à la classe — et c'est là que le défaut
    vivait, mesuré le 2026-09-12 : `Audio8` `True` au catalogue (manifeste antérieur au
    backend), `False` au moteur (délibéré) ; `Qwen3-TTS` muet au catalogue, `False` au moteur.
    L'UI offrait les voix clonées, les moteurs les ignoraient en silence.
    """

    def test_le_moteur_fait_autorite_sur_ce_qu_il_DECLARE(self):
        from wama.common.backends.audio8_backend import Audio8Backend
        from wama.common.backends.coqui_backend import CoquiBackend
        from wama.common.utils.model_capabilities import apply_engine_flags, declared_engine_flag

        self.assertIs(declared_engine_flag(Audio8Backend, 'supports_cloning'), False)
        self.assertIs(declared_engine_flag(CoquiBackend, 'supports_cloning'), True)

        # Le cas Audio8 tel qu'il était en base : True + reference_voice, contre le moteur.
        caps = apply_engine_flags(
            {'task': 'text-to-speech', 'supports_cloning': True,
             'inputs_optional': ['reference_voice'], 'inputs_required': ['prompt']},
            Audio8Backend)
        self.assertIs(caps['supports_cloning'], False)
        self.assertNotIn('reference_voice', caps['inputs_optional'],
                         "un moteur qui ne clone pas n'accepte pas de voix à imiter")
        # Et l'inverse : un moteur qui clone reçoit son entrée optionnelle.
        caps = apply_engine_flags({'task': 'text-to-speech'}, CoquiBackend)
        self.assertIs(caps['supports_cloning'], True)
        self.assertIn('reference_voice', caps['inputs_optional'])

    def test_le_defaut_du_contrat_n_ecrase_JAMAIS_un_manifeste(self):
        """« Un backend ne promet rien tant qu'il ne l'a pas déclaré » : le False du contrat
        est un SILENCE, pas un fait — il ne conteste pas ce qu'un manifeste a établi."""
        from wama.common.utils.model_capabilities import apply_engine_flags, declared_engine_flag

        class MoteurMuet(BaseModelBackend):          # hérite le défaut, ne déclare rien
            ENGINE = 'muet'

        self.assertIsNone(declared_engine_flag(MoteurMuet, 'supports_cloning'))
        avant = {'task': 'text-to-speech', 'supports_cloning': True,
                 'inputs_optional': ['reference_voice']}
        self.assertEqual(avant, apply_engine_flags(avant, MoteurMuet))

    def test_la_synchro_REALIGNE_une_ligne_prospectee_sur_son_moteur(self):
        """Le chemin que les lignes `huggingface:` ne prenaient pas : après l'upsert, la synchro
        relit la classe. On force la résolution (une clé de test ne résout aucun moteur réel)
        pour mesurer le CROCHET, pas le résolveur — qui a ses propres tests."""
        from unittest.mock import patch

        from wama.common.backends.audio8_backend import Audio8Backend
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_sync import get_sync_service

        ligne = AIModel.objects.create(
            model_key='huggingface:test/audio8-comme-en-base', name='Audio8 (test)',
            model_type='speech', source='huggingface',
            capabilities={'task': 'text-to-speech', 'supports_cloning': True,
                          'inputs_required': ['prompt'], 'inputs_optional': ['reference_voice']},
            composition={'runtime': {'engine': 'transformers-remote-code'}})

        with patch('wama.common.backends.manager.backend_for_model', return_value=Audio8Backend):
            self.assertTrue(get_sync_service()._reconcile_engine_flags(ligne))
        ligne.refresh_from_db()
        self.assertIs(ligne.capabilities['supports_cloning'], False)
        self.assertNotIn('reference_voice', ligne.capabilities['inputs_optional'])

        # Sans classe résolue (chatterbox : moteur sans code chargé), RIEN ne bouge.
        avant = dict(ligne.capabilities)
        with patch('wama.common.backends.manager.backend_for_model', return_value=None):
            self.assertFalse(get_sync_service()._reconcile_engine_flags(ligne))
        ligne.refresh_from_db()
        self.assertEqual(avant, ligne.capabilities)


class QwenAsrAvailabilityTest(TestCase):
    """Card #49 (2026-09-25): Qwen3-ASR said « available » while every load failed — transformers
    does not know the `qwen3_asr` architecture. Since 2026-09-28 the backend runs on the official
    `qwen_asr` runtime, which REGISTERS the architecture: available means that runtime is there
    (declared in `REQUIRED_PACKAGES`, installed `--no-deps` through `PIP_PACKAGES`)."""

    def _available(self, missing):
        from unittest import mock
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        with mock.patch.object(QwenASRBackend, 'missing_packages', return_value=missing):
            return QwenASRBackend.is_available()

    def test_without_the_runtime_the_engine_is_not_available(self):
        self.assertFalse(self._available(['qwen_asr']))

    def test_with_the_runtime_it_is(self):
        self.assertTrue(self._available([]))

    def test_the_runtime_is_declared_and_installed_without_its_pins(self):
        """`qwen-asr` pins accelerate==1.12.0 (unused by its code) and demo deps: honouring them
        would move SHARED venv packages. The declaration is what its `library` manifest carries (`constraints.no_deps`)."""
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        self.assertIn('qwen_asr', QwenASRBackend.REQUIRED_PACKAGES)
        self.assertEqual(['qwen-asr==0.0.6'], QwenASRBackend.pip_install_spec())
        self.assertTrue(QwenASRBackend.PIP_NO_DEPS)

    def test_wama_language_codes_map_to_runtime_names_and_back(self):
        from wama.common.backends.qwen_asr_backend import QwenASRBackend as Q
        self.assertEqual('fr', Q._wama_language('French'))
        self.assertEqual('fr', Q._wama_language('French,English'), "a merged detection keeps the first")
        self.assertEqual('', Q._wama_language(''))


class PivotLanguageTest(TestCase):
    """`lang_routing.pivot_language` (2026-11-08) : ONE rule for the fallback language a model
    accepts — read by the translation pivot and by the language of the lyrics to write."""

    def test_english_when_the_model_takes_it_else_its_first_language(self):
        from wama.common.utils.lang_routing import pivot_language, resolve_language_routing
        self.assertEqual('en', pivot_language(['zh', 'en']))
        self.assertEqual('en', pivot_language(['*']))
        self.assertEqual('zh', pivot_language(['zh', 'ja']))
        self.assertEqual('zh', resolve_language_routing(['zh', 'ja'], input_lang='fr')['input_pivot'])

    def test_two_codes_of_one_language_are_compared_by_their_base(self):
        """2026-12-23 (Fabien) : WAMA's selects say `zh-cn`, model cards say `zh` — compared
        letter by letter, a Chinese profile was translated for a model that declares `zh`. The
        comparison goes by the base language (`model_capabilities.language_base`) ; the stored
        codes do not change."""
        from wama.common.utils.lang_routing import resolve_language_routing
        from wama.common.utils.model_capabilities import language_base, supports_timestamps_for
        self.assertEqual('zh', language_base('zh-CN'))
        self.assertEqual('fr', language_base('fr_FR'))
        self.assertFalse(resolve_language_routing(['zh', 'en'], input_lang='zh-cn')['input_translate'])
        self.assertFalse(resolve_language_routing(['zh-cn'], input_lang='zh')['input_translate'])
        self.assertTrue(resolve_language_routing(['zh', 'en'], input_lang='ja')['input_translate'])
        caps = {'supports_timestamps': True, 'timestamp_languages': ['zh-cn']}
        self.assertTrue(supports_timestamps_for(caps, 'zh'))
        self.assertFalse(supports_timestamps_for(caps, 'ja'))

    def test_the_lyrics_language_falls_back_on_the_same_pivot(self):
        from types import SimpleNamespace
        from wama.common.utils.app_metadata import lyrics_language
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='huggingface:org/ZhSinger', name='ZhSinger',
                               source='huggingface', capabilities={'languages': ['zh', 'ja']})
        french = SimpleNamespace(profile=SimpleNamespace(preferred_language='fr'))
        self.assertEqual('zh', lyrics_language('huggingface:org/ZhSinger', french))
        self.assertEqual('fr', lyrics_language('auto:text-to-music', french), 'auto: the profile')
