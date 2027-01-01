"""
Métadonnée d'app — déclaration des « prompt targets » (ROADMAP §2bis / §16.6).

SOURCE UNIQUE décrivant, pour chaque app, quels champs sont des prompts et leur **KIND**.
Consommée par : la PromptPipeline (traitement), l'assistant IA et la méta-app (découverte de la
structure de prompt d'une app sans lire son code). Au lieu de coder `kind=...` dans chaque tâche,
le KIND est déclaré ICI, en un seul endroit.

Chaque target : {field, kind, [model_field, source, default_model_type, when, domain, domain_field]}.
- field             : nom du champ prompt sur l'instance.
- kind              : 'generative' | 'concept' | 'intent' | 'text' (cf. prompt_pipeline).
- model_field       : attribut de l'instance donnant l'id du modèle cible (pour ses capacités langue).
- source            : source du modèle dans le catalogue AIModel (défaut = nom de l'app).
- default_model_type: type de repli si le modèle est introuvable (ex. 'diffusion').
- when              : ce qui conditionne le traitement — un attribut booléen de l'instance
                      (ex. 'use_sam3'), ou une condition de la grammaire `show_if` du schéma
                      ({'field': 'target_mode', 'equals': 'description'}, 2026-09-27).
- reference_field   : le champ fichier ou le PORT dont le contenu est replié dans le prompt
                      (fichier de référence, `reference_comprehension`) — ou une liste des deux :
                      le document de référence du Writer ET son contexte (`context_document`, plusieurs
                      fichiers joints ou choisis dans le RAG, 2026-12-03). Un port de CONTEXTE est
                      replié à part, sous la règle du contexte (`llm_utils.CONTEXT_RULE`) ;
- reference_reading : `content` (défaut — ce que la référence DIT) ou `form` (comment elle est
                      FAITE : styles, squelette, mise en page — la référence de mise en page du
                      Writer, 2026-10-01). Lue avec une consigne vide aussi.
- first_frame       : le champ IMAGE dont PART la génération, et sa condition
                      ({'field': 'reference_image', 'when': {…}}, même grammaire que `when`) :
                      l'enrichissement lit l'image et s'y tient, ou s'abstient s'il ne peut pas la lire
                      (2027-01-01 : « animate this image » étoffé à l'aveugle a changé un concert en arbre).
- style_field       : le champ de l'élément qui nomme le STYLE choisi (`prompt_skills.load_style`,
                      un skill `style-<slug>`), appliqué à la consigne au lancement. Vide = aucun.
- lyrics            : le prompt peut porter des PAROLES balisées après sa description
                      (`[Verse]`, `[Chorus]`… — `tagged_lyrics`). Traduction et enrichissement
                      ne touchent que la DESCRIPTION ; les paroles sont rendues telles quelles
                      (2026-10-04 : un LLM qui « améliore » ou traduit des paroles les détruit).
- examples          : des phrases réelles et ce qu'on doit en COMPRENDRE (`kind='concept'`) —
                      `({'text', 'understood'}, …)`, rejouées la nuit avec le vrai modèle de langage
                      (`common.prompt_understanding`, 2026-12-02) : un changement de modèle ou de
                      consigne système qui ferait perdre un sens se voit.
- domain / domain_field : domaine média pour la sélection du SKILL d'enrichissement
  ([[prompt_skills]] : `<app>-<domain>.md`) — statique (`domain='music'`) ou lu sur l'instance
  (`domain_field='output_type'`, ex. imager image|video). Repli = model_type du modèle cible.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

PROMPT_TARGETS = {
    'imager': [
        # `enrich=True` : le prompt positif est « upsamplé » si l'enrichissement est activé
        # (`prompt_enrichment.enrichment_enabled` : préférence de l'utilisateur, défaut vrai, sous le
        # kill switch `settings.WAMA_PROMPT_ENRICH`, défaut ON). PAS le négatif (liste de choses à éviter,
        # l'étoffer n'aurait pas de sens).
        # `model` : nomme le modèle Django porteur du prompt → le branchement de l'enrichissement
        # À L'INGESTION en est DÉDUIT ([[prompt_ingest]]). Aucune app n'écrit de récepteur ni de
        # tâche Celery ; il suffit que le modèle hérite du mixin `PromptScoped`.
        {'field': 'prompt',          'kind': 'generative', 'model_field': 'model',
         'source': 'imager', 'default_model_type': 'diffusion', 'enrich': True,
         'model': 'imager.ImageGeneration', 'style_field': 'style',
         'first_frame': {'field': 'reference_image',
                         'when': {'field': 'generation_mode', 'equals': 'img2vid'}},
         'domain_field': 'output_type'},   # image|video → skill imager-image / imager-video
        {'field': 'negative_prompt', 'kind': 'generative', 'model_field': 'model',
         'source': 'imager', 'default_model_type': 'diffusion'},
    ],
    'anonymizer': [
        # `enrich: True` AJOUTÉ le 2026-09-23 — sans lui le skill `anonymizer-detection` était
        # résolu mais jamais appliqué, et SAM3 recevait la phrase de l'utilisateur telle quelle
        # (« Detect faces and license plates. » → 0 masque, image inchangée, aucune erreur).
        # Le hook « concept » de la pipeline (`prompt_pipeline`, Hook A bis) transforme la
        # phrase en LISTE de concepts, que `SAM3Processor` segmente un par un.
        # `when` : le prompt ne sert qu'en mode DESCRIPTION (`app_modes`, `mode_param`) — il
        # suivait le booléen `use_sam3` jusqu'au 2026-09-27.
        # `vocabulary` (2026-11-24, `ROADMAP §17quater` A.5, décision de Fabien : « les classes à
        # flouter pour l'anonymisation sont souvent les mêmes » — chips PRÉ-COCHÉES) : les cibles
        # que l'app PROPOSE d'office, chacune avec le concept qu'elle désigne. Une seule
        # déclaration, lue par : le défaut de la description (`default_prompt`, les termes
        # `default`), la palette sous le champ (`keywords_palette` → mots-clés système semés dans
        # la médiathèque, `seed_prompt_keywords`), et la COMPRÉHENSION — un terme déclaré se
        # comprend sans LLM (`_vocabulary_split`) : un LLM injoignable ne fait plus perdre les
        # visages d'une description par défaut. Le concile (2026-11-19) : logos, textes incrustés
        # et écrans doivent être proposés d'office.
        {'field': 'sam3_prompt', 'kind': 'concept',
         'when': {'field': 'target_mode', 'equals': 'description'},
         'domain': 'detection', 'enrich': True,
         'vocabulary': {
             'keyword_domain': 'anonymization', 'category': 'target',
             'terms': (
                 {'text': 'visages', 'concept': 'face', 'default': True},
                 {'text': "plaques d'immatriculation", 'concept': 'license plate', 'default': True},
                 {'text': 'textes', 'concept': 'text', 'default': True},
                 {'text': 'logos', 'concept': 'logo', 'default': True},
                 {'text': 'écrans', 'concept': 'screen', 'default': True},
                 {'text': 'tatouages', 'concept': 'tattoo'},
                 {'text': 'badges', 'concept': 'badge'},
                 {'text': 'documents', 'concept': 'document'},
                 {'text': 'personnes', 'concept': 'person'},
             )},
         # Un sens par exemple : le rang et l'appartenance, la couleur, la couleur du possesseur, le
         # plan, la taille relative, la taille absolue — chacun compris 4 fois sur 4 le 2026-12-02.
         # ⏳ Ce qui ne l'est PAS encore (la couleur d'un objet posé sur un autre, « les plaques du fond »)
         # est mesuré au `ROADMAP §17quater` ; une phrase y entre quand elle est comprise.
         'examples': (
             {'text': 'le visage de la personne la plus proche', 'understood': 'nearest face of person'},
             {'text': 'la voiture rouge', 'understood': 'red car'},
             {'text': 'le visage de la personne habillée en rouge', 'understood': 'face of red person'},
             {'text': "les visages à l'arrière-plan", 'understood': 'face in the background'},
             {'text': 'la plus grande voiture', 'understood': 'largest car'},
             {'text': 'les petits visages', 'understood': 'small face'},
             # L'EXCEPTION (2026-12-03) : 35 fois sur 36, neuf phrases, quatre passages.
             {'text': 'tous les visages sauf celui du premier plan',
              'understood': 'face except face in the foreground'},
             {'text': 'les voitures sauf la rouge', 'understood': 'car except red car'},
             {'text': 'toutes les personnes à part la plus proche', 'understood': 'person except nearest person'},
         )},
    ],
    'cam_analyzer': [
        # Prompts de marquages SAM3 : LISTE de {label, prompt}. Enrichis en « concept »
        # anglophone (skill cam_analyzer-transport) — l'itération sur la liste est faite
        # dans la tâche (`analyze_sam3_only_task`) via enrich_on_demand ; `list_item_field`
        # documente la structure pour un futur hook générique.
        # `when` : le champ RÉEL du modèle (2026-09-27) — la déclaration citait `use_sam3`, que
        # `Session` n'a jamais eu ; `_when_ok` l'aurait donc toujours lu faux.
        {'field': 'sam3_markings_prompts', 'kind': 'concept', 'when': 'sam3_markings_enabled',
         'domain': 'transport', 'list_item_field': 'prompt'},
    ],
    'composer': [
        # MusicGen / AudioCraft : prompt texte décrivant la musique/SFX à générer, entraîné en
        # anglais → un prompt FR doit être traduit. default_model_type='music' mappe sur ['en']
        # ([[lang_routing]]) tant que les modèles composer ne sont pas catalogués avec leurs langues.
        # enrich activé 2026-07-08 : le blocage était les consignes visuelles uniques — levé par
        # le skill dédié `composer-music.md` ([[prompt_skills]]). Reste gaté par
        # `enrichment_enabled` (préférence de l'utilisateur sous le kill switch WAMA_PROMPT_ENRICH).
        # `model` (2026-10-04, la route de l'imager) : `ComposerGeneration` hérite de
        # `PromptScoped` — enrichi à l'ingestion, éditable à deux états, annulable.
        {'field': 'prompt', 'kind': 'generative', 'model_field': 'model',
         'source': 'composer', 'default_model_type': 'music', 'enrich': True,
         'model': 'composer.ComposerGeneration',
         'domain': 'music', 'lyrics': True},
    ],
    'studio': [
        # `studio.cut_out` : l'objet à découper, dit en clair → UN groupe nominal anglais (skill `studio-cutout`).
        {'field': 'subject', 'kind': 'concept', 'domain': 'cutout', 'enrich': True},
    ],
    'assistant': [
        # Le message chat = intention pour un LLM. Modèle résolu dynamiquement (pas un champ
        # d'instance) → passer `model_id=` à process_prompt_for. LLM assistant multilingue →
        # routing direct → AUCUNE traduction/chargement (résource-safe). Ne traduit que si le
        # modèle résolu déclare explicitement ne pas gérer la langue de l'utilisateur.
        {'field': 'message', 'kind': 'intent', 'model_field': None, 'source': 'ollama'},
    ],
    # describer : le prompt vision est interne (piloté par output_language), pas un champ texte user.
    # synthesizer : AUCUN target actif (décision §16.6). `text_content` = contenu à FAIRE DIRE
    #   (TTS) → ne JAMAIS traduire (on prononce ce que l'utilisateur a écrit). `scene_description`
    #   (conditionnement de scène Higgs Audio multi-speaker) = candidat 'concept' EN possible, mais
    #   non câblé tant que la langue d'entraînement Higgs n'est pas vérifiée (prudence).
    'synthesizer': [],
}


def prompt_targets(app: str) -> list:
    """Targets de prompt déclarés pour une app (liste, vide si aucune).

    Une app créée DE ZÉRO depuis un manifeste (bac à sable) n'est pas dans `PROMPT_TARGETS` : ses
    targets sont ceux de sa facette `prompts`, lus par `sandbox.born_declaration` (2026-10-01)."""
    if app in PROMPT_TARGETS:
        return PROMPT_TARGETS[app]
    from wama.common.sandbox import born_declaration   # module PUR — aucun cycle
    return list(((born_declaration(app, 'prompts') or {}).get('targets')) or [])


def _target(app: str, field: str):
    for t in prompt_targets(app):
        if t['field'] == field:
            return t
    return None


def prompt_vocabulary(app: str, field: str):
    """Les cibles que la déclaration du champ PROPOSE (`vocabulary`), ou None."""
    tgt = _target(app, field)
    return (tgt or {}).get('vocabulary') or None


def default_prompt(app: str, field: str) -> str:
    """La valeur par DÉFAUT du champ : ses termes déclarés `default`, dans l'ordre déclaré —
    une description que la palette montre pré-cochée (`WamaPromptChips` allume un mot présent)."""
    vocab = prompt_vocabulary(app, field) or {}
    return ', '.join(t['text'] for t in vocab.get('terms') or () if t.get('default'))


def keywords_palette(app: str, field: str):
    """`Param.keywords` du champ : la palette de mots-clés de SON domaine, seule (`only`)."""
    vocab = prompt_vocabulary(app, field)
    if not vocab:
        return None
    # La brique et sa feuille, chargées à la demande par `WamaParams` quand la page ne les a pas
    # (la règle des faces de la visionneuse : le serveur dit les scripts à charger).
    from django.templatetags.static import static
    return {'domain': vocab['keyword_domain'], 'only': True,
            'script': static('common/js/wama-prompt-chips.js'),
            'style': static('common/css/wama-prompt-chips.css')}


def _vocabulary_split(tgt, value):
    """(concepts compris par la déclaration, reste à comprendre) d'une valeur : chaque partie
    (`detection_base.prompt_concepts`, LA règle de découpage) égale à un terme déclaré — sans
    casse — donne son concept ; le reste garde son texte, dans l'ordre."""
    vocab = (tgt or {}).get('vocabulary')
    if not vocab or not value or not str(value).strip():
        return [], value
    from wama.common.backends.detection_base import prompt_concepts
    by_text = {t['text'].casefold(): t['concept'] for t in vocab.get('terms') or ()}
    known, rest = [], []
    for part in prompt_concepts(str(value)):
        concept = by_text.get(part.casefold())
        (known.append(concept) if concept else rest.append(part))
    return known, ', '.join(rest)


def vocabulary_concepts(app: str, field: str, value):
    """`_vocabulary_split` du champ d'une app : (concepts compris par sa déclaration, reste)."""
    return _vocabulary_split(_target(app, field), value)


def _resolve_model(app: str, instance, tgt, model_id=None):
    """
    Capacités + type + contrat de prompt du modèle cible (AIModel) pour ce target,
    ou (None, default_type, None).

    `model_id` (optionnel) court-circuite la lecture du `model_field` de l'instance : utile quand
    le modèle est résolu dynamiquement (ex. assistant : modèle Ollama choisi à l'exécution).

    Le CONTRAT (`prompt_contract`, déclaré par le manifeste du modèle) rejoint les capacités
    (2026-08-26) : même lecture, même modèle cible — le skill d'app porte la méthode
    d'enrichissement, le modèle porte son contrat de sortie (prompt_skills/README.md).
    """
    mid = model_id
    if mid is None:
        mfield = tgt.get('model_field')
        if not mfield or instance is None:
            return None, tgt.get('default_model_type'), None
        mid = getattr(instance, mfield, None)
    if not mid:
        return None, tgt.get('default_model_type'), None
    try:
        from wama.common.utils.model_keys import catalog_key
        from wama.model_manager.models import AIModel
        source = tgt.get('source', app)
        # `catalog_key` (brique `model_keys`, ralliée le 2026-10-01) : une valeur déjà CLÉ
        # (`ollama:qwen3.8:latest`, l'imager depuis F4b) est rendue telle quelle, un identifiant nu
        # reçoit `source`. Le `f"{source}:{mid}"` d'avant fabriquait `imager:imager:…` sur une clé.
        m = AIModel.objects.filter(model_key=catalog_key(str(mid), source)).first()
        return ((m.capabilities if m else None),
                (m.model_type if m else tgt.get('default_model_type')),
                (m.prompt_contract or None) if m else None)
    except Exception:
        return None, tgt.get('default_model_type'), None


def process_prompt_for(app: str, field: str, value, instance=None, user=None, console=None,
                       model_id=None, enrich=None, glossary=None, full=False, translator=None):
    """
    Traite UN prompt d'une app selon sa déclaration `PROMPT_TARGETS` (KIND + modèle cible).
    L'app passe la VALEUR résolue (gère ses propres fallbacks) ; le KIND vient de la déclaration.
    `model_id` : id de modèle explicite (apps sans instance Django, ex. assistant).

    `enrich`   : force/inhibe l'enrichissement en surchargeant la déclaration. `None` = suivre
                 `PROMPT_TARGETS`. Passer `False` depuis une tâche dont le prompt a DÉJÀ été
                 enrichi à l'ingestion (cf. [[prompt_enrichment]]) évite une seconde passe LLM.
    `glossary` : termes à préserver verbatim (mots-clés cliqués par l'utilisateur).
    `full`     : retourner le dict complet de la pipeline (`prompt`, `original`, `enriched`,
                 `translated`, `routing`, `reason`) au lieu du seul prompt traité — nécessaire
                 pour PERSISTER la trace et pouvoir montrer/annuler côté UI.
    `translator` : le traducteur de l'appelant (`prompt_pipeline.process_prompt`) — le select de
                 la card, tiré par le process « Consigne » (`instruction_process`) ; None = le
                 tirage du service pour le compte.

    Fail-safe : retourne `value` inchangé si pas de target / valeur vide / erreur (et, si
    `full`, un dict de même forme marquant l'absence de traitement).
    """
    tgt = _target(app, field)
    empty = not value or not str(value).strip()
    # Une consigne VIDE n'arrête pas une cible qui a une référence JOINTE (2026-10-01 : la
    # référence de mise en page du Writer — « fais comme ce document » se dit sans un mot).
    references = _resolve_reference_files(instance, tgt) if tgt is not None else None
    if tgt is None or (empty and not references):
        if full:
            return {'prompt': value, 'original': value, 'translated': False, 'enriched': False,
                    'reference_context': False, 'routing': None, 'reason': 'no-target'}
        return value
    from .prompt_pipeline import process_prompt
    caps, mtype, contract = _resolve_model(app, instance, tgt, model_id=model_id)
    domain = _domain_for(instance, tgt)
    original, (value, lyrics) = value, _spared_lyrics(tgt, value)
    # Les termes que la cible DÉCLARE (`vocabulary`) sont compris par la déclaration ; seul le
    # reste part à la pipeline — et une description faite des seuls termes proposés ne coûte
    # aucun appel au LLM (ni ne dépend de lui).
    known, value = _vocabulary_split(tgt, value)
    if known and not (value or '').strip():
        res = {'prompt': ', '.join(known), 'original': original, 'translated': False,
               'enriched': True, 'reference_context': False, 'routing': None,
               'reason': 'vocabulary'}
        if console:
            console(f"🎯 Concepts de détection : « {res['prompt']} » (termes proposés, compris "
                    f"sans LLM).")
        return res if full else res['prompt']
    style, missing = _style_for(instance, tgt, user)
    if missing and console:
        console(f"⚠ Le style « {missing} » n'existe plus : la consigne part sans lui.")
    res = process_prompt(value or '', kind=tgt.get('kind', 'text'), style=style,
                         model_capabilities=caps, model_type=mtype,
                         enrich=tgt.get('enrich', False) if enrich is None else enrich,
                         reference_files=references,
                         context_files=_resolve_reference_files(instance, tgt, context=True),
                         reference_reading=tgt.get('reference_reading', 'content'),
                         user=user, console=console, glossary=glossary,
                         app=app, domain=domain, prompt_contract=contract,
                         translator=translator, first_frame=_first_frame(instance, tgt))
    if missing:
        res = dict(res, style_missing=missing)
    if lyrics:
        res = _rejoin_lyrics(res, original, lyrics, user, console)
    if known:
        res = dict(res, original=original,
                   prompt=', '.join(known + [str(res.get('prompt') or '').strip()]).strip(', '),
                   enriched=True)
    return res if full else res['prompt']


def prompt_item(app, field, pk, user):
    """L'élément `pk` qui porte ce champ-prompt (le `model` déclaré de la cible), si `user` peut le
    modifier ; sinon None."""
    label = (_target(app, field) or {}).get('model')
    if not label or not str(pk or '').isdigit():
        return None
    from django.apps import apps as django_apps
    from .scoping import can_edit
    item = django_apps.get_model(label).objects.filter(pk=int(pk)).first()
    return item if item is not None and can_edit(user, item) else None


def _first_frame(instance, tgt, keep_alive: str = '0'):
    """La LECTURE de l'image dont part cet élément (`first_frame` déclaré, sa condition tenue) — une
    fonction que l'enrichissement appelle s'il a lieu, '' quand l'image manque encore (une adresse
    téléchargée au lancement) ou n'a pas pu être lue. None : l'élément ne part d'aucune image."""
    spec = (tgt or {}).get('first_frame')
    if not spec or instance is None or not _when_ok(instance, spec):
        return None

    def read() -> str:
        from .reference_comprehension import describe_first_frame
        image = getattr(instance, spec['field'], None)
        return describe_first_frame(image.path, keep_alive=keep_alive) if image else ''
    return read


def _style_for(instance, tgt, user=None) -> tuple:
    """(style choisi sur l'élément, nom d'un style qui n'existe plus) pour une cible qui déclare
    `style_field` ; `(None, '')` sans élément ni choix. Le style est celui du compte de l'élément."""
    name = str(getattr(instance, (tgt or {}).get('style_field') or '', '') or '').strip()
    if not name:
        return None, ''
    from .prompt_skills import load_style
    style = load_style(name, user or getattr(instance, 'user', None))
    return (style, '') if style else (None, name)


def _spared_lyrics(tgt, value):
    """(description, paroles) d'une cible qui déclare `lyrics` ; sinon (valeur, '')."""
    if not tgt or not tgt.get('lyrics') or not value:
        return value, ''
    from wama.common.backends.music_generation_base import tagged_lyrics
    caption, lyrics = tagged_lyrics(str(value))
    return (caption, lyrics) if lyrics else (value, '')


def _with_lyrics(head, lyrics):
    head = str(head or '').strip()
    return f"{head}\n\n{lyrics}" if head else lyrics


def _rejoin_lyrics(res, original, lyrics, user, console):
    """Les paroles reviennent INTACTES après la description traitée — et on prévient quand le
    modèle ne déclare pas la langue dans laquelle elles SONT : celle que dit `text_language`
    (2026-10-05) ; si elle n'est pas sûre, celle du profil, supposée comme pour la description.
    ⚠ Le 2026-10-04 on n'a supposé que le profil, en écrivant « aucune détection de langue du
    texte n'existe dans WAMA » — faux : un relevé par motif borné à `common/`, qui ne voyait pas
    l'heuristique (morte) du describer ni `langid`, déjà installé."""
    res = dict(res)
    res['prompt'] = _with_lyrics(res.get('prompt'), lyrics)
    res['original'] = original
    res['lyrics_spared'] = True
    if not console:
        return res
    from .text_language import detect_text_language
    routing = res.get('routing') or {}
    model_langs = [l for l in (routing.get('model_languages') or [])]
    named = ', '.join(l for l in model_langs if l != '*')
    sung = detect_text_language(lyrics)
    if sung and model_langs and '*' not in model_langs and sung not in model_langs:
        console(f"🎤 Paroles en « {sung} », gardées telles quelles (jamais traduites) : ce modèle "
                f"ne déclare pas cette langue ({named}), il risque de mal les chanter.")
    elif not sung and routing.get('input_translate'):
        from .prompt_pipeline import _user_lang
        console(f"🎤 Paroles gardées telles quelles (jamais traduites). Si elles sont en "
                f"« {_user_lang(user)} », ce modèle ne déclare pas cette langue"
                f"{f' ({named})' if named else ''} : il risque de mal les chanter.")
    else:
        console("🎤 Paroles gardées telles quelles : seule la description est traitée.")
    return res


def enrich_prompt_value(app, field, value, instance=None, **kwargs):
    """`enrich_on_demand` sur une valeur de champ-prompt, en suivant la DÉCLARATION de la cible :
    des paroles balisées (`lyrics`) sont tenues hors du LLM et recollées telles quelles. Le ✨ et
    l'ingestion passent ici — mêmes règles que la pipeline du lancement. Lève `RuntimeError`
    comme `enrich_on_demand`. `instance` : l'élément, quand il existe — l'image dont il part est lue."""
    from .prompt_enrichment import KEEP_ALIVE_INGEST, enrich_on_demand
    tgt = _target(app, field)
    first_frame = _first_frame(instance, tgt, keep_alive=KEEP_ALIVE_INGEST)
    if first_frame:
        kwargs['first_frame'] = first_frame
    if tgt and tgt.get('kind') == 'concept':
        # Une cible de CONCEPTS (2026-11-24 : la description de l'anonymizer) se COMPREND, elle ne
        # s'étoffe pas : la même pipeline qu'au lancement (traduction en anglais, puis concepts
        # par le skill déclaré — `prompt_pipeline`, Hook A bis), jamais l'enrichissement génératif,
        # qui refuse un résultat plus court et rendait « indisponible ».
        res = process_prompt_for(app, field, value, user=kwargs.get('user'), enrich=True,
                                 full=True)
        understood = str(res.get('prompt') or '').strip()
        if not understood or understood == str(value or '').strip():
            raise RuntimeError("Rien n'a pu être compris de cette description (LLM injoignable "
                               "ou réponse vide).")
        return understood
    caption, lyrics = _spared_lyrics(tgt, value)
    if not lyrics:
        return enrich_on_demand(value, app=app, **kwargs)
    if not str(caption or '').strip():
        raise RuntimeError("Rien à enrichir : le prompt ne porte que des paroles — décrivez le "
                           "style avant elles (les paroles ne sont jamais réécrites).")
    return _with_lyrics(enrich_on_demand(caption, app=app, **kwargs), lyrics)


def lyrics_language(model_key, user) -> str:
    """La langue des paroles à ÉCRIRE : celle du profil si le modèle la chante, sinon l'anglais
    s'il le chante, sinon sa première langue déclarée. Sous « auto » (aucun modèle désigné), celle
    du profil. Remontée du composer le 2026-11-08 : le bouton « Écrire les paroles » (commun) et
    l'étape du pipeline posent la même question — catalogue et profil, rien de propre à une app."""
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.lang_routing import model_languages, pivot_language
    from wama.common.utils.prompt_pipeline import _user_lang
    mine = _user_lang(user)
    if not model_key or is_auto(model_key):
        return mine
    caps, mtype = None, None
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).only('capabilities', 'model_type').first()
        if row:
            caps, mtype = row.capabilities, row.model_type
    except Exception:
        pass
    langs = model_languages(caps, mtype)
    if '*' in langs or mine in langs:
        return mine
    return pivot_language(langs)


def lyrics_llm(app, *, item=None, ctx=None, user=None, requested=None) -> tuple:
    """`(nom, fournisseur)` du modèle de langage qui ÉCRIT les paroles pour `app` : le select
    `llm_model` de l'app quand elle en déclare un (`ROUTE §10.6` 5.5 B, 2026-12-15 — le composer) —
    dans un process (`ctx`), la clé du lancement, demandée à la route ; hors process (le bouton), le
    tirage pour `user` — sinon `(None, None)` : le réglage du serveur (`WAMA_PROMPT_ENRICH_MODEL`),
    celui de l'enrichissement des prompts. Dans un process, une attente d'installation remonte."""
    from .auto_model import named_catalog_field
    if not named_catalog_field(app, 'llm_model'):
        return None, None
    from .llm_utils import card_llm_choice
    _key, model, provider = card_llm_choice(item, app_id=app, ctx=ctx, user=user,
                                            requested=requested)
    return (model or None), provider


#: `write_lyrics_for` sans modèle tiré par son appelant : il le tire lui-même (le bouton ✍️). Distinct
#: de `None`, que la glu passe quand son tirage ne rend rien (le réglage du serveur) — jamais un
#: second tirage hors du lancement (relecture du 2026-12-15).
_DRAW = object()


def write_lyrics_for(app, field, description, *, language='en', timeout=90, user=None,
                     duration=None, model=_DRAW, provider=None, llm=None):
    """Les PAROLES d'une chanson décrite par `description`, balisées (`[Verse]`, `[Chorus]`…), ou
    '' — le SEUL lieu où un LLM écrit des paroles, et seulement quand on les DEMANDE (réglage de
    voix « Chanson » sans paroles fournies, composer, 2026-10-04). Skill `<app>-lyrics` (celui de
    `user` d'abord) ; une cible qui ne déclare pas `lyrics` n'en reçoit jamais. Ne lève jamais.

    `duration` (secondes, 2026-11-08, décision de Fabien : les paroles sont relatives à la
    structure et à la DURÉE de la chanson) : la longueur visée est dite au LLM — le nombre de
    sections et de vers tient alors dans le morceau. Deux appelants, une fonction : le bouton
    « Écrire les paroles » du réglage (`api_write_lyrics`) et l'étape `write_lyrics` du composer.

    `model`, `provider` : le modèle de langage que la glu a tiré (`lyrics_llm`, avec son contexte),
    `None` pour le réglage du serveur ; omis, celui de l'app pour `user` (le bouton), dont `llm` est la
    valeur du select au volet (`Param.write_from['llm']`)."""
    tgt = _target(app, field)
    if not tgt or not tgt.get('lyrics'):
        return ''
    try:
        from wama.common.backends.music_generation_base import tagged_lyrics
        from .prompt_enrichment import enrich_generative
        from .prompt_skills import resolve_skill
        name, text = resolve_skill(app=app, domain='lyrics', kind=None, user=user)
        if not text:
            return ''
        brief = str(description or '').strip() or 'A song.'
        if duration:
            from wama.common.utils.media_probe import format_duration
            brief += (f"\n\nLength of the song: about {format_duration(float(duration))} "
                      f"(minutes:seconds) — write as many sections and lines as fit in it, no more.")
        if model is _DRAW:
            model, provider = lyrics_llm(app, user=user, requested=llm)
        out = enrich_generative(brief, language=language, skill_name=name, skill_text=text,
                                timeout=timeout, allow_shorter=True, model=model,
                                provider=provider or 'ollama')
        _caption, lyrics = tagged_lyrics(out if out != brief else '')
        return lyrics
    except Exception as exc:
        logger.debug(f"[app_metadata] paroles {app}.{field} non écrites ({exc})")
        return ''


def _contract_decided_at_launch(model_value) -> bool:
    """Un « auto » borné à une tâche dont un candidat déclare un CONTRAT de prompt : le modèle —
    donc la forme attendue de l'enrichi — n'est connu qu'au tirage. Enrichir à l'ingestion sans
    contrat produirait la forme d'un AUTRE modèle (2026-10-04 : 32 mots de MusicGen pour YuE2)."""
    from wama.common.utils.model_keys import auto_task
    task = auto_task(model_value)
    if not task:
        return False
    try:
        from wama.model_manager.models import AIModel
        return (AIModel.objects.filter(capabilities__task=task)
                .exclude(prompt_contract__isnull=True).exclude(prompt_contract='').exists())
    except Exception:
        return False


def _domain_for(instance, tgt):
    """Domaine média du target (`domain` statique, sinon `domain_field` lu sur l'instance)."""
    if tgt.get('domain'):
        return tgt['domain']
    if tgt.get('domain_field') and instance is not None:
        return getattr(instance, tgt['domain_field'], None)
    return None


def _when_ok(instance, tgt):
    """Clause `when` déclarée : un champ booléen de l'instance, ou une condition `show_if`
    (MÊME grammaire que le schéma, évaluée par la MÊME fonction)."""
    cond = tgt.get('when')
    if not cond:
        return True
    if instance is None:
        return False
    if isinstance(cond, dict):
        from wama.common.utils.param_schema import _show_if_met, condition_fields
        return _show_if_met(cond, {name: getattr(instance, name, None)
                                   for name in condition_fields(cond)})
    return bool(getattr(instance, cond, False))


# ── Persistance du prompt traité (traçabilité + retour arrière) ────────────────────────────
# Convention métadonnée-driven, opt-in par modèle : une app qui déclare un champ-prompt et
# ajoute `<field>_processed` (+ `prompt_trace`) hérite de la mécanique ; un modèle non migré
# n'est jamais touché (comportement d'avant strictement conservé).
PROCESSED_SUFFIX = '_processed'
TRACE_FIELD = 'prompt_trace'


def apply_prompt_state(instance, field, value, state):
    """
    Écrit une édition de prompt DANS LE BON CHAMP, selon l'état à deux faces de l'UI.

    Contrat unique pour toutes les apps (avant : réimplémenté dans chaque vue de sauvegarde) —
    cf. [[wama-prompt-enrich]] et WAMA_LLM.md :
    - `state == 'processed'` : l'utilisateur édite l'ENRICHI → n'écrase surtout pas son original ;
    - sinon : il a repris ou modifié SON prompt → l'enrichi devient périmé et est **vidé**.

    C'est le piège des deux champs éditables : ici l'invalidation est explicite au lieu d'être
    silencieuse. Retourne la liste des attributs modifiés (pour `update_fields`).
    """
    pfield = f"{field}{PROCESSED_SUFFIX}"
    if state == 'processed' and hasattr(instance, pfield):
        setattr(instance, pfield, value)
        return [pfield]
    setattr(instance, field, value)
    touched = [field]
    if hasattr(instance, pfield) and getattr(instance, pfield, ''):
        setattr(instance, pfield, '')
        touched.append(pfield)
    return touched


def detected_keywords(text, user=None, domain=None):
    """
    Mots-clés de la palette PRÉSENTS VERBATIM dans un prompt.

    Les chips ([[wama-prompt-chips]]) insèrent du TEXTE dans le champ : à l'ingestion, on n'a donc
    aucune liste de ce qui a été cliqué. On la RETROUVE en confrontant le prompt à la palette de
    l'utilisateur (+ le tronc commun, système). Dérivé plutôt que transmis : aucun handler de
    création à patcher (imager en a sept), et un mot-clé tapé à la main est protégé pareil.
    La palette se lit par sa brique (`media_library.keywords.palette_keywords`, 2026-10-27).

    Sert de glossaire d'enrichissement → ces termes sont préservés verbatim.
    """
    try:
        from wama.media_library.keywords import palette_keywords

        low = (text or '').lower()
        if not low:
            return []
        qs = palette_keywords(user, domain or '')
        return [k.text for k in qs.only('text') if k.text and k.text.lower() in low]
    except Exception:
        return []


def effective_prompt(instance, field):
    """
    Valeur à ENVOYER au modèle pour ce champ-prompt.

    `<field>_processed` (enrichi/traité, écrit à l'ingestion) prime sur `<field>` — qui reste
    CE QUE L'UTILISATEUR A TAPÉ et n'est jamais écrasé, seule façon de pouvoir y revenir.
    Modèle sans `_processed` → retourne `<field>` : comportement inchangé.
    """
    if instance is None:
        return None
    processed = getattr(instance, f"{field}{PROCESSED_SUFFIX}", None)
    if processed and str(processed).strip():
        return processed
    return getattr(instance, field, None)


def keep_processed_prompt(instance, field, result, source='launch') -> bool:
    """Garde ce que la pipeline a FAIT d'un prompt traité au LANCEMENT (`process_prompt_for(...,
    full=True)`) : `<field>_processed` et l'entrée de `prompt_trace`, comme l'ingestion
    (`enrich_instance_prompts`) — pour une cible que l'ingestion ne traite pas (un prompt de genre
    `concept` : la description de l'anonymizer, 2026-11-24, décision de Fabien : « ce que le système
    a compris doit être montré à l'utilisateur »). Le champ tapé n'est jamais touché ; rien n'est
    gardé quand la pipeline n'a rien changé, ni sur un modèle qui ne porte pas `<field>_processed`.
    Écrit par une mise à jour ciblée (une tâche ne réécrit pas le reste de la ligne)."""
    pfield = f"{field}{PROCESSED_SUFFIX}"
    if instance is None or not hasattr(instance, pfield) or not isinstance(result, dict):
        return False
    processed = str(result.get('prompt') or '').strip()
    original = str(result.get('original') or getattr(instance, field, '') or '').strip()
    if not processed or processed == original:
        return False
    trace = dict(getattr(instance, TRACE_FIELD, None) or {})
    trace[field] = {'enriched': bool(result.get('enriched')),
                    'translated': bool(result.get('translated')), 'source': source}
    values = {pfield: processed}
    if hasattr(instance, TRACE_FIELD):
        values[TRACE_FIELD] = trace
    type(instance).objects.filter(pk=instance.pk).update(**values)
    for name, value in values.items():
        setattr(instance, name, value)
    return True


def _still_waiting(instance, field, value) -> bool:
    """L'élément attend-il encore, avec la consigne qu'on vient d'étoffer ? Lire l'image de départ dure
    des dizaines de secondes : lancé entre-temps, il a gardé sa trace d'envoi, que l'ingestion écraserait
    avec un enrichi qui n'est pas parti ; récrit entre-temps, l'enrichi est celui d'un autre texte."""
    names = [field] + (['status'] if hasattr(instance, 'status') else [])
    now = type(instance).objects.filter(pk=instance.pk).values(*names).first()
    return bool(now) and now[field] == value and now.get('status', 'PENDING') in ('PENDING', '', None)


def enrich_instance_prompts(app, instance, user=None, glossary=None, source='ingest'):
    """
    Enrichit À L'INGESTION tous les champs-prompt que l'app DÉCLARE `enrich=True`.

    UN seul point d'entrée pour toutes les apps (la liste des champs vient de PROMPT_TARGETS) :
    pas de patch par app, pas de patch par handler de création. Écrit `<field>_processed` et une
    entrée dans `prompt_trace`, **sans jamais toucher `<field>`**.

    Pourquoi à l'ingestion et pas dans la tâche : (1) l'utilisateur VOIT et peut éditer/annuler
    ce qui partira, (2) la passe LLM ne recouvre plus le chargement du modèle de génération
    (~6,6 Go de LLM + le modèle de diffusion en même temps). La traduction, elle, reste dans la
    tâche : elle dépend du modèle cible, que l'utilisateur peut encore changer après l'ingestion.

    No-op si : kill switch/préférence OFF, champ vide, clause `when` fausse, `<field>_processed`
    déjà rempli (duplication de card, relance), ou modèle non migré. Fail-safe : toute erreur
    laisse l'instance intacte.

    Retourne la liste des champs effectivement enrichis.
    """
    from .prompt_enrichment import KEEP_ALIVE_INGEST, enrichment_enabled

    if instance is None or not enrichment_enabled(user):
        return []

    lang = getattr(getattr(user, 'profile', None), 'preferred_language', None) or 'en'
    trace = dict(getattr(instance, TRACE_FIELD, None) or {})
    done, updates = [], []

    for tgt in prompt_targets(app):
        field = tgt.get('field')
        pfield = f"{field}{PROCESSED_SUFFIX}"
        if not field or tgt.get('kind') != 'generative' or not tgt.get('enrich'):
            continue
        if not hasattr(instance, pfield):
            continue                                    # modèle non migré → on ne force rien
        if getattr(instance, pfield, None):
            continue                                    # déjà traité (duplication, relance)
        if not _when_ok(instance, tgt):
            continue
        value = getattr(instance, field, None)
        if not value or not str(value).strip():
            continue

        # Le CONTRAT du modèle visé (2026-10-04) : l'ingestion enrichissait sans lui, donc à la
        # forme du skill d'app — celle de MusicGen pour une card destinée à YuE2. Sous un « auto »
        # dont un candidat porte un contrat, le modèle n'est connu qu'au tirage : on laisse la
        # pipeline du LANCEMENT enrichir, avec le contrat du modèle tiré.
        mfield = tgt.get('model_field')
        if mfield and _contract_decided_at_launch(getattr(instance, mfield, None)):
            continue
        _caps, _mtype, contract = _resolve_model(app, instance, tgt)

        domain = _domain_for(instance, tgt)
        # Glossaire non fourni → on le DÉRIVE du prompt (cf. detected_keywords).
        gloss = list(glossary) if glossary else detected_keywords(value, user, domain)
        try:
            enriched = enrich_prompt_value(app, field, value, instance=instance, domain=domain,
                                           language=lang, glossary=gloss or None,
                                           keep_alive=KEEP_ALIVE_INGEST, contract=contract,
                                           user=user)
        except Exception as e:                           # LLM injoignable, timeout, réponse vide
            logger.debug(f"[app_metadata] enrichissement {app}.{field} ignoré ({e})")
            continue
        if not enriched or enriched == value:
            continue

        if source == 'ingest' and not _still_waiting(instance, field, value):
            return []
        setattr(instance, pfield, enriched)
        updates.append(pfield)
        trace[field] = {'enriched': True, 'source': source, 'language': lang,
                        'keywords': gloss}
        # Mots-clés conservés comme DONNÉE : ils survivent à un retour au prompt d'origine et
        # resservent de glossaire à un ré-enrichissement.
        if gloss and hasattr(instance, 'prompt_keywords') and not instance.prompt_keywords:
            instance.prompt_keywords = gloss
            updates.append('prompt_keywords')
        done.append(field)

    if updates:
        if hasattr(instance, TRACE_FIELD):
            setattr(instance, TRACE_FIELD, trace)
            updates.append(TRACE_FIELD)
        instance.save(update_fields=updates)
    return done


def _resolve_reference_files(instance, tgt, context=False):
    """Chemin(s) du/des fichier(s) de référence déclaré(s) par `reference_field`, ou None.

    `reference_field` nomme un FileField/ImageField (→ .path), une liste de fichiers, ou un PORT
    (`port_fields.port_files` : sa colonne, ou tous ses rangs dans la table commune des entrées) —
    ou plusieurs de ces noms, lus dans l'ordre déclaré. `context` : les seuls ports de CONTEXTE
    (`app_registry.is_context_token`) ; sans lui, tous les autres — deux rôles, deux règles d'emploi.
    """
    rfield = tgt.get('reference_field')
    if not rfield or instance is None:
        return None
    from wama.common.app_registry import is_context_token
    from .app_modes import INPUT_TYPES
    from .port_fields import port_files
    items = []
    for name in ([rfield] if isinstance(rfield, str) else rfield):
        if bool(is_context_token(name)) != context:
            continue
        val = getattr(instance, name, None)
        if not val and name in INPUT_TYPES and getattr(instance, '_meta', None) is not None:
            val = port_files(instance, name)
        items += list(val) if isinstance(val, (list, tuple)) else ([val] if val else [])
    paths = []
    for it in items:
        # FileField/ImageField → .path (si un fichier est réellement associé), sinon str
        p = getattr(it, 'path', None)
        try:
            if p is None and it:
                p = str(it)
        except Exception:
            p = None
        if p:
            paths.append(p)
    return paths or None
