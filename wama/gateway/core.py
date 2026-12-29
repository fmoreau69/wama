"""
Passerelle de canaux — le cœur, celui qui ne connaît AUCUN protocole.

RÈGLE FONDATRICE DE CE MODULE : un adaptateur traduit un protocole, il ne décide jamais
rien. Tout ce qui est une décision — qui est l'utilisateur, a-t-il le droit, que répondre,
que faire d'une pièce jointe — vit ICI, une seule fois, et vaut pour Discord comme pour
Tchap/Matrix comme pour le canal suivant. C'est la seule manière d'ajouter un canal sans
rouvrir la question de sécurité à chaque fois : un adaptateur qui n'a pas de logique n'a
pas de faille propre.

Un adaptateur n'a donc que trois obligations :
  1. traduire un événement du protocole en `IncomingMessage` ;
  2. appeler `handle_message()` ;
  3. rendre la `Reply` dans les termes de son protocole (text, files).

⚠ `handle_message()` est SYNCHRONE et BLOQUANTE (un tour d'assistant peut prendre des
dizaines de secondes). Les bibliothèques de bots sont asynchrones : un adaptateur doit
l'appeler dans un thread (`asyncio.to_thread`), jamais directement dans la boucle
d'événements — sinon le bot cesse de répondre à tout le monde pendant qu'un utilisateur
attend son résultat. Cela règle aussi l'accès ORM, interdit en contexte async.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .services import (PairingError, account_for, linked_identity, pairing_url, unlink,
                       request_link)

logger = logging.getLogger(__name__)

#: LES CANAUX SERVIS — domicile unique. Un canal = un module dans `gateway/adapters/` ;
#: ajouter un canal, c'est ajouter une entrée ici et ce module, sans toucher au cœur.
#: Deux consommateurs : `run_gateway` (choix de la commande) et le moteur de l'assistant, qui
#: y lit quelles SURFACES joignent les fichiers produits — c'est la passerelle qui les joint,
#: elle seule sait pour qui. ⚠ `Conversation.SURFACES` est une autre liste et le reste : elle
#: dit quelles surfaces EXISTENT (web et api comprises), pas lesquelles sont un canal.
CHANNELS = ('discord',)

#: Longueur au-delà de laquelle une réponse est coupée par l'adaptateur. Chaque protocole a
#: sa propre limite (Discord : 2000 caractères) — la valeur réelle est celle de l'adaptateur,
#: celle-ci n'est qu'un repli.
TEXT_LIMIT = 2000

# L'historique de conversation vivait ici, dans un dict EN MÉMOIRE DU PROCESS
# (`_HISTORIQUES`) : perdu à chaque redémarrage de la passerelle, non partagé entre process,
# et invisible depuis le web. Il est REMPLACÉ (2026-08-21) par le store commun
# `common/services/conversation_store.py` — le même que la surface web, de sorte qu'un fil
# ouvert dans Discord et la liste des conversations du navigateur parlent enfin de la même
# chose. Le geste de la passerelle se résume désormais à nommer son fil (`_thread_key`).


@dataclass
class Attachment:
    """Une pièce jointe EN MÉMOIRE — entrante (déjà téléchargée par l'adaptateur) ou
    sortante (à publier par lui, sans jamais passer par le disque)."""
    name: str
    content: bytes


@dataclass
class IncomingMessage:
    """Ce qu'un adaptateur doit produire, quel que soit le protocole."""
    channel: str                    # 'discord' | 'matrix'
    external_id: str                # identifiant STABLE de la personne (jamais son pseudo)
    text: str
    external_label: str = ''        # pseudo affiché, confort de lecture seulement
    thread: str = ''                   # identifiant du fil/salon → une conversation par fil
    attachments: list = field(default_factory=list)
    #: Message PRIVÉ (un DM) : seule la personne le lit — elle y reprend ses fils d'ailleurs
    #: (`ROADMAP §19.5` marche 2). Faux par défaut : un salon ne reprend jamais un fil (décision b).
    private: bool = False


@dataclass
class Reply:
    """Ce que l'adaptateur doit rendre dans son protocole."""
    text: str
    #: Chemins relatifs à MEDIA_ROOT que l'adaptateur doit joindre. Vide la plupart du temps.
    files: list = field(default_factory=list)
    #: `Attachment` sortants, EN MÉMOIRE (QR d'appariement…) — jamais écrits sur disque :
    #: un secret temporaire n'a pas à laisser de trace dans MEDIA_ROOT, et `media/` ne
    #: loge que les entrées/sorties des utilisateurs (doctrine des emplacements).
    attachments: list = field(default_factory=list)
    #: True quand la réponse ne doit PAS être publiée dans un salon (code d'appariement…).
    private: bool = False


#: Le préfixe que l'aide d'un canal MONTRE — l'habitude des canaux ; `/` y est accepté aussi
#: (`assistant_commands.PREFIXES`), mais sur Discord il ouvre le sélecteur des commandes natives.
CHANNEL_PREFIX = '!'


def help_text(prefix: str = CHANNEL_PREFIX) -> str:
    """L'aide d'un canal : ses gestes PROPRES (l'appariement, qui précède l'identité), puis les
    commandes de l'assistant, déclarées une fois pour toutes les surfaces (`assistant_commands`)."""
    from wama.common.services.assistant_commands import help_lines
    return (
        "**WAMA** — ce que je sais faire ici :\n"
        f"• `{prefix}lier` — relier ce compte de discussion à votre compte WAMA (obligatoire)\n"
        f"• `{prefix}delier` — supprimer la liaison\n"
        + '\n'.join(help_lines(prefix)) + "\n"
        "Sinon, écrivez simplement ce que vous voulez faire : « transcris le fichier que je "
        "viens d'envoyer », « où en est ma transcription ? ». Les pièces jointes sont déposées "
        "dans votre espace WAMA."
    )


def _thread_key(msg: IncomingMessage) -> str:
    """
    Clé du fil DANS sa surface — un salon/DM = une conversation.

    À défaut de fil déclaré par l'adaptateur, l'identité de la personne fait office de fil :
    un canal qui n'a pas la notion de salon reste ainsi une conversation par interlocuteur,
    jamais un fil global où tout le monde se mélangerait.
    """
    return msg.thread or msg.external_id


def _turn_thread(user, msg: IncomingMessage) -> str:
    """La discussion où le tour de ce message se tient : en message privé, celle que la personne y
    a OUVERTE (la sienne par défaut, ou celle qu'elle y a reprise) ; un salon garde la sienne."""
    from wama.common.services import conversation_store
    thread_key = _thread_key(msg)
    if msg.private:
        return conversation_store.open_key(user, msg.channel) or thread_key
    return thread_key


def turn_progress(msg: IncomingMessage) -> str:
    """Ce que FAIT en ce moment le tour que ce message a lancé, en une phrase — '' tant qu'il n'a rien
    dit, ou sans tour. La phrase est celle du moteur (`assistant_engine._turn_voice`), lue de la
    marque du tour en cours (`conversation_store.running_turns`) : ce que relit aussi la page du
    web rechargée en pleine réponse. Un adaptateur s'en sert pour UN message d'étape, retouché sur
    place (décision de Fabien, 2026-12-26 — discussion n° 52 : jusqu'à 14 minutes sans un signe sur
    le canal). Lue, jamais écoutée : brancher un écouteur sur le tour demanderait le flux au modèle
    pour une surface qui ne l'affiche pas (`conversation_turn`). Ne lève pas."""
    try:
        from wama.common.services import conversation_store
        user = account_for(msg.channel, msg.external_id)
        if user is None:
            return ''
        marks = conversation_store.running_turns(user, _turn_thread(user, msg), msg.channel)
        # Les tours dits sur CE canal : la marque suit le fil, et un fil repris ailleurs (le web)
        # y court aussi — son étape s'affiche là-bas. Une marque sans lieu est du canal.
        marks = [mark for mark in marks
                 if str(mark.get('place') or msg.channel).partition(':')[0] == msg.channel]
        return str(marks[-1].get('doing') or '').strip() if marks else ''
    except Exception:
        logger.debug("[gateway] progression du tour non lue", exc_info=True)
        return ''


def handle_message(msg: IncomingMessage) -> Reply:
    """
    Traite UN message entrant et rend ce que l'adaptateur doit publier.

    Ne lève pas : toute erreur devient une réponse lisible. Un bot qui plante sur un message
    cesse de servir tous les autres utilisateurs du salon.
    """
    try:
        return _handle(msg)
    except PairingError as e:
        return Reply(text=f"⛔ {e}", private=True)
    except Exception:
        logger.exception("[gateway] échec de traitement (%s:%s)", msg.channel, msg.external_id)
        return Reply(text="⚠ Une erreur interne est survenue. Elle a été journalisée.")


def _handle(msg: IncomingMessage) -> Reply:
    from wama.common.services.assistant_commands import parse_command
    texte = (msg.text or '').strip()
    # Les gestes du CANAL (aide, appariement) : ils précèdent l'identité. Les commandes de
    # l'assistant (`!modele`, `!oublier`, `!code`, `!concile`…) passent par le tour commun.
    prefix, commande, _ = parse_command(texte) or (CHANNEL_PREFIX, '', '')

    if commande in ('aide', 'help'):
        return Reply(text=help_text(prefix))

    user = account_for(msg.channel, msg.external_id)

    # ── Appariement ──────────────────────────────────────────────────────────────
    if commande == 'lier':
        if user is not None:
            return Reply(text=f"✅ Ce compte est déjà relié à **{user.username}**.", private=True)
        lien = request_link(msg.channel, msg.external_id, msg.external_label)
        texte = (
            f"🔑 Code d'appariement : **{lien.code}**\n"
            "Connectez-vous à WAMA, puis saisissez ce code dans « Mes connexions ».\n"
            "_Il expire dans 15 minutes. Ne le communiquez à personne : c'est la session "
            "WAMA qui saisit le code qui obtiendra l'accès à ce compte de discussion._"
        )
        pieces = _pairing_qr(lien.code)
        if pieces:
            texte += (
                "\n_Ou scannez le QR joint : il ouvre « Mes connexions » avec le code "
                "prérempli — la validation reste le bouton « Relier », connecté à WAMA._"
            )
        return Reply(private=True, text=texte, attachments=pieces)

    if commande == 'delier':
        if user is None:
            return Reply(text="Ce compte n'est relié à aucun compte WAMA.", private=True)
        unlink(user, msg.channel, msg.external_id)
        return Reply(text="🔓 Liaison supprimée.", private=True)

    # ── Garde : un inconnu n'obtient RIEN ────────────────────────────────────────
    # ⚠ Ne JAMAIS retomber sur un traitement « en anonyme » : c'est exactement le piège
    # mesuré sur `/filemanager/api/upload/`, dont le `get_user()` basculait silencieusement
    # sur l'utilisateur anonyme partagé. Ici, l'absence de compte est une FIN de parcours.
    if user is None:
        return Reply(private=True, text=(
            "👋 Je ne sais pas encore qui vous êtes dans WAMA.\n"
            "Envoyez `!lier` pour obtenir un code d'appariement."
        ))

    # ── Pièces jointes → espace WAMA de l'utilisateur ────────────────────────────
    deposes = _store_attachments(user, msg.attachments)

    if not texte and not deposes:
        return Reply(text=help_text(prefix))

    # ── Le tour d'assistant : MÊME moteur ET MÊME store que la page web ─────────
    from wama.common.services.assistant_engine import conversation_turn, message_with_deposits

    # Le message d'un dépôt : UNE graphie, partagée avec le glisser-déposer du chat web.
    invite = message_with_deposits(texte, [d['path'] for d in deposes])

    # L'historique est résolu et persisté SERVEUR (plus de dict en mémoire du process) :
    # la passerelle n'a qu'à nommer son fil — et le LIEU où le tour est dit, l'adresse où
    # poster (2026-12-06, marche 2). En message privé, le fil OUVERT de la personne : le sien par
    # défaut, ou celui qu'elle y a repris (`!reprendre`, `!nouvelle`) ; un salon garde le sien.
    from wama.common.services import conversation_store
    thread_key = _turn_thread(user, msg)
    if msg.private:
        thread_key = conversation_store.remember_open(user, thread_key, msg.channel)
    resultat = conversation_turn(user, invite, surface=msg.channel, thread_key=thread_key,
                                 place=conversation_store.place_of(msg.channel, _thread_key(msg)),
                                 shared=not msg.private)

    # Une COMMANDE qui répond seule (`assistant_commands`) part en PRIVÉ, comme `!lier` : elle
    # parle des réglages ou du fil de la personne — et `!code` du dépôt, dont un refus annoncerait
    # publiquement qui n'a pas le droit. Un tour amorcé (`!concile`) est une réponse ordinaire.
    if resultat.get('command'):
        return Reply(private=True, text=resultat['response'])

    footer = engine_footer(resultat)
    if 'error' in resultat:
        return Reply(text=f"⚠ {resultat['error']}{footer}")

    # Les fins de tâche ARRIVÉES pendant le tour (2026-10-18) partent avec sa réponse — la relève
    # du canal a pu passer avant que le tour soit au fil, et ne les reverra plus.
    told, told_steps = _turn_follow_ups(resultat, msg.channel)

    # Les fichiers PRODUITS pendant le tour repartent avec la réponse : sans ça, le code
    # d'envoi des adaptateurs est mort et l'utilisateur reçoit un lien `/media/…` protégé
    # par session, inutilisable hors WAMA (défaut mesuré 2026-08-29, WAMA_LLM §Vérification).
    body = (resultat.get('response') or '(réponse vide)') + ''.join('\n\n' + t for t in told)
    return _reply_with_outputs(body + footer, (resultat.get('tool_steps') or []) + told_steps)


def _turn_follow_ups(resultat: dict, channel: str) -> tuple:
    """Les fins de tâche du tour (`job_notices`, `conversation_turn`) racontées au fil par le geste
    commun (`job_follow_ups.tell`, une seule fois) : `([texte], [étapes portant leurs sorties])` —
    les sorties DÉCLARÉES partent en pièces jointes, comme pour une fin postée par la relève."""
    from wama.common.models import Notification
    from wama.common.services import job_follow_ups

    texts, steps = [], []
    for note in (Notification.objects.filter(pk__in=resultat.get('job_notices') or [])
                 .select_related('recipient').order_by('pk')):
        try:
            outcome = job_follow_ups.tell(note, channel, job_follow_ups.notice_text)
        except Exception:
            logger.exception("[gateway] fin de tâche du tour non racontée (notification #%s)",
                             note.pk)
            continue
        if outcome is None:
            continue
        texts.append(bounded_end(outcome[1], outcome[0]))
        # Une tâche de développement n'a pas de sorties DÉCLARÉES (aucune spec de détail), la fin
        # d'un LOT donne son ZIP en lien : vide.
        urls = job_follow_ups.outputs_to_join(note, outcome[2])
        if urls:
            steps.append({'result': {'output_urls': urls}})
    return texts, steps


def _duration(seconds: float) -> str:
    """Le temps de réponse en unités communes (`durations.format_elapsed`, 2026-11-19)."""
    from wama.common.utils.durations import format_elapsed
    return format_elapsed(seconds) or '0 s'


def engine_footer(resultat: dict) -> str:
    """La ligne discrète sous chaque réponse : QUEL modèle a répondu, où, et en combien de temps.

    Demande de Fabien (2026-10-12, fil #43) : « depuis Discord, je ne sais pas si c'est un modèle
    distant (Albert, ILaaS…) ou local ». Le web a son sélecteur ; un canal n'a rien. Or c'est ce
    qui expliquait la latence : le même fil était passé d'Albert (quelques secondes) au modèle local
    de niveau dev, réflexion imposée (2 min 49 au premier appel) — sans que rien ne le montre.
    Forme `-# …` : le sous-texte de Discord ; un autre canal l'affiche comme une ligne ordinaire.
    """
    engine = resultat.get('engine') or {}
    if engine:
        where = '🖥️ local' if engine.get('local') else f"☁️ {engine.get('provider') or 'distant'}"
        parts = [where] + ([engine['model']] if engine.get('model') else [])
    elif resultat.get('model'):
        parts = [str(resultat['model'])]
    else:
        return ''
    total = (resultat.get('timing') or {}).get('total')
    if total:
        parts.append(_duration(total))
    return '\n-# ' + ' · '.join(parts)


def _reply_with_outputs(body: str, tool_steps) -> Reply:
    """La réponse et les fichiers produits que portent ces étapes d'outils — UN geste pour la
    réponse à un message et pour la fin de tâche postée dans le fil (2026-10-06)."""
    from wama.common.services.protection import level_of_path
    sendable, oversized = _produced_files({'tool_steps': tool_steps or []})
    kept = [rel for rel in sendable if level_of_path(rel)]
    if kept:
        sendable = [rel for rel in sendable if rel not in kept]
        body += (f"\n\n🔒 {len(kept)} fichier(s) d'un élément protégé : ils ne sortent pas de WAMA, "
                 "récupérez-les dans la page.")
    if oversized:
        # Le DIRE plutôt que de laisser l'utilisateur devant une réponse « c'est terminé »
        # sans pièce jointe. Le texte part avec la réponse, donc il vaut pour TOUT canal.
        details = ' · '.join(f"{name} ({mb:.1f} Mo)" for name, mb in oversized)
        body += (f"\n\n⚠ Trop volumineux pour ce canal : {details}. "
                 f"Le fichier est bien produit — récupérez-le dans WAMA.")
    return Reply(text=body, files=sendable)


def _pairing_qr(code: str) -> list:
    """
    QR joint au code d'appariement — même geste, retape en moins.

    Le QR encode l'URL de « Mes connexions » avec le code prérempli (`pairing_url`) : le
    smartphone qui le scanne arrive sur la page, l'utilisateur SE CONNECTE, et c'est
    toujours le clic « Relier » de la session authentifiée qui scelle — le QR ne change
    RIEN au modèle « le canal propose, WAMA dispose ».

    Deux replis, aucun MUET (« ce qui ne plante pas ne se signale pas ») :
      • URL publique absente → pas de QR, dit en DEBUG (configuration assumée) ;
      • échec de génération → pas de QR, dit en WARNING (défaut réel à voir).
    Dans les deux cas le code TEXTE part : le QR est un confort, jamais le chemin.
    """
    url = pairing_url(code)
    if not url:
        logger.debug("[gateway] WAMA_PUBLIC_URL absent — code d'appariement sans QR")
        return []
    try:
        from wama.common.utils.qr import qr_png
        return [Attachment(name='wama-appariement.png', content=qr_png(url))]
    except Exception:
        logger.warning("[gateway] QR d'appariement non généré — le code seul est envoyé",
                       exc_info=True)
        return []


#: Bornes d'envoi : nombre de pièces, et octets par pièce (limite Discord la plus basse). CE QUI
#: désigne une sortie dans un résultat d'outil (les clés, la profondeur de descente) est déclaré au
#: commun, lu aussi par l'échange du web : `tool_trace.OUTPUT_KEYS` / `output_urls` (2026-12-26).
_MAX_OUTPUT_FILES = 5
_MAX_OUTPUT_BYTES = 24 * 1024 * 1024


def _produced_files(resultat) -> list:
    """Chemins MEDIA_ROOT-relatifs des sorties produites pendant le tour (lus des tool_steps).

    Seules les URLs `/media/…` résolues SOUS MEDIA_ROOT sont retenues — un résultat d'outil
    est une donnée, pas une autorisation de lire le disque. Bornés en nombre et en taille.

    ⚠⚠ CE QUI ÉTAIT FAUX JUSQU'AU 2026-09-23. Cette fonction ne lisait que le PREMIER niveau
    du résultat (`contenu.get('output_url')`), forme qu'AUCUN outil de WAMA ne produit : les
    dix `get_<app>_status` nichent la sortie sous `jobs[]`. `Reply.files` restait donc vide
    quoi qu'il arrive, et le code d'envoi des adaptateurs était mort — le défaut même que le
    correctif du 29/08 croyait avoir levé. Il a survécu parce que ses trois tests
    construisaient une forme SYNTHÉTIQUE (`{'output_urls': [...]}` à plat) au lieu de la
    forme mesurée des outils : *une mesure qui ignore une forme rend un verdict inverse.*
    Mesuré le 2026-09-23 sur un tour Discord réel (conversation #11, 22/09 20:42).

    ⚠ UN SEUL ÉLÉMENT PAR LISTE DE CONTENEURS : la règle vit avec la lecture commune
    (`tool_trace.output_urls`), que l'échange du web emprunte aussi.
    """
    from django.conf import settings

    from wama.common.services.tool_trace import output_urls

    media_url = getattr(settings, 'MEDIA_URL', '/media/') or '/media/'
    vus, sendable, oversized = set(), [], []

    def _keep(valeur):
        if len(sendable) >= _MAX_OUTPUT_FILES or not isinstance(valeur, str):
            return
        if not valeur.startswith(media_url):
            return
        rel = valeur[len(media_url):].split('?')[0]
        if not rel or rel in vus:
            return
        from wama.common.utils.media_paths import OutsideMediaRoot, resolve_under_media_root
        try:
            chemin, _ = resolve_under_media_root(rel, must_exist=False)
        except OutsideMediaRoot:
            return
        if not chemin.is_file():
            return
        if chemin.stat().st_size > _MAX_OUTPUT_BYTES:
            # ⚠⚠ ÉCARTÉ, MAIS PLUS EN SILENCE (2026-09-27, question de Fabien sur le lien de
            # téléchargement). Pour une image le plafond est théorique ; pour une VIDÉO
            # anonymisée c'est le cas NORMAL — l'utilisateur recevait « c'est terminé », sans
            # pièce jointe et sans explication. *Ce qui ne plante pas ne se signale pas.*
            vus.add(rel)
            oversized.append((chemin.name, chemin.stat().st_size / (1024 * 1024)))
            return
        vus.add(rel)
        sendable.append(rel)

    for etape in (resultat or {}).get('tool_steps') or []:
        for url in output_urls(etape.get('result')):
            _keep(url)
    return sendable, oversized


def _store_attachments(user, pieces) -> list:
    """
    Dépose les pièces jointes dans l'espace de l'utilisateur et rend leurs descriptions.

    Réutilise le geste PARTAGÉ avec la vue web et l'API v1
    (`filemanager.services.enregistrer_fichier_utilisateur`) — la passerelle n'a pas son
    propre chemin d'écriture, sinon les trois surfaces divergeraient.
    """
    if not pieces:
        return []

    from django.core.files.uploadedfile import SimpleUploadedFile

    from wama.filemanager.services import enregistrer_fichier_utilisateur

    deposes = []
    for piece in pieces:
        try:
            fichier = SimpleUploadedFile(piece.name, piece.content)
            deposes.append(enregistrer_fichier_utilisateur(user, fichier))
        except Exception:
            logger.exception("[gateway] dépôt impossible : %s", piece.name)
    return deposes


# ── Fin de tâche dans le fil d'origine (ROADMAP §19.2, 2026-10-06) ───────────────────────
# Le moteur promettait « vous serez notifié dès la fin » ; rien ne partait vers un canal. La
# passerelle relève désormais les notifications de fin de tâche (`notify_job_end`, qui désigne
# l'élément) comme la cloche du web relève les siennes, et poste le résultat dans le fil d'où la
# tâche a été demandée. Rien n'est inventé pour cela :
#   • la FILE est `common.Notification` — un curseur par canal (`ChannelCursor`) en est le
#     « dernier vu », comme celui du navigateur ;
#   • l'ORIGINE est LUE dans le store de conversation : l'étape d'outil qui a créé ou lancé
#     l'élément (`tool_api.items_of_step`, contrat méta-app) — aucune table de suivi de plus ;
#   • le RÉSULTAT rejoue le geste « statut » (`get_<famille>_status` → `_produced_files`), celui
#     qui joint le fichier quand l'utilisateur demande « quel est le statut ? ».
# Une tâche lancée depuis le web n'a pas de fil d'origine : rien n'est posté (décision de Fabien,
# la cloche de WAMA la signale déjà).

# ⚠ Depuis le 2026-10-18, ce qui ne dépend pas du CANAL (origine, geste « statut », sorties,
# enregistrement au fil) vit dans la brique commune `common/services/job_follow_ups.py` : le fil
# WEB de l'assistant raconte lui aussi ses fins de tâche. Restent ici la RELÈVE (curseur par canal)
# et la FORME (pièces jointes d'un canal).
from wama.common.services.job_follow_ups import JOB_NOTICE_KINDS  # noqa: E402

#: Intervalle de relève (s). Le web relève toutes les 60 s ; une conversation attend plus vite.
FOLLOW_UP_INTERVAL_S = 15
#: Borne d'une relève : notifications traitées.
_MAX_NOTICES_PER_ROUND = 50


@dataclass
class FollowUp:
    """Une fin de tâche à poster : où (`thread`), à qui (`external_id`), quoi (`reply`) — déjà
    ENREGISTRÉE au fil (`job_follow_ups.tell`, avec l'étape d'outil RÉELLEMENT jouée) avant
    d'être publiée (2026-10-18)."""
    channel: str
    thread: str
    external_id: str
    reply: Reply
    conversation_id: int
    notice: str
    step: dict
    #: Quand la fin a été RACONTÉE au fil — le repère de l'historique du salon où la chercher.
    told_at: object = None


def collect_job_follow_ups(channel: str) -> list:
    """Les fins de tâche à poster sur ce canal depuis la dernière relève.

    Le curseur avance AVANT l'envoi, et chaque fin est enregistrée au fil avant d'être publiée
    (`tell`) : jamais deux fois. Un envoi qui échoue — canal en panne, arrêt de la passerelle entre
    l'enregistrement et la publication — n'est pas perdu : l'adaptateur confronte au retour du
    canal ce que le fil a raconté (`told_follow_ups`) à ce que le salon montre, et publie l'écart.
    À sa création, le curseur se pose sur la dernière notification existante : rien d'ancien
    n'est rejoué.
    """
    from django.db import transaction
    from django.db.models import Max

    from wama.common.models import Notification

    from .models import ChannelCursor

    with transaction.atomic():
        cursor = ChannelCursor.objects.select_for_update().filter(channel=channel).first()
        if cursor is None:
            latest = Notification.objects.aggregate(m=Max('pk'))['m'] or 0
            ChannelCursor.objects.create(channel=channel, last_notification_id=latest)
            return []
        notes = list(Notification.objects
                     .filter(pk__gt=cursor.last_notification_id, kind__in=JOB_NOTICE_KINDS)
                     .exclude(object_id='')
                     .select_related('recipient')
                     .order_by('pk')[:_MAX_NOTICES_PER_ROUND])
        if not notes:
            return []
        cursor.last_notification_id = notes[-1].pk
        cursor.save(update_fields=['last_notification_id', 'updated_at'])

    follow_ups = []
    for note in notes:
        try:
            follow_up = _follow_up(note, channel)
        except Exception:
            logger.exception("[gateway] fin de tâche non relayée (notification #%s)", note.pk)
            continue
        if follow_up is not None:
            follow_ups.append(follow_up)
    return follow_ups


def _follow_up(note, channel: str):
    """La fin de tâche d'UNE notification, ou None : personne reliée sur ce canal, tâche qui
    n'a pas été demandée depuis l'un de ses fils, ou fin déjà racontée.

    Racontée par le geste COMMUN (`job_follow_ups.tell`, 2026-10-18, décision de Fabien) : le fil
    est verrouillé, la fin ENREGISTRÉE au fil, puis seulement publiée par l'adaptateur. La relève
    publiait d'abord et enregistrait après : une relève tombée entre l'enregistrement d'un tour et
    le récit de sa fin racontait deux fois (mesuré, ≈ 0,4 % des tâches rapides, `ROADMAP §19.2`).
    Une publication qui échoue n'est pas perdue pour autant : le fil sait ce qui a été raconté,
    l'historique du salon ce qui a été montré — l'adaptateur re-publie l'écart au retour du canal
    (`told_follow_ups`)."""
    from wama.common.services import job_follow_ups

    external_id = linked_identity(note.recipient, channel)
    if not external_id:
        return None
    # Le fil d'origine (tâche d'app, ou tâche de DÉVELOPPEMENT — 2026-10-12, fil #43 : l'assistant
    # suivait la tâche dans son tour et ne répondait plus à rien pendant six minutes).
    outcome = job_follow_ups.tell(note, channel, job_follow_ups.notice_text)
    if outcome is None:
        return None
    conversation, text, step, address = outcome
    from django.utils import timezone
    # Racontée à l'instant (`tell` vient d'enregistrer) : le repère où la chercher dans le salon.
    return _channel_follow_up(note, channel, conversation, text, step, external_id,
                              told_at=timezone.now(), address=address)


#: Une fin de tâche se publie ENTIÈRE jusque-là (environ cinq messages de Discord) ; au-delà, son début
#: et l'adresse où la lire. Mesuré le 2026-12-26 sur les 39 rapports de Claude Code gardés : 28 y
#: tiennent, les autres vont de 8 700 à 25 000 caractères.
END_TEXT_CHARS = 8000


def bounded_end(text: str, conversation) -> str:
    """La fin de tâche telle qu'un canal la publie. Le FIL la garde entière : c'est la page de la
    discussion qui donne la suite — la page des notifications pour un salon, dont le fil n'est pas une
    discussion qu'on relit (`conversation_store.discussion_rows`)."""
    from django.urls import reverse

    from wama.common.services.navigation import absolute_url
    from wama.common.utils.text_cut import cut_text
    url = absolute_url(reverse('common:notifications') if conversation.shared
                       else reverse('common:discussion_read', args=[conversation.pk]) + '#end')
    where = f'[lire la suite]({url})' if url else 'la suite se lit dans WAMA'
    return cut_text(text, END_TEXT_CHARS, lambda left: f'{left} caractères de plus : {where}')


def _channel_follow_up(note, channel, conversation, text, step, external_id, told_at=None,
                       address=''):
    """Une fin RACONTÉE, dans la forme d'un canal : le texte et les sorties DÉCLARÉES de
    l'élément en pièces jointes (une tâche de développement n'en déclare pas, la fin d'un LOT donne
    son ZIP en lien : liste vide). Postée à `address`, le salon ou le message privé du tour qui a
    lancé la tâche (2026-12-06, `ROADMAP §19.5` marche 2 : un fil se reprend d'un lieu à l'autre,
    sa clé n'est plus une adresse) ; à défaut, la clé du fil, comme avant."""
    from wama.common.services import job_follow_ups
    urls = job_follow_ups.outputs_to_join(note, step)
    reply = _reply_with_outputs(bounded_end(text, conversation),
                                [{'result': {'output_urls': urls}}] if urls else [])
    return FollowUp(channel=channel, thread=address or conversation.thread_key,
                    external_id=external_id,
                    reply=reply, conversation_id=conversation.pk,
                    notice=note.title if note is not None else '', step=step, told_at=told_at)


def told_follow_ups(channel: str, since) -> list:
    """Les fins RACONTÉES sur ce canal depuis `since` (`job_follow_ups.told_since`, la lecture du
    fil tel que `tell` l'écrit), dans la forme du canal — ce que le salon doit montrer. L'adaptateur
    les confronte à l'historique du salon et re-publie celles qui manquent : une panne du canal, un
    envoi refusé, un arrêt entre l'enregistrement et la publication (2026-10-18)."""
    from wama.common.services import job_follow_ups

    follow_ups = []
    for conversation, note, text, step, told_at, address in job_follow_ups.told_since(channel, since):
        external_id = linked_identity(conversation.user, channel)
        if external_id:
            follow_ups.append(_channel_follow_up(note, channel, conversation, text, step,
                                                 external_id, told_at=told_at, address=address))
    return follow_ups
