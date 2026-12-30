"""
Les DISCUSSIONS avec l'assistant, comme une famille à auteur — les gestes, un seul lieu (décision de
Fabien du 2026-12-23 : « Famille + page », et le partage « en lecture »).

Jusque-là une discussion ne vivait que dans le menu déroulant du chat (`ROADMAP §19.5`, marches 1-2),
construit à la main, sans recherche, sans volet ni partage. Elle suit désormais la route des autres
familles (`common/services/owned_gestures`, `WAMA_COLLABORATION §4.8`) :

- elle est un objet de TRAVAIL, comme un pipeline enregistré : son propriétaire est `user`, elle se
  LIT par `listable_by` — l'administrateur n'y voit pas tout (une discussion est privée tant que son
  auteur ne la partage pas) ;
- elle se PARTAGE en lecture par la modale commune (`wama-share.js` : portée, personne nommée) ; celui
  qui la reçoit la lit (`transcript`), il ne la reprend pas — reprendre, c'est y écrire ;
- QUI Y ÉCRIT (la reprendre, la renommer) ne se décide pas ici : c'est le magasin, seule définition des
  discussions où un compte parle (`conversation_store._discussions`, lu par `writable`). Aujourd'hui
  son auteur seul. Les DISCUSSIONS À PLUSIEURS (Fabien, 2026-12-23 : « permettre plus tard le partage
  en collaboration ») s'ouvriront là, par la règle commune d'écriture (`scoping.can_edit` : l'auteur ou
  un collaborateur accordé) et le mode `collaborate` déclaré au registre — la page, son menu et
  l'assistant suivront sans changer (`ROADMAP §19.5`, marche 3, ce qui reste) ;
- son auteur la RENOMME et la SUPPRIME par les mêmes gestes que le menu du chat et l'assistant
  (`conversation_store.rename`, `clear_thread`) ; un administrateur peut retirer une discussion qu'il
  voit (D4, la règle de toute famille) ;
- elle ne devient jamais système : son propriétaire est obligatoire (`promotion_family`).

Seules les discussions qu'on reprend d'un lieu à l'autre entrent ici, celles du menu : nées au web
ou en message privé d'un canal, jamais dans un salon (décision b) ni par l'API, et pas les fils
encore vierges.
"""
from __future__ import annotations

from wama.common.services.owned_gestures import OwnedGestures, Refused


class DiscussionRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_discussions(user):
    """Les discussions que `user` peut lister : les siennes et celles qu'on lui partage
    (`listable_by`), parmi celles du menu du chat (`conversation_store.discussion_surfaces`)."""
    from django.db.models import Count

    from wama.common.utils.scoping import listable_by

    from .conversation_store import discussion_rows, listed
    rows = (listed(discussion_rows()).select_related('user', 'scope_org_unit', 'scope_project')
            .annotate(turn_count=Count('turns')))
    return listable_by(rows, user)


GESTURES = OwnedGestures(visible_discussions, "Discussion introuvable.", DiscussionRefused)
_row, share, promote = GESTURES.row, GESTURES.share, GESTURES.promote


def readable_row(user, pk):
    """La discussion `pk` si `user` peut la LIRE à son adresse : une qu'il liste, ou celle que laisse un compte supprimé
    qu'il examine (`accounts/closure_review`) — elle n'entre dans aucune de ses listes."""
    from wama.accounts.closure_review import readable

    from .conversation_store import discussion_rows, listed
    try:
        return _row(user, pk)
    except DiscussionRefused:
        found = listed(discussion_rows()).filter(pk=pk).select_related('user').first()
        if not readable(user, found):
            raise
        return found


def exportable(user, pk) -> bool:
    """`user` en tire-t-il un fichier : la sienne, ou une qu'on lui partage ?"""
    try:
        return bool(_row(user, pk))
    except DiscussionRefused:
        return False


def writable(user) -> set:
    """Les numéros des discussions où `user` ÉCRIT — celles du menu de son chat, décidées par le
    magasin (`conversation_store.discussions_of`) et jamais redécidées ici."""
    from . import conversation_store
    return {row.pk for row in conversation_store.discussions_of(user)}


def _writable_row(user, pk):
    """La discussion `pk`, si `user` y écrit (`writable`) — reprendre et renommer sont des écritures."""
    row = _row(user, pk)
    if row.pk not in writable(user):
        raise DiscussionRefused("Partagée en lecture, une discussion se lit ; seul qui y parle la "
                                "reprend ou la renomme.", status=403)
    return row


def delete(user, pk):
    """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row` : ses
    partages se closent, ceux qui la lisaient en sont prévenus). L'accord qu'elle attendait part avec
    elle (`conversation_store.forget_side_state`, le même nettoyage que le menu du chat). Jamais
    pendant que l'assistant y répond (`conversation_store.answering`) : sa réponse serait perdue — la
    règle vaut pour la page, `manage_registry_entry` et l'outil des discussions."""
    from wama.common.manifests.ownership import removal_refusal, remove_row

    from . import conversation_store
    row = _row(user, pk)
    if reason := removal_refusal(user, row):
        raise DiscussionRefused(reason, status=403)
    if conversation_store.answering(row.user, row):
        raise DiscussionRefused(f"L'assistant répond en ce moment dans « {row.title} » : elle se "
                                "supprime une fois sa réponse écrite.", status=409)
    conversation_store.forget_side_state(row)
    remove_row(user, row)


def rename(user, pk, title: str) -> str:
    """Le titre, par le geste du menu du chat (`conversation_store.rename`)."""
    from . import conversation_store
    row = _writable_row(user, pk)
    try:
        return conversation_store.rename(row, title)
    except ValueError as exc:
        raise DiscussionRefused(str(exc))


def resume(user, pk) -> str:
    """L'ouvre dans le chat du navigateur — le geste « ouvrir » du menu (`act_on_thread('open')`) ;
    rend la clé ouverte."""
    from . import conversation_store
    row = _writable_row(user, pk)
    return conversation_store.act_on_thread(user, 'open', conversation_store.key_in(row, 'web', user))


def transcript(user, pk, limit: int = 200) -> list:
    """Ce qu'on LIT d'une discussion qu'on voit — la sienne ou une partagée : ses messages, au format
    d'affichage du chat (`conversation_store.display_entries`)."""
    from . import conversation_store
    return conversation_store.display_entries(readable_row(user, pk), limite=limit)


# ── UNE DISCUSSION EN FICHIER, ET LE DOCUMENT QUE L'ASSISTANT REND (2026-12-25) ────────────────
# Fabien : « puisse renvoyer un document de sortie » et « exporter une discussion complète depuis la
# page des discussions ». Dans la discussion n° 52, un concile de neuf vagues n'a jamais pu être
# rendu en entier : les rapports dépassaient un message, l'historique resservi les coupait à
# 600 caractères, et l'assistant n'avait aucun moyen d'en faire un fichier. Un seul assemblage
# (`document_sections`) et un seul rendu (`document_export.render_text_document`) servent la page,
# l'outil de l'assistant et la passerelle — le fichier est celui de l'espace du compte, comme un dépôt.

#: Ce que l'assistant sait rendre en fichier sans le réécrire : la discussion entière, sa dernière
#: réponse, les rapports entiers de la dernière vague de sous-agents.
DOCUMENT_SOURCES = ('discussion', 'last_answer', 'reports')
#: Longueur gardée du titre dans le nom du fichier.
_STEM_CHARS = 80


def export_formats() -> tuple:
    """Les formats d'une discussion exportée — ceux du rendu commun, jamais une liste d'ici."""
    from wama.common.utils.document_export import TEXT_DOCUMENT_FORMATS
    return TEXT_DOCUMENT_FORMATS


def _when(moment) -> str:
    from django.utils import timezone
    return timezone.localtime(moment).strftime('%d/%m/%Y %H:%M') if moment else ''


def wave_sections(step: dict) -> list:
    """Les sections d'UNE vague de sous-agents (`delegate`), ENTIÈRES : chaque rapport avec sa tâche
    et son modèle, un rapport manquant avec sa cause, puis la conclusion de l'arbitre ou le décompte
    d'un vote. `[]` pour une étape qui n'en est pas une — reconnue à son OUTIL (le nom déclaré par
    le moteur), jamais à la seule forme de son résultat."""
    from .assistant_engine import DELEGATE_TOOL
    if not isinstance(step, dict) or step.get('tool') != DELEGATE_TOOL:
        return []
    result = step.get('result')
    reports = [r for r in (result or {}).get('reports') or () if isinstance(r, dict)] \
        if isinstance(result, dict) else []
    sections = []
    for number, report in enumerate(reports, 1):
        model = str(report.get('model') or '')
        body = str(report.get('report') or '').strip() or (
            f"_Sans rapport : {report.get('error') or 'aucune réponse'}_")
        task = str(report.get('task') or '').strip()
        sections.append((f"Rapport {number}/{len(reports)}" + (f" — {model}" if model else ''),
                         (f"_Tâche : {task}_\n\n" if task else '') + body))
    decision = result.get('decision') if isinstance(result, dict) else None
    if isinstance(decision, dict) and reports:
        if decision.get('mode') == 'vote' and not decision.get('error'):
            counts = ', '.join(f"{option} : {count}" for option, count in
                               (decision.get('counts') or {}).items())
            body = f"Vote — {counts or 'aucune voix'} ; retenu : {decision.get('winner') or 'aucun'}."
        else:
            body = str(decision.get('text') or '').strip() or (
                f"_Sans conclusion : {decision.get('error') or 'aucune réponse'}_")
            # Un seul modèle a rendu les avis et l'arbitre choisi a conclu seul : dit AVANT sa
            # conclusion (`assistant_engine._ONE_MODEL_DECIDED`) — elle n'est pas celle d'un concile ;
            # s'il n'a pas conclu, c'est cela qui est dit (`_ONE_MODEL_UNDECIDED`).
            if decision.get('one_model'):
                body = f"_{decision['one_model']}_\n\n{body}"
        model = str(decision.get('model') or '')
        sections.append(("Conclusion" + (f" — {model}" if model else ''), body))
    return sections


def _tools_line(steps) -> str:
    """Une ligne pour les outils d'un tour : leur nom et leur verdict (`tool_trace.step_ok`)."""
    from . import tool_trace
    named = [f"{step.get('tool')} {'✓' if tool_trace.step_ok(step) else '✗'}"
             for step in steps or () if isinstance(step, dict) and step.get('tool')]
    return f"_Outils : {', '.join(named)}_" if named else ''


def _turn_sections(turn, speaker: str) -> list:
    """Les sections d'UN tour : pour l'assistant, les rapports entiers de ses vagues de sous-agents
    d'abord (comme ils sont arrivés), puis sa réponse sous la ligne de ses outils."""
    from .conversation_store import NOTICE_SOURCE
    if turn.role != 'assistant':
        return [(f"{speaker} — {_when(turn.created_at)}", turn.content or '')]
    sections = [section for step in turn.tool_steps or () for section in wave_sections(step)]
    who = 'WAMA' if turn.model == NOTICE_SOURCE else (
        'Assistant' + (f" ({turn.model})" if turn.model else ''))
    body = '\n\n'.join(part for part in (_tools_line(turn.tool_steps), turn.content or '') if part)
    return sections + [(f"{who} — {_when(turn.created_at)}", body)]


def export_parts(user, pk) -> tuple:
    """`(titre, en-tête, sections)` d'une discussion ENTIÈRE qu'on voit — la sienne ou une partagée
    (`_row` : celle qu'on examine se lit, elle ne se copie pas) : tous ses messages, du premier au dernier, sans la borne
    d'affichage de `transcript`."""
    from django.utils import timezone
    row = _row(user, pk)
    shown = as_dict(row, user)
    turns = list(row.turns.order_by('created_at', 'pk'))
    meta = [('Discussion', f"{shown['ref']} — née {row.get_surface_display()}"),
            ('Auteur', shown.get('owner') or ''),
            ('Messages', str(len(turns))),
            ('Du', _when(turns[0].created_at) if turns else ''),
            ('Au', _when(turns[-1].created_at) if turns else ''),
            ('Exportée le', _when(timezone.now())),
            ('Outils', "leur nom et leur verdict ; les rapports des sous-agents sont entiers")]
    speaker = shown.get('owner') or 'Vous'
    return row.title, meta, [s for turn in turns for s in _turn_sections(turn, speaker)]


def _stem(title: str) -> str:
    from django.utils.text import get_valid_filename
    try:
        return get_valid_filename(str(title or '').strip()[:_STEM_CHARS]) or 'document'
    except Exception:                 # un titre fait de seuls signes refusés
        return 'document'


def export(user, pk, fmt: str = '') -> tuple:
    """`(extension, octets, souche du nom)` d'une discussion entière, dans `fmt` (`export_formats` ;
    vide ou inconnu : le premier). Refus motivé d'une discussion qu'on ne voit pas ; une discussion
    trop longue pour un format mis en page lève `document_export.DocumentTooLong` (jamais coupée)."""
    from wama.common.utils.document_export import render_text_document
    formats = export_formats()
    fmt = str(fmt or '').lower().lstrip('.')
    fmt = fmt if fmt in formats else formats[0]
    title, meta, sections = export_parts(user, pk)
    return fmt, render_text_document(title, sections, fmt, meta), _stem(f"discussion_{int(pk)}_{title}")


def _spoken_discussion(user):
    """La discussion où l'on parle à l'assistant en ce moment (`speaking_place`), ou None."""
    from . import conversation_store
    surface, key, _shared = conversation_store.speaking_place(user)
    return conversation_store.find(user, surface, key)


def document_sections(user, source: str, discussion_id=0) -> tuple:
    """`(titre, en-tête, sections)` de ce que l'assistant rend en fichier SANS le réécrire
    (`DOCUMENT_SOURCES`) :
    - `discussion` : la discussion `discussion_id` entière, ou celle où l'on parle ;
    - `last_answer` : sa dernière réponse rédigée, entière ;
    - `reports` : les rapports entiers et la conclusion de la dernière vague de sous-agents — du tour
      en cours (`tool_trace.turn_steps`, rien n'est encore au fil), sinon du fil."""
    from . import tool_trace
    if source == 'discussion':
        number = str(discussion_id or '').strip().lstrip('#')
        if not number:
            spoken = _spoken_discussion(user)
            if spoken is None:
                raise DiscussionRefused("Aucune discussion ouverte ici : donner son numéro "
                                        "(list_my_discussions).")
            number = spoken.pk
        return export_parts(user, number)
    spoken = _spoken_discussion(user)
    past = list(spoken.turns.filter(role='assistant').order_by('-created_at', '-pk')[:40]) \
        if spoken is not None else []
    if source == 'last_answer':
        answer = next((turn for turn in past if (turn.content or '').strip()), None)
        if answer is None:
            raise DiscussionRefused("Aucune réponse précédente dans cette discussion.")
        return '', [('Réponse du', _when(answer.created_at)), ('Modèle', answer.model or '')], [
            ('', answer.content)]
    if source == 'reports':
        waves = [tool_trace.turn_steps()] + [turn.tool_steps or [] for turn in past]
        for steps in waves:
            for step in reversed(steps):
                if sections := wave_sections(step):
                    return '', [], sections
        raise DiscussionRefused("Aucune vague de sous-agents dans cette discussion : rien à rendre.")
    raise DiscussionRefused(f"Source inconnue : {source!r} (connues : {', '.join(DOCUMENT_SOURCES)}).")


def write_document(user, title: str, sections, fmt: str = 'md', meta=()) -> dict:
    """Le document rendu (`render_text_document`) et DÉPOSÉ dans l'espace du compte, comme un fichier
    qu'il aurait déposé lui-même (`filemanager.enregistrer_fichier_utilisateur`) : `{name, path,
    size, format, chars, output_url}` — `output_url`, l'adresse du fichier, que le chat montre en lien
    (`wama-assistant-chat.js`, `toolSteps`) et que la passerelle joint au message
    (`gateway.core._produced_files`)."""
    from django.conf import settings
    from django.core.files.uploadedfile import SimpleUploadedFile

    from wama.common.utils.document_export import DocumentTooLong, render_text_document
    from wama.common.utils.export_formats import VOCABULARY
    from wama.filemanager.services import enregistrer_fichier_utilisateur
    formats = export_formats()
    fmt = str(fmt or '').lower().lstrip('.') or formats[0]
    if fmt not in formats:
        raise DiscussionRefused(f"Format inconnu : {fmt!r} (connus : {', '.join(formats)}).")
    sections = [(heading, text) for heading, text in sections or () if str(text or '').strip()]
    if not sections:
        raise DiscussionRefused("Rien à écrire : le document serait vide.")
    try:
        data = render_text_document(title, sections, fmt, meta)
    except DocumentTooLong as exc:      # trop long pour ce format : dit, rien n'est écrit
        raise DiscussionRefused(str(exc)) from exc
    mime = (VOCABULARY.get(fmt) or {}).get('mime', 'application/octet-stream').split(';')[0]
    saved = enregistrer_fichier_utilisateur(
        user, SimpleUploadedFile(f"{_stem(title)}.{fmt}", data, content_type=mime))
    return {'name': saved['name'], 'path': saved['path'], 'size': saved['size'], 'format': fmt,
            'chars': sum(len(str(text)) for _heading, text in sections),
            'output_url': f"{settings.MEDIA_URL}{saved['path']}"}


def as_dict(row, user, *, written=None) -> dict:
    """Ce que la page montre d'une discussion : son titre, son numéro (`#43`, celui qui la désigne
    d'un lieu à l'autre), d'où elle vient, son nombre de messages, sa date, sa provenance et ses
    gestes (`ownership.provenance_of`), dont `can_write` — y écrire (`writable`). `written` : ce même
    ensemble, lu une fois pour toute une page."""
    from wama.common.manifests.ownership import provenance_of

    from . import conversation_store
    return {'pk': row.pk, 'title': row.title, 'ref': conversation_store.ref_of(row),
            'surface': row.surface, 'surface_label': row.get_surface_display(),
            'turns': row.turn_count if hasattr(row, 'turn_count') else row.turns.count(),
            'updated_at': row.updated_at,
            'can_write': row.pk in (writable(user) if written is None else written),
            **provenance_of(row, user)}
