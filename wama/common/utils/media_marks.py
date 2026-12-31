"""LES PISTES AUTOMATIQUES D'UN MÉDIA — ce qui se segmente tout seul, rangé une fois par fichier.

`WAMA_APP_GENERATION_ROUTE.md §10.7.14 ⑲` (marche ③fonc, 2026-11-25) : un PRODUCTEUR analyse un
média et en remplit une piste de marques — les plans d'une vidéo aujourd'hui ; les parties d'un
morceau (intro, couplet, refrain), les silences d'un audio, demain, par la même porte. Le producteur
reste propre à son monde et à son app (`§10.7.3 ⑨`) : elle DÉCLARE sa fonction au catalogue et
l'inscrit ici (`register_producer`). Ce module ne connaît aucun producteur ; il porte ce qui est
commun à tous :

  • le RANGEMENT — un fichier dérivé du média, une fois par version du fichier, fabriqué par une
    tâche commune, balayé avec son original : le cycle des pics fins de l'onde (`derived_json`) ;
  • la LECTURE — les pistes d'un fichier dites sur place (`media_tracks`) et lues par le lecteur
    commun des marques (`catalog/marks.read_tracks`), sous ses noms : le pendant, pour un média,
    des pistes d'un fichier de données (`wama_data.frames.referential_tracks`) ;
  • les RÉGLAGES — ceux que la fonction déclarée porte (`FunctionSpec.call_params` : types,
    bornes, refus nommés), gardés avec ce qu'ils ont produit.

La piste appartient au FICHIER, pas à une card : deux cards qui emploient la même vidéo lisent les
mêmes plans, et chacune les coupera à sa façon (la coupe est une piste dérivée portée par l'entrée
de la card, `§10.7.14 ⑱`). Rien ici ne modifie le média.

Un producteur est une RÈGLE (ffmpeg, processeur : lancée dès qu'on regarde le fichier) ou un MODÈLE
(`§10.7.14 ㉑`) : une passe remplit alors plusieurs pistes (`analysis`), tourne sur la file de son
app (`task`), seulement quand on la demande (`on_demand`) — et ce qu'un process de card a déjà
calculé sur ce fichier s'y DÉPOSE (`deposit`) au lieu d'être jeté.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from ..catalog.marks import (InvalidTracks, Track, cut_order, extent, hidden_ranges, read_tracks,
                             validate)
from .derived_json import DerivedJson

#: La forme rangée (`v`), pour qu'un changement de forme ne se lise jamais comme une piste.
STORED_VERSION = 1


@dataclass(frozen=True)
class Producer:
    """Un producteur DÉCLARÉ par l'app dont c'est le métier.

      • `track` — ce que la piste dit d'elle-même (clé, libellé, famille, attributs, couleur,
        gestes, édition), SANS source : ses lignes sont celles du fichier dérivé ;
      • `natures` — les natures média qu'il sait analyser (`app_registry.category_of_path`) ;
      • `detect` — `'module:fonction'`, lue à la première analyse : `f(chemin absolu, **réglages)`
        rend les lignes (`start`, `end` ou `time`, et les attributs que la piste déclare) ;
      • `function` — la clé de sa fonction au catalogue commun : ses réglages s'y déclarent.

    Et ce qu'un producteur À MODÈLE déclare en plus (`§10.7.14 ㉑`, 2026-11-25 — la structure d'un
    morceau) :
      • `analysis` — le nom d'une ANALYSE qui remplit plusieurs pistes d'UNE passe (un modèle
        décode d'un coup les parties, les mesures, la tonalité) : les producteurs qui la nomment
        partagent `detect`, qui rend alors `{clé de piste: lignes}`, et une seule mise en file ;
        une piste qu'elle laisse vide est prête et vide (un morceau sans accord décodé) ;
      • `task` — `'module:tâche'` Celery quand l'analyse ne tourne pas sur la file commune (CPU) :
        celle de son app, qui amène son modèle par la route et le décharge ; appelée comme la
        tâche commune, `(chemin du média, clé)` ;
      • `on_demand` — l'analyse ne part que si SA piste est demandée (`marks_state(asked=…)`, le
        process d'une card), jamais parce qu'on liste les pistes du fichier : une règle ne coûte
        rien, un modèle occupe la carte graphique ;
      • `apps` — les apps dont les cards la DEMANDENT à l'arrivée d'un fichier (2026-11-26) : un
        modèle de structure musicale pour les morceaux du Composer, pas pour la parole du
        Transcriber. Une règle, elle, part à l'arrivée de tout fichier de sa nature.

    `track.main` dit la piste PRINCIPALE du fichier (2026-11-26, Fabien : « la piste doit suivre
    le média concerné par la preview ») — les plans d'une vidéo, les parties d'un morceau : celle
    que montre la ligne segmentée quand l'aperçu montre ce fichier. Une seule par nature.
    """
    track: Track
    natures: Tuple[str, ...]
    detect: str
    function: str = ''
    analysis: str = ''
    task: str = ''
    on_demand: bool = False
    apps: Tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return self.track.key

    @property
    def derived(self) -> DerivedJson:
        from .video_compat import keyed_suffix
        # Un fichier par PISTE (la lecture ne change pas), une marque « en file » par ANALYSE :
        # demander ses quatre pistes ne lance qu'une passe.
        return DerivedJson(f'media_marks_{self.analysis or self.key}', keyed_suffix(self.key),
                           self.task or 'wama.common.tasks:make_media_marks_task',
                           task_args=(self.key,), required='v' if self.analysis else 'marks')


_PRODUCERS: Dict[str, Producer] = {}


def _rows_of(producer: Producer):
    """La source de la piste d'un producteur : ce qui est rangé et à jour pour le média qu'on lui
    passe (son chemin relatif) — rien tant que l'analyse n'a pas tourné."""
    def rows(rel) -> List[dict]:
        return list((producer.derived.fresh(str(rel)) or {}).get('marks') or [])
    return rows


def register_producer(producer: Producer) -> Producer:
    """Inscrit un producteur (dans le `ready()` de son app, par son module déclarant). Une seconde
    inscription de la même clé la remplace — sauf celle d'une JUMELLE du bac à sable sur celle d'une
    app réelle (`_from_twin`) : la piste d'un fichier ne se calcule jamais par le code d'une copie
    d'essai. Une déclaration incohérente est REFUSÉE ici."""
    from wama.common.app_registry import MEDIA_CATEGORIES
    problems = []
    if producer.track.source or producer.track.within or producer.track.runs_of:
        problems.append("la piste d'un producteur ne dit pas de source : ses lignes sont celles "
                        "du fichier dérivé")
    else:
        problems += validate([replace(producer.track, source=_rows_of(producer))])
    unknown = [n for n in producer.natures if n not in MEDIA_CATEGORIES]
    if unknown or not producer.natures:
        problems.append(f"nature(s) {', '.join(unknown) or 'absente(s)'} hors des natures média")
    if ':' not in producer.detect:
        problems.append("`detect` se nomme par 'module:fonction'")
    if producer.task and ':' not in producer.task:
        problems.append("`task` se nomme par 'module:tâche'")
    if producer.analysis and not producer.analysis.isidentifier():
        problems.append("son analyse nomme sa marque de file : un identifiant est attendu")
    shared = [p for p in _PRODUCERS.values()
              if producer.analysis and p.analysis == producer.analysis and p.key != producer.key]
    if any((p.detect, p.task, p.natures, p.function, p.on_demand, p.apps) !=
           (producer.detect, producer.task, producer.natures, producer.function,
            producer.on_demand, producer.apps) for p in shared):
        problems.append(f"l'analyse « {producer.analysis} » est UNE passe : mêmes `detect`, "
                        "`task`, natures, fonction, `on_demand` et `apps` pour toutes ses pistes")
    if not producer.key.isidentifier():
        problems.append("sa clé nomme son fichier dérivé : un identifiant est attendu")
    if producer.apps and not producer.on_demand:
        problems.append("`apps` dit qui DEMANDE une analyse à modèle : une règle part pour tous")
    rival = next((p.key for p in _PRODUCERS.values() if producer.track.main and p.track.main
                  and p.key != producer.key and set(p.natures) & set(producer.natures)), None)
    if rival:
        problems.append(f"une seule piste principale par nature : « {rival} » l'est déjà")
    if problems:
        raise InvalidTracks(f"producteur « {producer.key} » : " + ' ; '.join(problems))
    held = _PRODUCERS.get(producer.key)
    if held is not None and _from_twin(producer) and not _from_twin(held):
        # Mesuré le 2026-12-14 : la jumelle `converter_01`, chargée après le Converter, tenait la
        # clé `shots` — les plans de TOUTE vidéo se calculaient par sa copie de `detect_shots`.
        return held
    _PRODUCERS[producer.key] = producer
    return producer


def _from_twin(producer: Producer) -> bool:
    """Le producteur est-il inscrit par une JUMELLE du bac à sable (le paquet de son `detect`) ?"""
    from wama.common.sandbox import sandbox_labels
    parts = producer.detect.split(':')[0].split('.')
    return len(parts) > 1 and parts[0] == 'wama' and parts[1] in sandbox_labels()


def producers() -> Dict[str, Producer]:
    """Tous les producteurs inscrits, par clé. Un producteur s'inscrit depuis le module DÉCLARANT
    de son app, avec sa fonction : le catalogue des fonctions les charge (`load_all`, idempotent) —
    ce module ne nomme aucune app."""
    from wama.common.catalog.function_catalog import load_all
    load_all()
    return dict(_PRODUCERS)


def media_rel(path) -> str:
    """Le chemin RELATIF à MEDIA_ROOT d'un média donné absolu ou relatif — par LA garde de
    confinement (`media_paths.resolve_under_media_root`) : '' pour un chemin qui en sort. Toute
    porte qui reçoit un chemin (la fonction d'un nœud du Studio, la tâche d'une app, le dépôt d'un
    process) passe par ici : rien n'est analysé ni rangé hors des médias."""
    from .media_paths import OutsideMediaRoot, resolve_under_media_root
    asked = str(path or '').replace('\\', '/').strip()
    try:
        rel = resolve_under_media_root(asked, must_exist=False)[1] if asked else ''
    except (OutsideMediaRoot, OSError, ValueError):
        return ''
    return '' if rel in ('', '.') else rel          # la racine des médias n'est pas un média


def producers_for(rel: str) -> List[Producer]:
    """Les producteurs qui savent analyser ce média, d'après sa nature — dans l'ordre inscrit. La
    nature est celle de son CONTENU (`media_probe.content_nature`, 2026-12-03) : un enregistrement du
    micro nommé `.webm` n'a pas d'image, donc pas de plans à chercher."""
    from .derived_json import original
    from .media_probe import content_nature
    nature = content_nature(original(str(rel or '')))
    return [p for p in producers().values() if nature in p.natures]


def asked_by(producer: Producer, app: str) -> bool:
    """Une card de l'app `app` DEMANDE-t-elle cette analyse ? Toute RÈGLE (sans modèle) ; une
    analyse à modèle, pour les apps qui la déclarent (`Producer.apps` — une jumelle par sa source,
    `sandbox.declaring_app`). La règle de l'analyse à l'arrivée d'un fichier, et celle de ce qu'une
    face MONTRE (2026-12-01, Fabien : les pistes du Composer à 0 sous l'entrée d'une card du
    Transcriber, « des informations décorrélées de l'usage qu'il a dans le Transcriber »)."""
    if not producer.on_demand:
        return True
    from wama.common.sandbox import declaring_app
    return bool(app) and declaring_app(app) in producer.apps


def media_tracks(rel: str) -> Tuple[Track, ...]:
    """Les pistes automatiques d'un média (chemin relatif à MEDIA_ROOT), dites sur place — à
    passer avec lui au lecteur commun (`marks.read_tracks(rel, media_tracks(rel))`, `outline`,
    `read_span`). Une piste dont l'analyse n'a pas tourné est là, vide : `marks_state` dit où en
    est son analyse."""
    return tuple(replace(p.track, source=_rows_of(p)) for p in producers_for(rel))


def read_media_tracks(rel: str) -> Dict[str, List[dict]]:
    """Les marques des pistes automatiques d'un média, par le lecteur COMMUN et sous ses noms."""
    return read_tracks(rel, media_tracks(rel))


def marks_state(rel: str, *, schedule: bool = True, retry_failed: bool = False,
                asked: Tuple[str, ...] = ()) -> Dict[str, dict]:
    """Où en est l'analyse de chaque piste automatique de ce média : `{clé: {'status': 'ready',
    'count', 'start', 'end', 'params'} | {'status': 'pending' | 'failed' | 'none'}}`. `schedule`
    met en file celles qui n'y sont pas (une page ou l'assistant qui DEMANDE la piste) ;
    `retry_failed` relance un échec. Une piste `on_demand` (un modèle) ne part — et ne se relance
    — que si elle est NOMMÉE dans `asked` : sinon elle dit `'none'` et `'on_demand': True`. Ne
    lève jamais."""
    out = {}
    for producer in producers_for(rel):
        wanted = not producer.on_demand or producer.key in asked
        state = producer.derived.state(rel, schedule=schedule and wanted,
                                       retry_failed=retry_failed and wanted)
        if state['status'] == 'ready':
            data = state['data']
            state = {'status': 'ready', **extent(data.get('marks') or []),
                     'params': data.get('params') or {}}
        elif producer.on_demand and state['status'] == 'none':
            state = {**state, 'on_demand': True}
        out[producer.key] = state
    return out


# ── Les pistes des FICHIERS d'une card (`ROUTE §10.7.14 ㉑`, l'emploi) ──────────────────────────
#
# La piste appartient au fichier ; une card qui EMPLOIE ce fichier la lit avec les siennes. Le
# fichier est nommé par sa place dans la card — le PORT qui le reçoit (`port_fields`, colonne ou
# table commune des entrées), sinon son champ (un résultat : `audio_output`) : c'est ce nom qui dit
# sur quel média court la piste, deux audios d'une même card ne se confondent pas.

#: Le séparateur entre le nom du fichier dans la card et la clé de sa piste : `work_audio.structure`.
PLACE_SEP = '.'


def stored_rel(name) -> str:
    """Le chemin relatif d'un fichier RANGÉ par une card (le nom d'un champ fichier, une ligne de la
    table des entrées), ou '' s'il sort des médias — par la règle PURE des chemins rangés
    (`file_references.relative_to_media`, rendu absolu d'abord : `..` se résout sans lire le
    disque). La garde qui résout les liens (`media_rel`) reste celle des chemins REÇUS."""
    import os

    from django.conf import settings

    from wama.common.utils.file_references import relative_to_media
    name = str(name or '').replace('\\', '/')
    if not name:
        return ''
    rel = relative_to_media(os.path.join(str(settings.MEDIA_ROOT), name))
    return '' if rel in ('', '.') else rel


def card_media(card) -> List[Tuple[str, str]]:
    """`[(place, chemin relatif)]` des fichiers MÉDIA d'une card qu'un producteur sait analyser :
    ce qu'elle porte (`file_references.card_files` — ses champs fichier et ses listes déclarées),
    puis les lignes de la table commune des entrées (`port_fields.input_rows`). La place est le
    PORT qui garde le fichier quand la card le dit (`port_fields.port_field_map`, ou le champ
    homonyme d'un port), sinon le champ ; une place répétée (une liste) prend son rang
    (`frames.2`). Un fichier une seule fois, à sa première place. Ne lève jamais.

    Ce sont les chemins RANGÉS par la card, pas des chemins reçus : le confinement se fait par la
    règle pure des chemins rangés (`file_references.relative_to_media`) —
    la garde qui résout les liens (`media_rel`) coûte une lecture du disque par dossier du chemin,
    mesuré 7 à 15 ms par fichier sur le disque des médias, et la première fois jusqu'à 15 s."""
    return [(use['place'], use['rel']) for use in card_uses(card)]


def card_uses(card, analysed: bool = True) -> List[dict]:
    """Les EMPLOIS de fichiers média d'une card — ce que `card_media` nomme, avec ce qu'il faut
    pour y ranger des gestes : `[{'place', 'rel', 'port', 'rank'}]`. `port` et `rank` disent la
    ligne d'emploi de la table commune des entrées (`port_fields.port_edits`) ; `port` est None
    pour un fichier que la card ne tient pas d'un port (un résultat, `audio_output`) — ses gestes
    n'ont pas encore de rangement. `analysed=False` : aussi les fichiers qu'aucun producteur
    n'analyse (la nature des fichiers d'une card, `setting_tracks.card_natures`). Ne lève jamais."""
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.file_references import card_files
    from wama.common.utils.port_fields import (input_rows, port_field, port_field_map, port_value,
                                               ports_sharing)
    try:
        named = {field: port for port, field in reversed(list(port_field_map(card).items()))}

        def port_of(field):
            # Le port dont ce champ garde la valeur : déclaré — celui que la NATURE du fichier
            # désigne quand plusieurs ports partagent le champ (`port_value`) —, ou homonyme d'un
            # port du vocabulaire ; None pour un champ qui n'est pas une entrée (un résultat).
            candidates = ports_sharing(card, field) or (
                [field] if field in INPUT_TYPES and port_field(card, field) == field else [])
            return next((port for port in candidates if port_value(card, port)), None)

        found = [(named.get(field, field), rel, field, None) for field, rel in card_files(card)]
        found += [(row.port, getattr(row.file, 'name', '') or '', None, row)
                  for row in input_rows(card)]
        out, seen, counts = [], set(), {}
        for place, rel, field, row in found:
            # Le confinement d'abord (pur) : la nature d'un conteneur vidéo se lit dans le fichier.
            rel = stored_rel(rel)
            if not rel or rel in seen or (analysed and not producers_for(rel)):
                continue
            seen.add(rel)
            counts[place] = counts.get(place, 0) + 1
            # Le port n'est cherché que pour un fichier GARDÉ (un média qu'un producteur analyse).
            out.append({'place': place if counts[place] == 1 else f'{place}{PLACE_SEP}{counts[place]}',
                        'rel': rel, 'port': row.port if row is not None else port_of(field),
                        'rank': row.rank if row is not None else 0})
        return out
    except Exception:
        return []


def _place_label(card, place: str) -> str:
    """Ce qu'on AFFICHE d'une place : le libellé du port (`app_modes.INPUT_TYPES`), sinon celui du
    champ (`verbose_name`), sinon la place telle quelle."""
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.port_fields import port_field_map
    base, _, rank = place.partition(PLACE_SEP)
    label = (INPUT_TYPES.get(base) or {}).get('label')
    if not label:
        # Un port hors du vocabulaire (le port générique `work` du Converter) : son champ le dit.
        field = port_field_map(card).get(base, base)
        try:
            label = str(card._meta.get_field(field).verbose_name)
        except Exception:
            label = base
    return f'{label} {rank}' if rank else label


def card_media_tracks(card) -> Tuple[Track, ...]:
    """Les pistes automatiques des fichiers d'une card, DITES POUR ELLE : clé `<place>.<piste>`,
    libellé « <piste> — <place> », lignes lues dans le fichier dérivé du média (rien n'est copié
    sur la card). Aucune n'est la piste principale : celle-là, l'app la déclare."""
    out = []
    for place, rel in card_media(card):
        for producer in producers_for(rel):
            rows = _rows_of(producer)
            out.append(replace(
                producer.track, key=f'{place}{PLACE_SEP}{producer.key}',
                label=f'{producer.track.label} — {_place_label(card, place)}', main=False,
                source=lambda _card, rows=rows, rel=rel: rows(rel)))
    return tuple(out)


def card_tracks(card) -> Tuple[Track, ...]:
    """TOUTES les pistes qu'une card montre : celles que son app déclare (`marks.tracks_of`), puis
    celles des fichiers qu'elle emploie (`card_media_tracks`) — à passer au lecteur commun avec
    elle (`read_tracks(card, card_tracks(card))`, `outline`, `read_span`) — et ses pistes de
    RÉGLAGES (`services/setting_tracks.marks_tracks`, `setting:<réglage>`, 2026-12-06), une par
    réglage qui peut varier sur cette card, vide comprise : ce que lisent la route des marques et
    l'assistant (`get_item_marks`, `edit_item_marks`)."""
    from wama.common.catalog.marks import tracks_of
    return tuple(tracks_of(card)) + card_media_tracks(card) + _setting_tracks(card)


def _setting_tracks(card) -> Tuple[Track, ...]:
    """Les pistes de réglage d'une card (`card_tracks`) — aucune lecture de la table quand rien n'y
    varie : une app sans pipeline n'a que la vitesse de lecture commune, offerte à toute card dont
    un fichier d'entrée joue (`setting_tracks.trackable`). Ne lève jamais."""
    from wama.common.services import setting_tracks
    try:
        allowed = setting_tracks.offered_settings(card)
        return setting_tracks.marks_tracks(card, offered=True, allowed=allowed) if allowed else ()
    except Exception:
        return ()


def card_marks_state(card, *, schedule: bool = True, retry_failed: bool = False,
                     asked: Tuple[str, ...] = ()) -> Dict[str, dict]:
    """Où en est l'analyse des pistes des fichiers d'une card, sous leurs clés de card
    (`<place>.<piste>`) — `marks_state` de chaque fichier ; `asked` nomme des pistes de card."""
    out = {}
    for place, rel in card_media(card):
        prefix = f'{place}{PLACE_SEP}'
        wanted = tuple(key[len(prefix):] for key in asked if key.startswith(prefix))
        for key, state in marks_state(rel, schedule=schedule, retry_failed=retry_failed,
                                      asked=wanted).items():
            out[prefix + key] = state
    return out


def schedule_on_arrival(rel, app: str = '') -> List[str]:
    """Un fichier ARRIVE sur une card de l'app `app` (une entrée déposée, un résultat rendu) : ses
    analyses partent — toute RÈGLE de sa nature, et les analyses à modèle que cette app demande
    (`Producer.apps`) — une fois par version du fichier et par analyse (le cycle des faits dérivés :
    ce qui est rangé et à jour ne repart pas). Rend les clés des pistes mises en file. Appelé par
    le récepteur commun des fichiers d'une card (`video_compat`, celui des copies de lecture), donc
    quelle que soit la voie d'arrivée. Ne lève jamais : un enregistrement ne casse pas pour lui."""
    try:
        # Ce que l'app demande pour cette nature : rien à analyser, rien d'autre n'est lu. Seul un
        # conteneur vidéo se SONDE pour la dire (`content_nature`), une fois par version du fichier.
        rel = stored_rel(rel)
        wanted = [p for p in producers_for(rel) if asked_by(p, app)] if rel else []
        # Prête, ou en échec (un échec se retente quand une page s'ouvre) : rien ne repart. Une
        # analyse partagée ne part qu'une fois — sous la clé de sa première piste.
        return [p.key for p in wanted
                if rel and p.derived.state(rel, schedule=False)['status'] in ('none', 'pending')
                and p.derived.schedule(rel)]
    except Exception:
        return []


def face_marks(rel, app: str = None, retry_failed: bool = True) -> dict:
    """Les pistes d'un fichier MONTRÉ par l'aperçu (une face : l'entrée, un process, la sortie) —
    `{'file', 'main', 'tracks': [{key, label, kind, count, start, end, status, on_demand?…}]}`, ou
    {} pour un fichier qu'aucun producteur n'analyse (2026-11-26, Fabien : « la piste doit suivre
    le média concerné par la preview »). `main` : la piste principale du FICHIER, que montre la
    ligne segmentée. Une face qui s'ouvre est une page qui s'ouvre : une règle se met en file, un
    échec se retente ; une analyse à modèle ne part pas (elle se demande). Une page qui REDEMANDE
    sa face (`retry_failed` faux) ne relance aucun échec. Ne lève jamais.

    `app` : l'app de la card qui montre la face (2026-12-01, Fabien : « ne s'afficher que quand le
    fichier d'entrée en a besoin ») — une piste d'analyse à modèle que cette app ne demande pas
    (`asked_by`) n'y est montrée qu'une fois DEMANDÉE (en file, prête ou en échec : un échec se
    dit) ; jamais demandée (`none`), elle reste lisible et demandable ailleurs (l'assistant,
    `card_tracks`). None : toutes."""
    from wama.common.catalog.marks import outline
    try:
        rel = stored_rel(rel)
        found = producers_for(rel) if rel else []
        states = marks_state(rel, retry_failed=retry_failed) if found else {}
        tracks = tuple(
            replace(p.track, source=_rows_of(p)) for p in found
            if app is None or asked_by(p, app)
            or (states.get(p.key) or {}).get('status') not in (None, 'none'))
        if not tracks:
            return {}
        index = outline(rel, tracks)
        return {'file': rel, 'main': next((t.key for t in tracks if t.main), ''),
                'tracks': [{'key': key, **said,
                            **{name: states.get(key, {})[name] for name in ('status', 'on_demand')
                               if name in states.get(key, {})}}
                           for key, said in index.items()]}
    except Exception:
        return {}


def card_face_marks(card, rel, axis: bool = False, retry_failed: bool = True) -> dict:
    """Les pistes qu'une CARD montre sous une face de son aperçu — la zone temporelle de la face
    (`ROUTE §10.7.14 ㉑`, décisions du 2026-11-28) : `{'file', 'main', 'tracks': [...], 'held'}`,
    sous les clés de la CARD, celles que lit sa route de marques (`marks_answer`).

      • les pistes du FICHIER montré (`face_marks`), sous `<place>.<piste>` quand ce fichier est
        l'un de ceux que la card porte (`held` : ses lignes se lisent par la card) ; sinon sous
        leurs clés de fichier, `held` faux — l'index se montre, les lignes ne se lisent pas par
        elle. Une piste où la card peut RANGER des gestes le dit (`editable` : la règle de
        `_takes_edits`, celle qu'oppose `edit_card_track`) — la page n'en offre que là ;
      • quand la face montre l'AXE de la card (`axis` : le média de son entrée), les pistes que
        son app DÉCLARE — dites sans être lues (`describe`) : une transcription porte des dizaines
        de milliers de mots, et un aperçu se demande pour chaque card d'une file. Leur nombre vient
        avec leurs lignes.

    `main` : la piste de la ligne segmentée — la principale que l'app déclare sur son axe, sinon
    celle du fichier. {} quand la face n'a aucune piste. Ne lève jamais."""
    from wama.common.catalog.marks import describe, tracks_of
    try:
        said = face_marks(rel, app=card._meta.app_label, retry_failed=retry_failed) if rel else {}
        use = next((one for one in card_uses(card) if one['rel'] == said.get('file')), None)
        place = use['place'] if use else None
        prefix = f'{place}{PLACE_SEP}' if place is not None else ''
        takes = {p.key for p in producers_for(said['file']) if _takes_edits(use, p)} if use else set()
        filed = [{**track, 'key': prefix + track['key'],
                  **({'parent': prefix + track['parent']} if track.get('parent') else {}),
                  **({'editable': True} if track['key'] in takes else {})}
                 for track in said.get('tracks', ())]
        # Une piste que la card a retouchée se compte telle qu'elle la MONTRE (sa dérivée), et le
        # dit (`edited`) — une requête quand elle ne l'a pas été (`card_edits`).
        edits = card_edits(card) if takes else {}
        if takes:
            # Ce que chaque piste où la card range des gestes peut défaire et rétablir dans
            # l'historique de la card (`history`, 2026-12-09) — la clé d'une piste de réglage
            # (`setting_tracks.face_entries`) ; les boutons du bout de sa ligne s'en déduisent.
            from wama.common.services import card_history
            steps = card_history.counts(card)
            for track in filed:
                if track.get('editable'):
                    line = steps.get(track['key']) or {}
                    track['history'] = {'undo': line.get('undo', 0), 'redo': line.get('redo', 0)}
        cut, order = [], []
        if edits:
            shown = _shown_by_place(card, card_tracks(card), edits).get(place, {})
            for track in filed:
                if track['key'] in shown:
                    track.update(extent(shown[track['key']]), edited=len(edits[track['key']]))
            cut, order = hidden_ranges(shown.values()), cut_order(shown.values())
        declared = [{'key': t.key, **describe(t)} for t in (tracks_of(card) if axis else ())]
        from wama.common.app_registry import category_of_path
        from wama.common.services.setting_tracks import TIMED, face_entries
        if axis and category_of_path(rel) in TIMED:
            # Les RÉGLAGES qui peuvent varier sur la card (`ROUTE §10.7.15` ②) : une ligne par
            # réglage, vide comprise — où poser la première image clé ; chacune dit ce qu'il faut
            # pour la dessiner en courbe (`setting`). Sur un média qui a un axe de temps : une
            # image n'en a pas, le réglage y est sa valeur de la card (`setting_tracks.timed`, que
            # `face_entries` applique aussi à la card). APRÈS les pistes du fichier : la ligne de
            # temps prend ses outils de la première piste à gestes (« scinder » sans rien choisir).
            settings = face_entries(card)
        else:
            settings = []
        if not (filed or declared or settings):
            return {}
        main = next((t['key'] for t in declared if t['main']), '') or (
            prefix + said['main'] if said.get('main') else '')
        out = {'file': said.get('file', ''), 'main': main, 'tracks': declared + filed + settings,
               'held': bool(declared or settings) or place is not None}
        if cut or order:
            # La COUPE de ce fichier dans la card : ce que l'aperçu saute, l'ORDRE où il enchaîne ce
            # qu'il garde quand une piste a été réordonnée (`cut_order`), et si un traitement de
            # l'app la reçoit (`ProcessSpec.cut_inputs`) — sinon la page le dit.
            out['cut'] = {**axis_cut({'hidden': cut, 'order': order}),
                          'received': cut_receiver(card)(place)}
        if any('extract' in (track.get('gestures') or ()) for track in filed if track.get('editable')):
            # Extraire des segments (`extract_segments`) : en card FILLE quand l'app la range sous
            # sa source — sinon la page n'offre que la card unitaire.
            out['extract_children'] = extract_children(card)
        return out
    except Exception:
        return {}


# ── LA COUPE d'un fichier dans une card (2026-11-29, `ROUTE §10.7.14 ⑱`) ───────────────────────
#
# Ce qu'une card MASQUE d'un fichier qu'elle emploie sort de son entrée : l'aperçu le saute, le
# traitement qui le déclare (`ProcessSpec.cut_inputs`) ne le reçoit pas. La coupe ne se range
# nulle part : elle se LIT des gestes de l'emploi (`card_edits`), toutes pistes du fichier
# confondues — masquer un plan ou une partie retire la même chose. Le fichier n'est pas touché.

def _shown_by_place(holder, tracks, edits) -> Dict[str, Dict[str, List[dict]]]:
    """Les pistes RETOUCHÉES des fichiers d'un porteur, lues dérivées, par place :
    `{place: {clé de piste: marques}}`. Une liste de gestes dont la piste ne se lit plus (fichier
    remplacé, analyse retirée) est ignorée."""
    from wama.common.catalog.marks import read_derived
    out = {}
    for key, gestures in (edits or {}).items():
        place, sep, _track = key.rpartition(PLACE_SEP)
        if not sep or not gestures:
            continue
        try:
            out.setdefault(place, {})[key] = read_derived(holder, key, gestures, tracks)[0]
        except Exception:
            continue
    return out


def cut_said(holder, tracks, edits) -> Dict[str, dict]:
    """La COUPE de chaque fichier d'un porteur, entière : `{place: {'hidden', 'order'}}` — les
    plages MASQUÉES par ses gestes (`edits` : `{clé de piste: gestes}`, `card_edits`) sur l'axe du
    fichier (`catalog/marks.hidden_ranges`), et l'ORDRE où s'enchaîne ce qui est gardé quand une
    piste a été réordonnée (`catalog/marks.cut_order` ; [] : celui du fichier). Une place sans
    masque ni ordre n'y figure pas."""
    out = {}
    for place, shown in _shown_by_place(holder, tracks, edits).items():
        hidden, order = hidden_ranges(shown.values()), cut_order(shown.values())
        if hidden or order:
            out[place] = {'hidden': hidden, 'order': order}
    return out


def montage_of(said: dict) -> List[List[Optional[float]]]:
    """Ce qu'une coupe GARDE, dans l'ORDRE où la lecture l'enchaîne (`said` : une coupe de
    `cut_said`) : `[[début, fin], …]`, une fin None étant la fin du fichier, que la page connaît et
    le serveur non (`catalog/marks.ordered_kept`, celui qui taille aussi l'entrée d'un traitement :
    l'axe ne recalcule rien). La page ne le reçoit que d'une coupe RÉORDONNÉE."""
    from wama.common.catalog.marks import kept_ranges, ordered_kept
    endless = float('inf')
    return [[low, None if high == endless else high]
            for low, high in ordered_kept(kept_ranges(said['hidden'], endless), said['order'])]


def axis_cut(said: dict) -> dict:
    """Une coupe (`cut_said`, `card_cut`) telle que l'AXE d'une page la reçoit (`axis.setCut`) : `{'hidden'}`, et `montage` quand une
    piste a été réordonnée. {} quand rien n'est masqué ni réordonné."""
    if not (said.get('hidden') or said.get('order')):
        return {}
    return {'hidden': said.get('hidden') or [], **({'montage': montage_of(said)} if said.get('order') else {})}


def cuts_of(holder, tracks, edits) -> Dict[str, List[List[float]]]:
    """Les plages MASQUÉES de chaque fichier d'un porteur (`cut_said`) : `{place: [[début, fin],
    …]}`. Une place sans masque n'y figure pas."""
    return {place: said['hidden'] for place, said in cut_said(holder, tracks, edits).items()
            if said['hidden']}


def card_cut_said(card) -> Dict[str, dict]:
    """La coupe entière de chaque fichier d'entrée d'une card (`cut_said`) ; {} sans geste — une
    requête quand la card n'en a posé aucun. Ne lève jamais."""
    try:
        edits = card_edits(card)
        return cut_said(card, card_tracks(card), edits) if edits else {}
    except Exception:
        return {}


def card_cuts(card) -> Dict[str, List[List[float]]]:
    """Les plages masquées de chaque fichier d'entrée d'une card (`card_cut_said`) ; {} sans
    masque. Ne lève jamais."""
    return {place: said['hidden'] for place, said in card_cut_said(card).items() if said['hidden']}


def cut_receiver(card):
    """`(place) -> bool` : un traitement de l'app de cette card REÇOIT-il le fichier de cette
    place tel qu'elle l'a coupé (`process_pipeline.receives_cut` : un process le déclare dans ses
    `cut_inputs`) ? Sinon la coupe n'est que sautée par l'aperçu, et la page comme l'assistant le
    disent. Les emplois ne sont lus qu'à la première question."""
    ports = {}

    def received(place: str) -> bool:
        from wama.common.services.process_pipeline import receives_cut
        if not ports:
            ports.update({use['place']: use['port'] for use in card_uses(card)})
        return bool(ports.get(place)) and receives_cut(card, ports[place])
    return received


def port_cuts(card) -> Dict[str, object]:
    """La coupe de chaque PORT d'entrée d'une card qui en masque ou en réordonne quelque chose
    — ce que photographie un process qui reçoit ce port coupé
    (`AppPipeline.cut_of`) : ses plages masquées, ou `{'hidden', 'order'}` quand une piste a été
    réordonnée (la photo d'une coupe sans ordre reste celle d'avant le 2026-12-14). Un port qui garde
    PLUSIEURS fichiers a une entrée par fichier coupé (2026-12-30, le montage de l'Editor) : le premier
    sous le nom du port, les autres `port.2`, `port.3`…, le rang de leur ligne. {} sans geste :
    une requête, aucun fichier lu."""
    cuts = card_cut_said(card)
    if not cuts:
        return {}
    return {use['port'] if not use['rank'] else f"{use['port']}{PLACE_SEP}{use['rank'] + 1}":
            (cuts[use['place']] if cuts[use['place']]['order'] else cuts[use['place']]['hidden'])
            for use in card_uses(card)
            if use['port'] is not None and use['place'] in cuts}


def card_cut(card, port: str, rank: int = 0) -> dict:
    """L'entrée du port `port` telle que la card l'EMPLOIE : `{'rel', 'hidden'}` — le fichier
    (chemin relatif aux médias) et les plages que la card en masque ([] : entier) — et `order`
    quand une piste a été réordonnée (`cut_said`). {} quand le port ne garde pas un média qu'une
    piste décrit. Lu par le traitement (`media_cut.card_kept`)."""
    use = next((one for one in card_uses(card)
                if one['port'] == port and one['rank'] == rank), None)
    if use is None:
        return {}
    said = card_cut_said(card).get(use['place']) or {}
    return {'rel': use['rel'], 'hidden': said.get('hidden', []),
            **({'order': said['order']} if said.get('order') else {})}


# ── LIRE PAR PAGES — l'assistant et la page, un seul corps ─────────────────────────────────────
#
# `get_item_marks` / `get_file_marks` (l'assistant) et la route de marques d'un élément (la zone
# temporelle d'une card, `preview_utils.unified_marks`) rendent la même réponse : l'index des pistes
# d'un porteur, ou une piste — entière ou bornée — par pages. Seuls changent la taille d'une page
# (le budget d'un résultat d'outil ; ce qu'une ligne de temps dessine) et, pour la page, la forme
# ALLÉGÉE d'une marque.

#: Ce qu'une marque ALLÉGÉE ne garde pas : ce que le lecteur écrit pour suivre une marque (son
#: origine, sa parenté, d'où elle dérive) — une ligne de temps dessine des bornes et ce que la
#: piste déclare.
LIGHT_DROPPED = ('origin', 'parent', 'source_ranks')
#: La longueur gardée d'un texte dans une marque allégée (le texte d'une phrase : une infobulle).
LIGHT_TEXT = 120


def light_mark(mark: dict) -> dict:
    """Une marque pour une LIGNE DE TEMPS : ses bornes, ce que sa piste déclare (un texte long
    coupé), `masked`, et `touched` (vrai : un geste l'a changée — la marque « retouchée ») — rien
    de ce qui sert à la suivre."""
    out = {name: (value[:LIGHT_TEXT] + '…' if isinstance(value, str) and len(value) > LIGHT_TEXT
                  else value)
           for name, value in mark.items() if name not in LIGHT_DROPPED and name != 'touched'}
    if mark.get('touched'):
        out['touched'] = True
    return out


def marks_answer(result: dict, holder, name: str, track: str = '', start=None, end=None,
                 within_track: str = '', within_mark=None, limit=None, offset=0, *,
                 tracks=None, facts=None, limits: Tuple[int, int] = (50, 100),
                 light: bool = False, edits=None, received=None, clip: bool = False) -> dict:
    """La réponse d'une lecture de marques — l'index des pistes ou une piste, entière ou bornée,
    par pages — pour un porteur quel qu'il soit : une card et ses pistes (`card_tracks`), un
    fichier et ses pistes dites sur place (`media_tracks`). `result` porte l'adresse du porteur,
    `name` le nomme dans un refus ; `facts` ajoute à l'index ce que l'appelant sait de plus de
    chaque piste (où en est son analyse) ; `limits` : la taille d'une page, par défaut et au plus ;
    `light` : chaque marque allégée (`light_mark`). `edits` : `{clé: liste de gestes}` — ces
    pistes se lisent DÉRIVÉES (la source rejouée par les gestes de la card, `card_edits`) : c'est
    la dérivée qu'on montre à la place de sa source, et l'index comme la page d'une piste disent
    combien de gestes elle porte (`edited`). Et la COUPE qu'ils font (`cuts_of`) : l'index dit
    celle de chaque fichier masqué (`cuts` : `{place: {'hidden', 'received'}}`), la piste d'un
    fichier celle du sien (`cut`, `hidden` vide quand rien n'y est masqué) ; `received` (une
    fonction `(place) -> bool`, `cut_receiver`) dit si un traitement la reçoit. `clip` (2026-12-13) :
    la COPIE de la piste de réglage `track` — toute, ou entre `start` et `end` — que le collage pose
    sur une autre (`services/setting_tracks.clip_of`, geste `paste`). Ne lève jamais : un refus se
    dit (`error`)."""
    import logging

    from wama.common.catalog import marks
    if clip:
        from wama.common.services import setting_tracks
        if not setting_tracks.owns(track):
            return {**result, 'error': f"Seule une piste de réglage (« {setting_tracks.TRACK_PREFIX}… ») "
                                       f"se copie ; « {track} » n'en est pas une."}
        try:
            return {**result, 'track': track,
                    'clip': setting_tracks.clip_of(holder, setting_tracks.name_of(track), start, end)}
        except ValueError as refused:
            return {**result, 'error': str(refused)}
    edits = {key: list(value) for key, value in (edits or {}).items() if value}

    def cuts():
        found = cut_said(holder, tracks, edits) if edits else {}
        return {place: {**axis_cut(said),
                        **({'received': bool(received(place))} if received else {})}
                for place, said in found.items()}

    def read(key):
        return (marks.read_derived(holder, key, edits[key], tracks)[0] if key in edits
                else marks.read_track(holder, key, tracks))

    stated = [t.key for t in (tracks if tracks is not None else marks.tracks_of(holder))]
    for key in (track, within_track):
        if key and key not in stated:
            return {'error': f"Piste inconnue : '{key}'. Pistes de {name} : "
                             f"{', '.join(stated)}."}
    try:
        limit = max(1, min(int(limit or limits[0]), limits[1]))
        offset = max(0, int(offset or 0))
    except (TypeError, ValueError):
        limit, offset = limits[0], 0

    ranged = start is not None or bool(within_track)
    try:
        if ranged and track and not within_track:
            # UNE piste entre deux bornes : elle seule est lue (`read_span` les lit toutes pour
            # dire ce que chacune a dans la plage — l'index, ou une plage posée par une marque).
            try:
                low, high = float(start), (None if end is None else float(end))
            except (TypeError, ValueError):
                raise ValueError(f"plage illisible : {start!r} → {end!r} (des secondes)")
            result['span'] = {'start': low, 'end': high}
            entries = marks.bounded(read(track), low, high)
        else:
            if ranged:
                span, in_span = marks.read_span(holder, start, end, key=within_track,
                                                rank=within_mark, tracks=tracks, edits=edits)
                result['span'] = span
            if not track:
                result['tracks'] = [
                    {'key': key, **said, **((facts or {}).get(key) or {}),
                     **({'edited': len(edits[key])} if key in edits else {}),
                     **({'in_span': len(in_span[key])} if ranged else {})}
                    for key, said in marks.outline(holder, tracks, edits).items()]
                masked = cuts()
                if masked:
                    result['cuts'] = masked
                return result
            entries = in_span[track] if ranged else [
                {'rank': rank, 'mark': mark} for rank, mark in enumerate(read(track))]
    except (IndexError, ValueError) as e:       # un rang sans marque, une plage mal posée
        return {**result, 'error': str(e)}
    except Exception as e:                      # une source ne doit jamais casser la porte
        logging.getLogger(__name__).warning('[marques] %s : lecture en échec : %s', name, e)
        return {**result, 'error': f"Marques illisibles pour {name} : {e}"}

    if light:
        # Une ligne de temps ne montre que les segments DE la card : ceux qu'une extraction a
        # laissés de côté n'y sont plus (`catalog/marks.OUTSIDE`) ; les autres gardent leur rang.
        entries = [entry for entry in entries if not entry['mark'].get(marks.OUTSIDE)]
    page = entries[offset:offset + limit]
    if light:
        page = [{**entry, 'mark': light_mark(entry['mark'])} for entry in page]
    result.update(track=track, marks=page, total=len(entries), returned=len(page))
    if track in edits:
        result['edited'] = len(edits[track])
    if PLACE_SEP in track:
        # La piste d'un FICHIER : ce que la card masque de ce fichier, toutes pistes confondues.
        place = track.rpartition(PLACE_SEP)[0]
        try:
            result['cut'] = cuts().get(place) or {
                'hidden': [], **({'received': bool(received(place))} if received else {})}
        except Exception:
            result['cut'] = {'hidden': []}
    if offset + len(page) < len(entries):
        result['next_offset'] = offset + len(page)
    return result


# ── LES GESTES d'une card sur les pistes de ses fichiers (2026-11-29, `ROUTE §10.7.14 ㉑`) ────────
#
# Décision de Fabien du 2026-11-28 : la piste appartient au FICHIER, ce qu'une card en fait — la
# masquer, la scinder, l'étiqueter : sa coupe — appartient à l'EMPLOI du fichier par cette card, et
# se range dans la table commune des entrées (`port_fields.store_port_edits`). Un geste est une
# DONNÉE (`catalog/marks` : `extend_edits` le contrôle avant qu'il n'entre dans la liste, le lecteur
# REJOUE la liste, la piste du fichier n'est jamais modifiée) ; défaire, c'est retirer le dernier.

class EditRefused(ValueError):
    """Un geste qui ne peut pas se poser sur cette piste de la card — sa raison se DIT à qui l'a
    demandé (la page, l'assistant)."""


#: La longueur d'une note jointe à un geste. Le nombre de gestes d'une piste se borne à
#: l'historique de la card (`card_history.LIMIT`) : au-delà, le plus ancien se FIGE ; sans table
#: d'historique, le geste neuf est refusé à la même limite.
NOTE_LIMIT = 500

#: Les trois demandes qui ne sont pas des gestes : défaire le DERNIER geste de la piste, rétablir
#: le dernier défait, les défaire tous (revenir à la piste du fichier) — dans l'historique de la
#: card (`card_history`).
UNDO, REDO, RESET = 'undo', 'redo', 'reset'

#: Ce qu'une porte LIT du corps d'un geste, en plus de sa piste, de son nom et de sa marque : ce
#: que les gestes demandent (`catalog/marks.EDIT_DETAILS`) et le mot qu'on y joint.
EDIT_FIELDS = ('at', 'count', 'set', 'start', 'end', 'time', 'to', 'note')


def card_edits(card) -> Dict[str, List[dict]]:
    """Les gestes que la card a posés, par clé de piste de CARD (`<place>.<piste>`) — ce que
    reçoivent les lecteurs (`marks_answer(edits=)`, `read_span`, `read_derived`). {} sans geste ;
    une requête quand la card n'en a aucun. Ne lève jamais."""
    from wama.common.utils.port_fields import input_rows, port_edits
    try:
        if not any(getattr(row, 'edits', None) for row in input_rows(card)):
            return {}
        return {f"{use['place']}{PLACE_SEP}{key}": edits
                for use in card_uses(card) if use['port'] is not None
                for key, edits in port_edits(card, use['port'], use['rank']).items()}
    except Exception:
        return {}


def _takes_edits(use: dict, producer: Producer) -> bool:
    """Une card peut-elle RANGER des gestes sur cette piste d'un de ses fichiers ? Il faut que la
    piste en déclare, dans une dérivée, et que le fichier soit une ENTRÉE de la card (un port : la
    liste se range dans son emploi). La règle de structure — dite à la page par l'index d'une face
    (`card_face_marks`, `editable`), opposée à un geste par `_edited_use`."""
    from wama.common.catalog.marks import DERIVED
    return bool(producer.track.gestures) and producer.track.edits == DERIVED \
        and use.get('port') is not None


def _edited_use(card, key: str, analysed: bool = True):
    """L'EMPLOI et le producteur de la piste de card `key`, quand des gestes peuvent s'y ranger ;
    sinon `EditRefused`, avec la raison. `analysed=False` : sans attendre que la piste soit analysée
    — reconstruire sa liste de gestes (défaire, rétablir) n'en a pas besoin."""
    from wama.common.catalog.marks import DERIVED, IN_PLACE, tracks_of
    for use in card_uses(card):
        for producer in producers_for(use['rel']):
            if f"{use['place']}{PLACE_SEP}{producer.key}" != key:
                continue
            if producer.track.edits != DERIVED or not producer.track.gestures:
                raise EditRefused(f"La piste « {key} » ne déclare aucun geste.")
            if not _takes_edits(use, producer):
                raise EditRefused(f"La piste « {key} » est celle d'un RÉSULTAT de l'élément : "
                                  f"les gestes se posent sur les pistes de ses entrées.")
            if analysed and producer.derived.state(use['rel'], schedule=False)['status'] != 'ready':
                raise EditRefused(f"La piste « {key} » n'est pas encore analysée.")
            return use, producer
    stated = next((t for t in tracks_of(card) if t.key == key), None)
    if stated is None:
        raise EditRefused(f"Piste inconnue : « {key} ».")
    raise EditRefused(f"La piste « {key} » se retouche sur la page d'édition de l'élément."
                      if stated.edits == IN_PLACE else
                      f"La piste « {key} » ne range pas ses gestes ici.")


def revised_edits(track, source, current, gesture: str, mark: Optional[int] = None,
                  bounded: bool = True, **details) -> List[dict]:
    """La liste des gestes d'une piste APRÈS une demande — `current` n'est pas modifiée, rien n'est
    rangé (`edit_card_track` le fait, la card verrouillée). `source` : les marques de la piste du
    fichier ; `mark` : un rang dans la piste telle qu'elle se montre (`source` rejouée par
    `current`). Un geste s'AJOUTE, contrôlé (`catalog/marks.extend_edits`) ; `undo` retire le
    dernier geste de la piste ; `reset` les retire tous — le chemin d'avant l'historique de la card
    (table absente), et la liste d'un serveur fictif de scénario. Défaire le geste d'UNE marque au
    milieu des autres n'existe plus (`WAMA_COLLABORATION §7.0bis`, 2026-12-09) : un masque se lève
    en masquant de nouveau le segment. `bounded` : refuser au-delà de `card_history.LIMIT` gestes —
    le chemin SANS historique ; avec lui, le plus ancien se fige (`edit_card_track`). Lève
    `EditRefused`, avec la raison."""
    from wama.common.catalog import marks
    current = list(current or ())
    # Le POINT DE DÉPART d'une card extraite (ses segments hors de la card) ne se défait pas.
    base = marks.base_length(current)
    if gesture == RESET:
        return current[:base]
    if gesture == UNDO:
        if len(current) <= base:
            raise EditRefused(f"Aucun geste à défaire sur la piste « {track.key} »"
                              + (" : ce qui reste est le point de départ de la card extraite." if base else "."))
        if mark is not None:
            raise EditRefused("Défaire porte sur le dernier geste de la piste, pas sur une marque : "
                              "pour lever un masque, masquer de nouveau le segment.")
        return current[:-1]
    if gesture == REDO:
        raise EditRefused("Rétablir attend l'historique de la card : relancer WAMA.")
    from wama.common.services import card_history
    if bounded and len(current) >= card_history.LIMIT:
        raise EditRefused(f"La piste « {track.key} » porte déjà {card_history.LIMIT} gestes : en "
                          f"défaire, ou revenir à la piste du fichier (`reset`).")
    asked = {name: value for name, value in details.items() if value is not None and value != ''}
    if isinstance(asked.get('note'), str):
        asked['note'] = asked['note'][:NOTE_LIMIT]
    try:
        return marks.extend_edits(track, source, current, gesture, mark, **asked)
    except marks.InvalidEdit as refused:
        raise EditRefused(str(refused))


def edit_card_track(card, key: str, gesture: str, mark: Optional[int] = None, *, user=None,
                    place: str = '', **details) -> dict:
    """Pose un GESTE de la card sur la piste `key` d'un de ses fichiers d'entrée — ou défait le
    dernier (`undo`), rétablit le dernier défait (`redo`), ou les défait tous (`reset`).
    ⭐ Depuis le 2026-12-09 (`WAMA_COLLABORATION §7.0bis`), chaque geste entre dans l'HISTORIQUE DE
    LA CARD (`card_history`, cible `key`, lieu `place`) : défaire ne retire plus rien — rétablir le
    refait, et `reset` (« revenir à la piste du fichier ») se rétablit aussi. Défaire le geste d'UN
    segment au milieu des autres (l'ancien `undo` avec `mark`) n'existe plus : c'était défaire un
    geste dont d'autres pouvaient dépendre ; on défait le dernier geste de la piste. Table de
    l'historique absente (migration à venir) : la liste d'après est celle de `revised_edits`, comme
    avant. `mark` : le rang de la marque visée
    DANS LA PISTE TELLE QU'ELLE SE MONTRE (dérivée comprise) ; `details` : ce que le geste demande
    (`catalog/marks.EDIT_DETAILS` : `at`, `count`, `set`, `start`, `end`, `time`, `to`) et `note`.
    `user` : qui le fait — il signe le geste (`by`), et le geste ABOUTI d'un collaborateur sur la
    card d'un autre est noté au journal des faits (`regle`, la trace d'attribution des réglages —
    `access_requests.record_collaborator_gesture`). Le DROIT de modifier la card se juge avant, à
    la porte (`scoping.editable_or_404`, `can_edit`).
    Rend `{'track', 'gesture', 'edits', 'count', 'masked', 'skipped'}` — le nombre de gestes de la
    piste, ses marques telles qu'elles se montrent, celles qui sont masquées, et les gestes plus
    anciens qui ne s'appliquent plus. Lève `EditRefused`, sans rien avoir changé.
    `extract` (« Extraire en card ») ne change pas la piste : il fait NAÎTRE une card
    (`extract_segments`, qui dit ce qu'il rend) — `set` = `{child: vrai|faux}` et, pour plusieurs
    segments, `ranks` (les rangs choisis) ou `active: vrai` (les segments actifs) ; sans eux, le
    segment `mark`."""
    from wama.common.catalog import marks
    from wama.common.services import card_history, setting_tracks
    from wama.common.utils.port_fields import port_edits
    if setting_tracks.owns(key):
        # Une piste de RÉGLAGE se range sur place, dans la table des pistes de réglage
        # (`ROUTE §10.7.15` ②) : le même geste, la même porte, un autre rangement.
        return setting_tracks.edit_track(card, key, gesture, mark, user=user, place=place, **details)
    if gesture == marks.EXTRACT:
        chosen = details.get('set') if isinstance(details.get('set'), dict) else {}
        ranks = None if chosen.get('active') else chosen.get('ranks', [mark])
        return extract_segments(card, key, ranks, user=user, place=place, child=chosen.get('child'))
    if marks.is_outside_edit({'gesture': gesture, 'set': details.get('set')}):
        raise EditRefused("Laisser un segment hors de la card est le geste de l'extraction : "
                          "masquer le segment, ou extraire ceux qu'on garde.")
    use, producer = _edited_use(card, key)
    tracks = card_tracks(card)
    track = next(t for t in tracks if t.key == key)
    source = marks.read_track(card, key, tracks)
    history = card_history.ready()
    if history and gesture in (UNDO, REDO, RESET):
        # Défaire, rétablir, tout défaire : dans l'historique de la card, qui reconstruit la liste
        # (`rebuild_card_track`). Les gestes rangés hors de l'historique y entrent d'abord, sous le
        # verrou du pas (`card_history.step` → `adopt_stored`).
        if gesture != RESET or card_history.done(card, key)                 or port_edits(card, use['port'], use['rank']).get(producer.key):   # piste nue : rien
            card_history.step(card, redo=gesture == REDO, target=key, every=gesture == RESET,
                              user=user, confirm=bool(details.get('confirm')))
        kept = port_edits(card, use['port'], use['rank']).get(producer.key, [])
    else:
        kept = _add_gestures(card, key, use, producer, track, source,
                             [(gesture, mark, {k: v for k, v in details.items() if k != 'confirm'})],
                             user=user, place=place, history=history)
    if user is not None:
        from wama.common.services.access_requests import record_collaborator_gesture
        record_collaborator_gesture(user, card, 'regle', detail={'track': key, 'gesture': gesture})
    shown, reports = marks.apply_edits(track, source, kept)
    return {'track': key, 'gesture': gesture, 'edits': len(kept), 'count': len(shown),
            'masked': sum(1 for one in shown if one.get('masked')),
            'skipped': [report for report in reports if not report['applied']]}


def extract_children(card) -> bool:
    """Une card extraite de `card` peut-elle être sa FILLE (rangée sous elle, `derived_from`) ? Il y
    faut le lien du mixin commun et la fabrique de lot de l'app (`derived_cards.derive_cards`) ;
    sinon l'extraction donne une card UNITAIRE. Ne lève jamais."""
    from wama.common.models import DerivedCardMixin
    from wama.common.utils.batch_views import element_declaration
    try:
        return isinstance(card, DerivedCardMixin) and element_declaration(type(card)) is not None
    except Exception:
        return False


def extract_segments(card, key: str, ranks: Optional[List[int]] = None, *, user=None,
                     place: str = '', child: Optional[bool] = None) -> dict:
    """EXTRAIT des segments de la piste `key` (la piste telle que la card la montre) en une card
    NEUVE qui ne garde qu'eux (`ROUTE §10.7.14 ⑳`) — demandes de Fabien du 2026-12-09 (« extraire
    le segment en une nouvelle card fille ou unitaire ») et du 2026-12-14 (« ce n'est pas forcément
    un seul segment […] une duplication qui ne montrerait que les segments actifs choisis par
    l'utilisateur ») : les parties d'une chanson, des plans d'une vidéo — tout segment d'une piste
    qui déclare le geste. `ranks` : les rangs choisis (la sélection) ; None : les segments ACTIFS
    (non masqués). Activer / désactiver et choisir sont le même mécanisme : seul le geste change.

    La card extraite est une COPIE de la source (ses réglages, ses gestes — `duplicate_instance`,
    résultats vidés) qui POINTE vers le même fichier : aucune copie du média. Chaque autre segment
    de la piste y est HORS DE LA CARD (`catalog/marks.OUTSIDE` : masqué — l'aperçu le saute, un
    traitement ne le reçoit pas —, ni montré ni compté) ; et son historique est FIGÉ à la naissance
    (`card_history.freeze`) : elle REPART À NEUF de ce qu'on a gardé, défaire ne rend pas le
    fichier entier. La piste de la source ne change pas. Les segments gardés se jouent dans l'ordre
    de la piste — celui du montage quand elle a été réordonnée (`cut_order`), la card née portant
    les gestes de sa source.

    `child` : vrai — une card FILLE, rangée sous la source avec ses autres cards dérivées
    (`derived_cards.derive_cards`, son rôle = les bornes des segments : extraire deux fois les mêmes
    segments rend la même card) ; faux — une card UNITAIRE, seule dans son lot, à celui qui extrait
    (le geste ⧉) ; None : fille quand l'app la range (`extract_children`). Le temps que la piste ne
    couvre pas (un trou entre deux segments) n'est pas masqué : la réponse le dit (`uncovered`).
    Rend `{'track', 'gesture': 'extract', 'card', 'child', 'existing', 'ranks', 'segments',
    'start', 'end', 'masked', 'uncovered'}` — `segments` : les bornes gardées ; `start`/`end` : du
    premier début à la dernière fin ; `masked` : les segments laissés hors de la card ;
    `existing` : la card fille de ces segments existait déjà, elle est rendue telle quelle.
    Lève `EditRefused`, sans rien avoir créé."""
    from django.db import transaction

    from wama.common.catalog import marks
    from wama.common.services import card_history
    from wama.common.utils.derived_cards import derive_cards, segments_role
    from wama.common.utils.intervals import subtract_intervals
    from wama.common.utils.port_fields import port_edits
    use, producer = _edited_use(card, key)
    if marks.EXTRACT not in producer.track.gestures:
        raise EditRefused(f"La piste « {key} » ne permet pas d'extraire un segment.")
    tracks = card_tracks(card)
    track = next(t for t in tracks if t.key == key)
    source = marks.read_track(card, key, tracks)
    shown, _reports = marks.apply_edits(track, source,
                                        port_edits(card, use['port'], use['rank']).get(producer.key, []))
    if ranks is None:
        ranks = [rank for rank, one in enumerate(shown) if 'start' in one and not one.get('masked')]
        if not ranks:
            raise EditRefused(f"Aucun segment actif sur la piste « {key} » : rien à extraire.")
    if not isinstance(ranks, (list, tuple)) or not ranks:
        raise EditRefused("Extraire attend les rangs des segments choisis (`ranks`).")
    for rank in ranks:
        if not isinstance(rank, int) or isinstance(rank, bool) or not 0 <= rank < len(shown):
            raise EditRefused(f"Aucun segment de rang {rank!r} sur la piste « {key} ».")
        one = shown[rank]
        if 'start' not in one:
            raise EditRefused("Seul un segment s'extrait : un événement n'a pas de durée.")
        if one.get('end') is None:
            raise EditRefused("Ce segment est encore ouvert (sa fin n'est pas connue) : il ne s'extrait pas.")
        if one.get('masked'):
            raise EditRefused("Un segment choisi est masqué : lever son masque pour l'extraire.")
    ranks = sorted(set(ranks))
    spans = [[float(shown[rank]['start']), float(shown[rank]['end'])] for rank in ranks]
    children = extract_children(card)
    child = children if child is None else bool(child)
    if child and not children:
        raise EditRefused("Cette application ne range pas de card sous une autre : extraire en card unitaire.")
    role = segments_role(spans)
    with transaction.atomic():
        # Déjà extraits en card fille : c'est elle (son identité), sa coupe est déjà faite.
        existing = child and type(card).objects.filter(derived_from=card, derived_role=role).exists()
        if child:
            (extracted,) = derive_cards(card, [(role, None)], field=None)
        else:
            extracted = _unitary_copy(card, user)
        kept = set(ranks)
        asked = [] if existing else [('mask', rank, {'set': {marks.OUTSIDE: True}})
                                     for rank, other in enumerate(shown)
                                     if rank not in kept and 'start' in other and not other.get(marks.OUTSIDE)]
        history = card_history.ready()
        if asked:
            # La card née porte la même piste (ses gestes sont recopiés) : les rangs sont les mêmes.
            own_use, own_producer = _edited_use(extracted, key)
            _add_gestures(extracted, key, own_use, own_producer, track, source, asked, user=user,
                          place=place, history=history)
        if history and not existing:
            # Elle repart À NEUF : ce qu'elle a reçu en naissant ne se défait pas.
            card_history.freeze(extracted)
    covered = sorted([float(m['start']), float(m['end'])] for m in shown
                     if 'start' in m and m.get('end') is not None)
    return {'track': key, 'gesture': marks.EXTRACT, 'card': extracted.pk, 'child': child,
            'existing': bool(existing), 'ranks': ranks, 'segments': spans,
            'start': min(start for start, _stop in spans), 'end': max(stop for _start, stop in spans), 'masked': len(asked),
            # Du début du fichier à la fin la plus tardive d'un segment (ils peuvent se chevaucher) :
            # ce que la piste ne couvre pas. ⏳ la queue du fichier après le dernier segment.
            'uncovered': subtract_intervals([[0.0, max(stop for _start, stop in covered)]], covered,
                                            min_len=marks.TOLERANCE) if covered else []}


def _unitary_copy(card, user):
    """La copie de `card` pour une card UNITAIRE : le geste ⧉ (`duplicate_instance`, la remise à
    zéro et les sorties vidées que l'app déclare), rangée SEULE dans son lot, à `user`."""
    from wama.common.services.light_inputs import InputUnreachable
    from wama.common.utils.batch_common import place_copy
    from wama.common.utils.batch_views import element_declaration
    from wama.common.models import LineageLink
    from wama.common.utils.queue_duplication import duplicate_instance
    declared = element_declaration(type(card))
    if declared is None:
        raise EditRefused("Cette application ne déclare pas comment copier une card : rien ne s'extrait.")
    try:
        copy = duplicate_instance(card, for_user=user, reset_fields=dict(declared['reset_on_duplicate']),
                                  clear_fields=list(declared['output_fields']),
                                  relation=LineageLink.RELATION_EXTRACT)
    except InputUnreachable as exc:         # reçue, son entrée n'est plus que chez son propriétaire (⧉)
        raise EditRefused(str(exc))
    place_copy(copy, card, batch_model=declared['batch_model'], item_extra=declared['item_extra'],
               batch_extra=declared['batch_extra'], alone=True, **declared['link'])
    return copy


def _add_gestures(card, key: str, use: dict, producer, track, source, asked, *, user, place: str,
                  history: bool) -> List[dict]:
    """Ajoute à la liste de la piste `key` les gestes `asked` (`[(geste, rang, détails), …]`, dans
    l'ordre, chacun fait sur la piste telle que les précédents l'ont laissée), la range, et met
    chaque geste ajouté dans l'historique de la card. Rend la liste rangée. Lever `EditRefused` ne
    range rien : la liste entière ou rien.
    Lire la liste, y ajouter, la ranger : UNE écriture à la fois par card — la card verrouillée le
    temps de l'écriture, comme pour ses autres enregistrements (`surface_views.surface_save`) ; sans
    quoi deux gestes simultanés (le propriétaire et un collaborateur) s'écraseraient. Le chemin d'UN
    geste (`edit_card_track`) et celui de la coupe d'une card extraite (`extract_segments`)."""
    from django.db import transaction
    from django.utils import timezone

    from wama.common.services import card_history
    from wama.common.utils.port_fields import port_edits, store_port_edits
    with transaction.atomic():
        type(card).objects.select_for_update().filter(pk=card.pk).first()
        if history:
            _adopt(card, key, use, producer)
        kept = current = port_edits(card, use['port'], use['rank']).get(producer.key, [])
        added = []
        for gesture, mark, details in asked:
            # Qui, quand : la trace d'un geste (`EDIT_TRACE`) — une demande de défaire n'en garde pas.
            signed = dict(details, on=timezone.now().isoformat(timespec='seconds'),
                          by=getattr(user, 'username', '') or None)
            before = len(kept)
            kept = revised_edits(track, source, kept, gesture, mark, bounded=not history, **signed)
            if len(kept) > before:
                added.append(kept[-1])
        try:
            store_port_edits(card, use['port'], producer.key, kept, use['rank'])
        except ValueError as refused:
            raise EditRefused(str(refused))
        if history and added and len(kept) > len(current):
            name = _use_file_of(card, use)
            for edit in added:
                card_history.record(card, key, {'edit': edit, 'file': name}, user=user, place=place)
            # L'historique GLISSE (Fabien, 2026-12-09) : au-delà de sa limite, le plus ancien
            # geste se fige — il reste dans la liste, il ne se défait plus.
            card_history.freeze_oldest(card, key)
    return kept


def _use_file_of(card, use: dict) -> str:
    """Le fichier que porte aujourd'hui l'emploi `use` (son port, son rang) : les gestes rangés pour
    lui ne valent que pour lui (`port_fields.port_edits`)."""
    from wama.common.utils.port_fields import _use_file
    return _use_file(card, use['port'], use['rank']) or ''


def _adopt(card, key: str, use: dict, producer) -> int:
    """Les gestes de la piste rangés HORS de l'historique de la card — avant lui, ou par du code
    d'avant la relance — y entrent, faits, à la suite de ceux qu'il connaît (lieu `migrated`, auteur
    lu de leur trace `by`). Rien ne se perd : sans eux, défaire reconstruirait la liste sans eux.
    Une liste qui ne PROLONGE pas ce que l'historique connaît se dit au journal, sans rien adopter :
    rend alors -1, et rien ne se défait sur cette piste (la reconstruire perdrait sa liste).
    Les gestes de l'historique posés sur un AUTRE fichier que celui de l'emploi (il a été remplacé)
    en sortent : ils n'ont plus d'objet (`port_fields.port_edits`), et défaire les compterait sans
    rien changer (relecture du 2026-12-09). Rend le nombre de gestes adoptés. La card verrouillée."""
    import logging

    from django.contrib.auth import get_user_model

    from wama.common.services import card_history
    from wama.common.utils.port_fields import port_edits
    stored = port_edits(card, use['port'], use['rank']).get(producer.key, [])
    name = _use_file_of(card, use)
    if name:
        card_history.prune(card, key, lambda gesture: isinstance(gesture, dict)
                           and gesture.get('file') == name)
    known = [g.get('edit') for g in card_history.done(card, key)
             if isinstance(g, dict) and g.get('file') == name]
    if stored == known:
        return 0
    if len(stored) < len(known) or stored[:len(known)] != known:
        logging.getLogger(__name__).warning(
            "[media_marks] gestes de %s hors historique non adoptés : la liste ne prolonge pas "
            "l'historique", key)
        return -1
    users = get_user_model()
    for edit in stored[len(known):]:
        login = edit.get('by') if isinstance(edit, dict) else None
        author = users.objects.filter(username=login).first() if login else None
        card_history.record(card, key, {'edit': edit, 'file': name}, user=author, place='migrated')
    return len(stored) - len(known)


def adopt_stored(card) -> set:
    """`_adopt` sur toutes les pistes à gestes des fichiers d'entrée de la card — avant de défaire
    ou de rétablir (`card_history.step`), sous son verrou. Rend les clés des pistes dont la liste
    rangée ne prolonge pas l'historique : rien ne s'y défait."""
    diverged = set()
    for use in card_uses(card):
        if use['port'] is None:
            continue
        for producer in producers_for(use['rel']):
            if not _takes_edits(use, producer):
                continue
            key = f"{use['place']}{PLACE_SEP}{producer.key}"
            if _adopt(card, key, use, producer) < 0:
                diverged.add(key)
    return diverged


def use_files(card) -> dict:
    """`{lieu: fichier}` — le fichier que porte aujourd'hui chaque emploi d'entrée de la card : ce
    que désignent les gestes de ses pistes (la copie d'une card les y rapporte, `card_history.copy`)."""
    return {use['place']: _use_file_of(card, use) for use in card_uses(card) if use['port'] is not None}


def rebuild_card_track(card, key: str, gestures: list) -> list:
    """La liste des gestes de la piste `key` d'un fichier d'entrée RECONSTRUITE : les gestes faits de
    l'historique de la card (`gestures`, dans l'ordre) posés pour le fichier que l'emploi porte
    AUJOURD'HUI — un geste posé sur un fichier remplacé n'a plus d'objet (`port_edits`). Ce que fait
    défaire ou rétablir (`card_history._rebuild`). Lève `EditRefused`."""
    from wama.common.utils.port_fields import store_port_edits
    use, producer = _edited_use(card, key, analysed=False)
    name = _use_file_of(card, use)
    edits = [g['edit'] for g in gestures
             if isinstance(g, dict) and isinstance(g.get('edit'), dict) and g.get('file') == name]
    try:
        store_port_edits(card, use['port'], producer.key, edits, use['rank'])
    except ValueError as refused:
        raise EditRefused(str(refused))
    return edits


def _checked_params(producer: Producer, params: Optional[dict]) -> dict:
    """Les réglages d'une analyse, par LA porte de la fonction déclarée (types, bornes, refus
    nommés) ; sans fonction au catalogue, tels quels."""
    from wama.common.catalog import function_catalog as fc
    spec = fc.get(producer.function) if producer.function else None
    return spec.call_params(params or {}) if spec is not None else dict(params or {})


def make_media_marks(rel: str, key: str, params: Optional[dict] = None) -> bool:
    """Analyse un média et range sa piste `key` — idempotent : ce qui est rangé et à jour reste,
    sauf si `params` demande d'autres réglages que ceux qui l'ont produit (l'analyse est alors
    refaite, et REMPLACE : une piste, un jeu de réglages). Rend True si la piste est prête. Un
    échec se marque (`marks_state` le dit) ; un producteur inconnu ou un réglage refusé lève
    `ValueError`."""
    import logging

    from wama.common.catalog.function_catalog import resolve_impl

    from .derived_json import original, version_of
    producer = producers().get(key)
    if producer is None:
        raise ValueError(f"producteur de marques inconnu : « {key} » "
                         f"({', '.join(sorted(_PRODUCERS)) or 'aucun inscrit'})")
    rel = media_rel(rel)
    if not rel or producer not in producers_for(rel):
        raise ValueError(f"« {key} » n'analyse pas ce média ({', '.join(producer.natures)}, "
                         "dans les médias de WAMA)")
    wanted = _checked_params(producer, params)
    derived = producer.derived
    stored = derived.fresh(rel)
    if stored and stored.get('v') == STORED_VERSION and (
            params is None or wanted == (stored.get('params') or {})):
        return True
    if version_of(rel) is None:
        return False
    try:
        found = resolve_impl(producer.detect)(original(rel), **wanted)
    except Exception as error:
        logging.getLogger(__name__).warning('[marques] %s de %s en échec : %s', key, rel, error)
        found = None
    return _store(producer, rel, wanted, found)


def _store(producer: Producer, rel: str, params: dict, found) -> bool:
    """Range ce qu'une analyse a trouvé. Un producteur seul : ses lignes. Une ANALYSE partagée :
    `{clé: lignes}`, chaque piste de l'analyse dans son fichier — une piste laissée vide est prête
    et vide. Rien du tout : l'échec se marque pour cette version du média. Rend True si la piste
    de `producer` est rangée."""
    if not producer.analysis:
        rows = list(found or [])
        return producer.derived.store(rel, {'v': STORED_VERSION, 'producer': producer.key,
                                            'params': params, 'marks': rows} if rows else None)
    found = {key: list(rows or []) for key, rows in dict(found or {}).items()}
    if not any(found.values()):
        return producer.derived.store(rel, None)
    done = False
    for mate in producers_for(rel):
        if mate.analysis == producer.analysis:
            stored = mate.derived.store(rel, {
                'v': STORED_VERSION, 'producer': mate.key, 'analysis': mate.analysis,
                'params': params, 'marks': found.get(mate.key) or []})
            done = done or (stored and mate.key == producer.key)
    return done


def mark_failed(rel: str, key: str) -> None:
    """Dit l'ÉCHEC de l'analyse de la piste `key` pour cette version du média quand elle n'a pas
    pu commencer (la tâche d'une app dont le modèle ne s'installe pas) : sans cela la piste
    resterait « en file » jusqu'à l'oubli de sa marque. Ne lève jamais."""
    try:
        producer = producers().get(key)     # le registre CHARGÉ : un worker neuf n'a rien lu
        rel = media_rel(rel)
        if producer is not None and rel:
            producer.derived.store(rel, None)
    except Exception:
        pass


def deposit(rel: str, analysis: str, found: Optional[dict]) -> bool:
    """Range les pistes de l'ANALYSE `analysis` de ce média quand elle a tourné AILLEURS — le
    process d'une card qui fait passer le même modèle sur le même fichier (la partition réduite
    d'un cover décode aussi la structure du morceau) : ce qui est calculé une fois n'est ni jeté ni
    recalculé. `found` : `{clé de piste: lignes}`. Rend True si quelque chose est rangé ; ne lève
    jamais (un dépôt ne fait pas échouer le process qui l'offre)."""
    import logging

    from .derived_json import version_of
    try:
        rel = media_rel(rel)
        mates = [p for p in producers_for(rel) if rel and analysis and p.analysis == analysis]
        if (not mates or version_of(rel) is None
                or not any((found or {}).get(p.key) for p in mates)):
            return False
        return _store(mates[0], rel, {}, found)
    except Exception as error:
        logging.getLogger(__name__).warning('[marques] dépôt de %s pour %s en échec : %s',
                                            analysis, rel, error)
        return False


def summary(rel: str, key: str) -> str:
    """Une phrase sur la piste rangée d'un média (« Plans — 12 sur 0:34 ») — ce qu'un lancement
    rend à qui l'a demandé (un nœud du Studio, une console). La durée couverte se dit par le
    formateur commun, sur l'axe du temps seulement."""
    producer = producers().get(key)
    found = extent(read_media_tracks(rel).get(key) or []) if producer else {'count': 0}
    if not producer or not found['count']:
        return f"{producer.track.label if producer else key} — aucune marque"
    covered = ''
    if producer.track.axis == 'time' and found.get('end') is not None:
        from .durations import format_duration
        covered = format_duration(found['end'] - found['start'])
    return f"{producer.track.label} — {found['count']}" + (f" sur {covered}" if covered else '')
