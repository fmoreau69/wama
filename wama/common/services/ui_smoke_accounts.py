"""Scénario nocturne `ui` — la CONSTELLATION des utilisateurs (`accounts:user-constellation`, 2026-10-20).

Pourquoi au navigateur : la page est une scène three.js qui ne rend rien côté serveur — ses faits
arrivent par `accounts:user-constellation-data` et tout le reste (étoiles, sphères, volet) naît dans
le module JS. Une importmap cassée, un `import` qui ne résout plus, une exception dans la mise en
espace : la page répondrait 200 et resterait un fond noir, sans qu'aucun test Python ne le voie.

CE QU'IL MESURE, en geste d'administrateur :
  1. la gestion des utilisateurs porte le lien, et le suivre mène à la constellation ;
  2. la scène se forme : la ligne de mesures est remplie, une étoile par personne du jeu de faits
     (comptes de test masqués par défaut), et chaque sphère d'unité a son étiquette ;
  3. chercher une personne la choisit : le volet porte son nom et ses sept rubriques ; Échap rend
     la légende, qui filtre (ne garder qu'un profil, puis tout montrer) ;
  4. la couche « Comptes de test » ajoute leurs étoiles, un poids changé ne casse rien ;
  5. la frame « Droits · Constellation » de la présentation charge la même page intégrée, qui se
     forme, noms masqués ;
  6. au téléphone (390 px), aucun défilement horizontal ;
et sur tout le parcours, zéro erreur JS et aucune requête POST (la page ne fait que LIRE).

⚠ Les comptes de test ne sont pas administrateurs (`nightly_tests.TEST_USERNAMES`) : le NIVEAU
administrateur est PRÊTÉ à `wama_pw_smoke` le temps du passage (`set_account_tier`) et son niveau
rendu dans le `finally` — jamais une session forgée sur un compte réel (skill `smoke`, page
réservée aux admins). Il prêtait le groupe `admin`, qui ne fait plus d'administrateur depuis le
2026-10-21 (le niveau du profil est la seule définition).
"""
from .ui_smoke import (BASE_URL, console_text, _drop_new_sessions, _exiger_la_page, _in_plain_thread, _session_keys,
                       open_session)
from .ui_smoke_matching import _cookie

ACCOUNT = 'wama_pw_smoke'
PAGE_TIMEOUT_MS = 90000
#: Le temps laissé à la scène pour charger ses faits et se former (mesuré : ~2 s).
SCENE_TIMEOUT_MS = 30000
#: Chromium sans écran : WebGL par le rendu logiciel, sinon la scène affiche son repli « WebGL indisponible ».
GL_ARGS = ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist']

JS_SCENE = """async (src) => {
    const facts = await (await fetch(src, {credentials: 'same-origin'})).json();
    // Un compte PRÉ-INSCRIT attend dans sa couche, éteinte par défaut (décision du 2026-11-25).
    const here = facts.users.filter(u => u.layer !== 'preregistered'), person = here.filter(u => u.kind === 'person');
    const shown = sel => [...document.querySelectorAll(sel)].filter(e => e.style.display !== 'none');
    return {
        canvas: !!document.querySelector('.wc-canvas canvas'),
        stats: document.querySelector('.wc-stats').textContent.trim(),
        stars: document.querySelectorAll('.wc-label:not(.sphere):not(.core)').length,
        spheres: shown('.wc-label.sphere').length,
        persons: person.length, users: facts.users.length, present: here.length,
        first: (person[0] || {}).username || null, firstName: (person[0] || {}).name || null,
    };
}"""
JS_PANEL = """() => ({
    title: (document.querySelector('.wc-panel h2') || {}).textContent || '',
    sections: [...document.querySelectorAll('.wc-panel h3')].length,
    legend: document.querySelector('.wc-panel').classList.contains('is-legend'),
})"""


def _admin_session():
    """(user, previous_tier, session) — la session du compte de test, le niveau
    administrateur prêté."""
    from django.contrib.auth import get_user_model

    from wama.accounts.permissions import set_account_tier, user_tier

    user = get_user_model().objects.filter(username=ACCOUNT, is_active=True).first()
    if user is None:
        return None
    previous_tier = user_tier(user)
    set_account_tier(user, 'admin')
    return user, previous_tier, open_session(user)


JS_FRAME = """() => {
    const left = document.getElementById('filemanager-sidebar'), r = document.querySelector('.wc-stage').getBoundingClientRect();
    return { header: !!document.querySelector('.top_nav'), left: !!left, footer: !!document.querySelector('body > footer'),
             below: left ? Math.round(innerHeight - left.getBoundingClientRect().bottom) : 0,
             full: r.left === 0 && r.top === 0 && Math.abs(r.right - innerWidth) < 1 && Math.abs(r.bottom - innerHeight) < 1 };
}"""


def check_constellation():
    """(ok, détail) du parcours de la constellation, en administrateur."""
    from django.urls import reverse
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    users_url = f"{BASE_URL.rstrip('/')}{reverse('accounts:user-management')}"
    page_path = reverse('accounts:user-constellation')
    data_path = reverse('accounts:user-constellation-data')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, posts = [], [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=GL_ARGS)
            try:
                ctx = browser.new_context(viewport={'width': 1600, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('console', lambda m: js_errors.append(f"console: {console_text(m)}"[:200])
                        if m.type == 'error' else None)
                page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)

                # 1. Le lien, depuis la gestion des utilisateurs.
                resp = page.goto(users_url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, users_url)
                if wrong:
                    return wrong
                link = page.locator(f'a[href="{page_path}"]')
                if not link.count():
                    return False, "la gestion des utilisateurs ne porte pas le lien de la constellation"
                link.first.click()
                page.wait_for_url(f"**{page_path}", timeout=PAGE_TIMEOUT_MS)
                try:
                    page.wait_for_function(
                        "() => /personne/.test(document.querySelector('.wc-stats').textContent)",
                        timeout=SCENE_TIMEOUT_MS)
                except PlaywrightTimeout:
                    # Le défaut que ce scénario existe pour voir : une page 200 au fond noir. Le
                    # verdict nomme la cause (l'erreur JS), pas seulement un délai dépassé.
                    stats = page.locator('.wc-stats').inner_text()
                    return False, (f"la scène ne s'est pas formée en {SCENE_TIMEOUT_MS // 1000} s "
                                   f"(mesures : « {stats} ») — erreurs JS : {js_errors[:3]}")
                page.wait_for_timeout(1500)
                steps.append('lien suivi depuis « Utilisateurs »')

                # 2. La scène est formée.
                s = page.evaluate(JS_SCENE, data_path)
                if not s['canvas']:
                    faults.append("aucune toile WebGL dans la scène")
                if s['stars'] != s['users']:
                    faults.append(f"{s['stars']} étoiles pour {s['users']} comptes au jeu de faits")
                if not s['stats'].startswith(str(s['persons'])):
                    faults.append(f"mesures « {s['stats']} » : attendu {s['persons']} personnes")
                steps.append(f"{s['persons']} personnes, {s['spheres']} sphère(s) étiquetée(s)")

                # 2bis. Le CADRE que la page déclare (`volet(footer=False)`, 2026-12-24) : pas de pied, et
                #       l'explorateur descend jusqu'en bas — rien ne se cale sur une barre absente.
                gap = page.evaluate(JS_FRAME)
                if gap['footer'] or not gap['header'] or gap['below'] != 0:
                    faults.append(f"cadre de la page : {gap}")

                # 3. Choisir une personne par la recherche, puis revenir à la légende.
                if s['first']:
                    page.fill('.wc-search input', s['first'])
                    page.press('.wc-search input', 'Enter')
                    page.wait_for_timeout(1200)
                    v = page.evaluate(JS_PANEL)
                    if v['title'] != s['firstName'] or v['sections'] < 7 or v['legend']:
                        faults.append(f"volet après recherche de {s['first']} : {v}")
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(600)
                    if not page.evaluate(JS_PANEL)['legend']:
                        faults.append("Échap ne rend pas la légende")
                    steps.append('personne choisie par la recherche, Échap')
                    # 3bis. La légende filtre (brique commune, 2026-10-21), ici par la légende de
                    #       la scène (son module) : ne garder qu'un profil, puis tout montrer.
                    from .ui_smoke_scenes import check_legend_filter
                    fault = check_legend_filter(page)
                    if fault:
                        faults.append(fault)
                    else:
                        steps.append('filtre de la légende posé puis retiré')

                # 4. Comptes de test, puis un poids changé.
                page.click('[data-layer="tests"]', force=True)
                page.wait_for_timeout(800)
                stats = page.locator('.wc-stats').inner_text()
                if not stats.startswith(str(s['present'])):
                    faults.append(f"couche « Comptes de test » : « {stats} », attendu {s['present']}")
                page.evaluate("() => { const i = document.querySelector('[data-weight=\"share\"] input'); "
                              "i.value = 6; i.dispatchEvent(new Event('input')); }")
                page.wait_for_timeout(800)
                steps.append('couche des comptes de test, poids des partages')

                # 5. La frame de la présentation : la même page intégrée, chargée à l'arrivée,
                #    formée, noms masqués.
                page.goto(f"{BASE_URL.rstrip('/')}{reverse('presentation')}#constellation",
                          wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                embedded = page.frame_locator('#constellation iframe')
                try:
                    embedded.locator('.wc-stats').filter(has_text='personne').wait_for(
                        timeout=SCENE_TIMEOUT_MS)
                    masked = 'on' not in (embedded.locator('[data-layer="names"]')
                                          .get_attribute('class') or '')
                    if not masked:
                        faults.append("présentation : les noms ne sont pas masqués par défaut")
                    steps.append('frame de la présentation formée, noms masqués')
                    # Intégrée : aucun cadre rendu, la scène tient toute la fenêtre.
                    bare = embedded.locator('body').evaluate(JS_FRAME)
                    if bare['header'] or bare['left'] or bare['footer'] or not bare['full']:
                        faults.append(f"présentation : la scène intégrée garde un cadre ({bare})")
                except PlaywrightTimeout:
                    faults.append("présentation : la constellation intégrée ne s'est pas formée "
                                  f"(iframe src : {page.locator('#constellation iframe').get_attribute('src')})")

                # 6. Téléphone.
                page.goto(f"{BASE_URL.rstrip('/')}{page_path}", wait_until='domcontentloaded',
                          timeout=PAGE_TIMEOUT_MS)
                page.set_viewport_size({'width': 390, 'height': 844})
                page.wait_for_timeout(800)
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                if overflow > 0:
                    faults.append(f"téléphone : défilement horizontal de {overflow} px")
                steps.append('téléphone 390 px')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    if posts:
        faults.append(f"la page a envoyé {len(posts)} POST : {posts[:3]}")
    return (not faults), ' · '.join(faults or steps)


#: Le compte MODIFIÉ par le stylo : un compte de test à mot de passe local (le champ s'affiche),
#: et un compte de test sans mot de passe local (la note le remplace). Aucun mot de passe touché.
EDITED_ACCOUNT = 'wama_ui_smoke_v3'
NO_PASSWORD_ACCOUNT = 'wama_rights_commun'
EDIT_MARKER = 'Témoin-stylo'

JS_MODAL = """() => {
    const f = document.getElementById('editUserForm');
    const shown = id => getComputedStyle(document.getElementById(id)).display !== 'none';
    return {
        open: document.getElementById('editUserModal').classList.contains('show'),
        title: document.getElementById('editUserName').textContent,
        first: f.elements.first_name.value, last: f.elements.last_name.value,
        email: f.elements.email.value,
        password: shown('editUserPassword'), note: shown('editUserNoPassword'),
    };
}"""


def check_user_edit(screenshot=None):
    """(ok, détail) du stylo de la gestion des utilisateurs (2026-10-26), en administrateur.

    1. un stylo par compte, aucun sur `anonymous` ;
    2. le stylo d'un compte à mot de passe local ouvre la modale REMPLIE de ses valeurs, champ du
       mot de passe affiché ;
    3. un prénom changé est enregistré : la page rechargée l'affiche (puis il est rétabli) ;
    4. le stylo d'un compte sans mot de passe local montre la note à la place du champ ; « Annuler »
       n'envoie rien ;
    et zéro erreur JS sur le parcours."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.common.services.nightly_tests import SkipScenario

    User = get_user_model()
    target = User.objects.filter(username=EDITED_ACCOUNT).first()
    bare = User.objects.filter(username=NO_PASSWORD_ACCOUNT).first()
    if target is None or bare is None or not target.has_usable_password() or bare.has_usable_password():
        raise SkipScenario(f"comptes de test `{EDITED_ACCOUNT}` / `{NO_PASSWORD_ACCOUNT}` absents "
                           "ou sans la forme attendue")
    original_first = target.first_name
    expected = {'first': target.first_name, 'last': target.last_name, 'email': target.email}
    rows = User.objects.exclude(username='anonymous').count()
    users_url = f"{BASE_URL.rstrip('/')}{reverse('accounts:user-management')}"
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, posts = [], [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1600, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('console', lambda m: js_errors.append(f"console: {console_text(m)}"[:200])
                        if m.type == 'error' else None)
                page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)

                resp = page.goto(users_url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, users_url)
                if wrong:
                    return wrong
                # 1. Un stylo par compte, sauf `anonymous`.
                pens = page.locator('.edit-user-btn').count()
                if pens != rows:
                    faults.append(f"{pens} stylos pour {rows} comptes hors anonymous")
                steps.append(f"{pens} stylos")

                # 2. La modale remplie, champ du mot de passe affiché.
                page.click(f'.edit-user-btn[data-user-id="{target.pk}"]')
                page.wait_for_selector('#editUserModal.show', timeout=10000)
                page.wait_for_timeout(400)
                m = page.evaluate(JS_MODAL)
                if m['title'] != EDITED_ACCOUNT or {k: m[k] for k in expected} != expected:
                    faults.append(f"modale de {EDITED_ACCOUNT} mal remplie : {m}")
                if not m['password'] or m['note']:
                    faults.append(f"compte à mot de passe local : champ {m['password']}, note {m['note']}")
                if screenshot:
                    page.screenshot(path=screenshot)
                steps.append('modale remplie')

                # 3. Enregistrer un prénom : la page rechargée l'affiche.
                page.fill('#editUserForm [name="first_name"]', EDIT_MARKER)
                with page.expect_navigation(timeout=PAGE_TIMEOUT_MS):
                    page.click('#submitEditUser')
                row = page.locator(f'.user-row[data-user-id="{target.pk}"]')
                if EDIT_MARKER not in row.inner_text():
                    faults.append(f"prénom enregistré absent de la ligne : « {row.inner_text()[:120]} »")
                steps.append('prénom enregistré et affiché')

                # 4. Compte sans mot de passe local : la note, et « Annuler » n'envoie rien.
                sent = len(posts)
                page.click(f'.edit-user-btn[data-user-id="{bare.pk}"]')
                page.wait_for_selector('#editUserModal.show', timeout=10000)
                page.wait_for_timeout(400)
                m = page.evaluate(JS_MODAL)
                if m['password'] or not m['note']:
                    faults.append(f"compte sans mot de passe local : champ {m['password']}, note {m['note']}")
                page.click('#editUserModal [data-bs-dismiss="modal"].btn-secondary')
                page.wait_for_selector('#editUserModal', state='hidden', timeout=10000)
                if len(posts) != sent:
                    faults.append("« Annuler » a envoyé une requête")
                steps.append('note à la place du mot de passe, Annuler')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        User.objects.filter(pk=target.pk).update(first_name=original_first)
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


#: Le compte que `check_account_closure` crée, supprime, et ne laisse jamais ; son lecteur, un compte de test déclaré.
LEAVING_ACCOUNT, LEAVING_READER = 'wama_pw_leaving', 'wama_ui_smoke_v3'
JS_CLOSURE = """() => { const f = document.getElementById('closeAccountForm');
    return { said: f.querySelector('[data-contents]').textContent, choices: !f.querySelector('[data-choices]').classList.contains('d-none'),
             ready: !f.querySelector('[type="submit"]').disabled, fault: f.querySelector('[data-error]').textContent,
             asks: !f.querySelector('[data-someone]').classList.contains('d-none'), who: f.elements.recipient.value,
             choice: f.elements.choice.value, valid: f.checkValidity() }; }"""


def check_account_closure(screenshot=None, page_hook=None):
    """(ok, détail) de la SUPPRESSION d'un compte, avec ses choix (2026-12-29), sur un compte créé pour l'occasion :
    trois skills, l'un partagé avec un autre compte de test ; un projet dont il est seul membre ; une exécution du Studio.

    1. « Supprimer » ouvre la fenêtre : elle COMPTE ce que contient le compte, dit ce qui est partagé, ne nomme rien, et
       propose de faire EXAMINER, par quelqu'un qu'elle nomme ;
    2. « Transférer » demande la personne, et n'envoie rien sans elle ; « Annuler » non plus ;
    3. à examiner : la ligne dit « Suppression en cours », rien n'a bougé, le partagé attend ; la fenêtre rouverte le dit et
       mène à la page de revue ;
    4. la page de revue : une tuile par élément, pas le partagé ; un élément encore partagé se rejette à part, en disant
       qu'il part chez tous ; « Rejeter… » demande, Annuler ne fait rien, confirmé
       l'élément est effacé ; « Garder… » demande qui le verra, l'élément est à qui examine ; le projet gardé a son nouveau
       responsable, l'exécution rejetée n'est plus ;
    5. la personne accepte, le geste refait finit : le compte n'est plus, le skill partagé est à elle ;
    et zéro erreur JS. Les étapes 3 et 5 passent par le worker (`common.close_account`)."""
    import time

    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.accounts.closure_review import waiting
    from wama.common.models import Manifest, ObjectGrant, Project, PromptSkill
    from wama.common.services import projects
    from wama.common.services.access_requests import answer_any
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.sharing import share_with_person
    from wama.studio.models import StudioRun

    from .ui_smoke import console_text
    User = get_user_model()
    names = {'kept': 'wama_temoin_closure_kept', 'rejected': 'wama_temoin_closure_rejected', 'shared': 'wama_temoin_closure_shared'}
    project_name = 'wama_temoin_closure_project'
    reader = User.objects.filter(username=LEAVING_READER, is_active=True).first()
    if reader is None:
        raise SkipScenario(f"compte de test `{LEAVING_READER}` absent")
    users_url = f"{BASE_URL.rstrip('/')}{reverse('accounts:user-management')}"

    def clean():
        PromptSkill.objects.filter(name__in=names.values()).delete()
        born = Project.objects.filter(name=project_name)
        Manifest.objects.filter(manifest_kind='project', key__in=list(born.values_list('code', flat=True))).delete()
        born.delete()
        User.objects.filter(username=LEAVING_ACCOUNT).delete()

    def until(condition, seconds=60):
        """`condition()` lue en base jusqu'à ce qu'elle soit vraie — le worker a son rythme."""
        deadline = time.monotonic() + seconds
        while not _in_plain_thread(condition):
            if time.monotonic() > deadline:
                return False
            time.sleep(1)
        return True

    clean()
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, posts = [], [], [], []
    try:
        leaving = User.objects.create_user(LEAVING_ACCOUNT)
        skills = {key: PromptSkill.objects.create(owner=leaving, name=name) for key, name in names.items()}
        share_with_person(leaving, skills['shared'], None, reader, 'read')
        project = projects.create(leaving, project_name)
        run = StudioRun.objects.create(user=leaving, graph={'nodes': [], 'links': []}, status='SUCCESS')
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1600, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('console', lambda m: js_errors.append(f"console: {console_text(m)}"[:300])
                        if m.type == 'error' else None)
                page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' and r.url.endswith('/delete/') else None)
                if page_hook:
                    page_hook(page)

                def window():
                    page.click(f'.delete-user-btn[data-user-id="{leaving.pk}"]')
                    page.wait_for_selector('#closeAccountModal.show', timeout=10000)
                    page.wait_for_selector('#closeAccountForm [type="submit"]:not([disabled])', timeout=30000)
                    page.wait_for_timeout(400)
                    return page.evaluate(JS_CLOSURE)

                resp = page.goto(users_url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, users_url)
                if wrong:
                    return wrong
                # 1. Ce que la fenêtre dit.
                seen = window()
                if ': 3 (dont 1 partagé)' not in seen['said'] or '1 élément est partagé' not in seen['said']:
                    faults.append(f"la fenêtre ne compte pas ce que contient le compte : « {seen['said'][:200]} »")
                if any(name in seen['said'] for name in names.values()):
                    faults.append("la fenêtre nomme un élément privé")
                if (seen['choice'], seen['who'], seen['valid']) != ('review', user.username, True):
                    faults.append(f"elle ne propose pas de faire examiner : {seen['choice']}, « {seen['who']} »")
                if screenshot:
                    page.screenshot(path=screenshot)
                steps.append('la fenêtre compte sans nommer')

                # 2. Un transfert demande sa personne ; rien ne part sans elle, ni par « Annuler ».
                page.check('#closeTransfer')
                page.click('#closeAccountForm [type="submit"]')
                page.wait_for_timeout(500)
                seen = page.evaluate(JS_CLOSURE)
                if not seen['asks'] or seen['who'] or seen['valid'] or posts:
                    faults.append(f"transfert sans destinataire : champ {seen['asks']}, {len(posts)} envoi(s)")
                page.click('#closeAccountModal .btn-secondary[data-bs-dismiss="modal"]')
                page.wait_for_selector('#closeAccountModal', state='hidden', timeout=10000)
                if posts:
                    faults.append("« Annuler » a envoyé une requête")
                steps.append('transfert sans destinataire retenu, Annuler')

                # 3. Faire examiner : fermé, rien n'a bougé, le partagé attend.
                window()
                with page.expect_navigation(timeout=PAGE_TIMEOUT_MS):
                    page.click('#closeAccountForm [type="submit"]')
                row = page.locator(f'.user-row[data-user-id="{leaving.pk}"]')
                if 'Suppression en cours' not in row.inner_text():
                    faults.append(f"la ligne du compte ne le dit pas : « {row.inner_text()[:120]} »")
                offers = lambda: ObjectGrant.objects.filter(                                   # noqa: E731
                    granted_by=leaving, level=ObjectGrant.LEVEL_OWN, offered=True, state=ObjectGrant.STATE_OFFERED)
                left = lambda: [w['count'] for w in waiting(user) if w['account'] == LEAVING_ACCOUNT]   # noqa: E731
                if not until(lambda: offers().exists() and left() == [4]):
                    return False, ' · '.join(faults + ["60 s après, la suppression n'a pas avancé : le worker sert-il "
                                                       "`common.close_account` ?"])
                if _in_plain_thread(lambda: PromptSkill.objects.filter(owner=leaving).count()) != 3:
                    faults.append("un élément a bougé avant toute décision")
                page.wait_for_timeout(1500)
                seen = window()
                if not all(part in seen['said'] for part in ('en cours', '1 élément partagé attend', '4 éléments attendent')):
                    faults.append(f"la fenêtre rouverte ne dit pas ce qui attend : « {seen['said'][:200]} »")
                steps.append('« Suppression en cours », quatre éléments à examiner, le partagé proposé')

                # 4. La page de revue, par le lien de la fenêtre.
                with page.expect_navigation(timeout=PAGE_TIMEOUT_MS):
                    page.click('#closeAccountForm [data-contents] a')
                shown = page.eval_on_selector_all('[data-review-key]', 'tiles => tiles.map(t => t.dataset.reviewKey)')
                keys = {'kept': f"common.promptskill:{skills['kept'].pk}", 'rejected': f"common.promptskill:{skills['rejected'].pk}",
                        'project': f'common.project:{project.pk}', 'run': f'studio.studiorun:{run.pk}'}
                if sorted(shown) != sorted(keys.values()):
                    faults.append(f"tuiles de la revue : {shown}")

                def decide(key, gesture, confirm=True):
                    page.click(f'[data-review-key="{keys[key]}"] .wama-cat-actions [data-decide="{gesture}"]')
                    page.wait_for_selector('.wama-confirm.show', timeout=10000)
                    page.wait_for_timeout(400)
                    asked = page.inner_text('.wama-confirm.show')
                    scopes = page.locator('.wama-confirm.show [data-confirm-choice] option').count()
                    page.click('.wama-confirm.show ' + ('[data-confirm-ok]' if confirm else '[data-confirm-cancel]'))
                    page.wait_for_selector('.wama-confirm', state='detached', timeout=10000)
                    page.wait_for_timeout(300)
                    return asked, scopes

                exists = lambda key: _in_plain_thread(PromptSkill.objects.filter(pk=skills[key].pk).exists)   # noqa: E731
                # Une tuile encore partagée (marquée ici dans la page) : dit à part, et hors du geste de masse.
                mark = "([name, on]) => { document.querySelector(`[data-id=\"${name}\"]`).dataset.shared = on; }"
                page.evaluate(mark, [names['rejected'], '1'])
                asked, _scopes = decide('rejected', 'reject', confirm=False)
                if 'chez toutes les personnes' not in asked:
                    faults.append(f"rejeter un élément encore partagé ne le dit pas : « {asked[:160]} »")
                page.click('[data-bulk="reject"]')
                page.wait_for_selector('.wama-confirm.show', timeout=10000)
                asked = page.inner_text('.wama-confirm.show')
                page.click('.wama-confirm.show [data-confirm-cancel]')
                page.wait_for_selector('.wama-confirm', state='detached', timeout=10000)
                if names['rejected'] in asked or names['kept'] not in asked:
                    faults.append(f"« Rejeter tout » prend ce qui est partagé : « {asked[:160]} »")
                page.evaluate(mark, [names['rejected'], ''])
                asked, _scopes = decide('rejected', 'reject', confirm=False)
                if 'sans retour possible' not in asked or not exists('rejected'):
                    faults.append(f"« Rejeter… » : « {asked[:120]} », élément encore là : {exists('rejected')}")
                decide('rejected', 'reject')
                page.wait_for_selector(f'[data-id="{names["rejected"]}"]', state='detached', timeout=20000)
                if exists('rejected'):
                    faults.append("rejeté, l'élément est toujours là")
                _asked, scopes = decide('kept', 'keep')
                if scopes < 2:
                    faults.append(f"« Garder… » n'offre que {scopes} portée(s)")
                if not until(lambda: PromptSkill.objects.filter(pk=skills['kept'].pk, owner=user).exists(), 20):
                    faults.append("gardé, l'élément n'est pas à qui l'examine")
                decide('project', 'keep')
                if not until(lambda: Project.objects.filter(pk=project.pk, owner=user, lead=user).exists(), 20):
                    faults.append("gardé, le projet n'a pas son nouveau responsable")
                decide('run', 'reject')
                if not until(lambda: not StudioRun.objects.filter(pk=run.pk).exists(), 20):
                    faults.append("rejetée, l'exécution du Studio est toujours là")
                steps.append('la revue : rejeter après confirmation, garder en choisissant qui verra ; un projet, une exécution du Studio')

                # 5. La reprise acceptée, le geste refait finit.
                page.goto(users_url, wait_until='load', timeout=PAGE_TIMEOUT_MS)
                window()
                _in_plain_thread(lambda: answer_any(reader, offers().get(), True))
                with page.expect_navigation(timeout=PAGE_TIMEOUT_MS):
                    page.click('#closeAccountForm [type="submit"]')
                if not until(lambda: not User.objects.filter(pk=leaving.pk).exists()):
                    faults.append("tout décidé et la reprise acceptée, le compte est toujours là")
                owner = _in_plain_thread(lambda: PromptSkill.objects.filter(
                    pk=skills['shared'].pk).values_list('owner__username', flat=True).first())
                if owner != LEAVING_READER:
                    faults.append(f"le skill partagé est à {owner!r}")
                steps.append('reprise acceptée : compte supprimé, le partagé à son héritier')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        clean()
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


#: La valeur posée par le geste de « Seuils et limites » : PLUS LARGE que le défaut (400 %), pour qu'un
#: traitement lancé pendant les quelques secondes du passage ne soit jamais arrêté plus tôt — et non
#: entière en multiple, ce que la page en % rend possible (2026-12-23). Plus large encore que la règle
#: en place quand elle l'est déjà (`_probe_percent`).
LIMITS_PROBE_PERCENT = 450


def _probe_percent(current: float) -> int:
    """Le % à poser le temps du passage, jamais plus STRICT que la règle en place (`current`, en %) :
    sans durée max (0), le plus large que la page accepte ; sinon au moins `LIMITS_PROBE_PERCENT`, et
    au-delà de la règle posée par un administrateur (2026-12-23, relecteur au contexte neuf)."""
    from wama.accounts import limits
    widest = limits.LIMITS[limits.TASK_ETA_PERCENT].maximum
    if current <= 0:
        return widest
    return int(min(widest, max(LIMITS_PROBE_PERCENT, round(current) + 50)))


def check_usage_limits(screenshot=None):
    """(ok, détail) de la page « Seuils et limites » (2026-12-23), en administrateur.

    1. la gestion des utilisateurs garde son bouton (les limites par rôle, entité, projet, compte) ;
    2. le sous-menu Admin du compte porte l'entrée, et la suivre mène à la page ;
    3. la durée max d'un traitement se pose en % : moins de 100 % est refusé en le disant, rien
       n'arrive en base ; une valeur acceptée arrive en base, la règle du gouverneur la lit (450 % =
       4,5 fois), la page rechargée la montre ;
    4. vider la case retire la règle ;
    5. les SECTIONS déclarées (`limits.SECTIONS`, 2026-12-24) s'affichent dans leur ordre, et
       l'interrupteur d'e-mail d'une famille de notifications (`notify_email_<famille>`) s'écrit en
       base quand on le bascule ;
    et zéro erreur JS. Les règles de tout le monde touchées sont rétablies telles qu'elles étaient
    (valeur et auteur), dans le `finally`."""
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.accounts import limits
    from wama.accounts.models import UsageLimit
    from wama.common.services import resource_governor as gov
    from wama.common.services.nightly_tests import SkipScenario

    key = limits.TASK_ETA_PERCENT
    rule = dict(subject_type=limits.EVERYONE, subject_id=0, key=key)
    before = UsageLimit.objects.filter(**rule).values_list('value', 'set_by_id').first()
    switch_key = limits.NOTIFY_EMAIL_PREFIX + 'arbitrations'
    switch_rule = dict(subject_type=limits.EVERYONE, subject_id=0, key=switch_key)
    switch_before = UsageLimit.objects.filter(**switch_rule).values_list('value', 'set_by_id').first()
    probe = _probe_percent(gov.task_time_rule().factor * 100)
    users_url = f"{BASE_URL.rstrip('/')}{reverse('accounts:user-management')}"
    limits_path = reverse('accounts:usage-limits')
    set_path = reverse('accounts:usage-limit-set')
    sessions_before = _session_keys()
    granted = _admin_session()
    if granted is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    user, previous_tier, session = granted
    faults, steps, js_errors, refused = [], [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1600, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                page.on('console', lambda m: js_errors.append(f"console: {console_text(m)}"[:200])
                        if m.type == 'error' else None)
                # Le refus VOULU (50 %) répond 400, que la console dit sans nommer l'URL : on relève
                # l'URL nous-mêmes (motif de `ui_smoke`), pour n'écarter que ce refus-là.
                page.on('response', lambda r: refused.append(r.url)
                        if r.status == 400 and r.url.endswith(set_path) else None)

                # 1. Le bouton de la gestion des utilisateurs.
                resp = page.goto(users_url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                wrong = _exiger_la_page(page, resp, users_url)
                if wrong:
                    return wrong
                if not page.locator(f'a.btn[href="{limits_path}"]').count():
                    faults.append("la gestion des utilisateurs ne porte plus le bouton « Seuils et limites »")
                steps.append('bouton de la gestion des utilisateurs')

                # 2. Le sous-menu Admin du compte.
                page.click('#userDropdown')
                admin = page.locator('[data-wama-nav-sous]:has(#accountSousMenu-admin) > a')
                admin.first.click()
                entry = page.locator(f'#accountSousMenu-admin a[href="{limits_path}"]')
                entry.first.wait_for(state='visible', timeout=10000)
                entry.first.click()
                page.wait_for_url(f"**{limits_path}", timeout=PAGE_TIMEOUT_MS)
                steps.append('sous-menu Admin → la page')

                # 3. La durée max d'un traitement, en %.
                cell = page.locator(f'.limit-cell[data-key="{key}"]')
                unit = cell.locator('xpath=following-sibling::span').inner_text().strip()
                if unit != '%':
                    faults.append(f"unité de la durée max : « {unit} » au lieu de « % »")
                cell.fill('50')
                cell.press('Tab')
                page.wait_for_function(
                    "() => /ou 0/.test(document.getElementById('limitsMsg').textContent)",
                    timeout=15000)
                if _in_plain_thread(lambda: UsageLimit.objects.filter(**rule, value=50).exists()):
                    faults.append("50 % accepté : une étape serait arrêtée avant sa durée prévue")
                steps.append('50 % refusé')
                cell.fill(str(probe))
                cell.press('Tab')
                page.wait_for_function(
                    "() => /Enregistré/.test(document.getElementById('limitsMsg').textContent)",
                    timeout=15000)
                # L'ORM hors de la boucle de Playwright (`_in_plain_thread`).
                stored = _in_plain_thread(
                    lambda: UsageLimit.objects.filter(**rule).values_list('value', flat=True).first())
                factor = _in_plain_thread(lambda: gov.task_time_rule().factor)
                if stored != probe or abs(factor - probe / 100) > 1e-9:
                    faults.append(f"posé {probe} % : en base {stored}, facteur lu {factor}")
                page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                shown = page.locator(f'.limit-cell[data-key="{key}"]').input_value()
                if shown != str(probe):
                    faults.append(f"la page rechargée montre « {shown} »")
                if screenshot:
                    page.screenshot(path=screenshot, full_page=True)
                steps.append(f'{probe} % posé, lu {factor} fois')

                # 4. Vider la case retire la règle.
                cell = page.locator(f'.limit-cell[data-key="{key}"]')
                cell.fill('')
                cell.press('Tab')
                page.wait_for_function(
                    "() => /retirée/.test(document.getElementById('limitsMsg').textContent)",
                    timeout=15000)
                if _in_plain_thread(lambda: UsageLimit.objects.filter(**rule).exists()):
                    faults.append("la case vidée n'a pas retiré la règle")
                steps.append('règle retirée')

                # 5. Les sections, dans l'ordre déclaré, puis le choix d'e-mail d'une famille (pas
                #    d'e-mail / aussitôt / dans le résumé du jour, 2026-12-24).
                declared = [section_key for section_key, _label, _icon in limits.SECTIONS]
                shown = page.eval_on_selector_all(
                    'details.limits-section', 'els => els.map(e => e.dataset.section)')
                if len(shown) < 2 or shown != [k for k in declared if k in shown]:
                    faults.append(f"sections affichées {shown}, déclarées {declared}")
                choice = page.locator(f'.limit-choice[data-key="{switch_key}"]')
                if not choice.count():
                    faults.append(f"pas de liste « {switch_key} » sur la page")
                else:
                    offered = choice.locator('option').count()
                    if offered != len(limits.LIMITS[switch_key].choices):
                        faults.append(f"« {switch_key} » offre {offered} choix")
                    was = int(choice.input_value() or 0)
                    wanted = 1 if was != 1 else 2
                    choice.select_option(str(wanted))
                    page.wait_for_function(
                        "() => /Enregistré/.test(document.getElementById('limitsMsg').textContent)",
                        timeout=15000)
                    stored = _in_plain_thread(lambda: UsageLimit.objects.filter(**switch_rule)
                                              .values_list('value', flat=True).first())
                    if stored != wanted:
                        faults.append(f"choix {wanted} posé : en base {stored}")
                    steps.append(f'{len(shown)} sections · « {switch_key} » : {offered} choix, {wanted} écrit')
            finally:
                browser.close()
    finally:
        from wama.accounts.permissions import set_account_tier
        for touched, previous in ((rule, before), (switch_rule, switch_before)):
            UsageLimit.objects.filter(**touched).delete()
            if previous is not None:
                UsageLimit.objects.create(**touched, value=previous[0], set_by_id=previous[1])
        set_account_tier(user, previous_tier)
        session.delete()
        _drop_new_sessions(sessions_before)
    if not refused:
        faults.append("50 % : aucun refus du serveur")
    for _url in refused:                    # un message de console par refus voulu, pas plus
        generic = next((e for e in js_errors
                        if 'Failed to load resource' in e and 'status of 400' in e), None)
        if generic:
            js_errors.remove(generic)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


def check_profile_digest():
    """(ok, détail) de « Tout en un seul résumé par jour » du profil (2026-12-24, décision de Fabien :
    « famille + profil »).

    Le geste RÉEL, sur le compte de test : cocher l'interrupteur, « Enregistrer » — le profil le garde
    en base et la page rechargée le montre coché ; le décocher l'enlève. Le réglage d'avant est
    rétabli. Zéro erreur JS."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.accounts.models import UserProfile
    from wama.common.services.nightly_tests import SkipScenario

    user = get_user_model().objects.filter(username=ACCOUNT, is_active=True).first()
    if user is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    profile, _ = UserProfile.objects.get_or_create(user=user)
    before = profile.notify_digest
    url = f"{BASE_URL.rstrip('/')}{reverse('accounts:profile')}"
    sessions_before = _session_keys()
    session = open_session(user)
    faults, steps, js_errors = [], [], []

    def stored():
        return UserProfile.objects.filter(user=user).values_list('notify_digest', flat=True).first()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))
                for wanted in (True, False):
                    resp = page.goto(url, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                    wrong = _exiger_la_page(page, resp, url)
                    if wrong:
                        return wrong
                    switch = page.locator('#notifyDigest')
                    switch.scroll_into_view_if_needed()
                    switch.set_checked(wanted)
                    page.click('#saveNotifyBtn')
                    page.wait_for_function(
                        "() => /enregistr/i.test(document.getElementById('notifyMsg').textContent)",
                        timeout=15000)
                    if _in_plain_thread(stored) is not wanted:
                        faults.append(f"résumé {'coché' if wanted else 'décoché'} : en base {_in_plain_thread(stored)}")
                    page.reload(wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                    if page.locator('#notifyDigest').is_checked() is not wanted:
                        faults.append(f"la page rechargée ne montre pas le résumé {'coché' if wanted else 'décoché'}")
                    steps.append(f"résumé {'coché' if wanted else 'décoché'}, gardé")
            finally:
                browser.close()
    finally:
        UserProfile.objects.filter(user=user).update(notify_digest=before)
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


#: L'étape des données d'annuaire n'existe que pour un compte d'annuaire, que les comptes de test ne sont
#: pas : l'onglet est ajouté à la page servie, avec une adresse qui compte les réponses.
WELCOME_PROBE_PATH = '/__directory_probe/'
WELCOME_PROBE_TAB = ('<li class="nav-item"><button type="button" class="nav-link" data-bs-toggle="pill" '
                     'data-bs-target="#welcome-start" data-welcome-step="directory">Sonde</button></li>')


def check_welcome_window():
    """(ok, détail) de la fenêtre d'accueil d'un nouvel utilisateur (`accounts/welcome.py`, 2026-12-27).

    1. rien n'attend : la page ne s'ouvre pas sur elle ; la présentation attend : ses étapes se montrent ;
    2. « Mes applications » : une bascule masque l'app du menu, en base, puis la rend ;
    3. « Mes préférences » : un thème choisi là s'applique à la page et s'enregistre, la réponse se lit
       DANS la fenêtre ; « Terminer » n'est offert qu'à la dernière étape ;
    4. « Plus tard » ne répond à rien ; « Passer » lève la présentation et ne répond PAS aux données
       d'annuaire ; « Terminer » n'y répond que si leur étape a été VUE ;
    5. « Revoir l'accueil » la rouvre ; au téléphone, elle ne déborde pas.
    Thème, applications et présentation d'avant rétablis ; zéro erreur JS."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import sync_playwright

    from wama.accounts import welcome
    from wama.common.models import ElementPreference
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.subscriptions import masques
    from wama.common.themes import save_theme_choice, theme_choice
    from wama.common.utils.user_settings import save_user_app_settings

    user = get_user_model().objects.filter(username=ACCOUNT, is_active=True).first()
    if user is None:
        raise SkipScenario(f"compte de test `{ACCOUNT}` absent")
    was_waiting, theme_before, hidden_before = welcome.waiting(user), theme_choice(user), masques(user, 'app')
    url = f"{BASE_URL.rstrip('/')}{reverse('accounts:profile')}"
    sessions_before = _session_keys()
    session = open_session(user)
    faults, steps, js_errors, answered = [], [], [], []

    def expose():
        save_user_app_settings(user, welcome.SETTING_APP, {welcome.SETTING_NAME: True})

    def expect(condition, fault):
        if not condition:
            faults.append(fault)

    def with_directory_step(route):
        response = route.fetch()
        body = response.text().replace('data-welcome-url="', f'data-url="{WELCOME_PROBE_PATH}" data-welcome-url="', 1)
        start = body.find('id="welcome-tab-start"')
        cut = body.find('</li>', start) + len('</li>') if start >= 0 else 0
        route.fulfill(response=response, body=body[:cut] + WELCOME_PROBE_TAB + body[cut:] if cut else body)

    def answer_directory(route):
        answered.append(route.request.post_data or '')
        route.fulfill(json={'success': True})

    try:
        welcome.dismiss(user)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                ctx = browser.new_context(viewport={'width': 1500, 'height': 950})
                ctx.add_cookies(_cookie(session.session_key))
                page = ctx.new_page()
                page.on('pageerror', lambda e: js_errors.append(f"pageerror: {e}"[:200]))

                def arrive(query='?welcome=1'):
                    resp = page.goto(url + query, wait_until='domcontentloaded', timeout=PAGE_TIMEOUT_MS)
                    return _exiger_la_page(page, resp, url)

                def opened():
                    page.wait_for_selector('#welcomeModal.show', timeout=15000)
                    page.wait_for_timeout(400)

                def leave(selector):
                    with page.expect_navigation(timeout=PAGE_TIMEOUT_MS):
                        page.click(selector)

                # 1. Rien n'attend, puis la présentation attend.
                if wrong := arrive():
                    return wrong
                expect(page.locator('#welcomeModal').count() == 0, "la fenêtre s'ouvre alors que rien n'attend")
                _in_plain_thread(expose)
                arrive()
                opened()
                tabs = page.eval_on_selector_all('[data-welcome-step]', 'els => els.map(e => e.dataset.welcomeStep)')
                expect(tabs == ['start', 'apps', 'look'], f"étapes montrées : {tabs}")
                steps.append(f"{len(tabs)} étapes")

                # 2. Une application masquée, puis rendue.
                page.click('[data-welcome-next]')
                toggle = page.locator('#welcome-apps [data-abo-toggle]:checked').first
                toggle.wait_for(state='visible', timeout=10000)
                app = toggle.get_attribute('data-abo-id')
                switch = page.locator(f'#welcome-app-{app}')
                for wanted in (False, True):
                    with page.expect_response(lambda r: r.request.method == 'POST', timeout=15000):
                        switch.set_checked(wanted)
                    expect((app in _in_plain_thread(lambda: masques(user, 'app'))) is not wanted,
                           f"{app} : bascule à {wanted}, non suivie en base")
                steps.append(f"{app} masquée puis rendue")

                # 3. Un thème choisi dans la fenêtre.
                expect(not page.locator('[data-welcome-done]').is_visible(), "« Terminer » avant la dernière étape")
                page.click('[data-welcome-next]')
                other = page.locator('#welcome-look [data-mirror="#themeSelect"] '
                                     '[data-value]:not(.active):not([data-value="auto"])').first
                other.wait_for(state='visible', timeout=10000)
                chosen = other.get_attribute('data-value')
                before = page.evaluate('document.documentElement.outerHTML.split(">")[0]')
                other.click()
                page.wait_for_function("() => document.querySelector('[data-welcome-message]').textContent.trim()",
                                       timeout=15000)
                stored = _in_plain_thread(lambda: theme_choice(user))
                expect(stored == chosen, f"thème choisi {chosen}, gardé {stored}")
                expect(page.input_value('#themeSelect') == chosen, "le réglage du profil n'a pas suivi")
                expect(page.evaluate('document.documentElement.outerHTML.split(">")[0]') != before,
                       "la page n'a pas changé de thème")
                expect(page.locator('#welcomeLanguage option').count() > 1, "aucune langue proposée")
                expect(page.locator('[data-welcome-done]').is_visible(), "pas de « Terminer » à la dernière étape")
                steps.append(f"thème {chosen} appliqué")

                # 4. Les trois sorties.
                page.click('#welcomeModal [data-bs-dismiss="modal"]')
                page.wait_for_selector('#welcomeModal', state='hidden', timeout=10000)
                expect(_in_plain_thread(lambda: welcome.waiting(user)), "« Plus tard » a répondu à la présentation")
                page.route(f'**{WELCOME_PROBE_PATH}', answer_directory)
                page.route('**/profile/?welcome=1', with_directory_step)
                for seen, leaving, answers in ((False, 'skip', 0), (False, 'done', 0), (True, 'skip', 0), (True, 'done', 1)):
                    _in_plain_thread(expose)
                    arrive()
                    opened()
                    if seen:
                        page.click('[data-welcome-step="directory"]')
                        page.wait_for_timeout(300)
                    if leaving == 'done':
                        page.click('[data-welcome-step="look"]')
                        page.wait_for_selector('[data-welcome-done]', state='visible', timeout=10000)
                    answered.clear()
                    leave(f'[data-welcome-{leaving}]')
                    case = f"{'vue' if seen else 'non vue'}, {leaving}"
                    expect(len(answered) == answers, f"données d'annuaire ({case}) : {len(answered)} réponse(s)")
                    expect(not _in_plain_thread(lambda: welcome.waiting(user)), f"présentation encore en attente ({case})")
                steps.append("trois sorties justes")

                # 5. Rouverte depuis le profil ; au téléphone.
                page.click('#welcomeAgain')
                opened()
                page.set_viewport_size({'width': 390, 'height': 780})
                page.wait_for_timeout(400)
                over = page.evaluate("() => { const m = document.querySelector('#welcomeModal .modal-content');"
                                     " return Math.max(m.scrollWidth - m.clientWidth, m.getBoundingClientRect().right - innerWidth); }")
                expect(over <= 1, f"au téléphone, la fenêtre déborde de {over} px")
                steps.append('rouverte, tient au téléphone')
            finally:
                browser.close()
    finally:
        (expose if was_waiting else lambda: welcome.dismiss(user))()
        save_theme_choice(user, theme_before)
        ElementPreference.objects.filter(user=user, kind='app', subscribed=False).exclude(
            element_id__in=hidden_before).delete()
        session.delete()
        _drop_new_sessions(sessions_before)
    if js_errors:
        faults.append(f"erreurs JS : {js_errors[:4]}")
    return (not faults), ' · '.join(faults or steps)


def register_account_scenarios():
    """Enregistre `accounts.constellation.ui`, `accounts.user_edit.ui`, `accounts.closure.ui`, `accounts.usage_limits.ui`,
    `accounts.profile_digest.ui` et `accounts.welcome.ui`."""
    from wama.common.services.nightly_tests import register
    register(
        id="accounts.usage_limits.ui", app="accounts", stage="ui",
        description=("Seuils et limites : bouton de la gestion des utilisateurs, entrée du sous-menu "
                     "Admin, durée max d'un traitement posée en % (en base, lue par la règle du "
                     "gouverneur, montrée au rechargement), case vidée = règle retirée, sections "
                     "dans l'ordre déclaré, choix d'e-mail d'une famille écrit en base — "
                     "zéro erreur JS ; les règles d'avant rétablies"),
        run=lambda ctx: check_usage_limits(),
        timeout_s=120, vram_gb=0.0,
    )
    register(
        id="accounts.user_edit.ui", app="accounts", stage="ui",
        description=("Gestion des utilisateurs : un stylo par compte (pas sur anonymous), modale "
                     "remplie, prénom enregistré et affiché (puis rétabli), note à la place du mot "
                     "de passe d'un compte sans mot de passe local, Annuler n'envoie rien — zéro "
                     "erreur JS"),
        run=lambda ctx: check_user_edit(),
        timeout_s=120, vram_gb=0.0,
    )
    register(
        id="accounts.closure.ui", app="accounts", stage="ui",
        description=("Suppression d'un compte : la fenêtre compte ce qu'il contient sans rien nommer, un transfert "
                     "demande sa personne, Annuler n'envoie rien ; supprimé, le privé part et le partagé attend son "
                     "héritier ; accepté, le compte n'est plus ; en examen, ses cards, un projet et une exécution "
                     "du Studio se gardent ou se rejettent sur la page de revue — zéro erreur JS (compte créé pour l'occasion)"),
        run=lambda ctx: check_account_closure(),
        timeout_s=240, vram_gb=0.0,
    )
    register(
        id="accounts.constellation.ui", app="accounts", stage="ui",
        description=("Constellation des utilisateurs : lien depuis « Utilisateurs », scène formée (une étoile "
                     "par compte), recherche → volet de la personne, Échap, couche des comptes de "
                     "test, poids, frame de la présentation (noms masqués), téléphone — zéro erreur "
                     "JS, aucun POST"),
        run=lambda ctx: check_constellation(),
        timeout_s=180, vram_gb=0.0,
    )
    register(
        id="accounts.profile_digest.ui", app="accounts", stage="ui",
        description=("Profil : « Tout en un seul résumé par jour » coché puis décoché, enregistré en "
                     "base et montré au rechargement — zéro erreur JS ; le réglage d'avant rétabli"),
        run=lambda ctx: check_profile_digest(),
        timeout_s=120, vram_gb=0.0,
    )
    register(
        id="accounts.welcome.ui", app="accounts", stage="ui",
        description=("Fenêtre d'accueil d'un nouvel utilisateur : étapes montrées quand elle attend, app "
                     "masquée puis rendue, thème choisi et appliqué, « Plus tard » / « Passer » / "
                     "« Terminer » (les données d'annuaire n'ont de réponse que vues), rouverte depuis le "
                     "profil, téléphone — zéro erreur JS ; réglages d'avant rétablis"),
        run=lambda ctx: check_welcome_window(),
        timeout_s=180, vram_gb=0.0,
    )
