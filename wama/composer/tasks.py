"""
Composer Celery Tasks — Music and SFX generation.

Squelette (gardes, progression, chrono, statuts, ETA, console, notifications, tâche déclarée
au gouverneur, garde-temps, signal et révision) = brique COMMUNE
`common/utils/task_skeleton.run_item_task`. Ce fichier ne porte que la GLU : tirage du modèle
« auto », plafond de durée, nommage et rangement des sorties, traduction du prompt, appel du
backend résolu par le catalogue, conversion de format.

DEUX PROCESS depuis le 2026-10-02 (pilote du pipeline porté par la card, `ROUTE §10.6` P3) :
`plan` (la consigne → une partition) puis `render` (→ l'audio). Ils sont DÉCLARÉS dans
`function_specs.PIPELINE` ; le squelette joue ceux que le lancement retient et tient une ligne
d'exécution par process. `plan` n'a lieu que pour un modèle dont le moteur écrit sa partition
avant de la jouer (YuE2) — pour tous les autres la card n'a qu'un process, `render`, et se
comporte comme avant.

⚠ RUNNING et `task_id` ne sont plus posés ici : ce sont les gestes des LANCEURS
(`begin_processing` dans les vues `start` / `restart` / `start_all`, la fabrique de lots et
`tool_api`), avant l'envoi de la tâche — la convention du squelette.
"""

import logging
import os

from celery import shared_task

from wama.common.utils.param_schema import sampling_options

from .models import ComposerGeneration

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def compose_task(self, generation_id: int, process: str | None = None):
    """Generate music or SFX for a ComposerGeneration instance.

    `process` (P5, ▶ par process) : lancement BORNÉ à ce process — lui, précédé des seuls amonts
    périmés (`AppPipeline.steps_to_run(only=)`) ; son aval se périmera de lui-même. ⚠ Argument
    de tâche NOUVEAU : les workers doivent être relancés pour le connaître."""
    from wama.common.services.output_process import forget_lost_generation
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    # La sortie repart du fichier que le rendu a laissé : s'il n'est plus là, le rendu rejoue.
    known = ComposerGeneration.objects.filter(pk=generation_id).first()
    if known is not None:
        forget_lost_generation(known, 'audio_output', 'render')
    try:
        run_item_task(self, app_id='composer', model=ComposerGeneration, item_id=generation_id,
                      pipeline=PIPELINE,
                      processes={'separate': _separate, 'remix': _remix,
                                 'extract_score': _extract_score, 'extract_lyrics': _extract_lyrics,
                                 'write_lyrics': _write_lyrics,
                                 'plan': _plan, 'render': _render, 'output': _output, 'parts': _parts,
                                 'rendered_score': _rendered_score, 'rendered_parts': _rendered_parts,
                                 'rendered_lyrics': _rendered_lyrics},
                      model_key=_model_key, notify_label='Composer',
                      only=process)
    finally:
        _release_backend(generation_id)


# ── La carte graphique : ATTENDRE sa place, puis la RENDRE ───────────────────────────────────
# Les deux manques que la 1ʳᵉ génération YuE2 réelle a montrés (2026-10-02, élément #281) :
#   • le composer ne déclarait AUCUN besoin au squelette : parti sur une carte pleine (modèles de
#     transcription résidents dans le même worker), il a échoué faute de mémoire au lieu
#     d'attendre (`AWAITING_RESOURCES`, ou la libération accordée par l'utilisateur). Depuis le
#     2026-10-14 le squelette tire ce besoin du modèle de CE lancement (`_model_key`), avant
#     chaque process GPU — la copie `_vram_needed` est retirée (`REMOVAL_LEDGER R129`) ;
#   • le moteur n'était jamais RELÂCHÉ : après l'échec, ses poids sont restés dans le worker —
#     avec le plafond mémoire que YuE2 pose au process — et la tâche SUIVANTE (une transcription
#     d'une autre file) a manqué de mémoire à son tour.

def composer_eta_key_size(gen, model: str = None, duration=None) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA d'une génération audio — temps ∝ durée produite, clé par
    modèle (clé de catalogue). UN lieu, partagé par la glu (modèle TIRÉ, durée réelle) et la vue
    de progression (le réglage : « auto » y est sa propre famille, l'a-priori du catalogue prend
    le relais tant qu'elle n'a rien appris) — ROUTE §11 #37."""
    if model is None:
        from .utils.model_choice import normalize
        model = normalize(gen.model)
    return model, float((gen.duration if duration is None else duration) or 0), 'audio_sec'


def render_eta(gen):
    """ETA déclarée du process `render` (`ProcessSpec.eta`) : le triplet que la glu apprend,
    modèle réputé NON chargé, et l'a priori du catalogue de l'app (`model_config.estimate_seconds`
    : durée × `gen_factor` + surcoût) tant que rien n'est appris."""
    from wama.common.utils.model_keys import model_id
    from .utils.model_config import estimate_seconds
    key, size, unit = composer_eta_key_size(gen)
    return key, size, unit, False, estimate_seconds(model_id(key), size)


def plan_eta_key_size(gen, model: str = None) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `plan` : la partition écrite par le moteur du
    modèle, ∝ durée demandée — clé du modèle suffixée du process (`<clé>:plan`)."""
    key, size, unit = composer_eta_key_size(gen, model=model)
    return f'{key}:plan', size, unit


def plan_eta(gen):
    """ETA déclarée du process `plan` : APPRISE seulement (a priori nul) — une clé de PROCESS n'a
    pas d'a priori de domaine, l'estimateur n'en tient que pour des modèles (règle des passes du
    cam_analyzer, `pass_tracking.row_eta_seconds`)."""
    return (*plan_eta_key_size(gen), False, 0.0)


def extract_score_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `extract_score`, PAR ÉLÉMENT : la durée de l'audio
    du cover n'est pas sur la card, et la sonder (ffprobe) à chaque relevé de progression coûterait
    plus que l'estimation ne rapporte. La relance d'une même card lit sa dernière durée."""
    return 'composer:extract_score', 1.0, 'item'


def extract_score_eta(gen):
    """ETA déclarée du process `extract_score` : apprise seulement (clé de process, cf. `plan_eta`)."""
    return (*extract_score_eta_key_size(gen), False, 0.0)


def parts_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `parts` : ∝ durée du morceau rendu (mesuré le
    2026-10-16, MuScriptor large : 99 s pour 210 s d'audio) — la durée DEMANDÉE de la card en
    tient lieu, le fichier n'étant pas sondé à chaque relevé de progression."""
    return 'composer:parts', float(gen.duration or 0), 'audio_sec'


def parts_eta(gen):
    """ETA déclarée du process `parts` : apprise seulement (clé de process, cf. `plan_eta`)."""
    return (*parts_eta_key_size(gen), False, 0.0)


def separate_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `separate` : ∝ durée du morceau (mesuré le
    2026-11-12, Demucs 6 pistes : 22 s pour 30 s, chargement compris) — la durée DEMANDÉE de la
    card en tient lieu (la règle de `parts_eta_key_size`)."""
    return 'composer:separate', float(gen.duration or 0), 'audio_sec'


def separate_eta(gen):
    """ETA déclarée du process `separate` : apprise seulement (clé de process, cf. `plan_eta`)."""
    return (*separate_eta_key_size(gen), False, 0.0)


def remix_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `remix` : ∝ durée du morceau (lecture des pistes,
    une somme, l'écriture)."""
    return 'composer:remix', float(gen.duration or 0), 'audio_sec'


def remix_eta(gen):
    """ETA déclarée du process `remix` : apprise seulement (la règle de `separate_eta`)."""
    return (*remix_eta_key_size(gen), False, 0.0)


def lyrics_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA des process qui écoutent les paroles : ∝ durée du morceau — la
    durée DEMANDÉE de la card en tient lieu (la règle de `parts_eta_key_size`)."""
    return 'composer:lyrics', float(gen.duration or 0), 'audio_sec'


def lyrics_eta(gen):
    """ETA déclarée des process de paroles : apprise seulement (clé de process, cf. `plan_eta`)."""
    return (*lyrics_eta_key_size(gen), False, 0.0)


def write_lyrics_eta_key_size(gen) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA du process `write_lyrics` (un appel LLM) : PAR ÉLÉMENT — la
    longueur des paroles écrites suit la durée, mais l'appel coûte surtout son modèle."""
    return 'composer:write_lyrics', 1.0, 'item'


def write_lyrics_eta(gen):
    """ETA déclarée du process `write_lyrics` : apprise seulement (clé de process, cf. `plan_eta`)."""
    return (*write_lyrics_eta_key_size(gen), False, 0.0)


#: Moteurs ouverts par les lancements EN COURS dans ce process : {id de génération: instance}.
#: Tenu ici, et non sur le seul élément, pour que la tâche puisse le rendre quoi qu'il arrive.
_OPEN_BACKENDS: dict = {}


def _release_backend(generation_id) -> None:
    """Rend le moteur du lancement (succès, échec, arrêt à la durée max) : `unload()` du contrat
    commun. Ne lève jamais — mais un moteur qui ne se décharge pas se DIT au journal."""
    backend = _OPEN_BACKENDS.pop(generation_id, None)
    if backend is None:
        return
    try:
        backend.unload()
    except Exception:
        logger.warning("[composer] moteur de la génération #%s non déchargé", generation_id,
                       exc_info=True)


# ── Tirage « auto » AU LANCEMENT ─────────────────────────────────────────────────────────────
# Résolu UNE fois par lancement et mémorisé sur l'instance : le squelette demande la clé du
# modèle (`model_key` : annonce du téléchargement des poids, durée prévue de chaque étape) AVANT
# la glu, qui doit parler du même modèle. L'élément GARDE son « auto » : une relance ré-arbitre
# avec la VRAM du moment et le curseur reste visible. Le modèle retenu vit dans la console,
# l'ETA, le résultat (`models`) et la ligne d'exécution de chaque process.
# ⚠ Jusqu'au 2026-10-02 la tâche ÉCRIVAIT le modèle tiré dans le réglage `model` : le choix
# « auto » de l'utilisateur était remplacé à la première génération (relance figée sur ce
# modèle) — le défaut que le contrat du squelette nomme (`fields` : des résultats, jamais un
# réglage).
# ⚠ Une exception au tirage : un rendu qui REPREND une partition déjà écrite emploie le modèle
# qui l'a écrite (lu sur la ligne du process `plan`) — un autre tirage rendrait la partition
# d'un modèle avec un modèle qui ne la suit peut-être pas.

def _model_key(gen, ctx=None) -> str:
    """Clé de catalogue du modèle de CE lancement : le choix explicite tel quel, sinon le modèle
    de la partition reprise, sinon le tirage. Dans un process (`ctx`), celui que le squelette a
    RETENU pour le lancement (`ctx.model_key`, tiré par cette fonction) : re-livrée, la tâche ne le
    retire pas (marche 3b, 2026-12-13 — la mémoire sur l'objet se perdait à chaque livraison) ; il
    devient la mémoire de l'objet, que lisent les appels sans `ctx` de la même livraison."""
    if ctx is not None and getattr(ctx, 'model_key', None):
        gen._resolved_model = ctx.model_key
    if not getattr(gen, '_resolved_model', None):
        from wama.common.utils.auto_model import is_auto
        from .utils.auto_model import resolve_auto_model
        from .utils.model_choice import normalize
        if is_auto(gen.model):
            chosen = _model_of_the_kept_plan(gen) or resolve_auto_model(gen)
        else:
            chosen = gen.model
        gen._resolved_model = normalize(chosen)
    return gen._resolved_model


def _model_of_the_kept_plan(gen) -> str:
    """Le modèle qui a écrit la partition que ce lancement va reprendre — '' s'il n'en reprend
    aucune (rien n'a tourné, la partition est périmée, ou la card entière est rejouée)."""
    from wama.common.services import process_runs
    from .function_specs import PIPELINE
    kept = process_runs.line(gen, 'plan')
    if kept is None or not kept.model_key:
        return ''
    return kept.model_key if PIPELINE.resumes_from(gen, 'plan', kept.model_key) else ''


# ── Ce que les deux process partagent, résolu UNE fois par lancement ─────────────────────────

def _announce_model(gen, ctx, catalog_key) -> None:
    """Dit le modèle tiré — une fois par lancement, quel que soit le premier process joué."""
    from wama.common.utils.auto_model import is_auto, quality_intent_of
    if getattr(gen, '_model_announced', False) or not is_auto(gen.model):
        return
    gen._model_announced = True
    ctx.console(f"[Composer] 🧠 Auto → {catalog_key} (capacités + VRAM libre au lancement, "
                f"curseur qualité {quality_intent_of(gen, ctx.app_id)}/100)")


def _routed_prompt(gen, ctx) -> str:
    """PromptPipeline (§16.6) : MusicGen/AudioCraft est entraîné en anglais → un prompt FR est
    traduit avant génération (métadonnée PROMPT_TARGETS['composer'], KIND generative).
    Résource-safe : passthrough si déjà EN / modèle multilingue. Traduit UNE fois par
    lancement : la partition et le rendu lisent la même consigne.

    ⚠ Le modèle passé au pipeline est celui de CE LANCEMENT (`_model_key` : le choix, ou le
    tirage d'un « auto ») — 2026-10-04. Le pipeline lisait le champ `model` de la card : sous
    « auto », `auto:text-to-music` ne désigne aucun modèle, donc ni ses langues (traduction par
    défaut en anglais) ni son CONTRAT de prompt (celui de YuE2 : style + paroles balisées).

    La route de l'imager (2026-10-04) : `effective_prompt` — l'enrichi de l'ingestion
    (`prompt_processed`, éditable dans la modale) prime sur le texte tapé ; déjà enrichi, il n'est
    plus que TRADUIT au besoin (pas de seconde passe LLM). Les mots-clés conservés servent de
    glossaire."""
    if getattr(gen, '_routed_prompt', None) is None:
        from wama.common.utils.app_metadata import effective_prompt, process_prompt_for
        from .utils.vocals import prepare_prompt
        already = bool((getattr(gen, 'prompt_processed', '') or '').strip())
        # La VOIX (2026-10-04) avant la pipeline : paroles retirées (instrumental, modèle qui ne
        # chante pas) ou jointes à la description — la pipeline traite ensuite la description et
        # garde les paroles telles quelles. Les paroles ÉCRITES ne naissent plus ici (2026-11-08) :
        # c'est l'étape `write_lyrics`, avant la partition composée.
        model_key = _model_key(gen, ctx)
        text = prepare_prompt(getattr(gen, 'vocals', None), effective_prompt(gen, 'prompt'),
                              model_key, stored_lyrics=getattr(gen, 'lyrics', ''),
                              user=gen.user, console=ctx.console)
        gen._routed_prompt = process_prompt_for(
            ctx.app_id, 'prompt', text,
            instance=gen, user=gen.user, console=ctx.console, model_id=_model_key(gen, ctx),
            enrich=False if already else None,
            glossary=list(getattr(gen, 'prompt_keywords', None) or []) or None)
    return gen._routed_prompt


def _backend(gen, catalog_key):
    """Le backend de ce lancement — UNE instance pour les deux process : le moteur chargé pour
    la partition sert au rendu.

    Le MODÈLE porte son moteur (catalogue, `composition.runtime.engine`) ; le backend s'en
    DÉRIVE — l'app ne choisit rien et n'importe aucun module par son chemin (ROUTE §10.3).
    ⚠ Aucun repli « par défaut » : un modèle non résolu arrête le job en le DISANT."""
    if getattr(gen, '_backend', None) is None:
        from wama.common.backends.manager import backend_for_key
        backend_class = backend_for_key(catalog_key)
        if backend_class is None:
            raise RuntimeError(
                f"Modèle « {gen.model} » : aucun backend résolu depuis le catalogue "
                f"({catalog_key} absent, ou sans moteur déclaré)")
        gen._backend = _OPEN_BACKENDS[gen.pk] = backend_class()
    return gen._backend


# ── Glu ──────────────────────────────────────────────────────────────────────────────────────

def _extract_score(gen, ctx):
    """GLU du process `extract_score` (2026-10-03) : l'audio du morceau à reprendre → sa partition
    COMPLÈTE — mélodies et accords, pour être lue et éditée sur la surface « Éditer la partition »
    (décision de Fabien, 2026-10-16 ; jusque-là mélodie seule) —, rangée comme une sortie de la
    card (`extracted_score`). Le rendu n'en reçoit que la mélodie (`_render`). Une notation
    complète impossible (le mode complet de SheetSage2 peut en rendre aucune) retombe sur la
    mélodie seule, en le disant.

    Le modèle n'est PAS celui de la card : c'est celui de la tâche `audio-to-score`, tiré par le
    sélecteur commun. Son backend est propre à ce process et DÉCHARGÉ aussitôt — la carte
    graphique revient entière au rendu (YuE2), qui suit. La ligne d'exécution porte ce modèle
    (`models`)."""
    if not gen.melody_reference:
        raise RuntimeError("Aucun audio à reprendre : le fichier du cover est absent.")
    # L'audio que le cover reprend (2026-11-18) : la refusion quand `cover_from_remix` est coché.
    audio = cover_audio(gen, 'extract_score')
    return _reduced_score(gen, ctx, audio, field='extracted_score', nature='score',
                          label='Partition réduite', kept=_heard_kept(gen, ctx, audio))


def _input_path(card) -> str:
    """Le chemin ABSOLU de l'entrée de `card` (le morceau repris) ; '' sans entrée."""
    from django.conf import settings
    name = getattr(card.melody_reference, 'name', '')
    return os.path.join(settings.MEDIA_ROOT, name) if name else ''


def _heard_kept(gen, ctx, audio_abs: str) -> list:
    """Les POINTAGES de ce que la card GARDE de son entrée quand le process l'entend (`cut_inputs`,
    `ctx.kept_ranges` : `[[début, fin], …]`, secondes de la source) — la zone d'une card extraite,
    sans ses masques (décisions de Fabien du 2026-12-21 : « la card extraite doit proposer
    uniquement la zone extraite […] sur tous les sous-process » ; « des pointages temporels
    virtuels, pas de coupes numériques de fichier »). Ils vont au MOTEUR avec le fichier source
    (`kept=`, le contrat de sa tâche), qui ne lit que ces plages, en mémoire ; aucun fichier de la
    zone n'est écrit. [] sans coupe, ou quand `audio_abs` n'est pas l'entrée de la card (la
    refusion, déjà tirée de la zone)."""
    own = bool(audio_abs) and os.path.normpath(audio_abs) == os.path.normpath(_input_path(gen))
    return ctx.kept_ranges('work_audio') if own else []


def _cut(kept) -> dict:
    """Les arguments de la coupe pour un moteur : `{'kept': …}` sous une coupe, rien sans."""
    return {'kept': kept} if kept else {}


def _pulse(pulse_abs, pulse_kept, kept) -> dict:
    """Les arguments de la grille de temps pour un moteur de partition complète : le MORCEAU dont
    l'audio lu est une piste (`pulse_path`, aux pointages `pulse_kept`) — une piste séparée suit les
    mesures de sa card d'origine (2026-12-24, Fabien : « une card piste non modifiée devrait suivre
    la card source […] la synchro doit être bonne, d'autant que les pistes séparées servent au
    mixage »). Rien pour une card qui lit sa propre pulsation, ni pour une piste que sa card COUPE
    (`kept`) : son axe n'est plus celui de son morceau, elle garde sa propre grille."""
    if not pulse_abs or kept:
        return {}
    return {'pulse_path': pulse_abs, **({'pulse_kept': pulse_kept} if pulse_kept else {})}


def cover_audio(gen, process: str, model_key=None):
    """Le chemin ABSOLU de l'audio que le process `process` reprend (2026-11-18, décision de
    Fabien : « le cover peut se faire à partir de l'audio d'entrée ou de la refusion ») : la sortie
    audio de l'amont qu'il LIT — la refusion quand `cover_from_remix` est coché, par la lecture
    COMMUNE (`AppPipeline.upstream_output`, qui suit l'interrupteur `upstream_switch`) —, sinon
    l'entrée de la card ; None sans entrée. Un amont aiguillé qui a lieu pour la card sans avoir
    rendu son fichier est DIT : jamais l'entrée de la card à sa place, en silence."""
    from django.conf import settings
    from .function_specs import PIPELINE
    found = PIPELINE.upstream_output(gen, process, 'audio', model_key)
    if found:
        return os.path.join(settings.MEDIA_ROOT, found)
    spec = PIPELINE.spec(process)
    if (spec.upstream_switch and getattr(gen, spec.upstream_switch, False)
            and any(PIPELINE.takes_place(PIPELINE.spec(key), gen, model_key)
                    for key in PIPELINE.switch_upstreams(spec))):
        raise RuntimeError("Le cover reprend la refusion, mais elle n'a pas été rendue : lancer "
                           f"« {step_label('separate')} » puis « {step_label('remix')} ».")
    return (os.path.join(settings.MEDIA_ROOT, gen.melody_reference.name)
            if gen.melody_reference else None)


def _rendered_score(gen, ctx):
    """GLU du process `rendered_score` (2026-11-08, décision de Fabien : la symétrie) : le morceau
    PRODUIT → sa partition réduite, la mélodie réellement chantée, à comparer à la partition de
    référence. Lit l'audio du RENDU, comme la partition complète jouée."""
    from wama.common.services.output_process import output_sources
    sources = [p for p in output_sources(gen, 'audio_output') if os.path.isfile(p)]
    if not sources:
        raise RuntimeError("Aucun morceau rendu : la partition réduite jouée se lit sur le rendu.")
    return _reduced_score(gen, ctx, sources[0], field='rendered_score', nature='render_score',
                          label='Partition réduite jouée')


def _reduced_score(gen, ctx, audio_abs: str, *, field: str, nature: str, label: str, kept=()):
    """Un audio → sa partition RÉDUITE (mélodie et accords), rangée comme une sortie de la card
    (`field`) — le corps commun des deux process de partition réduite (entrée, rendu), comme
    `_full_score` l'est des deux partitions complètes. Même modèle, même ETA (par élément).
    `kept` : les pointages de la coupe sur `audio_abs` (`_heard_kept`) — le moteur n'en lit que les
    plages, et les repères de la partition reviennent sur l'axe de la source."""
    import tempfile

    from wama.common.backends.manager import backend_for_key
    from wama.common.utils.model_keys import model_id
    from .utils.model_choice import score_extractor

    extractor_key = score_extractor(gen, ctx)
    if not extractor_key:
        raise RuntimeError("Aucun modèle d'extraction de partition n'est installé "
                           "(tâche « audio-to-score »).")
    ctx.ensure_model(extractor_key)        # absent : la route l'installe, la tâche attend
    backend_class = backend_for_key(extractor_key)
    if backend_class is None:
        raise RuntimeError(f"« {extractor_key} » : aucun backend résolu depuis le catalogue.")
    ctx.console(f"[Composer] {label} : {extractor_key} — {os.path.basename(audio_abs)}")
    backend = backend_class()
    try:
        with tempfile.TemporaryDirectory() as annexes:   # MIDI, temps : non gardés
            def extract(melody_only):
                return backend.extract_score(model_id=model_id(extractor_key), audio_path=audio_abs,
                                             output_dir=annexes, melody_only=melody_only,
                                             progress_callback=ctx.progress, **_cut(kept))
            try:
                text = extract(False)
            except RuntimeError as error:
                ctx.console(f"[Composer] Accords impossibles ({error}) — partition réduite à la "
                            "mélodie seule")
                text = extract(True)
        # Ce que la passe a décodé en plus de la partition (parties, mesures, tonalité, accords)
        # reste aux pistes de CET audio — `ROUTE §10.7.14 ㉑`, « garder ce qui est jeté ». Sous une
        # coupe, la passe n'a entendu qu'une partie du fichier, datée sur ses seules plages : rien
        # n'est rangé aux pistes du fichier entier (⏳ `ROUTE §10.7.14 ⑱`, l'analyse d'une coupe).
        from .utils.music_marks import keep
        if kept:
            ctx.console("[Composer] Structure du morceau non rangée : la partition est tirée de la "
                        "seule zone gardée")
        elif keep(backend, audio_abs):
            ctx.console("[Composer] Structure du morceau gardée (parties, mesures, tonalité, "
                        "accords)")
    except Exception:
        ctx.reset_progress()
        raise
    finally:
        try:
            backend.unload()
        except Exception:
            logger.warning("[composer] modèle d'extraction de #%s non déchargé", gen.pk,
                           exc_info=True)
    from wama.common.utils.score_timing import sync_on_source
    text = sync_on_source(text, kept)
    score_rel, abs_path = ctx.output_place('.abc', nature=nature, model=model_id(extractor_key))
    name = os.path.basename(score_rel)
    with open(abs_path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    return {
        'fields': {field: score_rel},
        'output_ref': score_rel,
        'label': name,
        'console_success': f"✓ {label} : {name}",
        'models': [extractor_key],
        'eta': extract_score_eta_key_size(gen),
    }


def _separate(gen, ctx):
    """GLU du process `separate` (2026-11-12) : l'audio de l'ENTRÉE → une piste par source, chacune
    rangée dans une card du lot de celle-ci (`derived_cards`, brique commune).

    Le modèle est celui que la card désigne (`separation_model`), ou sous « auto » celui de la tâche
    `audio-source-separation` ; absent, la ROUTE l'installe et la tâche attend (`ctx.ensure_model`) ;
    DÉCHARGÉ aussitôt. Les pistes sont des ENTRÉES (celles des cards qu'elles deviennent) : rangées
    dans le dossier d'entrée de l'app, nommées d'après le morceau et la piste. La sortie déclarée
    du process est leur index (JSON), qui dit ce qui a été rendu et par quoi."""
    import json
    import shutil
    import tempfile
    from django.conf import settings
    from wama.common.backends.manager import backend_for_key
    from wama.common.utils.midi_score import instrument_label as stem_label
    from wama.common.utils.model_keys import model_id
    from .utils.model_choice import stem_separator

    if not gen.melody_reference:
        raise RuntimeError("Aucun audio à séparer : les pistes se tirent de l'entrée.")
    audio_abs = os.path.join(settings.MEDIA_ROOT, gen.melody_reference.name)
    separator_key = stem_separator(gen, ctx)
    if not separator_key:
        raise RuntimeError("Aucun modèle de séparation n'est installé (tâche « audio-source-separation »).")
    ctx.ensure_model(separator_key)        # absent : la route l'installe, la tâche attend
    backend_class = backend_for_key(separator_key)
    if backend_class is None:
        raise RuntimeError(f"« {separator_key} » : aucun backend résolu depuis le catalogue.")
    # Les pistes DEMANDÉES (2026-11-13) : lues seulement par un modèle par requête (sa capacité
    # `stems_by_query`) ; vide = la liste qu'il propose. Un modèle à pistes fixes rend les siennes.
    from wama.common.utils.midi_score import instrument_keys
    from wama.common.utils.model_capabilities import catalog_capabilities
    requested = (instrument_keys(getattr(gen, 'separation_stems', '') or '') or None
                 if catalog_capabilities(separator_key).get('stems_by_query') else None)
    ctx.console(f"[Composer] {step_label('separate')} : {separator_key} — {os.path.basename(audio_abs)}"
                + (f" ({', '.join(requested)})" if requested else ''))
    backend = backend_class()
    kept = _heard_kept(gen, ctx, audio_abs)
    work = tempfile.mkdtemp(prefix='wama_stems_')
    try:
        # Ce que la card GARDE de son entrée (`cut_inputs`), en pointages : ses pistes ne couvrent
        # que cette zone, bout à bout — celles de cards qui naissent avec leur propre fichier.
        try:
            written = backend.separate_sources(model_id=model_id(separator_key), audio_path=audio_abs,
                                               output_dir=work, progress_callback=ctx.progress,
                                               stems=requested, **_cut(kept))
        except Exception:
            ctx.reset_progress()
            raise
        finally:
            try:
                backend.unload()
            except Exception:
                logger.warning("[composer] modèle de séparation de #%s non déchargé", gen.pk,
                               exc_info=True)
        parts = []
        for stem, path in written.items():
            rel, abs_path = ctx.output_place('.wav', nature=stem, model=model_id(separator_key),
                                             source_name=gen.melody_reference.name, folder='input')
            shutil.move(path, abs_path)
            parts.append((stem, rel))
    finally:
        shutil.rmtree(work, ignore_errors=True)       # le dossier jetable que la glu a créé

    cards = derive_stem_cards(gen, parts)
    index = {'model': separator_key, 'kept': kept,          # ce que les pistes tiennent du morceau (`separated_kept`)
             'stems': [{'stem': stem, 'label': stem_label(stem), 'path': rel, 'card': card.pk}
                       for (stem, rel), card in zip(parts, cards)]}
    index_rel, index_abs = ctx.output_place('.json', nature='stems', model=model_id(separator_key))
    with open(index_abs, 'w', encoding='utf-8') as handle:
        json.dump(index, handle, ensure_ascii=False, indent=1)
    labels = ', '.join(stem_label(stem) for stem, _rel in parts)
    return {
        'fields': {'stems_index': index_rel},
        'output_ref': index_rel,
        'label': f'{len(parts)} pistes',
        'console_success': f"✓ {step_label('separate')} : {labels} — {len(cards)} card(s) dans le lot",
        'models': [separator_key],
        'eta': separate_eta_key_size(gen),
    }


def part_label(key: str) -> str:
    """Le nom d'une piste du mélange : son instrument, ou « Ajout n » pour une piste ajoutée."""
    from wama.common.utils.derived_cards import role_label
    from wama.common.utils.midi_score import instrument_label
    return role_label(key) if _is_added(key) else instrument_label(key)


def _is_added(key: str) -> bool:
    from wama.common.utils.derived_cards import ADDED, role_kind
    return role_kind(key) == ADDED


def added_tracks(gen) -> dict:
    """`{rôle: card}` des pistes AJOUTÉES au morceau (`common/services/added_parts`), actives ou non."""
    from wama.common.services import added_parts
    return {card.derived_role: card for card in added_parts.parts_of(gen) if added_parts.part_port(card)}


def changes_the_piece(gains: dict) -> bool:
    """Ce mélange diffère-t-il du morceau ? Une piste séparée y est déjà, à 1 ; une piste ajoutée n'y est pas."""
    return any(gain > 0 if _is_added(key) else gain != 1.0 for key, gain in gains.items())


def removed_stems(stems, without: str) -> list:
    """Les pistes que la refusion laisse de côté : celles que nomme « Pistes à retirer »
    (`remix_without`) — LE fait, porté par la card du morceau (2026-12-02, décision de Fabien : la
    seule vérité, que la désactivation d'une card de piste ÉCRIT, `card_activity`, comme le faisait
    la sélection). Un nom désigne la piste dont il égale la clé ou le libellé, sans la casse : la
    règle des cards dérivées (`derived_cards.names_part`), celle qui dit l'état de chaque card de
    piste — la refusion et les cards ne peuvent pas lire le réglage différemment (la première
    forme passait par le vocabulaire entier, `instrument_keys` : un libellé que deux clés
    partagent, « Voix », revenait à la première et la piste `voice` était refusée). Un nom
    qu'aucune piste ne porte est refusé en le disant — jamais un retrait silencieusement sans
    effet."""
    from wama.common.utils.derived_cards import added_number, names_part, part_names
    names = part_names(without)
    removed = [key for key in stems if any(names_part(name, key, part_label(key)) for name in names)]
    # Une piste AJOUTÉE puis retirée laisse son nom au réglage : elle ne manque à personne.
    unknown = [name for name in names if not added_number(name)
               and not any(names_part(name, key, part_label(key)) for key in stems)]
    if unknown:
        have = ', '.join(part_label(key) for key in stems)
        raise RuntimeError(f"Pistes à retirer inconnues : {', '.join(unknown)}"
                           f" — pistes de la card : {have}.")
    return removed


def remix_gains(stems, without: str = '', levels=None) -> dict:
    """Les gains de la refusion : 0 pour chaque piste retirée (`removed_stems`), le NIVEAU réglé au
    mixage pour les autres (`levels`, `{piste: gain}` — 2026-11-17, 0 compris : un niveau, pas un
    retrait), 1 sinon. Un niveau illisible ou hors de la borne déclarée (`level_bounds`) est refusé
    en le disant. La règle du mixage en temps réel (`wama-stem-mix.js`, `brick-stem-mixer.js`) est
    la même. Une piste ajoutée y a son niveau comme les autres."""
    low, high = level_bounds()
    removed = removed_stems(stems, without)
    gains = {key: 0.0 if key in removed else 1.0 for key in stems}
    for key, raw in (levels or {}).items():
        if key not in stems:
            continue                   # une piste que la séparation ne rend plus : rien à régler
        try:
            gain = float(str(raw).replace(',', '.'))
        except ValueError:
            gain = -1.0
        if not low <= gain <= high:
            raise RuntimeError(f"Niveau illisible pour « {part_label(key)} » : {raw!r} "
                               f"(de {low:g} à {high:g}).")
        if key not in removed:
            gains[key] = gain
    return gains


def level_bounds() -> tuple:
    """`(min, max)` d'un niveau de piste : la borne que le réglage `remix_levels` DÉCLARE
    (`params.py`, 2026-11-17) — celle du curseur de la brique « Mixage », lue au schéma servi. Elle
    était écrite deux fois (×4 ici, ×2 dans la brique)."""
    from .params import PARAMS
    declared = next(p for p in PARAMS if p.name == 'remix_levels')
    return float(declared.min), float(declared.max)


def _stems_index(gen) -> dict:
    """Ce que la séparation de `gen` a écrit de ses pistes (`stems_index`) ; {} sans séparation."""
    import json
    from django.conf import settings
    if not getattr(getattr(gen, 'stems_index', None), 'name', ''):
        return {}
    try:
        with open(os.path.join(settings.MEDIA_ROOT, gen.stems_index.name), encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def separated_kept(gen) -> list:
    """Les plages du morceau que tiennent ses pistes séparées, bout à bout : ce que la card en gardait quand elles l'ont été
    ([] : le morceau entier). La coupe a pu changer depuis. Un index d'avant le 2026-12-31 ne le dit pas : la coupe présente."""
    from wama.common.utils.media_cut import card_kept
    index = _stems_index(gen)
    return index['kept'] if 'kept' in index else card_kept(gen, 'work_audio').get('kept') or []


def beyond_separation(gen, kept) -> str:
    """Ce qu'on dit quand la card garde (`kept`) des moments du morceau que ses pistes séparées ne tiennent pas — remis après la
    séparation ; '' sinon. La page et la refusion le disent de la même phrase : on n'y retire rien."""
    from wama.common.utils.intervals import subtract_intervals
    held = separated_kept(gen)
    if not held or (kept and not subtract_intervals(kept, held, min_len=0.05)):
        return ''
    return ("Des moments du morceau ont été remis depuis la séparation : ses pistes ne les tiennent pas, aucune n'y est "
            "retirée. Relancer la séparation pour les y avoir.")


def stem_files(gen) -> list:
    """Les pistes séparées de `gen` dont le fichier existe encore, telles que son index les range
    (`stems_index`, écrit par `_separate`) : `[{stem, label, path}]`, chemins relatifs à
    MEDIA_ROOT. [] sans séparation. Une piste dont la card a été retirée (fichier libéré) sort."""
    from django.conf import settings
    return [s for s in _stems_index(gen).get('stems', ()) if s.get('stem') and s.get('path')
            and os.path.isfile(os.path.join(settings.MEDIA_ROOT, s['path']))]


def stem_paths(gen) -> list:
    """Les chemins des pistes séparées de `gen` — ce qu'une VERSION pointe (`revisions.link_files`)."""
    return [s['path'] for s in stem_files(gen)]


def derive_stem_cards(gen, parts=None) -> list:
    """Les cards des pistes de `gen` : `parts` (`[(piste, fichier)]`) au sortir d'une séparation, celles de son
    index quand une version est reprise.

    Une piste est une COPIE de la card (la remise à zéro du ⧉, sa ligne nommée d'après elle —
    `derived_cards` les lit à la déclaration de lot de l'app), sans ce que la source avait de propre au
    mélange : elle ne se sépare pas à son tour, son cover ne reprend pas une refusion qu'elle n'a pas
    (2026-11-18), et son audio est un fichier (pas l'adresse d'où venait le mélange)."""
    from wama.common.utils.derived_cards import derive_cards
    if parts is None:
        parts = [(s['stem'], s['path']) for s in stem_files(gen)]
    return derive_cards(gen, parts, field='melody_reference',
                        reset_fields={'separate_stems': False, 'cover_from_remix': False,
                                      'source_url': ''}) if parts else []


def stem_tracks(gen):
    """Ce que lit le mixage en temps réel de la page d'édition (2026-11-17) : `{original, tracks:
    [{key, label, url, gain}]}` — l'entrée servie et chaque piste avec le gain que la refusion lui
    donnerait (`remix_gains`, la même règle : la page part de ce que la card dit). None sans
    pistes ou sans entrée. Un réglage illisible laisse toutes les pistes à 1 et le DIT (`error`).
    Une piste AJOUTÉE (2026-12-31) y dit en plus `added`, son départ (`start`), sa coupe (`kept`) et l'adresse où son
    départ se règle (`start_url`, les fichiers de sa card).
    Un morceau COUPÉ (2026-12-31) dit sa coupe (`cut`, ce que l'axe saute quand on écoute le mixage), et chaque piste séparée les
    plages du morceau qu'elle tient (`laid`) : la page l'y remet en place, sinon elle partait en avance dès la première coupe."""
    from django.core.files.storage import default_storage
    from django.urls import reverse
    from wama.common.services import added_parts
    from wama.common.utils.media_cut import CutRefused, card_kept
    from wama.common.utils.media_marks import axis_cut, card_cut
    files, added = stem_files(gen), added_tracks(gen)
    if not (files or added) or not getattr(gen.melody_reference, 'name', ''):
        return None
    keys = [s['stem'] for s in files] + list(added)
    error = ''
    # Une piste RETIRÉE (« Pistes à retirer », que la désactivation de sa card écrit) se tait dans le
    # mélange : elle vient avec SON niveau et `active` faux — le mixeur ne la liste pas (2026-12-24),
    # la retranche de ce qu'on entend, et n'écrit que des niveaux (revérification du 2026-12-01).
    off, levels = [], getattr(gen, 'remix_levels', None)
    try:
        off = removed_stems(keys, getattr(gen, 'remix_without', ''))
        gains = remix_gains(keys, '', levels)
    except RuntimeError as refused:
        gains, error = {}, str(refused)
    # Ce que le LECTEUR de l'original joue (2026-11-18, décision de Fabien : copie de lecture AAC de
    # tous les MP3 — un MP3 se positionne à 8–771 ms près dans le navigateur) : sa copie à jour,
    # sinon lui-même (`video_compat.playback_url`) ; le mélange exact décode toujours l'original.
    # ⚠ Par `getattr` sur le module : un service lancé avant cette fonction l'a en mémoire SANS elle.
    from wama.common.utils import video_compat
    played = getattr(video_compat, 'playback_url', None)
    original = default_storage.url(gen.melody_reference.name)
    joined = []
    for role, card in added.items():
        try:
            place = added_parts.heard(card)
        except CutRefused as refused:
            error = error or f'{part_label(role)} : {refused}'
            continue
        joined.append({'key': role, 'label': part_label(role), 'url': default_storage.url(card.melody_reference.name),
                       'gain': gains.get(role, 1.0), 'active': role not in off, 'added': True, 'card': card.pk,
                       'start': place['start'], 'kept': place['kept'],
                       'start_url': reverse('common:api_card_inputs', args=[gen._meta.app_label, card.pk])})
    laid, note = [], ''
    try:
        laid = separated_kept(gen) if files else []
        note = beyond_separation(gen, card_kept(gen, 'work_audio').get('kept')) if files else ''
    except CutRefused as refused:
        error = error or str(refused)
    cut = axis_cut(card_cut(gen, 'work_audio'))
    return {'original': original, 'error': error, 'note': note, **({'cut': cut} if cut else {}),
            'playback': played(gen.melody_reference.name) if played else original,
            'tracks': [{'key': s['stem'], 'label': s.get('label') or part_label(s['stem']),
                        'url': default_storage.url(s['path']), 'gain': gains.get(s['stem'], 1.0),
                        'active': s['stem'] not in off, **({'laid': laid} if laid else {})}
                       for s in files] + joined}


def step_label(key: str) -> str:
    """Le libellé DÉCLARÉ d'une étape du pipeline (`ProcessSpec.label`) — ce que les messages
    nomment, jamais recopié (2026-11-19 : « Pistes séparées » devenue « Séparation des pistes »)."""
    from .function_specs import PIPELINE
    spec = PIPELINE.spec(key)
    return (spec.label or spec.key) if spec else key


#: Ce que la refusion dit quand elle ne changerait rien (2026-11-19, décision de Fabien : « une
#: refusion sans piste retirée » est refusée en le disant, comme depuis une sélection) — UNE phrase
#: pour les deux chemins.
REMIX_UNCHANGED = ("la refusion rendrait le morceau d'origine — retirer une piste (désactiver sa "
                   "card), en ajouter une (« Éléments d'entrée » de la card), changer un niveau, ou choisir les "
                   "pistes à garder (clic droit) d'abord.")


def remix_from_selection(gen, roles) -> dict:
    """La refusion depuis une SÉLECTION de pistes (`ProcessSpec.from_selection`, 2026-11-16, demande
    de Fabien : sélectionner les pistes à refusionner, clic droit) : les pistes CHOISIES restent, les
    autres se retirent, pour CE rendu (`ctx.launch_settings`) — « Pistes à retirer », les niveaux du
    mixage et l'état des cards de pistes ne bougent pas (décision de Fabien du 2026-12-24 : une
    sélection n'est pas une activation). Une card choisie qui n'est ni une piste de la séparation ni une piste
    ajoutée est refusée en le disant."""
    separated = [s['stem'] for s in stem_files(gen)]
    stems = separated + list(added_tracks(gen))
    if not stems:
        raise ValueError(f"Rien à refusionner : lancer d'abord « {step_label('separate')} ».")
    odd = [role for role in roles if role not in stems]
    if odd:
        raise ValueError(f"Pas une piste de ce morceau : {', '.join(odd)} — choisir parmi "
                         f"{', '.join(part_label(s) for s in stems)}.")
    if not changes_the_piece({key: 1.0 if key in roles else 0.0 for key in stems}):
        # Rien à retirer, rien d'ajouté : ce serait le morceau d'origine.
        raise ValueError("Toutes les pistes du morceau sont choisies : " + REMIX_UNCHANGED)
    # Les choisies restent TELLES QUELLES : les niveaux du mixage de la card ne s'y appliquent pas.
    return {'remix_levels': None,
            'remix_without': ', '.join(part_label(s) for s in stems if s not in roles)}


def _named(asked: dict) -> dict:
    """Les réglages de la refusion, aux noms des arguments de `remix_gains`."""
    return {'without': asked['remix_without'], 'levels': asked['remix_levels']}


def _remix(gen, ctx):
    """GLU du process `remix` (2026-11-16, demande de Fabien) : l'audio de l'ENTRÉE moins les pistes
    retirées (« Pistes à retirer »), aux niveaux du mixage (`remix_gains`), par la brique commune
    `stem_mix` — l'original sert de base, ce
    qu'on garde n'est pas re-synthétisé. Les pistes AJOUTÉES (2026-12-31) s'y additionnent, à leur niveau et à leur
    départ. Le morceau recomposé est la SORTIE de l'étape sur la card
    (`remix_audio`), montrée par l'onglet de son étape dans l'aperçu.
    Plus de card « refusion » dans le lot (décision de Fabien, 2026-11-17 : « si la card originale
    porte la refusion en sortie de sous-process, pourquoi générer une nouvelle card ? ») — elle
    recevait une COPIE du fichier, contraire au pointage (`MEDIA_STORAGE_TIERING §8`)."""
    from django.conf import settings
    from wama.common.services import added_parts
    from wama.common.utils.stem_mix import mix, write_wav

    added = added_tracks(gen)
    if not gen.melody_reference or not (gen.stems_index or added):
        raise RuntimeError(f"Rien à refusionner : lancer d'abord « {step_label('separate')} ».")
    stems = {s['stem']: os.path.join(settings.MEDIA_ROOT, s['path']) for s in stem_files(gen)}
    tracks = [*stems, *added]
    # Les pistes RETIRÉES (« Pistes à retirer », que la désactivation d'une card de piste écrit)
    # n'entrent pas ; les autres à leur niveau.
    asked = {'remix_without': getattr(gen, 'remix_without', ''),
             'remix_levels': getattr(gen, 'remix_levels', None)}
    # Un rendu parti d'une SÉLECTION de pistes prend la sienne, pas ce que la card règle (2026-12-24).
    # Relancée sans que la card demande rien, l'étape refait le même : ce qu'on relance, c'est lui.
    chosen = ctx.launch_settings
    if not chosen and ctx.previous_launch_settings and not changes_the_piece(remix_gains(tracks, **_named(asked))):
        chosen = ctx.previous_launch_settings
        ctx.console("[Composer] Refusion : la card ne retire rien — reprise des pistes choisies au "
                    "rendu précédent.")
    asked.update(chosen)
    off = removed_stems(tracks, asked['remix_without'])
    gains = remix_gains(tracks, **_named(asked))
    if not changes_the_piece(gains):
        # Rien retiré, aucun niveau changé : le fichier serait l'original (2026-11-19) — refusé,
        # comme depuis une sélection de toutes les pistes, au lieu d'écrire une copie.
        raise RuntimeError("Rien à retirer : " + REMIX_UNCHANGED)
    # « sans X » : une piste RETIRÉE ; un niveau 0 reste un niveau (« X à 0 % »).
    removed = [key for key in gains if key in off]
    joined = [key for key in added if gains[key] > 0]
    leveled = [f"{part_label(k)} à {round(g * 100)} %" for k, g in gains.items()
               if g != 1.0 and k not in off]
    said = '; '.join(([f"avec {', '.join(part_label(k) for k in joined)}"] if joined else [])
                     + ([f"sans {', '.join(part_label(k) for k in removed)}"] if removed else [])
                     + ([', '.join(leveled)] if leveled else []))
    ctx.console("[Composer] Refusion : " + said)
    ctx.progress(10)
    # L'original tel que la card le GARDE (`cut_inputs`, en pointages) : ses pistes ont été tirées
    # de cette zone.
    original = os.path.join(settings.MEDIA_ROOT, gen.melody_reference.name)
    kept = _heard_kept(gen, ctx, original)
    held = separated_kept(gen) if stems else kept
    note = beyond_separation(gen, kept) if stems else ''
    if note:
        ctx.console(f"[Composer] {note}")
    samples, rate = mix(original, stems, {key: gains[key] for key in stems}, kept=kept, held=held,
                        added=[{**added_parts.heard(added[key]), 'gain': gains[key]} for key in joined],
                        open_end=added_parts.reaches_end(gen, kept))
    ctx.progress(80)
    nature = ('remix' + ''.join(f'-{k.replace(" ", "_")}' for k in removed if k in stems)
              + ('-added' if joined else '') + ('-mix' if leveled else ''))
    rel, abs_path = ctx.output_place('.wav', nature=nature, model='stem_mix')
    write_wav(abs_path, samples, rate)
    label = said
    return {
        'fields': {'remix_audio': rel},
        'output_ref': rel,
        'label': f'Refusion {label}',
        'console_success': f"✓ Refusion {label} — onglet « {step_label('remix')} » de l'aperçu",
        'launch_settings': chosen,
        'models': [],
        'eta': remix_eta_key_size(gen),
    }


def _parts(gen, ctx):
    """GLU du process `parts` : l'audio de l'ENTRÉE — le morceau à reprendre (cover) — → sa
    partition complète, à côté de la partition réduite qu'en tire `extract_score` (sur l'entrée
    depuis le 2026-10-26, décision de Fabien : les deux décrivent le même morceau)."""
    if not gen.melody_reference:
        raise RuntimeError("Aucun audio à reprendre : la partition complète se lit sur l'entrée.")
    # Une PISTE séparée tient le temps de son mélange : sa pulsation se lit sur l'entrée de la card
    # dont elle a été TIRÉE (2026-11-15) — une voix seule n'a pas de batterie. Cette card-là, pas la
    # racine de la lignée (`derived_cards.part_source`, 2026-12-24) : la piste d'un EXTRAIT suit son
    # extrait, pas le morceau entier.
    from wama.common.utils.derived_cards import part_source
    origin = part_source(gen)
    audio = _input_path(gen)
    kept = _heard_kept(gen, ctx, audio)
    if origin is gen or not origin.melody_reference:
        return _full_score(gen, ctx, audio, field='parts_score', nature='score',
                           label='Partition complète', kept=kept)
    # La piste a été tirée des seules plages que l'origine GARDE (`_separate` sous une coupe) : sa
    # pulsation se lit sur les mêmes, en pointages sur l'entrée de l'origine.
    from wama.common.utils.media_cut import CutRefused, card_kept
    try:
        pulse_kept = card_kept(origin, 'work_audio').get('kept') or []
    except CutRefused:
        pulse_kept = []
    return _full_score(gen, ctx, audio, field='parts_score', nature='score',
                       label='Partition complète', pulse_abs=_input_path(origin),
                       pulse_kept=pulse_kept, kept=kept)


def _rendered_parts(gen, ctx):
    """GLU du process `rendered_parts` (2026-10-26) : le morceau PRODUIT → sa partition complète,
    pour la comparer à celle de l'entrée. Lit l'audio du RENDU — l'original que la sortie garde
    quand elle l'a converti, sinon le rendu lui-même : le même, que la sortie soit passée ou non."""
    from wama.common.services.output_process import output_sources
    sources = [p for p in output_sources(gen, 'audio_output') if os.path.isfile(p)]
    if not sources:
        raise RuntimeError("Aucun morceau rendu : la partition complète jouée se lit sur le rendu.")
    return _full_score(gen, ctx, sources[0], field='rendered_parts_score', nature='render_score',
                       label='Partition complète jouée')


def _full_score(gen, ctx, audio_abs: str, *, field: str, nature: str, label: str,
                pulse_abs: str = '', pulse_kept=(), kept=()):
    """Un audio → sa partition complète, une partie par instrument, rangée comme une sortie de la
    card (`field`) — le corps commun des deux process de partition complète (2026-10-16).

    Le modèle est celui que la card désigne (`parts_model`, 2026-10-19), ou sous « auto » celui de
    la tâche `audio-to-midi` tiré par le sélecteur commun ; absent, la ROUTE l'installe et la tâche
    attend (`ctx.ensure_model`) ; DÉCHARGÉ aussitôt (la règle d'`extract_score`). Le moteur rend un
    MIDI ; la notation est la brique commune `midi_score`, qui place les notes sur les temps JOUÉS
    du morceau (`audio_rhythm`) quand le moteur n'a pas trouvé de tempo constant — ceux de
    `pulse_abs` quand il est donné (le mélange d'une piste séparée, lu aux pointages `pulse_kept`
    de la coupe de son origine), de l'audio lu sinon. Le MOTEUR lit sa propre grille (tempo,
    métrique, mesure 1) sur le même morceau (`_pulse`, 2026-12-24) : une piste que rien ne coupe
    s'écrit sur les mesures de sa card d'origine. `kept` : les pointages de la coupe sur
    `audio_abs` — le moteur et la grille des temps n'en lisent que les plages, et les repères
    reviennent sur l'axe de la source (`score_timing.sync_on_source`)."""
    from wama.common.backends.manager import backend_for_key
    from wama.common.utils.audio_rhythm import beat_grid
    from wama.common.utils.midi_score import midi_to_abc
    from wama.common.utils.model_keys import model_id
    from .utils.model_choice import parts_extractor

    extractor_key = parts_extractor(gen, ctx)
    if not extractor_key:
        raise RuntimeError("Aucun modèle de partition complète n'est installé (tâche « audio-to-midi »).")
    ctx.ensure_model(extractor_key)        # absent : la route l'installe, la tâche attend
    backend_class = backend_for_key(extractor_key)
    if backend_class is None:
        raise RuntimeError(f"« {extractor_key} » : aucun backend résolu depuis le catalogue.")
    ctx.console(f"[Composer] {label} : {extractor_key} — {os.path.basename(audio_abs)}")
    backend = backend_class()
    try:
        midi = backend.extract_midi(model_id=model_id(extractor_key), audio_path=audio_abs,
                                    progress_callback=ctx.progress, **_cut(kept),
                                    **_pulse(pulse_abs, pulse_kept, kept))
    except Exception:
        ctx.reset_progress()
        raise
    finally:
        try:
            backend.unload()
        except Exception:
            logger.warning("[composer] modèle de partition complète de #%s non déchargé", gen.pk,
                           exc_info=True)
    # Les temps JOUÉS suivent la même règle que la grille du moteur (`_pulse`) : ceux du morceau, sauf
    # pour une piste que sa card COUPE — son MIDI est daté sur son axe coupé (relecteur neuf du
    # 2026-12-24 : la règle n'était appliquée qu'à l'un des deux lecteurs).
    grid = (beat_grid(pulse_abs, kept=pulse_kept) if pulse_abs and not kept
            else beat_grid(audio_abs, kept=kept)) or {}
    # Le titre du MORCEAU, pas le numéro de la card (2026-11-13, demande de Fabien).
    text = midi_to_abc(midi, title=gen.work_title or f'#{gen.pk}', beat_times=grid.get('beats'))
    from wama.common.utils.score_timing import sync_on_source
    text = sync_on_source(text, kept)
    score_rel, abs_path = ctx.output_place('.abc', nature=nature, model=model_id(extractor_key))
    name = os.path.basename(score_rel)
    with open(abs_path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    return {
        'fields': {field: score_rel},
        'output_ref': score_rel,
        'label': name,
        'console_success': f"✓ {label} : {name}",
        'models': [extractor_key],
        'eta': parts_eta_key_size(gen),
    }


def _extract_lyrics(gen, ctx):
    """GLU du process `extract_lyrics` (2026-11-03) : l'audio du morceau à reprendre → ses paroles
    horodatées (`input_lyrics_timed`, 2026-11-08), et le champ « Paroles » s'il est vide. YuE2 ne
    reçoit ni cet audio ni son texte : « transcribe and correct the words; align section tags and
    lyric order with the score » (`vendor/yue/docs/covers.md`)."""
    if not gen.melody_reference:
        raise RuntimeError("Aucun audio à reprendre : les paroles se lisent sur l'entrée.")
    score = _name(gen.extracted_score)
    marks = _score_marks(score)
    audio = _input_path(gen)
    # Ce que la card GARDE de son entrée (`cut_inputs`), en pointages : l'écoute n'entend que ces
    # plages et rend ses mots sur l'axe de la SOURCE, celui des repères de la partition.
    return _heard_lyrics(gen, ctx, audio, score=score, field='input_lyrics_timed',
                         source_name=gen.melody_reference.name, marks=marks,
                         kept=_heard_kept(gen, ctx, audio))


def _rendered_lyrics(gen, ctx):
    """GLU du process `rendered_lyrics` (2026-11-03 ; « Paroles chantées » depuis le 2026-11-08) :
    ce que le modèle a CHANTÉ → ses paroles horodatées (`rendered_lyrics_timed`), que la partition
    jouée montre sous ses notes, et le champ « Paroles » s'il est resté vide (un texte improvisé, à
    relire et rejouer). Lit l'audio du RENDU, comme la partition jouée. Le rendu n'est pas périmé
    par ce qu'il a lui-même chanté (`settle_setting`)."""
    from wama.common.services import process_runs
    from wama.common.services.output_process import output_sources
    from .function_specs import PIPELINE
    sources = [p for p in output_sources(gen, 'audio_output') if os.path.isfile(p)]
    if not sources:
        raise RuntimeError("Aucun morceau rendu : les paroles chantées se lisent sur le rendu.")
    result = _heard_lyrics(gen, ctx, sources[0], score=_score_to_follow(gen, _model_key(gen, ctx)),
                           field='rendered_lyrics_timed')
    lyrics = result.get('fields', {}).get('lyrics')
    if lyrics:
        process_runs.safely(process_runs.settle_setting, gen,
                            [s.key for s in PIPELINE.specs if 'lyrics' in PIPELINE.watched_of(s)],
                            'lyrics', lyrics)
    return result


def _write_lyrics(gen, ctx):
    """GLU du process `write_lyrics` (2026-11-08, décision de Fabien) : la consigne → les paroles
    de la chanson, à la LONGUEUR du morceau, dans le champ « Paroles » — la fonction commune
    `write_lyrics_for`, celle du bouton du réglage. Écrites AVANT la partition composée : YuE2 bâtit
    sa structure sur leurs sections. Des paroles arrivées depuis le lancement (écoutées dans le
    morceau repris) ne sont jamais réécrites. Rien d'écrit (LLM indisponible) : l'étape échoue en le
    disant, le morceau restera instrumental."""
    from wama.common.backends.music_generation_base import tagged_lyrics
    from wama.common.utils.app_metadata import (effective_prompt, lyrics_language, lyrics_llm,
                                                write_lyrics_for)
    from .utils.model_config import clamp_duration
    if str(gen.lyrics or '').strip():
        return {'label': 'Paroles déjà là, gardées'}
    # Le modèle de langage du select `llm_model` (2026-12-15, `ROUTE §10.6` 5.5 B) : la clé du
    # lancement, demandée à la route — une attente d'installation remonte au squelette.
    llm, provider = lyrics_llm('composer', item=gen, ctx=ctx)
    catalog_key = _model_key(gen, ctx)
    caption = tagged_lyrics(effective_prompt(gen, 'prompt') or '')[0]
    duration = clamp_duration(gen.duration, catalog_key)
    language = lyrics_language(catalog_key, gen.user)
    ctx.console(f"[Composer] ✍️ Écriture des paroles ({language}, ~{int(duration)} s)…")
    written = write_lyrics_for('composer', 'prompt', caption, language=language, user=gen.user,
                               duration=duration, model=llm, provider=provider)
    if not written:
        raise RuntimeError("Paroles non écrites (LLM local indisponible) : le morceau sera "
                           "instrumental.")
    return {'fields': {'lyrics': written},
            'eta': write_lyrics_eta_key_size(gen),
            'label': f"{len(written.split())} mots",
            'console_success': f"✓ Paroles écrites en « {language} », gardées sur la card "
                               f"(Paramètres ⚙ → Paroles) :\n{written}"}


def written_lyrics(gen):
    """RÉSULTAT LISIBLE du process `write_lyrics` (`ProcessSpec.result`) : les paroles de la card —
    ce qu'il a écrit, ou ce que l'utilisateur en a fait depuis. None tant qu'il n'y en a pas."""
    return str(gen.lyrics or '').strip() or None


def _score_sections(gen, score: str, ctx=None) -> list:
    """Les sections de la partition `score`, lues par le MOTEUR qui la suit (`score_sections`), [] si
    elle n'en dit rien : les paroles restent alors d'un seul tenant. Jamais une raison d'échouer.
    Le moteur est celui du LANCEMENT (`ctx`, marche 3b) : la glu ne le retire jamais elle-même."""
    from django.conf import settings
    from wama.common.backends.manager import backend_for_key
    reader = getattr(backend_for_key(_model_key(gen, ctx)), 'score_sections', None)
    if not score or reader is None:
        return []
    try:
        with open(os.path.join(settings.MEDIA_ROOT, score), encoding='utf-8') as handle:
            return reader(handle.read())
    except (OSError, ValueError) as error:
        logger.info("[composer] sections de %s illisibles : %s", score, error)
        return []


def _score_marks(score: str):
    """Les REPÈRES de la partition `score` (`score_timing.sync_of` : l'instant d'audio de chaque
    mesure), None sans repères ou illisible — ses sections se posent alors à la durée de l'audio."""
    from django.conf import settings
    from wama.common.utils.score_timing import sync_of
    if not score:
        return None
    try:
        with open(os.path.join(settings.MEDIA_ROOT, score), encoding='utf-8') as handle:
            return sync_of(handle.read())
    except OSError:
        return None


def _heard_lyrics(gen, ctx, audio_abs: str, *, score: str = '', field: str,
                  source_name: str = '', marks=None, kept=()) -> dict:
    """Un audio → ses paroles : le corps commun des deux écoutes (entrée, sortie — « le même
    comportement », 2026-11-08). Le modèle est celui que la card désigne (`lyrics_model`) ou le
    tirage ; absent, la ROUTE l'installe et la tâche attend ; DÉCHARGÉ aussitôt (la règle
    d'`extract_score`) : la carte revient au rendu. Pas de filtre de parole : mesuré, il écarte le
    CHANT (0 segment sur une chanson entière), et une section muette de la partition s'en charge.

    Deux sorties : les paroles HORODATÉES AU MOT (`field`, un JSON `{words, language, duration,
    aligner, …}`) par la brique commune du transcriber (`acoustic_alignment.timed_words` : les mots
    du modèle d'écoute, recalés par l'aligneur du catalogue, ou ancrés sur une seconde écoute dans une
    langue sans aligneur — Qwen3-ASR ne date pas ses mots), que la partition pose sous ses notes ; et
    le champ « Paroles », en sections, s'il est VIDE — une correction ne se réécrit jamais. Rien
    d'entendu n'est pas un échec : c'est dit.

    `marks` : les REPÈRES de la partition sur CET audio (`_score_marks`) — donnés seulement quand
    la partition en est tirée (l'entrée) ; le rendu suit le temps écrit, ses sections se posent à
    sa durée. `kept` : les pointages de la coupe sur `audio_abs` — l'écoute n'entend que ces plages
    (la route du transcriber sous une coupe, `whisper_utils.transcribe_audio(kept=…)`), ses segments
    et ses mots restent sur l'axe de la SOURCE ; le JSON garde ces plages."""
    import json

    from wama.common.services.acoustic_alignment import timed_words
    from wama.common.services.revisions import text_fingerprint
    from wama.common.utils.media_probe import probe_media
    from wama.common.utils.model_keys import model_id
    from wama.common.utils.whisper_utils import transcribe_audio
    from wama.model_manager.services.memory_manager import MemoryManager
    from .utils.lyrics import fit_to_duration, lyrics_from_segments
    from .utils.model_choice import lyrics_transcriber
    from wama.transcriber.backends.manager import DEFAULT_MODEL_KEY

    key = ctx.ensure_model(lyrics_transcriber(gen, ctx) or DEFAULT_MODEL_KEY)
    duration = float(probe_media(audio_abs).get('duration') or 0)
    ctx.console(f"[Composer] Écoute des paroles : {key} — {os.path.basename(audio_abs)}")
    try:
        # `ctx` : la langue est celle que la SONDE du transcriber entend sur tout le morceau, pas
        # celle que chaque tranche redétecte (2026-12-24 : une intro rendue en anglais).
        heard = transcribe_audio(audio_abs, model_key=key, user=gen.user, duration=duration,
                                 vad_filter=False, kept=list(kept) or None, ctx=ctx)
    except Exception:
        ctx.reset_progress()
        raise
    finally:
        if not MemoryManager.unload_model(key):
            logger.info("[composer] modèle d'écoute de #%s : rien à décharger (%s)", gen.pk, key)
    lyrics = lyrics_from_segments(heard.segments, fit_to_duration(_score_sections(gen, score, ctx), duration,
                                                                  marks=marks))
    out = {'models': [key], 'eta': lyrics_eta_key_size(gen), 'fields': {}}
    if not lyrics:
        ctx.console("[Composer] Aucune parole reconnue.")
        return out
    timed = timed_words(heard.segments, audio_abs, heard.language or '', audio_end=duration or None,
                        ctx=ctx)
    if timed['aligner']:
        out['models'].append(timed['aligner'])
    rel, abs_path = ctx.output_place('.json', nature='lyrics', model=model_id(key),
                                     source_name=source_name)
    with open(abs_path, 'w', encoding='utf-8') as handle:
        json.dump({'words': timed['words'], 'language': timed['language'], 'duration': duration,
                   'aligner': timed['aligner'], 'alignment': timed['report'],
                   'note': timed['reason'], **({'kept': kept} if kept else {})},
                  handle, ensure_ascii=False)
    out['fields'][field] = rel
    out['output_ref'] = rel
    # L'aval CHANTE les mots, il ne lit pas leurs heures : des heures mieux posées ne périment pas
    # le rendu (2026-12-04 — une écoute rejouée, mêmes mots, demandait de refaire tout le morceau).
    out['output_fingerprint'] = text_fingerprint(' '.join(w['word'] for w in timed['words']))
    out['label'] = f"{len(timed['words'])} mots" + ('' if timed['aligner'] else ' (heures estimées)')
    said = (f"[Composer] ✓ Paroles entendues ({timed['language'] or 'langue inconnue'}, "
            f"{len(timed['words'])} mots horodatés). {timed['said']}")
    if _lyrics_field_open(gen):
        out['fields']['lyrics'] = lyrics
        said += f", posées dans « Paroles », à relire dans ⚙ :\n{lyrics}"
    ctx.console(said)
    return out


def _lyrics_field_open(gen) -> bool:
    """Le champ « Paroles » attend-il des paroles ENTENDUES ? Vide, sans paroles balisées dans la
    consigne (elles priment : on les doublerait), et la voix n'est pas « Instrumental » (elles ne
    seraient pas chantées). Les paroles horodatées, elles, se rangent toujours — pour la partition."""
    from .utils import vocals
    if vocals.normalize(getattr(gen, 'vocals', None)) == vocals.INSTRUMENTAL:
        return False
    return not vocals.has_lyrics(getattr(gen, 'prompt', ''), gen.lyrics)


def _plan(gen, ctx):
    """GLU du process `plan` (contrat `task_skeleton`) : la consigne → une partition ABC, rangée
    comme une sortie de la card (`planned_score`). N'est jouée que pour un modèle dont le moteur
    le déclare (`function_specs._plan_applies`)."""
    from wama.common.utils.model_keys import model_id

    catalog_key = _model_key(gen, ctx)
    _announce_model(gen, ctx, catalog_key)
    ctx.console(f"[Composer] Partition : {catalog_key} — {gen.prompt[:60]}…")
    try:
        text = _backend(gen, catalog_key).plan_score(
            model_id=model_id(catalog_key), prompt=_routed_prompt(gen, ctx),
            progress_callback=ctx.progress,
            sampling=sampling_options(gen))   # la graine de la card : la même qu'au rendu
    except Exception:
        ctx.reset_progress()
        raise
    score_rel, abs_path = ctx.output_place('.abc', nature='score', model=model_id(catalog_key))
    name = os.path.basename(score_rel)
    with open(abs_path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    return {
        'fields': {'planned_score': score_rel},
        'output_ref': score_rel,
        'label': name,
        'console_success': f"✓ Partition écrite : {name}",
        'models': [catalog_key],
        'eta': plan_eta_key_size(gen, model=catalog_key),
    }


def _render(gen, ctx):
    """GLU du process `render` : une exception = FAILURE (le squelette pose statut, console et
    notification) ; l'aperçu partiel et la progression sont remis à zéro ICI."""
    from django.conf import settings
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.model_keys import model_id
    from wama.common.utils.preview_utils import PartialFrames
    from .utils.model_config import clamp_duration

    catalog_key = _model_key(gen, ctx)
    auto = is_auto(gen.model)
    _announce_model(gen, ctx, catalog_key)

    # Durée plafonnée par la capacité du modèle FINAL (source unique = clamp_duration : schéma +
    # max_duration du modèle). Seul point où le vrai modèle est connu. Le plafond n'est ÉCRIT
    # dans le réglage que si le modèle a été DÉSIGNÉ : sous « auto », c'est le plafond du modèle
    # tiré cette fois-ci, pas un choix de l'utilisateur — l'écrire figerait la durée du prochain
    # tirage, comme écrire le modèle figeait le tirage lui-même.
    duration = clamp_duration(gen.duration, catalog_key)
    if duration != gen.duration:
        ctx.console(f"[Composer] Durée {gen.duration:g}s → {duration:g}s "
                    f"(max du modèle {catalog_key})")
        if not auto:
            ComposerGeneration.objects.filter(pk=gen.pk).update(duration=duration)
            # En mémoire AUSSI : la ligne d'exécution photographie les réglages tels que la glu
            # les laisse — sans cela le rendu serait périmé par son propre plafonnement.
            gen.duration = duration
    ctx.console(f"[Composer] Démarrage : {catalog_key} — {gen.prompt[:60]}…")

    # Un cover porte le nom de son morceau (la règle commune, famille FICHIER, comme les apps dont
    # l'entrée est un fichier) ; sans fichier de travail, la famille PROMPT.
    source = gen.melody_reference or gen.reference_score
    output_rel, output_abs_path = ctx.output_place('.wav', model=model_id(catalog_key),
                                                   source_name=source.name if source else '')
    output_filename = os.path.basename(output_rel)

    # L'audio du cover n'est donné qu'au modèle qui le prend LUI-MÊME (MusicGen Melody) : un modèle
    # qui le reprend par sa partition (YuE2) le refuserait — il reçoit la partition extraite.
    # L'audio que le cover reprend (2026-11-18) : la refusion quand `cover_from_remix` est coché,
    # sinon l'entrée de la card — la lecture COMMUNE d'un amont (`cover_audio`).
    from .utils.model_choice import consumes_melody
    melody_abs = cover_audio(gen, 'render', catalog_key) if consumes_melody(catalog_key) else None
    # Partition à suivre : celle que l'utilisateur FOURNIT (port `reference_score`, 2026-10-01)
    # prime ; sinon celle que le process `plan` a écrite (`planned_score` — à ce lancement, ou à
    # un précédent dont le résultat vaut encore). Passée au contrat de la tâche (`score_path`) —
    # un moteur qui ne la suit pas la refuse en le disant.
    score = _score_to_follow(gen, catalog_key)
    score_abs = os.path.join(settings.MEDIA_ROOT, score) if score else None
    # La partition EXTRAITE porte ses accords (pour la page d'édition) ; le cover n'en joue que la
    # mélodie (`cot="melody"`, chaîne prescrite par le moteur) — une copie jetable sans accords.
    melody_copy = _melody_copy(score_abs) if score and score == _name(gen.extracted_score) else None
    # Preview « pendant » (COMMUN) : l'audio déjà produit, à l'écoute et en onde, tant que le
    # moteur calcule — à la cadence de la brique, pas à celle du moteur.
    partial = PartialFrames(ctx.app_id, gen.id, os.path.join(os.path.dirname(output_abs_path), 'partials'),
                            every=3.0)

    try:
        _backend(gen, catalog_key).generate(
            model_id=model_id(catalog_key),
            prompt=_routed_prompt(gen, ctx),
            duration=duration,
            output_path=output_abs_path,
            melody_path=melody_abs,
            score_path=melody_copy or score_abs,
            progress_callback=ctx.progress,
            on_audio=partial.audio_sink(),
            # Température, graine et top_p de la card, sinon ceux du moteur (2026-10-22).
            sampling=sampling_options(gen),
            # Ce que la card GARDE de son entrée (`cut_inputs`), en pointages : la mélodie reprise
            # est celle de cette zone ; un modèle qui ne prend pas l'audio ne reçoit rien ici.
            **_cut(_heard_kept(gen, ctx, melody_abs)),
        )
    except Exception:
        ctx.reset_progress()
        raise
    finally:
        partial.close()   # la face SORTIE prend le relais (ou rien, à l'échec)
        if melody_copy:
            try:
                os.remove(melody_copy)
            except OSError:
                pass

    # Le format et la qualité de sortie sont le process suivant, `output` (brique commune) : ici
    # la glu rend le WAV du modèle. Les rendus et l'original gardé de la fois d'avant partent.
    from wama.common.services.output_process import drop_previous_outputs, generated
    drop_previous_outputs(gen, 'audio_output', keep=[output_abs_path])
    return generated(
        [output_abs_path],
        fields={'audio_output': output_rel},
        eta=composer_eta_key_size(gen, model=catalog_key, duration=duration),
        label=output_filename,
        models=[catalog_key])


def _output(gen, ctx):
    """GLU du process `output` : format et qualité de sortie, par la glu COMMUNE
    (`output_process.output_step`) — le WAV du rendu est gardé tant que la sortie le transforme."""
    from wama.common.services.output_process import output_step
    return output_step('audio_output', domain='audio', app_id='composer')(gen, ctx)


def _name(field) -> str:
    return getattr(field, 'name', field) or ''


def _melody_copy(score_abs: str):
    """Une copie JETABLE de la partition sans ses accords (`yue2_3b_backend.melody_only_abc`),
    None si elle n'en porte pas — le rendu lit alors la partition elle-même."""
    import tempfile

    from wama.common.backends.yue2_3b_backend import melody_only_abc
    with open(score_abs, encoding='utf-8') as source:
        text = source.read()
    melody = melody_only_abc(text)
    if melody == text:
        return None
    handle, path = tempfile.mkstemp(suffix='.abc', prefix='melody_')
    with os.fdopen(handle, 'w', encoding='utf-8') as out:
        out.write(melody)
    return path


def _score_to_follow(gen, catalog_key) -> str:
    """Chemin (relatif à MEDIA_ROOT) de la partition que le rendu suit, '' s'il n'y en a pas.

    La partition FOURNIE prime ; puis celle EXTRAITE de l'audio du cover, tant que le process
    `extract_score` vaut pour la card (audio retiré, modèle changé : l'ancienne n'est plus suivie) ;
    puis celle du process `plan`, suivie seulement par un modèle qui planifie : une card passée
    d'un modèle à partition à un modèle qui n'en prend pas garde son ancien `planned_score` en
    base — le lui donner le ferait refuser le rendu. La partition d'un amont se lit par le geste
    COMMUN (`AppPipeline.upstream_output` : la sortie de type `score` de l'amont qui a lieu —
    2026-10-21)."""
    from .function_specs import PIPELINE
    if gen.reference_score:
        return gen.reference_score.name
    return PIPELINE.upstream_output(gen, 'render', 'score', catalog_key)


# ── Hors de toute card : la structure d'un morceau, rangée à son fichier ─────────────────────────

@shared_task(bind=True)
def music_marks_task(self, audio, key='', user_id=None, model=None):
    """La STRUCTURE d'un morceau (ses parties, ses mesures, sa tonalité, ses accords) rangée aux
    pistes automatiques de son audio — `ROUTE §10.7.14 ㉑`, l'`impl` de la fonction
    `composer.music_marks` (un nœud du Studio) et la tâche de ses producteurs (`media_marks` la
    met en file quand une de ses pistes est demandée : `(chemin du média, clé de la piste)`).

    `audio` : chemin relatif à MEDIA_ROOT. File GPU de l'app ; le modèle (tâche `audio-to-score`)
    absent, la ROUTE l'installe et la tâche revient d'elle-même. Idempotente : une structure à
    jour n'est pas refaite. Rend une phrase sur ce qui est rangé.

    `model` (2026-12-15, `ROUTE §10.6` 5.5 B) : le réglage `model` de la fonction — un modèle de la
    tâche, ou « auto »/vide pour le tirage ; un modèle DÉSIGNÉ refait une structure rangée par un
    autre (`make_media_marks`, ses réglages)."""
    from django.contrib.auth import get_user_model

    from wama.common.backends.score_extraction_base import STRUCTURE
    from wama.common.utils import media_marks
    from wama.common.utils.model_readiness import ensure_installed
    from wama.common.utils.task_skeleton import ServiceNotReady, redeliver_later
    from .utils.model_choice import score_extractor

    rel = media_marks.media_rel(audio)          # la garde de confinement des médias
    if not rel:
        raise ValueError("l'audio à analyser n'est pas dans les médias de WAMA")
    key = key or STRUCTURE
    extractor_key = score_extractor(requested=model)
    if extractor_key:
        try:
            ensure_installed(
                extractor_key, redelivered=bool(self.request.retries),
                user=get_user_model().objects.filter(pk=user_id).first() if user_id else None)
        except ServiceNotReady as wait:
            logger.info('[composer] structure de %s : %s', rel, wait)
            try:
                redeliver_later(self, wait)
            except RuntimeError:            # l'attente épuisée : l'échec se dit aussi à la piste
                media_marks.mark_failed(rel, key)
                raise
        except Exception:                   # la route refuse, l'installation a échoué
            media_marks.mark_failed(rel, key)
            raise
    from wama.common.utils.auto_model import is_auto
    if not media_marks.make_media_marks(rel, key, None if is_auto(model) else {'model': model}):
        raise ValueError("la structure du morceau n'a pas pu être lue (audio absent, illisible, "
                         "ou aucun modèle d'extraction de partition installé)")
    return media_marks.summary(rel, key)
