"""
Seed du TRONC COMMUN de mots-clés de prompt (PromptKeyword, owner=None : système, public) — bibliothèque curée,
inspirée des bonnes pratiques des meilleurs outils de génération (SDXL/Midjourney/Flux/Lexica).
Idempotent (get_or_create). Extensible : ajouter des entrées ici, ou via l'UI médiathèque (perso).
"""
from django.core.management.base import BaseCommand

# {catégorie: [mots-clés]} — tronc commun, système (owner=None).
TRUNK = {
    'quality': ['haute qualité', 'ultra-détaillé', 'photoréaliste', 'netteté élevée', '8k', 'HDR',
                'rendu professionnel'],
    'style':   ['cinématique', 'concept art', 'peinture à l\'huile', 'aquarelle', 'anime', 'pixel art',
                'photographie de studio', 'illustration', 'hyperréaliste', 'minimaliste'],
    'light':   ['golden hour', 'clair-obscur', 'lumière douce', 'contre-jour', 'néon', 'lumière dramatique',
                'éclairage cinématographique', 'heure bleue'],
    'mood':    ['sombre', 'éclatant', 'onirique', 'mélancolique', 'épique', 'chaleureux', 'futuriste',
                'nostalgique'],
    'camera':  ['bokeh', 'profondeur de champ', 'grand-angle', 'macro', 'objectif 35mm', 'objectif 85mm',
                'vue plongeante', 'gros plan'],
    'render':  ['film grain', 'rendu Octane', 'Unreal Engine', 'rétro 70s', 'noir et blanc', 'sépia',
                'style polaroid'],
    'domain':  ['scène routière', 'vue caméra embarquée', 'environnement urbain', 'intérieur de véhicule'],
}


def declared_vocabularies():
    """`[(domaine, catégorie, [textes])]` des cibles que les champs-prompts DÉCLARENT
    (`PROMPT_TARGETS[...]['vocabulary']`, 2026-11-24) — semées comme le tronc, chacune dans son
    domaine : la palette d'un seul domaine (`only`) les montre seules."""
    from wama.common.utils.app_metadata import PROMPT_TARGETS
    out = []
    for targets in PROMPT_TARGETS.values():
        for tgt in targets:
            vocab = tgt.get('vocabulary')
            if vocab:
                out.append((vocab['keyword_domain'], vocab['category'],
                            [t['text'] for t in vocab.get('terms') or ()]))
    return out


def seeded_rows():
    """`[(domaine, catégorie, [textes])]` de TOUT ce que le semis pose : le tronc (sans domaine) et
    les vocabulaires déclarés. Lu par la commande et par `keywords.in_repo` (ce qui vit dans le
    dépôt) — une seule composition (relecteur neuf, 2026-12-07)."""
    return [('', category, words) for category, words in TRUNK.items()] + declared_vocabularies()


class Command(BaseCommand):
    help = "Seed le tronc commun de mots-clés de prompt (PromptKeyword système, owner=None)."

    def handle(self, *args, **opts):
        from wama.media_library.models import PromptKeyword
        created = 0
        for domain, category, words in seeded_rows():
            for i, text in enumerate(words):
                _, was_created = PromptKeyword.objects.get_or_create(
                    owner=None, category=category, text=text,
                    # Un élément SYSTÈME est public (`catalogue_visible_q`, ROADMAP §29).
                    defaults={'order': i, 'visibility': PromptKeyword.VIS_PUBLIC,
                              'domain': domain},
                )
                created += int(was_created)
        total = PromptKeyword.objects.filter(owner__isnull=True).count()
        self.stdout.write(self.style.SUCCESS(
            f"Tronc commun : {created} mot(s)-clé(s) ajouté(s), {total} au total (système)."
        ))
