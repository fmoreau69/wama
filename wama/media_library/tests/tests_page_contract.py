"""La médiathèque est la page de liste COMMUNE (2026-12-30) : ses natures et ses autres listes sont un filtre de la barre,
son ajout la card commune, ses gestes ceux de toute tuile (`btn-group-actions`, lus par le menu commun).
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wama.media_library.natures import ASSET_NATURES


class MediaLibraryPageContractTest(TestCase):

    def test_every_declared_nature_and_every_other_list_is_a_choice_of_the_filter(self):
        """The natures were tabs, the three other lists panels of their own (until 2026-12-30)."""
        from wama.media_library.views import OTHER_LISTS
        self.client.force_login(get_user_model().objects.create_user('page_contract', password='x'))
        page = self.client.get(reverse('media_library:index'), {'tab': 'unused'}).content.decode('utf-8')
        choice = page.split('data-f-facette="type"', 1)[1].split('</select>', 1)[0]
        for key, label in {**{k: n.label for k, n in ASSET_NATURES.items()}, **OTHER_LISTS}.items():
            with self.subTest(shown=key):
                self.assertIn(f'<option value="{key}"', choice)
                self.assertIn(label, choice.replace('&#x27;', "'"))
        for key, nature in ASSET_NATURES.items():
            self.assertRegex(page, rf'fas {nature.icon} me-1"></i><b id="badge-{key}">')
        self.assertIn('<option value="unused" selected>', choice, 'an address opens its list')

    def test_the_page_adds_through_the_common_input_card(self):
        """La zone « Ajouter » propre est remplacée par la card d'entrée commune ; elle ne renvoie pas au « volet de
        droite », qui montre ici la fiche d'une tuile, pas des réglages."""
        user = get_user_model().objects.create_user('page_card', password='x')
        self.client.force_login(user)
        page = self.client.get(reverse('media_library:index')).content.decode('utf-8')
        self.assertIn('id="mlNewItem"', page)
        self.assertIn('id="mlDropZone"', page)
        self.assertNotIn('id="uploadZoneWrap"', page)
        self.assertNotIn('data-wama-panel-where', page)

    def test_every_tile_keeps_its_gestures_in_the_common_row(self):
        """Three kinds of tiles (a media, an unused file, a bank's result) : the row the common menu and panel read."""
        js = (Path(settings.BASE_DIR) / 'wama' / 'media_library' / 'static' / 'media_library'
              / 'js' / 'media-library.js').read_text(encoding='utf-8')
        self.assertEqual(3, js.count('class="wama-cat-card'))
        self.assertEqual(3, js.count('class="wama-cat-actions btn-group-actions"'))
        self.assertNotIn('contextmenu', js, 'the common menu mounts itself')
