"""Confinement des chemins sous MEDIA_ROOT — LA brique, et le gardien qui interdit d'en réécrire une.

Née le 2026-09-05 (`MEDIA_STORAGE_TIERING §8.6` D1-D3). Avant elle, 17 sites du dépôt
contrôlaient chacun à leur façon qu'un chemin reçu de l'utilisateur restait sous MEDIA_ROOT,
et deux familles étaient FAUSSES :
  - `Path(MEDIA_ROOT) / server_path` sans `resolve()` ni contrôle (synthesizer) — un `..`
    lisait n'importe quel fichier du serveur ;
  - `str(abs).startswith(str(root))` — un dossier FRÈRE dont le nom commence pareil
    (`media_backup/` à côté de `media/`) passait.
Ces tests fixent le contrat de la brique ET balaient le dépôt : l'idiome par préfixe ne
doit plus réapparaître (même famille que `tests_downloads`, gardien des Content-Disposition).
"""
import re
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.utils.media_paths import OutsideMediaRoot, resolve_under_media_root

RACINE_DEPOT = Path(__file__).resolve().parents[3]


class ResolveUnderMediaRootTest(SimpleTestCase):

    def setUp(self):
        # Un MEDIA_ROOT jetable ET un dossier FRÈRE au nom préfixé : c'est lui qui distingue
        # une frontière de chemin d'une comparaison de chaînes.
        self._tmp = tempfile.TemporaryDirectory(prefix='wama_mr_')
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / 'media'
        self.frere = base / 'media_backup'
        (self.root / 'app' / '1' / 'input').mkdir(parents=True)
        self.frere.mkdir()
        (self.root / 'app' / '1' / 'input' / 'a.txt').write_text('a')
        (self.frere / 'secret.txt').write_text('s')
        (base / 'hors.txt').write_text('h')
        self._ovr = override_settings(MEDIA_ROOT=str(self.root))
        self._ovr.enable()
        self.addCleanup(self._ovr.disable)

    def test_un_chemin_relatif_se_resout_sous_la_racine(self):
        abs_path, rel = resolve_under_media_root('app/1/input/a.txt')
        self.assertEqual(abs_path, (self.root / 'app/1/input/a.txt').resolve())
        self.assertEqual(rel, 'app/1/input/a.txt')

    def test_un_chemin_absolu_sous_la_racine_est_accepte(self):
        abs_path, rel = resolve_under_media_root(self.root / 'app/1/input/a.txt')
        self.assertEqual(rel, 'app/1/input/a.txt')

    def test_la_traversee_par_point_point_est_refusee(self):
        with self.assertRaises(OutsideMediaRoot):
            resolve_under_media_root('app/1/input/../../../../hors.txt')

    def test_le_dossier_frere_au_nom_prefixe_est_refuse(self):
        """Le cas que `startswith(str(root))` laissait passer : `media_backup/` commence
        par `media`."""
        with self.assertRaises(OutsideMediaRoot):
            resolve_under_media_root(self.frere / 'secret.txt')

    def test_un_absolu_etranger_est_refuse(self):
        with self.assertRaises(OutsideMediaRoot):
            resolve_under_media_root(Path(self._tmp.name) / 'hors.txt')

    def test_le_fichier_absent_leve_FileNotFoundError_sauf_si_on_ne_l_exige_pas(self):
        with self.assertRaises(FileNotFoundError):
            resolve_under_media_root('app/1/input/absent.txt')
        abs_path, rel = resolve_under_media_root('app/1/input/absent.txt', must_exist=False)
        self.assertEqual(rel, 'app/1/input/absent.txt')

    def test_le_chemin_rendu_est_posix_quelle_que_soit_la_plateforme(self):
        # Un `Path` natif (séparateur de l'OS) → le relatif rendu est TOUJOURS posix : c'est
        # lui qui va dans `FileField.name`. ⚠ Ne pas tester avec une chaîne à `\` : sous
        # Linux c'est un caractère de nom valide, et le test mentirait sur une plateforme.
        _abs, rel = resolve_under_media_root(Path('app', '1', 'input', 'a.txt'))
        self.assertEqual(rel, 'app/1/input/a.txt')


class AucunConfinementReecritTest(SimpleTestCase):
    """Gardien : l'idiome `startswith(str(<racine>))` ne doit plus exister dans wama/.

    Un contrôle recopié est un contrôle qui divergera — c'est exactement ce qui s'est
    passé 17 fois. La seule mention tolérée est celle qui EXPLIQUE l'interdiction
    (docstring de `tool_api._resolve_user_path`).
    """

    IDIOME = re.compile(r"startswith\(str\((media_root|racine|Path\(settings\.MEDIA_ROOT\))")
    TOLERE = {('wama/tool_api.py', 'recopiait son')}

    def test_aucun_site_ne_confine_par_prefixe_de_chaine(self):
        from wama.common.sandbox import LABEL_RE
        fautifs = []
        for py in (RACINE_DEPOT / 'wama').rglob('*.py'):
            # Les JUMELLES (`wama/<app>_NN/`, gitignorées) sont des copies-témoins régénérées
            # à la demande : les balayer mesurerait l'ARBRE, pas la logique. Vécu au premier
            # run — `converter_01/views.py` portait l'idiome de sa génération d'avant.
            if 'migrations' in py.parts or any(LABEL_RE.match(p) for p in py.parts):
                continue
            for no, ligne in enumerate(py.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                if self.IDIOME.search(ligne):
                    rel = py.relative_to(RACINE_DEPOT).as_posix()
                    if any(rel == f and marque in ligne for f, marque in self.TOLERE):
                        continue
                    fautifs.append(f'{rel}:{no}')
        self.assertEqual(fautifs, [],
                         'confinement réécrit par préfixe de chaîne — passer par '
                         '`media_paths.resolve_under_media_root` : ' + ', '.join(fautifs))


class FormeDuCheminEnUnSeulEndroitTest(SimpleTestCase):
    """Aucun site ne fabrique plus `<app>/<user>/<sous-dossier>` à la main.

    C'est le PRÉALABLE au domicile unique par utilisateur (demande Fabien 2026-09-11 : tous les
    fichiers importés sous `users/<u>/`, condition d'un chiffrement par utilisateur). Mesuré
    avant portage : **61 littéraux** répartis sur 4 fichiers, dont une table déclarative de 43
    entrées dans l'arbre du gestionnaire de fichiers.

    Pourquoi un test et pas une intention : un littéral oublié ne casse RIEN au moment du
    déplacement. Il devient un dossier vide dans l'arbre, une preview morte, ou un import qui
    écrit encore à l'ancien endroit — et aucune erreur ne le dit. C'est exactement la famille
    « garde muette » que ce dépôt traque.
    """

    #: Les fichiers qui portaient les 61 littéraux. On les tient explicitement plutôt que de
    #: balayer tout `wama/` : un balayage large attraperait des chaînes de tests et de
    #: migrations, et un test qui crie à tort finit par être ignoré.
    FICHIERS = (
        'wama/filemanager/views.py',
        'wama/tool_api.py',
        'wama/anonymizer/views.py',
        'wama/converter/views.py',
    )

    #: `users/<u>/…` est EXCLU : le temp de l'utilisateur est déjà chez lui, c'est la forme
    #: CIBLE, pas celle qu'on pourchasse.
    MOTIF = re.compile(r"""f['"](?!users/)[a-z_]+/\{user(?:_id|\.id)\}/(?:input|output)""")

    #: ⚠ SECOND MOTIF, ajouté le 2026-09-12 — parce que le premier a laissé passer le site qui
    #: a réellement cassé. Il exigeait un nom d'app LITTÉRAL (`converter/{user_id}/…`) suivi
    #: d'un sous-dossier ; `_allowed_app_prefixes` du gestionnaire de fichiers, lui, boucle sur
    #: le catalogue et compose `f'{app}/{user_id}/'` — nom VARIABLE, et une PAIRE, pas un
    #: triplet. La garde ne l'a jamais vu, et un préfixe d'autorisation resté à l'ancien
    #: domicile n'aurait rien cassé bruyamment : il aurait refusé les fichiers, en affichant
    #: « aperçu non disponible ».
    #: *Une garde écrite sur la forme COMPLÈTE d'un chemin est aveugle à ses PRÉFIXES.*
    MOTIF_VARIABLE = re.compile(r"""f['"]\{(?:app|app_name|app_label|label)\}/\{user(?:_id|\.id)\}/""")

    #: Les lignes où l'ancienne forme est VOULUE, avec la raison. Une tolérance sans raison
    #: écrite redevient un trou au premier relecteur.
    TOLERE_ANCIENNE_FORME = (
        ('wama/filemanager/views.py', 'arbre historique — orphelins non migrés'),
    )

    def _src(self, chemin):
        from pathlib import Path
        import wama
        return (Path(wama.__file__).parent.parent / chemin).read_text(encoding='utf-8')

    def test_aucun_litteral_de_chemin_d_app_ne_subsiste(self):
        fautifs = {}
        for f in self.FICHIERS:
            trouves = self.MOTIF.findall(self._src(f))
            if trouves:
                fautifs[f] = len(trouves)
        self.assertEqual({}, fautifs,
                         'des chemins d’app sont encore écrits à la main — ils resteront à '
                         f'l’ancien endroit le jour du déplacement, en silence : {fautifs}')

    def test_aucun_PREFIXE_d_app_a_nom_variable_ne_subsiste(self):
        """Le trou que la garde ci-dessus a laissé passer — cf. `MOTIF_VARIABLE`.

        Une ligne tolérée doit porter sa raison EN COMMENTAIRE sur place ; ici on vérifie qu'il
        n'en reste pas d'autre que celle-là.
        """
        fautifs = []
        for f in self.FICHIERS:
            tolerees = sum(1 for fic, _ in self.TOLERE_ANCIENNE_FORME if fic == f)
            trouves = self.MOTIF_VARIABLE.findall(self._src(f))
            if len(trouves) > tolerees:
                fautifs.append(f'{f} : {len(trouves)} trouvé(s), {tolerees} toléré(s)')
        self.assertEqual([], fautifs,
                         'un PRÉFIXE de dossier d’app est composé à la main avec un nom d’app '
                         'variable — il pointera vers l’ancien domicile en silence : '
                         + ', '.join(fautifs))

    def test_la_brique_rend_le_DOMICILE_UNIQUE_de_l_utilisateur(self):
        """La bascule est faite (2026-09-12) : `users/<uid>/<app>/<sub>`.

        ⚠ Ce test affirmait l'inverse jusqu'au 2026-09-11 — il gardait la forme HISTORIQUE, et
        c'était juste : P2a centralisait les 61 littéraux à forme CONSTANTE, précisément pour
        que le déplacement du parc (P2b) soit débogable. Les deux gestes sont maintenant faits,
        dans cet ordre, et c'est l'ordre qui a permis de distinguer « un littéral oublié » de
        « un rename raté ».

        Ce que ce test garde désormais : l'utilisateur d'abord. Un chemin qui recommencerait
        par le nom de l'app redisperserait ses octets dans 11 arbres, et le chiffrement par
        utilisateur demandé par Fabien n'aurait plus d'objet.
        """
        from wama.common.utils.media_paths import app_media_dir, get_relative_media_path
        self.assertEqual('users/7/anonymizer/input', app_media_dir('anonymizer', 7, 'input'))
        self.assertEqual('users/42/imager/output', app_media_dir('imager', '42', 'output'))
        self.assertEqual('users/3/reader/input/x.pdf',
                         get_relative_media_path('reader', 3, 'input', 'x.pdf'))

    def test_tout_chemin_media_d_app_commence_par_le_domicile_de_l_utilisateur(self):
        """L'INVARIANT, plutôt que trois exemples : c'est lui que le chiffrement suppose.

        Une app ajoutée demain le satisfait sans qu'on ait à ajouter sa ligne ici — c'est la
        différence entre une garde et une liste.
        """
        from django.apps import apps as django_apps
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.media_paths import app_media_dir
        # Le CATALOGUE (jumelles comprises) + les apps du Lab installées — jamais une liste
        # (la docstring le promettait, le corps nommait cinq apps ; relevé par Fabien le 19/09).
        labo = [c.label for c in django_apps.get_app_configs() if c.name.startswith('wama_lab.')]
        toutes = sorted(set(APP_CATALOG) | set(labo))
        self.assertGreaterEqual(len(toutes), 10, 'parcours vacueux')
        for app in toutes:
            for sub in ('input', 'output'):
                self.assertTrue(app_media_dir(app, 5, sub).startswith('users/5/'),
                                f"{app}/{sub} sort du domicile de l'utilisateur")

    def test_get_relative_media_path_DERIVE_de_la_brique(self):
        """Deux fonctions qui composent le même chemin divergeraient au premier changement."""
        from wama.common.utils.media_paths import app_media_dir, get_relative_media_path
        for app, uid, sub in (('describer', 1, 'input'), ('enhancer', 9, 'output')):
            self.assertTrue(
                get_relative_media_path(app, uid, sub, 'f.bin').startswith(
                    app_media_dir(app, uid, sub) + '/'))

    def test_le_temp_utilisateur_n_est_PAS_touche(self):
        """Il est déjà à sa place cible : le porter le ferait passer par une brique d'APP,
        ce qu'il n'est pas. Lu là où il se DÉCLARE depuis le 2026-11-16 — la première racine de
        l'arbre du gestionnaire (`user_files.search_roots`, que lisent les outils de l'assistant) ;
        ce test cherchait un littéral de `tool_api.py` retiré le 2026-11-16 (`6857eca19`), et
        rougissait depuis (relevé le 2026-11-26)."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.services import user_files
        with mock.patch('wama.filemanager.models.MountedFolder.objects') as mounts:
            mounts.filter.return_value.order_by.return_value = []
            first = user_files.search_roots(SimpleNamespace(id=7))[0]
        self.assertEqual(f'users/7/{user_files.TEMP_FOLDER}', first['path'])
        self.assertEqual('temp', user_files.TEMP_FOLDER)


class ChaqueChampFichierEcritAuDomicileTest(TestCase):
    """DÉRIVÉ des modèles, pas d'une liste : où chaque `FileField` écrirait-il aujourd'hui ?

    ⚠ La garde d'à côté atteste que `app_media_dir` rend la bonne forme. Elle ne dit RIEN d'un
    champ qui ne passerait pas par elle — or c'est exactement ce qui s'est produit le
    2026-09-12 : `get_app_media_url` composait sa chaîne à la main et a survécu au portage des
    61 littéraux parce qu'elle EST une brique, et qu'on ne cherchait que des littéraux d'app.
    Après la bascule elle aurait été seule à pointer vers l'ancien domicile — des aperçus
    morts, sans une erreur.

    Ce test interroge donc les CHAMPS : pour chacun, on demande à son `upload_to` le chemin
    qu'il produirait. Un champ câblé autrement se signale ici, y compris celui qu'on ajoutera
    demain sans penser à ce fichier.
    """

    #: Champs qui n'écrivent PAS dans un dossier d'app — ils ont leur propre domicile, et le
    #: leur est déjà sous `users/` ou hors périmètre assumé (médiathèque, montages).
    HORS_PERIMETRE = ('media_library', 'filemanager')

    def test_aucun_champ_n_ecrit_hors_du_domicile_de_l_utilisateur(self):
        from django.apps import apps as django_apps
        from django.db import models as dj

        fautifs, muets = [], []
        for modele in django_apps.get_models():
            if modele._meta.app_label in self.HORS_PERIMETRE:
                continue
            for champ in modele._meta.get_fields():
                if not isinstance(champ, dj.FileField):
                    continue
                upload_to = getattr(champ, 'upload_to', None)
                if not callable(upload_to):
                    continue          # chaîne fixe ou vide : hors de ce contrat
                nom = f'{modele._meta.app_label}.{modele.__name__}.{champ.name}'
                chemin = self._chemin_simule(modele, upload_to)
                if chemin is None:
                    muets.append(nom)
                elif not chemin.startswith('users/7/'):
                    fautifs.append(f'{nom} → {chemin}')

        self.assertEqual([], fautifs,
                         'des champs fichier écrivent HORS du domicile de l’utilisateur — '
                         'leurs octets échapperont au chiffrement par utilisateur : '
                         + ', '.join(fautifs))
        # ⚠ Un champ qu'on ne sait pas simuler n'est PAS un champ conforme : c'est un champ
        # NON MESURÉ. Le sauter en silence est exactement ce qui a laissé `cam_upload_path`
        # écrire dans l'ancien arbre pendant que tout le reste basculait. On borne donc la
        # liste des muets : elle peut RÉTRÉCIR, jamais grandir sans qu'on le décide.
        self.assertLessEqual(
            len(muets), self.MUETS_ASSUMES,
            f'{len(muets)} champ(s) fichier NON MESURÉS (contrat : ≤ {self.MUETS_ASSUMES}) — '
            'leur `upload_to` dépend d’un état que ce test ne sait pas construire, donc '
            'personne ne vérifie où ils écrivent : ' + ', '.join(sorted(muets)))

    #: Champs dont l'`upload_to` demande un état qu'on ne fabrique pas ici (relation absente).
    #: Mesuré le 2026-09-12 : les 2 de `face_analyzer`. Ce nombre est un PLAFOND, pas un
    #: objectif — le faire monter, c'est cesser de mesurer un champ de plus.
    #: 0 depuis le 2026-11-08 : ces deux muets écrivaient bien HORS du domicile, et `/media/`
    #: gardé les refusait à leur propriétaire. Ils lisent désormais `user_id`, donc se mesurent.
    MUETS_ASSUMES = 0

    @staticmethod
    def _chemin_simule(modele, upload_to):
        """Chemin que ce champ produirait pour l'utilisateur 7, ou `None` si non simulable.

        ⚠ Deux façons de porter son utilisateur, et la seconde est celle qui manquait :
        directement (`user`) ou par une RELATION (`cam_analyzer.CameraView.session.user`).
        Ne connaître que la première revenait à ne pas mesurer le seul champ que le pré-vol
        de migration avait justement signalé.
        """
        from django.contrib.auth import get_user_model

        champs = {f.name: f for f in modele._meta.get_fields()}
        if 'user' in champs:
            instance = modele(user_id=7)
        elif 'session' in champs and getattr(champs['session'], 'related_model', None):
            # ⚠ Un `Mock` est REFUSÉ par Django sur une clé étrangère (« must be a
            # AnalysisSession instance ») : on monte de vrais objets NON SAUVEGARDÉS, ce qui
            # suffit à `instance.session.user.id` sans toucher la base.
            intermediaire = champs['session'].related_model()
            intermediaire.user = get_user_model()(id=7)
            instance = modele()
            instance.session = intermediaire
        else:
            return None
        try:
            return upload_to(instance, 'fichier.bin').replace('\\', '/')
        except Exception:
            return None


class AucuneEcritureNeRecomposeUnCheminDAppTest(SimpleTestCase):
    """Aucune TÂCHE ni VUE ne recompose `MEDIA_ROOT / <app> / <uid> / …` à la main.

    ⚠ CETTE GARDE EXISTE PARCE QUE LES DEUX AUTRES ÉTAIENT AVEUGLES ICI, et le trou était
    large : **16 sites** — imager ×2, imager_01 ×2, cam_analyzer ×4, face_analyzer ×2,
    avatarizer ×2, composer ×2, tool_api ×1 — composaient leur dossier de SORTIE à la main.
    Ils ne cassaient rien : ils écrivaient simplement les prochaines sorties dans l'ANCIEN
    arbre, pendant que le parc entier venait d'être déplacé. Les arbres d'app se seraient
    remplis à nouveau, en silence.

    Pourquoi les autres gardes ne les voyaient pas, et c'est la leçon :
      * `FormeDuCheminEnUnSeulEndroitTest` ne balaie que **4 fichiers** (ceux qui portaient les
        61 littéraux de P2a) — *une garde qui liste ses fichiers ne protège que ceux-là* ;
      * `ChaqueChampFichierEcritAuDomicileTest` interroge les `upload_to` des modèles — or une
        tâche Celery qui écrit un fichier ne passe par aucun `upload_to`.

    *Un fichier arrive sur le disque par DEUX routes — le champ de modèle et l'écriture directe.
    Garder la première seule laisse l'autre grande ouverte.*
    """

    @staticmethod
    def _idiome():
        """`MEDIA_ROOT`, puis un nom d'app en dur, puis une expression d'utilisateur.

        Les noms viennent du CATALOGUE (jumelles comprises) et des apps du Lab installées —
        jamais d'une liste écrite ici : douze noms y étaient figés, une app ajoutée demain
        aurait échappé à la garde (relevé par Fabien le 19/09). Les plus longs d'abord, pour
        qu'une alternance ne s'arrête pas sur un préfixe."""
        from django.apps import apps as django_apps
        from wama.common.app_registry import APP_CATALOG
        labo = [c.label for c in django_apps.get_app_configs() if c.name.startswith('wama_lab.')]
        noms = sorted(set(APP_CATALOG) | set(labo), key=lambda n: (-len(n), n))
        return re.compile(
            rf"MEDIA_ROOT.{{0,40}}['\"]({'|'.join(map(re.escape, noms))})(_\d+)?['\"]"
            rf".{{0,60}}(user|str\(user)")

    #: Les dossiers d'APPLICATION (galerie, voix) n'ont pas d'utilisateur : l'idiome ne les
    #: attrape pas, et c'est voulu — ils n'ont rien à faire dans un domicile.
    def test_aucune_tache_ni_vue_ne_compose_de_chemin_par_utilisateur(self):
        from wama.common.sandbox import LABEL_RE

        idiome = self._idiome()
        fautifs = []
        for racine in ('wama', 'wama_lab'):
            for py in (RACINE_DEPOT / racine).rglob('*.py'):
                rel = py.relative_to(RACINE_DEPOT).as_posix()
                if ('migrations' in py.parts or py.name.startswith(('tests_', 'test_'))
                        or py.name in ('media_paths.py', 'migrate_media_to_user_home.py')
                        # Jumelles de bac à sable : gitignorées, régénérées — on mesurerait
                        # l'ARBRE et non la logique (même exclusion que la garde voisine).
                        or any(LABEL_RE.match(p) for p in py.parts)):
                    continue
                for no, ligne in enumerate(
                        py.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                    if idiome.search(ligne) and 'app_media_dir' not in ligne:
                        fautifs.append(f'{rel}:{no}')
        self.assertEqual([], fautifs,
                         'un chemin média par utilisateur est composé à la main — il écrira '
                         'dans l’ANCIEN arbre pendant que tout le reste est au domicile, et '
                         'rien ne le signalera : ' + ', '.join(fautifs))

    # ── La troisième route, ajoutée le 2026-09-22 ──────────────────────────────────────────
    #
    # ⚠ CETTE MÉTHODE EXISTE PARCE QUE L'IDIOME CI-DESSUS EXIGE `MEDIA_ROOT` SUR LA LIGNE, et que
    # huit sites passaient à côté sans jamais le nommer : le NOM enregistré en base
    # (`session.output_file.name = f'face_analyzer/{user_id}/…'`), le nom passé au stockage
    # (`_store_output(e, local, f'enhancer/{e.user_id}/…')`), le dossier relatif rangé dans
    # `'output_file'` (converter), et le PRÉFIXE de propriété (`startswith(f'converter/{uid}/')`).
    # Mesuré le jour même : converter ×2, enhancer ×2, face_analyzer ×2, le GÉNÉRATEUR ×2 (qui les
    # réémettait dans chaque app générée) — et 13 lignes du détecteur de changements du
    # gestionnaire de fichiers, restées à l'ancien domicile. Aucun ne cassait : le converter recréait
    # `media/converter/` à chaque conversion, et sa règle de suppression, restée à l'ancien
    # préfixe, laissait les sorties migrées sur le disque pour toujours.
    #
    # *Un fichier arrive au disque par TROIS routes — le champ de modèle, l'écriture directe, et le
    # NOM qu'on enregistre ou qu'on compare. Les deux gardes précédentes couvraient les deux
    # premières.* Celle-ci ne cherche pas un idiome d'écriture : elle cherche la FORME elle-même,
    # un nom d'app en tête d'une f-string suivi d'une expression (`f'<app>/{…}/'`) — ce qui ne
    # dépend plus de la façon dont la chaîne est ensuite employée.

    #: Fichier → (nombre de LIGNES tolérées, raison). Un budget, pas une exemption de fichier :
    #: une ligne de plus dans le même fichier fait échouer le test.
    #: ⚠ VIDE, et c'est une correction : le premier jet tolérait ici 13 lignes du gestionnaire de
    #: fichiers sous la raison « arbre historique » — recopiée de la garde voisine SANS lire les
    #: lignes. Elles étaient toutes dans `api_tree_mtime`, le détecteur de changements : une seconde
    #: liste de l'arbre restée à l'ancien domicile, qui ne voyait plus aucune sortie d'app. La
    #: tolérance de la garde voisine vise UNE autre ligne (`_allowed_app_prefixes`, l'accès aux
    #: orphelins). *Une raison recopiée n'est pas une raison : elle couvrait un défaut.*
    TOLERATED_COMPOSED = {}

    @staticmethod
    def _is_code(line):
        """Une ligne de COMMENTAIRE qui cite l'ancienne forme est de l'histoire, pas du code : le
        dépôt date ses correctifs en citant ce qu'ils remplacent, et c'est voulu. Mesuré le jour
        même : sans ce filtre, les deux commentaires qui racontent le correctif le faisaient
        échouer."""
        return not line.lstrip().startswith('#')

    @staticmethod
    def _composed_form():
        from django.apps import apps as django_apps
        from wama.common.app_registry import APP_CATALOG
        lab = [c.label for c in django_apps.get_app_configs() if c.name.startswith('wama_lab.')]
        names = sorted(set(APP_CATALOG) | set(lab), key=lambda n: (-len(n), n))
        alternation = '|'.join(map(re.escape, names))
        return re.compile(rf"""f['"]({alternation})(_\d+)?/\{{[^}}]*\}}/""")

    def test_no_recorded_name_nor_prefix_recomposes_an_app_path(self):
        from wama.common.sandbox import LABEL_RE

        form = self._composed_form()
        by_file = {}
        for root in ('wama', 'wama_lab', 'wama_data'):
            for py in (RACINE_DEPOT / root).rglob('*.py'):
                rel = py.relative_to(RACINE_DEPOT).as_posix()
                if ('migrations' in py.parts or py.name.startswith(('tests_', 'test_'))
                        or py.name in ('tests.py', 'media_paths.py',
                                       'migrate_media_to_user_home.py')
                        or any(LABEL_RE.match(p) for p in py.parts)):
                    continue
                lines = [no for no, line in enumerate(
                    py.read_text(encoding='utf-8', errors='replace').splitlines(), 1)
                    if self._is_code(line) and form.search(line)]
                if lines:
                    by_file[rel] = lines

        offenders = []
        for rel, lines in sorted(by_file.items()):
            budget = self.TOLERATED_COMPOSED.get(rel, (0, ''))[0]
            if len(lines) > budget:
                offenders.append(f'{rel}:{",".join(map(str, lines))} '
                               f'({len(lines)} ligne(s), {budget} tolérée(s))')
        self.assertEqual([], offenders,
                         'un chemin d’app est composé à la main — nom enregistré, nom de '
                         'stockage ou préfixe de propriété. Il désignera l’ANCIEN domicile, et '
                         'rien ne le signalera : passer par `app_media_dir`. ' + ' ; '.join(offenders))

    def test_the_composed_path_budget_has_no_slack(self):
        """Un budget qui garde de la marge est une autorisation d'en ajouter : s'il descend, on
        le baisse ici dans le même geste (même règle que `tests_identifier_language`)."""
        form = self._composed_form()
        for rel, (budget, _reason) in self.TOLERATED_COMPOSED.items():
            n = sum(1 for line in (RACINE_DEPOT / rel).read_text(encoding='utf-8').splitlines()
                    if self._is_code(line) and form.search(line))
            self.assertEqual(budget, n, f'{rel} : budget {budget}, mesuré {n} — le recaler')


class FixedUploadToOnOwnedModelsTest(SimpleTestCase):
    """Un modèle qui a un PROPRIÉTAIRE ne range pas ses fichiers à un emplacement FIXE.

    Né le 2026-09-22 (`MEDIA_STORAGE_TIERING §8.6` D19). `ChaqueChampFichierEcritAuDomicileTest`
    saute les `upload_to` en chaîne fixe (« hors de ce contrat ») ; or une chaîne fixe ne peut PAS
    porter l'identifiant de l'utilisateur : sur un modèle qui a un propriétaire, elle range ses
    octets hors de chez lui — hors du chiffrement par utilisateur, hors de sa rétention.
    Un modèle SANS propriétaire (`SystemAsset`) y a droit : c'est une ressource d'application.

    ⚠ Le propriétaire se reconnaît à TOUTE clé étrangère vers l'utilisateur, pas au seul nom
    `user` : la première mesure ne cherchait que `user`/`session` et avait déclaré `VoicePreset`
    « sans propriétaire » — il en a un, `created_by`.
    """

    #: Budget qui ne peut que DESCENDRE (le test échoue aussi s'il garde de la marge).
    #: 0 depuis le 2026-09-22 : le seul cas, `synthesizer.VoicePreset.reference_audio`
    #: (`synthesizer/presets/`), a été RETIRÉ avec son modèle — code mort (0 ligne en base,
    #: 0 appelant, la synthèse ne le lisait jamais), décision de Fabien. Le contrat garde tout
    #: nouveau modèle.
    BUDGET = 0

    @staticmethod
    def _offenders():
        from django.apps import apps as django_apps
        from django.contrib.auth import get_user_model
        from django.db import models as dj
        user_model = get_user_model()
        found = []
        for model in django_apps.get_models():
            owned = any(isinstance(f, dj.ForeignKey) and f.related_model is user_model
                        for f in model._meta.concrete_fields)
            for field in model._meta.concrete_fields:
                if owned and isinstance(field, dj.FileField) and not callable(field.upload_to):
                    found.append(f'{model._meta.label}.{field.name} → {field.upload_to!r}')
        return found

    def test_no_owned_model_stores_files_at_a_fixed_location(self):
        offenders = self._offenders()
        self.assertLessEqual(len(offenders), self.BUDGET,
                             'un modèle à PROPRIÉTAIRE range ses fichiers à un emplacement fixe, '
                             'hors du domicile de l’utilisateur : ' + ' ; '.join(offenders))

    def test_the_fixed_location_budget_has_no_slack(self):
        self.assertEqual(self.BUDGET, len(self._offenders()),
                         'budget à recaler : une correction a été faite, le baisser ici')


class PostedTextReadsTheRoleItIsAskedForTest(SimpleTestCase):
    """`media_paths.posted_text(role=…)` (2026-11-26, `INPUT_MODEL_MATCHING §6.13`) : a card that
    carries a CONSIGNE (`prompt`, role `prompt`) and a CONTENT (`work_text`, role `travail`) reads
    each by its role — the role is read from the vocabulary, never written in a view. Without a
    role, the first text posted (the form of a card with a single text port, unchanged)."""

    CARD_PORTS = [{'id': 'prompt', 'group': 'prompt'}, {'id': 'work_text', 'group': 'travail'}]

    def _read(self, data, *legacy, role=None, ports=None):
        from unittest import mock

        from django.test import RequestFactory

        from wama.common.utils.media_paths import posted_text
        request = RequestFactory().post('/', data)
        ports = self.CARD_PORTS if ports is None else ports
        with mock.patch('wama.common.app_registry.studio_node_ports', return_value={'inputs': ports}), \
                mock.patch('wama.common.app_registry.ports_for_domain', side_effect=lambda a, d, p: p):
            return posted_text(request, 'any_app', *legacy, role=role)

    def test_each_role_reads_its_own_text_when_both_are_posted(self):
        data = {'prompt': 'une voix grave', 'work_text': 'Bonjour à tous.'}
        self.assertEqual('une voix grave', self._read(data, role='prompt'))
        self.assertEqual('Bonjour à tous.', self._read(data, role='travail'))

    def test_the_content_is_never_taken_from_the_consigne(self):
        self.assertEqual('', self._read({'prompt': 'une voix grave'}, role='travail'))
        self.assertEqual('', self._read({'work_text': 'Bonjour.'}, role='prompt'))

    def test_without_a_role_the_first_text_posted_is_read_as_before(self):
        self.assertEqual('une voix grave',
                         self._read({'prompt': 'une voix grave', 'work_text': 'Bonjour.'}))
        self.assertEqual('Bonjour.', self._read({'work_text': 'Bonjour.'}))

    def test_a_historical_name_answers_for_the_role_asked(self):
        self.assertEqual('Bonjour.', self._read({'text_content': 'Bonjour.'}, 'text_content',
                                                role='travail'))

    def test_the_vocabulary_answers_when_the_card_names_no_text_port(self):
        self.assertEqual('Bonjour.', self._read({'work_text': 'Bonjour.'}, role='travail', ports=[]))
        self.assertEqual('', self._read({'work_text': 'Bonjour.'}, role='prompt', ports=[]))
