# La part GÉNÉRÉE du rapport de transcription : de quoi sont faites les erreurs (demande de Fabien,
# 2026-12-28). Les chiffres viennent de la base — la nature des erreurs rangée avec chaque mesure
# (`ResultEvaluation.detail['natures']`, `common/services/error_nature.py`) — jamais recopiés.
#
# Le reste de la page est l'instantané du rapport d'octobre (`build_transcription_report.py`, qui relance
# ce script après l'avoir écrite) : ce script n'y touche que ses deux blocs, entre leurs repères, et la
# date du sous-titre. À la main (racine du dépôt, venv_linux) — lit la base, n'écrit que le gabarit :
#     python manage.py shell < scripts/reports/build_transcription_natures.py
#
# Des mesures d'avant le 2026-12-28 sans nature : `manage.py measure_checks --natures --app transcriber --apply`.
import datetime as dt
import html as _html
import json
import re
import sys
from pathlib import Path

from django.conf import settings

from wama.common.catalog.measures import EVALUATION_USERNAME
from wama.common.models import ResultEvaluation
from wama.common.services.error_nature import LOOP, NATURES, RATES
from wama.model_manager.models import AIModel
from wama.model_manager.services.internal_quality import scale_name
from wama.transcriber.models import Transcript

HERE = Path(settings.BASE_DIR) / 'scripts' / 'reports'
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from shell_page import date_fr, esc, nb, num  # noqa: E402

OUT = HERE.parents[1] / 'wama/templates/includes/wama_rapport_transcription.html'
#: Les trois réunions du rapport (la quatrième du corpus, 008a, en est écartée depuis octobre).
MEETINGS = ('007a_ECRH', '012c_EBPZ', '013c_EAPD')
PARAKEET = 'transcriber:parakeet-tdt-0.6b-v3'
#: Les trois moteurs du rapport, celui qui les a dépassés depuis (mesuré le 2026-12-15), et celui que WAMA
#: découpait mal (`WAMA_QUALITE §9bis`, « Longueur des passages et silence », rejoué le 2026-12-30).
ENGINES = ('transcriber:whisper', 'transcriber:qwen3-asr-1.7b', 'transcriber:canary-1b-v2',
           'huggingface:microsoft/VibeVoice-ASR-HF', PARAKEET)
#: Les réglages d'origine : le son tel quel, aucun pré-traitement.
DEFAULTS = {'preprocess_audio': False, 'level_speech': False, 'vad_mode': 'auto', 'language_mode': 'auto'}


def _measure(engine, meeting):
    """La PREMIÈRE mesure de ce moteur sur cette réunion, réglages d'origine — celle du rapport d'octobre ;
    les relances suivantes répètent la même configuration."""
    cards = Transcript.objects.filter(user__username=EVALUATION_USERNAME, status='SUCCESS',
                                      audio__endswith=f'summ-re_test_{meeting}.wav').order_by('pk')
    for card in cards:
        if any(getattr(card, k) != v for k, v in DEFAULTS.items()):
            continue
        row = ResultEvaluation.objects.filter(app='transcriber', object_type='Transcript', object_id=card.pk,
                                              metric='wer', model_key=engine).first()
        if row is not None:
            natures = (row.detail or {}).get('natures')
            assert natures, f'#{card.pk} : mesure sans nature (measure_checks --natures --apply)'
            return row
    raise AssertionError(f'aucune mesure de {engine} sur {meeting}')


def pct(count, total):
    return f'{num(100 * count / total)} %'


found = {}
for engine in ENGINES:
    rows = [_measure(engine, m) for m in MEETINGS]
    kinds = {key: 0 for key, _label in NATURES}
    for row in rows:
        for kind in row.detail['natures']['natures']:
            kinds[kind['key']] += kind['errors']
    derived = {rate.key: [row.detail['natures'][rate.key] for row in rows] for rate in RATES}
    words, errors = (sum(row.detail[k] for row in rows) for k in ('reference_length', 'errors'))
    assert sum(kinds.values()) == errors, engine
    name = AIModel.objects.filter(model_key=engine).values_list('name', flat=True).first() or engine
    found[engine] = {
        'name': name, 'cards': [row.object_id for row in rows], 'kinds': kinds, 'words': words, 'errors': errors,
        'verbatim': errors / words, 'mean': sum(row.value for row in rows) / len(rows),
        'overlapped': sum(row.detail['natures']['overlapped_words'] for row in rows) / words,
        **{key: sum(c['errors'] for c in counts) / sum(c['reference_length'] for c in counts)
           for key, counts in derived.items()}}
ranked = sorted(found.values(), key=lambda f: f['verbatim'])
words = ranked[0]['words']
assert {f['words'] for f in ranked} == {words}, 'les moteurs ne sont pas mesurés sur les mêmes mots'
best, whisper = ranked[0], found['transcriber:whisper']


def share(f, *keys):
    return num(100 * sum(f['kinds'][k] for k in keys) / f['errors'], 0) + ' %'


head = ''.join(f'<th>{esc(f["name"])}</th>' for f in ranked)
body = ''.join(
    f'<tr><td>{esc(label)}</td>' + ''.join(f'<td>{pct(f["kinds"][key], words)}</td>' for f in ranked) + '</tr>'
    for key, label in NATURES)
totals = ''.join(
    f'<tr><td><strong>{label}</strong></td>' + ''.join(f'<td><strong>{num(100 * f[key])} %</strong></td>'
                                                       for f in ranked) + '</tr>'
    for key, label in (('verbatim', 'Erreur par mot « verbatim » (tout compte)'),
                       ('coherence', 'Erreur par mot « cohérence »'),
                       ('clear_speech', 'Erreur par mot « parole claire »')))
looping = [f for f in ranked if f['kinds'][LOOP]]
table = f'''<h3>De quoi sont faites ces erreurs</h3>
<p>Un mot compté faux n'est pas toujours un mot mal entendu. WAMA range chaque erreur sous une nature et une seule. Chaque case est la part des {nb(words)} mots des trois réunions ; une colonne s'additionne jusqu'au taux « verbatim ».</p>
<div class="tbl"><table>
<thead><tr><th>Nature de l'erreur</th>{head}</tr></thead>
<tbody>{body}{totals}</tbody>
</table></div>
<ul>
<li><strong>Trois taux, trois questions.</strong> « Verbatim » compte tout ce qui a été dit : c'est le taux de tout ce rapport, inchangé. « Cohérence » retire des deux textes les hésitations, les onomatopées et les répétitions immédiates, et ne compte ni une phrase écrite un peu plus loin ni une autre graphie admise du même mot : ce qui compte pour le sens. « Parole claire » ne garde que ce qu'une personne dit seule, sans compter non plus les acquiescements : ce que le moteur entend quand on peut l'entendre. Ici, {num(100 * whisper['overlapped'], 0)} % des mots sont dits pendant que quelqu'un d'autre parle.</li>
<li><strong>Chez Whisper, {share(whisper, 'hesitation', 'repetition')} des erreurs sont des hésitations ou des répétitions</strong>, et {share(whisper, 'acknowledgement')} des acquiescements (« ouais », « d'accord »). Les acquiescements restent comptés dans les deux taux : un « oui » peut être une réponse.</li>
<li><strong>Les mots de liaison ne sont jamais écartés en bloc</strong> : un « pas » perdu inverse le sens de la phrase.</li>
<li><strong>Les passages manquants pèsent {share(whisper, 'missing_passage')} des erreurs de Whisper</strong> : au moins cinq mots de suite absents, à réécouter en premier.</li>
<li><strong>Un moteur peut boucler</strong>, c'est-à-dire écrire le même mot des dizaines de fois : {', '.join(f"{esc(f['name'])} ({nb(f['kinds'][LOOP])} mots)" for f in looping)}. C'est un défaut du moteur, compté dans tous les taux.</li>
</ul>
<p class="note">Limites. Les listes de mots (hésitations, acquiescements, liaisons) sont provisoires, en français et en anglais seulement. Un taux ne se compare qu'au même taux d'un autre moteur : jamais une « cohérence » ou une « parole claire » au taux verbatim d'un autre moteur, ni à celui d'un banc extérieur. Les taux portent ici sur l'ensemble des mots des trois réunions ; les graphiques donnent la moyenne des taux « verbatim » des trois réunions ({num(100 * whisper['mean'])} % pour Whisper).</p>'''

intro = ''
if best is not whisper:
    intro = (f'<p><strong>Mise à jour du {date_fr(dt.date.today())}.</strong> {esc(best["name"])}, mesuré depuis, fait moins '
             f'd\'erreurs que Whisper sur ces trois réunions : {num(100 * best["mean"])} % en moyenne contre '
             f'{num(100 * whisper["mean"])} %. Les classements et les graphiques de cette page datent d\'octobre et ne '
             'le comptent pas encore. Nouveau aussi : <a href="#pourquoi-environ-28--derreur">la nature des erreurs</a>, '
             'et deux autres taux, « cohérence » et « parole claire ».</p>')
    intro += (f'<p><strong>Parakeet était mal réglé par WAMA, pas mauvais.</strong> Il recevait des passages trop longs et '
              f'basculait en anglais. Avec des passages plus courts, il passe à {num(100 * found[PARAKEET]["mean"])} % en '
              'moyenne sur ces mêmes réunions ; le « 83 à 91 % » de cette page date d\'avant ce réglage.</p>')

page = OUT.read_text(encoding='utf-8')


def put(page, slot, content, *, before):
    """Pose le bloc entre ses repères ; la première fois, juste avant `before`."""
    block = f'<!-- GENERATED:{slot} -->\n{content}\n<!-- /GENERATED:{slot} -->\n'
    known = re.compile(rf'<!-- GENERATED:{slot} -->\n.*?<!-- /GENERATED:{slot} -->\n', re.S)
    if known.search(page):
        return known.sub(lambda _m: block, page, count=1)
    assert page.count(before) == 1, before
    return page.replace(before, block + before)


page = put(page, 'natures-intro', intro, before='<h2 id="quel-réglage-choisir">')
page = put(page, 'natures', table, before="<p>L'écart mesure donc la distance")
page, dated = re.subn(r'(<p class="sub">[^<]* · version du )[^<]*(</p>)',
                      lambda m: m.group(1) + date_fr(dt.date.today()) + m.group(2), page)
assert dated == 1
meta = re.search(r'<meta name="wama-evaluations" content="([^"]*)">', page)
stated = json.loads(_html.unescape(meta.group(1)))
for engine in ENGINES:
    protocol = ResultEvaluation.objects.get(app='transcriber', object_type='Transcript', metric='wer',
                                            object_id=found[engine]['cards'][0]).protocol
    scales = stated.setdefault(engine, [])
    if scale_name('wer', protocol) not in scales:
        scales.append(scale_name('wer', protocol))
page = page.replace(meta.group(0), '<meta name="wama-evaluations" content="%s">'
                    % _html.escape(json.dumps(stated, ensure_ascii=False)))
OUT.write_text(page, encoding='utf-8')
for f in ranked:
    print(f['name'], f['cards'], 'verbatim', num(100 * f['verbatim']), 'moyenne', num(100 * f['mean']),
          'cohérence', num(100 * f['coherence']), 'parole claire', num(100 * f['clear_speech']))
print('written', OUT, len(page), 'bytes')
