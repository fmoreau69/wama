# Construit la page WAMA du rapport « pipeline d'analyse du cam_analyzer » appliqué aux données ENA (menu
# « Présentations & annexes » › Rapports, `wama.common.reports.REPORTS`). Les FAITS viennent des registres et de la
# base, jamais recopiés à la main : les passes et leurs dépendances (`pass_tracking.PASSES`), ce que fait
# chacune (`READER` ci-dessous, en repli le `FunctionSpec` du catalogue), les bascules (`features.FEATURES`), la session (profil, caméras,
# volumes, indicateurs du dernier tracking). Le texte qui les relie est écrit ici. Les schémas explicatifs
# (2026-12-21) sont déclarés dans `cam_analyzer_schemas.SCHEMAS`, dessinés par la grammaire commune
# `schema_drawing.py` ; chacun est placé avec ce qu'il explique (passe, famille de bascules, résultat).
#
# Usage (racine du dépôt) — lit la base, n'écrit que le gabarit :
#     python manage.py shell < scripts/reports/build_cam_analyzer_report.py
# La capture du Studio (`wama/static/presentation/rapports/cam_analyzer_studio.png`) se refait à la main
# (pipeline déclaré `cam_analyzer` ouvert dans le Studio) quand le pipeline change.
import datetime as dt
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from wama.common.catalog import function_catalog as fc
from wama_lab.cam_analyzer.models import (AnalysisSession, CameraView, ConflictEvent, DetectionFrame,
                                          LaneEvent, TemporalSegment)
from wama_lab.cam_analyzer.utils.ortho_markings import SHUTTLE_TRACK_LABELS
from wama_lab.cam_analyzer.utils.features import FEATURES, effective
from wama_lab.cam_analyzer.utils.pass_tracking import PASSES
from wama_lab.cam_analyzer.utils.vehicle_tables import read_tables

HERE = Path('scripts/reports')
sys.path.insert(0, str(HERE))
from shell_page import date_fr, esc, fill_shell, num  # noqa: E402
from schema_drawing import figure  # noqa: E402
from cam_analyzer_schemas import SCHEMAS, explains, schema_href, schemas_of, unresolved  # noqa: E402

OUT = Path('wama/templates/includes/wama_rapport_cam_analyzer.html')
SESSION_NAME = 'ENA_CASA_P97_20220404_124000_seg'
IMG = '/static/presentation/rapports/cam_analyzer_studio.png'

fc.load_all()
s = AnalysisSession.objects.get(name=SESSION_NAME)
prof = s.profile
rs = s.results_summary or {}
eff = effective(s)
today = dt.date.today()


def first_sentence(text):
    t = (text or '').strip()
    for stop in ('. ', ' — '):
        if stop in t:
            return t.split(stop)[0].rstrip('.') + '.'
    return t


# Ce rapport sépare les milliers par une espace fine insécable (U+202F), pas par l'espace de
# `shell_page.nb` : sa page ne change pas d'un caractère au passage des aides communes (2026-11-25).
def nb(n):
    return f'{n:,}'.replace(',', ' ')


# ── Les données ─────────────────────────────────────────────────────────────────────────────
cams = list(s.cameras.all().order_by('position'))
LABEL = {k: v.lower() for k, v in CameraView.Position.choices}   # les libellés que déclare le modèle
duration_s = max((c.duration or 0) for c in cams) if cams else 0
cam_rows = ''.join(
    f'<tr><td>{LABEL.get(c.position, c.position)}</td><td>{c.width} × {c.height}</td><td>{c.fps:g}</td>'
    f'<td>{nb(DetectionFrame.objects.filter(camera=c).count())}</td></tr>' for c in cams)
inters = (prof.intersections if prof else []) or []
windows = s.intersection_windows or []
passes_per_inter = Counter(w.get('name') for w in windows)
inter_rows = ''.join(f'<tr><td>{esc(i.get("name"))}</td><td>{i.get("radius_m")} m</td>'
                     f'<td>{passes_per_inter.get(i.get("name"), 0)}</td></tr>' for i in inters)

# ── Le pipeline : tableau et diagramme tirés du registre ────────────────────────────────────
by_key = {p.key: p for p in PASSES}


# Ce que fait chaque passe, dit pour le LECTEUR du rapport : la description du catalogue est écrite pour le
# développeur (noms de passes, de briques, de champs). La LISTE des passes, leurs dépendances et leur matériel
# restent tirés du registre ; une passe sans phrase ici retombe sur le catalogue, et le script le signale.
READER = {
    'extraction': "Lit l'enregistrement de la navette : une vidéo par caméra, la trace GPS (position, cap, "
                  "vitesse) et l'accéléromètre, et synchronise le GPS avec les vidéos.",
    'intersection_windows': "Découpe le trajet en fenêtres de temps autour de chaque intersection déclarée : "
                            "c'est ce que regardent les passes suivantes.",
    'yolo_detect': "Détecte et segmente les usagers (voitures, camions, deux-roues, piétons) sur chaque image de "
                   "chaque caméra, et les suit d'une image à l'autre.",
    'yolopv2_lanes': "Segmente la chaussée praticable et les lignes de voie sur la caméra avant.",
    'sam3_markings': "Segmente les marquages au sol des intersections : passages piétons, lignes d'arrêt.",
    'depth': "Estime la profondeur de chaque pixel sur des images échantillonnées et la stocke : une mesure de "
             "distance indépendante de la géométrie des caméras.",
    'ortho_recalage': "Repère les passages piétons sur l'orthophoto IGN et mesure leur écart avec ceux que voit "
                      "la caméra avant : de quoi corriger la position GPS.",
    'lane_events': "Attribue une voie à chaque usager et relève ses changements de voie.",
    'temporal_segments': "Découpe le parcours de chaque usager en épisodes : approche, suivi, traversée, "
                         "insertion devant la navette, attente à l'intersection.",
    'distance': "Calcule la distance de chaque usager à la navette, sa vitesse et un premier temps à "
                "collision (TTC).",
    'depth_calc': "Tire de la profondeur stockée le plan du sol de la caméra avant et une distance de contrôle "
                  "pour chaque usager.",
    'lane_map_recalage': "Cale la position latérale et le cap de la navette en superposant les lignes de voie "
                         "vues à l'avant au réseau routier de l'IGN.",
    'camera_intrinsics': "Mesure le champ de vue réel et l'orientation de montage de chaque caméra, à partir "
                         "des virages de la navette et des lignes droites de la scène.",
    'visual_yaw': "Mesure la rotation de la navette dans la vidéo avant : une seconde source de cap, "
                  "indépendante du GPS.",
    'ortho_correction': "Transforme l'écart mesuré sur les passages piétons en corrections de la trace GPS, "
                        "passage par passage : par défaut l'écart vu par la caméra avant ; bascule cochée, "
                        "celui de la navette au niveau du passage, la caméra avant servant alors de contrôle.",
    'global_tracking': "Relie les identifiants d'une caméra à l'autre (un véhicule, un identifiant), place "
                       "chaque usager au sol, reconnaît les véhicules garés et lisse les trajectoires.",
    'indicators': "Prédit la trajectoire de chaque usager et de la navette, et en tire le temps à collision "
                  "(TTC) et le temps post-empiètement (PET).",
    'conflicts': "Repère les situations de conflit (approche frontale, suivi rapproché, dépassement) et leur "
                 "donne une gravité.",
    'object_contours': "Détoure chaque usager détecté (son contour, pas seulement sa boîte) et le garde : de quoi "
                       "mesurer sa largeur et sa longueur réelles.",
    'object_dimensions': "Apprend la hauteur réelle de chaque usager sur ses vues proches, pour mieux le placer "
                         "quand il est loin.",
    'marking_control': "Vérifie chaque caméra et la position de la navette contre les passages piétons de "
                       "l'orthophoto IGN : écart des passages vus, et erreur de la navette le long de la route "
                       "au niveau d'un passage. Une mesure, que seule la correction de trajectoire lit, "
                       "quand la bascule « Correction ortho : navette au niveau du passage piéton » est "
                       "cochée (ses passages en deviennent les ancres).",
    'vehicle_tables': "Rassemble tout ce qui précède en deux tableaux, une ligne par véhicule : les insertions aux "
                      "intersections et les dépassements.",
    'anonymize_detect': "Repère les visages et les plaques d'immatriculation dans les passages d'intersection, "
                        "pour l'affichage seulement.",
    'anonymize_blur': "Floute ces visages et ces plaques dans une copie des vidéos, montrée à la place des "
                      "originales ; l'analyse, elle, lit toujours les originales.",
}
unwritten = [p.key for p in PASSES if p.key not in READER]
if unwritten:
    print('⚠ passes sans phrase pour le lecteur (repli sur le catalogue) :', ', '.join(unwritten))


def describe(p):
    if p.key in READER:
        return READER[p.key]
    spec = fc.get(p.function_key)
    return first_sentence(spec.description) if spec else ''


def schema_links(pass_key):
    """Les schémas qui expliquent cette passe (déclarés dans `cam_analyzer_schemas.SCHEMAS`), sur cette page
    ou sur le rapport des exports."""
    return ''.join(f'<br><a href="{schema_href(s, "pipeline")}">→ schéma : {esc(s.title)}</a>'
                   for s in SCHEMAS if pass_key in s.passes)


def stage_rows(stage):
    out = []
    for p in PASSES:
        if p.stage != stage:
            continue
        deps = ', '.join(by_key[d].label for d in p.depends_on if d in by_key) or '—'
        out.append(f'<tr><td><strong>{esc(p.label)}</strong></td><td>{esc(describe(p))}{schema_links(p.key)}</td>'
                   f'<td>{esc(deps)}</td><td>{"GPU" if p.gpu else "processeur"}</td></tr>')
    return ''.join(out)


def depth_of(key, memo={}):
    if key not in memo:
        p = by_key[key]
        memo[key] = 1 + max((depth_of(d) for d in p.depends_on if d in by_key), default=-1)
    return memo[key]


def wrap(label, width=21, lines=2):
    """Le libellé en `lines` lignes d'au plus `width` caractères, coupé aux mots."""
    out, cur = [], ''
    for word in label.split():
        if cur and len(cur) + 1 + len(word) > width:
            out.append(cur)
            cur = word
        else:
            cur = f'{cur} {word}'.strip()
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][:width - 1] + '…'
    return out


def diagram():
    """Les passes en RANGÉES par profondeur de dépendance (la source en haut), colorées par étage, reliées
    par leurs dépendances déclarées — le même graphe que le Studio, sans la mise en page à la main."""
    rows = defaultdict(list)
    for p in PASSES:
        rows[depth_of(p.key)].append(p)
    W, H, gx, gy, pad = 156, 46, 14, 40, 12
    widest = max(len(v) for v in rows.values())
    width = pad * 2 + widest * (W + gx) - gx
    pos = {}
    for r, ps in sorted(rows.items()):
        x_start = (width - (len(ps) * (W + gx) - gx)) / 2
        for c, p in enumerate(ps):
            pos[p.key] = (x_start + c * (W + gx), pad + r * (H + gy))
    height = pad * 2 + (max(rows) + 1) * (H + gy) - gy
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Pipeline du cam_analyzer" '
             f'style="width:100%;height:auto;font-family:var(--sans)">']
    for p in PASSES:
        x1, y1 = pos[p.key]
        for d in p.depends_on:
            if d in pos:
                xa, ya = pos[d]
                parts.append(f'<path d="M{xa + W / 2:.1f} {ya + H} C{xa + W / 2:.1f} {ya + H + gy / 2} '
                             f'{x1 + W / 2:.1f} {y1 - gy / 2} {x1 + W / 2:.1f} {y1}" '
                             f'style="fill:none;stroke:var(--muted-bar);stroke-width:1.4"/>')
    for p in PASSES:
        x, y = pos[p.key]
        fill = 'var(--accent-soft)' if p.stage == 'analyse' else 'var(--card-2)'
        stroke = 'var(--accent)' if p.stage == 'analyse' else 'var(--line)'
        lines = wrap(p.label)
        top = y + H / 2 - (len(lines) - 1) * 8 + 5
        spans = ''.join(f'<tspan x="{x + W / 2:.1f}" y="{top + i * 16:.1f}">{esc(line)}</tspan>'
                        for i, line in enumerate(lines))
        parts.append(f'<g><title>{esc(p.label)}</title><rect x="{x:.1f}" y="{y}" width="{W}" height="{H}" '
                     f'rx="8" style="fill:{fill};stroke:{stroke};stroke-width:1.2"/>'
                     f'<text text-anchor="middle" style="fill:var(--ink);font-size:13.5px">{spans}</text></g>')
    parts.append('</svg>')
    return ''.join(parts)


# ── Qualité mesurée sans vérité terrain (dernier tracking) ──────────────────────────────────
ct = rs.get('tracking_continuity') or {}
anchors = rs.get('stationary_anchors') or {}
quality_rows = [
    ('Véhicules garés reconnus', nb(len(anchors)),
     'hors des voies de circulation, immobiles ; position et cap fixes'),
    ('Doublons', ct.get('cross_camera_close_pairs'),
     'deux identifiants restés proches que jamais une caméra n\'a vus ensemble'),
    ('Relais ratés', ct.get('relay_breaks'), 'un véhicule qui change d\'identifiant en passant d\'une caméra à '
                                             'l\'autre'),
    ('Allers-retours', ct.get('switchbacks'), 'un identifiant qui passe d\'un véhicule à un autre puis revient'),
    ('Trajectoires coupées', ct.get('chain_splits'), 'un véhicule suivi par une caméra, porté par plusieurs '
                                                     'identifiants'),
]
quality_html = ''.join(f'<tr><td>{esc(a)}</td><td>{esc(b if b is not None else "—")}</td><td>{esc(c)}</td></tr>'
                       for a, b, c in quality_rows)
compute_flags = [f for f in FEATURES if f.scope == 'compute']
flags_on = [f for f in compute_flags if eff.get(f.key)]
flags_off = [f for f in compute_flags if not eff.get(f.key)]
flag_items = ''.join(f'<li>{esc(f.label)}</li>' for f in flags_on)
flags_off_text = ', '.join(f'« {esc(f.label)} »' for f in flags_off) or 'aucune'

# ── Les schémas : chacun dit ce qu'il explique, lu aux registres ─────────────────────────────
missing_attachments = unresolved()
if missing_attachments:
    print('⚠ schémas rattachés à ce qui n\'existe plus :', '; '.join(missing_attachments))


schemas_html = ''.join(figure(f'schema-{s.key}', f'{i}. {s.title}', s.caption, s.draw(), s.legend_entries(),
                              explains(s))
                       for i, s in enumerate(schemas_of('pipeline'), 1))

# La position de la navette le long de la route, au niveau d'un repère (« Contrôle des caméras »).
pose_along = (rs.get('marking_control') or {}).get('pose_along') or {}


def pose_along_rows():
    out = []
    for track, along in pose_along.items():
        passes = along.get('passes') or []
        offs = sorted(p['offset_m'] for p in passes)
        sig = [p['sigma_m'] for p in passes if p.get('sigma_m') is not None]
        slopes = ', '.join(f"{LABEL.get(c, c)} {num(v['slope'], 2)}" for c, v in (along.get('slopes') or {}).items())
        out.append(f'<tr><td>{esc(SHUTTLE_TRACK_LABELS.get(track, track))}</td><td>{len(passes)}</td>'
                   f'<td>{num(statistics.median(offs), 2) + " m" if offs else "—"}</td>'
                   f'<td>{f"{num(offs[0], 2)} à {num(offs[-1], 2)} m" if offs else "—"}</td>'
                   f'<td>{num(statistics.median(sig), 2) + f" m ({len(sig)} passages sur {len(passes)})" if sig else "—"}</td>'
                   f'<td>{esc(slopes or "—")}</td></tr>')
    return ''.join(out)


if pose_along:
    pose_along_html = ('<div class="tbl"><table><thead><tr><th>Position de la navette</th><th>Passages lus au '
                       'niveau d\'un repère</th><th>Erreur médiane (&gt; 0 : dessinée en arrière)</th>'
                       '<th>D\'un passage à l\'autre</th><th>σ d\'un passage, médiane des passages (images '
                       'tirées par blocs d\'une seconde + part restante de la caméra)</th>'
                       '<th>Pente par caméra</th></tr></thead><tbody>' + pose_along_rows() + '</tbody></table></div>')
else:
    pose_along_html = ('<p>Pas encore calculée sur cette session : la passe « '
                       + esc(by_key['marking_control'].label) + ' » est à relancer.</p>')

# ── Les intersections : ce que la base contient aujourd'hui ─────────────────────────────────
conf = ConflictEvent.objects.filter(session=s)
sev = Counter(conf.values_list('severity', flat=True))
seg_types = Counter(TemporalSegment.objects.filter(session=s).values_list('segment_type', flat=True))
lane_in = LaneEvent.objects.filter(camera__session=s).exclude(intersection_window_idx=-1).count()

vehicle_rows = read_tables(s) or {}

body = f'''
<p>WAMA Lab Cam Analyzer analyse les vidéos d'une <strong>navette autonome</strong> (projet ENA) pour mesurer
ses <strong>interactions avec les autres usagers de la route aux intersections</strong> : qui s'insère devant la
navette, dans quelle voie, à quelle distance et à quelle vitesse, et avec quelle marge de temps (TTC, PET). Ce
rapport présente la chaîne complète, de la vidéo aux indicateurs, sur la session <strong>{esc(s.name)}</strong>.
Il est généré depuis les registres de WAMA et la base : la liste des passes, leurs dépendances, les bascules
et tous les chiffres viennent de leurs déclarations et des mesures, pas d'un texte recopié.</p>

<h2>Les données</h2>
<p>Quatre caméras montées sur la navette, filmées pendant <strong>{f'{duration_s / 3600:.1f}'.replace('.', ',')} h</strong>
({nb(round(duration_s))} s), avec la trace GPS du véhicule. Deux intersections sont déclarées dans le profil
d'analyse « {esc(prof.name if prof else '—')} » ; la navette les traverse plusieurs fois.</p>
<div class="tbl"><table><thead><tr><th>Caméra</th><th>Image</th><th>Images/s</th><th>Images analysées</th></tr>
</thead><tbody>{cam_rows}</tbody></table></div>
<div class="tbl"><table><thead><tr><th>Intersection</th><th>Rayon d'analyse</th><th>Passages de la navette</th>
</tr></thead><tbody>{inter_rows}</tbody></table></div>

<h2>Le pipeline</h2>
<p>La chaîne se lit en deux étages. L'étage <strong>analyse</strong> regarde les images, une fois, sur la
carte graphique : détection et suivi des véhicules, chaussée et voies, marquages au sol, profondeur. L'étage
<strong>calcul</strong> ne fait que dériver des données stockées, sur le processeur : il se rejoue à volonté
quand une méthode change, sans repasser sur les images. Une passe dont une entrée a changé est marquée
périmée, et seules les passes en aval sont à refaire.</p>
<figure class="chart"><figcaption><strong>Le pipeline dans le Studio de WAMA</strong>
<span>Le même pipeline, déclaré par l'application, ouvert dans le Studio : chaque nœud est une passe, chaque
câble une donnée qui passe de l'une à l'autre.</span></figcaption>
<img src="{IMG}" alt="Pipeline du cam_analyzer dans le Studio de WAMA" style="width:100%;height:auto;border-radius:8px"></figure>
<figure class="chart"><figcaption><strong>Les passes, rangées par dépendance</strong>
<span>Bleu : étage analyse (carte graphique). Gris : étage calcul (processeur). Tiré du registre des passes.</span>
</figcaption>{diagram()}</figure>
<div class="tbl"><table><thead><tr><th>Passe</th><th>Ce qu'elle fait</th><th>Dépend de</th><th>Matériel</th></tr>
</thead><tbody><tr><th colspan="4">Étage analyse</th></tr>{stage_rows("analyse")}
<tr><th colspan="4">Étage calcul</th></tr>{stage_rows("calcul")}</tbody></table></div>

<h2>Les outils</h2>
<div class="tbl"><table><thead><tr><th>Outil</th><th>Rôle dans la chaîne</th></tr></thead><tbody>
<tr><td>YOLO ({esc(Path(prof.model_path).name if prof and prof.model_path else '—')}), suivi
{esc((prof.tracker if prof else '') or '—').upper()}</td><td>détecter et suivre véhicules, deux-roues et
piétons sur chaque caméra</td></tr>
<tr><td>YOLOPv2</td><td>chaussée praticable et lignes de voie (caméra avant) : la voie de chaque usager</td></tr>
<tr><td>SAM3</td><td>marquages au sol aux intersections (lignes d'arrêt, passages piétons, dents de requin)</td></tr>
<tr><td>Profondeur monoculaire (ZoeDepth)</td><td>plan du sol de la caméra avant</td></tr>
<tr><td>IGN : BD TOPO et orthophotos (Géoplateforme)</td><td>emprise des routes, bâtiments, recalage
absolu sur les passages piétons vus du ciel</td></tr>
<tr><td>OpenCV</td><td>lecture des vidéos, flux optique (champ et orientation des caméras mesurés), lignes
droites (distorsion des objectifs mesurée)</td></tr>
<tr><td>Fonctions de WAMA Data</td><td>géométrie (projection au sol, métriques de placement), cinématique
(lissage de Kalman, trous comblés), indicateurs TTC/PET</td></tr>
</tbody></table></div>

<h2>La qualité, mesurée sans vérité terrain</h2>
<p>Il n'y a pas de vérité terrain : la qualité se mesure par la <strong>cohérence</strong>. Un véhicule garé ne
bouge pas ; un même véhicule vu par deux caméras doit être placé au même endroit ; un identifiant ne doit
porter qu'un véhicule. Chaque calcul de suivi le mesure et l'affiche. Dernier calcul :</p>
<div class="tbl"><table><thead><tr><th>Indicateur</th><th>Valeur</th><th>Ce qu'il compte</th></tr></thead>
<tbody>{quality_html}</tbody></table></div>
<p>Chaque amélioration de méthode est une <strong>bascule</strong> qu'on active session par session, et qu'on
ne garde qu'après une comparaison chiffrée. {len(flags_on)} des {len(compute_flags)} bascules de calcul sont
actives sur cette session. Désactivées : {flags_off_text}. Fin décembre 2026, celles
du suivi ont été inversées une à une sur une copie de la session : aucune combinaison essayée n'a fait mieux que
celle-ci sans rien dégrader. C'est la combinaison la plus cohérente avec les cartes de l'IGN ; sans position vraie
de véhicules, on ne peut pas dire qu'elle est la plus juste. Actives :</p>
<ul style="columns:2 260px;column-gap:32px">{flag_items}</ul>

<h2>Le placement, en schémas</h2>
<p>Placer un usager au sol, c'est combiner la position de la navette et ce que voit chaque caméra. Les
réglages appris par session mettent les caméras d'accord entre elles, mais une erreur peut en compenser une
autre : chaque grandeur se vérifie donc contre des <strong>repères qui l'isolent</strong>. Les schémas
ci-dessous disent comment ; chacun nomme l'étape, les bascules et le résultat qu'il explique, et leurs nombres
sont calculés.</p>
{schemas_html}
<p>Mesuré sur cette session, la position de la navette le long de la route au niveau d'un passage piéton
(schéma 3) :</p>
{pose_along_html}

<h2>Les intersections : où en est le rapport</h2>
<p>Le profil vise les <strong>insertions aux intersections</strong>. La base contient aujourd'hui
{nb(conf.count())} situations de conflit en voie de la navette pendant un passage d'intersection
(critiques : {sev.get("critical", 0)}, à surveiller : {sev.get("warn", 0)}, informatives : {sev.get("info", 0)}),
{nb(seg_types.get("insertion_front", 0))} insertions devant la navette et
{nb(seg_types.get("intersection_stop", 0))} attentes détectées par la caméra avant, et {nb(lane_in)} présences
de véhicules dans une voie pendant un passage.</p>
<p>Les véhicules présents aux intersections ont depuis leurs propres tableaux, une ligne par véhicule :
<strong>{len(vehicle_rows.get('insertions') or [])} véhicules susceptibles de s'insérer</strong> et
<strong>{len(vehicle_rows.get('overtakes') or [])} dépassements</strong>, avec la voie, l'ordre de passage, les
distances, les vitesses, le TTC et le PET observés. Leurs colonnes sont décrites dans le
<a href="/reports/cam-analyzer-exports/">rapport des exports</a>. Trois points restent à corriger dans les sorties
plus anciennes (situations de conflit, insertions et attentes ci-dessus) :</p>
<ul>
<li>l'écart de temps entre le passage de la navette et celui du véhicule est enregistré avec le signe
opposé à sa définition (l'indication « la navette est passée en premier », elle, est juste) ;</li>
<li>la détection des insertions et des attentes refait ses fenêtres d'intersection sur l'horloge du GPS et
les compare à celle de la vidéo, alors que les deux horloges dérivent l'une de l'autre au fil de la
session ;</li>
<li>le rayon d'intérêt d'une intersection, distinct de son rayon d'analyse, n'est encore appliqué à aucun
rapport.</li>
</ul>
'''

page = fill_shell(
    title="Analyse vidéo d'une navette autonome aux intersections",
    kicker='Analyse · navette autonome · WAMA Lab',
    sub=f'Pipeline du cam_analyzer appliqué aux données ENA · généré le {date_fr(today)}',
    comment=("  Rapport « pipeline du cam_analyzer » sur les données ENA — GÉNÉRÉ par\n"
             "  `scripts/reports/build_cam_analyzer_report.py` depuis les registres (passes, fonctions,\n"
             "  bascules) et la base (session, profil, indicateurs). Ne pas l'éditer à la main : relancer le\n"
             "  script. Même enveloppe que le rapport de transcription (`report_shell.html`).\n"),
    foot=("Généré depuis les registres de WAMA et la base de la session : passes et dépendances "
          "(pass_tracking), fonctions déclarées (catalogue), bascules (features), schémas rattachés à ce "
          "qu'ils expliquent (cam_analyzer_schemas). La chaîne est décrite "
          "dans CAM_ANALYZER_CHAINE_TRAITEMENT, ses changements dans CAM_ANALYZER_CHANGELOG."),
    body=body.replace('<table>', '<table>'))
OUT.write_text(page, encoding='utf-8')
print('written', OUT, len(page), 'bytes')
