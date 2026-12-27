"""
Passerelle de canaux — tests des GARDES (ROADMAP §19).

POURQUOI CES TESTS SONT VERSIONNÉS, ET PAS RESTÉS DES SCRIPTS DE VALIDATION. Ils ont
d'abord été écrits comme harnais jetables ; le 2026-08-21 le répertoire temporaire qui les
portait a été nettoyé et ils ont disparu — le même jour où deux éditions de fichiers
partagés étaient silencieusement écrasées par une autre instance. Or ce qu'ils vérifient
n'est pas du confort : ce sont les propriétés de SÉCURITÉ de la passerelle (un inconnu
n'obtient rien, un code ne sert qu'une fois, on ne délie pas le fil d'autrui). Une propriété
de sécurité qui n'est prouvée que par un script volatil n'est pas protégée contre les
régressions — elle attend juste qu'on la casse sans le voir.

Lancer : `python manage.py test wama.gateway` (venv WSL).

Aucun réseau, aucun LLM, aucune charge GPU : le moteur d'assistant est remplacé par un
double, et aucun adaptateur de canal n'est instancié.
"""

import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from wama.gateway import core
from wama.gateway.models import CODE_TTL, MAX_TENTATIVES, ChannelLink
from wama.gateway.services import (
    PairingError,
    account_for,
    confirm_link,
    unlink,
    request_link,
)

CANAL, EXT_ID = 'discord', '111222333'


class DeactivatedAccountTests(TestCase):
    """Un compte DÉSACTIVÉ n'a plus de canal (2026-11-06, audit de sécurité) : sa liaison était
    encore servie — un départ ou un incident n'arrêtait pas l'assistant par Discord."""

    def test_a_deactivated_account_is_no_longer_reached_through_its_link(self):
        from wama.gateway.services import linked_identity
        alice = User.objects.create(username='alice_deactivated')
        confirm_link(alice, request_link(CANAL, EXT_ID, 'Alice').code)
        self.assertEqual(account_for(CANAL, EXT_ID), alice)
        alice.is_active = False
        alice.save(update_fields=['is_active'])
        self.assertIsNone(account_for(CANAL, EXT_ID))
        self.assertIsNone(linked_identity(alice, CANAL))


class AppariementTests(TestCase):
    """L'appariement d'identité : le canal PROPOSE, WAMA DISPOSE."""

    def setUp(self):
        self.alice = User.objects.create(username='alice')
        self.mallory = User.objects.create(username='mallory')

    def test_sans_liaison_aucun_compte(self):
        self.assertIsNone(account_for(CANAL, EXT_ID))

    def test_cycle_nominal(self):
        lien = request_link(CANAL, EXT_ID, 'Fabien')
        self.assertEqual(len(lien.code), 8)
        self.assertFalse(lien.is_confirmed)
        # Tant que WAMA n'a pas tranché, la passerelle ne connaît personne.
        self.assertIsNone(account_for(CANAL, EXT_ID))

        confirm_link(self.alice, lien.code)
        self.assertEqual(account_for(CANAL, EXT_ID), self.alice)

    def test_le_compte_lie_est_celui_qui_saisit_le_code(self):
        """La propriété de sécurité centrale : un code volé ne donne AUCUN accès.

        Celui qui saisit le code lie le canal à SON PROPRE compte — il ne prend donc rien
        à personne. C'est ce qui rend le code inoffensif s'il circule dans une discussion.
        """
        lien = request_link(CANAL, EXT_ID, 'Fabien')
        confirm_link(self.mallory, lien.code)          # Mallory intercepte le code
        self.assertEqual(account_for(CANAL, EXT_ID), self.mallory)
        # …et n'a obtenu aucun accès au compte d'Alice.
        self.assertFalse(ChannelLink.objects.filter(user=self.alice).exists())

    def test_code_a_usage_unique(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.alice, lien.code)
        with self.assertRaises(PairingError):
            confirm_link(self.mallory, lien.code)

    def test_identite_deja_liee_non_reappropriable(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.alice, lien.code)
        with self.assertRaises(PairingError):
            request_link(CANAL, EXT_ID)

    def test_code_inconnu_refuse(self):
        with self.assertRaises(PairingError):
            confirm_link(self.alice, 'ZZZZZZZZ')

    def test_demande_pilonnee_meurt_meme_avec_le_bon_code(self):
        lien = request_link(CANAL, EXT_ID)
        ChannelLink.objects.filter(pk=lien.pk).update(tentatives=MAX_TENTATIVES)
        with self.assertRaises(PairingError):
            confirm_link(self.alice, lien.code)

    def test_code_expire_refuse(self):
        lien = request_link(CANAL, EXT_ID)
        ChannelLink.objects.filter(pk=lien.pk).update(
            created_at=timezone.now() - CODE_TTL - timedelta(minutes=1))
        with self.assertRaises(PairingError):
            confirm_link(self.alice, lien.code)

    def test_redemande_donne_un_code_neuf_et_remet_le_compteur(self):
        lien = request_link(CANAL, EXT_ID)
        ChannelLink.objects.filter(pk=lien.pk).update(tentatives=3)
        neuf = request_link(CANAL, EXT_ID)
        self.assertNotEqual(neuf.code, lien.code)
        self.assertEqual(neuf.tentatives, 0)

    def test_canal_inconnu_refuse(self):
        with self.assertRaises(PairingError):
            request_link('telegram', 'x')

    def test_delier_seulement_les_siennes(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.alice, lien.code)

        self.assertFalse(unlink(self.mallory, CANAL, EXT_ID))
        self.assertEqual(account_for(CANAL, EXT_ID), self.alice)   # intacte

        self.assertTrue(unlink(self.alice, CANAL, EXT_ID))
        self.assertIsNone(account_for(CANAL, EXT_ID))


def _simulated_reply(user, message, **kw):
    """Double du moteur : on teste le CŒUR de la passerelle, pas le LLM."""
    return {'success': True, 'response': 'reponse simulee', 'model': 'faux:1b',
            'tool_steps': []}


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix='wama-test-gateway-'))
class CoeurPasserelleTests(TestCase):
    """
    `handle_message` — ce que la passerelle décide, indépendamment du protocole.

    ⚠ `MEDIA_ROOT` est REDIRIGÉ vers un répertoire temporaire. Sans cette redirection, le
    test de pièce jointe écrit dans le média RÉEL de l'instance : chaque exécution y laissait
    un fichier, et Django renommait le suivant (`note_iN8GAGE.txt`) pour éviter la collision
    — ce qui a fait échouer le test au deuxième passage. Un test qui pollue le disque de
    production est un défaut, pas un détail : il rend aussi le résultat dépendant de
    l'historique des exécutions.
    """

    def setUp(self):
        self.user = User.objects.create(username='fabien')

    def _msg(self, text='', pieces=None, thread='salon-1'):
        return core.IncomingMessage(channel=CANAL, external_id=EXT_ID, external_label='Fabien',
                                   text=text, thread=thread, attachments=pieces or [])

    def test_aide_sans_identite(self):
        reply = core.handle_message(self._msg('!aide'))
        self.assertIn('!lier', reply.text)

    def test_inconnu_invite_a_se_lier_et_le_moteur_n_est_jamais_appele(self):
        """⚠ Un inconnu ne doit JAMAIS être servi « en anonyme ».

        C'est le piège mesuré sur `/filemanager/api/upload/`, dont le `get_user()` retombait
        silencieusement sur l'utilisateur anonyme partagé : le traitement réussissait, au
        mauvais nom. Ici, l'absence de compte est une FIN de parcours.
        """
        with patch('wama.common.services.assistant_engine.run_assistant_turn') as moteur:
            reply = core.handle_message(self._msg('transcris ce fichier'))
        self.assertIn('!lier', reply.text)
        self.assertTrue(reply.private)
        moteur.assert_not_called()

    def test_code_rendu_en_prive(self):
        reply = core.handle_message(self._msg('!lier'))
        self.assertTrue(reply.private, "le code ne doit JAMAIS être publié dans un salon")
        lien = ChannelLink.objects.get(channel=CANAL, external_id=EXT_ID)
        self.assertIn(lien.code, reply.text)

    def test_apres_liaison_le_moteur_recoit_le_bon_compte(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.user, lien.code)
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=_simulated_reply) as moteur:
            reply = core.handle_message(self._msg('bonjour'))
        # La réponse, puis la ligne du modèle (`engine_footer`, 2026-10-12).
        self.assertEqual(reply.text, 'reponse simulee\n-# faux:1b')
        self.assertEqual(moteur.call_args.args[0], self.user)

    def test_the_footer_says_which_model_answered_and_where(self):
        """Fil #43 : « je ne sais pas si c'est un modèle distant ou local »."""
        cloud = {'engine': {'provider': 'albert', 'model': 'deepseek-v4-flash', 'local': False,
                            'development': False}, 'timing': {'total': 4.2}}
        local = {'engine': {'provider': 'wama-dev-ai', 'model': 'qwen3.8:latest',
                            'local': True}, 'timing': {'total': 169}}
        self.assertEqual('\n-# ☁️ albert · deepseek-v4-flash · 4 s', core.engine_footer(cloud))
        self.assertEqual('\n-# 🖥️ local · qwen3.8:latest · 2 min 49 s',
                         core.engine_footer(local))
        self.assertEqual('', core.engine_footer({'response': 'x'}))

    def test_an_error_turn_still_says_its_model(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.user, lien.code)
        error = {'error': 'Ollama : aucune réponse depuis 3 min.', 'status': 504,
                 'engine': {'provider': 'wama-dev-ai', 'model': 'qwen3.8:latest', 'local': True},
                 'tool_steps': []}
        with patch('wama.common.services.assistant_engine.run_assistant_turn', return_value=error):
            reply = core.handle_message(self._msg('on en est où ?'))
        self.assertIn('aucune réponse depuis 3 min', reply.text)
        self.assertIn('🖥️ local · qwen3.8:latest', reply.text)

    def test_piece_jointe_deposee_et_annoncee(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.user, lien.code)
        piece = core.Attachment(name='note.txt', content=b'contenu')
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=_simulated_reply) as moteur:
            core.handle_message(self._msg('transcris', pieces=[piece]))
        invite = moteur.call_args.args[1]
        self.assertIn('Fichiers déposés', invite)
        # Le CHEMIN déposé, pas le nom d'origine : le stockage peut suffixer le fichier en
        # cas de collision (`note_iN8GAGE.txt`). Ce qui compte est que l'assistant reçoive
        # un chemin exploitable dans l'espace de l'utilisateur.
        self.assertIn(f'users/{self.user.id}/temp/note', invite)
        self.assertIn('.txt`]', invite)

    def test_erreur_moteur_ne_fait_pas_planter_le_bot(self):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.user, lien.code)
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   return_value={'error': 'panne simulee'}):
            reply = core.handle_message(self._msg('coucou'))
        self.assertIn('panne simulee', reply.text)

    def test_exception_imprevue_ne_fait_pas_planter_le_bot(self):
        """Un bot qui plante sur UN message cesse de servir TOUS les autres."""
        lien = request_link(CANAL, EXT_ID)
        confirm_link(self.user, lien.code)
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=RuntimeError('boum')):
            reply = core.handle_message(self._msg('coucou'))
        self.assertIn('erreur interne', reply.text.lower())


class QrAppariementTests(TestCase):
    """Le QR joint au code d'appariement — un confort qui ne change RIEN au modèle
    « le canal propose, WAMA dispose » : il encode « Mes connexions », code prérempli,
    jamais un jeton qui connecterait le scanneur."""

    def _lier(self):
        return core.handle_message(core.IncomingMessage(
            channel=CANAL, external_id=EXT_ID, text='!lier'))

    @override_settings(WAMA_PUBLIC_URL='')
    def test_sans_url_publique_le_code_part_seul(self):
        """Un QR pointant sur localhost échouerait sur le smartphone en accusant le
        mécanisme : sans URL publique, le comportement historique est conservé.

        ⚠ `override_settings`, PAS `os.environ` : la 1ʳᵉ version vidait l'environnement
        alors que `pairing_url` lisait `settings` en repli — le test était vert par
        accident et serait devenu ROUGE dès qu'on renseigne la variable pour de bon.
        Un test doit agir sur la source que le code lit VRAIMENT."""
        reply = self._lier()
        self.assertEqual(reply.attachments, [])
        lien = ChannelLink.objects.get(channel=CANAL, external_id=EXT_ID)
        self.assertIn(lien.code, reply.text)

    @override_settings(WAMA_PUBLIC_URL='https://wama.exemple.fr')
    def test_avec_url_publique_un_qr_scannable_accompagne_le_code(self):
        import cv2
        import numpy as np
        from django.urls import reverse

        reply = self._lier()
        self.assertTrue(reply.private, "le QR est aussi secret que le code")
        self.assertEqual(len(reply.attachments), 1)

        # Décodé comme le ferait un smartphone : la cible est « Mes connexions » avec le
        # code prérempli — et rien d'autre (pas de jeton, pas de connexion automatique).
        lien = ChannelLink.objects.get(channel=CANAL, external_id=EXT_ID)
        image = cv2.imdecode(np.frombuffer(reply.attachments[0].content, np.uint8),
                             cv2.IMREAD_GRAYSCALE)
        contenu, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
        self.assertEqual(
            contenu,
            f"https://wama.exemple.fr{reverse('accounts:connections')}?link_code={lien.code}")

    @override_settings(WAMA_PUBLIC_URL='https://wama.exemple.fr')
    def test_le_qr_absent_ne_prive_jamais_du_code(self):
        """Le QR est un confort, jamais le chemin : segno cassé → le code texte part."""
        with patch('wama.common.utils.qr.qr_png', side_effect=RuntimeError('boum')):
            reply = self._lier()
        self.assertEqual(reply.attachments, [])
        lien = ChannelLink.objects.get(channel=CANAL, external_id=EXT_ID)
        self.assertIn(lien.code, reply.text)


class GesteCodeTests(TestCase):
    """`!code` — le geste EXPLICITE de délégation au dépôt (correctif d'ergonomie §19.3).

    Il existe parce que le tour Discord part sur le fournisseur LOCAL : sans geste, ce
    serait à un PETIT modèle de décider d'appeler `ask_claude_code`. Le geste rend le
    chemin déterministe ET visible (`!aide` le liste)."""

    def setUp(self):
        self.fabien = User.objects.create(username='fabien', is_superuser=True)
        self.alice = User.objects.create(username='alice')

    def _lier(self, user):
        lien = request_link(CANAL, EXT_ID)
        confirm_link(user, lien.code)

    def _envoyer(self, sent_text):
        return core.handle_message(core.IncomingMessage(
            channel=CANAL, external_id=EXT_ID, text=sent_text))

    def test_le_geste_est_annonce_dans_l_aide(self):
        # Le trou du chantier était d'ERGONOMIE : un chemin que rien n'annonce n'existe pas.
        self.assertIn('!code', core.handle_message(core.IncomingMessage(
            channel=CANAL, external_id=EXT_ID, text='!aide')).text)

    def test_un_utilisateur_ordinaire_est_refuse_sans_atteindre_le_cli(self):
        self._lier(self.alice)
        with patch('wama.common.services.claude_code.demander') as cli:
            reply = self._envoyer('!code audite tout le dépôt')
        cli.assert_not_called()
        self.assertIn('⛔', reply.text)

    def test_un_admin_obtient_la_reponse_et_VOIT_le_cout(self):
        self._lier(self.fabien)
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': True, 'texte': 'la réponse',
                                 'cout_usd': 0.99, 'duree_ms': 3300}):
            reply = self._envoyer('!code où vit le nommage de sortie ?')
        self.assertIn('la réponse', reply.text)
        # Un chemin dont on ne voit jamais le prix finit par être pris pour du bavardage.
        self.assertIn('0.99', reply.text)

    def test_sans_question_le_geste_explique_son_usage(self):
        self._lier(self.fabien)
        with patch('wama.common.services.claude_code.demander') as cli:
            reply = self._envoyer('!code')
        cli.assert_not_called()
        self.assertIn('Usage', reply.text)

    def test_le_geste_n_est_pas_offert_a_un_inconnu(self):
        """L'appariement reste la première garde : un inconnu ne franchit rien."""
        with patch('wama.common.services.claude_code.demander') as cli:
            reply = self._envoyer('!code audite le dépôt')
        cli.assert_not_called()
        self.assertIn('!lier', reply.text)


class TronconnageDiscordTests(TestCase):
    """La limite de 2000 caractères de Discord est une limite DURE : la dépasser = 400."""

    def test_reponse_longue_decoupee(self):
        from wama.gateway.adapters.discord_bot import _chunk_text
        morceaux = _chunk_text('x' * 5000)
        self.assertEqual(len(morceaux), 3)
        self.assertTrue(all(len(m) <= 2000 for m in morceaux))

    def test_coupe_de_preference_sur_saut_de_ligne(self):
        from wama.gateway.adapters.discord_bot import _chunk_text
        morceaux = _chunk_text('ligne\n' * 500)
        self.assertTrue(all(len(m) <= 2000 for m in morceaux))
        self.assertTrue(all(not m.startswith('\n') for m in morceaux))

    def test_a_code_block_cut_in_two_is_closed_then_opened_again(self):
        from wama.gateway.adapters.discord_bot import _chunk_text
        pieces = _chunk_text('avant\n```\n' + 'code = 1\n' * 500 + '```\naprès')
        self.assertGreater(len(pieces), 2)
        self.assertTrue(all(len(p) <= 2000 and p.count('```') % 2 == 0 for p in pieces))
        self.assertEqual(500, sum(p.count('code = 1') for p in pieces), 'rien de perdu')
        coloured = _chunk_text('```python\n' + 'code = 1\n' * 500 + '```')
        self.assertTrue(all(p.startswith('```python\n') for p in coloured), 'le langage suit')
        self.assertFalse(_chunk_text('```pip install x```\n' + 'mot\n' * 900)[1].startswith('```'))


class FichiersProduitsTests(TestCase):
    """`_produced_files` — le retour des sorties d'outils vers le canal (correctif 29/08 :
    `Reply.files` n'était JAMAIS rempli, le code d'envoi de l'adaptateur était mort).

    ⚠⚠ CES TESTS ONT ATTESTÉ UNE FORME QUI N'EXISTE PAS, du 29/08 au 2026-09-23. Ils
    posaient `{'output_urls': [...]}` à PLAT, quand les dix `get_<app>_status` rendent
    `{'jobs': [{…, 'output_url': …}]}` (`tool_api.py:320-328` pour l'anonymizer,
    `:503-512` pour l'imager). Verts, ils couvraient un correctif qui n'avait rien
    corrigé : en Discord, un « quel est le statut ? » n'a jamais rapporté de fichier.
    La forme ci-dessous est désormais COPIÉE de ces fonctions, jamais réinventée."""

    def _creer_media(self, rel):
        from pathlib import Path
        from django.conf import settings
        file_path = Path(settings.MEDIA_ROOT) / rel
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(b'contenu')
        self.addCleanup(file_path.unlink)
        return file_path

    def test_the_real_get_status_shape_does_carry_the_output(self):
        """La forme MESURÉE : la sortie vit sous `jobs[]`, pas à la racine du résultat."""
        self._creer_media('gateway_tests/sortie.png')
        self._creer_media('gateway_tests/sortie.wav')
        result = {'tool_steps': [
            # `get_imager_status` — tool_api.py:503-512
            {'tool': 'get_imager_status', 'result': {'jobs': [
                {'id': 42, 'status': 'SUCCESS',
                 'output_urls': ['/media/gateway_tests/sortie.png',
                                 'https://exemple.org/ailleurs.png'],
                 'video_url': None},
            ]}},
            # `get_synthesizer_status` — même forme, clé `audio_url`
            {'tool': 'get_synthesizer_status', 'result': {'jobs': [
                {'id': 7, 'status': 'done', 'audio_url': '/media/gateway_tests/sortie.wav'},
            ]}},
            {'tool': 'search_web', 'result': {'results': []}},
        ]}
        files = core._produced_files(result)[0]
        self.assertEqual(files, ['gateway_tests/sortie.png', 'gateway_tests/sortie.wav'])

    def test_only_the_most_recent_job_travels_back(self):
        """Les `get_<app>_status` rendent les DIX derniers jobs (tri `-id`). Republier les
        anciens renverrait à chaque question de statut des sorties déjà récupérées."""
        self._creer_media('gateway_tests/recent.jpg')
        self._creer_media('gateway_tests/ancien.jpg')
        result = {'tool_steps': [
            {'tool': 'get_anonymizer_status', 'result': {'jobs': [
                {'id': 647, 'status': 'done', 'output_url': '/media/gateway_tests/recent.jpg'},
                {'id': 646, 'status': 'done', 'output_url': '/media/gateway_tests/ancien.jpg'},
            ]}},
        ]}
        self.assertEqual(core._produced_files(result)[0], ['gateway_tests/recent.jpg'])

    def test_the_output_of_the_real_get_imager_status_travels_back(self):
        """LA mesure — celle qui manquait. Aucune forme écrite à la main ici : on crée un
        item, on appelle l'outil RÉEL, et on vérifie que la passerelle y voit le fichier.
        C'est le seul test que la forme des outils ne peut pas contourner."""
        from django.contrib.auth.models import User

        from wama.imager.models import ImageGeneration
        from wama.tool_api import get_imager_status

        path = self._creer_media('gateway_tests/rendu.png')
        user = User.objects.create(username='mesureuse')
        ImageGeneration.objects.create(user=user, prompt='un chat', status='SUCCESS',
                                       generated_images=[str(path)])

        result = {'tool_steps': [{'tool': 'get_imager_status',
                                    'result': get_imager_status(user)}]}
        self.assertEqual(core._produced_files(result)[0], ['gateway_tests/rendu.png'])

    def test_a_flat_shape_still_works(self):
        """Contre-épreuve : les outils qui rendent l'URL à la racine ne régressent pas."""
        self._creer_media('gateway_tests/plat.png')
        result = {'tool_steps': [
            {'tool': 'x', 'result': {'file_url': '/media/gateway_tests/plat.png'}}]}
        self.assertEqual(core._produced_files(result)[0], ['gateway_tests/plat.png'])

    def test_une_traversee_hors_media_root_est_ignoree(self):
        outcome = {'tool_steps': [{'tool': 'x', 'result': {
            'file_url': '/media/../wama/settings.py'}}]}
        self.assertEqual(core._produced_files(outcome)[0], [])

    def test_un_fichier_inexistant_ou_un_resultat_non_dict_ne_cassent_rien(self):
        outcome = {'tool_steps': [
            {'tool': 'x', 'result': {'file_url': '/media/gateway_tests/absent.png'}},
            {'tool': 'y', 'result': 'erreur en chaîne'},
        ]}
        self.assertEqual(core._produced_files(outcome)[0], [])

    def test_the_web_chat_and_the_channel_read_one_statement_of_the_rendered_files(self):
        """2026-12-26 : the keys naming a rendered file lived in the gateway alone, and the web chat
        read `output_url` at the first level only — a status asked in the browser showed no link
        where the channel attached the file. ONE reading (`tool_trace.output_urls`) : the step
        carries its `files`, the channel takes its attachments from the same addresses."""
        from wama.common.services import tool_trace
        self._creer_media('gateway_tests/sortie.png')
        status = {'jobs': [{'id': 42, 'status': 'SUCCESS', 'video_url': None,
                            'output_urls': ['/media/gateway_tests/sortie.png',
                                            'https://exemple.org/ailleurs.png']},
                           {'id': 41, 'status': 'SUCCESS', 'output_url': '/media/gateway_tests/vieux.png'}]}
        step = tool_trace.step('get_imager_status', {}, status)
        self.assertEqual([{'url': '/media/gateway_tests/sortie.png', 'name': 'sortie.png'},
                          {'url': 'https://exemple.org/ailleurs.png', 'name': 'ailleurs.png'}],
                         step['files'], 'the most recent job, every output of it, named')
        self.assertEqual(['gateway_tests/sortie.png'], core._produced_files({'tool_steps': [step]})[0],
                         'the channel attaches those of them that are files of WAMA')
        # A tool that names its single file (`make_document`) : its name, not the address's.
        made = tool_trace.step('make_document', {}, {'done': True, 'name': 'Rapport.md',
                                                     'output_url': '/media/users/1/x/rapport-3.md'})
        self.assertEqual([{'url': '/media/users/1/x/rapport-3.md', 'name': 'Rapport.md'}], made['files'])
        # Contre-épreuves : nothing rendered, nothing said ; a failed result renders no file.
        self.assertNotIn('files', tool_trace.step('search_web', {}, {'results': []}))
        failed = {'error': 'refusé', 'output_url': '/media/gateway_tests/sortie.png'}
        self.assertNotIn('files', tool_trace.step('x', {}, failed))
        self.assertEqual([], core._produced_files({'tool_steps': [{'tool': 'x', 'result': failed}]})[0])
        self.assertFalse(hasattr(core, '_OUTPUT_KEYS'), 'one statement : the common one')


class TurnStepMessageTests(TestCase):
    """What a turn is DOING, said on the channel in ONE message edited in place (Fabien, 2026-12-26 —
    discussion n° 52 : up to 14 minutes without a sign). The sentence is the engine's, read from the
    mark of the running turn — the one the reloaded web page reads ; nothing listens to the turn."""

    def setUp(self):
        self.user = User.objects.create(username='etapes')
        confirm_link(self.user, request_link(CANAL, EXT_ID).code)

    def _msg(self, private=False):
        return core.IncomingMessage(channel=CANAL, external_id=EXT_ID, text='réunis le concile',
                                    thread='salon-1', private=private)

    def test_the_progress_of_a_turn_is_what_its_mark_says(self):
        from wama.common.services import conversation_store as store
        self.assertEqual('', core.turn_progress(self._msg()), 'no turn : nothing')
        with store.turn_running(self.user, 'salon-1', 'réunis le concile', surface=CANAL,
                                place=store.place_of(CANAL, 'salon-1')):
            self.assertEqual('', core.turn_progress(self._msg()), 'a turn that said nothing yet')
            store.note_running('Concile réuni : 3 avis demandés.')
            self.assertEqual('Concile réuni : 3 avis demandés.', core.turn_progress(self._msg()))
            # Contre-épreuves : another place of the same account, and someone unknown, read nothing.
            other = core.IncomingMessage(channel=CANAL, external_id=EXT_ID, text='x', thread='salon-2')
            self.assertEqual('', core.turn_progress(other))
            unknown = core.IncomingMessage(channel=CANAL, external_id='999', text='x', thread='salon-1')
            self.assertEqual('', core.turn_progress(unknown))
        self.assertEqual('', core.turn_progress(self._msg()), 'the turn over : nothing')
        # The mark follows the THREAD : a turn of the same discussion said on the web is not what
        # this channel is doing — its step shows there.
        both = [{'doing': 'Avis 1/3 reçu.', 'place': f'{CANAL}:salon-1'},
                {'doing': 'Outil en cours : search_web.', 'place': 'web'}]
        with patch.object(store, 'running_turns', return_value=both):
            self.assertEqual('Avis 1/3 reçu.', core.turn_progress(self._msg()))
        with patch.object(store, 'running_turns', return_value=both[1:]):
            self.assertEqual('', core.turn_progress(self._msg()))

    class _Step:
        def __init__(self, text, fail=False):
            self.texts, self.deleted, self.fail = [text], False, fail

        async def edit(self, content=None):
            if self.fail:
                raise RuntimeError('discord indisponible')
            self.texts.append(content)

        async def delete(self):
            self.deleted = True

    def _follow(self, sentences, fail=False):
        """Plays a turn that lasts as long as `sentences` are read, one per poll."""
        import asyncio
        import threading

        from wama.gateway.adapters import discord_bot
        over, read, sent = threading.Event(), [], []
        steps = self._Step

        class _Channel:
            async def send(self, text):
                sent.append(steps(text, fail))
                return sent[-1]

        class _Message:
            channel = _Channel()

        def turn(msg):
            over.wait(10)
            return core.Reply(text='fin')

        def progress(msg):
            read.append(1)
            if len(read) > len(sentences):
                over.set()
                return sentences[-1] if sentences else ''
            return sentences[len(read) - 1]

        with patch.object(discord_bot, 'handle_message', side_effect=turn), \
                patch.object(discord_bot, 'turn_progress', side_effect=progress):
            reply, step = asyncio.run(discord_bot._await_turn(_Message(), self._msg(), poll_s=0.02))
        asyncio.run(discord_bot._drop_step(step))
        return reply, step, sent

    def test_one_message_is_posted_then_edited_in_place_and_removed_with_the_answer(self):
        reply, step, sent = self._follow(['', 'Concile réuni.', 'Concile réuni.', 'Avis 1/3 reçu.',
                                          "L'arbitre conclut."])
        self.assertEqual('fin', reply.text)
        self.assertEqual(1, len(sent), 'ONE message, whatever the number of steps')
        self.assertEqual(['-# ⏳ Concile réuni.', '-# ⏳ Avis 1/3 reçu.', "-# ⏳ L'arbitre conclut."],
                         step.texts, 'posted at the first sentence, edited when it changes only')
        self.assertTrue(step.deleted, 'the answer is there : its wait goes')

    def test_a_turn_that_says_nothing_posts_nothing(self):
        reply, step, sent = self._follow(['', ''])
        self.assertEqual(('fin', None, []), (reply.text, step, sent))

    def test_an_edit_that_fails_never_costs_the_answer(self):
        reply, step, sent = self._follow(['Concile réuni.', 'Avis 1/3 reçu.'], fail=True)
        self.assertEqual('fin', reply.text)
        self.assertEqual(['-# ⏳ Concile réuni.'], step.texts)


class SurfaceThatAttachesFilesIsDeclaredTests(TestCase):
    """Le moteur d'assistant ne dit à un canal « tes fichiers repartent joints » que si sa
    surface est DÉCLARÉE (`assistant_engine.SURFACES_WITH_ATTACHMENTS`). Un adaptateur
    ajouté sans y être inscrit ferait retomber l'assistant dans le refus mesuré le 23/09
    (« je ne peux pas envoyer de fichiers par Discord »), sans rien casser d'autre — donc
    sans que rien ne le signale. Ce test est ce signal."""

    def test_the_discord_adapter_channel_is_declared(self):
        from wama.common.services.assistant_engine import surface_attaches_files
        from wama.gateway.adapters.discord_bot import CANAL
        self.assertIn(CANAL, core.CHANNELS)
        self.assertTrue(surface_attaches_files(CANAL))

    def test_the_engine_reads_the_gateway_list_it_keeps_none_of_its_own(self):
        """Le moteur ne redeclare pas les canaux : un canal ajoute a la passerelle DOIT
        suffire. Sans cela, l'assistant continuerait de dire a ses utilisateurs Matrix qu'il
        ne peut pas leur envoyer de fichier."""
        from wama.common.services.assistant_engine import surface_attaches_files
        with patch.object(core, 'CHANNELS', ('discord', 'matrix')):
            self.assertTrue(surface_attaches_files('matrix'))
        self.assertFalse(surface_attaches_files('web'))
        self.assertFalse(surface_attaches_files('api'))

    def test_the_instruction_is_added_only_on_a_channel_surface(self):
        """Contre-épreuve : le web, lui, ne joint rien — il ne doit pas l'annoncer."""
        from wama.common.services import assistant_engine

        seen = {}

        def _fake_call(messages, *args, **kwargs):
            seen['system'] = messages[0]['content']
            return 'ok', {}

        user = User.objects.create(username='surface')
        with patch.object(assistant_engine, '_llm_call', _fake_call):
            assistant_engine.run_assistant_turn(user, 'bonjour', provider='ollama',
                                                model='m', surface='discord')
            self.assertIn('attached to your reply automatically', seen['system'].lower())
            assistant_engine.run_assistant_turn(user, 'bonjour', provider='ollama',
                                                model='m', surface='web')
            self.assertNotIn('attached to your reply automatically', seen['system'].lower())


class FileTooLargeTests(TestCase):
    """Un fichier que le canal ne peut pas porter doit être DIT, pas écarté en silence.

    MESURÉ le 2026-09-27 (question de Fabien sur le lien de téléchargement) : au-delà du
    plafond, `_produced_files` écartait le fichier sans un mot. Pour une image le cas est
    théorique ; **pour une vidéo anonymisée c'est le cas NORMAL** — l'utilisateur recevait
    « c'est terminé », sans pièce jointe et sans explication.
    ⭐ *Ce qui ne plante pas ne se signale pas.*
    """

    def _creer_media(self, rel, octets):
        from pathlib import Path
        from django.conf import settings
        file_path = Path(settings.MEDIA_ROOT) / rel
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(b'\0' * octets)
        self.addCleanup(file_path.unlink)
        return file_path

    def _result(self, url):
        return {'tool_steps': [{'tool': 'get_anonymizer_status',
                                'result': {'jobs': [{'id': 1, 'output_url': url}]}}]}

    def test_an_oversized_output_is_reported_instead_of_vanishing(self):
        self._creer_media('gateway_tests/gros.mp4', core._MAX_OUTPUT_BYTES + 1)
        files, oversized = core._produced_files(
            self._result('/media/gateway_tests/gros.mp4'))
        self.assertEqual([], files)
        self.assertEqual(1, len(oversized))
        self.assertEqual('gros.mp4', oversized[0][0])

    def test_the_reply_says_it_in_words(self):
        """Contre-épreuve de bout en bout : c'est l'utilisateur qui doit l'apprendre."""
        from unittest.mock import patch

        from wama.gateway.models import ChannelLink
        self._creer_media('gateway_tests/lourd.mp4', core._MAX_OUTPUT_BYTES + 1)
        user = User.objects.create(username='gros-fichier')
        ChannelLink.objects.create(user=user, channel=CANAL, external_id='999',
                                   confirmed_at=timezone.now())
        # Le moteur est patché à SA source : `core` l'importe tardivement, il n'en est pas
        # un attribut (même geste que les autres gardes de ce fichier).
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   return_value={'success': True, 'response': "C'est terminé.",
                                 'model': 'test', 'usage': {},
                                 'tool_steps': self._result(
                                     '/media/gateway_tests/lourd.mp4')['tool_steps']}):
            reply = core.handle_message(core.IncomingMessage(
                channel=CANAL, external_id='999', text='où est ma vidéo ?'))
        self.assertIn('Trop volumineux', reply.text)
        self.assertIn('lourd.mp4', reply.text)
        self.assertEqual([], reply.files)

    def test_a_file_within_the_ceiling_travels_and_says_nothing(self):
        """Contre-épreuve : le cas normal ne doit pas hériter d'un avertissement."""
        self._creer_media('gateway_tests/leger.jpg', 1024)
        files, oversized = core._produced_files(
            self._result('/media/gateway_tests/leger.jpg'))
        self.assertEqual(['gateway_tests/leger.jpg'], files)
        self.assertEqual([], oversized)


class OriginalFileCaptionTests(TestCase):
    """La légende qui porte le lien vers l'ORIGINAL (2026-09-27, mesure de Fabien).

    Il enregistre l'image depuis le fil et obtient un **webp de 75 Ko** là où WAMA a envoyé un
    **JPEG de 445 203 octets** : ce qu'on enregistre depuis l'aperçu est le proxy d'images de
    Discord. L'original est la pièce jointe, et son URL n'existe qu'APRÈS le téléversement.
    ⭐ *Un aperçu et un fichier se ressemblent à l'écran et ne pèsent pas la même chose.*

    C'est aussi le « lien de téléchargement » qui manquait : il ne demande ni URL publique de
    WAMA, ni de faire circuler un secret dans une messagerie.
    """

    class _Piece:
        url = 'https://cdn.discordapp.com/attachments/1/2/sortie.jpg?ex=abc'

    class _Message:
        def __init__(self, attachments):
            self.attachments = attachments
            self.content = None

        async def edit(self, content=None):
            self.content = content

    def _file(self, octets=445203):
        from pathlib import Path
        from django.conf import settings
        file_path = Path(settings.MEDIA_ROOT) / 'gateway_tests' / 'sortie.jpg'
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(b'\0' * octets)
        self.addCleanup(file_path.unlink)
        return file_path

    def _legender(self, message, file_path):
        import asyncio

        from wama.gateway.adapters.discord_bot import _caption_original
        asyncio.run(_caption_original(message, file_path))
        return message.content

    def test_the_caption_carries_the_attachment_url_its_size_and_the_warning(self):
        message = self._Message([self._Piece()])
        sent_text = self._legender(message, self._file())
        self.assertIn(self._Piece.url, sent_text)
        self.assertIn('sortie.jpg', sent_text)
        self.assertIn('0.4 Mo', sent_text)
        self.assertIn('compressée', sent_text, "l'utilisateur doit savoir que l'aperçu ment")

    def test_the_link_to_the_original_is_not_unfolded_into_a_second_image(self):
        """Le lien pointe sur la pièce jointe ELLE-MÊME : déplié par Discord, il affichait l'image
        une seconde fois sous le message (relevé par Fabien, 2026-10-06). Les chevrons d'un lien
        masqué (`[nom](<url>)`) retirent l'aperçu de ce lien, et lui seul."""
        sent_text = self._legender(self._Message([self._Piece()]), self._file())
        self.assertIn(f'(<{self._Piece.url}>)', sent_text)

    def test_a_message_without_attachment_is_left_alone(self):
        """Contre-épreuve : rien à légender ne doit pas produire une légende vide."""
        message = self._Message([])
        self.assertIsNone(self._legender(message, self._file()))

    def test_a_failed_edit_never_costs_the_attachment(self):
        """La pièce jointe est DÉJÀ partie : une légende qui échoue ne doit rien emporter."""
        class _Rate(self._Message):
            async def edit(self, content=None):
                raise RuntimeError('discord indisponible')

        message = _Rate([self._Piece()])
        self._legender(message, self._file())      # ne lève pas
        self.assertIsNone(message.content)


class ForgetGestureTests(TestCase):
    """`!oublier` — repartir d'un fil vierge (2026-10-05).

    Un fil où une fabrication est entrée la resservait au modèle à chaque tour (fil Discord
    n° 11, `WAMA_LLM.md` §2026-10-05). Le geste efface CE fil — pas les autres fils de la
    personne, jamais ceux d'autrui — par la même brique que « Effacer » du chat web.
    """

    def setUp(self):
        from wama.common.services import conversation_store as store
        self.store = store
        self.user = User.objects.create(username='fabien')
        confirm_link(self.user, request_link(CANAL, EXT_ID).code)

    def _msg(self, text, thread='salon-1'):
        return core.IncomingMessage(channel=CANAL, external_id=EXT_ID, text=text, thread=thread)

    def _record(self, user, thread_key, surface=CANAL):
        conversation = self.store.thread(user, surface=surface, thread_key=thread_key)
        self.store.record_exchange(conversation, 'statut ?',
                                   {'response': 'La tâche 649 est terminée.'})
        return conversation

    def test_the_gesture_is_announced_in_the_help(self):
        self.assertIn('!oublier', core.handle_message(self._msg('!aide')).text)

    def test_forget_erases_this_thread_only(self):
        from wama.common.models import Conversation
        here = self._record(self.user, 'salon-1')
        elsewhere = self._record(self.user, 'salon-2')
        web = self._record(self.user, '', surface='web')
        with patch('wama.common.services.assistant_engine.run_assistant_turn') as moteur:
            reply = core.handle_message(self._msg('!oublier'))
        moteur.assert_not_called()
        self.assertIn('effacée', reply.text)
        self.assertFalse(Conversation.objects.filter(pk=here.pk).exists())
        self.assertTrue(Conversation.objects.filter(pk__in=[elsewhere.pk, web.pk]).count() == 2)

    def test_the_next_turn_starts_without_history(self):
        self._record(self.user, 'salon-1')
        core.handle_message(self._msg('!oublier'))
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=_simulated_reply) as moteur:
            core.handle_message(self._msg('bonjour'))
        self.assertEqual([], moteur.call_args.kwargs['history'])

    def test_someone_else_s_thread_with_the_same_key_is_untouched(self):
        from wama.common.models import Conversation
        other = self._record(User.objects.create(username='alice'), 'salon-1')
        core.handle_message(self._msg('!oublier'))
        self.assertTrue(Conversation.objects.filter(pk=other.pk).exists())

    def test_nothing_to_forget_is_said(self):
        self.assertIn('rien à effacer', core.handle_message(self._msg('!oublier')).text)

    def test_an_unknown_person_forgets_nothing(self):
        """La garde d'identité passe AVANT le geste : un inconnu n'efface rien."""
        from wama.common.models import Conversation
        mine = self._record(self.user, 'salon-1')
        reply = core.handle_message(core.IncomingMessage(
            channel=CANAL, external_id='999', text='!oublier', thread='salon-1'))
        self.assertIn('!lier', reply.text)
        self.assertTrue(Conversation.objects.filter(pk=mine.pk).exists())

    def test_a_private_message_speaks_in_the_thread_open_there_and_a_salon_in_its_own(self):
        """Le même fil partout (`ROADMAP §19.5` marche 2) : en message PRIVÉ, la passerelle parle dans
        le fil ouvert — le sien d'abord, puis celui que `!reprendre` y ouvre, né au web ; le tour
        garde son adresse. Un salon garde le sien, et le retient comme fil partagé."""
        from wama.common.models import Conversation
        web = self._record(self.user, 'k-web', surface='web')
        private = dict(thread='dm-5', private=True)
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=_simulated_reply):
            core.handle_message(core.IncomingMessage(channel=CANAL, external_id=EXT_ID,
                                                     text='bonjour', **private))
            own = Conversation.objects.get(user=self.user, surface=CANAL, thread_key='dm-5')
            self.assertFalse(own.shared)
            reply = core.handle_message(core.IncomingMessage(
                channel=CANAL, external_id=EXT_ID, text=f'!reprendre {web.pk}', **private))
            self.assertIn('reprise', reply.text)
            core.handle_message(core.IncomingMessage(channel=CANAL, external_id=EXT_ID,
                                                     text='la suite', **private))
            core.handle_message(self._msg('au salon'))
        last = web.turns.order_by('-pk').first()
        self.assertEqual(('discord:dm-5', 'assistant'), (last.place, last.role))
        self.assertEqual(2, own.turns.count(), 'le fil privé a gardé son seul échange')
        self.assertTrue(Conversation.objects.get(thread_key='salon-1').shared)


class JobFollowUpTests(TestCase):
    """La fin d'une tâche postée dans le fil d'où elle a été demandée (`ROADMAP §19.2`, 2026-10-06).

    LE DÉFAUT MESURÉ (Discord, card #1047) : « vous serez notifié dès la fin », et rien n'est
    jamais venu — aucune émission spontanée n'existait vers un canal. Rien n'est inventé pour la
    combler : la FILE est `common.Notification` (posée par `notify_job_end`, qui désigne l'élément),
    l'ORIGINE est lue dans le store de conversation (`tool_api.items_of_step`), le RÉSULTAT rejoue
    le geste « statut ». Ces tests jouent la chaîne réelle : vraie card, vrai fil, vraie
    notification, vrai outil de statut.
    """

    def setUp(self):
        import shutil
        import tempfile

        from wama.common.services import conversation_store as store
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        self.root = tempfile.mkdtemp()
        media_root = override_settings(MEDIA_ROOT=self.root)
        media_root.enable()
        self.addCleanup(media_root.disable)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.store = store
        self.user = User.objects.create_user('fabien_follow_up', password='x')
        # Le rôle que le describer EXIGE (`DEFAULT_APP_ACCESS`), et rien de plus : l'outil de
        # statut passe la porte de droits F7, comme pour l'assistant — un super-utilisateur la
        # rendrait aveugle (motif de `tests_tool_api_lectures._utilisateur`).
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import GROUP_PREFIX
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        confirm_link(self.user, request_link(CANAL, EXT_ID).code)
        _lot, (self.card,) = _lot_de(Description, self.user, 1)
        core.collect_job_follow_ups(CANAL)        # 1ʳᵉ relève : pose le curseur

    def _thread_with(self, tool, args, result, thread='salon-1'):
        conversation = self.store.thread(self.user, surface=CANAL, thread_key=thread)
        self.store.record_exchange(conversation, 'décris ce fichier', {
            'response': 'Lancé.', 'tool_steps': [{'tool': tool, 'args': args, 'result': result}]})
        return conversation

    def _created_here(self, thread='salon-1'):
        return self._thread_with('add_to_describer', {'file_path': 'x.png'},
                                 {'item_id': self.card.pk, 'status': 'queued'}, thread)

    def _end(self, success=True, detail=''):
        from wama.common.utils.notifications import notify_job_end
        notify_job_end(self.card, 'describer', 'Describer', 'témoin', success, detail=detail)

    def test_the_relay_tells_through_the_common_locked_gesture(self):
        """La relève raconte par `tell` (2026-10-18, décision de Fabien) : verrou du fil,
        « déjà racontée ? », ENREGISTREMENT, puis publication. C'est ce verrou, pris des deux
        côtés, qui ferme la course mesurée (`ROADMAP §19.2`) : une relève tombée pendant le récit
        d'une fin de tour attend, puis lit « déjà racontée »."""
        from wama.common.services import job_follow_ups
        self._created_here()
        self._end()
        with patch.object(job_follow_ups, 'tell', wraps=job_follow_ups.tell) as told:
            (follow_up,) = core.collect_job_follow_ups(CANAL)
        self.assertEqual(CANAL, told.call_args.args[1])
        self.assertIsNotNone(follow_up.told_at, 'enregistrée AVANT d’être rendue à l’adaptateur')

    def test_whichever_comes_first_the_end_is_told_once(self):
        """La relève d'abord, la réponse du tour ensuite : la seconde lit « déjà racontée »."""
        from wama.common.models import Notification
        self._created_here()
        self._end()
        note = Notification.objects.filter(recipient=self.user).latest('pk')
        self.assertEqual(1, len(core.collect_job_follow_ups(CANAL)))
        self.assertEqual(([], []), core._turn_follow_ups({'job_notices': [note.pk]}, CANAL))

    def test_a_task_asked_from_a_thread_ends_in_that_thread(self):
        self._created_here('salon-1')
        # Contre-épreuve : un fil PLUS RÉCENT, mais pour un autre élément, n'est pas l'origine.
        self._thread_with('add_to_describer', {}, {'item_id': self.card.pk + 999}, 'salon-2')
        self._end()
        (follow_up,) = core.collect_job_follow_ups(CANAL)
        self.assertEqual(('salon-1', EXT_ID), (follow_up.thread, follow_up.external_id))
        self.assertTrue(follow_up.reply.text.startswith('✅ Describer — « témoin » terminé'))
        self.assertFalse(follow_up.reply.private)

    def test_each_end_is_posted_once(self):
        self._created_here()
        self._end()
        self.assertEqual(1, len(core.collect_job_follow_ups(CANAL)))
        self.assertEqual([], core.collect_job_follow_ups(CANAL), 'le curseur a avancé')

    def test_a_task_that_ends_before_its_turn_is_recorded_leaves_with_the_reply(self):
        """2026-10-18 : une tâche plus rapide que la réponse qui l'a lancée. La relève passe avant
        l'enregistrement du tour (aucun fil), le curseur avance ; c'est la réponse du tour qui la
        raconte — une fois, la relève suivante ne la reposte pas."""
        from wama.common.models import Notification
        self._end()
        note = Notification.objects.filter(recipient=self.user).latest('pk')
        self.assertEqual([], core.collect_job_follow_ups(CANAL), 'le tour n’est pas encore au fil')
        self._created_here()
        texts, _steps = core._turn_follow_ups({'job_notices': [note.pk]}, CANAL)
        self.assertEqual(1, len(texts))
        self.assertTrue(texts[0].startswith('✅ Describer — « témoin » terminé'))
        self.assertEqual(([], []), core._turn_follow_ups({'job_notices': [note.pk]}, CANAL))
        self.assertIsNone(core._follow_up(note, CANAL), 'déjà racontée avec la réponse du tour')

    def test_the_reply_of_the_turn_carries_the_end_that_arrived_during_it(self):
        """Le branchement dans le tour du canal (`_handle`) : la tâche finit PENDANT le tour, la
        réponse publiée la raconte à sa suite."""
        def turn(user, message, **kwargs):
            self._end()
            return {'response': 'Lancé.', 'tool_steps': [{'tool': 'add_to_describer', 'args': {},
                                                          'result': {'item_id': self.card.pk}}]}

        with patch('wama.common.services.assistant_engine.run_assistant_turn', side_effect=turn):
            reply = core.handle_message(core.IncomingMessage(
                channel=CANAL, external_id=EXT_ID, text='décris ce fichier', thread='salon-1'))
        self.assertTrue(reply.text.startswith('Lancé.\n\n✅ Describer — « témoin » terminé'),
                        reply.text)

    def test_the_first_relay_replays_nothing_from_before(self):
        """Au premier démarrage, le curseur se pose sur la dernière notification : un historique
        de fins de tâche ne se déverse pas dans les fils le jour où la passerelle est relancée."""
        from wama.gateway.models import ChannelCursor
        self._created_here()
        self._end()
        ChannelCursor.objects.all().delete()
        self.assertEqual([], core.collect_job_follow_ups(CANAL))
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_a_task_launched_from_the_web_posts_nothing(self):
        """Aucun fil d'origine (décision de Fabien : la cloche de WAMA la signale déjà)."""
        self._end()
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_a_task_started_from_a_thread_ends_there_too(self):
        """« Lance ma card » depuis Discord : l'élément est nommé par l'argument principal du
        lancement — la convention par laquelle le Studio l'appelle."""
        from wama.tool_api import primary_arg_name
        argument = primary_arg_name('start_describer')
        self._thread_with('start_describer', {argument: self.card.pk}, {'status': 'started'})
        self._end()
        self.assertEqual(1, len(core.collect_job_follow_ups(CANAL)))

    def test_the_same_number_in_another_family_is_not_mistaken(self):
        """Deux modèles, deux numérotations : l'élément n° N d'une autre famille n'est pas celui-ci."""
        self._thread_with('add_to_enhancer', {},
                          {'audio_enhancement_id': self.card.pk, 'item_id': self.card.pk,
                           'surface': 'enhancer.audio'})
        self._end()
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_a_notification_whose_model_is_not_the_family_s_is_not_relayed(self):
        """La famille de la notification doit porter le modèle qu'elle nomme (`DetailRegistry`) :
        sinon un élément d'un autre modèle, de même numéro, serait pris pour celui-ci."""
        from wama.common.models import Notification
        self._created_here()
        Notification.objects.create(recipient=self.user, kind='job_done', title='x',
                                    app='describer', object_type='AudioEnhancement',
                                    object_id=str(self.card.pk))
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_someone_else_s_thread_is_never_the_origin(self):
        other = User.objects.create_user('alice_follow_up', password='x')
        conversation = self.store.thread(other, surface=CANAL, thread_key='salon-1')
        self.store.record_exchange(conversation, 'x', {'response': 'Lancé.', 'tool_steps': [
            {'tool': 'add_to_describer', 'args': {}, 'result': {'item_id': self.card.pk}}]})
        self._end()
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_an_unlinked_person_receives_nothing(self):
        self._created_here()
        unlink(self.user, CANAL, EXT_ID)
        self._end()
        self.assertEqual([], core.collect_job_follow_ups(CANAL))

    def test_a_failure_is_posted_with_its_cause(self):
        self._created_here()
        self._end(success=False, detail='modèle introuvable')
        (follow_up,) = core.collect_job_follow_ups(CANAL)
        self.assertTrue(follow_up.reply.text.startswith('⚠'))
        self.assertIn('modèle introuvable', follow_up.reply.text)

    def test_the_status_step_is_the_real_tool_of_the_family(self):
        self._created_here()
        self._end()
        (follow_up,) = core.collect_job_follow_ups(CANAL)
        self.assertEqual('get_describer_status', follow_up.step['tool'])
        self.assertIn('jobs', follow_up.step['result'], follow_up.step['result'])
        self.assertIn(self.card.pk, [job['id'] for job in follow_up.step['result']['jobs']])

    def test_the_declared_output_of_this_element_is_attached(self):
        """Le fichier vient des sorties DÉCLARÉES de l'élément (`send_to.sorties_de`), pas du
        statut : celui-ci ne liste que les dix derniers éléments — le premier d'un lot de vingt
        n'y est plus (ici, le statut ne le cite pas du tout). Il part tel que `sorties_de` le rend,
        décodé : un nom avec une espace se joint."""
        from pathlib import Path
        rel = f'users/{self.user.pk}/describer/output/rendu final.png'
        produced = Path(self.root) / rel
        produced.parent.mkdir(parents=True)
        produced.write_bytes(b'png')
        seen = []

        def declared(surface, instance):
            seen.append((surface, instance.pk))
            return [rel]
        self._created_here()
        self._end()
        with patch('wama.tool_api.execute_tool', return_value={'jobs': [{'id': 0}]}), \
                patch('wama.common.services.send_to.sorties_de', side_effect=declared):
            (follow_up,) = core.collect_job_follow_ups(CANAL)
        self.assertEqual([('describer', self.card.pk)], seen)
        self.assertEqual([rel], follow_up.reply.files)

    def test_a_failure_attaches_nothing(self):
        self._created_here()
        self._end(success=False, detail='boum')
        with patch('wama.common.services.send_to.sorties_de') as declared:
            (follow_up,) = core.collect_job_follow_ups(CANAL)
        declared.assert_not_called()
        self.assertEqual([], follow_up.reply.files)

    def test_the_end_is_recorded_with_its_real_tool_step_before_it_is_posted(self):
        """L'historique resservi au modèle garde un « terminé » APPUYÉ sur un outil — un
        « terminé » sans outil est l'exemple qui lui faisait inventer (`WAMA_LLM.md` §2026-10-05).
        Depuis le 2026-10-18 il est enregistré par la RELÈVE elle-même (`tell`), AVANT publication :
        l'adaptateur n'enregistre plus rien."""
        from wama.common.services.assistant_engine import _sanitize_history
        conversation = self._created_here()
        self._end()
        core.collect_job_follow_ups(CANAL)
        last = conversation.turns.filter(role='assistant').order_by('-created_at', '-pk').first()
        self.assertEqual('get_describer_status', last.tool_steps[0]['tool'])
        served = [m['content'] for m in _sanitize_history(self.store.history(conversation))]
        self.assertIn('{"tool": "get_describer_status", "args": {}}', served)
        self.assertIn('[Notification WAMA] Describer — « témoin » terminé', served)

    def test_the_thread_knows_what_was_told_to_publish_it_again(self):
        """Ce que le salon doit montrer se RECONSTRUIT du fil (`told_follow_ups`) : une fin
        racontée — par la relève ou par la réponse d'un tour — redevient publiable au retour du
        canal, avec son fil, sa personne et son heure. Contre-épreuves : avant `since`, rien ;
        compte délié, rien (on ne publie pas pour quelqu'un qui n'est plus relié)."""
        from django.utils import timezone

        from wama.gateway.services import unlink
        since = timezone.now()
        self._created_here('salon-1')
        self._end()
        core.collect_job_follow_ups(CANAL)
        (told,) = core.told_follow_ups(CANAL, since)
        self.assertEqual(('salon-1', EXT_ID), (told.thread, told.external_id))
        self.assertTrue(told.reply.text.startswith('✅ Describer — « témoin » terminé'))
        self.assertGreaterEqual(told.told_at, since)
        self.assertEqual([], core.told_follow_ups(CANAL, timezone.now()))
        unlink(self.user, CANAL, EXT_ID)
        self.assertEqual([], core.told_follow_ups(CANAL, since))


class DiscordFollowUpDeliveryTests(TestCase):
    """L'adaptateur POSTE ce que le cœur a retenu — il ne décide rien (`discord_bot.py`)."""

    def _follow_up(self):
        return core.FollowUp(channel=CANAL, thread='42', external_id=EXT_ID,
                             reply=core.Reply(text='✅ Describer — « témoin » terminé'),
                             conversation_id=0, notice='n', step={})

    def _deliver(self, channel):
        import asyncio

        from wama.gateway.adapters import discord_bot

        client = type('Client', (), {'get_channel': lambda self, i: channel})()
        return asyncio.run(discord_bot._deliver_follow_up(client, self._follow_up()))

    def _channel(self, spec=None):
        from unittest.mock import AsyncMock, MagicMock
        channel = MagicMock(spec=spec) if spec else MagicMock()
        channel.send = AsyncMock()
        return channel

    def test_in_a_shared_channel_the_person_is_mentioned(self):
        channel = self._channel()
        self.assertTrue(self._deliver(channel))
        self.assertTrue(channel.send.await_args.args[0].startswith(f'<@{EXT_ID}> ✅'))

    def test_a_refused_send_is_reported_to_be_taken_up_again(self):
        """Discord en panne (5xx, coupure) : la livraison le DIT, la relève la reprendra au retour.
        Contre-épreuve : un fil supprimé n'est pas « à reprendre » — y revenir ne servirait à rien."""
        from unittest.mock import AsyncMock, MagicMock

        import discord
        channel = self._channel()
        channel.send = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=503), 'down'))
        self.assertFalse(self._deliver(channel))
        gone = type('Client', (), {'get_channel': lambda self, i: None,
                                   'fetch_channel': AsyncMock(side_effect=discord.NotFound(
                                       MagicMock(status=404), 'gone'))})()
        import asyncio
        from wama.gateway.adapters import discord_bot
        self.assertTrue(asyncio.run(discord_bot._deliver_follow_up(gone, self._follow_up())))

    def _told(self, thread='42', text='✅ Describer — « témoin » terminé'):
        from django.utils import timezone
        return core.FollowUp(channel=CANAL, thread=thread, external_id=EXT_ID,
                             reply=core.Reply(text=text), conversation_id=0, notice='n', step={},
                             told_at=timezone.now())

    def _history_client(self, shown_texts, bot_id=7):
        """Un faux client dont le salon montre `shown_texts` (messages du bot)."""
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, MagicMock
        messages = [SimpleNamespace(author=SimpleNamespace(id=bot_id), content=t) for t in shown_texts]

        async def history(**kwargs):
            for message in messages:
                yield message
        channel = MagicMock()
        channel.history = history
        channel.send = AsyncMock()
        client = SimpleNamespace(get_channel=lambda i: channel, user=SimpleNamespace(id=bot_id))
        return client, channel

    def test_back_online_only_what_the_channel_does_not_show_is_published(self):
        """Au retour du canal : le FIL dit ce qui a été raconté, l'HISTORIQUE du salon ce qui a été
        montré — seul l'écart est publié, jamais deux fois."""
        import asyncio
        from datetime import timedelta

        from django.utils import timezone

        from wama.gateway.adapters import discord_bot
        shown = self._told(text='✅ Describer — « montré » terminé')
        missing = self._told(text='✅ Describer — « perdu » terminé')
        client, channel = self._history_client([f'<@{EXT_ID}> ✅ Describer — « montré » terminé'])
        with patch.object(discord_bot, 'told_follow_ups', return_value=[shown, missing]) as told:
            self.assertTrue(asyncio.run(discord_bot._redeliver_follow_ups(
                client, timezone.now() - timedelta(minutes=5))))
        self.assertEqual(1, channel.send.await_count)
        self.assertIn('« perdu »', channel.send.await_args.args[0])
        self.assertEqual(CANAL, told.call_args.args[0])

    def test_a_story_cut_short_by_a_failure_is_published_again(self):
        """2026-12-27 : l'envoi arrêté au deuxième message sur trois passait pour montré — sa première
        ligne était là. Contre-épreuve : montré jusqu'au bout, il n'est pas republié."""
        import asyncio
        from datetime import timedelta

        from django.utils import timezone

        from wama.gateway.adapters import discord_bot
        story = self._told(text='✅ Rapport\n' + 'ligne\n' * 700 + 'dernière ligne')
        pieces = discord_bot._chunk_text(story.reply.text)
        self.assertGreater(len(pieces), 2)
        for shown, republished in ((pieces[:-1], len(pieces)), (pieces, 0)):
            client, channel = self._history_client(shown)
            with self.subTest(shown=len(shown)), \
                    patch.object(discord_bot, 'told_follow_ups', return_value=[story]):
                asyncio.run(discord_bot._redeliver_follow_ups(client, timezone.now() - timedelta(minutes=5)))
                self.assertEqual(republished, channel.send.await_count)

    def test_back_online_a_window_older_than_the_catch_up_is_not_replayed(self):
        """Borne : la fenêtre du rattrapage des messages (`CATCH_UP_MAX_AGE_S`)."""
        import asyncio
        from datetime import timedelta

        from django.utils import timezone

        from wama.gateway.adapters import discord_bot
        client, _channel = self._history_client([])
        with patch.object(discord_bot, 'told_follow_ups', return_value=[]) as told:
            asyncio.run(discord_bot._redeliver_follow_ups(client, timezone.now() - timedelta(days=2)))
        floor = timezone.now() - timedelta(seconds=discord_bot.CATCH_UP_MAX_AGE_S + 60)
        self.assertGreater(told.call_args.args[1], floor)

    def test_a_failed_delivery_is_taken_up_by_the_next_round_once_the_client_is_back(self):
        """La relève MARQUE l'échec, puis republie l'écart au tour suivant — et efface la marque."""
        import asyncio
        from unittest.mock import AsyncMock

        from wama.gateway.adapters import discord_bot
        failed = self._told()
        rounds = [[failed], []]
        client = type('Client', (), {'is_closed': lambda self: not rounds,
                                     'is_ready': lambda self: True})()
        health = {}

        def collect(channel):
            return rounds.pop(0)
        with patch.object(discord_bot, 'collect_job_follow_ups', side_effect=collect), \
                patch.object(discord_bot, '_deliver_follow_up', new=AsyncMock(return_value=False)), \
                patch.object(discord_bot, '_redeliver_follow_ups',
                             new=AsyncMock(return_value=True)) as redeliver, \
                patch.object(discord_bot.asyncio, 'sleep', new=AsyncMock()):
            asyncio.run(discord_bot._relay_job_follow_ups(client, health))
        self.assertEqual(1, redeliver.await_count, 'repris au tour suivant')
        self.assertLessEqual(redeliver.await_args.args[1], failed.told_at)
        self.assertIsNone(health['undelivered_since'], 'plus rien ne manque : la marque est effacée')

    def _relay(self, rounds):
        """Joue la boucle de relève sur des TOURS donnés : chaque tour rend des fins de tâche, ou
        lève. Le faux client se ferme après le dernier tour ; l'attente entre deux tours est nulle."""
        import asyncio
        from unittest.mock import AsyncMock

        from wama.gateway.adapters import discord_bot

        pending = list(rounds)

        def collect(channel):
            outcome = pending.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        client = type('Client', (), {'is_closed': lambda self: not pending})()
        with patch.object(discord_bot, 'collect_job_follow_ups', side_effect=collect), \
                patch.object(discord_bot, '_deliver_follow_up', new=AsyncMock()) as deliver, \
                patch.object(discord_bot.asyncio, 'sleep', new=AsyncMock()):
            asyncio.run(discord_bot._relay_job_follow_ups(client))
        return deliver

    def test_the_relay_posts_every_end_the_core_retained(self):
        first, second = self._follow_up(), self._follow_up()
        deliver = self._relay([[first, second]])
        self.assertEqual([first, second], [c.args[1] for c in deliver.await_args_list])

    def test_a_failed_round_does_not_stop_the_relay(self):
        """Un bot qui s'arrête sur une notification cesse de servir TOUT le monde."""
        later = self._follow_up()
        deliver = self._relay([RuntimeError('base indisponible'), [later]])
        self.assertEqual([later], [c.args[1] for c in deliver.await_args_list])

    def test_in_a_direct_message_nobody_is_mentioned(self):
        import discord
        channel = self._channel(spec=discord.DMChannel)
        self._deliver(channel)
        self.assertTrue(channel.send.await_args.args[0].startswith('✅'))


class GatewayWatchdogTests(TestCase):
    """Le chien de garde (2026-10-12) : une boucle gelée se DIT, puis se relance ; une coupure
    trop longue aussi."""

    def test_the_verdicts(self):
        from wama.gateway.adapters import discord_bot as bot
        now = 10_000.0
        self.assertEqual('ok', bot.watchdog_verdict(now, now - 5, None))
        self.assertEqual('frozen', bot.watchdog_verdict(now, now - bot.LOOP_FROZEN_S - 1, None))
        self.assertEqual('restart', bot.watchdog_verdict(now, now - bot.RESTART_FROZEN_S - 1, None))
        self.assertEqual('ok', bot.watchdog_verdict(now, now - 5, now - 60),
                         "une coupure brève : la bibliothèque se reconnecte seule")
        self.assertEqual('restart', bot.watchdog_verdict(
            now, now - 5, now - bot.RESTART_DISCONNECTED_S - 1))


class CatchUpAfterNewSessionTests(TestCase):
    """Fil #43 (2026-10-12) : deux sessions Discord RENOUVELÉES (14:58, 15:16) — Discord ne rejoue
    pas ce qui a été écrit pendant la coupure, et deux messages sont restés sans réponse. Le
    rattrapage relit l'historique des salons actifs. Faux client : aucun réseau."""

    def _run(self, messages, last_seen):
        import asyncio
        from types import SimpleNamespace

        from wama.gateway.adapters import discord_bot

        class Channel:
            after = None

            def history(self, after, oldest_first, limit):
                Channel.after = after.id

                async def generate():
                    for message in messages:
                        yield message
                return generate()

        client = SimpleNamespace(get_channel=lambda channel_id: Channel())
        handled = []

        async def handle(message, missed=False):
            handled.append((message.id, missed))
        count = asyncio.run(discord_bot._catch_up(client, last_seen, handle))
        return handled, count, Channel.after

    @staticmethod
    def _message(message_id, bot=False, age_s=60):
        from types import SimpleNamespace
        return SimpleNamespace(id=message_id, author=SimpleNamespace(bot=bot),
                               created_at=timezone.now() - timedelta(seconds=age_s))

    def test_missed_messages_are_handled_in_order_and_flagged(self):
        handled, count, after = self._run([self._message(11), self._message(12)], {5: 10})
        self.assertEqual([(11, True), (12, True)], handled)
        self.assertEqual(2, count)
        self.assertEqual(10, after, "la relecture part du dernier message TRAITÉ du salon")

    def test_bots_and_stale_messages_are_left_alone(self):
        handled, count, _ = self._run(
            [self._message(11, bot=True), self._message(12, age_s=2 * 3600)], {5: 10})
        self.assertEqual([], handled)
        self.assertEqual(0, count)


class ModelGestureTests(TestCase):
    """`!modele` — changer de modèle de réflexion SANS toucher au fil.

    Le moteur résout son modèle à chaque tour et l'historique vit dans le fil : le geste ne fait
    qu'écrire le réglage durable `assistant.model` (le même que le sélecteur du web).
    """

    def setUp(self):
        from wama.common.services import conversation_store as store
        from wama.model_manager.models import AIModel
        self.store = store
        self.user = User.objects.create(username='fabien')
        confirm_link(self.user, request_link(CANAL, EXT_ID).code)
        AIModel.objects.create(model_key='ollama:local-chat', name='local-chat',
                               model_type='llm', source='ollama', is_available=True,
                               is_downloaded=True)
        AIModel.objects.create(model_key='albert:remote-chat', name='remote-chat',
                               model_type='llm', source='albert', is_available=True,
                               execution='cloud')

    def _msg(self, text, thread='salon-1'):
        return core.IncomingMessage(channel=CANAL, external_id=EXT_ID, text=text, thread=thread)

    def _current(self):
        from wama.common.services.assistant_engine import assistant_settings
        return assistant_settings(self.user)['model']

    def _seed_thread(self):
        conversation = self.store.thread(self.user, surface=CANAL, thread_key='salon-1')
        self.store.record_exchange(conversation, 'statut ?', {'response': 'Tout va bien.'})
        return conversation

    def test_the_gesture_is_announced_in_the_help(self):
        self.assertIn('!modele', core.handle_message(self._msg('!aide')).text)

    def test_a_catalogue_model_is_stored_and_the_thread_is_kept(self):
        conversation = self._seed_thread()
        with patch('wama.common.services.assistant_engine.run_assistant_turn') as engine:
            reply = core.handle_message(self._msg('!modele ollama:local-chat'))
        engine.assert_not_called()
        self.assertTrue(reply.private)
        self.assertEqual('ollama:local-chat', self._current())
        self.assertEqual(2, conversation.turns.count())

    def test_the_next_turn_still_carries_the_history(self):
        self._seed_thread()
        core.handle_message(self._msg('!modele ollama:local-chat'))
        with patch('wama.common.services.assistant_engine.run_assistant_turn',
                   side_effect=_simulated_reply) as engine:
            core.handle_message(self._msg('et maintenant ?'))
        self.assertEqual(2, len(engine.call_args.kwargs['history']))

    def test_an_unknown_model_is_refused_and_nothing_is_stored(self):
        before = self._current()
        reply = core.handle_message(self._msg('!modele inconnu:xyz'))
        self.assertIn('⛔', reply.text)
        self.assertEqual(before, self._current())

    def test_a_remote_model_the_keys_do_not_open_is_refused(self):
        before = self._current()
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                   return_value=set()):
            reply = core.handle_message(self._msg('!modele albert:remote-chat'))
        self.assertIn('⛔', reply.text)
        self.assertEqual(before, self._current())

    def test_the_door_admits_what_the_list_of_launchable_chat_models_holds(self):
        """2026-12-26 : the door (`check_chat_model`) admitted more than the list the arbiters are
        proposed from (`development_models.launchable`) — measured on the catalogue : 162 rows of
        another category (vision, voice, diffusion, music, OCR…) passed for a chat model. One rule,
        the list's ; the door only says WHY."""
        from wama.common.services.assistant_engine import check_chat_model
        from wama.common.services.development_models import CHAT_MODEL_TYPE, launchable
        from wama.common.utils.auto_model import catalog_domain
        from wama.model_manager.models import AIModel
        # … and the list holds the category the select of the assistant DECLARES, nothing wider.
        self.assertEqual({'model_type': CHAT_MODEL_TYPE}, catalog_domain('assistant'))
        AIModel.objects.create(model_key='hf:a-painter', name='a-painter', model_type='diffusion',
                               source='huggingface', is_available=True, is_downloaded=True)
        AIModel.objects.create(model_key='ollama:offered', name='offered', model_type='llm',
                               source='ollama', is_available=True, is_downloaded=True, is_proposed=True)
        AIModel.objects.create(model_key='ollama:not-pulled', name='not-pulled', model_type='llm',
                               source='ollama', is_available=True, is_downloaded=False)
        opened = {'albert:remote-chat'}
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys', return_value=opened):
            listed = {row.model_key for row in launchable(opened, self.user)}
            self.assertEqual({'ollama:local-chat', 'albert:remote-chat'}, listed)
            for row in AIModel.objects.filter(is_available=True):
                error, _status = check_chat_model(self.user, row.model_key)
                self.assertEqual(row.model_key in listed, error is None, (row.model_key, error))
            self.assertIn("n'est pas un modèle de conversation", check_chat_model(self.user, 'hf:a-painter')[0])
            self.assertIn('pas encore validé', check_chat_model(self.user, 'ollama:offered')[0])
            # An absent model: both ways out, the one this account has (2026-12-26).
            for may, way in ((True, "demandez à l'assistant de l'installer"), (False, 'à un développeur')):
                with patch('wama.accounts.permissions.can_manage_registries', return_value=may):
                    absent = check_chat_model(self.user, 'ollama:not-pulled')[0]
                for words in ("n'est pas installé", way, 'choisissez un autre modèle'):
                    self.assertIn(words, absent)
            before = self._current()
            reply = core.handle_message(self._msg('!modele hf:a-painter'))
        self.assertIn('⛔', reply.text)
        self.assertEqual(before, self._current())

    def test_auto_puts_the_draw_back(self):
        from wama.common.utils.auto_model import AUTO
        core.handle_message(self._msg('!modele ollama:local-chat'))
        core.handle_message(self._msg('!modele auto'))
        self.assertEqual(AUTO, self._current())

    def test_without_argument_it_reports_the_current_model(self):
        core.handle_message(self._msg('!modele ollama:local-chat'))
        reply = core.handle_message(self._msg('!modele'))
        self.assertIn('ollama:local-chat', reply.text)

    def test_an_unlinked_account_cannot_change_anything(self):
        stranger = core.IncomingMessage(channel=CANAL, external_id='999', text='!modele auto')
        self.assertIn('!lier', core.handle_message(stranger).text)
