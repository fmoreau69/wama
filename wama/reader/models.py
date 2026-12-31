from django.db import models
from wama.common.models import (KeptOutputsMixin, ProcessingTimeMixin, ScopedVisibility,
                                ScopedManager, JOB_STATUS_CHOICES, JOB_PENDING)
from django.contrib.auth.models import User
from wama.common.utils.media_paths import upload_to_user_input, upload_to_user_output

#: Longueur d'un titre lu sur une partition (`ReadingItem.score_title`).
SCORE_TITLE_MAX = 200


class ReadingItem(KeptOutputsMixin, ProcessingTimeMixin, ScopedVisibility):
    # `KeptOutputsMixin` (2026-11-08) : les versions de la PARTITION lue se gardent, comme celles
    # du composer (`revisions.keep_outputs`, `apps.py`) — la page « Éditer la partition » les reprend.
    # Partage F7 : lectures via visible_to()/visible_or_404, mutations par user.
    objects = ScopedManager()


    #: Vocabulaire COMMUN (wama.common.models) — plus de copie par app.
    #: ⚠ Le reader déclarait les mêmes valeurs sous une AUTRE FORME (`models.TextChoices`).
    #: Elle avait échappé au portage des 12 autres, qui cherchait `STATUS_CHOICES = [...]` :
    #: une même information sous deux formes se retrouve à un seul endroit sur deux, et c'est
    #: celui qu'on oublie qui dérive. Un seul usage externe existait (`default=`), d'où un
    #: portage sans risque.
    STATUS_CHOICES = JOB_STATUS_CHOICES

    # La LISTE des moteurs ne vit plus ici depuis la route F4b ⑤ (2026-10-07) : elle vient du
    # catalogue, par tâche (`utils/model_config.OCR_SPEC`) — l'énumération `Backend` figeait
    # trois moteurs, dont un doublon de la ligne Ollama de GLM-OCR.

    # Le TYPE des pages (2026-12-06, décision de Fabien : la sélection automatique prend le lecteur
    # qui lit le mieux ce type) — un indice pour le moteur, ET la famille sur laquelle le tirage
    # « auto » classe (`params.py`, `options_resolution.benchmark_family`). « Auto » : un petit
    # modèle de vision regarde les pages au lancement (`common/services/page_kind.py`). Les valeurs
    # sont les familles des bancs de lecture (`families` de leur référence) : un type sans mesure
    # laisse le tirage classer sur la mesure entière.
    class Mode(models.TextChoices):
        AUTO        = 'auto',        'Auto'
        PRINTED     = 'printed',     'Imprimé / Typographié'
        HANDWRITTEN = 'handwritten', 'Manuscrit'
        FORM        = 'form',        'Formulaire'
        TABLE       = 'table',       'Tableaux'
        CHART       = 'chart',       'Graphiques / schémas'
        SMALL_TEXT  = 'small_text',  'Petit texte dense'

    # Ingest déclaratif commun (source_ingest.ensure_local_input) : résout source_url
    # → input_file local en tête de tâche (avant : source_url était persisté mais JAMAIS
    # téléchargé — items d'un batch d'URLs sans entrée, bug identifié 2026-07-25).
    WAMA_INGEST = {
        'source': 'source_url', 'target': 'input_file', 'mode': 'smart',
        'name_field': 'original_filename', 'derive': 'wama.reader.tasks._ingested_pages',
    }

    user          = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reading_items')
    input_file    = models.FileField(max_length=500, upload_to=upload_to_user_input('reader'), blank=True, null=True)
    original_filename = models.CharField(max_length=255, blank=True, default='')
    source_url    = models.CharField(max_length=2000, blank=True, default='',
                                     help_text='URL ou chemin à télécharger si input_file est vide')

    # Options
    # Clé de CATALOGUE du moteur OCR (`reader:olmocr`, `ollama:glm-ocr:latest`) ou « auto » —
    # migration 0012 ; un identifiant d'avant est normalisé par `save`.
    backend       = models.CharField(max_length=128, default='auto')
    # Curseur rapide/qualité de la CARD (2026-12-10, demande de Fabien : réglé au volet d'une card ou
    # d'un lot, il était perdu au rechargement — le volet l'envoyait à la card, qui n'avait pas de
    # colonne pour le garder). Vide = le réglage d'app de l'utilisateur, puis équilibré
    # (`auto_model.quality_intent_of`) ; comme les huit autres apps qui tirent « auto ».
    quality_intent = models.IntegerField(null=True, blank=True,
                                         help_text="Curseur rapide/qualité 0-100 du tirage auto")
    mode          = models.CharField(max_length=16, choices=Mode.choices, default=Mode.AUTO)
    # `output_format` (txt/markdown) RETIRÉ le 2026-10-28 : posé avant la lecture, il n'était lu
    # par rien — le format se choisit au téléchargement (`export_formats`, REMOVAL_LEDGER).
    language      = models.CharField(max_length=16, blank=True, default='',
                                     help_text='Code langue (fr, en…) ou vide pour auto-détection')

    # Processing state
    task_id       = models.CharField(max_length=255, blank=True, default='')
    # max_length 16 -> 24 : `AWAITING_RESOURCES` fait 18 caracteres (Django l'a refuse net,
    # fields.E009 -- le framework a attrape ce que j'aurais pu manquer).
    status        = models.CharField(max_length=24, choices=STATUS_CHOICES, default=JOB_PENDING)
    progress      = models.IntegerField(default=0)
    page_count    = models.IntegerField(default=0, help_text='Nombre de pages (PDF)')

    # Result
    result_text   = models.TextField(blank=True, default='',
                                     help_text='Texte extrait nettoyé (natural_text si JSON)')
    raw_result    = models.TextField(blank=True, default='',
                                     help_text='Sortie brute du backend (JSON olmOCR, texte docTR…)')
    # Le modèle qui a RÉELLEMENT servi : sa clé de catalogue (2026-10-07 — la card en affiche le
    # libellé par `card_chips`), ou `fitz_direct` quand le texte natif du PDF a suffi.
    used_backend  = models.CharField(max_length=128, blank=True, default='')
    error_message = models.TextField(blank=True, default='')

    # LLM analysis — process OPTIONNEL `analyze` du pipeline (2026-10-13 ; il était « à la
    # demande », par une tâche à part que rien dans l'interface n'appelait).
    analysis      = models.TextField(blank=True, default='',
                                     help_text='Résumé/analyse LLM du texte extrait')

    # Le PIPELINE (2026-10-13, `function_specs.PIPELINE`) : les interrupteurs des deux process
    # optionnels et le modèle de langage qu'ils emploient (« auto » = le comportement d'avant).
    # `db_default` : le code en service avant le redémarrage insère sans ces colonnes (0013).
    format_markdown = models.BooleanField(default=True, db_default=True,
                                          help_text='Mise en forme Markdown du texte lu (LLM)')
    generate_analysis = models.BooleanField(default=False, db_default=False,
                                            help_text='Analyse LLM du texte lu (résumé, points clés)')
    llm_model     = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                     help_text="Clé de catalogue du modèle de langage, ou « auto ».")
    # Sa TEMPÉRATURE (2026-10-21, `temperature_param`) — null = celle du modèle.
    llm_temperature = models.FloatField(null=True, blank=True,
                                        help_text="Température du modèle de langage ; vide = celle du modèle.")
    # Sa GRAINE et son TOP P (2026-10-22, `seed_param` / `top_p_param`) — null = un tirage neuf,
    # celui du modèle.
    llm_seed = models.IntegerField(null=True, blank=True,
                                   help_text="Graine du modèle de langage ; vide = un tirage neuf.")
    llm_top_p = models.FloatField(null=True, blank=True,
                                  help_text="Top P du modèle de langage ; vide = celui du modèle.")

    # LA SECONDE LECTURE (2026-12-04) : la page relue par un autre modèle, qui ne voit pas la première ;
    # leurs désaccords deviennent des propositions sur le texte (process `second_read`). Son texte est
    # gardé à côté, jamais à la place. `db_default` : le code en service insère sans ces colonnes.
    second_reading = models.BooleanField(default=False, db_default=False,
                                         help_text='Relire la page avec un second modèle')
    second_model  = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                     help_text='Clé de catalogue du second lecteur, ou « auto ».')
    second_text   = models.TextField(blank=True, default='', db_default='',
                                     help_text='Texte de la seconde lecture')

    # LA PARTITION (2026-11-08, demande de Fabien : « l'utilisateur scanne une partition, la
    # partition est rendue typographiée et éditable »). La case ACTIVE le process optionnel
    # `read_score` à la place de la lecture du texte ; le fichier la PROPOSE (`Param.default_from`,
    # propriété `has_staves` : des portées sur la page), l'utilisateur la change. Son modèle est
    # celui du process (tâche `image-to-score`, « auto » = le tirage), patron de `parts_model` du
    # composer. `db_default` : le code en service avant le redémarrage insère sans ces colonnes.
    read_as_score = models.BooleanField(default=False, db_default=False,
                                        help_text='Lire la page comme une partition')
    score_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                   help_text="Clé de catalogue du modèle de lecture de partition, "
                                             "ou « auto ».")
    # Le modèle qui REDRESSE les pages avant toute lecture (2026-12-14, `ROUTE §10.6` 5.5) : un
    # sous-process tire son modèle par sa TÂCHE (`page-orientation`) — un menu s'il y en a
    # plusieurs, son nom sinon. « auto » = le tirage.
    orientation_model = models.CharField(max_length=200, blank=True, default='auto',
                                         db_default='auto',
                                         help_text="Clé de catalogue du modèle d'orientation de "
                                                   "page, ou « auto ».")
    # Ses SORTIES : la partition en ABC — la notation que la page d'édition et le composer lisent,
    # celle qu'on corrige — et le MusicXML du moteur, tel quel, pour l'échange (MuseScore…).
    score_file = models.FileField(max_length=500, upload_to=upload_to_user_output('reader'),
                                  blank=True, null=True)
    score_musicxml = models.FileField(max_length=500, upload_to=upload_to_user_output('reader'),
                                      blank=True, null=True)
    # Le TITRE et le NUMÉRO DE PAGE lus sur la partition (2026-11-08, demande de Fabien : « plusieurs
    # pages qui se suivent forment un lot, le titre est écrit en haut d'une des pages ») — ils
    # nomment la card et son lot (`read_title`, spec `content_title`).
    score_title = models.CharField(max_length=SCORE_TITLE_MAX, blank=True, default='', db_default='',
                                   help_text='Titre lu sur la partition')
    score_page = models.PositiveIntegerField(null=True, blank=True,
                                             help_text='Numéro de page lu sur la partition')

    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"ReadingItem {self.id} ({self.filename})"

    def save(self, *args, **kwargs):
        # Moteur = CLÉ DE CATALOGUE (route F4b ⑤, 2026-10-07), normalisée au point de passage de
        # tous les écrivains (volet, modales, lots, assistant, duplication) : un identifiant nu
        # (`olmocr`) est lu dans l'espace du reader, un identifiant RETIRÉ (`glm-ocr`) sous la
        # source qui sert désormais son modèle.
        from wama.common.utils.model_keys import catalog_key
        from wama.reader.utils.model_config import RETIRED_IDS
        value = (self.backend or '').strip()
        self.backend = catalog_key(RETIRED_IDS.get(value, value), 'reader')
        super().save(*args, **kwargs)

    @property
    def gear_data(self):
        """data-* du bouton ⚙ (reflet dans le volet inspecteur) — brique COMMUNE card_gear
        dérivée du schéma (le hand-written n'émettait QUE data-language sur 4 params, 18/08)."""
        from wama.common.utils.card_gear import gear_data
        from .params import PARAMS
        return gear_data(self, PARAMS)

    @property
    def read_title(self) -> str:
        """Le titre lu sur la page — tant qu'elle PORTE sa partition lue : relancée comme un texte,
        la card perd sa partition (`release_absent`), et le titre qui allait avec."""
        return self.score_title if getattr(self.score_file, 'name', '') else ''

    @property
    def read_page(self):
        """Le numéro de page lu sur la partition — même règle que `read_title`."""
        return self.score_page if getattr(self.score_file, 'name', '') else None

    @property
    def filename(self):
        if self.original_filename:
            return self.original_filename
        import os
        if self.input_file:
            return os.path.basename(self.input_file.name)
        if self.source_url:
            return self.source_url.split('/')[-1].split('\\')[-1] or self.source_url
        return ''


from wama.common.models import QueueOrderMixin, BatchMixin


class BatchReadingItem(BatchMixin, QueueOrderMixin, ScopedVisibility):
    # ScopedVisibility AUSSI sur le batch : la file est bâtie à partir des batchs.
    objects = ScopedManager()

    """Groupe de lectures OCR créé depuis un fichier batch."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='batch_readings')
    created_at = models.DateTimeField(auto_now_add=True)
    batch_file = models.FileField(
        max_length=500, upload_to=upload_to_user_input('reader'),
        blank=True, null=True,
    )
    total = models.IntegerField(default=0)

    class Meta:
        verbose_name = "Batch de lectures"
        verbose_name_plural = "Batchs de lectures"
        ordering = ['-created_at']

    def __str__(self):
        return f"Batch #{self.id} — {self.user.username} ({self.total} items)"


class BatchReadingItemLink(models.Model):
    """Lien entre BatchReadingItem et ReadingItem."""
    batch = models.ForeignKey(BatchReadingItem, on_delete=models.CASCADE, related_name='items')
    reading = models.OneToOneField(
        ReadingItem, on_delete=models.CASCADE,
        related_name='batch_item', null=True, blank=True,
    )
    row_index = models.IntegerField(default=0)

    class Meta:
        ordering = ['row_index']
