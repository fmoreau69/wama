"""Une partition rendue dans un format qu'on peut EMPORTER (2026-12-02, décision de Fabien : « OK avec
ta proposition » — MIDI et MusicXML — « mais il faut aussi pouvoir télécharger le pdf lisible »).

Une partition vit chez WAMA en ABC (du texte : c'est ce qu'écrivent les moteurs, ce que la page
d'édition corrige et ce que YuE2 lit) ; hors de WAMA, peu de logiciels ouvrent ce format. Le ⬇ offre
donc, pour TOUTE partition qu'une card porte, les quatre formats de `SCORE_FORMATS` :

  pdf        la gravure, à lire et à imprimer — la MÊME que l'export PDF de la page
             (`WamaScorePlayer.printable`), jouée par Chromium (`page_pdf.html_pdf`) ;
  musicxml   l'échange entre logiciels de partition (MuseScore, Finale, Sibelius…) — `abc2xml`,
             l'autre sens de la librairie qui fait déjà MusicXML → ABC ;
  mid        les notes ÉCRITES (séquenceurs, Guitar Pro, évaluation) — le MIDI qu'écrit la page
             (`midi_render.abc_to_midi`) ;
  abc        le texte, tel quel : ce que WAMA relit.

Un fichier DÉJÀ au format demandé est servi tel qu'il est (un MIDI fourni n'est pas réécrit).
"""
from __future__ import annotations

import html
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

#: L'ordre du menu : ce qu'on lit, ce qu'on échange, ce qu'on joue, le texte de WAMA.
SCORE_FORMATS = ('pdf', 'musicxml', 'mid', 'abc')
#: Les extensions de fichier qui SONT déjà un format du menu.
_SAME = {'mid': ('.mid', '.midi'), 'musicxml': ('.musicxml',), 'abc': ('.abc',)}


def is_score(name) -> bool:
    """`name` est-il une partition (`SCORE_EXTENSIONS`, la déclaration unique) ?"""
    from wama.common.app_registry import SCORE_EXTENSIONS
    return Path(str(name or '')).suffix.lower() in SCORE_EXTENSIONS


def abc_to_musicxml(abc: str) -> str:
    """Le document MusicXML de la partition ABC. Lève `ValueError` quand rien n'en sort.

    `getXmlDocs`, la conversion elle-même — pas `convert_abc2xml`, l'emballage du paquet, qui relit
    les ARGUMENTS DU PROCESSUS (le piège de `musicxml_score.musicxml_to_abc`). Les repères de
    synchronisation de WAMA en sont retirés : ils ne disent rien à un logiciel de partition. Une
    ligne `abc-include` aussi : `abc2xml` lirait ce fichier du SERVEUR dans la partition."""
    from abc_xml_converter.abc2xml import fixDoctype, getXmlDocs
    from wama.common.utils.score_timing import without_sync
    # Ligne par ligne au sens de la LIBRAIRIE (`splitlines` : saut de page, séparateur Unicode…) : un
    # motif en `^` laissait passer une inclusion placée après l'un d'eux.
    text = '\n'.join(line for line in without_sync(abc).splitlines()
                     if not re.match(r'(?i)(%%|I:)\s*abc-include', line))
    if not text.strip():
        raise ValueError('partition vide')
    documents = getXmlDocs(text)
    if not documents:
        raise ValueError('partition illisible : aucune musique convertie en MusicXML')
    return fixDoctype(documents[0])


def _print_scripts() -> list:
    """Les scripts qui GRAVENT la partition, tels que la brique partition les déclare."""
    from wama.common.surfaces import BRICKS
    return [path for path in BRICKS['score_view'].requires
            if 'abcjs' in path or path.endswith(('wama-score.js', 'wama-score-player.js'))]


#: L'adresse que la page demande quand rien n'a été gravé : une page blanche n'est pas une partition.
_NOT_ENGRAVED = '/partition-non-gravee'


def _print_page(abc: str, title: str) -> str:
    """La page HTML qui grave `abc` (elle ne demande que des statiques)."""
    from django.conf import settings
    # `<` échappé : un titre ou des paroles qui porteraient `</script>` fermeraient le script.
    source = json.dumps(abc).replace('<', '\\u003c')
    # Une partition extraite n'a pas de titre écrit (`T:`) : le nom donné l'est au-dessus.
    heading = '' if not title or re.search(r'(?m)^T:\s*\S', abc) else f'<h1>{html.escape(title)}</h1>'
    # La version de chaque script entre dans la page, donc dans la clé du cache.
    from wama.common.services.page_pdf import static_version
    scripts = ''.join(f'<script src="{settings.STATIC_URL}{path}?v={static_version(path)}"></script>'
                      for path in _print_scripts())
    return ('<!doctype html><html><head><meta charset="utf-8">'
            f'<title>{html.escape(title or "Partition")}</title>'
            '<style>body{margin:0 12mm;background:#fff;color:#000}'
            'h1{font:600 18px serif;text-align:center;margin:8mm 0 0}'
            'svg{width:100%;height:auto;page-break-inside:avoid}</style></head><body>'
            f'{heading}{scripts}<script>(function () {{ var engraved = "";'
            f'try {{ engraved = WamaScorePlayer.printable({source}); }} catch (e) {{}}'
            f'document.body.insertAdjacentHTML("beforeend", engraved.indexOf("<svg") >= 0 ? engraved : '
            f'"<img src={_NOT_ENGRAVED}>"); }})();</script></body></html>')


def abc_to_pdf(abc: str, title: str = '') -> bytes:
    """Le PDF A4 de la partition ABC. Lève `ValueError` (partition vide) ou `RuntimeError` (aucun
    navigateur sur le serveur)."""
    from wama.common.services.page_pdf import html_pdf, static_fetch
    from wama.common.utils.score_timing import without_sync
    if not str(abc or '').strip():
        raise ValueError('partition vide')
    blank = []

    def fetch(target):
        if target.startswith(_NOT_ENGRAVED):
            blank.append(target)
        return static_fetch(target)
    out = html_pdf(_print_page(without_sync(abc), title), fetch=fetch, page_path='/partition/')
    if out is None:
        raise RuntimeError('PDF indisponible : aucun navigateur sur le serveur')
    if blank:
        out.unlink(missing_ok=True)           # jamais gardée au cache
        raise ValueError('partition illisible : rien à graver')
    return out.read_bytes()


def render_score(path, fmt: str, title: str = '') -> tuple:
    """`(extension, octets)` de la partition `path` au format `fmt` (`SCORE_FORMATS`). Lève
    `ValueError` (format inconnu, partition illisible) ou `RuntimeError` (PDF indisponible)."""
    from wama.common.utils.score_source import abc_view, shown_as_abc
    path, fmt = Path(path), str(fmt or '').lower().lstrip('.')
    if fmt not in SCORE_FORMATS:
        raise ValueError(f'format de partition inconnu : {fmt}')
    if path.suffix.lower() in _SAME.get(fmt, ()):
        return fmt, path.read_bytes()
    if fmt == 'musicxml' and path.suffix.lower() == '.mxl':
        from wama.common.utils.musicxml_score import read_musicxml
        return fmt, read_musicxml(path).encode('utf-8')
    abc = abc_view(path, title) if shown_as_abc(path) else path.read_text(encoding='utf-8', errors='replace')
    return render_abc(abc, fmt, title or path.stem)


def render_abc(abc: str, fmt: str, title: str = '') -> tuple:
    """`(extension, octets)` d'une partition ABC déjà lue — la partition d'un LOT, assemblée."""
    if fmt == 'abc':
        return fmt, abc.encode('utf-8')
    if fmt == 'musicxml':
        return fmt, abc_to_musicxml(abc).encode('utf-8')
    if fmt == 'mid':
        from wama.common.utils.midi_render import abc_to_midi
        return fmt, abc_to_midi(abc, written=True)
    if fmt == 'pdf':
        return fmt, abc_to_pdf(abc, title)
    raise ValueError(f'format de partition inconnu : {fmt}')


def rendered_or_none(path, fmt: str, title: str = ''):
    """`render_score`, ou None en le journalisant : une archive ou un ⬇ ne tombe pas en erreur pour
    UNE partition qu'on ne sait pas rendre (l'idiome des rendus d'app, `export_formats`)."""
    try:
        return render_score(path, fmt, title)
    except Exception as error:                      # abc2xml et V8 lèvent de tout
        logger.warning('[partition] %s non rendue en %s : %s', path, fmt, error)
        return None
