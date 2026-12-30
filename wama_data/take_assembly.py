"""
Une prise qui porte des DONNÉES devient un `.wdat` (2026-12-29, `ROADMAP §32.8`) — inscrit par `apps.py` au process
« Assemblage » du substrat (`common/services/assembly_process.register_data_assembly`), qui ne connaît pas ce monde.

Rien n'est écrit ici que `containers.write` ne sache déjà écrire : ce module POSE les sources sur un même axe.

L'AXE EST L'HEURE DE WAMA, son zéro le premier départ connu (attribut `take_origin`). Chacun y a sa place :
  * un flux d'un journal garde les instants de SA source ; son `offset` est l'écart mesuré de l'horloge du poste ; une
    dérive régulière, plus grande que son erreur, est CORRIGÉE (Fabien, 2026-12-30) ;
  * une vidéo, un son restent des fichiers, LIÉS (`WamaMedia`) avec leur départ ;
  * une base déjà faite par WAMA se replace par son `take_origin`.
Une source dont le départ n'est pas connu commence avec les autres, et c'est DIT : jamais supposé en silence.

Les mesures d'horloge entrent dans le fichier comme un flux (`time` : l'heure de WAMA sur l'axe, `other_time` : la
même à l'horloge du poste, corrigée comme ses flux). C'est la correspondance que lit `pulse_retime`, le geste du
catalogue pour ce qui n'est pas corrigé d'office. La correction est la SIENNE : même fonction (`pulses.retime`), même
colonne `source_time` pour les instants d'origine, qui ne se perdent jamais.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ORIGIN, BEGAN, REMARKS = 'take_origin', 'take_began', 'take_remarks'


def _free(wanted, taken) -> str:
    """Un nom que rien ne porte dans `taken` (qui le reçoit), à la graphie des tables près."""
    from .core.naming import normalize
    name, rank = wanted[0], 2
    for name in wanted:
        if normalize(name) not in taken:
            break
    while normalize(name) in taken:
        name, rank = f'{wanted[-1]} {rank}', rank + 1
    taken.add(normalize(name))
    return name


def _log_part(source):
    from .core.live_log import read_log
    from .sources.wlive import corrected, offset_of, read_again, starts_at, stream_spec
    log, label = read_log(source['path']), source['name']
    start, known = starts_at(log), log.offset()
    if start is None:
        raise ValueError('aucune donnée reçue')
    base = known[0] if known else -start
    said = [f"« {label} » : {log.unread} ligne(s) illisible(s), écartée(s)"] if log.unread else []
    said.extend(f'« {label} » : {told}' for told in log.said)
    said.extend(f"« {label} » : « {s.name} » n'a aucune colonne lisible ; {len(s.times)} instant(s) gardé(s), leurs valeurs "
                "restent dans le journal" for s in log.streams if not s.columns and any(s.values(0, 1)))
    lost = sum(s.losses for s in log.streams)
    if lost:
        said.append(f"« {label} » : {lost} échantillon(s) perdu(s) avant d'arriver au poste (numéros manquants)")
    if undated := sum(s.undated for s in log.streams):
        said.append(f"« {label} » : {undated} échantillon(s) sans instant, ou datés à plus d'un jour de la prise, écarté(s)")
    if log.other_clock:
        said.append(f"« {label} » : ses instants ne sont pas à l'horloge que le relais a mesurée (son réglage `clock`) ; "
                    "l'écart avec WAMA est inconnu")
    elif lost_place := [s.name for s in log.streams if s.other_clock]:
        said.append(f"« {label} » : {', '.join(lost_place)} n'est pas à l'horloge que le relais a mesurée ; placé avec le "
                    "début des autres flux, à vérifier")
    if log.jump:
        said.append(f"« {label} » : l'horloge de ce poste a sauté de {log.jump:.1f} s pendant la prise (remise à l'heure) ; "
                    "ses données ne sont pas à leur place d'un côté du saut. Leur ordre d'arrivée reste dans le journal")
    if silent := log.silence():
        said.append(f"« {label} » : WAMA injoignable pendant {silent / 60:.0f} min ; l'horloge du poste n'a pas été mesurée pendant ce "
                    "temps, une remise à l'heure n'y serait vue que par ce qui en reste après")
    facts, line = {}, None
    if known:
        facts = {'offset_s': known[0], 'error_s': known[1], 'measures': len(log.clock)}
        if drift := log.drift():
            line, apart = log.correction(), max(log.apart(), abs(drift[0]) if abs(drift[0]) > drift[1] else 0.0)
            facts.update(drift_s=drift[0], drift_error_s=drift[1], over_s=drift[2], apart_s=apart, corrected=bool(line), line=line)
            if apart and not line and not log.jump:
                said.append(f"« {label} » : son horloge s'est écartée jusqu'à {1000 * apart:.0f} ms de celle de WAMA, de façon irrégulière "
                            f"ou trop peu mesurée : non corrigé (« Horloge {label} » la mesure ; au Studio, « Recaler un flux par ses "
                            "impulsions » la corrige)")
            if line:
                said.append(f"« {label} » : son horloge a dérivé de {1000 * drift[0]:.0f} ms en {drift[2] / 60:.0f} min ; corrigé, les "
                            "instants d'origine sont dans la colonne « source_time »")
                dated = [s.times for s in log.streams if len(s.times) and not s.other_clock]
                beyond = max(line[0][0] - min(t[0] for t in dated), max(t[-1] for t in dated) - line[-1][0])
                if (left := beyond * abs(drift[0]) / drift[2]) > drift[1]:
                    said.append(f"« {label} » : {beyond / 60:.0f} min de données hors des mesures de l'horloge ; jusqu'à "
                                f"{1000 * left:.0f} ms de dérive y restent")

    def add(place, shift):
        for stream in log.streams:
            if len(stream.times):
                offset = offset_of(log, stream, base, start)
                spec = stream_spec(stream, offset)
                place((corrected(spec, line, base) if line and not stream.other_clock else spec).to_signal(), offset - shift)
        if known:
            place(_clock_signal(label, log.clock, base, shift, line), 0.0)
    if line:
        start = read_again([start], line, base)[0]
    return {'began': start + base if known else None, 'add': add, 'said': said, 'clock': facts,
            'software': log.software}


def _going_forward(measures):
    """Les mesures dont les deux temps avancent ensemble. Deux mesures plus proches que leur erreur peuvent se
    croiser : des deux, la plus précise reste — une correspondance qui recule ne se lit pas."""
    kept = []
    for measure in measures:
        while kept and (measure[0] <= kept[-1][0] or measure[1] <= kept[-1][1]) and measure[2] < kept[-1][2]:
            kept.pop()
        if not kept or (measure[0] > kept[-1][0] and measure[1] > kept[-1][1]):
            kept.append(measure)
    return kept


def _clock_signal(label, measures, base, shift, line=None):
    """Les mesures d'horloge d'un poste, leurs DEUX temps sur l'axe : ce que `pulse_retime` compare aux flux relus.
    L'heure du poste y est corrigée comme eux (`line`) : recaler une seconde fois ne corrige pas deux fois, il ne reste
    que le bruit de chaque mesure ; `offset` reste l'écart mesuré."""
    from wama.common.catalog.data_types import DataType

    from .core.temporal import Signal, SignalMeta
    from .sources.wlive import read_again
    measures = _going_forward(measures)
    own = [there for there, _here, _error in measures]
    rows = [{'other_time': at + base - shift, 'offset': here - there, 'error': error}
            for at, (there, here, error) in zip(read_again(own, line, base) if line else own, measures)]
    return Signal(SignalMeta(name=f'Horloge {label}', data_type=DataType.EVENTS, is_base=False,
                             units={'other_time': 's', 'offset': 's', 'error': 's'},
                             comments="l'heure de WAMA et celle du poste, au même moment"),
                  [here - shift for _there, here, _error in measures], rows=lambda i, j: rows[i:j])


def _base_part(source):
    """Un enregistrement déjà en forme (`.wdat`, `.trip`, `.rec`) : ses flux, son axe, ses vidéos liées."""
    from .sources import load, probe
    from .work_file import beside_the_streams
    info, found = probe(source['path']), load(source['path'])
    span = found.span()
    if span is None:
        raise ValueError('aucun flux daté')
    try:
        began = float((info.attributes or {}).get(ORIGIN))
    except (TypeError, ValueError):
        began = None
    base = began if began is not None else -span[0]

    renamed = {}

    def add(place, shift):
        for name in found.names:
            renamed[name] = place(found.get(name), found.offset(name) + base - shift)
    held = beside_the_streams(source['path'], info)
    held.media = [{**m, 'offset': float(m.get('offset') or 0.0) + base} for m in held.media]
    held.attributes = {k: v for k, v in held.attributes.items() if k not in (ORIGIN, BEGAN, REMARKS)}
    said = (info.attributes or {}).get(REMARKS, '').splitlines()      # ce qu'elle disait d'elle-même reste vrai
    return {'began': began, 'add': add, 'said': said, 'clock': {}, 'software': '', 'held': held, 'renamed': renamed}


def _attribute(context, key, value, label) -> None:
    context.attributes[key if context.attributes.get(key, value) == value else f'{key} ({label})'] = value


def _gather(context, made, shift, label, names, say) -> None:
    """Ce qu'une base portait à côté de ses flux entre dans celle qu'on écrit ; un nom déjà pris est complété, et ce
    qui le citait (`work.base.<table>`, `work.fingerprint.<table>`) suit."""
    from .work_file import BASE_PREFIX, FINGERPRINT_PREFIX
    held, renamed = made['held'], made['renamed']
    context.media.extend({**m, 'offset': m['offset'] - shift} for m in held.media)
    for table in held.tables:
        renamed[table['name']] = _free([table['name'], f"{table['name']} ({label})"], names)
        context.tables.append({**table, 'name': renamed[table['name']]})
    for manifest in held.manifests:
        def stamp(m):
            return str(m.get('manifest_kind') or m.get('kind')), str(m.get('key'))
        same = next((m for m in context.manifests if stamp(m) == stamp(manifest)), None)
        if same is None:
            context.manifests.append(manifest)
        elif same != manifest:
            say(f"« {label} » : son manifeste « {manifest.get('key')} » n'est pas celui d'une autre source ; le premier est gardé.")
    for key, value in held.attributes.items():
        for prefix in (BASE_PREFIX, FINGERPRINT_PREFIX):
            if key.startswith(prefix):
                key = prefix + renamed.get(key[len(prefix):], key[len(prefix):])
                if prefix == BASE_PREFIX:
                    link = json.loads(value)
                    value = json.dumps({**link, 'base': renamed.get(link.get('base'), link.get('base'))}, ensure_ascii=False)
                break
        _attribute(context, key, value, label)


def write_take(sources, target, say) -> list:
    """Écrit `target` (`.wdat`) depuis `sources` = `[{path, rel, name, began, data}]` — `data` : le fichier porte
    des données ; `began` : l'heure de WAMA à son départ, ou None ; `rel` : son chemin dans WAMA. Rend les REMARQUES,
    ce que la personne doit savoir ; elles sont aussi dans le fichier (`take_remarks`), et `say(texte)` les dit. Lève `ValueError` quand aucune donnée ne se lit."""
    from .containers import Context, write
    from .core.live_log import EXTENSION
    from .core.temporal import TemporalReferential
    parts, labels, remarks = [], set(), []

    def remark(text):
        remarks.append(text)
        say(text)
    for source in ({**s, 'name': _free([s['name']], labels)} for s in sources if s['data']):
        try:
            made = (_log_part if Path(source['path']).suffix.lower() == EXTENSION else _base_part)(source)
        except (ValueError, OSError) as exc:
            remark(f"« {source['name']} » laissé de côté : {exc}")
            continue
        parts.append((source, made))
    if not parts:
        raise ValueError("Cette prise n'a aucune donnée lisible.")
    videos = [s for s in sources if not s['data']]
    known = [made['began'] for _s, made in parts] + [s['began'] for s in videos]
    origin = min((k for k in known if k is not None), default=None)
    zero = origin or 0.0
    if any(k is None for k in known) and len(known) > 1:
        names = [s['name'] for s, k in zip([s for s, _m in parts] + videos, known) if k is None]
        remark(f"Départ inconnu pour {', '.join(names)} : placé avec le début de la prise, à vérifier.")

    referential, context = TemporalReferential(Path(target).stem), Context()
    names = set()                                # flux et tables : le catalogue les range ensemble
    for source, made in parts:
        shift = zero if made['began'] is not None else 0.0

        def place(signal, offset, label=source['name']):
            signal.meta.name = _free([signal.meta.name, f'{signal.meta.name} ({label})'], names)
            referential.add(signal, offset=offset)
            return signal.meta.name
        made['add'](place, shift)
        if 'held' in made:
            _gather(context, made, shift, source['name'], names, remark)
        for text in made['said']:
            remark(text)
        if made['clock']:
            _attribute(context, f"clock:{source['name']}", json.dumps(made['clock']), 'journal')
        if made['software']:
            _attribute(context, f"software:{source['name']}", made['software'], 'journal')
    context.media.extend({'file': v['rel'], 'description': v['name'],
                          'offset': v['began'] - zero if v['began'] is not None else 0.0} for v in videos)
    if origin is not None:
        context.attributes[ORIGIN] = repr(origin)
        context.attributes[BEGAN] = datetime.fromtimestamp(origin, timezone.utc).isoformat(timespec='milliseconds')
    if remarks:
        context.attributes[REMARKS] = '\n'.join(remarks)
    report = write(referential, target, context=context, overwrite=True)
    say(f'{report.notes} ; {len(context.media)} vidéo(s) ou son(s) lié(s)')
    return remarks
