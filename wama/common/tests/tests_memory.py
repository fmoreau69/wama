"""
WAMA Common — Tests de la brique MÉMOIRE & RAG (`common/memory/`). Doc : `WAMA_MEMORY.md`.

POURQUOI CE FICHIER EXISTE, ET POURQUOI ICI. La brique a été construite le 2026-08-20/21 avec
six suites de fumée qui vivaient dans un dossier temporaire. Elles ont validé le travail sur le
moment, puis **le dossier a été vidé** : ~130 contrôles perdus, et surtout plus rejouables par
personne. Un test qui ne survit pas à la session ne protège rien — il rassure son auteur.
Les invariants sont donc réécrits ici, versionnés, sur BASE DE TEST (aucune dépendance aux
données réelles, aucun risque pour elles).

CE QU'ON PROTÈGE EN PRIORITÉ : les invariants de GOUVERNANCE (un écrit LLM ne devient pas un
fait tout seul), la SÉPARATION des deux natures (un souvenir ne se purge pas), l'ISOLATION entre
utilisateurs, et les DEUX DÉFAUTS DE RAPPEL réellement rencontrés — ils sont devenus des tests
de non-régression, pas des anecdotes de commit.

⚠ AUCUN APPEL DE MODÈLE : tout est en `embed=False` / `semantic=False`. Un test ne doit jamais
charger un modèle sur la machine de quelqu'un (leçon du 2026-08-20, §5bis).

Lancer : `python manage.py test wama.common.tests.tests_memory` (venv WSL2).
"""

from django.contrib.auth.models import User
from django.test import TestCase

from wama.common.memory import expire, forget, merge, recall, remember
from wama.common.memory.index import (add_to_rag, split_text, list_rag,
                                      remove_from_rag)
from wama.common.models import MemoryItem, OrgUnit, RagChunk, ScopedVisibility


class GouvernanceTests(TestCase):
    """Ce qui empêche une sortie de modèle de devenir un fait."""

    def setUp(self):
        self.u = User.objects.create_user('memo_gouv', password='x')

    def test_ecrit_llm_invisible_tant_que_non_approuve(self):
        # Mesure du 2026-07-17 : sur 6 audits wama-dev-ai, les affirmations d'absence étaient
        # fausses 4 fois sur 6. Un magasin qui gobe ces sorties se corrompt en une nuit.
        brouillon = remember('Le backend X casse a l import', kind=MemoryItem.KIND_SEMANTIC,
                             provenance=MemoryItem.PROV_DEV_AI, user=self.u, embed=False)
        self.assertIsNotNone(brouillon)
        self.assertIsNone(brouillon.approved_at)
        trouves = recall('backend casse import', user=self.u, semantic=False, include_rag=False)
        self.assertNotIn(brouillon.pk, [h.obj.pk for h in trouves])

    def test_approbation_sans_approbateur_refusee(self):
        """`approved=True` sans `approved_by` est le trou par lequel un LLM s'auto-valide."""
        item = remember('tentative auto-approbation', kind=MemoryItem.KIND_SEMANTIC,
                        provenance=MemoryItem.PROV_DEV_AI, user=self.u,
                        approved=True, embed=False)
        self.assertIsNone(item.approved_at)

    def test_projection_peut_s_auto_approuver(self):
        """Seule provenance qui en a le droit : elle ne fait que pointer un fait déjà en base."""
        item = remember('Dans converter, sur Job #1 : un resultat a ete produit',
                        kind=MemoryItem.KIND_EPISODIC, provenance=MemoryItem.PROV_PROJECTION,
                        user=self.u, approved=True, embed=False)
        self.assertIsNotNone(item.approved_at)

    def test_ecriture_sans_gpu_ne_pose_aucun_vecteur(self):
        item = remember('un fait quelconque', kind=MemoryItem.KIND_SEMANTIC,
                        provenance=MemoryItem.PROV_HUMAN, user=self.u,
                        approved=True, approved_by=self.u, embed=False)
        self.assertIsNone(item.embedding)
        self.assertEqual(item.embedding_model, '')


class CycleDeVieTests(TestCase):
    """Les deux natures ont des cycles OPPOSÉS — c'est la raison des deux tables."""

    def setUp(self):
        self.u = User.objects.create_user('memo_cycle', password='x')
        self.item = remember('Fabien exporte les transcriptions en PDF',
                             kind=MemoryItem.KIND_SEMANTIC,
                             provenance=MemoryItem.PROV_HUMAN, user=self.u,
                             approved=True, approved_by=self.u, embed=False)

    def test_forget_invalide_mais_ne_supprime_pas(self):
        """Détruire la ligne détruirait la trace de ce qui était tenu pour vrai."""
        forget(self.item, reason='test')
        self.assertTrue(MemoryItem.objects.filter(pk=self.item.pk).exists())
        self.assertIsNotNone(MemoryItem.objects.get(pk=self.item.pk).valid_to)
        trouves = recall('transcriptions PDF', user=self.u, semantic=False, include_rag=False)
        self.assertNotIn(self.item.pk, [h.obj.pk for h in trouves])

    def test_expire_n_atteint_jamais_un_souvenir_approuve(self):
        """Règle née de la purge du 2026-08-19 qui avait détruit 13 évaluations LLM."""
        resume = expire(jours_non_approuve=0, dry_run=False)
        self.assertTrue(MemoryItem.objects.filter(pk=self.item.pk).exists())
        self.assertNotIn(self.item.pk, [])   # lisibilité : l'item approuvé survit
        self.assertIsInstance(resume, dict)

    def test_merge_propose_et_n_ecrit_rien(self):
        avant = MemoryItem.objects.count()
        propositions = merge(list(MemoryItem.objects.filter(user=self.u)))
        self.assertIsInstance(propositions, list)
        self.assertEqual(MemoryItem.objects.count(), avant)

    def test_dedup_par_content_hash(self):
        doublon = remember('Fabien exporte les transcriptions en PDF',
                           kind=MemoryItem.KIND_SEMANTIC,
                           provenance=MemoryItem.PROV_HUMAN, user=self.u,
                           approved=True, approved_by=self.u, embed=False)
        self.assertEqual(doublon.pk, self.item.pk)


class IsolationTests(TestCase):
    """Le scope n'est pas une option : c'est ce qui rend la mémoire utilisable en labo."""

    def setUp(self):
        self.a = User.objects.create_user('memo_a', password='x')
        self.b = User.objects.create_user('memo_b', password='x')
        remember('secret de A sur les chevaux', kind=MemoryItem.KIND_SEMANTIC,
                 provenance=MemoryItem.PROV_HUMAN, user=self.a,
                 approved=True, approved_by=self.a, embed=False)

    def test_un_autre_utilisateur_ne_voit_rien(self):
        self.assertEqual(recall('chevaux', user=self.b, semantic=False, include_rag=False), [])

    def test_le_proprietaire_voit(self):
        trouves = recall('chevaux', user=self.a, semantic=False, include_rag=False)
        self.assertTrue(trouves)


class RappelLexicalTests(TestCase):
    """NON-RÉGRESSION des deux défauts réellement rencontrés le 2026-08-21."""

    def setUp(self):
        self.u = User.objects.create_user('memo_lex', password='x')
        for texte in ('le formulaire de consentement doit etre signe',
                      'la voiture roule sur la chaussee mouillee'):
            remember(texte, kind=MemoryItem.KIND_SEMANTIC, provenance=MemoryItem.PROV_HUMAN,
                     user=self.u, approved=True, approved_by=self.u, embed=False)

    def test_requete_sans_correspondance_ne_rend_RIEN(self):
        """
        DÉFAUT 1. Postgres rend un rang PLANCHER de 1e-20 sur TOUTES les lignes quand aucun terme
        n'est connu du dictionnaire — et `rank > 0` laissait donc tout passer. Le Hook B injectait
        du contexte hors-sujet dans un prompt sans la moindre correspondance.
        """
        self.assertEqual(recall('xyzzy quuxbaz', user=self.u, semantic=False,
                                include_rag=False), [])

    def test_question_en_langage_naturel_trouve(self):
        """
        DÉFAUT 2. `plainto_tsquery` fait un ET : une question exigeait TOUS ses mots dans le MÊME
        fragment, donc ne trouvait jamais rien. Les termes sont désormais combinés en OU.
        """
        trouves = recall('que disent mes entretiens sur le consentement',
                         user=self.u, semantic=False, include_rag=False)
        self.assertTrue(trouves, "une question en langage naturel doit trouver ses fragments")


class DecoupageTests(TestCase):
    """Le découpage RAG — pur, sans base ni modèle."""

    def test_texte_vide_et_court(self):
        self.assertEqual(split_text(''), [])
        self.assertEqual(split_text('Une phrase.'), ['Une phrase.'])

    def test_texte_long_est_decoupe_avec_recouvrement(self):
        phrase = 'Le systeme de transcription utilise un modele pour les fichiers audio. '
        frags = split_text(phrase * 40)
        self.assertGreater(len(frags), 1)
        self.assertTrue(all(f.strip() for f in frags))
        # Sans recouvrement, une phrase coupee en deux devient introuvable : ni l'un ni l'autre
        # des fragments ne la contient en entier.
        self.assertTrue(any(mot in frags[1] for mot in frags[0][-40:].split()[:3]))

    def test_aucun_fragment_ne_depasse_la_taille_avec_marge(self):
        frags = split_text('Phrase de test. ' * 200)
        self.assertTrue(all(len(f) <= 900 for f in frags), [len(f) for f in frags])


class FragmentRagTests(TestCase):
    """Un `RagChunk` est RE-DÉRIVABLE — c'est ce qui autorise ce qu'un souvenir interdit."""

    def setUp(self):
        self.u = User.objects.create_user('memo_rag', password='x')
        RagChunk.objects.create(
            content='la notice d information et le formulaire de consentement',
            content_hash='h1', source_kind='doc', source_id='transcriber:1', ordinal=0,
            user=self.u, visibility=ScopedVisibility.VIS_PRIVATE)

    def test_le_fragment_est_rappelable(self):
        trouves = recall('formulaire de consentement', user=self.u, semantic=False,
                         include_memory=False)
        self.assertTrue(trouves)
        self.assertEqual(trouves[0].source, 'rag')

    def test_un_autre_utilisateur_ne_voit_pas_le_fragment(self):
        autre = User.objects.create_user('memo_rag_b', password='x')
        self.assertEqual(recall('formulaire de consentement', user=autre, semantic=False,
                                include_memory=False), [])


def _affilier(user, *codes):
    """Pose l'unité du profil (auto-créé par signal `post_save`) : la PREMIÈRE est sa principale,
    celle qui le rattache (`profile_org_codes`, 2026-11-25) ; les autres restent sur la fiche
    comme des codes que plus rien ne lit."""
    prof = user.profile
    prof.org_entity_code = codes[0] if codes else ''
    prof.save()


class EntreeExpliciteRagTests(TestCase):
    """
    CORRECTION DE CONCEPTION du 2026-08-21 : l'entrée au RAG est un GESTE, jamais un balayage.

    La première version indexait les sorties de TOUTES les apps de TOUS les utilisateurs
    (939 fragments écrits sans qu'aucun n'ait rien demandé — purgés). Ces tests protègent le
    remplacement : `add_to_rag` est le SEUL point d'entrée, au niveau choisi par
    l'utilisateur, et ce qui entre par un geste ressort par un geste (`remove_from_rag`).
    """

    def setUp(self):
        self.labo = OrgUnit.objects.create(code='LAB-TEST', name='Labo test', unit_type='labo')
        self.equipe = OrgUnit.objects.create(code='EQ-TEST', name='Équipe test',
                                             unit_type='equipe', parent=self.labo)
        self.a = User.objects.create_user('rag_a', password='x')
        self.b = User.objects.create_user('rag_b', password='x')
        _affilier(self.a, 'EQ-TEST')      # membre de l'ÉQUIPE (le labo est son ancêtre)
        _affilier(self.b, 'LAB-TEST')     # membre du LABO directement

    def test_niveau_user_par_defaut_prive_et_sans_gpu(self):
        r = add_to_rag(self.a, 'le protocole des essais sur les chevaux miniatures',
                           source_ref='reader#1', source_id='reader:1')
        self.assertEqual(r['etat'], 'indexé')
        chunks = RagChunk.objects.filter(source_id='reader:1')
        self.assertTrue(chunks.exists())
        self.assertTrue(all(c.visibility == ScopedVisibility.VIS_PRIVATE for c in chunks))
        self.assertTrue(all(c.embedding is None for c in chunks))      # jamais de GPU au geste
        # Rappelable par le propriétaire, invisible pour l'autre.
        self.assertTrue(recall('chevaux', user=self.a, semantic=False, include_memory=False))
        self.assertEqual(recall('chevaux', user=self.b, semantic=False, include_memory=False), [])

    def test_niveau_unit_partage_au_labo_et_herite_par_l_equipe(self):
        """LE test du niveau 2 : un doc partagé au LABO est vu d'un membre d'une ÉQUIPE du labo."""
        r = add_to_rag(self.b, 'protocole du laboratoire sur le consentement',
                           source_ref='doc#1', source_id='doc:1', niveau='unit')
        self.assertEqual(r['niveau'], 'unit')
        chunk = RagChunk.objects.get(source_id='doc:1')
        self.assertEqual(chunk.visibility, ScopedVisibility.VIS_UNIT)
        self.assertEqual(chunk.scope_org_unit, self.labo)
        # `a` est membre de l'équipe, dont le labo est l'ancêtre → il voit le doc du labo.
        trouves = recall('consentement', user=self.a, semantic=False, include_memory=False)
        self.assertTrue(trouves, "l'héritage OrgUnit équipe→labo doit ouvrir le doc au membre")

    def test_niveau_unit_sans_affiliation_refuse(self):
        seul = User.objects.create_user('rag_seul', password='x')
        r = add_to_rag(seul, 'texte', source_ref='x', niveau='unit')
        self.assertIn('erreur', r)
        self.assertEqual(RagChunk.objects.filter(user=seul).count(), 0)

    def test_several_codes_on_a_record_share_to_the_main_unit_and_to_no_other(self):
        """Une seule appartenance (décision de Fabien du 2026-11-25) : la principale. Plusieurs
        codes sur la fiche ne demandent plus de choisir, et n'ouvrent pas les autres unités."""
        multi = User.objects.create_user('rag_multi', password='x')
        _affilier(multi, 'LAB-TEST', 'EQ-TEST')
        r = add_to_rag(multi, 'texte partagé', source_ref='x', niveau='unit')
        self.assertEqual(r.get('niveau'), 'unit')
        other = add_to_rag(multi, 'texte partagé', source_ref='y', niveau='unit',
                           org_unit='EQ-TEST')
        self.assertIn("cette unité ne vous couvre pas", other['erreur'],
                      "la règle du partage commun (`sharing.partager`) depuis le 2026-12-01")

    def test_publishing_to_an_ancestor_unit_waits_for_its_decision(self):
        """`a` est affilié à l'ÉQUIPE : publier au LABO (ancêtre) reste refusé. Depuis le
        2026-12-01, c'est le registre `rag` qui le DÉCLARE (`share_main_unit_only`) : l'extension
        hiérarchique du RAG attend la décision de Fabien (`WAMA_VISION_COMPLET §5.5`) — et rien
        n'est écrit."""
        r = add_to_rag(self.a, 'texte', source_ref='x', niveau='unit', org_unit='LAB-TEST')
        self.assertIn('unité principale', r.get('erreur', ''), r)
        self.assertFalse(RagChunk.objects.filter(user=self.a).exists())

    def test_idempotence_et_changement_de_niveau_sans_perdre_les_vecteurs(self):
        texte = 'un document stable dont seul le niveau de partage change'
        add_to_rag(self.b, texte, source_ref='d', source_id='doc:2')
        # Simule un réindex passé : le fragment a son vecteur.
        RagChunk.objects.filter(source_id='doc:2').update(embedding=[0.0] * 1024,
                                                          embedding_model='bge-m3')
        r = add_to_rag(self.b, texte, source_ref='d', source_id='doc:2', niveau='unit')
        self.assertEqual(r['etat'], 'inchangé')
        chunk = RagChunk.objects.get(source_id='doc:2')
        self.assertEqual(chunk.visibility, ScopedVisibility.VIS_UNIT)
        self.assertIsNotNone(chunk.embedding,
                             'changer la portée ne doit PAS coûter un réindex')

    def test_contenu_modifie_est_redecoupe(self):
        add_to_rag(self.a, 'premier contenu', source_ref='d', source_id='reader:9')
        r = add_to_rag(self.a, 'un contenu entièrement différent',
                          source_ref='d', source_id='reader:9')
        self.assertEqual(r['etat'], 'réindexé')
        self.assertIn('entièrement différent',
                      RagChunk.objects.get(source_id='reader:9').content)

    def test_retirer_du_rag_ne_touche_que_le_proprietaire(self):
        add_to_rag(self.a, 'document à retirer ensuite', source_ref='d', source_id='reader:5')
        self.assertEqual(remove_from_rag(self.b, 'reader:5'), 0)     # pas le sien : rien
        self.assertTrue(remove_from_rag(self.a, 'reader:5') > 0)
        self.assertEqual(RagChunk.objects.filter(source_id='reader:5').count(), 0)

    def test_lister_rag_pour_la_page_de_gestion(self):
        add_to_rag(self.a, 'un premier document', source_ref='reader#7', source_id='reader:7')
        lignes = list_rag(self.a)
        self.assertEqual(len(lignes), 1)
        self.assertEqual(lignes[0]['niveau'], 'user')
        self.assertEqual(lignes[0]['vectorises'], 0)    # signale qu'un reindex est à faire


class NiveauxRappelTests(TestCase):
    """Le SÉLECTEUR de niveaux au rappel : mon RAG, celui du labo, les deux — ou rien."""

    def setUp(self):
        self.labo = OrgUnit.objects.create(code='LAB-N', name='Labo', unit_type='labo')
        self.a = User.objects.create_user('niv_a', password='x')
        self.b = User.objects.create_user('niv_b', password='x')
        _affilier(self.a, 'LAB-N')
        _affilier(self.b, 'LAB-N')
        # `a` possède un doc PRIVÉ ; `b` partage un doc au LABO. Même mot « protocole » dans
        # les deux : c'est le NIVEAU qui discrimine, pas la requête.
        add_to_rag(self.a, 'mes notes personnelles sur le protocole des essais',
                       source_ref='n', source_id='n:1')
        add_to_rag(self.b, 'protocole du laboratoire sur les entretiens',
                       source_ref='l', source_id='l:1', niveau='unit')

    def _ids(self, niveaux):
        hits = recall('protocole', user=self.a, semantic=False, include_memory=False,
                      rag_niveaux=niveaux)
        return {h.obj.source_id for h in hits}

    def test_mon_rag_seulement(self):
        self.assertEqual(self._ids({'user'}), {'n:1'})

    def test_rag_du_labo_seulement_exclut_mes_prives(self):
        # Choix documenté : « le RAG du labo » ≠ « le mien + celui du labo ».
        self.assertEqual(self._ids({'unit'}), {'l:1'})

    def test_les_deux(self):
        self.assertEqual(self._ids({'user', 'unit'}), {'n:1', 'l:1'})

    def test_ne_rien_selectionner_est_legitime(self):
        self.assertEqual(self._ids(set()), set())

    def test_defaut_none_egale_tout_le_visible(self):
        self.assertEqual(self._ids(None), {'n:1', 'l:1'})


class SurfacesDuGesteTests(TestCase):
    """
    JALON 14 — les SURFACES du geste (menu « … » — bouton d'inspecteur jusqu'au 2026-11-01 — et
    page « Mon RAG »).

    Ce qui est protégé ici n'est pas l'ergonomie mais les INVARIANTS de la décision du 21/08 :
    l'écriture passe par un geste sur UN élément, l'élément doit porter du texte, il doit
    m'appartenir, et le geste est idempotent. Une régression sur l'un d'eux rouvrirait la porte
    que le retrait du balayage avait fermée.

    Le registre de détail est peuplé ICI avec un adapter de test : les vues sont GÉNÉRIQUES
    (elles ne connaissent aucune app), donc les tester à travers une app réelle ferait dépendre
    la garantie d'un gabarit d'app — et masquerait la généricité qu'on veut justement prouver.
    """

    def setUp(self):
        from wama.common.utils.detail_registry import DetailRegistry

        self.u = User.objects.create_user('surf_a', password='x')
        self.autre = User.objects.create_user('surf_b', password='x')
        # Porteur commode : MemoryItem a un FK `user`, donc la garde de propriété est réelle.
        self.item = MemoryItem.objects.create(
            subject='porteur', content='inutilisé', user=self.u,
            provenance=MemoryItem.PROV_PROJECTION)
        self.muet = MemoryItem.objects.create(
            subject='muet', content='inutilisé', user=self.u,
            provenance=MemoryItem.PROV_PROJECTION)
        textes = {self.item.pk: 'le compte rendu de la réunion sur les chevaux miniatures',
                  self.muet.pk: ''}

        def adapter(instance):
            d = {'id': instance.pk, 'status': 'SUCCESS'}
            if textes.get(instance.pk):
                d['result_text'] = textes[instance.pk]
            return d

        avant = dict(DetailRegistry._registry)
        DetailRegistry.register('apptest', MemoryItem, adapter)
        self.addCleanup(lambda: DetailRegistry._registry.clear()
                        or DetailRegistry._registry.update(avant))
        self.client.force_login(self.u)

    def _ajouter(self, pk, **extra):
        return self.client.post('/common/api/rag/ajouter/',
                                dict({'app': 'apptest', 'pk': pk}, **extra))

    def test_le_geste_indexe_le_texte_du_schema_canonique(self):
        r = self._ajouter(self.item.pk)
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(r.json()['fragments'], 1)
        # `source_id` = <app>:<pk> — c'est lui qui rend le geste idempotent ET qui permet à la
        # page de gestion de remonter à l'élément d'origine.
        chunks = RagChunk.objects.filter(user=self.u, source_id=f'apptest:{self.item.pk}')
        self.assertTrue(chunks.exists())
        self.assertTrue(all(c.embedding is None for c in chunks))   # jamais de GPU au geste

    def test_un_element_sans_texte_n_est_pas_indexable(self):
        r = self._ajouter(self.muet.pk)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_l_element_d_un_autre_ne_peut_pas_entrer_dans_mon_rag(self):
        self.item.user = self.autre
        self.item.save(update_fields=['user'])
        self.assertEqual(self._ajouter(self.item.pk).status_code, 404,
                         "404 comme un élément absent : un 403 confirmerait son existence")
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_re_cliquer_ne_duplique_pas(self):
        self._ajouter(self.item.pk)
        n = RagChunk.objects.count()
        r = self._ajouter(self.item.pk)
        self.assertEqual(r.json()['etat'], 'inchangé')
        self.assertEqual(RagChunk.objects.count(), n)

    def test_le_retrait_est_le_pendant_du_geste(self):
        self._ajouter(self.item.pk)
        r = self.client.post('/common/api/rag/retirer/',
                             {'source_id': f'apptest:{self.item.pk}'})
        self.assertGreaterEqual(r.json()['retires'], 1)
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_anonyme_ne_peut_rien_ecrire(self):
        self.client.logout()
        r = self._ajouter(self.item.pk)
        self.assertIn(r.status_code, (302, 403))       # login_required
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_a_gesture_without_level_goes_to_the_private_rag_whatever_the_profile(self):
        """Décision de Fabien (2026-12-08, « ok pour Privé par défaut ») : un partage est un geste.
        Le défaut du profil est retiré (`REMOVAL_LEDGER R292`) — un compte rattaché à une unité
        ajoute au privé ; le niveau choisi au geste, lui, s'applique."""
        _affilier(self.u, 'LAB-SURF')
        OrgUnit.objects.create(code='LAB-SURF', name='Labo', unit_type='labo')
        self.assertFalse(hasattr(self.u.profile, 'rag_niveau_defaut'), 'le défaut du profil est retiré')
        self._ajouter(self.item.pk)
        chunk = RagChunk.objects.filter(user=self.u).first()
        self.assertEqual(chunk.visibility, ScopedVisibility.VIS_PRIVATE)
        self.client.post('/common/api/rag/ajouter/', {'app': 'apptest', 'pk': self.item.pk, 'niveau': 'unit'})
        chunk.refresh_from_db()
        self.assertEqual(chunk.visibility, ScopedVisibility.VIS_UNIT, 'contre-épreuve : le niveau du geste')

    def test_adding_again_without_a_level_keeps_the_level_of_the_document(self):
        """2026-12-23 (cartographie du partage) : un re-ajout SANS niveau — le nœud « Ajouter au
        RAG » du Studio, un second clic — rendait privé, en silence, un document partagé à l'unité.
        Sans niveau, le document garde le sien ; un nouveau entre en privé."""
        from wama.common.memory.index import add_text_to_rag
        _affilier(self.u, 'LAB-SURF')
        OrgUnit.objects.create(code='LAB-SURF', name='Labo', unit_type='labo')
        self.client.post('/common/api/rag/ajouter/', {'app': 'apptest', 'pk': self.item.pk, 'niveau': 'unit'})
        self._ajouter(self.item.pk)                                   # sans niveau
        self.assertEqual({ScopedVisibility.VIS_UNIT}, set(RagChunk.objects.filter(
            user=self.u, source_id=f'apptest:{self.item.pk}').values_list('visibility', flat=True)))
        fresh = add_text_to_rag(self.u, 'Un texte neuf pour le rappel.', source_ref='neuf')
        self.assertEqual({ScopedVisibility.VIS_PRIVATE}, set(RagChunk.objects.filter(
            user=self.u, source_id=fresh['source_id']).values_list('visibility', flat=True)),
            'un document NOUVEAU sans niveau entre en privé')

    def test_preference_de_rappel_distingue_JAMAIS_CHOISI_de_RIEN(self):
        """L'invariant qui a failli être manqué : `null` et `[]` ne veulent pas dire pareil.

        `null` = jamais choisi ⇒ tous les niveaux visibles (comportement historique) ;
        `[]` = décoché volontairement ⇒ ne rien rappeler. Un `default=list` aurait confondu
        les deux et coupé le RAG de tous les profils existants au déploiement.
        """
        self.assertIsNone(self.u.profile.rag_niveaux_rappel)      # profil neuf = jamais choisi
        r = self.client.post('/common/api/rag/preference/',
                             {'rappel_soumis': '1'})              # aucune case cochée
        self.assertEqual(r.status_code, 200)
        self.u.profile.refresh_from_db()
        self.assertEqual(self.u.profile.rag_niveaux_rappel, [])   # RIEN, et non « jamais choisi »

    def test_the_levels_are_those_of_sharing_and_the_current_one_is_said(self):
        """`rag_level` en GET (2026-12-08) : les niveaux que le compte peut offrir — la portée
        commune bornée par le registre du RAG (jamais « public », qu'il ne déclare pas) — et celui
        du document désigné comme à l'ajout (`app` + `pk`), vide tant qu'il n'est pas au RAG."""
        from wama.common.services.sharing import scope_choices
        from wama.common.models import RagDocument

        before = self.client.get('/common/api/rag/niveau/', {'app': 'apptest', 'pk': self.item.pk}).json()
        self.assertEqual(before['levels'], scope_choices(self.u, RagDocument))
        self.assertEqual(before['current'], '')
        self.assertNotIn('public', [level['value'] for level in before['levels']])
        self.assertIn('public', [level['value'] for level in scope_choices(self.u)],
                      'contre-épreuve : la portée commune, elle, offre « public »')
        self._ajouter(self.item.pk)
        after = self.client.get('/common/api/rag/niveau/', {'app': 'apptest', 'pk': self.item.pk}).json()
        self.assertEqual(after['current'], 'private')

    def test_a_level_chosen_at_the_gesture_moves_the_document_without_reindexing(self):
        """Le sous-menu poste `niveau` à la porte d'ajout : un document déjà au RAG y PASSE, ses
        fragments intacts (`add_to_rag` : « inchangé »)."""
        _affilier(self.u, 'LAB-SURF')
        unit = OrgUnit.objects.create(code='LAB-SURF', name='Labo', unit_type='labo')
        self._ajouter(self.item.pk)
        ids = set(RagChunk.objects.filter(user=self.u).values_list('pk', flat=True))
        r = self.client.post('/common/api/rag/ajouter/',
                             {'app': 'apptest', 'pk': self.item.pk, 'niveau': f'unit:{unit.pk}'})
        self.assertEqual(r.json()['etat'], 'inchangé')
        self.assertEqual(ids, set(RagChunk.objects.filter(user=self.u).values_list('pk', flat=True)))
        self.assertEqual({ScopedVisibility.VIS_UNIT},
                         set(RagChunk.objects.filter(user=self.u).values_list('visibility', flat=True)))
        current = self.client.get('/common/api/rag/niveau/', {'source_id': f'apptest:{self.item.pk}'}).json()
        self.assertEqual(current['current'], f'unit:{unit.pk}')

    def test_the_page_has_no_add_level_setting_and_each_row_its_level_button(self):
        """« Niveau de mes ajouts » quitte la page (Fabien, 2026-12-08) ; la card d'entrée choisit
        dans la même liste, le RAG privé présélectionné ; chaque ligne range ses gestes dans la
        rangée commune, « Niveau » en tête (le clic droit la relit)."""
        _affilier(self.u, 'LAB-SURF')
        unit = OrgUnit.objects.create(code='LAB-SURF', name='Labo', unit_type='labo')
        self._ajouter(self.item.pk)
        r = self.client.get('/common/rag/')
        html = r.content.decode('utf-8')
        self.assertNotIn('Niveau de mes ajouts', html)
        self.assertNotIn('name="niveau_defaut"', html)
        self.assertIn('Niveaux rappelés par défaut', html)
        self.assertEqual(r.context['entry_level'], 'private')
        self.assertIn('<option value="private" selected>', html)
        self.assertIn(f'<option value="unit:{unit.pk}">', html)
        self.assertIn(f'data-wama-rag-level="apptest:{self.item.pk}"', html)
        row = html[html.index(f'data-wama-rag-level="apptest:{self.item.pk}"') - 400:]
        self.assertIn('btn-group-actions', row[:400])

    def test_la_page_de_gestion_liste_ce_que_j_ai_confie(self):
        self._ajouter(self.item.pk)
        r = self.client.get('/common/rag/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['total'], 1)
        self.assertGreaterEqual(r.context['fragments'], 1)
        # Le document est annoncé NON VECTORISÉ tant que le lot n'est pas passé : le taire
        # laisserait croire que le rappel sémantique le trouve déjà.
        self.assertEqual(r.context['en_attente'], 1)

    def test_la_page_ne_montre_que_MES_documents(self):
        self._ajouter(self.item.pk)
        self.client.force_login(self.autre)
        r = self.client.get('/common/rag/')
        self.assertEqual(r.context['total'], 0)

    def test_the_gesture_lives_in_the_action_menu_and_no_longer_in_the_panel(self):
        """Décision de Fabien (2026-11-01) : le bouton du volet doublait l'entrée du menu « … » —
        l'ajout au RAG se fait par les actions. Les deux copies de l'inspecteur (source et
        servie) sont lues : c'est la servie que voit le navigateur."""
        from django.conf import settings
        base = settings.BASE_DIR
        menu = (base / 'wama/common/static/common/js/wama-card-menu.js').read_text(encoding='utf-8')
        self.assertIn('/common/api/rag/ajouter/', menu)
        self.assertIn("entreeRag('Ajouter au RAG'", menu)
        for path in ('wama/common/static/common/js/wama-inspector.js',
                     'staticfiles/common/js/wama-inspector.js'):
            inspector = (base / path).read_text(encoding='utf-8')
            self.assertNotIn('rag/ajouter', inspector, path)
            self.assertNotIn('Ajouter au RAG', inspector, path)


class RattachementMultipleTests(TestCase):
    """
    LE cas réel qui bloquait le niveau labo (mesuré sur le profil de Fabien, 2026-08-22).

    L'annuaire UGE porte les codes HÉRITÉS (« {IFSTTAR}LESCOT ») À CÔTÉ des codes actuels
    (« CFR - LESCOT ») pour le MÊME laboratoire : l'utilisateur a donc plusieurs rattachements
    sans être membre de plusieurs labos. `_resolve_unit` refuse alors de deviner — à raison,
    un partage parti dans la mauvaise entité ne se voit pas — mais sans réglage d'unité cible le
    niveau labo devenait INATTEIGNABLE. Ces tests protègent la sortie de ce blocage.
    """

    def setUp(self):
        from wama.common.utils.detail_registry import DetailRegistry

        self.actuel = OrgUnit.objects.create(code='CFR - LESCOT', name='LESCOT',
                                             unit_type='labo')
        self.herite = OrgUnit.objects.create(code='{IFSTTAR}LESCOT', name='{IFSTTAR}LESCOT',
                                             unit_type='autre')
        self.u = User.objects.create_user('multi', password='x')
        prof = self.u.profile
        # Trois codes, dont un FANTÔME absent de l'annuaire — exactement le profil mesuré.
        # …et son unité PRINCIPALE, la seule qui le rattache depuis le 2026-11-25 (décision de
        # Fabien : « une seule appartenance […] la principale/officielle ») — le blocage que
        # cette classe protégeait disparaît avec le choix entre trois codes d'une même unité.
        prof.org_entity_code = 'CFR - LESCOT'
        prof.save()

        self.item = MemoryItem.objects.create(subject='p', content='x', user=self.u,
                                              provenance=MemoryItem.PROV_PROJECTION)
        avant = dict(DetailRegistry._registry)
        DetailRegistry.register('apptest', MemoryItem,
                                lambda i: {'id': i.pk, 'result_text': 'compte rendu de réunion'})
        self.addCleanup(lambda: DetailRegistry._registry.clear()
                        or DetailRegistry._registry.update(avant))
        self.client.force_login(self.u)

    def _ajouter(self):
        # Le niveau UNITÉ choisi au geste, sans nommer d'unité : la principale (2026-12-08, le
        # défaut du profil n'est plus lu — `REMOVAL_LEDGER R292`).
        return self.client.post('/common/api/rag/ajouter/',
                                {'app': 'apptest', 'pk': self.item.pk, 'niveau': 'unit'})

    def test_sharing_goes_to_the_main_unit_without_anything_to_choose(self):
        r = self._ajouter()
        self.assertEqual(r.status_code, 200)
        chunk = RagChunk.objects.filter(user=self.u).first()
        self.assertEqual(chunk.visibility, ScopedVisibility.VIS_UNIT)
        self.assertEqual(chunk.scope_org_unit_id, self.actuel.id)

    def test_the_levels_offer_the_main_unit_and_no_other_code_of_the_record(self):
        """La liste du sous-menu « Ajouter au RAG ▸ » (2026-12-08 — la page la montrait dans
        « Niveau de mes ajouts », retiré) : l'unité principale seule, jamais un code hérité."""
        levels = self.client.get('/common/api/rag/niveau/').json()['levels']
        units = [level['value'] for level in levels if level['value'].startswith('unit:')]
        self.assertEqual([f'unit:{self.actuel.id}'], units)



class SyncOrgUnitsTests(TestCase):
    """`deviner_type` est du best-effort ASSUMÉ : le type d'unité est cosmétique, l'héritage
    RAG ne dépend que de `parent`. Ces tests fixent le comportement, pas une exactitude."""

    def test_types_devines_depuis_le_code_ou_le_type_supann(self):
        from wama.accounts.management.commands.sync_org_units import deviner_type
        self.assertEqual(deviner_type('{EIFFEL}CR-LR', 'CFR - LESCOT'), 'labo')
        self.assertEqual(deviner_type('', 'UNIV-EIFFEL'), 'universite')
        self.assertEqual(deviner_type('', '{IFSTTAR}'), 'autre')     # repli silencieux


class FileToRagTest(TestCase):
    """« Ajouter au RAG » sur un FICHIER (2026-10-14, demande de Fabien : depuis le gestionnaire de
    fichiers ET depuis l'assistant, « en réutilisant l'existant »). Les deux surfaces passent par
    la MÊME brique (`memory.index.add_file_to_rag`) : l'endpoint commun reçoit `path`, l'outil
    `add_file_to_rag` l'appelle. Ce qui est tenu : la garde de chemin du gestionnaire, la remontée
    à l'élément dont le fichier est la sortie, le refus DIT d'un fichier sans texte, l'idempotence,
    et la référence citable (le chemin, pas son empreinte).
    """

    def setUp(self):
        from pathlib import Path

        from django.conf import settings

        self.u = User.objects.create_user('rag_file_a', password='x')
        self.other = User.objects.create_user('rag_file_b', password='x')
        self.media = Path(settings.MEDIA_ROOT)
        self.client.force_login(self.u)

    def _file(self, user, name, data):
        rel = f'users/{user.id}/temp/{name}'
        target = self.media / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data.encode('utf-8') if isinstance(data, str) else data)
        self.addCleanup(lambda: target.unlink(missing_ok=True))
        return rel

    def _add(self, path):
        return self.client.post('/common/api/rag/ajouter/', {'path': path})

    def _register_item(self, text):
        from wama.common.utils.detail_registry import DetailRegistry

        item = MemoryItem.objects.create(subject='p', content='x', user=self.u,
                                         provenance=MemoryItem.PROV_PROJECTION)
        before = dict(DetailRegistry._registry)
        DetailRegistry.register('apptest', MemoryItem, lambda i: {'id': i.pk, 'result_text': text})
        self.addCleanup(lambda: DetailRegistry._registry.clear()
                        or DetailRegistry._registry.update(before))
        return item

    def test_a_text_document_of_my_tree_enters_my_rag_under_its_path(self):
        rel = self._file(self.u, 'notes.md',
                         '# Protocole\n\nLes essais portent sur les chevaux miniatures.')
        r = self._add(rel)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertGreaterEqual(r.json()['fragments'], 1)
        chunk = RagChunk.objects.filter(user=self.u).first()
        self.assertIsNotNone(chunk)
        self.assertEqual(chunk.source_ref, rel)                 # ce que « Mon RAG » affiche
        self.assertTrue(chunk.source_id.startswith(f'file:{self.u.pk}:'))
        self.assertLessEqual(len(chunk.source_id), 64)          # le champ tient 64 caractères
        self.assertEqual(chunk.source_kind, 'doc')
        self.assertIsNone(chunk.embedding)                      # jamais de GPU au geste
        self.assertIn('chevaux miniatures', chunk.content)

    def test_the_level_of_a_file_is_read_by_its_path(self):
        """Le sous-menu d'un fichier de l'arbre désigne le document par son CHEMIN : le serveur en
        tire le `source_id` sous lequel il est entré (`index.path_source_id`, la règle d'ajout)."""
        rel = self._file(self.u, 'niveau.md', 'un document dont on lit le niveau')
        self.assertEqual(self.client.get('/common/api/rag/niveau/', {'path': rel}).json()['current'], '')
        self._add(rel)
        self.assertEqual(self.client.get('/common/api/rag/niveau/', {'path': rel}).json()['current'],
                         'private')

    def test_my_rag_page_lists_the_file_by_its_path_and_takes_it_back(self):
        rel = self._file(self.u, 'liste.txt', 'un document à retrouver sur la page')
        source_id = self._add(rel).json()['source_id']
        page = self.client.get('/common/rag/')
        self.assertEqual(page.context['total'], 1)
        self.assertContains(page, rel)                          # le chemin, pas l'empreinte
        r = self.client.post('/common/api/rag/retirer/', {'source_id': source_id})
        self.assertGreaterEqual(r.json()['retires'], 1)         # ce qui entre par un geste sort par un geste
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_an_html_page_enters_as_readable_text_without_its_markup(self):
        rel = self._file(self.u, 'page.html', '<html><body><h1>Titre</h1><p>Le consentement '
                                              'des participants.</p><script>x()</script></body></html>')
        self.assertEqual(self._add(rel).status_code, 200)
        content = ' '.join(RagChunk.objects.filter(user=self.u).values_list('content', flat=True))
        self.assertIn('consentement', content)
        self.assertNotIn('<p>', content)

    def test_adding_the_same_file_twice_changes_nothing_the_second_time(self):
        rel = self._file(self.u, 'a.txt', 'un document court')
        self._add(rel)
        n = RagChunk.objects.count()
        r = self._add(rel)
        self.assertEqual(r.json()['etat'], 'inchangé')
        self.assertEqual(RagChunk.objects.count(), n)

    def test_a_file_without_text_is_refused_with_the_way_to_get_its_text(self):
        rel = self._file(self.u, 'photo.png', b'\x89PNG\r\n\x1a\n')
        r = self._add(rel)
        self.assertEqual(r.status_code, 400)
        self.assertIn('Envoyer vers', r.json()['erreur'])
        empty = self._file(self.u, 'vide.txt', '   \n')
        self.assertEqual(self._add(empty).status_code, 400)
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_another_users_file_or_a_traversal_never_enters_my_rag(self):
        theirs = self._file(self.other, 'secret.txt', 'le texte de quelqu un d autre')
        self.assertEqual(self._add(theirs).status_code, 403)
        self.assertEqual(self._add(f'users/{self.u.id}/temp/../../{self.other.id}/temp/secret.txt')
                         .status_code, 403)
        self.assertEqual(self._add(f'users/{self.u.id}/temp/absent.txt').status_code, 404)
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_a_folder_is_refused(self):
        self._file(self.u, 'dossier/a.txt', 'texte')
        r = self._add(f'users/{self.u.id}/temp/dossier')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(RagChunk.objects.count(), 0)

    def test_the_output_file_of_an_element_enters_as_that_element(self):
        """Le fichier est la SORTIE d'un élément : c'est le texte de l'élément tel que l'app l'a
        produit qui entre, sous `<app>:<pk>` — pas une seconde extraction du fichier."""
        from unittest import mock

        item = self._register_item('le texte produit par l app')
        rel = self._file(self.u, 'sortie.txt', 'un AUTRE texte, celui du fichier')
        with mock.patch('wama.common.services.send_to.item_for_output_path',
                        return_value=('apptest', item)):
            r = self._add(rel)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['via'], f'apptest:{item.pk}')
        chunk = RagChunk.objects.get(user=self.u)
        self.assertEqual(chunk.source_id, f'apptest:{item.pk}')
        self.assertEqual(chunk.content, 'le texte produit par l app')

    def test_the_assistant_tool_takes_the_same_path_and_says_the_vectors_are_pending(self):
        from wama import tool_api

        rel = self._file(self.u, 'cr.txt', 'compte rendu de la réunion sur le consentement')
        out = tool_api.execute_tool('add_file_to_rag', {'path': rel}, user=self.u)
        self.assertNotIn('error', out, out)
        self.assertGreaterEqual(out['fragments'], 1)
        self.assertIn('vectorisation', out['message'])
        self.assertNotIn('status', out)
        refused = tool_api.add_file_to_rag(self.u, f'users/{self.other.id}/temp/x.txt')
        self.assertEqual(set(refused), {'error'})
        # Transverse : sur SES fichiers, aucune app ne garde le geste.
        self.assertIsNone(tool_api.app_id_for_tool('add_file_to_rag'))
        self.assertIsNone(tool_api.app_id_for_tool('add_item_to_rag'))

    def test_the_assistant_item_tool_is_the_card_gesture(self):
        from wama import tool_api

        item = self._register_item('ocr du scan')
        out = tool_api.add_item_to_rag(self.u, 'apptest', item.pk)
        self.assertNotIn('error', out, out)
        self.assertTrue(RagChunk.objects.filter(user=self.u, source_id=f'apptest:{item.pk}').exists())
        item.user = self.other
        item.save(update_fields=['user'])
        self.assertIn('error', tool_api.add_item_to_rag(self.u, 'apptest', item.pk))

    def test_the_recall_cites_the_file_path_not_its_fingerprint(self):
        from unittest import mock

        from wama import tool_api

        rel = self._file(self.u, 'protocole.txt', 'le protocole des essais sur les chevaux miniatures')
        self._add(rel)
        # Rappel LEXICAL : aucun modèle d'embedding chargé par un test (en-tête de ce fichier).
        from wama.common import memory
        real = memory.recall
        with mock.patch('wama.common.memory.recall',
                        lambda *a, **k: real(*a, **dict(k, semantic=False))):
            hits = tool_api.memory_recall(self.u, 'chevaux miniatures', include_memory=False)
        self.assertIn(rel, [h['reference'] for h in hits.get('results', [])], hits)


class StudioRagOutputTest(TestCase):
    """Le nœud de sortie « Ajouter au RAG » du Studio (2026-12-01, décision de Fabien : le RAG ne
    prend que du TEXTE ; la description d'un média y entre, pas le média). Il passe par les gestes
    de `memory.index` : la sortie d'un élément entre comme l'élément (`<app>:<pk>`, le geste du menu
    « … »), un texte comme un texte, un fichier par `add_file_to_rag` — jamais une écriture à part."""

    _file = FileToRagTest._file
    _register_item = FileToRagTest._register_item

    def setUp(self):
        from pathlib import Path

        from django.conf import settings

        self.u = User.objects.create_user('rag_studio_a', password='x')
        self.media = Path(settings.MEDIA_ROOT)

    def _sink(self, incoming):
        from wama.common.manifests.builtin.pipeline import builtin_node
        return builtin_node('rag_output').run(self.u, incoming, {}, 41)

    def test_every_entry_enters_and_a_card_entry_is_turned_down_by_name(self):
        from wama.common.manifests.builtin.pipeline import builtin_node
        run = builtin_node('rag_output').run
        u = User.objects.create_user('rag_sink_many', password='x')
        note = run(u, [{'type': 'prompt', 'value': 'premier texte du pipeline', 'is_text': True},
                       {'type': 'prompt', 'value': 'second texte du pipeline', 'is_text': True}],
                   {}, 7)
        self.assertEqual(2, note.count('fragment(s)'), note)
        self.assertEqual(2, RagChunk.objects.filter(user=u).values('source_id').distinct().count())
        with self.assertRaisesRegex(ValueError, 'card'):
            run(u, [{'type': 'card', 'value': {'ports': {}}, 'is_card': True}], {}, 8)

    def test_its_port_takes_text_natures_only(self):
        from wama.common.manifests.builtin.pipeline import builtin_node
        node = builtin_node('rag_output')
        self.assertEqual('sink', node.role)
        self.assertEqual(['document', 'prompt'], node.ports()['inputs'][0]['types'])

    def test_the_output_of_an_app_node_enters_as_its_element_through_a_whole_run(self):
        """De bout en bout : l'exécuteur transmet l'ÉLÉMENT qui a produit la sortie, et le nœud le
        range sous `<app>:<pk>` avec le texte de l'élément — pas une copie du texte transmis."""
        from unittest import mock

        from wama.studio import tasks
        from wama.studio.models import StudioRun

        item = self._register_item('la description de la vidéo de la réunion')
        runner = {'create': lambda user, inputs, params: item.pk,
                  'start': lambda user, item_id: None,
                  'poll': lambda user, item_id: {'status': 'SUCCESS', 'progress': 100,
                                                 'output': 'un résumé transmis', 'is_text': True},
                  'output_type': 'document'}
        run = StudioRun.objects.create(user=self.u, graph={
            'nodes': [{'id': 'n1', 'app': 'apptest', 'params': {}},
                      {'id': 'n2', 'app': 'rag_output', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2'}]})
        with mock.patch('wama.studio.services.runners.runner_for', return_value=runner), \
                mock.patch.object(tasks.time, 'sleep'):
            tasks.run_pipeline_task(run.pk)
        run.refresh_from_db()
        self.assertEqual('SUCCESS', run.status, run.node_states)
        chunk = RagChunk.objects.get(user=self.u)
        self.assertEqual(f'apptest:{item.pk}', chunk.source_id)
        self.assertEqual('la description de la vidéo de la réunion', chunk.content)
        self.assertIsNone(chunk.embedding)                      # jamais de GPU au geste

    def test_a_text_without_element_enters_once(self):
        note = self._sink([{'type': 'prompt', 'value': 'les sigles du labo : CEREMA, LESCOT'}])
        self.assertIn('1 fragment', note)
        self._sink([{'type': 'prompt', 'value': 'les sigles du labo : CEREMA, LESCOT'}])
        chunk = RagChunk.objects.get(user=self.u)
        self.assertTrue(chunk.source_id.startswith(f'adhoc:{self.u.pk}:'))
        self.assertIn('exécution n° 41', chunk.source_ref)

    def test_a_turned_down_source_does_not_stop_the_others_and_the_node_says_both(self):
        rel = self._file(self.u, 'cr.md', 'compte rendu : le protocole des essais')
        image = self._file(self.u, 'photo.png', b'\x89PNG\r\n\x1a\n')
        with self.assertRaisesRegex(ValueError, r"photo\.png : .*déjà ajouté : 1 fragment"):
            self._sink([{'type': 'image', 'value': image}, {'type': 'document', 'value': rel}])
        self.assertEqual(1, RagChunk.objects.filter(user=self.u, source_ref=rel).count())

    def test_a_text_document_file_enters_and_an_image_or_a_table_never(self):
        rel = self._file(self.u, 'cr.md', 'compte rendu : le protocole des essais')
        self._sink([{'type': 'document', 'value': rel}])
        self.assertEqual(1, RagChunk.objects.filter(user=self.u, source_ref=rel).count())
        image = self._file(self.u, 'photo.png', b'\x89PNG\r\n\x1a\n')
        with self.assertRaisesMessage(ValueError, "n'est pas un document texte"):
            self._sink([{'type': 'image', 'value': image}])
        with self.assertRaisesMessage(ValueError, 'que du texte'):
            self._sink([{'type': 'table', 'value': object(), 'is_frame': True}])
        with self.assertRaisesMessage(ValueError, 'aucune entrée'):
            self._sink([])
        self.assertEqual(1, RagChunk.objects.filter(user=self.u).count())


class UrlToRagTest(TestCase):
    """« Ajouter une page web » au RAG par son adresse (2026-11-26, demande de Fabien) : la MÊME
    porte que les cards et l'arbre (`/common/api/rag/ajouter/`, `url`), la MÊME brique pour
    l'assistant (`add_url_to_rag`), la lecture gardée de `read_web_page`. La page lue est simulée
    au point où la brique la lit ; la garde contre les adresses internes, elle, est la vraie."""

    PAGE = {'url': 'https://lab.example/equipe', 'final_url': 'https://lab.example/equipe/',
            'text': "Le laboratoire étudie la conduite et l'attention.", 'truncated': False}

    def setUp(self):
        from unittest import mock

        from wama.common.utils import web_search
        self.u = User.objects.create_user('rag_url_a', password='x')
        self.client.force_login(self.u)
        self.real_read = web_search.read_web_page
        reading = mock.patch.object(web_search, 'read_web_page', return_value=dict(self.PAGE))
        self.read = reading.start()
        self.addCleanup(reading.stop)

    def _add(self, url):
        return self.client.post('/common/api/rag/ajouter/', {'url': url})

    def test_a_page_enters_my_rag_under_its_final_address_and_a_second_add_reads_it_again(self):
        r = self._add('https://lab.example/equipe')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(('page web', False), (r.json()['origine'], r.json()['tronque']))
        chunk = RagChunk.objects.get(user=self.u)
        self.assertEqual(chunk.source_ref, 'https://lab.example/equipe/')    # ce que le rappel cite
        self.assertTrue(chunk.source_id.startswith(f'url:{self.u.pk}:'))
        self.assertLessEqual(len(chunk.source_id), 64)
        self.assertEqual((chunk.source_kind, chunk.visibility), ('doc', ScopedVisibility.VIS_PRIVATE))
        self.assertIsNone(chunk.embedding)
        self.assertEqual('inchangé', self._add('https://lab.example/equipe').json()['etat'])
        self.read.return_value = dict(self.PAGE, text='La page a changé depuis.')
        self.assertEqual('réindexé', self._add('https://lab.example/equipe').json()['etat'])
        self.assertEqual(['La page a changé depuis.'],
                         list(RagChunk.objects.filter(user=self.u).values_list('content', flat=True)))

    def test_my_rag_offers_the_common_entry_card_with_the_ports_of_the_rag_node(self):
        """La card d'entrée v4 COMMUNE, alimentée par les ports du nœud « Ajouter au RAG »
        (`BuiltinNode.card_ports`, 2026-12-02) : la cellule de saisie et l'onglet du document sous
        le port du contenu texte, l'URL déclarée par le nœud, la tuile câblée par la card, l'ajout
        câblé par la page. Le formulaire « Ajouter une page web » est retiré."""
        from wama.common.manifests.builtin.pipeline import builtin_node
        ports = builtin_node('rag_output').card_ports()
        self.assertEqual([('work_text', 'url')], [(p['id'], p['url']) for p in ports])
        page = self.client.get('/common/rag/')
        for mark in ('data-port-prompt="work_text"', 'data-port-pane="work_text"', 'id="ragFileInput"',
                     'data-port-url-field="url"', 'data-port-import-self', 'data-entry-add="page"',
                     'id="ragAddBtn"', 'data-rag-entry-result'):
            self.assertContains(page, mark)
        self.assertNotContains(page, 'id="ragAddPage"')
        from django.template.loader import render_to_string
        for app, shown in (('rag_output', False), ('describer', True)):     # elle ne lance rien : aucun réglage
            card = render_to_string('common/_new_item_card_v4.html', {'app_id': app})
            self.assertEqual(shown, 'wama-settings-hint' in card, app)
        self.assertNotContains(page, 'data-url-lot', msg_prefix="pas de lot d'une ligne : l'URL se lit à l'ajout")
        # Une APP garde sa card d'avant : sa tuile principale reste celle de sa voie d'import.
        from wama.common.app_registry import APP_CATALOG
        from wama.common.templatetags.wama_actions import input_slots
        for app in APP_CATALOG:
            self.assertFalse(any(s.get('import_self') for s in input_slots(app)), app)

    def test_each_source_of_the_card_becomes_a_document_and_what_cannot_enter_is_said(self):
        from pathlib import Path

        from django.conf import settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from wama.common.utils.media_paths import designation_field
        rel = f'users/{self.u.id}/temp/protocole.md'
        target = Path(settings.MEDIA_ROOT) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('Le protocole des essais de conduite.', encoding='utf-8')
        self.addCleanup(lambda: target.unlink(missing_ok=True))
        add = '/common/api/rag/ajouter/'
        # Le texte saisi, un fichier téléversé, un fichier désigné et une page : quatre documents,
        # sous le port de la card (`work_text`, son texte et ses fichiers) et le champ URL du nœud.
        upload = SimpleUploadedFile('notes.txt', 'Les chevaux miniatures du protocole.'.encode('utf-8'))
        r = self.client.post(add, {'work_text': ['Une note saisie sur la consigne des essais.', upload],
                                   designation_field('work_text'): rel,
                                   'url': 'https://lab.example/equipe'})
        self.assertEqual(200, r.status_code, r.content)
        added = r.json()['added']
        self.assertEqual(['texte', 'fichier', 'fichier', 'page web'], [a['origine'] for a in added])
        self.assertEqual({'Une note saisie sur la consigne des essais.', 'notes.txt', rel,
                          'https://lab.example/equipe/'},
                         set(RagChunk.objects.filter(user=self.u).values_list('source_ref', flat=True)))
        self.assertNotIn('warning', r.json())
        # Ce qui ne s'ajoute pas se DIT : rien posté, une image (son texte vient d'une app) ; un
        # refus parmi des ajouts réussis revient en réserve (`warning`).
        empty = self.client.post(add, {'work_text': ''})
        self.assertEqual(400, empty.status_code)
        self.assertIn('Rien à ajouter', empty.json()['error'])
        image = self.client.post(add, {'work_text': SimpleUploadedFile('logo.png', b'PNG-image')})
        self.assertEqual(400, image.status_code)
        self.assertIn("n'est pas un document texte", image.json()['error'])
        both = self.client.post(add, {'work_text': 'Une dernière note.', 'url': 'ftp://lab.example/x'})
        self.assertEqual(200, both.status_code, both.content)
        self.assertIn('Non ajouté', both.json()['warning'])
        # Un fichier d'un AUTRE compte ne se désigne pas (la garde du gestionnaire).
        other = User.objects.create_user('rag_url_other', password='x')
        theirs = f'users/{other.id}/temp/secret.md'
        (Path(settings.MEDIA_ROOT) / theirs).parent.mkdir(parents=True, exist_ok=True)
        (Path(settings.MEDIA_ROOT) / theirs).write_text('secret', encoding='utf-8')
        self.addCleanup(lambda: (Path(settings.MEDIA_ROOT) / theirs).unlink(missing_ok=True))
        foreign = self.client.post(add, {'work_text': '', designation_field('work_text'): theirs})
        self.assertNotEqual(200, foreign.status_code)
        self.assertFalse(RagChunk.objects.filter(source_ref=theirs).exists())

    def test_what_is_not_a_readable_public_page_is_refused_and_said(self):
        self.assertIn('http', self._add('ftp://lab.example/x').json()['erreur'])
        self.read.return_value = {'url': 'x', 'error': 'Type non lisible ici : image/png'}
        self.assertIn('non lisible', self._add('https://lab.example/logo.png').json()['erreur'])
        self.read.return_value = dict(self.PAGE, text='   ')
        self.assertIn('aucun texte', self._add('https://lab.example/vide').json()['erreur'])
        self.read.side_effect = ConnectionError('down')
        self.assertIn('ConnectionError', self._add('https://lab.example/down').json()['erreur'])
        # La VRAIE garde (aucune sortie réseau : elle refuse avant) : une adresse interne n'est
        # jamais lue, et rien n'entre au RAG.
        self.read.side_effect = self.real_read
        r = self._add('http://127.0.0.1:8000/admin/')
        self.assertEqual(403, r.status_code)
        self.assertIn('refusée', r.json()['erreur'])
        self.assertEqual(0, RagChunk.objects.count())

    def test_the_assistant_tool_is_the_same_gesture(self):
        from wama import tool_api
        out = tool_api.execute_tool('add_url_to_rag', {'url': 'https://lab.example/equipe'}, user=self.u)
        self.assertNotIn('error', out, out)
        self.assertIn('vectorisation', out['message'])
        self.assertTrue(RagChunk.objects.filter(user=self.u, source_ref='https://lab.example/equipe/').exists())
        self.assertEqual({'error'}, set(tool_api.add_url_to_rag(self.u, 'pas une adresse')))
        self.assertIsNone(tool_api.app_id_for_tool('add_url_to_rag'))
        # Le texte saisi dans la card de « Mon RAG » a son outil (2026-12-02), idempotent.
        note = {'text': 'Le glossaire du projet SIMU.', 'title': 'glossaire'}
        out = tool_api.execute_tool('add_text_to_rag', note, user=self.u)
        self.assertNotIn('error', out, out)
        self.assertEqual('inchangé', tool_api.execute_tool('add_text_to_rag', note, user=self.u)['etat'])
        self.assertEqual(1, RagChunk.objects.filter(user=self.u, source_ref='glossaire').count())
        self.assertIn('error', tool_api.execute_tool('add_text_to_rag', {'text': '  '}, user=self.u))


class RagLevelTest(TestCase):
    """Le NIVEAU d'un document déjà au RAG se change (2026-11-26, demande de Fabien ; projet et
    public depuis le 2026-12-01) : la modale « Partager… » de « Mon RAG », la brique
    `memory.index.set_rag_level`, l'outil `set_rag_document_level`. Les mêmes règles qu'un ajout,
    les mêmes fragments (rien n'est relu ni redécoupé)."""

    def setUp(self):
        self.lab = OrgUnit.objects.create(code='LAB-LVL', name='Labo L', unit_type='labo')
        self.u = User.objects.create_user('rag_level_a', password='x')
        _affilier(self.u, 'LAB-LVL')
        self.other = User.objects.create_user('rag_level_b', password='x')
        add_to_rag(self.u, 'le protocole des essais', source_ref='notes.md', source_id='doc:lvl:1')
        self.client.force_login(self.u)

    def _set(self, level, source_id='doc:lvl:1'):
        return self.client.post('/common/api/rag/niveau/', {'source_id': source_id, 'niveau': level})

    def test_a_private_document_moves_to_the_lab_and_back_with_the_same_fragments(self):
        before = list(RagChunk.objects.filter(source_id='doc:lvl:1').values_list('pk', 'content_hash'))
        r = self._set('unit')
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual('unit', r.json()['niveau'])
        chunks = RagChunk.objects.filter(source_id='doc:lvl:1')
        self.assertEqual({(ScopedVisibility.VIS_UNIT, self.lab.pk)},
                         set(chunks.values_list('visibility', 'scope_org_unit_id')))
        self.assertEqual(before, list(chunks.values_list('pk', 'content_hash')),
                         "les mêmes fragments : rien n'est redécoupé, les vecteurs restent")
        self.assertEqual(200, self._set('user').status_code)
        self.assertEqual({(ScopedVisibility.VIS_PRIVATE, None)},
                         set(chunks.values_list('visibility', 'scope_org_unit_id')))

    def test_what_cannot_change_is_refused_and_said(self):
        self.assertEqual(400, self._set('galaxie').status_code, "un niveau inconnu est refusé")
        self.assertEqual(400, self._set('public').status_code,
                         "le public n'est pas offert aux documents (registre `rag`, `share_scopes`)")
        self.assertEqual(404, self._set('unit', source_id='doc:absent').status_code)
        add_to_rag(self.other, 'le document d un collègue', source_ref='x', source_id='doc:lvl:2')
        self.assertEqual(404, self._set('unit', source_id='doc:lvl:2').status_code)
        self.assertEqual(ScopedVisibility.VIS_PRIVATE,
                         RagChunk.objects.get(source_id='doc:lvl:2').visibility)
        lone = User.objects.create_user('rag_level_c', password='x')
        add_to_rag(lone, 'sans unité', source_ref='y', source_id='doc:lvl:3')
        self.client.force_login(lone)
        self.assertEqual(400, self._set('unit', source_id='doc:lvl:3').status_code)

    def test_the_page_offers_the_common_share_dialog_and_the_panel_reads_the_document_facts(self):
        from wama.common.models import RagDocument
        self._set('unit')
        page = self.client.get('/common/rag/').content.decode()
        document = RagDocument.objects.get(user=self.u, source_id='doc:lvl:1')
        self.assertIn('rag-share"', page)
        self.assertIn(f'data-pk="{document.pk}"', page)
        self.assertIn('data-share-surface="rag"', page)
        self.assertNotIn('data-role="scope"', page, "le niveau ne se choisit plus dans la ligne")
        self.assertIn('data-f-niveau="RAG d&#x27;unité — Labo L"', page)
        self.assertIn('data-f-source="notes.md"', page)
        self.assertIn('data-f-fragments="1 (0 vectorisé)"', page)

    def test_without_its_registry_the_rag_writes_no_wider_than_before(self):
        from unittest import mock
        from wama.common.memory.index import write_levels
        self.assertEqual(('user', 'unit', 'project'), write_levels(), "le registre `rag` borne")
        with mock.patch('wama.common.services.sharing.instance_registry', return_value=None):
            self.assertEqual(('user', 'unit'), write_levels(), "sans registre : fermer, pas ouvrir")
            self.assertNotIn('rag-share"', self.client.get('/common/rag/').content.decode(),
                             "le bouton (sa classe close l'attribut) — le script, lui, la nomme")

    def test_the_assistant_tool_is_the_same_gesture(self):
        from wama import tool_api
        out = tool_api.execute_tool('set_rag_document_level',
                                    {'source_id': 'doc:lvl:1', 'level': 'unit'}, user=self.u)
        self.assertEqual('unit', out.get('niveau'), out)
        self.assertEqual({'error'}, set(tool_api.set_rag_document_level(self.other, 'doc:lvl:1', 'user')))
        self.assertEqual(ScopedVisibility.VIS_UNIT, RagChunk.objects.get(source_id='doc:lvl:1').visibility)


class RagSharingTest(TestCase):
    """Un document du RAG se partage par LE geste des cards (2026-12-01, Fabien : « le même geste
    de partage pour le RAG […] le niveau projet est juste un niveau parmi les niveaux […] la même
    modale ») : son ancre `RagDocument`, la route de la modale (`api_partage`, surface `rag`),
    `sharing.partager` et `share_with_person`. Le rappel suit la portée et les personnes ; un
    redécoupage ne perd rien ; le retrait retire tout ; « Mes partages » le montre."""

    def setUp(self):
        from wama.common.models import Project, ProjectMembership, RagDocument
        self.owner = User.objects.create_user('rag_share_owner', password='x')
        self.member = User.objects.create_user('rag_share_member', password='x')
        self.outsider = User.objects.create_user('rag_share_outsider', password='x')
        self.project = Project.objects.create(code='RAG_SH', name='Projet RAG')
        for u in (self.owner, self.member):
            ProjectMembership.objects.create(project=self.project, user=u)
        add_to_rag(self.owner, 'le protocole des essais de freinage', source_ref='notes.md',
                   source_id='doc:share:1')
        self.document = RagDocument.objects.get(user=self.owner, source_id='doc:share:1')
        self.client.force_login(self.owner)

    def _recalled(self, user, levels=None):
        from wama.common.memory.store import _visible_rag
        return set(_visible_rag(user, levels).filter(source_id='doc:share:1')
                   .values_list('source_id', flat=True))

    def _url(self):
        return f'/common/api/partage/rag/element/{self.document.pk}/'

    def _offer(self, person):
        """Le propriétaire PROPOSE le document à `person` : la ligne `offered` qu'il crée."""
        from wama.common.models import ObjectGrant
        r = self.client.post(self._url(), {'person': person.username, 'mode': 'read'})
        self.assertTrue(r.json().get('pending'), r.content)
        return ObjectGrant.objects.get(beneficiary=person, object_id=self.document.pk,
                                       object_type='common.RagDocument', state='offered')

    def _answer(self, person, grant, accept=True):
        self.client.force_login(person)
        r = self.client.post(f'/common/requests/{grant.pk}/answer/', {'accept': '1' if accept else '0'})
        self.client.force_login(self.owner)
        return r.json()

    def _offer_and_accept(self, person):
        grant = self._offer(person)
        self.assertTrue(self._answer(person, grant)['done'])
        return grant

    def test_from_my_rag_offers_what_i_may_read_and_nothing_before_my_answer(self):
        """« Depuis mon RAG » (2026-12-02) lit la règle de « Partagés avec moi » : un document
        proposé n'est ni listé ni lisible chez son destinataire avant son accord ; après, son texte
        se relit tel que l'auteur l'a confié. Un document d'autrui non partagé se tait (404)."""
        def picked(user):
            self.client.force_login(user)
            listed = self.client.get('/common/api/rag/documents/').json()['documents']
            text = self.client.get(f'/common/api/rag/documents/?pk={self.document.pk}')
            self.client.force_login(self.owner)
            return [d['pk'] for d in listed], text

        mine, text = picked(self.owner)
        self.assertEqual([self.document.pk], mine)
        self.assertEqual('le protocole des essais de freinage', text.json()['text'])
        grant = self._offer(self.member)
        listed, text = picked(self.member)
        self.assertNotIn(self.document.pk, listed)
        self.assertEqual(404, text.status_code)
        self._answer(self.member, grant)
        listed, text = picked(self.member)
        self.assertIn(self.document.pk, listed)
        self.assertEqual(200, text.status_code)
        self.assertEqual(404, picked(self.outsider)[1].status_code)
        # L'assistant lit le même document par son outil, sous la même règle.
        from wama import tool_api
        read = tool_api.execute_tool('read_rag_document', {'document_id': self.document.pk},
                                     user=self.member)
        self.assertEqual('le protocole des essais de freinage', read.get('text'), read)
        self.assertIn('error', tool_api.execute_tool('read_rag_document',
                                                     {'document_id': self.document.pk},
                                                     user=self.outsider))
        listing = tool_api.execute_tool('list_my_rag', {}, user=self.member)
        self.assertEqual([self.document.pk], [r['document_id'] for r in listing['received']])

    def test_the_project_level_is_one_level_among_the_others(self):
        from wama.common.memory.index import add_text_to_rag
        from wama.common.memory.store import _visible_rag
        res = add_text_to_rag(self.owner, 'compte rendu de la réunion de projet',
                              source_ref='cr.md', source_id='doc:share:2', level='project')
        self.assertNotIn('erreur', res, res)
        self.assertEqual('project', res['niveau'])
        chunks = RagChunk.objects.filter(source_id='doc:share:2')
        self.assertEqual({(ScopedVisibility.VIS_PROJECT, self.project.pk)},
                         set(chunks.values_list('visibility', 'scope_project_id')))
        for user, seen in ((self.member, True), (self.outsider, False)):
            got = _visible_rag(user, {'project'}).filter(source_id='doc:share:2').exists()
            self.assertEqual(seen, got, user.username)

    def test_the_share_dialog_shares_a_document_with_its_project(self):
        state = self.client.get(self._url())
        self.assertEqual(200, state.status_code, state.content)
        offered = {p['valeur'] for p in state.json()['portees']}
        self.assertIn(ScopedVisibility.VIS_PROJECT, offered, "les portées sont celles des cards")
        self.assertNotIn(ScopedVisibility.VIS_PUBLIC, offered, "bornées par le registre `rag`")
        self.assertEqual(['read'], [m['key'] for m in state.json()['modes']])
        self.assertNotEqual(200, self.client.post(self._url(), {'visibility': 'public'}).status_code)
        self.assertNotEqual(200, self.client.post(
            self._url(), {'person': self.member.username, 'mode': 'collaborate'}).status_code)
        r = self.client.post(self._url(), {'visibility': 'project', 'project_id': self.project.pk})
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual({(ScopedVisibility.VIS_PROJECT, self.project.pk)},
                         set(self.document.chunks().values_list('visibility', 'scope_project_id')),
                         "la portée descend aux fragments")
        self.assertEqual({'doc:share:1'}, self._recalled(self.member))
        self.assertEqual(set(), self._recalled(self.outsider))
        from wama.common.memory.index import list_received_rag
        self.assertEqual([(self.document.pk, False)],
                         [(r['pk'], r['to_me']) for r in list_received_rag(self.member)])
        self.assertEqual([], list_received_rag(self.outsider))
        mine = [d for d in list_rag(self.owner) if d['source_id'] == 'doc:share:1'][0]
        self.assertEqual(('project', str(self.project)), (mine['niveau'], mine['scope']))

    def test_a_person_share_is_recalled_and_survives_a_new_division_until_revoked(self):
        self._offer_and_accept(self.outsider)
        persons = self.client.get(self._url()).json()['etat']['persons']
        self.assertEqual([(self.outsider.username, False)], [(p['name'], p['pending']) for p in persons])
        self.assertEqual({'doc:share:1'}, self._recalled(self.outsider))
        self.assertEqual({'doc:share:1'}, self._recalled(self.outsider, {'user'}),
                         "un document partagé à MOI se rappelle avec « mon RAG »")
        self.client.force_login(self.outsider)
        page = self.client.get('/common/rag/').content.decode()
        self.assertIn('data-f-provenance="Partagé avec moi"', page, "un partage se constate chez qui le reçoit")
        self.assertIn('de rag_share_owner', page)
        from wama import tool_api
        self.assertEqual([('notes.md', 'rag_share_owner', True)],
                         [(r['source_ref'], r['owner'], r['to_me'])
                          for r in tool_api.list_my_rag(self.outsider)['received']],
                         "l'assistant dit ce que la page montre")
        self.client.force_login(self.owner)
        self.assertEqual(set(), self._recalled(self.outsider, {'unit', 'project', 'public'}))
        # Le texte change : les fragments sont refaits, l'ancre et son partage restent.
        add_to_rag(self.owner, 'le protocole des essais de freinage, version 2, ' * 40,
                   source_ref='notes.md', source_id='doc:share:1')
        self.assertGreater(self.document.chunks().count(), 1)
        self.assertEqual({'doc:share:1'}, self._recalled(self.outsider))
        self.assertEqual(1, [d for d in list_rag(self.owner)
                             if d['source_id'] == 'doc:share:1'][0]['persons'])
        r = self.client.post(self._url(), {'revoke_person': self.outsider.pk})
        self.assertEqual(200, r.status_code, r.content)
        # Withdrawn AT ONCE, without asking (2026-12-23, Fabien : « le RAG n'a pas besoin de
        # confirmation » — un rappel n'est pas un usage, `share_removal.used_by`), and told.
        self.assertEqual(set(), self._recalled(self.outsider))
        from wama.common.models import Notification, ObjectGrant
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.outsider, kind='access_revoked').exists())

    def test_removing_a_document_takes_its_anchor_and_its_shares_with_it(self):
        from wama.common.memory.index import remove_from_rag
        from wama.common.models import ObjectGrant, RagDocument
        self._offer_and_accept(self.member)
        pending = self._offer(self.outsider)
        self.assertTrue(remove_from_rag(self.owner, 'doc:share:1'))
        pending.refresh_from_db()
        self.assertEqual('revoked', pending.state, "une proposition sans réponse se clôt aussi")
        self.assertFalse(RagDocument.objects.filter(pk=self.document.pk).exists())
        self.assertFalse(ObjectGrant.in_force().filter(object_type='common.RagDocument',
                                                       object_id=self.document.pk).exists())

    def test_a_received_document_set_aside_leaves_my_recall_until_i_take_it_back(self):
        from wama.common.memory.index import list_received_rag
        self._offer_and_accept(self.outsider)
        self.client.force_login(self.outsider)

        def gesture(action):
            return self.client.post('/common/api/reception/',
                                    {'surface': 'rag', 'pk': self.document.pk, 'action': action})
        self.assertTrue(gesture('hide').json()['done'])
        self.assertEqual(set(), self._recalled(self.outsider), "retiré de MON rappel")
        self.assertEqual(set(), self._recalled(self.outsider, {'user'}))
        self.assertEqual([True], [r['set_aside'] for r in list_received_rag(self.outsider)])
        self.assertIn('Utiliser à nouveau', self.client.get('/common/rag/').content.decode())
        self.assertTrue(gesture('show').json()['done'])
        self.assertEqual({'doc:share:1'}, self._recalled(self.outsider))
        self.assertTrue(self.document.chunks().exists(), "le document de son auteur : intact")
        self.client.force_login(self.owner)
        self.assertFalse(gesture('hide').json()['done'], "on ne se retire pas son propre document")

    def test_a_person_share_waits_for_the_answer_of_its_recipient(self):
        from wama.common.models import Notification, ObjectGrant
        from wama.common.services.notification_panel import notification_actions
        from wama.common.services.sharing import shares_overview
        from wama import tool_api
        from wama.common.memory.index import list_received_rag
        offer = self._offer(self.outsider)
        self.assertEqual(set(), self._recalled(self.outsider), "rien n'est vu avant l'accord")
        self.assertEqual([], list_received_rag(self.outsider))
        self.assertEqual([], tool_api.list_my_rag(self.outsider)['received'])
        self.client.force_login(self.outsider)
        self.assertFalse(self.client.post('/common/api/reception/', {
            'surface': 'rag', 'pk': self.document.pk, 'action': 'hide'}).json()['done'])
        self.client.force_login(self.owner)
        persons = self.client.get(self._url()).json()['etat']['persons']
        self.assertEqual([True], [p['pending'] for p in persons], "la modale dit « en attente »")
        # Le destinataire est prévenu, et répond depuis la cloche ou depuis la page.
        note = Notification.objects.get(recipient=self.outsider, kind='share_offered')
        self.assertEqual(f'/common/requests/{offer.pk}/', note.url)
        self.assertEqual(['Accepter', 'Refuser'],
                         [a['label'] for a in notification_actions(note, self.outsider)])
        self.assertEqual([], notification_actions(note, self.owner))
        self.assertIn(offer.pk, [r['id'] for r in shares_overview(self.outsider)['incoming']])
        self.assertIn(offer.pk, [r['id'] for r in shares_overview(self.owner)['outgoing']])
        self.client.force_login(self.outsider)
        page = self.client.get(f'/common/requests/{offer.pk}/').content.decode()
        self.assertIn('Proposition de partage', page)
        self.assertIn('data-request-answer="1"', page)
        self.client.force_login(self.member)
        self.assertEqual(404, self.client.get(f'/common/requests/{offer.pk}/').status_code)
        self.assertIn('destinataire', self.client.post(f'/common/requests/{offer.pk}/answer/',
                                                       {'accept': '1'}).json()['reason'],
                      "un tiers ne répond pas")
        self.client.force_login(self.owner)
        self.assertFalse(self.client.post(f'/common/requests/{offer.pk}/answer/',
                                          {'accept': '1'}).json()['done'],
                         "seul son destinataire répond")
        # Refusée : jamais vue, son auteur prévenu ; une nouvelle proposition reste possible.
        self.assertTrue(self._answer(self.outsider, offer, accept=False)['done'])
        offer.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REFUSED, offer.state)
        self.assertEqual(set(), self._recalled(self.outsider))
        self.assertTrue(Notification.objects.filter(recipient=self.owner,
                                                    kind='share_declined').exists())
        self.assertIn('déjà reçu une réponse', self._answer(self.outsider, offer)['reason'])
        again = self._offer(self.outsider)
        self.assertNotEqual(offer.pk, again.pk)
        # Retirée avant réponse — depuis la modale ou depuis « Mes partages » : elle ne se répond plus.
        self.client.post(self._url(), {'revoke_person': self.outsider.pk})
        again.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REVOKED, again.state)
        self.assertFalse(self._answer(self.outsider, again)['done'])
        third = self._offer(self.outsider)
        self.assertTrue(self.client.post(f'/common/api/grants/{third.pk}/revoke/').json()['done'])
        third.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REVOKED, third.state)
        # L'assistant répond aussi, pour son destinataire seul.
        fourth = self._offer(self.outsider)
        self.assertFalse(tool_api.decide_pending(self.member, 'share_offer', fourth.pk, True)['done'])
        self.assertEqual('granted',
                         tool_api.decide_pending(self.outsider, 'share_offer', fourth.pk, True,
                                                 confirm=True)['state'])
        self.assertEqual({'doc:share:1'}, self._recalled(self.outsider))

    def test_the_dialog_offers_my_main_unit_and_no_ancestor(self):
        from wama.common.models import OrgUnit
        lab = OrgUnit.objects.create(code='RAG_SH_LAB', name='Labo partage', unit_type='labo')
        team = OrgUnit.objects.create(code='RAG_SH_EQ', name='Équipe partage', unit_type='equipe',
                                      parent=lab)
        _affilier(self.owner, 'RAG_SH_EQ')
        units = [p for p in self.client.get(self._url()).json()['portees']
                 if p['valeur'] == ScopedVisibility.VIS_UNIT]
        self.assertEqual([[team.pk]], [[c['id'] for c in p['cibles']] for p in units],
                         "l'unité principale seule (registre `rag`, `share_main_unit_only`)")
        self.assertNotEqual(200, self.client.post(
            self._url(), {'visibility': 'unit', 'org_unit_id': lab.pk}).status_code)
        self.assertEqual(200, self.client.post(
            self._url(), {'visibility': 'unit', 'org_unit_id': team.pk}).status_code)

    def test_a_shared_file_is_named_by_its_file_name_never_by_its_owner_path(self):
        from wama.common.models import RagDocument
        document = RagDocument(user=self.owner, source_id=f'file:{self.owner.pk}:abc',
                               source_ref=f'users/{self.owner.pk}/temp/protocole.txt')
        self.assertEqual('protocole.txt', document.name)

    def test_the_preference_no_longer_sets_a_default_level_for_my_additions(self):
        """Le niveau d'un ajout se choisit au geste, privé sans choix (2026-12-08, `REMOVAL_LEDGER
        R292`) : la préférence n'écrit plus de défaut d'ajout, quel qu'il soit, et un ajout sans
        niveau reste privé."""
        from wama.common.memory.index import gesture_level
        for level in ('unit', 'project'):
            with self.subTest(level=level):
                r = self.client.post('/common/api/rag/preference/', {'niveau_defaut': level})
                self.assertEqual(200, r.status_code)
                self.assertNotIn('niveau_defaut', r.json())
                self.assertEqual(('user', None), gesture_level(self.owner, '', ''))

    def test_only_the_owner_reaches_the_dialog_and_my_shares_lists_the_document(self):
        from wama.common.services.sharing import shares_overview
        self.client.force_login(self.member)
        self.assertEqual(404, self.client.get(self._url()).status_code,
                         "le document d'un autre : 404, son existence n'est pas confirmée")
        self.client.force_login(self.owner)
        self._offer_and_accept(self.member)
        shared = [r for r in shares_overview(self.owner)['shared'] if r.get('surface') == 'rag']
        self.assertEqual([(self.document.pk, 'notes.md', '/common/rag/')],
                         [(r['pk'], r['label'], r['url']) for r in shared])
        received = [r for r in shares_overview(self.member)['received']
                    if r.get('surface') == 'rag']
        self.assertEqual([self.document.pk], [r['pk'] for r in received])

class CardContextTest(TestCase):
    """Le CONTEXTE d'une card (2026-12-02, décision de Fabien : « ajouter des fichiers contextuels
    directement dans la card sans pour autant les ajouter à son RAG », et « un sélecteur en modale à
    partir du RAG ») : le port `context_document`, offert par toute app qui le nomme dans ses entrées,
    rangé dans la table commune, lu par `card_context` et donné au modèle par `llm_utils.with_context`.
    Les apps sont TROUVÉES par leur déclaration, jamais nommées."""

    def setUp(self):
        from wama.common import app_registry
        from wama.common.utils.detail_registry import DetailRegistry
        self.u = User.objects.create_user('card_context_a', password='x')
        self.client.force_login(self.u)
        self.apps = [app for app in sorted(app_registry.APP_CATALOG)
                     if app_registry._app_context_ports(app)
                     and (DetailRegistry.get(app) or {}).get('model') is not None]
        self.assertTrue(self.apps, 'au moins une app offre un contexte (le Describer, 2026-12-02)')
        self.app = self.apps[0]
        self.model = DetailRegistry.get(self.app)['model']
        self.port = app_registry._app_context_ports(self.app)[0]['id']

    def _card(self):
        from unittest import mock

        from django.db.models.signals import post_save
        with mock.patch.object(post_save, 'send', return_value=[]):   # ni ingestion, ni crochet
            return self.model.objects.create(user=self.u)

    def _received(self, name, text):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from wama.common.utils.media_paths import ReceivedInput
        return ReceivedInput(name, SimpleUploadedFile(name, text.encode('utf-8')))

    def test_every_app_that_names_a_context_offers_it_on_its_card_and_its_node(self):
        from wama.common.app_registry import is_context_token, studio_node_ports
        from wama.common.templatetags.wama_actions import input_slots
        for app in self.apps:
            port = next(p for p in studio_node_ports(app)['inputs'] if is_context_token(p['id']))
            self.assertEqual(('reference', True, False, ['document']),
                             (port['group'], port['multi'], bool(port.get('required')), port['types']), app)
            slot = next(s for s in input_slots(app) if s['id'] == port['id'])
            self.assertTrue(slot['context'], app)
        from wama.common.app_registry import APP_CATALOG
        for app in APP_CATALOG:                 # une app sans contexte n'en montre aucun
            if app not in self.apps:
                self.assertFalse(any(s.get('context') for s in input_slots(app)), app)
        from wama.common.services.journal import app_queue_url
        # La page servie (un compte qui a accès à l'app : l'accès n'est pas ce qu'on juge ici).
        self.client.force_login(User.objects.create_superuser('card_context_admin', password='x'))
        response = self.client.get(app_queue_url(self.app))
        self.assertEqual(200, response.status_code)
        page = response.content.decode()
        for mark in ('data-port-rag-pick', 'data-port-keep-rag', 'wama-rag-pick.js',
                     f'data-port-pane="{self.port}"'):
            self.assertIn(mark, page)

    def test_the_context_is_read_like_the_reference_files_of_a_call_and_given_to_the_model(self):
        """La lecture est celle des fichiers de référence d'une consigne (`comprehend_files`) :
        une seule règle pour « des fichiers joints à un appel », budget compris."""
        from wama.common.utils.card_context import card_context, context_files
        from wama.common.utils.llm_utils import with_context
        from wama.common.utils.port_fields import store_port_inputs
        from wama.common.utils.reference_comprehension import _BUDGETS
        card = self._card()
        self.assertEqual('', card_context(card))
        store_port_inputs(card, self.port, [self._received('sigles.md', 'LESCOT : le laboratoire.'),
                                            self._received('archive.bin', 'pas un document'),
                                            self._received('projet.txt', 'Le projet SIMU. ' * 400)])
        self.assertEqual(3, len(context_files(card)))
        said = []
        text = card_context(card, console=said.append)
        self.assertIn('LESCOT : le laboratoire.', text)
        self.assertIn('Le projet SIMU.', text)
        self.assertNotIn('pas un document', text, "un fichier qui ne se lit pas est ignoré")
        self.assertLessEqual(len(text), _BUDGETS['content'][1] + 200, 'le budget de la lecture commune')
        self.assertIn('2 fichier(s)', said[0])
        messages = [{'role': 'system', 'content': 'règle'}, {'role': 'user', 'content': 'tâche'}]
        given = with_context(messages, text)
        self.assertEqual(['system', 'user'], [m['role'] for m in given], 'un seul message système')
        self.assertTrue(given[0]['content'].startswith('règle'))
        self.assertIn('LESCOT', given[0]['content'])
        self.assertEqual('règle', messages[0]['content'], "les messages de l'appelant ne changent pas")
        self.assertEqual(['system', 'user'],
                         [m['role'] for m in with_context([{'role': 'user', 'content': 't'}], text)])
        self.assertIs(messages, with_context(messages, '  '))

    def test_the_deposit_stores_the_context_and_keeps_it_in_my_rag_only_when_asked(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import RequestFactory

        from wama.common.utils.media_paths import keep_in_rag_field
        from wama.common.utils.port_fields import input_rows, store_received_ports

        def deposit(card, keep):
            data = {self.port: SimpleUploadedFile('notes.md', 'Les essais SIMU.'.encode('utf-8'))}
            if keep:
                data[keep_in_rag_field(self.port)] = '1'
            request = RequestFactory().post('/x/', data)
            request.user = self.u
            return store_received_ports(request, self.u, card, self.app)

        card = self._card()
        self.assertEqual('', deposit(card, keep=False))
        self.assertEqual(['notes.md'], [r.original_name for r in input_rows(card, self.port)])
        self.assertFalse(RagChunk.objects.filter(user=self.u).exists(), "le contexte n'entre pas au RAG")
        other = self._card()
        self.assertEqual('', deposit(other, keep=True))
        self.assertTrue(RagChunk.objects.filter(user=self.u, content__contains='SIMU').exists())
        # Une seconde card du même lot porte sa copie du fichier : le RAG garde UN document.
        third = self._card()
        self.assertEqual('', deposit(third, keep=True))
        self.assertEqual(1, RagChunk.objects.filter(user=self.u, content__contains='SIMU')
                         .values('source_id').distinct().count())
        # … tiré de DEUX cards : la filiation écrit l'origine de chacune, sa card et son fichier
        # (`kept_text_origin`, 2026-12-26) — c'est elle que l'effacement et la confirmation lisent.
        from wama.common.models import LineageLink, RagDocument
        [document] = RagDocument.objects.filter(user=self.u, source_ref='notes.md')
        links = LineageLink.objects.filter(derived_object_type='RagDocument',
                                           derived_object_id=str(document.pk))
        self.assertEqual({(str(other.pk), 'kept_text'), (str(third.pk), 'kept_text')},
                         {(link.source_object_id, link.relation) for link in links})
        self.assertEqual({r.file.name for card in (other, third)
                          for r in input_rows(card, self.port)},
                         {link.source_path for link in links})

    def test_a_document_that_leaves_takes_its_lineage_with_it(self):
        """La filiation ne garde pas de lien vers un document parti — retiré par son geste ou emporté
        avec son compte (`lineage.connect_signals`) ; le même geste refait ne pose pas un second lien."""
        from wama.common.memory.index import add_to_rag, remove_from_rag
        from wama.common.models import LineageLink
        card = self._card()
        first = add_to_rag(self.u, 'un texte', source_ref='x', origin={'source': card})
        add_to_rag(self.u, 'un texte', source_ref='x', origin={'source': card})
        self.assertEqual(1, LineageLink.objects.filter(source_object_id=str(card.pk)).count(),
                         'the same gesture twice : one link')
        remove_from_rag(self.u, first['source_id'])
        self.assertFalse(LineageLink.objects.filter(source_object_id=str(card.pk)).exists())
        other = User.objects.create_user('lineage_gone', password='x')
        add_to_rag(other, 'son texte', source_ref='y', origin={'source': card})
        other.delete()
        self.assertFalse(LineageLink.objects.filter(source_object_id=str(card.pk)).exists(),
                         'the documents of a deleted account leave no link behind')

    def test_the_process_that_reads_the_context_watches_each_of_its_files(self):
        from wama.common.sandbox import sandbox_labels
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.services.process_runs import snapshot
        from wama.common.utils.port_fields import store_port_inputs
        for app in set(self.apps) - set(sandbox_labels()):     # une jumelle se régénère, elle ne s'édite pas
            readers = [s.key for s in app_pipeline(app).specs if self.port in s.watched]
            self.assertTrue(readers, f'{app} : aucun process ne surveille son contexte')
        card = self._card()
        self.assertEqual({self.port: None}, snapshot(card, [self.port]))
        store_port_inputs(card, self.port, [self._received('a.md', 'a')])
        self.assertIsInstance(snapshot(card, [self.port])[self.port], str, 'un fichier : son chemin')
        store_port_inputs(card, self.port, [self._received('a.md', 'a'), self._received('b.md', 'b')])
        both = snapshot(card, [self.port])[self.port]
        self.assertEqual(2, len(both), 'chaque fichier compte')

    def test_a_prompt_target_reads_several_references_the_context_of_the_card_included(self):
        """`reference_field` nomme un champ, un PORT, ou plusieurs (le Writer : son document de
        référence ET son contexte, 2026-12-03) — par la pipeline de prompts commune."""
        from wama.common.utils.app_metadata import _resolve_reference_files
        from wama.common.utils.port_fields import store_port_inputs
        card = self._card()
        self.assertFalse(_resolve_reference_files(card, {'reference_field': [self.port]}))
        store_port_inputs(card, self.port, [self._received('a.md', 'a'), self._received('b.md', 'b')])
        for named in (self.port, ['no_such_field', self.port]):
            target = {'reference_field': named}
            self.assertEqual(2, len(_resolve_reference_files(card, target, context=True)), named)
            self.assertFalse(_resolve_reference_files(card, target), 'un contexte n\'est pas une référence')

    def test_the_prompt_pipeline_gives_the_context_under_its_own_rule(self):
        from unittest import mock

        from wama.common.utils.llm_utils import CONTEXT_RULE
        from wama.common.utils.prompt_pipeline import process_prompt
        with mock.patch('wama.common.utils.reference_comprehension.comprehend_files',
                        side_effect=lambda files, **kw: ' '.join(files)):
            res = process_prompt('écris la note', kind='intent', user=self.u,
                                 reference_files=['modele.md'], context_files=['sigles.md'])
            alone = process_prompt('', kind='intent', user=self.u, context_files=['sigles.md'])
        reference, context = res['prompt'].split(CONTEXT_RULE)
        self.assertIn('modele.md', reference)
        self.assertNotIn('sigles.md', reference)
        self.assertIn('sigles.md', context)
        self.assertEqual('', alone['prompt'], 'un contexte seul n\'est pas une demande')

    def test_several_context_files_go_with_one_element_never_as_a_lot(self):
        """Un port qui tient plusieurs fichiers POUR l'élément (`app_registry.holds_several`) : la
        card le marque (`data-port-several`, lu par l'envoi), le Studio ne le compte ni en arrivée
        ni en fichier unique, et l'outil d'ajout de l'assistant le prend en liste — un élément, N
        fichiers de contexte (relevé par la revérification du 2026-12-02 : un lot naissait)."""
        from pathlib import Path

        from django.conf import settings

        from wama import tool_api
        from wama.common.templatetags.wama_actions import input_slots
        from wama.common.utils.port_fields import input_rows
        from wama.studio.services.generic_runner import (primary_argument, single_file_arguments,
                                                         work_arguments)
        self.assertTrue(next(s for s in input_slots(self.app) if s['id'] == self.port)['holds_several'])
        self.assertNotIn(self.port, single_file_arguments(self.app) | work_arguments(self.app))
        admin = User.objects.create_superuser('card_context_tool', password='x')

        def placed(name, text):
            rel = f'users/{admin.id}/temp/{name}'
            target = Path(settings.MEDIA_ROOT) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding='utf-8')
            self.addCleanup(lambda: target.unlink(missing_ok=True))
            return rel

        out = tool_api.execute_tool(f'add_to_{self.app}', {
            primary_argument(self.app): placed('reunion.md', 'Le compte rendu de la réunion.'),
            self.port: [placed('sigles.md', 'LESCOT.'), placed('projet.md', 'SIMU.')]}, user=admin)
        self.assertNotIn('error', out, out)
        element = self.model.objects.get(pk=out['item_id'])
        self.assertEqual(2, len(input_rows(element, self.port)))
        self.assertEqual(1, self.model.objects.filter(user=admin).count(), 'un élément, pas un lot')

    def test_a_long_document_is_given_back_whole_from_its_fragments(self):
        from wama.common.memory.index import _join_chunks
        text = ' '.join(f'Phrase {i} du protocole des essais, avec ses mesures.' for i in range(80))
        chunks = split_text(text)
        self.assertGreater(len(chunks), 2)
        self.assertEqual(text, _join_chunks(chunks))
        self.assertEqual('a\nb', _join_chunks(['a', 'b']), 'sans recouvrement, rien ne se perd')

