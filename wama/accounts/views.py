import json
import logging

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User, Group
from django.http import HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.generic import ListView, View, DetailView, TemplateView
from django.views.generic.edit import CreateView, UpdateView
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from functools import wraps

from .models import IDENTITY_FIELDS, LoginForm, UserProfile
from ..common import external_sources, themes
from ..common.utils.secret_crypto import storage_available
from ..common.utils.volet import VOLET_AUCUN, volet

logger = logging.getLogger(__name__)


def admin_required(view_func):
    """Réserve une vue aux ADMINISTRATEURS (`is_admin` → `permissions.is_admin_tier`)."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Vous devez être connecté.")
            return redirect('accounts:login')
        if not is_admin(request.user):
            messages.error(request, "Accès réservé aux administrateurs.")
            return redirect('home')
        return view_func(request, *args, **kwargs)
    return wrapper


def is_admin(user):
    """Administrateur — LA définition (`permissions.is_admin_tier`, le niveau du profil ;
    décision de Fabien du 2026-10-21). Elle lisait le groupe hérité `admin` et le drapeau
    superutilisateur : une seconde définition, que rien n'accordait au niveau."""
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user)


def is_dev(user):
    """Développeur ou administrateur (`permissions.is_developer`, le niveau du profil) — elle
    lisait le groupe hérité `dev`."""
    from wama.accounts.permissions import is_developer
    return is_developer(user)


#: Le rôle tel que la page des utilisateurs le nomme (`admin` / `dev` / `user`), lu sur le niveau.
ROLE_OF_TIER = {'admin': 'admin', 'developpeur': 'dev', 'utilisateur': 'user'}
#: …et le niveau que pose un rôle choisi sur cette page (« Ajouter », « Rôle »).
TIER_OF_ROLE = {role: tier for tier, role in ROLE_OF_TIER.items()}

def get_user_role(user):
    """Le rôle principal d'un compte, DÉRIVÉ de son niveau (`permissions.user_tier`) — il lisait
    les groupes hérités `admin` / `dev` / `user`, retirés le 2026-10-21."""
    from wama.accounts.permissions import is_guest_account, user_tier
    if not user.is_authenticated or is_guest_account(user):
        return 'anonymous'
    return ROLE_OF_TIER.get(user_tier(user), 'user')


def _safe_next(request, next_url: str) -> str:
    """`next_url` s'il mène DANS cette instance, sinon ''.

    ⚠ `next` vient du CLIENT : validé avant redirection, sinon la page de login devient un
    redirecteur ouvert (un lien forgé `?next=https://evil…` dépose l'utilisateur ailleurs juste
    APRÈS qu'il s'est authentifié — le moment où il fait le plus confiance à l'écran). Garde posée
    le 2026-08-31, en réparant le fil `?next=` pour le QR d'appariement : les gabarits envoyaient
    `request.path` (la page de login elle-même), aucun lien profond n'était donc honoré."""
    from django.utils.http import url_has_allowed_host_and_scheme
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                                    require_https=request.is_secure()):
        return next_url
    return ''


def login_view(request):
    if request.user.is_authenticated:
        return redirect('anonymizer:upload')

    form = LoginForm(request, data=request.POST or None)

    if request.method == 'POST':
        if form.is_valid():
            user = form.get_user()
            from . import welcome
            welcome.greet(user)      # avant `login`, qui date la connexion : la première seule compte
            login(request, user)
            messages.success(request, "Successfully logged in!")
            next_url = _safe_next(request, request.POST.get('next') or '')
            # PREMIÈRE venue : la fenêtre d'accueil d'abord (`welcome`) — la présentation, et ce
            # que l'annuaire propose d'ajouter au profil (`directory_consent`). La destination
            # demandée suit, et la fenêtre y renvoie.
            if welcome.pending(user):
                from urllib.parse import urlencode
                query = {'welcome': 1, **({'next': next_url} if next_url else {})}
                return redirect(f"{reverse('accounts:profile')}?{urlencode(query)}")
            return redirect(next_url or 'anonymizer:upload')
        elif not form.is_pending():
            # Un compte EN ATTENTE n'a pas fait d'erreur : le formulaire lui dit qu'il attend.
            messages.error(request, "Invalid credentials.")

    # Pages de COMPTE : aucun média, aucun paramètre d'app, aucune action de file — le volet
    # n'y portait que des cadres vides (WAMA_VOLETS §2, 17 pages / 51 cadres).
    return render(request, 'accounts/login_v2.html',
                  {'form': form, 'type_of_view': 'login', 'volet': VOLET_AUCUN})


#: Ce que lit qui demande à s'inscrire : WAMA n'a pas d'inscription locale.
SIGNUP_CLOSED = ("WAMA n'a pas d'inscription : connectez-vous avec votre identifiant de l'université. "
                 "Le compte est créé à la première connexion, puis validé par un administrateur.")


def signup_view(request):
    """L'inscription LOCALE est FERMÉE — WAMA n'est pas ouvert : l'annuaire crée le compte à la
    première connexion, un administrateur le valide (décision de Fabien du 2026-08-22,
    `PROFILES_PERMISSIONS §1.4`). Jusqu'au 2026-11-06, le gabarit ne montrait plus le formulaire
    mais la vue acceptait toujours son POST et créait un compte local ACTIF, hors annuaire et hors
    modération (audit de sécurité, prouvé en test) : le gabarit avait suivi la décision, pas la vue.
    La page redit la règle ; un POST est refusé."""
    if request.method == 'POST':
        return HttpResponseForbidden(SIGNUP_CLOSED)
    messages.info(request, SIGNUP_CLOSED)
    return render(request, 'accounts/login_v2.html',
                  {'form': LoginForm(request), 'type_of_view': 'login', 'volet': VOLET_AUCUN})


def logout_view(request):
    logout(request)
    return redirect('accounts:login')


class IndexView(ListView):
    template_name = 'anonymizer/index.html'
    queryset = User.objects.all()
    context_object_name = 'user_list'


@method_decorator(login_required, name='dispatch')
class UserPage(DetailView):
    """La fiche d'un compte : la sienne, ou celle de n'importe qui pour un administrateur (404
    sinon). Elle se servait SANS SESSION à identifiants séquentiels — identifiant de l'annuaire,
    nom, e-mail, date d'inscription de chaque compte (audit de sécurité du 2026-11-06, mesuré en
    service). Aucune page ne la lie ; le menu du compte mène au profil."""
    template_name = 'accounts/user_settings.html'
    context_object_name = 'selected_user'

    def get_queryset(self):
        if is_admin(self.request.user):
            return User.objects.all()
        return User.objects.filter(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_edit'] = (self.request.user.pk == self.object.pk)
        context['volet'] = VOLET_AUCUN          # page de compte, cf. login_view
        return context


@method_decorator(login_required, name='dispatch')
class UserEdit(UpdateView):
    template_name = 'accounts/user_form.html'
    model = User
    fields = list(IDENTITY_FIELDS)

    def get_success_url(self):
        return reverse('anonymizer:upload')

    def get_object(self):
        return self.request.user

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Apply dark theme styling to all form fields
        for field_name, field in form.fields.items():
            field.widget.attrs.update({
                'class': 'form-control bg-body text-body-emphasis border-secondary'
            })
            # Update labels to French
            if field_name == 'first_name':
                field.label = 'Prénom'
            elif field_name == 'last_name':
                field.label = 'Nom'
            elif field_name == 'email':
                field.label = 'Email'
        return form

    def form_valid(self, form):
        # Le refus de l'ajout et du stylo (`_email_taken`) : un email déjà porté par un AUTRE compte.
        email = form.cleaned_data.get('email')
        if email and _email_taken(email, exclude_pk=self.object.pk):
            form.add_error('email', 'Cet email est déjà utilisé')
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.object
        context['title'] = f'{user.first_name} {user.last_name}' if user.first_name else user.username
        # Formulaire de compte, cf. UserPage. ⚠ Posé le 2026-10-20 dans une seconde
        # `get_context_data` écrite au-dessus de celle-ci — définie après, celle-ci la remplaçait :
        # la page rendait les trois cadres vides de `base.html` jusqu'au 2026-10-28
        # (`tests_unbound_names.MethodDefinedTwiceTest`).
        context['volet'] = VOLET_AUCUN
        return context


# `UserSettingsUpdate` (page `user/settings/edit/`) RETIRÉE le 2026-09-27 : elle éditait la table
# legacy `UserSettings` de l'anonymizer, que plus rien ne lisait — les réglages de l'anonymizer
# sont ceux de son volet (brique commune `user_settings`), comme dans les autres apps.


def login_form(request):
    """ Context processor ou fragment HTML selon usage """
    if not request.user.is_authenticated:
        return {"login_form": LoginForm()}
    return {}


# =============================================================================
# Profile Views
# =============================================================================

def _is_ldap_user(request):
    """Return True if the current session was authenticated via LDAPBackend."""
    backend = request.session.get('_auth_user_backend', '')
    return 'LDAPBackend' in backend


def _search_engine_options(user) -> list:
    """[{slug, label, usable, needs_key, usage}] — de quoi rendre le choix ET dire POURQUOI un
    moteur ne peut pas être choisi. Un select qui grise sans raison est un cul-de-sac."""
    try:
        from wama.common.search_engines import declared_engines, needs_key, usable_slugs
    except Exception:
        return []
    usable = set(usable_slugs(user))
    return [{
        'slug': s.key,
        'label': s.label,
        'usable': s.key in usable,
        'needs_key': needs_key(s.key),
        'usage': s.usage,
    } for s in declared_engines()]


@login_required
def profile_view(request):
    """Unified profile page: user info + preferred language + API token."""
    if request.GET.get('link_code'):
        # Un QR d'appariement émis avant que les canaux n'aient leur page (2026-12-24).
        from urllib.parse import urlencode
        return redirect(f"{reverse('accounts:connections')}?"
                        + urlencode({'link_code': request.GET['link_code']}))
    from rest_framework.authtoken.models import Token
    from wama.common import theme_charter
    from wama.common.tts.constants import LANGUAGE_CHOICES

    from . import directory_consent as directory_consent_module
    from . import welcome

    # `?welcome=1` : la connexion y mène, la fenêtre montre ce qui attend encore ;
    # `?welcome=again` : la personne rouvre la présentation depuis son profil.
    asked = request.GET.get('welcome')
    welcome_steps = welcome.steps(request.user, again=asked == 'again') if asked in ('1', 'again') else []
    welcome_apps_shown = any(step['key'] == 'apps' for step in welcome_steps)

    token_obj, _ = Token.objects.get_or_create(user=request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    from wama.accounts.limits import profile_rows
    return render(request, 'accounts/profile.html', {
        # Les limites du compte : son choix, et ce qu'un administrateur lui impose.
        'limit_rows': profile_rows(request.user),
        'token': token_obj.key,
        'profile': profile,
        'languages': LANGUAGE_CHOICES,
        # Le choix courant (`theme_choice`) vient du contexte de toute page.
        'theme_choices': themes.choices(),
        # `getattr` : un worker peut lire cette vue neuve avec un `themes` importé d'avant l'étape 7
        # (vécu le 2026-10-19 avec `Theme.logo` : des pages en 500 jusqu'au rechargement).
        'theme_generated_keys': [t.key for t in themes.THEMES if getattr(t, 'generated', False)],
        'theme_palettes': getattr(themes, 'palette_previews', list)(),
        'theme_accent': getattr(themes, 'theme_accent', lambda user: '')(request.user),
        # Thèmes de CHARTE (étape 7 voie 2) : ceux que le compte voit, et le choix tel que le
        # Profil le montre (`charter:<pk>` sous une charte).
        'theme_charters': getattr(themes, 'charter_choices', lambda user: [])(request.user),
        # Ce que le sélecteur de la charte propose : la déclaration que la vue de lecture applique
        # (`theme_charter.CHARTER_EXTENSIONS`, la couche texte commune). 2026-12-16 : le gabarit
        # en écrivait sa copie.
        'charter_accept': ','.join(theme_charter.CHARTER_EXTENSIONS),
        'theme_profile_choice': getattr(themes, 'profile_choice', themes.theme_choice)(request.user),
        # « Demander la promotion » d'un thème de charte : la route commune (§29 6a).
        'promotion_api': reverse('common:api_promotion_request'),
        'is_ldap': _is_ldap_user(request),
        'rattachement': rattachement_institutionnel(profile),
        # Mes données d'annuaire (`directory_consent`) : la carte n'existe que pour un compte
        # d'annuaire ; elle lit son état par sa route.
        'directory_data': directory_consent_module.applies(request.user),
        # La fenêtre d'accueil (`welcome.STEPS`) ; `welcome_next` : où la personne allait (déjà
        # validé à la connexion, revalidé ici — l'adresse vient du client).
        'welcome_steps': welcome_steps,
        'welcome_apps_shown': welcome_apps_shown,
        'welcome_apps': welcome.app_choices(request.user) if welcome_apps_shown else [],
        'welcome_next': _safe_next(request, request.GET.get('next') or ''),
        # Ses DERNIERS accès, refus compris : c'est lui qui sait si une ligne n'est pas de lui.
        'recent_access': recent_access(request.user),
        'cloud_policies': UserProfile.CLOUD_POLICIES,
        # La borne de l'attente « cloud si WAMA est saturé » : UN domicile (`cloud_models`).
        'saturation_wait_max': _saturation_wait_max(),
        # Plafond d'hébergement : l'échelle et ses libellés ont UN domicile (`external_sources`).
        'cloud_hostings': [(level, external_sources.HOSTING_CEILING_LABELS[level])
                           for level in external_sources.HOSTING_SCALE],
        # Ce que le dernier cran fait des données, dit AVANT qu'on le choisisse (2026-10-12).
        'data_reuse_ceiling': external_sources.DATA_REUSE_CEILING,
        'data_reuse_warning': external_sources.DATA_REUSE_WARNING,
        # Confidentialité (2026-10-28) : une ligne par hébergement qu'une source peut déclarer, son
        # rang sur l'échelle (la page grise ce que le plafond exclut) et le geste effectif.
        'privacy_rows': _privacy_rows(profile),
        'privacy_gestures': _privacy_gestures(),
        # Moteurs de recherche : l'inventaire vient du REGISTRE (sources `recherche` ayant un
        # adaptateur), jamais d'une liste écrite au gabarit — ajouter un moteur ne touche
        # donc ni cette vue ni la page.
        'search_engines': _search_engine_options(request.user),
        # Le jeton d'API de WAMA et le moteur de recherche au volet droit ; les CONNEXIONS (clés,
        # dossiers, canaux) ont leur page depuis le 2026-12-24 (`connections_view`). Ce sont des outils de la
        # page (`register_account_page('profile', panel=…)`) : rien à y inspecter.
        'volet': volet(tete=True, medias=False, parametres=False, actions=False),
    })


@login_required
def connections_view(request):
    """« Mes connexions » : une card par service auquel le compte relie WAMA (`connections.py`)."""
    from wama.common.services.journal import TRIS

    from .connections import STATES, connections
    rows, unread = connections(request.user)
    ranks = {state: rank for rank, state in enumerate(STATES)}
    for r in rows:
        r['rank'] = ranks[r['state']]
    present = {r['state'] for r in rows}
    return render(request, 'accounts/connections.html', {
        'rows': rows, 'unread': unread, 'states': STATES,
        'counts': [(state, label, sum(1 for r in rows if r['state'] == state)) for state, label in STATES.items()],
        'placeholder': 'Rechercher (service, usage, compte…)',
        'facets': [
            {'cle': 'famille', 'label': 'Famille', 'tous': 'Toutes',
             'valeur': request.GET.get('family') or 'all',
             'options': {r['family']: r['family_label'] for r in rows}},
            {'cle': 'type', 'label': 'Type', 'tous': 'Tous',
             'options': {kind: kind for kind in sorted({r['kind'] for r in rows})}},
            {'cle': 'etat', 'label': 'État', 'tous': 'Tous',
             'options': {k: v for k, v in STATES.items() if k in present}}],
        'sort_options': [('state:asc', "Connectés d'abord"), ('name:asc', TRIS['name']),
                         ('since:desc', TRIS['recent'])],
        'secret_storage_available': storage_available(),
        'volet': volet(medias=False)})


@login_required
@require_POST
def api_key_save(request, slug):
    """POST {api_key} : enregistre (chiffrée) ou efface (vide) la clé personnelle d'un fournisseur."""
    # Toute source à clé personnelle, plus les seuls LLM (2026-09-26) : les moteurs de
    # recherche — et depuis le 2026-12-24 les banques de médias — posent leur clé par la MÊME route.
    from .api_keys import forget_opened_models, is_keyed_source, store_key
    from .models import UserApiKey

    if not is_keyed_source(slug, request.user):
        return JsonResponse({'error': 'Fournisseur introuvable'}, status=404)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    api_key = (data.get('api_key') or '').strip()

    if not api_key:
        UserApiKey.objects.filter(user=request.user, source=slug).delete()
        forget_opened_models(slug)
        return JsonResponse({'success': True, 'has_key': False})
    # Le geste COMMUN aux deux écrans de clés (« Mes connexions », page Sources externes) : longueur,
    # stockage chiffré disponible, enregistrement, lecture des modèles ouverts.
    row = (UserApiKey.objects.filter(user=request.user, source=slug).first()
           or UserApiKey(user=request.user, source=slug))
    result = store_key(row, api_key)
    return JsonResponse(result, status=result.pop('status'))


def _privacy_rows(profile) -> list:
    """`[(niveau, libellé, rang, geste)]` de la carte « Modèles cloud » : la page grise une ligne
    au-delà du plafond (ou toutes en « 100 % local ») en gardant son geste, rendu au retour."""
    from wama.common.privacy.gate import gestures_of, privacy_levels
    effective = gestures_of(profile)
    return [(level, label, external_sources.HOSTING_SCALE.index(level), effective[level])
            for level, label in privacy_levels()]


def _privacy_gestures() -> tuple:
    from wama.common.privacy.gate import GESTURES
    return GESTURES


def _saturation_wait_max() -> int:
    from wama.model_manager.services.cloud_models import SATURATION_WAIT_MAX_MIN
    return SATURATION_WAIT_MAX_MIN


@login_required
@require_POST
def cloud_policy_update(request):
    """AJAX : enregistre l'usage des modèles cloud — le NIVEAU (100 % local par défaut) et,
    depuis le 2026-10-03, le second axe : PLAFOND d'hébergement et modèles facturés à l'usage
    au tirage automatique. Seuls les réglages PRÉSENTS dans la requête sont écrits ; un seul
    invalide refuse le tout (rien n'est enregistré à moitié)."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    values = {}
    if 'cloud_policy' in data:
        if data['cloud_policy'] not in dict(UserProfile.CLOUD_POLICIES):
            return JsonResponse({'error': f"Niveau invalide : '{data['cloud_policy']}'"}, status=400)
        values['cloud_policy'] = data['cloud_policy']
    if 'cloud_hosting_max' in data:
        if data['cloud_hosting_max'] not in external_sources.HOSTING_SCALE:
            return JsonResponse({'error': f"Hébergement invalide : '{data['cloud_hosting_max']}'"},
                                status=400)
        values['cloud_hosting_max'] = data['cloud_hosting_max']
    if 'cloud_metered_auto' in data:
        values['cloud_metered_auto'] = bool(data['cloud_metered_auto'])
    if 'cloud_saturation_wait_min' in data:
        from wama.model_manager.services.cloud_models import SATURATION_WAIT_MAX_MIN
        try:
            wait = int(data['cloud_saturation_wait_min'])
        except (TypeError, ValueError):
            wait = -1
        if not 0 <= wait <= SATURATION_WAIT_MAX_MIN:
            return JsonResponse({'error': "Attente invalide : de 0 à "
                                          f"{SATURATION_WAIT_MAX_MIN} minutes"}, status=400)
        values['cloud_saturation_wait_min'] = wait
    if 'cloud_privacy' in data:
        # Un geste par niveau d'hébergement, chacun tiré du vocabulaire de la porte (2026-10-28).
        from wama.common.privacy.gate import GESTURES, privacy_levels
        chosen = data['cloud_privacy']
        levels, gestures = dict(privacy_levels()), dict(GESTURES)
        if (not isinstance(chosen, dict) or set(chosen) - set(levels)
                or set(chosen.values()) - set(gestures)):
            return JsonResponse({'error': f"Réglage de confidentialité invalide : {chosen!r}"},
                                status=400)
        values['cloud_privacy'] = chosen
    if not values:
        return JsonResponse({'error': 'Aucun réglage cloud dans la requête'}, status=400)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    for name, value in values.items():
        setattr(profile, name, value)
    profile.save(update_fields=list(values))
    return JsonResponse({'success': True, **values})


def recent_access(user, limit: int = 8) -> list:
    """Les derniers accès au compte de `user` — connexions, déconnexions et REFUS sur son nom —
    tels que le journal les garde (`AccessLog`, six mois). Montrés au profil : le titulaire est
    le seul à pouvoir dire « ce n'était pas moi »."""
    from django.db.models import Q

    from .models import AccessLog
    return list(AccessLog.objects.filter(Q(user=user) | Q(username__iexact=user.username))
                .order_by('-timestamp')[:limit])


def rattachement_institutionnel(profile):
    """L'appartenance organisationnelle du profil, RÉSOLUE contre l'arbre `OrgUnit`.

    Ces champs arrivent de l'annuaire (SUPANN — `accounts/ldap.py` ; depuis le 2026-11-25 ceux que
    la personne a choisi d'y voir, `accounts/directory_consent.py`) et
    n'étaient affichés NULLE PART : le profil de Fabien portait ses trois rattachements depuis
    des mois sans qu'on puisse les voir. Les montrer n'est pas cosmétique — c'est ce qui
    explique à l'utilisateur pourquoi le niveau « RAG du labo » lui est ouvert… ou refusé.

    Chaque rattachement est marqué RECONNU (une `OrgUnit` existe, donc le partage au labo
    fonctionne) ou INCONNU. Un code inconnu n'est pas forcément une erreur de WAMA : mesuré le
    2026-08-22, « {EIFFEL}CFR - LESCOT » est porté par le profil mais absent de `ou=structures`.
    Le dire évite de chercher un bug ici.
    """
    # Le libellé pour un humain (`ldap.readable`) : le code brut reste affiché à côté — on ne le
    # remplace pas, on cesse d'en faire le titre.
    from wama.accounts.ldap import readable as _readable, split_namespace
    from wama.common.models import OrgUnit, profile_org_codes

    # UNE appartenance, la principale (`profile_org_codes`, décision de Fabien du 2026-11-25) :
    # celle que le partage et le RAG lisent. La page montrait jusque-là tous les codes de la
    # fiche, dont les codes hérités d'une même unité.
    codes = profile_org_codes(profile)
    connues = {u.code: u for u in OrgUnit.local().filter(code__in=codes)}

    rattachements = []
    for code in codes:
        unite = connues.get(code)
        label, namespace = _readable(code, unite.name if unite else '')
        rattachements.append({
            'code': code,
            'libelle': label,
            'autorite': namespace,          # l'annuaire émetteur du code, quand il est préfixé
            'nom': unite.name if unite else '',
            'type': unite.get_unit_type_display() if unite else '',
            'reconnu': unite is not None,
            'principal': code == profile.org_entity_code,
            # La chaîne d'ancêtres EST le mécanisme d'héritage du RAG : un document partagé au
            # labo est visible depuis une équipe fille. L'afficher rend l'héritage lisible.
            'chaine': [_readable(u.code, u.name)[0] for u in unite.ancestors()] if unite else [],
        })

    # ⚠⚠ CE QUE LE PARTAGE FAIT, DEMANDÉ AU MÉCANISME — pas affirmé ici (2026-09-26).
    # Cette fonction concluait « partage_possible » dès qu'UN rattachement était reconnu, et la
    # page l'annonçait à l'utilisateur. Mesuré sur le compte de Fabien (3 rattachements) :
    # `lab_share_target` REFUSE — « plusieurs affiliations : nommer l'unité cible ». La page
    # promettait donc l'inverse de ce que le code fait. On appelle la règle au lieu de la
    # redire : un seul domicile, et l'écran ne peut plus diverger.
    target, reason = None, ''
    try:
        from wama.common.memory.index import lab_share_target
        target, reason = lab_share_target(profile.user)
    except Exception:                    # brique mémoire indisponible : on n'affirme rien
        logger.debug('cible de partage labo indéterminable', exc_info=True)

    return {
        'etablissement': profile.establishment,
        'etablissement_libelle': _readable(profile.establishment)[0],
        'etablissement_autorite': split_namespace(profile.establishment)[0],
        'affiliation_ldap': profile.ldap_affiliation,
        'rattachements': rattachements,
        'reconnus': [r for r in rattachements if r['reconnu']],
        'partage_possible': [r for r in rattachements if r['reconnu']],
        #: L'unité qui recevrait un partage labo SANS qu'on la nomme, ou None + la raison.
        'partage_cible': target,
        'partage_raison': reason,
        'hierarchie': profile.org_hierarchy or [],
    }


@login_required
@require_POST
def change_password(request):
    """AJAX: change password for local (non-LDAP) accounts only."""
    from django.contrib.auth.forms import PasswordChangeForm
    from django.contrib.auth import update_session_auth_hash

    if _is_ldap_user(request):
        return JsonResponse(
            {'error': 'Modification du mot de passe non disponible pour les comptes LDAP.'},
            status=400,
        )

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    form = PasswordChangeForm(request.user, data)
    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        return JsonResponse({'success': True})

    errors = {field: [str(e) for e in errs] for field, errs in form.errors.items()}
    # Surface the first human-readable error
    first_error = next(
        (e for errs in errors.values() for e in errs), 'Validation échouée'
    )
    return JsonResponse({'error': first_error, 'fields': errors}, status=400)


@login_required
@require_POST
def language_update(request):
    """AJAX: save preferred language to UserProfile."""
    from wama.common.tts.constants import LANGUAGE_CHOICES

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    lang = data.get('language', 'fr')
    valid_codes = [c[0] for c in LANGUAGE_CHOICES]
    if lang not in valid_codes:
        return JsonResponse({'error': f"Langue invalide : '{lang}'"}, status=400)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.preferred_language = lang
    profile.save(update_fields=['preferred_language'])
    return JsonResponse({'success': True, 'language': lang})


@login_required
@require_POST
def units_update(request):
    """AJAX: enregistre le système d'unités d'AFFICHAGE (D27) — la donnée reste dans SON unité."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    system = data.get('unit_system', 'metric')
    valid = {c[0] for c in UserProfile._meta.get_field('unit_system').choices}
    if system not in valid:
        return JsonResponse({'error': f"Système d'unités invalide : '{system}'"}, status=400)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.unit_system = system
    profile.save(update_fields=['unit_system'])
    return JsonResponse({'success': True, 'unit_system': system})


@login_required
@require_POST
def theme_update(request):
    """AJAX: enregistre le THÈME du compte — un thème déclaré (`common/themes.py`) ou
    « Automatique », qui suit le mode du système — et, pour un thème personnalisé, sa couleur
    d'accent (`accent`). Réglage durable, lu sur toute page. Rend le bloc GÉNÉRÉ (`css`, '' pour
    un autre thème) : le Profil le pose sur place."""
    from wama.common import themes as declared
    from wama.common.themes import save_theme_choice

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    try:
        accent = data.get('accent')
        choice = save_theme_choice(request.user, data.get('theme'), *(() if accent is None else (accent,)))
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'success': True, 'theme': choice, **_theme_reply(request.user, declared)})


def _theme_reply(user, declared):
    """Ce que le Profil pose sur place après un choix : le thème à poser (`key`), la couleur
    d'accent et le bloc GÉNÉRÉ du compte. `getattr` : même raison que dans `profile`."""
    stored = declared.theme_choice(user)
    accent = getattr(declared, 'theme_accent', lambda user: '')(user)
    css = getattr(declared, 'account_generated_css', lambda user, choice: '')(user, stored)
    return {'key': declared.resolve(stored).key, 'accent': accent, 'css': css}


@login_required
@require_POST
def theme_charter_read(request):
    """AJAX (multipart, champ `charter`) : LIT une charte graphique — les couleurs écrites, et la
    proposition du modèle de langue (principale, nom, base, police) — sans rien enregistrer.
    L'utilisateur valide ensuite (`theme_charter_save`)."""
    import os
    import tempfile

    from wama.common import theme_charter
    from wama.common.theme_generator import generate

    upload = request.FILES.get('charter')
    if upload is None:
        return JsonResponse({'error': 'Aucun fichier reçu.'}, status=400)
    stem, ext = os.path.splitext(upload.name or '')
    if ext.lower() not in theme_charter.CHARTER_EXTENSIONS:
        return JsonResponse({'error': f"Format non lu : {ext or '?'} (PDF, Word, texte)."}, status=400)
    if upload.size > theme_charter.MAX_CHARTER_BYTES:
        return JsonResponse({'error': 'Fichier trop lourd pour une charte.'}, status=400)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'charter' + ext.lower())
        with open(path, 'wb') as out:
            for chunk in upload.chunks():
                out.write(chunk)
        try:
            found = theme_charter.read_charter(path, fallback_name=stem.replace('_', ' '))
        except (ValueError, RuntimeError) as exc:
            return JsonResponse({'error': f'Lecture impossible : {exc}'}, status=400)
    candidates = [{'hex': c['hex'], 'context': c['context'], 'count': c['count'],
                   'obtained': {base: generate(base, c['hex'])['--wama-accent-text'] for base in ('light', 'dark')}}
                  for c in found['candidates']]
    return JsonResponse({'success': True, 'filename': upload.name, 'candidates': candidates,
                         'proposal': found['proposal']})


@login_required
@require_POST
def theme_charter_save(request):
    """AJAX : enregistre le thème VALIDÉ d'une charte — une ligne `UserTheme` PRIVÉE au compte — et
    le pose comme thème du compte. Ses gestes ensuite (partager, retirer, rendre système) sont ceux
    de sa famille (`services/user_themes`, par `common:registry_gestures`) : la portée qu'on lui
    donnait ici, à côté de la modale, est retirée le 2026-12-07 (D1, un seul geste de partage)."""
    from wama.common import themes as declared
    from wama.common.models import UserTheme
    from wama.common.theme_charter import check_seeds

    try:
        data = json.loads(request.body)
        seeds = check_seeds(data.get('name'), data.get('base'), data.get('accent'), data.get('font', ''))
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    colours = [c for c in (data.get('colours') or []) if isinstance(c, str)][:64]
    row = UserTheme.objects.create(
        owner=request.user, **seeds,
        source={'charter': str(data.get('filename') or '')[:200], 'colours': colours,
                'reader': str(data.get('reader') or '')[:16], 'proposed': data.get('proposal') or {},
                'created_by': request.user.get_username()})
    choice = declared.save_theme_choice(request.user, f'{declared.CHARTER_PREFIX}{row.pk}')
    return JsonResponse({'success': True, 'theme': choice, 'pk': row.pk,
                         **_theme_reply(request.user, declared)})


@login_required
@require_POST
def notifications_update(request):
    """AJAX: enregistre les préférences de notification — quand notifier, par e-mail, le son dans
    WAMA (2026-10-06) et le résumé du jour (2026-12-24). Une préférence absente de la requête garde
    sa valeur."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    valid_on = {'both', 'completion', 'failure', 'none'}
    notify_on = data.get('notify_on', 'both')
    if notify_on not in valid_on:
        return JsonResponse({'error': f"Valeur invalide : '{notify_on}'"}, status=400)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.notify_email = bool(data.get('notify_email', True))
    profile.notify_on = notify_on
    profile.notify_sound = bool(data.get('notify_sound', profile.notify_sound))
    profile.notify_digest = bool(data.get('notify_digest', profile.notify_digest))
    profile.save(update_fields=['notify_email', 'notify_on', 'notify_sound', 'notify_digest'])
    return JsonResponse({'success': True, 'notify_email': profile.notify_email,
                         'notify_on': profile.notify_on, 'notify_sound': profile.notify_sound,
                         'notify_digest': profile.notify_digest})


@login_required
@require_POST
def search_engine_update(request):
    """AJAX {engine} : le moteur de recherche web de CET utilisateur ('' = celui de l'instance).

    Validé contre les moteurs UTILISABLES par lui — pas contre la liste complète : choisir un
    moteur dont on n'a pas la clé produirait une préférence qui échoue à chaque recherche, et
    l'utilisateur n'aurait aucun moyen de comprendre pourquoi.
    """
    from wama.common.search_engines import usable_slugs

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    engine = (data.get('engine') or '').strip()
    if engine and engine not in usable_slugs(request.user):
        return JsonResponse({'error': "Moteur indisponible : inconnu, ou sa clé n'est pas "
                                      "posée sur votre profil."}, status=400)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.search_engine = engine
    profile.save(update_fields=['search_engine'])
    return JsonResponse({'success': True, 'engine': engine})


@login_required
@require_POST
def layout_update(request):
    """AJAX: enregistre la géométrie de file — disposition (list/grid) et/ou pile.

    Un seul endpoint pour les deux : la pile est un MODIFICATEUR de la disposition
    (CARD_DESIGN §11 v3.5), pas un réglage d'une autre nature. Les deux clés sont
    indépendantes et facultatives — on n'écrit que ce qui est envoyé.
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    changed = []

    # La disposition des files et celle des registres : le même geste, deux préférences (seul le
    # défaut diffère, CARD_DESIGN §4bis, 2026-12-08).
    for key in ('card_layout', 'registry_layout'):
        if key in data:
            layout = data.get(key)
            if layout not in dict(UserProfile.LAYOUTS):
                return JsonResponse({'error': f"Valeur invalide : '{layout}'"}, status=400)
            setattr(profile, key, layout)
            changed.append(key)

    if 'card_stacked' in data:
        profile.card_stacked = bool(data.get('card_stacked'))
        changed.append('card_stacked')

    if 'card_design' in data:
        # Une densité est un réglage du profil ; « Mon agencement » dit que celui du compte passe devant.
        from wama.common.utils.card_layout import save_density
        try:
            save_density(profile, data.get('card_design'))
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        changed.append('card_design')

    # Les voisines lisibles de la pile : un réglage d'utilisateur, pas un champ du profil.
    neighbours_posted = UserProfile.PILE_NEIGHBOURS_SETTING in data
    if neighbours_posted:
        value = data.get(UserProfile.PILE_NEIGHBOURS_SETTING)
        if isinstance(value, bool) or value not in UserProfile.PILE_NEIGHBOURS:
            return JsonResponse({'error': f"Nombre de voisines invalide : '{value}'"}, status=400)
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(request.user, 'common', {UserProfile.PILE_NEIGHBOURS_SETTING: value})

    if not changed and not neighbours_posted:
        return JsonResponse({'error': 'Aucune clé reconnue'}, status=400)
    if changed:
        profile.save(update_fields=changed)
    return JsonResponse({'success': True, 'card_layout': profile.card_layout,
                         'registry_layout': profile.registry_layout,
                         'card_stacked': profile.card_stacked,
                         'card_design': profile.card_design,
                         UserProfile.PILE_NEIGHBOURS_SETTING: profile.pile_neighbours()})


@login_required
@require_POST
def inspector_autoplay_update(request):
    """AJAX: enregistre la préférence de lecture auto de l'aperçu dans l'inspecteur."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    enabled = bool(data.get('inspector_autoplay', False))
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.inspector_autoplay = enabled
    profile.save(update_fields=['inspector_autoplay'])
    return JsonResponse({'success': True, 'inspector_autoplay': enabled})


@login_required
@require_POST
def retention_update(request):
    """AJAX: enregistre les limites que la personne CHOISIT (0 = sans limite) — celles que déclare
    `accounts.limits` et dont son profil porte le champ. Une clé absente garde sa valeur : un
    appelant qui n'en connaît qu'une ne remet pas les autres à zéro."""
    from wama.accounts.limits import LimitRefused, choose, own_choice
    try:
        data = json.loads(request.body)
        effective = choose(request.user, data if isinstance(data, dict) else {})
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    except LimitRefused as refusal:
        return JsonResponse({'error': str(refusal)}, status=400)
    return JsonResponse({'success': True, 'effective': effective,
                         **{key: own_choice(request.user, key) for key in effective}})


@login_required
@require_POST
def token_regenerate(request):
    """AJAX: delete existing DRF token and create a new one."""
    from rest_framework.authtoken.models import Token

    Token.objects.filter(user=request.user).delete()
    token = Token.objects.create(user=request.user)
    return JsonResponse({'success': True, 'token': token.key})


def _champ(request, name: str) -> str:
    """
    Lit un champ que la requête soit en JSON ou en formulaire.

    La page de profil poste en JSON (helper `postJson`) ; un client en ligne de commande
    postera plus volontiers un formulaire. Accepter les deux évite le « ça marche dans le
    navigateur mais pas au curl » — et coûte trois lignes.

    ⚠ Le corps lisait `nom` alors que la signature déclare `name` (renommage partiel du
    2026-08-30) : chaque appel levait une NameError, donc la confirmation d'appariement de
    canal et la déliaison répondaient 500. Aucun test n'appelait ces vues — corrigé et gardé
    le 2026-09-15 (`accounts/tests/tests_channel_views.py`).
    """
    if request.content_type and 'application/json' in request.content_type:
        try:
            return (json.loads(request.body or '{}').get(name) or '').strip()
        except (json.JSONDecodeError, AttributeError):
            return ''
    return (request.POST.get(name) or '').strip()


@login_required
@require_POST
def channel_link_confirm(request):
    """
    AJAX : scelle une liaison de canal à partir du code obtenu dans la discussion.

    C'EST ICI QUE LA PREUVE D'IDENTITÉ EST APPORTÉE (passerelle, `ROADMAP.md` §19.1) : le
    compte lié est celui de la session courante, jamais un compte nommé dans le canal. Un
    code intercepté dans une discussion ne permet donc que de se lier SOI-MÊME à l'identité
    de canal de celui qui l'a demandé — ce qui ne donne aucun accès.
    """
    from wama.gateway.services import PairingError, confirm_link

    try:
        lien = confirm_link(request.user, _champ(request, 'code'))
    except PairingError as e:
        return JsonResponse({'error': str(e)}, status=400)

    return JsonResponse({
        'success': True,
        'channel': lien.get_channel_display(),
        'label': lien.external_label or lien.external_id,
    })


@login_required
@require_POST
def channel_unlink(request):
    """AJAX : supprime une de SES liaisons de canal (jamais celle d'autrui)."""
    from wama.gateway.services import unlink

    supprime = unlink(request.user, _champ(request, 'channel'),
                      _champ(request, 'external_id'))
    if not supprime:
        return JsonResponse({'error': 'Liaison introuvable.'}, status=404)
    return JsonResponse({'success': True})


def add_user(username, first_name, last_name, email):
    """ Crée un utilisateur si inexistant """
    if not User.objects.filter(username=username).exists():
        user = User.objects.create_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email
        )
        user.set_unusable_password()
        user.save()
        print(f"The user {username} has been created successfully.")
    else:
        print(f"The user {username} already exists.")


#: Nom du compte de service qui porte les requêtes non authentifiées. Une constante parce que
#: trois endroits doivent désigner LE MÊME compte : cette fabrique, la garde de
#: `grant_default_roles` et le test qui verrouille l'invariant — et, depuis le 2026-10-01, la
#: nature des comptes (`permissions.account_kind`), où elle est désormais définie.
from wama.accounts.permissions import ANONYMOUS_USERNAME  # noqa: E402  (ré-export : ses lecteurs l'importent d'ici)

#: Mémo de process : l'invariant n'a besoin d'être reposé qu'une fois par worker (cf. docstring).
_CLOSURE_VERIFIEE = False


def enforce_anonymous_closure(user):
    """Repose l'invariant du compte anonyme : tier `anonymous`, AUCUN rôle métier.

    Pourquoi ça vit dans le CODE et plus en base seulement (mesuré le 2026-08-27) : la fermeture
    du 2026-08-22 avait été faite à la main sur la base vivante. Or `UserProfile.account_tier`
    a pour défaut `utilisateur` — donc tout compte anonyme RECRÉÉ (installation neuve via
    `init_wama`, restauration d'une sauvegarde antérieure) revenait ouvert, et
    `grant_default_roles` lui rendait les 4 rôles puisqu'il vise les comptes SANS rôle.

    Mesuré sur les 11 apps du catalogue : tier `utilisateur` + 0 rôle → 1 app ouverte
    (converter, seule app commune) ; tier `utilisateur` + tous les rôles → **10 apps sur 11**,
    c'est-à-dire l'état d'avant le correctif. Les deux axes doivent donc être reposés, pas un.

    Idempotent, et sans coût sur le chemin chaud : `get_or_create_anonymous_user()` est appelée
    à chaque requête non authentifiée (une vingtaine de sites rien que dans anonymizer), donc la
    vérification est faite UNE fois par process (`_CLOSURE_VERIFIEE`) au lieu de deux requêtes
    par requête HTTP. Une dérive introduite à la main pendant qu'un worker tourne est rattrapée
    au redémarrage et par le test qui verrouille l'invariant.
    """
    from wama.accounts.permissions import GROUP_PREFIX
    # On passe par l'ACCESSEUR `user.profile`, pas par un `get_or_create` qui rendrait une AUTRE
    # instance Python : le signal `post_save` a déjà rempli le cache de relation du user, et
    # `user_tier()` lit ce cache. Corriger la copie en base sans corriger la copie en mémoire
    # laissait le tier à `utilisateur` pour toute la requête qui vient de créer le compte —
    # défaut trouvé par les tests, pas par la relecture (le premier jet faisait exactement ça).
    profil = getattr(user, 'profile', None)     # RelatedObjectDoesNotExist hérite d'AttributeError
    if profil is None:
        profil, _ = UserProfile.objects.get_or_create(user=user)
    if profil.account_tier != 'anonymous':
        profil.account_tier = 'anonymous'
        profil.save(update_fields=['account_tier'])
    roles = user.groups.filter(name__startswith=GROUP_PREFIX)
    if roles.exists():
        user.groups.remove(*roles)
    return user


def get_or_create_anonymous_user():
    """
    Récupère ou crée un utilisateur anonyme désactivé, FERMÉ (voir `enforce_anonymous_closure`).
    """
    user, created = User.objects.get_or_create(
        username=ANONYMOUS_USERNAME,
        defaults={
            'first_name': 'Anonymous',
            'last_name': 'User',
            'email': 'anonymous@univ-eiffel.fr',
            'is_active': False,
        }
    )
    global _CLOSURE_VERIFIEE
    if created:
        user.set_unusable_password()
        user.save()
        print("Anonymous user created.")
    if created or not _CLOSURE_VERIFIEE:
        enforce_anonymous_closure(user)
        _CLOSURE_VERIFIEE = True
    return user


# =============================================================================
# User Management Views (Admin only)
# =============================================================================

@admin_required
def user_management(request):
    """Display the user management page."""
    from wama.accounts.permissions import (ACCOUNT_KINDS, GROUP_PREFIX, ROLE_DESCRIPTIONS, ROLES,
                                           account_kind)

    from django.conf import settings

    from wama.accounts import directory
    from wama.accounts.moderation import ACCOUNT_STATES, account_states

    users = list(User.objects.all().order_by('username').select_related('profile')
                 .prefetch_related('groups'))
    groups = Group.objects.all().order_by('name')
    # L'ÉTAT de chaque compte — actif, pré-inscrit, en attente, désactivé, revenu : une lecture pour
    # toute la page (`moderation.account_states`, 2026-11-25).
    states = account_states(users)
    # Les rôles métier DEMANDÉS et en attente (`role_requests`) : montrés sur la ligne, où le
    # cocher répond à la demande.
    from wama.accounts.role_requests import pending_by_user
    requested = pending_by_user()

    # La NATURE d'un compte (2026-10-01, demande de Fabien) : une personne, ou un compte de test et le compte
    # système — `account_kind`, défini une fois ; deux sections jusqu'au 2026-12-30, une facette depuis.
    accounts, counts = [], dict.fromkeys(ACCOUNT_KINDS, 0)
    units = {}
    for user in users:
        # Rôles MÉTIER actifs (axe B, cumulatifs, Groups 'role:*') — indépendants du tier ci-dessus.
        active_metier = {g.name[len(GROUP_PREFIX):] for g in user.groups.all()
                         if g.name.startswith(GROUP_PREFIX)}
        profile = getattr(user, 'profile', None)
        unit_code = profile.org_entity_code if profile else ''
        if unit_code:
            units[unit_code] = profile.org_entity_label()
        kind = account_kind(user)
        counts[kind] += 1
        accounts.append({
            'user': user, 'kind': kind,
            'state': states[user.pk],
            'state_label': ACCOUNT_STATES[states[user.pk]],
            'unit_code': unit_code,
            'unit': profile.org_entity_label() if profile else '',
            'unit_path': profile.org_path() if profile else '',
            # La qualité de la personne (chercheur, personnel, étudiant…), si elle la garde sur
            # son profil : elle aide à lui proposer un rôle.
            'status': profile.ldap_affiliation if profile else '',
            # Le lieu de travail (site, bâtiment, bureau) : du minimum, sauf masquage par la personne.
            'place': ' · '.join(v for v in (profile.site, profile.building, profile.office) if v)
            if profile else '',
            'role': get_user_role(user),
            # Les unités dont il est RESPONSABLE (marche M3) : la modale « Modifier » les pose.
            'managed_units': (getattr(profile, 'managed_unit_codes', None) or []) if profile else [],
            'groups': [g.name for g in user.groups.all()],
            'metier_cells': [{'key': k, 'label': label, 'active': k in active_metier,
                              'requested': requested.get(user.pk, {}).get(k)}
                             for k, label in ROLES.items()],
        })

    # Barre COMMUNE de filtre / tri / recherche (`common/_filter_bar.html`, mode client) : les
    # facettes se déclarent avec leurs libellés, le tri lit `data-s-<clé>` sur chaque ligne.
    role_labels = {'admin': 'Admin', 'dev': 'Développeur', 'user': 'Utilisateur',
                   'anonymous': 'Anonyme'}
    context = {
        'accounts': sorted(accounts, key=lambda item: list(ACCOUNT_KINDS).index(item['kind'])),
        'sections': [{'kind': kind, 'label': label, 'count': counts[kind]} for kind, label in ACCOUNT_KINDS.items()],
        'placeholder': 'Rechercher un compte (identifiant, email, nom)…', 'translate': '0',
        'facets': [
            {'cle': 'nature', 'label': 'Comptes', 'options': ACCOUNT_KINDS},
            # Clé `tier` et non `role` : `data-f-role` est l'attribut RÉSERVÉ de la brique
            # (recherche, tri) — une facette `role` le poserait sur chaque ligne.
            {'cle': 'tier', 'label': 'Rôle', 'options': role_labels},
            {'cle': 'statut', 'label': 'Statut', 'options': ACCOUNT_STATES},
            {'cle': 'unit', 'label': 'Unité', 'tous': 'Toutes',
             'options': dict(sorted(units.items(), key=lambda kv: kv[1].lower()))},
        ],
        # Ce que la page sait faire depuis l'annuaire — rien si aucun n'est réglé.
        'directory_ready': bool(getattr(settings, 'AUTH_LDAP_SERVER_URI', '')),
        'preregister_limit': directory.PREREGISTER_LIMIT,
        'sort_options': [('order:asc', 'Personnes, puis tests'), ('username:asc', 'Nom'), ('joined:desc', 'Inscription récente'), ('login:desc', 'Dernière connexion')],
        'groups': groups,
        # Les unités qu'un compte peut avoir en RESPONSABILITÉ (marche M3, 2026-12-23).
        'org_units': _managed_unit_choices(),
        'available_roles': ['admin', 'dev', 'user'],
        # Catalogue des métiers pour l'en-tête de colonnes (tooltip = description).
        'metier_roles': [(k, label, ROLE_DESCRIPTIONS.get(k, '')) for k, label in ROLES.items()],
        # Le volet droit porte la FICHE du compte choisi (2026-11-26), « Détail de l'élément » comme sur toute
        # page de liste ; ni médias, ni actions sur ce tableau d'administration.
        'volet': volet(medias=False, actions=False),
    }
    return render(request, 'accounts/user_management.html', context)


def _managed_unit_choices() -> list:
    """`[(code qualifié, nom)]` des unités qu'un compte peut avoir en responsabilité — celles de cette
    instance d'abord, puis celles d'un autre établissement, par nom."""
    from wama.common.models import OrgUnit
    return [(u.qualified_code, u.name + (f' ({u.authority})' if u.authority else ''))
            for u in OrgUnit.objects.order_by('authority', 'name')]


@admin_required
def user_constellation(request):
    """La constellation 3D des utilisateurs (2026-10-20, demande de Fabien) — ouverte depuis la
    gestion des utilisateurs. La page ne porte aucune donnée : elle lit `user_constellation_data`.

    `?embed=1` : la MÊME page sans barre ni volet, pour la frame « Droits · Constellation » de la
    présentation (`includes/wama_presentation.html`), qui l'intègre en iframe — et noms masqués
    par défaut, la présentation se projetant devant d'autres personnes.

    La page est celle de TOUTE scène déclarée (`common/scenes.py`, scène `users`) : elle garde son
    adresse et sa garde d'administration, la brique commune la monte."""
    from wama.common.scene_views import render_scene
    from wama.common.scenes import get_scene
    return render_scene(request, get_scene('users'))


@admin_required
def user_constellation_data(request):
    """Les FAITS de la constellation (`accounts.constellation`) — réservés à l'administration :
    ils disent de chaque compte ses droits, ses partages et son activité."""
    from wama.accounts.constellation import constellation
    return JsonResponse(constellation())


@admin_required
@require_POST
def user_toggle_metier_role(request, user_id):
    """AJAX : bascule UN rôle métier (axe B, cumulatif, indépendant du tier) pour un utilisateur.
    Miroir de `app_access_toggle` (mêmes Groups 'role:*', même contrat request/response) mais côté
    utilisateur plutôt que côté politique d'app — permet d'affecter PLUSIEURS métiers à une personne
    (imager+communication, transcriber+recherche, etc.), ce que le rôle de tier seul ne permet pas."""
    from wama.accounts.permissions import ROLES, GROUP_PREFIX
    user = get_object_or_404(User, id=user_id)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)

    role = data.get('role')
    if role not in ROLES:
        return JsonResponse({'success': False, 'error': f"Métier inconnu : {role}"}, status=400)

    if data.get('enabled'):
        # Poser le rôle est UN geste (`role_requests.give`) : il répond du même coup à la
        # demande que la personne en avait faite.
        from .role_requests import give
        give(user, role, request.user)
    else:
        group, _ = Group.objects.get_or_create(name=GROUP_PREFIX + role)
        user.groups.remove(group)
    return JsonResponse({'success': True})


@admin_required
def app_access_matrix(request):
    """Tableau d'accès app×rôle éditable (cases à cocher)."""
    from wama.accounts.models import AppAccessPolicy
    from wama.accounts.permissions import (ROLES, ROLE_DESCRIPTIONS, GROUP_PREFIX,
                                           TIER_CHOICES, APP_GROUP_ORDER, all_gated_apps,
                                           app_group)
    from wama.common.app_registry import app_identity

    # [(key, label, help)] pour les en-têtes de colonnes (tooltip).
    role_keys = [(k, label, ROLE_DESCRIPTIONS.get(k, '')) for k, label in ROLES.items()]

    by_group = {}
    # Seuls les outils GARDÉS : une ligne restée en base pour un droit retiré (`model_manager`,
    # devenu une page des Registres le 2026-10-13) ne déciderait plus rien — l'afficher
    # éditable laisserait croire le contraire.
    gated = all_gated_apps()
    for pol in AppAccessPolicy.objects.filter(app_id__in=gated).prefetch_related('roles').order_by('app_id'):
        active = {g.name[len(GROUP_PREFIX):] for g in pol.roles.all() if g.name.startswith(GROUP_PREFIX)}
        # Le nom et la description DÉCLARÉS par l'app — sa card, sinon sa surface ou sa
        # déclaration d'outil sans page (2026-10-13 : une table de secours recopiait la
        # description ici, et dérivait) : son identité commune (`app_registry.app_identity`,
        # 2026-10-16). Le nom depuis le 2026-10-20 : la ligne affichait la clé.
        identity = app_identity(pol.app_id)
        by_group.setdefault(app_group(pol.app_id), []).append({
            'app_id': pol.app_id,
            'label': identity['label'],
            'description': identity['description'],
            'min_tier': pol.min_tier,
            'cells': [{'role': k, 'active': (k in active)} for k, _ in ROLES.items()],
        })
    # Sections ordonnées (puis tout groupe non prévu).
    ordered = APP_GROUP_ORDER + [g for g in by_group if g not in APP_GROUP_ORDER]
    groups = [{'name': g, 'rows': by_group[g]} for g in ordered if by_group.get(g)]

    context = {
        'groups': groups,
        'role_keys': role_keys,
        'ncols': len(role_keys) + 2,  # nom + rôles + tier
        # 'anonymous' est le plancher → inutile comme tier MINIMAL (équivalent à « aucun »).
        'tier_choices': [(v, l) for v, l in TIER_CHOICES if v != 'anonymous'],
        'list_target': '.aam-row', 'list_scope': '.wama-settings-table', 'sort_options': (),
        'placeholder': 'Rechercher une application…',
        'volet': VOLET_AUCUN,                   # matrice pleine largeur, cf. login_view
    }
    return render(request, 'accounts/app_access_matrix.html', context)


@admin_required
@require_POST
def app_access_toggle(request):
    """AJAX: modifie une cellule du tableau d'accès (role/min_tier d'une app)."""
    from wama.accounts.models import AppAccessPolicy
    from wama.accounts.permissions import ROLES, GROUP_PREFIX
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    app_id = data.get('app_id')
    if not app_id:
        return JsonResponse({'error': 'app_id manquant'}, status=400)
    pol, _ = AppAccessPolicy.objects.get_or_create(app_id=app_id)

    field = data.get('field')
    if field == 'role':
        role = data.get('role')
        if role not in ROLES:
            return JsonResponse({'error': f"Rôle inconnu : {role}"}, status=400)
        group, _ = Group.objects.get_or_create(name=GROUP_PREFIX + role)
        if data.get('enabled'):
            pol.roles.add(group)
        else:
            pol.roles.remove(group)
    elif field == 'min_tier':
        pol.min_tier = data.get('value', '') or ''
        pol.save(update_fields=['min_tier'])
    else:
        return JsonResponse({'error': 'champ invalide'}, status=400)

    return JsonResponse({'success': True})


@admin_required
def usage_limits(request):
    """Les LIMITES des comptes (2026-12-02, demande de Fabien) : pour chaque limite déclarée
    (`accounts.limits.LIMITS`), la règle de tout le monde, puis celles qui la surchargent par rôle,
    entité, projet et compte. Une case vide hérite ; elle montre de quoi. Les réglages d'INSTANCE
    (2026-12-15 : plage et intervalles des tests automatiques) valent pour tout le monde, une ligne
    chacun. Depuis le 2026-12-23 (Fabien : « des sections claires »), la page se lit par SECTION
    déclarée (`limits.page_sections`) : ses réglages d'instance, puis le tableau de ses limites par
    sujet."""
    from wama.accounts import limits
    return render(request, 'accounts/usage_limits.html', {
        'page_sections': limits.page_sections(),
        'notice_days': limits.notice_days(),
        'list_target': '.limit-row', 'list_scope': '.wama-settings-table', 'sort_options': (),
        'placeholder': 'Rechercher un réglage, une entité, un projet, un compte…', 'translate': '0',
        'volet': VOLET_AUCUN,                   # tableau pleine largeur, cf. la matrice d'accès
    })


@admin_required
@require_POST
def usage_limit_set(request):
    """AJAX : pose ou retire UNE règle (`limits.set_rule`) et rend ce dont chaque case hérite
    désormais — une règle générale change ce que montrent toutes les autres."""
    from wama.accounts import limits
    try:
        data = json.loads(request.body)
        done = limits.set_rule(request.user, data.get('subject_type'), data.get('subject_id'),
                               data.get('key'), data.get('value'))
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
    except limits.LimitRefused as refusal:
        return JsonResponse({'success': False, 'error': str(refusal)}, status=400)
    return JsonResponse({'success': True, **done, 'inherited': limits.inherited_values()})


def _email_taken(email, exclude_pk=None) -> bool:
    """L'email est-il déjà porté par un AUTRE compte ? Le refus est le même à l'ajout et à la
    modification d'un compte."""
    others = User.objects.filter(email=email)
    if exclude_pk is not None:
        others = others.exclude(pk=exclude_pk)
    return others.exists()


def _password_refusal(password, user):
    """Ce que les validateurs (`AUTH_PASSWORD_VALIDATORS`) reprochent à un mot de passe posé par
    un administrateur, ou None. Le même contrôle à l'ajout et à la modification d'un compte
    (l'ajout n'en faisait aucun jusqu'au 2026-10-26)."""
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError
    try:
        validate_password(password, user)
    except ValidationError as e:
        return ' '.join(e.messages)
    return None



@admin_required
def user_add(request):
    """Add a new user."""
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        password = request.POST.get('password', '')
        role = request.POST.get('role', 'user')

        # Validation
        if not username:
            return JsonResponse({'success': False, 'error': 'Le nom d\'utilisateur est requis'})

        if User.objects.filter(username=username).exists():
            return JsonResponse({'success': False, 'error': 'Ce nom d\'utilisateur existe déjà'})

        if email and _email_taken(email):
            return JsonResponse({'success': False, 'error': 'Cet email est déjà utilisé'})

        # Le compte n'existe pas encore : les validateurs le lisent sur une instance non
        # enregistrée (ressemblance avec l'identifiant, le nom, l'email).
        refusal = password and _password_refusal(password, User(
            username=username, email=email, first_name=first_name, last_name=last_name))
        if refusal:
            return JsonResponse({'success': False, 'error': refusal})

        try:
            # Create user
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password if password else None,
                first_name=first_name,
                last_name=last_name,
            )

            if not password:
                user.set_unusable_password()
                user.save()

            # Le RÔLE choisi pose le NIVEAU, et le niveau ses drapeaux Django
            # (`permissions.set_account_tier`, décision de Fabien du 2026-10-21) — plus aucun
            # groupe hérité.
            from wama.accounts.permissions import set_account_tier
            set_account_tier(user, TIER_OF_ROLE.get(role, 'utilisateur'))

            return JsonResponse({
                'success': True,
                'message': f'Utilisateur {username} créé avec succès',
                'user_id': user.id
            })

        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})

    return JsonResponse({'success': False, 'error': 'Méthode non autorisée'})


@admin_required
@require_GET
def user_contents(request, user_id):
    """Ce que contient un compte, en comptes par famille — la fenêtre « Supprimer » (`closure.inventory`)."""
    from .closure import inventory
    return JsonResponse({'success': True, **inventory(get_object_or_404(User, id=user_id), request.user)})


@admin_required
@require_POST
def user_delete(request, user_id):
    """SUPPRIMER un compte avec les choix de l'administrateur (`closure.close`) : ce qui est partagé change de
    propriétaire, le reste est examiné, transféré ou supprimé ; le compte est fermé aussitôt et part quand plus rien
    n'attend. Jusqu'au 2026-12-29, un simple `user.delete()` : tout partait d'un coup, le partagé compris."""
    from .closure import ClosureRefused, close
    account = get_object_or_404(User, id=user_id)
    try:
        report = close(request.user, account, request.POST.get('choice') or '',
                       request.POST.get('recipient') or '', force=request.POST.get('force') == '1',
                       personal=request.POST.get('personal') == '1')
    except ClosureRefused as refusal:
        return JsonResponse({'success': False, 'error': str(refusal)})
    return JsonResponse({'success': True, **report,
                         'message': f"Compte {report['username']} fermé, sa suppression est en cours. "
                                    "Vous serez prévenu quand elle sera finie, ou s'il reste un choix à faire."})


@login_required
@require_GET
def account_review(request, user_id):
    """Ce que laisse un compte supprimé, UNE tuile par élément, à garder ou à rejeter (`closure_review`) — pour un
    administrateur ou un responsable de l'unité de ce compte."""
    from wama.common.services.journal import TRIS

    from .closure_review import AT_ONCE, ReviewRefused, board
    try:
        found = board(request.user, user_id)
    except ReviewRefused as refusal:
        return render(request, 'accounts/account_review_over.html', {'over': str(refusal), 'volet': VOLET_AUCUN}, status=404)
    return render(request, 'accounts/account_review.html', {
        **found, 'at_once': AT_ONCE, 'scopes': {tile['key']: tile['scopes'] for tile in found['tiles']},
        'facets': [{'cle': 'famille', 'label': 'Famille', 'tous': 'Toutes'}, {'cle': 'nature', 'label': 'Nature', 'tous': 'Toutes'}],
        'placeholder': 'Rechercher un élément (nom, famille…)', 'translate': '0',
        'sort_options': [('since:desc', TRIS['recent']), ('since:asc', TRIS['oldest']), ('name:asc', TRIS['name']), ('family:asc', 'Famille')],
        'volet': volet(actions=False)})


@login_required
@require_POST
def account_review_decide(request, user_id):
    """POST `keys` (répété), `keep` (1|0), `scope`, `everywhere` (1 : chez ceux qui l'ont aussi) — garder ou rejeter des éléments d'une revue (`closure_review.decide`)."""
    from .closure_review import ReviewRefused, decide
    try:
        return JsonResponse({'ok': True, **decide(request.user, user_id, request.POST.getlist('keys'),
                                                  request.POST.get('keep') == '1', request.POST.get('scope') or '',
                                                  request.POST.get('everywhere') == '1')})
    except ReviewRefused as refusal:
        return JsonResponse({'ok': False, 'reason': str(refusal)})


@admin_required
def user_update_role(request, user_id):
    """Update a user's role."""
    if request.method == 'POST':
        try:
            user = get_object_or_404(User, id=user_id)
            new_role = request.POST.get('role', 'user')

            # Prevent changing anonymous user role
            if user.username == 'anonymous':
                return JsonResponse({'success': False, 'error': 'Le rôle de l\'utilisateur anonymous ne peut pas être modifié'})

            # Prevent removing your own admin role
            if user == request.user and new_role != 'admin':
                return JsonResponse({'success': False, 'error': 'Vous ne pouvez pas retirer votre propre rôle admin'})

            # Le RÔLE pose le NIVEAU, et le niveau ses drapeaux Django (`set_account_tier`) —
            # décision de Fabien du 2026-10-21 : le niveau est la seule source. Les groupes
            # hérités `admin` / `dev` / `user` ne s'écrivent plus (ils sont retirés) ; les rôles
            # MÉTIER `role:*` ne sont pas touchés.
            from wama.accounts.permissions import set_account_tier
            set_account_tier(user, TIER_OF_ROLE.get(new_role, 'utilisateur'))

            return JsonResponse({
                'success': True,
                'message': f'Rôle de {user.username} mis à jour vers {new_role}'
            })

        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})

    return JsonResponse({'success': False, 'error': 'Méthode non autorisée'})


@admin_required
@require_POST
def user_edit(request, user_id):
    """AJAX : un administrateur met à jour l'IDENTITÉ d'un compte — prénom, nom, email, et le mot
    de passe d'un compte LOCAL — sans se connecter à ce compte (2026-10-26, demande de Fabien).

    Le niveau et les rôles métier ont déjà leurs gestes sur la ligne. L'identifiant ne change pas :
    il décide de la nature du compte (`account_kind`) et c'est l'`uid` de l'annuaire.
    Le mot de passe ne se pose que sur un compte qui en a DÉJÀ un : un compte de l'annuaire (mot
    de passe inutilisable) en recevrait un second, que `ModelBackend` accepterait à côté du LDAP.
    """
    from django.contrib.auth import update_session_auth_hash
    from django.core.exceptions import ValidationError

    user = get_object_or_404(User, id=user_id)
    if user.username == ANONYMOUS_USERNAME:
        return JsonResponse({'success': False, 'error': "Le compte anonymous ne se modifie pas"},
                            status=400)
    for field in IDENTITY_FIELDS:
        setattr(user, field, request.POST.get(field, '').strip())
    try:
        # Longueurs et format d'email : ceux que déclare le modèle, rien de réécrit ici.
        user.clean_fields(exclude=[f.name for f in User._meta.fields if f.name not in IDENTITY_FIELDS])
    except ValidationError as e:
        return JsonResponse({'success': False,
                             'error': ' '.join(m for msgs in e.message_dict.values() for m in msgs)},
                            status=400)
    if user.email and _email_taken(user.email, exclude_pk=user.pk):
        return JsonResponse({'success': False, 'error': 'Cet email est déjà utilisé'}, status=400)

    fields = list(IDENTITY_FIELDS)
    password = request.POST.get('password', '')
    if password:
        if not user.has_usable_password():
            return JsonResponse({'success': False, 'error': (
                "Ce compte n'a pas de mot de passe local (compte de l'annuaire ou sans mot de "
                "passe) : il ne peut pas en recevoir un ici.")}, status=400)
        refusal = _password_refusal(password, user)
        if refusal:
            return JsonResponse({'success': False, 'error': refusal}, status=400)
        user.set_password(password)
        fields.append('password')
    # RESPONSABLE DES UNITÉS (marche M3, 2026-12-23) : posé ici, avec le reste du compte — le
    # formulaire le dit par `managed_units_shown`, un appel qui ne l'envoie pas n'y touche pas.
    managed = request.POST.getlist('managed_units')
    if request.POST.get('managed_units_shown') == '1':
        from wama.common.models import OrgUnit
        unknown = [v for v in managed if OrgUnit.resolve_qualified(v) is None]
        if unknown:
            return JsonResponse({'success': False, 'error': f"Unité inconnue : {unknown[0]}"},
                                status=400)
    user.save(update_fields=fields)
    if request.POST.get('managed_units_shown') == '1':
        from .permissions import set_managed_units
        set_managed_units(user, managed)
    if password and user == request.user:
        update_session_auth_hash(request, user)     # l'administrateur reste connecté
    return JsonResponse({'success': True, 'message': f'Compte {user.username} mis à jour'})


@admin_required
def user_toggle_active(request, user_id):
    """Le bouton « Activer » / « Désactiver » d'une ligne. OUVRIR un compte passe par
    `moderation.activate_accounts`, la fonction de la sélection, de la supervision et de l'assistant
    (2026-12-04) : elle était réécrite ici, avec une protection plus étroite."""
    from .moderation import activate_accounts
    from .permissions import is_guest_account
    if request.method == 'POST':
        try:
            user = get_object_or_404(User, id=user_id)

            # Prevent deactivating yourself
            if user == request.user:
                return JsonResponse({'success': False, 'error': 'Vous ne pouvez pas vous désactiver vous-même'})

            # Un compte de service pour visiteur (`anonymous`, une identité de session) ne se touche pas
            if is_guest_account(user):
                return JsonResponse({'success': False,
                                     'error': f"Le compte {user.username} ne peut pas être modifié"})

            if user.is_active:
                user.is_active = False
                user.save()
            else:
                activate_accounts([user], protected=[request.user])

            status = 'activé' if user.is_active else 'désactivé'
            return JsonResponse({
                'success': True,
                'message': f'Utilisateur {user.username} {status}',
                'is_active': user.is_active
            })

        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})

    return JsonResponse({'success': False, 'error': 'Méthode non autorisée'})


# ── Sélection de comptes et annuaire (2026-11-25, `PROFILES_PERMISSIONS §1.12`) ──────────────────
# Activer une sélection, retrouver les personnes d'une unité de l'annuaire, pré-inscrire celles
# qui n'ont pas de compte. Les trois gestes ont leur outil d'assistant (`tool_api.activate_accounts`,
# `list_directory_accounts`, `preregister_accounts`), qui appelle les mêmes fonctions.

def _json_list(request, key: str):
    """La liste `key` du corps JSON d'une requête, ou None si le corps n'en est pas un."""
    try:
        values = json.loads(request.body or b'{}').get(key)
    except (json.JSONDecodeError, AttributeError):
        return None
    return values if isinstance(values, list) else None


@admin_required
def user_details(request, user_id):
    """AJAX : la FICHE d'un compte, pour le volet droit de la page des utilisateurs (2026-11-26,
    demande de Fabien) — son état, ce que son profil garde de l'annuaire et ce qu'il en a
    choisi, ses rôles (tenus, demandés), puis les faits de la constellation : unité, projets,
    partages, apports, activité, et ce qui le relie aux autres (`constellation.person_card`)."""
    from .constellation import person_card
    from .directory_consent import applies, state
    from .role_requests import requestable_roles
    user = get_object_or_404(User.objects.select_related('profile'), id=user_id)
    card = person_card(user.pk)
    if card is None:
        return JsonResponse({'success': False, 'error': 'compte introuvable'}, status=404)
    return JsonResponse({
        'success': True, 'card': card, 'email': user.email,
        # `proposed={}` : la fiche dit ce que WAMA GARDE, elle n'interroge pas l'annuaire.
        'directory': state(user, proposed={}) if applies(user) else [],
        'directory_account': applies(user),
        'roles': [role for role in requestable_roles(user) if role['held'] or role['pending']],
        'constellation_url': reverse('accounts:user-constellation'),
    })


@admin_required
@require_POST
def users_activate(request):
    """AJAX : active les comptes INACTIFS de la sélection (`ids`) — pré-inscrits, en attente ou
    désactivés. Chacun reçoit son message de bienvenue, comme par le bouton de sa ligne."""
    from .moderation import activate_accounts
    ids = _json_list(request, 'ids')
    if ids is None:
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
    chosen = User.objects.filter(pk__in=[i for i in ids if isinstance(i, int)]).order_by('username')
    report = activate_accounts(chosen, protected=[request.user])
    return JsonResponse({'success': True, **report,
                         'message': f"{len(report['activated'])} compte(s) activé(s)"})


@admin_required
def directory_lookup(request):
    """AJAX : les unités de l'annuaire que désigne `q`, et leurs personnes avec l'état de leur
    compte WAMA. LECTURE SEULE, et par la liste fermée de `directory.person_attributes`."""
    from . import directory
    try:
        found = directory.lookup(request.GET.get('q', ''))
    except directory.DirectoryUnavailable as exc:
        return JsonResponse({'success': False, 'error': str(exc)})
    return JsonResponse({'success': True, **found, 'states': directory.state_labels(),
                         'absent': directory.STATE_ABSENT})


@admin_required
@require_POST
def directory_preregister(request):
    """AJAX : pré-inscrit (comptes INACTIFS, sans mot de passe local, sans rôle, personne n'est
    prévenu) les identifiants `usernames` que l'annuaire connaît et qui n'ont pas de compte."""
    from . import directory
    usernames = _json_list(request, 'usernames')
    if usernames is None:
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
    try:
        report = directory.preregister([u for u in usernames if isinstance(u, str)])
    except ValueError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)
    except directory.DirectoryUnavailable as exc:
        return JsonResponse({'success': False, 'error': str(exc)})
    logger.info('[comptes] %s a pré-inscrit %s compte(s)', request.user, len(report['created']))
    return JsonResponse({'success': True, **report,
                         'message': f"{len(report['created'])} compte(s) pré-inscrit(s), inactifs"})


# ── Le PARTAGE d'une app (2026-11-02, dans un mode de partage depuis le 2026-12-30, `accounts.app_access`) ─────
# La demande, l'accord, la réponse et le retrait passent par le service ; la page de la demande
# est celle des demandes d'accès d'une card (`common/access_request.html`), où mène la
# notification. Chaque geste a son outil d'assistant (`tool_api.*_app_access`).

def _app_access_reply(run):
    from .app_access import AccessRefused
    try:
        return JsonResponse({'done': True, **(run() or {})})
    except AccessRefused as exc:
        return JsonResponse({'done': False, 'reason': str(exc)})


def _grant_family(grant):
    """Le module qui TRANCHE une ligne `AccessGrant`, par sa famille (`kind`) — une app du bac à
    sable, un rôle métier. Chacun rend `can_grant`, `answer`, `request_summary` ; la page et la
    réponse d'une demande sont les mêmes pour toutes."""
    from . import app_access, role_requests
    return {app_access.KIND_APP: app_access,
            role_requests.KIND_ROLE: role_requests}.get(getattr(grant, 'kind', None))


def _requested_grant(pk):
    from .models import AccessGrant
    grant = AccessGrant.objects.filter(pk=pk).select_related('granted_by').first()
    return (grant, _grant_family(grant)) if grant is not None else (None, None)


@login_required
def app_access_request_page(request, pk: int):
    """Une DEMANDE — d'accès à une app du bac à sable, ou d'un rôle métier : ce qui est demandé,
    par qui ; Accepter / Refuser pour qui en décide, l'état pour le demandeur. Personne d'autre
    ne la voit."""
    from django.http import Http404
    grant, family = _requested_grant(pk)
    if family is None:
        raise Http404
    decider = family.can_grant(request.user, grant.element_id)
    if not (decider or grant.subject_id == request.user.pk):
        raise Http404
    requester = grant.subject_user()
    summary = family.request_summary(grant)
    return render(request, 'common/access_request.html', {
        'grant': grant, 'is_owner': decider, 'app_grant': True,
        'requester': requester.get_username() if requester else f'#{grant.subject_id}',
        'element_label': summary['label'], 'element_app': summary['app'],
        'what': summary['what'], 'waiting': summary['waiting'],
        # Le mode s'accorde à la réponse : celui qui est demandé, ou un autre.
        'modes': (family.offered_modes(grant.element_id) if hasattr(family, 'offered_modes') else []),
        'asked_mode': grant.mode,
        'answer_url': reverse('accounts:app-access-answer', args=[grant.pk]),
        'volet': VOLET_AUCUN,
    })


@login_required
@require_POST
def app_access_answer(request, pk: int):
    """POST `accept` (1|0), `mode` (une app : celui qu'on accorde) — qui décide de la demande (auteur de l'app
    ou administrateur ; un administrateur pour un rôle) y répond."""
    grant, family = _requested_grant(pk)
    if family is None:
        return JsonResponse({'done': False, 'reason': 'demande introuvable'}, status=404)
    chosen = {'mode': request.POST['mode']} if request.POST.get('mode') and hasattr(family, 'offered_modes') else {}
    return _app_access_reply(lambda: family.answer(request.user, grant,
                                                   request.POST.get('accept') in ('1', 'true'), **chosen))


@login_required
@require_POST
def role_request(request):
    """POST `role` (+ `reason`) — la personne demande un rôle métier ; un administrateur valide."""
    from .role_requests import request_role
    return _app_access_reply(lambda: {'id': request_role(
        request.user, request.POST.get('role') or '', request.POST.get('reason') or '').pk})


# ── Mes données d'annuaire (2026-11-25, `accounts/directory_consent.py`) ─────────────────────────
# Ce que l'annuaire propose d'ajouter au profil se choisit avec la personne : au panneau d'accueil
# de sa première connexion, puis depuis son profil. Outils : `tool_api.get_my_directory_data`,
# `set_my_directory_data`.

@login_required
def directory_data(request):
    """GET : l'état de chaque donnée (choix, valeur gardée, valeur proposée par l'annuaire) et
    les rôles métier que la personne peut demander. POST JSON `{accept: […], decline: […]}` : son
    choix ; `{acknowledge: true}` : elle a vu le panneau et ne change rien."""
    from . import directory_consent as consent
    from .role_requests import requestable_roles
    user = request.user
    if not consent.applies(user):
        return JsonResponse({'success': False,
                             'error': "Ce compte n'est pas un compte d'annuaire."}, status=400)
    if request.method == 'POST':
        try:
            body = json.loads(request.body or b'{}')
            if not isinstance(body, dict):
                raise ValueError('JSON invalide')
            if body.get('accept') or body.get('decline'):
                rows = consent.decide(user, body.get('accept') or (), body.get('decline') or ())
            else:
                consent.acknowledge(user)
                rows = consent.state(user)
        except (ValueError, TypeError) as exc:
            return JsonResponse({'success': False, 'error': str(exc)}, status=400)
    else:
        rows = consent.state(user)
    return JsonResponse({'success': True, 'data': rows, 'roles': requestable_roles(user),
                         'answered': not consent.pending(user)})


@login_required
@require_POST
def welcome_done(request):
    """POST — la personne a terminé ou passé la présentation (`welcome.dismiss`). Ses données
    d'annuaire ont leur propre réponse (`directory_data`)."""
    from . import welcome
    welcome.dismiss(request.user)
    return JsonResponse({'success': True})


@login_required
@require_http_methods(['GET', 'POST'])
def app_access_request(request):
    """POST `app` (+ `reason`, `mode`) — un développeur demande une app du bac à sable. GET : ce que la
    personne peut encore demander, métiers compris (`access_options`, le « + » d'« Applications »)."""
    from .access_options import access_options
    from .app_access import request_access
    if request.method == 'GET':
        return JsonResponse(access_options(request.user))
    return _app_access_reply(lambda: {'id': request_access(
        request.user, request.POST.get('app') or '', request.POST.get('reason') or '',
        mode=request.POST.get('mode') or 'read').pk})


@login_required
@require_POST
def app_access_grant(request):
    """POST `app`, `username` (identifiant ou adresse e-mail), `mode` — l'auteur ou un administrateur partage
    l'app avec une personne."""
    from .app_access import find_beneficiary, grant_access
    return _app_access_reply(lambda: {'id': grant_access(
        request.user, request.POST.get('app') or '', find_beneficiary(request.POST.get('username'), request.user),
        mode=request.POST.get('mode') or 'read').pk})


@login_required
@require_POST
def app_access_revoke(request, pk: int):
    """L'auteur ou un administrateur retire un partage."""
    from .app_access import revoke
    from .models import AccessGrant
    grant = AccessGrant.objects.filter(pk=pk, kind='app').first()
    if grant is None:
        return JsonResponse({'done': False, 'reason': 'accès introuvable'}, status=404)
    return _app_access_reply(lambda: {'id': revoke(request.user, grant).pk})
