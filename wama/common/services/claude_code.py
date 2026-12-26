"""
Appel de Claude Code en mode headless, SUR L'ABONNEMENT du titulaire.

CE QUE CE MODULE EST, ET N'EST PAS. Ce n'est **pas** un fournisseur LLM de plus : il ne
passe ni par LiteLLM, ni par `llm_chat()`, et il ne consomme **pas** `ANTHROPIC_API_KEY`.
C'est un OUTIL qui délègue une tâche de développement à Claude Code — lequel apporte ses
propres capacités (lecture du dépôt, recherche, exécution) que WAMA n'a pas. D'où sa place
dans `services/` et son exposition par `tool_api`, et non dans `llm_utils`.

  • provider « claude » de l'assistant  →  API Anthropic via LiteLLM, facturée à la requête
  • CE module                            →  abonnement Claude, crédit mensuel inclus

⚠⚠ LE PIÈGE CENTRAL — `ANTHROPIC_API_KEY` DOIT ÊTRE RETIRÉE DE L'ENVIRONNEMENT.
Claude Code résout son authentification dans cet ordre : `ANTHROPIC_API_KEY`, puis
`apiKeyHelper`, puis `CLAUDE_CODE_OAUTH_TOKEN`, puis les identifiants d'abonnement. Or WAMA
renseigne `ANTHROPIC_API_KEY` dans son `.env` (pour LiteLLM). Hériter de l'environnement du
process Django ferait donc **facturer l'API** en croyant utiliser l'abonnement — un
sur-coût silencieux, jamais signalé nulle part. L'environnement du sous-processus est pour
cette raison construit **explicitement**, jamais hérité.

⚠ CONTRAINTE D'INFRASTRUCTURE MESURÉE (2026-08-21). Django tourne dans WSL2 ; le CLI, lui,
est un binaire **Windows** (`~/.local/bin/claude.exe`, PE32+). L'interop WSL sait le lancer,
mais **seulement avec un environnement propre** : en héritant de l'environnement complet,
l'appel échoue sur `C:/Program: No such file or directory`. La construction explicite de
l'environnement résout donc le piège de facturation ET cette panne — c'est la même ligne.

⚠ Bug amont connu : le rafraîchissement du jeton OAuth échoue en mode non-interactif
(~10-15 min). D'où des invocations COURTES et bornées par un délai, jamais une session
longue.

⚠⚠ CE QUI GOUVERNE LE COÛT : LE CACHE, PAS LA REPRISE DE SESSION — MESURÉ le 2026-08-31.

La note précédente (21/08) affirmait « ~0,99 $ par invocation, le contexte est rechargé à
chaque fois » et en tirait qu'une question triviale coûte presque autant qu'une vraie.
**C'est le cas FROID, pas le cas courant.** Trois appels identiques (« réponds uniquement
par le mot OK »), même dépôt, à la suite :

    A. appel frais, cache FROID   0,538 $   (création du cache)
    B. appel `--resume A`         0,392 $   (RE-création : 38 457 tokens ephemeral_1h)
    C. appel frais, cache CHAUD   0,033 $   (LECTURE de 53 143 tokens) ← 6 % de A

Trois conséquences, dont deux contre-intuitives :
  • **le cache de prompt (TTL 1 h) traverse les invocations** : deux appels rapprochés
    partagent le préfixe, et le second coûte ~6 % du premier. Le coût réel d'un usage
    conversationnel est donc de l'ordre de 0,03 $, pas de 0,99 $ ;
  • **`--resume` est le MAUVAIS levier** — testé précisément pour ça, et réfuté : la
    session reprise construit un préfixe DIFFÉRENT (elle inclut le tour précédent), donc
    elle rate le cache partagé et recrée le sien. Elle coûte 73 % d'un appel froid, soit
    **douze fois** un appel frais à cache chaud. Ne pas l'implémenter en croyant amortir ;
  • ce qui coûte, c'est le PREMIER appel après une heure de silence. Espacer les questions
    est plus cher que les enchaîner — l'inverse de l'intuition.

`total_cost_usd` est l'équivalent API rapporté par le CLI ; sur abonnement la dépense est
imputée au crédit mensuel inclus, pas facturée à la requête. Il reste le bon indicateur
RELATIF, et il est remonté à l'appelant pour ça.

⚠ La garde admin (`subscription_allowed`) reste justifiée — mais par l'ACCÈS AU DÉPÔT et le
crédit partagé, pas par un « 1 $ le message » qui n'est vrai qu'à froid.

⭐ JETON PERSONNEL (2026-09-15, même règle que les clés d'API — Fabien) : un utilisateur connecté
utilise SON abonnement, par le jeton `claude setup-token` enregistré sur « Mes connexions » (source
`claude_code`, chiffré). Sans jeton, `demander()` REFUSE avant de lancer le CLI : sinon le CLI
retomberait sur les identifiants de la machine, c'est-à-dire l'abonnement d'une autre personne.
Le jeton du `.env` et les identifiants de la machine ne servent qu'aux appels SANS utilisateur.

⚠⚠ LE CLI EST UN BINAIRE WINDOWS LANCÉ DEPUIS WSL — MESURÉ le 2026-10-23 : l'interop ne transmet
au processus Windows QUE les variables nommées dans `WSLENV` (`FOO=x cmd.exe /c echo %FOO%` rend
`%FOO%` sans elle, `x` avec). Le jeton personnel posé dans l'environnement n'atteignait donc PAS
le CLI, qui retombait en silence sur les identifiants de la machine — l'abonnement d'une autre
personne, exactement ce que la règle ci-dessus interdit. `_environnement` nomme désormais ses
secrets dans `WSLENV` quand le CLI est Windows (`_crosses_to_windows`).

⭐ LES OUTILS DE WAMA PAR MCP (2026-10-23, ROADMAP §8d 5 : « Claude Code = un FOURNISSEUR comme les
autres : il consomme les outils WAMA par MCP ») : pour un utilisateur, le CLI reçoit la surface
`wama` du serveur MCP de WAMA (`--mcp-config`, seule config MCP lue : `--strict-mcp-config`), à
l'adresse du registre (`mcp_client.surface_url`), authentifiée par le jeton d'API du compte
(`mcp_client.api_key`, transmis par l'environnement, jamais en clair sur la ligne de commande),
et ses outils sont autorisés (`mcp__wama`). Chaque appel passe par LA porte `execute_tool`, avec les
droits du compte : rien n'est recopié ici. Sans utilisateur, pas de surface — pas de compte.
La surface `wama-dev` n'est PAS passée : elle porte `dev_claude_code` lui-même (une délégation
qui se relancerait) ; la délégation de développement est celle de l'assistant (`mcp_client`).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

#: Délai maximal d'une invocation, en secondes. Borné par intention (cf. le bug OAuth
#: ci-dessus) : mieux vaut plusieurs tâches courtes qu'une session qui meurt sans rien rendre.
DELAI_DEFAUT = 300
DELAI_MAX = 900

#: Au-delà, l'invite ne part plus en ARGUMENT de la commande mais par l'ENTRÉE STANDARD du CLI
#: (`claude -p` la lit quand aucune invite ne lui est donnée). Mesuré le 2026-12-25 : l'arbitre d'un
#: concile — la question, quatre avis et leurs relectures — échouait en « claude.exe: Invalid
#: argument », la ligne de commande d'un binaire Windows étant bornée à 32 767 caractères ; le
#: concile se rabattait sur un arbitre local occupé et rendait « Arbitre en échec ». Sous le seuil,
#: rien ne change : la voie éprouvée reste l'argument.
PROMPT_ARG_CHARS = 20_000

#: Outils autorisés par défaut : LECTURE SEULE. Un appel déclenché depuis une conversation
#: (Discord, assistant) ne doit pas pouvoir modifier le dépôt sans une intention explicite.
#: `--tools` les rend SEULS disponibles. `--allowedTools` ne fait qu'AJOUTER des autorisations à celles
#: du dépôt, dont `.claude/settings.json` accorde `Edit`, `Write` et `Bash(python:*)` : une tâche « en
#: lecture » écrivait (mesuré le 2026-12-26 : fichier créé sans `--tools`, outil absent avec).
OUTILS_LECTURE = ('Read', 'Grep', 'Glob')

#: Git en LECTURE pour toute tâche Claude Code que WAMA lance (décision de Fabien, 2026-12-26 : « pour
#: git, l'assistant ne sait que consulter, pas commiter ni pusher »). Deux barrières :
#:   1. le CLI refuse ces commandes (`--disallowedTools` l'emporte sur toute règle d'autorisation, celles
#:      du dépôt comprises : `Bash(git -C *)` y laissait passer `git -C . commit`), sur ses DEUX shells et
#:      par `rtk`, le relais qu'autorise le dépôt (huitième relecture à neuf, 2026-12-26) ;
#:   2. git lui-même refuse de bouger une référence et de pousser : l'environnement de la tâche branche
#:      les hooks de `scripts/git-hooks-read-only/` (`core.hooksPath`, par variables — rien n'est
#:      installé, et un `git` lancé hors de WAMA ne les voit jamais).
#: Ce qui reste, et se DIT : la liste est par préfixe. Un script lancé par la tâche peut appeler git
#: autrement — un commit y est encore refusé par la barrière 2, un `checkout` de fichier ou une option
#: qui retire les hooks (`-c core.hooksPath=`, `push --no-verify`) ne l'est plus par aucune.
_GIT_WRITING = ('-C', '-c', '--git-dir', '--work-tree', '--exec-path', 'add', 'am', 'apply', 'branch',
                'checkout', 'cherry-pick', 'clean', 'commit', 'commit-tree', 'config', 'fetch', 'merge', 'mv',
                'pull', 'push', 'rebase', 'reset', 'restore', 'revert', 'rm', 'stash', 'switch', 'tag',
                'remote', 'update-index', 'update-ref', 'worktree')
#: Les relais que le dépôt autorise et qui lanceraient l'une d'elles, et `gh`, qui écrit à distance sans
#: passer par aucun hook (neuvième relecture à neuf, 2026-12-26).
_GIT_RELAYS = ('rtk proxy git', 'rtk err git', 'rtk summary git', 'xargs', 'gh', 'gh.exe', 'rtk gh')
GIT_WRITE_RULES = tuple(f'{shell}({relay}git {verb}:*)' for shell in ('Bash', 'PowerShell')
                        for relay in ('', 'rtk ') for verb in _GIT_WRITING
                        ) + tuple(f'{shell}({relay}:*)' for shell in ('Bash', 'PowerShell')
                                  for relay in _GIT_RELAYS)
GIT_READ_ONLY_ENV = {'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'core.hooksPath',
                     'GIT_CONFIG_VALUE_0': 'scripts/git-hooks-read-only'}

#: Emplacements où chercher le CLI, dans l'ordre. Le `.exe` Windows est cité parce que
#: c'est la configuration réelle de cet hôte ; une installation WSL native le supplanterait.
_CANDIDATS = (
    'claude',                                              # PATH (installation WSL native)
    '/mnt/c/Users/fmoreau/.local/bin/claude.exe',           # binaire Windows, via interop
)


class ClaudeCodeIndisponible(RuntimeError):
    """Le CLI est absent ou inexploitable — message destiné à l'utilisateur."""


def subscription_allowed(user) -> bool:
    """
    Qui a le droit de consommer l'abonnement du titulaire — DOMICILE UNIQUE de la règle.

    Extraite du corps de `tool_api.ask_claude_code` le 2026-08-31, quand un DEUXIÈME
    appelant est apparu (le fournisseur « abonnement » de l'assistant, puis le geste
    `!code` de la passerelle). Trois copies de ce prédicat auraient dérivé : c'est
    exactement le cas que la règle « zéro duplication » vise, et une garde de sécurité
    qui dérive s'ouvre du côté qu'on a oublié de mettre à jour.

    Le rôle du compte n'a plus qu'UNE source depuis le 2026-10-21 : le NIVEAU du profil, que
    lit `permissions.is_developer` (les groupes Django `dev` / `admin` / `developpeur`, qui
    faisaient coexister deux vocabulaires depuis le relevé du 2026-08-21, sont retirés).
    """
    # Délègue depuis le 2026-09-15 au prédicat DOMICILE (`accounts.permissions.is_developer`),
    # qui a un second consommateur (outils MCP de développement). L'extraction a corrigé la
    # branche tier, qui lisait `profile.tier` — attribut inexistant (le champ est `account_tier`).
    from wama.accounts.permissions import is_developer
    return is_developer(user)


def chemin_cli() -> str:
    """Chemin du CLI Claude Code, ou lève une erreur explicite."""
    force = os.environ.get('WAMA_CLAUDE_CLI') or getattr(settings, 'WAMA_CLAUDE_CLI', '')
    if force:
        if not Path(force).exists():
            raise ClaudeCodeIndisponible(f"WAMA_CLAUDE_CLI pointe sur un fichier absent : {force}")
        return force

    for candidat in _CANDIDATS:
        trouve = shutil.which(candidat) if '/' not in candidat else (
            candidat if Path(candidat).exists() else None)
        if trouve:
            return trouve

    raise ClaudeCodeIndisponible(
        "Claude Code est introuvable. Installez-le côté WSL2 (`npm i -g @anthropic-ai/claude-code`) "
        "ou renseignez WAMA_CLAUDE_CLI avec le chemin du binaire."
    )


#: Source `external_sources` du jeton d'abonnement personnel (clé du profil).
SUBSCRIPTION_SOURCE = 'claude_code'


#: Nom du serveur MCP de WAMA dans la config passée au CLI — ses outils s'y appellent
#: `mcp__wama__<outil>`, et la règle `mcp__wama` les autorise tous (la porte reste `execute_tool`).
MCP_SERVER_NAME = 'wama'


def _crosses_to_windows(cli: str) -> bool:
    """Le CLI est-il un binaire Windows lancé depuis WSL (interop) ? Son environnement ne passe
    alors que par `WSLENV` (cf. l'en-tête)."""
    return os.name == 'posix' and str(cli).lower().endswith('.exe')


def _environnement(oauth_token: str | None = None, secrets: dict | None = None,
                   windows: bool = False) -> dict:
    """
    Environnement MINIMAL et EXPLICITE du sous-processus.

    Deux raisons, également impératives (cf. l'en-tête du module) :
      1. `ANTHROPIC_API_KEY` ne doit PAS être transmise, sinon l'API est facturée au lieu de
         l'abonnement — silencieusement ;
      2. l'interop WSL→Windows échoue avec l'environnement complet hérité.

    `oauth_token` : jeton PERSONNEL de l'utilisateur (profil). Sans utilisateur (`None`),
    `CLAUDE_CODE_OAUTH_TOKEN` de l'environnement est transmis s'il existe ; sinon le CLI retombe
    sur les identifiants d'abonnement déjà présents sur la machine.
    `secrets` : variables de plus (le jeton d'API WAMA de la surface MCP). `windows` : le CLI est
    un binaire Windows — les variables transmises sont NOMMÉES dans `WSLENV`, sinon l'interop les
    perd (mesuré le 2026-10-23).
    """
    env = {
        'PATH': os.environ.get('PATH_CLAUDE_CODE', '/usr/local/bin:/usr/bin:/bin'),
        'HOME': os.environ.get('HOME', '/root'),
        'LANG': 'C.UTF-8',
    }
    jeton = oauth_token if oauth_token is not None else os.environ.get('CLAUDE_CODE_OAUTH_TOKEN')
    if jeton:
        env['CLAUDE_CODE_OAUTH_TOKEN'] = jeton
    env.update({k: v for k, v in (secrets or {}).items() if v})
    env.update(GIT_READ_ONLY_ENV)
    passed = [k for k in ('CLAUDE_CODE_OAUTH_TOKEN', *(secrets or {}), *GIT_READ_ONLY_ENV) if env.get(k)]
    if windows and passed:
        env['WSLENV'] = ':'.join(passed)
    # ⚠ NE JAMAIS ajouter ANTHROPIC_API_KEY ici. Voir l'en-tête du module.
    return env


def declared_model_ids() -> tuple:
    """Identifiants de modèle que l'abonnement DÉCLARE (`ExternalSource.declared_models` de la
    source `claude_code`) — les seuls que `demander(model=…)` transmet au CLI."""
    from wama.common import external_sources
    return tuple(m[0] for m in external_sources.get(SUBSCRIPTION_SOURCE).declared_models)


def wama_mcp_config(user) -> tuple:
    """`(config JSON, {variable: jeton})` de la surface `wama` du serveur MCP pour `user` — ou
    `('', {})` sans utilisateur. L'en-tête d'autorisation NOMME la variable du jeton (celle du
    transport stdio du serveur, `mcp_server.TOKEN_ENV`), que le CLI développe : le jeton ne paraît
    jamais dans la liste des processus."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return '', {}
    from wama.common.services.mcp_client import api_key, surface_url
    from wama.common.services.mcp_server import SURFACE_WAMA, TOKEN_ENV
    # Le TOUR de l'assistant qui lance ce Claude (2026-12-03) : `--allowedTools mcp__wama` autorise
    # tous les outils et personne ne répond à une demande de permission en non-interactif — c'est
    # donc la surface qui garde une destruction ou une écriture durable jusqu'à l'accord de
    # l'utilisateur (`pending_actions.gate`). Sans tour (tâche détachée), elle la refuse.
    from wama.common.services.pending_actions import NO_TURN, TURN_HEADER, current_turn
    config = {'mcpServers': {MCP_SERVER_NAME: {
        'type': 'http', 'url': surface_url(SURFACE_WAMA),
        'headers': {'Authorization': 'Bearer ${' + TOKEN_ENV + '}',
                    TURN_HEADER: current_turn() or NO_TURN}}}}
    return json.dumps(config), {TOKEN_ENV: api_key(user)}


def prepare(prompt: str, *, outils=OUTILS_LECTURE, ecriture: bool = False, user=None,
            model: str = '', mcp: bool = True, by_stdin: bool = False) -> dict:
    """La commande du CLI et son environnement, GARDES COMPRISES — `{'argv', 'env'}` ou
    `{'error'}`. Partagée par l'appel SYNCHRONE (`demander`) et la tâche DÉTACHÉE de la surface
    de développement (`dev_tools.dev_claude_code`, 2026-10-12) : un modèle non déclaré, un profil
    « 100 % local » ou l'absence de jeton personnel se refusent au même endroit, quelle que soit
    la voie. Les paramètres sont ceux de `demander`.

    `by_stdin` : l'appelant sait donner l'invite par l'entrée standard — une invite plus longue que
    `PROMPT_ARG_CHARS` sort alors de la commande et revient dans `'input'` (None sinon)."""
    model = (model or '').strip()
    if model and model not in declared_model_ids():
        return {'error': f"Modèle « {model} » non déclaré pour l'abonnement Claude Code "
                         f"(déclarés : {', '.join(declared_model_ids())})."}
    oauth_token = None
    if user is not None and getattr(user, 'is_authenticated', False):
        from wama.model_manager.services.cloud_models import cloud_refusal
        refus = cloud_refusal(user, SUBSCRIPTION_SOURCE)
        if refus:
            return {'error': refus}
        from wama.accounts.api_keys import key_for, key_shape_error
        oauth_token = key_for(user, SUBSCRIPTION_SOURCE)
        if not oauth_token:
            return {'error': "Aucun jeton d'abonnement Claude enregistré : générez-le avec "
                             "`claude setup-token`, puis collez-le dans « Mes connexions »."}
        # Un jeton déposé AVANT le contrôle de forme (2026-10-26) peut être tronqué : le dire
        # ici plutôt que de laisser l'API répondre « 401 Invalid bearer token ».
        if key_shape_error(SUBSCRIPTION_SOURCE, oauth_token):
            # Le préfixe se lit sur la source, qui le DÉCLARE — jamais recopié ici.
            from wama.common import external_sources
            prefix = external_sources.get(SUBSCRIPTION_SOURCE).api_key_prefix
            return {'error': "Le jeton d'abonnement Claude de votre profil est incomplet (il ne "
                             f"commence pas par « {prefix} ») : régénérez-le avec "
                             "`claude setup-token`, puis recollez-le EN ENTIER dans "
                             "« Mes connexions »."}
    cli = chemin_cli()
    piped = by_stdin and len(prompt or '') > PROMPT_ARG_CHARS
    commande = [cli, '-p', *([] if piped else [prompt]), '--output-format', 'json']
    if model and model != 'default':
        # Un ALIAS du CLI (« the latest model ») : il suit les sorties de modèles tout seul.
        commande += ['--model', model]
    # Git en lecture (`GIT_WRITE_RULES`), AVANT `--allowedTools` : les deux listes sont variadiques.
    commande += ['--disallowedTools', *GIT_WRITE_RULES]
    # Les outils de WAMA, pour le compte (cf. l'en-tête) : la surface `wama`, seule config MCP lue.
    # `mcp=False` : AUCUN outil de WAMA — l'arbitre d'un council (`WAMA_HARNESS §7.4`, décision de
    # Fabien du 29/10) juge ce qu'on lui donne, il n'agit sur rien.
    mcp_config, mcp_secrets = wama_mcp_config(user) if mcp else ('', {})
    if mcp_config:
        commande += ['--mcp-config', mcp_config, '--strict-mcp-config']
    mcp_tools = [f'mcp__{MCP_SERVER_NAME}'] if mcp_config else []
    if not ecriture:
        # La vraie borne de la lecture (`OUTILS_LECTURE`) : aucun autre outil du CLI n'existe pour la
        # tâche. '' = aucun (l'arbitre d'un concile n'agit sur rien) ; les outils MCP n'en dépendent pas.
        commande += ['--tools', ','.join(dict.fromkeys(tool.split('(')[0] for tool in outils))]
    if not ecriture and (outils or mcp_tools):
        # Ceux-là s'exécutent sans demande de permission (personne n'y répondrait). Une liste VIDE ne
        # s'écrit pas : `--allowedTools` est variadique.
        commande += ['--allowedTools', *outils, *mcp_tools]
    elif mcp_tools:
        # En écriture, `--allowedTools` AJOUTE des règles : les outils de WAMA s'y autorisent.
        commande += ['--allowedTools', *mcp_tools]
    return {'argv': commande, 'input': prompt if piped else None,
            'env': _environnement(oauth_token, mcp_secrets, windows=_crosses_to_windows(cli))}


def read_output(raw: str) -> dict:
    """Le résultat d'une sortie `--output-format json` déjà écrite — celle d'une tâche détachée,
    lue dans son journal. Même lecture que l'appel synchrone (`_lire_sortie`)."""
    return _lire_sortie(raw)


def demander(prompt: str, *, cwd: str | None = None, delai: int = DELAI_DEFAUT,
             outils=OUTILS_LECTURE, ecriture: bool = False, user=None, model: str = '',
             mcp: bool = True) -> dict:
    """
    Soumet UNE tâche à Claude Code et rend son résultat.

    Args:
        prompt:   la tâche, en clair.
        cwd:      répertoire de travail (défaut : la racine du dépôt WAMA).
        delai:    délai maximal en secondes (borné par `DELAI_MAX`).
        outils:   outils autorisés ; par défaut LECTURE SEULE.
        ecriture: True lève la restriction d'outils. ⚠ À n'accorder que sur une intention
                  explicite : Claude Code peut alors modifier le dépôt.
        user:     l'utilisateur pour qui l'appel est fait — son jeton personnel est EXIGÉ
                  (cf. l'en-tête du module). `None` = appel sans utilisateur.
        model:    modèle DÉCLARÉ de l'abonnement (`declared_model_ids` : `fable`, `opus`,
                  `sonnet`…) → `--model`. Vide ou `default` : le CLI choisit, comme avant.
                  Un identifiant NON déclaré est refusé : rien d'arbitraire ne part au CLI.
        mcp:      False = sans la surface MCP de WAMA (l'arbitre d'un council : aucun outil).

    Returns:
        {'success': True, 'texte': str, 'cout_usd': float|None, 'duree_ms': int|None,
         'modele': str}   # `modele` = le modèle RÉELLEMENT servi, lu dans la réponse du CLI
        {'success': False, 'error': str}
    """
    # La porte de confidentialité, comme pour tout fournisseur distant (`common/privacy/gate`) :
    # elle ne voit que la tâche et la réponse — pas ce que le CLI lit lui-même en route.
    from wama.common.privacy.gate import privacy_gate
    from wama.model_manager.services.cloud_models import CloudAccessRefused
    gate = privacy_gate(user, 'claude_code')
    if gate is not None:
        try:
            prompt = gate.outgoing_texts([prompt or ''])[0]
        except CloudAccessRefused as refused:
            return {'success': False, 'error': str(refused)}
    prepared = prepare(prompt, outils=outils, ecriture=ecriture, user=user, model=model, mcp=mcp,
                       by_stdin=True)
    if 'error' in prepared:
        return {'success': False, 'error': prepared['error']}
    racine = str(cwd or settings.BASE_DIR)
    delai = max(10, min(int(delai or DELAI_DEFAUT), DELAI_MAX))

    logger.info("[claude_code] tâche soumise (%d caractères, %s, délai %ds)",
                len(prompt or ''), 'écriture' if ecriture else 'lecture seule', delai)

    try:
        # Une invite longue part par l'entrée standard, en UTF-8 dit (`PROMPT_ARG_CHARS`) ; sans
        # elle, l'appel est celui d'avant, mot pour mot.
        piped = ({'input': prepared['input'], 'encoding': 'utf-8'}
                 if prepared.get('input') is not None else {})
        acheve = subprocess.run(
            prepared['argv'], cwd=racine, env=prepared['env'],
            capture_output=True, text=True, timeout=delai, **piped,
        )
    except subprocess.TimeoutExpired:
        # Le délai est celui de l'APPEL (2026-11-17, relevé de `tool_usage` : 60 et 120 s choisis
        # par l'assistant le 07/11). Ce message en donnait pour cause le jeton OAuth, qui ne cède
        # qu'après 10 à 15 minutes (en-tête) ; `timed_out` laisse l'appelant dire SA voie.
        return {'success': False, 'timed_out': True,
                'error': f"Claude Code n'a pas répondu dans le délai de l'appel ({delai} s) : "
                         f"découpez la tâche."}
    except Exception as e:
        logger.exception("[claude_code] invocation impossible")
        return {'success': False, 'error': f"Invocation impossible : {e}"}

    if acheve.returncode != 0:
        return {'success': False,
                'error': _failure_message(acheve.returncode, acheve.stdout, acheve.stderr)}

    result = _lire_sortie(acheve.stdout)
    if gate is not None and result.get('success'):
        result['texte'] = gate.incoming(result.get('texte'))
    return result


#: Ce que le CLI écrit quand l'API refuse son jeton (mesuré le 2026-10-23 : « Failed to
#: authenticate. API Error: 401 Invalid bearer token ») — le message dit alors quoi faire.
AUTH_REFUSED_MARKS = ('Invalid bearer token', 'Failed to authenticate')


def _failure_message(code: int, stdout: str, stderr: str) -> str:
    """
    Message d'échec LISIBLE — la raison, pas les 500 premiers caractères de télémétrie.

    ⚠⚠ POURQUOI CETTE FONCTION EXISTE (mesuré le 2026-09-23). En cas d'échec, ce module
    rendait `(stderr or stdout)[:500]`. Or le CLI écrit sa raison dans le champ `result`
    d'un JSON dont les 500 premiers caractères ne sont que des compteurs (`duration_api_ms`,
    `usage`, `session_id`…) : la cause était SYSTÉMATIQUEMENT tronquée. L'utilisateur a reçu
    « Claude Code a échoué (code 1) : {"duration_api_ms":0,"stop_reason":… », le modèle
    local a lu ce charabia comme une impossibilité et a répondu « je ne peux pas lancer
    Claude Code » — alors qu'il venait de le lancer. *Une erreur illisible se propage en
    fausse incapacité.*

    Le JSON est donc lu comme dans le cas nominal, et la sortie brute est journalisée en
    entier : la prochaine occurrence sera diagnosticable sans rejouer l'appel.
    """
    logger.warning("[claude_code] échec (code %s)\n--- stdout ---\n%s\n--- stderr ---\n%s",
                   code, (stdout or '')[:4000], (stderr or '')[:2000])

    reason = ''
    raw = (stdout or '').strip()
    if raw:
        try:
            payload = json.loads(raw)
            if isinstance(payload, list):
                payload = payload[-1] if payload else {}
            if isinstance(payload, dict):
                reason = str(payload.get('result') or payload.get('error') or '').strip()
                # `subtype` / `api_error_status` nomment la FAMILLE de panne (limite d'usage,
                # jeton expiré, refus de permission) quand `result` est vide.
                family = ' / '.join(
                    str(payload.get(key)) for key in ('subtype', 'api_error_status')
                    if payload.get(key) and str(payload.get(key)) != 'success')
                if family:
                    reason = f"{reason} [{family}]" if reason else f"[{family}]"
        except json.JSONDecodeError:
            reason = raw[:500]

    if not reason:
        reason = (stderr or '').strip()[:500] or 'aucun détail'
    if any(mark in reason for mark in AUTH_REFUSED_MARKS):
        reason += (" — le jeton d'abonnement transmis est refusé : régénérez-le avec "
                   "`claude setup-token`, puis recollez-le dans « Mes connexions ».")
    return f"Claude Code a échoué (code {code}) : {reason}"


def _lire_sortie(brut: str) -> dict:
    """
    Interprète la sortie `--output-format json`.

    Tolérante par construction : le format de sortie appartient à un outil tiers et peut
    changer. Si le JSON n'est pas celui attendu, on rend le texte brut plutôt que de
    prétendre à l'échec — la réponse a été payée, elle doit parvenir à l'utilisateur.
    """
    brut = (brut or '').strip()
    if not brut:
        return {'success': False, 'error': "Claude Code n'a rien renvoyé."}

    try:
        charge = json.loads(brut)
    except json.JSONDecodeError:
        return {'success': True, 'texte': brut, 'cout_usd': None, 'duree_ms': None}

    if isinstance(charge, list):        # flux d'événements : le dernier porte le résultat
        charge = charge[-1] if charge else {}
    if not isinstance(charge, dict):
        return {'success': True, 'texte': str(charge), 'cout_usd': None, 'duree_ms': None}

    if charge.get('is_error'):
        return {'success': False,
                'error': str(charge.get('result') or charge.get('error') or 'erreur inconnue')}

    return {
        'success': True,
        'texte': str(charge.get('result') or charge.get('text') or brut),
        'cout_usd': charge.get('total_cost_usd'),
        'duree_ms': charge.get('duration_ms'),
        'modele': _served_model(charge),
    }


def _served_model(charge: dict) -> str:
    """Le modèle qui a RÉELLEMENT répondu, lu dans `modelUsage` de la réponse du CLI — '' si la
    réponse ne le dit pas (le format appartient à un outil tiers : on ne suppose rien).

    `modelUsage` est indexé par identifiant de modèle ; une tâche peut en employer plusieurs
    (un petit modèle pour ses outils, un grand pour la réponse) : on rend celui qui a PRODUIT
    le plus de texte. C'est ce qui répond à « je ne sais même pas lequel » (Fabien, 04/10).
    """
    usage = charge.get('modelUsage')
    if not isinstance(usage, dict) or not usage:
        return ''

    def produced(entry) -> float:
        if not isinstance(entry, dict):
            return 0.0
        try:
            return float(entry.get('outputTokens', entry.get('output_tokens')) or 0)
        except (TypeError, ValueError):
            return 0.0

    return str(max(usage, key=lambda name: produced(usage[name])))
