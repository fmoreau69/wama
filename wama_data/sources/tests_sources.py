"""Tests de l'importer universel (`sources/`) — le registre et ses capacités.

Comme `tests_temporal`, ce fichier remplace des scripts jetables. Il vérifie ce qui fait la valeur
du registre : qu'AUCUN format n'est privilégié, que le contrat tient sur deux formats sans rien de
commun, et que le ré-horodatage ne se déclenche jamais tout seul.
"""
import csv
import tempfile
import unittest
from pathlib import Path

from wama_data import sources
from wama_data.sources import ResamplingTS, TimeOfIssueTS, TimestampTS

from ..corpus import REAL_BASE, absence_reason


class RegistreTest(unittest.TestCase):
    def test_au_moins_deux_capacites(self):
        # Un registre à un seul lecteur ne prouve rien : c'est un lecteur déguisé.
        self.assertGreaterEqual(len(sources.READERS), 2)

    def test_aiguillage_par_format(self):
        self.assertEqual(sources.reader_for(Path("x.csv")).format, "tabular")

    def test_xlsx_decline_proprement_si_la_dependance_manque(self):
        # `openpyxl` est optionnel. Un lecteur qui ne peut pas honorer un format doit le DÉCLINER
        # à la reconnaissance, pas échouer à la lecture : l'appelant reçoit alors un message sur
        # la capacité absente au lieu d'une ImportError au milieu d'un import.
        try:
            import openpyxl  # noqa: F401
            dispo = True
        except ImportError:
            dispo = False
        lecteur = sources.reader_for(Path("x.xlsx"))
        if dispo:
            self.assertEqual(lecteur.format, "tabular")
        else:
            self.assertIsNone(lecteur)

    def test_format_inconnu_rend_none_sans_lever(self):
        self.assertIsNone(sources.reader_for(Path("x.rosbag")))

    def test_load_sur_format_inconnu_dit_pourquoi(self):
        with self.assertRaises(ValueError) as ctx:
            sources.load("x.inconnu")
        self.assertIn("aucune capacité", str(ctx.exception))
        self.assertIn(".csv", str(ctx.exception))   # le message LISTE ce qui est connu

    def test_extensions_declarees(self):
        self.assertIn(".trip", sources.supported_extensions())
        self.assertIn(".csv", sources.supported_extensions())


class GardeFouG1Test(unittest.TestCase):
    """**G1** tel qu'il est ÉNONCÉ (§8, ligne du tableau des garde-fous) :

        « aucun format privilégié — le moteur ne cite aucun format ;
          **ajouter un lecteur ne le modifie pas** »

    ⚠ Il était EN DÉFAUT, et pas là où on le croyait. La glose répandue (« `DATASET_SOURCES` non
    réconcilié avec le registre des lecteurs ») désignait une tout autre question — un vocabulaire
    de PROVENANCE face à un vocabulaire de CAPACITÉ, volontairement indépendants (§9decies).
    Le vrai défaut était une ligne : `_register_builtins` faisait `from . import trip, tabular`,
    donc livrer un troisième lecteur obligeait à éditer le moteur.
    """

    #: Le moteur, c'est ce fichier-ci — pas les lecteurs qu'il charge.
    MOTEUR = Path(sources.__file__)

    def test_le_moteur_ne_cite_AUCUN_format_dans_son_CODE(self):
        """Les mentions en PROSE sont légitimes ; c'est le code exécutable qui ne doit rien citer."""
        import ast
        arbre = ast.parse(self.MOTEUR.read_text(encoding='utf-8'))
        # On retire les docstrings : un module a le droit d'ILLUSTRER avec des noms de formats.
        for n in ast.walk(arbre):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(n):
                n.body = n.body[1:]
        litteraux = {n.value.lower() for n in ast.walk(arbre)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        for format_livre in sources.READERS:
            self.assertNotIn(format_livre, litteraux,
                             f"le moteur cite le format '{format_livre}' — G1 exige qu'il n'en "
                             "connaisse aucun (les lecteurs se DÉCOUVRENT)")

    def test_le_moteur_n_IMPORTE_aucun_lecteur_par_son_nom(self):
        import ast
        arbre = ast.parse(self.MOTEUR.read_text(encoding='utf-8'))
        importes = set()
        for n in ast.walk(arbre):
            if isinstance(n, ast.ImportFrom) and n.level:      # `from . import X`
                importes.update(a.name for a in n.names)
        self.assertEqual(importes & set(sources.reader_modules()), set(),
                         "ajouter un lecteur obligerait à éditer le moteur")

    def test_la_decouverte_trouve_les_lecteurs_livres(self):
        self.assertEqual(set(sources.reader_modules()), set(sources.READERS))

    def _deposit(self, name, code):
        """Dépose un module de lecture dans un dossier JETABLE ajouté au chemin du paquet
        (`sources.__path__`, ce que parcourt la découverte) — jamais dans le dépôt.

        Jusqu'au 2026-10-27, ces tests écrivaient `zz_*.py` dans `wama_data/sources/` du dépôt,
        chaque nuit : un run interrompu les y laissait, et pendant la fenêtre tout processus WAMA
        qui parcourait les lecteurs en voyait un faux (audit des tests après la perte de `media/`)."""
        import importlib
        import shutil
        import sys
        folder = Path(tempfile.mkdtemp(prefix='wama_reader_'))
        (folder / f'{name}.py').write_text(code, encoding='utf-8')
        sources.__path__.append(str(folder))
        importlib.invalidate_caches()

        def remove():
            sources.__path__.remove(str(folder))
            sys.modules.pop(f'wama_data.sources.{name}', None)
            shutil.rmtree(folder, True)          # the throwaway folder, `__pycache__` included
            importlib.invalidate_caches()
        self.addCleanup(remove)

    def test_un_lecteur_DEPOSE_est_enregistre_sans_toucher_au_moteur(self):
        """La formulation exacte de G1 : « ajouter un lecteur ne le modifie pas »."""
        import importlib
        self._deposit('zz_essai_g1',
                      "from . import SourceReader, register_reader\n"
                      "class _E(SourceReader):\n"
                      "    format = 'essai_g1'\n"
                      "    extensions = ('.essai_g1',)\n"
                      "register_reader(_E())\n")
        self.addCleanup(sources.READERS.pop, 'essai_g1', None)
        self.assertIn('zz_essai_g1', sources.reader_modules())
        importlib.import_module('wama_data.sources.zz_essai_g1')
        self.assertIn('essai_g1', sources.READERS)
        self.assertIn('.essai_g1', sources.supported_extensions())

    def test_un_lecteur_qui_CASSE_n_empeche_pas_les_autres(self):
        """L'isolation était PROMISE par la docstring et n'existait pas (aucun `try`).

        ⚠ La propriété testée est « l'amorçage ne LÈVE PAS », pas « il réenregistre ». Un
        ré-amorçage ne réenregistre rien de toute façon : `import_module` rend le module déjà en
        cache — le même piège que la découverte des suites nocturnes. Avant le correctif, un
        module de lecture cassé faisait échouer l'import du PAQUET ENTIER, donc tout `wama_data`.
        """
        import importlib
        self._deposit('zz_casse_g1', "raise ImportError('dependance absente')\n")
        self.assertIn('zz_casse_g1', sources.reader_modules())
        # Le module est RÉELLEMENT cassé — sinon le test ne prouverait rien.
        with self.assertRaises(ImportError):
            importlib.import_module('wama_data.sources.zz_casse_g1')

        before = dict(sources.READERS)
        with self.assertLogs('wama_data.sources', level='WARNING'):
            sources._register_builtins()          # ne doit PAS lever
        self.assertEqual(dict(sources.READERS), before,
                         "les lecteurs sains doivent être intacts")


def _xdf(path, streams):
    """A real `.xdf`, written by the published format : `(name, host, samples [(instant, values)], clock offsets, channel xml, text)`."""
    import struct

    def chunk(tag, content):
        content = struct.pack('<H', tag) + content
        return b'\x04' + struct.pack('<I', len(content)) + content
    out = b'XDF:' + chunk(1, b'<?xml version="1.0"?><info><version>1.0</version></info>')
    for rank, (name, host, samples, gaps, channels, text) in enumerate(streams, 1):
        here, count = struct.pack('<I', rank), len(samples[0][1]) if samples else 1
        out += chunk(2, here + (f'<?xml version="1.0"?><info><name>{name}</name><type>EEG</type><channel_count>{count}</channel_count>'
                                f'<nominal_srate>{0 if text else 100}</nominal_srate><channel_format>{"string" if text else "double64"}</channel_format>'
                                f'<uid>u{rank}</uid><hostname>{host}</hostname><desc><channels>{channels}</channels></desc></info>').encode())
        body = here + b'\x01' + struct.pack('<B', len(samples))
        for at, values in samples:
            body += b'\x08' + struct.pack('<d', at)
            for v in values:
                body += b'\x01' + struct.pack('<B', len(v.encode())) + v.encode() if text else struct.pack('<d', v)
        out += chunk(3, body)
        for at, gap in gaps:
            out += chunk(4, here + struct.pack('<dd', at, gap))
        out += chunk(6, here + f'<?xml version="1.0"?><info><sample_count>{len(samples)}</sample_count></info>'.encode())
    Path(path).write_bytes(out)


class XdfTest(unittest.TestCase):
    """LSL's own recording (2026-12-30). `pyxdf` may be absent : the reader then says so, in words."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wama_xdf_')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'essai.xdf'
        label = '<channel><label>{}</label><unit>uV</unit></channel>'
        _xdf(self.path, [('EEG', 'casque', [(1000.0, [1.0, 2.0]), (1000.01, [3.0, 4.0])], [(1000, 50.0), (1060, 50.0)], label.format('Fp1') + label.format('Fp1'), False),
                         ('bouton', 'console', [(200.5, ['début'])], [(200, 850.0), (260, 850.02)], '', True),
                         ('bouton', 'console', [(201.0, ['fin'])], [], '', True)])

    def _needs_the_library(self):
        try:
            import pyxdf  # noqa: F401
        except ImportError:
            self.skipTest('pyxdf absent de cet environnement')

    def test_the_times_of_each_computer_are_kept_and_its_clock_is_beside(self):
        self._needs_the_library()
        eeg, button, end = sources.reader_for(self.path).read(self.path)
        self.assertEqual(([1000.0, 1000.01], [200.5]), (list(eeg.times), list(button.times)))
        placed = [spec.times[0] + spec.offset for spec in (eeg, button)]
        self.assertAlmostEqual(200.5 + 850.01 - 1050.0, placed[1] - placed[0])
        self.assertIn('varié de 20 ms', button.meta.comments)
        self.assertAlmostEqual(0.5, end.times[0] + end.offset - placed[1], msg='one computer, one clock : measured through its other stream')

    def test_a_computer_has_one_clock_whatever_its_streams_were_measured(self):
        """Review of 2026-12-30 : each stream had its own gap ; two streams of a computer were moved one against the other."""
        from .xdf import _clocks

        def one(host, *values):
            return {'info': {'hostname': [host]}, 'clock_values': list(values)}
        early, late, bare, again, unknown, other = _clocks([one('pc', 5.0, 5.0), one('pc', 5.2), one('pc'), one('two', 1.0), one('two'), one('')])
        self.assertEqual([[5.0, 5.0, 5.2]] * 3 + [[1.0]] * 2 + [[]], [early, late, bare, again, unknown, other])
        restarted = _clocks([one('pc', 5.0), one('pc', 900.0), one('pc')])
        self.assertEqual([[5.0], [900.0], []], restarted, 'started again, it has two : which one a stream never measured had is unknown')

    def test_the_channels_their_units_and_the_texts_are_those_of_the_file(self):
        self._needs_the_library()
        eeg, button, end = sources.reader_for(self.path).read(self.path)
        self.assertEqual([{'Fp1': 1.0, 'Fp1_2': 2.0}, {'Fp1': 3.0, 'Fp1_2': 4.0}], eeg.rows(0, 9))
        self.assertEqual(({'Fp1': 'uV', 'Fp1_2': 'uV'}, 100.0, 'timeseries'), (eeg.meta.units, eeg.meta.fs, eeg.meta.data_type))
        self.assertEqual(([{'value': 'début'}], None, 'events'), (button.rows(0, 9), button.meta.fs, button.meta.data_type))
        info = sources.probe(self.path)
        self.assertEqual([eeg.meta.name, button.meta.name, end.meta.name], info.streams)
        self.assertEqual(['EEG', 'bouton', 'bouton 2'], info.streams)
        self.assertEqual(['bouton 2'], [s.meta.name for s in sources.reader_for(self.path).read(self.path, streams=['bouton 2'])])
        with self.assertRaisesRegex(ValueError, 'aucun flux'):
            sources.load(self.path, streams=['autre'])

    def test_without_the_library_the_file_says_what_is_missing(self):
        import sys
        from unittest import mock
        with mock.patch.dict(sys.modules, {'pyxdf': None}), self.assertRaisesRegex(ValueError, 'install_library pyxdf'):
            sources.load(self.path)


class HorodatageTest(unittest.TestCase):
    """Trois stratégies, et une distinction que la confusion courante écrase."""

    def test_timestamp_prefere_l_horodatage_porte(self):
        ts = TimestampTS()
        self.assertEqual(ts.timestamp(100.0, 0, 42.0), 42.0)
        self.assertEqual(ts.missing, 0)

    def test_le_repli_est_signale_pas_silencieux(self):
        ts = TimestampTS()
        self.assertEqual(ts.timestamp(100.0, 0, None), 100.0)
        self.assertEqual(ts.missing, 1, "un basculement de source de temps doit se compter")

    def test_time_of_issue(self):
        self.assertEqual(TimeOfIssueTS().timestamp(7.0, 3, 99.0), 7.0)

    def test_re_horodatage_n_interpole_pas(self):
        # Il RECALCULE les étiquettes ; il ne crée ni ne supprime d'échantillon.
        ts = ResamplingTS(100.0)
        instants = [ts.timestamp(0.0, i, 10.0) for i in range(5)]
        self.assertEqual(instants, [10.0, 10.01, 10.02, 10.03, 10.04])

    def test_origine_fixee_par_le_premier(self):
        ts = ResamplingTS(50.0)
        ts.timestamp(0.0, 0, 5.0)
        self.assertEqual(ts.timestamp(0.0, 10, 999.0), 5.2)   # 5.0 + 10/50

    def test_frequence_invalide_refusee(self):
        with self.assertRaises(ValueError):
            ResamplingTS(0)


class TabulaireTest(unittest.TestCase):
    """Le contrat tient sur un format qui n'a rien de commun avec une base SQL."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.csv = Path(self.dir.name) / "capteur.csv"
        with self.csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["time", "speed", "mode"])
            for i in range(200):
                w.writerow([round(i * 0.05, 3), 10 + (i % 5), "AUTO" if i % 2 else "MANUAL"])

    def tearDown(self):
        self.dir.cleanup()

    def test_probe_avant_de_charger(self):
        info = sources.probe(self.csv)
        self.assertEqual(info.format, "tabular")
        self.assertEqual(info.attributes["rows"], 200)
        self.assertIn("time", info.notes)

    def test_chargement_et_cadence_deduite(self):
        ref = sources.load(self.csv)
        s = ref.get("capteur")
        self.assertEqual(len(s), 200)
        self.assertAlmostEqual(s.measured_fs(), 20.0, places=3)

    def test_acces_aux_valeurs(self):
        ref = sources.load(self.csv)
        i = ref.at("capteur", 1.0)
        # ⚠ Ce test assertait `"1.0"` — une CHAÎNE — sans justification : il enregistrait le
        # défaut plutôt qu'une décision. Un CSV ne porte aucun type, et le lecteur ne convertissait
        # que l'axe du temps utilisé pour l'indexation ; les LIGNES restaient textuelles. Un jeu
        # importé traversait donc tout et levait au premier calcul (`fmean` : « must be real
        # number, not str »). Corrigé le 2026-08-24 (`tabular._numerise`).
        self.assertEqual(ref.get("capteur").rows(i, i + 1)[0]["time"], 1.0)

    def test_une_colonne_ENTIEREMENT_numerique_est_convertie(self):
        # La fixture mêle du numérique (`time`, `speed`) et du catégoriel (`mode`) — c'est le cas
        # réel, et il montre les deux comportements d'un coup.
        ligne = sources.load(self.csv).get("capteur").rows(0, 1)[0]
        self.assertIsInstance(ligne["time"], float)
        self.assertIsInstance(ligne["speed"], float)
        self.assertIsInstance(ligne["mode"], str)

    def test_une_colonne_MIXTE_reste_du_TEXTE(self):
        # La décision est prise PAR COLONNE, jamais par cellule : convertir « quand ça marche »
        # ferait qu'une même colonne se comparerait tantôt comme du texte, tantôt comme un nombre.
        f = Path(self.dir.name) / "mixte.csv"
        f.write_text("time,v,note\n0,1,ok\n1,2,3\n", encoding="utf-8")
        ligne = sources.load(f).get("mixte").rows(0, 1)[0]
        self.assertEqual(ligne["v"], 1.0)
        self.assertEqual(ligne["note"], "ok")

    def test_une_cellule_VIDE_ne_disqualifie_pas_la_colonne(self):
        # Un trou est un trou, pas une valeur textuelle — il devient `None`.
        f = Path(self.dir.name) / "trou.csv"
        f.write_text("time,v\n0,1\n1,\n2,3\n", encoding="utf-8")
        rows = sources.load(f).get("trou").rows(0, 3)
        self.assertEqual([l["v"] for l in rows], [1.0, None, 3.0])

    def test_separateur_point_virgule(self):
        f = Path(self.dir.name) / "fr.csv"
        f.write_text("time;value\n0;1\n0.5;2\n1;3\n", encoding="utf-8")
        self.assertEqual(len(sources.load(f).get("fr")), 3)

    def test_colonne_temporelle_alternative(self):
        f = Path(self.dir.name) / "alt.csv"
        f.write_text("timestamp,v\n0,1\n1,2\n", encoding="utf-8")
        self.assertEqual(len(sources.load(f).get("alt")), 2)

    def test_sans_colonne_temporelle_refus_explicite(self):
        f = Path(self.dir.name) / "sans.csv"
        f.write_text("a,b\n1,2\n", encoding="utf-8")
        self.assertEqual(sources.probe(f).streams, [])      # probe SIGNALE sans lever
        with self.assertRaises(ValueError) as ctx:
            sources.load(f)
        self.assertIn("colonne temporelle", str(ctx.exception))

    def test_lignes_sans_temps_exploitable_ecartees(self):
        f = Path(self.dir.name) / "sale.csv"
        f.write_text("time,v\n0,1\nNON,2\n1,3\n", encoding="utf-8")
        self.assertEqual(len(sources.load(f).get("sale")), 2)   # écartée, pas devinée

    def test_re_horodatage_a_la_demande_seulement(self):
        sans = sources.load(self.csv).get("capteur")
        avec = sources.load(self.csv,
                            timestampers={"capteur": ResamplingTS(10.0)}).get("capteur")
        self.assertEqual(len(sans), len(avec), "aucun échantillon perdu ni créé")
        self.assertAlmostEqual(avec.measured_fs(), 10.0, places=3)
        self.assertNotAlmostEqual(sans.measured_fs(), 10.0, places=3)


def _trip_synthetique(path: Path) -> Path:
    """Construit un `.trip` MINIMAL — les trois familles de table, quelques lignes.

    ⚠ POURQUOI CE FIXTURE EXISTE (2026-08-24). Jusqu'ici, **les seuls tests du `TripReader`
    étaient `BaseReelleTest`**, conditionnés à un fichier de 1,28 Go vivant HORS DÉPÔT
    (`claude/`, gitignoré). Le jour où ce fichier a disparu de la machine, le lecteur le plus
    complexe du monde Data s'est retrouvé avec **zéro couverture** — et rien ne l'a signalé
    autrement que par « 10 sautés » dans un compte-rendu que personne ne lit ligne à ligne.

    C'est le garde-fou **G7** (« cas complet de bout en bout — nécessite un échantillon réduit
    VERSIONNÉ ») : on le satisfait en GÉNÉRANT l'échantillon plutôt qu'en committant un binaire.
    Le schéma reproduit ici est celui relevé sur la base réelle (§6.2-6.3), pas un schéma inventé.
    """
    import sqlite3
    con = sqlite3.connect(path)
    try:
        con.execute('CREATE TABLE "MetaDatas" (name TEXT, type TEXT, frequency TEXT, isBase INT)')
        con.executemany('INSERT INTO "MetaDatas" VALUES (?,?,?,?)', [
            ('vitesse', 'data', '10', 1),
            ('freinage', 'event', '', 1),
            ('0_15', 'situation', '', 0),
        ])
        con.execute('CREATE TABLE "data_vitesse" (timecode REAL, value REAL)')
        con.executemany('INSERT INTO "data_vitesse" VALUES (?,?)',
                        [(float(i), 10.0 * i) for i in range(5)])
        con.execute('CREATE TABLE "event_freinage" (timecode REAL, intensite REAL)')
        con.executemany('INSERT INTO "event_freinage" VALUES (?,?)', [(1.0, 0.4), (3.0, 0.9)])
        con.execute('CREATE TABLE "situation_0_15" '
                    '(startTimecode REAL, endTimecode REAL, label TEXT)')
        con.executemany('INSERT INTO "situation_0_15" VALUES (?,?,?)', [(1.0, 3.0, 'approche')])
        con.commit()
    finally:
        con.close()
    return path


class TripSynthetiqueTest(unittest.TestCase):
    """Le `TripReader` sans le corpus de 1,28 Go — couverture qui ne dépend de rien d'externe."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.trip = _trip_synthetique(Path(self.dir.name) / "essai.trip")

    def tearDown(self):
        self.dir.cleanup()

    def test_le_lecteur_le_reconnait(self):
        r = sources.reader_for(self.trip)
        self.assertIsNotNone(r)
        self.assertEqual(r.format, 'trip')

    def test_un_sqlite_SANS_le_catalogue_attendu_est_decline(self):
        # `can_read` renifle le CONTENU : un fichier mal nommé ne doit pas échouer loin de sa cause.
        import sqlite3
        faux = Path(self.dir.name) / "faux.trip"
        sqlite3.connect(faux).close()
        self.assertIsNone(sources.reader_for(faux))

    def test_probe_nomme_les_flux_COMME_read_les_rend(self):
        """⚠ Ce test attestait l'ancien contrat : `probe()` rendait `data_vitesse` là où `read()`
        rend un signal nommé `vitesse`. **L'identifiant pour DEMANDER et celui pour RETROUVER
        n'étaient pas le même** (D31, trouvé le 2026-08-26 en écrivant le premier manifeste à la
        main). Le préfixe n'avait plus rien à porter : la famille est déjà une donnée, cf. le test
        suivant. On atteste désormais la CONCORDANCE des deux bouts."""
        naming = sorted(sources.probe(self.trip).streams)
        self.assertEqual(naming, ['0_15', 'freinage', 'vitesse'])
        ref = sources.load(self.trip)
        self.assertEqual(sorted(ref.names), naming)

    def test_the_inventory_states_the_type_that_reading_gives(self):
        ref = sources.load(self.trip)
        self.assertEqual(sources.probe(self.trip).data_types,
                         {name: ref.get(name).meta.data_type for name in ref.names})

    def test_the_facts_of_a_stream_are_those_of_its_reading(self):
        facts = sources.reader_for(self.trip).stream_facts(self.trip)
        ref = sources.load(self.trip)
        self.assertEqual(set(facts), set(ref.names))
        for name in ref.names:
            with self.subTest(stream=name):
                signal = ref.get(name)
                self.assertEqual(facts[name]['rows'], len(signal))
                last = signal.end_at(len(signal) - 1) if signal.is_segments else signal.span[1]
                self.assertEqual((facts[name]['start'], facts[name]['end']), (signal.span[0], last))
        self.assertEqual(facts['0_15']['columns'], ['startTimecode', 'endTimecode', 'label'])
        self.assertEqual((facts['0_15']['derived'], facts['vitesse']['derived']), (True, False))
        self.assertEqual(facts['vitesse']['fs'], 10.0)

    def test_participant_attributes_are_read_and_the_trip_wins(self):
        # `MetaParticipantDatas` (âge, groupe) était ignorée ; `.wdat` a réuni les deux tables.
        import sqlite3
        con = sqlite3.connect(self.trip)
        for table, rows in (('MetaTripDatas', [('scenario', 'ville'), ('note', 'essai')]),
                            ('MetaParticipantDatas', [('groupe', 'jeunes'), ('note', 'personne')])):
            con.execute(f'CREATE TABLE "{table}" (key TEXT, value TEXT)')
            con.executemany(f'INSERT INTO "{table}" VALUES (?,?)', rows)
        con.commit()
        con.close()
        self.assertEqual(sources.probe(self.trip).attributes,
                         {'scenario': 'ville', 'groupe': 'jeunes', 'note': 'essai'})

    def test_la_forme_PREFIXEE_reste_acceptee_en_lecture(self):
        """Un correctif qui casse ses propres appelants n'en est pas un : le nom de table reste
        une graphie valide, le nom de catalogue devient la forme canonique."""
        for graphie in ('vitesse', 'data_vitesse'):
            ref = sources.load(self.trip, streams=[graphie])
            self.assertEqual(list(ref.names), ['vitesse'], graphie)

    def test_un_flux_inconnu_est_toujours_refuse(self):
        with self.assertRaises(ValueError):
            sources.load(self.trip, streams=['jamais_vu'])

    def test_la_FAMILLE_est_portee_comme_DONNEE_pas_comme_commentaire(self):
        """⚠ Le test de la correction du 2026-08-24 : la famille vivait dans `comments`."""
        from wama.common.catalog.data_types import DataType
        ref = sources.load(self.trip)
        self.assertEqual(ref.get('vitesse').meta.data_type, DataType.TIMESERIES)
        self.assertEqual(ref.get('freinage').meta.data_type, DataType.EVENTS)
        self.assertEqual(ref.get('0_15').meta.data_type, DataType.SEGMENTS)

    def test_le_pont_distingue_desormais_DONNEES_et_EVENEMENTS(self):
        # Structurellement identiques (des instants + des colonnes) : seule la famille déclarée
        # les sépare. C'est exactement ce que le pont ne savait pas faire.
        from wama.common.catalog.data_types import DataType

        from wama_data.frames import frame_from_referential
        ref = sources.load(self.trip)
        self.assertEqual(frame_from_referential(ref, 'vitesse').data_type, DataType.TIMESERIES)
        self.assertEqual(frame_from_referential(ref, 'freinage').data_type, DataType.EVENTS)

    def test_une_situation_porte_ses_DEUX_bornes(self):
        ref = sources.load(self.trip)
        s = ref.get('0_15')
        self.assertTrue(s.is_segments)
        self.assertEqual(s.containing(2.0), [0])

    def test_le_lookup_suit_la_famille(self):
        from wama_data.core.temporal import NEAREST, PREVIOUS
        ref = sources.load(self.trip)
        self.assertEqual(ref.get('vitesse').meta.default_lookup, NEAREST)
        self.assertEqual(ref.get('freinage').meta.default_lookup, PREVIOUS)

    def test_les_valeurs_sont_lisibles(self):
        ref = sources.load(self.trip, streams=['data_vitesse'])
        ligne = ref.get('vitesse').rows(2, 3)[0]
        self.assertEqual(ligne['value'], 20.0)

    def test_frequence_non_numerique_ne_casse_PAS_le_flux(self):
        # Mesuré sur la base réelle : `frequency` vaut '' pour les flux dérivés, et `float('')`
        # levait, rendant le flux entier illisible.
        ref = sources.load(self.trip)
        self.assertIsNone(ref.get('freinage').meta.fs)
        self.assertEqual(ref.get('vitesse').meta.fs, 10.0)


@unittest.skipUnless(REAL_BASE.exists(), absence_reason())
class BaseReelleTest(unittest.TestCase):
    def test_reconnaissance_par_le_CONTENU(self):
        r = sources.reader_for(REAL_BASE)
        self.assertEqual(r.format, "trip")

    def test_probe_n_ouvre_pas_les_donnees(self):
        info = sources.probe(REAL_BASE)
        self.assertGreater(len(info.streams), 20)
        self.assertTrue(info.media, "les médias liés et leur offset doivent être inventoriés")
        self.assertIn("recording_start_time", info.attributes)

    def test_semantique_derivee_de_la_famille(self):
        ref = sources.load(REAL_BASE,
                           streams=["data_BIOPAC_MP150", "event_CADISP", "situation_0_15"])
        self.assertEqual(ref.get("BIOPAC_MP150").meta.default_lookup, "nearest")
        # Un événement et un segment valent jusqu'au suivant.
        self.assertEqual(ref.get("CADISP").meta.default_lookup, "previous")
        self.assertEqual(ref.get("0_15").meta.default_lookup, "previous")

    def test_is_base_distingue_acquis_et_derive(self):
        ref = sources.load(REAL_BASE,
                           streams=["data_BIOPAC_MP150", "data_ECG_processed"])
        self.assertTrue(ref.get("BIOPAC_MP150").meta.is_base)
        self.assertFalse(ref.get("ECG_processed").meta.is_base)

    def test_lecture_paresseuse(self):
        ref = sources.load(REAL_BASE, streams=["data_BIOPAC_MP150"])
        s = ref.get("BIOPAC_MP150")
        self.assertGreater(len(s), 1_000_000)
        self.assertEqual(len(s.rows(1000, 1005)), 5)   # 5 lignes, pas 2 millions

    def test_segments_portent_leurs_deux_bornes(self):
        ref = sources.load(REAL_BASE, streams=["situation_0_15"])
        s = ref.get("0_15")
        self.assertTrue(s.is_segments)
        self.assertAlmostEqual(s.duration_at(0), 15.0, places=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
