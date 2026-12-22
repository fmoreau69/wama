# Construit la page WAMA du rapport « colonnes des exports par véhicule » du cam_analyzer (menu
# « Présentations & annexes » › Rapports, `wama.common.reports.REPORTS`) — demande de Fabien du 2026-12-16 :
# expliciter, colonne par colonne, les deux CSV téléchargeables « Insertions par véhicule » et
# « Dépassements », et dire exactement quelles lignes ils contiennent. Le rapport du PIPELINE est l'autre
# page (`build_cam_analyzer_report.py`) ; celle-ci ne décrit pas la chaîne, seulement ce qu'elle livre.
#
# Les FAITS viennent du code et de la session, jamais recopiés à la main : l'ordre et les en-têtes des
# colonnes (`vehicle_tables.EXPORTS`, la déclaration que l'export lit), les seuils de sélection (constantes
# de `wama_data.functions.driving.vehicle_interactions`), le séparateur et la première ligne (le CSV
# réellement rendu par `vehicle_tables.csv_text`), les remplissages et les valeurs (les tableaux de la
# session). Le texte qui explique chaque colonne est écrit ici (`INSERTIONS`, `OVERTAKES`) : une colonne
# déclarée sans explication est SIGNALÉE en console et dans la page.
#
# Usage (racine du dépôt) — lit la base et les tableaux, n'écrit que le gabarit :
#     python manage.py shell < scripts/reports/build_cam_analyzer_exports_report.py
import datetime as dt
import sys
from collections import Counter
from pathlib import Path

from wama_data.functions.driving import vehicle_interactions as vi
from wama_lab.cam_analyzer.models import AnalysisSession, TemporalSegment
from wama_lab.cam_analyzer.utils import vehicle_tables as vt
from wama_lab.cam_analyzer.utils.prediction_adapter import CLASS_DIMS, gps_time_mapping

HERE = Path('scripts/reports')
sys.path.insert(0, str(HERE))
from shell_page import date_fr, esc, fill_shell, nb, num  # noqa: E402
from schema_drawing import figure  # noqa: E402
from cam_analyzer_schemas import explains, schemas_of, unresolved  # noqa: E402

OUT = Path('wama/templates/includes/wama_rapport_cam_analyzer_exports.html')
SESSION_NAME = 'ENA_CASA_P97_20220404_124000_seg'

s = AnalysisSession.objects.get(name=SESSION_NAME)
tables = vt.read_tables(s)
if tables is None:
    raise SystemExit(f'{SESSION_NAME} : la passe « Tableaux par véhicule » n\'a pas été jouée')
today = dt.date.today()
scale, _off = gps_time_mapping(s)
lane_w = tables.get('lane_width_m') or vi.LANE_WIDTH_M
ins, ovt = tables.get('insertions') or [], tables.get('overtakes') or []
windows = s.intersection_windows or []


def m(v):
    return f'{num(v)} m'


# ── Les explications, colonne par colonne (clé = CHAMP de la ligne, comme dans `EXPORTS`) ─────
# (unité, ce que dit la colonne). Les valeurs codées sont listées telles qu'elles SORTENT du CSV.
INSERTIONS = {
    'intersection': ('texte', "Nom de l'intersection déclarée dans le profil d'analyse."),
    'window_idx': ('numéro', "Numéro du <strong>passage</strong> de la navette dans une intersection, compté "
                   "à partir de 0 dans l'ordre de la session. Un même véhicule peut apparaître à plusieurs "
                   "passages : une ligne par véhicule ET par passage."),
    'id': ('texte', "Identifiant du véhicule dans le suivi 360° (le même <code>G…</code> que la vue de "
           "dessus) : une trajectoire suivie d'une caméra à l'autre."),
    'class_name': ('texte', "Classe du véhicule, la plus fréquente sur toutes ses détections : "
                   "<code>car</code>, <code>truck</code>, <code>bus</code>, <code>motorcycle</code>, "
                   "<code>bicycle</code>."),
    'first_seen_s': ('instant', "Première observation du véhicule pendant le passage."),
    'last_seen_s': ('instant', "Dernière observation du véhicule pendant le passage."),
    'inserted': ('oui / non', "<strong>oui</strong> si le véhicule, après être resté hors de la chaussée, "
                 "entre dans la voie de la navette ou dans la voie opposée pendant le passage ; "
                 "<strong>non</strong> s'il reste en dehors (il attend, ou repart ailleurs)."),
    'before_shuttle': ('oui / non / vide', "<strong>oui</strong> si, à l'instant t1, son point d'entrée dans "
                       "la voie est <em>devant</em> le centre de la navette : il s'insère avant qu'elle "
                       "passe. Vide sans insertion."),
    'after_shuttle': ('oui / non / vide', "Le contraire de la colonne précédente : le point d'entrée est au "
                      "niveau du centre de la navette ou derrière lui, elle est déjà passée. Vide sans "
                      "insertion."),
    'shuttle_lane': ('oui / non', "Le véhicule est entré dans la <strong>voie de la navette</strong> (au moins "
                     f"{vi.MIN_RUN} observations de suite)."),
    'opposite_lane': ('oui / non', "Le véhicule est entré dans la <strong>voie opposée</strong>. Les deux "
                      "colonnes peuvent valoir oui ensemble : un véhicule qui traverse la chaussée passe "
                      "par l'une puis par l'autre."),
    't0_s': ('instant', "<strong>t0</strong>, premier mouvement : le premier instant où le véhicule roule "
             f"(au-dessus de {num(vi.MOVE_MPS)} m/s pendant au moins {num(vi.MOVE_S)} s). Après un arrêt, "
             "c'est l'instant du départ ; sinon, il roulait déjà à sa première observation."),
    'started_from_stop': ('oui / non', "<strong>oui</strong> si t0 suit un arrêt (vitesse sous "
                          f"{num(vi.STILL_MPS)} m/s pendant au moins {num(vi.STILL_S)} s)."),
    'waited_s': ('durée', "Durée de cet arrêt. 0 si le véhicule ne s'est pas arrêté."),
    'lane_t1_t2': ('<code>shuttle</code> / <code>opposite</code> / vide', "La voie à laquelle se rapportent "
                   "t1, t2, d1, d2 et les colonnes « avant / après » : la voie de la navette s'il y est "
                   "entré, sinon la voie opposée. Vide sans insertion."),
    't1_s': ('instant', "<strong>t1</strong>, entrée dans la voie ci-dessus."),
    't2_s': ('instant', "<strong>t2</strong>, fin de l'insertion dans cette voie (voir la colonne suivante "
             "pour sa nature)."),
    't2_kind': ('<code>sortie</code> / <code>alignement</code> / <code>fin_observation</code>',
                "Ce que marque t2 : <code>sortie</code>, le véhicule quitte la voie ; "
                "<code>alignement</code>, il roule dans l'axe de la voie (écart d'angle sous "
                f"{num(vi.ALIGN_DEG, 0)}°) : son insertion est achevée ; <code>fin_observation</code>, il "
                "n'est plus observé."),
    'd0_m': ('m', "Distance entre le véhicule et le <em>centre</em> de la navette à t0."),
    'd1_m': ('m', "Même distance à t1."),
    'd2_m': ('m', "Même distance à t2."),
    'dmin_m': ('m', "Distance minimale entre le véhicule et le centre de la navette sur le passage."),
    'dmin_t_s': ('instant', "Instant de cette distance minimale."),
    'vmax_kmh': ('km/h', "Vitesse maximale du véhicule sur le passage, après une médiane glissante de "
                 f"{num(vi.ROBUST_WINDOW_S)} s qui ôte les sauts du suivi."),
    'ttc_min_s': ('durée', "<strong>TTC observé</strong> minimal (temps avant collision). À chaque "
                  "observation, la navette et le véhicule sont prolongés à vitesse constante, chacun par un "
                  "rectangle à ses dimensions orienté par sa vitesse ; le TTC est le temps avant que les deux "
                  f"rectangles se touchent, cherché sur {num(vi.TTC_HORIZON_S, 0)} s par pas de "
                  f"{num(vi.TTC_STEP_S)} s. On garde le minimum de sa médiane glissante. Vide si les deux "
                  f"trajectoires ne se rencontrent jamais dans les {num(vi.TTC_HORIZON_S, 0)} s."),
    'ttc_min_distance_m': ('m', "Distance véhicule – centre de la navette à l'instant du TTC minimal."),
    'ttc_min_t_s': ('instant', "Instant du TTC minimal."),
    'pet_s': ('durée', "<strong>PET</strong> (temps post-empiètement) au point où le véhicule entre dans la "
              "voie de la navette : l'écart entre le moment où le premier libère ce point et le moment où le "
              "second y arrive. Rempli seulement si le véhicule est entré dans la voie de la navette."),
    'pet_first': ('<code>vehicle_first</code> / <code>shuttle_first</code> / <code>overlap</code> / vide',
                  "Qui passe le premier au point d'entrée : <code>vehicle_first</code>, le véhicule l'a "
                  "libéré avant que l'avant de la navette y arrive ; <code>shuttle_first</code>, l'arrière de "
                  "la navette l'avait passé avant t1 ; <code>overlap</code>, les deux l'occupent en même "
                  "temps (PET = 0)."),
    'ttc_pred_min_s': ('durée', "TTC <strong>prédit</strong> minimal, celui de la passe Indicateurs (positions "
                       "extrapolées depuis chaque caméra) — gardé pour comparaison avec le TTC observé, qui "
                       "fait référence. Valeurs strictement positives seulement."),
    'gap_to_shuttle_at_t1_m': ('m, signé', "Écart le long du chemin de la navette entre le point d'entrée du "
                               "véhicule et le centre de la navette, à t1 : positif, le point est devant elle ; "
                               "négatif, derrière."),
    'shuttle_at_entry_point_s': ('instant', "Instant où le centre de la navette passe à la hauteur du point "
                                 "d'entrée du véhicule (vide si ce passage n'est pas dans la trace)."),
    'shuttle_time_margin_s': ('durée, signée', "Instant précédent moins t1 : positif, le véhicule est entré "
                              "avant que la navette arrive à ce point (c'est la marge dont elle disposait) ; "
                              "négatif, elle y était déjà passée."),
    'rear_present': ('oui / non', "Un autre véhicule roule derrière la navette, dans sa voie, à moins de "
                     f"{num(vi.REAR_RANGE_M, 0)} m de son pare-chocs arrière, sur l'intervalle indiqué par "
                     "« arriere_mesure_sur ». Les véhicules garés et le véhicule de la ligne sont exclus."),
    'rear_min_gap_m': ('m', "Distance minimale entre ce véhicule arrière et la navette, pare-chocs à "
                       "pare-chocs."),
    'rear_ttc_min_s': ('durée', "TTC observé minimal entre le véhicule arrière et la navette (même calcul "
                       "que le TTC observé ci-dessus)."),
    'rear_ttc_min_gap_m': ('m', "Distance pare-chocs à pare-chocs à l'instant de ce TTC minimal."),
    'rear_mean_gap_m': ('m', "Distance moyenne au véhicule le plus proche derrière la navette, sur "
                        "l'intervalle."),
    'rear_span': ('<code>traversée</code> / <code>présence</code>', "L'intervalle sur lequel l'arrière est "
                  "regardé : <code>traversée</code>, de t1 à t2 dans la voie de la navette (le véhicule l'a "
                  "traversée) ; <code>présence</code>, toute la présence du véhicule dans le passage "
                  "(il n'est pas entré dans la voie de la navette)."),
    't1_shuttle_lane_s': ('instant', "Entrée dans la voie de la navette, qu'elle soit ou non la voie "
                          "principale de la ligne."),
    't2_shuttle_lane_s': ('instant', "Fin de l'insertion dans la voie de la navette (même règle que t2)."),
    't1_opposite_lane_s': ('instant', "Entrée dans la voie opposée."),
    't2_opposite_lane_s': ('instant', "Fin de l'insertion dans la voie opposée."),
}

OVERTAKES = {
    'id': INSERTIONS['id'],
    'class_name': ('texte', "Classe du véhicule (<code>car</code>, <code>truck</code>, <code>bus</code>, "
                   "<code>motorcycle</code>, <code>bicycle</code>)."),
    'direction': ('<code>vehicle_overtakes_shuttle</code> / <code>shuttle_overtakes_vehicle</code>',
                  "Qui double qui : le véhicule passe de derrière la navette à devant elle, ou la navette "
                  "double un véhicule qui roule dans le même sens."),
    'side': ('<code>left</code> / <code>right</code>', "Le côté de la navette par lequel le véhicule passe, "
             "à l'instant où il est à sa hauteur."),
    'intersection': ('texte / vide', "Intersection dont un passage contient l'instant « à hauteur » ; vide "
                     "pour un dépassement hors des intersections."),
    't_start_s': ('instant', "Début : la dernière observation où le véhicule était encore entièrement derrière "
                  "la navette (devant, si c'est elle qui double), sans recouvrement."),
    't_alongside_s': ('instant', "Le véhicule est à la hauteur de la navette (son centre passe celui de la "
                      "navette)."),
    't_end_s': ('instant', "Fin : la première observation où il est entièrement devant (derrière, si c'est la "
                "navette qui double)."),
    'duration_s': ('durée', "Durée du dépassement, de son début à sa fin."),
    'lateral_gap_min_m': ('m', "Écart latéral minimal entre les deux caisses quand elles se recouvrent "
                          f"(au plus {num(vi.OVERTAKE_LATERAL_MAX_M)} m : au-delà, ce n'est pas un "
                          "dépassement mais une autre route)."),
    'relative_speed_kmh': ('km/h, signée', "Vitesse du véhicule le long de l'axe de la navette moins celle de "
                           "la navette, à l'instant « à hauteur »."),
    'vehicle_speed_kmh': ('km/h', "Vitesse du véhicule le long de l'axe de la navette, à l'instant « à "
                          "hauteur »."),
    'shuttle_speed_kmh': ('km/h', "Vitesse de la navette au même instant."),
    'vmax_kmh': ('km/h', "Vitesse maximale du véhicule sur toute sa trajectoire suivie (médiane glissante de "
                 f"{num(vi.ROBUST_WINDOW_S)} s)."),
    'ttc_min_s': ('durée', "TTC observé minimal (même calcul que pour les insertions) entre le début du "
                  "dépassement et 5 s après sa fin — rabattement compris."),
    'cut_in': ('oui / non', "<strong>Rabattement</strong> : après avoir doublé la navette, le véhicule entre "
               "dans sa voie, devant elle. Toujours non quand c'est la navette qui double."),
    'cut_in_t_s': ('instant', "Instant du rabattement."),
    'cut_in_gap_m': ('m', "Distance entre l'arrière du véhicule et l'avant de la navette, à cet instant."),
    'cut_in_ttc_min_s': ('durée', "TTC observé minimal dans les 5 s qui suivent le rabattement (la navette qui "
                         "rattrape le véhicule rabattu)."),
}


# ── Le CSV tel qu'il sort, et ce que la session en contient ──────────────────────────────────
def filled(rows, key):
    return sum(1 for r in rows if r.get(key) is not None and r.get(key) != '')


def values(rows, key):
    """Ce que la colonne contient dans cette session : effectifs des valeurs codées, ou étendue."""
    vals = [r.get(key) for r in rows if r.get(key) is not None and r.get(key) != '']
    if not vals:
        return '—'
    if key == 'id':
        return f'{nb(len(set(vals)))} véhicules distincts'
    if all(isinstance(v, bool) for v in vals):
        c = Counter(vals)
        return f'oui {c.get(True, 0)} · non {c.get(False, 0)}'
    if all(isinstance(v, (int, float)) for v in vals):
        lo, hi = min(vals), max(vals)
        return f'{num(lo, 2)} → {num(hi, 2)}' if isinstance(lo, float) or isinstance(hi, float) else f'{lo} → {hi}'
    c = Counter(str(v) for v in vals)
    return ' · '.join(f'{esc(k)} {n}' for k, n in c.most_common(6))


missing = []


def column_rows(kind, explained):
    decl = vt.EXPORTS[kind]
    rows = ins if kind == 'insertions' else ovt
    out = []
    for i, col in enumerate(decl.columns, 1):
        unit, text = explained.get(col.field, ('', None))
        if text is None:
            missing.append(f'{kind}.{col.field}')
            text = '<em>à décrire</em>'
        out.append(f'<tr><td>{i}</td><td><code>{esc(col.title)}</code></td><td>{unit}</td><td>{text}</td>'
                   f'<td>{filled(rows, col.field)} / {len(rows)}</td><td>{values(rows, col.field)}</td></tr>')
    return ''.join(out)


def csv_head(kind):
    text = vt.csv_text(tables, kind)
    lines = text.splitlines()
    sep = ';' if lines and ';' in lines[0] else ','
    return sep, lines[0] if lines else '', (lines[1] if len(lines) > 1 else '')


TABLE_HEAD = ('<thead><tr><th>#</th><th>Colonne</th><th>Unité / valeurs</th><th>Ce qu\'elle dit</th>'
              '<th>Remplie</th><th>Dans cette session</th></tr></thead>')
ins_cols, ovt_cols = column_rows('insertions', INSERTIONS), column_rows('overtakes', OVERTAKES)
sep_i, head_i, first_i = csv_head('insertions')
sep_o, head_o, first_o = csv_head('overtakes')

inserted = [r for r in ins if r['inserted']]
passages_with = Counter(r['window_idx'] for r in ins)
by_inter = Counter(w.get('name') for w in windows)
ins_by_inter = Counter(r['intersection'] for r in ins)
inter_rows = ''.join(f'<tr><td>{esc(name)}</td><td>{by_inter[name]}</td>'
                     f'<td>{sum(1 for i, w in enumerate(windows) if w.get("name") == name and passages_with.get(i))}</td>'
                     f'<td>{ins_by_inter.get(name, 0)}</td>'
                     f'<td>{sum(1 for r in inserted if r["intersection"] == name)}</td></tr>'
                     for name in by_inter)
radius = {w.get('name'): w.get('radius_m') for w in windows}
ovt_ids = [r['id'] for r in ovt]
ovt_in_inter = sum(1 for r in ovt if r.get('intersection'))
seg = Counter(TemporalSegment.objects.filter(session=s).values_list('segment_type', flat=True))
dims = ', '.join(f'{k} {num(v[0])} × {num(v[1])} m' for k, v in CLASS_DIMS.items() if k in vt.VEHICLE_CLASSES)
fast = sorted((r for r in ins if (r.get('vmax_kmh') or 0) > 90), key=lambda r: -r['vmax_kmh'])
zero_ttc = sum(1 for r in ins + ovt if r.get('ttc_min_s') == 0)

# Les schémas de ce rapport (`cam_analyzer_schemas`, rapport 'exports'), joués par le calcul des exports.
missing_attachments = unresolved()
if missing_attachments:
    print('⚠ schémas rattachés à ce qui n\'existe plus :', '; '.join(missing_attachments))
schemas = {sc.key: figure(f'schema-{sc.key}', f'Schéma. {sc.title}', sc.caption, sc.draw(), sc.legend_entries(),
                          explains(sc))
           for sc in schemas_of('exports')}

body = f'''
<p>Ce rapport explique, colonne par colonne, les deux exports CSV « par véhicule » du Cam Analyzer, et dit
exactement <strong>quelles lignes</strong> ils contiennent, sur la session <strong>{esc(s.name)}</strong>.
Il ne décrit pas la chaîne de traitement qui les produit : c'est l'objet du
<a href="/reports/cam-analyzer/">rapport sur le pipeline</a>. Les noms et l'ordre des colonnes, les seuils et
tous les chiffres sont tirés du code et des données de la session ; seules les explications sont rédigées.</p>

<h2>Les deux fichiers</h2>
<div class="tbl"><table><thead><tr><th>Bouton (volet droit › Exports)</th><th>Fichier</th><th>Une ligne =</th>
<th>Lignes</th><th>Colonnes</th></tr></thead><tbody>
<tr><td>Insertions par véhicule (CSV)</td><td><code>{esc(s.name)}_insertions.csv</code></td>
<td>un véhicule susceptible de s'insérer, à un passage de la navette dans une intersection</td>
<td>{len(ins)}</td><td>{len(vt.EXPORTS["insertions"].columns)}</td></tr>
<tr><td>Dépassements (CSV)</td><td><code>{esc(s.name)}_depassements.csv</code></td>
<td>un dépassement entre la navette et un véhicule, sur toute la session</td>
<td>{len(ovt)}</td><td>{len(vt.EXPORTS["overtakes"].columns)}</td></tr>
</tbody></table></div>
<p>Les deux fichiers relisent les tableaux calculés par la passe « Tableaux par véhicule » : le
téléchargement ne recalcule rien. Tant que cette passe n'a pas été jouée sur une session, les deux boutons
répondent « absent ». Ici, elle a été jouée après le suivi 360° et les Indicateurs, sur
{nb(tables.get("vehicles", 0))} véhicules suivis ; {nb(tables.get("parked_excluded", 0))} véhicules reconnus
comme garés sont écartés des deux tableaux.</p>

<h3>Format</h3>
<ul>
<li>Séparateur <code>{esc(sep_i)}</code>, encodage UTF-8, une ligne d'en-tête. Les nombres ont un
<strong>point</strong> décimal (<code>172.25</code>) : dans un tableur réglé en français, importer en
précisant ce séparateur décimal.</li>
<li>Une case <strong>vide</strong> veut dire « sans objet » ou « non mesuré » (pas d'insertion, pas de
collision possible dans l'horizon, passage non observé), jamais zéro.</li>
<li>Oui / non s'écrivent <code>oui</code> et <code>non</code> ; les autres valeurs codées sortent en anglais
(<code>shuttle</code>, <code>left</code>…) et sont listées colonne par colonne ci-dessous.</li>
<li><strong>Instants</strong> (colonnes « … instant », t0, t1, t2, vu de / jusqu'à) : en secondes depuis le
début de la vidéo, le temps du lecteur du Cam Analyzer — on peut y aller directement dans la page.
<strong>Durées</strong> (attente, TTC, PET, marges, durée d'un dépassement) : en secondes physiques, à
l'horloge du GPS. Les deux horloges diffèrent légèrement (1 s de vidéo = {num(scale, 4)} s physiques sur
cette session) : la différence de deux instants n'est donc pas tout à fait une durée.</li>
<li><strong>Distances</strong> en mètres, au sol. Le repère est le <strong>chemin de la navette</strong> : la
voie de la navette est la bande de {num(lane_w)} m centrée sur son chemin (largeur de voie de la session), la
voie opposée la bande de même largeur à sa gauche ; au-delà, le véhicule est « hors chaussée ». Dimensions
retenues : navette {num(vi.SHUTTLE_LENGTH_M)} × {num(vi.SHUTTLE_WIDTH_M)} m ; {dims}.</li>
</ul>

<h2>Insertions par véhicule : quelles lignes</h2>
<p>Le fichier ne contient que des véhicules vus <strong>pendant un passage de la navette dans une
intersection</strong> : de l'instant où sa position GPS entre dans le rayon de l'intersection à celui où elle
en ressort ({", ".join(f"{esc(k)} : {v} m" for k, v in radius.items())}). Rien en dehors de ces passages. Un véhicule y
figure s'il remplit toutes ces conditions :</p>
<ol>
<li>c'est un véhicule (voiture, camion, bus, deux-roues) — pas un piéton — et il n'est pas reconnu comme
garé ;</li>
<li>il est observé au moins 5 fois pendant le passage ;</li>
<li>il se trouve à un moment <strong>hors de la chaussée</strong> (ni dans la voie de la navette ni dans la voie
opposée), à moins de {num(next(iter(radius.values()), 30) or 30, 0)} m du centre de l'intersection, en
<strong>venant de côté</strong> : arrêté au moins {num(vi.STILL_S)} s, ou roulant en travers de la voie
(au moins {vi.MIN_RUN} observations à plus de {num(vi.CROSS_DEG, 0)}° de son axe). Le trafic qui longe la
route, même un peu hors voie à l'élargissement du carrefour, n'en fait donc pas partie ;</li>
<li>il démarre ou s'insère pendant le passage (un véhicule qui reste immobile tout le passage, sans entrer
dans une voie, n'est pas retenu).</li>
</ol>
<p>Le fichier garde donc <strong>les véhicules qui s'insèrent ET ceux qui attendent</strong> : la colonne
<code>insertion</code> les distingue. Sur cette session : <strong>{len(ins)} lignes</strong>, dont
<strong>{len(inserted)} insertions</strong> ({sum(1 for r in inserted if r["before_shuttle"])} avant le passage
de la navette, {sum(1 for r in inserted if r["after_shuttle"])} après) et {len(ins) - len(inserted)} véhicules
présents sans insertion. Elles concernent {len(passages_with)} des {len(windows)} passages ; un véhicule vu à
deux passages a deux lignes ({len(ins) - len(set(r["id"] for r in ins))} cas ici). L'ordre des lignes : par
passage, puis par première observation.</p>
<div class="tbl"><table><thead><tr><th>Intersection</th><th>Passages de la navette</th><th>Passages avec au moins
une ligne</th><th>Lignes</th><th>Dont insertions</th></tr></thead><tbody>{inter_rows}</tbody></table></div>

{schemas['insertion']}

<h3>Les {len(vt.EXPORTS["insertions"].columns)} colonnes</h3>
<p>« Remplie » compte les lignes où la case n'est pas vide ; « Dans cette session » donne l'étendue ou les
effectifs des valeurs.</p>
<div class="tbl"><table>{TABLE_HEAD}<tbody>{ins_cols}</tbody></table></div>

<h2>Dépassements : quelles lignes</h2>
<p>Ce fichier couvre <strong>toute la session</strong>, pas seulement les intersections : {ovt_in_inter} des
{len(ovt)} dépassements ont lieu pendant un passage d'intersection (colonne <code>intersection</code>), les autres
en section courante. Un dépassement est retenu quand un véhicule non garé, observé au moins 5 fois :</p>
<ol>
<li>passe de derrière la navette à devant elle, ou de devant à derrière, en roulant dans le même sens
qu'elle (au moins 1 m/s le long de son axe), sans trou de plus de 3 s dans son suivi à ce moment ;</li>
<li>est <strong>hors de la voie de la navette</strong> quand il est à sa hauteur ;</li>
<li>et passe à moins de {num(vi.OVERTAKE_LATERAL_MAX_M)} m d'elle, caisse à caisse.</li>
</ol>
<p><strong>Une ligne par véhicule au plus</strong> : si un même véhicule dépasse la navette deux fois dans la
session, seul le premier dépassement est retenu. Sur cette session : <strong>{len(ovt)} lignes</strong>,
{len(set(ovt_ids))} véhicules ; {sum(1 for r in ovt if r["direction"] == "vehicle_overtakes_shuttle")} véhicules
doublent la navette, {sum(1 for r in ovt if r["direction"] == "shuttle_overtakes_vehicle")} est doublé par
elle ; {sum(1 for r in ovt if r["cut_in"])} se rabattent devant elle. L'ordre des lignes : par instant « à
hauteur ».</p>

{schemas['overtake']}

<h3>Les {len(vt.EXPORTS["overtakes"].columns)} colonnes</h3>
<div class="tbl"><table>{TABLE_HEAD}<tbody>{ovt_cols}</tbody></table></div>

<h2>Points de lecture</h2>
<ul>
<li><strong>Le TTC observé fait référence</strong> ; le TTC prédit (<code>ttc_predit_min_s</code>) n'est là
que pour comparaison. Un TTC <strong>égal à 0</strong> ({zero_ttc} lignes sur les deux fichiers) veut dire
que les deux rectangles se recouvrent déjà à l'instant mesuré : à ces distances (quelques mètres), c'est le
plus souvent l'incertitude de placement du véhicule, à vérifier à la vidéo avant de parler de contact.</li>
<li><strong>Vitesses maximales élevées</strong> : {len(fast)} lignes d'insertion dépassent 90 km/h
({", ".join(f"G{r['id']} {num(r['vmax_kmh'], 0)} km/h, vu {num(r['last_seen_s'] - r['first_seen_s'])} s, "
           f"au plus près à {m(r['dmin_m'])}" for r in fast[:5])}). En ville, ces valeurs signalent plutôt un
saut du suivi (un identifiant qui passe d'un véhicule à un autre, une position mal placée) que la médiane
glissante n'a pas ôté : à vérifier à la vidéo, ou à écarter, avant une statistique de vitesse.</li>
<li><strong>Les segments temporels</strong> (export « Segments (CSV) ») sont une autre sortie, plus ancienne :
une ligne par caméra et par événement ({", ".join(f"{k} : {v}" for k, v in seg.most_common())} sur cette
session), sans identifiant <code>G…</code>. Les deux tableaux par véhicule ne les remplacent pas encore dans
l'interface, mais c'est eux qu'il faut citer.</li>
<li>Pour retrouver une ligne dans la vidéo : ouvrir la session dans le Cam Analyzer, aller à l'instant
(t0, t1, t2, « à hauteur ») — les mêmes lignes sont listées en tête des résultats, avec ces instants
cliquables, et le véhicule porte son <code>G…</code> dans la vue de dessus.</li>
</ul>

<h3>L'en-tête et la première ligne, tels qu'ils sortent</h3>
<pre style="white-space:pre-wrap;font-size:12px">{esc(head_i)}
{esc(first_i)}</pre>
<pre style="white-space:pre-wrap;font-size:12px">{esc(head_o)}
{esc(first_o)}</pre>
'''

if missing:
    print('⚠ colonnes sans explication :', ', '.join(missing))
page = fill_shell(
    title="Exports par véhicule du Cam Analyzer : les colonnes",
    kicker='Exports · navette autonome · WAMA Lab',
    sub=f'Insertions aux intersections et dépassements, session {s.name} · généré le {date_fr(today)}',
    comment=("  Rapport « colonnes des exports par véhicule » du cam_analyzer — GÉNÉRÉ par\n"
             "  `scripts/reports/build_cam_analyzer_exports_report.py` depuis la déclaration des exports\n"
             "  (`vehicle_tables.EXPORTS`), les seuils du calcul (`vehicle_interactions`) et les tableaux de la\n"
             "  session. Ne pas l'éditer à la main : relancer le script.\n"),
    foot=("Généré depuis la déclaration des exports (vehicle_tables.EXPORTS), les constantes du calcul "
          "(wama_data.functions.driving.vehicle_interactions) et les tableaux de la session. Le calcul est "
          "décrit dans CAM_ANALYZER_CHAINE_TRAITEMENT, ses changements dans CAM_ANALYZER_CHANGELOG."),
    body=body)
OUT.write_text(page, encoding='utf-8')
print('written', OUT, len(page), 'bytes', '| colonnes sans explication :', len(missing))
