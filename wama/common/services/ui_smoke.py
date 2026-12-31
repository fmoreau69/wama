"""
Smoke UI nocturne : charge chaque page d'app dans un vrai navigateur et vérifie qu'elle vit.

POURQUOI. Une erreur JS casse SILENCIEUSEMENT une page entière : le navigateur arrête le script,
et il n'y a RIEN dans les logs serveur. `scripts/check_js.sh` (node --check) n'attrape que la
syntaxe — pas un `MediaPicker has already been declared` ni un `X is not defined` au chargement.
La première exécution manuelle de cette passe (2026-07-30) a trouvé une double inclusion de
brique globale sur deux apps, sur des pages utilisées quotidiennement sans que personne ne voie
rien. C'est le mode de panne le plus coûteux du projet.

TROIS COUCHES, ET UNE SEULE DÉCIDE.
1. **Barrière déterministe** (elle seule fait échouer) : HTTP 200, **zéro erreur console**,
   présence d'un sélecteur clé. Reproductible, échoue toujours pareil, coût nul.
2. **Diff de capture** contre une référence : dit OÙ ça a bougé. Ne fait PAS échouer — une file
   d'attente, une barre de ressources ou une date changent d'une nuit à l'autre, en faire un
   critère produirait du bruit qu'on apprendrait à ignorer.
3. **Triage par modèle vision local** : dit QUOI, en français, et UNIQUEMENT sur les captures qui
   ont bougé. Il n'est pas juge — un VLM affirme volontiers qu'une page cassée « semble
   correcte », et sa réponse varie d'une nuit à l'autre. Il te fait lire trois phrases au lieu
   d'ouvrir dix captures. Même précaution que le banc de modèles (`bench`) : le juge final reste humain.

Sous WSL2, où vivent le serveur ET les navigateurs Playwright (`~/.cache/ms-playwright`).

⚠ CRON : exporter `OLLAMA_HOST` (Ollama tourne sur l'hôte WINDOWS ; `127.0.0.1` depuis WSL2 ne
l'atteint pas). Sans lui, les couches 1 et 2 fonctionnent mais le triage échoue silencieusement
en « triage VLM indisponible » — piège rencontré deux fois pendant la mise au point.

CALIBRATION (2026-07-31) : deux passages consécutifs avec des références fraîches donnent
0 déclenchement sur 13 — le diff est stable, donc le VLM ne coûte rien les nuits sans
changement. Si un changement d'UI est VOULU, supprimer les références concernées : elles se
recréent au passage suivant (sinon le triage se déclenche chaque nuit et le signal se dilue).
"""
from __future__ import annotations

import os
import re
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

#: Adresse à laquelle WAMA s'interroge lui-même — déclarée au registre commun des sources
#: externes (`wama_self`), qui la partage avec `rights_matrix`.
def _base_url() -> str:
    from wama.common.external_sources import base_url
    return base_url('wama_self')


BASE_URL = _base_url()
SHOTS_DIR = Path(settings.BASE_DIR) / 'logs' / 'ui_smoke'
REF_DIR = SHOTS_DIR / 'reference'
CUR_DIR = SHOTS_DIR / 'current'

# Au-delà de ce ratio de pixels changés, la capture part au triage VLM (elle ne casse rien).
DIFF_TRIAGE_RATIO = 0.02
# Modèle vision : env = épingle déclarée ; vide → résolu par la route commune DANS
# describe_image_ollama (tier default + vision, point unique — audit 19/08, plus de littéral
# qui pourrit). Résidence courte → les scénarios UI s'enchaînent sans repayer le chargement,
# et le modèle expire tout seul après la série.
VLM_MODEL = os.environ.get('WAMA_UI_SMOKE_VLM', '')
VLM_KEEP_ALIVE = '120s'

# Erreurs console à ignorer : bruit d'environnement, pas des régressions applicatives.
IGNORED_CONSOLE = (
    'favicon',                    # 404 d'icône, sans effet fonctionnel
    'ERR_INTERNET_DISCONNECTED',  # poste hors ligne (assets locaux, cf. règle « pas de CDN »)
    # La page est quittée pendant que les textures CONTENUES dans l'avatar se décodent (reproduit le 2026-12-31). Un `.glb`
    # ou une texture à part qui manque écrit une autre ligne, gardée.
    "Couldn't load texture blob:",
)


def console_text(message) -> str:
    """Une erreur de la console, AVEC l'adresse de la ressource refusée : le navigateur écrit « Failed to load
    resource: … 404 » sans la nommer (un 404 du 2026-12-29, vu une seule fois, est resté sans cause)."""
    url = (message.location or {}).get('url') if 'Failed to load resource' in message.text else ''
    return f'{message.text} {url or ""}'.rstrip()


def _session_keys():
    """Clés de session existantes — photo prise AVANT le passage."""
    try:
        from django.contrib.sessions.models import Session
        return set(Session.objects.values_list('session_key', flat=True))
    except Exception:
        return set()


#: Les médias témoins des lots montés par ce processus (`_source_resolvable`) : ils partent AVEC leurs cards
#: (`_purge_created`). Effacés dès la création, ils laissaient, le temps du scénario — et pour de bon s'il était
#: interrompu —, des cards sans fichier, dont chaque page du compte de test recevait des 404 (2026-12-27).
_LOT_SOURCES = []


def _drop_lot_sources():
    while _LOT_SOURCES:
        _LOT_SOURCES.pop().unlink(missing_ok=True)


def _purge_created(modele, ids) -> int:
    """Efface les cards qu'un scénario a laissées (`ids`), et tout ce qu'elles portent, par la
    purge commune (`retention.purge_element`) : champs fichier, listes de chemins, ports de la
    table commune des entrées et leurs lignes — sous la règle de propriété et de partage. Le
    harnais les effaçait par `QuerySet.delete()` (2026-11-29, mesuré : 37 lignes de texte et 24
    d'avatar sans card, depuis l'arrivée de la table le 25/11) et des `unlink` à la main qui
    n'épargnaient pas un fichier seulement DÉSIGNÉ. Rend le nombre de cards effacées.

    🔴 Seules les cards d'un compte de TEST (`nightly_tests.TEST_USERNAMES`, la borne de
    `sweep_test_witnesses`) : les `ids` viennent d'une différence prise sur TOUS les comptes (« ce qui est né
    pendant le passage »), et une card qu'un utilisateur réel crée dans la même app pendant qu'un scénario y
    tourne en fait partie. Vécu le 2026-12-24 : deux cards de l'Anonymizer demandées par Discord (#6854, #6855)
    ont disparu avec leurs tâches en file, sans requête, sans tâche ni trace — les scénarios se jouent aussi de
    JOUR depuis que les sessions de développement les lancent. Ce qui est laissé est DIT."""
    from wama.common.models import owner_id_of
    from wama.common.services.nightly_tests import tester_ids
    from wama.common.services.retention import purge_element
    testers = tester_ids()
    purged, left = 0, []
    for obj in modele.objects.filter(id__in=ids):
        if owner_id_of(obj) not in testers:
            left.append(obj.pk)
            continue
        purge_element(obj)
        purged += 1
    if left:
        print(f"[nettoyage] {modele._meta.label} : {len(left)} élément(s) né(s) pendant le passage sous un "
              f"autre compte que ceux de test, laissé(s) — {sorted(left)[:10]}")
    _drop_lot_sources()                                   # leurs cards viennent de partir
    return purged


def _born_since(model, before) -> set:
    """Les éléments de `model` nés depuis la photo `before` SOUS UN COMPTE DE TEST : ce qu'un scénario a
    créé, donc ce qu'il COMPTE et ce qu'il efface. La photo est prise sur tous les comptes ; une card qu'une
    personne crée dans la même app pendant le passage est née « depuis » elle aussi. Relecteur neuf du
    2026-12-24 : deux nettoyages (`<app>.add`, les couleurs d'état) effaçaient encore la différence ENTIÈRE par
    `QuerySet.delete()`, hors de `_purge_created` — toute différence d'ids passe désormais par ici (garde
    `tests_nightly_modes.ScenarioCleanupTest`). Ce qui est laissé est DIT."""
    from wama.common.models import owner_id_of
    from wama.common.services.nightly_tests import tester_ids
    testers = tester_ids()
    born = set(model.objects.values_list('id', flat=True)).difference(before)
    ours = {obj.pk for obj in model.objects.filter(id__in=born) if owner_id_of(obj) in testers}
    if born - ours:
        print(f"[scénario] {model._meta.label} : {len(born - ours)} élément(s) né(s) pendant le passage sous un "
              f"autre compte que ceux de test, ni compté(s) ni effacé(s) — {sorted(born - ours)[:10]}")
    return ours


def _drop_new_sessions(before: set):
    """
    Supprime les sessions créées PAR ce passage, sans jamais toucher celle d'un utilisateur.

    Une page en crée PLUSIEURS (chaque requête sans cookie en ouvre une) : viser la seule clé du
    cookie du navigateur ne nettoyait presque rien (mesuré : +8 lignes malgré la suppression).
    On supprime donc toutes les clés APPARUES pendant le passage — mais **uniquement les
    anonymes** : une session portant `_auth_user_id` appartient à quelqu'un de connecté, et la
    supprimer déconnecterait un utilisateur réel qui travaillerait pendant le passage. Un test ne
    doit jamais causer ça.
    """
    try:
        from django.contrib.sessions.models import Session
        new = Session.objects.exclude(session_key__in=before)
        doomed = [s.session_key for s in new if not s.get_decoded().get('_auth_user_id')]
        return Session.objects.filter(session_key__in=doomed).delete()[0] if doomed else 0
    except Exception:
        return 0


#: Répond à la confirmation COMMUNE (`WamaApp.ask`, `wama-app-base.js`) comme `d.accept()`
#: répond à un `confirm` natif : à son ouverture complète (`shown.bs.modal` — un clic pendant la
#: transition d'ouverture serait ignoré par Bootstrap), on règle la case puis on valide.
_ANSWER_COMMON_CONFIRM = """(tick) => {
    window.__wamaConfirmTick = tick;          // relu à chaque ouverture : un geste peut en changer
    if (window.__wamaConfirmAnswerer) return;
    window.__wamaConfirmAnswerer = true;
    document.addEventListener('shown.bs.modal', (e) => {
        const modal = e.target;
        if (!modal.classList || !modal.classList.contains('wama-confirm')) return;
        const box = modal.querySelector('[data-confirm-option]');
        // Les cases SUPPLÉMENTAIRES (« retirer aussi de mon RAG », 2026-12-25) : décochées sauf si
        // le geste en demande une (`set_confirm_extra`) — le harnais ne retire rien par défaut.
        const extras = Array.from(modal.querySelectorAll('[data-confirm-extra]'));
        // Ce que la confirmation a PROPOSÉ, relu par les gestes qui en font leur objet.
        (window.__wamaConfirmSeen = window.__wamaConfirmSeen || []).push(
            {option: !!box, extras: extras.map((b) => b.getAttribute('data-confirm-extra')),
             text: (modal.innerText || '').slice(0, 1500)});
        if (box) box.checked = !!window.__wamaConfirmTick;
        extras.forEach((b) => {
            b.checked = !!(window.__wamaConfirmExtras || {})[b.getAttribute('data-confirm-extra')];
        });
        const ok = modal.querySelector('[data-confirm-ok]');
        if (ok) ok.click();
    });
}"""


def accept_dialogs(page, delete_files: bool = True):
    """Accepte TOUTES les confirmations d'un geste : les `confirm` natifs ET la confirmation
    commune des retraits (`WamaApp.ask`, 2026-10-01 — case « supprimer aussi le fichier »).

    `delete_files` règle cette case. Vrai par défaut pour le harnais : les témoins d'un geste
    sont des fichiers du compte de test, et les garder les accumulerait nuit après nuit. Le geste
    qui éprouve le choix lui-même (`common.released_files`) passe `False` là où il veut garder.
    À appeler AVANT `goto` (script d'initialisation) ; il s'installe aussi sur la page courante.
    """
    page.on('dialog', lambda d: d.accept())
    script = f'({_ANSWER_COMMON_CONFIRM})({"true" if delete_files else "false"});'
    page.add_init_script(script)
    set_delete_files(page, delete_files)


def set_delete_files(page, delete_files: bool):
    """Change la réponse à la case pour les confirmations SUIVANTES de la page courante."""
    try:
        page.evaluate(f'({_ANSWER_COMMON_CONFIRM})({"true" if delete_files else "false"})')
    except Exception:
        pass


def set_confirm_extra(page, key: str, tick: bool):
    """La réponse à une case SUPPLÉMENTAIRE de la confirmation commune (`data-confirm-extra`, ex.
    `rag`), pour les confirmations SUIVANTES de la page courante. Décochée tant qu'on ne dit rien."""
    page.evaluate("([key, tick]) => { (window.__wamaConfirmExtras = window.__wamaConfirmExtras "
                  "|| {})[key] = tick; }", [key, bool(tick)])


def _exercise_page(url, png_path, jeton=None, selector=None, timeout_ms=45000):
    """
    Charge `url` EN TANT QUE COMPTE DE TEST, PARCOURT LES ONGLETS, écrit la capture.

    Pourquoi interagir : charger une page ne teste que le rendu initial, or la majorité des
    erreurs JS vivent dans les GESTIONNAIRES d'événements — elles n'apparaissent qu'au clic.
    Les onglets sont le seul geste réellement commun (mesuré : présents sur 10 des 13 apps).

    ⚠⚠ POURQUOI `jeton` EXISTE (2026-08-28). Ce scénario — le plus ancien du harnais — ouvrait
    `browser.new_page()` : aucun contexte, aucun cookie, donc **une visite ANONYME**. Tous les
    autres scénarios se connectent ; celui-ci, non, et personne ne l'avait remarqué parce que
    **11 apps sur 14 rendent exactement la même page à un visiteur anonyme** (mesuré : mêmes
    onglets, même card d'entrée, mêmes scripts). Il « marchait » donc — en mesurant la variante
    la plus VIDE de chaque app : ni file, ni données d'utilisateur, ni session.

    Les trois autres disent ce que ça coûtait, et l'une des trois est un résultat INVERSÉ :
      · `studio` exige une connexion → le scénario mesurait la page de login ;
      · `model_manager` de même ;
      · `converter_01` s'ouvre en ANONYME et **se ferme une fois connecté** — `AppAccessMiddleware`
        ne garde que les utilisateurs authentifiés. Se connecter y fait donc PERDRE l'accès à une
        page que le visiteur voit. Aucune mesure anonyme ne pouvait rencontrer ça.

    Retourne (status, erreurs_js, sélecteur_trouvé, nb_onglets_parcourus, session_supprimée,
    atterrissage) — ce dernier étant le couple (url réellement atteinte, messages à l'écran),
    sans lequel un 302 vers l'accueil se lit « HTTP 200 » (cf. `_verdict_d_arrivee`).
    """
    from playwright.sync_api import sync_playwright

    errors, status, found, tabs_done, atterri = [], None, None, 0, ('', '')
    refus = []
    png_path.parent.mkdir(parents=True, exist_ok=True)
    sessions_before = _session_keys()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            contexte = browser.new_context(viewport={'width': 1500, 'height': 1000})
            if jeton:
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            page.on('console', lambda m: errors.append(f"console.{m.type}: {m.text}")
                    if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append(f"pageerror: {e}"))
            # ⚠ La console dit « Failed to load resource: … 403 » et NE NOMME PAS L'URL. Sept
            # apps ont échoué sur ce message le 2026-08-28 sans qu'on puisse savoir sur quoi ;
            # il a fallu une sonde séparée pour découvrir que c'était SEPT FOIS LA MÊME
            # ressource. Un message d'échec qui n'identifie pas sa cible coûte une enquête à
            # chaque lecture — on relève donc l'URL nous-mêmes.
            page.on('response', lambda r: refus.append((r.status, r.url))
                    if r.status >= 400 else None)
            resp = page.goto(url, wait_until='networkidle', timeout=timeout_ms)
            status = resp.status if resp else None
            atterri = (page.url, _messages_a_l_ecran(page))
            if selector:
                found = page.locator(selector).count() > 0

            # Onglets : le seul geste réellement commun aux apps. Deux précautions, toutes deux
            # apprises en mesurant (2026-07-31) :
            #  - beaucoup d'onglets sont MASQUÉS au repos (describer : 4 visibles sur 7) — cliquer
            #    un élément invisible n'est pas un geste utilisateur ;
            #  - nos propres clics MUTENT le DOM (changer de mode masque les onglets suivants :
            #    l'imager a 6 onglets visibles au chargement, plus autant après le 4e clic).
            # D'où : on revérifie la visibilité juste avant chaque clic, et un échec n'est une
            # ERREUR que si l'onglet est TOUJOURS visible après coup — sinon c'est notre propre
            # navigation qui l'a escamoté. Une barrière qui crie au loup ne serait pas relue.
            tabs = page.locator('[data-bs-toggle="tab"]')
            for i in range(min(tabs.count(), 8)):          # borne : pas de page à 30 onglets
                tab = tabs.nth(i)
                try:
                    if not tab.is_visible():
                        continue
                    tab.click(timeout=4000)
                    page.wait_for_timeout(250)             # laisse le gestionnaire s'exécuter
                    tabs_done += 1
                except Exception as e:
                    still_there = False
                    try:
                        still_there = tab.is_visible()
                    except Exception:
                        pass
                    if still_there:
                        errors.append(f"onglet {i} visible mais non cliquable: {type(e).__name__}")
            if tabs_done:
                page.wait_for_timeout(400)                 # laisse remonter une erreur tardive

            page.screenshot(path=str(png_path), full_page=False)
        finally:
            browser.close()
    dropped = _drop_new_sessions(sessions_before)
    keep = [e for e in errors if not any(tok in e for tok in IGNORED_CONSOLE)]
    return status, keep, found, tabs_done, dropped, atterri, refus


def _diff_ratio(current: Path, reference: Path):
    """Part de pixels différents entre deux captures. None si pas comparable."""
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None
    if not reference.exists():
        return None
    try:
        a = Image.open(current).convert('RGB')
        b = Image.open(reference).convert('RGB')
        if a.size != b.size:
            return 1.0                       # changement de gabarit = à regarder
        diff = ImageChops.difference(a, b).convert('L')
        changed = sum(1 for px in diff.getdata() if px > 24)
        return changed / float(a.size[0] * a.size[1])
    except Exception:
        return None


def _vlm_triage(png_path: Path, app: str):
    """Description en français de ce que MONTRE la capture. Jamais un verdict.

    ⚠ GARDE GPU OBLIGATOIRE (2026-09-02) : ce triage a CRASHÉ L'HÔTE deux fois le jour
    même (20:21 et 20:58 — montée VRAM du VLM Ollama pendant que d'autres charges GPU
    tournaient ; 2/2 fatal, diagnostiqué par l'instance bancs). Il partait vers Ollama
    SANS consulter `WAMA_GPU_SAFE_MODE` — la parade existait, ce chemin l'ignorait.
    Le triage n'est qu'un ENRICHISSEMENT de detail (la couche 1 seule décide du succès) :
    le sauter en mode dépannage ne coûte aucun verdict.
    """
    from wama.common.services.resource_governor import gpu_safe_mode
    if gpu_safe_mode():
        return "triage VLM sauté (WAMA_GPU_SAFE_MODE actif — charge GPU interdite)"
    from wama.model_manager.services.vision_probe import describe_image_ollama

    res = describe_image_ollama(
        str(png_path), model=VLM_MODEL, timeout=180, keep_alive=VLM_KEEP_ALIVE,
        prompt=(f"Cette capture est la page de l'application « {app} » d'une plateforme web. "
                "Signale UNIQUEMENT ce qui semble cassé : zone vide qui devrait être remplie, "
                "texte qui déborde ou tronqué, éléments superposés, message d'erreur visible. "
                "Si rien ne cloche, réponds exactement « RAS ». Trois phrases maximum."))
    if not res.get('ok'):
        return f"triage VLM indisponible ({res.get('error')})"
    return (res.get('description') or '').strip()


def check_app_page(app: str, url_path: str, selector: str | None = None, page: str = ''):
    """
    Scénario UI d'une app. Retourne (ok, detail) — contrat `Scenario.run`.

    Seule la couche 1 décide du succès. Les couches 2 et 3 enrichissent `detail`.

    `page` nomme la capture et sa référence (`<page>.png`) : le préfixe d'id de la PAGE mesurée
    (`discoverable_pages` — `enhancer.audio`, `common.journal`), l'app à défaut. Jusqu'au
    2026-12-15 elles portaient le nom de l'APP : les pages de deux domaines, le calendrier et le
    journal, écrivaient la même capture et se comparaient à la même référence.
    """
    shot = page or app
    from wama.common.services.nightly_tests import SkipScenario

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    # ⚠ Lecture ORM AVANT `sync_playwright()` (SynchronousOnlyOperation à l'intérieur), et
    # SKIP plutôt que repli anonyme : mesurer une page en visiteur est précisément ce que ce
    # scénario faisait depuis toujours sans le dire (cf. `_exercise_page`). Un repli muet
    # ramènerait le défaut le jour où le compte de test manque.
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— une page mesurée en VISITEUR n'est pas la page de l'app")
    try:
        status, errors, found, tabs, dropped, atterri, refus = _exercise_page(
            url, CUR_DIR / f"{shot}.png", jeton, selector)
    except Exception as e:
        # Serveur éteint ou navigateur absent = dépendance manquante, pas une régression.
        raise SkipScenario(f"page injoignable ({type(e).__name__}: {str(e)[:120]})")

    # ⚠ AVANT tout le reste : sommes-nous seulement sur la page de l'app ? Un 302 vers
    # l'accueil rend « HTTP 200 », et ce scénario a déclaré « page OK » pour une app qu'il
    # n'avait jamais ouverte (converter_01, 2026-08-28). Les erreurs JS, le sélecteur, la
    # capture de référence : tout ce qui suit porterait sur l'ACCUEIL.
    mauvaise_page = _verdict_d_arrivee(atterri[0], atterri[1], status, url_path)
    if mauvaise_page:
        return mauvaise_page

    # ⚠⚠ UN REFUS DE DROITS SUR UNE AUTRE APP N'EST PAS UN DÉFAUT DE CELLE-CI. Mesuré le
    # 2026-08-28, dès que ce scénario s'est mis à se connecter : SEPT apps sur quatorze
    # échouaient, et c'était SEPT FOIS `/model-manager/api/models/db/` en 403 — le compte de
    # test n'a pas accès à `model_manager`, et `AppAccessMiddleware` garde aussi ses API.
    # Compter ça comme une erreur JS de l'anonymizer serait la confusion même que
    # `_verdict_d_arrivee` a été écrit pour empêcher : une propriété de la FIXTURE portée au
    # débit de l'app. On le NOMME dans le détail (c'est une vraie question produit : sans
    # droit sur model_manager, le sélecteur de modèles de sept apps se remplit-il ?) et on ne
    # le fait pas peser sur le verdict. Un refus sur les URL de l'app MESURÉE, lui, reste un
    # défaut : c'est le sens du partage par `app_id_for_path`.
    from urllib.parse import urlparse
    try:
        from wama.accounts.permissions import app_id_for_path
    except Exception:                                          # pragma: no cover
        app_id_for_path = lambda _p: None                      # noqa: E731
    ailleurs, ici = [], []
    for _s, _u in refus:
        chemin = urlparse(_u).path
        (ici if (app_id_for_path(chemin) or app) == app else ailleurs).append((_s, chemin))
    droits_ailleurs = sorted({(s, c) for s, c in ailleurs if s in (401, 403)})
    # La console ne nomme pas l'URL : on retire les messages génériques dont le CODE est celui
    # d'un refus déjà attribué à une autre app — sinon le même fait compterait deux fois, et
    # une fois du mauvais côté.
    codes_ailleurs = {s for s, _ in droits_ailleurs}
    errors = [e for e in errors
              if not ('Failed to load resource' in e
                      and any(f"status of {s}" in e for s in codes_ailleurs))]

    # ── Couche 1 : la barrière ────────────────────────────────────────────────
    problems = []
    if status != 200:
        problems.append(f"HTTP {status}")
    if errors:
        problems.append(f"{len(errors)} erreur(s) JS : " + " | ".join(errors[:3]))
    if selector and not found:
        problems.append(f"sélecteur absent : {selector}")
    autres_refus = sorted({(s, c) for s, c in ici if s >= 400})
    if autres_refus:
        problems.append("refus sur les URL de l'app : "
                        + " | ".join(f"HTTP {s} {c}" for s, c in autres_refus[:3]))

    # ── Couches 2 et 3 : où, puis quoi ────────────────────────────────────────
    extra = ""
    cur, ref = CUR_DIR / f"{shot}.png", REF_DIR / f"{shot}.png"
    ratio = _diff_ratio(cur, ref)
    if ratio is None and not ref.exists():
        REF_DIR.mkdir(parents=True, exist_ok=True)
        try:
            ref.write_bytes(cur.read_bytes())
            extra = " ; référence de capture créée"
        except OSError:
            pass
    elif ratio is not None and ratio > DIFF_TRIAGE_RATIO:
        extra = f" ; capture modifiée à {ratio:.1%} → {_vlm_triage(cur, app)}"

    gestes = f"{tabs} onglet(s) parcouru(s)" if tabs else "aucun onglet"
    trace = f" ; {dropped} session(s) nettoyée(s)" if dropped else ""
    # Nommé, jamais tu : la page fonctionne, mais une partie de son contenu est refusée au
    # compte qui la regarde — et c'est le genre de dégradation qu'aucun écran ne signale.
    hors = (" ; ⚠ " + ", ".join(f"HTTP {s} {c}" for s, c in droits_ailleurs[:3])
            + " — refusé au compte de test par les droits d'UNE AUTRE app, pas un défaut de "
              f"{app} (mais la surface est DÉGRADÉE pour un tel compte)") if droits_ailleurs else ""
    if problems:
        return False, "; ".join(problems) + f" [{gestes}]" + extra + trace + hors
    return True, f"page OK (HTTP 200, 0 erreur JS, {gestes}){extra}{trace}{hors}"


def discoverable_apps():
    """
    Apps exposant une page d'index, DÉDUITES des URLs — aucune liste en dur à maintenir.
    Retourne [(label, chemin)].
    """
    from django.apps import apps as django_apps
    from django.urls import NoReverseMatch, reverse

    out = []
    for cfg in django_apps.get_app_configs():
        if not (cfg.name or '').startswith('wama.'):
            continue
        try:
            out.append((cfg.label, reverse(f"{cfg.label}:index")))
        except NoReverseMatch:
            continue
    return sorted(out)


def discoverable_pages():
    """`[(app, chemin, préfixe d'id)]` — les PAGES que les gestes mesurent : une par app à une file,
    UNE PAR DOMAINE pour une app qui en a plusieurs (`app_modes.has_domain_tabs`), ouverte sur ce
    domaine par l'ADRESSE (`?domain=`, `navigation.PAGE_DOMAIN_PARAM` — le mécanisme de la page).

    Pourquoi (2026-11-17, demande de Fabien : « on balaye les apps, on balaye les domaines ») : une
    page à plusieurs domaines s'ouvrait sur celui que le compte de test avait RETENU au passage
    précédent — que les scénarios d'un autre domaine déplaçaient. Les gestes mesuraient donc un
    domaine imprévisible, et jamais tous. Chaque page d'une app à plusieurs domaines préfixe ses ids
    de son domaine, le premier compris (`<app>.<domaine>.<geste>`, `ROUTE §10.6 4.5` D4, 2026-12-15 —
    le premier gardait `<app>.<geste>` depuis le 17/11) : `--id <app>.` les prend tous, et l'historique
    des rapports suit par correspondance (`nightly_tests.former_scenario_id`)."""
    # Les adresses sont les LIENS de domaine de la page (`navigation.domain_links`) : lues, jamais
    # recomposées ici (relevé à la revérification du 2026-11-18).
    # Le NOM de chaque page de domaine est celui de la règle commune (`app_modes.domain_names`, que
    # lisent aussi les nœuds du Studio depuis le 2026-12-24) : mêmes domaines, même ordre que les liens.
    from wama.common.services.navigation import domain_links
    from wama.common.utils.app_modes import domain_names
    out = []
    for label, path in discoverable_apps():
        links = domain_links(label, path)
        if not links:
            out.append((label, path, label))
            continue
        for link, name in zip(links, domain_names(label), strict=True):
            out.append((label, link['url'], name))
    return out


def _element_surface(app: str) -> str:
    """La SURFACE de l'élément que mesure le scénario en cours : celle du domaine de sa page
    (`nightly_tests.current_page_domain`, `app_modes.domain_surface` — `enhancer.audio` sur la page
    audio de l'enhancer), sinon l'app. Les instruments lisaient le modèle de l'APP : sur la page d'un
    domaine qui a son élément à lui, ils comptaient les éléments d'un autre (2026-11-17)."""
    from wama.common.services import nightly_tests
    from wama.common.utils.app_modes import domain_surface
    domain = nightly_tests.current_page_domain
    return domain_surface(app, domain) if domain else app


def _batch_create_button(page) -> str:
    """Le « Ajouter » de la barre de lot du volet que montre la page (`<base>CreateOnlyBtn` de
    `batch_detect_bar.html`, chaque card de domaine a la sienne) ; `#batchCreateOnlyBtn` sur une page
    à une file. Viser le premier de la page cliquait la barre CACHÉE du premier domaine : l'URL collée
    sur la page document de l'anonymizer ne créait rien (2026-11-18)."""
    scope = _page_scope(page)
    return f'{scope}[id$="CreateOnlyBtn"]' if scope else '#batchCreateOnlyBtn'


def _page_domain_extensions(app: str, exts, outside_card: bool = False) -> list:
    """Les extensions d'entrée de l'app qui ARRIVENT dans le domaine de la page ; toutes hors d'une
    page de domaine. Un geste qui fait arriver un fichier (« Envoyer vers… », URL collée) choisit
    son témoin ici : une image envoyée depuis la page audio de l'enhancer, ou collée sur la page
    document de l'anonymizer, créait un élément d'un AUTRE domaine (2026-11-18).

    La règle est CELLE DU SERVEUR pour la voie mesurée, jamais une troisième : par la card du
    domaine, ce que ce domaine prend (`app_modes.domain_nature`, la porte d'une URL collée) ; HORS
    de la card (`outside_card` : « Envoyer vers… »), le domaine où le fichier arrive
    (`app_modes.sent_file_domain`, celui que la réponse de l'import annonce) — une image envoyée à
    l'imager va au domaine image, jamais vidéo, et un fichier de prompts y fait naître son lot."""
    from wama.common.services import nightly_tests
    domain = nightly_tests.current_page_domain
    if not domain:
        return list(exts)
    from wama.common.utils.app_modes import domain_nature, sent_file_domain
    if outside_card:
        return [e for e in exts if sent_file_domain(app, f"x.{e.lstrip('.')}") == domain]
    return [e for e in exts if domain_nature(app, domain, f"x.{e.lstrip('.')}")]


def _element_model(app: str):
    """Le modèle de l'élément que mesure le scénario en cours (`_element_surface`)."""
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.get_model(_element_surface(app)) or PreviewRegistry.get_model(app)


#: La même portée côté navigateur : le volet que montre la page à plusieurs domaines, sinon le document.
PAGE_ROOT_JS = "(document.querySelector('.tab-pane[data-domain].active') || document)"


def _page_scope(page) -> str:
    """Le volet que montre une page à plusieurs domaines (`.tab-pane[data-domain].active`, posé par
    `WamaModes.showDomain` — le domaine que l'ADRESSE nomme, `discoverable_pages`), en préfixe de
    sélecteur ; '' sur une page à une file. Ses cards d'entrée et ses barres de lot sont celles
    qu'un utilisateur voit : la PREMIÈRE de la page est celle du premier domaine, masquée sur la page
    d'un autre."""
    return ('.tab-pane[data-domain].active '
            if page.query_selector('.tab-pane[data-domain].active') else '')


def register_ui_scenarios():
    """Enregistre un scénario `<app>.ui` par PAGE disposant d'une page d'index — une par domaine
    pour une app qui en a plusieurs (`discoverable_pages`)."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.ui", app=label, stage="ui",
            description=f"Page {label} : HTTP 200, zéro erreur console JS",
            # Sélecteur MESURÉ sur les 13 pages (2026-07-31), pas supposé : `#appTabsContent`
            # vient du gabarit commun (10 apps) ; media_library, model_manager et studio ont
            # leur propre gabarit et n'ont que `.container-fluid`. La liste CSS couvre les deux
            # familles et atteste que la page a bien rendu sa coquille de contenu.
            run=(lambda p=path, a=label, k=key: (
                lambda ctx: check_app_page(a, p, selector='#appTabsContent, .container-fluid',
                                           page=k)
            ))(),
            timeout_s=120, vram_gb=0.0,
        )

    from wama.common.services.registry_pages import PAGES as REGISTRY_PAGES

    # Pages TRANSVERSES de « Mon espace » (2026-09-28) : aucune n'est une app à `<label>:index`,
    # donc la découverte ci-dessus ne les voyait pas — le journal n'avait jamais été mesuré au
    # navigateur la nuit. Le sélecteur du calendrier exige un ÉVÉNEMENT RENDU : la maintenance
    # planifiée en fournit chaque semaine, donc son absence dit que FullCalendar ou l'endpoint
    # des événements est tombé — pas que l'utilisateur de test n'a rien fait.
    from django.urls import reverse
    for key, url_name, selector in (
            ('calendar', 'common:calendar', '#wama-calendar .fc-event'),
            ('journal', 'common:journal', '#journalListe'),
            # La page des langues (2026-12-25) : au moins une fiche RENDUE — le catalogue des
            # modèles en déclare toujours ; sa barre (filtre, tri, recherche) est la brique commune
            # que les scénarios des autres listes exercent déjà.
            ('languages', 'common:languages_catalog', '.wama-cat-grid .wama-cat-card'),
            # Les registres à la page commune (`services/registry_pages.PAGES`, 2026-12-30).
            *((key, f'common:{key}_catalog', '.wama-cat-grid .wama-cat-card') for key in REGISTRY_PAGES)):
        register(
            id=f"common.{key}.ui", app='common', stage="ui",
            description=f"Page {key} : HTTP 200, zéro erreur console JS, contenu rendu",
            run=(lambda p=reverse(url_name), s=selector, k=key: (
                lambda ctx: check_app_page('common', p, selector=s, page=f'common.{k}')
            ))(),
            timeout_s=120, vram_gb=0.0,
        )


# ── Scénario d'IMPORT : la page est saine, mais fait-elle quelque chose ? ───────────────
#
# POURQUOI IL A FALLU L'ÉCRIRE. `<app>.ui` mesure la SANTÉ de la page : HTTP 200, zéro
# erreur console. converter_01 satisfaisait les deux tout en étant totalement INERTE — son
# gabarit généré n'émettait aucun script, donc aucun écouteur n'était posé et aucune voie
# d'import n'émettait la moindre requête. Rien ne plante quand rien n'est chargé : le
# scénario passait au vert sur une app incapable de créer une seule card (mesuré 2026-08-22).
# La santé ne dit rien du COMPORTEMENT ; il fallait un scénario qui exerce un geste et
# vérifie qu'il PRODUIT quelque chose.

def _wav_silence(secondes: float = 0.2, taux: int = 8000) -> bytes:
    """Un WAV PCM VALIDE (mono 16 bits, silence), écrit sans aucune dépendance.

    ⚠ Pourquoi ça compte. Le témoin `.wav` était `b'temoin import WAMA\\n'` — 19 octets de
    TEXTE portant une extension audio. Les apps qui lisent l'en-tête (durée, canaux) le
    rejettent, donc le montage ne créait aucun élément et les scénarios de LOT concluaient
    « l'app ne groupe pas » sur des apps AUDIO qui groupent très bien. Un instrument qui
    dépose un faux fichier ne mesure pas l'app, il mesure son propre témoin.
    """
    return _pcm_wav(b'\x00\x00' * int(taux * secondes), taux)     # silence 16 bits mono


def _pcm_wav(data: bytes, rate: int) -> bytes:
    """Un WAV PCM mono 16 bits autour d'échantillons déjà écrits — l'en-tête en UN endroit, pour
    le silence des témoins d'import comme pour la mélodie du témoin des surfaces."""
    import struct
    return (b'RIFF' + struct.pack('<I', 36 + len(data)) + b'WAVE'
            + b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16)
            + b'data' + struct.pack('<I', len(data)) + data)


def _png_1x1() -> bytes:
    """Un PNG 1×1 valide, CALCULÉ (aucune dépendance).

    ⚠⚠ REMPLACE UN BLOC HEXADÉCIMAL EN DUR QUI N'ÉTAIT PAS DÉCODABLE — 71 octets, `OSError:
    broken data stream when reading image file`. Trouvé le 2026-09-06, et il servait de témoin
    à TOUT le harnais depuis l'origine.

    Pourquoi personne ne l'avait vu : aucun scénario ne DÉCODAIT le fichier. Import, réglages,
    dupliquer/supprimer, « Envoyer vers » — tous se contentent que le fichier soit ACCEPTÉ,
    c'est-à-dire que son extension passe. Le premier scénario à demander un vrai traitement
    (`<app>.processing`) l'a fait tomber en une exécution. *Un témoin qu'on ne consomme jamais
    ne prouve rien sur lui-même — et il finit par être le défaut qu'on cherche ailleurs.*

    Calculé plutôt que recopié : un blob hexadécimal ne se relit pas, ne se vérifie pas, et
    c'est exactement ainsi qu'un octet manquant survit des mois.
    """
    import struct
    import zlib

    def _bloc(typ: bytes, donnees: bytes) -> bytes:
        corps = typ + donnees
        return (struct.pack('>I', len(donnees)) + corps
                + struct.pack('>I', zlib.crc32(corps) & 0xffffffff))

    entete = struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)      # 1×1, 8 bits, RVB
    pixel = b'\x00\xff\xff\xff'                                 # filtre 0 + blanc
    return (b'\x89PNG\r\n\x1a\n' + _bloc(b'IHDR', entete)
            + _bloc(b'IDAT', zlib.compress(pixel)) + _bloc(b'IEND', b''))


def _image_temoin(ext: str) -> bytes:
    """Une image VALIDE dans le format que l'extension annonce.

    ⚠ L'ancien helper écrivait des octets PNG sous un nom `.jpg` ou `.webp`. Toléré tant qu'on
    ne fait qu'accepter le fichier (Pillow renifle le contenu), mais malhonnête dès qu'une
    chaîne le traite vraiment — et indéfendable dans un harnais dont le rôle est justement de
    dire la vérité. Pillow est une dépendance dure du converter : on s'en sert pour écrire le
    vrai format, avec repli sur le PNG calculé si l'import échoue.
    """
    if ext == '.png':
        return _png_1x1()
    try:
        import io as _io

        from PIL import Image
        formats = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP'}
        tampon = _io.BytesIO()
        Image.new('RGB', (8, 8), (255, 255, 255)).save(tampon, format=formats[ext])
        return tampon.getvalue()
    except Exception:
        return _png_1x1()


#: Ids des cards d'ÉLÉMENT de la page — expression JS PARTAGÉE.
#:
#: ⚠ Elle vivait recopiée à QUATRE endroits (relevé du 2026-09-07, sur remarque de Fabien :
#: « tu réutilises bien ce qui existe déjà ? tu ne réinventes pas de chemin parallèle ? »).
#: Deux copies venaient d'être ajoutées le jour même, et elles DIVERGEAIENT déjà des deux
#: autres par un `:not(.is-batch)`. Un instrument qui décrit le DOM à quatre voix finit par
#: mesurer quatre choses — c'est la même maladie que la duplication de code applicatif, et
#: elle est plus grave ici : ce qui diverge, c'est la définition de ce qu'on observe.
#:
#: `:not(.is-batch)` est CONSERVÉ pour tout le monde : une card mère de lot n'est pas un
#: élément, et l'inclure fausserait tout comptage d'items. Elle ne porte pas `data-id`
#: aujourd'hui (`_batch_card.html`), donc le filtre est défensif — mais il énonce l'intention,
#: et c'est ce qui empêchera la prochaine divergence.
#: L'explorateur : ses sections se chargent chacune à son tour, la première ligne visible n'est pas
#: forcément la bonne — celle des fichiers temporaires est là quand ceci est vrai.
TEMP_READY = "() => !!(window.FileManager && FileManager.tree.get_node('section_user'))"

IDS_CARDS_JS = ("[...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id]:not(.is-batch)')]"
                ".map(c => c.dataset.id)")

#: Is this element in the DOMAIN tab on screen? A page with several queues keeps one per domain
#: tab (enhancer image-video / audio, imager image / video) and each has its own « Tout effacer »
#: and ⚙. Measured on 2026-10-13: two audio cards left in the HIDDEN audio tab of the test
#: account made `enhancer.clear_all` and `enhancer.settings` red — the image queue was emptied,
#: the gear was reachable, the scenario counted what the user does not see.
IN_SHOWN_PANE_JS = "(e => { const p = e.closest('.tab-pane'); return !p || p.classList.contains('active'); })"

#: The same cards as `IDS_CARDS_JS`, restricted to the domain tab on screen.
IDS_SHOWN_CARDS_JS = ("[...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id]:not(.is-batch)')]"
                      f".filter({IN_SHOWN_PANE_JS}).map(c => c.dataset.id)")


def _fichier_temoin(extensions: str) -> Path:
    """Un fichier minuscule d'une extension que l'app ACCEPTE (déduite de sa zone de dépôt)."""
    import tempfile
    ext = _witness_extension(extensions)
    writer = WITNESS_WRITERS.get(ext)
    contenu = writer(ext) if writer else WITNESS_WRITERS['.txt']('.txt')
    # ⚠ Préfixe EXPLICITE (28/08) : un témoin doit se reconnaître à son NOM. Avec le `tmp` par
    # défaut de `tempfile`, un fichier resté dans `media/<app>/<uid>/input/` était indistinguable
    # de n'importe quel temporaire — donc impossible à balayer sans risque. 146 s'y étaient
    # accumulés, invisibles du filet ORM (qui ne voit que ce qui a une ligne en base).
    # Le balayage vit dans `nightly_tests.sweep_test_witnesses`.
    f = tempfile.NamedTemporaryFile('wb', prefix='wama_temoin_', suffix=ext, delete=False)
    f.write(contenu); f.close()
    return Path(f.name)


def _witness_extension(extensions: str) -> str:
    """L'extension d'un témoin parmi `extensions` (l'`accept` d'une zone, ou ce que l'app déclare,
    `_accept_declare`) : LA règle, que lisent le témoin d'un dépôt (`_fichier_temoin`) et la source
    d'un lot (`_source_resolvable`, 2026-11-27)."""
    from wama.common.app_registry import media_extensions
    bruts = [e.strip() for e in (extensions or '').split(',') if e.strip()]
    # Les familles MIME (`image/*`, `audio/*`) n'ont pas d'extension : les traduire, sinon on
    # retombait sur `.txt` — et un .txt déposé sur l'imager part vers l'APERÇU DE LOT (c'est un
    # fichier de prompts), donc aucun élément n'était créé et le test criait au loup. La nature se
    # lit au registre (`media_extensions`), l'extension retenue est la première qui a un écrivain.
    natures = media_extensions()
    families = [next((f'.{e}' for e in natures.get(b.split('/')[0], ()) if f'.{e}' in WITNESS_WRITERS),
                     None) for b in bruts if b.endswith('/*')]
    # Parmi les extensions acceptées, d'abord celle dont on sait écrire un contenu VALIDE
    # (2026-11-06) : le transcriber déclare `.mp3` en tête, et le témoin était alors 19 octets
    # de texte nommés `.mp3` — Whisper le refusait (« Failed to find two consecutive MPEG audio
    # frames ») et `transcriber.processing` concluait depuis le 11/10 « chaîne cassée » sur une
    # app saine. Les écrivains sont ceux des surfaces (`WITNESS_WRITERS`) : la vidéo d'une zone
    # `video/*` est une vraie mire, plus du texte nommé `.mp4`. Une extension sans écrivain
    # (`.pdf`, `.docx`, `.mp3` seule) reçoit encore du texte : reste nommé, pas résolu.
    declared = [b.lstrip('*') for b in bruts if b.lstrip('*').startswith('.')]
    return next((e for e in families if e),
                next((e for e in declared if e in WITNESS_WRITERS),
                     declared[0] if declared else '.txt'))


def _witness_unfit(app: str, path: Path) -> str:
    """La raison pour laquelle l'app REFUSE ce témoin sur son port — le verdict d'attributs que sa
    vue d'ajout pose (`input_match.app_attribute_verdict` : un objet 3D non riggé pour l'avatar
    parlant) —, '' s'il lui convient. À lire hors du contexte Playwright (ORM)."""
    from wama.common.utils.input_match import app_attribute_verdict, work_token_for
    from wama.media_library.natures import INCOMPATIBLE
    token = work_token_for(path.name)
    if not token:
        return ''
    state, reason = app_attribute_verdict(app, token, str(path))
    return reason if state == INCOMPATIBLE else ''


#: Le CANEVAS de l'image témoin des surfaces et les objets qu'elle montre — PARTAGÉS par l'image
#: et ses détections (`witness_sample`), qui doivent coïncider : une zone posée à côté de l'objet
#: ferait une vignette fausse.
WITNESS_IMAGE_SIZE = (640, 400)
WITNESS_OBJECTS = (('face', (90, 70, 230, 250)), ('face', (300, 60, 430, 230)),
                   ('plate', (430, 300, 610, 352)))

_WITNESS_SECTIONS = (
    ('Contexte', "La page d'édition d'un document se compose de briques communes à tout WAMA."),
    ('Méthode', "Chaque section se corrige à la main ; la mise en forme suit, ajustée."),
    ('Résultats', "Une vignette par brique, capturée sur une vraie surface ouverte sur ce témoin."),
)
_WITNESS_ABC = ("X:1\nT:Témoin\nM:4/4\nL:1/4\nQ:1/4=120\nK:C\n"
                'V:1 name="Mélodie"\nC E G c | B G E C | D F A d | c G E C |]\n'
                'V:2 name="Basse" clef=bass\nC,2 G,,2 | C,2 G,,2 | D,2 A,,2 | C,4 |]\n')


def _witness_image(ext: str) -> bytes:
    """L'image témoin : deux visages et une plaque sur fond sombre (Pillow, dépendance dure du
    converter ; repli sur l'image valide minimale si l'import échoue)."""
    try:
        import io as _io

        from PIL import Image, ImageDraw
    except Exception:
        return _image_temoin(ext)
    image = Image.new('RGB', WITNESS_IMAGE_SIZE, (28, 36, 48))
    draw = ImageDraw.Draw(image)
    for label, (x1, y1, x2, y2) in WITNESS_OBJECTS:
        if label == 'face':
            draw.ellipse((x1, y1, x2, y2), fill=(222, 184, 150))
            eye_y, w = y1 + (y2 - y1) * 0.4, x2 - x1
            for ex in (x1 + w * 0.3, x1 + w * 0.7):
                draw.ellipse((ex - 7, eye_y - 7, ex + 7, eye_y + 7), fill=(40, 40, 40))
        else:
            draw.rectangle((x1, y1, x2, y2), fill=(235, 235, 235), outline=(30, 60, 160), width=4)
            draw.text((x1 + 20, y1 + 18), 'AB-123-CD', fill=(20, 20, 20))
    buffer = _io.BytesIO()
    # `.pdf` (2026-11-18) : la même image, en page d'un PDF valide — un document scanné, ce qu'une
    # page document (anonymizer) reçoit ; avant, un `.pdf` témoin était du texte nommé `.pdf`.
    image.save(buffer, format={'.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP',
                               '.pdf': 'PDF'}.get(ext, 'PNG'))
    return buffer.getvalue()


def _witness_tones(notes=(261.63, 329.63, 392.0, 523.25), seconds: float = 0.5,
                   rate: int = 16000) -> bytes:
    """Un WAV PCM VALIDE qui SONNE (quatre notes), pour qu'une onde se voie — le silence de
    `_wav_silence` donne une ligne plate."""
    import math
    import struct
    n = int(rate * seconds)
    samples = bytearray()
    for freq in notes:
        for i in range(n):
            fade = min(1.0, i / 400, (n - i) / 400)
            samples += struct.pack('<h', int(9000 * fade * math.sin(2 * math.pi * freq * i / rate)))
    return _pcm_wav(bytes(samples), rate)


#: La VIDÉO témoin et ses détections — PARTAGÉES, comme le canevas de l'image : un document qui
#: ne dirait pas la cadence et la taille de la vidéo montrerait ses zones sur la mauvaise image.
WITNESS_VIDEO_SIZE = (320, 240)
WITNESS_VIDEO_RATE = 15
WITNESS_VIDEO_SECONDS = 2
#: Jusqu'à cette image, la vidéo témoin porte DEUX objets ; ensuite un seul (la liste suit l'image).
WITNESS_VIDEO_SECOND_OBJECT_UNTIL = 15


def witness_video_objects(index: int) -> list:
    """Les objets de l'image `index` de la vidéo témoin : un visage qui AVANCE d'une image à
    l'autre, et une plaque présente sur la première moitié seulement."""
    found = [('face', (20 + 6 * index, 60, 80 + 6 * index, 130))]
    if index < WITNESS_VIDEO_SECOND_OBJECT_UNTIL:
        found.append(('plate', (200, 180, 290, 210)))
    return found


def _qualified_witness(doc: dict, frames: int = 0, size=None) -> dict:
    """Le document témoin qualifié comme le fait la qualification d'une card : couleur, taille,
    profondeur en MÈTRES (`depth_metric`, posé comme le pose la glu d'une app), par la vraie
    `detection_attributes.qualify` sur une carte synthétique (1 m en haut, 20 m en bas) — les
    réglages qu'une page lit sur cette sortie ont alors de quoi se montrer. Une IMAGE est
    qualifiée sur l'image témoin ; une VIDÉO (`frames` images de `size`) sur des images unies, la
    couleur n'y disant que le fond — la distance, elle, suit la carte synthétique."""
    import io as _io

    import numpy as np
    from PIL import Image

    from wama.common.utils.detection_attributes import qualify
    if frames:
        width, height = size
        image = np.full((height, width, 3), (60, 60, 200), dtype=np.uint8)
        images = ((index, image) for index in range(frames))
    else:
        image = np.asarray(Image.open(_io.BytesIO(_witness_image('.png'))).convert('RGB'))[:, :, ::-1].copy()
        images = [(0, image)]

    def depth(frame):
        rows = np.linspace(1.0, 20.0, frame.shape[0], dtype=np.float32)
        return np.repeat(rows[:, None], frame.shape[1], axis=1)
    doc['depth_metric'] = True
    return qualify(doc, images, depth=depth)


def _witness_detections(video: bool = False, qualified: bool = False) -> bytes:
    """Les détections du média témoin, au format du type commun — écrites par SON écrivain
    (`detections.write`), jamais resérialisées ici. `video` : celles de la VIDÉO témoin
    (2026-11-15, la page de correction d'une vidéo), image par image. `qualified` (2026-12-02) : les
    mêmes APRÈS la qualification (`_qualified_witness`) — un document à part, comme en réel."""
    import os
    import tempfile

    from wama.common.utils import detections
    if video:
        width, height = WITNESS_VIDEO_SIZE
        count = WITNESS_VIDEO_RATE * WITNESS_VIDEO_SECONDS
        doc = detections.new_document(media='video', width=width, height=height,
                                      fps=WITNESS_VIDEO_RATE, frame_count=count, engine='temoin',
                                      classes=['face', 'plate'])
        for index in range(count):
            detections.add(doc, index, [detections.detection(box=box, label=label, conf=0.9)
                                        for label, box in witness_video_objects(index)])
        if qualified:
            doc = _qualified_witness(doc, frames=count, size=(width, height))
    else:
        width, height = WITNESS_IMAGE_SIZE
        doc = detections.new_document(media='image', width=width, height=height, engine='temoin',
                                      classes=sorted({label for label, _box in WITNESS_OBJECTS}))
        detections.add(doc, 0, [detections.detection(box=box, label=label, conf=0.9)
                                for label, box in WITNESS_OBJECTS])
        if qualified:
            doc = _qualified_witness(doc)
    fd, path = tempfile.mkstemp(prefix='wama_temoin_', suffix='.json')
    os.close(fd)
    try:
        detections.write(path, doc)
        return Path(path).read_bytes()
    finally:
        Path(path).unlink(missing_ok=True)


def _witness_video(seconds: int = WITNESS_VIDEO_SECONDS) -> bytes:
    """La VIDÉO témoin (2026-10-29, la surface d'analyse du face_analyzer) : une mire de quelques
    secondes en H.264, lisible par tout navigateur (`ffmpeg_utils.test_pattern_video`)."""
    import tempfile

    from wama.common.utils.ffmpeg_utils import test_pattern_video
    with tempfile.TemporaryDirectory() as folder:
        out = test_pattern_video(os.path.join(folder, 'witness.mp4'),
                                 size='%dx%d' % WITNESS_VIDEO_SIZE, rate=WITNESS_VIDEO_RATE,
                                 seconds=seconds, faststart=True)
        with open(out, 'rb') as source:
            return source.read()


def _witness_html() -> bytes:
    """Le document témoin RENDU, sections repérées comme les pose une mise en forme
    (`document_sections.SECTION_ATTR`)."""
    from html import escape

    from wama.common.utils.document_sections import SECTION_ATTR
    sections = ''.join(f'<section {SECTION_ATTR}="{i + 1}"><h2>{escape(title)}</h2>'
                       f'<p>{escape(text)}</p></section>'
                       for i, (title, text) in enumerate(_WITNESS_SECTIONS))
    return ('<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Témoin</title>'
            '<style>body{font-family:Georgia,serif;margin:2em;color:#1d2b44}'
            'h1,h2{color:#1d3d7a}</style></head><body>'
            f'<h1 {SECTION_ATTR}="0">Témoin</h1>{sections}</body></html>').encode('utf-8')


def witness_glb(animated: bool = True) -> bytes:
    """Un GLB minimal et VALIDE (cube unitaire, 8 sommets, 12 triangles) — fabriqué octet par
    octet, aucune dépendance. Sert au nocturne ET aux tests (`media_library/tests_object3d`) ;
    écrivain du `.glb` de `WITNESS_WRITERS` (déplacé de `ui_smoke_matching` le 2026-11-06)."""
    import json
    import struct
    verts = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    idx = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1,
           2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]
    vbuf = b''.join(struct.pack('<fff', *v) for v in verts)
    ibuf = b''.join(struct.pack('<H', i) for i in idx)
    ibuf += b'\0' * (-len(ibuf) % 4)
    bin_chunk = vbuf + ibuf
    doc = {
        'asset': {'version': '2.0', 'generator': 'wama-temoin'},
        'buffers': [{'byteLength': len(bin_chunk)}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(vbuf)},
                        {'buffer': 0, 'byteOffset': len(vbuf), 'byteLength': len(idx) * 2}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 8, 'type': 'VEC3',
                       'min': [0, 0, 0], 'max': [1, 1, 1]},
                      {'bufferView': 1, 'componentType': 5123, 'count': len(idx), 'type': 'SCALAR'}],
        'meshes': [{'name': 'cube', 'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
        'nodes': [{'mesh': 0, 'name': 'cube'}],
        'scenes': [{'nodes': [0]}], 'scene': 0,
    }
    if animated:
        doc['animations'] = [{'name': 'tourne', 'channels': [], 'samplers': []}]
        doc['skins'] = [{'joints': [0]}]
    jbytes = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    jbytes += b' ' * (-len(jbytes) % 4)
    total = 12 + 8 + len(jbytes) + 8 + len(bin_chunk)
    return (struct.pack('<4sII', b'glTF', 2, total)
            + struct.pack('<I4s', len(jbytes), b'JSON') + jbytes
            + struct.pack('<I4s', len(bin_chunk), b'BIN\0') + bin_chunk)


def witness_geometry(kind: str) -> bytes:
    """Le même volume que `witness_glb` (un parallélépipède de 1 × 2 × 3) dans un format SANS table des
    matières : `.stl`, `.obj`, `.ply` (une surface), `.points.ply`, `.gaussians.ply` (une extension,
    trois choses — la sonde doit les distinguer, la visionneuse les montrer)."""
    import struct
    verts = [(x, 2 * y, 3 * z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    if kind == '.stl':
        # L'axe Z d'un STL est sa hauteur : le même volume, debout.
        return b'\0' * 80 + struct.pack('<I', len(faces)) + b''.join(
            struct.pack('<12fH', 0, 0, 0, *(c for i in f for c in (verts[i][0], -verts[i][2], verts[i][1])), 0)
            for f in faces)
    if kind == '.obj':
        return ('\n'.join('v {} {} {}'.format(*v) for v in verts) + '\n'
                + '\n'.join('f {} {} {}'.format(*(i + 1 for i in f)) for f in faces) + '\n').encode()
    extra = {'.gaussians.ply': ['f_dc_0', 'f_dc_1', 'f_dc_2', 'opacity', 'scale_0', 'rot_0']}.get(kind, [])
    if kind == '.ply':
        head = ['format ascii 1.0', f'element vertex {len(verts)}', 'property float x', 'property float y',
                'property float z', f'element face {len(faces)}', 'property list uchar int vertex_indices']
        body = '\n'.join([*(' '.join(map(str, v)) for v in verts),
                          *('3 ' + ' '.join(map(str, f)) for f in faces)]).encode() + b'\n'
    else:
        head = ['format binary_little_endian 1.0', f'element vertex {len(verts)}',
                *(f'property float {name}' for name in ['x', 'y', 'z', *extra])]
        body = b''.join(struct.pack(f'<{3 + len(extra)}f', *v, *([1.0] * len(extra))) for v in verts)
    return ('\n'.join(['ply', *head, 'end_header']) + '\n').encode() + body


def witness_sample(kind: str, beside=()) -> tuple:
    """Le CONTENU témoin d'un champ fichier de surface (`Surface.witness`) — `(octets, extension)`.

    `beside` : les autres contenus du même témoin. Des détections décrivent le MÉDIA qui les
    accompagne : à côté d'une vidéo, ce sont celles de la vidéo témoin, image par image.

    `kind` est ce que la surface déclare : une extension (`.png`/`.jpg`/`.webp`, `.wav`, `.md`,
    `.html`, `.abc`, `.mp4`), un type de données (`detections`) ou l'une de ses variantes
    (`surfaces.WITNESS_VARIANTS` : `detections:qualified`). Lisible par la brique qui le montre :
    une vignette de carré blanc ne dirait rien de la brique. Un contenu inconnu est REFUSÉ, en le
    disant : `Surface.witness_problems` l'aura déjà signalé."""
    if kind in ('detections', 'detections:qualified'):
        from wama.common.app_registry import media_extensions
        videos = {'.' + ext.lstrip('.') for ext in media_extensions().get('video', ())}
        return _witness_detections(video=any(other in videos for other in beside),
                                   qualified=kind.endswith(':qualified')), '.json'
    writer = WITNESS_WRITERS.get(kind)
    if writer is None:
        raise ValueError(f"contenu témoin inconnu : {kind!r}")
    return writer(kind), kind


def _witness_markdown(ext: str = '.md') -> bytes:
    body = '\n\n'.join(f'## {title}\n\n{text}' for title, text in _WITNESS_SECTIONS)
    return f'# Témoin\n\n{body}\n'.encode('utf-8')


#: Les extensions dont le harnais sait écrire un contenu VALIDE, et leur écrivain — UNE table, lue
#: par `witness_sample` (surfaces) ET par `_fichier_temoin` (zones d'import), qui y choisit son
#: extension (revérification du 2026-11-06 : `_fichier_temoin` en redisait une liste à lui).
WITNESS_WRITERS = {
    '.png': _witness_image, '.jpg': _witness_image, '.jpeg': _witness_image,
    '.webp': _witness_image, '.pdf': _witness_image,
    '.wav': lambda ext: _witness_tones(),
    '.abc': lambda ext: _WITNESS_ABC.encode('utf-8'),
    '.md': _witness_markdown,
    '.html': lambda ext: _witness_html(),
    '.mp4': lambda ext: _witness_video(),
    '.txt': lambda ext: b'temoin import WAMA\n',
    '.glb': lambda ext: witness_glb(animated=False),
}


def _fill_required_ports(page) -> list:
    """Pose un fichier TÉMOIN dans chaque AUTRE port requis de la card v4 (2026-09-29).

    Une voie d'entrée peut dépendre d'un autre port : l'URL de l'avatarizer (la voix) exige
    aussi l'avatar (port `work_image`), sinon l'app rend son motif sans rien poster — le geste
    ne mesurait alors rien. Les ports visés sont ceux que la card DÉCLARE requis et qui ne sont
    portés par aucune voie d'import (`.is-required [data-port-import-self]`) : le principal,
    lui, reçoit le geste mesuré. Rend les fichiers témoins posés — à SUPPRIMER PAR L'APPELANT
    à la fin du geste : le navigateur relit le fichier AU MOMENT DE L'ENVOI, le supprimer après
    `set_input_files` fait échouer la requête en « Failed to fetch » (mesuré le 2026-09-29).
    Un groupe « l'un OU l'autre » (`is-required-one-of`, 2026-09-30 : image OU objet 3D chez
    l'avatarizer) ne demande qu'UN port : on remplit son premier (`is-one-of-first`)."""
    ports = page.evaluate("""() => [...(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll(
            '.wama-port-pane.is-required [data-port-import-self] input[type=file],'
            + '.wama-port-pane.is-one-of-first [data-port-import-self] input[type=file]')]
        .map(i => ({id: i.id, accept: i.getAttribute('accept') || ''}))""") or []
    witnesses = []
    for port in ports:
        witness = _fichier_temoin(port['accept'])
        witnesses.append(witness)
        page.set_input_files(f"#{port['id']}", str(witness))
    return witnesses


def _motif_skip(exc) -> str:
    """Motif d'un skip TECHNIQUE — il nomme ce qu'on a VU, jamais ce qu'on suppose.

    ⚠⚠ « navigateur/serveur indisponible » a coûté DEUX diagnostics. Le 2026-08-22 : un run a
    rapporté **14 serveurs indisponibles** alors que le serveur tournait (la faute était l'appel
    Playwright). Le 2026-09-26 : `transcriber.send_to` sautait ainsi **chaque nuit** pendant que la
    cause réelle était une REQUÊTE jamais close — l'inventaire des moteurs à 38,5 s (`find_spec`
    d'un nom pointé importait transformers). Deux fois, le motif a détourné le regard du coupable.

    Un **délai de NAVIGATION** n'est pas une indisponibilité : la page a répondu, mais elle n'a
    jamais atteint le repos réseau. On le dit, avec l'adresse, parce que c'est une piste
    exploitable (une requête reste en vol) et non une fatalité d'environnement.
    """
    nom, texte = type(exc).__name__, str(exc)
    if 'Timeout' in nom and 'goto' in texte:
        cible = (texte.split('navigating to "')[-1].split('"')[0]
                 if 'navigating to' in texte else '(adresse non rapportée)')
        return (f"la page a répondu mais n'a jamais atteint le repos réseau : {cible} — une "
                f"requête reste EN VOL (ce n'est pas une indisponibilité du serveur ; regarder "
                f"quelle requête, cf. WAMA_VERIFICATION §Geste 14)")
    return f'navigateur/serveur indisponible ({nom}: {texte[:100]})'


def _exiger_la_page(page, resp, cible: str):
    """Vérifie qu'on est SUR la page demandée — pas seulement qu'UNE page a répondu 200.

    `cible` est un chemin (`/converter/`) ou une URL complète. Rend `None` si tout va bien,
    le couple `(False, motif)` que le scénario n'a plus qu'à retourner sinon, et LÈVE
    `SkipScenario` quand la redirection est un refus de droits — les trois seules issues.

    ⚠⚠ `page.goto` SUIT les redirections et rapporte le statut de la page d'ARRIVÉE. Un 302
    vers l'accueil rend donc `resp.status == 200`, et le contrôle `if resp.status != 200`
    — écrit onze fois dans ce fichier — laisse passer une page qu'on n'a jamais vue. Le
    scénario mesure alors l'ACCUEIL en croyant mesurer l'app, et TOUT ce qu'il en dit porte
    sur la mauvaise page.

    Mesuré le 2026-08-28, et le relevé est le vrai argument : `converter_01` est refusé au
    compte de test par `accounts.middleware.AppAccessMiddleware` (l'app n'est pas dans ses
    droits — `redirect('home')`, l.45). Ses SEPT scénarios ont rendu SEPT raisons fausses,
    toutes affirmatives sur une surface jamais atteinte — « `show_url` non déclaré »,
    « aucune card d'entrée sur cette surface », « pas de volet #inspectorActions », « aucune
    barre de détection de lot »… — et `converter_01.ui` a conclu « page OK (HTTP 200, 0
    erreur JS) ». Une app entière était invisible au nocturne, qui la déclarait saine.

    D'où la distinction que fait `_verdict_d_arrivee` : un refus de DROITS n'est pas un
    défaut de l'app (le compte de test n'y a simplement pas accès → skip nommé), tandis
    qu'une redirection SANS motif de droits est un vrai défaut — la page devrait s'ouvrir.
    """
    return _verdict_d_arrivee(page.url, _messages_a_l_ecran(page),
                              resp.status if resp else None, cible)


def _messages_a_l_ecran(page) -> str:
    """Les messages Django affichés — c'est là que le middleware NOMME son refus.

    AFFICHÉS seulement (2026-11-06) : sur un élément caché, `innerText` rend tout son texte — la
    proposition repliée de la card d'ajout de la médiathèque passait pour un message à l'écran."""
    try:
        return (page.evaluate(
            "() => Array.from(document.querySelectorAll('.alert, .messages li, .toast'))"
            "        .filter(e => e.getClientRects().length > 0)"
            "        .map(e => (e.innerText || '').trim()).filter(Boolean).join(' | ')")
                or '')[:300]
    except Exception:
        return ''


def _verdict_d_arrivee(url_arrivee: str, dit: str, status, cible: str):
    """Le verdict de `_exiger_la_page`, séparé de la page vivante.

    Le scénario `ui` passe par `_exercise_page`, qui referme son navigateur avant de rendre
    la main : il n'a plus d'objet `page` à interroger, seulement ce qu'il en a rapporté.
    Deux chemins vers un même jugement seraient deux chemins à corriger le jour où l'un
    d'eux se trompe — la leçon coûte assez cher comme ça.
    """
    from urllib.parse import urlparse

    from wama.common.services.nightly_tests import SkipScenario

    # Le CHEMIN seul : la page d'un domaine se demande avec sa requête (`?domain=`,
    # `discoverable_pages`), le serveur y répond sur le même chemin.
    url_path = urlparse(cible or '/').path or '/'
    if status is None:
        return False, f"page {url_path} : aucune réponse"
    if status != 200:
        return False, f"page {url_path} HTTP {status}"

    arrivee = urlparse(url_arrivee or '').path.rstrip('/')
    demande = (url_path or '/').rstrip('/')
    if arrivee == demande or (demande and arrivee.startswith(demande + '/')):
        return None                                   # on est bien où on voulait

    dit, ou = (dit or '')[:300], (arrivee or '/')
    if 'autoris' in dit.lower() or 'interdit' in dit.lower() or 'permission' in dit.lower():
        raise SkipScenario(
            f"l'app n'est pas ouverte au compte de test : {url_path} a redirigé vers {ou} "
            f"et l'écran dit « {dit} ». Rien n'est mesurable ici, et rien ne doit être "
            f"AFFIRMÉ sur la surface de l'app — on ne l'a pas vue")
    return False, (f"page {url_path} : le serveur a redirigé vers {ou} sans motif de droits"
                   + (f" — écran : « {dit} »" if dit else " et sans rien afficher"))


def _deplier_autour(page, selecteur: str) -> bool:
    """Déplie le `.collapse` qui CONTIENT `selecteur`, par le vrai geste. Rend True si déplié.

    Un élément dans un repli a des dimensions NULLES : Playwright le voit invisible et attend
    30 s avant d'abandonner — abandon que le scénario lisait comme « navigateur indisponible »,
    un skip qui accusait l'environnement alors que la page allait très bien (2026-08-23).
    On passe par le TOGGLE de la card (contrat commun `[data-bs-toggle=collapse]
    [data-bs-target=#…]`), jamais par un `style.display` forcé : fabriquer un état que
    l'utilisateur ne peut pas atteindre lui-même ferait mesurer autre chose que son geste.

    Trois replis distincts au dépôt : le lot en file (`_batch_card.html`) et la CARD D'ENTRÉE
    elle-même (`_new_item_card.html collapsible=True` sans `deployed`) — 6 apps sur 9 la
    servent repliée, et sa barre de lot y est donc invisible tant qu'on ne l'ouvre pas.
    """
    # Le troisième repli : le formulaire d'ajout d'une page de liste (`common/_catalog_addition.html`, un `<details>`).
    folded = page.evaluate_handle("(sel) => document.querySelector(sel)?.closest('details:not([open])')"
                                  "?.querySelector('summary') || null", selecteur).as_element()
    if folded:
        folded.click()
        return True
    replie = page.evaluate(
        "(sel) => {const e = document.querySelector(sel);"
        " const col = e && e.closest('.collapse');"
        " return col && !col.classList.contains('show') ? col.id : null;}", selecteur)
    if not replie:
        return False
    # DEUX bascules au dépôt, parce que les deux replis n'ont pas la même origine : le lot en
    # file est du Bootstrap (`data-bs-target`), la card d'entrée porte son propre JS depuis
    # 2026-08-03 (`data-nic-toggle`, `_new_item_card.html:70`) — describer et avatarizer
    # passaient `collapsible=True` sans que rien ne déplie. Chercher la seconde APRÈS la
    # première, et seulement dans la card qui contient le repli.
    bascule = (page.query_selector(f'[data-bs-toggle="collapse"][data-bs-target="#{replie}"]')
               or page.query_selector(f'[data-wama-nic]:has(#{replie}) [data-nic-toggle]'))
    if not bascule:
        return False
    bascule.click()
    try:
        page.wait_for_selector(f'#{replie}.show', timeout=5000)   # l'ouverture est ANIMÉE :
    except Exception:                                             # attendre l'ÉTAT, pas une durée
        pass
    page.wait_for_timeout(400)   # fin de transition Bootstrap
    return True


def _uses_dev_account(app: str | None) -> bool:
    """L'app vit-elle au BAC À SABLE (dev-gated), donc sous le compte dev de test ? Jumelle
    (`generated_from`) OU app née d'un manifeste (`sandbox` sans source, 2026-10-01 — writer_01).

    La règle de `_test_session_key` ET de `_test_account_id`, écrite UNE fois (2026-10-18) : elle
    vivait recopiée dans les deux, et la copie de `_test_account_id` n'avait pas suivi le cas
    « né d'un manifeste » — le témoin du Writer était créé pour le compte standard (22) et la page
    ouverte par le compte dev (189) : « élément introuvable »."""
    if not app:
        return False
    try:
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.app_modes import surface_app
        # La clé d'un domaine (`enhancer_01.audio`) est celle de son app (D1 du 2026-12-14).
        entry = APP_CATALOG.get(surface_app(app)) or {}
    except Exception:
        return False
    return bool(entry.get('generated_from') or entry.get('sandbox'))


def _test_session_key(app: str | None = None):
    """Clé de session d'un compte de TEST existant, ou None.

    On ne crée aucun compte ARBITRAIRE : le dépôt a ses comptes déclarés (`wama_nightly_test`,
    `wama_ui_smoke_v3`), avec leurs rôles. En forger un ici inventerait des droits et masquerait
    justement ce que le scénario doit voir.
    ⚠ Exception DÉCLARÉE (2026-08-30) : une JUMELLE de bac à sable (`generated_from` au
    catalogue) est dev-gated par conception (`sandbox.py` : rôle ingenierie + tier
    développeur) — le compte standard y skippe TOUT (11/11 mesuré). Ses scénarios utilisent
    le compte dev DÉDIÉ (`nightly_tests.get_test_dev_user`, lui aussi déclaratif), pour ne
    jamais élargir les droits du compte que la matrice `rights_matrix` mesure.
    """
    from importlib import import_module
    from django.contrib.auth import get_user_model

    u = None
    if _uses_dev_account(app):
        try:
            from wama.common.services.nightly_tests import get_test_dev_user
            u = get_test_dev_user()
        except Exception:
            u = None
    if u is None:
        for nom in ('wama_nightly_test', 'wama_ui_smoke_v3', 'wama_pw_smoke'):
            u = get_user_model().objects.filter(username=nom, is_active=True).first()
            if u:
                break
    if u is None:
        return None
    # Le compte de test ARRIVE sur la file d'attente (2026-11-28) : la page d'arrivée d'une app était
    # « Direct » par défaut (la file depuis le 2026-12-13, `navigation.LANDING_TAB_DEFAULT` ; le réglage
    # reste posé, au cas où le défaut revient à Direct), et les gestes de ce banc mesurent la FILE —
    # la card d'entrée y revient, la file y est visible. Un réglage de compte, celui qu'un
    # utilisateur règle aussi ; le geste de la page « Direct » ouvre son onglet lui-même.
    # TOUS les comptes de test déclarés, pas le seul retenu ici : d'autres scénarios ouvrent leur
    # session ailleurs (`_admin_session`, le compte développeur).
    try:
        from wama.common.services.navigation import set_landing_tab
        for account in {u, *get_user_model().objects.filter(
                username__in=('wama_nightly_test', 'wama_ui_smoke_v3', 'wama_pw_smoke'))}:
            set_landing_tab(account, 'queue')
            _drop_left_layouts(account)
    except Exception:
        pass
    return open_session(u).session_key


def _drop_left_layouts(account, older_than_s: int = 3600) -> int:
    """Les pages qu'un scénario COUPÉ a laissées disposées au compte de test `account` : effacées.

    Un geste de disposition rend la page au compte telle qu'elle était (`ui_smoke_surfaces._undisposed`),
    sauf s'il est tué en route. La page restait alors en briques pour tous les autres gestes, qui lisent
    une page jamais disposée : ceux de l'anonymizer se SAUTAIENT (« aucune card d'entrée »,
    2026-12-24). Seules celles que personne n'a touchées depuis une heure : un autre passage peut être
    en train d'en disposer une."""
    from datetime import timedelta
    from django.db.models import Q
    from django.utils import timezone
    from wama.common.models import UserAppSetting
    from wama.common.surface_views import LAYOUT_SETTING_PREFIX
    from wama.common.utils.user_settings import clear_user_app_settings
    from wama.common.utils.volet import LAYOUT_SETTING

    left = list(UserAppSetting.objects.filter(
        Q(name=LAYOUT_SETTING) | Q(name__startswith=LAYOUT_SETTING_PREFIX), user=account,
        updated_at__lt=timezone.now() - timedelta(seconds=older_than_s)).values_list('app', 'name'))
    for app, name in left:
        clear_user_app_settings(account, app, [name])
    return len(left)


def open_session(user):
    """Une session ouverte pour `user` (un compte de test déclaré) — sa `session_key` se pose en
    cookie, `delete()` la referme. LA fabrique des sessions du harnais : le compte de test, le
    niveau administrateur prêté (`ui_smoke_accounts._admin_session`), et un geste à DEUX comptes
    (`ui_smoke_matching.check_relinquish_shared_card`)."""
    from importlib import import_module
    s = import_module(settings.SESSION_ENGINE).SessionStore()
    s['_auth_user_id'] = str(user.pk)
    s['_auth_user_backend'] = 'django.contrib.auth.backends.ModelBackend'
    s['_auth_user_hash'] = user.get_session_auth_hash()
    s.create()
    return s


def _add_after_deposit(page, field) -> bool:
    """LE GESTE EXPLICITE (2026-11-25, décision de Fabien) : un dépôt REMPLIT la card d'entrée, il ne
    crée plus rien ; son « Ajouter à la file » câblé par la voie d'import (`[data-entry-add="import"]`)
    crée ce que le dépôt créait. Les scénarios qui MONTENT un élément par un dépôt (duplication,
    réglages, démarrage, lot, dossier) cliquent donc ce bouton après leur dépôt — rien de plus.
    `field` : le champ déposé (sélecteur ou élément). Rend True si le bouton a été cliqué ; False
    sans bouton « Ajouter » ou bouton encore grisé.

    Le bouton que la PAGE câble (`[data-entry-add="page"]` : synthesizer, imager, avatarizer,
    composer…) crée aussi (2026-11-27) : seul celui de la voie d'import était cliqué, et sur ces
    cards un dépôt de montage ne créait RIEN — `<app>.folder_import` rouge (« aucune requête »),
    `duplicate_delete` / `settings` sautés (« le dépôt de montage n'a créé aucun élément »)."""
    handle = page.query_selector(field) if isinstance(field, str) else field
    if handle is None:
        return False
    page.wait_for_timeout(300)               # la voie d'import joint le fichier (asynchrone)
    return bool(handle.evaluate("""(e) => { const c = e.closest('[data-wama-ports]');
        const b = c && (c.querySelector('[data-entry-add="import"]')
                        || c.querySelector('[data-entry-add="page"]'));
        if (!b || b.disabled) return false; b.click(); return true; }"""))


def _read_across_reload(page, js: str):
    """What `js` reads on the page, or None when the page was RELOADING under the reading (a finished
    card, a deposit) — then waits for the new page, so that the next reading is a true one."""
    try:
        return page.evaluate(js)
    except Exception as exc:
        if 'context was destroyed' not in str(exc):
            raise
        try:
            page.wait_for_load_state('load', timeout=30000)
        except Exception:
            pass
        return None


def _cards_after_mount(page, ids_js: str, floor_ms: int = 4500, deadline_s: float = 45.0) -> list:
    """Les cards à l'écran après un dépôt de MONTAGE (`_add_after_deposit`), relues jusqu'à ce qu'il y
    en ait une, ou l'échéance. La card arrive par un POST puis, selon l'app, par un rechargement de la
    page : une lecture unique après 4,5 s tombait dans la navigation (« Execution context was
    destroyed », `anonymizer.image_video.settings`, 2026-12-24) ou avant la card (`transcriber` et
    `reader.settings` : « le dépôt de montage n'a créé aucun élément », quand leur
    `<app>.import` créait bien la sienne). Même échéance que les POST d'un import (`_settle_posts`)."""
    page.wait_for_timeout(floor_ms)
    waited = floor_ms / 1000
    while True:
        ids = _read_across_reload(page, ids_js) or []
        if ids or waited >= deadline_s:
            return ids
        page.wait_for_timeout(1000)
        waited += 1


def _settle_posts(page, outstanding, floor_ms: int = 4500, deadline_s: float = 90.0):
    """Attend que chaque POST ÉMIS ait sa réponse (ou son échec), borné — `outstanding()` rend
    le nombre de POST encore sans réponse.

    ⚠ Les scénarios d'import ne comptaient que les RÉPONSES reçues dans une fenêtre fixe de 4,5 s :
    une requête plus lente était rapportée « AUCUNE requête émise — rien ne l'écoute ». Mesuré le
    2026-11-06 sur la médiathèque : l'écoute d'un fichier (langue, genre) a pris 42,7 s à froid —
    le scénario la déclarait muette depuis le 10/10."""
    page.wait_for_timeout(floor_ms)
    waited = floor_ms / 1000
    while outstanding() > 0 and waited < deadline_s:
        page.wait_for_timeout(500)
        waited += 0.5


#: La card d'AJOUT commune (`_library_add_extra.html`) qui PROPOSE avant d'ajouter attend-elle
#: le geste « Ajouter » ? (proposition affichée, bouton actif) — `sel` : un champ de la card.
_PROPOSAL_WAITING = """(sel) => {
    const root = document.querySelector(sel)?.closest('[data-library-add]');
    const box = root && root.querySelector('[data-library-pending]');
    const confirm = root && root.querySelector('[data-library-confirm]');
    return !!(box && !box.hidden && confirm && !confirm.disabled);
}"""


def _confirm_proposals(page, field_selector: str, outstanding, most: int = 4) -> int:
    """Le geste humain d'une card qui PROPOSE avant d'ajouter : « Ajouter », une fois par fichier
    proposé (2026-11-06 — la médiathèque écoute une voix et propose langue et genre ; le scénario
    s'arrêtait à la proposition et concluait « aucun élément »). Rend le nombre de clics."""
    confirm = f"[data-library-add]:has({field_selector}) [data-library-confirm]"
    clicks = 0
    for _ in range(most):
        _settle_posts(page, outstanding, floor_ms=500)
        if not page.evaluate(_PROPOSAL_WAITING, field_selector):
            break
        _deplier_autour(page, confirm)
        page.click(confirm, timeout=10000)
        clicks += 1
    if clicks:
        _settle_posts(page, outstanding, floor_ms=1500)
    return clicks


#: Les cards d'entrée de la page où RIEN n'est donné — ni fichier, ni désignation, ni texte, ni
#: adresse — et dont un bouton d'envoi est pourtant actif. Jugé sur la PAGE, jamais par la règle de
#: la brique : c'est elle qu'on éprouve. Une card sans obligation (`data-wama-needs` vide) s'envoie
#: telle quelle.
_IDLE_ENTRY_CARDS_JS = """() => [...document.querySelectorAll('[data-wama-ports]')].map((card) => {
    const buttons = [...card.querySelectorAll('[data-entry-add], [data-entry-launch]')];
    const given = [...card.querySelectorAll('input[type=file]')].some((i) => i.files.length
            || (window.WamaApp && WamaApp.designationOf && WamaApp.designationOf(i)))
        || [...card.querySelectorAll('[data-port-prompt], [data-port-url]')].some((f) => (f.value || '').trim());
    const owed = JSON.parse(card.getAttribute('data-wama-needs') || '[]').length > 0;
    return {id: card.id || '?', buttons: buttons.length, empty: !given && owed,
            active: buttons.filter((b) => !b.disabled).map((b) => b.textContent.trim())};
})"""


def _active_without_input(page) -> list:
    """« Ajouter à la file » et « Lancer » attendent que la card tienne de quoi créer un élément
    (2026-12-25 : composer, imager et synthesizer les offraient sans rien de fourni)."""
    return [f"{c['id']} ({', '.join(c['active'])})" for c in page.evaluate(_IDLE_ENTRY_CARDS_JS)
            if c['empty'] and c['active']]


def check_app_import(app: str, url_path: str):
    """L'app sait-elle CRÉER un élément depuis sa card d'entrée ? (ok, detail).

    Trois constats, du plus structurel au plus concret — le premier qui manque explique les
    suivants, d'où l'ordre :
      1. la voie d'import est-elle CÂBLÉE (WamaImport instancié) ?
      2. la zone de dépôt et le champ de fichier existent-ils ?
      3. déposer un fichier émet-il une requête, et un élément apparaît-il ?

    Ne démarre AUCUN traitement : on dépose, on observe, on nettoie.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    _nettoyes = []
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    ETAT = """(() => {
        const root = """ + PAGE_ROOT_JS + """;
        const dz = root.querySelector('[id$="DropZone"], [data-wama-nic] .dropzone, .dropzone');
        // Le champ d'IMPORT, pas le premier venu : une page porte souvent plusieurs
        // input[type=file] (image de référence, avatar, voix de clonage…). On vise d'abord
        // celui de la card d'entrée, puis la convention de nommage, puis le premier.
        // Le champ d'import est celui de la CARD D'ENTRÉE commune, identifié par le marqueur
        // de la brique (`data-wama-nic`) et par sa zone de dépôt. Hors de là, on ne devine pas :
        // une page porte jusqu'à 6 input[type=file] (image de référence, voix de clonage,
        // fichier de lot…), et en viser un au hasard produit un faux échec — mesuré le 22/08
        // sur composer (batchFileInput), imager (imgFileInput) et avatarizer (audio_input).
        // On s en tient au CONTRAT DE NOMMAGE de la brique commune (`_new_item_card.html`
        // reçoit `file_input_id` et la convention est `<app>FileInput`). Toute autre
        // heuristique vise à côté : ces pages portent jusqu'à 6 input[type=file], dont des
        // champs de RÉFÉRENCE (mélodie, avatar, image de style) qui ne créent aucun élément
        // — mesuré le 22/08 sur composer (melodyInput), imager (imgFileInput), avatarizer
        // (audio_input). Pas de champ au contrat = app sans import par fichier -> non applicable.
        // Ordre de visée, du plus sûr au plus large — chaque cran a été mesuré le 22/08 :
        //  1. DANS la zone de dépôt : c'est le champ de l'import, par construction ;
        //  2. le contrat de nommage de la brique (`<app>FileInput`) ;
        //  3. dans la card d'entrée, hors champs de LOT et de RÉFÉRENCE.
        // Sans le cran 1, on visait melodyInput (composer), imgFileInput (imager) ou
        // audio_input (avatarizer) — des champs de référence qui ne créent aucun élément,
        // d'où trois faux échecs. Avec le seul cran 2, on rejetait 5 apps qui importent très
        // bien mais nomment leur champ autrement (transcriber-file…).
        const carte = root.querySelector('[data-wama-nic]');
        const exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]';
        const tous = [...root.querySelectorAll(`input[type=file]:not(${exclus})`)];
        const fi = (dz && dz.querySelector(`input[type=file]:not(${exclus})`))
                || root.querySelector(`[id$="FileInput"]:not(${exclus})`)
                || (carte && carte.querySelector(`input[type=file]:not(${exclus})`))
                // Dernier cran : UN SEUL champ candidat dans la page = aucune ambiguïté.
                // S'il y en a plusieurs et qu'aucun marqueur ne les départage, on ne devine
                // PAS — un test qui vise au hasard produit des faux échecs, et un faux échec
                // répété apprend à ignorer la barrière.
                || (tous.length === 1 ? tous[0] : null);
        // Ce que FAIT un dépôt sur cette card — rendu par la card commune, pas deviné
        // (data-wama-depot, déduit de l'obligation des ports : `app_registry.entry_form`,
        // 2026-10-19). 'attache' = le fichier se
        // joint au formulaire et c'est le bouton primaire qui crée l'élément.
        const carteDepot = (dz && dz.closest('[data-wama-depot]')) || carte
                || root.querySelector('[data-wama-depot]');
        // « Ajouter à la file » câblé par la voie d'import de la card (geste explicite, 2026-11-25) :
        // c'est LUI qui crée ce que le dépôt créait.
        // Sinon celui que la PAGE câble, quand le port déposé suffit SEUL à l'obligation de la card
        // (`data-wama-needs` : il est dans chaque groupe) — la forme mixte du synthesizer, dont le
        // dépôt créait (2026-11-26). Un port qui ne suffit pas (l'audio du composer, l'avatarizer)
        // garde le saut : `.add` remplit la card entière.
        let ajout = carteDepot && carteDepot.querySelector('[data-entry-add="import"]');
        if (!ajout && carteDepot && fi) {
            const pane = fi.closest('[data-port-pane]');
            let needs = [];
            try { needs = JSON.parse(carteDepot.getAttribute('data-wama-needs') || '[]'); } catch (e) { needs = []; }
            const port = pane && pane.getAttribute('data-port-pane');
            // Aucune obligation (entrée FACULTATIVE, 2026-12-28) : le port déposé suffit aussi.
            if (port && needs.every(g => g.indexOf(port) >= 0)) {
                ajout = carteDepot.querySelector('[data-entry-add="page"]');
            }
        }
        return {cable: !!window._import || typeof window.WamaImport === 'function',
                instancie: !!window._import,
                depot: (carteDepot && carteDepot.getAttribute('data-wama-depot')) || 'cree',
                ajout: ajout ? ajout.id : '',
                dropzone: !!dz, champ: !!fi,
                accept: fi ? (fi.getAttribute('accept') || '') : '',
                champ_id: fi ? (fi.id || '(sans id)') : '',
                champs_total: root.querySelectorAll('input[type=file]').length,
                cards: root.querySelectorAll('.wama-card').length};
    })()"""

    # NETTOYAGE : un test qui laisse des traces ne peut pas tourner toutes les nuits. Le modèle
    # d'item de l'app est déjà connu du PreviewRegistry — on n'invente pas de table de
    # correspondance, on lit celle qui existe. Sans lui, on ne supprime rien (et on le dit).
    modele = None
    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
    except Exception:
        modele = None
    ids_avant = set()
    if modele is not None:
        try:
            ids_avant = set(modele.objects.values_list('id', flat=True))
        except Exception:
            modele = None

    temoin = None
    created_count = None
    sessions_before = _session_keys()
    # ⚠ Toute lecture ORM doit se faire AVANT `sync_playwright()` : à l'intérieur, Django
    # refuse l'accès synchrone (SynchronousOnlyOperation). Le jeton est donc préparé ici.
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                # CONNECTÉ, et pas en visiteur : l'accès aux apps dépend des rôles (axe B) et
                # du tier (axe A). En anonyme, converter renvoie 302 sur son upload — un échec
                # de DROITS qu'on lirait à tort comme un défaut d'import. Le compte de test
                # nocturne porte les rôles usuels ; s'il manque, on SKIPPE plutôt que de
                # mesurer des droits en croyant mesurer un comportement.
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()
                posts = []
                # Le CORPS des réponses en échec est capturé (2026-08-22). Sans lui, le
                # scénario disait « 400 sur /anonymizer/upload/ » sans jamais dire POURQUOI :
                # on soupçonnait la route (« alias de l'IndexView »), alors qu'elle traite bien
                # les uploads en POST — c'est la VALIDATION du fichier témoin qui refusait.
                # Un échec qui n'explique pas coûte une enquête à chaque lecture.
                def _voir(r):
                    if r.request.method != 'POST':
                        return
                    corps = ''
                    if r.status >= 400:
                        try:
                            corps = (r.text() or '')[:200].replace('\\n', ' ')
                        except Exception:
                            corps = '(corps illisible)'
                    posts.append((r.status, r.url.split('?')[0], corps))
                page.on('response', _voir)
                emitted, failed = [], []
                page.on('request', lambda r: emitted.append(r.url) if r.method == 'POST' else None)
                page.on('requestfailed', lambda r: failed.append(r.url) if r.method == 'POST' else None)
                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, url)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_timeout(1200)
                eager = _active_without_input(page)
                if eager:
                    return False, "bouton d'envoi actif sans rien de fourni : " + ' ; '.join(eager)
                etat = page.evaluate(ETAT)

                # Le CÂBLAGE n'est pas le verdict — seulement une information. Première
                # version de ce test : « pas de WamaImport → échec ». Confronté aux 10 apps,
                # il déclarait le converter EN PLACE défaillant alors qu'il importe très
                # bien, avec son propre converter.js. C'était confondre l'ADOPTION de la
                # brique commune (affaire de la grille de conformité) avec la CAPACITÉ à
                # importer (objet de ce test). Seul le comportement tranche ici.
                voie = 'brique commune' if etat['cable'] else 'JS propre à l’app'
                if not (etat['dropzone'] or etat['champ']):
                    # Surface SANS card d'entrée (médiathèque, gestionnaire de modèles,
                    # studio) : le scénario ne s'y applique pas. SKIP, pas échec — une
                    # barrière qui crie au loup sur des cas hors périmètre ne serait pas relue.
                    raise SkipScenario("aucune card d'entrée sur cette surface — "
                                       "scénario d'import non applicable")
                if etat.get('depot') == 'attache' and not etat.get('ajout'):
                    # DÉCLARÉ : ici le dépôt joint le fichier au formulaire de la card, et
                    # c'est le bouton primaire qui crée l'élément (avatarizer : audio +
                    # avatar + réglages ; imager : prompt + image de référence). Exiger une
                    # création au dépôt y mesurerait une conception, pas un défaut — les deux
                    # apps échouaient pour cette seule raison (2026-08-22). Couvrir CE geste
                    # demande de remplir la card puis de cliquer : un autre scénario.
                    raise SkipScenario(
                        "le port déposé ne suffit pas seul à créer l'élément (`data-wama-needs`) "
                        "et l'ajout est câblé par la page : il faut remplir la card entière — "
                        "c'est le geste `<app>.add`")
                if not etat['champ']:
                    # PAS un échec : une app PROMPT-PRIMAIRE (composer, imager, avatarizer en
                    # mode pipeline) n'importe pas de fichier de travail — on y saisit un texte.
                    # Le geste équivalent existe, il n'est simplement pas celui-ci.
                    raise SkipScenario(
                        f"pas de champ de fichier dans la card d'entrée "
                        f"({etat['champs_total']} ailleurs dans la page) : app sans import "
                        f"par fichier — scénario non applicable")

                temoin = _fichier_temoin(etat['accept'])
                avant = etat['cards']
                cible = etat['champ_id']
                sel = f"#{cible}" if cible and cible != '(sans id)' else 'input[type=file]'
                posts_before_deposit = len(emitted)
                page.set_input_files(sel, str(temoin))
                outstanding = lambda: len(emitted) - len(posts) - len(failed)  # noqa: E731
                _settle_posts(page, outstanding)
                if etat.get('ajout'):
                    # LE GESTE EXPLICITE (2026-11-25) : le dépôt REMPLIT la card et n'envoie rien ;
                    # « Ajouter à la file » crée. Un envoi au dépôt est le défaut que la décision retire.
                    # Jugé sur les CARDS, pas sur la moindre requête : un dépôt peut interroger le
                    # serveur sans rien créer (la détection d'un fichier de lot, mesurée le 2026-11-26
                    # sur reader et anonymizer). Ce qui est interdit, c'est un élément né au dépôt.
                    cards_after_deposit = page.evaluate(
                        "(document.querySelector('.tab-pane[data-domain].active') || document)"
                        ".querySelectorAll('.wama-card').length")
                    if cards_after_deposit > avant:
                        sent = [u.split('://', 1)[-1].split('/', 1)[-1] for u in emitted[posts_before_deposit:]]
                        return False, (f"le dépôt sur {etat['champ_id']} a créé {cards_after_deposit - avant} "
                                       f"card(s) AVANT « Ajouter à la file » (envoyé : {sent}) — un dépôt ne "
                                       "crée plus rien")
                    add_button = page.locator(f"#{etat['ajout']}")
                    if add_button.is_disabled():
                        return False, (f"fichier déposé, « Ajouter à la file » (#{etat['ajout']}) reste GRISÉ "
                                       f"({add_button.get_attribute('title') or 'sans motif'})")
                    add_button.click()
                    page.wait_for_timeout(300)
                    _settle_posts(page, outstanding)
                confirmations = _confirm_proposals(page, sel, outstanding)
                apres = page.evaluate("(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length")
                dit = _messages_a_l_ecran(page)
                envoyes = [f"{s} {u.rsplit('/', 2)[-2]}/" for s, u, _c in posts]
            finally:
                navigateur.close()
    except SkipScenario:
        # Un SKIP DÉLIBÉRÉ traverse tel quel. Sans cette clause il retombait dans le `except
        # Exception` ci-dessous et ressortait préfixé « navigateur/serveur indisponible » —
        # un motif FAUX collé sur des raisons parfaitement établies (« aucune card d'entrée »,
        # « data-wama-depot=attache »). Un rapport qui invente la cause d'un skip apprend à
        # se méfier de tous les skips (mesuré le 2026-08-22 sur les 5 skips de la passe).
        raise
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        if temoin:
            try:
                temoin.unlink()
            except OSError:
                pass
        _drop_new_sessions(sessions_before)
        if modele is not None:
            try:
                crees = _born_since(modele, ids_avant)
                created_count = len(crees)
                if crees:
                    _purge_created(modele, crees)
                    _nettoyes.append(len(crees))
            except Exception:
                pass

    if not emitted:
        return False, (f"dépôt sur {etat['champ_id']} ({etat['champs_total']} champ(s) fichier "
                       f"dans la page) : AUCUNE requête émise — "
                       + (f"l'app a répondu à l'écran : « {dit} »" if dit else
                          "la zone de dépôt existe mais RIEN NE L'ÉCOUTE. Défaut silencieux : ni "
                          "erreur console, ni message ; c'est l'état exact d'une app générée "
                          "sans couche JS."))
    if len(emitted) > len(posts) + len(failed):
        return False, (f"{len(emitted) - len(posts) - len(failed)} requête(s) émise(s) restée(s) "
                       f"sans réponse après 90 s ({', '.join(envoyes[:3]) or 'aucune réponse'})")
    echecs = [f"{s} {u}" + (f" → {c}" if c else '') for s, u, c in posts if s >= 400]
    echecs += [f"échec réseau {u}" for u in failed]
    if echecs:
        return False, f"requêtes en échec : {' | '.join(echecs[:2])}"
    trace = f" ; {sum(_nettoyes)} élément(s) de test supprimé(s)" if _nettoyes else \
            ("" if modele is not None else " ; ⚠ modèle inconnu du PreviewRegistry : rien nettoyé")
    trace += f" ; « Ajouter » cliqué {confirmations} fois (proposition de la card)" \
        if confirmations else ""
    # La BASE compte quand le modèle d'élément est connu (doctrine du scénario de dossier : une
    # page qui ne montre pas ses éléments en `.wama-card` — la médiathèque — n'en crée pas moins).
    if created_count is not None:
        if created_count == 0:
            return False, (f"requête(s) acceptée(s) ({', '.join(envoyes[:3])}) mais aucun "
                           f"élément en base ({avant} → {apres} cards)" + trace)
        return True, (f"{created_count} élément(s) créé(s) en base ({avant} → {apres} cards ; "
                      f"{', '.join(envoyes[:3])} ; voie : {voie}){trace}")
    if apres <= avant:
        return False, (f"requête(s) acceptée(s) ({', '.join(envoyes[:3])}) mais aucun élément "
                       f"n'apparaît ({avant} → {apres}) — contrat de réponse ou rafraîchissement"
                       + trace)
    return True, (f"élément créé ({avant} → {apres} cards ; {', '.join(envoyes[:3])} ; "
                  f"voie : {voie}){trace}")


def register_import_scenarios():
    """Enregistre un scénario `<app>.import` par app disposant d'une page d'index.

    Déduit des URL comme `register_ui_scenarios` — aucune liste à tenir, donc toute app
    NOUVELLE (générée comprise) est couverte le jour où elle expose son index.
    """
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.import", app=label, stage="ui",
            description=f"Card d'entrée {label} : un dépôt remplit la card, « Ajouter à la file » crée un élément",
            run=(lambda p=path, a=label: (lambda ctx: check_app_import(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Geste 7 : CRÉER PAR LE BOUTON PRIMAIRE de la card d'entrée ─────────────────────────────
#
# Le geste que `<app>.import` laisse explicitement de côté (« la card DÉCLARE attache… un autre
# scénario »). Écrit le 2026-10-01, le jour où imager, avatarizer, composer et synthesizer sont
# passés sur la brique commune `WamaApp.addToQueue` — un portage qu'AUCUN geste nocturne
# n'exerçait : il avait été mesuré une fois, à la main, et rien n'aurait vu sa régression.
# Il n'était plus un geste GPU depuis le 2026-09-29 (règle des deux temps : le bouton AJOUTE,
# ▶ lance) — et c'est précisément ce que le scénario VÉRIFIE, car c'est ce qui l'autorise à
# tourner chaque nuit sur un GPU partagé.
_ADD_PROBE = """(() => {
    // La card d'entrée et son « Ajouter à la file » (`[data-entry-add]`) — rendu par la card commune
    // pour TOUTE app depuis le geste explicite (2026-11-25, décision de Fabien : un dépôt remplit la
    // card, seuls ses boutons créent), câblé par la page (`page`) ou par sa voie d'import (`import`).
    for (const card of (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('[data-wama-depot]')) {
        const btn = card.querySelector('[data-entry-add]');
        if (!btn || !btn.id) continue;
        const prompt = card.querySelector('textarea');
        // Câblé par la voie d'import : le port PRINCIPAL requis est celui que le dépôt remplissait
        // (`_fill_required_ports` ne vise que les autres) — le geste le remplit avant de cliquer.
        // Requis « l'un OU l'autre » (l'enhancer : audio OU image-vidéo), le premier du groupe
        // (`is-one-of-first`), la règle de `_fill_required_ports`.
        let work = '';
        if (btn.dataset.entryAdd === 'import') {
            const pane = [...card.querySelectorAll('.wama-port-pane.is-required[data-port-kind="file"],'
                                                   + '.wama-port-pane.is-one-of-first[data-port-kind="file"]')]
                .find(p => !p.querySelector('[data-port-import-self]'));
            work = pane ? (pane.dataset.portInput || '') : '';
        }
        return {btn_id: btn.id, prompt_id: prompt ? prompt.id : '', work_input: work,
                depot: card.getAttribute('data-wama-depot'),
                cards: (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length};
    }
    return null;
})()"""
_ADD_TEXT = 'wama témoin — un essai court'
_LAUNCHED = {'RUNNING', 'STARTED', 'PROCESSING', 'SUCCESS'}


def check_app_add(app: str, url_path: str):
    """La card d'entrée CRÉE-t-elle un élément par son bouton primaire, SANS le lancer ? (ok, detail).

    Consigne saisie (et les autres ports REQUIS remplis de témoins — l'avatar de l'avatarizer),
    clic sur le bouton : une requête acceptée, UN élément en base, EN ATTENTE (jamais lancé à la
    création), aucune erreur JS. Les éléments créés sont supprimés en sortie, et rien d'autre.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    model = None
    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        model = _element_model(app)
        ids_before = set(model.objects.values_list('id', flat=True)) if model is not None else set()
    except Exception:
        model, ids_before = None, set()
    if model is None:
        raise SkipScenario("modèle d'élément inconnu du PreviewRegistry — ni l'élément créé ni "
                           "son état ne sont lisibles, et rien ne pourrait être nettoyé")
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")

    sessions_before = _session_keys()
    witnesses, js_errors, created = [], [], []
    post = probe = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': token,
                                      'domain': '127.0.0.1', 'path': '/'}])
                page = context.new_page()
                page.on('pageerror', lambda exc: js_errors.append(str(exc)[:160]))
                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                wrong_page = _exiger_la_page(page, resp, url)
                if wrong_page:
                    return wrong_page
                page.wait_for_timeout(800)
                probe = page.evaluate(_ADD_PROBE)
                if not probe:
                    raise SkipScenario("aucune card d'entrée à bouton primaire sur cette surface — "
                                       "la création y passe par le dépôt (`<app>.import`)")
                witnesses = _fill_required_ports(page)
                if probe.get('work_input'):
                    work = page.locator(f"#{probe['work_input']}")
                    witness = _fichier_temoin(work.get_attribute('accept') or '')
                    witnesses.append(witness)
                    work.set_input_files(str(witness))
                if probe['prompt_id']:
                    page.fill(f"#{probe['prompt_id']}", _ADD_TEXT)
                    page.dispatch_event(f"#{probe['prompt_id']}", 'input')
                page.wait_for_timeout(500)
                button = page.locator(f"#{probe['btn_id']}")
                if button.is_disabled():
                    return False, (f"bouton primaire #{probe['btn_id']} GRISÉ avec une consigne et "
                                   f"les ports requis remplis ({button.get_attribute('title') or 'sans motif'})")
                # Le motif d'un refus CÔTÉ CLIENT (validation, URL non prise en charge) passe par
                # un toast : on le capte, pour qu'un clic sans requête dise POURQUOI.
                page.evaluate("""() => new MutationObserver(ms => ms.forEach(m => m.addedNodes
                    .forEach(n => { if (n.className === 'wama-toast')
                        (window.__wamaToasts = window.__wamaToasts || []).push(n.textContent); })))
                    .observe(document.body, {childList: true})""")
                from playwright.sync_api import TimeoutError as PlaywrightTimeout
                try:
                    with page.expect_response(lambda r: r.request.method == 'POST',
                                              timeout=20000) as info:
                        button.click()
                except PlaywrightTimeout:
                    # Un bouton MORT n'est pas un serveur indisponible : c'est le défaut même
                    # que ce geste existe pour voir (contre-épreuve du 2026-10-01 : sans ce
                    # cas, un bouton sans écouteur sortait en SKIP « navigateur indisponible »).
                    said = page.evaluate('() => window.__wamaToasts || []')
                    return False, (f"clic sur #{probe['btn_id']} : AUCUNE requête émise"
                                   + (f" — l'écran dit « {said[-1][:140]} »" if said else
                                      " et rien n'est dit à l'écran (bouton sans effet)"))
                answer = info.value
                body = ''
                if answer.status >= 400:
                    try:
                        body = (answer.text() or '')[:200].replace('\n', ' ')
                    except Exception:
                        body = '(corps illisible)'
                post = (answer.status, answer.url.split('?')[0].split('://', 1)[-1].split('/', 1)[-1], body)
                page.wait_for_timeout(2500)   # toast, insertion de la card ou rechargement
                try:
                    page.wait_for_load_state('networkidle', timeout=15000)
                except Exception:
                    pass
            finally:
                browser.close()
    except SkipScenario:
        raise
    except Exception as exc:
        raise SkipScenario(_motif_skip(exc))
    finally:
        _drop_new_sessions(sessions_before)
        # APRÈS le navigateur : l'ORM est refusé à l'intérieur de `sync_playwright()`.
        try:
            born = _born_since(model, ids_before)
            created = [(o.pk, str(getattr(o, 'status', '') or '').upper())
                       for o in model.objects.filter(pk__in=born)]
            _purge_created(model, born)
        except Exception:
            pass
        # Les témoins se suppriment APRÈS l'envoi : le navigateur relit le fichier à l'envoi.
        for w in witnesses:
            try:
                w.unlink()
            except OSError:
                pass

    if js_errors:
        return False, f"erreur(s) JS : {' | '.join(js_errors[:2])}"
    status, path, body = post
    if status >= 400:
        return False, f"ajout REFUSÉ : {status} /{path}" + (f" → {body}" if body else '')
    if not created:
        return False, f"requête acceptée ({status} /{path}) mais AUCUN élément en base"
    launched = [f"#{pk} {st}" for pk, st in created if st in _LAUNCHED]
    if launched:
        return False, (f"élément LANCÉ à la création ({', '.join(launched)}) — la règle des deux "
                       f"temps veut qu'on ajoute, puis que ▶ lance (CARD_DESIGN §11.11)")
    if len(created) != 1:
        return False, f"{len(created)} éléments créés pour UN clic : {created}"
    pk, st = created[0]
    return True, (f"élément #{pk} créé {st or 'sans statut'} par #{probe['btn_id']} "
                  f"({status} /{path} ; card `{probe['depot']}`"
                  + (f" ; {len(witnesses)} port(s) requis rempli(s)" if witnesses else '')
                  + ") ; supprimé en sortie")


def register_add_scenarios():
    """`<app>.add` (geste 7) pour chaque app à page d'index — déduit des URL, comme `.import` :
    une app NOUVELLE (générée comprise) est couverte le jour où elle expose son index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.add", app=label, stage="ui",
            description=f"Card d'entrée {label} : le bouton primaire ajoute un élément sans le lancer",
            run=(lambda p=path, a=label: (lambda ctx: check_app_add(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Geste 14, part « ENVOYER VERS » : importer depuis le gestionnaire de fichiers ───────
#
# Le seul chemin d'import qui ne PART PAS de l'app : on est dans le gestionnaire de fichiers,
# on fait un clic droit sur un fichier, et le sous-menu « Envoyer vers… » propose les apps
# capables de le recevoir. Deux moitiés que rien n'oblige à coïncider, et c'est tout l'objet
# du scénario :
#   • le MENU est bâti côté client depuis `WAMA_APP_CATALOG.input_extensions` — la déclaration
#     de l'app, injectée pour TOUTES les entrées du catalogue ;
#   • la RÉCEPTION est côté serveur (`filemanager.views.api_import_to_app`), qui dispatche vers
#     un `import_to_<app>` écrit à la main.
# Une app peut donc être OFFERTE sans être RECEVABLE. Un test qui posterait sur l'endpoint ne
# le verrait jamais : il faut passer par le menu, c'est-à-dire par le geste.
def _extensions_joined_to_the_card(app: str, uid, exts) -> list:
    """Celles de `exts` que « Envoyer vers… » offre de JOINDRE à la card de l'app, faute d'en créer un
    élément (`send_to.attaching_apps`, 2026-12-26) ; [] pour toute autre app."""
    from django.contrib.auth import get_user_model
    from wama.common.services.send_to import attaching_apps
    user = get_user_model().objects.get(pk=uid)
    return [e for e in exts if app in {a for a, _paths in attaching_apps(user, ['x.' + e.lstrip('.')])}]


#: Où un fichier envoyé s'est joint : le port de la card qui le désigne.
_JOINED_PORT = """(name) => { const i = [...document.querySelectorAll('input[type=file]')]
  .find(i => (i.dataset.designatedPath || '').split('/').pop() === name); return i ? i.id : null; }"""


def _joined_to_the_card(page, name: str, url_path: str, posted, label: str):
    """(ok, detail) — la page de l'app s'est ouverte, le fichier est sur un port, rien n'est importé."""
    try:
        page.wait_for_function(_JOINED_PORT, arg=name, timeout=30000)
    except Exception:
        return False, (f"« Envoyer vers {label} » : aucun port de la card ne porte {name} "
                       f"(page ouverte : {page.url}) — l'écran dit « {_messages_a_l_ecran(page)[:160]} »")
    if url_path.rstrip('/') not in page.url:
        return False, f"le fichier est joint, mais sur {page.url} et non sur {url_path}"
    if posted:
        return False, f"le fichier est joint ET importé ({posted[0]}) : deux arrivées pour un envoi"
    return True, (f"menu → {label} : sa page s'ouvre, le fichier joint au port "
                  f"#{page.evaluate(_JOINED_PORT, name)}, rien n'est importé ni créé")


def check_app_send_to(app: str, url_path: str):
    """« Envoyer vers <app> » depuis le gestionnaire de fichiers crée-t-il un élément — ou, pour une
    app qu'un fichier seul ne lance pas, le JOINT-il à sa card ? (ok, detail)."""
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    from wama.common.app_registry import APP_CATALOG, app_identity
    spec = APP_CATALOG.get(app) or {}
    exts = list(spec.get('input_extensions') or ())
    libelle = app_identity(app)['label']
    if not exts:
        raise SkipScenario("l'app ne déclare aucune extension d'entrée : elle ne peut pas "
                           "apparaître au menu « Envoyer vers… » — geste non applicable")
    # La page d'un DOMAINE mesure l'arrivée dans CE domaine (`_page_domain_extensions`).
    exts = _page_domain_extensions(app, exts, outside_card=True)
    if not exts:
        raise SkipScenario("aucun fichier envoyé à l'app n'arrive dans le domaine de cette page "
                           "(`arrival_domain` : le premier domaine qui prend sa nature) — "
                           "« Envoyer vers… » remplit un autre domaine")

    # Deux conditions, pas une : accepter des extensions ne suffit pas, encore faut-il que le
    # gestionnaire de fichiers sache REMPLIR l'app (`filemanager.views.IMPORTERS`). Depuis le
    # 2026-08-28 le menu est bâti sur les DEUX. On lit ici la seconde — mais on ne SORT PAS
    # tout de suite : une app sans importeur doit être ABSENTE du menu, et c'est justement ce
    # qu'il faut aller vérifier à l'écran. Sortir avant le clic droit rendrait le scénario
    # aveugle à la réapparition du défaut qu'il vient de faire fermer.
    try:
        from wama.filemanager.views import receivable_apps
        recevable = app in receivable_apps()
    except Exception:
        recevable = True   # registre illisible : on mesure comme avant, sans rien présumer
    DETTE = (f"aucun importeur `import_to_{app}` au registre du gestionnaire de fichiers : "
             f"l'app ACCEPTE {', '.join(exts[:4])} mais rien ne sait la remplir depuis "
             "l'explorateur, et le menu ne la propose donc pas (VÉRIFIÉ à l'écran) — "
             "geste non câblé, dette ouverte")

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")
    uid = _test_account_id(app)
    if not uid:
        raise SkipScenario("id du compte de test illisible — sans lui, aucun dossier à peupler")

    joined = [] if recevable else _extensions_joined_to_the_card(app, uid, exts)
    exts = joined or exts

    # Le témoin est déposé dans le dossier TEMPORAIRE du compte de test — le seul emplacement
    # que `is_path_allowed` ouvre hors dossiers d'app, donc celui d'un vrai fichier utilisateur.
    modele = None
    ids_avant = set()
    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
        ids_avant = set(modele.objects.values_list('id', flat=True))
    except Exception:
        modele = None

    source = _fichier_temoin(','.join(e if e.startswith('.') else f'.{e}' for e in exts))
    dossier = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    dossier.mkdir(parents=True, exist_ok=True)
    temoin = dossier / f'envoyer_vers_{app}{source.suffix}'
    temoin.write_bytes(source.read_bytes())
    source.unlink(missing_ok=True)

    ARBRE = "#filemanager-tree"
    detail_menu, poste, cree_ailleurs = '', [], []
    sessions_before = _session_keys()
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()

                def _voir(r):
                    if r.request.method == 'POST' and '/filemanager/api/import' in r.url:
                        corps = ''
                        try:
                            corps = (r.text() or '')[:200]
                        except Exception:
                            corps = '(corps illisible)'
                        poste.append((r.status, corps))
                page.on('response', _voir)

                # Le gestionnaire de fichiers N'A PAS de page à lui : c'est un volet gauche
                # inclus par `base.html` sur TOUTES les pages (`filemanager/sidebar.html`).
                # On l'atteint donc depuis la page de l'app elle-même — ce qui est aussi le
                # geste réel : on est dans l'app, on va chercher un fichier dans l'explorateur.
                # Une app qui JOINT s'ouvre d'elle-même : le geste part alors d'une AUTRE page.
                start_path = '/' if joined else url_path
                resp = page.goto(f"{BASE_URL.rstrip('/')}{start_path}",
                                 wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, start_path)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_selector(f'{ARBRE} .jstree-anchor', timeout=20000)

                # DÉPLIER le dossier « Temporaires » par l'API de l'arbre. C'est de
                # l'ÉCHAFAUDAGE, pas le geste : le geste mesuré est le clic droit et le
                # sous-menu. Ouvrir un dossier par l'API évite de dépendre du rang du nœud
                # dans un arbre dont le contenu varie d'une nuit à l'autre.
                page.wait_for_function(TEMP_READY, timeout=20000)
                page.evaluate("() => FileManager.tree.open_node('section_user')")
                cible = f'{ARBRE} .jstree-anchor:text-is("{temoin.name}")'
                try:
                    page.wait_for_selector(cible, timeout=15000)
                except Exception:
                    return False, (f"le témoin déposé dans users/{uid}/temp n'apparaît pas dans "
                                   f"l'arbre ({temoin.name}) — l'arbre ne montre pas les fichiers "
                                   "du dossier temporaire, ou ne s'est pas rafraîchi")

                page.click(cible, button='right')
                # Depuis le 2026-09-14 le menu de l'arbre est la brique COMMUNE `WamaCardMenu`
                # (c'était le `vakata-context` de jsTree). Son sous-menu s'ouvre en CASCADE, au
                # survol, à côté du menu parent qui reste ouvert : le geste mesuré reste donc
                # « survoler « Envoyer vers… » puis cliquer l'app ».
                menu = '.wama-card-menu'
                try:
                    page.wait_for_selector(f'{menu}:visible', timeout=8000)
                except Exception:
                    return False, "le clic droit sur un fichier n'ouvre aucun menu contextuel"

                entree = page.query_selector(f'{menu} .wama-cm-item:has-text("Envoyer vers")')
                if not entree:
                    if not recevable:
                        raise SkipScenario(DETTE)
                    libelles = page.evaluate(
                        "() => [...document.querySelectorAll('.wama-card-menu .wama-cm-item')]"
                        ".map(a => a.textContent.trim()).filter(Boolean).slice(0, 12)")
                    return False, ("le menu contextuel n'offre pas « Envoyer vers… » sur un "
                                   f"fichier {temoin.suffix} que l'app DÉCLARE accepter "
                                   f"({', '.join(exts[:4])}…) — entrées vues : {libelles}")
                entree.hover()
                # Le sous-menu est résolu au SERVEUR depuis le 2026-09-14 (`WamaSendTo`) : on
                # attend qu'il ait fini de charger (« Recherche… ») plutôt qu'un délai fixe, qui
                # mesurerait la latence du réseau au lieu du geste.
                try:
                    page.wait_for_selector(f'{menu}.wama-cm-sous', timeout=5000)
                    page.wait_for_function(
                        "() => !document.querySelector('.wama-cm-sous .fa-spinner')", timeout=15000)
                except Exception:
                    return False, ("survoler « Envoyer vers… » n'ouvre pas son sous-menu, ou il ne "
                                   "finit pas de se charger")

                # Un résolveur serveur EN PANNE rend « Indisponible ». Sans ce contrôle, une app sans
                # importeur (absente à juste titre) et un serveur cassé donnaient le MÊME skip
                # attendu — le contrôle inverse ne distinguait plus rien (audit du 14/09).
                if page.query_selector(f'{menu}.wama-cm-sous .wama-cm-attente:has-text("Indisponible")'):
                    return False, ("« Envoyer vers… » : le résolveur serveur ne répond pas (sous-menu "
                                   "« Indisponible ») — ni présence ni absence d'une app ne se mesure")

                # Le sous-menu porte le LIBELLÉ de l'app (APP_CATALOG.label), pas son id. On vise
                # le `<span>` du libellé : `:text-is` retient le plus PETIT élément porteur du
                # texte, donc jamais le bouton qui l'enveloppe avec son icône.
                choix = page.query_selector(f'{menu} .wama-cm-item > span:text-is("{libelle}")')
                if joined:
                    if not choix:
                        return False, (f"« Envoyer vers… » n'offre pas {libelle}, dont la card prend "
                                       f"pourtant {temoin.suffix}")
                    choix.click()
                    return _joined_to_the_card(page, temoin.name, url_path, poste, libelle)
                if not recevable:
                    # Le contrôle INVERSE, et c'est lui qui garde la porte fermée : une app que
                    # le serveur ne sait pas remplir ne doit PAS être proposée. Le mesurer ici
                    # coûte le même clic droit ; ne pas le mesurer laisserait le défaut revenir
                    # au premier ajout d'app sans que rien ne le dise.
                    if choix:
                        return False, (f"« Envoyer vers… » propose {libelle}, mais AUCUN "
                                       f"`import_to_{app}` n'existe côté serveur : l'envoi sera "
                                       "refusé (400) après avoir été offert — les deux moitiés "
                                       "du geste ont recommencé à diverger")
                    raise SkipScenario(DETTE)
                if not choix:
                    offerts = page.evaluate(
                        "() => [...document.querySelectorAll('.wama-card-menu .wama-cm-item')]"
                        ".map(a => a.textContent.trim()).filter(Boolean)")
                    return False, (f"« Envoyer vers… » n'offre pas {libelle} alors que l'app "
                                   f"DÉCLARE accepter {temoin.suffix} — offert : {offerts}")
                choix.click()
                page.wait_for_timeout(3500)
                detail_menu = f"menu → {libelle}"
            finally:
                navigateur.close()
    except SkipScenario:
        raise
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        _drop_new_sessions(sessions_before)
        temoin.unlink(missing_ok=True)
        if modele is not None:
            try:
                crees = _born_since(modele, ids_avant)
                if crees:
                    # L'import COPIE le fichier dans le dossier d'entrée de l'app : supprimer
                    # la ligne ne suffit pas, la copie resterait sur disque nuit après nuit. La
                    # purge commune efface ce que la card porte (sa copie comprise), jamais un
                    # fichier qu'elle ne faisait que désigner (`_purge_created`).
                    _purge_created(modele, crees)
                    cree_ailleurs.append(len(crees))
            except Exception:
                pass

    if not poste:
        return False, (f"{detail_menu} : AUCUNE requête d'import émise — le menu propose "
                       "l'envoi, mais le clic ne poste rien")
    refus = [f"HTTP {s} → {c}" for s, c in poste if s >= 400]
    if refus:
        return False, (f"le menu OFFRE « Envoyer vers {libelle} », le serveur REFUSE : "
                       f"{' | '.join(refus[:2])} — les deux moitiés du geste ne sont pas "
                       "bâties sur la même source (menu : catalogue d'apps ; serveur : liste "
                       "écrite à la main dans `api_import_to_app`)")
    if modele is None:
        return True, (f"{detail_menu} : requête acceptée ({poste[0][0]}) ; ⚠ modèle inconnu du "
                      "PreviewRegistry — création non vérifiée, rien nettoyé")
    if not cree_ailleurs:
        return False, (f"{detail_menu} : requête acceptée ({poste[0][0]}) mais AUCUN élément "
                       f"n'apparaît dans {app} — l'import répond bien et ne crée rien")
    return True, (f"{detail_menu} : {sum(cree_ailleurs)} élément(s) créé(s) depuis le "
                  f"gestionnaire de fichiers, puis nettoyé(s)")


def register_send_to_scenarios():
    """Enregistre un scénario `<app>.send_to` par app d'index — geste 14, part « Envoyer vers »."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.send_to", app=label, stage="ui",
            description=f"« Envoyer vers {label} » depuis le gestionnaire de fichiers",
            run=(lambda p=path, a=label: (lambda ctx: check_app_send_to(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Geste 14, part « glisser depuis l'ARBRE » sur la card v4 (2026-09-30) ──────────────
#
# POURQUOI CE GESTE. La revérification demandée par Fabien le 2026-09-30 (« tout est ok, rien
# n'est perdu, rien n'est oublié, rien n'est cassé ») a trouvé TROIS défauts du glisser depuis
# l'explorateur sur la card v4, invisibles depuis le 29/09 parce qu'aucun geste ne le mesurait :
# la tuile Lot envoyait le fichier à l'import serveur (un lot devenait un fichier de TRAVAIL :
# 2 éléments créés par un `.txt`), une tuile de port désignait n'importe quel fichier (un
# `.txt` devenait la mélodie de référence), et `findDropZoneAt` prenait la tuile MASQUÉE d'un
# onglet inactif pour une card repliée. Le glisser jstree n'a pas de `dataTransfer` natif :
# on le rejoue par les événements `dnd_move/dnd_stop.vakata` que le gestionnaire écoute — ce
# sont SES écouteurs qui décident, pas le scénario.
# Témoins : le dossier temporaire du compte de test (fichier local, DÉSIGNÉ) ET un dossier
# CONNECTÉ jetable (`MountedFolder`, fichier matérialisé ou importé en copie).

_TREE_DROP = """async ({sel, files}) => {
  const el = document.querySelector(sel);
  if (!el) return 'cible absente : ' + sel;
  const r = el.getBoundingClientRect();
  if (!r.width) return 'cible masquée : ' + sel;
  const ev = {pageX: r.left + r.width / 2 + window.scrollX, pageY: r.top + r.height / 2 + window.scrollY};
  window._fileManagerDragData = Object.assign({files: files}, files[0]);
  jQuery(document).trigger('dnd_move.vakata', [{event: ev, helper: jQuery('<div>')}]);
  jQuery(document).trigger('dnd_stop.vakata', [{event: ev}]);
  return '';
}"""

_TREE_TILES = """() => [...document.querySelectorAll('[data-wama-ports]')].map(card => {
  const tiles = [];
  card.querySelectorAll('[data-port-pane]').forEach(pane => {
    const lot = pane.querySelector('[data-lot-import]');
    const self = pane.querySelector('[data-port-import-self]');
    const work = pane.querySelector('.drop-zone[id]:not([data-port-import-self]):not([data-lot-import])');
    const zone = lot || self || work;
    if (!zone) return;
    const input = lot ? zone.querySelector('[data-lot-input]') : (document.getElementById(pane.dataset.portInput) || zone.querySelector('input[type=file]'));
    tiles.push({pane: pane.dataset.portPane, kind: lot ? 'lot' : (self ? 'port' : 'work'),
                sel: lot ? '[data-lot-import]' : (self ? '[data-port-pane="' + pane.dataset.portPane + '"] [data-port-import-self]' : '#' + zone.id),
                input: input ? input.id : '', accept: input ? (input.getAttribute('accept') || '') : ''});
  });
  // Plusieurs cards par page (imager image/vidéo, enhancer image-vidéo/audio) : chacune dans un
  // ONGLET de domaine — on note lequel, pour l'afficher avant de mesurer sa card.
  const pane = card.closest('.tab-pane');
  return {id: card.id, depot: card.dataset.wamaDepot, tab: pane ? pane.id : '',
          domain: pane ? (pane.dataset.domain || '') : '', tiles: tiles};
})"""

_TREE_STATE = """(inputId) => {
  const bar = [...document.querySelectorAll('[id$="DetectBar"]')].find(b => b.style.display !== 'none');
  const i = inputId && document.getElementById(inputId);
  return {bar: bar ? parseInt((bar.querySelector('[id$="DetectedCount"]') || {}).textContent || '0', 10) : 0,
          files: i && i.files ? i.files.length : 0, designated: i ? (i.dataset.designatedPath || '') : '',
          toasts: (window.__wamaToasts || []).slice()};
}"""

_TREE_RESET = """() => {
  const c = [...document.querySelectorAll('[id$="CancelBar"]')].find(b => b.offsetParent); if (c) c.click();
  document.querySelectorAll('[data-wama-ports] input[type=file]').forEach(i => { try { i.value = ''; } catch (e) {}
    delete i.dataset.designatedPath; delete i.dataset.designatedName; });
  document.querySelectorAll('[data-wama-ports] [data-files-back]').forEach(b => b.click());
  window.__wamaToasts = [];
}"""


def _accepts_like_js(accept: str, name: str, mime: str) -> bool:
    """Même règle que `WamaImport.accepts` (le JS), pour CHOISIR les témoins côté scénario."""
    tokens = [t.strip().lower() for t in (accept or '').split(',') if t.strip()]
    if not tokens or '*/*' in tokens or '*' in tokens:
        return True
    return any(name.lower().endswith(t) if t.startswith('.') else
               (mime.startswith(t[:-1]) if t.endswith('/*') else mime == t) for t in tokens)


def check_app_tree_drop(app: str, url_path: str):
    """Glisser un fichier de l'ARBRE sur chaque tuile de la card v4 fait-il ce que la tuile promet ?

    Rend (ok, detail). Attendus, par tuile DÉCLARÉE par la card (jamais par nom d'app) :
      • tuile de travail, card qui CRÉE : un élément par le fichier local (désigné) ET par le
        fichier du dossier connecté (copié) ;
      • tuile de travail, card qui ATTACHE : le fichier rejoint l'input du port, rien n'est créé ;
      • tuile de port (référence, travail secondaire) : un fichier admis est DÉSIGNÉ, un fichier
        hors `accept` est REFUSÉ et le refus est DIT ;
      • tuile Lot : un lot ouvre la barre (N éléments annoncés, rien de créé) ; un fichier qui
        n'est pas un lot (depuis le dossier connecté) est REFUSÉ et dit, rien de créé.
    """
    import shutil
    import tempfile
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    session_key = _test_session_key(app)
    uid = _test_account_id(app)
    if not session_key or not uid:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    # TOUS les modèles de l'app qui appartiennent à un utilisateur, pas seulement le principal
    # (`PreviewRegistry`) : la card AUDIO de l'enhancer crée des `AudioEnhancement`, que ni ce
    # compte ni la garde du harnais ne voyaient — un élément créé aurait été lu « rien créé » et
    # laissé en base. Relevé des ids du compte de test, nettoyage en sortie de ce que la garde ne
    # couvre pas (2026-09-30).
    from django.apps import apps as django_apps

    def _owned_models():
        try:
            config = django_apps.get_app_config(app)
        except LookupError:
            return []
        return [m for m in config.get_models() if 'user' in {f.name for f in m._meta.fields}]

    def snapshot():
        return _in_plain_thread(lambda: {m: set(m.objects.filter(user_id=uid).values_list('id', flat=True))
                                          for m in _owned_models()}, timeout=20)

    def count_items():
        return sum(len(ids) for ids in snapshot().values())

    def remove_new(before):
        from wama.common.utils.queue_duplication import safe_delete_file

        def _run():
            removed = 0
            for m, ids in snapshot().items():
                new = set(ids) - before.get(m, set())
                files = [f.name for f in m._meta.fields
                         if f.get_internal_type() in ('FileField', 'ImageField')]
                for obj in m.objects.filter(id__in=new):
                    for name in files:
                        if getattr(obj, name, None):
                            safe_delete_file(obj, name)
                    obj.delete()
                    removed += 1
            return removed
        return _in_plain_thread(_run, timeout=60)

    items_before = snapshot()

    temp_rel = f'users/{uid}/temp/tree_drop_{app}'
    temp_dir = Path(settings.MEDIA_ROOT) / temp_rel
    mounted_dir = Path(tempfile.mkdtemp(prefix='wama_tree_drop_'))
    witnesses = {}
    for ext, mime in (('.png', 'image/png'), ('.wav', 'audio/x-wav'), ('.txt', 'text/plain')):
        src_file = _fichier_temoin(ext)
        for folder in (temp_dir, mounted_dir):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f'temoin{ext}').write_bytes(src_file.read_bytes())
        src_file.unlink(missing_ok=True)
        witnesses[ext] = mime
    from wama.filemanager.models import MountedFolder
    mount = _in_plain_thread(lambda: MountedFolder.objects.create(
        user_id=uid, name=f'tree_drop_{app}', local_path=str(mounted_dir)), timeout=20)

    def drag_file(ext, mounted=False):
        path = f'mounts/{mount.pk}/temoin{ext}' if mounted else f'{temp_rel}/temoin{ext}'
        return {'path': path, 'name': path.split('/')[-1], 'mime': witnesses.get(ext, 'text/plain')}

    passed, failed = [], []
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    try:
        with _garde_de_montage(app, 'tree_drop') as cleaned:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                    context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': session_key,
                                           'domain': '127.0.0.1', 'path': '/'}])
                    page = context.new_page()
                    js_errors = []
                    page.on('pageerror', lambda e: js_errors.append(str(e)))
                    page.on('dialog', lambda d: d.dismiss())
                    resp = page.goto(url, wait_until='networkidle', timeout=45000)
                    wrong_page = _exiger_la_page(page, resp, url_path)
                    if wrong_page:
                        return wrong_page
                    cards = page.evaluate(_TREE_TILES) or []
                    if not cards:
                        raise SkipScenario("pas de card d'entrée v4 sur cette page — le glisser vers une "
                                           "card v3 passe par sa zone unique, mesurée par `<app>.import`")
                    if any(t['kind'] == 'lot' for c in cards for t in c['tiles']):
                        (temp_dir / 'lot.txt').write_text(page.evaluate(_GABARIT_DE_LOT) or '', encoding='utf-8')

                    def show_card(card):
                        """L'onglet de DOMAINE qui porte la card (imager vidéo, enhancer audio)."""
                        # Deux formes d'onglets, toutes deux déclarées : Bootstrap (imager :
                        # `[data-bs-target]`) et la brique commune des domaines (`WamaModes`,
                        # enhancer : `.wm-domain[data-domain]`, qui lit le `data-domain` du pane).
                        # Depuis le 2026-11-12 le domaine se choisit par un LIEN sous le titre
                        # (`_page_domain.html`, une adresse par domaine) : on le suit — les deux
                        # formes d'onglets ne restent que pour une page servie d'avant.
                        if card['domain'] and page.evaluate(
                                "(d) => { const n = document.querySelector('[data-wama-page-domain]');"
                                " return !!n && n.dataset.wamaPageDomain !== d; }", card['domain']):
                            page.locator('.wama-page-domain-link:has([data-domain-count="%s"])'
                                         % card['domain']).first.click()
                            page.wait_for_load_state('networkidle')
                            page.wait_for_timeout(800)
                            return
                        if card['tab'] and not page.evaluate(
                                "(id) => document.getElementById(id).classList.contains('active')", card['tab']):
                            trigger = (f'.wm-domain[data-domain="{card["domain"]}"], ' if card['domain'] else '') \
                                      + f'[data-bs-target="#{card["tab"]}"], [href="#{card["tab"]}"]'
                            page.locator(trigger).first.click()
                            page.wait_for_timeout(400)

                    def gesture(label, tile, dragged, expect):
                        label = f"{card['id']} · {label}" if len(cards) > 1 else label
                        page.wait_for_load_state('networkidle')
                        show_card(card)       # avant l'observateur : changer de domaine change de page
                        # Observateur armé sur un DRAPEAU, pas sur l'existence de la liste : un
                        # import serveur RECHARGE la page, et la remise à zéro recréait la liste
                        # sur la page neuve — l'observateur n'y était plus jamais posé.
                        page.evaluate("""() => { if (!window.__wamaToastObs) { window.__wamaToastObs = true;
                            window.__wamaToasts = window.__wamaToasts || [];
                            new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
                              if (n.nodeType === 1 && /toast/i.test(n.className || ''))
                                window.__wamaToasts.push((n.textContent || '').trim().slice(0, 120)); })))
                              .observe(document.body, {childList: true, subtree: true}); } }""")
                        _deplier_autour(page, f'#{card["id"]} [data-port-pane]')
                        page.locator(f'#{card["id"]} [data-port-tab="{tile["pane"]}"]').click()
                        page.wait_for_timeout(250)
                        before = count_items()
                        problem = page.evaluate(_TREE_DROP, {'sel': f'#{card["id"]} {tile["sel"]}', 'files': [dragged]})
                        page.wait_for_timeout(3500)
                        page.wait_for_load_state('networkidle')
                        state = page.evaluate(_TREE_STATE, tile['input'])
                        state['crees'] = count_items() - before
                        reason = problem or expect(state)
                        (failed if reason else passed).append(f"{label} : {reason or 'ok'}")
                        page.evaluate(_TREE_RESET)

                    for card, t in ((c, t) for c in cards for t in c['tiles']):
                        accepted = next((e for e in ('.png', '.wav', '.txt')
                                      if _accepts_like_js(t['accept'], 'x' + e, witnesses[e])), None)
                        rejected = next((e for e in ('.txt', '.png', '.wav')
                                       if not _accepts_like_js(t['accept'], 'x' + e, witnesses[e])), None)
                        if t['kind'] == 'lot':
                            gesture('arbre → Lot (lot)', t, drag_file('.txt') | {'path': f'{temp_rel}/lot.txt', 'name': 'lot.txt'},
                                  lambda s: None if s['bar'] > 0 and not s['crees'] else f"barre={s['bar']} créés={s['crees']} {s['toasts']}")
                            # Une IMAGE, pas un texte : pour une app qui part d'un prompt (imager,
                            # composer — famille C de BATCH_FORMAT), une ligne de texte posée sur
                            # « Lot » EST un lot d'un prompt. Seul un binaire n'est un lot nulle part.
                            gesture('connecté → Lot (non-lot)', t, drag_file('.png', True),
                                  lambda s: None if not s['bar'] and not s['crees'] and s['toasts'] else f"barre={s['bar']} créés={s['crees']} {s['toasts']}")
                        elif t['kind'] == 'port':
                            if accepted:
                                gesture(f"arbre → port {t['pane']} ({accepted})", t, drag_file(accepted),
                                      lambda s: None if s['designated'] and not s['crees'] else f"désigné={s['designated']!r} créés={s['crees']}")
                            if rejected:
                                gesture(f"arbre → port {t['pane']} ({rejected}, refus)", t, drag_file(rejected),
                                      lambda s: None if not s['designated'] and not s['files'] and s['toasts'] else f"désigné={s['designated']!r} fichiers={s['files']} {s['toasts']}")
                        elif accepted and card['depot'] == 'attache':
                            gesture(f"arbre → travail {t['pane']} (attache)", t, drag_file(accepted),
                                  lambda s: None if (s['designated'] or s['files']) and not s['crees'] else f"désigné={s['designated']!r} fichiers={s['files']} créés={s['crees']}")
                        elif accepted:
                            gesture(f"arbre → travail {t['pane']}", t, drag_file(accepted),
                                  lambda s: None if s['crees'] >= 1 else f"créés={s['crees']} {s['toasts']}")
                            gesture(f"connecté → travail {t['pane']}", t, drag_file(accepted, True),
                                  lambda s: None if s['crees'] >= 1 else f"créés={s['crees']} {s['toasts']}")
                    if js_errors:
                        failed.append(f"erreur(s) JS : {js_errors[:2]}")
                finally:
                    browser.close()
    finally:
        # Ce que la garde du harnais ne voit pas (modèles SECONDAIRES de l'app) — la garde a déjà
        # retiré le principal : `remove_new` ne trouve donc que les restes.
        leftovers = remove_new(items_before)
        if leftovers:
            passed.append(f"{leftovers} objet(s) d'un modèle secondaire nettoyé(s)")
        _in_plain_thread(lambda: MountedFolder.objects.filter(pk=mount.pk).delete(), timeout=20)
        shutil.rmtree(temp_dir, ignore_errors=True)
        shutil.rmtree(mounted_dir, ignore_errors=True)
    if failed:
        return False, ' ; '.join(failed) + (f" (réussis : {len(passed)})" if passed else '')
    return True, f"{len(passed)} geste(s) de l'arbre conformes à leur tuile — " + ' ; '.join(passed)


def register_tree_drop_scenarios():
    """Enregistre un scénario `<app>.tree_drop` par app d'index — glisser depuis l'arbre sur la card v4."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.tree_drop", app=label, stage="ui",
            description=f"Card d'entrée {label} : glisser un fichier de l'arbre (temporaire, dossier "
                        f"connecté) sur chaque tuile — travail, port, Lot — fait ce qu'elle promet",
            run=(lambda p=path, a=label: (lambda ctx: check_app_tree_drop(a, p)))(),
            timeout_s=300, vram_gb=0.0,
        )


# ── Le glisser-déposer sur le CHAT de l'assistant (2026-10-18) ─────────────────────────
#
# POURQUOI CE GESTE. Le dépôt sur le chat (geste de Discord : pastille, puis envoi) a été livré le
# 18/10 et Fabien a trouvé le jour même ce qu'aucun test ne voyait : en mode NORMAL, un fichier
# glissé depuis l'ARBRE n'arrivait pas — le chat n'était pas une cible de `findDropZoneAt`
# (`MEDIA_STORAGE_TIERING §8` D36). Trois gestes, sur l'accueil (chat central) et sur une page
# d'app (chat du volet — la même brique) : le fichier du POSTE (drop natif, déposé dans l'espace
# du compte), le fichier de l'ARBRE (rejoué par `_TREE_DROP`, les écouteurs du gestionnaire
# décident : il doit être DÉSIGNÉ, jamais re-téléversé), puis l'ENVOI, intercepté avant tout tour
# d'assistant — le message doit porter le chemin. Aucun modèle n'est appelé.

_CHAT_TARGET = """() => {
  const chat = [...document.querySelectorAll('[data-wama-chat]')].find(c => c.getBoundingClientRect().width);
  if (!chat) return '';
  chat.setAttribute('data-smoke-chat', '');
  return chat.hasAttribute('data-fm-designate') ? 'ok' : 'undeclared';
}"""

_CHAT_DESKTOP_DROP = """async () => {
  const chat = document.querySelector('[data-smoke-chat]');
  const dt = new DataTransfer();
  dt.items.add(new File(['chat drop'], 'chat_drop_poste.txt', {type: 'text/plain'}));
  const o = {bubbles: true, cancelable: true, dataTransfer: dt};
  chat.dispatchEvent(new DragEvent('dragover', o));
  chat.dispatchEvent(new DragEvent('drop', o));
  await new Promise(r => setTimeout(r, 3000));
}"""

_CHAT_CHIPS = """() => [...document.querySelectorAll('[data-smoke-chat] .wama-assistant-deposit')].map(c => c.title)"""

#: L'onglet que l'utilisateur VOIT dans une page d'app (« File », « Aide »…), lu sur le volet affiché.
_SHOWN_PANE = """() => {
  const pane = document.querySelector('#appTabs') && document.querySelector('.tab-pane.show.active[id$="-pane"]');
  return pane ? '#' + pane.id : '';
}"""

_CHAT_CLEAR_CHIPS = """() => document.querySelectorAll('[data-smoke-chat] .wama-assistant-deposit .btn-close').forEach(b => b.click())"""


def check_chat_drop(url_paths, neutralize: bool = False):
    """Glisser un fichier sur le chat de l'assistant : du poste, de l'arbre, puis l'envoyer.

    Rend (ok, detail). Par page : le chat se DÉCLARE cible de l'arbre ; un fichier du poste arrive
    en pastille, déposé dans l'espace temporaire du compte ; un fichier de l'arbre arrive en
    pastille SOUS SON CHEMIN, sans nouveau dépôt ; l'envoi porte le chemin, et la PAGE où se
    trouve l'utilisateur, avec l'onglet affiché d'une page d'app (`turnBody` — 2026-11-28 puis
    2026-12-16, l'assistant sait où l'on est). Le tour
    d'assistant est intercepté : aucun modèle n'est appelé. Les dépôts du geste sont retirés en
    sortie. `neutralize` : la brique du chat servie SANS la page dans le corps du tour — la
    contre-épreuve, qui doit échouer."""
    import json

    from wama.common.services.nightly_tests import SkipScenario
    from wama.filemanager.models import UserFile
    from playwright.sync_api import sync_playwright

    session_key = _test_session_key(None)
    uid = _test_account_id(None)
    if not session_key or not uid:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    def deposited_ids():
        return _in_plain_thread(lambda: set(UserFile.objects.filter(user_id=uid)
                                            .values_list('id', flat=True)), timeout=20)

    before = deposited_ids()
    witness_rel = f'users/{uid}/temp/chat_drop_arbre.txt'
    witness = Path(settings.MEDIA_ROOT) / witness_rel
    witness.parent.mkdir(parents=True, exist_ok=True)
    witness.write_text('chat drop', encoding='utf-8')
    tree_file = {'path': witness_rel, 'name': witness.name, 'mime': 'text/plain'}
    passed, failed = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1600, 'height': 1000})
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': session_key,
                                      'domain': '127.0.0.1', 'path': '/'}])
                page = context.new_page()
                js_errors, sent = [], []
                page.on('pageerror', lambda e: js_errors.append(str(e)))

                def turn(route):
                    request = route.request
                    if request.method == 'POST' and not any(
                            part in request.url for part in ('follow-ups', 'settings', 'thread', 'clear')):
                        sent.append(request.post_data or '')
                        return route.abort()
                    return route.continue_()

                def chat_script(route):
                    response = route.fetch()
                    source = response.text()
                    served = source.replace('body.page = here.pathname', 'body.unsent = here.pathname')
                    if served == source:
                        js_errors.append('contre-épreuve sans effet : la page n\'est plus posée par '
                                         '`body.page = here.pathname`')
                    route.fulfill(response=response, body=served)

                page.route('**/api/ai-chat/**', turn)
                if neutralize:
                    page.route('**/wama-assistant-chat.js*', chat_script)
                for url_path in url_paths:
                    resp = page.goto(f"{BASE_URL.rstrip('/')}{url_path}", wait_until='networkidle',
                                     timeout=45000)
                    wrong_page = _exiger_la_page(page, resp, url_path)
                    if wrong_page:
                        failed.append(f"{url_path} : {wrong_page[1]}")
                        continue
                    target = page.evaluate(_CHAT_TARGET)
                    if target != 'ok':
                        failed.append(f"{url_path} : " + ("aucun chat visible" if not target else
                                      "le chat ne se déclare pas cible de l'arbre (data-fm-designate)"))
                        continue
                    page.evaluate(_CHAT_DESKTOP_DROP)
                    chips = page.evaluate(_CHAT_CHIPS)
                    if any(c.startswith(f'users/{uid}/temp/chat_drop_poste') for c in chips):
                        passed.append(f"{url_path} · poste → pastille")
                    else:
                        failed.append(f"{url_path} · poste : pastilles {chips}")
                    page.evaluate(_CHAT_CLEAR_CHIPS)
                    deposits = deposited_ids()
                    problem = page.evaluate(_TREE_DROP, {'sel': '[data-smoke-chat]', 'files': [tree_file]})
                    page.wait_for_timeout(1500)
                    chips = page.evaluate(_CHAT_CHIPS)
                    if problem or chips != [witness_rel]:
                        failed.append(f"{url_path} · arbre : {problem or chips}")
                    elif deposited_ids() != deposits:
                        failed.append(f"{url_path} · arbre : le fichier a été re-téléversé")
                    else:
                        passed.append(f"{url_path} · arbre → pastille, désigné")
                    sent.clear()
                    expected_page = url_path + page.evaluate(_SHOWN_PANE)
                    page.click('[data-smoke-chat] [data-assistant-send]')
                    page.wait_for_timeout(1500)
                    if sent and witness_rel in sent[0]:
                        passed.append(f"{url_path} · envoi porte le chemin")
                    else:
                        failed.append(f"{url_path} · envoi : {sent[:1] or 'aucun tour posté'}")
                    try:
                        posted_page = json.loads(sent[0]).get('page') if sent else None
                    except ValueError:
                        posted_page = None
                    if posted_page == expected_page:
                        passed.append(f"{url_path} · envoi porte la page")
                    else:
                        failed.append(f"{url_path} · envoi : page postée {posted_page!r}, "
                                      f"affichée {expected_page!r}")
                if js_errors:
                    failed.append(f"erreur(s) JS : {js_errors[:2]}")
            finally:
                browser.close()
    finally:
        def _cleanup():
            # `UserFile.delete` retire le fichier SAUF si une card le désigne encore (garde de
            # partage) — l'effacer d'abord à la main casserait la card qui pointe dessus.
            for user_file in UserFile.objects.filter(user_id=uid).exclude(id__in=before):
                user_file.delete()
        _in_plain_thread(_cleanup, timeout=30)
        witness.unlink(missing_ok=True)
    if failed:
        return False, ' ; '.join(failed) + (f" (réussis : {len(passed)})" if passed else '')
    return True, f"{len(passed)} geste(s) de dépôt sur le chat conformes — " + ' ; '.join(passed)


def register_chat_drop_scenarios():
    """Enregistre `common.assistant.chat_drop` — l'accueil et le volet d'une page d'app."""
    from django.urls import NoReverseMatch, reverse

    from wama.common.services.nightly_tests import register
    try:
        paths = [reverse('home'), reverse('transcriber:index')]
    except NoReverseMatch:                                    # pragma: no cover
        return
    register(
        id="common.assistant.chat_drop", app="common", stage="ui",
        description="Chat de l'assistant (accueil et volet) : un fichier du poste ou de l'arbre "
                    "arrive en pastille — l'arbre DÉSIGNE, sans re-téléverser — et part avec le "
                    "message, qui porte aussi la page où se trouve l'utilisateur",
        run=(lambda ps=paths: (lambda ctx: check_chat_drop(ps)))(),
        timeout_s=240, vram_gb=0.0,
    )


# ── Geste 14, part « URL » : coller un lien au lieu de déposer un fichier ──────────────
#
# ⚠ CE GESTE FAIT SORTIR LE SERVEUR, ET LA SORTIE EST GARDÉE. `common/utils/url_guard.py`
# refuse toute cible de bouclage ou privée — garde SSRF posée le 2026-08-22, précisément
# parce que ce champ de saisie faisait interroger l'intérieur du réseau UGE PAR le serveur,
# avec ses droits réseau à lui. Un nocturne n'a donc pas le choix entre « témoin local » et
# « app qui télécharge » : les deux s'excluent PAR CONSTRUCTION. Et c'est très bien ainsi —
# la seule alternative serait de dépendre d'Internet toutes les nuits, ou de lever la garde,
# c'est-à-dire de mesurer une configuration que personne n'exécute.
#
# Le scénario en fait donc sa mesure au lieu de la contourner. Il distingue trois familles
# PAR LEUR COMPORTEMENT — jamais par une liste d'apps, qui dériverait dès la suivante :
#   • URL DIFFÉRÉE (toutes les apps à bouton depuis le 2026-10-13) : l'URL entre par le
#     pipeline de LOT commun (`WamaApp.initUrlImport` → `ingestText`), l'élément est créé avec
#     sa source, et le téléchargement part AUSSITÔT, hors requête (`source_ingest`, tâche
#     `common.ingest_source`) — où la garde refuse le témoin de bouclage. La requête d'import
#     ne sort pas : le maillon « un élément apparaît » est mesurable ENTIER.
#     ⚠ Le contrôle « un fichier s'est-il rempli ? » ci-dessous lit donc un téléchargement
#     ASYNCHRONE (`WAMA_VERIFICATION §Geste 14`, note du 2026-10-13).
#   • URL RÉSOLUE À L'IMPORT (anonymizer, enhancer, avatarizer — chacune son propre handler) :
#     la vue télécharge tout de suite. La garde refuse le témoin local, l'app rend son motif,
#     le scénario le RECONNAÎT et skippe EN LE NOMMANT. Le maillon « un élément apparaît »
#     reste alors NON MESURÉ pour ces apps : trou nommé, pas trou enterré.
#   • ⚠⚠ ET LE CAS QUI JUSTIFIE LE SCÉNARIO À LUI SEUL : une app qui RÉUSSIT à se remplir
#     depuis `127.0.0.1`. Réussir veut dire qu'elle a téléchargé une cible de BOUCLAGE, donc
#     qu'elle n'appelle pas la garde commune. C'est une SSRF, et c'est un ÉCHEC — pas un
#     succès du geste. On ne le déduit pas du code : on regarde si un FICHIER a été rempli.
_URL_EN_ETAT = """(() => {
    // Le bouton d'import URL est identifié par son TITRE, posé par la brique commune
    // (`_new_item_card.html`) — pas par un id d'app, qui varie (youtubeSubmitBtn,
    // converterUrlSubmit, anonUrlSubmit…). Le champ est son voisin dans le même groupe.
    // ⚠ `title^="Importer depuis l"` viserait AUSSI « Importer depuis la médiathèque ».
    const btn = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('button[title$="URL"]');
    const grp = btn ? btn.closest('.input-group') : null;
    const nic = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('[data-wama-nic]');
    const inp = grp ? grp.querySelector('input[type=text], input[type=url]')
                    : (nic ? nic.querySelector('input[placeholder*="http"]') : null);
    return {bouton: !!btn, bouton_id: btn ? (btn.id || '') : '',
            champ: !!inp, champ_id: inp ? (inp.id || '') : '',
            cards: (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length};
})()"""

# Motifs rendus par la garde de sortie (`url_guard.UrlRefusee`). On les reconnaît au TEXTE
# parce que c'est tout ce qui traverse jusqu'à l'écran : la garde lève une `ValueError` que
# chaque vue transforme en son propre message. Reconnaître la garde par son motif, et non par
# le code HTTP, évite de confondre « le témoin est refusé pour ce qu'il est » (attendu) avec
# « l'import est cassé » (à corriger).
_MOTIFS_DE_GARDE = ('cible interdite', 'bouclage', 'adresse privée', 'adresse réservée',
                    'lien-local', 'hôte introuvable')


def _observer_le_bouton(page, selecteur: str) -> bool:
    """Arme un observateur sur le bouton AVANT le clic. Vrai si le bouton existe.

    Pourquoi observer plutôt que relire l'état après coup : la brique commune restaure le
    bouton (`disabled = false`, innerHTML d'origine) dès que sa promesse retombe. Sur un
    serveur local, ce cycle peut durer moins de 100 ms — une relecture le manquerait et
    conclurait « le bouton n'a pas bougé » sur une chaîne qui a parfaitement tourné.
    """
    return bool(page.evaluate("""(sel) => {
        window.__wamaBtnReact = 0;
        const b = document.querySelector(sel);
        if (!b) return false;
        new MutationObserver(ms => { window.__wamaBtnReact += ms.length; })
            .observe(b, {attributes: true, childList: true, subtree: true});
        return true;
    }""", selecteur))


def _bouton_a_reagi(page, selecteur: str) -> bool:
    """Le bouton a-t-il bougé depuis l'armement ?

    DEUX signaux, et il en suffit d'un — c'est délibéré. L'observateur attrape le cycle
    complet même très bref ; l'état courant (`disabled`, spinner) attrape le cas où
    l'observateur a manqué son coup (armement perdu par un remplacement de DOM, app qui
    câble son propre gestionnaire au lieu de `initUrlImport`). Mesuré le 2026-08-28 :
    l'observateur seul rendait « n'a pas bougé » sur un bouton que Playwright refusait
    ensuite de recliquer PARCE QU'IL ÉTAIT DÉSACTIVÉ — c'est-à-dire en pleine réaction.

    Le court délai laisse retomber les microtâches : les rappels d'un MutationObserver ne
    sont pas synchrones du clic, et lire trop tôt rendrait un faux « n'a pas bougé ».
    """
    try:
        page.wait_for_timeout(300)
        return bool(page.evaluate("""(sel) => {
            if (window.__wamaBtnReact) return true;
            const b = document.querySelector(sel);
            if (!b) return true;              // le bouton a disparu : la page a réagi
            return !!(b.disabled || b.querySelector('.spinner-border'));
        }""", selecteur))
    except Exception:
        return False


def check_app_url_import(app: str, url_path: str):
    """Coller une URL dans la card d'entrée crée-t-il un élément ? (ok, detail).

    Geste 14 de la grille FONCTIONNELLE, moitié « URL ». Ce qui est mesuré, dans cet ordre —
    le premier manquant explique les suivants :
      1. la voie URL est-elle OFFERTE (champ + bouton de la brique commune) ?
      2. le clic ÉMET-il quelque chose — ou le bouton est-il mort ?
      3. un élément apparaît-il, et l'app a-t-elle respecté la garde de sortie ?

    Ne démarre AUCUN traitement : le pipeline de lot crée par « Ajouter », jamais par
    « Démarrer », et les apps à URL résolue sont refusées avant tout traitement.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")
    uid = _test_account_id(app)
    if not uid:
        raise SkipScenario("id du compte de test illisible — sans lui, aucun témoin à publier")

    # Le témoin est un VRAI fichier, publié par le serveur lui-même sous `MEDIA_URL` (servi
    # sans authentification, vérifié le 2026-08-28) : l'URL collée est donc joignable, d'une
    # extension que l'app DÉCLARE accepter, et rien ne sort de la machine. C'est la seule
    # façon d'exercer le geste sans dépendre d'Internet toutes les nuits.
    from wama.common.app_registry import APP_CATALOG
    # La page d'un DOMAINE mesure l'arrivée dans CE domaine (`_page_domain_extensions`).
    exts = _page_domain_extensions(app, (APP_CATALOG.get(app) or {}).get('input_extensions') or ())
    if not exts:
        raise SkipScenario("le domaine de la page ne prend aucune des extensions d'entrée de "
                           "l'app : rien ne lui arrive par une URL")
    source = _fichier_temoin(','.join(e if e.startswith('.') else f'.{e}' for e in exts))
    dossier = Path(settings.MEDIA_ROOT) / f'users/{uid}/temp'
    dossier.mkdir(parents=True, exist_ok=True)
    temoin = dossier / f'url_temoin_{app}{source.suffix}'
    temoin.write_bytes(source.read_bytes())
    source.unlink(missing_ok=True)
    lien = (f"{BASE_URL.rstrip('/')}/{str(settings.MEDIA_URL).strip('/')}"
            f"/users/{uid}/temp/{temoin.name}")

    detail, familles, garde_dite, dits, reagi = '', [], [], [], False
    port_witnesses = []      # témoins des autres ports requis, supprimés en fin de geste
    sessions_before = _session_keys()
    try:
        with _garde_de_montage(app, 'url_import') as _nettoyes:
            with sync_playwright() as p:
                navigateur = p.chromium.launch()
                try:
                    contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                    contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                           'domain': '127.0.0.1', 'path': '/'}])
                    page = contexte.new_page()
                    posts = []

                    def _voir(r):
                        if r.request.method != 'POST':
                            return
                        corps = ''
                        if r.status >= 400:
                            try:
                                corps = (r.text() or '')[:300].replace('\n', ' ')
                            except Exception:
                                corps = '(corps illisible)'
                        posts.append((r.status, r.url.split('?')[0], corps))
                    page.on('response', _voir)
                    # Un refus de la garde ne passe pas toujours par un code HTTP : plusieurs
                    # vues répondent 200 avec `{success: false, error: …}`. Le motif n'existe
                    # alors QUE dans le toast — et il s'efface au bout de 3,5 s. On l'observe
                    # à la volée, comme le scénario de lot.
                    dialogues = []
                    page.on('dialog', lambda d: (dialogues.append(d.message), d.dismiss()))

                    resp = page.goto(f"{BASE_URL.rstrip('/')}{url_path}",
                                     wait_until='networkidle', timeout=45000)
                    mauvaise_page = _exiger_la_page(page, resp, url_path)
                    if mauvaise_page:
                        return mauvaise_page
                    page.wait_for_timeout(1200)
                    page.evaluate("""() => {
                        window.__wamaToasts = [];
                        new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
                            if (n.nodeType === 1 && n.classList &&
                                n.classList.contains('wama-toast'))
                                window.__wamaToasts.push(n.textContent);
                        }))).observe(document.body, {childList: true});
                    }""")

                    etat = page.evaluate(_URL_EN_ETAT)
                    if not etat['champ'] and not etat['bouton']:
                        raise SkipScenario(
                            "aucune voie d'import par URL sur cette surface "
                            "(`show_url` non déclaré) — geste non applicable")
                    if etat['champ'] and not etat['bouton']:
                        # DÉCLARÉ, et légitime : `_new_item_card.html:134` ne rend le bouton
                        # que si `url_submit_id` est fourni. Une app dont l'URL fait partie du
                        # payload de CRÉATION (composer : la mélodie ; imager : l'image de
                        # référence) offre le champ SANS bouton — l'URL part avec le bouton
                        # primaire, donc avec un traitement. C'est un geste GPU, pas celui-ci.
                        raise SkipScenario(
                            "le champ URL est offert SANS bouton d'import (`url_submit_id` "
                            "absent) : l'URL fait partie du payload de création, elle part "
                            "avec le bouton primaire — geste GPU, mesuré ailleurs")

                    # La card d'entrée est servie REPLIÉE par 6 apps sur 9 : dans un repli, le
                    # champ a des dimensions nulles et Playwright attend 30 s avant de rendre
                    # un « navigateur indisponible » parfaitement faux (leçon du 23/08).
                    _deplier_autour(page, f'#{etat["champ_id"]}' if etat['champ_id']
                                    else 'button[title$="URL"]')
                    avant = page.evaluate("(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length")
                    sel_champ = (f'#{etat["champ_id"]}' if etat['champ_id']
                                 else '.input-group:has(button[title$="URL"]) input[type=text]')
                    sel_bouton = (f'#{etat["bouton_id"]}' if etat['bouton_id']
                                  else 'button[title$="URL"]')
                    _observer_le_bouton(page, sel_bouton)
                    # Les AUTRES ports requis (avatarizer : l'avatar) reçoivent un témoin : sans
                    # eux, la voie URL rend son motif sans rien poster (2026-09-29).
                    port_witnesses.extend(_fill_required_ports(page))
                    page.fill(sel_champ, lien)
                    page.click(sel_bouton, timeout=10000)
                    reagi = _bouton_a_reagi(page, sel_bouton)
                    if not reagi:
                        # ⚠⚠ Un clic sans réaction ne prouve PAS un bouton mort. Mesuré le
                        # 2026-08-28 : dans la passe complète (158 scénarios sérialisés,
                        # Chromium relancé à chaque fois), ce scénario a déclaré « défaut
                        # muet » sur l'anonymizer — que le MÊME scénario joué seul trouve
                        # parfaitement câblé. Le clic était tombé avant que l'app n'ait lié
                        # son écouteur : `networkidle` dit que le RÉSEAU s'est tu, pas que le
                        # JS a fini. Allonger le délai fixe ne corrige pas ça, ça le déplace
                        # (il retombera sur une machine plus chargée). On REJOUE le geste, et
                        # c'est la seconde absence de réaction qui accuse.
                        page.wait_for_timeout(3000)
                        reagi = _bouton_a_reagi(page, sel_bouton)
                    if not reagi:
                        # Le bouton est resté inerte ET disponible : on rejoue le geste. La
                        # reprise est CONDITIONNÉE à un bouton encore actif — un bouton
                        # désactivé est déjà une réaction, et le recliquer ne ferait
                        # qu'expirer sur l'actionnabilité (constaté avant cette garde).
                        _observer_le_bouton(page, sel_bouton)
                        try:
                            page.fill(sel_champ, lien)
                            page.click(sel_bouton, timeout=10000)
                        except Exception:
                            pass
                        reagi = _bouton_a_reagi(page, sel_bouton)

                    # DEUX chaînes possibles, et on ne présume pas laquelle : soit l'aperçu de
                    # lot s'ouvre (famille DIFFÉRÉE — l'URL est une ligne de lot), soit la vue
                    # répond directement (famille RÉSOLUE). On attend la première ; son absence
                    # n'est pas un échec, c'est l'autre branche.
                    try:
                        page.wait_for_selector(_batch_create_button(page), state='visible',
                                               timeout=15000)
                        familles.append('différée (pipeline de lot)')
                        try:
                            with page.expect_navigation(wait_until='load', timeout=30000):
                                page.click(_batch_create_button(page), timeout=15000)
                        except Exception:
                            pass          # une app peut rafraîchir sa file sans recharger
                        try:
                            page.wait_for_load_state('networkidle', timeout=30000)
                        except Exception:
                            pass
                    except Exception:
                        familles.append('résolue à l’import')
                    page.wait_for_timeout(2500)
                    try:
                        page.wait_for_load_state('networkidle', timeout=15000)
                    except Exception:
                        pass
                    apres = page.evaluate("(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length")
                    try:
                        dits = list(dialogues) + (page.evaluate("window.__wamaToasts || []") or [])
                    except Exception:
                        dits = list(dialogues)
                    dits = [t for t in dits if (t or '').strip()]
                    garde_dite = [t for t in dits
                                  if any(m in (t or '').lower() for m in _MOTIFS_DE_GARDE)]
                    refus = [f"HTTP {s} {u} → {c}" for s, u, c in posts if s >= 400]
                    refus_garde = [r for r in refus
                                   if any(m in r.lower() for m in _MOTIFS_DE_GARDE)]
                finally:
                    navigateur.close()

            # ── ORM de nouveau accessible (la boucle Playwright est refermée), et la garde
            # n'a pas encore nettoyé : c'est LA fenêtre pour regarder ce qui a été créé.
            # Un FileField rempli veut dire que le serveur est ALLÉ CHERCHER le témoin —
            # donc qu'il a suivi une URL de bouclage, donc que la garde n'est pas sur ce
            # chemin. On ne le déduit pas du code : on le constate sur le disque.
            telecharges = _fichiers_des_objets_neufs(app, temoin.stat().st_size)
    except SkipScenario:
        raise
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        temoin.unlink(missing_ok=True)
        for witness in port_witnesses:
            witness.unlink(missing_ok=True)
        _drop_new_sessions(sessions_before)

    voie = familles[0] if familles else 'inconnue'
    trace = (f" ; {_total_nettoye(_nettoyes)} objet(s) de test nettoyé(s)"
             if _nettoyes else "")
    if telecharges:
        return False, (f"⚠ SSRF : l'app a TÉLÉCHARGÉ le témoin depuis {lien} — une cible de "
                       f"BOUCLAGE — et rempli {telecharges[0]}. La garde de sortie commune "
                       "(`url_guard.verifier_url`) n'est donc pas appelée sur ce chemin "
                       "d'import" + trace)
    if not posts:
        # ⚠ MUET ou MOTIVÉ : ce n'est pas la même chose, et l'écart est tout le verdict.
        # Sans message, le bouton est MORT — la brique commune l'a rendu, rien ne l'écoute,
        # et l'utilisateur clique dans le vide sans que rien ne le lui dise. Avec un message,
        # la chaîne a tourné jusqu'à un refus DÉLIBÉRÉ : l'avatarizer proxie son bouton URL
        # vers le bouton primaire, qui exige aussi un avatar (autre port de la card). Le premier
        # jet appelait ça un défaut : c'était l'instrument qui confondait « rien ne se passe » et
        # « on m'a expliqué pourquoi ».
        # ⚠ Ce motif disait jusqu'au 2026-09-29 que le bouton primaire « crée ET démarre » (geste
        # GPU) : c'était vrai de l'avatarizer, qui ne lance plus à la création depuis son passage
        # en card v4 (`CARD_DESIGN §11.11` Étape 3, point 3). Ce qui manque au geste, c'est de
        # remplir l'AUTRE port requis — pas une précaution GPU.
        if dits:
            raise SkipScenario(
                f"le clic ne poste rien, mais l'app a rendu son motif : « {dits[0][:200]} » — "
                f"sa voie URL dépend d'un autre port requis de la card, que ce geste ne remplit "
                f"pas : non mesuré ici" + trace)
        if reagi:
            # Le bouton a BOUGÉ (disabled + spinner de `initUrlImport`) : quelque chose
            # l'écoute, la chaîne est partie — mais rien n'en est ressorti d'observable.
            # Accuser un « bouton mort » ici serait faux ; on nomme ce qu'on a vu.
            raise SkipScenario(
                f"le bouton d'import URL ({sel_bouton}) RÉAGIT au clic (il se désactive) "
                f"mais aucune requête n'est observée et aucun motif n'est rendu : la voie "
                f"URL de cette app ne passe pas par un POST mesurable ici" + trace)
        return False, (f"le bouton d'import URL ({sel_bouton}) est offert, DEUX clics "
                       "espacés n'émettent aucune requête, ne font pas bouger le bouton et "
                       "l'app ne dit RIEN — champ et bouton rendus par la brique commune, "
                       "mais rien ne les écoute. Défaut muet : ni erreur console, ni "
                       "message" + trace)
    if garde_dite or refus_garde:
        motif = (garde_dite[0] if garde_dite else refus_garde[0])[:200]
        raise SkipScenario(
            f"l'app RÉSOUT l'URL à l'import et la garde de sortie a refusé le témoin local : "
            f"« {motif} ». La garde est donc ARMÉE sur ce chemin (c'est le bon comportement), "
            f"mais le maillon « un élément apparaît » reste NON MESURÉ ici : le mesurer "
            f"exigerait une cible publique, donc un nocturne dépendant d'Internet" + trace)
    if refus:
        return False, (f"voie {voie} : l'URL est refusée pour un motif qui n'est PAS la garde "
                       f"de sortie — {' | '.join(refus[:2])}" + trace)
    if apres <= avant:
        return False, (f"voie {voie} : requête(s) acceptée(s) ({len(posts)} POST) mais aucun "
                       f"élément n'apparaît ({avant} → {apres} cards)" + trace)
    return True, (f"élément créé depuis une URL ({avant} → {apres} cards ; voie : {voie} ; "
                  f"témoin publié sous MEDIA_URL, aucune sortie réseau){trace}")


def _fichiers_des_objets_neufs(app: str, taille: int):
    """Les FileField REMPLIS des objets d'app créés à l'instant, dont la taille correspond.

    Sert à une seule question, et elle est de sécurité : le serveur est-il ALLÉ CHERCHER le
    témoin publié en bouclage ? Un fichier de la bonne taille dans le dossier de l'app est la
    seule preuve positive ; l'absence de garde ne se lit pas dans le code des 10 apps, elle se
    constate ici. Appelée APRÈS `sync_playwright` (l'ORM y est interdit) et AVANT le nettoyage.
    """
    trouves = []
    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
        if modele is None:
            return trouves
        champs = [f.name for f in modele._meta.get_fields()
                  if getattr(f, 'get_internal_type', lambda: '')() in ('FileField', 'ImageField')]
        if not champs:
            return trouves
        for obj in modele.objects.order_by('-id')[:10]:
            for nom in champs:
                fic = getattr(obj, nom, None)
                try:
                    chemin = Path(fic.path) if fic else None
                except Exception:
                    chemin = None
                if chemin and chemin.is_file() and chemin.stat().st_size == taille:
                    trouves.append(f"{modele._meta.model_name}.{nom} → {chemin.name}")
    except Exception:
        return trouves
    return trouves


def register_url_import_scenarios():
    """Enregistre un scénario `<app>.url_import` par app d'index — geste 14, part « URL »."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.url_import", app=label, stage="ui",
            description=f"Card d'entrée {label} : une URL collée crée un élément",
            run=(lambda p=path, a=label: (lambda ctx: check_app_url_import(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


# ── Geste 14, dernier quart : IMPORTER UN DOSSIER (récursif) ───────────────────────────
#
# POURQUOI CELUI-CI N'EST PAS BÂTI COMME LES TROIS AUTRES QUARTS. « Fichier de lot », « URL »
# et « Envoyer vers » tiennent entièrement entre le navigateur et le serveur : un clic, une
# requête, un élément. Celui-ci, non. Le geste RÉEL — cliquer « importer un dossier », choisir
# un dossier dans le sélecteur du SYSTÈME, laisser le navigateur l'aplatir — traverse une
# surface qu'aucun harnais ne pilote : la boîte de dialogue native. Ce qui reste mesurable se
# scinde donc en deux, et les deux moitiés sont mesurées SÉPARÉMENT parce qu'elles cassent
# séparément :
#   A. la TRAVERSÉE récursive elle-même (`WamaFolderImport.collect`), exercée sur un arbre
#      synthétique conforme à l'interface `FileSystemEntry` que la brique duck-type. C'est le
#      code de PRODUCTION qui tourne, sur une arborescence dont on connaît la réponse ;
#   B. le CÂBLAGE de l'app : poser N fichiers sur son `<input webkitdirectory>` doit créer
#      N éléments — et c'est la BASE qui le dit, pas le nombre de cards.
#
# ⚠⚠ CE QUE L'INSTRUMENT SAIT FAIRE — MESURÉ, APRÈS AVOIR ÉCRIT ICI LE CONTRAIRE (28/08).
# Ce commentaire affirmait que `set_input_files` « NE PEUPLE PAS `webkitRelativePath` », donc
# que la moitié B ne verrait jamais d'arborescence. C'était FAUX, et personne ne l'aurait su
# sans lancer : le premier run a échoué en disant l'inverse — « [webkitdirectory] input
# requires passing a path to a directory ». Sur un input `webkitdirectory`, Playwright ne veut
# PAS une liste de fichiers : il veut UN DOSSIER, qu'il traverse lui-même. Vérifié sur un
# arbre à 3 niveaux : les 3 fichiers arrivent, avec `webkitRelativePath` = `racine/a.txt`,
# `racine/sous/b.txt`, `racine/sous/profond/c.txt`. On pose donc un VRAI dossier imbriqué, et
# la moitié B mesure ce qu'elle prétend : des fichiers venus de la PROFONDEUR créent des
# éléments. Seule la boîte de dialogue native reste hors d'atteinte — et elle seule.
# (Leçon coûtée : une limite d'instrument s'ÉPROUVE. Écrite de tête, elle avait affaibli le
# scénario par avance — exactement la faute du 27/08, à l'envers.)

_DOSSIER_EN_ETAT = """() => {
    const inp = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('input[type=file][webkitdirectory]');
    const B = window.WamaFolderImport;
    const brique = !!(B && typeof B.collect === 'function'
                      && typeof B.fromInput === 'function' && typeof B.files === 'function');
    if (!inp) return {input_id: '', brique: brique,
                      total: document.querySelectorAll('input[type=file]').length,
                      cards: (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length};
    // L'`accept` ne vit PAS sur l'input de dossier (`_new_item_card.html:98` ne lui en pose
    // aucun : un dossier se choisit en entier, le filtrage est l'affaire de l'app). On le lit
    // sur son JUMEAU de la même card — sinon le témoin part en `.txt` sur une app audio et
    // c'est le témoin qu'on mesure, pas l'app (leçon du `.wav` de 19 octets).
    const carte = inp.closest('[data-wama-nic]');
    const jumeau = (carte || document).querySelector('input[type=file]:not([webkitdirectory])');
    const lien = document.getElementById(inp.id + 'Btn');
    return {
        input_id: inp.id || '', multiple: !!inp.multiple, brique: brique,
        lien: !!lien,
        lien_cable: !!(lien && (lien.getAttribute('onclick') || '').indexOf(inp.id) >= 0),
        accept: jumeau ? (jumeau.getAttribute('accept') || '') : '',
        cards: (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length,
        total: document.querySelectorAll('input[type=file]').length,
    };
}"""

# L'arbre est SYNTHÉTIQUE, et c'est la seule façon d'exercer la vraie traversée : un
# `DataTransfer` porteur d'entrées de dossier ne se fabrique pas depuis le disque
# (`webkitGetAsEntry` n'existe qu'au drop d'un utilisateur RÉEL). Mais `collect` ne connaît
# de ces entrées que quatre propriétés — `isFile`, `isDirectory`, `name`, et l'une de
# `file(cb)` / `createReader()`. On les rend, et le reste est du code de production.
# ⚠ Les enfants sont servis en DEUX lots : `readEntries` rend par paquets (100 max sur
# Chromium) et la brique boucle jusqu'au lot vide. Un faux lecteur qui rendrait tout d'un
# coup laisserait cette boucle — la seule partie non triviale de la brique — NON MESURÉE.
_TRAVERSEE_RECURSIVE = """async () => {
    const F = (nom) => ({isFile: true, isDirectory: false, name: nom,
                         file: (ok) => ok(new File(['x'], nom))});
    const D = (nom, enfants) => ({
        isFile: false, isDirectory: true, name: nom,
        createReader: () => {
            let etape = 0;
            return {readEntries: (ok) => {
                if (etape === 0) { etape = 1; ok(enfants.slice(0, 1)); }
                else if (etape === 1) { etape = 2; ok(enfants.slice(1)); }
                else { ok([]); }
            }};
        }});
    const racine = D('racine', [F('a.txt'),
                                D('sous', [F('b.txt'), D('profond', [F('c.txt')])])]);
    const arbre = await window.WamaFolderImport.collect({
        items: [{webkitGetAsEntry: () => racine}, {webkitGetAsEntry: () => F('libre.txt')}]});
    // Repli : un navigateur sans `webkitGetAsEntry` doit rendre la liste PLATE, pas rien.
    const repli = await window.WamaFolderImport.collect(
        {files: [new File(['x'], 'plat1.txt'), new File(['x'], 'plat2.txt')]});
    return {chemins: arbre.map(x => x.relativePath).sort(),
            fichiers: window.WamaFolderImport.files(arbre).length,
            repli: repli.map(x => x.relativePath).sort()};
}"""

_ARBRE_ATTENDU = ['libre.txt', 'racine/a.txt', 'racine/sous/b.txt', 'racine/sous/profond/c.txt']


def check_app_folder_import(app: str, url_path: str):
    """Importer un DOSSIER crée-t-il un élément par fichier ? (ok, detail).

    Geste 14, dernier quart. Deux moitiés, dans cet ordre — la première explique la seconde :
      A. la brique commune traverse-t-elle vraiment une arborescence (récursion, lots, repli) ?
      B. l'app écoute-t-elle son `<input webkitdirectory>` et crée-t-elle N éléments pour N
         fichiers ?

    Ne démarre AUCUN traitement : on pose des fichiers, on lit la BASE, on nettoie.
    """
    import tempfile

    from wama.common.app_registry import APP_CATALOG, takes_no_input
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    if takes_no_input(APP_CATALOG.get(app) or {}):
        raise SkipScenario("l'app ne déclare aucune entrée : un dossier n'a rien à y apporter — "
                           "geste non applicable")
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")

    # ⚠ Toute lecture ORM AVANT `sync_playwright()` (SynchronousOnlyOperation à l'intérieur).
    # Le compte des éléments est la VRAIE mesure de la moitié B : une app peut grouper N
    # fichiers en UNE card de lot, et compter les cards dirait alors « 1 sur 2 » d'un
    # comportement parfaitement correct. La base, elle, ne présente rien — elle compte.
    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
    except Exception:
        modele = None
    ids_avant = set()
    if modele is not None:
        try:
            ids_avant = set(modele.objects.values_list('id', flat=True))
        except Exception:
            modele = None

    temoins, crees, detail_a, dossier = [], None, '', None
    sessions_before = _session_keys()
    try:
        with _garde_de_montage(app, 'folder_import') as _nettoyes:
            with sync_playwright() as p:
                navigateur = p.chromium.launch()
                try:
                    contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                    contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                           'domain': '127.0.0.1', 'path': '/'}])
                    page = contexte.new_page()
                    posts = []

                    def _voir(r):
                        if r.request.method != 'POST':
                            return
                        corps = ''
                        if r.status >= 400:
                            try:
                                corps = (r.text() or '')[:250].replace('\n', ' ')
                            except Exception:
                                corps = '(corps illisible)'
                        posts.append((r.status, r.url.split('?')[0], corps))
                    page.on('response', _voir)
                    emitted, failed = [], []
                    page.on('request', lambda r: emitted.append(r.url) if r.method == 'POST' else None)
                    page.on('requestfailed',
                            lambda r: failed.append(r.url) if r.method == 'POST' else None)
                    outstanding = lambda: len(emitted) - len(posts) - len(failed)  # noqa: E731

                    resp = page.goto(f"{BASE_URL.rstrip('/')}{url_path}",
                                     wait_until='networkidle', timeout=45000)
                    mauvaise_page = _exiger_la_page(page, resp, url_path)
                    if mauvaise_page:
                        return mauvaise_page
                    page.wait_for_timeout(1200)
                    etat = page.evaluate(_DOSSIER_EN_ETAT)

                    if not etat['input_id']:
                        # DETTE NOMMÉE, pas non-applicabilité : la brique existe et est montée
                        # globalement ; il manque une ligne (`folder_input_id=`) sur la card
                        # d'entrée. C'est exactement ce que la grille appelle `recursive_import`.
                        raise SkipScenario(
                            f"aucun `<input webkitdirectory>` sur cette surface "
                            f"({etat['total']} champ(s) fichier) : l'affordance « importer un "
                            f"dossier » n'est pas offerte — `folder_input_id` non déclaré sur "
                            f"la card d'entrée commune. Dette d'adoption, pas de conception")
                    if not etat['brique']:
                        # La brique est montée dans `base.html` AVANT filemanager.js : son
                        # absence sur une page qui déclare l'affordance signifie que le lien
                        # lèverait une ReferenceError au premier clic. Défaut, pas skip.
                        return False, ("l'affordance « importer un dossier » est offerte "
                                       f"(#{etat['input_id']}) mais `window.WamaFolderImport` "
                                       "est ABSENT de la page — le handler de l'app lèverait "
                                       "une ReferenceError au premier dossier choisi")

                    # ── Moitié A : la traversée récursive, sur le code de production ────────
                    vu = page.evaluate(_TRAVERSEE_RECURSIVE)
                    if vu['chemins'] != _ARBRE_ATTENDU:
                        return False, (f"traversée récursive FAUSSE : arbre de 4 fichiers sur "
                                       f"3 niveaux → {vu['chemins']} (attendu {_ARBRE_ATTENDU})")
                    if vu['fichiers'] != 4:
                        return False, (f"traversée correcte mais `files()` rend "
                                       f"{vu['fichiers']} fichier(s) pour 4 entrées")
                    if vu['repli'] != ['plat1.txt', 'plat2.txt']:
                        return False, ("traversée correcte, mais le REPLI plat (navigateur sans "
                                       f"`webkitGetAsEntry`) rend {vu['repli']} au lieu de "
                                       "['plat1.txt', 'plat2.txt'] — les fichiers d'un drop "
                                       "seraient PERDUS sur ces navigateurs")
                    detail_a = "récursion 3 niveaux + lots + repli plat OK"
                    if not etat['lien_cable']:
                        # L'input est `display:none` : sans le lien, l'affordance existe dans le
                        # DOM et n'est atteignable par AUCUN geste humain. Le scénario, lui, la
                        # pilote très bien — c'est le cas type du vert qui ment.
                        return False, (f"{detail_a} ; mais le lien « importer un dossier » "
                                       f"(#{etat['input_id']}Btn) est "
                                       + ("absent" if not etat['lien'] else
                                          "présent sans ouvrir l'input") +
                                       f" : l'`<input webkitdirectory>` est `display:none`, "
                                       "donc inatteignable au clic")

                    # ── Moitié A bis : QUELLE FENÊTRE le clic ouvre-t-il vraiment ? ────────
                    # ⚠ AJOUTÉ LE 2026-09-08 sur un défaut que Fabien a vu et que ce scénario
                    # ne pouvait PAS voir : « quand je clique sur "ou importer un dossier",
                    # c'est la fenêtre FICHIER qui s'ouvre ». Le contrôle `lien_cable`
                    # ci-dessus lit l'attribut `onclick` — il atteste un CÂBLAGE, pas un
                    # RÉSULTAT ; et la moitié B pilote l'input DIRECTEMENT (`set_input_files`),
                    # donc elle saute le chemin humain. Entre les deux, personne ne regardait
                    # ce que le navigateur ouvre. Mesuré alors sur les 7 apps qui offrent
                    # l'affordance : DEUX fenêtres demandées, celle des fichiers recouvrant
                    # la bonne (le clic programmatique du lien sur l'input caché remontait
                    # jusqu'à la zone de dépôt, dont la garde ne connaissait que les liens).
                    # `filechooser` est le seul témoin honnête : c'est le NAVIGATEUR qui dit
                    # quel `<input>` demande une fenêtre.
                    fenetres = []
                    page.on('filechooser', lambda fc: fenetres.append(
                        (fc.element.get_attribute('id') or '?',
                         fc.element.get_attribute('webkitdirectory') is not None)))
                    page.evaluate(
                        "(id) => document.getElementById(id).dispatchEvent("
                        "new MouseEvent('click', {bubbles: true, cancelable: true}))",
                        f"{etat['input_id']}Btn")
                    page.wait_for_timeout(800)
                    intruses = [i for i, dossier_ in fenetres if not dossier_]
                    if intruses:
                        return False, (f"{detail_a} ; mais le lien « importer un dossier » ouvre "
                                       f"AUSSI le sélecteur de FICHIERS ({', '.join(intruses)}) — "
                                       f"deux fenêtres demandées, l'utilisateur voit la mauvaise")
                    if not fenetres:
                        return False, (f"{detail_a} ; mais le clic sur le lien « importer un "
                                       f"dossier » n'ouvre AUCUNE fenêtre")

                    # ── Moitié B : l'app écoute-t-elle son input ? ─────────────────────────
                    source = _fichier_temoin(etat['accept'] or _accept_declare(app))
                    dossier = Path(tempfile.mkdtemp(prefix='wama_dossier_'))
                    # Le second témoin est posé DANS un sous-dossier : c'est ce qui sépare
                    # « l'app lit un input multiple » de « l'app reçoit un DOSSIER ». Un
                    # câblage qui ne prendrait que le premier niveau rendrait 1 au lieu de 2.
                    (dossier / 'sous').mkdir()
                    for i, ou in ((1, dossier), (2, dossier / 'sous')):
                        cible = ou / f"temoin_dossier_{i}{source.suffix}"
                        cible.write_bytes(source.read_bytes())
                        temoins.append(cible)
                    source.unlink(missing_ok=True)

                    avant_cards = etat['cards']
                    # UN chemin de dossier, pas une liste : voir l'encadré ⚠⚠ ci-dessus.
                    page.set_input_files(f"#{etat['input_id']}", str(dossier))
                    _add_after_deposit(page, f"#{etat['input_id']}")
                    # Certaines apps font passer un dépôt multiple par l'APERÇU DE LOT (même
                    # chaîne que le fichier de lot et l'URL) : on ne présume pas, on regarde.
                    try:
                        page.wait_for_selector(_batch_create_button(page), state='visible',
                                               timeout=8000)
                        try:
                            with page.expect_navigation(wait_until='load', timeout=30000):
                                page.click(_batch_create_button(page), timeout=15000)
                        except Exception:
                            pass
                    except Exception:
                        pass
                    _settle_posts(page, outstanding, floor_ms=5000)
                    confirmations = _confirm_proposals(page, f"#{etat['input_id']}", outstanding,
                                                       most=len(temoins) + 1)
                    try:
                        page.wait_for_load_state('networkidle', timeout=15000)
                    except Exception:
                        pass
                    apres_cards = page.evaluate("(document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card').length")
                    dit = _messages_a_l_ecran(page)
                finally:
                    navigateur.close()

            # ORM de nouveau accessible, garde pas encore passée : la fenêtre pour compter.
            if modele is not None:
                try:
                    born = _born_since(modele, ids_avant)
                    crees = len(born)
                    # Une app dont plusieurs fichiers font d'office UNE card (`one_card`) : la card porte les deux.
                    from wama.common.utils.gathered_files import one_card_default
                    from wama.common.utils.port_fields import input_rows
                    if (one_card_default(app) and crees == 1
                            and len(input_rows(modele.objects.get(pk=min(born)))) == len(temoins)):
                        return True, (f"{detail_a} ; {len(temoins)} fichiers posés sur #{etat['input_id']} → une seule card "
                                      f"qui les porte tous, comme son domaine le déclare")
                except Exception:
                    crees = None
    except SkipScenario:
        raise
    except Exception as e:
        # ⚠ Ce message disait « navigateur/serveur indisponible » comme ses huit jumeaux. Il a
        # coûté un diagnostic : le premier run a rapporté 14 serveurs indisponibles alors que
        # le serveur tournait et que la faute était MON appel Playwright. Un skip nomme ce
        # qu'on a vu, pas ce qu'on suppose.
        raise SkipScenario(f"non mesuré — le pilotage a échoué ici, pas l'app "
                           f"({type(e).__name__}: {str(e)[:140]})")
    finally:
        # ⚠ `rmtree` sur un chemin DÉRIVÉ (`temoins[0].parent.parent`) viserait le parent du
        # dossier temporaire, c'est-à-dire /tmp. On efface la racine qu'on a créée, elle seule.
        if dossier is not None:
            shutil.rmtree(dossier, ignore_errors=True)
        _drop_new_sessions(sessions_before)

    trace = (f" ; {_total_nettoye(_nettoyes)} objet(s) de test nettoyé(s)" if _nettoyes else "")
    trace += f" ; « Ajouter » cliqué {confirmations} fois (proposition de la card)" \
        if confirmations else ""
    echecs = [f"HTTP {s} {u}" + (f" → {c}" if c else '') for s, u, c in posts if s >= 400]
    echecs += [f"échec réseau {u}" for u in failed]
    if crees is None:
        # Sans modèle d'élément on ne peut PAS conclure sur la moitié B : les cards ne
        # distinguent pas « 2 éléments » de « 1 lot de 2 ». On le dit au lieu de trancher.
        raise SkipScenario(f"{detail_a} ; mais le modèle d'élément de {app} est inconnu du "
                           f"PreviewRegistry : le nombre d'éléments créés n'est pas lisible, "
                           f"et les cards ({avant_cards} → {apres_cards}) ne le disent pas"
                           + trace)
    if crees == 0:
        if not emitted:
            return False, (f"{detail_a} ; mais poser 2 fichiers sur #{etat['input_id']} n'émet "
                           "AUCUNE requête et "
                           + (f"l'app répond à l'écran : « {dit} »" if dit else
                              "l'app ne dit rien — l'affordance est rendue par la card commune, "
                              "RIEN NE L'ÉCOUTE. Défaut muet") + trace)
        if outstanding() > 0:
            return False, (f"{detail_a} ; {outstanding()} requête(s) émise(s) restée(s) sans "
                           "réponse après 90 s" + trace)
        if echecs:
            return False, (f"{detail_a} ; les 2 fichiers sont refusés — "
                           f"{' | '.join(echecs[:2])}" + trace)
        return False, (f"{detail_a} ; requête(s) acceptée(s) ({len(posts)} POST) mais AUCUN "
                       f"élément en base ({avant_cards} → {apres_cards} cards)" + trace)
    if crees != len(temoins):
        return False, (f"{detail_a} ; mais {len(temoins)} fichiers posés → {crees} élément(s) "
                       f"en base ({avant_cards} → {apres_cards} cards) : l'app en PERD ou en "
                       f"DOUBLE" + trace)
    return True, (f"{detail_a} ; {len(temoins)} fichiers posés sur #{etat['input_id']} → "
                  f"{crees} éléments en base ({avant_cards} → {apres_cards} cards)" + trace)


def _accept_declare(app: str) -> str:
    """Les extensions que l'app DÉCLARE au catalogue — repli quand la card n'en porte pas."""
    try:
        from wama.common.app_registry import APP_CATALOG
        exts = list((APP_CATALOG.get(app) or {}).get('input_extensions') or ())
    except Exception:
        exts = []
    return ','.join(e if e.startswith('.') else f'.{e}' for e in exts)


def register_folder_import_scenarios():
    """Enregistre un scénario `<app>.folder_import` par app d'index — geste 14, part dossier."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.folder_import", app=label, stage="ui",
            description=f"Card d'entrée {label} : importer un dossier crée un élément par fichier",
            run=(lambda p=path, a=label: (lambda ctx: check_app_folder_import(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


#: Les ports d'une card qui JOINT, lus par la brique de la card : ceux qui tiennent plusieurs
#: fichiers (`multiple`), et les autres, à remplir si le bouton l'exige.
_ATTACH_PORTS = """(() => {
    const card = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('[data-wama-depot="attache"][data-wama-ports]');
    if (!card || !window.WamaInputSlots) return null;
    return { card: card.id, ports: WamaInputSlots.filePorts(card).map(p => {
        const input = document.getElementById(p.inputId);
        const pane = document.querySelector('[data-port-input="' + p.inputId + '"]');
        const box = pane && pane.querySelector('[data-one-card-box]');
        return { id: p.id, input: p.inputId, multiple: input.multiple,
                 several: !!(pane && pane.hasAttribute('data-port-several')),
                 sets: box ? (box.getAttribute('data-one-card-sets') || '') : null,
                 accept: input.getAttribute('accept') || '' }; }) };
})()"""
_DROP_ON_PORT = """([input, files]) => { const dt = new DataTransfer();
    files.forEach(f => dt.items.add(new File([Uint8Array.from(atob(f.b64), c => c.charCodeAt(0))],
                                             f.name, {type: f.type})));
    document.getElementById(input).closest('.drop-zone').dispatchEvent(new DragEvent('drop',
        {bubbles: true, cancelable: true, dataTransfer: dt})); }"""


def check_app_attach_lot(app: str, url_path: str):
    """Plusieurs fichiers déposés sur un port d'une card qui JOINT font-ils UN lot ? — sur CHAQUE
    port qui en prend plusieurs (`input multiple`, jeton `multi` ; 2026-11-18), une page chacun.
    (ok, detail) — `CARD_DESIGN §11.11 G`.

    Né du 2026-11-03 : de plusieurs fichiers glissés, le composer n'en gardait que le dernier ; et
    `.batch_actions` ne pouvait pas le voir, il monte son lot par le fichier de lot sur ces cards.
    Le `drop` part sur la zone, avec de vrais `File` : tout ce qui suit est le code de production.
    Ne démarre AUCUN traitement ; le verdict se lit en BASE (deux éléments, un seul lot de 2).

    Puis, là où la zone montre « Une seule card » (2026-12-28, `gathered_files`), le même dépôt
    l'interrupteur posé : UN élément, sans lot de 2. Un port dont le témoin ne se réunit pas (une
    image là où seules les vidéos vont ensemble) ne le montre pas : il est DIT, pas compté.
    """
    import base64
    import mimetypes

    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.utils.preview_registry import PreviewRegistry

    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible : les droits ne sont pas simulables")
    model = _element_model(app)
    if model is None:
        raise SkipScenario(f"{app} ne déclare pas de modèle d'élément au registre")
    sessions_before = _session_keys()
    witnesses = []

    def witness(accept):
        path = _fichier_temoin(accept)
        witnesses.append(path)
        return path

    # CHAQUE port qui prend plusieurs fichiers (2026-11-18, Fabien : « plusieurs partitions » — le
    # port secondaire du composer comme son principal), une page fraîche chacun.
    def deposit(rank, together=False):
        """(ok, détail, nombre de ports multiples) — le lot déposé sur le `rank`-ième d'entre eux ;
        `together` : l'interrupteur « Une seule card » posé."""
        known = set(model.objects.values_list('id', flat=True))
        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1000})
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': token,
                                      'domain': '127.0.0.1', 'path': '/'}])
                page = context.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f"{BASE_URL.rstrip('/')}{url_path}", wait_until='domcontentloaded', timeout=60000)
                page.wait_for_timeout(2500)
                card = page.evaluate(_ATTACH_PORTS)
                if not card:
                    raise SkipScenario("la card ne déclare pas `data-wama-depot=attache` : un dépôt y "
                                       "crée lui-même ses éléments (`.import`, `.batch_actions`)")
                # Un port de CONTEXTE prend plusieurs fichiers POUR une card (`data-port-several`) : il ne
                # fait jamais de lot (relevé le 2026-12-28 : `describer.attach_lot` rouge depuis son ajout).
                several = [port for port in card['ports'] if port['multiple'] and not port['several']]
                if not several:
                    raise SkipScenario("aucun port `multiple` sur cette card")
                main = several[rank]
                files = [witness(main['accept']) for _ in range(2)]
                # Le type MIME que le navigateur donne au fichier, tiré de son extension
                # (2026-11-18) : la table de deux extensions laissait un `.jpg` sans type, et
                # l'avatarizer, qui filtre son avatar par type, le refusait — un faux rouge.
                page.evaluate(_DROP_ON_PORT, [main['input'], [
                    {'name': f.name, 'b64': base64.b64encode(f.read_bytes()).decode(),
                     'type': mimetypes.guess_type(f.name)[0] or ''}
                    for f in files]])
                page.wait_for_timeout(1500)
                held = page.evaluate("(id) => WamaApp.inputEntries(document.getElementById(id)).length",
                                     main['input'])
                if held != 2:
                    return False, f"2 fichiers déposés sur « {main['id']} », le port en garde {held}", len(several)
                # L'interrupteur se montre SI ET SEULEMENT SI les fichiers vont ensemble (`sets`, la
                # déclaration servie) ; il se manie sur la card dépliée, comme par l'utilisateur.
                suffix = files[0].suffix.lower()
                goes = main['sets'] is not None and (not main['sets'] or any(
                    suffix in found.split(',') for found in main['sets'].split(';')))
                switch = page.locator(f"[data-port-input='{main['input']}'] [data-one-card]")
                if goes or switch.count():
                    tab = page.locator(f"#{card['card']} [data-port-tab='{main['id']}']")
                    _deplier_autour(page, f"#{card['card']} [data-port-tab]" if tab.count()
                                    else f"[data-port-input='{main['input']}'] [data-files-meta]")
                    if tab.count():
                        tab.first.click()
                shown = bool(switch.count()) and switch.is_visible()
                if shown != goes:
                    return False, (f"« {main['id']} » : interrupteur « Une seule card » "
                                   f"{'montré' if shown else 'absent'} pour deux {suffix}"), len(several)
                if shown:
                    switch.set_checked(together)
                elif together:
                    return None, f"« {main['id']} » : deux {suffix} ne se réunissent pas, une card chacun", len(several)
                meta = page.evaluate("(id) => document.querySelector('[data-port-input=\"' + id + '\"] "
                                     "[data-files-meta]').textContent", main['input'])
                said = 'une seule card' if together else 'un lot de 2'
                if said not in meta:
                    return False, f"« {main['id']} » : la card n'annonce pas « {said} » : « {meta} »", len(several)
                prompt = page.locator(f"#{card['card']} textarea")
                if prompt.count():
                    prompt.first.fill('witness')    # sans consigne, l'imager décrirait chaque image
                button = page.locator(f"#{card['card']} [data-entry-add]").first
                for port in card['ports']:          # les autres ports requis (l'avatar)
                    if button.is_enabled() or port is main:
                        continue
                    page.set_input_files(f"#{port['input']}", str(witness(port['accept'])))
                    page.wait_for_timeout(500)
                if not button.is_enabled():
                    raise SkipScenario(f"bouton grisé : {button.get_attribute('title') or 'entrée requise'}")
                try:
                    if together:
                        # Une card s'insère sans rechargement, et l'app peut GARDER ses fichiers au port
                        # (le Composer : plusieurs variations d'un même morceau) : la réponse fait foi.
                        with page.expect_response(
                                lambda r: r.request.method == 'POST' and 'multipart/form-data'
                                in (r.request.headers.get('content-type') or ''), timeout=90000) as added:
                            button.click()
                        if added.value.status >= 400:
                            return False, (f"« {main['id']} », une seule card : refusé "
                                           f"({added.value.text()[:200]})"), len(several)
                    else:
                        with page.expect_navigation(timeout=90000):
                            button.click()
                except PlaywrightTimeout:
                    stalled = True
                else:
                    stalled = False
            finally:
                browser.close()
        # Rien n'a rechargé : l'app a refusé chaque élément. Un témoin qui ne remplit pas ce que le
        # port EXIGE (l'objet 3D de l'avatarizer doit être riggé — `app_attribute_verdict`, le
        # jugement même de la vue d'ajout) laisse ce port NON MESURÉ, en le disant ; tout autre
        # refus est un échec (2026-11-18).
        if stalled:
            unfit = _witness_unfit(app, files[0])
            if unfit:
                return None, f"« {main['id']} » non mesuré : le témoin ne remplit pas ce que le port exige ({unfit})", len(several)
            return False, f"« {main['id']} » : 2 fichiers, aucun élément ajouté (la page n'a pas rechargé)", len(several)
        created = list(model.objects.filter(id__in=_born_since(model, known)).order_by('id'))
        if together:
            ok = len(created) == 1 and not errors
            return ok, (f"« {main['id']} », une seule card : 2 fichiers → {len(created)} élément(s)"
                        + (f" ; erreur de page : {errors[0][:200]}" if errors else '')), len(several)
        if len(created) != 2:
            return False, f"« {main['id']} » : 2 fichiers → {len(created)} élément(s) en base", len(several)
        # Le lot de chaque élément par la lecture commune (`batch_of`) : la liaison `batch_item`
        # des apps comme la clé directe du converter, qui laissait la sonde voir « aucun lot ».
        from wama.common.utils.batch_common import batch_of
        lots = {batch.id: batch.total for batch in map(batch_of, created) if batch is not None}
        if list(lots.values()) != [2]:
            return False, (f"« {main['id']} » : 2 éléments, mais les lots sont {lots} "
                           f"(attendu : un lot de 2)"), len(several)
        if errors:
            return False, f"erreur de page : {errors[0][:200]}", len(several)
        return True, f"« {main['id']} » → 2 éléments, 1 lot de 2", len(several)

    try:
        with _garde_de_montage(app, 'attach_lot'):
            ok, detail, count = deposit(0)
            verdicts, details = [ok], [detail]
            for rank in range(1, count if ok is not False else 1):
                ok, detail, _count = deposit(rank)
                verdicts.append(ok)
                details.append(detail)
                if ok is False:
                    break
            for rank in range(count if False not in verdicts else 0):
                ok, detail, _count = deposit(rank, together=True)
                verdicts.append(ok)
                details.append(detail)
            # Vert : aucun port en échec et au moins un port mesuré ; un port non mesuré est DIT.
            ok = False not in verdicts and True in verdicts
            return ok, ('2 fichiers par port multiple : ' if ok else '') + ' ; '.join(details)
    finally:
        for path in witnesses:
            path.unlink(missing_ok=True)
        _drop_new_sessions(sessions_before)


def register_attach_lot_scenarios():
    """Un scénario `<app>.attach_lot` par app d'index — SKIP nommé sur une card dont le dépôt crée."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.attach_lot", app=label, stage="ui",
            description=f"Card d'entrée {label} : plusieurs fichiers déposés sur un port font un lot",
            run=(lambda p=path, a=label: (lambda ctx: check_app_attach_lot(a, p)))(),
            timeout_s=480, vram_gb=0.0,      # deux dépôts par port depuis le 2026-12-28, trois ports au composer
        )


#: Ce que l'onglet « Éléments d'entrée » d'une card montre : ses tuiles par port, ce qu'il dit, ses boutons.
_HELD_STATE = """(id) => {
    const card = [...document.querySelectorAll('.wama-card[data-id="' + id + '"]')].find(c => !c.classList.contains('is-batch'));
    const host = card && card.querySelector('[data-card-inputs]'), root = host && host.querySelector('[data-held-card]');
    if (!root) return null;
    const words = sel => { const el = root.querySelector(sel); return el && el.offsetParent ? el.textContent.trim() : ''; };
    return { open: !!host.offsetParent, input: (root.querySelector('.wama-port-pane.is-active input[type=file]') || {}).id || '',
             port: (root.querySelector('.wama-port-pane.is-active') || {dataset: {}}).dataset.portPane || '',
             tiles: [...root.querySelectorAll('.wama-port-pane.is-active :is(.wama-file-tile, .wama-file-one)')].map(t => t.title),
             said: words('[data-held-said]'), meta: words('.wama-port-pane.is-active [data-files-meta]'),
             apply: words('[data-held-apply]'), launch: words('[data-held-launch]'),
             fresh: !!root.querySelector('.is-fresh') }; }"""


def check_app_card_inputs(app: str, url_path: str, page_hook=None):
    """LES FICHIERS D'UNE CARD DE LA FILE (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée ») — (ok, détail).

    Une card née de la card d'entrée, un fichier témoin. Son onglet « Éléments d'entrée » montre ce fichier ; les
    flèches passent d'un onglet à l'autre. Un fichier choisi attend, se défait, puis « Mettre à jour » le pose : la card
    le montre, onglet ouvert, et la base le porte. Deux fichiers à une card d'un seul ne changent rien : elle le dit et
    les pose dans la première card de la file. Puis un lot de deux fichiers : le sien en montre un par card, en ajouter
    en fait une card, en retirer supprime la sienne. Ne lance AUCUN traitement. `page_hook(page)` : contre-épreuve."""
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario
    token = _test_session_key(app)
    model = _element_model(app)
    if not token or model is None:
        raise SkipScenario("aucun compte de test, ou pas de modèle d'élément au registre")
    sessions_before, witnesses, errors, verdicts, unplayed = _session_keys(), [], [], [], ''

    def witness(accept):
        witnesses.append(_fichier_temoin(accept))
        return witnesses[-1]

    def verdict(ok, text):
        verdicts.append((bool(ok), text))

    try:
        with _garde_de_montage(app, 'card_inputs'), sync_playwright() as p:
            known = _in_plain_thread(lambda: set(model.objects.values_list('id', flat=True)))
            browser = p.chromium.launch()
            try:
                context = browser.new_context(viewport={'width': 1500, 'height': 1100})
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': token, 'domain': '127.0.0.1', 'path': '/'}])
                page = context.new_page()
                page.set_default_timeout(15000)
                page.on('pageerror', lambda e: errors.append(str(e)))
                accept_dialogs(page)
                if page_hook:
                    page_hook(page)
                url = f"{BASE_URL.rstrip('/')}{url_path}"
                page.goto(url, wait_until='load', timeout=60000)
                page.wait_for_timeout(800)
                entry = page.evaluate(_ATTACH_PORTS)
                works = [one for one in (entry or {}).get('ports', ()) if one['id'].startswith('work') and not one['several']]
                if not works:
                    raise SkipScenario("aucun port de travail de fichier sur la card d'entrée")
                main = works[0]
                first = witness(main['accept'])
                page.set_input_files(f"#{main['input']}", str(first))
                prompt = page.locator(f"#{entry['card']} textarea")
                if prompt.count():
                    prompt.first.evaluate("(t) => { t.value = 'witness'; t.dispatchEvent(new Event('input', {bubbles: true})); }")
                page.wait_for_timeout(500)
                button = page.locator(f"#{entry['card']} [data-entry-add]").first
                for port in entry['ports']:
                    if button.is_enabled() or port is main:
                        continue
                    page.set_input_files(f"#{port['input']}", str(witness(port['accept'])))
                    page.wait_for_timeout(500)
                if not button.is_enabled():
                    raise SkipScenario(f"bouton grisé : {button.get_attribute('title') or 'entrée requise'}")
                button.evaluate('(b) => b.click()')
                born = set()
                for _turn in range(40):
                    page.wait_for_timeout(500)
                    born = _in_plain_thread(lambda: _born_since(model, known))
                    if born:
                        break
                if not born:
                    raise SkipScenario(f"le témoin n'a pas fait de card ({_witness_unfit(app, first) or 'raison inconnue'})")
                pk = min(born)
                _reread(page, url)
                reference = _in_plain_thread(lambda: _reference_on(app, model, pk))
                page.evaluate("""() => { window.__wamaSaid = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
                    if (n.className === 'wama-toast') window.__wamaSaid.push(n.textContent); }))).observe(document.body, {childList: true}); }""")
                _held_card_gestures(page, pk, main, entry['card'], first, witness, verdict,
                                    lambda: _in_plain_thread(lambda: _held_names(model, pk)))
                if reference:                  # elle décrivait l'ancien fichier : détachée, dite, jamais effacée
                    said = page.evaluate("() => window.__wamaSaid.join(' | ')")
                    left = _in_plain_thread(lambda: _held_names(model, pk).get('reference_result'))
                    verdict(Path(reference).name in said and 'détaché' in said and not left and Path(reference).exists(),
                            f"la référence de l'ancien fichier quitte la card, le dit et reste sur le disque ({said} ; {left})")
                    _in_plain_thread(lambda: _forget_file(reference))
                unplayed = _held_lot_gestures(page, url, entry, main, model, witness, verdict)
            except SkipScenario:
                raise
            except Exception as error:
                verdict(False, f"geste interrompu : {type(error).__name__} — {(str(error).splitlines() or [''])[0][:220]}")
            finally:
                browser.close()
    finally:
        for path in witnesses:
            path.unlink(missing_ok=True)
        _drop_new_sessions(sessions_before)
    verdict(not errors, f"aucune erreur JS ({errors[:2]})")
    failed = [text for ok, text in verdicts if not ok]
    return not failed, (f"fichiers d'une card de {app} : {len(verdicts) - len(failed)}/{len(verdicts)} gestes"
                        + (f" — lot NON JOUÉ : {unplayed}" if unplayed else '')
                        + (f" — ÉCHECS : {failed}" if failed else ''))


def _reread(page, url):
    """La page relue. Un ajout la recharge parfois d'elle-même au même instant : le navigateur garde une seule des deux."""
    for left in (2, 1, 0):
        try:
            page.goto(url, wait_until='load', timeout=60000)
            break
        except Exception:
            if not left:
                raise
            page.wait_for_timeout(1500)
    page.wait_for_timeout(800)


def _reference_on(app, model, pk) -> str:
    """Une référence de mesure témoin posée sur la card, quand son app se mesure ; son chemin, '' sinon."""
    from django.core.files.base import ContentFile
    from wama.common.services.result_evaluation import evaluation_spec
    spec = evaluation_spec(app)
    if spec is None:
        return ''
    card = model.objects.get(pk=pk)
    getattr(card, spec.reference_field).save('wama_temoin_reference.txt', ContentFile('bonjour'.encode()), save=True)
    return getattr(card, spec.reference_field).path


def _forget_file(path) -> None:
    """Un fichier que ce passage a écrit, et son annonce « libéré »."""
    from wama.common.models import ReleasedFile
    ReleasedFile.objects.filter(path=Path(path).relative_to(settings.MEDIA_ROOT).as_posix()).delete()
    Path(path).unlink(missing_ok=True)


@contextmanager
def _card_density(app: str, density: str = 'v3'):
    """Le compte de test montre ses cards en `density` le temps du passage, puis reprend la sienne : un scénario qui
    lit une card entière ne dépend pas de ce qu'un autre a laissé (2026-12-31 : deux rouges, « Adaptatif » gardé)."""
    from wama.accounts.models import UserProfile
    rows = lambda: UserProfile.objects.filter(user_id=_test_account_id(app))
    before = _in_plain_thread(lambda: rows().values_list('card_design', flat=True).first())
    _in_plain_thread(lambda: rows().update(card_design=density))
    try:
        yield
    finally:
        if before is not None:
            _in_plain_thread(lambda: rows().update(card_design=before))


def _held_names(model, pk) -> dict:
    """Les noms des fichiers de la card, port par port, tels que la base les porte."""
    from wama.common.services import card_inputs
    return {port['id']: [f['name'] for f in port['files']] for port in card_inputs.held(model.objects.get(pk=pk))['ports']}


def _held_card_gestures(page, pk, main, entry_id, first, witness, verdict, held):
    """Les gestes de `check_app_card_inputs`, dans l'ordre."""
    # La page peut porter le même id sur deux surfaces : la card est celle qui a l'onglet, et que la file montre.
    page.evaluate("""(id) => { const c = [...document.querySelectorAll('.wama-card[data-id="' + id + '"]')].find(c => c.querySelector('[data-card-tab]'));
        if (!c) return; for (let n = c.parentElement; n; n = n.parentElement) if (n.classList.contains('collapse')) n.classList.add('show');
        c.classList.add('is-kept'); c.scrollIntoView({block: 'center'}); }""", str(pk))
    page.wait_for_timeout(500)
    state = lambda: page.evaluate(_HELD_STATE, str(pk))
    tab = page.locator(f'.wama-card[data-id="{pk}"]:not(.is-batch) [data-card-tab="inputs"]').first
    if not tab.is_visible():
        return verdict(False, "la card ne montre pas ses deux onglets")

    def settled(want, turns=30):
        """L'état de l'onglet dès que `want(état)` est vrai, sinon le dernier lu."""
        seen = None
        for _turn in range(turns):
            seen = state()
            if seen and want(seen):
                return seen
            page.wait_for_timeout(300)
        return seen or {}

    tab.click()
    seen = settled(lambda s: s['tiles'])
    verdict(seen.get('open') and seen.get('tiles') and not seen.get('apply'),
            f"l'onglet montre le fichier de la card, sans rien à valider ({seen})")
    page.keyboard.press('ArrowRight')
    shown = page.evaluate("() => (document.activeElement.dataset || {}).cardTab")
    verdict(shown == 'preview' and not (state() or {}).get('open'), f"flèche droite : la prévisualisation ({shown})")
    page.keyboard.press('ArrowLeft')
    verdict((settled(lambda s: s['open']) or {}).get('open'), "flèche gauche : les fichiers")

    if seen.get('port') != main['id']:
        tab_of = page.locator(f'.wama-card[data-id="{pk}"] [data-held-card] [data-port-tab="{main["id"]}"]')
        if tab_of.count():
            tab_of.first.click()
    before = held()[main['id']]
    seen = settled(lambda s: s['tiles'])
    several = len(before) and page.evaluate("(id) => document.getElementById(id).closest('[data-port-pane]')._wamaHeld.several", seen['input'])
    second = witness(first.suffix)
    page.set_input_files(f"#{seen['input']}", str(second))
    seen = settled(lambda s: s['apply'])
    verdict(second.name in seen.get('tiles', ()) and seen.get('fresh') and seen.get('apply') == 'Mettre à jour'
            and (several or 'Remplacera' in seen.get('meta', '')), f"un fichier choisi attend « Mettre à jour » ({seen})")
    verdict(held()[main['id']] == before, "rien n'est parti avant « Mettre à jour »")
    page.locator(f'.wama-card[data-id="{pk}"] [data-files-keep]:visible').first.click()
    seen = settled(lambda s: not s['apply'])
    verdict(not seen.get('apply') and second.name not in seen.get('tiles', ()), f"« Garder » rend le fichier d'avant ({seen})")

    if not several:
        page.set_input_files(f"#{seen['input']}", [str(first), str(second)])
        seen = settled(lambda s: 'un seul fichier' in s['said'])
        offer = page.locator(f'.wama-card[data-id="{pk}"] [data-held-new-cards]')
        verdict('rien n’a changé' in seen.get('said', '') and not seen.get('apply') and offer.count(),
                f"deux fichiers à une card d'un seul : rien ne change, elle le dit ({seen})")
        if offer.count():
            offer.first.click()
            page.wait_for_timeout(1500)
            laid = page.evaluate("(id) => WamaApp.inputEntries(document.getElementById(id)).length", main['input'])
            verdict(laid == 2, f"« En faire de nouvelles cards » : la première card de la file en tient {laid}")
            page.evaluate("(id) => { const i = document.getElementById(id); i.value = ''; i.dispatchEvent(new Event('change', {bubbles: true})); }", main['input'])
        seen = settled(lambda s: s['tiles'] and not s['said'])

    page.set_input_files(f"#{seen['input']}", str(second))
    settled(lambda s: s['apply'])
    page.locator(f'.wama-card[data-id="{pk}"] [data-held-apply]').first.click()
    seen = settled(lambda s: s['tiles'] and not s['apply'] and not s['fresh'], turns=60)
    after = held()[main['id']]
    verdict(len(after) == len(before) + (1 if several else 0) and after != before and seen.get('open')
            and seen.get('tiles') == after, f"« Mettre à jour » : la card porte et montre {after} (avant : {before} ; onglet : {seen})")


#: L'onglet d'un LOT, trouvé par l'une de ses cards : ses tuiles, son bouton, l'entrée qui prend un fichier.
_HELD_LOT = """(id) => {
    const card = [...document.querySelectorAll('.wama-card[data-id="' + id + '"]')].find(c => !c.classList.contains('is-batch'));
    const group = card && card.closest('.batch-group'), lot = group && group.querySelector('.wama-card.is-batch');
    const host = lot && lot.querySelector('[data-card-inputs]');
    if (!host) return null;
    lot.setAttribute('data-held-lot', '');
    const apply = host.querySelector('[data-held-apply]'), input = host.querySelector('.wama-port-pane.is-active input[type=file]');
    return { open: !!host.offsetParent, tiles: [...host.querySelectorAll('.wama-port-pane.is-active .wama-file-tile')].map(t => t.title),
             input: (input || {}).id || '', apply: apply && apply.offsetParent ? apply.textContent.trim() : '' }; }"""


def _held_lot_gestures(page, url, entry, main, model, witness, verdict):
    """Les fichiers d'un LOT de fichiers différents : un par card, un de plus, un de moins. Rend ce qui empêche de les
    jouer, sinon ''."""
    from wama.common.utils.batch_common import batch_elements, batch_of
    known = _in_plain_thread(lambda: set(model.objects.values_list('id', flat=True)))
    _reread(page, url)
    page.set_input_files(f"#{main['input']}", [str(witness(main['accept'])) for _one in range(2)])
    page.wait_for_timeout(800)
    button = page.locator(f"#{entry['card']} [data-entry-add]").first
    if not button.is_enabled():
        return 'la card exige autre chose que ses fichiers'
    button.evaluate('(b) => b.click()')

    def members_of(pk):
        """Les cards du lot de `pk`, relu à chaque fois : à l'arrivée, chacune a d'abord son lot d'une."""
        card = model.objects.filter(pk=pk).first()
        lot = card and batch_of(card)
        return [one.pk for one in batch_elements(lot, model)] if lot else []

    members = lambda: _in_plain_thread(lambda: members_of(kept))
    born, kept = set(), None
    for _turn in range(40):
        page.wait_for_timeout(500)
        born = _in_plain_thread(lambda: _born_since(model, known))
        kept = max(born, default=None)
        if len(born) == 2 and len(members()) == 2:
            break
    else:
        return f'deux fichiers déposés font {len(born)} card(s), sans lot commun'

    def opened(want):
        """La file relue, l'onglet du lot ouvert ; son état dès que `want(état)`."""
        _reread(page, url)
        if page.evaluate(_HELD_LOT, str(kept)) is None:
            return {}
        page.locator('[data-held-lot] [data-lot-files]').first.click()
        return waited(want)

    def waited(want):
        seen = {}
        for _turn in range(30):
            seen = page.evaluate(_HELD_LOT, str(kept)) or {}
            if seen and want(seen):
                break
            page.wait_for_timeout(300)
        return seen

    def count(want):
        for _turn in range(40):
            if len(members()) == want:
                break
            page.wait_for_timeout(500)
        return members()

    seen = opened(lambda s: len(s['tiles']) == 2)
    verdict(seen.get('open') and len(seen.get('tiles', ())) == 2, f"le lot montre un fichier par card ({seen})")
    if not seen.get('input'):
        return ''
    page.set_input_files(f"#{seen['input']}", str(witness(main['accept'])))
    seen = waited(lambda s: s['apply'])
    verdict(seen.get('apply') == 'Mettre à jour le lot' and len(members()) == 2, f"un fichier de plus attend « Mettre à jour le lot » ({seen})")
    page.locator('[data-held-lot] [data-held-apply]').first.click()
    verdict(len(count(3)) == 3, f"le fichier ajouté fait une card du lot ({members()})")
    seen = opened(lambda s: len(s['tiles']) == 3)
    verdict(len(seen.get('tiles', ())) == 3, f"le lot relu montre trois fichiers ({seen})")
    page.locator('[data-held-lot] .wama-file-x:visible').first.click()
    waited(lambda s: s['apply'])
    page.locator('[data-held-lot] [data-held-apply]').first.click()
    left = count(2)
    verdict(len(left) == 2 and kept in left, f"le fichier retiré emporte sa card, après accord ({left})")
    return ''


def register_card_inputs_scenarios():
    """Un scénario `<app>.card_inputs` par page d'app à une file."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.card_inputs", app=label, stage="ui",
            description=(f"Card de la file {label} : ses fichiers revus dans leur onglet, l'un remplacé — il attend, se défait, "
                         f"puis se pose ; deux fichiers à une card d'un seul ne changent rien et font de nouvelles cards ; "
                         f"un lot : un fichier par card, un de plus, un de moins"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_card_inputs(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


# ⧉ / 🗑 of a card, by SUFFIX — graphies differ by app (see `check_app_duplicate_delete`).
# Shared with the settings gesture, which mounts a second element with them (check d).
DUP_SEL = '[class$="duplicate-btn"], [class*="duplicate-btn "]'
DEL_SEL = '[class$="delete-btn"], [class*="delete-btn "]'


def _visible(sel):
    return ', '.join(s.strip() + ':visible' for s in sel.split(','))


def _copy_placement_verdict(model, source_id, copy_id) -> str:
    """Où la copie ⧉ a atterri, jugée à LA règle (`batch_common.place_copy`) : sœur dans le lot de
    l'original quand c'est un VRAI lot (plus d'un élément) de celui qui duplique, sinon son propre
    lot d'un. `''` si elle est juste, sinon ce qui ne va pas. À lire hors du contexte Playwright
    (`_in_plain_thread`). Mesuré avant la règle (2026-11-02) : quatre placements pour dix apps,
    dont un que ce scénario ACCOMMODAIT (il dépliait le lot de deux né d'une card seule)."""
    from wama.common.utils.batch_common import batch_of
    source = model.objects.filter(pk=source_id).first()
    copy = model.objects.filter(pk=copy_id).first()
    if source is None or copy is None:
        return ''
    lot, own = batch_of(source), batch_of(copy)
    if own is None:
        return f'la copie #{copy_id} est restée sans lot'
    if lot is None:
        return ''
    joined = own.pk == lot.pk
    real_before = (lot.total - (1 if joined else 0)) > 1 and lot.user_id == copy.user_id
    if real_before and not joined:
        return f'la copie #{copy_id} d’une fille du lot #{lot.pk} n’a pas rejoint son lot'
    if joined and not real_before:
        return f'la copie #{copy_id} d’une card seule l’a changée en lot de deux (#{lot.pk})'
    return ''


# ── Gestes 3 et 4 : DUPLIQUER puis SUPPRIMER un élément ────────────────────────────────
#
# POURQUOI CE SCÉNARIO EXISTE (WAMA_VERIFICATION.md §3, phase 1). Sur les ~16 gestes que la
# convention rend obligatoires, UN SEUL était prouvé par un clic (le dépôt). Tous les autres
# n'étaient attestés que par la grille — c'est-à-dire par l'ADOPTION de la brique, jamais par
# son fonctionnement. La journée du 2026-08-22 a montré deux fois ce que vaut cette différence :
# l'anonymizer rendait un 400 à TOUS ses utilisateurs avec une grille verte.
#
# CE QU'IL MESURE EN PLUS DU GESTE. Les boutons `.duplicate-btn` / `.delete-btn` ne viennent
# PAS d'un partial commun : chaque app les réécrit dans son propre gabarit de card. Leur
# uniformité est donc une CONVENTION tenue par discipline (contrat documenté en tête de
# `_media_card.html` & co.), et une convention non mesurée dérive. Ce scénario est le seul
# endroit où elle est vérifiée sur pièces.
#
# ⚠ IL NE SUPPRIME QUE CE QU'IL A CRÉÉ. La suppression vise l'identifiant APPARU entre les deux
# relevés — jamais « la première card », qui appartiendrait à un vrai travail de l'utilisateur
# (règle : pas de test destructif ; le compte id=1 est le compte réel de Fabien).
def check_app_duplicate_delete(app: str, url_path: str):
    """Dupliquer un élément puis supprimer le doublon remet-il la file dans son état ? (ok, detail).

    Auto-nettoyant par construction : le doublon créé par le geste EST celui que le geste
    suivant supprime. Un aller-retour réussi ne laisse aucun résidu — et s'il en laisse, le
    filet ORM du `finally` s'en charge et le DIT.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    _nettoyes = []
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    # Identifiants des cards présentes — la seule source qui permette de distinguer le doublon
    # d'un élément préexistant SANS lire l'ORM (interdit pendant `sync_playwright`).
    IDS = IDS_CARDS_JS

    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
    except Exception:
        modele = None
    ids_avant_orm = set()
    monte, montes_nettoyes = set(), 0      # l'élément que le scénario dépose lui-même (file vide)
    if modele is not None:
        try:
            ids_avant_orm = set(modele.objects.values_list('id', flat=True))
        except Exception:
            modele = None

    sessions_before = _session_keys()
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")
    detail = ''
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()
                # La suppression demande confirmation sur plusieurs apps (`confirm()` natif).
                # Sans ce gestionnaire, Playwright la refuse par défaut et le geste échouerait
                # pour une raison qui n'a rien à voir avec ce qu'on mesure.
                accept_dialogs(page)
                echecs = []
                page.on('response', lambda r: (
                    echecs.append(f"{r.status} {r.url.split('?')[0]}")
                    if r.request.method == 'POST' and r.status >= 400 else None))

                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, url)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_timeout(1200)

                ids0 = page.evaluate(IDS)
                if not ids0:
                    # MONTAGE, pas geste mesuré. Première version : on SKIPPAIT ici. Résultat
                    # mesuré le 2026-08-22 — **14 apps sur 14 en skip**, parce que `<app>.import`
                    # nettoie derrière lui et laisse donc les files vides. Un scénario qui ne
                    # peut jamais tourner est pire qu'absent : il occupe la ligne du rapport en
                    # promettant une couverture qu'il n'apporte pas.
                    #
                    # On monte donc la fixture ici. On ne recopie PAS l'heuristique à trois crans
                    # de `check_app_import` : on s'en tient au CONTRAT de la brique commune —
                    # le champ de fichier de la card d'entrée (`[data-wama-nic]`), hors champs
                    # de lot et de référence. Si ce contrat ne suffit pas, on SKIPPE : l'import
                    # a son propre scénario, ce n'est pas ici qu'on doit le diagnostiquer.
                    exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'
                    champ = page.query_selector(
                        f'{_page_scope(page)}[data-wama-nic] input[type=file]:not({exclus})')
                    if not champ:
                        raise SkipScenario(
                            "file vide et aucun champ d'import au contrat de la card commune "
                            "— impossible de monter un élément à dupliquer (l'import lui-même "
                            "est mesuré par `<app>.import`)")
                    # Le témoin est fabriqué d'après l'`accept` DÉCLARÉ par le champ : une app
                    # qui n'accepte que du .wav rejetterait un .txt, et on lirait un échec de
                    # validation comme un défaut de duplication.
                    temoin_fixture = _fichier_temoin(champ.get_attribute('accept') or '')
                    try:
                        champ.set_input_files(str(temoin_fixture))
                        _add_after_deposit(page, champ)
                        ids0 = _cards_after_mount(page, IDS)
                        monte.update(int(i) for i in ids0 if str(i).isdigit())
                    finally:
                        try:
                            temoin_fixture.unlink()
                        except OSError:
                            pass
                    if not ids0:
                        raise SkipScenario(
                            "file vide et le dépôt de montage n'a créé aucun élément — le geste "
                            "n'a pas d'objet ici (cause à chercher dans `<app>.import`)")
                # ⚠ Les apps NE PARTAGENT PAS un nom de classe unique : anonymizer écrit
                # `.delete-btn`, converter `.job-delete-btn`, et un grep sur « delete-btn »
                # matche les DEUX (la sous-chaîne), ce qui avait fait conclure à tort que la
                # convention était tenue (erreur du 2026-08-22). On vise donc le SUFFIXE, et on
                # RAPPORTE la graphie trouvée : le geste est mesuré, la divergence est dite —
                # jamais masquée par un sélecteur tolérant et muet.
                DUP, DEL = DUP_SEL, DEL_SEL
                # Un utilisateur ne clique que ce qu'il VOIT. Sans ce filtre, `.first` peut
                # résoudre sur la card d'un lot replié (dimensions nulles) et le clic expire —
                # en accusant l'environnement au lieu de dire « le bouton est masqué ».
                visible = _visible
                bouton_dup = page.query_selector(DUP)
                if not bouton_dup:
                    return False, (f"{len(ids0)} élément(s) en file mais AUCUN bouton de "
                                   "duplication (ni `.duplicate-btn`, ni suffixe équivalent) — "
                                   "la convention de card n'est pas tenue par cette app")
                graphies = page.evaluate(
                    "(() => {const n = c => [...document.querySelectorAll(c)]"
                    ".flatMap(e => [...e.classList]).filter(x => x.endsWith('delete-btn') "
                    "|| x.endsWith('duplicate-btn')); return [...new Set(n('*'))].join(', ');})()")

                # ⚠ CLIQUER PAR LOCATOR, JAMAIS PAR ElementHandle (corrigé le 2026-08-23).
                # `query_selector` rend un HANDLE sur un nœud PRÉCIS. Or les files se
                # rafraîchissent : sur transition de statut, l'app REMPLACE le nœud de la card
                # (`refreshCard`, partial serveur). Le handle capturé pointe alors sur un nœud
                # détaché, et Playwright réessaie l'actionnabilité jusqu'au timeout.
                # C'est exactement ce qui faisait skipper describer et synthesizer en
                # « ElementHandle.click: Timeout 30000ms » : deux apps qui DÉMARRENT le
                # traitement au dépôt, donc dont la card change d'état pendant le scénario.
                # Diagnostiqué au navigateur — le bouton était visible, actif, `pointer-events:
                # auto`, et `elementFromPoint` renvoyait bien son icône : rien n'était masqué.
                # Un locator RE-RÉSOUT le sélecteur à chaque tentative : il suit le re-rendu.
                # L'élément dupliqué, lu à l'adresse de son bouton (`…/duplicate/<id>/`) — celle
                # d'un ⧉ de LOT (`batch/<id>/duplicate/`) ne désigne pas un élément.
                button = page.locator(visible(DUP)).first
                source = re.search(r'/duplicate/(\d+)/?$',
                                   button.get_attribute('data-duplicate-url') or '')
                button.click(timeout=15000)
                page.wait_for_timeout(3000)
                ids1 = page.evaluate(IDS)
                nouveaux = [i for i in ids1 if i not in ids0]
                if len(ids1) <= len(ids0) or not nouveaux:
                    return False, (f"clic sur `.duplicate-btn` : la file ne bouge pas "
                                   f"({len(ids0)} → {len(ids1)} cards)"
                                   + (f" ; requêtes en échec : {echecs[0]}" if echecs else
                                      " ; AUCUNE requête en échec — le bouton n'est pas écouté"))

                doublon = nouveaux[0]
                # Où la copie a ATTERRI (la règle commune) — en base, donc hors de la boucle
                # d'événements de Playwright. Un écart rend le geste rouge ; la copie reste en file
                # et le filet ORM du `finally` la retire.
                if modele is not None and source:
                    misplaced = _in_plain_thread(_copy_placement_verdict, modele,
                                                 int(source.group(1)), int(doublon))
                    if misplaced:
                        return False, f"⧉ : {misplaced} (graphies : {graphies or '—'})"

                # ── DÉPLIER LE LOT SI LE DOUBLON Y ATTERRIT ────────────────────────────────
                # Mesuré au navigateur le 2026-08-23 : sur describer et synthesizer, dupliquer
                # CONSOLIDE l'élément et son doublon dans un LOT, dont le conteneur `.collapse`
                # est replié par défaut. La card du doublon a donc des dimensions NULLES
                # (`getBoundingClientRect` → 0×0, `offsetParent` null) et son bouton Supprimer
                # n'est jamais actionnable : `click()` attendait 30 s puis abandonnait.
                # Le scénario lisait cet abandon comme « navigateur indisponible » — un skip qui
                # accusait l'environnement alors que la page allait parfaitement bien.
                # On déplie par le VRAI geste — mécanique commune `_deplier_autour()`.
                _deplier_autour(page, f'.wama-card[data-id="{doublon}"]')

                sel_del = f'.wama-card[data-id="{doublon}"] :is({DEL})'
                if not page.query_selector(sel_del):
                    sel_del = f':is({DEL})[data-id="{doublon}"]'
                if not page.query_selector(sel_del):
                    return False, (f"doublon #{doublon} créé, mais aucun bouton de suppression "
                                   f"ne le porte (graphies vues dans la page : {graphies or '—'}) "
                                   "— il RESTE en file (nettoyé par le filet ORM)")
                # Locator ici aussi : la card du doublon vient d'apparaître et peut être
                # re-rendue par le premier tour de polling (même cause que ci-dessus).
                page.locator(f'{sel_del}:visible').first.click(timeout=15000)
                # Le DÉPART de la card, pas une durée (même règle que `delete_from_batch`) : le 🗑
                # commun enchaîne trois requêtes — aperçu des fichiers libérés, retrait, décision
                # sur les fichiers — avant de retirer la card ; une attente fixe de 3 s rendait le
                # geste rouge sur un serveur chargé (balayage du 2026-11-21, vert rejoué seul).
                try:
                    page.wait_for_function(
                        "(id) => !(document.querySelector('.tab-pane[data-domain].active') || document)"
                        ".querySelector('.wama-card[data-id=\"' + id + '\"]')",
                        arg=str(doublon), timeout=15000)
                except Exception:
                    pass
                ids2 = page.evaluate(IDS)
                if doublon in ids2:
                    return False, (f"doublon #{doublon} toujours présent après clic sur "
                                   f"`.delete-btn` ({len(ids1)} → {len(ids2)} cards)"
                                   + (f" ; {echecs[0]}" if echecs else ""))
                detail = (f"aller-retour complet : {len(ids0)} → {len(ids1)} (doublon #{doublon}) "
                          f"→ {len(ids2)} cards ; graphies : {graphies or '—'}")
            finally:
                navigateur.close()
    except SkipScenario:
        raise
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        _drop_new_sessions(sessions_before)
        if modele is not None:
            try:
                restes = _born_since(modele, ids_avant_orm)
                if restes:
                    _purge_created(modele, restes)
                    _nettoyes.append(len(restes - monte))
                    montes_nettoyes = len(restes & monte)
            except Exception:
                pass

    # Un résidu n'invalide pas le geste, mais il se DIT : il signifie que la suppression a
    # retiré la card de l'écran sans supprimer l'objet — exactement le genre d'écart qu'un
    # « vert » muet laisserait s'installer. ⚠ L'élément que le scénario a MONTÉ (file vide) n'en est
    # pas un : il reste par construction jusqu'au nettoyage, et le compter faisait dire « objet non
    # supprimé » à chaque passage sur une file vide (dix apps, relevé du 17 au 19/11) — il se dit
    # « de montage », comme dans les autres gestes.
    if montes_nettoyes:
        detail += f" ; {montes_nettoyes} élément(s) de montage nettoyé(s)"
    if sum(_nettoyes):
        return True, (f"{detail} ⚠ mais {sum(_nettoyes)} objet(s) subsistai(en)t en base après "
                      "le geste — la card disparaît de l'écran sans que l'objet soit supprimé")
    return True, detail


def register_duplicate_delete_scenarios():
    """Enregistre un scénario `<app>.duplicate_delete` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.duplicate_delete", app=label, stage="ui",
            description=f"File {label} : dupliquer un élément puis supprimer le doublon",
            run=(lambda p=path, a=label: (lambda ctx: check_app_duplicate_delete(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Geste 2 : OUVRIR LES PARAMÈTRES d'un élément ───────────────────────────────────────
#
# POURQUOI CE SCÉNARIO, ET POURQUOI MAINTENANT (2026-08-23). Le ⚙ vient d'obtenir sa brique
# (`queue-actions.js`) et son critère de grille (`settings_wiring`, vert sur 10/10). Or ce
# critère atteste précisément DEUX PRÉSENCES — le bouton au contrat dans le gabarit, l'ouvreur
# déclaré dans le JS — et rien de plus : il ne peut pas voir qu'un ouvreur lève avant d'afficher,
# qu'une modale s'ouvre VIDE faute de schéma, ni qu'un second handler la referme aussitôt.
# « Un critère de grille atteste une ADOPTION, jamais un FONCTIONNEMENT » (WAMA_VERIFICATION §1) :
# le vert de `settings_wiring` est donc exactement ce qui APPELLE ce clic, pas ce qui le remplace.
#
# CE QU'IL EXIGE, ET POURQUOI CHAQUE EXIGENCE EST LÀ :
#   1. le bouton existe au contrat commun → sinon la brique ne le voit pas ;
#   2. le clic OUVRE une modale visible → c'est le geste, et c'est ce qu'aucune analyse ne prouve ;
#   3. la modale contient au moins UN champ de saisie → une modale ouverte mais vide est le
#      défaut réel qu'on a déjà vu ailleurs (volet rendu, `<select>` VIDE, imager 06/08) : « ça
#      s'ouvre » n'est pas « ça sert ». C'est la marche qui sépare l'écran mort de l'écran utile.
#
# IL NE MODIFIE RIEN. Le geste catalogué complet est « ouvrir, modifier, enregistrer, relire » ;
# on n'en prouve ici que la première moitié, et on le DIT dans le détail plutôt que de laisser
# croire que le tour est joué. Enregistrer déclenche selon les apps une relance de traitement
# (donc du GPU) : la seconde moitié se traitera avec les gestes 8-13, sur le converter en CPU
# (WAMA_VERIFICATION §4). Un scénario qui promet plus qu'il ne mesure est pire qu'absent.
# Modal behaviour checks, added 2026-09-24 to THIS gesture rather than a new scenario (one
# gesture, one place) while every app's item modal moved onto the shared cycle
# `WamaParams.settingsModal`, which destroys and rebuilds the modal on each open:
#   a. FIDELITY — each modal field shows the value the card's ⚙ carries (the `data-*` derived
#      from the schema by the `card_gear` brick): the modal tells what is stored;
#   b. REOPEN on the same page — closing then reopening gives the same fields and values
#      (listeners left by a destroyed modal would target the same-id fields of the new one);
#   c. APP ACTIONS — each button in the footer's left zone (`left_html`: "Par défaut",
#      "Sauver comme profil"…) has a visible effect on a PERTURBED form: a modal opens, or the
#      perturbed fields change;
#   d. ANOTHER ELEMENT (2026-10-21) — the ⚙ of a second card, opened after the first, is as
#      faithful and has no select left EMPTY that the first one had filled. Check b reopened the
#      SAME card, whose modal replaces itself by id; a closed modal of another card stayed in the
#      page with the same field ids, and the second modal's TTS select stayed empty until F5
#      (avatarizer card 1532).
_JS_MODAL_FORM = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    if (!m) return null;
    const out = {};
    m.querySelectorAll('.modal-body [name], .modal-body [data-param]').forEach(el => {
        const n = el.getAttribute('data-param') || el.getAttribute('name');
        if (!n || el.type === 'hidden') return;
        if (el.type === 'radio') { if (el.checked) out[n] = el.value; return; }
        out[n] = el.type === 'checkbox' ? String(el.checked) : String(el.value);
    });
    return out;
}"""
_JS_GEAR_DATA = """([sel, nth]) => {
    const b = [...document.querySelectorAll(sel)].filter(x => x.offsetParent !== null)[nth];
    if (!b) return null;
    const out = {};
    Object.keys(b.dataset).forEach(k => {
        out[k.replace(/[A-Z]/g, c => '_' + c.toLowerCase())] = b.dataset[k];
    });
    return out;
}"""
_JS_FOOTER_EXTRA_ACTIONS = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    const foot = m && m.querySelector('.modal-footer');
    if (!foot) return [];
    return [...foot.querySelectorAll('button')]
        .filter(b => !b.matches('.btn-primary, .btn-success, [data-bs-dismiss]'))
        .map(b => b.textContent.trim()).filter(Boolean);
}"""
_JS_PERTURB_FORM = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    const touched = [];
    m && m.querySelectorAll('.modal-body input[type=range], .modal-body input[type=number]').forEach(el => {
        if (el.min === '' || el.offsetParent === null || String(el.value) === String(el.min)) return;
        el.value = el.min;
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(new Event('change', {bubbles: true}));
        touched.push(el.getAttribute('data-param') || el.getAttribute('name'));
    });
    return touched;
}"""
_JS_CLICK_FOOTER_ACTION = """(label) => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    const b = m && [...m.querySelectorAll('.modal-footer button')].find(x => x.textContent.trim() === label);
    if (!b) return false; b.click(); return true;
}"""
_JS_HIDE_TOP_MODAL = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    const i = m && bootstrap.Modal.getInstance(m); if (i) i.hide();
}"""
# Index, among the visible gears, of the first one that opens ANOTHER element (its own `data-id`)
# with the same classes as the first gear — a process row's ⚙ (`wcv3-proc-settings`) opens a
# scoped modal of the same element. The enclosing card does not say it: a duplicate can land in
# a batch with its original (transcriber, measured 2026-10-21).
_JS_OTHER_CARD_GEAR = """(sel) => {
    const gears = [...document.querySelectorAll(sel)].filter(x => x.offsetParent !== null);
    if (!gears.length) return -1;
    return gears.findIndex(g => g.dataset.id !== gears[0].dataset.id
                                && g.className === gears[0].className);
}"""
_JS_EMPTY_SELECTS = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    return m ? [...m.querySelectorAll('.modal-body select')].filter(s => !s.options.length)
                   .map(s => s.name || s.id) : [];
}"""


#: Les cards EN COURS du volet montré, par leur id (deux domaines d'une page peuvent porter le même id).
RUNNING_CARDS_JS = "() => [..." + PAGE_ROOT_JS + """.querySelectorAll('.wama-card[data-id][data-status="RUNNING" i]')]
    .map(c => c.dataset.id)"""


def _same_shown_value(shown, stored):
    """Display equality: '1.0' and '1' are one number, 'True' and 'true' one boolean, and a setting
    held in SEVERAL values is one list whatever the spaces of its JSON (2026-12-28)."""
    a, b = str(shown), str(stored)
    if a == b or a.lower() == b.lower():
        return True
    if a.startswith('[') and b.startswith('['):
        import json
        try:
            return json.loads(a) == json.loads(b)
        except ValueError:
            return False
    try:
        return float(a) == float(b)
    except ValueError:
        return False


def _modal_fidelity(page, gear_selector, nth=0):
    """(compared field count, mismatches) between the open modal and the `nth` visible ⚙'s
    `data-*`."""
    form = page.evaluate(_JS_MODAL_FORM) or {}
    gear = page.evaluate(_JS_GEAR_DATA, [gear_selector, nth]) or {}
    compared = [n for n in form if n in gear and gear[n] not in ('', 'None')]
    return len(compared), [f'{n}: shown {form[n]!r} ≠ stored {gear[n]!r}'
                           for n in compared if not _same_shown_value(form[n], gear[n])]


def _reopen_modal(page, gear_selector, nth=0):
    page.evaluate(_JS_HIDE_TOP_MODAL)
    page.wait_for_selector('.modal.show', state='detached', timeout=8000)
    page.wait_for_timeout(400)
    page.locator(f'{gear_selector}:visible').nth(nth).click(timeout=15000)
    page.wait_for_selector('.modal.show', timeout=8000)
    page.wait_for_timeout(1500)   # catalogue options, capabilities (asynchronous)


def _other_element_check(page, gear_selector):
    """Check d. Returns (summary, True) when it ran, (summary, None) when it could not, and
    (failure message, False). With a single card, a second one is MOUNTED by the common ⧉ (a
    duplicate is never started — `duplicate_delete` runs it daily) and removed by the common 🗑
    in the `finally`; the caller's ORM net catches what would stay."""
    duplicate = None
    try:
        page.evaluate(_JS_HIDE_TOP_MODAL)
        page.wait_for_selector('.modal.show', state='detached', timeout=8000)
        other = page.evaluate(_JS_OTHER_CARD_GEAR, gear_selector)
        if other < 0 and page.query_selector(DUP_SEL):
            before = page.evaluate(IDS_CARDS_JS)
            page.locator(_visible(DUP_SEL)).first.click(timeout=15000)
            page.wait_for_timeout(3000)
            duplicate = next((i for i in page.evaluate(IDS_CARDS_JS) if i not in before), None)
            if duplicate:
                _deplier_autour(page, f'.wama-card[data-id="{duplicate}"]')
            other = page.evaluate(_JS_OTHER_CARD_GEAR, gear_selector)
        if other < 0:
            return '; no second element, check d not run', None
        _reopen_modal(page, gear_selector)          # the first card's modal, freshly built
        empty_first = set(page.evaluate(_JS_EMPTY_SELECTS))
        _reopen_modal(page, gear_selector, nth=other)
        emptied = sorted(set(page.evaluate(_JS_EMPTY_SELECTS)) - empty_first)
        n, gaps = _modal_fidelity(page, gear_selector, nth=other)
        if emptied or gaps:
            return ("the ⚙ of ANOTHER element, opened after the first, is broken"
                    + (f": select(s) left EMPTY {emptied}" if emptied else '')
                    + (f"; mismatches {gaps[:3]}" if gaps else '')
                    + " — a closed modal still in the page captures its field ids"), False
        return (f"; another element's ⚙ faithful too ({n} field(s)"
                + (f", duplicate #{duplicate} mounted then removed" if duplicate else '') + ')'), True
    finally:
        if duplicate:
            page.evaluate(_JS_HIDE_TOP_MODAL)
            page.wait_for_timeout(600)
            delete = f'.wama-card[data-id="{duplicate}"] :is({DEL_SEL})'
            if not page.query_selector(delete):
                delete = f':is({DEL_SEL})[data-id="{duplicate}"]'
            if page.query_selector(delete):
                page.locator(f'{delete}:visible').first.click(timeout=15000)
                page.wait_for_timeout(3000)


def _modal_behaviour(page, gear_selector):
    """Checks a, b, c on the open modal. Returns (summary, failure message or None) and leaves
    a FRESHLY reopened modal, so the save half of the gesture starts from an untouched form."""
    page.wait_for_timeout(1500)
    n_fields = len(page.evaluate(_JS_MODAL_FORM) or {})
    n, gaps = _modal_fidelity(page, gear_selector)
    if gaps:
        return '', (f"the modal does NOT show what is stored ({len(gaps)} of {n} compared "
                    f"field(s)): {gaps[:3]}")
    _reopen_modal(page, gear_selector)
    n2_fields = len(page.evaluate(_JS_MODAL_FORM) or {})
    n2, gaps2 = _modal_fidelity(page, gear_selector)
    if n2_fields != n_fields or gaps2:
        return '', (f"reopened modal differs: {n_fields} → {n2_fields} field(s)"
                    + (f", mismatches {gaps2[:3]}" if gaps2 else ''))
    effects = []
    for label in page.evaluate(_JS_FOOTER_EXTRA_ACTIONS):
        touched = page.evaluate(_JS_PERTURB_FORM)
        before = page.evaluate(_JS_MODAL_FORM) or {}
        modals_before = page.evaluate("() => document.querySelectorAll('.modal.show').length")
        toasts_before = page.evaluate("() => document.querySelectorAll('.wama-toast').length")
        page.evaluate(_JS_CLICK_FOOTER_ACTION, label)
        page.wait_for_timeout(800)
        opened = page.evaluate("() => document.querySelectorAll('.modal.show').length") > modals_before
        # A shared toast (`WamaApp.toast`) is a visible answer too — e.g. « Sauver comme profil »
        # on an item without output format says why it cannot save.
        toast = page.evaluate("(n) => { const t = [...document.querySelectorAll('.wama-toast')];"
                              " return t.length > n ? t[t.length - 1].textContent.trim() : ''; }",
                              toasts_before)
        after = page.evaluate(_JS_MODAL_FORM) or {}
        changed = [k for k in touched if before.get(k) != after.get(k)]
        if not (opened or changed or toast):
            return '', (f"footer action « {label} » has NO visible effect "
                        f"({len(touched)} field(s) perturbed, no modal opened, no toast)")
        effects.append(f"« {label} » → " + ('opens a modal' if opened else
                       f'{len(changed)} field(s) reset' if changed else f'toast « {toast[:60]} »'))
        if opened:
            page.evaluate(_JS_HIDE_TOP_MODAL)
            page.wait_for_timeout(600)
    other, mounted = _other_element_check(page, gear_selector)
    if mounted is False:
        return '', other
    _reopen_modal(page, gear_selector)   # untouched form for the save half
    return (f"; {n} field(s) faithful to the ⚙, reopened identical"
            + (f", {', '.join(effects)}" if effects else '') + other), None


#: Change ONE setting of the open modal, then read it back by its name — the ⚙ of an element and of a lot.
CHANGE_A_SETTING_JS = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    if (!m) return { ok: false, why: 'modale fermée' };
    // Un SELECT à ≥2 options est le contrôle le plus sûr à modifier : pas de
    // validation de format, pas de borne, et la valeur se relit telle quelle.
    // Un contrôle SANS `name` ni `id` ne se relit pas (et n'est pas un champ que le formulaire
    // enregistre) : le modifier rendait un nom vide, et la relecture levait « '[name=""], #' is
    // not a valid selector » au lieu d'un verdict (lot des documents de l'Anonymizer, rapports du
    // 2026-12-15 au 2026-12-24).
    for (const s of m.querySelectorAll('select')) {
        const opts = [...s.options].filter(o => !o.disabled && o.value !== '');
        if (opts.length < 2 || s.offsetParent === null || !(s.name || s.id)) continue;
        const before = s.value;
        // Une valeur PRÉCISE d'abord : « auto » délègue, et un réglage peut la RÉSOUDRE à
        // l'enregistrement (format du converter, `format_router.output_format_for`) — la
        // relire concrète n'est pas une perte (faux rouge du 26/11 au 04/12).
        const target = opts.find(o => o.value !== before && o.value !== 'auto')
            || opts.find(o => o.value !== before);
        if (!target) continue;
        s.value = target.value;
        s.dispatchEvent(new Event('change', { bubbles: true }));
        return { ok: true, name: s.name || s.id, before, after: target.value,
                 kind: 'select' };
    }
    for (const c of m.querySelectorAll('input[type=checkbox]')) {
        if (c.offsetParent === null || c.disabled || !(c.name || c.id)) continue;
        const before = c.checked;
        c.checked = !before;
        c.dispatchEvent(new Event('change', { bubbles: true }));
        return { ok: true, name: c.name || c.id, before: String(before),
                 after: String(!before), kind: 'case à cocher' };
    }
    return { ok: false, why: 'aucun contrôle modifiable sans risque '
                                  + '(ni select à 2 options, ni case à cocher)' };
}"""
READ_A_SETTING_JS = """(name) => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    if (!m) return null;
    const e = m.querySelector('[name="' + name + '"], #' + CSS.escape(name));
    if (!e) return null;
    return e.type === 'checkbox' ? String(e.checked) : e.value;
}"""


# ── PLUSIEURS VALEURS d'un choix (`Param.several`, livrable 5 du plan d'essais, 2026-12-23) ──
# Le menu de modèle de la ⚙ (décision de Fabien : « Auto (un modèle) », « Auto (plusieurs
# modèles) », les modèles qu'on COCHE). Joué ici, dans le geste du ⚙ d'un élément, pour toute app
# dont le schéma d'élément garde une liste — aucune app nommée. Ce que les tests V8 ne voient pas :
# le menu rendu, le vrai clic sur deux cases, l'enregistrement par la route, et surtout la
# RÉOUVERTURE — la liste arrivée de l'endpoint du catalogue (`_bindOptionSources.fill`) se
# réduisait à sa première option, et l'enregistrement suivant l'écrasait en silence.
_JS_SEVERAL_BOXES = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    if (!m) return {};
    const out = {};
    m.querySelectorAll('select[data-several]').forEach(s => {
        const box = m.querySelector(`[data-several-for="${s.id}"]`);
        out[s.name] = {id: s.id, value: s.value, box: !!box,
                       tags: box ? box.querySelectorAll('.wama-multi-tag').length : 0,
                       note: box ? (box.querySelector('.wama-several-note') || {}).textContent || '' : '',
                       models: box ? [...box.querySelectorAll('input[data-several-kind="model"]')]
                                       .filter(i => !i.disabled).map(i => i.id) : [],
                       one: box ? (box.querySelector('input[data-several-kind="one"]') || {}).id || '' : '',
                       many: box ? (box.querySelector('input[data-several-kind="many"]') || {}).id || '' : '',
                       combines: !!(box && box.getAttribute('data-auto-combines') === '1')};
    });
    return out;
}"""


def _several_names(app: str) -> list:
    """Les réglages d'ÉLÉMENT de `app` qui gardent plusieurs valeurs (`Param.several`, déduit)."""
    from wama.common.utils.param_schema import _pget, schema_for_app
    return [_pget(p, 'name') for p in schema_for_app(app) or []
            if _pget(p, 'several') and 'item' in (_pget(p, 'contexts') or ())]


def _stored_value(model, pk, name):
    return getattr(model.objects.get(pk=pk), name)


def _put_back(model, pk, name, value):
    model.objects.filter(pk=pk).update(**{name: value})


def _several_values_gesture(page, app, url, gear, model):
    """Cocher deux modèles, enregistrer, recharger, rouvrir : la liste est en base ET dans la ⚙ ;
    puis « Auto (un modèle) », enregistré : l'auto revient. La valeur d'origine est remise en sortie
    (la card peut être un élément préexistant du compte). Rend (texte, échec|None)."""
    names = _in_plain_thread(_several_names, app)
    if not names or model is None:
        return '', None
    name = names[0]
    pk = page.locator(f'{gear}:visible').first.get_attribute('data-id')
    if not pk:
        return '', None
    pk = int(pk)
    before = _in_plain_thread(_stored_value, model, pk, name)
    try:
        return _several_values_played(page, url, gear, model, pk, name)
    finally:
        _in_plain_thread(_put_back, model, pk, name, before)


def _open_item_gear(page, url, gear):
    """Recharge la page et ouvre la ⚙ du premier élément visible (options du catalogue arrivées)."""
    page.goto(url, wait_until='networkidle', timeout=45000)
    page.wait_for_timeout(1200)
    if not page.query_selector(f'{gear}:visible'):
        _deplier_autour(page, gear)
    page.locator(f'{gear}:visible').first.click(timeout=15000)
    page.wait_for_selector('.modal.show', timeout=8000)
    page.wait_for_timeout(2000)   # options du catalogue (endpoint), grisages, aide


def _save_item_gear(page):
    page.locator('.modal.show .modal-footer .btn-primary').first.click(timeout=8000)
    try:
        page.wait_for_selector('.modal.show', state='detached', timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(800)


# ── LES DEUX ÉTATS d'un interrupteur (`Param.several` d'un `toggle`, marche 7 voie 1, 2026-12-26) ──
# « Essayer avec et sans » : la seconde case d'un interrupteur dont la colonne garde plusieurs
# valeurs. Joué pour toute app dont le schéma d'élément en déclare un — aucune app nommée. Ce que
# les tests V8 ne voient pas : la case rendue dans la section de son étape, le vrai clic,
# l'enregistrement par la route (`[true, false]` en base), la RÉOUVERTURE qui la montre cochée, et
# le clic sur l'interrupteur lui-même, qui reprend une seule valeur.
_JS_BOTH_BOXES = """() => {
    const m = [...document.querySelectorAll('.modal.show')].pop();
    if (!m) return {};
    const out = {};
    m.querySelectorAll('[data-several-both]').forEach(both => {
        const box = document.getElementById(both.getAttribute('data-several-both'));
        if (!box) return;
        const row = box.closest('[data-param-row]');
        out[(row && row.getAttribute('data-param-row')) || box.name || box.id] = {
            id: box.id, both: both.id, held: both.checked, on: box.checked, locked: box.disabled,
            note: (both.closest('.wama-several-both') || {}).title || ''};
    });
    return out;
}"""


def _several_switch_names(app: str) -> list:
    """Les INTERRUPTEURS d'élément de `app` qui gardent plusieurs valeurs (`Param.several`, déduit)."""
    from wama.common.utils.param_schema import _pget, schema_for_app
    return [_pget(p, 'name') for p in schema_for_app(app) or []
            if _pget(p, 'several') and _pget(p, 'type') == 'toggle'
            and 'item' in (_pget(p, 'contexts') or ())]


def _both_states_gesture(page, app, url, gear, model):
    """Cocher « Essayer avec et sans », enregistrer, rouvrir : la card tient `[True, False]` et la ⚙
    le montre ; puis l'interrupteur seul : une valeur. La valeur d'origine est remise en sortie.
    Rend (texte, échec|None) ; ('', None) pour une app sans interrupteur à plusieurs valeurs."""
    names = _in_plain_thread(_several_switch_names, app)
    if not names or model is None:
        return '', None
    name = names[0]
    pk = page.locator(f'{gear}:visible').first.get_attribute('data-id')
    if not pk:
        return '', None
    pk = int(pk)
    before = _in_plain_thread(_stored_value, model, pk, name)
    try:
        return _both_states_played(page, url, gear, model, pk, name)
    finally:
        _in_plain_thread(_put_back, model, pk, name, before)


def _both_states_played(page, url, gear, model, pk, name):
    def open_gear():
        _open_item_gear(page, url, gear)
        field = (page.evaluate(_JS_BOTH_BOXES) or {}).get(name)
        if field:
            # L'interrupteur d'une ÉTAPE : sa seconde case vit dans la section, repliée par défaut.
            head = (f'.modal.show details.wama-proc-section:not([open]):has(#{field["both"]}) '
                    '> summary .wama-proc-title')
            if page.query_selector(head):
                page.locator(head).first.click(timeout=8000)
                page.wait_for_timeout(300)
        return field

    field = open_gear()
    if not field:
        return '', (f"« {name} » garde plusieurs valeurs (colonne JSON) mais sa ⚙ ne montre pas "
                    "« Essayer avec et sans » — le plan d'essais ne se règle pas depuis la card")
    page.locator(f'#{field["both"]}').check(timeout=8000)
    ticked = (page.evaluate(_JS_BOTH_BOXES) or {}).get(name) or {}
    if not ticked.get('held') or not ticked.get('on') or 'Meilleure version' not in ticked.get('note', ''):
        return '', f"« {name} » : « Essayer avec et sans » coché, la ⚙ tient {ticked}"
    _save_item_gear(page)
    stored = _in_plain_thread(_stored_value, model, pk, name)
    if stored != [True, False]:
        return '', f"« {name} » : « Essayer avec et sans » enregistré, la base garde {stored!r}"
    again = open_gear() or {}
    if not again.get('held') or not again.get('on'):
        return '', (f"« {name} » : [True, False] est en base mais la ⚙ rouverte montre {again} — "
                    "l'enregistrement suivant l'écraserait en silence")
    if again.get('locked'):
        # Imposé par une autre étape : l'interrupteur ne se clique pas, la seconde case se décoche.
        page.locator(f'#{again["both"]}').uncheck(timeout=8000)
    else:
        page.locator(f'#{again["id"]}').click(timeout=8000)
    alone = (page.evaluate(_JS_BOTH_BOXES) or {}).get(name) or {}
    if alone.get('held'):
        return '', f"« {name} » : l'interrupteur repris seul, « Essayer avec et sans » reste coché ({alone})"
    _save_item_gear(page)
    back = _in_plain_thread(_stored_value, model, pk, name)
    if not isinstance(back, bool):
        return '', f"« {name} » : l'interrupteur repris seul et enregistré, la base garde {back!r}"
    return (f" ; « {name} » : « Essayer avec et sans » → [True, False] en base, relu à la "
            f"réouverture, puis l'interrupteur seul → {back} ; valeur d'origine remise"), None


def _several_values_played(page, url, gear, model, pk, name):
    import json

    def open_gear():
        _open_item_gear(page, url, gear)
        return (page.evaluate(_JS_SEVERAL_BOXES) or {}).get(name)

    def save():
        _save_item_gear(page)

    def open_list(box_id):
        # Le réglage d'une ÉTAPE vit dans sa section, repliée par défaut (2026-11-07) : on l'ouvre
        # par son titre, comme l'utilisateur, puis on déplie la liste (▾).
        inner = f'[data-several-for="{box_id}"]'
        box = f'.modal.show {inner}'
        head = f'.modal.show details.wama-proc-section:not([open]):has({inner}) > summary .wama-proc-title'
        if page.query_selector(head):
            page.locator(head).first.click(timeout=8000)
            page.wait_for_timeout(300)
        page.locator(f'{box} [data-multiselect-all]').click(timeout=8000)

    field = open_gear()
    if not field or not field['box']:
        return '', (f"« {name} » garde plusieurs valeurs (colonne JSON) mais sa ⚙ ne montre aucun "
                    f"menu à cocher ({field}) — le plan d'essais ne se règle pas depuis la card")
    if len(field['models']) < 2:
        return f" ; « {name} » : menu à plusieurs valeurs rendu, moins de deux modèles offerts", None
    open_list(field['id'])
    for box_id in field['models'][:2]:
        page.locator(f'#{box_id}').check(timeout=8000)
    ticked = (page.evaluate(_JS_SEVERAL_BOXES) or {}).get(name) or {}
    try:
        posted = json.loads(ticked.get('value') or 'null')
    except ValueError:
        posted = None
    if not isinstance(posted, list) or len(posted) != 2 or ticked.get('tags') != 2 \
            or 'Meilleure version' not in ticked.get('note', ''):
        return '', f"« {name} » : deux modèles cochés, le menu tient {ticked}"
    save()
    stored = _in_plain_thread(_stored_value, model, pk, name)
    if stored != posted:
        return '', f"« {name} » : deux modèles cochés et enregistrés, la base garde {stored!r}"
    again = open_gear() or {}
    if again.get('value') != ticked.get('value') or again.get('tags') != 2:
        return '', (f"« {name} » : la liste {posted} est en base mais la ⚙ rouverte montre "
                    f"{again.get('value')!r} ({again.get('tags')} étiquette(s)) — l'enregistrement "
                    "suivant l'écraserait en silence")
    open_list(again['id'])
    page.locator(f'#{again["one"]}').check(timeout=8000)
    many_said = ''
    if again.get('many'):
        # « Auto (plusieurs modèles) » SEUL (2026-12-23) : la note dit ce que fera le lancement, selon
        # la DÉCLARATION du réglage (`Param.auto_combines`, lue sur le DOM) — la card combine ses
        # modèles, ou une variation par modèle puis la « Meilleure version ».
        page.locator(f'#{again["many"]}').check(timeout=8000)
        many = (page.evaluate(_JS_SEVERAL_BOXES) or {}).get(name) or {}
        note = many.get('note', '')
        said_right = (('la card combine' in note and 'variation' not in note) if many.get('combines')
                      else 'une variation par modèle' in note)
        if many.get('value') != '["auto"]' or not said_right:
            return '', (f"« {name} » : « Auto (plusieurs modèles) » coché seul, le menu tient "
                        f"{many.get('value')!r} et dit « {note} » "
                        f"({'combine dans la card' if many.get('combines') else 'une variation par modèle'} "
                        "attendu)")
        save()
        stored = _in_plain_thread(_stored_value, model, pk, name)
        if stored != ['auto']:
            return '', f"« {name} » : « Auto (plusieurs modèles) » enregistré, la base garde {stored!r}"
        many_said = (f", « Auto (plusieurs modèles) » enregistré (['auto'], la note dit "
                     f"{'la combinaison dans la card' if many.get('combines') else 'une variation par modèle'})")
        open_list((open_gear() or {}).get('id') or again['id'])
        page.locator(f'#{again["one"]}').check(timeout=8000)
    save()
    back = _in_plain_thread(_stored_value, model, pk, name)
    if back != 'auto':
        return '', f"« {name} » : « Auto (un modèle) » coché et enregistré, la base garde {back!r}"
    return (f" ; « {name} » : deux modèles cochés → {posted}, en base, relus à la réouverture "
            f"(2 étiquettes){many_said}, puis « Auto (un modèle) » enregistré ; valeur d'origine "
            "remise"), None


def check_app_settings(app: str, url_path: str):
    """Le ⚙ d'un élément ouvre-t-il une modale de paramètres utilisable ? (ok, detail)."""
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    _nettoyes = []
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    # The cards of the domain tab ON SCREEN: a card of a hidden tab is no element whose gear the
    # user can open, and it must not spare the mount (`IN_SHOWN_PANE_JS`).
    # Nor is a card that RUNS : it may be another session's (2026-12-28 : a witness of the fusion, alone in
    # the queue of the test account, was the target three times) — with none at rest, one is mounted.
    IDS = f"""() => {{ const running = new Set(({RUNNING_CARDS_JS})());
        return ({IDS_SHOWN_CARDS_JS}).filter((id) => !running.has(String(id))); }}"""

    try:
        from wama.common.utils.preview_registry import PreviewRegistry
        modele = _element_model(app)
    except Exception:
        modele = None
    ids_avant_orm = set()
    if modele is not None:
        try:
            ids_avant_orm = set(modele.objects.values_list('id', flat=True))
        except Exception:
            modele = None

    sessions_before = _session_keys()
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— les droits ne sont pas simulables, on ne mesure pas à l'aveugle")
    detail = ''
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()
                accept_dialogs(page)
                erreurs = []
                page.on('pageerror', lambda e: erreurs.append(str(e)[:120]))
                echecs = []
                page.on('response', lambda r: (
                    echecs.append(f"{r.status} {r.url.split('?')[0]}")
                    if r.status >= 400 and r.request.resource_type in ('xhr', 'fetch') else None))

                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, url)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_timeout(1200)

                ids0 = page.evaluate(IDS)
                if not ids0:
                    # Même montage de fixture que `duplicate_delete`, et pour la même raison :
                    # `<app>.import` nettoie derrière lui, donc la file est vide la plupart du
                    # temps et un scénario qui skippe toujours ne couvre rien.
                    exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'
                    champ = page.query_selector(f'{_page_scope(page)}[data-wama-nic] input[type=file]:not({exclus})')
                    if not champ:
                        raise SkipScenario(
                            "file vide et aucun champ d'import au contrat de la card commune "
                            "— aucun élément dont ouvrir les paramètres")
                    temoin = _fichier_temoin(champ.get_attribute('accept') or '')
                    try:
                        champ.set_input_files(str(temoin))
                        _add_after_deposit(page, champ)
                        ids0 = _cards_after_mount(page, IDS)
                    finally:
                        try:
                            temoin.unlink()
                        except OSError:
                            pass
                    if not ids0:
                        raise SkipScenario(
                            "file vide et le dépôt de montage n'a créé aucun élément "
                            "(cause à chercher dans `<app>.import`)")

                # Graphies RÉELLEMENT présentes — rapportées qu'on réussisse ou non. C'est ce
                # relevé qui a montré, le 2026-08-23, que la matrice des actions de card
                # sous-estimait la divergence du ⚙ (avatarizer et enhancer manquaient).
                graphies = page.evaluate(
                    "(() => {const n = [...document.querySelectorAll('button')]"
                    ".flatMap(e => [...e.classList])"
                    ".filter(x => x.endsWith('settings-btn') || x.startsWith('btn-settings')"
                    " || x.includes('-settings')); return [...new Set(n)].join(', ');})()")

                SEL_GEAR = '.wama-card[data-id] .settings-btn[data-id]'
                if not page.query_selector(SEL_GEAR):
                    return False, (f"{len(ids0)} élément(s) en file mais aucun bouton au contrat "
                                   f"commun `.settings-btn[data-id]` dans une card "
                                   f"(graphies vues : {graphies or '—'})")
                # Le bouton existe — mais est-il ATTEIGNABLE ? Un ⚙ dans un lot replié a des
                # dimensions nulles. La distinction compte : « absent » et « masqué » sont deux
                # défauts différents, et un scénario qui les confond fait perdre le diagnostic.
                #
                # Si tout est replié, on DÉPLIE par le vrai geste (toggle de la card mère,
                # contrat commun `_batch_card.html`) : une file dont tous les éléments sont dans
                # un lot est un état parfaitement normal — mesuré sur describer, dont les
                # éléments se consolident. Refuser de déplier reviendrait à déclarer le geste
                # impossible alors que l'utilisateur l'atteint en un clic.
                if not page.query_selector(f'{SEL_GEAR}:visible'):
                    _deplier_autour(page, SEL_GEAR)
                if not page.query_selector(f'{SEL_GEAR}:visible'):
                    return False, (f"{len(ids0)} élément(s) en file : le ⚙ existe au contrat "
                                   "commun mais AUCUN n'est visible (card dans un lot replié, "
                                   "ou masquée) — le geste est hors de portée de l'utilisateur")
                # Une card EN COURS refuse ses réglages à bon droit (400 « en cours »), et peut être
                # celle d'une autre session : on ne vise que les cards au repos (`IDS`).
                SEL_IDLE = ('.wama-card[data-id]:not([data-status="RUNNING" i]) '
                            '.settings-btn[data-id]')
                if page.query_selector(SEL_IDLE):
                    SEL_GEAR = SEL_IDLE
                if not page.query_selector(f'{SEL_GEAR}:visible'):
                    _deplier_autour(page, SEL_GEAR)

                avant = page.evaluate("document.querySelectorAll('.modal.show').length")
                # Locator VISIBLE et non ElementHandle — deux corrections du 2026-08-23, chacune
                # après diagnostic au navigateur : un handle pointe sur un nœud PRÉCIS, or les
                # cards sont remplacées au changement de statut (nœud détaché → clic qui expire) ;
                # et `.first` sans filtre peut désigner une card repliée, invisible donc
                # inactionnable. Un locator re-résout, `:visible` garantit qu'on clique ce que
                # l'utilisateur voit.
                page.locator(f'{SEL_GEAR}:visible').first.click(timeout=15000)
                # Bootstrap anime l'ouverture : attendre l'ÉTAT, pas un délai au hasard.
                try:
                    page.wait_for_selector('.modal.show', timeout=6000)
                except Exception:
                    return False, (
                        "clic sur `.settings-btn` : AUCUNE modale ne s'ouvre"
                        + (f" ; erreur JS : {erreurs[0]}" if erreurs else
                           (f" ; requête en échec : {echecs[0]}" if echecs else
                            " ; aucune erreur JS, aucune requête en échec — le clic n'aboutit à "
                            "rien de visible (ouvreur non déclaré, ou modale absente du gabarit)"))
                        + f" ; graphies : {graphies or '—'}")

                apres = page.evaluate("document.querySelectorAll('.modal.show').length")
                if apres <= avant:
                    return False, f"aucune modale supplémentaire ouverte ({avant} → {apres})"

                # Une modale ouverte mais VIDE ne rend aucun service : on exige au moins un
                # contrôle de saisie. `:visible` écarte les champs cachés (ids techniques).
                champs = page.evaluate(
                    "(() => {const m = [...document.querySelectorAll('.modal.show')].pop();"
                    " if (!m) return 0;"
                    " return m.querySelectorAll('input:not([type=hidden]), select, textarea').length;})()")
                titre = (page.evaluate(
                    "(() => {const m = [...document.querySelectorAll('.modal.show')].pop();"
                    " const t = m && m.querySelector('.modal-title');"
                    " return t ? t.textContent.trim().slice(0, 60) : '';})()") or '—')
                if not champs:
                    return False, (f"modale « {titre} » ouverte mais SANS aucun champ de saisie "
                                   "— l'ouverture réussit, le service rendu est nul")

                # Modal behaviour: fidelity, same-page reopen, app footer actions (see above).
                behaviour, broken = _modal_behaviour(page, SEL_GEAR)
                if broken:
                    return False, broken

                # ══ SECONDE MOITIÉ DU GESTE 2 : modifier → enregistrer → relire ══════════
                #
                # ⚠ DÉBLOQUÉE LE 2026-09-06, et ce qui la bloquait était une SUPPOSITION.
                # Le commentaire d'en-tête de ce scénario annonçait depuis le 23/08 :
                # « enregistrer déclenche selon les apps une relance de traitement (donc du
                # GPU) » — sans nommer une seule app. Mesuré ce jour : AUCUNE des cinq vues
                # d'enregistrement par élément ne dispatche de tâche (les deux `.delay(`
                # trouvés à proximité appartenaient aux fonctions VOISINES), et surtout le
                # PIED DE MODALE COMMUN sépare les deux gestes par contrat —
                # `_settings_modal_footer.html` : `.btn-primary` = « Enregistrer »,
                # `.btn-success` = « Enregistrer & démarrer », ce dernier OPTIONNEL.
                # C'est la même séparation que la barre de lot (« Ajouter » vs « Démarrer »),
                # celle qui autorise déjà le geste 14 à tourner de jour sur un GPU partagé.
                # *Une mise en garde non mesurée avait gelé la moitié d'un geste six semaines.*
                #
                # On ne clique donc JAMAIS `.btn-success`, et on le vérifie plutôt que de s'y
                # fier : le statut de la card ne doit pas passer à RUNNING.
                demi = ''
                modif = page.evaluate(CHANGE_A_SETTING_JS)
                if not modif.get('ok'):
                    demi = f" ; ⚠ MOITIÉ — {modif.get('why')}"
                else:
                    # `.btn-primary` du pied COMMUN — jamais `.btn-success`.
                    bouton = page.query_selector('.modal.show .modal-footer .btn-primary')
                    if not bouton:
                        demi = (" ; ⚠ MOITIÉ — pas de bouton « Enregistrer » au contrat du pied "
                                "commun (`_settings_modal_footer.html`)")
                    else:
                        # Une card d'AUTRUI peut déjà tourner dans la file du compte de test (le témoin
                        # de fusion d'une autre session, 2026-12-28) : seul compte ce qui a DÉMARRÉ ici.
                        deja = set(page.evaluate(RUNNING_CARDS_JS))
                        bouton.click(timeout=8000)
                        try:
                            # `doSave` ferme la modale au succès : attendre l'ÉTAT.
                            page.wait_for_selector('.modal.show', state='detached', timeout=8000)
                        except Exception:
                            pass
                        page.wait_for_timeout(600)
                        if echecs:
                            return False, (f"enregistrement des paramètres : requête en échec "
                                           f"({echecs[0]}) — la modale poste dans le vide")
                        # Le geste ne doit RIEN avoir lancé (contrat du pied : seul
                        # `.btn-success` démarre). On le VÉRIFIE au lieu de s'y fier.
                        en_cours = _read_across_reload(page, RUNNING_CARDS_JS)
                        if en_cours is None:       # rechargée sous la lecture : relire la page neuve
                            en_cours = page.evaluate(RUNNING_CARDS_JS)
                        lances = sorted(set(en_cours) - deja)
                        if lances:
                            return False, (
                                f"« Enregistrer » a lancé un traitement (card(s) {', '.join(lances)} "
                                "RUNNING) — le contrat du pied commun est rompu : seul "
                                "« Enregistrer & démarrer » doit démarrer. C'est aussi un "
                                "risque GPU pour ce harnais (WAMA_VERIFICATION §4)")

                        # RELIRE : rechargement complet, puis réouverture du MÊME élément.
                        page.goto(url, wait_until='networkidle', timeout=45000)
                        page.wait_for_timeout(1200)
                        if not page.query_selector(f'{SEL_GEAR}:visible'):
                            _deplier_autour(page, SEL_GEAR)
                        page.locator(f'{SEL_GEAR}:visible').first.click(timeout=15000)
                        page.wait_for_selector('.modal.show', timeout=8000)
                        page.wait_for_timeout(500)
                        relu = page.evaluate(READ_A_SETTING_JS, modif['name'])
                        if relu is None:
                            demi = (f" ; ⚠ MOITIÉ — `{modif['name']}` introuvable après "
                                    "rechargement (champ conditionnel ?)")
                        elif str(relu) != str(modif['after']):
                            return False, (
                                f"modifier → enregistrer → relire : `{modif['name']}` vaut "
                                f"« {relu} » après rechargement au lieu de "
                                f"« {modif['after']} » — l'enregistrement N'A PAS PERSISTÉ "
                                "(la modale se ferme et le toast dit « enregistré », ce qui "
                                "rend le défaut MUET pour l'utilisateur)")
                        else:
                            demi = (f" ; modifié `{modif['name']}` ({modif['kind']}) "
                                    f"{modif['before']} → {modif['after']}, enregistré, "
                                    "relu identique après rechargement")
                            # On REMET la valeur d'origine : un scénario ne laisse pas de
                            # trace, et la card peut être un élément préexistant du compte.
                            page.evaluate(
                                """([name, val]) => {
                                    const m = [...document.querySelectorAll('.modal.show')].pop();
                                    if (!m) return;
                                    const e = m.querySelector('[name="' + name + '"]');
                                    if (!e) return;
                                    if (e.type === 'checkbox') e.checked = (val === 'true');
                                    else e.value = val;
                                    e.dispatchEvent(new Event('change', { bubbles: true }));
                                }""", [modif['name'], str(modif['before'])])
                            b2 = page.query_selector('.modal.show .modal-footer .btn-primary')
                            if b2:
                                b2.click(timeout=8000)
                                page.wait_for_timeout(800)
                                demi += ", valeur d'origine rétablie"

                # Plusieurs valeurs d'un choix (le menu de modèle du plan d'essais) : sur le même
                # élément, la modale fermée.
                page.evaluate(_JS_HIDE_TOP_MODAL)
                page.wait_for_timeout(600)
                several, broken = _several_values_gesture(page, app, url, SEL_GEAR, modele)
                if broken:
                    return False, broken
                # Les deux états d'un interrupteur (« Essayer avec et sans ») : même élément.
                page.evaluate(_JS_HIDE_TOP_MODAL)
                page.wait_for_timeout(600)
                both, broken = _both_states_gesture(page, app, url, SEL_GEAR, modele)
                if broken:
                    return False, broken
                several += both

                detail = (f"⚙ cliqué → modale « {titre} » ouverte avec {champs} champ(s) ; "
                          f"graphies : {graphies or '—'}" + behaviour + demi + several)
            finally:
                navigateur.close()
    except SkipScenario:
        raise
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        _drop_new_sessions(sessions_before)
        if modele is not None:
            try:
                restes = _born_since(modele, ids_avant_orm)
                if restes:
                    _purge_created(modele, restes)
                    _nettoyes.append(len(restes))
            except Exception:
                pass

    if _nettoyes:
        detail += f" ; {sum(_nettoyes)} élément(s) de montage nettoyé(s)"
    return True, detail


# ── Montage d'un LOT : brique commune aux scénarios qui portent sur la card MÈRE ────────
# Extrait de `check_app_batch_actions` le 2026-08-27, quand `inspector_actions` en a eu besoin
# à son tour. Le recopier aurait dupliqué QUATRE avertissements chèrement acquis (deux fichiers
# et non un, l'id sur les boutons et non sur la mère, l'ORM hors `sync_playwright`, le nettoyage
# qui ne doit rien avaler) — exactement ce que la règle « zéro duplication » protège.

# Ids des cards MÈRES de lot (contrat `_batch_card.html` : `.wama-card.is-batch`).
# ⚠ La card MÈRE ne porte PAS `data-batch-id` — seuls ses BOUTONS le portent (la mère a
# `data-batch-total`, les boutons `data-batch-id`). Première version de `batch_actions` :
# 14 skips sur 14, l'id étant cherché sur la mère. Défaut d'INSTRUMENT, corrigé avant
# d'accuser une seule app.
_LOTS_EN_FILE = """(() => Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card.is-batch'))
    .map(e => { const b = e.querySelector('[data-batch-id]');
                return b ? b.getAttribute('data-batch-id') : ''; })
    .filter(Boolean))()"""


# ── La voie de LOT : la seule création qui ne DÉMARRE rien ─────────────────────────────────
#
# POURQUOI ELLE EXISTE À CÔTÉ DU DÉPÔT ORDINAIRE. `_monter_un_lot` dépose deux fichiers de
# travail : cela ne marche QUE là où le dépôt CRÉE (`data-wama-depot=cree`). Sur avatarizer,
# composer et imager le dépôt ATTACHE — c'est le bouton primaire qui crée, et il DÉMARRE dans
# la foulée : composer expédie la tâche DANS sa vue de création (`composer/views.py:235`,
# `compose_task.apply_async`) et avatarizer enchaîne côté client (`avatarizer/js/index.js:253`,
# `createJob()` puis `startJob()`). Le geste n°7 de la grille est donc un geste GPU — et une
# session n'en lance jamais (crashs hôte).
# ⚠ SOLDÉ le 2026-09-29 : composer et avatarizer AJOUTENT sans lancer (règle des deux temps) —
# le bouton primaire n'est plus un geste GPU. Ce bloc garde l'historique ; la voie de lot reste.
#
# Le fichier de LOT est la seule voie de création dont le CONTRAT garantit qu'elle ne démarre
# rien : la barre commune sépare « Ajouter » (`#batchCreateOnlyBtn`) de « Démarrer »
# (`#batchCreateAndStartBtn`), et aucune des trois vues de création de lot ne porte de
# `.delay`/`apply_async` (relevé le 2026-08-27 : premier envoi à `imager/views.py:887`,
# `avatarizer/views.py:932`, `composer` dans `batch_start`). C'est donc elle qui ouvre la file
# de ces trois apps — et avec elle `batch_actions` ET `inspector_actions`.

# Les champs de RÉFÉRENCE ne créent rien (mélodie, avatar, voix de clonage, image de style).
# ⚠ Le champ de LOT, lui, n'est PAS exclu ici — contrairement à `_monter_un_lot` : c'est
# précisément celui qu'on vise.
_CHAMPS_DE_REFERENCE = '[id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'


class _LotRefuse(Exception):
    """Le geste du fichier de lot a été exercé, mais l'app n'a rien créé.

    Distinct d'un `SkipScenario` (surface absente : il n'y a rien à mesurer). Pour le scénario
    DÉDIÉ c'est un ÉCHEC — l'app publie un gabarit que sa propre chaîne refuse ; pour les
    scénarios qui ne font qu'EMPRUNTER cette voie afin de remplir une file, c'est une
    impossibilité de montage, donc un skip. Une seule mécanique, deux lectures.
    """


_GABARIT_DE_LOT = """(async (scope) => {
    // Le gabarit est DÉCLARÉ par l'app (`batch_template_url` de la card commune) et rendu en
    // lien de téléchargement. On n'en fabrique donc aucun ici : un fichier de lot inventé
    // mesurerait NOTRE idée du format, pas celui que l'app publie à ses utilisateurs.
    // `scope` : le volet du domaine que montre la page (`_page_scope`) — son gabarit à lui.
    const root = (scope && document.querySelector(scope)) || document;
    const carte = root.querySelector('[data-wama-nic]');
    const lien = (!scope && document.getElementById('batchTemplateLink'))
              || (carte && carte.querySelector('a[download][href]'))
              || root.querySelector('a[download][href*="template"]');
    if (!lien) return null;
    try {
        const r = await fetch(lien.getAttribute('href'), {credentials: 'same-origin'});
        return r.ok ? await r.text() : null;
    } catch (e) { return null; }
})()"""


def _in_plain_thread(fn, *args, timeout: float = 60):
    """Run an ORM call from a bare thread — `sync_playwright` installs an event loop in the
    current thread, where Django refuses synchronous ORM access (`SynchronousOnlyOperation`,
    measured 2026-08-27). A bare thread is enough; its own connection is closed with it."""
    from concurrent.futures import ThreadPoolExecutor

    def _call():
        from django.db import connections
        try:
            return fn(*args)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(_call).result(timeout=timeout)


def _test_account_id(app: str | None = None):
    """L'id du compte de test, lu DEPUIS UN THREAD ORDINAIRE.

    ⚠ Doit suivre le MÊME routage de compte que `_test_session_key(app)` : un scénario de
    JUMELLE navigue avec le compte dev — déposer son témoin sous l'uid du compte STANDARD
    le rendait invisible dans l'arbre du filemanager (échec `converter_01.send_to`, mesuré
    31/08 : « le témoin déposé dans users/22/temp n'apparaît pas » — 22 était l'AUTRE compte).

    ⚠ `sync_playwright` installe une boucle d'événements dans le thread courant : tout accès
    ORM y lève `SynchronousOnlyOperation`. Mesuré le 2026-08-27 — le montage retombait alors
    sur le placeholder du gabarit, et l'app se voyait accusée de refuser son propre lot.
    Django ne l'interdit que dans le thread PORTEUR de la boucle : un thread nu suffit.
    """
    def _read():
        from wama.common.services.nightly_tests import get_test_dev_user, get_test_user
        u = get_test_dev_user() if _uses_dev_account(app) else get_test_user()
        return getattr(u, 'id', None)

    return _in_plain_thread(_read, timeout=20)


def _lot_source_extension(app: str, domain: str = '') -> str:
    """L'extension des sources d'un lot monté par `_source_resolvable` — `.wav` de silence par défaut.

    La page d'un DOMAINE monte un lot de CE domaine : la règle du témoin d'un dépôt
    (`_witness_extension`) sur les extensions que l'app déclare et que ce domaine prend
    (`app_modes.domain_nature`, dans l'ordre déclaré) — un `.wav` monté sur la page document de
    l'anonymizer partait ailleurs, et la page n'en voyait aucun (2026-11-18). Un domaine qui ne prend
    aucun fichier (une SAISIE : la page texte de `translator_01`) suit la règle de l'app.
    Sans domaine de page, la règle du témoin d'un dépôt sur les extensions que l'APP déclare, quand
    elle ne prend pas de `.wav` (2026-11-27) : la jumelle du synthesizer le rangeait comme texte à
    dire, et sa visionneuse s'ouvrait sans face Entrée.
    ⚠ Jusqu'au 2026-12-15 le domaine lisait les natures dans l'ordre alphabétique de la taxonomie
    (un `.jpeg` avant le `.jpg` que l'app déclare en tête) ; et la page du premier domaine prenait la
    règle de l'app, qui montait un lot `.wav` sur la page image de l'enhancer."""
    from wama.common.app_registry import accepts_file
    if domain:
        from wama.common.utils.app_modes import domain_nature
        taken = [e for e in _accept_declare(app).split(',')
                 if e and domain_nature(app, domain, f'x{e}')]
        chosen = _witness_extension(','.join(taken)) if taken else ''
        if chosen in WITNESS_WRITERS:
            return chosen
        if taken:
            return '.wav'
    if accepts_file(app, 'x.wav'):
        return '.wav'
    chosen = _witness_extension(_accept_declare(app))
    return chosen if chosen in WITNESS_WRITERS else '.wav'


def _source_resolvable(app: str, combien: int = 2):
    """`combien` médias RÉELS du compte de test ; (chemins relatifs à MEDIA_ROOT, Paths).

    POURQUOI. La source d'exemple d'un gabarit est un PLACEHOLDER (`https://example.com/…`).
    Les apps qui se contentent de STOCKER la source créent quand même l'élément ; celles qui la
    RÉSOLVENT à la création n'en créent aucun — le converter télécharge via
    `upload_media_from_url` et récolte un 404. Le maillon « un lot apparaît en file » n'y était
    donc pas mesuré, et un placeholder ne mesure de toute façon la chaîne qu'à moitié PARTOUT.
    On dépose un vrai fichier dans le domicile DÉCLARÉ des entrées d'app (`get_app_media_path`,
    le même helper que les vues) et on donne son chemin relatif, que les deux familles savent
    résoudre. L'appelant le supprime : voir `_monter_un_lot_par_gabarit`.

    `.wav` de silence : la seule extension acceptée à la fois par les apps média généralistes
    (converter : audio) et par les apps de parole (transcriber), sans dépendance d'encodage.

    ⚠ DES SOURCES DISTINCTES, jamais la même deux fois. Mesuré le 2026-08-27 sur l'avatarizer :
    deux lignes portant le MÊME chemin ne rendent qu'un élément à l'aperçu — l'app déduplique.
    Un élément = lot unitaire = pas de card mère (`_queue_entry.html`), donc « aucun lot créé »
    alors que la chaîne fonctionne. Doubler une URL d'exemple ne posait pas le problème ; un
    chemin réel, si. Un vrai lot porte de toute façon des sources différentes.
    """
    try:
        from wama.common.utils.media_paths import get_app_media_path
        uid = _test_account_id(app)
        if not uid:
            return [], []
        dossier = get_app_media_path(app, uid, 'input')
        dossier.mkdir(parents=True, exist_ok=True)
        racine = Path(settings.MEDIA_ROOT).resolve()
        from wama.common.services import nightly_tests
        ext = _lot_source_extension(app, nightly_tests.current_page_domain)
        body = WITNESS_WRITERS[ext](ext) if ext != '.wav' else None
        rels, cibles = [], []
        for i in range(1, combien + 1):
            cible = dossier / f'wama_temoin_lot_{os.getpid()}_{i}{ext}'     # deux scénarios à la fois : chacun les siens
            cible.write_bytes(body if body is not None else _wav_silence())
            cibles.append(cible)
            rels.append(str(cible.resolve().relative_to(racine)).replace('\\', '/'))
        return rels, cibles
    except Exception as exc:
        # ⚠ Best-effort, mais JAMAIS muet : sans média réel le témoin retombe sur le
        # placeholder du gabarit, et le scénario conclurait « l'app refuse son propre lot »
        # alors que c'est NOTRE montage qui a manqué. Le motif remonte dans le verdict.
        _source_resolvable.dernier_echec = f'{type(exc).__name__}: {exc}'
        return [], []


_source_resolvable.dernier_echec = ''


def _temoin_de_lot(texte: str, sources=()) -> Path:
    """Le gabarit de l'app, sa dernière ligne utile DOUBLÉE → au moins deux éléments.

    ⚠ DOUBLER, jamais inventer. Trois syntaxes de lot coexistent (`batch_parsers` : balises
    CLI, tableur à en-têtes, positionnel hérité) et l'app choisit la sienne : fabriquer une
    ligne ici mesurerait notre lecture du formalisme au lieu du gabarit réellement publié.
    Doubler la ligne d'exemple reste dans sa syntaxe, quelle qu'elle soit.

    ⚠ DEUX éléments au moins : un lot unitaire ne rend pas de card mère (`_queue_entry.html`
    ne pose `.batch-group` que si le lot n'est pas unitaire — leçon de `_monter_un_lot`).

    `sources` — remplace la VALEUR de l'exemple par des médias réels (un par ligne produite),
    et SEULEMENT si la ligne porte un champ unique (aucun délimiteur de colonnes). Substituer
    une valeur n'est pas inventer une ligne : la syntaxe reste celle du gabarit. On s'interdit
    en revanche de toucher aux lignes multi-colonnes, où l'on devrait deviner LAQUELLE est la
    source — c'est précisément la devinette que « doubler, jamais inventer » proscrit.
    """
    import tempfile
    lignes = (texte or '').splitlines()
    utiles = [l for l in lignes if l.strip() and not l.lstrip().startswith('#')]
    if not utiles:
        raise _LotRefuse("le gabarit publié par l'app ne contient que des commentaires — "
                         "aucune ligne d'exemple à déposer")
    exemple = utiles[-1]
    # « Source nue » = ni colonnes, ni BALISES. Le test des seuls délimiteurs ne suffit pas :
    # la ligne à balises de l'avatarizer (`-p "…" -r avatar1.png --language fr`) n'en contient
    # aucun, et la substituer par un chemin a détruit sa syntaxe — l'aperçu ne rendait plus
    # qu'un élément, donc plus de lot mère, donc « l'app refuse son lot » (mesuré 2026-08-27).
    # Un chemin ou une URL ne porte jamais de jeton commençant par « - ».
    nue = (not any(d in exemple for d in ('|', ',', ';', '\t'))
           and not any(t.startswith('-') for t in exemple.split()))
    if sources and nue:
        # L'exemple disparaît au profit des sources réelles, UNE PAR LIGNE (elles sont
        # distinctes : voir `_source_resolvable`, l'aperçu déduplique les identiques).
        avant = lignes[:lignes.index(exemple)]
        lignes = avant + list(sources)
        finales = lignes
    else:
        finales = lignes + [exemple]
    f = tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8')
    f.write('\n'.join(finales) + '\n')
    f.close()
    return Path(f.name)


def _monter_un_lot_par_gabarit(page, app: str = ''):
    """Dépose le FICHIER DE LOT publié par l'app, clique « Ajouter » ; rend (ids neufs, détail).

    NE DÉMARRE RIEN, par contrat de la barre commune : « Ajouter » (`#batchCreateOnlyBtn`)
    crée des éléments PENDING ; « Démarrer » (`#batchCreateAndStartBtn`) est l'AUTRE bouton,
    jamais cliqué ici. C'est ce qui rend ce geste exécutable de jour sur un GPU partagé.
    """
    from wama.common.services.nightly_tests import SkipScenario

    # La barre et la card du domaine que montre la page (`_page_scope` ; ids `<base>DetectBar`,
    # `<base>CreateOnlyBtn`, `<base>CreateCount` de `batch_detect_bar.html`).
    scope = _page_scope(page)
    bar = f'{scope}[id$="DetectBar"]' if scope else '#batchDetectBar'
    create = _batch_create_button(page)
    if not page.query_selector(bar):
        raise SkipScenario("aucune barre de détection de lot dans la page (`show_batch_bar` "
                           "non déclaré) — le fichier de lot n'a pas de surface ici")
    # La card d'entrée est servie REPLIÉE par 6 apps sur 9 (mesuré le 2026-08-27) : sa barre de
    # lot existe alors au DOM avec des dimensions nulles, et « Ajouter » n'est jamais
    # actionnable. L'utilisateur l'ouvre d'un clic avant de déposer quoi que ce soit ; on fait
    # le même geste, sinon on mesurerait un repli et on l'écrirait « l'app refuse le lot ».
    _deplier_autour(page, bar)
    texte = page.evaluate(_GABARIT_DE_LOT, scope.strip() or None)
    if not texte:
        raise SkipScenario("l'app ne publie aucun gabarit de lot téléchargeable "
                           "(`batch_template_url` absent de sa card d'entrée)")
    # Deux formes coexistent, toutes deux DÉCLARÉES : un champ DÉDIÉ (`fileInputId` passé à
    # WamaBatchImport — composer : #batchFileInput), ou le champ ORDINAIRE de la card, l'app
    # routant elle-même les .txt/.csv vers la brique (imager : `routeFile` → `detectAndHandle` ;
    # avatarizer : même geste sur la zone audio). Au-delà, on ne devine pas.
    # Depuis le 2026-09-29 la card v4 a un onglet LOT (`[data-lot-input]`) : c'est LE champ
    # dédié, déclaré par `has_batch` — il passe en premier, sans quoi le geste mesurerait
    # encore la voie implicite (fichier de lot posé sur le port de travail).
    champ = (page.query_selector(f'{scope}[data-lot-input]')
             or page.query_selector(f'{scope}input[type=file][id*="atch"]')
             or page.query_selector(
                 f'{scope}[data-wama-nic] input[type=file]:not({_CHAMPS_DE_REFERENCE})'))
    if not champ:
        raise SkipScenario("ni champ de lot dédié ni champ de fichier dans la card d'entrée — "
                           "nulle part où déposer le fichier de lot")

    lots0 = page.evaluate(_LOTS_EN_FILE) or []
    sources, medias = (_source_resolvable(app) if app else ([], []))
    if app and not sources:
        raise _LotRefuse("montage impossible : aucun média réel n'a pu être déposé pour le "
                         f"compte de test ({_source_resolvable.dernier_echec or 'raison inconnue'})")
    temoin = _temoin_de_lot(texte, sources)
    _LOT_SOURCES.extend(medias)
    try:
        champ.set_input_files(str(temoin))
        # La barre ne s'ouvre qu'APRÈS l'aperçu SERVEUR : c'est lui qui compte les éléments, et
        # un fichier dont il tire 0 élément laisse la barre fermée SANS message
        # (`batch-import.js:140` — repli silencieux vers l'upload direct).
        try:
            page.wait_for_selector(create, state='visible', timeout=25000)
        except Exception:
            raise _LotRefuse(
                "le gabarit publié par l'app a bien été déposé, mais son propre aperçu de lot "
                "n'en tire aucun élément : la barre reste fermée, sans erreur ni message")
        compte = page.evaluate(
            "(s) => (document.querySelector(s) || {}).textContent || '?'",
            f'{scope}[id$="CreateCount"]' if scope else '#batchCreateCount')
        try:
            with page.expect_navigation(wait_until='load', timeout=30000):
                page.click(create, timeout=15000)
        except Exception:
            # Pas de navigation (une app peut rafraîchir sa file sans recharger) : le clic a
            # eu lieu, on ne le REJOUE PAS — un second « Ajouter » créerait un second lot.
            pass
        try:
            page.wait_for_load_state('networkidle', timeout=30000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
    finally:
        temoin.unlink(missing_ok=True)

    lots = page.evaluate(_LOTS_EN_FILE) or []
    nouveaux = [i for i in lots if i not in lots0]
    if not nouveaux:
        raise _LotRefuse(
            f"« Ajouter » cliqué sur un aperçu de {compte} élément(s), mais AUCUN lot nouveau "
            f"en file ({len(lots0)} → {len(lots)}) — création refusée, ou file non rafraîchie")
    return nouveaux, (f"fichier de lot déposé : {compte} élément(s) annoncés, "
                      f"{len(nouveaux)} lot(s) créé(s) sans démarrage")


def _monter_par_la_voie_de_lot(page, pourquoi: str, app: str = ''):
    """Emprunte la voie de lot pour REMPLIR une file ; tout refus y devient un SKIP.

    Ici on ne MESURE pas le geste — on s'en sert. Un refus ne dit donc rien de l'app qu'on
    voulait mesurer : le scénario dédié `<app>.batch_import`, lui, le compte comme un échec.
    """
    from wama.common.services.nightly_tests import SkipScenario
    try:
        return _monter_un_lot_par_gabarit(page, app)[0]
    except (_LotRefuse, SkipScenario) as exc:
        raise SkipScenario(f"{pourquoi} ; repli par le FICHIER DE LOT : {exc}")


class _DepositFollowed:
    """What a deposit still has under way : its POSTs and the reload they ask for. A fixed delay read the queue
    before the reload on a loaded machine, and the next gesture broke on it (2026-12-31 : deposit answered,
    page back 11 s later, 6 s waited)."""

    QUIET_S, LIMIT_S = 2, 60

    def __init__(self, page):
        self.page, self.pending = page, set()

    def _asked(self, request):
        if request.method == 'POST' or request.is_navigation_request():
            self.pending.add(request)

    def _answered(self, request):
        self.pending.discard(request)

    def __enter__(self):
        self.page.on('request', self._asked)
        self.page.on('requestfinished', self._answered)
        self.page.on('requestfailed', self._answered)
        return self

    def __exit__(self, *_exc):
        self.page.remove_listener('request', self._asked)
        self.page.remove_listener('requestfinished', self._answered)
        self.page.remove_listener('requestfailed', self._answered)

    def lots(self):
        """The lots of the queue, as soon as one is there ; [] once nothing has moved for `QUIET_S`."""
        from playwright.sync_api import Error
        lots, quiet = [], 0
        for _second in range(self.LIMIT_S):
            quiet = 0 if self.pending else quiet + 1
            try:
                lots = self.page.evaluate(_LOTS_EN_FILE)
            except Error:                      # the page is being replaced
                quiet = 0
            if (lots and not self.pending) or quiet > self.QUIET_S:
                break
            self.page.wait_for_timeout(1000)
        return lots


def _monter_un_lot(page, app: str = '', n: int = 2):
    """Dépose `n` fichiers témoins (deux par défaut) pour obtenir un LOT en file ; renvoie ses ids.

    `n` (2026-09-15) : `delete_from_batch` en dépose TROIS — retirer une card d'un lot de trois
    est le seul cas où la card mère SUBSISTE avec des compteurs à mettre à jour. La voie du
    fichier de lot, elle, crée ce que le gabarit publié par l'app contient : `n` ne la gouverne pas.

    ⚠ DEUX fichiers, pas un. Mesuré le 2026-08-24 sur converter : un dépôt simple crée une
    card ORDINAIRE, sans card mère (`is-batch` absent du DOM) — `_queue_entry.html` ne pose
    `.batch-group` que si le lot n'est PAS unitaire. Le lot n'apparaît qu'à partir de
    plusieurs fichiers de même nature. Première version de `batch_actions` : 14 skips sur 14
    pour cette seule raison.

    Lève `SkipScenario` si l'app n'offre pas de quoi monter — jamais un échec : ne pas
    pouvoir mesurer n'est pas la même chose que mesurer un défaut.

    DEUX VOIES, dans cet ordre : le dépôt ordinaire quand la card déclare qu'il CRÉE, sinon —
    et en repli quand il ne groupe pas — le FICHIER DE LOT publié par l'app.
    """
    exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'
    scope = _page_scope(page)     # la card d'entrée du domaine que montre la page
    champ = page.query_selector(f'{scope}[data-wama-nic] input[type=file]:not({exclus})')
    # Ce que FAIT un dépôt ici est rendu par la card, pas deviné (`entry_form`). `attache` =
    # le fichier se joint au formulaire et rien n'est créé : déposer y perdrait 8 s pour
    # conclure « l'app ne groupe pas », ce qui serait FAUX. On passe donc directement par la
    # voie de lot, qui est la voie de création de ces apps-là.
    depot = page.evaluate("""((s) => {
        const c = document.querySelector(s + '[data-wama-depot]');
        return c ? c.getAttribute('data-wama-depot') : 'cree'; })""", scope)
    # Geste explicite (2026-11-25) : une card qui joint, mais dont « Ajouter à la file » est câblé par
    # la voie d'import, crée ce que le dépôt créait — N fichiers, un lot de N, au clic.
    wired_add = bool(champ) and bool(champ.evaluate(
        "(e) => { const c = e.closest('[data-wama-ports]'); return !!(c && c.querySelector('[data-entry-add=\"import\"]')); }"))
    if not champ or (depot == 'attache' and not wired_add):
        raison = ("la card DÉCLARE `data-wama-depot=attache` (le dépôt n'y crée rien)"
                  if depot == 'attache' else
                  "aucun champ d'import au contrat de la card commune")
        return _monter_par_la_voie_de_lot(page, raison, app)
    accept = champ.get_attribute('accept') or ''
    temoins = [_fichier_temoin(accept) for _ in range(max(2, n))]
    try:
        if champ.get_attribute('multiple') is not None:
            with _DepositFollowed(page) as deposit:
                champ.set_input_files([str(t) for t in temoins])
                _add_after_deposit(page, champ)
                page.wait_for_timeout(6000 + 1500 * (len(temoins) - 2))
                lots = deposit.lots()
        else:
            for t in temoins:
                champ = page.query_selector(
                    f'{_page_scope(page)}[data-wama-nic] input[type=file]:not({exclus})') or champ
                champ.set_input_files(str(t))
                _add_after_deposit(page, champ)
                page.wait_for_timeout(4000)
            lots = page.evaluate(_LOTS_EN_FILE)
    finally:
        for _t in temoins:
            try:
                _t.unlink()
            except OSError:
                pass
    if not lots:
        return _monter_par_la_voie_de_lot(
            page, "deux dépôts de montage n'ont créé aucun LOT (card mère `is-batch` absente) "
                  "— l'app ne groupe pas, ou l'import échoue (cf. `<app>.import`)", app)
    return lots


def _total_nettoye(bilan) -> int:
    """Somme d'un bilan de `_garde_de_montage`, dont les entrées sont des (compte, modèle)."""
    return sum(n for n, _ in bilan)


@contextmanager
def _garde_de_montage(app: str, etiquette: str, model=None):
    """Recense les objets de l'app AVANT, puis supprime EN SORTIE ceux que le passage a créés.

    `model` : le modèle que le passage crée, quand l'appelant le connaît. Sinon, celui que
    `PreviewRegistry` déclare pour l'app ; une app absente de ce registre n'a rien à recenser, et
    la garde le DIT.

    ⚠ DOIT ENVELOPPER le bloc `sync_playwright()`, jamais vivre dedans : l'ORM y lève
    `SynchronousOnlyOperation`, et un `except Exception: pass` AVALE cette erreur — le
    nettoyage semblait donc tourner alors qu'il ne faisait rien (mesuré : 39 objets accumulés
    en une session). D'où aussi le `print` explicite en cas d'échec : un nettoyage muet est
    pire qu'un nettoyage absent, puisqu'on croit l'avoir.

    ÉLÉMENTS d'abord, LOTS ensuite : dans la forme à FK directe (converter), supprimer le lot
    CASCADE sur ses éléments — l'inverse les ferait disparaître avant d'être comptés.
    On ne touche QUE ce que ce passage a créé (différence d'ids).
    """
    from wama.common.utils.batch_common import batch_model_for
    modele = model
    if modele is None:
        try:
            from wama.common.utils.preview_registry import PreviewRegistry
            modele = _element_model(app)
        except Exception:
            pass
    ids_avant = set()
    if modele is not None:
        try:
            ids_avant = set(modele.objects.values_list('id', flat=True))
        except Exception:
            modele = None
    if modele is None:
        print(f"[{etiquette}] {app} : aucun modèle connu, ce passage ne retirera rien")
    # Le montage cree aussi des LOTS : `PreviewRegistry` ne connait que le modele d'ELEMENT,
    # d'ou l'accesseur DERIVE. Sans lui, des lots vides survivaient a chaque passage (9 chez
    # converter).
    modele_lot = batch_model_for(modele) if modele is not None else None
    lots_avant = set()
    if modele_lot is not None:
        try:
            lots_avant = set(modele_lot.objects.values_list('id', flat=True))
        except Exception:
            modele_lot = None

    bilan = []
    try:
        yield bilan
    finally:
        for _modele, _avant in ((modele, ids_avant), (modele_lot, lots_avant)):
            if _modele is None:
                continue
            try:
                restes = _born_since(_modele, _avant)
                if restes:
                    # Les FICHIERS avec les lignes. `QuerySet.delete()` ne touche AUCUN
                    # FileField : l'app copie la source dans son dossier d'entrée
                    # (`copy_into_app_input`) et cette copie survivait à l'objet — 6 `.wav`
                    # retrouvés dans `media/converter/…` le 2026-08-27. Un harnais ne laisse
                    # rien dans `media/`, qui est le domicile des entrées/sorties RÉELLES — et n'y
                    # efface rien qui ne soit à la card : la purge commune (`_purge_created`).
                    _purge_created(_modele, restes)
                    # (compte, modèle) et non un entier nu : un survivant ne veut pas dire la
                    # même chose selon qu'il s'agit d'un ÉLÉMENT ou d'un LOT — le second ne
                    # rend aucune card, donc aucun écran ne le trahit (cf. `check_app_clear_all`).
                    bilan.append((len(restes), _modele._meta.model_name))
            except Exception as _exc:            # ne JAMAIS avaler en silence
                bilan.append((0, getattr(getattr(_modele, '_meta', None), 'model_name', '?')))
                print(f"[{etiquette}] nettoyage {app} impossible : {type(_exc).__name__}")
        _drop_lot_sources()                      # aucune card n'est née : rien d'autre ne les retirerait


def _batch_settings_round_trip(page, batch_id, failures) -> tuple:
    """(what is said, what is broken) : the ⚙ of this lot changes a setting, saves it, and shows it after a
    reload. Never « save and start ». A lot without a ⚙, or without a setting to change, is said."""
    gear = f'.batch-settings-btn[data-batch-id="{batch_id}"]:visible'
    if not page.locator(gear).count():
        return ' ; pas de ⚙ de lot', ''

    def opened():
        page.locator(gear).first.click(timeout=15000)
        try:
            page.wait_for_selector('.modal.show', timeout=8000)
        except Exception:
            return False
        page.wait_for_timeout(600)
        return True
    if not opened():
        return '', f'⚙ du lot #{batch_id} cliqué : aucune modale ne s’ouvre'
    changed = page.evaluate(CHANGE_A_SETTING_JS)
    if not changed.get('ok'):
        page.reload(wait_until='networkidle')
        return f" ; ⚠ ⚙ de lot ouvert, rien de modifié ({changed.get('why')})", ''
    save = page.locator('.modal.show .modal-footer .btn-primary')
    if not save.count():
        return '', f'⚙ du lot #{batch_id} : la modale n’a pas de bouton « Enregistrer »'
    before = len(failures)
    try:
        with page.expect_navigation(wait_until='load', timeout=12000):
            save.first.click(timeout=8000)
    except Exception:
        pass                                     # no reload of its own : the one below reads the server
    page.wait_for_timeout(600)
    if len(failures) > before:
        return '', f'⚙ du lot #{batch_id} : enregistrement refusé ({failures[before]})'
    page.reload(wait_until='networkidle')
    page.wait_for_timeout(1200)
    if not opened():
        return '', f'⚙ du lot #{batch_id} : ne se rouvre pas après l’enregistrement'
    found = page.evaluate(READ_A_SETTING_JS, changed['name'])
    page.reload(wait_until='networkidle')
    page.wait_for_timeout(1200)
    if str(found) != str(changed['after']):
        return '', (f"⚙ du lot #{batch_id} : `{changed['name']}` vaut « {found} » après rechargement au lieu de "
                    f"« {changed['after']} » — rien n’a été enregistré")
    return f" ; ⚙ de lot : `{changed['name']}` {changed['before'] or '—'} → {changed['after']}, relu", ''


#: What the mother card of lot `id` shows of its ORDER : the modes of the menu next to its ▶, its
#: order line (`[data-batch-order]`, filled by `queue-actions.js`) and the switch it offers.
BATCH_ORDER_JS = """(id) => {
    const group = """ + PAGE_ROOT_JS + """.querySelector('.batch-group[data-batch-id="' + id + '"]');
    const head = group && group.querySelector('.batch-group-header');
    if (!head) return null;
    const line = head.querySelector('[data-batch-order]');
    const offered = line && line.querySelector('.batch-order-switch');
    const start = head.querySelector('.batch-start-btn[data-batch-start-url]');
    return {
        modes: Array.from(head.querySelectorAll('.batch-order-choice')).map(c => c.dataset.batchMode),
        byDefault: Array.from(head.querySelectorAll('.batch-order-choice'))
            .filter(c => /par défaut/.test(c.textContent)).map(c => c.dataset.batchMode),
        start: start ? start.dataset.batchStartUrl : '',
        line: !!line,
        shown: !!line && !line.hidden && line.getBoundingClientRect().height > 0,
        text: line ? line.textContent.replace(/\\s+/g, ' ').trim() : '',
        mode: line ? (line.dataset.batchOrderMode || '') : '',
        offered: offered ? offered.dataset.batchOrderSwitch : '',
        cards: Array.from(group.querySelectorAll('.wama-card[data-id]:not(.is-batch)')).map(c => c.dataset.id),
    };
}"""


#: What the RIGHT PANEL says of the order of the selected lot (2026-12-24) : the mirror of the line
#: of its mother card (`[data-batch-order-mirror]`, filled by `queue-actions.js`). `null` : the
#: panel shows no lot (no panel on this page, or nothing selected).
BATCH_ORDER_PANEL_JS = """() => {
    const info = document.getElementById('inspectorInfo');
    if (!info || !info.querySelector('[data-batch-field="identity"]')) return null;
    const mirror = info.querySelector('[data-batch-order-mirror]');
    const offered = mirror && mirror.querySelector('.batch-order-switch');
    return {
        mirror: !!mirror,
        shown: !!mirror && !mirror.hidden && mirror.getBoundingClientRect().height > 0,
        text: mirror ? mirror.textContent.replace(/\\s+/g, ' ').trim() : '',
        offered: offered ? offered.dataset.batchOrderSwitch : '',
    };
}"""

#: The rules the counter-tests of the panel remove from the served `queue-actions.js`
#: (`check_app_batch_actions(neutralize=…)`) : `mirror` — the panel no longer follows the line ;
#: `switch` — the switch of the panel no longer reaches the real button.
BATCH_ORDER_RULES = {
    'mirror': ("        if (orderMirror && orderMirror.group === group) fillOrderMirror();\n    }\n",
               "    }\n"),
    'switch': ("                node.click();\n                copy.disabled = node.disabled;",
               "                copy.disabled = true;"),
    # `passes` — the ▶ confirmed at the dialog « Lancer plusieurs passages… » no longer carries its count.
    'passes': ("                body.append('passes', btn.dataset.passes);\n", ""),
}


#: What the mother card of lot `id` holds for the dialog « Lancer plusieurs passages… » (marche 8 of
#: the lot scheduler) : the ▶ and its bounds, whether the lot shows a MEASURE, its cards.
BATCH_PASSES_JS = """(id) => {
    const group = """ + PAGE_ROOT_JS + """.querySelector('.batch-group[data-batch-id="' + id + '"]');
    const start = group && group.querySelector('.batch-start-btn[data-batch-start-url]');
    if (!start) return null;
    return {start: start.getAttribute('data-batch-start-url'),
            maxPasses: parseInt(start.getAttribute('data-max-passes') || '0', 10) || 0,
            versions: start.hasAttribute('data-kept-versions'),
            measured: !!group.querySelector('.wama-batch-evaluation[data-measured]'),
            rates: [...group.querySelectorAll('.wama-batch-evaluation [data-fidelity]')]
                .map((r) => [r.dataset.fidelity, r.textContent.trim()]).slice(0, 3),
            cards: [...group.querySelectorAll('.wama-card[data-id]:not(.is-batch)')].map((c) => c.dataset.id)};
}"""


def _lot_measured(app: str, ids) -> list:
    """Give each card of `ids` ONE measure line, so that their lot is a MEASURED lot (the line
    « Évaluation » of its mother card, the condition of « Lancer plusieurs passages… »). Nothing is
    computed nor launched. Returns the ids of the lines written, [] on a surface that measures
    nothing ; `_lot_measures_forgotten` removes them. The lines name NO model (`model_key` empty) :
    the internal quality of the models never reads them (`internal_quality` excludes that key)."""
    from wama.common.models import ResultEvaluation
    from wama.common.services import result_evaluation
    model = _element_model(app)
    surface = result_evaluation.evaluable_surface_of(model) if model is not None else None
    spec = result_evaluation.evaluation_spec(surface) if surface else None
    if spec is None:
        return []
    detail = {'errors': 1, 'reference_length': 10}
    if spec.spoken:                    # what the measure of a spoken text also keeps (2026-12-28)
        from wama.common.services.error_nature import error_natures
        said = 'euh nous voyons la petite maison bleue du port'
        detail[result_evaluation.NATURES] = error_natures(
            said, 'nous voyons la petite maison verte du port', 'fr',
            [{'speaker_id': 'A', 'start_time': 0.0, 'end_time': 4.0, 'text': said}])
    return [ResultEvaluation.objects.create(
                app=surface, object_type=model.__name__, object_id=card.pk, user_id=card.user_id,
                metric=spec.metrics[0], value=0.1, protocol=spec.protocol,
                reference_sha256='0' * 64, reference_name='ui_smoke', detail=detail).pk
            for card in model.objects.filter(pk__in=ids)]


def _lot_measures_forgotten(row_ids) -> int:
    """Undo `_lot_measured` : the lines it wrote, by their ids."""
    from wama.common.models import ResultEvaluation
    return ResultEvaluation.objects.filter(pk__in=list(row_ids)).delete()[0]


def _natures_shown(page, app, batch_id, seen) -> tuple:
    """(what is said, what is broken) : a lot measured on SPOKEN text shows its three rates, « parole claire »
    first (2026-12-30), then the one its cards ask for (their setting « Fidélité », 2026-12-28), and the viewer
    of its first card, face « Évaluation », the errors by NATURE with what each rate counts of them.
    A surface that keeps no nature says nothing."""
    from wama.common.models import ResultEvaluation
    from wama.common.services.result_evaluation import NATURES
    from wama.common.services.ui_smoke_preview import _close
    kept = _in_plain_thread(lambda: list(ResultEvaluation.objects.filter(
        reference_name='ui_smoke', object_id__in=seen['cards']).values_list('detail', flat=True)))
    if not any((d or {}).get(NATURES) for d in kept):
        return '', ''
    from wama.common.manifests.builtin.dataset import COHERENCE, VERBATIM, fidelity_of
    from wama.common.services.error_nature import CLEAR_RATE
    asked = _in_plain_thread(lambda: {fidelity_of(card) for card in _element_model(app).objects.filter(
        pk__in=seen['cards'])})
    first = asked.pop() if len(asked) == 1 else VERBATIM
    expected = [CLEAR_RATE, first, COHERENCE if first == VERBATIM else VERBATIM]
    if [fidelity for fidelity, _text in seen.get('rates') or ()] != expected:
        return '', (f"lot #{batch_id} mesuré sur de la parole : la ligne « Évaluation » de sa card mère montre "
                    f"{seen.get('rates')}, attendu {expected} dans cet ordre (`[data-fidelity]`)")
    card = f'.wama-card[data-id="{seen["cards"][0]}"]:not(.is-batch)'
    viewer = '#wamaMediaPreviewModal.show'
    if not page.query_selector(f'{card}:visible'):
        _deplier_autour(page, card)
    try:
        # The card shows the face as TEXT (an excerpt) ; the table is the drawing of the viewer.
        page.locator(f'{card} .preview-media-link[data-preview-url]').first.click(timeout=8000)
        page.locator(f'{viewer} .wama-modal-sides button', has_text='Évaluation').first.click(timeout=12000)
        page.wait_for_selector(f'{viewer} tr[data-nature]', timeout=8000)
        natures = page.evaluate("(s) => [...document.querySelectorAll(s)].map(r => [r.dataset.nature, r.cells[1].textContent.trim()])",
                                f'{viewer} tr[data-nature]')
        counted = page.evaluate("(s) => [...document.querySelectorAll(s)].map(c => c.textContent.trim())",
                                f'{viewer} tr[data-nature="hesitation"] td[data-rate], {viewer} tr[data-nature="content"] td[data-rate]')
        _close(page)
    except Exception as exc:
        return '', (f"card #{seen['cards'][0]} mesurée sur de la parole : la face « Évaluation » de sa "
                    f"visionneuse ne montre pas le tableau des erreurs par nature ({str(exc)[:140]})")
    if sorted(key for key, count in natures if count != '0') != ['content', 'hesitation']:
        return '', f"card #{seen['cards'][0]} : natures montrées {natures}, attendu une hésitation et un mot de sens"
    if counted != ['—', '—', '1', '1']:
        return '', (f"card #{seen['cards'][0]} : ce que « parole claire » et « cohérence » comptent d'une hésitation "
                    f"puis d'un mot de sens : {counted}, attendu rien puis 1 et 1 (`td[data-rate]`)")
    return (f" ; {' puis '.join(text for _fidelity, text in seen['rates'])} au lot, erreurs par nature "
            "dans la visionneuse"), ''


def _batch_passes_round_trip(page, app: str, batch_id) -> tuple:
    """(what is said, what is broken) : « Lancer plusieurs passages… » of a MEASURED lot (marche 8 of
    the lot scheduler, `ROUTE §10.6` 4.5 ; the entry of the menu of its mother card,
    `wama-card-menu.js::batchPassesEntry`) — the dialog opens, and confirming it IS the ▶ of the lot
    with the number of passes (and the choice of keeping each as a version, where the cards have
    versions) : the request is INTERCEPTED, nothing starts. The lot is made a measured lot by hand
    (one line per card, removed whatever happens). A surface that measures nothing says nothing."""
    import re
    seen = page.evaluate(BATCH_PASSES_JS, str(batch_id))
    if not seen or not seen['start'] or not seen['cards']:
        return '', ''
    rows = _in_plain_thread(_lot_measured, app, seen['cards'])
    if not rows:
        return '', ''
    broken, said = '', ''
    try:
        page.reload(wait_until='load')
        page.wait_for_timeout(1500)
        seen = page.evaluate(BATCH_PASSES_JS, str(batch_id)) or {}
        if not seen.get('measured'):
            return '', (f"lot #{batch_id} mesuré ({len(rows)} cards) : sa card mère ne montre pas la ligne "
                        "« Évaluation » (`.wama-batch-evaluation[data-measured]`)")
        shown, broken = _natures_shown(page, app, batch_id, seen)
        if broken:
            return '', broken
        if not seen.get('maxPasses'):
            return '', f"lot #{batch_id} mesuré : son ▶ ne porte pas la borne des passages (`data-max-passes`)"
        posted = []

        def intercept(route):
            posted.append(route.request.post_data or '')
            route.fulfill(status=200, content_type='application/json',
                          body='{"nothing": "geste intercepté par le scénario : rien n\'est lancé"}')
        pattern = '**' + seen['start'].split('?')[0] + '*'
        page.route(pattern, intercept)
        try:
            page.evaluate("() => { window.__wamaConfirmSeen = []; }")
            page.locator(f'.batch-group[data-batch-id="{batch_id}"] .wama-card.is-batch').first.click(
                button='right', position={'x': 12, 'y': 12}, timeout=8000)
            page.wait_for_selector('.wama-card-menu:visible', timeout=8000)
            entry = page.locator('.wama-card-menu .wama-cm-item:has-text("Lancer plusieurs passages")')
            if not entry.count():
                labels = page.evaluate(
                    "() => [...document.querySelectorAll('.wama-card-menu .wama-cm-item')]"
                    ".map(a => a.textContent.trim()).filter(Boolean).slice(0, 14)")
                return '', (f"lot #{batch_id} mesuré : le menu de sa card mère n'offre pas « Lancer plusieurs "
                            f"passages… » — entrées vues : {labels}")
            entry.first.click(timeout=8000)
            # La confirmation commune est acceptée par le harnais (`accept_dialogs`) : la valeur
            # proposée part telle quelle, la case suit le harnais.
            page.wait_for_timeout(1500)
        except Exception as exc:
            return '', f"lot #{batch_id} mesuré : le menu de sa card mère ne s'ouvre pas ({str(exc)[:140]})"
        finally:
            page.unroute(pattern)
        asked = page.evaluate("() => (window.__wamaConfirmSeen || []).slice(-1)[0] || null")
        if not asked or 'plusieurs fois' not in (asked.get('text') or ''):
            return '', (f"lot #{batch_id} : « Lancer plusieurs passages… » n'ouvre pas son dialogue "
                        f"(vu : {str((asked or {}).get('text', ''))[:100]!r})")
        if len(posted) != 1:
            return '', (f"lot #{batch_id} : le dialogue des passages confirmé a envoyé {len(posted)} "
                        "lancement(s) au lieu d'un seul")
        count = re.search(r'name="passes"\s+(\d+)|passes=(\d+)', posted[0])
        count = int(next(g for g in count.groups() if g)) if count else 0
        if not 2 <= count <= seen['maxPasses']:
            return '', (f"lot #{batch_id} : le lancement confirmé au dialogue ne porte pas son nombre de "
                        f"passages (`passes`, 2 à {seen['maxPasses']}) : {posted[0][:160]!r}")
        if seen.get('versions') != ('keep_versions' in posted[0]) or seen.get('versions') != bool(asked.get('option')):
            return '', (f"lot #{batch_id} : des cards {'à' if seen.get('versions') else 'sans'} versions, et le "
                        f"dialogue {'offre' if asked.get('option') else 'offre pas'} de garder chaque passage, "
                        f"le lancement {'porte' if 'keep_versions' in posted[0] else 'ne porte pas'} `keep_versions`")
        said = shown + (f" ; passages : dialogue du menu du lot mesuré, {count} passages postés"
                + (' avec le choix des versions' if seen.get('versions') else ''))
    finally:
        _in_plain_thread(_lot_measures_forgotten, rows)
        try:
            page.reload(wait_until='load')
            page.wait_for_timeout(1200)
        except Exception:
            pass
    return said, broken


def _lot_launch_modes(kept) -> list:
    """The mode each launch memory of `kept` holds NOW (read only)."""
    from django.core.cache import cache

    from wama.common.services import batch_plan
    from wama.common.utils.task_skeleton import _launch_key
    return [((cache.get(_launch_key(row['key'], row['pk'])) or {}).get('facts') or {}).get(batch_plan.MODE)
            for row in kept]


def _lot_running_in_optimized_order(app: str, ids) -> list:
    """Put the cards `ids` in the state of a lot RUNNING in the optimized order — each RUNNING on a
    task no live worker answers for (`_start_on_a_dead_process` : the page cannot settle it), its
    launch memory holding the mode. Nothing is started. Returns what `_lot_back_at_rest` restores."""
    from django.core.cache import cache

    from wama.common.services import batch_plan
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.task_skeleton import _launch_key
    model = _element_model(app)
    key = DetailRegistry.surface_or_label(model)
    kept = list(model.objects.filter(pk__in=ids).values('pk', 'status', 'task_id'))
    for row in kept:
        _start_on_a_dead_process(app, row['pk'])
        launch = model.objects.filter(pk=row['pk']).values_list('task_id', flat=True).first()
        cache.set(_launch_key(key, row['pk']),
                  {'task': launch, 'facts': {batch_plan.MODE: batch_plan.OPTIMIZED}}, 900)
        row['launch'], row['key'] = launch, key
    return kept


def _lot_back_at_rest(app: str, kept) -> list:
    """Undo `_lot_running_in_optimized_order` : each card back to the state it had, its launch
    memory and the stored task state forgotten. Returns the mode each launch memory held last."""
    from celery import current_app
    from django.core.cache import cache

    from wama.common.services import batch_plan
    from wama.common.utils.task_skeleton import _launch_key
    model = _element_model(app)
    modes = _lot_launch_modes(kept)
    for row in kept:
        model.objects.filter(pk=row['pk']).update(status=row['status'], task_id=row['task_id'])
        cache.delete(_launch_key(row['key'], row['pk']))
        try:
            current_app.backend.forget(row['launch'])
        except Exception:
            pass
    return modes


def _batch_order_round_trip(page, app: str, batch_id, failures) -> tuple:
    """(what is said, what is broken) : the ORDER of this lot (marche 6 of the lot scheduler,
    2026-12-24), by the gestures of its mother card —
      1. the menu next to its ▶ offers the modes of the scheduler, ONE of them the default, and a
         choice is the ▶ itself launched in that mode : the request it sends is INTERCEPTED (nothing
         starts), and must carry `batch_mode` ;
      2. while cards of the lot are open, the mother card SAYS its order and offers the switch ; the
         switch changes what every open card holds, and the line says the new order ;
      3. the RIGHT PANEL of the selected lot says the same order as its mother card, follows the
         switch, and ITS switch is the one of the card (2026-12-24, `ROUTE §10.6` 4.5 : « bande et
         volet ») — a page with no panel says so, nothing is failed for it.
    The cards are put in flight by hand and restored whatever happens ; no task is sent."""
    from wama.common.services import batch_plan
    read = lambda: page.evaluate(BATCH_ORDER_JS, str(batch_id))          # noqa: E731
    seen = read()
    if not seen or not seen['start']:
        return ' ; pas de ▶ de lot', ''
    if sorted(seen['modes']) != sorted(batch_plan.MODES):
        return '', (f"▶ du lot #{batch_id} : le menu de l'ordre offre {seen['modes']} au lieu de "
                    f"{list(batch_plan.MODES)}")
    if seen['byDefault'] != [batch_plan.mode_asked('')]:
        return '', (f"▶ du lot #{batch_id} : le menu marque {seen['byDefault']} « par défaut », le ▶ "
                    f"seul joue « {batch_plan.mode_asked('')} »")
    if not seen['line']:
        return '', f"lot #{batch_id} : la card mère n'a pas de ligne d'ordre (`[data-batch-order]`)"
    if seen['shown']:
        return '', f"lot #{batch_id} au repos : sa ligne d'ordre est montrée (« {seen['text'][:80]} »)"

    # 1. A choice of the menu IS the ▶, in that mode — intercepted : nothing is launched.
    posted = []

    def intercept(route):
        posted.append(route.request.post_data or '')
        route.fulfill(status=200, content_type='application/json',
                      body='{"nothing": "geste intercepté par le scénario : rien n\'est lancé"}')
    pattern = '**' + seen['start'].split('?')[0] + '*'
    page.route(pattern, intercept)
    try:
        head = f'.batch-group[data-batch-id="{batch_id}"] > .batch-group-header, ' \
               f'.batch-group[data-batch-id="{batch_id}"] .batch-group-header'
        page.locator(head).first.locator('.batch-order-toggle').first.click(timeout=8000)
        choice = page.locator(f'.batch-group[data-batch-id="{batch_id}"] .dropdown-menu.show '
                              f'.batch-order-choice[data-batch-mode="{batch_plan.OPTIMIZED}"]')
        choice.first.click(timeout=8000)
        page.wait_for_timeout(900)
    except Exception as exc:
        return '', f"▶ du lot #{batch_id} : le menu de l'ordre ne s'ouvre pas ou ne se clique pas ({str(exc)[:120]})"
    finally:
        page.unroute(pattern)
    if len(posted) != 1:
        return '', (f"▶ du lot #{batch_id} : choisir un ordre a envoyé {len(posted)} lancement(s) au "
                    "lieu d'un seul")
    if 'batch_mode' not in posted[0] or batch_plan.OPTIMIZED not in posted[0]:
        return '', (f"▶ du lot #{batch_id} : le lancement choisi au menu ne porte pas son ordre "
                    f"(`batch_mode`) : {posted[0][:160]!r}")

    # 2. The lot in flight SAYS its order, and its switch changes it.
    model = _element_model(app)
    if model is None or not any(f.name == 'task_id' for f in model._meta.concrete_fields):
        return f" ; ordre : menu du ▶ ({len(seen['modes'])} modes) — pas de lancement porté par l'élément", ''
    if len(seen['cards']) < 2:
        return f" ; ordre : menu du ▶ ({len(seen['modes'])} modes) — moins de deux cards à mettre en vol", ''
    kept, modes, broken = _in_plain_thread(_lot_running_in_optimized_order, app, seen['cards']), [], ''
    final, panel_said = batch_plan.SEQUENTIAL, ' ; pas de volet de lot sur cette page'

    def line_says(mode: str) -> dict:
        try:
            page.wait_for_function(
                """(a) => { const l = """ + PAGE_ROOT_JS + """.querySelector(
                            '.batch-group[data-batch-id="' + a[0] + '"] .batch-group-header [data-batch-order]');
                            return l && l.dataset.batchOrderMode === a[1]; }""",
                arg=[str(batch_id), mode], timeout=12000)
        except Exception:
            pass
        return read() or {}

    def panel_says(line: dict, offered: str, when: str) -> str:
        """'' when the panel says what the line says and offers `offered` ; else what is wrong."""
        try:
            page.wait_for_function(
                """(a) => { const m = document.querySelector('#inspectorInfo [data-batch-order-mirror]');
                            const b = m && m.querySelector('.batch-order-switch');
                            return !!(m && !m.hidden && b && b.dataset.batchOrderSwitch === a); }""",
                arg=offered, timeout=6000)
        except Exception:
            pass
        said = page.evaluate(BATCH_ORDER_PANEL_JS) or {}
        if said.get('shown') and said.get('text') == line.get('text') and said.get('offered') == offered:
            return ''
        return (f"lot #{batch_id} {when} : le volet dit « {said.get('text', '')[:110]} » (bascule offerte "
                f"« {said.get('offered') or 'aucune'} ») quand sa card mère dit « {line.get('text', '')[:110]} »")
    try:
        # `load`, pas `networkidle` : des cards en vol sont suivies par la page, le réseau ne se
        # tait pas (sur une machine chargée, le rechargement dépassait son délai — 2026-12-24).
        page.reload(wait_until='load')
        page.wait_for_timeout(1500)
        try:
            page.wait_for_function(
                """(id) => { const l = """ + PAGE_ROOT_JS + """.querySelector(
                             '.batch-group[data-batch-id="' + id + '"] .batch-group-header [data-batch-order]');
                             return l && !l.hidden; }""",
                arg=str(batch_id), timeout=20000)
        except Exception:
            pass
        told = read() or {}
        if not told.get('shown'):
            broken = (f"lot #{batch_id} avec {len(kept)} cards en vol : la card mère ne dit pas son "
                      f"ordre (ligne masquée ; POST en échec : {failures or '—'})")
        elif told['mode'] != batch_plan.OPTIMIZED or batch_plan.MODE_LABELS[batch_plan.OPTIMIZED].lower() not in told['text']:
            broken = (f"lot #{batch_id} lancé « modèle après modèle » : la card mère dit "
                      f"« {told['text'][:120]} » (mode « {told['mode']} »)")
        elif told['offered'] != batch_plan.SEQUENTIAL:
            broken = (f"lot #{batch_id} en ordre optimisé : la bascule offerte est "
                      f"« {told['offered'] or 'aucune'} » au lieu du retour à l'ordre séquentiel")
        else:
            # 3. Le lot SÉLECTIONNÉ : son volet dit le même ordre. Clic DOM sur l'hôte — des cards
            # en vol re-rendent la file en continu (`_clic_de_selection`) ; l'atteignabilité au
            # pointeur d'une card mère est mesurée par `<app>.inspector_actions`.
            page.evaluate(_CLIC_DOM, {'portee': 'lot', 'id': str(batch_id)})
            page.wait_for_timeout(700)
            in_panel = page.evaluate(BATCH_ORDER_PANEL_JS) is not None
            if in_panel:
                broken = panel_says(told, batch_plan.SEQUENTIAL, "sélectionné, en ordre optimisé")
            if not broken:
                page.locator(f'.batch-group[data-batch-id="{batch_id}"] .batch-group-header '
                             '.batch-order-switch').first.click(timeout=8000)
                after = line_says(batch_plan.SEQUENTIAL)
                if after.get('mode') != batch_plan.SEQUENTIAL or after.get('offered') != batch_plan.OPTIMIZED:
                    broken = (f"lot #{batch_id} : après la bascule, la card mère dit « {after.get('text', '')[:120]} » "
                              f"(mode « {after.get('mode')} », bascule offerte « {after.get('offered')} »)")
                elif in_panel:
                    broken = panel_says(after, batch_plan.OPTIMIZED, "après la bascule de sa card mère")
                    held = _in_plain_thread(_lot_launch_modes, kept)
                    if not broken and set(held) != {batch_plan.SEQUENTIAL}:
                        broken = (f"lot #{batch_id} : la bascule est dite à l'écran, mais les lancements "
                                  f"des cards retiennent {held}")
                    if not broken:
                        # La bascule DU VOLET est celle de la card : elle ramène l'ordre optimisé.
                        try:
                            page.locator('#inspectorInfo [data-batch-order-mirror] .batch-order-switch'
                                         ).first.click(timeout=8000)
                        except Exception as exc:
                            broken = f"lot #{batch_id} : la bascule du volet ne se clique pas ({str(exc)[:120]})"
                    if not broken:
                        back = line_says(batch_plan.OPTIMIZED)
                        final = batch_plan.OPTIMIZED
                        if back.get('mode') != batch_plan.OPTIMIZED or back.get('offered') != batch_plan.SEQUENTIAL:
                            broken = (f"lot #{batch_id} : la bascule du volet cliquée, la card mère dit "
                                      f"« {back.get('text', '')[:120]} » (mode « {back.get('mode')} »)")
                        else:
                            broken = panel_says(back, batch_plan.SEQUENTIAL, "après la bascule de son volet")
                    panel_said = ' ; le volet dit le même ordre, le suit, et sa bascule est celle de la card'
    finally:
        modes = _in_plain_thread(_lot_back_at_rest, app, kept)
        try:
            page.reload(wait_until='load')
            page.wait_for_timeout(1500)
        except Exception:
            # Un rechargement lent ne doit pas emporter le verdict déjà lu (vécu le 2026-12-24 : la
            # contre-épreuve voyait la bascule manquante, le délai de la page l'a remplacée).
            if not broken:
                raise
    if broken:
        return '', broken
    if set(modes) != {final}:
        return '', (f"lot #{batch_id} : la bascule est dite à l'écran (« {final} »), mais les lancements "
                    f"des cards retiennent {modes}")
    return (f" ; ordre du lot : menu du ▶ ({len(seen['modes'])} modes, « {batch_plan.OPTIMIZED} » posté), "
            f"ligne « modèle après modèle » dite puis basculée ({len(kept)} cards){panel_said}"), ''


def check_app_batch_actions(app: str, url_path: str, neutralize: str = ''):
    """Les actions de LOT (⧉ puis 🗑) agissent-elles vraiment ? (ok, detail).

    Geste 4 de la grille FONCTIONNELLE, et le premier qui porte sur le LOT et non sur
    l'élément. Il manquait : `<app>.duplicate_delete` mesure `.wama-card[data-id]`, donc la
    card FILLE — les boutons de la card MÈRE n'étaient couverts par aucun clic, alors même
    qu'ils venaient d'être portés à la brique commune (`queue-actions.js`, 2026-08-23/24).
    Un portage non exercé est un portage supposé.

    Ce qui est mesuré, dans cet ordre — le premier manquant explique les suivants :
      1. le partial ÉMET-il les URLs de lot (`actions_communes`) ? sinon l'app n'est pas portée
         et le scénario le DIT, sans prétendre mesurer un geste qui n'existe pas encore ;
      2. ⧉ ajoute-t-il un lot ?
      3. ⚙ de ce doublon : modifier, enregistrer, recharger, relire (2026-12-04 — celle de l'avatarizer
         postait à une adresse inexistante, et aucun geste n'enregistrait la ⚙ d'un lot) ;
      3 bis. l'ORDRE de ce doublon (2026-12-24, marche 6 de l'ordonnanceur de lot) : le menu accolé
         au ▶ poste le mode choisi, la card mère dit l'ordre du lot en vol et sa bascule le change
         (`_batch_order_round_trip` — rien n'est lancé) ;
      4. 🗑 retire-t-il celui qu'on vient d'ajouter ?

    Non destructif par construction : on ne supprime QUE le lot que l'on vient de créer,
    identifié par différence d'ids — jamais un lot préexistant de l'utilisateur.

    `neutralize` : la brique `queue-actions.js` servie SANS la règle nommée de `BATCH_ORDER_RULES`
    — les contre-épreuves du volet (3 bis), qui doivent échouer.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    LOTS = _LOTS_EN_FILE
    # ⚠ Les URLs sont sur les BOUTONS, pas sur la card mère — c'est ce que lit la brique
    # (`batchAction` fait `closest('.batch-delete-btn[data-batch-delete-url]')`), et c'est là
    # que le partial les pose (`_batch_card.html:141/147`). Les chercher sur la mère faisait
    # conclure « app non portée » sur deux apps qui l'étaient — 3ᵉ défaut d'instrument de ce
    # scénario, tous trouvés avant d'avoir accusé une seule app.
    URLS = """(() => {
        const q = (c, a) => { const b = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.' + c + '[' + a + ']');
                              return b ? b.getAttribute(a) : null; };
        return {del:   q('batch-delete-btn',    'data-batch-delete-url'),
                dup:   q('batch-duplicate-btn', 'data-batch-duplicate-url'),
                start: q('batch-start-btn',     'data-batch-start-url')};
    })()"""

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    # Le montage crée deux éléments pour obtenir un lot ; la garde les retire en sortie.
    with _garde_de_montage(app, 'batch_actions') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            accept_dialogs(page)   # 🗑 confirme (natif ou confirmation commune des retraits)
            echecs = []
            if neutralize:
                def _served_without_the_rule(route):
                    response = route.fetch()
                    body = response.text()
                    old, new = BATCH_ORDER_RULES[neutralize]
                    if old not in body:
                        echecs.append(f"contre-épreuve « {neutralize} » : la règle à retirer n'est plus "
                                      "dans la brique")
                    route.fulfill(response=response, body=body.replace(old, new))
                page.route('**/common/js/queue-actions.js*', _served_without_the_rule)
            page.on('response', lambda r: (
                echecs.append(f"{r.status} {r.url.split('?')[0]}")
                if r.request.method == 'POST' and r.status >= 400 else None))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            lots0 = page.evaluate(LOTS) or _monter_un_lot(page, app)

            # 1. L'app est-elle PORTEE ? (l'opt-in `actions_communes` emet les URLs)
            urls = page.evaluate(URLS) or {}
            manquantes = [k for k in ('del', 'dup', 'start') if not urls.get(k)]
            if manquantes:
                return False, (f"{len(lots0)} lot(s) en file mais la card mere n'emet pas "
                               f"{manquantes} — l'app n'a pas encore `actions_communes=True` "
                               f"(portage a la brique commune non fait)")

            # ⧉ et 🗑 de lot RECHARGENT la page (la brique ne leur déclare aucune suite) : il
            # FAUT attendre la navigation, sinon l'évaluation qui suit tombe dans un contexte
            # détruit — « Execution context was destroyed » (vu sur anonymizer, pas sur
            # converter : une race ne se manifeste pas partout, ce qui la rend trompeuse).
            def _clic_puis_rechargement(loc):
                try:
                    with page.expect_navigation(wait_until='load', timeout=30000):
                        loc.click(timeout=15000)
                except Exception:
                    loc.click(timeout=15000)          # pas de navigation : on retombe ici
                page.wait_for_load_state('networkidle', timeout=30000)
                page.wait_for_timeout(1200)

            # 2. ⧉ de LOT
            bouton_dup = page.locator('.wama-card.is-batch .batch-duplicate-btn:visible').first
            if not bouton_dup.count():
                return False, f"URLs emises mais aucun ⧉ de lot VISIBLE ({len(lots0)} lot(s))"
            _clic_puis_rechargement(bouton_dup)
            lots1 = page.evaluate(LOTS)
            if len(lots1) <= len(lots0):
                return False, (f"⧉ de lot cliquee mais la file n'a pas grandi "
                               f"({len(lots0)} → {len(lots1)})"
                               + (f" — POST en echec : {echecs}" if echecs else ""))
            nouveaux = [i for i in lots1 if i not in lots0]
            if not nouveaux:
                return False, "la file a grandi mais aucun id NOUVEAU — doublon non identifiable"

            # 3. ⚙ de LOT, sur le doublon
            cible = nouveaux[0]
            said, broken = _batch_settings_round_trip(page, cible, echecs)
            if broken:
                return False, broken

            # 3 bis. L'ORDRE du lot : le menu de son ▶, sa ligne d'état, sa bascule (2026-12-24)
            said_order, broken = _batch_order_round_trip(page, app, cible, echecs)
            if broken:
                return False, broken
            said += said_order

            # 3 ter. « Lancer plusieurs passages… » d'un lot MESURÉ (marche 8 de l'ordonnanceur)
            said_passes, broken = _batch_passes_round_trip(page, app, cible)
            if broken:
                return False, broken
            said += said_passes

            # 4. 🗑 de LOT, sur le doublon SEULEMENT
            # Le 🗑 porte lui-même l'id : on vise le BOUTON, pas la mère (qui ne l'a pas).
            btn_del = page.locator(f'.batch-delete-btn[data-batch-id="{cible}"]:visible').first
            if not btn_del.count():
                return False, (f"doublon #{cible} cree mais aucun 🗑 de lot dessus "
                               f"— NETTOYAGE IMPOSSIBLE, lot laisse en file")
            _clic_puis_rechargement(btn_del)
            lots2 = page.evaluate(LOTS)
            if cible in lots2:
                return False, (f"🗑 de lot cliquee mais le doublon #{cible} est TOUJOURS la "
                               + (f" — POST en echec : {echecs}" if echecs else ""))

            detail = (f"⧉ puis 🗑 de LOT exercés : {len(lots0)} → {len(lots1)} → "
                      f"{len(lots2)} lot(s) ; doublon #{cible} créé puis retiré{said}")
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def check_app_batch_import(app: str, url_path: str):
    """Un FICHIER DE LOT crée-t-il N éléments SANS en démarrer aucun ? (ok, detail).

    Geste 14 de la grille FONCTIONNELLE, moitié « fichier de lot » — les autres moitiés
    (import récursif de dossier, URL, « Envoyer vers ») restent à couvrir.

    POURQUOI CELUI-CI D'ABORD, ALORS QUE LE PLAN ANNONÇAIT LE GESTE N°7. Le geste n°7
    (« créer par le bouton primaire ») devait débloquer d'un coup `inspector_actions` et
    `batch_actions` sur avatarizer, composer et imager — les trois apps dont la file reste
    vide. Mesuré le 2026-08-27, il s'est révélé être un geste **GPU** : composer expédie la
    tâche DANS sa vue de création (`composer/views.py:235`) et avatarizer enchaîne
    `createJob()` puis `startJob()` côté client (`avatarizer/js/index.js:253-254`). Seul
    l'imager crée sans lancer. Une session ne déclenche jamais de traitement (crashs hôte) :
    le geste n°7 rejoint donc la famille 8-13, et c'est le fichier de lot qui atteint le même
    but par la seule voie dont le contrat garantit qu'elle ne démarre rien.
    ⚠ SOLDÉ le 2026-09-29 : composer et avatarizer AJOUTENT désormais sans lancer.

    Trois constats, du plus structurel au plus concret — le premier qui manque explique les
    suivants :
      1. l'app PUBLIE-t-elle un gabarit de lot et une barre de détection ?
      2. déposer CE gabarit ouvre-t-il un aperçu, et « Ajouter » crée-t-il un LOT ?
      3. le contrat « créer ≠ démarrer » est-il TENU — aucun appel de démarrage émis ?

    ⚠ Le point 3 n'est pas décoratif : c'est lui qui autorise ce scénario à tourner de jour
    sur un GPU partagé. S'il tombe, ce n'est pas seulement l'app qui est en défaut — c'est ce
    scénario qui doit CESSER d'être exécuté tant que ce n'est pas corrigé.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    # Le geste CRÉE des éléments et un lot : la garde retire en sortie ceux de ce passage,
    # et rien d'autre (différence d'ids) — jamais un objet du travail réel de l'utilisateur.
    with _garde_de_montage(app, 'batch_import') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            posts = []
            page.on('response', lambda r: (posts.append((r.status, r.url.split('?')[0]))
                                           if r.request.method == 'POST' else None))
            # Un refus LIGNE À LIGNE ne passe par aucun code HTTP : la vue répond 200 avec
            # `count: 0` et ses `warnings`, et la brique les affiche (toast, ou `alert` si
            # `WamaApp` manque). On collecte les DEUX surfaces — sans elles, un refus expliqué
            # et une chaîne cassée rendent le même verdict aveugle « aucun lot nouveau ».
            dialogues = []
            page.on('dialog', lambda d: (dialogues.append(d.message), d.dismiss()))
            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)
            # Le toast s'efface seul au bout de 3,5 s (`wama-app-base.js:128`) : le lire APRÈS
            # le geste serait une course. On l'observe donc à la volée.
            page.evaluate("""() => {
                window.__wamaToasts = [];
                new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
                    if (n.nodeType === 1 && n.classList && n.classList.contains('wama-toast'))
                        window.__wamaToasts.push(n.textContent);
                }))).observe(document.body, {childList: true});
            }""")

            try:
                _nouveaux, detail = _monter_un_lot_par_gabarit(page, app)
            except _LotRefuse as exc:
                rates = [f"{s} {u}" for s, u in posts if s >= 400]
                try:
                    dits = list(dialogues) + (page.evaluate("window.__wamaToasts || []") or [])
                except Exception:
                    dits = list(dialogues)
                # L'app a-t-elle DIT pourquoi ? Si oui, la chaîne n'est pas muette : elle a
                # tourné jusqu'au bout et a rendu son motif à l'utilisateur. Le cas connu est
                # la SOURCE D'EXEMPLE : le converter résout la source à la création
                # (`upload_media_from_url`) et l'URL du gabarit est un placeholder injoignable,
                # là où les apps qui stockent la source sans la résoudre créent l'élément.
                # ⚠ Le maillon « un lot apparaît en file » reste alors NON MESURÉ pour cette
                # app — trou NOMMÉ, à fermer avec un média réel, pas un skip qui l'enterre.
                if dits:
                    raise SkipScenario(
                        f"{exc} — mais l'app a rendu son motif : « {dits[0][:220]} ». Chaîne "
                        f"exercée jusqu'au refus ; le maillon « lot créé » reste non mesuré "
                        f"tant que le gabarit porte une source d'exemple non résolvable.")
                return False, (f"{exc}"
                               + (f" — POST en échec : {' | '.join(rates[:2])}" if rates else ""))
            rates = [f"{s} {u}" for s, u in posts if s >= 400]
            if rates:
                return False, f"{detail}, MAIS requête(s) en échec : {' | '.join(rates[:2])}"

            # Contrat « créer ≠ démarrer ». Relevé PAR MOTIF sur l'URL : il ORIENTE, il ne
            # prouverait pas l'absence de démarrage par une autre voie. Il suffit ici, où les
            # trois routes de démarrage de lot finissent toutes par `/start/` — et l'absence
            # de tout `.delay` dans les vues de création a été vérifiée à la lecture.
            demarrages = [u for s, u in posts if u.rstrip('/').endswith('/start')]
            if demarrages:
                return False, (f"{detail} — MAIS le contrat « créer ≠ démarrer » est ROMPU : "
                               f"{demarrages[0]} appelé. Un traitement a été lancé : ce "
                               f"scénario ne peut plus tourner de jour en l'état.")
            detail += f" ; aucun appel de démarrage ({len(posts)} POST observé(s))"
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de test nettoyé(s)"
    return True, detail


def register_batch_import_scenarios():
    """Enregistre un scénario `<app>.batch_import` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.batch_import", app=label, stage="ui",
            description=f"Card d'entrée {label} : un FICHIER DE LOT crée N éléments sans "
                        f"rien démarrer",
            run=(lambda p=path, a=label: (lambda ctx: check_app_batch_import(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


def register_batch_actions_scenarios():
    """Enregistre un scénario `<app>.batch_actions` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.batch_actions", app=label, stage="ui",
            description=f"File {label} : ⧉ puis 🗑 sur la card MÈRE d'un lot (brique commune)",
            run=(lambda p=path, a=label: (lambda ctx: check_app_batch_actions(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


# ── Geste : SUPPRIMER les cards d'un LOT, sans rechargement de la page (2026-09-15) ───────────
#
# Relevé par Fabien le 2026-09-14 : supprimer une card d'un lot de deux « marchait », mais le lot
# restait affiché jusqu'au rechargement manuel. Corrigé AU COMMUN le 2026-09-15 — la vue dit ce
# que devient le lot (`batch_common.batch_state`) et `queue-actions.js` met la file à jour sans
# rechargement de la page (un rechargement ramenait l'utilisateur en haut de la file).
# Aucun test Python ne voit un rechargement ni un lot resté à l'écran : c'est ici qu'ils se mesurent.
# Les cards du lot se lisent par le lecteur de la file (`WamaQueueActions.ownCards`, 2026-11-24) :
# celles d'un lot rangé sous une de ses filles (`.wama-derived`) ne sont pas les siennes.

_ETAT_DU_LOT_JS = """(args) => { const bid = args[0], restant = args[1];
    const groupe = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.batch-group[data-batch-id="' + bid + '"]');
    const entree = document.querySelector('.wama-queue-entry[data-entry-batch-id="' + bid + '"]');
    const card = (restant && entree) ? entree.querySelector('.wama-card[data-id="' + restant + '"]') : null;
    const tete = groupe && groupe.querySelector('.batch-group-header');
    const libelle = tete && tete.querySelector('[data-batch-field="total_label"]');
    return {groupe: !!groupe, entree: !!entree, cardDansEntree: !!card,
            fille: !!(card && card.classList.contains('wcv3--batch-child')),
            plus: !!(card && card.querySelector('.wama-cm-plus')),
            plusAilleurs: (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card[data-id] .wama-cm-plus').length,
            cartes: groupe ? window.WamaQueueActions.ownCards(groupe).map(c => c.dataset.id) : [],
            total: tete ? tete.dataset.batchTotal : null,
            libelle: libelle ? libelle.textContent.trim() : null,
            y: Math.round(window.scrollY),
            memePage: window.__wamaDeleteFromBatch === 'meme-page'}; }"""


def check_app_delete_from_batch(app: str, url_path: str):
    """Supprimer les cards d'un lot une à une met-il la file à jour SANS recharger la page ? (ok, detail).

    Sur un lot monté pour l'occasion (jamais un lot de l'utilisateur, identifié par différence
    d'ids), de TROIS cards quand l'app le permet :
      1. N → N-1 (tant qu'il en reste plus de deux) : la card part, la card mère affiche le
         nouveau compte ;
      2. 2 → 1 : le lot redevient une card SIMPLE — plus de `.batch-group`, la card restante vit
         dans l'enrobage unitaire `.wama-queue-entry[data-entry-batch-id]`, rendue hors lot ;
      3. 1 → 0 : l'entrée disparaît.
    À chaque pas, un témoin posé dans `window` doit survivre : un rechargement l'efface. Un lot
    monté à deux cards seulement n'exerce pas le pas 1, et le détail le DIT.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    detail = ''
    with _garde_de_montage(app, 'delete_from_batch') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 900})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            accept_dialogs(page)   # 🗑 confirme (natif ou confirmation commune des retraits)
            echecs = []
            page.on('response', lambda r: (
                echecs.append(f"{r.status} {r.url.split('?')[0]}")
                if r.status >= 400 and '/delete' in r.url or '/card' in r.url and r.status >= 400
                else None))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            lots_avant = set(page.evaluate(_LOTS_EN_FILE) or [])
            nouveaux = [b for b in (_monter_un_lot(page, app, n=3) or []) if b not in lots_avant]
            if not nouveaux:
                raise SkipScenario("aucun lot NEUF en file après le montage — on ne supprime "
                                   "jamais dans un lot de l'utilisateur")
            bid = nouveaux[0]

            def etat(restant=None):
                return page.evaluate(_ETAT_DU_LOT_JS, [bid, restant])

            def supprimer(conteneur, card_id):
                """Clic 🗑 sur la card, puis attente de son DÉPART (pas d'une durée)."""
                sel = f'{conteneur} .wama-card[data-id="{card_id}"] .delete-btn[data-delete-url]'
                _deplier_autour(page, sel)
                page.locator(f'{sel}:visible').first.click(timeout=15000)
                page.wait_for_function(
                    "(sel) => !document.querySelector(sel)", arg=sel, timeout=15000)
                page.wait_for_timeout(1500)   # une card simple est redemandée au serveur

            cartes = etat()['cartes']
            if len(cartes) < 2:
                return False, f"lot #{bid} monté mais son groupe porte {len(cartes)} card(s)"
            # Le témoin de page : un rechargement l'efface. Défilement vers le lot : c'est la
            # position qu'un rechargement faisait perdre à l'utilisateur.
            page.evaluate("() => { window.__wamaDeleteFromBatch = 'meme-page'; }")
            page.locator(f'.batch-group[data-batch-id="{bid}"]').first.scroll_into_view_if_needed()
            y0 = etat()['y']
            groupe = f'.batch-group[data-batch-id="{bid}"]'
            pas = []
            try:
                if len(cartes) == 2:
                    pas.append("lot monté à 2 cards : la mise à jour de la card mère n'est PAS "
                               "exercée ici")
                while len(cartes) > 2:
                    supprimer(groupe, cartes[0])
                    e = etat()
                    if not e['memePage']:
                        return False, f"{len(cartes)} → {len(cartes) - 1} : la page s'est RECHARGÉE"
                    if not e['groupe'] or e['total'] != str(len(cartes) - 1):
                        return False, (f"{len(cartes)} → {len(cartes) - 1} : la card mère n'est pas "
                                       f"à jour (data-batch-total={e['total']}, « {e['libelle']} »)"
                                       + (f" ; {echecs[0]}" if echecs else ''))
                    pas.append(f"{len(cartes)} → {len(cartes) - 1} : card mère « {e['libelle']} »")
                    cartes = e['cartes']

                partant, restant = cartes[0], cartes[1]
                supprimer(groupe, partant)
                try:
                    page.wait_for_function("(sel) => !document.querySelector(sel)",
                                           arg=groupe, timeout=10000)
                except PlaywrightTimeout:
                    pass                                   # l'état ci-dessous dit ce qui reste
                e = etat(restant)
                if not e['memePage']:
                    return False, "2 → 1 : la page s'est RECHARGÉE"
                if e['groupe']:
                    return False, ("2 → 1 : le lot réduit à une card est TOUJOURS affiché comme un "
                                   "lot — le défaut relevé le 2026-09-14"
                                   + (f" ; {echecs[0]}" if echecs else ''))
                if not e['cardDansEntree']:
                    return False, ("2 → 1 : la card restante n'est pas dans une entrée unitaire "
                                   "`.wama-queue-entry[data-entry-batch-id]`")
                if e['fille']:
                    return False, "2 → 1 : la card restante est encore rendue EN FILLE de lot"
                # Le « … » est posé par `wama-card-menu.js` : une card redemandée au serveur
                # l'avait perdu (défaut du 2026-09-15). Exigé seulement si la page en porte ailleurs
                # — une app sans action transverse n'en affiche nulle part.
                if e['plusAilleurs'] and not e['plus']:
                    return False, "2 → 1 : la card redevenue simple n'a pas son bouton « … »"
                pas.append("2 → 1 : card simple")

                supprimer(f'.wama-queue-entry[data-entry-batch-id="{bid}"]', restant)
                e = etat()
                if not e['memePage']:
                    return False, "1 → 0 : la page s'est RECHARGÉE"
                if e['entree'] or e['groupe']:
                    return False, "1 → 0 : l'entrée du lot est toujours dans la file"
                pas.append("1 → 0 : entrée retirée")
            except PlaywrightTimeout as exc:
                e = etat()
                return False, (f"geste bloqué ({str(exc)[:80]}) — état : groupe={e['groupe']}, "
                               f"entrée={e['entree']}, même page={e['memePage']}"
                               + (f" ; {echecs[0]}" if echecs else ''))
            detail = (f"lot #{bid}, sans rechargement de la page : " + " · ".join(pas)
                      + f" (défilement {y0} → {e['y']} px)")
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_delete_from_batch_scenarios():
    """Enregistre un scénario `<app>.delete_from_batch` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.delete_from_batch", app=label, stage="ui",
            description=(f"File {label} : supprimer les cards d'un lot une à une — card mère à "
                         f"jour, lot redevenu card simple, sans rechargement de la page"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_delete_from_batch(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


# ── Geste 5 : TOUT EFFACER ─────────────────────────────────────────────────────────────
#
# Le seul geste du catalogue dont l'effet VOULU est destructeur : il n'y a pas de version
# « qui ne touche que ce que le passage a créé ». On ne peut donc pas l'exercer comme les
# autres, et ce n'est pas une raison de ne pas le mesurer — c'est une raison de BORNER :
#   • il ne s'exerce que sous le COMPTE DE TEST (`_test_session_key`, qui ne forge
#     jamais de compte) — sans lui, skip, jamais de repli sur un compte réel ;
#   • les dix vues `clear_all` filtrent toutes sur `user=` (relevé le 2026-08-28, 10/10) :
#     la portée du geste est donc close par le code, pas par la prudence de l'instrument.
# La garde de montage reste posée : après l'effacement, la différence d'ids est vide, elle
# n'a plus rien à retirer — ce qui est exactement l'aveu que le geste a fait son travail.
#: Restricted to the domain tab on screen (`IN_SHOWN_PANE_JS`): each domain queue has its OWN
#: « Tout effacer », and the button clicked is the visible one.
_FILE_EN_ETAT = """(() => {
    const shown = """ + IN_SHOWN_PANE_JS + """;
    const cartes = Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('[data-id]'))
        .filter(e => /card/.test(String(e.className || '')) && e.dataset.id && shown(e))
        .map(e => e.dataset.id);
    const lots = Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.wama-card.is-batch')).filter(shown)
        .map(e => { const b = e.querySelector('[data-batch-id]');
                    return b ? b.getAttribute('data-batch-id') : ''; })
        .filter(Boolean);
    const enCours = document.querySelectorAll('[data-status="RUNNING"]').length;
    return {cartes: Array.from(new Set(cartes)), lots: Array.from(new Set(lots)),
            en_cours: enCours};
})()"""


def check_app_clear_all(app: str, url_path: str):
    """« Tout effacer » vide-t-il la file — TOUT DE SUITE et POUR DE BON ? (ok, detail).

    Geste 5 de la grille FONCTIONNELLE. Deux vérités sont mesurées, et elles ne sont pas la
    même : ce que l'utilisateur VOIT juste après son clic, et ce que le serveur a réellement
    supprimé. Les séparer n'est pas du zèle — les gestionnaires d'app retirent les cards à la
    main après le POST (`queryContainer.querySelectorAll('.synthesis-card').forEach(remove)`,
    transcriber), donc tout ce qui n'est pas visé par ce sélecteur SURVIT à l'écran jusqu'au
    rechargement. Une file qui garde une card mère de lot après « Tout effacer » tient une
    promesse à moitié, et aucune erreur console ne le dit.

    Ce qui est mesuré, dans cet ordre — le premier manquant explique les suivants :
      1. le bouton commun existe-t-il (`_queue_actions.html` → `.btn-outline-danger`) ?
      2. le POST d'effacement répond-il sans erreur ?
      3. la file est-elle vide À L'ÉCRAN, sans rechargement ?
      4. l'est-elle encore APRÈS rechargement — c'est-à-dire côté serveur ?

    ⚠ Un élément RUNNING fait SKIPPER, jamais échouer : deux apps refusent alors le geste par
    contrat (avatarizer répond 400 « stoppez-le avant de tout effacer », composer et le codegen
    font `.exclude(status='RUNNING')`). Un reste zombie du compte de test — ils existent, cf.
    `reference_orphan_task_reconcile` — accuserait donc une app pour l'état d'une fixture.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    with _garde_de_montage(app, 'clear_all') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            accept_dialogs(page)   # « Tout effacer » : confirmation commune des retraits
            posts = []
            page.on('response', lambda r: (
                posts.append((r.status, r.url.split('?')[0]))
                if r.request.method == 'POST' and 'clear' in r.url else None))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            etat0 = page.evaluate(_FILE_EN_ETAT)
            if not etat0['cartes'] and not etat0['lots']:
                _monter_un_lot(page, app)             # lève SkipScenario si l'app n'offre rien
                page.goto(url, wait_until='networkidle', timeout=45000)
                page.wait_for_timeout(1500)
                etat0 = page.evaluate(_FILE_EN_ETAT)
            if not etat0['cartes'] and not etat0['lots']:
                raise SkipScenario("file vide après montage — il n'y a rien à effacer")
            if etat0['en_cours']:
                raise SkipScenario(
                    f"{etat0['en_cours']} élément(s) RUNNING en file : deux apps refusent alors "
                    f"le geste par contrat (400 avatarizer, exclusion composer) — mesurer ici "
                    f"accuserait l'app pour l'état de la fixture")

            # 1. Le bouton COMMUN. Les dix index passent par `_queue_toolbar.html`, qui inclut
            #    `_queue_actions.html` : le « Tout effacer » y est le seul `.btn-outline-danger`
            #    de `.wama-queue-actions`. On ne cherche donc AUCUN id d'app — ils diffèrent tous
            #    (`clearAllBtn`, `transcriber-clear-btn`, `anon-clear-all-btn`…) et les lister
            #    referait par recopie ce que le partial commun a justement centralisé.
            bouton = page.locator('.wama-queue-actions button.btn-outline-danger:visible').first
            if not bouton.count():
                return False, ("aucun « Effacer la file » au contrat commun "
                               "(`.wama-queue-actions .btn-outline-danger`) — l'index de l'app "
                               "n'inclut pas `_queue_actions.html`")

            # 2. Le POST. Certaines apps rechargent dans la foulée : on tolère la navigation.
            try:
                with page.expect_response(
                        lambda r: r.request.method == 'POST' and 'clear' in r.url,
                        timeout=30000) as attendu:
                    bouton.click(timeout=15000)
                reponse = attendu.value
                statut = reponse.status
            except Exception:
                statut = None
            page.wait_for_timeout(1500)
            if statut is not None and statut >= 400:
                if statut == 400:
                    raise SkipScenario(f"l'app REFUSE l'effacement (HTTP 400) — {posts}")
                return False, f"le POST d'effacement répond HTTP {statut} ({posts})"
            if statut is None and not posts:
                return False, ("« Effacer la file » cliqué mais AUCUN POST d'effacement émis — "
                               "le bouton commun est rendu, son handler ne l'est pas")

            # 3. Ce que l'utilisateur VOIT, sans rechargement.
            try:
                etat1 = page.evaluate(_FILE_EN_ETAT)
            except Exception:
                etat1 = None                          # l'app a rechargé : rien à reprocher

            # 4. Ce que le SERVEUR a vraiment supprimé.
            page.goto(url, wait_until='networkidle', timeout=45000)
            page.wait_for_timeout(1200)
            etat2 = page.evaluate(_FILE_EN_ETAT)
            if etat2['cartes'] or etat2['lots']:
                return False, (f"effacement demandé (POST {statut or 'ok'}) mais après "
                               f"rechargement il reste {len(etat2['cartes'])} card(s) et "
                               f"{len(etat2['lots'])} lot(s) — la file n'est PAS vidée")
            if etat1 is not None and (etat1['cartes'] or etat1['lots']):
                return False, (f"la file n'est vidée qu'au RECHARGEMENT : juste après le clic il "
                               f"reste à l'écran {len(etat1['cartes'])} card(s) et "
                               f"{len(etat1['lots'])} lot(s) — le retrait client ne vise pas "
                               f"tout ce que le serveur a supprimé")

            detail = (f"« Effacer la file » exercé : {len(etat0['cartes'])} card(s) + "
                      f"{len(etat0['lots'])} lot(s) → 0/0 à l'écran ET après rechargement "
                      f"(POST {statut or 'ok'})")
        finally:
            navigateur.close()
    # 5. Ce qu'aucun écran ne montre. La garde retire en sortie ce que le passage a créé et qui
    #    existe ENCORE : après « Tout effacer », ce compte doit être NUL. Il ne l'est pas
    #    partout — un LOT vidé de ses éléments ne rend aucune card, donc il survit en base sans
    #    que rien ne le signale (mesuré le 2026-08-28 sur converter : `jobs.delete()` ne touche
    #    pas `ConversionBatch`, là où reader et composer purgent explicitement leurs lots et où
    #    transcriber s'en remet au signal `post_delete`). C'est le même défaut que les 9 lots
    #    vides que cette garde a dû balayer le 2026-08-24 — sauf qu'ici il est DEMANDÉ à l'app.
    if _nettoyes:
        _restes = ", ".join(f"{n} {nom}" for n, nom in _nettoyes if n)
        return False, (f"{detail} — mais {_total_nettoye(_nettoyes)} objet(s) du montage "
                       f"SURVIVENT en base ({_restes}) : « Effacer la file » laisse derrière lui "
                       f"ce qui ne rend aucune card")
    return True, detail


def register_clear_all_scenarios():
    """Enregistre un scénario `<app>.clear_all` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.clear_all", app=label, stage="ui",
            description=f"File {label} : « Effacer la file » vide la file à l'écran ET au serveur",
            run=(lambda p=path, a=label: (lambda ctx: check_app_clear_all(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


#: Les menus ▾ de la barre de file visible : leurs entrées (libellé, périmètre, grisé, nombre).
_QUEUE_SCOPES_JS = """() => [...document.querySelectorAll('.wama-queue-actions')]
    .filter(bar => bar.offsetParent)
    .map(bar => ({
        labels: [...bar.querySelectorAll('.wama-btn-label')].map(l => l.textContent.trim()),
        toggles: bar.querySelectorAll('.dropdown-toggle-split').length,
        items: [...bar.querySelectorAll('.dropdown-item[data-queue-scope]')].map(i => ({
            label: i.textContent.replace(/\\s+/g, ' ').trim(),
            scope: i.getAttribute('data-queue-scope'),
            disabled: i.disabled,
            count: ((i.querySelector('.wama-scope-count') || {}).textContent || '').trim(),
        })),
    }))"""


def check_app_queue_scopes(app: str, url_path: str):
    """Les menus ▾ « Lancer la file » / « Effacer la file » disent-ils VRAI ? (ok, detail).

    Le clic principal suit la règle de l'app ; le menu offre les PÉRIMÈTRES de la fabrique
    (`item_views.START_SCOPES` / `CLEAR_SCOPES`), grisés quand ils sont vides d'après les compteurs
    de la file (`wama-global-progress.js`, `setScopes`) — du JS, qu'aucun test Python ne voit
    (2026-10-30). NON destructif : les menus s'ouvrent, aucune entrée n'est cliquée.
    Mesuré, dans cet ordre :
      1. la barre visible porte les deux boutons à menu (`.dropdown-toggle-split`) ;
      2. chaque menu s'OUVRE ;
      3. chaque entrée est grisée exactement quand son nombre est vide — et, quand la page ne suit
         qu'UNE file, ce nombre est celui du serveur (`queue_progress`).
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': token,
                                  'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page()
            progress = {}

            def on_response(r):
                if r.request.method == 'GET' and 'progress' in r.url:
                    try:
                        data = r.json()
                    except Exception:
                        return
                    if isinstance(data, dict) and 'pending' in data:
                        progress[r.url.split('?')[0]] = data
            page.on('response', on_response)

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            wrong_page = _exiger_la_page(page, resp, url)
            if wrong_page:
                return wrong_page
            # Les compteurs arrivent au premier tour de la barre de progression.
            for _ in range(20):
                if progress:
                    break
                page.wait_for_timeout(300)
            page.wait_for_timeout(600)

            bars = page.evaluate(_QUEUE_SCOPES_JS)
            if not bars:
                if not page.locator('.wama-queue-actions').count():
                    # Une page sans file (Studio, médiathèque…) n'a rien à mesurer ; une app à file
                    # qui perdrait sa barre est vue par `<app>.clear_all`, qui l'EXIGE.
                    raise SkipScenario("la page n'a pas de file d'attente (`.wama-queue-actions`)")
                return False, "la barre de file existe mais n'est pas visible"
            bar = bars[0]
            if bar['toggles'] < 2:
                return False, (f"{bar['toggles']} menu(s) ▾ sur la barre — la barre n'a pas reçu "
                               f"`start_url`/`clear_url` (`_queue_actions.html`)")
            toggles = page.locator('.wama-queue-actions .dropdown-toggle-split:visible')
            for i in range(toggles.count()):
                toggles.nth(i).click()
                page.wait_for_timeout(250)
                if not page.locator('.wama-queue-actions .dropdown-menu.show').count():
                    return False, f"le menu ▾ n°{i + 1} ne s'ouvre pas"
                page.keyboard.press('Escape')
                page.wait_for_timeout(150)

            wrong = [f"{it['label']} : grisé={it['disabled']} pour « {it['count'] or 'vide'} »"
                     for it in bar['items'] if it['disabled'] != (it['count'] == '')]
            if wrong:
                return False, "grisé et nombre se contredisent — " + " ; ".join(wrong)
            server = ''
            if len(progress) == 1:
                counts = next(iter(progress.values()))
                counts = {**counts, 'failure': counts.get('failure', counts.get('failed')),
                          'unfinished': counts.get('unfinished'),
                          'relaunchable': counts.get('relaunchable')}
                off = [f"{it['scope']} affiché {it['count'] or '0'}, serveur {counts.get(it['scope'])}"
                       for it in bar['items'] if counts.get(it['scope']) is not None
                       and (it['count'] or '(0)') != f"({counts[it['scope']]})"]
                if off:
                    return False, "le menu ne dit pas les compteurs du serveur — " + " ; ".join(off)
                server = ', confrontés aux compteurs du serveur'
            return True, (f"{len(bar['items'])} entrées sur deux menus ▾ ({' / '.join(bar['labels'][:3])}), "
                          f"chacune grisée exactement quand elle est vide{server}")
        finally:
            browser.close()


def register_queue_scopes_scenarios():
    """Enregistre un scénario `<app>.queue_scopes` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.queue_scopes", app=label, stage="ui",
            description=(f"File {label} : les menus ▾ « Lancer la file » / « Effacer la file » "
                         f"s'ouvrent et grisent exactement les périmètres vides"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_queue_scopes(a, p)))(),
            timeout_s=120, vram_gb=0.0,
        )


_CLIC_DOM = """(a) => {
    const sel = a.portee === 'item' ? '[data-id="' + a.id + '"]'
                                    : '.batch-group[data-batch-id="' + a.id + '"]';
    const hote = document.querySelector(sel);
    if (!hote) return {ok: false, raison: 'hôte introuvable après re-rendu (' + sel + ')'};
    hote.dispatchEvent(new MouseEvent('click',
                                      {bubbles: true, cancelable: true, view: window}));
    return {ok: true};
}"""


def _clic_de_selection(page, portee: str, ident: str) -> str:
    """Sélectionne la cible marquée ; renvoie le MODE de clic réellement employé.

    ⚠ 5ᵉ défaut d'instrument de cette famille, mesuré le 2026-08-27 sur `reader` (échec
    reproductible 2 passages sur 2, `TimeoutError: Locator.click`). Deux causes se
    cumulent, et AUCUNE n'est un défaut de l'app :

      1. la file se RE-REND toute seule. Le reader sonde `/<app>/<id>/html/` environ une
         fois par seconde tant qu'un élément est PENDING — 19 requêtes en 4 s au relevé.
         Chaque re-rendu remplace le nœud, donc EFFACE l'attribut `data-wama-nightly-cible`
         posé par `CIBLE` : la cible mesurée à t=0,9 s avait disparu à t=1,2 s ;
      2. le nœud reparaît en pleine animation `wama-fan-in` (`wama-inspector.css:116`,
         .42 s) : boîte qui glisse de 547 à 558 px, opacité 0,11 → 1. Playwright exige
         qu'un élément soit « stable » (boîte inchangée sur deux trames) avant de cliquer.

    Le locator re-résout donc en boucle sur un nœud neuf, toujours en mouvement, jusqu'à
    expiration. Un humain, lui, clique sans difficulté : c'est la STRICTESSE de l'outil de
    mesure qui bute, pas la card.

    D'où deux étages, dans cet ordre et jamais l'inverse :
      * clic RÉEL d'abord (preuve la plus forte : l'élément est visible, stable, et reçoit
        bien les événements) ;
      * à défaut, clic DOM `dispatchEvent` sur l'hôte, retrouvé par son `data-id` /
        `data-batch-id` — qui, eux, survivent au re-rendu. Il remonte par bouillonnement
        jusqu'à la délégation de `wama-inspector.js`, donc il mesure exactement le contrat
        visé (délégation → `selectItem`/`selectBatch` → remplissage du volet). Il ne prouve
        PAS l'atteignabilité au pointeur — le détail le DIT (`[clic DOM …]`), on ne fait pas
        passer la mesure faible pour la forte.
    """
    try:
        page.locator('[data-wama-nightly-cible]').first.click(timeout=6000)
        return 'clic réel'
    except Exception as exc:
        secours = page.evaluate(_CLIC_DOM, {'portee': portee, 'id': str(ident)})
        if not secours.get('ok'):
            raise RuntimeError(
                f"ni clic réel ni clic DOM : {type(exc).__name__} puis "
                f"{secours.get('raison')}") from exc
        return 'clic DOM — file en re-rendu continu, élément jamais « stable »'


# ── Désélection : la MOITIÉ due du geste 6 ─────────────────────────────────────────────
#
# `common.volet.deselection` mesure déjà la désélection, mais sur une file SYNTHÉTIQUE et sur
# UNE page (transcriber) : c'est une non-régression de BRIQUE pour le défaut du 2026-08-22.
# Elle ne dit rien de ce que fait chaque app avec ses propres cards — or c'est exactement ce
# que `WAMA_VERIFICATION` compte comme la moitié due du geste 6.
#
# On la greffe donc ici plutôt que dans un scénario à part : le coût de ces scénarios est le
# MONTAGE DE FIXTURE (un lot multi-éléments, 10 à 25 s par app), pas les clics. Un scénario
# jumeau paierait ce montage une deuxième fois pour trois clics de plus.

_MARQUE_CROIX = """() => {
    const visible = (e) => { const r = e.getBoundingClientRect();
                             return r.width > 2 && r.height > 2; };
    document.querySelectorAll('[data-wama-nightly-croix]')
            .forEach(e => e.removeAttribute('data-wama-nightly-croix'));
    // On ne présume PAS de l'hôte (#inspectorInfo vs bandeau) : la brique rend le ✕ sur deux
    // chemins distincts (`fillDetail` pour l'item, l'en-tête de lot pour la mère). On cherche
    // le CONTRAT — la classe — où qu'il soit rendu.
    const croix = Array.from(document.querySelectorAll('.wama-info-deselect')).filter(visible);
    if (!croix.length) return {ok: false, raison: "aucun ✕ `.wama-info-deselect` visible dans "
                                                  + "le volet après sélection"};
    croix[0].setAttribute('data-wama-nightly-croix', '1');
    return {ok: true};
}"""

_CLIC_DOM_CROIX = """() => {
    const c = document.querySelector('[data-wama-nightly-croix]');
    if (!c) return {ok: false, raison: 'le ✕ a disparu avant le clic DOM'};
    c.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    return {ok: true};
}"""

# Ce qui doit AVOIR DISPARU. Deux surfaces, car un seul des deux nettoyages suffit à laisser
# l'UI dans un état faux : un volet vidé mais une card encore surlignée, c'est la sélection
# fantôme du 2026-08-22 ; une card dé-surlignée mais un volet encore peuplé, ce sont des
# actions qui s'appliqueraient à un élément que l'utilisateur ne voit plus désigné.
_RESTE_SELECTION = """() => {
    const h = document.getElementById('inspectorActions');
    return {boutons: h ? h.querySelectorAll('button, a.btn').length : 0,
            surlignees: document.querySelectorAll('.inspector-selected').length};
}"""


def _clic_de_deselection(page):
    """Ferme la sélection par le ✕ ; renvoie (mode employé, raison de non-mesure).

    Même doctrine à deux étages que `_clic_de_selection`, et pour la même raison mesurée :
    clic RÉEL d'abord (preuve forte), clic DOM en secours quand la file se re-rend sous
    l'outil. Le mode est REMONTÉ dans le détail — on ne fait pas passer la mesure faible
    pour la forte.
    """
    # Le ✕ de l'item n'est PAS rendu par le clic : il l'est par `fillDetail`, à l'arrivée
    # de `/common/detail/<app>/<pk>/`. Le chercher juste après le clic mesure donc la
    # LATENCE de cette requête, pas la présence du ✕ — et transcriber, dont l'adaptateur
    # de détail est le plus lourd, a été le seul déclaré « désélection NON MESURÉE » le
    # 2026-08-28 alors que son ✕ arrive bien (mesuré à 1,8 s). 7ᵉ défaut d'instrument de
    # cette famille. On ATTEND l'apparition, bornée ; l'absence reste un vrai constat.
    try:
        page.wait_for_selector('.wama-info-deselect', state='visible', timeout=4000)
    except Exception:
        pass
    marque = page.evaluate(_MARQUE_CROIX)
    if not marque.get('ok'):
        return None, marque.get('raison')
    try:
        page.locator('[data-wama-nightly-croix]').first.click(timeout=4000)
        return 'clic réel', None
    except Exception as exc:
        secours = page.evaluate(_CLIC_DOM_CROIX)
        if not secours.get('ok'):
            return None, (f"ni clic réel ni clic DOM sur le ✕ : {type(exc).__name__} "
                          f"puis {secours.get('raison')}")
        return 'clic DOM — ✕ jamais « stable »', None


def check_app_inspector_actions(app: str, url_path: str):
    """SÉLECTIONNER une card (puis un lot) remplit-il le volet ACTIONS — et le ✕ le vide-t-il ?

    ANGLE MORT DU NOCTURNE JUSQU'AU 2026-08-27, et il a coûté deux défauts MUETS.
    `<app>.batch_actions` clique les boutons DE LA CARD — il n'emprunte jamais la
    SÉLECTION, or c'est elle seule qui appelle `renderItemActions`/`renderBatchActions`
    (`wama-inspector.js`, `selectItem`/`selectBatch` → `fillActions`). Sont donc passés
    sous les radars :
      * le contrat INVERSÉ de `renderBatchActions` — TypeError au clic sur une card
        mère, dans 4 apps, atteint sur le compte de Fabien (2026-08-26) ;
      * l'imager qui ne déclarait AUCUN des deux rappels : `fillActions` fait
        `if (renderFn)`, donc le volet restait VIDE — sans erreur, sans journal.
    Un volet vide NE PLANTE PAS. Seule une assertion sur son CONTENU le voit :
    c'est tout l'objet de ce scénario. Cf. « ce qui ne plante pas ne se signale pas ».

    PORTÉE DES ÉCRITURES. La mesure elle-même n'est QUE des clics de sélection —
    aucun POST, rien de modifié. Mais le chemin « card MÈRE » n'existe pas sans un
    lot multi-éléments (cf. plus bas), que le compte de test n'a presque jamais :
    ce scénario en monte donc un quand il manque, sous `_garde_de_montage` qui
    retire en sortie CE QU'IL A CRÉÉ et rien d'autre (différence d'ids). Il ne
    touche jamais un objet préexistant, ni le moindre compte réel.

    ⚠ INSTRUMENT — on ne code EN DUR aucun sélecteur de card. Ils diffèrent par app
    (`.anon-card`, `.job-card`, `.imager-card[data-id]`, `.synthesis-card`,
    `.generation-card`, `.wama-card`…) et une union figée dériverait au premier
    portage. On s'appuie sur ce que fait la délégation elle-même : elle remonte par
    `e.target.closest(CARD_SEL)`. Il suffit donc de cliquer N'IMPORTE OÙ dans la
    card, sur un descendant qui n'est ni bouton, ni lien, ni champ, ni aperçu, ni
    zone d'actions — la liste EXACTE que la délégation ignore (`wama-inspector.js`).
    C'est la leçon des 3 défauts d'instrument de `batch_actions` : mesurer le
    contrat, jamais une recopie du contrat.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"

    # Marque une cible cliquable et la renvoie. `portee` vaut 'item' ou 'lot'.
    #   item : un descendant sûr d'un élément portant `data-id` (une card) ;
    #   lot  : un descendant sûr d'un `.batch-group[data-batch-id]` qui n'est DANS
    #          aucune card — sinon la délégation sélectionne l'item et jamais le lot
    #          (elle teste la card AVANT le lot : `wama-inspector.js`).
    # ⚠ La CASE de sélection multiple (`wama-queue-dnd.js`, `BOX = 'wama-select-box'`) est un AUTRE
    # geste : un clic la coche, la file l'annonce, et l'inspecteur ne sélectionne pas la card. Visible
    # au survol depuis le 2026-11-18 (`wama-reveal`), c'était la première feuille venue : le volet
    # restait « VIDE » sur toutes les pages alors qu'un clic sur la card le remplit (6 boutons).
    CIBLE = """(portee) => {
        const IGNORE = 'button, a, input, select, textarea, .wama-card-preview, .wcv3-inputs, .btn-group-actions, .wama-select-box';
        const visible = (e) => { const r = e.getBoundingClientRect();
                                 return r.width > 4 && r.height > 4; };
        document.querySelectorAll('[data-wama-nightly-cible]')
                .forEach(e => e.removeAttribute('data-wama-nightly-cible'));
        // Les cards FILLES d'un lot vivent dans un `.collapse` REPLIÉ (`_queue_entry.html`) :
        // taille nulle, donc injouables, et l'instrument concluait « aucune card en file »
        // sur des apps qui en avaient — 4ᵉ défaut d'instrument de cette famille (mesuré le
        // 2026-08-27 sur converter et describer, juste après le montage du lot). On déplie,
        // ce que fait le chevron de la card mère : on rend la cible atteignable, on ne
        // truque pas ce qui est mesuré (le remplissage du volet reste intact).
        if (portee === 'item') {
            document.querySelectorAll('.batch-group .collapse')
                    .forEach(c => c.classList.add('show'));
        }
        let hotes;
        if (portee === 'item') {
            hotes = Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('[data-id]'))
                .filter(e => e.dataset.id && !e.closest(IGNORE) && !e.matches(IGNORE));
        } else {
            hotes = Array.from((document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('.batch-group[data-batch-id]'))
                .filter(e => e.dataset.batchId);
        }
        // Un clic RÉEL atterrit au CENTRE de l'élément marqué — pas sur l'élément
        // marqué. Un conteneur peut donc être « cliquable » et voir son centre occupé
        // par un enfant que la délégation IGNORE : le clic part, rien ne se passe, et
        // l'instrument accuse l'app. C'est ce qui est arrivé au converter, seule app à
        // écrire son propre emballage `.batch-group` autour de l'en-tête ET du repli
        // des filles (les autres : `.batch-group` EST la card mère) — 6ᵉ défaut
        // d'instrument de cette famille, mesuré le 2026-08-28. On vérifie donc ce que
        // la délégation verra VRAIMENT : `elementFromPoint` au point de clic.
        const atterrit_bien = (c, hote) => {
            const r = c.getBoundingClientRect();
            const x = r.left + r.width / 2, y = r.top + r.height / 2;
            if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return null;  // hors écran
            const dessus = document.elementFromPoint(x, y);
            if (!dessus || dessus.closest(IGNORE)) return false;
            if (portee === 'lot') return !dessus.closest('[data-id]')
                                          && dessus.closest('.batch-group[data-batch-id]') === hote;
            const carte = dessus.closest('[data-id]');
            return !!carte && carte.dataset.id === hote.dataset.id;
        };
        for (const hote of hotes) {
            if (!visible(hote)) continue;
            // Un LOT se sélectionne par l'EN-TÊTE de sa card mère, pas par son emballage : une fois
            // ses filles DÉPLIÉES (le chemin « card » les déplie pour les atteindre), le centre du
            // `.batch-group` tombe hors de l'écran ou sur une fille (mesuré le 2026-11-18 : 958 px de
            // haut, volet « VIDE » sur l'anonymizer et l'enhancer). On vise l'en-tête, amené à l'écran.
            const base = portee === 'lot'
                ? (hote.querySelector(':scope > .batch-group-header, :scope > .wama-card.is-batch') || hote)
                : hote;
            // À l'écran d'abord, pour les DEUX chemins : un centre hors de l'écran rend
            // `atterrit_bien` muet (null, « on tente »), et le clic d'une card haute tombait sur
            // son aperçu, que la délégation ignore (anonymizer, 487 px, 2026-11-18).
            base.scrollIntoView({block: 'center'});
            const candidats = [base, ...base.querySelectorAll('*')];
            for (const c of candidats) {
                if (c.closest(IGNORE) || c.matches(IGNORE)) continue;
                if (portee === 'lot' && c.closest('[data-id]')) continue;
                if (!visible(c)) continue;
                if (c.children.length && c !== base) continue;   // feuille de préférence
                if (atterrit_bien(c, hote) === false) continue;  // null = hors écran, on tente
                c.setAttribute('data-wama-nightly-cible', '1');
                return {ok: true, id: hote.dataset.id || hote.dataset.batchId,
                        tag: c.tagName.toLowerCase()};
            }
        }
        return {ok: false, hotes: hotes.length};
    }"""

    # Ce que le volet contient APRÈS sélection. On compte des boutons, pas des octets :
    # un volet peut porter un titre sans une seule action, et c'est un échec.
    CONTENU = """() => {
        const h = document.getElementById('inspectorActions');
        if (!h) return {absent: true};
        return {absent: false,
                boutons: h.querySelectorAll('button, a.btn').length,
                texte: (h.innerText || '').trim().slice(0, 120)};
    }"""

    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    # ⚠ Le chemin « card MÈRE » EXIGE un lot multi-éléments : `_queue_entry.html` ne pose
    # `.batch-group` QUE si le lot n'est pas unitaire. Or le compte de test n'en possède
    # quasiment aucun (mesuré le 2026-08-27 : 4 lots multi sur les 10 apps, tous comptes
    # confondus). Premier passage sans montage : 3 OK / 7 « file vide » — le chemin qui
    # portait le contrat inversé de `renderBatchActions` restait DONC non mesuré, dans un
    # scénario écrit pour lui. On monte le lot, comme `batch_actions`, et la garde le retire.
    with _garde_de_montage(app, 'inspector_actions') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            erreurs_js = []
            page.on('pageerror', lambda e: erreurs_js.append(str(e)[:160]))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            if page.evaluate(CONTENU).get('absent'):
                raise SkipScenario("pas de volet #inspectorActions sur cette page "
                                   "(app non portée à `_inspector_actions.html`)")

            # ⚠ Un montage qui échoue ne doit PAS emporter la mesure de l'autre chemin :
            # 4 apps ne savent pas grouper (avatarizer, enhancer, imager, transcriber —
            # cf. leurs skips de `batch_actions`), or leur chemin « item » est mesurable et
            # transcriber l'avait déjà validé (card #237 → 4 boutons). On note donc la raison
            # et on continue : deux chemins, deux verdicts.
            monte, raison_lot = False, None
            if not page.evaluate(CIBLE, 'lot').get('ok'):
                try:
                    _monter_un_lot(page, app)
                    # Rechargement : on mesure la file telle que le SERVEUR la rend, pas
                    # l'état laissé par le script d'import.
                    page.goto(url, wait_until='networkidle', timeout=45000)
                    page.wait_for_timeout(1500)
                    monte = True
                except SkipScenario as _exc:
                    raison_lot = str(_exc)

            constats, mesures, deselections = [], 0, 0
            for portee, libelle in (('item', 'card'), ('lot', 'card MÈRE de lot')):
                cible = page.evaluate(CIBLE, portee)
                if not cible.get('ok'):
                    constats.append(
                        f"{libelle} : NON MESURÉ — "
                        + (raison_lot if portee == 'lot' and raison_lot
                           else "aucune en file (rien à sélectionner)"))
                    continue
                mode = _clic_de_selection(page, portee, cible['id'])
                page.wait_for_timeout(700)
                etat = page.evaluate(CONTENU)
                if etat.get('boutons', 0) < 1:
                    # ⚠ Le détail d'échec REMONTE ce qui a déjà été mesuré. Sans ça, un échec sur
                    # le 2ᵉ chemin efface le verdict du 1ᵉʳ et impose une re-mesure de 20 s pour
                    # savoir ce qui marchait — défaut d'instrument constaté le 2026-08-28.
                    return False, (
                        f"sélection d'une {libelle} (#{cible['id']}) : le volet Actions reste "
                        f"VIDE — {'callback absent' if not erreurs_js else 'JS en erreur'} "
                        f"(rappel : `fillActions` fait `if (renderFn)`, un rappel manquant ne "
                        f"lève RIEN ; mode de clic : {mode})"
                        + (f" ; déjà mesuré : {' ; '.join(constats)}" if constats else "")
                        + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))
                trace = (f"{libelle} #{cible['id']} → {etat['boutons']} bouton(s)"
                         + ('' if mode == 'clic réel' else f" [{mode}]"))
                mesures += 1

                # ── seconde moitié du geste 6 : le ✕ referme-t-il la sélection ? ──
                mode_des, pourquoi = _clic_de_deselection(page)
                if mode_des is None:
                    trace += f", désélection NON MESURÉE ({pourquoi})"
                else:
                    page.wait_for_timeout(500)
                    reste = page.evaluate(_RESTE_SELECTION)
                    if reste.get('boutons', 0) or reste.get('surlignees', 0):
                        return False, (
                            f"sélection d'une {libelle} (#{cible['id']}) : le ✕ ne referme pas "
                            f"— {reste.get('boutons')} bouton(s) encore dans le volet Actions et "
                            f"{reste.get('surlignees')} card(s) encore surlignée(s). Une "
                            f"sélection FANTÔME : les actions du volet désignent un élément que "
                            f"l'utilisateur ne voit plus sélectionné (défaut du 2026-08-22)"
                            + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))
                    trace += (", ✕ → volet vidé et surbrillance retirée"
                              + ('' if mode_des == 'clic réel' else f" [{mode_des}]"))
                    deselections += 1
                constats.append(trace)

            if erreurs_js:
                return False, f"volet rempli mais JS en erreur : {' | '.join(erreurs_js)}"
            if not mesures:
                raise SkipScenario("aucun chemin mesurable — " + " ; ".join(constats))
            detail = ("sélection → volet Actions" + (" → ✕" if deselections else "") + " : "
                      + " ; ".join(constats)
                      + (" (lot monté pour l'occasion)" if monte else ""))
            if not deselections:
                # ⚠ Le geste 6 ne vaut PAS couvert si seule sa première moitié a été exercée.
                # Le dire dans le détail, sinon un vert se lira comme le geste entier — c'est
                # exactement le faux vert que `WAMA_VERIFICATION` traque.
                detail += " ⚠ MOITIÉ — désélection non mesurée sur cette app"
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_inspector_actions_scenarios():
    """Enregistre un scénario `<app>.inspector_actions` par app disposant d'un index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.inspector_actions", app=label, stage="ui",
            description=(f"File {label} : SÉLECTIONNER une card puis un lot remplit le volet "
                         f"Actions, et le ✕ le referme (geste 6 entier ; chemin que "
                         f"`batch_actions` n'emprunte pas)"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_inspector_actions(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


def register_settings_scenarios():
    """Enregistre un scénario `<app>.settings` par app disposant d'une page d'index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.settings", app=label, stage="ui",
            description=f"File {label} : le ⚙ d'un élément ouvre une modale de paramètres",
            run=(lambda p=path, a=label: (lambda ctx: check_app_settings(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Volet droit : la DÉSÉLECTION d'un batch ────────────────────────────────────────────
#
# POURQUOI CE SCÉNARIO EXISTE. Le ✕ d'un batch ne désélectionnait RIEN sur 7 pages
# (anonymizer, composer, converter, describer, enhancer, reader, transcriber) : `showBatchInfo`
# proxifiait le clic par le bouton du bandeau (`$(ids.deselect).click()`), or ce bandeau a été
# retiré de ces pages le 2026-07-08 (PROJECT_STATUS §21.3.6). `od` valait null, le clic tombait
# dans le vide, et seule la touche Échap désélectionnait. AUCUNE erreur console : le défaut est
# invisible aux scénarios `<app>.ui`, qui ne mesurent que la santé de la page.
#
# CE QU'IL MESURE, ET SUR QUOI. La BRIQUE, pas les données : le scénario injecte une file
# SYNTHÉTIQUE (un batch, deux cards) dans la page, y câble un `WamaInspector` à lui, exerce le
# geste et retire tout. Il ne dépend donc d'aucun élément en base — il tourne sur une file vide,
# toutes les nuits, sans rien créer ni supprimer. Une variante « cliquer un vrai batch » aurait
# exigé des données de test, donc un scénario qui SKIPPE la plupart des nuits.
#
# La page hôte est celle d'une app RÉELLEMENT touchée, et le scénario VÉRIFIE qu'elle n'a pas
# de bandeau : c'est la condition exacte du défaut. Si un bandeau y réapparaissait, le proxy
# masquerait la régression — le scénario le dit au lieu de passer au vert par accident.

VOLET_GESTE = """(() => {
    const R = {banniere: !!document.getElementById('inspectorBanner')};
    if (!window.WamaInspector || typeof window.WamaInspector.init !== 'function') {
        R.erreur = 'WamaInspector absent de la page'; return R;
    }
    const box = document.createElement('div');
    box.id = 'voletTestQueue';
    box.style.display = 'none';
    // Un TITRE long et une date (identité posée par `_batch_card.html`, 2026-10-21, lot #489) : le
    // numéro et la date doivent rester lisibles hors du titre tronqué.
    box.innerHTML = '<div class="batch-group" data-batch-id="999999">'
        + '<div class="batch-group-header" data-batch-title="Bonneuil_plateforme_partagee_021225.MP3"'
        + ' data-batch-created="26/09/2026 22:57"'
        + ' data-batch-total="2" data-batch-success="1" data-batch-running="0" data-batch-failure="0"></div>'
        + '<div class="synthesis-card" data-id="999001"></div>'
        + '<div class="synthesis-card" data-id="999002"></div>'
        + '</div>';
    document.body.appendChild(box);
    try {
        // keyboardNav:false — l'instance de test ne doit pas laisser d'écouteur clavier
        // au niveau `document` derrière elle (le conteneur, lui, part avec `box.remove()`).
        const insp = window.WamaInspector.init({
            queueContainer: box, cardSelector: '.synthesis-card',
            batchSelector: '.batch-group', keyboardNav: false,
        });
        if (!insp) { R.erreur = 'init() a rendu null'; return R; }
        insp.selectBatch('999999');
        const grp = box.querySelector('.batch-group');
        R.selectionne = grp.classList.contains('inspector-selected');
        R.batch_avant = (insp.state() || {}).batchId;
        const identity = document.querySelector('#inspectorInfo [data-batch-field="identity"]');
        R.identite = identity ? identity.textContent.trim() : null;
        const croix = document.querySelector('#inspectorInfo .wama-info-deselect');
        R.croix = !!croix;
        if (croix) croix.click();
        R.batch_apres = (insp.state() || {}).batchId;
        R.encore_selectionne = grp.classList.contains('inspector-selected');
    } catch (e) {
        R.erreur = String(e && e.message || e);
    } finally {
        box.remove();
    }
    return R;
})()"""


def check_volet_deselection(app: str, url_path: str):
    """Le ✕ d'un batch désélectionne-t-il vraiment ? (ok, detail)."""
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    sessions_before = _session_keys()
    # ⚠ Lecture ORM AVANT sync_playwright (SynchronousOnlyOperation) — même contrainte
    # que le scénario d'import.
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3) "
                           "— la page d'app exige une session")
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()
                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, url)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_timeout(800)
                r = page.evaluate(VOLET_GESTE)
            finally:
                navigateur.close()
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        _drop_new_sessions(sessions_before)

    if r.get('erreur'):
        return False, f"brique inutilisable : {r['erreur']}"
    if not r.get('selectionne'):
        return False, ("`selectBatch` n'a pas surligné le batch synthétique — le contrat de "
                       "sélection a changé (classe `inspector-selected` / `.batch-group`)")
    if not r.get('croix'):
        return False, ("aucun ✕ (`.wama-info-deselect`) dans #inspectorInfo après sélection d'un "
                       "batch : `showBatchInfo` ne rend plus son bouton de fermeture")
    if r.get('encore_selectionne') or r.get('batch_apres') is not None:
        return False, (f"RÉGRESSION : le ✕ du batch ne désélectionne pas (batch "
                       f"{r.get('batch_avant')} → {r.get('batch_apres')}, surbrillance "
                       f"{'toujours là' if r.get('encore_selectionne') else 'retirée'}). "
                       "C'est le défaut du 2026-08-22 : le ✕ proxifiait par le bouton du "
                       "bandeau, absent de cette page.")
    identite = r.get('identite') or ''
    if '#999999' not in identite or '26/09/2026 22:57' not in identite:
        return False, (f"le volet d'un lot ne dit plus son numéro et sa date hors du titre "
                       f"(ligne d'identité : {identite or 'absente'}) — un titre long les "
                       "cachait sous les points de suspension (lot #489, 2026-10-21)")
    banniere = "⚠ un bandeau est réapparu sur cette page — la condition du défaut n'est plus " \
               "reproduite ici" if r.get('banniere') else "sans bandeau (condition du défaut)"
    return True, (f"✕ du batch : sélection {r.get('batch_avant')} → désélection effective, "
                  f"surbrillance retirée ; {banniere}")


# ── Volet droit : DEUX inspecteurs sur la même page ────────────────────────────────────
#
# POURQUOI. `enhancer` (image + audio) et `imager` (image + vidéo) câblent DEUX instances sur
# une seule page, une par domaine. Or les hôtes du volet sont uniques par page (#inspectorInfo,
# #inspectorActions, #media-section… lus par id fixe) : les deux instances écrivaient dans les
# mêmes éléments sans se connaître. Sélectionner dans un domaine puis basculer sur l'autre
# laissait DEUX sélections vivantes — volet peuplé par la première, sa card toujours surlignée
# dans une file devenue invisible (mesuré 2026-08-22, WAMA_VOLETS §4②).
#
# Le scénario reproduit la situation avec deux files SYNTHÉTIQUES : il vaut donc pour toute
# page à instances multiples, présente ou future, sans dépendre des données d'enhancer.

VOLET_DEUX_INSTANCES = """(() => {
    const R = {};
    if (!window.WamaInspector || typeof window.WamaInspector.init !== 'function') {
        R.erreur = 'WamaInspector absent de la page'; return R;
    }
    const boites = ['A', 'B'].map((n, i) => {
        const b = document.createElement('div');
        b.id = 'voletTest' + n;
        b.style.display = 'none';
        b.innerHTML = '<div class="synthesis-card" data-id="99900' + (i + 1) + '"></div>';
        document.body.appendChild(b);
        return b;
    });
    try {
        const insp = boites.map(b => window.WamaInspector.init({
            queueContainer: b, cardSelector: '.synthesis-card', keyboardNav: false,
        }));
        if (!insp[0] || !insp[1]) { R.erreur = 'init() a rendu null'; return R; }
        insp[0].selectItem('999001');
        R.a_seule = insp[0].state().itemId;
        insp[1].selectItem('999002');
        R.a_apres_b = insp[0].state().itemId;
        R.b_apres_b = insp[1].state().itemId;
        R.surbrillances = document.querySelectorAll(
            '#voletTestA .inspector-selected, #voletTestB .inspector-selected').length;
    } catch (e) {
        R.erreur = String(e && e.message || e);
    } finally {
        boites.forEach(b => b.remove());
    }
    return R;
})()"""


def check_volet_instances(app: str, url_path: str):
    """Deux inspecteurs coexistant : le second chasse-t-il la sélection du premier ? (ok, detail)."""
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    sessions_before = _session_keys()
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch()
            try:
                contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
                contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                       'domain': '127.0.0.1', 'path': '/'}])
                page = contexte.new_page()
                resp = page.goto(url, wait_until='networkidle', timeout=45000)
                mauvaise_page = _exiger_la_page(page, resp, url)
                if mauvaise_page:
                    return mauvaise_page
                page.wait_for_timeout(800)
                r = page.evaluate(VOLET_DEUX_INSTANCES)
            finally:
                navigateur.close()
    except Exception as e:
        raise SkipScenario(_motif_skip(e))
    finally:
        _drop_new_sessions(sessions_before)

    if r.get('erreur'):
        return False, f"brique inutilisable : {r['erreur']}"
    if r.get('a_seule') != '999001':
        return False, ("la 1re instance n'a pas sélectionné son élément "
                       f"(itemId={r.get('a_seule')!r}) — contrat de sélection changé")
    if r.get('b_apres_b') != '999002':
        return False, ("la 2e instance n'a pas pris la sélection "
                       f"(itemId={r.get('b_apres_b')!r})")
    if r.get('a_apres_b') is not None or r.get('surbrillances') != 1:
        return False, (f"RÉGRESSION : deux sélections vivantes à la fois — 1re instance "
                       f"itemId={r.get('a_apres_b')!r} après sélection dans la 2e, "
                       f"{r.get('surbrillances')} card(s) surlignée(s) au lieu d'une. "
                       "C'est le défaut du 2026-08-22 sur enhancer/imager : les instances "
                       "partagent les hôtes du volet sans se connaître.")
    return True, ("2 inspecteurs coexistants : la sélection de la 2e chasse celle de la 1re "
                  f"(1 seule card surlignée, itemId {r.get('a_seule')} → None)")


def register_volet_scenarios():
    """Enregistre les scénarios de volet droit (WAMA_VOLETS §4) — ✕ de batch, instances."""
    from wama.common.services.nightly_tests import register

    # Page hôte FIXE et VÉRIFIÉE : le transcriber est l'une des 7 pages mesurées sans bandeau
    # (2026-08-22). La déduire dynamiquement ferait porter le test par une page qui pourrait,
    # elle, avoir un bandeau — donc masquer la régression. Chemin par `reverse` et non écrit
    # en dur : une URL supposée est une source d'aller-retours.
    from django.urls import NoReverseMatch, reverse
    try:
        chemin = reverse('transcriber:index')
    except NoReverseMatch:                                    # pragma: no cover
        return
    register(
        id="common.volet.deselection", app="common", stage="ui",
        description="Volet droit : le ✕ d'un batch désélectionne (brique, file synthétique)",
        run=(lambda p=chemin: (lambda ctx: check_volet_deselection('transcriber', p)))(),
        timeout_s=120, vram_gb=0.0,
    )
    register(
        id="common.volet.instances", app="common", stage="ui",
        description="Volet droit : deux inspecteurs coexistants ne gardent qu'une sélection",
        run=(lambda p=chemin: (lambda ctx: check_volet_instances('transcriber', p)))(),
        timeout_s=120, vram_gb=0.0,
    )


# ── Gestes 17-20 : MANIPULATION DIRECTE de la file (sélection multiple + glisser-déposer) ──


class _ClicPerdu(Exception):
    """La card visée n'existe plus au moment du clic — le rendu serveur l'a remplacée.

    ⚠ EXISTE parce que l'échec était SILENCIEUX : la première version rendait `False` sans
    que l'appelant le lise, donc le clic n'avait pas lieu et le scénario accusait la brique
    (« 0 sélectionnée ») pour un défaut d'INSTRUMENT. Un instrument qui rate doit le DIRE.
    """

    def __init__(self, ident):
        super().__init__(f"la card #{ident} a disparu du DOM avant le clic "
                         "(rendu serveur / polling) — instrument, pas défaut d'app")


def check_app_queue_dnd(app: str, url_path: str):
    """SÉLECTION MULTIPLE et SEUILS DE DÉPÔT — les gestes livrés le 2026-09-04, sans filet.

    POURQUOI CE SCÉNARIO. `wama-queue-dnd.js` est monté GLOBALEMENT (base.html) sur les 13
    files du parc, et **rien** ne le vérifiait : ni la grille d'adoption (elle mesure qu'un
    fichier est inclus, pas qu'il agit), ni les tests Django (`tests_queue_dnd` couvre les
    ENDPOINTS, pas le navigateur). Or c'est du JS, et *un renommage JS ne casse que dans le
    navigateur* — la passe du 2026-09-04 a dû le re-mesurer à la main après un renommage de
    226 occurrences. Ce scénario est ce qui rend ce contrôle rejouable et nocturne.

    ⚠ PORTÉE — AUCUN POST, AUCUNE ÉCRITURE. On mesure la DÉCISION de dépôt (quel geste aurait
    lieu si on lâchait), jamais le dépôt lui-même : un vrai `drop` recomposerait des lots sur
    le compte de test. La moitié SERVEUR (`merge`/`move_to_batch`/`remove_from_batch`/
    `reorder_queue`, dont le refus de fusion entre natures) est couverte par
    `wama.common.tests.tests_queue_dnd` — 14 tests, dont le refus exercé en base. Deux moitiés, deux
    harnais, et chacun dit laquelle il tient.

    CE QUI EST MESURÉ ICI (tout est invisible d'un contrôle statique) :
      * la brique est MONTÉE et la file DÉCLARE ses URLs (`{% queue_dnd_attrs %}` posé) ;
      * clic simple = 1 card ; Ctrl = ajout ; Maj = plage ; Ctrl+A = tout ; Échap = rien ;
      * le SEUIL : tiers médian d'une card → cadre de fusion ; tiers haut/bas → barre
        d'insertion. C'est la règle qui sépare « changer l'appartenance » de « changer
        l'ordre », donc le cœur de l'interaction ;
      * le nettoyage au `dragend` — un marqueur oublié reste à l'écran et fausse le geste
        suivant.

    ⚠ INSTRUMENT — les cards doivent être DANS LE VIEWPORT. `targetUnder()` interroge
    `elementFromPoint`, qui rend `null` hors écran : une card à y=1219 dans une fenêtre de 720
    fait conclure « le seuil ne marche pas » alors que tout va bien. Défaut vécu le 2026-09-04,
    d'où le `scroll_into_view_if_needed` avant chaque mesure de seuil. *Contre-vérifier
    l'instrument avant d'accuser le code.*
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible pour ouvrir une session")

    # Cartes sélectionnables de la file, dans l'ordre visible. On DÉPLIE les lots : leurs
    # filles vivent dans un `.collapse` replié (taille nulle), et la brique les traverse
    # justement — les laisser repliées mesurerait une file plus courte qu'elle n'est.
    PREPARER = """() => {
        const q = """ + PAGE_ROOT_JS + """.querySelector('[data-wama-dnd]');
        if (!q) return { absent: true };
        q.querySelectorAll('.batch-group .collapse').forEach(c => c.classList.add('show'));
        const cards = Array.from(q.querySelectorAll('.wama-card[data-id]')).filter(c =>
            !c.classList.contains('is-batch') &&
            !c.classList.contains('wama-new-item-card') &&
            !c.classList.contains('wama-new-card'));
        return {
            absent: false,
            brique: typeof window.WamaQueueDnd,
            urls: Object.keys(q.dataset).filter(k => k.startsWith('dnd')).sort(),
            cards: cards.length,
            draggables: cards.filter(c => c.draggable).length,
            // ⚠ On rend les IDS, pas un marqueur posé sur le noeud. Quatre apps POLLENT leur
            // file et remplacent la card entiere : un `data-wama-nightly-*` disparait au tour
            // suivant, `query_selector` ne trouve plus rien et le clic n'a JAMAIS lieu --
            // silencieusement. `data-id` est re-rendu a l'identique par le serveur, donc c'est
            // la seule prise stable. (Meme piege que la selection elle-meme, cf. `stateOf`.)
            ids: cards.map(c => c.dataset.id),
        };
    }"""

    SELECTION = "() => Array.from(document.querySelectorAll('.wama-dnd-selected')).length"

    # Clic de sélection AVEC modificateurs. On passe par un vrai `click` Playwright quand
    # c'est possible (le geste réel), sinon par un événement synthétique — même contrat que
    # `_clic_de_selection` du geste 6.
    def _clic(page, ident, **mods):
        """Clique la card `data-id=ident`. Rend le MODE employé, ou lève si rien n'est atteint."""
        sel = f'[data-wama-dnd] .wama-card[data-id="{ident}"]:not(.is-batch)'
        cible = page.query_selector(sel)
        if cible:
            try:
                cible.scroll_into_view_if_needed(timeout=3000)
                touches = [k for k, v in (('Control', mods.get('ctrl')),
                                          ('Shift', mods.get('shift'))) if v]
                cible.click(timeout=4000, modifiers=touches or None, position={'x': 6, 'y': 6})
                return 'clic réel'
            except Exception:
                pass
        # Repli : la card peut être hors écran, masquée par un onglet, ou avoir été REMPLACÉE
        # entre la lecture et le clic (polling). On re-résout au dernier moment, dans la page.
        atteint = page.evaluate(
            """([id, ctrl, shift]) => {
                const el = document.querySelector(
                    '[data-wama-dnd] .wama-card[data-id="' + id + '"]:not(.is-batch)');
                if (!el) return false;
                el.dispatchEvent(new MouseEvent('click',
                    { bubbles: true, cancelable: true, ctrlKey: ctrl, shiftKey: shift }));
                return true;
            }""", [str(ident), bool(mods.get('ctrl')), bool(mods.get('shift'))])
        if not atteint:
            raise _ClicPerdu(ident)
        return 'événement synthétique'

    # ⚠ LE MONTAGE N'EST PAS FACULTATIF. Premier passage sans lui : **16 skips sur 17**, tous
    # « 0 card en file » — un scénario qui ne mesure rien, c'est-à-dire un faux filet. La file
    # du compte de test est vide par construction (il ne travaille pas), et une sélection
    # MULTIPLE demande au moins deux cards. On monte donc un lot quand la file est trop courte,
    # exactement comme `inspector_actions`, et la garde retire en sortie CE QUE CE PASSAGE A
    # CRÉÉ (différence d'ids) — jamais un objet préexistant.
    with _garde_de_montage(app, 'queue_dnd') as _nettoyes:
      with sync_playwright() as p:
          navigateur = p.chromium.launch()
          try:
              contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
              contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                     'domain': '127.0.0.1', 'path': '/'}])
              page = contexte.new_page()
              erreurs_js = []
              page.on('pageerror', lambda e: erreurs_js.append(str(e)[:160]))

              resp = page.goto(url, wait_until='networkidle', timeout=45000)
              mauvaise_page = _exiger_la_page(page, resp, url)
              if mauvaise_page:
                  return mauvaise_page
              page.wait_for_timeout(1200)

              etat = page.evaluate(PREPARER)
              # Trop peu de cards : on en monte, puis on relit la file telle que le SERVEUR la
              # rend (jamais l'état laissé par le script d'import).
              monte, raison_montage = False, None
              if not etat.get('absent') and etat.get('cards', 0) < 2:
                  try:
                      _monter_un_lot(page, app)
                      page.goto(url, wait_until='networkidle', timeout=45000)
                      page.wait_for_timeout(1500)
                      etat = page.evaluate(PREPARER)
                      monte = True
                  except SkipScenario as _exc:
                      raison_montage = str(_exc)
              if etat.get('absent'):
                  raise SkipScenario("aucune file `[data-wama-dnd]` sur cette page — "
                                     "`{% queue_dnd_attrs %}` non posé (app non portée)")
              if etat.get('brique') != 'object':
                  return False, ("`wama-queue-dnd.js` n'est PAS monté (window.WamaQueueDnd "
                                 f"= {etat.get('brique')}) alors que la file le DÉCLARE — "
                                 "toute la manipulation directe est morte sur cette page"
                                 + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))

              manquantes = {'dndReorderUrl', 'dndReorderQueueUrl', 'dndMoveUrl',
                            'dndRemoveUrl', 'dndMergeUrl'} - set(etat.get('urls') or [])
              if manquantes:
                  return False, ("la file ne déclare pas toutes ses routes de manipulation : "
                                 f"{', '.join(sorted(manquantes))} absente(s) — le geste "
                                 "correspondant est désactivé en silence")

              n = etat.get('cards', 0)
              ids = etat.get('ids') or []
              if n < 2:
                  raise SkipScenario(
                      f"{n} card(s) en file après montage — il en faut 2 pour mesurer une "
                      "sélection multiple"
                      + (f" ; montage impossible : {raison_montage}" if raison_montage else ""))
              if etat.get('draggables', 0) != n:
                  return False, (f"{etat['draggables']}/{n} cards sont `draggable` — la brique "
                                 "n'a pas armé toute la file (observateur de mutations ?)")

              constats = []

              # ── 1. Sélection : clic simple, Ctrl, Maj, Ctrl+A, Échap ──────────────────
              _clic(page, ids[0])
              page.wait_for_timeout(250)
              if page.evaluate(SELECTION) != 1:
                  # ⚠ UN ÉCHEC DOIT NOMMER SA CAUSE. « 0 sélectionnée » tout seul oblige à
                  # re-mesurer à la main — exactement ce que le nocturne existe pour éviter.
                  # Et la cause la plus probable n'est PAS le code : c'est l'instrument. Un clic
                  # atterrit au POINT demandé, pas sur l'élément marqué ; s'il y trouve un
                  # descendant que la délégation ignore (bouton, lien, champ, `[data-bs-toggle]`),
                  # le geste part et rien ne se passe. Six défauts de cette famille ont déjà
                  # cette forme — d'où un diagnostic qui tranche instrument vs code.
                  diag = page.evaluate(
                      """(id) => {
                          const el = document.querySelector(
                              '[data-wama-dnd] .wama-card[data-id="' + id + '"]:not(.is-batch)');
                          if (!el) return { absente: true };
                          const b = el.getBoundingClientRect();
                          const sous = document.elementFromPoint(b.left + 6, b.top + 6);
                          const IGNORE = 'button, a, input, select, textarea, label, [data-bs-toggle]';
                          const nom = (e) => e ? (e.tagName + '.' +
                              String(e.className || '').split(' ').filter(Boolean)[0]) : 'NULL';
                          return {
                              sousLePoint: nom(sous),
                              ignore: !!(sous && sous.closest(IGNORE)),
                              memeCard: !!(sous && sous.closest('.wama-card') === el),
                              dansUneFile: !!el.closest('[data-wama-dnd]'),
                              visible: b.width > 4 && b.height > 4,
                              dansViewport: b.top >= 0 && b.bottom <= window.innerHeight,
                              taille: Math.round(b.width) + 'x' + Math.round(b.height),
                          };
                      }""", str(ids[0]))
                  return False, (
                      "clic simple : la card ne devient pas l'unique sélection "
                      f"({page.evaluate(SELECTION)} sélectionnée(s)) — diagnostic : "
                      f"sous le point = {diag.get('sousLePoint')}, "
                      f"ignoré par la délégation = {diag.get('ignore')}, "
                      f"même card = {diag.get('memeCard')}, "
                      f"dans une file = {diag.get('dansUneFile')}, "
                      f"visible = {diag.get('visible')}, viewport = {diag.get('dansViewport')}, "
                      f"{diag.get('taille')} px"
                      + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))
              constats.append("clic simple → 1")

              _clic(page, ids[-1], ctrl=True)
              page.wait_for_timeout(250)
              apres_ctrl = page.evaluate(SELECTION)
              if apres_ctrl != 2:
                  return False, (f"Ctrl+clic : {apres_ctrl} sélectionnée(s) au lieu de 2 — "
                                 "l'ajout à la sélection ne fonctionne pas")
              constats.append("Ctrl+clic → 2")

              if n >= 3:
                  _clic(page, ids[1], shift=True)
                  page.wait_for_timeout(250)
                  plage = page.evaluate(SELECTION)
                  if plage < 2:
                      return False, (f"Maj+clic : {plage} sélectionnée(s) — la plage depuis "
                                     "l'ancre ne fonctionne pas")
                  constats.append(f"Maj+clic → plage de {plage}")

              page.keyboard.press('Control+a')
              page.wait_for_timeout(250)
              tout = page.evaluate(SELECTION)
              if tout != n:
                  return False, (f"Ctrl+A : {tout}/{n} sélectionnées — le raccourci « tout "
                                 "sélectionner » ne couvre pas la file")
              constats.append(f"Ctrl+A → {tout}/{n}")

              page.keyboard.press('Escape')
              page.wait_for_timeout(250)
              if page.evaluate(SELECTION) != 0:
                  return False, "Échap ne relâche pas la sélection (sélection FANTÔME)"
              constats.append("Échap → 0")

              # ── 1 bis. La CASE de sélection (2026-10-16) : cocher AJOUTE, comme Ctrl+clic ──
              # Vrai clic quand c'est possible, sinon événement synthétique (card hors écran,
              # lot replié) — même contrat que `_clic`. La case doit être COCHÉE (aria-checked),
              # pas seulement la classe posée : c'est elle que l'utilisateur lit.
              for ident in (ids[0], ids[-1]):
                  case = page.locator(f'[data-wama-dnd] .wama-card[data-id="{ident}"]:not(.is-batch) '
                                      '.wama-select-box').first
                  try:
                      case.scroll_into_view_if_needed(timeout=3000)
                      case.click(timeout=4000)
                  except Exception:
                      if not page.evaluate(
                              """(id) => { const b = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('[data-wama-dnd] .wama-card[data-id="'
                                     + id + '"]:not(.is-batch) .wama-select-box');
                                     if (!b) return false;
                                     b.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
                                     return true; }""", str(ident)):
                          return False, (f"card #{ident} sans case de sélection — `wama-queue-dnd.js` "
                                         "ne l'a pas posée (bandeau d'identité absent ?)")
                  page.wait_for_timeout(200)
              cochees = page.evaluate(
                  "() => (document.querySelector('.tab-pane[data-domain].active') || document).querySelectorAll('[data-wama-dnd] .wama-select-box[aria-checked=\"true\"]').length")
              if page.evaluate(SELECTION) != 2 or cochees != 2:
                  return False, (f"cocher deux cases : {page.evaluate(SELECTION)} sélectionnée(s), {cochees} "
                                 "case(s) cochée(s) au lieu de 2 — la case doit AJOUTER à la sélection")
              page.keyboard.press('Escape')
              page.wait_for_timeout(250)
              constats.append("deux cases cochées → 2")

              # ── 2. Le SEUIL de dépôt : tiers médian vs tiers haut/bas ─────────────────
              # C'est la règle qui sépare les quatre gestes. On simule un drag depuis la
              # première card vers la dernière, et on lit le RETOUR VISUEL — jamais on ne lâche.
              # A LOCATOR, not a handle: a card re-rendered during the clicks above leaves a
              # handle on a dead node (« Element is not attached to the DOM », reader, 12 and
              # 13/10) — the lesson `check_app_settings` and the preview gesture already hold.
              _derniere = page.locator(
                  f'[data-wama-dnd] .wama-card[data-id="{ids[-1]}"]:not(.is-batch)').first
              if _derniere.count():
                  _derniere.scroll_into_view_if_needed(timeout=3000)
              page.wait_for_timeout(200)
              seuils = page.evaluate(
                  """(paire) => {
                      const q = """ + PAGE_ROOT_JS + """.querySelector('[data-wama-dnd]');
                      const par = (id) => """ + PAGE_ROOT_JS + """.querySelector(
                          '[data-wama-dnd] .wama-card[data-id="' + id + '"]:not(.is-batch)');
                      const src = par(paire[0]);
                      const dst = par(paire[1]);
                      if (!src || !dst) return { ok: false, pourquoi: 'cibles introuvables' };
                      const dt = () => { try { return new DataTransfer(); } catch (e) { return null; } };
                      const env = (el, type, x, y) => el.dispatchEvent(new DragEvent(type, {
                          bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: dt() }));
                      src.dispatchEvent(new MouseEvent('click', { bubbles: true }));
                      env(src, 'dragstart', 0, 0);
                      const b = dst.getBoundingClientRect();
                      if (b.top < 0 || b.bottom > window.innerHeight) {
                          env(src, 'dragend', 0, 0);
                          return { ok: false, pourquoi: 'cible hors viewport (elementFromPoint rendrait null)' };
                      }
                      const x = b.left + b.width / 2;
                      env(q, 'dragover', x, b.top + b.height / 2);
                      const median = { cadre: dst.classList.contains('wama-dnd-over'),
                                       barre: !!document.getElementById('wamaDndMarker') };
                      env(q, 'dragover', x, b.top + 3);
                      const haut = { cadre: dst.classList.contains('wama-dnd-over'),
                                     barre: !!document.getElementById('wamaDndMarker') };
                      env(src, 'dragend', 0, 0);
                      const apres = { barre: !!document.getElementById('wamaDndMarker'),
                                      residus: document.querySelectorAll('.wama-dnd-over,.wama-dnd-refuse').length };
                      return { ok: true, median, haut, apres };
                  }""", [ids[0], ids[-1]])

              if not seuils.get('ok'):
                  constats.append(f"seuils NON MESURÉS ({seuils.get('pourquoi')})")
              else:
                  med, haut, apres = seuils['median'], seuils['haut'], seuils['apres']
                  if not med['cadre'] or med['barre']:
                      return False, ("SEUIL DE DÉPÔT rompu : au tiers MÉDIAN d'une card on doit "
                                     f"voir le cadre de fusion et aucune barre (cadre={med['cadre']}, "
                                     "barre={0}) — déposer SUR une card ne changerait plus "
                                     "l'appartenance".format(med['barre']))
                  if haut['cadre'] or not haut['barre']:
                      return False, ("SEUIL DE DÉPÔT rompu : au tiers HAUT on doit voir la barre "
                                     f"d'insertion et aucun cadre (cadre={haut['cadre']}, "
                                     f"barre={haut['barre']}) — déposer ENTRE deux cards ne "
                                     "changerait plus l'ordre")
                  if apres['barre'] or apres['residus']:
                      return False, (f"le `dragend` ne nettoie pas : barre={apres['barre']}, "
                                     f"{apres['residus']} card(s) encore marquée(s) — le retour "
                                     "visuel ment sur le geste suivant")
                  constats.append("seuils : médian → fusion, haut → ordre, dragend → nettoyé")

              if erreurs_js:
                  return False, f"gestes mesurés mais JS en erreur : {' | '.join(erreurs_js)}"
          except _ClicPerdu as exc:
              # L'instrument n'a pas atteint sa cible : ce n'est PAS un défaut de l'app, et le
              # dire autrement ferait accuser la brique à sa place — c'est exactement ce qui
              # s'est produit le 2026-09-06, avant que `_clic` cesse d'échouer en silence.
              raise SkipScenario(str(exc))
          finally:
              navigateur.close()

    detail = (f"{n} cards — " + " ; ".join(constats)
              + (" (lot monté pour l'occasion)" if monte else "")
              + " ; aucun POST : la moitié serveur est tenue par `tests_queue_dnd`")
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_queue_dnd_scenarios():
    """Enregistre un scénario `<app>.queue_dnd` par app disposant d'un index."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.queue_dnd", app=label, stage="ui",
            description=(f"File {label} : sélection multiple (clic/Ctrl/Maj/Ctrl+A/Échap) et "
                         f"SEUILS de dépôt du glisser-déposer — la moitié navigateur du geste, "
                         f"invisible de tout contrôle statique"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_queue_dnd(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


# ── Geste 18 : RECHERCHE DE FILE et SORTIE DE LOT (livrés le 2026-09-08) ──────────────────
#
# POURQUOI CES DEUX-LÀ, ET POURQUOI MAINTENANT. Les deux gestes livrés le 08/09 tombaient dans
# l'interstice EXACT que la session a documenté : le nocturne `<app>.queue_dnd` ne fait AUCUN
# POST (par conception — il mesure la DÉCISION de dépôt), et `tests_queue_dnd` couvre les
# ENDPOINTS via `reverse()`, donc avec un pk déjà juste. Chacun déclare honnêtement sa moitié,
# et la substitution du pk — le PONT entre les deux — n'était tenue par personne. C'est là que
# le défaut de l'imager a vécu des semaines : `remove_from_batch` répondait 404 sur pk=0 et la
# page se rechargeait, identique, sans un mot.
#
# Ces deux familles ferment la couture : elles POSTENT pour de vrai, sur une file HABITÉE, par
# la voie de LOT (la seule création dont le contrat garantit qu'elle ne démarre rien).
# La famille `duplicate_delete` écrit déjà sur le compte de test : écrire ici n'est pas une
# première, c'est la pratique établie.


_ENTREES_VISIBLES = """(() => {
    const q = """ + PAGE_ROOT_JS + """.querySelector('[data-wama-dnd]');
    if (!q) return null;
    const vis = e => !e.classList.contains('wama-f-hors-filtre');
    // ⚠ DÉFINITION D'ENTRÉE REPRISE DE LA BRIQUE (`wama-queue-dnd.js:entries()`), pas
    // réinventée : elle a TROIS formes, et la troisième est celle qui m'a piégé le 2026-09-09.
    // Le converter ne passe pas par `_queue_entry.html` : ses cards unitaires sont des enfants
    // NUS, sans enrobage `.wama-queue-entry`. Mon compteur les ignorait, et le scénario a donc
    // rapporté « le geste n'a rien changé » sur un dégroupage qui avait parfaitement marché
    // (lots 1→0, filles 2→0, cards 2→2 : le lot AVAIT été dissous en deux cards unitaires).
    // *Une mesure qui ne connaît pas toutes les formes de son objet rend un verdict inverse.*
    const estEntree = e => e.classList.contains('batch-group')
        || e.classList.contains('wama-queue-entry')
        || (e.classList.contains('wama-card') && !e.classList.contains('wama-new-item-card')
            && !e.classList.contains('wama-new-card') && !!e.dataset.id);
    const entrees = Array.from(q.children).filter(estEntree);
    return {
        total: entrees.length,
        visibles: entrees.filter(vis).length,
        contents: entrees.filter(e => e.classList.contains('wama-queue-entry'))
                         .map(e => getComputedStyle(e).display),
    };
})()"""

#: Idem pour la SECONDE file d'une page (imager image/vidéo, enhancer média/audio) — c'est elle
#: qui atteste la PORTÉE de la recherche.
_ENTREES_SECONDE_FILE = """(() => {
    const root = """ + PAGE_ROOT_JS + """;
    const toutes = Array.from(document.querySelectorAll('[data-wama-dnd]'));  /* every pane */
    const q = root === document ? toutes[1] : toutes.find(x => !root.contains(x));
    if (!q) return null;
    const e = Array.from(q.children).filter(x => x.classList.contains('batch-group')
        || x.classList.contains('wama-queue-entry')
        || (x.classList.contains('wama-card') && !!x.dataset.id
            && !x.classList.contains('wama-new-item-card')));
    return {total: e.length,
            visibles: e.filter(x => !x.classList.contains('wama-f-hors-filtre')).length};
})()"""

#: État de file pour le geste de dégroupage : entrées de niveau supérieur, lots, filles.
_ETAT_DE_FILE = """(() => {
    const q = """ + PAGE_ROOT_JS + """.querySelector('[data-wama-dnd]');
    // ⚠ On DIT l'absence de file au lieu de rendre `null` : un appelant qui lit `null` comme
    // « 0 entrée » transforme un défaut d'INSTRUMENT en défaut de CODE. Mesuré le 2026-09-09,
    // premier passage de ce scénario : il a rapporté « 1 → 0 entrée, le geste n'a rien fait »
    // alors que la file n'avait simplement pas été retrouvée après rechargement.
    if (!q) return {absente: true};
    // ⚠ DÉFINITION D'ENTRÉE REPRISE DE LA BRIQUE (`wama-queue-dnd.js:entries()`), pas
    // réinventée : elle a TROIS formes, et la troisième est celle qui m'a piégé le 2026-09-09.
    // Le converter ne passe pas par `_queue_entry.html` : ses cards unitaires sont des enfants
    // NUS, sans enrobage `.wama-queue-entry`. Mon compteur les ignorait, et le scénario a donc
    // rapporté « le geste n'a rien changé » sur un dégroupage qui avait parfaitement marché
    // (lots 1→0, filles 2→0, cards 2→2 : le lot AVAIT été dissous en deux cards unitaires).
    // *Une mesure qui ne connaît pas toutes les formes de son objet rend un verdict inverse.*
    const estEntree = e => e.classList.contains('batch-group')
        || e.classList.contains('wama-queue-entry')
        || (e.classList.contains('wama-card') && !e.classList.contains('wama-new-item-card')
            && !e.classList.contains('wama-new-card') && !!e.dataset.id);
    const entrees = Array.from(q.children).filter(estEntree);
    return {absente: false,
            entrees: entrees.length,
            lots: q.querySelectorAll('.batch-group[data-batch-id]').length,
            filles: q.querySelectorAll('.batch-group .wama-card[data-id]:not(.is-batch)').length,
            cards: q.querySelectorAll('.wama-card[data-id]:not(.is-batch)').length,
            url: location.pathname};
})()"""


#: Les entrées de la 1re file de la page, par leur identité (lot ou card).
_ENTRY_KEYS_JS = """const entryKeys = q => !q ? [] : Array.from(q.children).map(e => {
        if (e.classList.contains('batch-group')) return 'lot:' + e.dataset.batchId;
        const c = e.matches('.wama-card[data-id]') ? e : e.querySelector('.wama-card[data-id]');
        return c && !c.matches('.wama-new-item-card, .wama-new-card') ? 'card:' + c.dataset.id : null;
    }).filter(Boolean).sort();"""
_ENTRY_KEYS = "(() => { " + _ENTRY_KEYS_JS + " return entryKeys(" + PAGE_ROOT_JS + """
    .querySelector('[data-wama-dnd]')); })()"""

#: Ce que la même file montre sous CHAQUE statut du menu (et sous « tous »), lu du serveur sans
#: recharger la page — l'un après l'autre : le choix s'écrit en session.
_ENTRIES_BY_STATUS = "async (tool) => { " + _ENTRY_KEYS_JS + """
    const id = """ + PAGE_ROOT_JS + """.querySelector('[data-wama-dnd]').id;
    const boxes = Array.from(document.querySelector(tool).querySelectorAll('input[type="checkbox"]'));
    const seen = { all: [] };
    for (const status of ['all'].concat(boxes.map(b => b.value))) {
        const html = await (await fetch(location.pathname + '?filter=' + status)).text();
        const doc = new DOMParser().parseFromString(html, 'text/html');
        seen[status] = entryKeys(id ? doc.getElementById(id) : doc.querySelector('[data-wama-dnd]'));
    }
    return seen;
}"""


#: Ce que viseraient « Lancer / Effacer la file » (rien n'est cliqué), à côté de ce qu'on voit.
_NARROWED_GESTURES = "() => { const root = " + PAGE_ROOT_JS + """;
    const q = root.querySelector('[data-wama-dnd]'), bar = root.querySelector('.wama-queue-toolbar');
    const aimed = WamaQueueActions.shownInQueue(bar.querySelector('.wama-queue-actions button'));
    const seen = Array.from(q.querySelectorAll('.wama-card[data-id]:not(.is-batch)'))
        .filter(c => !c.closest('.wama-f-hors-filtre, .wama-binder-hidden')).map(c => c.dataset.id);
    return { name: aimed ? aimed.name : '', ids: aimed ? aimed.ids.slice().sort() : null,
             seen: Array.from(new Set(seen)).sort() };
}"""


def _status_filter_adds_up(page, url: str):
    """Le filtre par STATUT est à choix MULTIPLE (2026-12-25) : deux statuts cochés montrent la réunion
    de ce que chacun montre, la page se recharge UNE fois, à la fermeture du menu, et « Tous les
    statuts » rend la file entière. Rend (défaut ou '', phrase).

    Les deux statuts sont choisis sur ce que chacun montre, pour que le verdict distingue : leur
    réunion laisse une entrée dehors (sinon « tout montrer » passerait), et le second apporte la sienne
    (sinon « ne lire que le premier » passerait). Le choix est gardé en session, et tout autre scénario
    du compte le lirait : il est remis à « tous » quoi qu'il arrive."""
    from itertools import combinations

    tool = f'{_page_scope(page)}.wama-queue-toolbar .wama-status-filter'

    def label():
        return page.locator(f'{tool} .wama-status-label').first.inner_text().strip()

    def choose(status):
        page.locator(f'{tool} input[value="{status}"]').first.check()

    try:
        seen = {key: set(keys) for key, keys in page.evaluate(_ENTRIES_BY_STATUS, tool).items()}
        whole = seen.pop('all')
        first, second = max(combinations(seen, 2), key=lambda two: (
            seen[two[0]] | seen[two[1]] != whole, bool(seen[two[1]] - seen[two[0]]), bool(seen[two[0]])))
        union = seen[first] | seen[second]
        names = ', '.join(page.locator(f'{tool} label:has(input[value="{status}"])').first.text_content().strip()
                          for status in (first, second))
        loads = []
        page.on('framenavigated', lambda frame: loads.append(frame.url) if frame == page.main_frame else None)
        page.locator(f'{tool} .dropdown-toggle').first.click()
        choose(second)
        choose(first)
        page.wait_for_timeout(200)
        if loads or not page.locator(f'{tool} .dropdown-menu').first.is_visible():
            return "cocher un statut recharge la page ou ferme le menu : on ne peut pas en cumuler deux", ''
        if label() != names:
            return f"le bouton du filtre annonce {label()!r} pour « {names} » cochés", ''
        with page.expect_navigation(wait_until='domcontentloaded', timeout=45000):
            page.keyboard.press('Escape')
        page.wait_for_timeout(800)
        both = set(page.evaluate(_ENTRY_KEYS))
        if both != union:
            return (f"« {names} » cochés montrent {len(both)} entrée(s) au lieu de la réunion des deux "
                    f"({len(union)}, sur {len(whole)} en file)"), ''
        if label() != names:
            return f"après rechargement, le bouton du filtre annonce {label()!r} au lieu de « {names} »", ''
        narrowed = page.evaluate(_NARROWED_GESTURES)
        if names not in narrowed['name'] or narrowed['ids'] != narrowed['seen']:
            return (f"sous un filtre de statut, « Lancer / Effacer la file » visent {narrowed['ids']} "
                    f"({narrowed['name'] or 'toute la file'}) quand la page montre {narrowed['seen']}"), ''
        page.locator(f'{tool} .dropdown-toggle').first.click()
        with page.expect_navigation(wait_until='domcontentloaded', timeout=45000):
            page.locator(f'{tool} [data-status-all]').first.click()
        page.wait_for_timeout(800)
        back = set(page.evaluate(_ENTRY_KEYS))
        if back != whole or label() != 'Tous les statuts':
            return f"« Tous les statuts » rend {len(back)} entrée(s) sur {len(whole)}", ''
        told = '' if union != whole else ' (la réunion est la file entière : non distinguée de « tous »)'
        return '', (f"statuts cumulés « {names} » : {len(seen[first])} + {len(seen[second])} → "
                    f"{len(both)} sur {len(whole)}{told}")
    finally:
        page.goto(f'{url}?filter=all', wait_until='domcontentloaded', timeout=45000)


#: Les cards d'une page, dans l'ordre : `adresse#id`, et celles qui sont encore des coquilles.
_CARDS_AND_SHELLS = """() => {
    const key = c => (c.closest('[data-card-url]') || {dataset: {}}).dataset.cardUrl + '#' + c.dataset.id;
    const all = Array.from(document.querySelectorAll('[data-wama-queue] .wama-card[data-id]:not(.is-batch)'));
    return { all: all.map(key), shells: all.filter(c => c.matches('.wama-card-shell')).map(key),
             failed: all.filter(c => c.matches('[data-shell-failed]')).length,
             selected: all.filter(c => c.matches('.inspector-selected')).map(key) };
}"""


#: Un mot que seule une card ENTIÈRE porte (ni son numéro, ni le nom que sa coquille dit) ; '' sinon.
_WORD_OF_A_CARD_ALONE = """() => {
    const loose = Array.from(document.querySelectorAll('.wama-queue-entry > .wama-card[data-id]'))
        .find(c => c.offsetParent !== null);
    if (!loose) return '';
    const elsewhere = document.querySelector('.wama-queue-toolbar').textContent.toLowerCase();
    return (loose.textContent.toLowerCase().match(/[a-zà-ÿ]{5,}/g) || [])
        .find(w => !elsewhere.includes(w) && w !== 'chargement') || '';
}"""


def _progressive_fill_adds_up(page, url: str):
    """Le CHARGEMENT PROGRESSIF (2026-12-25) : une page dont toutes les cards partent en coquilles
    (`?cards=0`) se complète d'elle-même et devient la page entière (`?cards=all`), dans le même ordre.
    Rend (défaut ou '', phrase).

    Les demandes de cards sont RETENUES dans le navigateur pour voir l'état d'avant : un clic sur une
    coquille attend sa card, puis la choisit — au lieu d'ouvrir un volet vide. Puis le serveur en échec :
    la coquille le dit et « Réessayer » amène la card."""
    held, mode, errors = [], {'now': 'hold'}, []

    def on_card(route):
        if mode['now'] == 'hold':
            held.append(route)
        elif mode['now'] == 'fail':
            route.fulfill(status=500, body='')
        else:
            route.continue_()

    def state():
        return page.evaluate(_CARDS_AND_SHELLS)

    def open_shells():
        page.goto(f'{url}?filter=all&cards=0', wait_until='domcontentloaded', timeout=45000)
        page.wait_for_timeout(500)
        return state()

    def wait_filled():
        page.wait_for_function("() => !" + PAGE_ROOT_JS + ".querySelector('.wama-card-shell')", timeout=30000)
        return state()

    def first_shown(inside=''):
        """La première coquille qu'on VOIT — une fille se montre en dépliant son lot, qui n'attend pas."""
        shells = page.locator(f'{_page_scope(page)}[data-wama-queue] .wama-card-shell{inside}')

        def visible():
            return next((shells.nth(i) for i in range(shells.count()) if shells.nth(i).is_visible()), None)
        if visible() is None:
            page.locator(f'{_page_scope(page)}[data-wama-queue] .batch-group [data-bs-toggle="collapse"]').first.click()
            page.wait_for_timeout(600)
        return visible()

    page.goto(f'{url}?filter=all&cards=all', wait_until='domcontentloaded', timeout=45000)
    page.wait_for_timeout(300)
    whole = state()
    if whole['shells']:
        return f"`?cards=all` laisse {len(whole['shells'])} coquille(s)", ''
    addresses = {key.split('#')[0].replace('/0/', '/N/') for key in whole['all']}

    def is_card(address):
        path = re.sub(r'/\d+/', '/N/', address.split('?')[0].split('://', 1)[-1].partition('/')[2])
        return '/' + path in addresses
    page.on('pageerror', lambda e: errors.append(str(e)[:160]))
    page.route(is_card, on_card)
    try:
        before = open_shells()
        if before['all'] != whole['all']:
            return f"la page en coquilles n'a pas les cards de la page entière ({len(before['all'])} / {len(whole['all'])})", ''
        if not before['shells']:
            return '', 'aucune card à différer (toutes en cours)'
        target = first_shown()
        if target is None:
            return "le lot déplié ne montre pas ses coquilles : son repli attend ses cards", ''
        wanted = target.evaluate("c => c.closest('[data-card-url]').dataset.cardUrl + '#' + c.dataset.id")
        target.locator('.wama-card-shell-body').click(position={'x': 120, 'y': 12})
        page.wait_for_timeout(300)
        if state()['selected']:
            return 'une coquille se laisse choisir : le volet lirait une card vide', ''
        mode['now'] = 'pass'
        for route in held:
            route.continue_()
        after = wait_filled()
        page.wait_for_timeout(500)
        after = state()
        if after['all'] != whole['all']:
            return "la file complétée n'est pas la page entière (cards ou ordre)", ''
        if after['selected'] != [wanted]:
            return f"le clic sur la coquille {wanted} n'a pas choisi sa card, une fois venue ({after['selected']})", ''
        mode['now'] = 'fail'
        broken = open_shells()
        if not broken['failed']:
            return "un serveur en échec laisse les coquilles « Chargement… » sans rien dire", ''
        again = first_shown('[data-shell-failed] button')
        mode['now'] = 'pass'
        again.click()
        try:
            wait_filled()               # UN clic reprend toutes les cards en échec
        except Exception:
            return f"« Réessayer » laisse {len(state()['shells'])} coquille(s) sur {len(broken['shells'])}", ''
        # Le menu du clic droit lit la card : il attend, lui aussi, et s'ouvre sur la vraie.
        menu = page.locator('.wama-card-menu .wama-cm-item')
        mode['now'] = 'hold'
        held.clear()
        open_shells()
        first_shown().click(button='right', position={'x': 120, 'y': 12})
        page.wait_for_timeout(400)
        if menu.count() and menu.first.is_visible():
            return "le clic droit ouvre son menu sur une coquille : il décrirait une card vide", ''
        mode['now'] = 'pass'
        for route in held:
            route.continue_()
        wait_filled()
        page.wait_for_timeout(500)
        if not (menu.count() and menu.first.is_visible()):
            return "le clic droit sur une coquille est perdu : aucun menu une fois la card venue", ''
        page.keyboard.press('Escape')
        # La ⚙ d'un LOT préremplit ses réglages de ce que ses filles PARTAGENT : elle les attend.
        gear = page.locator(f'{_page_scope(page)}[data-wama-queue] .batch-group .batch-settings-btn')
        lot_said = ''
        if gear.count() and gear.first.is_visible():
            modal = page.locator('.modal.show')
            mode['now'] = 'hold'
            held.clear()
            open_shells()
            gear.first.click()
            page.wait_for_timeout(700)
            if modal.count():
                return "la ⚙ d'un lot s'ouvre avant que ses cards soient là : réglages lus sur des coquilles", ''
            mode['now'] = 'pass'
            for route in held:
                route.continue_()
            wait_filled()
            try:
                modal.first.wait_for(state='visible', timeout=15000)
            except Exception:
                return "la ⚙ d'un lot cliquée pendant le chargement est perdue : aucune fenêtre ensuite", ''
            lot_said = ', ⚙ du lot attendue'
        # Une recherche tapée AVANT que les cards soient là les trouve quand elles arrivent.
        field = page.locator(f'{_page_scope(page)}.wama-queue-toolbar [data-f-role="recherche"]').first
        word = page.evaluate(_WORD_OF_A_CARD_ALONE)
        found = ''
        if word:
            field.fill(word)
            page.wait_for_timeout(450)
            expected = page.evaluate(_ENTREES_VISIBLES)['visibles']
            mode['now'] = 'hold'
            held.clear()
            open_shells()
            field.fill(word)
            page.wait_for_timeout(450)
            early = page.evaluate(_ENTREES_VISIBLES)['visibles']
            mode['now'] = 'pass'
            for route in held:
                route.continue_()
            wait_filled()
            page.wait_for_timeout(450)
            late = page.evaluate(_ENTREES_VISIBLES)['visibles']
            field.fill('')
            if late != expected:
                return (f"la recherche « {word} » tapée pendant le chargement montre {late} entrée(s), "
                        f"{expected} une fois la page entière"), ''
            found = f", recherche « {word} » : {early} puis {late} entrée(s)"
        if errors:
            return f"erreur de page pendant le chargement progressif : {errors[0]}", ''
        return '', (f"chargement progressif : {len(before['shells'])} coquille(s) sur {len(before['all'])} "
                    f"complétées, clic et clic droit retenus puis rejoués, échec dit et repris{lot_said}{found}")
    finally:
        page.unroute(is_card)
        page.goto(f'{url}?filter=all', wait_until='domcontentloaded', timeout=45000)


def check_app_queue_search(app: str, url_path: str):
    """La RECHERCHE de la barre de file filtre-t-elle vraiment les entrées ? (ok, detail).

    Outil ajouté le 2026-09-08 à la barre GÉNÉRALE (`common/toolbar.py`, profil `file`) : une
    clé au registre, et les douze files l'ont. Aucun scénario ne l'exerçait — et un filtre qui
    ne filtre pas ne plante pas, il montre simplement tout.

    TROIS CONSTATS, dont le dernier est celui qu'aucun test Django ne peut rendre :
      1. un terme introuvable fait disparaître TOUTES les entrées — c'est le sens du filtre, et
         c'est mesurable sans rien savoir du contenu réel de la file ;
      2. effacer les REMONTE toutes, et l'entrée unitaire RETROUVE `display: contents`. Ce
         second point n'est pas un détail : la brique masquait par `style.display` et restaurait
         `''`, ce qui EFFACE la déclaration inline de l'entrée unitaire — la mise en page de la
         file restait cassée jusqu'au rechargement ;
      3. sur une page à DEUX files (imager, enhancer), la seconde reste INTACTE : c'est la
         portée `data-cible-dans="file-suivante"`. Sans elle, chercher dans l'une filtrerait
         l'autre — invisible tant qu'on ne change pas d'onglet.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    with _garde_de_montage(app, 'queue_search') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1600, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise = _exiger_la_page(page, resp, url)
            if mauvaise:
                return mauvaise
            page.wait_for_timeout(1000)

            champ = page.query_selector(f'{_page_scope(page)}.wama-queue-toolbar [data-f-role="recherche"]')
            if not champ:
                return False, ("la barre de file ne porte AUCUN champ de recherche — l'outil "
                               "`recherche` a quitté `PROFILS['file']`, ou la barre n'est plus "
                               "la barre générale")

            # Il faut de quoi chercher. On SÈME par la voie de lot : la seule création dont le
            # contrat garantit qu'elle ne démarre rien (cf. `_monter_un_lot_par_gabarit`).
            avant = page.evaluate(_ENTREES_VISIBLES) or {}
            if avant is None:
                return False, "conteneur de file introuvable — état ILLISIBLE"
            semes = 0
            if (avant.get('total') or 0) < 1:
                try:
                    neufs, _d = _monter_un_lot_par_gabarit(page, app)
                    semes = len(neufs or [])
                except _LotRefuse as exc:
                    raise SkipScenario(f"file vide et le semis de lot a été refusé : {exc}")
                page.goto(url, wait_until='networkidle', timeout=45000)
                page.wait_for_timeout(900)
                champ = page.query_selector(f'{_page_scope(page)}.wama-queue-toolbar [data-f-role="recherche"]')
                avant = page.evaluate(_ENTREES_VISIBLES) or {}
            if (avant.get('total') or 0) < 1:
                raise SkipScenario("aucune entrée en file après semis — rien à filtrer")

            files = len(page.query_selector_all('[data-wama-dnd]'))
            seconde_avant = page.evaluate(_ENTREES_SECONDE_FILE) if files > 1 else None

            champ.fill('zzzintrouvablezzz')
            page.wait_for_timeout(450)
            vide = page.evaluate(_ENTREES_VISIBLES) or {}
            if (vide.get('visibles') or 0) != 0:
                return False, (f"un terme introuvable laisse {vide.get('visibles')} entrée(s) "
                               f"visible(s) sur {vide.get('total')} : le filtre ne filtre pas")

            if seconde_avant:
                seconde_apres = page.evaluate(_ENTREES_SECONDE_FILE) or {}
                if seconde_apres.get('visibles') != seconde_avant.get('visibles'):
                    return False, (f"chercher dans la 1re file a filtré la SECONDE "
                                   f"({seconde_avant.get('visibles')} → "
                                   f"{seconde_apres.get('visibles')} visibles) : la portée "
                                   f"`data-cible-dans` ne borne plus la recherche")

            narrowed = page.evaluate(_NARROWED_GESTURES)
            if narrowed['ids'] != [] or 'recherche' not in narrowed['name']:
                return False, (f"une recherche qui masque tout laisse « Lancer / Effacer la file » viser "
                               f"{narrowed['name'] or 'toute la file'}")

            champ.fill('')
            page.wait_for_timeout(450)
            apres = page.evaluate(_ENTREES_VISIBLES) or {}
            if (apres.get('visibles') or 0) != (avant.get('total') or 0):
                return False, (f"après effacement, {apres.get('visibles')} entrée(s) visible(s) "
                               f"pour {avant.get('total')} attendue(s) — le filtre ne se "
                               f"relâche pas complètement")
            perdus = [d for d in (apres.get('contents') or []) if d != 'contents']
            if perdus:
                return False, (f"une entrée unitaire a PERDU son `display: contents` (devenu "
                               f"{perdus[0]!r}) : le filtre a écrit dans son attribut `style` "
                               f"au lieu de poser une classe — la mise en page de la file est "
                               f"cassée jusqu'au rechargement")

            detail = (f"recherche câblée sur {files} file(s) ; {avant.get('total')} entrée(s) "
                      f"→ 0 sur un terme introuvable → {apres.get('visibles')} après "
                      f"effacement ; `display:contents` préservé")
            if seconde_avant:
                detail += (f" ; 2e file INTACTE ({seconde_avant.get('visibles')} visible(s)) — "
                           f"la portée tient")
            if semes:
                detail += f" ; {semes} élément(s) semés par la voie de lot"
            wrong, added = _status_filter_adds_up(page, url)
            if wrong:
                return False, wrong
            detail += f" ; {added}"
            wrong, added = _progressive_fill_adds_up(page, url)
            if wrong:
                return False, wrong
            detail += f" ; {added}"
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de test nettoyé(s)"
    return True, detail


def check_app_batch_extract(app: str, url_path: str):
    """Sortir un élément d'un lot rend-il DEUX entrées de file ? (ok, detail).

    ⚠⚠ CE SCÉNARIO EXISTE À CAUSE D'UN DÉFAUT QUI A VÉCU DES SEMAINES. Signalé par Fabien le
    2026-09-08 : « pour un batch de 2 éléments, si j'essaie de sortir 1 élément, on devrait
    retrouver 2 cards unitaires. Et là rien ne change. » La vue était SAINE ; le front postait
    `pk=0`, parce que sa substitution était ancrée en FIN d'URL et que l'imager porte son pk au
    MILIEU. 404, puis `location.reload()` : écran identique, aucun message.

    NI LE NOCTURNE NI LES TESTS DJANGO NE POUVAIENT LE VOIR, et c'est le vrai enseignement :
    `queue_dnd` ne POSTE pas (par conception), `tests_queue_dnd` appelle les endpoints par
    `reverse()`, donc avec un pk déjà juste. Le pont entre les deux n'était tenu par personne.
    Ce scénario EST ce pont : il part d'un vrai clic et va jusqu'à la base.

    Il passe par le MENU CONTEXTUEL (livré le 08/09), surface où « Sortir du lot » vit pour une
    card seule — il couvre donc les deux livraisons du même geste.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    with _garde_de_montage(app, 'batch_extract') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1600, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            posts = []
            page.on('response', lambda r: (posts.append((r.status, r.url.split('?')[0]))
                                           if r.request.method == 'POST' else None))
            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise = _exiger_la_page(page, resp, url)
            if mauvaise:
                return mauvaise
            page.wait_for_timeout(900)

            if not page.query_selector('[data-wama-dnd][data-dnd-remove-url]'):
                raise SkipScenario("la file ne déclare pas `data-dnd-remove-url` — le geste "
                                   "« sortir du lot » n'a pas de route ici")

            # SEMER un lot de ≥ 2 filles : c'est la situation même du défaut signalé.
            try:
                neufs, _d = _monter_un_lot_par_gabarit(page, app)
            except _LotRefuse as exc:
                raise SkipScenario(f"semis de lot refusé, rien à dégrouper : {exc}")
            page.goto(url, wait_until='networkidle', timeout=45000)
            page.wait_for_timeout(1100)

            avant = page.evaluate(_ETAT_DE_FILE) or {'absente': True}
            if avant.get('absente'):
                return False, ("aucun conteneur `[data-wama-dnd]` après le semis — état de file "
                               "ILLISIBLE, on ne conclut pas sur le geste")
            if (avant.get('filles') or 0) < 2:
                raise SkipScenario(f"le semis n'a pas produit de lot à ≥ 2 filles "
                                   f"({avant.get('filles')} fille(s)) — rien à sortir")

            # Les filles vivent dans un `.collapse` REPLIÉ (convention Solitaire) : on déplie,
            # sinon `click` viserait un élément de taille nulle.
            page.evaluate("""() => document.querySelectorAll('.batch-group .collapse')
                                     .forEach(c => c.classList.add('show'))""")
            page.wait_for_timeout(300)
            fille = page.query_selector(f'{_page_scope(page)}.batch-group .wama-card[data-id]:not(.is-batch)')
            if not fille:
                return False, "aucune card fille atteignable après dépliage"
            fille.scroll_into_view_if_needed()
            fille.click(button='right')
            page.wait_for_timeout(450)

            entree = None
            for b in page.query_selector_all('.wama-card-menu .wama-cm-item'):
                if 'Sortir du lot' in (b.inner_text() or ''):
                    entree = b
                    break
            if entree is None:
                offert = [b.inner_text().strip()
                          for b in page.query_selector_all('.wama-card-menu .wama-cm-item')]
                return False, (f"le menu contextuel d'une fille de lot n'offre pas « Sortir du "
                               f"lot » — offert : {offert}")
            # Le geste RECHARGE (le serveur seul sait recomposer la file) — APRÈS la réponse du
            # POST. Il FAUT attendre cette navigation : `wait_for_load_state` rendait la main tout
            # de suite (la page est déjà chargée), et l'évaluation tombait dans le rechargement dès
            # que le POST dépassait ~1 s — « Execution context was destroyed », mesuré le
            # 2026-09-24 (POST à +0,1 s, rechargement à +1,9 s). Même race que `_clic_puis_
            # rechargement` plus bas ; pas de second clic ici : l'entrée de menu disparaît au premier.
            try:
                with page.expect_navigation(wait_until='load', timeout=30000):
                    entree.click()
            except Exception:
                pass            # pas de navigation (refus dit à l'écran) : le constat ci-dessous tranche
            page.wait_for_load_state('networkidle', timeout=30000)
            page.wait_for_timeout(1200)

            apres = page.evaluate(_ETAT_DE_FILE) or {'absente': True}
            if apres.get('absente'):
                return False, (f"après « Sortir du lot », plus aucun conteneur de file dans la "
                               f"page (url={page.url}) — état ILLISIBLE, pas un verdict sur le "
                               f"geste")
            echecs = [f"{s} {u}" for s, u in posts if s >= 400]
            if echecs:
                return False, (f"la sortie de lot a produit une requête en ÉCHEC : "
                               f"{' | '.join(echecs[:2])} — c'est le défaut du 2026-09-08 "
                               f"(pk non substitué) ou sa récidive")
            if (apres.get('entrees') or 0) <= (avant.get('entrees') or 0):
                return False, (f"« Sortir du lot » n'a RIEN changé : {avant.get('entrees')} → "
                               f"{apres.get('entrees')} entrée(s) de file "
                               f"(lots {avant.get('lots')}→{apres.get('lots')}, "
                               f"filles {avant.get('filles')}→{apres.get('filles')}, "
                               f"cards {avant.get('cards')}→{apres.get('cards')}). C'est le "
                               f"symptôme signalé le 2026-09-08 (« le batch reste un batch de "
                               f"2 éléments »)")
            detail = (f"lot semé à {avant.get('filles')} filles → « Sortir du lot » par le menu "
                      f"contextuel → {avant.get('entrees')} → {apres.get('entrees')} entrée(s) "
                      f"de file ; {len(posts)} POST, aucun en échec ; "
                      f"{len(neufs or [])} élément(s) semés")
        finally:
            navigateur.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de test nettoyé(s)"
    return True, detail


def register_queue_search_scenarios():
    """Un scénario `<app>.queue_search` par app d'index — déduit des URLs, comme ses sœurs."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.queue_search", app=label, stage="ui",
            description=(f"File {label} : la RECHERCHE de la barre filtre les entrées, se "
                         f"relâche, préserve `display:contents`, et ne déborde pas sur une "
                         f"seconde file ; une page en coquilles se complète d'elle-même"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_queue_search(a, p)))(),
            timeout_s=180, vram_gb=0.0,
        )


def register_batch_extract_scenarios():
    """Un scénario `<app>.batch_extract` par app d'index — le PONT front↔serveur du geste."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.batch_extract", app=label, stage="ui",
            description=(f"File {label} : sortir une fille de son lot par le menu contextuel "
                         f"rend DEUX entrées — le geste POSTÉ, du clic jusqu'à la base"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_batch_extract(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )


# ── Geste 17 : ANNULER / RÉTABLIR (brique commune `wama-history.js`) ───────────────────────


def check_history_studio(url_path: str = '/studio/'):
    """Le geste ENTIER d'annulation, sur le consommateur qui l'exerce sans rien écrire.

    POURQUOI LE STUDIO ET PAS LE TRANSCRIBER. Les deux consomment `wama-history.js`, mais la
    page de correction AUTO-ENREGISTRE (`markDirty` → `save('draft')` après 800 ms) : y jouer
    une annulation écrirait en base sur une transcription réelle. Le studio, lui, ne persiste
    qu'en `localStorage` tant qu'aucun pipeline n'est sauvegardé — le geste complet y est donc
    jouable **sans une seule écriture serveur**. C'est le même arbitrage que le geste 14, qui
    passe par la voie de lot parce qu'elle sépare « Ajouter » de « Démarrer ».

    CE QUI EST MESURÉ — les deux moitiés, et elles ne se déduisent pas l'une de l'autre :
      1. le CÂBLAGE du consommateur : ajouter des nœuds active le bouton, annuler les retire,
         rétablir les rend, Ctrl+Z fait de même ; et « Vider le canvas » compte pour UN cran
         donc redevient annulable (c'est le couple `commit()` + `silence()`, et la garde de
         ré-entrance qui empêche les N suppressions d'empiler N crans) ;
      2. la SÉMANTIQUE de la brique elle-même, exercée sur un modèle JETABLE créé dans la page
         (plafond, abandon de la branche « rétablir », `silence` qui n'enregistre rien, et le
         recalage de la référence après lui). Aucun effet sur le canvas.

    ⚠ La moitié 1 sans la moitié 2 laisserait passer une brique juste mal câblée ; la moitié 2
    sans la 1 laisserait passer un câblage absent — `fillActions`-style, le défaut MUET que ce
    harnais existe pour attraper.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key('studio')
    if not jeton:
        raise SkipScenario("aucun compte de test disponible pour ouvrir une session")

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            erreurs_js = []
            page.on('pageerror', lambda e: erreurs_js.append(str(e)[:160]))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1500)

            socle = page.evaluate(
                """() => ({
                    brique: typeof window.WamaHistory,
                    undo: document.querySelectorAll('.studio-undo').length,
                    redo: document.querySelectorAll('.studio-redo').length,
                    desactives: Array.from(document.querySelectorAll('.studio-undo,.studio-redo'))
                                     .every(b => b.disabled),
                    palette: document.querySelectorAll('.studio-pal-item').length,
                })""")

            if socle.get('brique') != 'object':
                return False, ("`wama-history.js` n'est pas monté sur le studio "
                               f"(window.WamaHistory = {socle.get('brique')}) — l'annulation "
                               "est morte"
                               + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))
            if not socle.get('undo') or not socle.get('redo'):
                return False, (f"boutons absents : {socle.get('undo')} undo / "
                               f"{socle.get('redo')} redo — le geste n'a pas de surface")
            if not socle.get('desactives'):
                return False, ("les boutons d'annulation sont ACTIFS à l'ouverture, sur une "
                               "pile vide — ils promettent une action qui ne viendra pas")
            if not socle.get('palette'):
                raise SkipScenario("palette d'apps vide (catalogue indisponible) — rien à "
                                   "ajouter au canvas, le geste n'est pas jouable")

            constats = []

            # ── 1. Le câblage : ajouter, annuler, rétablir ────────────────────────────
            def etat():
                return page.evaluate(
                    """() => ({
                        noeuds: document.querySelectorAll('.studio-node').length,
                        undo: !document.querySelector('.studio-undo').disabled,
                        redo: !document.querySelector('.studio-redo').disabled,
                    })""")

            # Un nœud s'ajoute au GLISSER-DÉPOSER, plus au clic (2026-10-07, ROUTE §10.6 5.4) :
            # un clic ne ferait plus rien, et le geste tomberait en SKIP « palette inopérante »
            # sans que rien ne soit cassé. `[draggable]` exclut les pipelines, qui s'ouvrent au
            # clic. Positions distinctes : des nœuds empilés ne se distinguent plus à l'œil.
            items = page.locator('.studio-pal-item[draggable="true"]')
            canvas = page.locator('#studioCanvas')
            for i in range(min(3, items.count())):
                items.nth(i).drag_to(canvas, target_position={'x': 120 + i * 220, 'y': 140},
                                     timeout=4000)
                page.wait_for_timeout(300)
            apres_ajouts = etat()
            if apres_ajouts['noeuds'] < 2:
                raise SkipScenario(f"{apres_ajouts['noeuds']} nœud(s) ajouté(s) — il en faut 2 "
                                   "pour mesurer une annulation (palette inopérante ?)")
            if not apres_ajouts['undo']:
                return False, (f"{apres_ajouts['noeuds']} nœuds ajoutés mais le bouton Annuler "
                               "reste DÉSACTIVÉ — l'entonnoir `persistDraft` n'appelle pas "
                               "`history.commit()`, donc rien n'est enregistré")
            constats.append(f"{apres_ajouts['noeuds']} nœuds → Annuler actif")

            page.click('.studio-undo', timeout=4000)
            page.wait_for_timeout(400)
            apres_undo = etat()
            if apres_undo['noeuds'] != apres_ajouts['noeuds'] - 1:
                return False, (f"annuler : {apres_undo['noeuds']} nœuds au lieu de "
                               f"{apres_ajouts['noeuds'] - 1} — un cran d'annulation ne "
                               "correspond pas à une mutation (entonnoir mal placé ?)")
            if not apres_undo['redo']:
                return False, "annuler n'active pas Rétablir — la branche redo est perdue"
            constats.append(f"annuler → {apres_undo['noeuds']} nœuds, Rétablir actif")

            page.click('.studio-redo', timeout=4000)
            page.wait_for_timeout(400)
            if etat()['noeuds'] != apres_ajouts['noeuds']:
                return False, "rétablir ne rend pas le nœud annulé"
            constats.append("rétablir → état restauré")

            # ── 2. Ctrl+Z / Ctrl+Maj+Z ────────────────────────────────────────────────
            page.keyboard.press('Control+z')
            page.wait_for_timeout(400)
            if etat()['noeuds'] != apres_ajouts['noeuds'] - 1:
                return False, "Ctrl+Z n'annule pas (raccourci non branché, `shortcuts: false` ?)"
            page.keyboard.press('Control+Shift+z')
            page.wait_for_timeout(400)
            if etat()['noeuds'] != apres_ajouts['noeuds']:
                return False, "Ctrl+Maj+Z ne rétablit pas"
            constats.append("Ctrl+Z / Ctrl+Maj+Z opérants")

            # ── 3. « Vider le canvas » = UN cran, donc ANNULABLE ──────────────────────
            avant_vidage = etat()['noeuds']
            page.click('#studioClear', timeout=4000)
            page.wait_for_timeout(500)
            if etat()['noeuds'] != 0:
                return False, "« Vider le canvas » ne vide pas"
            page.click('.studio-undo', timeout=4000)
            page.wait_for_timeout(500)
            rendu = etat()['noeuds']
            if rendu != avant_vidage:
                return False, (
                    f"annuler après « Vider le canvas » rend {rendu} nœud(s) au lieu de "
                    f"{avant_vidage} — le vidage n'a pas compté pour UN cran. Soit `silence()` "
                    "ne couvre pas les suppressions (chacune empile son cran), soit `commit()` "
                    "n'a pas enregistré l'état d'avant")
            constats.append(f"vider ({avant_vidage} nœuds) → annuler → {rendu} rendus, en UN cran")

            # ── 4. La SÉMANTIQUE de la brique, sur un modèle jetable ──────────────────
            # Aucun effet sur le canvas : on crée notre propre historique. C'est ce qui
            # distingue « le studio est bien câblé » de « la brique est juste ».
            semantique = page.evaluate(
                """() => {
                    let modele = { v: 0 };
                    const h = window.WamaHistory.create({
                        snapshot: () => JSON.parse(JSON.stringify(modele)),
                        restore: (s) => { modele = s; },
                        undoSelector: '.zz-none', redoSelector: '.zz-none',
                        shortcuts: false, burstWindow: 0, max: 3,
                    });
                    const r = {};
                    for (let i = 1; i <= 5; i++) { h.push(); modele = { v: i }; }
                    r.plafond = h.depth().undo;                       // attendu 3 (max)
                    h.undo(); r.redoOuvert = h.canRedo();             // attendu true
                    h.push(); r.redoFerme = h.canRedo();              // attendu false
                    const avant = h.depth().undo;
                    h.silence(() => { modele = { v: 99 }; });
                    r.silenceSansCran = h.depth().undo === avant;     // attendu true
                    modele = { v: 100 }; h.commit(); h.undo();
                    r.referenceApresSilence = modele.v;               // attendu 99
                    return r;
                }""")
            attendus = {'plafond': 3, 'redoOuvert': True, 'redoFerme': False,
                        'silenceSansCran': True, 'referenceApresSilence': 99}
            ecarts = [f"{k}={semantique.get(k)} (attendu {v})"
                      for k, v in attendus.items() if semantique.get(k) != v]
            if ecarts:
                return False, ("le câblage du studio est bon mais la BRIQUE dérive : "
                               + " ; ".join(ecarts))
            constats.append("brique : plafond, abandon du redo, `silence`, référence recalée")

            # On repart d'un canvas propre — le brouillon vit en localStorage du contexte,
            # jeté avec lui, mais un scénario ne laisse pas d'état derrière lui par principe.
            page.evaluate("() => { try { localStorage.removeItem('wama_studio_draft'); } "
                          "catch (e) {} }")

            if erreurs_js:
                return False, f"geste mesuré mais JS en erreur : {' | '.join(erreurs_js)}"
        finally:
            navigateur.close()

    return True, ("annuler/rétablir — " + " ; ".join(constats)
                  + " ; aucune écriture serveur (le studio ne persiste qu'en localStorage "
                    "tant qu'aucun pipeline n'est sauvegardé)")


def register_history_scenarios():
    """Enregistre le geste 17 — un seul scénario, sur le consommateur JOUABLE sans écrire.

    ⚠ PAS de déclinaison par app, et c'est voulu : `wama-history.js` n'a que DEUX
    consommateurs (page de correction du transcriber, canvas du studio), pas une surface
    par app. Le décliner sur `discoverable_apps()` produirait 15 skips permanents — le bruit
    exact que ce harnais évite ailleurs en ne déclarant que ce qui existe.
    """
    from wama.common.services.nightly_tests import register

    register(
        id="common.history.studio", app="common", stage="ui",
        description=("Annuler/rétablir (geste 17) : câblage du studio (ajouter, annuler, "
                     "rétablir, Ctrl+Z, vider en UN cran) ET sémantique de la brique commune "
                     "sur un modèle jetable — sans une seule écriture serveur"),
        run=lambda ctx: check_history_studio(),
        timeout_s=180, vram_gb=0.0,
    )


# ── Gestes 8, 9, 10, 12 : DÉMARRER → PROGRESSER → RÉUSSIR → TÉLÉCHARGER ────────────────────


def _vram_declaree(app: str) -> float:
    """L'app mobilise-t-elle le GPU ? Lu au ROUTAGE CELERY — jamais une liste d'apps en dur.

    `settings.CELERY_TASK_ROUTES` envoie `wama.converter.tasks.*` sur la file `default` et
    **toutes les autres apps de traitement** sur `gpu`. C'est la déclaration la plus directe de
    ce qu'on cherche : non pas « cette app a des modèles », mais « son traitement occupe le
    worker GPU ». Le catalogue (`AIModel.source`) dit la même chose de son côté — le converter
    n'y a aucun modèle, les onze autres en déclarent : deux déclarations indépendantes qui
    concordent, ce qui est la meilleure garantie qu'on ne choisit rien ici.

    ⚠ POURQUOI PAS LE CATALOGUE, qui donnait pourtant le montant exact (3 Go, 38 Go…) : il
    demande une requête, et l'enregistrement des scénarios a lieu à l'IMPORT du module —
    Django lève alors `RuntimeWarning: Accessing the database during app initialization`.
    Une garde de sécurité ne doit pas dépendre de l'état de la base au moment où elle se pose.

    ⚠⚠ `inf` ET NON UN MONTANT INVENTÉ. On ne connaît pas ici la VRAM réelle, et un chiffre
    plausible (« 8 Go ») donnerait à `--max-vram` une granularité MENSONGÈRE : un plafond à 10
    admettrait l'imager, qui en demande 38. `inf` dit la vérité — montant inconnu, donc aucun
    plafond fini ne l'admet — et c'est la doctrine déjà écrite du dépôt : *une VRAM inconnue
    n'est jamais gratuite*. `--with-gpu` les libère tous ; affiner viendra du catalogue le jour
    où le GPU rouvrira, et ce sera un geste conscient.

    ⚠ Précisé le 2026-10-14 : la route dit où la card COMMENCE. Depuis que chaque process se
    joue sur sa file (`task_skeleton.queue_of`), le post-traitement IA du converter passe sur
    la file `gpu` — ce scénario n'en demande pas (aucune option posée, `ai_postprocess_requested`
    faux) : sa conversion reste sur `default`, sans GPU.
    """
    routes = getattr(settings, 'CELERY_TASK_ROUTES', None) or {}
    for motif, conf in routes.items():
        if motif.startswith(f'wama.{app}.') and (conf or {}).get('queue') == 'gpu':
            return float('inf')
    return 0.0


def check_app_processing(app: str, url_path: str):
    """Un élément déposé se DÉMARRE, PROGRESSE, RÉUSSIT, et son résultat se TÉLÉCHARGE.

    Les gestes 8, 9, 10 et 12 du catalogue d'un coup — ils ne se séparent pas : on ne peut pas
    mesurer une progression sans avoir démarré, ni un téléchargement sans avoir réussi. C'est
    la première fois que le harnais va jusqu'au RÉSULTAT sur une app de file.

    ⚠ CE SCÉNARIO EXÉCUTE UN VRAI TRAITEMENT. Sa VRAM est donc DÉCLARÉE (`_vram_declaree`,
    lue au catalogue) et le mode par défaut du runner l'ÉCARTE partout où l'app mobilise un
    modèle. Seul le converter (aucun modèle au catalogue, tâches routées sur la file `default`)
    le joue chaque nuit — c'est l'issue n°1 que `WAMA_VERIFICATION §4` prévoit depuis le 22/08,
    et le patron de toute la famille « avec traitement ».

    ⚠⚠ Le POST de démarrage part du NAVIGATEUR, donc de gunicorn (WSL2) : il atteint le bon
    Redis. Un `.delay()` lancé depuis `venv_win` irait sur l'AUTRE Redis du poste et la tâche
    ne serait jamais consommée (piège mesuré le 02/09) — raison de plus pour que ce scénario
    clique au lieu d'appeler.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible pour ouvrir une session")

    CARTE = """(id) => {
        const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch)');
        if (!c) return null;
        const barre = c.querySelector('.wama-progress-fill, .progress-bar');
        return {
            statut: c.dataset.status || '',
            largeur: barre ? (barre.style.width || '') : '',
            action: (c.querySelector('.wama-cycle-btn') || {}).dataset
                    ? c.querySelector('.wama-cycle-btn').dataset.cycleAction : '',
            telechargement: (() => {
                const a = c.querySelector('a[href*="/download/"], a[download]');
                return a ? a.getAttribute('href') : '';
            })(),
        };
    }"""

    with _garde_de_montage(app, 'processing') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            erreurs_js = []
            page.on('pageerror', lambda e: erreurs_js.append(str(e)[:160]))
            # Requêtes en échec : sans elles, « la visionneuse ne s'ouvre pas » ne dit pas
            # POURQUOI, et le diagnostic est à refaire à la main — ce que le nocturne existe
            # pour éviter.
            echecs_xhr = []
            page.on('response', lambda r: (
                echecs_xhr.append(f"{r.status} {r.url.split('?')[0]}")
                if r.status >= 400 and r.request.resource_type in ('xhr', 'fetch') else None))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            IDS = IDS_CARDS_JS
            avant = set(page.evaluate(IDS))

            # Un élément NEUF, à nous : on ne démarre JAMAIS un élément préexistant du compte
            # (ce serait consommer des ressources sur le travail de quelqu'un d'autre).
            exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'
            champ = page.query_selector(f'{_page_scope(page)}[data-wama-nic] input[type=file]:not({exclus})')
            if not champ:
                raise SkipScenario("aucun champ d'import au contrat de la card commune — "
                                   "impossible de créer un élément à démarrer")
            temoin = _fichier_temoin(champ.get_attribute('accept') or '')
            try:
                champ.set_input_files(str(temoin))
                _add_after_deposit(page, champ)
                page.wait_for_timeout(5000)
            finally:
                try:
                    temoin.unlink()
                except OSError:
                    pass
            neufs = [i for i in page.evaluate(IDS) if i not in avant]
            if not neufs:
                raise SkipScenario("le dépôt n'a créé aucun élément "
                                   "(cause à chercher dans `<app>.import`)")
            ident = neufs[0]

            etat = page.evaluate(CARTE, ident)
            if not etat:
                raise SkipScenario(f"card #{ident} introuvable après dépôt")
            if etat['statut'] in ('RUNNING', 'SUCCESS'):
                raise SkipScenario(
                    f"l'élément déposé est déjà « {etat['statut']} » — cette app traite AU "
                    "DÉPÔT, il n'y a pas de geste « démarrer » distinct à mesurer (geste 7)")

            # ── Geste 8 : DÉMARRER ────────────────────────────────────────────────────
            bouton = page.query_selector(
                f'.wama-card[data-id="{ident}"] .wama-cycle-btn[data-cycle-action="start"]')
            if not bouton:
                raise SkipScenario(
                    f"card #{ident} sans bouton de cycle au contrat commun "
                    "(`.wama-cycle-btn[data-cycle-action=start]`, `_cycle_button.html`)")
            bouton.scroll_into_view_if_needed(timeout=3000)
            bouton.click(timeout=8000)

            # ── Gestes 9 et 10 : le bouton passe à ⏹, la progression AVANCE ───────────
            vues, statuts, largeurs = [], set(), set()
            fin, arret = None, time.time() + 150
            while time.time() < arret:
                page.wait_for_timeout(2000)
                try:
                    e = page.evaluate(CARTE, ident)
                except Exception:
                    # Un rechargement peut survenir en cours de sondage — le transcriber recharge
                    # la page au SUCCESS (2026-11-06 : « Execution context was destroyed » à
                    # chaque passage, traitement réussi). Même tolérance que le sondage du lot
                    # (`check_app_batch_processing`) : laisser la page revenir, puis relire.
                    try:
                        page.wait_for_load_state('networkidle', timeout=15000)
                    except Exception:
                        pass
                    continue
                if not e:
                    break
                statuts.add(e['statut'])
                if e['largeur']:
                    largeurs.add(e['largeur'])
                vues.append(e['action'])
                if e['statut'] in ('SUCCESS', 'FAILURE'):
                    fin = e
                    break

            if fin is None:
                return False, (
                    f"élément #{ident} démarré : aucun état final en 150 s "
                    f"(statuts vus : {sorted(statuts) or '—'}). Soit la tâche n'est pas "
                    "consommée (worker de la file absent), soit elle n'aboutit pas — dans "
                    "les deux cas l'utilisateur voit une card qui ne finit jamais"
                    + (f" ; {' | '.join(erreurs_js)}" if erreurs_js else ""))
            if fin['statut'] == 'FAILURE':
                return False, (f"élément #{ident} : le traitement ÉCHOUE "
                               f"(statuts vus : {sorted(statuts)}) — la chaîne de production "
                               "de cette app est cassée sur une entrée témoin minimale")

            constats = [f"démarré → {sorted(statuts - {'PENDING'})} → SUCCESS"]
            if 'stop' in vues:
                constats.append("bouton passé à ⏹ pendant le traitement")
            else:
                constats.append("⚠ ⏹ non observé (traitement trop bref pour l'échantillonnage)")
            if len(largeurs) > 1:
                constats.append(f"progression vue à {len(largeurs)} valeurs distinctes")
            elif largeurs:
                constats.append(f"⚠ progression figée à {largeurs.pop()}")
            if fin['action'] == 'restart':
                constats.append("bouton repassé à ↻ (relance offerte)")

            # ── Geste 12 : TÉLÉCHARGER le résultat ────────────────────────────────────
            if not fin.get('telechargement'):
                constats.append("⚠ aucun lien de téléchargement dans la card après succès")
            else:
                lien = fin['telechargement']
                from wama.common.utils.source_ingest import is_remote
                if not is_remote(lien):
                    lien = f"{BASE_URL.rstrip('/')}{lien}"
                r = page.request.get(lien)
                taille = len(r.body() or b'')
                if r.status != 200:
                    return False, (f"élément #{ident} en SUCCESS mais le téléchargement "
                                   f"répond {r.status} — le résultat est annoncé et "
                                   "inatteignable")
                if taille == 0:
                    return False, (f"élément #{ident} : le téléchargement répond 200 mais "
                                   "rend 0 octet — un fichier vide est un faux succès")
                constats.append(f"téléchargement 200, {taille} octets")

            # ── Geste 11 : APERÇU du résultat (clic → visionneuse) ────────────────────
            # ⚠ On re-cherche la card : le polling l'a REMPLACÉE depuis le début du scénario
            # (même piège que la sélection du drag&drop — un nœud gardé en main est périmé).
            apercu = page.query_selector(
                f'.wama-card[data-id="{ident}"] .wama-card-preview[data-preview-url]')
            if not apercu:
                constats.append("⚠ aucun aperçu au contrat commun `.wama-card-preview"
                                "[data-preview-url]` dans la card")
            else:
                # ⚠ L'aperçu est rendu VIDE puis monté en asynchrone (l'afficheur de faces de
                # la card, `WamaMediaPreview.mountCardFaces`, va chercher `unified_preview`). Un div
                # de hauteur nulle n'est pas cliquable : sans cette attente, Playwright échoue
                # et l'app se fait accuser de ne pas ouvrir sa visionneuse. Deux défauts
                # DIFFÉRENTS — « l'aperçu ne se remplit jamais » et « le clic n'ouvre rien » —
                # méritent deux messages, sinon le diagnostic est à refaire à la main.
                try:
                    page.wait_for_function(
                        """(id) => {
                            const e = document.querySelector(
                                '.wama-card[data-id="' + id + '"] .wama-card-preview');
                            if (!e) return false;
                            const r = e.getBoundingClientRect();
                            return r.height > 4 && r.width > 4;
                        }""", arg=str(ident), timeout=15000)
                except Exception:
                    constats.append("⚠ aperçu JAMAIS HYDRATÉ (reste vide et de hauteur nulle) "
                                    "— l'afficheur de faces n'a rien rendu ; le geste 11 n'est "
                                    "pas atteignable, mais ce n'est pas la visionneuse qui est "
                                    "en cause")
                    apercu = None
            if apercu:
                try:
                    # ⚠⚠ LOCATOR, jamais l'ElementHandle capturé plus haut — TROISIÈME fois que
                    # cette leçon revient dans la session, et `check_app_settings` la documente
                    # déjà : « un handle pointe sur un nœud PRÉCIS, or les cards sont remplacées
                    # au changement de statut (nœud détaché → clic qui expire) ». Ici la card
                    # vient JUSTEMENT de passer à SUCCESS, donc d'être re-rendue : le handle
                    # obtenu avant la boucle d'attente désigne un nœud mort.
                    # Mesuré le 2026-09-07 : le même double-clic ÉCHOUE par handle et RÉUSSIT
                    # par locator, sur la même page, à la même seconde. Le geste 11 n'a jamais
                    # été en défaut — c'était l'instrument, et il a fallu le mesurer au
                    # navigateur pour le savoir.
                    loc = page.locator(
                        f'.wama-card[data-id="{ident}"] .wama-card-preview[data-preview-url]'
                    ).first
                    loc.scroll_into_view_if_needed(timeout=3000)
                    # Sonde POSÉE AVANT le clic : elle dit si la délégation a été atteinte.
                    page.evaluate(
                        """(id) => {
                            window.__sondeApercu = { expand: 0, showModal: typeof window.showPreviewModal };
                            const e = document.querySelector(
                                '.wama-card[data-id="' + id + '"] .wama-card-preview');
                            if (e) e.addEventListener('wama:card-expand',
                                () => { window.__sondeApercu.expand++; });
                        }""", str(ident))
                    loc.dblclick(timeout=6000)      # le geste déclaré (media-preview.js)
                    # ⚠ DEUX issues LÉGITIMES au contrat, et n'en exiger qu'une accusait le
                    # converter à tort : l'overlay commun, OU la modale propre à l'app quand
                    # elle intercepte `wama:card-expand` (transcriber). On mesure le
                    # GESTE — « une visionneuse s'ouvre » — pas une implémentation.
                    # ⚠ 20 s, et ce n'est pas de la marge gratuite. À 6 s, l'attente expirait
                    # alors que la visionneuse s'ouvrait BEL ET BIEN : la sonde posée dans la
                    # branche d'échec comptait « 1 modale visible » une fraction de seconde
                    # plus tard. La modale n'est pas dans le gabarit — `media-preview.js` la
                    # CONSTRUIT à la volée après avoir fetché l'aperçu puis chargé le média,
                    # ce qui est plus lent qu'un simple toggle Bootstrap. Un seuil trop court
                    # transforme une lenteur en panne, et c'est ce qui a fait porter à cette
                    # app, trois runs durant, un « geste 11 en défaut » qui n'existait pas.
                    page.wait_for_selector('#wamaMediaPreviewModal.show, .modal.show',
                                           timeout=20000)
                    # ⚠ Apostrophe BANNIE de cette chaîne JS. La version d'avant écrivait
                    # `'modale propre à l'app'` : après les échappements Python, le moteur JS
                    # recevait une chaîne mal fermée et levait une SyntaxError — capturée par le
                    # `except` d'à côté, donc rapportée comme « le geste 11 est en défaut »
                    # ALORS QUE LA VISIONNEUSE ÉTAIT OUVERTE. Trois exécutions ont accusé l'app
                    # d'un défaut qui était une coquille d'échappement dans la sonde.
                    quelle = page.evaluate(
                        '() => document.querySelector("#wamaMediaPreviewModal.show")'
                        ' ? "overlay commun" : "modale propre a cette app"')
                    constats.append(f"double-clic sur l'aperçu → visionneuse ({quelle})")
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(400)
                except Exception:
                    # ⚠⚠ CONSTAT, PAS ÉCHEC — et c'est un arbitrage, pas une facilité.
                    # Mesuré le 2026-09-06 sur le converter : l'aperçu est hydraté et visible,
                    # la requête d'aperçu répond, aucune erreur JS n'est levée, et le
                    # double-clic n'ouvre RIEN. Le geste 11 est donc bel et bien en défaut
                    # QUELQUE PART — mais je n'ai pas su départager l'app de l'instrument
                    # (Playwright peut atterrir sur un enfant hydraté qui avale l'événement).
                    #
                    # Faire ÉCHOUER le scénario entier là-dessus rendrait rouges les gestes
                    # 8/9/12, qui sont mesurés et solides : on perdrait leur surveillance
                    # pour un point non élucidé. L'inverse — taire le constat — serait le faux
                    # vert que ce harnais combat. Donc : le geste reste NOMMÉ à chaque
                    # passage, dans le verdict, et `WAMA_VERIFICATION` le compte comme DÛ.
                    sonde = page.evaluate(
                        "() => Object.assign({ modales: document.querySelectorAll('.modal').length,"
                        " visibles: document.querySelectorAll('.modal.show').length },"
                        " window.__sondeApercu || {})")
                    constats.append(
                        f"⚠ GESTE 11 EN DÉFAUT — double-clic sur l'aperçu : aucune visionneuse "
                        f"[sonde : wama:card-expand émis {sonde.get('expand')} fois, "
                        f"showPreviewModal={sonde.get('showModal')}, "
                        f"{sonde.get('modales')} modale(s) dont {sonde.get('visibles')} visible(s)]"
                        + (f" ; requête(s) en échec : {' | '.join(echecs_xhr[-3:])}"
                           if echecs_xhr else " ; aucune requête en échec")
                        + (f" ; JS : {' | '.join(erreurs_js)}" if erreurs_js else
                           " ; aucune erreur JS — cause NON ÉLUCIDÉE (app ou instrument)"))

            if erreurs_js:
                return False, f"chaîne mesurée mais JS en erreur : {' | '.join(erreurs_js)}"
        finally:
            navigateur.close()

    detail = "; ".join(constats)
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_processing_scenarios():
    """Un scénario `<app>.processing` par app — la VRAM déclarée décide s'il est JOUÉ.

    Le scénario est ÉCRIT et ENREGISTRÉ pour les 17 apps (doctrine « on prépare tout »,
    Fabien 06/09) ; le mode par défaut du runner n'en joue que ceux à `vram_gb = 0`. Le jour
    où le GPU rouvrira, `--with-gpu` (ou `--max-vram N`, progressivement) les libère sans
    qu'une ligne soit à écrire.
    """
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        vram = _vram_declaree(label)
        register(
            id=f"{key}.processing", app=label, stage="output",
            description=(f"File {label} : démarrer un élément → progression → SUCCESS → "
                         f"télécharger le résultat (gestes 8/9/10/12)"
                         + (" ⚠ TRAITEMENT GPU (tâches routées sur la file `gpu`) — écarté "
                            "sans --with-gpu" if vram else
                            " — CPU (tâches routées hors GPU)")),
            run=(lambda p=path, a=label: (lambda ctx: check_app_processing(a, p)))(),
            timeout_s=300, vram_gb=vram,
        )


# ── Gestes 13 et 10 : DÉMARRER TOUT / TÉLÉCHARGER TOUT, et la PROGRESSION qui avance ───────


def check_app_batch_processing(app: str, url_path: str):
    """Un LOT se démarre en entier, sa progression AVANCE, et son ZIP se télécharge.

    Deux gestes d'un coup, et ils vont ensemble pour une raison de MESURE, pas de commodité :

      * geste 13 — « Démarrer tout » puis « Télécharger tout » sur la card mère (contrat
        commun `_batch_card.html` : `.batch-start-btn[data-batch-id]`) ;
      * geste 10 — **la progression qui avance**. `<app>.processing` ne pouvait en mesurer que
        la moitié : une conversion témoin dure 0,2 s, donc une seule valeur (100 %) est
        échantillonnée. Un lot, lui, franchit des PALIERS (0 → 50 → 100 avec deux éléments) —
        c'est la seule surface où l'avancement est observable sans fabriquer une entrée
        artificiellement lourde. *On ne mesure pas un mouvement en le regardant une fois.*

    ⚠ Même régime GPU que `<app>.processing` : la VRAM est dérivée du routage Celery, donc ce
    scénario n'est JOUÉ que sur les apps hors file `gpu`. Écrit partout, joué où c'est sûr.
    """
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import sync_playwright

    url = f"{BASE_URL.rstrip('/')}{url_path}"
    jeton = _test_session_key(app)
    if not jeton:
        raise SkipScenario("aucun compte de test disponible pour ouvrir une session")

    # État agrégé du lot, lu sur la card mère (contrat `_batch_card.html`).
    #
    # ⚠⚠ ON VISE LE LOT DE *NOS* IDS, jamais « le premier de la page ». La v1 lisait
    # `(document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card.is-batch')` : elle mesurait donc n'importe quel lot
    # préexistant du compte. Mesuré le 2026-09-07 — le verdict annonçait « 2 éléments en ÉCHEC,
    # la chaîne de production est cassée » pendant que le journal du worker écrivait « Image
    # convertie ✓ Terminé » pour les deux. *Un scénario qui accuse l'app d'un défaut qui est le
    # sien fait chercher au mauvais endroit* — c'est le pire service qu'un harnais puisse rendre.
    LOT = """(ids) => {
        // On remonte de NOS cards vers leur groupe de lot ; la card mère en est la première.
        let groupe = null;
        for (const id of ids) {
            const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id="' + id + '"]');
            if (c && c.closest('.batch-group')) { groupe = c.closest('.batch-group'); break; }
        }
        if (!groupe) return null;
        const m = groupe.querySelector('.wama-card.is-batch');
        if (!m) return null;
        const barre = m.querySelector('.wama-progress-fill');
        // Le ZIP de la card MÈRE (`[data-batch-zip]`, visible) — jamais le premier lien de
        // téléchargement du groupe : c'était celui d'une FILLE dès que le ZIP manquait, et le
        // verdict disait « NON-ZIP » d'un .txt (mesuré le 2026-09-24 sur describer_01).
        const zip = m.querySelector('[data-batch-zip]:not([hidden]) a[href*="download"]');
        return {
            total: parseInt(m.dataset.batchTotal || '0', 10),
            succes: parseInt(m.dataset.batchSuccess || '0', 10),
            enCours: parseInt(m.dataset.batchRunning || '0', 10),
            echecs: parseInt(m.dataset.batchFailure || '0', 10),
            largeur: barre ? (barre.style.width || '') : '',
            zip: zip ? zip.getAttribute('href') : '',
        };
    }"""

    with _garde_de_montage(app, 'batch_processing') as _nettoyes:
      with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(viewport={'width': 1500, 'height': 1000})
            contexte.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': jeton,
                                   'domain': '127.0.0.1', 'path': '/'}])
            page = contexte.new_page()
            erreurs_js = []
            page.on('pageerror', lambda e: erreurs_js.append(str(e)[:160]))

            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            mauvaise_page = _exiger_la_page(page, resp, url)
            if mauvaise_page:
                return mauvaise_page
            page.wait_for_timeout(1200)

            # Un lot NEUF, à nous. On ne démarre jamais un lot préexistant du compte.
            #
            # ⚠ DÉPÔT DIRECT de deux fichiers, et non `_monter_un_lot` : sa seconde voie passe
            # par le GABARIT de lot publié par l'app, dont la ligne d'exemple est une URL
            # FICTIVE (`https://example.com/…`). Les apps qui RÉSOLVENT la source à la création
            # créent alors deux éléments voués à l'échec, et le scénario conclut « la chaîne de
            # production est cassée » sur un défaut d'instrument. Le dépôt ordinaire, lui, est
            # exactement ce que `<app>.processing` valide déjà.
            #
            # Une app SANS ENTRÉE (`takes_no_input`, 2026-12-26) n'a aucun fichier à déposer : son lot
            # EST le tableur de réglages qu'elle publie, et sa ligne d'exemple ne désigne aucune source
            # — la réserve ci-dessus ne la concerne pas.
            IDS = IDS_CARDS_JS
            avant_ids = set(page.evaluate(IDS))
            from wama.common.app_registry import APP_CATALOG, takes_no_input
            if takes_no_input(APP_CATALOG.get(app) or {}):
                _monter_par_la_voie_de_lot(page, "l'app n'a pas d'entrée à déposer", app)
            else:
                exclus = '[id*="atch"], [id*="elody"], [id*="eference"], [id*="voice"], [id*="avatar"]'
                champ = page.query_selector(f'{_page_scope(page)}[data-wama-nic] input[type=file]:not({exclus})')
                if not champ:
                    raise SkipScenario("aucun champ d'import au contrat de la card commune — "
                                       "impossible de monter un lot")
                # A single-file field takes no multi-drop: Playwright REFUSES to set two files on it
                # (« Non-multiple file input can only accept single file »), which was reported as an
                # error of the app (composer, writer_01, 2026-10-12). Same verdict as the one below.
                if champ.get_attribute('multiple') is None:
                    raise SkipScenario("le champ d'import n'accepte qu'un fichier — cette app n'offre "
                                       "pas le multi-dépôt, il n'y a pas de lot à démarrer")
                temoins = [_fichier_temoin(champ.get_attribute('accept') or '') for _ in range(2)]
                try:
                    champ.set_input_files([str(x) for x in temoins])
                    _add_after_deposit(page, champ)
                    page.wait_for_timeout(6000)
                finally:
                    for x in temoins:
                        try:
                            x.unlink()
                        except OSError:
                            pass
            page.goto(url, wait_until='networkidle', timeout=45000)
            page.wait_for_timeout(1500)
            # Les ids que CE passage a créés — la seule prise qui distingue notre lot des lots
            # préexistants du compte (cf. le bloc ⚠⚠ de `LOT`).
            ids_lot = [i for i in page.evaluate(IDS) if i not in avant_ids]
            if len(ids_lot) < 2:
                raise SkipScenario(
                    f"{len(ids_lot)} élément(s) créé(s) par un dépôt de 2 fichiers — cette app "
                    "n'accepte pas le multi-dépôt, il n'y a pas de lot à démarrer")

            lot = page.evaluate(LOT, ids_lot)
            if not lot or lot['total'] < 2:
                raise SkipScenario(
                    "aucune card mère de lot multi-éléments après montage — cette app ne "
                    "groupe pas les dépôts (voir ses skips de `batch_actions`)")
            if lot['succes'] >= lot['total']:
                raise SkipScenario(f"le lot monté est déjà terminé ({lot['succes']}/"
                                   f"{lot['total']}) — cette app traite AU DÉPÔT, il n'y a pas "
                                   "de « Démarrer tout » distinct à mesurer")

            # ── Geste 13, première moitié : DÉMARRER TOUT ─────────────────────────────
            bouton = page.query_selector('.batch-start-btn[data-batch-start-url]')
            if not bouton:
                raise SkipScenario(
                    "card mère sans `.batch-start-btn[data-batch-start-url]` — l'app n'a pas "
                    "opté pour les actions de lot communes (`actions_communes`)")
            bouton.scroll_into_view_if_needed(timeout=3000)
            bouton.click(timeout=8000)
            # ⚠ « Démarrer tout » RECHARGE la page — c'est le contrat de `queue-actions.js`
            # (`groupAction` : un lot touche N cards, leurs compteurs et sa card mère, seul un
            # rechargement rend cet état correctement). Sonder pendant la navigation lève
            # « Execution context was destroyed » et fait passer un contrat tenu pour une
            # panne. On attend donc que la page soit revenue avant de mesurer.
            try:
                page.wait_for_load_state('networkidle', timeout=20000)
            except Exception:
                pass
            page.wait_for_timeout(800)

            # ── Geste 10 : la progression FRANCHIT DES PALIERS ────────────────────────
            paliers, fin, arret = [], None, time.time() + 180
            while time.time() < arret:
                page.wait_for_timeout(1500)
                try:
                    e = page.evaluate(LOT, ids_lot)
                except Exception:
                    # Un rechargement peut survenir en cours de sondage (suite d'action de
                    # lot) : on laisse la page revenir plutôt que de conclure.
                    try:
                        page.wait_for_load_state('networkidle', timeout=15000)
                    except Exception:
                        pass
                    continue
                if not e:
                    break
                if e['largeur'] and (not paliers or paliers[-1] != e['largeur']):
                    paliers.append(e['largeur'])
                if e['succes'] + e['echecs'] >= e['total']:
                    fin = e
                    break

            if fin is None:
                return False, (
                    f"« Démarrer tout » sur un lot de {lot['total']} : aucun état final en "
                    f"180 s (paliers vus : {paliers or '—'}) — soit les tâches ne sont pas "
                    "consommées, soit le lot n'aboutit pas")
            if fin['echecs']:
                # ⚠ UN COMPTE N'EST PAS UN DIAGNOSTIC. La première version s'arrêtait à
                # « N éléments en ÉCHEC », ce qui obligeait à aller lire le journal du worker
                # — exactement le travail manuel que ce harnais existe pour supprimer. On
                # remonte le message d'erreur porté par les cards elles-mêmes.
                motifs = page.evaluate(
                    """(ids) => {
                        const out = [];
                        for (const id of ids) {
                            const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id="' + id + '"]');
                            if (!c || (c.dataset.status || '') !== 'FAILURE') continue;
                            const e = c.querySelector('.text-danger, .error-message, [class*="error"]');
                            out.push('#' + id + ' : '
                                     + (e ? e.textContent.trim().slice(0, 120) : 'sans message'));
                        }
                        return out;
                    }""", ids_lot)
                return False, (f"lot de {fin['total']} : {fin['echecs']} élément(s) en ÉCHEC "
                               "sur une entrée témoin minimale — "
                               + (" ; ".join(motifs) if motifs
                                  else "aucun message d'erreur porté par les cards"))

            constats = [f"« Démarrer tout » → {fin['succes']}/{fin['total']} réussis"]
            if len(paliers) > 1:
                constats.append(f"progression AVANCE : {' → '.join(paliers)}")
            else:
                # On le DIT plutôt que de compter le geste 10 couvert : un lot trop rapide ne
                # prouve pas que la barre bouge, il prouve seulement qu'on ne l'a pas vue bouger.
                constats.append(f"⚠ progression non échantillonnée ({paliers or 'aucune valeur'})"
                                " — lot trop rapide, le geste 10 reste à moitié ici")

            # ── Geste 13, seconde moitié : TÉLÉCHARGER TOUT (ZIP) ─────────────────────
            if not fin.get('zip'):
                constats.append("⚠ aucun lien de téléchargement de lot après succès")
            else:
                lien = fin['zip']
                from wama.common.utils.source_ingest import is_remote
                if not is_remote(lien):
                    lien = f"{BASE_URL.rstrip('/')}{lien}"
                r = page.request.get(lien)
                octets = r.body() or b''
                if r.status != 200:
                    return False, (f"lot terminé mais « Télécharger tout » répond {r.status} "
                                   "— le résultat de lot est annoncé et inatteignable")
                if len(octets) == 0:
                    return False, ("« Télécharger tout » répond 200 mais rend 0 octet — "
                                   "un ZIP vide est un faux succès")
                # Un ZIP commence par `PK` : le vérifier évite de compter une page d'erreur
                # HTML de 200 octets pour une archive.
                nature = 'ZIP' if octets[:2] == b'PK' else f"NON-ZIP ({octets[:16]!r})"
                if not octets[:2] == b'PK':
                    return False, (f"« Télécharger tout » rend 200 et {len(octets)} octets, "
                                   f"mais ce n'est pas une archive : {nature}")
                constats.append(f"« Télécharger tout » → {nature}, {len(octets)} octets")

            if erreurs_js:
                return False, f"chaîne de lot mesurée mais JS en erreur : {' | '.join(erreurs_js)}"
        finally:
            navigateur.close()

    detail = " ; ".join(constats)
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_batch_processing_scenarios():
    """Un scénario `<app>.batch_processing` par app — même régime GPU que `.processing`."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        vram = _vram_declaree(label)
        register(
            id=f"{key}.batch_processing", app=label, stage="output",
            description=(f"Lot {label} : « Démarrer tout » → progression qui avance → "
                         f"« Télécharger tout » (ZIP) — gestes 13 et 10"
                         + (" ⚠ TRAITEMENT GPU, écarté sans --with-gpu" if vram
                            else " — CPU (tâches routées hors GPU)")),
            run=(lambda p=path, a=label: (lambda ctx: check_app_batch_processing(a, p)))(),
            timeout_s=360, vram_gb=vram,
        )


def _start_on_a_dead_process(app: str, item_id) -> str:
    """Put element `item_id` in the state a worker crash leaves: RUNNING, its task STARTED by a
    process that no longer exists. The worker name is FICTITIOUS (`wama-smoke@<host>`): no live
    worker answers for it, so the page's own reconciliation at load cannot settle it — only the
    death of THAT process, proved by the restarted worker, may. Returns the worker name."""
    import socket
    import subprocess
    import uuid

    from celery import current_app
    from wama.common.utils.preview_registry import PreviewRegistry
    model = _element_model(app)
    gone = subprocess.Popen(['true'])
    gone.wait()                                   # a pid that WAS alive and is gone
    node = f"wama-smoke@{socket.gethostname()}"
    task_id = f"wama-smoke-{uuid.uuid4()}"
    current_app.backend.store_result(task_id, {'pid': gone.pid, 'hostname': node}, 'STARTED')
    model.objects.filter(pk=item_id).update(status='RUNNING', task_id=task_id)
    return node


def check_app_worker_death(app: str, url_path: str):
    """A worker dies during a task: does the card turn to a relaunchable failure WITHOUT the
    page being reloaded? (ok, detail) — demande de Fabien, 2026-09-24.

    The element is mounted by the ordinary deposit, put in the state a crash leaves (RUNNING,
    task STARTED by a dead process), and the page is opened; then the restarted worker's gesture
    runs (`process_control.reconcile_dead_worker_tasks`, the brick `worker_ready` calls). A
    marker in `window` must survive: a reload erases it. Nothing is started, no GPU is used."""
    from wama.common.services.nightly_tests import SkipScenario
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    from wama.common.utils.preview_registry import PreviewRegistry
    if _element_model(app) is None:
        raise SkipScenario("aucun modèle d'élément déclaré (PreviewRegistry) — rien à mettre en cours")
    url = f"{BASE_URL.rstrip('/')}{url_path}"
    token = _test_session_key(app)
    if not token:
        raise SkipScenario("aucun compte de test disponible (wama_nightly_test / wama_ui_smoke_v3)")

    card_state = """(id) => {
        const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id="' + id + '"]:not(.is-batch)');
        return c ? (c.dataset.status || '') : null;
    }"""
    detail = ''
    with _garde_de_montage(app, 'worker_death') as _nettoyes:
      with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': token,
                                  'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page()
            resp = page.goto(url, wait_until='networkidle', timeout=45000)
            wrong_page = _exiger_la_page(page, resp, url)
            if wrong_page:
                return wrong_page
            page.wait_for_timeout(1200)
            before = set(page.evaluate(IDS_CARDS_JS))
            _monter_un_lot(page, app, n=2)
            page.goto(url, wait_until='networkidle', timeout=45000)
            new_ids = [i for i in page.evaluate(IDS_CARDS_JS) if i not in before]
            if not new_ids:
                raise SkipScenario("aucun élément créé par le montage — rien à mettre en cours")
            ident = new_ids[0]

            node = _in_plain_thread(_start_on_a_dead_process, app, ident)
            page.goto(url, wait_until='networkidle', timeout=45000)
            page.wait_for_timeout(1500)
            if page.evaluate(card_state, ident) != 'RUNNING':
                return False, (f"élément #{ident} mis en cours en base, mais sa card dit "
                               f"« {page.evaluate(card_state, ident)} » au chargement")
            page.evaluate("() => { window.__wamaWorkerDeath = 'same-page'; }")

            from wama.common.utils.process_control import reconcile_dead_worker_tasks
            settled = _in_plain_thread(reconcile_dead_worker_tasks, node)
            if not any(str(pk) == str(ident) for _l, _m, pk in settled):
                return False, f"la brique n'a pas soldé l'élément #{ident} ({settled})"
            try:
                page.wait_for_function(
                    "(id) => { const c = (document.querySelector('.tab-pane[data-domain].active') || document).querySelector('.wama-card[data-id=\"' + id + "
                    "'\"]:not(.is-batch)'); return c && c.dataset.status === 'FAILURE'; }",
                    arg=ident, timeout=25000)
            except PlaywrightTimeout:
                return False, (f"élément #{ident} passé en échec en base, mais sa card dit encore "
                               f"« {page.evaluate(card_state, ident)} » après 25 s — le "
                               "rafraîchissement de la card ne suit pas le statut")
            if page.evaluate("() => window.__wamaWorkerDeath") != 'same-page':
                return False, "la card est passée en échec, mais la page a été RECHARGÉE"
            detail = (f"élément #{ident} : RUNNING → FAILURE sans rechargement de la page, "
                      "après le solde du processus mort")
        finally:
            browser.close()
    if _nettoyes:
        detail += f" ; {_total_nettoye(_nettoyes)} objet(s) de montage nettoyé(s)"
    return True, detail


def register_worker_death_scenarios():
    """Un scénario `<app>.worker_death` par app disposant d'une page d'index — aucun GPU."""
    from wama.common.services.nightly_tests import register

    for label, path, key in discoverable_pages():
        register(
            id=f"{key}.worker_death", app=label, stage="ui",
            description=(f"File {label} : un worker meurt pendant un traitement — la card passe "
                         "en échec relançable sans rechargement de la page"),
            run=(lambda p=path, a=label: (lambda ctx: check_app_worker_death(a, p)))(),
            timeout_s=240, vram_gb=0.0,
        )
