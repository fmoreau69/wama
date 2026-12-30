"""
Skills de RÔLE de l'assistant — qui il est, ce qu'il sait, comment il répond.

⚠ DEUX NATURES DE SKILLS COEXISTENT, ET LES CONFONDRE COÛTE UNE PASSE LLM POUR RIEN.

  • skill d'ENRICHISSEMENT (`imager-image`, `composer-music`…) : consigne donnée au LLM
    d'enrichissement pour transformer un prompt de génération. Elle est appliquée DANS
    L'APP, au lancement de la tâche (`process_prompt_for`, cf. `imager/tasks.py`). Rien à
    câbler ici : le faire une seconde fois côté assistant enrichirait un prompt déjà
    enrichi.
  • skill de RÔLE (ce module, `assistant-*`) : consigne donnée à l'ASSISTANT lui-même, dans
    son prompt système. Elle ne transforme aucun prompt — elle définit une posture, un
    domaine et des interdits.

C'est la seconde qui manquait : jusqu'au 2026-08-21 le prompt système de l'assistant tenait
en trois lignes génériques, sans domaine et sans contexte de laboratoire. Un assistant
scientifique n'est pas un assistant généraliste à qui on demande poliment d'être rigoureux.

CE MODULE NE RECRÉE PAS DE CHARGEUR. Les fichiers vivent dans `common/prompt_skills/` et
sont lus par `prompt_skills.load_skill()` — même dossier, même cache, même fail-safe que les
skills d'enrichissement. Seule la FAMILLE (préfixe `assistant-`) et le contrat diffèrent.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AssistantDomain:
    """Un domaine d'intervention de l'assistant."""

    key: str
    label: str
    #: Nom du fichier de skill dans `common/prompt_skills/` (sans extension).
    skill: str
    #: Le domaine tire-t-il parti du contexte du laboratoire (RAG) ?
    #: DÉCLARÉ, jamais deviné : c'est ce qui évite de payer une recherche vectorielle sur
    #: « quel est le statut de ma transcription ? ».
    rag: bool = False
    #: Une ligne pour l'UI.
    help_text: str = ''
    #: Domaine de COMPÉTENCE à privilégier au tirage automatique du modèle — clé des sous-indices
    #: de banc (`AIModel.benchmark_meta['family_scores']` : 'coding', 'math'), lue par
    #: `select_model(benchmark_family=…)`. DÉCLARÉ ici (2026-09-17) : le mécanisme existait depuis
    #: août sans AUCUN appelant, et les anciens rôles Dev/Coder de l'assistant exprimaient la même
    #: intention par une sous-chaîne de nom de modèle (`priority=['coder']`), qui ne matchait plus rien.
    benchmark_family: str = ''
    #: Domaine de DÉVELOPPEMENT (2026-09-22) : le tour est BRIDÉ aux modèles de niveau dev
    #: (`common/services/development_models.py` — curseur 100, réflexion, lot restreint, refus
    #: plutôt qu'un petit modèle), et le domaine reste chargé pour la suite du fil.
    development: bool = False
    #: ANNONCÉ au tour principal (`competences_announcement`) ? Faux pour une posture d'AGENT
    #: (2026-10-29, étape 4 du multi-agents) : l'outil `delegate` la nomme déjà quand la délégation
    #: est allumée, et l'annonce se paie à chaque appel de chaque tour (`WAMA_HARNESS §9`, prompt
    #: système = poste de coût dominant). Elle reste chargeable par `charger_competence`.
    announced: bool = True
    #: Compétence d'un PROGRAMME externe (2026-12-25, accord de Fabien) : la clé de sa source MCP
    #: (`external_sources`, kind `mcp`). Elle n'est annoncée qu'avec les outils de ce programme, donc
    #: à qui peut le piloter et quand il répond (`mcp_external.tools_block`) ; la PREMIÈRE déclarée d'un
    #: programme est son socle, que la boucle charge d'elle-même au premier appel d'un de ses outils.
    #: Un autre programme en reçoit de la même façon : une entrée ici, un fichier `assistant-*.md`.
    program: str = ''


#: Registre DÉCLARATIF des domaines. Ajouter un domaine = ajouter une entrée ici et un
#: fichier `assistant-<skill>.md` — aucune app, aucune vue à modifier.
#: ⚠ L'ORDRE fait l'ordre d'affichage ; `general` reste le défaut et le premier.
DOMAINES = (
    AssistantDomain('general', 'Général', 'assistant-general',
                     help_text="Usage courant de WAMA : lancer, suivre, récupérer."),
    AssistantDomain('science', 'Scientifique', 'assistant-science', rag=True,
                     help_text="Questions de méthode et de résultats, avec le contexte du labo."),
    AssistantDomain('design', 'Graphisme', 'assistant-design', rag=True,
                     help_text="Logos, illustrations, visuels — cadrés par l'identité du labo."),
    # Les MODÈLES côté usage (2026-10-30, fil Discord n° 43) : catalogue d'une app, prospection,
    # installé ou non, exécutable ou non, budget disque, installation. L'INTÉGRATION d'un modèle
    # (manifeste, backend) reste au domaine `dev`, vers lequel la consigne renvoie.
    AssistantDomain('models', 'Modèles', 'assistant-models',
                     help_text="Quels modèles pour une app, prospection, installation, disque."),
    # L'ACQUISITION (2026-12-30, Fabien : « Des skills dédiés à l'acquisition des données seront sûrement nécessaires ») :
    # brancher un appareil, suivre un poste, dire quoi faire quand une étape échoue.
    AssistantDomain('acquisition', 'Acquisition', 'assistant-acquisition',
                     help_text="Brancher un appareil, enregistrer ses données."),
    AssistantDomain('dev', 'Développement', 'assistant-dev', benchmark_family='coding',
                     development=True,
                     help_text="Code, architecture et conventions de WAMA."),
    # rag=False à dessein : le substrat de ce domaine est EXTERNE (le web), pas le corpus du
    # labo — la fraîcheur vient de la récupération (WAMA_LLM.md §Investigation web).
    AssistantDomain('investigation', 'Investigation web', 'assistant-investigation',
                     help_text="Identifier, chercher sur le web, recouper, répondre avec sources."),
    # Postures de RÉFLEXION (2026-10-29, `WAMA_HARNESS §7.4` étape 4) : des agents spécialisés que
    # l'assistant charge lui-même OU confie à un sous-agent — un council se compose de ces rôles,
    # il n'est pas un mode figé (décision de Fabien). Ajouter un agent = une entrée ici + son fichier.
    AssistantDomain('critique', 'Contradicteur', 'assistant-critique', announced=False,
                     help_text="Chercher les failles, les contre-arguments, ce qui n'est pas vérifié."),
    AssistantDomain('methodology', 'Méthodologie', 'assistant-methodology', rag=True,
                     announced=False,
                     help_text="Protocole, biais, validité, travaux existants d'une question de recherche."),
    # Le BIBLIOGRAPHE (2026-11-26, demande de Fabien) : aller au-delà d'une recherche web, vers les
    # publications scientifiques, depuis le concile. rag=False comme `investigation` : son substrat
    # est externe. Aujourd'hui il lit le web visé (arXiv, HAL, doi.org) ; l'outil de recherche de
    # publications du futur Bibliographer (`ROADMAP §33`, M1) lui reviendra sans câblage — les
    # outils d'un sous-agent DÉRIVENT des marques de lecture (`tool_api.sub_agent_tools`).
    AssistantDomain('bibliography', 'Bibliographe', 'assistant-bibliography', announced=False,
                     help_text="Publications scientifiques d'un sujet : fondatrices, récentes, sourcées par DOI."),
    # Les SIX CHAPEAUX de De Bono (2026-11-16, décision de Fabien : six postures déclarées comme
    # les deux ci-dessus). Quatre entrées suffisent : le chapeau NOIR est le Contradicteur
    # (`critique`), le BLEU est le décideur d'un council (`decide` de l'outil `delegate`), qui
    # existaient. Un council « six chapeaux » = ces agents + `critique`, puis `decide`.
    AssistantDomain('facts', 'Chapeau blanc — les faits', 'assistant-facts', announced=False,
                     help_text="Les faits et les données, sourcés, sans avis ; ce qui manque."),
    AssistantDomain('intuition', 'Chapeau rouge — le ressenti', 'assistant-intuition',
                     announced=False,
                     help_text="Intuitions et ressentis que la question provoque, sans justification."),
    AssistantDomain('benefits', 'Chapeau jaune — les bénéfices', 'assistant-benefits',
                     announced=False,
                     help_text="Ce que l'idée apporte, à qui, et à quelles conditions — argumenté."),
    AssistantDomain('ideas', 'Chapeau vert — les idées', 'assistant-ideas', announced=False,
                     help_text="Options nouvelles et alternatives, sans les juger."),
    # BLENDER, par type de tâche (2026-12-25, accord de Fabien) : le socle, la modélisation, le
    # contrôle. Nées des échecs constatés le 2026-12-24 (coordonnées fausses, objets flottants, retrait
    # avant remplacement, plan écrit sans rien faire) et reformulées après lecture de trois recueils sous
    # licence MIT : EL4CTEO/blender-skills, Randroids-Dojo/skills (blender-production),
    # vladmdgolam/agent-skills (blender-mcp). Recettes éprouvées dans Blender 5.3.1.
    AssistantDomain('blender', 'Blender', 'assistant-blender', program='blender',
                     help_text="Lire la scène, agir par petites étapes, regarder."),
    AssistantDomain('blender-modelling', 'Blender — modélisation', 'assistant-blender-modelling',
                     program='blender',
                     help_text="Construire ou reprendre une forme, un personnage, un décor."),
    # L'ANIMATION (2026-12-26) : née de la demande de Fabien (« qu'il sorte de la maison, marche au traîneau
    # et y monte ») ; recettes éprouvées dans un Blender 5.3.1 séparé (une action n'y a plus de `fcurves`).
    AssistantDomain('blender-animation', 'Blender — animation', 'assistant-blender-animation',
                     program='blender',
                     help_text="Faire bouger un sujet : articuler, déplacer, marcher, monter."),
    AssistantDomain('blender-review', 'Blender — contrôle', 'assistant-blender-review',
                     program='blender',
                     help_text="Vérifier par la mesure et sous trois angles avant de dire « fini »."),
)

DEFAULT_DOMAIN = 'general'

_BY_KEY = {d.key: d for d in DOMAINES}

#: Nombre d'extraits de contexte injectés. Volontairement bas : au-delà, le contexte chasse
#: la question du champ d'attention des petits modèles locaux, et la réponse se dégrade.
RECALL_K = 3


def resolve_domain(key: str = None) -> AssistantDomain:
    """Domaine déclaré, ou le domaine par défaut si la clé est inconnue (fail-safe)."""
    return _BY_KEY.get((key or '').strip().lower(), _BY_KEY[DEFAULT_DOMAIN])


def program_competences(program: str) -> tuple:
    """Les compétences d'un programme externe (`AssistantDomain.program`), son socle en premier."""
    return tuple(d for d in DOMAINES if program and d.program == program)


def program_driven_by(tool: str):
    """Le SOCLE du programme externe dont `tool` est un outil (`mcp_<programme>_…`), None sinon. Lu du nom
    et des compétences déclarées : aucun serveur n'est ouvert pour relire un fil."""
    from wama.common.services.mcp_external import EXTERNAL_TOOL_PREFIX
    return next((d for d in DOMAINES
                 if d.program and str(tool or '').startswith(f'{EXTERNAL_TOOL_PREFIX}{d.program}_')), None)


def program_announcement(program: str, label: str) -> str:
    """La ligne qui accompagne les outils d'un programme : ses compétences, et quand les charger — ''
    s'il n'en a pas."""
    competences = program_competences(program)
    if not competences:
        return ''
    base = competences[0]
    return (f"{label} competences — load `{base.key}` with `charger_competence` BEFORE your first {label} "
            "action, then the one the step calls for: "
            + ' '.join(f"`{d.key}`: {d.help_text}" for d in competences))


def role_instructions(key: str = None) -> str:
    """
    Texte du skill de rôle pour ce domaine — '' si le fichier est absent.

    Fail-safe absolu : un skill manquant doit dégrader l'assistant, jamais l'empêcher de
    répondre. Le prompt système de base reste posé par l'appelant.
    """
    d = resolve_domain(key)
    try:
        from wama.common.utils.prompt_skills import load_skill
        return load_skill(d.skill) or ''
    except Exception:
        logger.debug("[assistant_skills] skill de rôle indisponible : %s", d.skill, exc_info=True)
        return ''


def competences_announcement(sauf: str = None) -> str:
    """
    Ligne d'annonce injectée au prompt système : quelles compétences existent, et comment
    en charger une.

    POURQUOI ANNONCER PLUTÔT QUE TOUT CHARGER. Concaténer les quatre skills coûterait
    plusieurs milliers de jetons à CHAQUE tour, sur des modèles locaux à fenêtre étroite —
    et noierait la question de l'utilisateur. On annonce donc leur existence en quelques
    lignes, et l'assistant charge celui dont il a besoin, quand il en a besoin.

    ⚠ LE CHOIX APPARTIENT À L'ASSISTANT, pas à la surface qui l'appelle (arbitrage Fabien,
    2026-08-21). Un adaptateur de canal ne doit pas décider du domaine : il ne connaît que
    le protocole. Déduire le domaine du nom d'un salon serait de surcroît faux la plupart
    du temps — un canal porte le nom d'un projet de recherche, pas d'une discipline.
    """
    lignes = [f"- `{d.key}` : {d.help_text}" for d in DOMAINES
              if d.key != (sauf or '') and d.announced and not d.program]
    if not lignes:
        return ''
    # Le choix MANUEL de l'utilisateur, dit au modèle pour qu'une demande en clair (« quelles
    # compétences puis-je imposer ? ») trouve une réponse (décision de Fabien, 2026-11-10). Les
    # postures d'agent, hors de la liste ci-dessus, y sont NOMMÉES : sans elles, un vrai modèle
    # répondait « six compétences » quand la commande en rend huit.
    from wama.common.services.assistant_commands import competence_usage
    agents = ', '.join(f"`{d.key}`" for d in DOMAINES if not d.announced and not d.program)
    return ("\n\nSpecialised competences you can load with the `charger_competence` tool "
            "when the request calls for one (do it BEFORE answering, and only once per "
            "topic):\n" + "\n".join(lignes)
            + "\nThe user can impose one" + (f", {agents} included" if agents else '')
            + f": `{competence_usage('<key>')}` (`!` on a channel); typed alone, it lists them all.")


def laboratory_context(user, question: str, key: str = None) -> str:
    """
    Extraits du corpus du laboratoire pertinents pour la question — '' si rien.

    C'EST CE QUI REND L'ASSISTANT « DU LABO » PLUTÔT QUE GÉNÉRIQUE. Sans ce rappel,
    « propose-moi un logo pour le labo » oblige l'utilisateur à redécrire son laboratoire à
    chaque demande — ce qui vide le RAG de sa raison d'être.

    Trois gardes, toutes délibérées :
      • DÉCLARÉ — seuls les domaines marqués `rag=True` paient la recherche ;
      • DATA-GATED — sans extrait pertinent, on rend '' et le prompt sort INCHANGÉ. On
        n'injecte jamais de bruit : un contexte hors-sujet dégrade plus qu'il n'aide ;
      • FAIL-SAFE — toute panne du rappel rend '', jamais une exception. Le RAG est un
        bonus de contexte, pas une dépendance de la conversation.

    Le scoping est celui de `recall()` (`scoped_visible_q`) : l'utilisateur ne voit que ce
    qu'il a le droit de voir. Rien à re-garder ici.
    """
    if not resolve_domain(key).rag or not (question or '').strip() or user is None:
        return ''

    try:
        from wama.common.memory.store import recall
        # NIVEAUX choisis par l'utilisateur (page « Mon RAG », jalon 14). Trois états :
        # NULL ⇒ None ⇒ tous les niveaux visibles (défaut historique) ; [] ⇒ ne rien rappeler
        # du RAG — un choix explicite qu'on RESPECTE, y compris quand il vide le contexte ;
        # sinon la sélection.
        #
        # ⚠ CORRIGÉ le 2026-09-09 — ces lignes affirmaient que la mémoire « n'a pas de niveaux
        # de partage ». C'est FAUX : `MemoryItem(Embedded, ScopedVisibility)` (models.py) porte
        # les MÊMES quatre niveaux que le fragment, et `remember()` accepte `visibility=`,
        # `scope_org_unit=`, `scope_project=`. Ce qui manque au souvenir n'est pas le NIVEAU,
        # c'est le SÉLECTEUR de rappel : `rag_niveaux` ne filtre que `_visible_rag`, tandis que
        # `_visible_memory` prend tout le visible. Dit autrement : on PEUT partager un souvenir
        # au labo, on ne peut simplement pas encore choisir de ne rappeler QUE ceux-là.
        # (Laissée telle quelle, l'ancienne rédaction faisait conclure à un mécanisme absent.)
        prof = getattr(user, 'profile', None)
        niveaux = getattr(prof, 'rag_niveaux_rappel', None) if prof else None
        hits = recall(question, user=user, k=RECALL_K,
                      include_rag=True, include_memory=True,
                      rag_niveaux=None if niveaux is None else set(niveaux))
    except Exception:
        logger.debug("[assistant_skills] rappel de contexte indisponible", exc_info=True)
        return ''

    extraits = []
    for h in hits or []:
        obj = getattr(h, 'obj', None)
        contenu = (getattr(obj, 'content', '') or '').strip()
        if not contenu:
            continue
        # La RÉFÉRENCE accompagne l'extrait : un contexte sans provenance n'est pas
        # vérifiable par l'utilisateur, et l'assistant doit pouvoir la citer — `source_ref` d'abord
        # (le chemin d'un FICHIER, dont `source_id` n'est qu'une empreinte ; `<app>:<pk>` sinon).
        # Un FICHIER se cite par son seul nom (`memory.index.citable_ref`) : un extrait partagé
        # par un autre compte ne dit pas où il range ses fichiers (2026-12-01).
        from wama.common.memory.index import citable_ref
        ref = (citable_ref(getattr(obj, 'source_id', ''), getattr(obj, 'source_ref', ''))
               or getattr(obj, 'subject', '')
               or f"memoire#{getattr(obj, 'pk', '?')}")
        extraits.append(f"[{ref}] {contenu}")

    if not extraits:
        return ''

    return ("\n\nLaboratory context (retrieved from the lab corpus — cite the reference "
            "when you use it):\n" + "\n".join(f"- {e}" for e in extraits))


# ── ACCUEIL : ce que l'assistant dit AVANT qu'on lui parle ─────────────────────────────
#
# POURQUOI DÉCLARÉ, ET NON GÉNÉRÉ NI PORTÉ PAR UNE SKILL (arbitrage 2026-08-22).
#   • pas une skill : les skills `assistant-*` sont CHOISIES par l'assistant selon le sujet
#     (`charger_competence`). Or un visiteur non identifié doit TOUJOURS s'entendre dire le
#     chemin — s'identifier, puis attendre la modération. On ne laisse pas un modèle juger
#     s'il mentionne l'essentiel. Un déclenchement discrétionnaire est le mauvais mécanisme
#     pour une phrase obligatoire.
#   • pas généré : un accueil déclaré s'affiche même LLM indisponible, sans latence et sans
#     appel. Un accueil généré échouerait en silence — précisément sur la surface qui doit
#     convaincre. Il permet aussi de pré-calculer la voix (texte fixe → TTS mis en cache) et
#     donc à l'avatar de parler immédiatement, sans attendre le premier jeton.
#
# La POSTURE (ton, contexte de labo) reste portée par les skills : on ne duplique rien ici.

#: Accueil d'un visiteur NON IDENTIFIÉ. Dit ce que WAMA sait faire, puis le parcours — dans
#: cet ordre : on donne envie avant de demander un effort.
GREETING_ANONYMOUS = (
    "Bonjour, je suis l'assistant WAMA. Je peux répondre à vos questions, traiter vos "
    "médias — transcrire, décrire, convertir, anonymiser, générer — et enchaîner ces "
    "traitements pour vous.\n\n"
    "Pour en faire usage, il faut d'abord vous identifier, puis attendre la validation de "
    "votre inscription. En attendant, posez-moi vos questions : je vous explique ce que "
    "WAMA sait faire."
)

#: Accueil d'un utilisateur identifié. Court : il sait déjà où il est.
GREETING_AUTHENTICATED = (
    "Bonjour, je suis votre assistant WAMA. Que puis-je faire pour vous aujourd'hui ?"
)

#: Affiché si la réponse tarde. Le modèle local peut devoir se charger (plusieurs secondes) :
#: sans ce mot, l'attente ressemble à une panne — surtout pour un visiteur qui découvre.
WAITING_TEXT = "Je réfléchis — le modèle se prépare, cela peut prendre quelques secondes…"

#: Au-delà de ce délai (ms), on affiche `WAITING_TEXT`. En deçà, la réponse arrive avant qu'un
#: message d'attente ait le temps d'être lu : l'afficher ferait clignoter l'interface.
WAITING_AFTER_MS = 1500


def greeting(user) -> dict:
    """Textes d'accueil pour cette surface : {'message', 'attente', 'attente_apres_ms'}.

    `user` non authentifié → accueil qui explique le parcours d'inscription.
    """
    identifie = bool(user is not None and getattr(user, 'is_authenticated', False))
    return {
        'message': GREETING_AUTHENTICATED if identifie else GREETING_ANONYMOUS,
        'attente': WAITING_TEXT,
        'attente_apres_ms': WAITING_AFTER_MS,
        'identifie': identifie,
    }
