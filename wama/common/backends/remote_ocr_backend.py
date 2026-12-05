"""
OCR chez un fournisseur DISTANT — un modèle qui voit, d'une source LLM déclarée (2026-12-05).

POURQUOI (Fabien, 2026-12-05) : `albert:lightonocr-3-4b` était au catalogue, tâche `ocr`, et le
Reader ne le proposait ni ne le tirait — aucun backend du contrat OCR ne déclarait le moteur
`albert` (`PROSPECTION_PIPELINE`, session du 2026-10-11 : « l'OCR d'Albert n'a pas de backend »).
Même chose pour la seconde lecture : un modèle de langage distant qui voit (gemma-4 chez Albert,
Claude par l'API Anthropic) n'avait aucun backend pour lire une page.

LA LECTURE est celle d'Ollama (`glm_ocr_backend._ocr_image`) : consigne et taille d'image de la
FAMILLE du modèle quand elle en déclare, garde-fous de boucle, mise en Markdown — seul le
fournisseur change, par le client commun (`llm_utils.llm_chat`, qui joint l'image dans la forme
du fournisseur, compte les appels et attend sur la limite de débit). D'où une sous-classe par
source qui ne redit que son `ENGINE` : le patron d'`AlbertTranscriptionBackend` (« un autre
fournisseur qui le parle = une sous-classe qui redéclare `ENGINE` »). L'abonnement Claude Code
n'en a pas : son CLI ne reçoit pas d'image par cet appel.

CE QUE LE BACKEND NE DÉCIDE PAS : la clé et le droit d'appeler (garde commune `cloud_access`,
posés par `authorize`), ni ce que le profil laisse partir — une image ne se pseudonymise pas,
la page ne part que si le profil envoie « tel quel » à cet hébergement (`sends_as_is`).
"""
from wama.common.backends.glm_ocr_backend import GlmOcrBackend


class AlbertOcrBackend(GlmOcrBackend):
    """OCR chez Albert API (DINUM) — LightOnOCR, ou un modèle de langage d'Albert qui voit."""

    ENGINE = 'albert'
    SERVED_BY = ''
    name = 'albert_ocr'
    description = "OCR chez Albert (État) : la page quitte la machine, aucune VRAM locale."
    reader_label = 'OCR (Albert)'
    REQUIRED_PACKAGES = ['litellm']

    @classmethod
    def is_available(cls) -> bool:
        """Rien à sonder ici : la clé et le droit se vérifient à l'appel (`cloud_access`)."""
        return True


class IlaasOcrBackend(AlbertOcrBackend):
    """OCR chez ILaaS (ESR), par un modèle de langage qui voit."""

    ENGINE = 'ilaas'
    name = 'ilaas_ocr'
    description = "OCR chez ILaaS (ESR) : la page quitte la machine, aucune VRAM locale."
    reader_label = 'OCR (ILaaS)'


class OpenRouterOcrBackend(AlbertOcrBackend):
    """OCR par un modèle qui voit, routé par OpenRouter."""

    ENGINE = 'openrouter'
    name = 'openrouter_ocr'
    description = "OCR par OpenRouter (hébergeur tiers) : la page quitte la machine."
    reader_label = 'OCR (OpenRouter)'


class AnthropicOcrBackend(AlbertOcrBackend):
    """OCR par un modèle Claude, par l'API Anthropic (facturée à la requête)."""

    ENGINE = 'anthropic'
    name = 'anthropic_ocr'
    description = "OCR par Claude (API Anthropic, facturée) : la page quitte la machine."
    reader_label = 'OCR (Claude)'
