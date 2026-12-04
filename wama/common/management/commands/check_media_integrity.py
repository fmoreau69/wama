"""Audit MESURÉ de `media/` — les fichiers sont-ils à leur place, et rien n'a-t-il survécu ?

    python manage.py check_media_integrity

POURQUOI CE N'EST PAS UN MANIFESTE (décision 2026-08-25)
    Un manifeste décrit ce qui se RECONSTRUIT depuis une déclaration, et `manifests/` est
    versionné — or `media/` porte des données personnelles de labo SHS. Un `manifest_export
    --check` serait de plus périmé au moindre dépôt de fichier, et un contrôle toujours rouge
    ne protège plus rien. Ce qu'il fallait est un audit, dans la famille de `check_docs` /
    `license_audit` / `check_app_conformity`.

⚠⚠ MÉTHODE : DEUX SIGNAUX INDÉPENDANTS, JAMAIS LE NOM SEUL.
    Mesuré le 2026-08-25, et les deux erreurs sont symétriques :
      - « orphelin » seul désignait 3447 fichiers sur 3779, dont l'immense majorité sont de
        vraies sorties de workers (elles ne passent pas par un `FileField`) ;
      - le nom seul aurait emporté `synthesizer/5/input/test_synthesizer.txt`, dépôt manuel
        d'une utilisatrice réelle.
    Un fichier n'est donc « résidu de test » que si son nom vient d'un producteur de test
    IDENTIFIÉ DANS LE CODE **et** qu'aucune ligne de base ne le référence.

⚠ Le suffixe de dé-collision de Django existe sous DEUX formes dans ce dépôt — 7 alphanum
  (`reference_6P3kGCJ.wav`) et 8 hex (`test_0_c5e24b5d.txt`) — et il peut s'EMPILER.
  N'en reconnaître qu'une laissait 476 fichiers hors du compte (mesuré).
"""
import os
import re
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

#: Suffixe de dé-collision de Django, empilable. Cf. avertissement de l'en-tête.
_DJ = r'(_[A-Za-z0-9]{7,8})*'

#: Producteurs de fichiers de test — chaque motif CITE SA SOURCE. Ne rien ajouter ici sans
#: avoir trouvé la ligne de code qui écrit le fichier : c'est ce lien qui fait la preuve.
PRODUCTEURS_DE_TEST = (
    ("synthesizer/tests.py — SimpleUploadedFile('test.txt')",
     re.compile(rf'^(?:.*/)?test{_DJ}\.txt$')),
    ("synthesizer/tests.py — SimpleUploadedFile('reference.wav')",
     re.compile(rf'^(?:.*/)?reference{_DJ}\.wav$')),
    ("synthesizer/tests.py:383/403 — f'test_{{i}}.txt' (tests de lot)",
     re.compile(rf'^(?:.*/)?test_\d+{_DJ}\.(txt|wav|mp3|pdf|docx|json)$')),
    ("common/tests/tests_codegen_lot.py — 'lot.txt' + MEDIA_ROOT/tests_lot",
     re.compile(rf'^(?:tests_lot/.*|(?:.*/)?lot{_DJ}\.txt)$')),
    ("common/services/ui_smoke.py — _fichier_temoin (NamedTemporaryFile)",
     re.compile(rf'^(?:.*/)?tmp[A-Za-z0-9_]{{6,}}{_DJ}\.[A-Za-z0-9]+$')),
    # Tout témoin nommé (`_fichier_temoin` depuis le 28/08, fixture du studio depuis le 13/09) :
    # le préfixe EST le contrat — c'est lui que `sweep_test_witnesses` balaie.
    ("common/services/ui_smoke.py — _fichier_temoin / studio/nightly_scenarios.py — préfixe wama_temoin_",
     re.compile(rf'^(?:.*/)?wama_temoin_[A-Za-z0-9_]+{_DJ}\.[A-Za-z0-9]+$')),
)

#: Emplacements LÉGITIMES. La règle de base est `<app>/<user>/input|output/` + `users/`
#: (`MEDIA_STORAGE_TIERING.md`), mais elle ne suffit pas : plusieurs apps rangent
#: légitimement AUTREMENT, et un premier jet de ce contrôle les a signalées à tort.
#: ⚠ Chaque exception CITE SA RAISON — sans quoi la liste devient un fourre-tout où l'on
#: ajoute un motif à chaque fois qu'un compteur dérange, et le contrôle ne mesure plus rien.
EMPLACEMENTS_LEGITIMES = (
    ("fichiers de profil utilisateur",
     re.compile(r'^users/.*$')),
    ("entrées/sorties d'app — la règle de base",
     re.compile(r'^[A-Za-z0-9_]+/\d+/(input|output)/.*$')),
    # ⚠ La « galerie d'avatars PARTAGÉE » (`^avatarizer/gallery/`) a QUITTÉ ce motif le
    # 2026-09-22 : elle est un `SystemAsset(avatar)` sous `media_library/system/` depuis le 12/09,
    # et `_gallery_images` ne lit plus ce dossier. Même raison que les voix ci-dessous : un motif
    # gardé pour un dossier mort ferait passer pour LÉGITIME un fichier qu'on y déposerait par erreur.
    # ⚠ `default_voices` et `voice_references` ont QUITTÉ ce motif le 2026-09-13 : les voix de
    # référence sont des `SystemAsset(voice)` sous `media_library/system/` (dernier motif).
    # Les garder ici en aurait fait un seuil périmé — voir la note du motif médiathèque.
    # ⚠ Les « voix PERSONNALISÉES du synthesizer » (`^synthesizer/\d+/custom_voices/`) ont
    # QUITTÉ ce motif le 2026-09-30 avec l'ancien modèle `CustomVoice` : mesuré ce jour, aucun
    # fichier ne vivait plus sous ce chemin (la seule voix est sous `users/1/…`, premier motif).
    # ⚠ Remplace, le 2026-09-12, le motif `^media_library/\d+/…` qui couvrait les assets
    # d'UTILISATEUR. Ceux-là ont rejoint `users/<uid>/media_library/…` (premier motif) : ce sont
    # ses octets, ils vivent chez lui. Garder l'ancien motif en aurait fait un seuil PÉRIMÉ —
    # une exception qui ne couvre plus rien et qui laisse passer la suivante sans rien dire.
    ("médiathèque COMMUNE — `SystemAsset` : asset générique partagé, géré par les admins, "
     "sans propriétaire (c'est ce qui le distingue d'un `UserAsset`, rangé chez l'utilisateur)",
     re.compile(r'^media_library/system/.*$')),
    # COPIES DE LECTURE (2026-10-06, `video_compat`) : chez l'utilisateur elles relèvent du
    # premier motif ; celle d'un asset système vit sous `.preview/` à la racine.
    ("copie de lecture d'un média hors de l'arbre d'un utilisateur (asset système)",
     re.compile(r'^\.preview/.*$')),
)


def _est_legitime(rel: str) -> bool:
    return any(motif.match(rel) for _, motif in EMPLACEMENTS_LEGITIMES)


def _references_vives():
    """{chemin relatif -> 'app.Modele.champ #pk'} pour tous les FileField du dépôt — la lecture
    commune (`file_references.referenced_paths`, 2026-10-28), sur la mesure d'origine de cet
    audit : champs fichier seuls, aucun modèle exclu."""
    from wama.common.utils.file_references import referenced_paths
    return referenced_paths(lists=False, excluded=())


#: BUDGETS du contrôle nocturne (`nightly_scenarios`, stage `consistency`) — ils ne peuvent que
#: DESCENDRE. Mesurés le 2026-09-22 : 29 références vers un fichier absent (dette connue, dont les
#: résidus de tests navigateur `…/pw/…`), 2 égarés (`WAMA_Presentation*.wav`, `§9.6`), 0 résidu.
#: Un passage AU-DESSUS = une nouvelle dégradation ; EN DESSOUS = une réparation → recaler ici.
BUDGET_ABSENT = 29
BUDGET_STRAY = 2
BUDGET_TEST_RESIDUE = 0


def measure(root: Path) -> dict:
    """Les comptes de l'audit, sans rien afficher — lus par la commande ET par le contrôle
    nocturne (une seule mesure, deux lecteurs)."""
    from wama.common.services.light_inputs import lightened_paths
    from wama.common.utils.video_compat import original_of_copy
    refs = _references_vives()
    # Une copie de LECTURE n'est désignée par aucune card : elle DÉRIVE de son original (servie
    # par l'aperçu, refaite à la demande, balayée quand l'original part) — jamais un orphelin.
    sur_disque = [rel for rel in (str(p.relative_to(root)).replace('\\', '/')
                                  for p in root.rglob('*') if p.is_file())
                  if not original_of_copy(rel)]
    references, orphelins, egares = [], [], []
    residus = defaultdict(list)
    for rel in sur_disque:
        if rel in refs:
            references.append(rel)
        else:
            orphelins.append(rel)
            for source, motif in PRODUCTEURS_DE_TEST:
                if motif.match(rel):
                    residus[source].append(rel)
                    break
        if not _est_legitime(rel):
            egares.append(rel)
    # L'entrée d'une card déposée n'est plus que dans le dossier connecté (`light_inputs`) : pas une perte.
    light = lightened_paths()
    absent = set(refs) - set(sur_disque)
    return {'refs': refs, 'in_folders': sorted(absent & light), 'on_disk': sur_disque, 'referenced': references, 'orphans': orphelins,
            'test_residue': residus, 'stray': egares,
            'absent': sorted(absent - light)}


def over_budget(counts: dict) -> list:
    """Les dépassements de budget, en phrases ; liste vide = dans les clous."""
    measures = (('références vers un fichier ABSENT', len(counts['absent']), BUDGET_ABSENT),
               ('fichiers ÉGARÉS', len(counts['stray']), BUDGET_STRAY),
               ('résidus de TEST', sum(len(v) for v in counts['test_residue'].values()),
                BUDGET_TEST_RESIDUE))
    return [f'{label} : {n} > budget {b}' for label, n, b in measures if n > b]


class Command(BaseCommand):
    help = "Audit de media/ : référencé / orphelin / résidu de test / RÉFÉRENCÉ MAIS ABSENT / égaré."

    def add_arguments(self, parser):
        parser.add_argument('--details', action='store_true',
                            help="Liste les fichiers de chaque catégorie (pas seulement les compteurs)")
        parser.add_argument('--strict', action='store_true',
                            help="Sortie en code 1 si un résidu de test ou une référence absente subsiste")
        parser.add_argument('--reparer', action='store_true',
                            help="VIDE les pointeurs de fichier ABSENT sur les lignes qui portent "
                                 "encore du contenu. Ne supprime AUCUNE ligne, ne touche à aucun "
                                 "fichier — il s'agit d'arrêter de proposer un téléchargement qui "
                                 "échouera. Simulation sans le drapeau.")

    def handle(self, *args, **opts):
        racine = Path(settings.MEDIA_ROOT)
        if not racine.exists():
            self.stdout.write(self.style.WARNING(f"MEDIA_ROOT absent : {racine}"))
            return

        counts = measure(racine)
        refs, sur_disque = counts['refs'], counts['on_disk']
        references, orphelins = counts['referenced'], counts['orphans']
        residus, egares, absents = counts['test_residue'], counts['stray'], counts['absent']

        largeur = 78
        self.stdout.write("=" * largeur)
        self.stdout.write(f"INTÉGRITÉ DES MÉDIAS — {racine}")
        self.stdout.write("=" * largeur)
        self.stdout.write(f"  fichiers sur le disque              : {len(sur_disque)}")
        self.stdout.write(f"  ✅ RÉFÉRENCÉS (données utilisateur) : {len(references)}")
        self.stdout.write(f"  ·  orphelins (dont résidus/égarés)  : {len(orphelins)}")

        self.stdout.write(f"  ·  entrées gardées dans un dossier connecté : {len(counts['in_folders'])}")

        nb_residus = sum(len(v) for v in residus.values())
        style = self.style.ERROR if nb_residus else self.style.SUCCESS
        self.stdout.write(style(f"  🧪 RÉSIDUS DE TEST                  : {nb_residus}"))
        for source, fichiers in sorted(residus.items()):
            self.stdout.write(f"        {len(fichiers):5}  {source}")
            if opts['details']:
                for f in sorted(fichiers)[:20]:
                    self.stdout.write(f"               {f}")

        style = self.style.ERROR if absents else self.style.SUCCESS
        self.stdout.write(style(f"  🔴 RÉFÉRENCÉS MAIS ABSENTS du disque: {len(absents)}"))
        if absents:
            self.stdout.write("        (une ligne de base pointe vers un fichier qui n'existe pas — "
                              "un téléchargement ou un aperçu échouera sans rien dire)")
            for rel in (absents if opts['details'] else absents[:8]):
                self.stdout.write(f"        {rel}   ← {refs[rel]}")
            if not opts['details'] and len(absents) > 8:
                self.stdout.write(f"        … et {len(absents) - 8} autre(s) — relancer avec --details")

        style = self.style.WARNING if egares else self.style.SUCCESS
        self.stdout.write(style(f"  📂 ÉGARÉS (hors input/ output/ users/) : {len(egares)}"))
        if egares:
            self.stdout.write("        (`media/` ne contient que <app>/<user>/input|output/ et users/ "
                              "— cf. MEDIA_STORAGE_TIERING.md)")
            par_racine = defaultdict(int)
            for rel in egares:
                par_racine[rel.split('/')[0]] += 1
            for r, n in sorted(par_racine.items(), key=lambda kv: -kv[1])[:10]:
                self.stdout.write(f"        {n:5}  {r}/")
            if opts['details']:
                for rel in sorted(egares)[:40]:
                    self.stdout.write(f"               {rel}")

        if absents:
            self._reparer(racine, opts.get('reparer', False))

        self.stdout.write("=" * largeur)
        if opts['strict'] and (nb_residus or absents):
            raise SystemExit(1)

    #: Champs porteurs d'un RÉSULTAT exploitable même si le fichier d'entrée a disparu.
    CHAMPS_RESULTAT = ('result_text', 'description_text', 'text', 'transcript',
                       'output_text', 'content', 'result', 'summary', 'extracted_text')

    def _reparer(self, racine, executer):
        """Vide les pointeurs morts sur les lignes qui ont encore quelque chose à montrer.

        ⚠ La question n'est PAS « le fichier manque-t-il » (c'est acquis) mais « la ligne
        porte-t-elle encore de la valeur ». Mesuré le 2026-08-25 : sur 35 références cassées,
        **3 lignes portaient encore leur travail** — deux descriptions dont le texte a survécu
        à son image, et une synthèse dont le TEXTE SOURCE existe toujours. Les supprimer en
        bloc, comme un « nettoyage d'orphelins » naïf l'aurait fait, aurait détruit ce travail.
        On se contente donc de couper le pointeur mort : la card reste, son contenu reste, et
        l'UI cesse d'offrir un téléchargement qui échoue en silence.
        """
        from wama.common.services.light_inputs import lightened_paths
        from wama.common.utils.file_references import file_field_models
        light = lightened_paths()               # leur pointeur est vivant : la card s'y relit
        soignables, pointeurs_seuls = [], 0
        for modele, champs in file_field_models():
            try:
                lignes = list(modele.objects.all())
            except Exception:
                continue
            for ligne in lignes:
                for f in champs:
                    nom = getattr(getattr(ligne, f.name, None), 'name', None)
                    if not nom or nom in light or (racine / nom).exists():
                        continue
                    porte = any(getattr(ligne, c, None) for c in self.CHAMPS_RESULTAT) or any(
                        (racine / n2).exists()
                        for g in champs if g.name != f.name
                        for n2 in [getattr(getattr(ligne, g.name, None), 'name', None)] if n2)
                    if porte:
                        soignables.append((modele, ligne, f.name))
                    else:
                        pointeurs_seuls += 1

        self.stdout.write(f"  🩹 réparables SANS RIEN PERDRE      : {len(soignables)}"
                          f"   (pointeurs seuls, non touchés : {pointeurs_seuls})")
        for modele, ligne, champ in soignables:
            self.stdout.write(f"        {modele._meta.label} #{ligne.pk}.{champ}")
        if not soignables:
            return
        if not executer:
            self.stdout.write("        (simulation — relancer avec --reparer)")
            return
        for modele, ligne, champ in soignables:
            setattr(ligne, champ, '')
            ligne.save(update_fields=[champ])
        self.stdout.write(self.style.SUCCESS(
            f"        {len(soignables)} pointeur(s) mort(s) coupé(s) — aucune ligne supprimée"))
