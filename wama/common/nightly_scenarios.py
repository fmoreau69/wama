"""
Scénarios `consistency` — les contrôles mécaniques de la base de connaissance, joués
chaque nuit par la charpente nocturne (SEUL ordonnanceur de ces contrôles, §16.9 :
pas de cron concurrent). CPU pur, aucun média, aucun GPU.

S'y ajoute (2026-08-18) le CONTRAT TOOL_API (stage `wired`, §fin de module) : le pivot de
l'assistant éprouvé chaque nuit — versé du banc d'épreuve demandé par Fabien (trou #8 ROUTE
§11, « test de contrat triade », entamé).

Ce module n'implémente AUCUN contrôle : il joue les commandes existantes (check_docs,
check_app_conformity, manifest_export --check, manifest_roundtrip, doc_facts --check,
check_redundancy, check_dep_vulns, check_secret_leaks, check_tls_certificate) et traduit leur verdict en
(ok, detail). Les seuils de tolérance sont
les CONTRATS DOCUMENTÉS du projet, pas des choix locaux :
  - check_docs : 2 CASSÉ assumés (cibles à créer, REPRISE §3a) — une 3ᵉ = dérive ;
  - check_redundancy : 5 trouvailles = dette du port anonymizer (ROADMAP §16.9 ②) —
    une 6ᵉ = nouvelle recopie. Ces seuils DÉCROISSENT avec les chantiers ; les baisser
    ici quand les docs de référence actent le nouveau contrat.
"""
import re
from io import StringIO

from wama.common.services.nightly_tests import SkipScenario, register

# Références EN AVANT assumées : des fichiers que la doc annonce et qui restent à créer.
# 3 → 2 le 2026-08-10 : `_settings_modal.html` est sorti de la liste, la modale ayant été
# LIVRÉE AUTREMENT le 06/08 (générée par `WamaParams.settingsModal()`, le partial n'a donc
# jamais existé) et sa référence retirée des docs. Restent `common/_result_tabs.html`
# (REMOVAL_LEDGER R18 — duplication vérifiée présente le 10/08) et `wama/common/middleware.py`
# (i18n, ROADMAP). Le test compare en `<=` : laisser 3 ne cassait rien mais rendait le contrat
# AVEUGLE à une vraie 3ᵉ dérive. Conformément à l'en-tête de ce module, le seuil DÉCROÎT dès
# qu'une cible est créée ou abandonnée — sinon il cesse silencieusement de protéger.
#
# 🔴 UNITÉ CORRIGÉE le 2026-08-27 — `CASSE_ASSUMES` (RÉFÉRENCES) → `CIBLES_ASSUMEES` (cibles
# DISTINCTES). C'était un défaut de conception du contrat, relevé le 23/08 et resté pending :
# le seuil comparait un nombre de RÉFÉRENCES, qui monte TOUT SEUL dès qu'un §REPRISE recite la
# même cible manquante — « c'est exactement ce qui l'a fait passer de 2 à 4 en une journée, sans
# aucune dérive réelle » (skill `/reprise`). Conséquence mesurée le 27/08 : le scénario
# `common.consistency.docs` était ROUGE (5 références pour UNE seule cible), donc un contrôle
# nocturne échouait sans rien signaler de vrai — un rouge permanent ne se lit plus.
# `wama/common/middleware.py` a quitté la liste le 20/08 (le fichier existe).
#
# 🔴 RESSERRÉ À 0 le 2026-09-07 — mesuré à la clôture : `check_docs` rend **0 cassée / 0 périmée
# sur 1471 références**. La dernière cible due (le partial d'onglets de résultat) a été CRÉÉE
# par une autre instance ce jour-là ; son commit n'a pas rabaissé le seuil, et un seuil qui
# survit à la cible qu'il couvrait est exactement ce que le rituel appelle « pire qu'absent » :
# il aurait laissé passer UNE vraie cible manquante sans rien dire.
# Toute cible distincte est désormais une dérive — il n'y a plus de dette assumée ici.
CIBLES_ASSUMEES = 0      # contrat REPRISE §3a — CIBLES distinctes, jamais des références
REDONDANCES_ASSUMEES = 0  # dette anonymizer résorbée au palier 1 du port (03/08) — toute trouvaille = nouvelle recopie

# Famille « chiffre sans source » (check_docs, 2026-08-27). Contrat à 0 dès le premier jour :
# les 11 skills en portaient 3 à l'ouverture du contrôle, toutes soldées en trois mots (un
# décompte retiré, un autre daté). Le seuil n'est donc pas une dette héritée mais une exigence
# atteinte — et il n'y a aucune raison légitime qu'un chiffre mesurable réapparaisse dans un
# skill sans la commande qui le produit. Un ZÉRO tenu se relit ; un cliquet qu'on desserre à
# chaque écriture ne protège plus rien.
CHIFFRES_SANS_SOURCE_ASSUMES = 0


def _capture(cmd, *args, **opts):
    """(code, sortie) d'une management command — SystemExit(1) = verdict, pas un crash."""
    from django.core.management import call_command
    out = StringIO()
    try:
        call_command(cmd, *args, stdout=out, stderr=out, **opts)
        return 0, out.getvalue()
    except SystemExit as e:
        return int(e.code or 0), out.getvalue()


def _run_check_docs(ctx):
    _, out = _capture('check_docs')
    m = re.search(r"Bilan : (\d+) cassée\(s\), (\d+) périmée\(s\)", out)
    if not m:
        return False, "sortie de check_docs illisible (pas de Bilan)"
    casse, perime = int(m.group(1)), int(m.group(2))
    # Le verdict porte sur les CIBLES distinctes : cinq §REPRISE citant le même fichier absent
    # décrivent UN manque, pas cinq. Les lignes sans « → » (frontmatter de skill invalide) ne
    # désignent pas une cible à créer : elles sont des défauts francs, tolérance zéro.
    # ⚠ N'extraire QUE des lignes de constat (« <doc>:<n>  <message> ») : l'en-tête du rapport
    # porte lui aussi une flèche (« INTÉGRITÉ DOCS+SKILLS → CODE ») et comptait pour une cible —
    # relevé en LANÇANT le scénario, qui restait rouge à 2 cibles pendant que la commande en
    # affichait 1. Le bloc PÉRIMÉ est écarté à part : même forme, mais pas de « → ».
    constats = [l for l in out.split('\nPÉRIMÉ (')[0].splitlines()
                if re.match(r"^\s{2}\S+:\d+\s", l)]
    cibles = {m.group(1) for m in (re.search(r"→ (\S+)", l) for l in constats) if m}
    francs = len([l for l in constats if '→' not in l])
    # Troisième famille (27/08) : un chiffre en position de constat dans un skill sans la
    # COMMANDE qui le produit ni date de relevé. Lue sur sa PROPRE ligne et non dans le Bilan —
    # le motif ci-dessus est une garde en place depuis le 18/08, et on ne pose pas une garde
    # neuve en cassant une ancienne.
    #
    # ⚠ Ligne ABSENTE ≠ zéro chiffre : c'est le contrôle qui ne s'est pas exprimé (commande
    # revenue en arrière, sortie tronquée). Le lire comme un 0 rendrait ce scénario VERT sur du
    # vide — le défaut d'instrument déjà payé deux fois ici. On échoue donc, en le disant.
    mc = re.search(r"Chiffres sans source : (\d+)", out)
    sans_source = int(mc.group(1)) if mc else None
    ok = (len(cibles) <= CIBLES_ASSUMEES and francs == 0 and perime == 0
          and sans_source is not None and sans_source <= CHIFFRES_SANS_SOURCE_ASSUMES)
    detail = (f"{len(cibles)} cible(s) distincte(s) (contrat : ≤{CIBLES_ASSUMEES}) "
              f"sur {casse} référence(s), {perime} périmée(s)")
    detail += (f", {sans_source} chiffre(s) sans source (contrat : ≤{CHIFFRES_SANS_SOURCE_ASSUMES})"
               if sans_source is not None
               else " ⚠ ligne « Chiffres sans source » ABSENTE — contrôle muet, pas conforme")
    if francs:
        detail += f", {francs} défaut(s) franc(s)"
    return ok, detail


def _run_conformity(ctx):
    _, out = _capture('check_app_conformity')
    apps = re.findall(r"^([A-Z_]+) — .*→ (\d+) %", out, re.M)
    if not apps:
        return False, "sortie de check_app_conformity illisible"
    return True, "mesure rafraîchie : " + ", ".join(f"{a.lower()} {p}%" for a, p in apps)


def _run_manifest_corpus(ctx):
    # VENV-DÉPENDANT pour les libraries (importlib.metadata) : les wheels Windows ne portent
    # pas les dépendances nvidia-*/triton des wheels Linux → depuis venv_win, 3 faux
    # « périmés » permanents (torch/transformers/vibevoice, §REPRISE 2026-08-13). Le contrôle
    # fait foi depuis WSL2 (= le runtime) ; ailleurs on SKIPPE plutôt qu'un rouge trompeur.
    import platform
    if platform.system() == 'Windows':
        raise SkipScenario("venv-dépendant : fait foi depuis WSL2 (venv_linux), pas venv_win")
    code, out = _capture('manifest_export', '--check')
    derniere = (out.strip().splitlines() or ["?"])[-1]
    return code == 0, derniere


def _run_manifest_roundtrip(ctx):
    from wama.common.app_registry import APP_CATALOG
    from wama.common.management.commands.manifest_roundtrip import Command as Roundtrip
    rt, echecs = Roundtrip(), []
    for app_id in sorted(APP_CATALOG):
        r = rt._roundtrip(app_id)
        if r.get('erreur') or r.get('erreurs_validation') or r.get('ecarts_fidelite'):
            echecs.append(app_id)
    if echecs:
        return False, f"validation/fidélité en échec : {', '.join(echecs)}"
    return True, f"{len(APP_CATALOG)} apps : extraction fidèle et validée"


def _run_doc_facts(ctx):
    code, out = _capture('doc_facts', '--check')
    return code == 0, ("blocs de faits à jour" if code == 0
                       else (out.strip().splitlines() or ["?"])[-1])


def _run_templates(ctx):
    # Contrat DUR, sans cliquet : contrairement à `redundancy` (dette héritée) ou aux CIBLES
    # assumées de check_docs, il n'y a aucune raison légitime de laisser un commentaire de
    # gabarit multi-ligne dans le dépôt — le remède est mécanique (`{% comment %}`).
    code, out = _capture('check_templates', '--strict')
    return code == 0, (out.strip().splitlines() or ["?"])[-1]


def _run_redundancy(ctx):
    _, out = _capture('check_redundancy')
    if 'Aucune recopie' in out:
        return True, "aucune recopie"
    m = re.search(r"Bilan : (\d+) trouvaille", out)
    if not m:
        return False, "sortie de check_redundancy illisible"
    n = int(m.group(1))
    return n <= REDONDANCES_ASSUMEES, f"{n} trouvaille(s) (contrat : ≤{REDONDANCES_ASSUMEES})"


def _run_datasets(ctx):
    # Le partage des jeux n'est visible que de la machine qui le monte : injoignable (code 3) = SKIP.
    return _run_security_command('check_datasets', '--weights')


def _run_media_integrity(ctx):
    # Les VRAIES données (base et disque) — hors de portée de la suite de tests, dont la base est
    # vide : d'où un contrôle nocturne. Budgets qui ne peuvent que descendre, dans la commande
    # elle-même (`check_media_integrity.BUDGET_*`) ; la mesure est appelée, pas relue dans une
    # sortie texte.
    from pathlib import Path
    from django.conf import settings
    from wama.common.management.commands import check_media_integrity as integrity
    racine = Path(settings.MEDIA_ROOT)
    if not racine.exists():
        raise SkipScenario(f"MEDIA_ROOT absent : {racine}")
    counts = integrity.measure(racine)
    detail = (f"{len(counts['absent'])} absent(s) / budget {integrity.BUDGET_ABSENT}, "
              f"{len(counts['stray'])} égaré(s) / {integrity.BUDGET_STRAY}, "
              f"{sum(len(v) for v in counts['test_residue'].values())} résidu(s) de test")
    depassements = integrity.over_budget(counts)
    return not depassements, (' ; '.join(depassements) + ' — ' if depassements else '') + detail


def _run_security_command(name, *args):
    # Les commandes sécurité utilisent le code 3 = « dépendance d'outillage/réseau absente »
    # → SKIP (ni succès ni échec), jamais un rouge trompeur.
    code, out = _capture(name, *args)
    last_line = (out.strip().splitlines() or ["?"])[-1]
    if code == 3:
        raise SkipScenario(last_line)
    return code == 0, last_line


def _run_dep_vulns(ctx):
    return _run_security_command('check_dep_vulns')


def _run_secret_leaks(ctx):
    return _run_security_command('check_secret_leaks')


def _run_tls_certificate(ctx):
    return _run_security_command('check_tls_certificate')


# ── Contrat TOOL_API (stage 'wired') — versé du banc d'épreuve du 2026-08-18 ─────────────
# Le pivot de l'assistant (`execute_tool` : gating F7 → sanitisation → bornes de choix →
# coercition) est éprouvé chaque nuit. Règles héritées du banc :
#   - les noms se DÉRIVENT (`primary_arg_name`, `schema_for_app`), jamais devinés ;
#   - sondes mutantes sous transaction à ROLLBACK FORCÉ (zéro trace en base) ;
#   - user de test dédié (ctx['user'], jamais id=1) ; AUCUN start_*/translate_text
#     (dispatch Celery/GPU/LLM hôte — hors périmètre 'wired') ;
#   - 'forbidden' = POLITIQUE d'accès du user de test, distingué d'un échec.
# Ce contrat aurait attrapé la nuit même le FieldError de `get_imager_status` (self-FK
# `parent_generation` retiré le 07/08, glu manuelle dérivée du modèle — corrigé le 18/08).


class _RollbackProbe(Exception):
    """Force l'annulation de la transaction d'une sonde mutante (aucune trace en base)."""


def _call_rolled_back(tool, args, user):
    from django.db import transaction
    from wama import tool_api as T
    box = {}
    try:
        with transaction.atomic():
            box['out'] = T.execute_tool(tool, args, user)
            raise _RollbackProbe
    except _RollbackProbe:
        pass
    return box['out'] or {}


#: Apps dont la TRIADE N'A PAS D'OBJET — l'exemption dit POURQUOI, sinon elle devient une
#: décharge où l'on range ce qu'on ne veut pas corriger.
#: La triade `add`/`start`/`status` suppose un travail ASYNCHRONE : on dépose, on lance, on
#: suit. Quand le geste est synchrone et complet, `start` et `status` n'ont rien à désigner.
_TRIADE_SANS_OBJET = {
    # `run_studio_pipeline` FUSIONNE add+start (un run = création + dispatch). Exemption
    # d'origine, portée ici depuis un `a != 'studio'` en dur.
    'studio',
    # `add_to_media_library` range un fichier dans la médiathèque : c'est fait quand ça rend.
    # ⚠ Ce scénario était ROUGE depuis `6ffd8bad` (Intake universel) sans que personne le voie
    # — les scénarios nocturnes ne sont pas dans `manage.py test`. Relevé le 2026-09-11 en
    # ajoutant les lectures transverses, et PROUVÉ antérieur (rejoué sur HEAD sans les ajouts).
    # 🔚 QUESTION OUVERTE POUR FABIEN, volontairement NON tranchée ici : son jumeau d'Intake
    # `inspect_user_file` est TRANSVERSE (aucune app ne le garde) alors que
    # `add_to_media_library` est gaté sur `media_library` du seul fait de son NOM. Le passer
    # à `None` dans `TOOL_APP_OVERRIDE` l'ouvrirait à tous : c'est une décision de DROITS,
    # pas un ajustement de test — elle ne se prend pas dans un contournement de scénario.
    'media_library',
}


def _run_tool_api_inventaire(ctx):
    """Contrat STRUCTUREL du registre — aucun compte en dur (il évolue avec les outils) :
    tout outil décrit, triades complètes (studio excepté : add+start fusionnés dans run,
    voulu), argument principal dérivable pour tout add/start."""
    from wama import tool_api as T
    reg = T.TOOL_REGISTRY
    desc = T.tool_descriptions()
    sans_desc = [n for n in reg
                 if not str((desc.get(n) or {}).get('description', '')).strip()]
    roles = {}
    for n in reg:
        app, role = T.app_id_for_tool(n), T.tool_role(n)
        if app and role in ('add', 'start', 'status'):
            roles.setdefault(app, set()).add(role)
    incomplets = {a: sorted({'add', 'start', 'status'} - r) for a, r in roles.items()
                  if a not in _TRIADE_SANS_OBJET and r != {'add', 'start', 'status'}}
    sans_arg = [n for n in reg
                if T.tool_role(n) in ('add', 'start') and not T.primary_arg_name(n)]
    problemes = ([f"sans description : {sans_desc}"] if sans_desc else []) \
        + ([f"triades incomplètes : {incomplets}"] if incomplets else []) \
        + ([f"arg principal non dérivable : {sans_arg}"] if sans_arg else [])
    if problemes:
        return False, ' ; '.join(problemes)
    return True, f"{len(reg)} outils décrits, {len(roles)} apps à triade complète"


def _run_tool_api_lectures(ctx):
    """Toutes les LECTURES du registre répondent via la porte réelle (la sonde qui aurait
    attrapé le FieldError imager du 07→18/08). Refus 'forbidden' comptés à part ; s'ils
    couvrent TOUT, on skippe (un vert vide masquerait la classe de bug visée)."""
    from wama import tool_api as T
    user = ctx['user']
    lectures = [n for n in sorted(T.TOOL_REGISTRY) if T.tool_role(n) == 'status']
    lectures += ['list_user_files', 'list_media_assets', 'sam3_examples',
                 'list_ai_models', 'list_studio_pipelines',
                 # Lectures transverses (§9ter jalon 12) — appelables SANS argument, donc
                 # exerçables ici. `get_item_detail` et `get_item_preview` en sont absents à
                 # dessein : ils EXIGENT (app, pk), un appel à vide rendrait une erreur
                 # légitime que ce scénario compterait comme un échec. Leurs gardes sont
                 # unitaires (`tests_tool_api_lectures.py`), pas nocturnes.
                 'list_my_items', 'list_registries', 'get_my_access', 'list_my_memories',
                 # Les autres pages du compte (2026-10-14).
                 'get_my_calendar', 'list_my_notifications', 'list_my_shares', 'list_my_rag',
                 'get_my_profile', 'list_my_connections',
                 'list_datasets', 'list_languages']
    echecs, refus, ok = [], [], 0
    for tool in lectures:
        try:
            out = T.execute_tool(tool, {}, user) or {}
        except Exception as e:      # execute_tool promet de ne jamais lever
            echecs.append(f"{tool} LÈVE {type(e).__name__}: {e}")
            continue
        err = out.get('error')
        if err == 'forbidden':
            refus.append(tool)
        elif err:
            echecs.append(f"{tool}: {str(err)[:90]}")
        else:
            ok += 1
    if echecs:
        return False, ' ; '.join(echecs)
    if refus and not ok:
        raise SkipScenario(f"user de test refusé sur les {len(refus)} lectures — gating à ouvrir")
    note = f" ({len(refus)} refusées au user de test : politique, pas un échec)" if refus else ""
    return True, f"{ok} lectures OK{note}"


def _run_prompt_understanding(ctx):
    """Les phrases d'exemple que les champs de consigne DÉCLARENT (`PROMPT_TARGETS[…]['examples']`)
    sont-elles comprises comme annoncé, par le VRAI modèle de langage ? (2026-12-02, Fabien : « l'idée
    du prompt général […] est bien fonctionnel ? » — jusque-là, des tests à modèle simulé et un essai à
    la main). Le chemin du lancement (`process_prompt_for`), sans son cache : une réponse gardée sept
    jours ne dirait rien du modèle d'aujourd'hui. Aucun élément créé, rien d'enregistré. Aucune app
    nommée : déclarer des exemples suffit."""
    from unittest import mock

    from wama.common.backends.detection_base import prompt_concepts
    from wama.common.utils import prompt_enrichment
    from wama.common.utils.app_metadata import PROMPT_TARGETS, process_prompt_for
    from wama.common.utils.detections import common_label

    def concepts(text):
        return {common_label(c) for c in prompt_concepts(text or '')}

    played, faults = 0, []
    with mock.patch.object(prompt_enrichment, '_cache_get', return_value=None):
        for app, targets in PROMPT_TARGETS.items():
            for target in targets:
                for example in target.get('examples') or ():
                    got = process_prompt_for(app, target['field'], example['text'], user=ctx['user'], full=True)
                    played += 1
                    if concepts(got.get('prompt')) != concepts(example['understood']):
                        faults.append(f"{app}.{target['field']} « {example['text']} » : compris "
                                      f"« {got.get('prompt')} », attendu « {example['understood']} »")
    if not played:
        raise SkipScenario("aucun champ de consigne ne déclare d'exemples")
    if faults:
        return False, f"{len(faults)}/{played} phrase(s) mal comprise(s) — " + ' ; '.join(faults)[:1200]
    return True, f"{played} phrase(s) comprises comme déclaré"


def _run_tool_api_garde_fous(ctx):
    """Chemins négatifs de la porte : outil inconnu, gating anonyme, borne de choix
    (paramètre DÉRIVÉ du schéma), garde MEDIA_ROOT — sondes mutantes sous rollback."""
    from django.contrib.auth.models import AnonymousUser
    from wama import tool_api as T
    from wama.common.utils.param_schema import schema_for_app
    user = ctx['user']
    echecs = []

    out = T.execute_tool('outil_inexistant_nightly', {}, user)
    if 'Outil inconnu' not in str(out.get('error', '')):
        echecs.append('outil inconnu non refusé')

    garde = next((n for n in sorted(T.TOOL_REGISTRY)
                  if T.tool_role(n) == 'status' and T.app_id_for_tool(n)), None)
    if garde:
        out = T.execute_tool(garde, {}, AnonymousUser())
        if out.get('error') != 'forbidden':
            echecs.append(f'anonyme non refusé sur {garde}')

    # Les sondes suivantes doivent TRAVERSER la porte : elles se choisissent parmi les
    # outils ACCESSIBLES au user de test (sinon le gating répond avant la borne — 1er run
    # nocturne pris à ce piège : `forbidden` sur add_to_anonymizer diagnostiqué « borne
    # inerte », et le même `forbidden` faisait passer la sonde MEDIA_ROOT en vert).
    from wama.accounts.permissions import tool_accessible
    notes = []

    # Borne de choix : 1er add_* accessible dont un paramètre à choix du schéma figure
    # dans la SURFACE ACCEPTÉE par l'outil (tool_descriptions()['args'] — la vue du
    # mécanisme : signature ∪ schéma si **params ; un paramètre hors surface serait FILTRÉ
    # avant la borne, donc jamais borné — d'où la dérivation par la surface et non par le
    # schéma brut). Refus attendu AVANT exécution (le fichier factice n'est jamais lu).
    # NB : l'échec du 1er run sur add_to_anonymizer.output_quality était le GATING (forbidden
    # avant la borne), pas la surface — vérifié le 18/08 : une fois l'app accessible, la
    # borne refuse bien output_quality hors schéma.
    desc = T.tool_descriptions()
    probe = None
    for n in sorted(T.TOOL_REGISTRY):
        if T.tool_role(n) != 'add' or not tool_accessible(user, n):
            continue
        app = T.app_id_for_tool(n)
        surface = set((desc.get(n) or {}).get('args') or {})
        choix = [p['name'] for p in (schema_for_app(app) if app else [])
                 if p.get('choices') and p['name'] in surface]
        arg = T.primary_arg_name(n)
        if choix and arg:
            probe = (n, arg, choix[0])
            break
    if probe:
        n, arg, param = probe
        out = _call_rolled_back(n, {arg: 'sonde_nightly.tmp', param: 'hors_schema_nightly'}, user)
        if 'hors schéma' not in str(out.get('error', '')):
            echecs.append(f'borne de choix inerte ({n}.{param}) : {str(out)[:90]}')
        else:
            notes.append(f'borne ({n}.{param})')
    else:
        notes.append('borne de choix NON sondée (aucun add_* accessible au user de test)')

    if 'add_to_reader' in T.TOOL_REGISTRY and tool_accessible(user, 'add_to_reader'):
        from wama.reader.models import ReadingItem
        arg = T.primary_arg_name('add_to_reader')
        n0 = ReadingItem.objects.count()
        out = _call_rolled_back('add_to_reader',
                                {arg: '/hors/media_root/sonde_nightly.pdf'}, user)
        if not out.get('error') or out.get('error') == 'forbidden':
            echecs.append(f'garde MEDIA_ROOT douteuse : {str(out)[:90]}')
        elif ReadingItem.objects.count() != n0:
            echecs.append('ligne fuitée par la sonde reader')
        else:
            notes.append('MEDIA_ROOT')
    else:
        notes.append('MEDIA_ROOT NON sondée (reader inaccessible au user de test)')

    if echecs:
        return False, ' ; '.join(echecs)
    return True, 'porte saine — inconnu, gating anonyme, ' + ', '.join(notes)


def _modules_de_test(paquet: str):
    """Modules de test d'un monde, DÉCOUVERTS — jamais énumérés.

    ⚠ POURQUOI CETTE FONCTION EXISTE (mesuré le 2026-08-23). Cet exécuteur nommait **2 modules en
    dur** alors que le monde en comptait **15** : 13 suites ne tournaient donc jamais la nuit, et
    rien ne le signalait. Sa garde — « aucun test chargé, les modules ont-ils été déplacés ? » —
    protégeait contre une DISPARITION, jamais contre une OMISSION : **une liste en dur ne peut
    détecter que sa propre péremption vers le bas.**

    C'est le même anti-patron que `WAMA_DATA_WORLD.md §9quinquies` vient de nommer pour les
    capacités (« ajouter un format = déposer un lecteur, jamais éditer le moteur »). La réponse est
    donc la même : on ne complète pas la liste au fil de l'eau, on supprime le besoin de la tenir.
    Écrire un fichier `tests_*.py` suffit désormais à le faire tourner la nuit.

    2026-11-28 : la découverte est celle du stage `suite` (`nightly_suite.test_modules`, le motif
    de `unittest` lu sur le disque) — une seule lecture de « ce que Django lancera », au lieu d'un
    `pkgutil.walk_packages` qui importait chaque sous-paquet pour en lister les noms.
    """
    from wama.common.nightly_suite import test_modules
    return [name for name, _path in test_modules(paquet)]


def _run_wama_data(ctx):
    """Cœur de WAMA Data : TOUTES ses suites de test, découvertes à chaque passage.

    Pourquoi au stage `consistency` et pas `wired` : ces contrôles sont du **CPU pur**, sans
    modèle ni GPU — ils peuvent donc tourner sans le gate, comme les autres contrôles nocturnes.

    Deux niveaux dans ces modules (cf. leur en-tête) : la logique sur données synthétiques tourne
    partout, les contrôles sur base réelle se SAUTENT quand elle est absente (dossier hors dépôt).
    Un `skipped` non nul est donc NORMAL sur une installation sans corpus — on le rapporte au lieu
    de le taire, sinon on croirait avoir tout couvert.

    ⚠ LE NOMBRE DE MODULES EST RAPPORTÉ, pas seulement le nombre de tests. Sans lui, une suite
    entière qui cesserait d'être découverte (fichier renommé hors convention, paquet sans
    `__init__`) ferait juste baisser un total que personne ne connaît par cœur.

    🔴 PAR LE LANCEUR WAMA, JAMAIS EN PROCESSUS (2026-10-27, après la perte de `media/`). Ce
    scénario jouait `runner.run_suite(suite)` dans le processus de la campagne, SANS
    `setup_test_environment()` ni `setup_databases()` : neuf modules de Django
    (`SimpleTestCase`) tournaient chaque nuit sur les VRAIS réglages — le motif même de la perte.
    Il passe désormais par la voie du stage `suite` (`nightly_suite._run_label` : `manage.py
    test wama_data --keepdb`, verdict lu dans la sortie) — les mêmes 937 tests, mesuré —, en
    gardant sa cadence quotidienne (le stage `suite` est hebdomadaire).
    """
    from wama.common.nightly_suite import _run_label

    modules = _modules_de_test('wama_data')
    if not modules:
        return False, ("aucun module de test découvert sous `wama_data` — convention "
                       "`tests_*.py` respectée ? paquet importable ?")
    ok, detail = _run_label('wama_data')(ctx)
    return ok, f"{len(modules)} module(s) découvert(s) — {detail}"


def _measures_due_work():
    """Les entrées dues du rattrapage, déclarées au planificateur (`Scenario.queued_work`)."""
    from wama.model_manager.services.model_evaluation import queued_work
    return queued_work()


def _run_measures_catch_up(ctx):
    """Les mesures INTERNES rattrapées (`WAMA_QUALITE §10.13`, M3) : chaque modèle local installé
    ENTRE dans les lots et bancs de sa tâche où il manque encore (l'installation l'y fait entrer
    aussitôt : la nuit rattrape les échecs et les modèles installés avant). Rouge : une entrée a
    échoué (son motif est dit).
    Dans une nuit planifiée, il pose les entrées que le planificateur a placées (`ctx['work']`,
    `nightly_plan.plan_nights` : leur durée mesurée, leur échéance, la criticité du scénario) ;
    l'échéance de la campagne (`ctx['deadline']`) borne les passages, et les bancs joués la nuit
    seulement (`bench.NIGHT_REPLAY`, le code) s'arrêtent avant elle puis reprennent la nuit
    suivante (décision C8 de Fabien, 2026-12-21)."""
    from wama.model_manager.services.model_evaluation import catch_up
    ctx = ctx or {}
    r = catch_up(deadline=ctx.get('deadline'),
                 work=ctx.get('work') if ctx.get('deadline') is not None else None)
    detail = (f"{r['entered']} entrée(s) posée(s) ({', '.join(r['models']) or 'aucun modèle'}), "
              f"{r['left']} case(s) encore à mesurer")
    if r.get('later'):
        detail += f", dont {r['later']} laissée(s) aux nuits suivantes par le plan"
    if r['not_replayable']:
        detail += f" ; non rejouable : {' | '.join(r['not_replayable'][:3])}"
    if r.get('no_engine'):
        detail += f" ; sans moteur dans WAMA : {', '.join(r['no_engine'][:5])}"
    if r['errors']:
        detail += f" ; échecs : {' | '.join(r['errors'][:5])}"
    # Un passage de banc en ÉCHEC, tracé par la tâche (`model_evaluation.note_entry`) : dit chaque nuit,
    # reposé après `ENTRY_RETRY_DAYS` — rouge, comme une entrée qui échoue à la pose.
    if r.get('failed'):
        detail += f" ; passages en échec : {' | '.join(r['failed'][:5])}"
    return not (r['errors'] or r.get('failed')), detail


def register_scenarios():
    # check_docs parcourt l'arborescence : minutes depuis WSL2 (/mnt/d), secondes depuis
    # Windows — d'où le timeout large. Les autres tiennent en secondes.
    register(id='common.consistency.docs', app='common', stage='consistency',
             description='Références doc→code (contrat : 2 CASSÉ assumés, 0 périmée)',
             run=_run_check_docs, timeout_s=900)
    register(id='common.consistency.conformity', app='common', stage='consistency',
             description='Grille de conformité mesurée (rafraîchit logs/conformity_report.json)',
             run=_run_conformity, timeout_s=300)
    register(id='common.consistency.manifest_corpus', app='common', stage='consistency',
             description='Corpus de manifestes à jour (manifest_export --check)',
             run=_run_manifest_corpus, timeout_s=120)
    register(id='common.consistency.manifest_roundtrip', app='common', stage='consistency',
             description='Round-trip manifestes : validation + fidélité extract→verify',
             run=_run_manifest_roundtrip, timeout_s=300)
    register(id='common.consistency.doc_facts', app='common', stage='consistency',
             description='Couche factuelle des .md à jour (doc_facts --check)',
             run=_run_doc_facts, timeout_s=300)
    register(id='common.consistency.wama_data', app='common', stage='consistency',
             description='Monde WAMA Data : TOUTES ses suites, découvertes à chaque passage '
                         '(CPU pur ; contrôles sur base réelle sautés si le corpus est absent)',
             run=_run_wama_data, timeout_s=600)
    register(id='common.consistency.templates', app='common', stage='consistency',
             description='Commentaires de gabarit `{# … #}` multi-lignes, rendus en TEXTE par '
                         'Django (contrat : 0 — sept récidives depuis le 27/06)',
             run=_run_templates, timeout_s=120)
    register(id='common.consistency.redundancy', app='common', stage='consistency',
             description='Recopies locales d\'un domicile unique (contrat : ≤5, dette anonymizer)',
             run=_run_redundancy, timeout_s=300)
    register(id='common.consistency.media_integrity', app='common', stage='consistency',
             description='Médias : références vers un fichier ABSENT, égarés, résidus de test — '
                         'sous budgets qui ne peuvent que descendre (MEDIA_STORAGE_TIERING §8.6)',
             run=_run_media_integrity, timeout_s=300)
    register(id='common.consistency.datasets', app='common', stage='consistency',
             description='Jeux de données : le corpus et le partage disent la même chose (présence, '
                         'bancs cités, sources des dérivés, dossiers sans fiche), et ce que les poids disent de leur '
                         'entraînement — WAMA_APPRENTISSAGE §8quater',
             run=_run_datasets, timeout_s=600)
    register(id='common.consistency.dep_vulns', app='common', stage='consistency',
             description='CVE des paquets installés vs baseline versionnée (OSV.dev — contrat : 0 nouvelle)',
             run=_run_dep_vulns, timeout_s=300)
    register(id='common.consistency.secrets', app='common', stage='consistency',
             description='Fuites de secrets et attribution : historique git complet + hooks git versionnés (gitleaks)',
             run=_run_secret_leaks, timeout_s=300)
    register(id='common.consistency.tls_certificate', app='common', stage='consistency',
             description='Certificat réellement servi par le frontal https : rouge à moins de 30 jours '
                         'de son expiration (le port 80 redirige, plus de voie de secours en clair)',
             run=_run_tls_certificate, timeout_s=60)
    # ── Contrat tool_api (stage 'wired' : CPU + DB, aucun GPU, sondes sous rollback) ──
    register(id='common.tool_api.inventaire', app='common', stage='wired',
             description='Contrat structurel du pivot assistant (descriptions, triades, args dérivables)',
             run=_run_tool_api_inventaire, timeout_s=60)
    register(id='common.tool_api.lectures', app='common', stage='wired',
             description='Toutes les lectures tool_api répondent via execute_tool (user de test dédié)',
             run=_run_tool_api_lectures, timeout_s=120)
    register(id='common.prompt_understanding', app='common', stage='output',
             description="Consignes en langage naturel : les phrases d'exemple déclarées par les champs "
                         "de consigne sont comprises comme annoncé, par le vrai modèle de langage",
             run=_run_prompt_understanding, timeout_s=600, vram_gb=10.0)
    # Le scénario ne calcule rien : il POSE des cards (file de leur app) et des passages de banc
    # (file gpu, palier bas) — d'où l'étape `wired`. Criticité HAUTE, déclarée (2026-12-21) : elle
    # valait « basse » quand l'installation faisait entrer tout modèle et que la nuit ne rattrapait
    # que ses manques ; le banc du code n'est plus joué QUE la nuit (décision C8), et son passage
    # s'étale sur plusieurs nuits — un rattrapage tous les 30 jours (`interval_nights('low')`) ne
    # le finirait jamais. Le scénario lui-même coûte quelques secondes (il ne fait que poser).
    # Ce qu'il pose est DÉCLARÉ au planificateur (`queued_work`, 2026-12-22) : chaque entrée due a
    # sa place dans la nuit comme un test, l'urgence de son échéance, la criticité du scénario. La
    # nuit du 22, reporté (plage pleine) puis placé sans temps restant, il n'avait fait entrer
    # aucun modèle — corrigé le matin par une criticité « critique » et 20 min réservées, retirées
    # le soir même (Fabien : « géré automatiquement par le gestionnaire de l'ensemble des tests »).
    register(id='common.measures.catch_up', app='common', stage='wired',
             description="Mesures internes : les modèles installés entrent dans les lots et bancs "
                         "de leur tâche où ils manquent encore — chaque entrée due placée dans la "
                         "nuit par le planificateur des tests, selon sa durée mesurée",
             run=_run_measures_catch_up, timeout_s=300, criticality='high',
             queued_work=_measures_due_work,
             # Ce qu'il pose tient le worker GPU jusqu'à l'échéance (le banc du code) : il ferme la
             # nuit, pour ne faire attendre aucun geste joué après lui (revérification du 2026-12-21).
             last=True)
    register(id='common.tool_api.garde_fous', app='common', stage='wired',
             description='Chemins négatifs de la porte : gating, bornes de choix, garde MEDIA_ROOT (rollback)',
             run=_run_tool_api_garde_fous, timeout_s=120)
    # ── La 3ᵉ grille : les DROITS (WAMA_VERIFICATION §3ter) ──────────────────────────────
    # ⚠ Branchée le 2026-09-01 : l'instrument était COMPLET dans rights_matrix.py — les deux
    # runners ET leur registreur `register_rights_scenarios()` — mais aucun appelant ne le
    # nommait : la 3ᵉ grille était débranchée depuis sa livraison. Le motif « brique sans
    # consommateur », sur une garde de SÉCURITÉ. (Ma première correction avait réécrit deux
    # register() À LA MAIN ici — le registreur du DOMICILE existait, c'est lui qu'on appelle.)
    from wama.common.services.rights_matrix import register_rights_scenarios
    register_rights_scenarios()
