# WAMA_MEMORY.md — Mémoire & RAG : référence unique du domaine

> **Statut : CONSTRUIT ET OUVERT AUX UTILISATEURS** (mis à jour 2026-08-22). Jalons 1-14 livrés
> — le 12 (outillage assistant list/detail, `list_my_items` / `get_item_detail`) le 2026-09-11,
> cf. tableau §10 ; reste la dépréciation des `get_<app>_status` (§9ter) *(corrigé le 2026-10-31)* —
> brique `wama/common/memory/`, journal `/common/journal/`, `memory_recall` **hybride** (résidence
> de l'embedder — `qwen3-embedding:4b` depuis le 2026-10-19, §7 — arbitrée par le gouverneur), 25 souvenirs dev-ai en file de revue, **entrée au RAG
> par GESTE avec niveaux user/labo** (§7ter) et, depuis le 2026-08-22, **ses SURFACES** :
> entrée « Ajouter au RAG » du menu « … » (card, sélection, arbre de fichiers — donc toutes les
> apps, sans une ligne par app ; le bouton de l'inspecteur, doublon, est retiré le 2026-11-01) +
> page **« Mon RAG »** `/common/rag/` (défauts de niveaux, liste, retrait, état des vecteurs).
> ⚠ Le RAG reste **vide tant que personne n'a cliqué** — c'est l'état **voulu** : le balayage
> initial a été purgé (939 → 0) et il n'existe aucune autre porte d'écriture.
> Il remplace, pour ce domaine, les intentions
> dispersées dans `PROJECT_STATUS §6`, `ROADMAP §16.2/§16.7` et `docs/construction/archive/WAMA_Vision_Complet_v2.md §11`
> (le doc de vision actuel, `docs/construction/mondes/WAMA_VISION_COMPLET.md §5.5`, reflète le substrat réel)
> — qui restent valables sur le *pourquoi* mais sont **périmés sur le substrat** (ils disent
> ChromaDB, voir §7).
>
> **La vue de CHAÎNE COMPLÈTE** (prompt + RAG + mémoire, par surface, confrontée au code — et la
> distinction des TROIS axes de « niveaux ») vit dans **`WAMA_LLM.md`**, en un seul
> exemplaire. Ce document-ci reste la référence du SUBSTRAT (modèles, opérations, gouvernance).

---

## 1. Le besoin, en trois usages qui n'en font qu'un

| Usage | Qui produit | Exemple |
|---|---|---|
| **Auto-amélioration** — wama-dev-ai se souvient d'une session à l'autre | wama-dev-ai | « le backend Qwen3-ASR casse à l'import, piste = conflit deps » |
| **Assistant IA** — l'assistant connaît l'utilisateur et son contexte | assistant (`tool_api.py`) | « Fabien travaille en FR, exporte toujours en PDF » |
| **Mémoire de travail utilisateur** — WAMA se souvient de ce que l'utilisateur y a fait | runtime WAMA | « la transcription du 12/08 a été corrigée à la main puis exportée » |
| **RAG** — retrouver un fragment d'un document possédé | indexation médiathèque / corpus | « que dit le protocole d'expérimentation sur les sections ? » |

Ces quatre usages n'ont **qu'un seul mécanisme** : *retrouver le bon morceau de texte, pour le bon
utilisateur, au bon moment*. Ils diffèrent par la **provenance** et le **cycle de vie**, pas par la
technique. D'où : **une brique, `wama/common/memory/`** — pas un module RAG + un module mémoire.

## 2. Le point qui décide tout : WAMA possède déjà la gouvernance

`OrgUnit` + `Project` + `ScopedVisibility` + `scoped_visible_q()` (`common/models.py:293`, `:392`, `:575`, `:596` — remesuré le 2026-10-31)
implémentent **déjà** la hiérarchie université → labo/service → équipe → utilisateur, plus un scope
`project` qui traverse les organisations. Le docstring d'`OrgUnit` le dit : « COLONNE VERTÉBRALE
unique : sert **l'héritage RAG**, les scopes de partage ET le gating d'accès. »

Conséquence directe : **un rappel mémoire est une queryset Django avec `scoped_visible_q(user)`
appliqué.** La hiérarchie RAG de la vision §11 n'est pas à construire — elle est héritée d'un
mixin. C'est la raison n°1 de ne pas adopter un framework tiers : aucun ne connaît ce modèle, et
l'adopter reviendrait à monter **un second modèle de scope à côté du vrai**.

Corollaire de séquencement : la vision §11 imposait « RAG utilisateur d'abord, extension aux
niveaux org **seulement si** la valeur est démontrée ». Cette prudence portait sur le coût de
*construire* la hiérarchie. Ce coût est nul ici. La prudence se déplace donc sur l'**usage**
(n'indexer au niveau labo que ce qu'un humain y a explicitement mis), pas sur le schéma.

## 3. Deux natures, un substrat — et pourquoi deux tables

| | **Souvenir** (`MemoryItem`) | **Fragment** (`RagChunk`) |
|---|---|---|
| Est | un fait, un événement, une procédure | un morceau d'un document source |
| Re-dérivable ? | **NON** — perdu = perdu | **OUI** — on réindexe la source |
| Purge automatique | **INTERDITE** | normale (réindexation) |
| Fenêtre de validité | oui (`valid_from`/`valid_to`) | non (le document fait foi) |

**Pourquoi deux tables et pas un discriminateur.** Leurs cycles de vie sont opposés : l'un se
reconstruit, l'autre jamais. Le 2026-08-19, une purge ciblée de candidats de prospection a
**détruit 13 évaluations LLM** parce que deux natures cohabitaient dans la même table (GPU dépensé
pour rien ; garde posée aux 3 purges). Séparer physiquement rend l'accident **impossible**, pas
seulement improbable. Elles partagent un mixin abstrait `Embedded` et **une seule** fonction
`recall()`.

## 4. Modèle de données

> **Où vivent les modèles** : dans **`wama/common/models.py`**, pas dans la brique — même
> précédent que `RunOutcome` (modèle dans `models.py`, logique dans `common/services/`). Les
> loger dans `common/memory/` imposerait un import circulaire avec `ScopedVisibility` sans rien
> gagner. La brique `common/memory/` ne porte que la logique.

```python
# wama/common/models.py  (à la suite de RunOutcome)

class Embedded(models.Model):            # ABSTRAIT — le socle vectoriel commun
    content          = TextField()       # VERBATIM. Jamais résumé, jamais paraphrasé à l'écriture.
    content_hash     = CharField(64, db_index=True)      # dédup exacte, avant tout appel LLM
    embedding        = VectorField(dimensions=1024, null=True)   # pgvector
    embedding_model  = CharField(64)     # 'qwen3-embedding:4b' — un changement de modèle = réindex, pas une
                                         # corruption silencieuse (espaces vectoriels différents)
    created_at, updated_at
    class Meta: abstract = True

class MemoryItem(Embedded, ScopedVisibility):            # LE SOUVENIR
    kind        = 'semantic' | 'episodic' | 'procedural'   # ('emotional' RÉSERVÉ, cf. §8)
    user        = FK(auth.User, null=True)               # à qui appartient le souvenir
    subject     = CharField(128, db_index=True)          # de quoi ça parle (app, model_key, thème)
    source_app, source_object_type, source_object_id     # d'où il vient (projection §5)
    provenance  = 'projection' | 'assistant' | 'dev-ai' | 'human'   # OBLIGATOIRE
    confidence  = Float(null=True)       # None pour un fait mécanique — pas de faux chiffre
    valid_from, valid_to                 # périmé => on INVALIDE, on n'écrase jamais
    superseded_by = FK('self', null=True)   # merge : on chaîne, on ne détruit pas
    approved_at, approved_by             # HITL — None = invisible au rappel (§6)
    salience    = Float(default=0.0)     # dérivé de RunOutcome, RECALCULABLE (§8)

class RagChunk(Embedded, ScopedVisibility):              # LE FRAGMENT
    source_kind = 'media' | 'manifest' | 'corpus' | 'doc'
    source_id, source_ref                # identifiant + chemin/URL + offset
    ordinal                              # position dans la source (restitution du contexte)
    indexed_at
```

⚠ **Piège connu — visibilité dénormalisée.** La visibilité d'un `RagChunk` est une **copie** de
celle de sa source (jointure à la volée impossible : les sources sont hétérogènes). Elle doit donc
être rafraîchie quand la source change de visibilité, sinon un fragment reste partagé après que le
média a été repassé en privé. Un signal sur le changement de `visibility` de la source est
**obligatoire**, pas optionnel.

## 5. Les cinq opérations

Vocabulaire emprunté à **memorywire** (arXiv 2606.01138) : c'est le seul travail sérieux de
normalisation du domaine (5 opérations × 4 types, interface `MemoryStore`, canal HITL). On en prend
**la forme du contrat, pas la dépendance** — v0.4 par un chercheur isolé, qui se réserve de casser
le format jusqu'en v0.5. Adopter la forme rend un adaptateur externe possible plus tard sans rien
réécrire ; adopter le paquet nous accrocherait à un format instable.

```python
remember(content, *, kind, user, scope, provenance, embed=True, ...) -> MemoryItem
recall(query, *, user, kinds=None, k=8, include_rag=True, semantic=True) -> list[Hit]
forget(item, *, reason, hard=False)   # DÉFAUT = invalidation (valid_to). hard=True réservé au RGPD.
merge(items)                          # PROPOSE une fusion. N'applique JAMAIS.
expire()                              # applique les TTL déclarés. N'atteint jamais un item approuvé.

reindex(*, lot=64, modeles_obsoletes=False)   # ENTRETIEN, pas une 6e opération du contrat
```

### 5bis. Écrire n'est PAS vectoriser — discipline GPU (incident 2026-08-20)

**Ce qui s'est passé.** Le smoke du jalon 3 a lancé une quinzaine d'appels d'embedding sur l'Ollama
de l'hôte, parce que `remember()` vectorisait **obligatoirement** à l'écriture. L'hôte Windows a
crashé pendant la séance. La causalité n'est pas établie — la piste retenue reste une instabilité
sous l'OS, et la datation se fait sur hwlog, pas sur l'event 6008 — mais ces appels tombaient dans
la catégorie que la règle d'exploitation interdit (chargements Ollama enchaînés hors action
explicite de l'utilisateur). Un smoke ne doit jamais charger un modèle sur la machine de quelqu'un.

**La correction n'est pas une précaution, c'est une meilleure conception.** Écrire et vectoriser
sont deux gestes distincts : le premier ne doit jamais échouer ni attendre, le second peut se faire
plus tard et **par lot**. Trois points, portés par le code et non par la vigilance :

1. **`remember(..., embed=False)`** écrit sans toucher au GPU (`embedding=NULL`). Obligatoire pour
   la projection en masse (jalon 4 : un appel Ollama par `RunOutcome` serait absurde là où un lot
   en fait un seul), pour les tests, et quand le GPU est occupé.
2. **`recall(..., semantic=False)`** rappelle en lexical seul, sans embarquer la requête.
3. **`reindex()`** est le complément OBLIGATOIRE du point 1 : sans lui, une écriture sans vecteur
   resterait introuvable en sémantique pour toujours. C'est **le seul endroit** où la mémoire
   sollicite le GPU en volume — à déclencher explicitement, jamais dans une requête utilisateur.
   `modeles_obsoletes=True` reprend aussi les lignes vectorisées par un autre modèle : c'est ce
   qui rend une bascule d'embedder possible sans corrompre la colonne.

> ✅ **2026-10-16 — le réindex a enfin ses déclencheurs (décision de Fabien).** La règle disait
> « à déclencher explicitement (commande ou tâche) » ; seule la COMMANDE existait. Un document
> ajouté au RAG restait « non vectorisé » sans fin, et la page « Mon RAG » promettait « le
> prochain lot d'indexation », qu'aucun planificateur ne lançait (constaté par Fabien sur sa
> fiche CPER, 28 fragments). Désormais une seule tâche, `common.reindex_memory`, sur la file
> GPU au palier le plus bas (`_memory_reindex` : derrière tout traitement, comme la passe de
> prospection) et sous un verrou (jamais deux passes), appelée :
> 1. **chaque nuit à 01:45** (`memory-reindex-nightly`, déclarée au calendrier) — après la
>    reprojection de la doc (01:25), loin de la plage réservée aux tests (04:15) ;
> 2. **par le bouton « Vectoriser maintenant »** de « Mon RAG », qui ne traite que les lignes du
>    COMPTE (`reindex(user=…)`). Le bandeau dit l'heure de la prochaine passe, LUE du
>    planificateur (`calendar.next_occurrence`).
> Aucun des deux ne vectorise dans une requête. Gardes : `common/tests/tests_memory_reindex.py`.
> ⚠ `sync_memory --reindex` reste la voie à la main, mais il REPROJETTE AUSSI les résultats de
> traitements en souvenirs avant les vecteurs (2 396 souvenirs créés au passage, le 16/10) : la
> tâche, elle, ne fait que les vecteurs.

S'y ajoute **`keep_alive='0'`** sur chaque appel d'embedding (`embed.py`) — le modèle est déchargé
aussitôt au lieu de résider 5 minutes (défaut Ollama). Sans ça, une série d'écritures laisse
l'embedder squatter la VRAM entre deux appels, en concurrence avec un traitement utilisateur. C'est
le motif que `llm_utils.ollama_chat` documentait déjà ; il n'avait pas été repris.
*(Précisé le 2026-10-31, mesuré : `'0'` n'est plus que le DÉFAUT, celui du moteur de vectorisation
— `memory/embed.py:83-85`, `:139-140`. Le rappel demande une résidence courte de 5 min que le
gouverneur accorde ou refuse (`RESIDENCE_RAPPEL`, `embed_text(resident=True)` `:113-118`), et le
réindex par lot passe une résidence courte puis décharge une fois, `:142-146`.)*

**`recall()` est hybride, fusionné par RRF** (Reciprocal Rank Fusion) : recherche vectorielle
pgvector (cosinus) + recherche lexicale Postgres full-text FR. Pas de max ni de somme pondérée —
l'évaluation memorywire montre que RRF tient recall@5 = 1.000 sous injection adverse en rang 0, là
où la fusion `max` s'effondre à 0.500 avec 80 % de fuite dès K ≥ 5. Le lexical n'est pas un luxe :
il rattrape les identifiants exacts (`model_key`, nom de fichier, code projet) que le vectoriel rate.

## 6. Gouvernance de l'écriture

1. **Tout écrit issu d'un LLM arrive non approuvé** (`approved_at=None`) et est **invisible au
   rappel**. Mesure vécue : sur les 6 audits wama-dev-ai du 17/07, les affirmations d'absence
   étaient fausses **4 fois sur 6**. Une mémoire qui gobe ces sorties se corrompt en une nuit.
2. **`provenance` est obligatoire.** C'est le levier le plus efficace pour récupérer un magasin
   empoisonné : on invalide par provenance, pas item par item.
3. **Seules les projections mécaniques (§7) s'auto-approuvent** — elles ne font que pointer un fait
   déjà en base, sans inférence.
4. **Aucune purge automatique n'atteint un `MemoryItem`.** Règle directe du 19/08 ; `expire()` ne
   travaille que sur du non-approuvé et du `RagChunk`.
5. **`merge()` propose, l'humain valide** — doctrine « propose-cite-tu-valides » (ROADMAP §16.1).

> ✅ **2026-10-11 — premier producteur de la provenance `assistant` : l'outil `remember_fact`.**
> `PROV_ASSISTANT` était déclaré au modèle depuis août, sans aucun appelant : à « mets à jour ta
> mémoire » (fil web n° 32), l'assistant répondait « je vais enregistrer ce fait » sans rien
> écrire. L'outil passe par `store.remember` et suit les règles ci-dessus SANS exception : non
> approuvé (invisible au rappel), `provenance='assistant'`, `source_app='assistant'`, privé,
> `embed=False` (§5bis — le rappel lexical le retrouvera, le vecteur vient de `sync_memory
> --reindex`). Il est validé sur la page « Mes souvenirs » (`memories_approve`), et le résultat de
> l'outil dit QUI valide. ⚠ **Décision ouverte** : la file de revue est réservée au staff (non
> scopée, `list_memories`) — un compte non staff ne peut donc pas valider le souvenir qu'il a
> lui-même demandé. Laisser le PROPRIÉTAIRE approuver son souvenir PRIVÉ est une décision de
> gouvernance, pas un correctif.
>
> ✅ **Décidée le 2026-11-25 (Fabien : « Oui pour E1 », concile unanime), livrée le 2026-11-28.**
> La règle est UNE fonction, `store.review_queue(user)` — *ce qu'un compte voit à valider est ce
> qu'il peut valider* :
> - un **administrateur** : toute la file, non scopée (les souvenirs sans propriétaire n'ont
>   pas d'autre relecteur), et il choisit la portée dans le même geste ;
> - **tout autre compte** : ses souvenirs **privés** en attente. Il les valide sur « Mes
>   souvenirs » (section « À valider », sans choix de portée), ils **restent privés**.
>
> Ce qui ne change pas : un écrit de LLM arrive toujours non approuvé (règle 1) et c'est toujours
> un HUMAIN qui valide — aucun outil de l'assistant n'approuve. **Partager** un souvenir reste
> une validation d'administrateur : `store.approve` le refuse à un autre compte, et l'adresse
> répond 403 ; le souvenir d'un autre est introuvable (404). Lecteurs de la règle : la page
> (`memories_view`), l'adresse (`memories_approve`), `approve()`, et l'outil `list_my_memories`,
> qui en rend le seul COMPTE (`pending_review`) — l'assistant peut dire « un souvenir attend
> votre validation », jamais ce qu'il contient. `remember_fact` dit désormais au compte que
> c'est LUI qui valide. Sur la page, un administrateur peut aussi garder **privé** son propre
> souvenir (la portée « Privé » n'est offerte que sur le sien). Gardes : `tests_memories`
> (`ListSouvenirsTest`, `PageSouvenirsTest`, `ApprobationTest`), `tests_assistant_reach`.
>
> ⚠ **Trouvé au navigateur le 2026-11-29, corrigé le jour même — la page était FERMÉE à ceux
> qu'E1 vise.** « Mes souvenirs » est la page d'un registre (`registries_builtin`, `memories`),
> donc jugée par le droit des Registres, que l'instance garde au rôle ingénierie
> (`PROFILES_PERMISSIONS §1.5`) : le compte de test standard était renvoyé à l'accueil, comme
> 8 comptes actifs sur 18 — et l'assistant leur donnait pourtant son adresse (`review_url`).
> Aucun test ne le voyait : ils ouvrent la page sous la règle par défaut, qui admet tout compte.
> Le registre `memories` déclare désormais `account_page` (le mécanisme du 15/11 pour la page
> des briques) : tout compte connecté lit la page, le visiteur jamais. Garde générique
> `RegistriesAccessTests.test_what_the_account_menu_calls_its_own_is_opened_by_every_account`
> (toute page de la section « à moi » du menu du compte, sous une politique des Registres
> réservée à un rôle). ✅ « Mon RAG », la jumelle, ouverte de même le 2026-12-04 (décision de
> Fabien) : la garde n'a plus d'écart listé.
>
> ✅ **2026-12-01 — un second producteur `assistant` : les propositions de fin d'échange (E2,
> `WAMA_HARNESS §9`).** Décision de Fabien : oui, *« si ce n'est pas trop énervant à l'usage et pas
> trop sollicitant »*. `common/memory/thread_proposals.py` : quand un fil est retombé (30 min de
> silence), une passe périodique (`common.propose_thread_memories`, file GPU au palier le plus bas,
> comme la vectorisation) fait relire la SÉANCE en cours au modèle de conversation DU COMPTE
> (`resolve_turn_model` : son réglage, ses clés, son profil cloud) et écrit au plus trois
> propositions par `store.remember` — les règles 1, 2 et 4 ci-dessus sans exception : provenance
> `assistant`, non approuvées, privées, `embed=False`, source = le fil. Rien n'apparaît dans le
> fil : elles attendent dans « Mes souvenirs », section « À valider » (`review_queue`, E1).
> Seulement ce que l'utilisateur a dit ou confirmé, jamais un secret ni un tiers, rien de ce qu'il
> a déjà (ses souvenirs sont montrés au modèle) ; zéro est la réponse normale. Un réglage du
> compte les coupe (`assistant.memory_proposals`, allumé par défaut) ; un compte de test ou un
> visiteur ne déclenche rien. Chaque fil retombé est relu une fois, sans marque en base (fenêtre
> de la passe = durée du silence). Gardes : `tests_memories.ThreadProposalsTest`.
>
> **Ce que la relecture au contexte neuf (`/reverif §0 bis`, même jour) a fait corriger avant le
> commit** : un geste **« Rejeter »** sur la page (`memories_reject` : la même file que la
> validation, le souvenir est INVALIDÉ par `store.forget`, jamais effacé) — sans lui, une
> proposition dont on ne veut pas restait « À valider » pour toujours ; les souvenirs rejetés sont
> montrés au modèle avec les autres, pour qu'il ne les repropose pas ; une passe à la fois
> (verrou), une passe en retard qui EXPIRE au lieu de s'empiler (elles reliraient les mêmes fils),
> les comptes qui n'en veulent pas écartés avant le plafond (5 fils relus par passe), chaque appel
> au modèle borné (120 s, et en jetons) — la file GPU n'attend pas indéfiniment un modèle distant.
>
> ✅ **Réparé le 2026-12-03 — E2 tournait et ne proposait RIEN** (mesuré en service : deux séances
> relues en deux jours, zéro proposition). Quatre défauts. La réflexion du modèle du compte
> (`deepseek-v4-flash`, dont la source ne déclare pas comment la couper) mangeait les 600 jetons :
> réponse VIDE à chaque fois — borne portée à 4096, celle d'un tour. L'échec n'était écrit qu'en
> INFO, donc invisible : WARNING. La lecture s'arrêtait à la borne en partant du DÉBUT, et perdait
> les derniers tours : elle part de la fin. Et une séance reprise 30 à 60 min plus tard n'était
> jamais relue (20 silences réels sur 105) : la passe juge désormais la SÉANCE (`due_sessions`),
> plus le dernier tour du fil.
>
> ✅ **Vu en service le 2026-12-04 : la première proposition réelle** (passe de 01:36, une séance relue,
> un souvenir proposé). Le même jour, la passe tient un REPÈRE (`read_through`, la fin de la dernière
> séance relue) au lieu d'une fenêtre d'horloge : une passe expirée derrière un long traitement, WAMA
> arrêté ou plus de cinq séances d'un coup en perdaient sans trace. Une réponse du modèle illisible se
> dit au journal. Une lecture en ÉCHEC n'est pas refaite (journalisée).
>
> ✅ **Décidé et appliqué le 2026-12-01 — la file d'un administrateur ne montre plus le souvenir
> PRIVÉ d'un autre compte.** Elle était non scopée (E1, pour les souvenirs sans propriétaire) : un
> administrateur y voyait aussi ce que `remember_fact` et E2 notent dans les échanges privés des
> autres, et pouvait le partager. Fabien : *« l'admin ne devrait voir qu'un souvenir partagé ou
> porté au commun, pas tous les souvenirs de tous les utilisateurs »*. La règle reste UNE,
> `store.review_queue` : tout compte, ses souvenirs privés en attente ; un administrateur, en plus,
> ce qui est PARTAGÉ (une portée autre que privée) ou porté au COMMUN (sans propriétaire). Elle
> vaut aussi pour `approve()`, administrateur compris (le souvenir doit être dans la file de
> celui qui valide), et pour le rejet. Un compte ne demande pas encore lui-même le partage d'un
> souvenir : *« on reste comme ça pour le moment »* (Fabien, 01/12). Gardes :
> `tests_memories.ListSouvenirsTest.test_an_account_reviews_only_its_own_private_memories`,
> `ApprobationTest.test_nobody_validates_the_private_memory_of_another_account_not_even_an_administrator`.
> E2 reste allumé par défaut (Fabien, même jour : un coût minime, le plus souvent local ou
> souverain). ⏸ Exception consignée, à rouvrir si on revient sur ce choix : l'outil de diagnostic
> `dev_db_query` lit encore toute la table des souvenirs pour un administrateur (Fabien, 01/12 :
> « on laisse l'accès à l'admin pour le moment ») — `WAMA_HARNESS §9`, décisions du 01/12 au soir.
> 🔄 *(relevé du 2026-12-26 : le nombre à valider se lit en supervision depuis le 02/12 (`a4b386c78`),
> avec une notification groupée ; restent le badge du menu et la mesure validé / rejeté.)* un compteur
> hors de la page (badge du menu), et la mesure de ce qui est validé ou rejeté.
>
> ✅ **Décidé et appliqué le 2026-12-02 (revérification des voies de validation, `ROADMAP §29`
> 6c) — la file PRÉVIENT, et la portée passe par le partage commun.**
> - *La file prévient.* Aucune notification ne partait de `common/memory/` : un souvenir pouvait
>   attendre sans que personne le sache. `remember()` annonce désormais tout souvenir né NON
>   approuvé (`store.announce_review`) à ceux qui peuvent le valider — la règle de
>   `review_queue`, lue pour chacun : son propriétaire pour un souvenir privé, les administrateurs
>   pour ce qui est partagé ou porté au commun. Décision de Fabien : une notification GROUPÉE —
>   une par compte (`notify_in_app_grouped`, type `memory_review`), qui dit le compte de SA file
>   (« 3 souvenirs à valider ») et se met à jour tant qu'elle n'est pas lue ; les propositions
>   d'un échange arrivent par plusieurs. Une projection, approuvée d'office, ne prévient personne.
>   Validé ou rejeté, un souvenir QUITTE la file : la notification qui attend dit le compte restant,
>   et passe lue quand il ne reste rien (`announce_review(born=False)`, appelée par `approve` et
>   par `forget` d'un souvenir en attente) — jamais « 3 à valider » sur une file vide.
> - *La portée passe par le partage commun.* `approve()` écrivait `visibility` et sa cible
>   lui-même : pas de date de partage, et une unité restée posée au changement de portée. Elle
>   appelle `sharing.moderate_scope` — l'écriture de `partager` (`_poser` : cible nettoyée, ligne
>   datée `ObjectGrant` accordée par l'administrateur, donc `scope_since` répond), les bornes de
>   famille du registre (`_offered_scope`, la même lecture que `partager`), mais ni la règle du
>   propriétaire ni celle de l'unité qui couvre : un administrateur ARBITRE pour la plateforme, et
>   un souvenir porté au commun reste sans propriétaire. Portée et validation sont UN acte (une
>   transaction). Un compte qui valide son souvenir privé ne pose toujours rien.
> - ⏳ Un souvenir partagé n'est pas listé dans « Mes partages » : la page lit les registres qui
>   déclarent `share_modes`, ce qui ouvrirait la modale de partage au propriétaire. Lié à la
>   demande de partage par le compte lui-même, restée fermée (01/12).
> Gardes : `tests_memories.ReviewQueueAnnouncedTest` (5),
> `ApprobationTest.test_the_scope_an_administrator_sets_goes_through_the_common_sharing`.

## 7. Producteurs, consommateurs, substrat

```
PRODUCTEURS                       wama/common/memory/                CONSOMMATEURS
                                  │  (modèles dans common/models.py)
wama-dev-ai        ─┐             ├─ store.py    les 5 opérations        ┌─ prompt_pipeline « Hook B »
 (procédural/       │             ├─ embed.py    qwen3-emb. Ollama       │   (déjà présent, no-op)
  sémantique dev)   ├───────────► ├─ project.py  projections read-only  ─┤─ tool_api.py (assistant)
assistant IA        │             └─ index.py    indexation RAG          │─ wama-dev-ai (remplace
 (épisodique)       │                                                    │   memory.json)
runtime WAMA       ─┘   ⚠ RunOutcome / items de file / Manifest ne sont   └─ UI « ce que j'ai fait »
 (via projection)          PAS RECOPIÉS : `project.py` les INDEXE en place.
```

**La mémoire de travail utilisateur est une projection, pas une copie.** `RunOutcome`
(`common/models.py:1262`) est déjà le journal append-only des gestes réels — produit, échec,
téléchargé, corrigé, relancé, supprimé — avec `app`, `object_type/id`, `user`, `model_keys`. Il
reste **la source de vérité** ; `project.py` n'y ajoute qu'un texte rappelable et un vecteur.
Recopier ces faits créerait deux vérités qui divergent — exactement la maladie déjà diagnostiquée
sur les `.md`.

**Substrat : Postgres + pgvector.** Posé le 2026-08-20 : Postgres 16.10 (WSL2), client Python
`pgvector.django` ✅, extension serveur `vector` 0.6.0 installée et activée sur `wama_db` ✅
(`sudo apt-get install -y postgresql-16-pgvector` + `CREATE EXTENSION vector;` en superuser —
`wama_user` ne suffit pas ; paquet dans noble/universe, proxy UGE déjà configuré dans apt).

> ⚠ **PIÈGE — l'extension ne peut PAS reposer sur la migration.** `.gitignore:13` exclut
> `**/migrations/0*.py` : les migrations numérotées ne sont **pas versionnées**. Celle qui porte
> `VectorExtension()` est donc régénérée par `makemigrations` sur une base neuve — et
> `makemigrations` ne devine pas les extensions Postgres. `migrate` échouerait alors sur
> `type "vector" does not exist`, sans que rien n'indique pourquoi. Le `CREATE EXTENSION` est donc
> posé **dans les scripts de démarrage**, avant `migrate` (`start_wama_prod.sh` §PostgreSQL et
> `start_wama_dev.sh`) — seul endroit versionné qui précède la migration. Idempotent.

> **Correction d'un plan périmé.** `PROJECT_STATUS §6`, ~~`prompt_pipeline.py:116-118`~~ et la vision
> §11 annoncent **ChromaDB** *(le code ne l'annonce plus : `prompt_pipeline.py:237` le dit périmé —
> constaté le 2026-10-31)*. C'est abandonné, et pas par goût : un store séparé (a) ne peut pas
> être filtré par `scoped_visible_q()` — la gouvernance devrait être ré-implémentée en filtres de
> métadonnées, sans jointure possible ; (b) ajoute une 2ᵉ surface d'état à sauvegarder, hors du
> périmètre `mirror_sync`/backup ; (c) contredit `ROADMAP §16.2`, qui avait **déjà adopté pgvector**
> (« RAG dans Postgres existant »). C'est ROADMAP qui avait raison ; les trois autres n'ont pas suivi.

**Embeddings : `qwen3-embedding:4b`** via Ollama depuis le **2026-10-19** (décision de Fabien ;
c'était `bge-m3` depuis le 2026-08-20 — pas `nomic-embed-text`, anglo-centré : le corpus Lescot est
en français). Banc `mteb_fr_retrieval` : Qwen3-Embedding-4B 70,0 (1ᵉʳ/116), bge-m3 61,5 (16ᵉ).
`embedding_model` est stocké par ligne : une bascule de modèle devient un réindex explicite, jamais
une corruption silencieuse. Index HNSW (dispo depuis pgvector 0.5 ; plafond 2000 dims, 1024 passe).
*(Corrigé le 2026-10-31, mesuré : AUCUN index vectoriel n'est déclaré — les `Meta.indexes` de
`MemoryItem`/`RagChunk` sont des B-tree, et `hnsw`/`ivfflat` (insensible à la casse) n'apparaît ni
dans le code versionné ni dans les migrations présentes sur disque, `wama/common/migrations/`
compris : la recherche vectorielle est EXACTE. Un index HNSW reste possible si le volume l'exige ;
un index créé à la main en base n'est pas vérifiable d'ici.)*

✅ **La bascule du 2026-10-19, telle que faite** (`memory/embed.py` porte chaque raison) :
- **1024 dimensions demandées** (`dimensions`) : le modèle en rend 2560, entraîné pour être tronqué
  (Matryoshka) ; Ollama tronque et renormalise. La colonne `vector(1024)` ~~et son index~~ reste —
  pas de migration *(aucun index vectoriel déclaré, cf. ci-dessus — corrigé le 2026-10-31)*.
- **Fenêtre bornée** (`num_ctx` = 2048) : **9,3 Go** de VRAM mesurés sans elle, **3,8 Go** avec
  (`VRAM_GB`, déclaré au gouverneur). Les textes font au plus ~1 000 caractères : rien n'est tronqué.
- **Une instruction sur la REQUÊTE seule** (`embed_query`, `QUERY_INSTRUCTION`) — l'usage prescrit
  par le modèle pour la recherche ; les documents se vectorisent nus.
- **Deux espaces ne se comparent jamais** : « vectorisé » = par l'embedder COURANT
  (`embed.vectorized_q`), lu par la recherche vectorielle, le réindex et les compteurs (« Mon RAG »,
  corpus des docs). Le lot nocturne et « Vectoriser maintenant » traitent un vecteur d'un autre modèle
  comme un vecteur manquant.
- **Réindex** : 10 779 vecteurs (8 354 fragments, 2 425 souvenirs) en 367 s, 0 échec, résidence
  accordée par le gouverneur puis déchargement.
- **Seuil re-mesuré** (`store.SEUIL_VECTORIEL`, 0,60 → **0,48**) : sur six requêtes, voisins
  pertinents de 0,24 à 0,46, premier voisin d'une requête hors sujet à 0,653. Avec bge-m3, ce même
  hors sujet passait sous l'ancien seuil (0,526). La pertinence elle-même progresse : sur
  « anonymisation des données personnelles », les docs de l'anonymisation remontent là où bge-m3
  rendait des traces génériques de l'anonymizer.

## 7sexies. Le service de VECTORISATION commun — un espace par nature de média (2026-10-19)

> Demande de Fabien, 2026-10-19 : *« utiliser le modèle d'embedding qui va bien en fonction du
> type de média […] un service de vectorisation/indexation général à wama utilisé par le
> Describer et les usages comme le cas de figure actuel […] réutilisable pour vectoriser des
> médias d'une médiathèque distante […] le distant va très bien pour éviter de charger wama,
> avec fallback local en installant le modèle qui va bien »* — *« de la même manière qu'on a un
> service TTS »*. Point de départ : la recherche par CONTENU des éléments de la file (« voiture »
> retrouve l'image d'une voiture sans que son nom le dise), en tâche différée de basse priorité.

**Ce qui a été vérifié avant de concevoir (2026-10-19)**
- `qwen3-embedding:4b` (l'embedder du RAG) ne lit **que du texte** : Ollama le déclare
  `['embedding', 'tools']`, architecture `qwen3`, aucun projecteur.
- Les deux modèles multimodaux déjà consignés : **Qwen3-VL-Embedding** (2B/8B ; texte, image,
  vidéo ; servi en 8B par Albert, `ROADMAP §8`) et **EmbeddingGemma-2** (Google, 06/10/2026,
  740 M, texte/image/vidéo/audio en 768 dimensions ; question de Fabien du 15/10).
- **Albert ne sert pas l'image** (mesuré avec la clé de l'instance) : `/v1/embeddings` refuse un
  bloc image (422) ; une image glissée en data URL est vectorisée comme une CHAÎNE (carré rouge
  vs bleu : cosinus 0,98) ; `dimensions` refusé — 4096 dimensions fixes, au-delà du plafond
  d'index HNSW de pgvector (2000 en `vector`, 4000 en `halfvec`). Le « distant d'abord » ne
  couvre donc aujourd'hui **aucun** des deux espaces.
- **EmbeddingGemma-2 installé PAR LA ROUTE** (`pull_model proposed:ollama:embeddinggemma-2:latest`,
  82 s, ligne `ollama:embeddinggemma-2:latest`) et **éprouvé sur l'image** (Ollama 0.40.6) :
  - la forme qui marche, non documentée sur la page Ollama et trouvée en sondant :
    `/api/embed` avec `"input": [{"image": "<base64>"}]` ; le texte en chaîne ou `{"text": …}`
    (cosinus 1,000 entre les deux) ; un champ `images` voisin, l'ancienne `/api/embeddings` ou
    `{"type": "image"}` rendent un vecteur vide ou un 400 ;
  - rouge vs bleu : cosinus **0,885** (une vraie distinction, contre 0,98 chez Albert) ;
  - texte → image sur 9 médias réels de WAMA, préfixe de requête `task: search result | query: `
    (il creuse les écarts) : « voiture » → la photo d'une Peugeot 307 en tête (0,707) ;
    « personne » → la navette avec un homme devant (0,667) ; « a cat » → les deux chats ;
    « logo » → les deux logos. **Le classement est juste, les scores sont SERRÉS** (0,57 à 0,75 ;
    0,03 à 0,06 d'écart) : un seuil fixe ne tiendra pas — classer, ou fusionner (RRF). Point
    faible : « des visages » met un chat avant la photo de groupe ;
  - coût : 16 images en 0,86 s, 16 textes en 0,10 s ; **2,3 Go de VRAM mesurés par
    `nvidia-smi`** (Δ avant/après, `num_ctx` 2048) — ⚠ `/api/ps` n'annonce que **0,49 Go** : il
    ne compte pas les projecteurs vision/audio. *Une empreinte de modèle multimodal se mesure
    à la carte, pas à `/api/ps`.*

**La conception — trois pièces, le patron du service TTS**

| pièce | où | rôle |
|---|---|---|
| les ESPACES déclarés | `wama/common/vectors/spaces.py` | un espace = (modèle, dimensions, fenêtre, préfixe de requête, fournisseurs) ; sa VRAM est celle de la ligne de catalogue de son modèle (depuis le 2026-10-20, ci-dessous). `text` = `qwen3-embedding:4b` en 1024 (le RAG) ; `media` = `embeddinggemma-2` en 768 (texte + image). La nature de média CHOISIT l'espace (`space_for`) |
| le MOTEUR | `wama/common/vectors/engine.py` | sans Django : prépare les entrées (image → JPEG ≤ 768 px en base64), appelle le fournisseur (`/api/embed`), contrôle nombre et dimensions — **une seule** écriture de l'appel |
| le SERVICE | `wama/common/vectors/service.py` (ex-`vector_service.py` à la racine jusqu'au 2026-10-28 ; uvicorn, **127.0.0.1:8002**, lancé par `start_wama_prod.sh`) + client `wama/common/vectors/service_client.py` | tout le monde l'appelle par le client ; service éteint ⇒ le client exécute le MÊME moteur dans son process (rien ne casse avant une relance) |

- **Deux espaces ne se comparent jamais** — la règle du §7 généralisée. Une recherche qui porte
  sur plusieurs natures vectorise la REQUÊTE dans chaque espace concerné, puis fusionne les
  classements par rang (RRF, comme `store.recall`). Le Describer peut en plus DÉCRIRE le média en
  texte : la phrase dit pourquoi l'élément est sorti.
- **« Distant d'abord » = un fournisseur qui sert LE MÊME espace** (même modèle, mêmes
  dimensions), déclaré en tête de `providers` ; sinon le local. Un autre modèle distant n'est
  pas un repli : c'est un autre espace. Aujourd'hui : `('ollama',)` pour les deux.
- **Le local manquant s'installe par la route** : chaque espace porte la clé du catalogue de son
  modèle (`model_key`), qu'une tâche passe à `model_readiness.ensure_installed`. Un appel
  interactif (le rappel du RAG) garde la règle du §7 : **dégrader, jamais échouer**.
- **La VRAM reste au gouverneur** : le service ne tient aucun poids (Ollama les tient). Résidence,
  réservation et déchargement passent par le client, sur la ligne de RÉSIDENCE du modèle à
  l'Ollama hôte (`ollama_host_owner`, une par modèle) — `memory/embed.py` s'y appuie désormais.
  Jusqu'au 2026-10-20 le client annonçait sous `vectors-<espace>#<clé catalogue>`, une seconde
  ligne pour le même modèle (§7sexies.1).
- **Le service écoute la boucle locale seule** : il n'a pas d'authentification. Une médiathèque
  distante passe par WAMA (son connecteur lit les médias, la tâche d'indexation appelle le client),
  jamais par le port du service.

**Ce que ce palier livre / ce qui suit**
- ✅ espaces, moteur, service, client ; le RAG (`memory/embed.py`) passe par le client (espace `text`).
- ✅ **indexation de la file par contenu** (2026-10-19, `common/vectors/media_index.py`) — détail
  ci-dessous ;
- ⏳ **vidéo** : quelques images par plan, vectorisées dans l'espace `media` ;
- ⏳ **audio** : sa transcription, dans l'espace `text` (EmbeddingGemma-2 annonce l'audio, Ollama
  ne le déclare pas en entrée) ;
- ⏳ **médiathèque distante** : même tâche, sur les médias qu'un connecteur expose ;
- ⏳ un **banc** texte → image (9 images ne sont qu'une sonde), puis Qwen3-VL-Embedding-2B en
  comparaison si EmbeddingGemma-2 déçoit.

### 7sexies.1 La recherche de la file par contenu, telle que livrée (2026-10-19)

| pièce | où | ce qu'elle fait |
|---|---|---|
| quoi indexer | `media_index.element_images` | les IMAGES qu'un élément porte et qui existent : `file_references.card_files` (champs fichier + listes de chemins déclarées — accesseur né ce jour-là, que `released_files.freed_by` écrivait à sa main), filtrées par `category_of_path`, entrée comme résultat, 8 au plus |
| où | table `MediaVector` (`common/0032`) | une ligne par image : adresse de l'élément `(surface, pk)` — celle de l'aperçu commun —, chemin, signature taille+date, modèle, vecteur 768 |
| quand | tâche `common.index_media` | file GPU, palier `_media_index` (basse) ; installe le modèle par la route (`ensure_installed`) ; résidence demandée au gouverneur, déchargement en fin de passe. Lancée par le GESTE de chercher (les cards de la file sans vecteur, une fois par 2 min) et par le lot `media-index-nightly` (02:05 : fichiers changés, purge des éléments retirés) — pas de battement fréquent (§5bis) |
| chercher | `api_queue_content_search` + `wama-filter-bar.js` | la barre de file (les douze) envoie les adresses de SES cards (`WamaMediaPreview.cardElement`, lecture commune avec l'inspecteur) ; le serveur ne répond que pour celles que le compte peut lister (`listable_by`). Le filtre par le nom reste instantané ; les entrées dont une image répond s'y AJOUTENT, marquées d'un liseré d'accent ; un mot à côté du champ dit combien, et combien attendent leur indexation |

**La règle de réponse — mesurée, pas choisie.** Le score brut ne sépare pas (0,57 à 0,75, niveau
propre à chaque requête). L'ÉCART à la meilleure de trois requêtes neutres (« une image », « une
photo », « image ») pour la même image le fait mieux ; seuil **+0,01** (`MIN_OFFSET`). Sur les 9
médias de la sonde : voiture ✓✓, personne ✓✓✓, logo ✓✓, chien (rien) ✓ ; route : un faux positif
(la photo de groupe) ; chat : un chat sur deux ; avion : la navette à tort.

**Passe réelle (2026-10-19)** : 167 images de 7 apps indexées en 30 s (relevé du parc : 3,3 s),
résidence accordée. Files du compte 1 : anonymizer « voiture » → les 4 photos de la Peugeot ;
imager « logo » → les 3 logos ; imager « chat » → rien (le chat dessiné en style cartoon ne passe
pas l'écart — la limite de la sonde, confirmée).

⏳ **La précision passe par le Describer** : une DESCRIPTION en texte de chaque image (VLM), cherchée
dans l'espace `text`, puis fusionnée par rang avec l'espace `media` — la phrase dit aussi pourquoi
l'élément est sorti. La table `MediaVector` ne change pas pour cela (un autre espace, une autre
ligne).

**2026-12-19 — « ça ne fonctionne plus » (Fabien) : la recherche répondait, en 5 s et sans le dire.**
Mesuré : le serveur rend les bons éléments (anonymizer du compte 1, « voiture » → les photos de la
Peugeot ; navigateur, compte de test, imager, « phare » → le logo du phare, marqué), la page envoie
les adresses de ses cards (anonymizer, imager), mais chaque requête RECHARGEAIT le modèle — 5 à
5,6 s, la seconde enchaînée comprise —, pendant que le filtre par les noms vidait déjà la file
sans un mot. Deux corrections, sur des pièces existantes :
- la recherche demande au gouverneur une résidence courte, par le geste qu'avait le seul rappel du
  RAG, sorti de `memory/embed.py` vers `service_client.interactive_keep_alive` (5 min, réservation
  qui expire avec elle ; refusée ⇒ déchargement immédiat, comme avant) ;
- la barre dit « recherche dans les images… » pendant l'attente, puis « N par l'image » ou « rien
  par l'image » (`wama-filter-bar.js`).
Gardes : `tests_media_index` (`SearchTest`, trois cas V8 de la barre), contre-épreuves rouges.

**Les langues — mesure du même jour (compte 1, 12 paires FR/EN, anonymizer, imager, reader,
converter).** EmbeddingGemma-2 est multilingue, mais pas symétrique : « visage » 2 / « face » 24
(anonymizer), « chat » 0 / « cat » 3 (imager), « personne » 10 / « person » 2 (reader), « route » 2 /
« road » 0. Aucune langue ne domine ; leur UNION rendrait plus que chacune. ~~⏳ À décider : traduire
la requête par la couche commune (`WAMA_LLM`) et chercher les deux formes~~ → tranché le jour même.

**✅ Décision de Fabien (2026-12-19) : l'index est en ANGLAIS, la langue de WAMA — pas d'union.**
*« L'indexation doit être systématiquement et complètement en anglais, sinon on mélange les
langues. »* Les images n'ont pas de langue : c'est la REQUÊTE qui se traduit, et tout index de TEXTE à
venir (les descriptions du Describer, marche 3 de `PROSPECTION_PIPELINE` session du 2026-12-18)
s'écrira en anglais.
- `media_index.english_query` (depuis le 2026-12-29 `search_terms.english_query`, partagée par toutes les recherches, `WAMA_VOLETS §10` ; langue d'origine = celle du compte) : la requête par `TranslatorService` (le service commun, modèle par
  défaut `ollama:translategemma:12b`, langue d'origine DÉTECTÉE, cache 30 jours) ; échec ⇒ la requête
  telle quelle. La casse se garde (« Face » et « face » ne rendent pas le même vecteur : 31 contre 24).
  `SEARCH_LANGUAGE = 'en'`, références neutres passées en anglais (« an image », « a photo », « image »
  : sur 56 requêtes anglaises, 50 identiques, 6 qui retrouvent davantage — « headlight » → la Peugeot).
- la forme cherchée revient dans la réponse (`searched`) et la barre la dit au survol : « Cherché en
  anglais : « car » » — une traduction ne se fait jamais en silence (`ROADMAP §10.B`).
- coût mesuré : 0,12 à 0,16 s par traduction modèle chargé, 27 à 30 s au premier chargement ; puis le
  cache. Mesure de bout en bout sur les files du compte 1 : « voiture » → car, « visage » → face,
  « Gesicht » → face, « chat » → cat, « personne » → person.
- limites connues : un mot des deux langues reste ambigu (« route » rendu « route », pas « road ») ;
  une requête d'un seul signe (« 車 ») n'est pas cherchée (seuil de 2 caractères du serveur, 3 de la
  barre).
Gardes : `tests_media_index` (`test_the_query_is_searched_in_english_whatever_its_language`,
`test_a_failed_translation_searches_the_query_as_typed`), contre-épreuves rouges (traduction retirée,
casse non gardée).

**Revérification du 2026-10-20 — trois recopies ramenées, un chantier ouvert.**
- ramenées : l'adresse d'un fournisseur (le moteur réécrivait `external_sources._probe_url`,
  devenue publique : `effective_url`) ; la signature d'un fichier (`media_index._sig` lit
  `file_cache.file_stamp`, forme écrite en base inchangée) ; l'énumération des fichiers d'une card
  (`card_transfer.files_of` lit `file_references.card_files`, comme `released_files.freed_by`).
  Chacune a sa contre-épreuve rouge.
- ~~⏳ **la VRAM d'un modèle Ollama n'a pas de voie vers le catalogue.**~~ ✅ **soldé le même jour**
  (ci-dessous). Constat d'origine : `VectorSpace.vram_gb` déclarait la mesure (3,8 Go texte,
  2,3 Go médias) À CÔTÉ du catalogue, qui gardait l'heuristique de la découverte (2,5 et 1,3 Go) ;
  la voie mesurée (`resource_governor.record_measured_vram` → `extra_info['vram_measured']`, lue
  par `memory_manager.model_footprint_gb`) n'était alimentée que par `_wrap_load`.

**La VRAM d'un modèle Ollama, mesurée au chargement (2026-10-20).**

Ce qui se mesure, et pourquoi c'est la seule mesure possible :
- l'Ollama hôte charge dans un AUTRE processus, hors de portée de l'allocateur torch ;
- la carte ne donne pas la mémoire par processus (WDDM : `[N/A]` depuis Windows comme depuis WSL) ;
- `/api/ps` sous-compte. Relevé du jour à `num_ctx` 2048 :

| modèle | `/api/ps` | carte (écart) | catalogue avant |
|---|---|---|---|
| qwen3-embedding:4b | 2,91 Go | 3,24 à 3,32 Go | 2,5 (taille du fichier) |
| embeddinggemma-2 | 0,45 Go | 1,53 à 2,20 Go | 1,3 (taille du fichier) |

Ce qui est livré :

| pièce | où | ce qu'elle fait |
|---|---|---|
| la mesure | `ModelRegistry.measure_ollama_load(name, load)` | exécute l'appel qui charge et relève l'écart de la carte (`SystemMonitor.get_gpu_info`, sans contexte CUDA). Elle ne le retient que si l'observation est PROPRE : modèle absent avant ; entier sur la carte après (`size_vram` = `size`) ; autres modèles d'Ollama et registre du gouverneur inchangés ; deux relevés concordants ; écart au moins égal à l'annonce d'Ollama. Puis `record_measured_vram(ollama_host_owner(nom))` : la voie de `_wrap_load`, `persist_measured_vram` la rend au catalogue |
| qui mesure | `ollama_host.measured_load` | le point d'entrée de tout appel qui peut charger un modèle de l'hôte : les espaces (`vectors.service_client._measured` — index des médias, réindex, rappel résident) et, depuis le soir, les modèles de conversation (ci-dessous). À `keep_alive='0'`, Ollama l'a rendu avant qu'on relève : la mesure ne lit rien, pas même `/api/ps` — la règle vit dans `measure_ollama_load`, une fois |
| qui lit | `vectors.need_gb` → `auto_model.vram_needed_gb` | la cascade commune (mesurée → source → déclarée → preset) ; `residency_allowed` et `reserve` en dépendent. Empreinte inconnue ⇒ ni résidence ni réservation |
| retirés | `VectorSpace.vram_gb`, `memory/embed.VRAM_GB` | le chiffre recopié |
| un seul nom de tag | `ollama_host.full_tag` | `x` = `x:latest`, la règle qui vivait en quatre copies |

Passe réelle du jour : les deux lignes portent `vram_measured`, provenance `measured` (3,29 et 1,53 Go).

⚠ **Une mesure isolée porte le bruit de la carte, environ ±0,4 Go.** Mesuré : sur cinq chargements,
la ligne de base dérive de −0,34 à +0,39 Go sans aucun modèle chargé — les autres programmes de
l'hôte Windows. Le catalogue garde le MAXIMUM des relevés (`max_gb`) : il monte vers la borne haute
au fil des passes, ce qui est le sens prudent. Le relevé consigné d'embeddinggemma-2 (1,53) est sous
les quatre relevés de la sonde qui l'ont suivi (1,78 à 2,20) : la prochaine passe le relèvera.

Ce qui restait, nommé au palier — ✅ **soldé le soir même** (bloc suivant) :
- ~~un modèle tenu par un espace est compté DEUX fois au registre~~ ;
- ~~les modèles de CONVERSATION ne sont pas mesurés~~ ;
- ~~olmOCR lit `/api/ps` à sa main~~.

**Une ligne par résidence Ollama, et les conversations mesurées (2026-10-20, soir).**

Mesuré d'abord, parce que tout en dépend : **le pilote vu de WSL ne voit RIEN de l'hôte.** Un
chargement d'embeddinggemma-2 a pris 1 906 Mio à la carte (nvidia-smi) et 0 Mio au libre de
`torch.cuda.mem_get_info` sous WSL2. Le gouverneur traitait déjà la ligne de l'Ollama hôte en
ANNONCE « par prudence, faute de mesure » : c'est désormais la mesure. Cette ligne est donc tout ce
que les autres processus savent d'un modèle de l'hôte — elle doit exister une fois, et peser juste.
*(Corrigé le 2026-11-04, mesuré : le pilote vu de WSL ne voit rien des AUTRES process, WSL compris,
et le libre d'une décision se lit désormais à la carte, qui voit l'hôte. La ligne reste ce qu'en
savent le tirage entre les relevés et les résidents ; une fois `/api/ps` relu, elle est marquée
prise et n'est plus retranchée de la carte — `ROADMAP §Gouvernance`.)*

| défaut | ce qui le corrige |
|---|---|
| le même modèle tenait DEUX lignes pendant une passe : `vectors-<espace>#…` (le client) et `ollama-host#…` (la synchro) — retranché deux fois de la VRAM libre des autres, compté deux fois dans les résidents, listé deux fois dans les inactifs ; et décharger le modèle (`MemoryManager.unload_model`) laissait la première en fantôme jusqu'à son expiration | le client annonce sur la ligne de résidence (`service_client.owner` = `ollama_host_owner`), celle que la synchro rafraîchit et que le déchargement retire |
| la synchro (`refresh_ollama_residency`, 10 min) écrivait ce qu'annonce `/api/ps` — 0,45 Go pour embeddinggemma-2, qui en prend 1,5 à 2,2 | la ligne pèse au moins le besoin du CATALOGUE (`auto_model.vram_needed_gb`, la mesure quand elle existe) ; plus, si `/api/ps` dit plus (fenêtre de contexte plus grande que celle de la mesure) |
| une annonce posée AVANT l'appel (le client) pouvait être retirée par une synchro tombée pendant le chargement | une ligne absente de `/api/ps` mais posée il y a moins de `ModelRegistry.ANNOUNCE_GRACE_S` (120 s, `resource_governor.line_age_s`) reste ; son auteur la libère |
| les modèles de CONVERSATION n'étaient pas mesurés | ils passent par `ollama_host.measured_load` aux deux points communs : `llm_utils.ollama_chat` (`llm_chat` local, rôles wama-dev-ai, GLM-OCR) et le tour de l'assistant (`assistant_engine._ollama_call`) ; plus la vision du describer, qui garde son client. Leur empreinte suit la fenêtre de contexte de l'appel qui charge : le catalogue garde le MAXIMUM des relevés, l'empreinte de la plus grande fenêtre vue |
| olmOCR lisait `/api/ps` et déchargeait Ollama avec son propre client | `OlmOCRBackend._unload_ollama_models` : le lecteur commun (`ModelRegistry.ollama_ps`) et `MemoryManager.unload_model`, qui retire aussi la ligne |

Ce qui restait — ✅ soldé à la revérification du même soir :
- ~~le banc et la sonde de vision ne sont pas mesurés~~ : la chauffe du banc (l'appel qui charge,
  `bench._bench_generation`) et l'appel de `vision_probe.describe_image_ollama` passent par
  `measured_load` ;
- ~~la vision du describer garde son client~~ : elle passe par `vision_probe.describe_image_ollama`,
  le client de vision commun (`num_predict` neuf, ses 1 024 jetons gardés) ; son repli
  `/api/generate`, mort, est retiré (`REMOVAL_LEDGER R157`) ;
- la mesure ne relève rien HORS du côté autorisé (`runtime_side` : tests, processus Windows) — son
  registre n'y est pas le vrai (courtier `memory://`), et un test qui simulait `ollama_chat`
  interrogeait l'Ollama réel, Redis et nvidia-smi.

Ce qui restait — ✅ soldé le 2026-10-21 (décision de Fabien) :
- ~~`vision_probe` garde son client HTTP à côté de `ollama_chat`~~ : il passe par `ollama_chat`
  (images dans le message). La température qui bloquait le portage est devenue un RÉGLAGE COMMUN,
  porté par le modèle (`params` + `recommended_temperature` au catalogue) et réglable là où l'on
  choisit le modèle ; sans réglage, c'est celle du MODÈLE — `ollama_chat` n'impose plus 0,3. Règle
  et mécanisme : `WAMA_LLM.md §Température` ; réglage : `INPUT_MODEL_MATCHING.md §7`.

## 7bis. ⚠ LE VRAI GOULOT : `RunOutcome` est quasi vide (mesuré 2026-08-20)

La projection (jalon 4) fonctionne et est validée — mais **elle n'a presque rien à projeter**.
Mesure du jour :

- **1 seule ligne** dans `RunOutcome` sur toute la base (`converter` / `produit`, 18/08) ;
- **2 points de captation** dans tout le code : `common/utils/task_skeleton.py:94-95` (générique,
  `produit`/`echec`) et `transcriber/views.py:852` (`corrige`) ;
- **aucun** appelant pour `telecharge`, `relance`, `supprime` — donc **la moitié du vocabulaire de
  signaux n'est jamais écrite**, et ce sont précisément ceux qui portent la saillance.

Conséquence à ne pas se cacher : **la mémoire de travail utilisateur est bloquée sur l'adoption de
`RunOutcome`, pas sur la brique mémoire.** Le chemin est complet de bout en bout, il est alimenté
par un filet d'eau. C'est le même diagnostic que la boucle qualité, « bloquée sur les DONNÉES ».

Et c'est urgent au sens propre, pour la raison écrite dans le docstring de `RunOutcome` :
**aucun framework ne récupérera ces signaux rétroactivement.** Chaque téléchargement, chaque
correction, chaque suppression qui se produit aujourd'hui sans être captée est définitivement
perdue. Le coût d'attendre n'est pas nul, il est cumulatif.

### Résolu le 2026-08-20 — captation générique, zéro ligne dans les apps

Le réflexe aurait été de câbler `enregistrer()` à la main dans les vues `download`/`delete`/`start`
des 10 apps : **~30 retouches**, à refaire à chaque app ajoutée, et une app oubliée aurait creusé
un trou **silencieux** dans le journal.

Or les routes de file sont d'une régularité remarquable (vérifié sur les 10 apps) : `download`,
`start`, `restart`, `delete`, toutes avec un `pk`. D'où **`common/middleware.py`
(`RunOutcomeCaptureMiddleware`)** : il lit `resolver_match.url_name`, retrouve le modèle via
`detail_registry`, et écrit le signal. Les apps futures sont captées sans qu'on y touche.

Trois choix qui font la justesse de la captation :

1. **Middleware, pas signal `post_delete`.** Un signal capterait aussi les suppressions en cascade
   et les purges de maintenance — or `RunOutcome` enregistre des **gestes d'utilisateur**. Passer
   par la requête HTTP rend la captation juste par construction : pas de requête, pas de geste.
2. **`url_name`, pas la forme du chemin.** Les chemins varient (`/converter/<pk>/download/`), les
   noms de route non. La captation est donc insensible à la disposition des URL.
3. **Seules les réponses < 400 comptent.** Un 404 n'est pas un téléchargement.

Et une distinction qui pèse dans la saillance : un `start` n'est une **relance** que si l'objet a
déjà produit ou échoué. Sans ce test, une première exécution serait comptée comme l'échec implicite
d'un précédent qui n'existait pas.

⚠ Restent non captés : les routes `*_all` (batch), qui n'ont pas de `pk` — les capter demanderait
de rejouer la sélection côté serveur. À faire quand le besoin sera réel, pas en le devinant.

## 9bis. Le journal de l'utilisateur — première surface visible

`/common/journal/` (menu utilisateur → « Mon journal ») : tout ce que l'utilisateur a lancé, toutes
apps confondues, du plus récent au plus ancien.

**Il DÉRIVE, il ne stocke rien** — même principe que le catalogue des licences. Les sources sont
tirées de `detail_registry`, que chaque app alimente **déjà** pour l'inspecteur : une app présente
dans l'inspecteur est au journal le jour où elle est écrite, **sans une ligne de code dans l'app**.
Le champ de date est détecté (`created_at`, sinon `uploaded_at`…), les chips viennent de
`card_chips` (générés du schéma params), le titre est le `__str__` du modèle — un titre médiocre
est un défaut de `__str__` à corriger dans le modèle, où il profitera aussi à l'admin.

**Mondes.** L'ajout d'un monde est une **inscription** (`journal.enregistrer_source()`, appelée par
le `ready()` du monde), jamais une modification de la page. ✅ **2026-09-28** : le **Lab**
(cam_analyzer, face_analyzer — `AnalysisSession`) et le **Studio** (`StudioRun`) sont inscrits ;
reste le monde **Data**. Leur identité (libellé, route, couleur) ET leur monde viennent de ce que
l'app déclare elle-même depuis son `ready()` (`app_registry.register_surface`, lu par
`surface_for` et `app_world` — depuis le 2026-10-02 ; c'étaient des `extra_links` écrits dans
`APP_CATEGORIES`, et le monde était passé en argument). Le Studio est du monde `transverse` : le
journal n'a plus de monde « Studio ». Rien n'est redéclaré. ⚠ Ces sources
n'ont PAS d'inspecteur : `unified_preview`/`unified_detail` ne servent que `detail_registry`, par
clé entière — et le Lab a des clés UUID. Mesuré le jour même : `reverse` levait et **toute la page
du journal tombait**. `Entree.url_preview` rend donc `''` hors `detail_registry` (le bouton mène à
l'app) ; garde : `tests_calendar.OtherWorldsTest`.

**Le clic ne réinvente pas de volet** : ~~il pose `sessionStorage['wama_focus_card']` puis navigue
vers la page de l'app~~ — *constat périmé, corrigé le 2026-10-18* : le clic sur une card peuple le
volet par l'inspecteur COMMUN (`WamaInspector`, crochet `data-preview-url` → aperçu et fiche), comme
dans une file d'app ; c'est le bouton → qui ouvre l'élément dans son app, sélectionné à l'arrivée
(`WamaQueue.openCard`, écrit à côté de sa lecture `focusFromSession` dans `wama-queue.js` ; les deux
clés ne s'écrivent que par `WamaQueue.markFocus`, que la duplication d'une card emprunte aussi). Le volet
ne déclare que Médias (`volet(parametres=False, actions=False)`) : plus de cadre « Aucun paramètre
disponible ». L'utilisateur garde **toutes** les actions de l'app, là où elles vivent.

> ⚠ **ERREUR CORRIGÉE LE MÊME JOUR — `/common/detail/<app>/<pk>/` EST porteur.** J'avais écrit
> ici qu'il n'avait « aucun consommateur ». C'est FAUX : `wama-inspector.js::fillDetail()` (l.328)
> le **fetch** pour remplir la section « Infos » du volet droit. Il est invisible à toute recherche
> du chemin parce qu'il ne le nomme jamais — il dérive l'URL de `data-preview-url` par
> `replace('/preview/', '/detail/')`. **Ne pas le retirer, ne pas le reclasser en endpoint d'API
> seule, ne pas changer son contrat sans passer par l'inspecteur.**
>
> Méthode qui a manqué (et qui est déjà une règle acquise) : **tracer le chaînage d'exécution**
> plutôt que grepper un littéral. Une URL construite par concaténation ou substitution
> n'apparaît dans AUCUNE recherche de son chemin — c'est le mode de défaillance normal du grep,
> pas une exception. Chercher le consommateur par ce qu'il FAIT (`fetch(`, `replace('/preview/`)
> et non par ce qu'on croit qu'il écrit.

**La card du journal HÉRITE des trois designs communs.** *(2026-12-30 : la PAGE est celle de toutes les listes,
`common/catalog_page.html`, en lecture par pages ; seule sa card reste celle des files.)* Elle émet les **5 sections nommées** de
la card v3 (`CARD_DESIGN §11.6`) — Entrée · Réglages · Sortie · État · Actions — et le conteneur
porte `data-card-design` (densité choisie au profil, diffusée par le context processor). Les trois
densités — **v3 détaillé · v3np affiné · v2 compact** depuis le 2026-09-28 (`CARD_DESIGN §11.6bis` ;
v1 retirée) — sont des blocs CSS de `wama-card-v3.css` : le
journal les obtient sans une ligne de style propre, et respecte le choix de l'utilisateur comme
les 10 apps. Vérifié au rendu : 25 cards × 5 sections, `data-card-design="v3"`, **aucun
`{% templatetag openblock %} if design {% templatetag closeblock %}`** — le garde-fou de §11.4 tient (la différence entre densités est un
`display`, jamais un branchement de gabarit).

> ⚠ **Correction d'une erreur de ce document (2026-08-20).** Une version antérieure de ce §
> affirmait qu'« il n'existe pas de card commune, chaque app écrit la sienne ». **C'est faux** :
> ce que chaque app écrit est l'ÉMISSION des 5 sections ; le design, lui, est commun et
> sélectionnable. La confusion venait d'avoir listé les gabarits `_*_card.html` sans lire
> `CARD_DESIGN §11.4/§11.6`. Le « TROU DE GLU » de `converter_01/_generic_card.html` concerne la
> **codegen** (elle ne génère pas encore la card réelle), pas l'absence d'une card commune.

**Performance** : une page de 25 coûte ~31 requêtes (12 sources × count+select, plus les chips de
la page). Le tri inter-modèles se fait en Python — une union SQL sur 12 tables hétérogènes se
casserait à la première app ajoutée, exactement ce qu'on veut éviter. ⚠ Les entrées sont fabriquées
**après** le tri et la tranche : les fabriquer avant coûtait 73 requêtes pour 20 lignes.

### 9bis.1 Le calendrier — le journal sur l'axe du TEMPS (étape 1 ✅ livrée le 2026-09-28)

> Demande de Fabien (2026-09-28) : *« un système de calendrier pour la planification des tâches et
> process inter-mondes. Chaque utilisateur a accès à son calendrier où il peut retrouver ses
> activités (cards, pipelines, ajout modèles, app, librairies) avec des codes couleurs. […] ça
> pourrait servir à programmer l'envoi de mails ou de posts […] comme dans l'idée du gouverneur
> […] mais appliqué au temps et à la planification. »* Ce § porte la **VUE** ; le **QUAND**
> (actions programmées, placement, plages réservées) est une couche d'exécution et vit à
> `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13. L'intention existait déjà :
> `WAMA_VISION_COMPLET §1.4`, « planification heures creuses ⏳ ».

`/common/calendar/` (menu utilisateur → « Mon calendrier », juste avant « Mon journal »).
Domicile : `common/services/calendar.py` ; vues `calendar_view` / `calendar_events` (JSON) /
`calendar_ics` ; rendu FullCalendar 6.1.15 (MIT, vendorisé, `tools/update_vendors.sh`) monté par
`common/js/wama-calendar.js`.

**Ce n'est pas un nouveau stock d'événements.** Presque tout ce qu'un calendrier affiche existe
déjà, horodaté. Le calendrier **projette** ; il n'écrit rien :

| nature | ce que c'est | source | stockage |
|---|---|---|---|
| **observé** | ce qui a eu lieu | les **sources du journal** (`journal.sources()`, donc `detail_registry` + `enregistrer_source()` — Médias, Lab, Studio) ; intervalle d'exécution = instant `produit`/`echec` de `RunOutcome` moins `processing_seconds`, ou les champs `started_at`/`completed_at`/`finished_at` du modèle ; la **création des lots** (≥ 2 éléments) | aucun ✅ |
| **prévu** | ce qui aura lieu par construction | occurrences des entrées `crontab` de `CELERY_BEAT_SCHEDULE` ✅ ; fin d'un traitement EN COURS par le débit observé ✅ ; passage de la purge qui effacera un média ✅ | aucun (calculé à la lecture) |
| **voulu** | ce que quelqu'un a programmé | `ScheduledAction` (étape 3, `ROUTE §10.6` point 13) | la SEULE table neuve du plan |

**Règles tenues par le code :**
- **Une card = un événement, sa DERNIÈRE exécution.** Les apps Médias ne portent pas de début/fin :
  l'intervalle est reconstruit (fin = `RunOutcome`, durée = `ProcessingTimeMixin`, sinon un bloc de
  15 min marqué « durée indicative »). Le Lab porte `started_at`/`completed_at`, et le transcriber
  pose `finished_at` sur un **import de résultat externe** — une exécution sans `RunOutcome`, à raison
  (WAMA n'a rien produit). Ces champs sont DÉTECTÉS (`journal.START_FIELDS`/`END_FIELDS`) et **la fin
  la plus récente gagne** ; `processing_seconds` ne se soustrait que d'une fin PRODUITE. Un item jamais
  exécuté apparaît à son dépôt. L'historique des exécutions viendra de la ligne d'exécution par
  process (`ROUTE §10.6 4.1`, moteur P3) — ce jour-là seule `_interval()` change.
- **Les lots** : leur création est un événement (un lot d'un seul élément non — il s'affiche en card
  unique). Mesuré le 2026-09-28, question de Fabien : les lots #443 à #445 du transcriber, créés les
  24 et 25/09, rassemblaient des transcriptions de **mars à juillet** ; le calendrier n'en montrait
  rien parce que leurs éléments n'avaient pas été exécutés ces jours-là — seule la relance #177
  (import externe, `finished_at`) et les évaluations d'« accord entre moteurs » (`ResultEvaluation`,
  non projetées : ce sont des MESURES d'un résultat, pas des exécutions) y avaient eu lieu.
- **En cours** (nature `prévu`, liseré pointillé) : début MESURÉ au gouverneur (`running_tasks()`,
  horodatage posé par le squelette au démarrage), fin par le **débit observé** — progression du
  cache du squelette, la même règle que `wama-eta.js` — ; sans progression, aucune fin inventée.
- **Rétention** : un média qui expire est effacé au **passage suivant de la purge** planifiée ;
  l'événement est posé là, un par app (`retention.expirations_for`, même règle que la purge).
- **Barre de recherche/filtrage** (demande de Fabien, 2026-09-28 : *« aligné sur le fonctionnement de
  WAMA, ne rien réinventer »*) : la brique COMMUNE `common/_filter_bar.html`, facettes Application ·
  Nature · État déclarées par la vue (les états sont ceux du journal). Le calendrier redessine ses
  événements à chaque vue : la brique a reçu une option générique **« cible vivante »**
  (`data-cible-vivante`, éléments relus à chaque application, `WamaFilterBar.refresh(barre)` appelé
  après rendu). Filtre et recherche tiennent à travers la navigation (mesuré au navigateur).
  Gardes : `tests_filter_bar_live` (V8, contre-épreuve : sans l'option, rien n'est filtré après un
  re-rendu), `tests_calendar.CalendarFilterBarTest`.
- **Rien d'un autre utilisateur** : la couche observée est PERSONNELLE, comme le journal (mesuré :
  même semaine, calendrier = journal = 7 items ; contre-épreuve : filtre utilisateur neutralisé →
  rouge).
- **Couleur = IDENTITÉ de l'app** (`APP_CATALOG[…]['color']`, dérivée par catégorie) ; l'**état** se lit
  au liseré (échec, en cours, périmé), jamais au fond (`CARD_DESIGN §9`). Une source sans entrée au
  catalogue (`audio_enhancer`) prend la couleur de la catégorie plateforme (`app_identity`).
  ⚠ Depuis le 2026-10-16, `app_identity` vit dans `app_registry` (il était né ICI, dans
  `services/calendar.py`) et rend un dictionnaire : le calendrier n'est qu'un de ses lecteurs.
- **Maintenance de l'instance** = couche grise commutable (« Tâches planifiées de WAMA »), visible de
  tous : dire quand le GPU est réservé est utile à chacun. Seules les entrées **à horaire** sont
  dessinées — les battements à intervalle (10 min, 1 h) noieraient la grille sans rien dire.
- **Le clic** reprend le geste du journal : ~~on atterrit sur la card sélectionnée dans sa file~~ —
  depuis le 2026-10-18 (Fabien : le volet montrait Médias / « Aucun paramètre disponible » / Actions
  vides), un ÉLÉMENT montre sa card au volet droit — aperçu et fiche par l'inspecteur commun
  (l'événement porte `previewUrl` = `DetailRegistry.preview_url`, lu aussi par le journal) — et
  l'unique action « Ouvrir dans <app> » l'ouvre dans sa file, sélectionné (`WamaQueue.openCard`).
  Un lot, une purge n'ont pas de card : leur clic ouvre la file. Volet déclaré
  `volet(parametres=False)`. `journal.app_queue_url()` reste la cible UNIQUE des deux surfaces.
  La brique a gagné au passage `selectItem(id, el)` : les deux pages mêlent dix apps, deux cards y
  portent le même `data-id`, et la sélection prenait la première (gardes : `tests_calendar`,
  `tests_volet`, `tests_preview_navigation.SelectionAcrossAppsTest`). ⚠ Limite connue : ↑/↓ et
  Entrée retrouvent encore la position par le numéro (`nextStop`) — sur deux numéros égaux, la
  flèche repart du premier.
- **Export `.ics`** (RFC 5545, UID stables, lignes repliées) authentifié par la SESSION : c'est un
  téléchargement. L'**abonnement** d'un client (Outlook, Thunderbird) exige un jeton propre à
  l'utilisateur et **révocable**, donc une table : il arrive avec l'étape 3.

**La PLAGE RÉSERVÉE des tests nocturnes (décision de Fabien, 2026-09-28).** *« Il faut réserver la
plage de temps des tests nocturnes pour ne pas superposer des tâches et rallonger la durée des
tests. »* Une entrée beat ne peut rien porter de plus (`ScheduleEntry(**entry)` a une signature
fermée), la déclaration vit donc dans `calendar.BEAT_WINDOWS` : libellé, durée DÉCLARÉE, mesure qui
la remplace, ressources RÉSERVÉES. La durée réservée d'une campagne est **la MÉDIANE des campagnes
complètes récentes** (rapports `logs/nightly_tests/`, somme des `duration_s`, campagne sérielle)
× 1,25, arrondie au quart d'heure. Une campagne est complète si elle porte au moins 90 % du plus
grand nombre de scénarios observé : un lancement partiel (`--app`, `--id`), court, tirerait la
médiane vers le bas et la campagne complète déborderait. Mesuré le 28/09 : cohérence 6,1 min →
15 min réservées ; fonctionnelle 136 min → 180 min.
⚠ C'était **la plus longue** jusqu'au 2026-09-29 (décision de Fabien, le jour même) : la nuit du
29/09, la file GPU occupée par des lots lancés à la main a fait durer la campagne 5 h 27 (scénarios
expirés en attente), et la réservation était montée à 270 min — une seule nuit anormale réservait
la matinée de toutes les suivantes.
**Ce que la réservation protège, et ce qu'elle ne protège pas (décision de Fabien, 2026-09-29)** :
elle écarte le placement AUTOMATIQUE et refuse une heure MANUELLE programmée qui déborderait
dessus ; elle n'empêche PAS un lancement manuel immédiat de passer avant la campagne dans la file
GPU. C'est voulu : *« un lancement manuel peut passer avant les tests nocturnes, pas de souci »*.
Une campagne retardée ainsi dure plus longtemps ; la médiane en absorbe l'effet sur la plage.
Conséquence dans `settings.py` : la cohérence partait à 02:30 **avec** le miroir NAS, la
fonctionnelle aurait couru sous la sauvegarde de 03:30 et la purge de 04:00 — elles passent **après
toute la maintenance**, 04:15 puis 04:30 (jusqu'à ~07:30), dans la seule tranche sans aucune activité
utilisateur (histogramme de `RunOutcome` par heure : rien entre 05:00 et 08:00).
`tests_calendar.ReservedNightlyWindowTest` échoue si une autre entrée planifiée entre dans une plage
réservée — ou si une campagne s'allonge jusqu'à l'entrée suivante —, avec sa contre-épreuve (une
sauvegarde déplacée à 04:20 → rouge).

**Étapes** (plan acté le 2026-09-28 ; détail du QUAND : `ROUTE §10.6` point 13) :

| # | étape | état |
|---|---|---|
| 1 | calendrier observé + maintenance + plages réservées + couleurs + export `.ics` | ✅ 2026-09-28 |
| 2 | couche prévue : fin des traitements en cours (débit observé), passages de purge ; + Lab et Studio, lots, champs de fin, barre de filtrage commune | ✅ 2026-09-28 |
| 3 | `ScheduledAction` + distributeur + « Programmer… » au menu de card (pas sur le ▶, arbitrage de Fabien) + programmation par le fichier batch + abonnement `.ics` à jeton — le tout depuis UN schéma (`ROUTE §10.6` 13.7) | ✅ 2026-09-28 |
| 4 | placement automatique d'après la FILE GLOBALE + « où en est ma tâche » (pastille, calendrier) + heures creuses mesurées + plages réservées tenues sur toute la durée (`ROUTE §10.6` 13.8) | ✅ 2026-09-28 |
| 5 | mails et posts — des OUTILS de `tool_api`, programmables sans code propre | ⏳ (quand les outils existeront) |
| 6 | couche **Installations** de l'instance : journal DATÉ des installations et désinstallations (modèles, librairies), avec issue et voie | ✅ 2026-09-30 |
| 7 | l'**assistant** programme, déplace et annule comme le menu de la card : outils `schedule_items`, `reschedule_action`, `cancel_scheduled_action`, qui postent les vues `common:schedule_*` ; `when` / `at` lus du schéma de l'étape 3 (`tool_api.tool_schema`) ; `get_my_calendar` rend le `schedule_id`. Jusque-là il ne faisait que LIRE le calendrier, alors que le service disait « et donc l'assistant » (`WAMA_HARNESS §9`, « Plan du 2026-11-18 », D1) | ✅ 2026-11-18 |

**Décisions de Fabien (2026-09-28)** : ① ce domicile (la vue ici, le QUAND à `§10.6`) ;
② les installations de modèles et de librairies restent dans la couche **instance** — `AIModel` et
`Library` n'ont qu'un `created_at`, sans auteur ; les rendre personnelles demandera un champ
`installed_by` ; ③ une action programmée lit les réglages de sa card **au lancement** (la card reste
éditable jusque-là).

**La couche « Installations » (étape 6, 2026-09-30, demande de Fabien : *les installations par
l'assistant et par le model manager*).** Rien ne DATAIT une installation : la progression vivait en
cache le temps de la tâche (`INSTALL_CACHE_PREFIX`), `AIModel` ne gardait que la dernière
désinstallation, `Library.updated_at` bouge à chaque projection. D'où la seule table que le
calendrier ait ajoutée hors `ScheduledAction` — ces faits ne se dérivent de rien :
`model_manager.InstallEvent` (modèle ou librairie, installation ou désinstallation, début, fin,
issue, **voie**). Elle ne nomme personne (décision ② ci-dessus), elle dit la VOIE : `model_manager`
(le bouton), `assistant` (`install_model`), `app_requirements` (le marcheur d'app), `cli`.
- **Écrite aux points uniques de la route**, jamais par surface : les deux tâches Celery
  qu'`model_installer.request_install` dispatche — la route unique du bouton ET de l'assistant depuis
  le 19/09 (`PROSPECTION_PIPELINE`) —, `uninstall_model` (retrait effectué seulement) et
  `install_library` (appel RÉEL à pip seulement). Best-effort (`services/install_history.py`) : un
  journal qui échoue n'échoue jamais une installation.
- **Le calendrier ne connaît pas ses producteurs** : le model_manager inscrit sa couche dans son
  `ready()` (`calendar.register_instance_layer`), avec l'app dont elle relève — un utilisateur sans
  accès au model_manager ne la voit pas — et sa propre valeur de facette (« Installations »), au lieu
  de « Maintenance de WAMA ». Une installation éclair garde un bloc de 15 min.
- **En cours, une fin PRÉVUE** (2026-11-06, question de Fabien : « l'ajout des événements dans le
  calendrier […] on avait peut-être laissé des choses en plan ») : une installation en cours y était
  dessinée jusqu'à MAINTENANT, en nature « observé » ; elle a désormais la fin que donne le débit
  observé (`calendar.predicted_end`) sur l'avancement que sa tâche publie (`InstallMeter`), en
  nature « prévu », comme un traitement de card. Même trou pour les exécutions du STUDIO, plus
  large : sans `RunOutcome` ni début mesuré, chaque run était dessiné à sa CRÉATION en bloc
  indicatif de 15 min, qu'il ait duré des heures ou tourne encore. Un run enregistre son issue
  (`RunOutcome`) et, en cours, prend début et avancement sur la ligne de sa famille suivie
  (`job_families` → `calendar._tracked_row`) — la règle est commune, seule la source change.
- **Interrompue, close** (2026-11-06, « on règle les 3 ») : une installation dont le worker mourait
  restait « en cours » jusqu'à 24 h (`QUEUED_MAX_AGE`). L'événement porte sa tâche dès l'envoi
  (`InstallEvent.task_id`, `set_task`) — la forme `status` + `task_id` que la réconciliation commune
  reconnaît (`process_control.work_models`) — et DÉCLARE sa clôture (`close_interrupted`) : au
  démarrage du worker relancé ou à l'ouverture du model manager, la fin et le motif s'écrivent par
  ce journal, et le calendrier la dessine finie. Garde : `tests_install_progress`
  (`AnInstallWhoseWorkerDiedIsClosedTest`).
- Gardes : `model_manager/tests/tests_install_history` — route datée (succès, refus du driver,
  exception qui se propage), voie transmise par la demande, journal défaillant sans effet ; **chaque
  appel** de `request_install` / `uninstall_model` / `install_library` / tâche catalogue porte
  `via=` (contre-épreuve : la voie retirée de la commande `install_library` → rouge) ; couche vue
  par qui a accès, et par personne d'autre.

## 9ter. tool_api — la lecture est générique, l'écriture ne l'est pas ✅ **CONSTRUIT le 2026-09-11**

> ✅ **`list_my_items` et `get_item_detail` sont livrés** (`wama/tool_api.py`), 13 gardes dans
> `wama/common/tests/tests_tool_api_lectures.py`. La proposition ci-dessous n'a **pas été reconçue** :
> elle a été cherchée avant de coder, et suivie telle quelle — accesseurs compris
> (`journal.entrees()` pour le listing, l'adapter de `detail_registry` pour le détail).
>
> **Les deux réserves sont TRAITÉES, pas contournées** : ① le listing rend la date en **ISO**
> (comparable) et le détail porte un bloc **`raw`** (`status`, `progress`, `created_at`) à côté
> de l'affichage ; ② `list_my_items` n'appelle **jamais** l'adapter — donc aucune sonde ffmpeg
> sur un listing ; le coûteux est `get_item_detail`, à la demande.
>
> ⏳ **Ce qui RESTE de §9ter** : les ~10 `get_<app>_status` ne sont pas encore retirés. Ils
> coexistent volontairement — les retirer est un geste de DÉPRÉCIATION (l'assistant et le runner
> du studio les appellent), à faire quand les nouveaux outils auront servi.
> ↳ *(relevé du 2026-12-26 : ces outils sont GÉNÉRÉS de `tool_api.TRIAD_SPECS` depuis le 12/10, il n'y a
> plus de code à retirer app par app ; reste à décider s'ils doivent encore être annoncés.)*

**Constat.** `wama/tool_api.py` (le compte d'outils vit dans `WAMA_LLM.md`, domicile du pivot —
recopié ici il avait divergé) suit une **triade par app** :
`add_to_<app>` · `start_<app>` · `get_<app>_status`. Les deux premiers sont irréductiblement
spécifiques — les paramètres d'une transcription ne sont pas ceux d'une génération d'image *(constat
corrigé le 2026-11-26 : spécifiques par leurs DÉCLARATIONS, plus par leur code — `start_<app>` est
généré de `TRIAD_SPECS` depuis le 2026-10-12, `add_to_<app>` est DÉRIVÉ du dépôt de la card de toute
app depuis le 2026-11-26, `tool_api._card_creator` : un argument par port, les réglages du schéma)*. Le
troisième, non : `get_transcriber_status` (l.1459 ; *depuis le 2026-10-12, marche A4, plus de
fonction écrite : la triade est GÉNÉRÉE depuis `TRIAD_SPECS` — `tool_api.py:4294`, `_register_triads`
`:4696` —, mais chaque app y déclare encore ses propres clés `status_fields`, donc le constat tient ;
relocalisé le 2026-10-31*) est une projection maison des 10 derniers items
avec ses **propres noms de clés** (`filename`, `duration_display`, `used_backend`, `text_preview`),
et chacune des 10 apps a son équivalent avec des clés **différentes**. L'assistant doit donc
apprendre 10 vocabulaires pour lire la même chose : l'état d'un item.

**Proposition — deux outils génériques remplacent les ~10 `get_*_status`** :

| Outil | Adossé à | Ce que ça donne |
|---|---|---|
| `list_my_items(app=None, limite=25)` | `services/journal.entrees()` | La liste transversale existe déjà : dérivée de `detail_registry`, scopée à l'utilisateur, toutes apps. |
| `get_item_detail(app, pk)` | l'adapter de `detail_registry` | Le schéma **canonique** — celui de l'inspecteur. |

**Pourquoi c'est solide plutôt qu'une 4ᵉ surface** : ce contrat a déjà **deux consommateurs
éprouvés** — l'inspecteur (`wama-inspector.js::fillDetail`) et le runner du studio, qui suit
`status`/`progress`/`result_file` sur les clés canoniques (`STUDIO_VISION.md §176`, 8/10 apps).
tool_api en serait le **troisième**, ce qui renforce le contrat au lieu de le concurrencer. Et une
app nouvelle obtient lecture + listing **gratuitement**, puisqu'elle enregistre déjà son adapter
pour l'inspecteur.

**Bénéfice qui n'est pas qu'une économie de lignes** : l'assistant voit alors **exactement ce que
l'utilisateur voit** dans le volet droit. Aujourd'hui, rien ne garantit que `get_X_status` et
l'inspecteur racontent la même chose — deux projections écrites séparément divergent.

⚠ **Deux réserves à traiter, pas à ignorer** :
1. `build_detail` produit une charge d'**affichage** (libellés, icônes, dates formatées
   `12/08/2026 14:03`). Lisible par un LLM, mais **lossy pour le calcul**. Prévoir soit un mode
   `raw`, soit d'exposer en plus les clés canoniques brutes que le studio consomme déjà.
2. `build_detail` peut déclencher `probe_media` (sonde ffmpeg). Acceptable **à l'unité**,
   inacceptable sur un listing — c'est précisément pourquoi le journal n'appelle pas l'adapter
   dans sa liste (mesuré : 73 → 31 requêtes en différant l'hydratation). `list_my_items` doit
   rester léger ; `get_item_detail` est le coûteux, à la demande.

## 9quater. Les SURFACES du geste — placement tranché (jalon 14, livré 2026-08-22)

Le geste existait (§7ter) sans porte : `add_to_rag` n'avait aucun appelant d'UI. Deux
surfaces le portent désormais, et le **placement** est la seule vraie décision de ce jalon.

> ➕ **UNE TROISIÈME SURFACE le 2026-09-11 : le menu « … » de la card** (remarque de Fabien —
> *« Ajouter au RAG ne devrait-il pas aussi aller dans les "…" ? Actuellement il n'est que dans
> l'inspecteur, dans la partie RAG »*). Constat juste : il fallait **ouvrir le volet** pour
> trouver le geste. `wama-card-menu.js` l'offre désormais en une action directe.
> ⚠ **Le placement de ① n'est PAS annulé** — les deux surfaces coexistent et appellent **le même
> endpoint** (`/common/api/rag/ajouter/`). Elles ne disent simplement pas la même chose :
> l'inspecteur rend l'**ÉTAT** (« 3 fragments · en attente de vectorisation ») parce qu'il a la
> place ; le menu rend le geste **à un clic** et signale par un toast. *Deux surfaces d'un même
> geste ne sont une dette que si elles ont chacune leur propre chemin serveur — ici il n'y en a
> qu'un.*
> Consigné aussi dans `CARD_DESIGN §2bis` (la règle « les sorties complémentaires vont dans le
> "…" », dont ce geste est le 4ᵉ client).

> ✂ **Le bouton de l'INSPECTEUR est RETIRÉ le 2026-11-01** (décision de Fabien : *« un bouton
> ajouter au RAG est toujours présent dans le volet droit en doublon de ce qu'on a fait
> proprement. […] Il n'a plus de sens. L'ajout au RAG se fait par les boutons d'actions »*). Le
> geste vit dans le menu « … » seul (`wama-card-menu.js`, `entreesGarder`), qui dit le même
> état par son toast (« N fragments · niveau · en attente de vectorisation »). Ce que ① ci-dessous
> défendait — **zéro ligne par app**, le texte pris au schéma canonique — reste vrai : le menu est
> global, et c'est le SERVEUR qui refuse un élément sans texte (400, en le disant), là où le
> bouton se cachait. ① est gardé comme trace de la décision d'origine.

**① Le geste vit dans l'INSPECTEUR, pas sur les cards des apps.** *(décision du 2026-08-22 —
retirée le 2026-11-01, voir ci-dessus)*
`renderDetailChips` ajoute un bouton « Ajouter au RAG » quand l'item porte du texte. Pourquoi
là et pas ailleurs :

- l'inspecteur est **global** depuis le 2026-08-20 (`base.html`) et déjà nourri par
  `detail_registry`, **qui porte `result_text`/`source_text`** — le texte à indexer est donc
  **déjà dans la charge utile**, sans requête ni champ supplémentaire ;
- **zéro ligne par app**, et une app future obtient le geste le jour où elle enregistre son
  adapter de détail. C'est la dérivation qui a fait le journal (§9bis) ; l'alternative — un
  bouton dans chacun des gabarits de card — aurait été **10 portages** pour un seul geste, et
  la 11ᵉ app l'aurait oublié ;
- **DATA-GATED** : pas de texte dans le schéma ⇒ **pas de bouton**. Une vidéo sans sortie
  textuelle n'affiche rien, plutôt qu'un bouton qui échouerait au clic.

⚠ Le bouton **ne demande pas le niveau à chaque clic** : il applique le défaut du profil. Le cas
courant est « toujours le même niveau » ; faire payer un arbitrage à chaque geste le rendrait
pénible, alors que le changer reste possible depuis la page — là où l'on **voit** ce qu'on a
déjà partagé. Et il n'existe **aucun** « tout ajouter » : c'est la décision du 21/08, pas un manque.

**② La page « Mon RAG » (`/common/rag/`), voisine de « Mon journal » dans le menu.**
Le journal montre ce que l'utilisateur a **fait** ; celle-ci ce qu'il a **confié** à l'IA. Elle
porte les défauts de niveaux, la liste, le retrait, et **annonce les documents non vectorisés**
(`vectorises < fragments`) — les taire laisserait croire qu'un ajout est déjà rappelable
sémantiquement alors que les vecteurs se calculent par lot.

> **Pourquoi une page et pas seulement un bouton** : un consentement donné clic par clic, sans
> vue d'ensemble, ne se vérifie jamais. C'est cette page qui rend l'étendue du partage
> **constatable** — la contrepartie directe de l'objection du 21/08.

Reste ouvert : le sélecteur de niveau **par requête** (en plus du défaut), et l'entrée depuis la
médiathèque pour un document qui n'est passé par aucune app. ✅ **Ce second point est soldé pour
le GESTIONNAIRE DE FICHIERS et l'ASSISTANT le 2026-10-14** (encadré ci-dessous) ; la médiathèque
reste à faire, avec son alignement sur le menu commun (`PROJECT_STATUS`, verdict du 22/09).

> ✅ **5ᵉ ET 6ᵉ SURFACES le 2026-10-14 : un FICHIER, depuis l'arbre et depuis l'assistant**
> (demande de Fabien : *« ajouter des fichiers au RAG depuis le filemanager et depuis l'assistant
> (via l'API) […] en réutilisant l'existant, on ne réinvente rien »*).
> L'arbre n'offrait « Ajouter au RAG » que sur un fichier de SORTIE d'élément (gestes de la card,
> 18/09) : un document déposé, une entrée d'app ou un fichier d'un dossier connecté n'avaient
> aucune porte. **Ce qui a été réutilisé, sans rien recopier** :
> - **le même endpoint** `/common/api/rag/ajouter/`, qui reçoit `path` en plus d'`app`/`pk` ; ses
>   gestes sont sortis de la vue vers la brique — `memory.index.add_item_to_rag` (l'ancien corps
>   de la vue, inchangé) et `add_file_to_rag` —, que l'outil de l'assistant appelle aussi. Les
>   deux finissent dans `add_to_rag`, toujours la seule écriture ;
> - **la garde de chemin du gestionnaire** (`filemanager.services.resoudre_chemin_lisible`, donc
>   `is_path_allowed` : son arbre, ses dossiers connectés, jamais `..`) ;
> - **le résolveur « de quel élément ce fichier est-il la sortie ? »** (`send_to.item_for_output_path`) :
>   une sortie entre comme son ÉLÉMENT, sous `<app>:<pk>`, avec le texte que l'app a produit — ré-
>   extraire le fichier ferait un second texte (§7ter, « on n'extrait rien ») ;
> - **le lecteur de documents** de la compréhension de références (`reference_comprehension`,
>   rendu public sous `read_document_text` : txt, md, csv, pdf à couche texte, docx, html — sans budget,
>   sans OCR ni modèle). Une image, un son, un PDF scanné sont **refusés en le disant**, avec la
>   marche à suivre (« Envoyer vers… » une app qui en produit le texte, puis ajouter son résultat) ;
> - **la brique de menu** (`WamaCardMenu.entreesPourChemins`) : un fichier seul garde les gestes
>   de son élément, sinon « Ajouter au RAG » ; N fichiers sélectionnés, « Ajouter N fichiers au
>   RAG » (un POST par fichier, en série, un bilan qui NOMME les refus). Ce n'est pas un « tout
>   ajouter » : ce sont les fichiers désignés. L'arbre n'écrit toujours aucune entrée ;
> - **le registre d'outils** : `add_file_to_rag` et `add_item_to_rag` (pendants de
>   `add_to_media_library` / `add_item_to_media_library`) sont dans `TOOL_REGISTRY`, donc servis
>   sans ligne de plus à l'assistant, à l'API v1 (`/api/v1/tools/`) et au serveur MCP. Transverses
>   (sur SES éléments et SES fichiers) ; à la demande de l'utilisateur seulement.
>
> Le niveau reste le défaut du profil (un `niveau`/`level` explicite est accepté, comme avant).
> `source_id` d'un fichier = `file:<uid>:<empreinte du chemin>` (le champ tient 64 caractères) ;
> `source_ref` = le chemin — c'est ce que « Mon RAG » affiche et, depuis ce jour, ce que le rappel
> CITE (`memory_recall` et le contexte de laboratoire lisent `source_ref` d'abord : pour un
> élément il vaut `<app>:<pk>`, rien ne change). Re-ajouter le même fichier ne duplique rien ; un
> contenu modifié est redécoupé. Un DOSSIER est refusé (sélectionner ses fichiers).
> **Attesté** : `tests_memory.FileToRagTest` (11 tests : texte, html, idempotence, refus dit,
> fichier d'autrui et traversée, dossier, sortie → élément, outils, rappel cité, page « Mon RAG »
> et retrait), `tests_queue_dnd` (brique sous V8 : entrées, aucune requête pour un dépôt
> temporaire ou un montage, POST par fichier, bilan) ; contre-épreuves à blanc ROUGES (lecteur
> inerte, garde aveuglée, remontée coupée, brique de HEAD) ; scénario nocturne
> `common.tree_item_menu` étendu (le geste JOUÉ sur un texte témoin, fragment constaté en base),
> 8/8 sur le code neuf.

> ✅ **5ᵉ SURFACE, la PAGE WEB par son adresse — livrée le 2026-11-26** (Fabien : *« fournir l'url
> du site du laboratoire pour l'ajouter directement au RAG sans devoir passer par une
> application »*). Mesuré avant : les cards, l'arbre de fichiers et l'assistant (`add_item_to_rag`,
> `add_file_to_rag`) avaient leur porte ; une adresse n'en avait aucune — il fallait passer par le
> Describer. **Ce qui a été réutilisé, sans rien recopier** :
> - **le même endpoint** `/common/api/rag/ajouter/`, qui reçoit `url` ; le geste vit dans la brique
>   (`memory.index.add_url_to_rag`), que l'outil de l'assistant `add_url_to_rag` appelle aussi, et
>   finit dans `add_to_rag` ;
> - **la lecture de page de l'assistant** (`web_search.read_web_page`) : garde contre les adresses
>   internes à chaque redirection (`url_guard`), proxy sortant commun, taille bornée, HTML rendu en
>   texte lisible (`url_ingest.html_to_readable_text`). Un média ou un document à une adresse est
>   refusé en le disant ;
> - **le niveau** : celui des ajouts du profil, comme pour les autres surfaces.
>
> UNE page à la fois (texte gardé jusqu'à 200 000 caractères, au-delà tronqué et DIT). `source_id`
> = `url:<uid>:<empreinte de l'adresse>` : re-ajouter la même adresse RELIT la page et met le
> document à jour ; `source_ref` = l'adresse finale, ce que « Mon RAG » affiche et le rappel cite.
> Surface : « Ajouter une page web » en tête de « Mon RAG » (*remplacée le 2026-12-02 par la card
> d'entrée v4, modalité URL — ci-dessous, 6ᵉ surface*). **Attesté** : `tests_memory.UrlToRagTest`
> (adresse finale citée, relecture, refus dits, vraie garde sur une adresse interne, outil).
> ⏳ Ensuite : plusieurs pages, ou un site borné (profondeur, nombre de pages, règles des robots).

> ✅ **6ᵉ SURFACE, le nœud de SORTIE « Ajouter au RAG » du Studio — livrée le 2026-12-01**
> (option B décidée le 2026-11-29 ; Fabien, le 2026-12-01 : *« le RAG ne prend que du texte. C'est
> la description d'un contenu média qui irait dans le RAG »* — premier client : le Describer).
> Un nœud de sortie RANGE ce qu'un pipeline produit ; ajouter un contenu quelconque reste le rôle
> de « Mon RAG ». **Ce qui a été réutilisé, sans rien recopier** :
> - **le registre des nœuds intégrés** (`manifests/builtin/pipeline.py`, `BuiltinNode`) : le nœud
>   `rag_output` s'y inscrit à côté de « Sortie » (`studio/services/builtin_nodes.py`) ; palette,
>   inspecteur, lancement et exécuteur le lisent sans une ligne de plus ;
> - **les gestes de `memory.index`**, dans l'ordre du gestionnaire de fichiers : la sortie d'un
>   ÉLÉMENT d'app entre comme l'élément (`add_item_to_rag`, `<app>:<pk>`, le geste du menu « … » de
>   la card, idempotent). L'exécuteur transmet donc désormais l'élément qui a produit une sortie
>   (`studio/tasks.py`, `app`/`item_id` à côté de `value`). Un texte sans élément (nœud « Texte »)
>   entre par `add_text_to_rag`, un geste neuf mais mince qui finit dans `add_to_rag`. Un fichier
>   entre par `add_file_to_rag`, qui lit avec `read_document_text` et refuse en le disant ce qui
>   n'est pas un document texte ;
> - **le niveau** : le défaut du profil, comme au menu de la card ; il se change sur « Mon RAG ».
>
> **Le texte seul** : le port n'accepte que `document` (la sortie du Describer, du reader, du
> transcriber, du Writer) et `prompt` (le nœud « Texte »). Une image ou un son se branchent
> d'abord sur l'app qui en produit le texte : le Studio refuse le lien direct, et l'exécuteur
> refuse une donnée typée en le disant.
> **Attesté** : `tests_memory.StudioRagOutputTest` (port texte seul ; un pipeline entier dont l'app
> range son ÉLÉMENT, pas le texte transmis ; un texte une seule fois ; un document texte entre,
> une image et une table jamais).
> ✅ **La card d'entrée v4 de « Mon RAG » lit les ports de ce nœud — livrée le 2026-12-02** (Fabien :
> *« ok pour ajouter le RAG dès la card d'entrée v4 avec mise à jour dans la card elle-même »*). Elle
> remplace le formulaire « Ajouter une page web » du 26/11. **Ce qui a été réutilisé** :
> - **la card commune** (`_new_item_card_v4.html`) : la page nomme le NŒUD (`app_id='rag_output'`),
>   pas une app. `input_slots` prend alors les ports que le nœud déclare (`BuiltinNode.card_ports`) au
>   vocabulaire des entrées. Un port qui prend un texte saisi OU un document a la forme du contenu
>   texte (`work_text`) : la cellule de saisie et l'onglet du document, sous un seul port. L'URL est le
>   champ que le nœud déclare (`url_field`) et se lit à l'ajout. La tuile Importer se câble par la card
>   (`import_self`), et la médiathèque y DÉSIGNE le fichier. Une app garde sa card d'avant ;
> - **l'envoi d'une card** (`WamaApp.addToQueue`, ports lus par la card, tous les fichiers en une
>   requête) vers **la porte d'écriture commune** (`rag_ajouter`). Elle reçoit sous l'id du port :
>   chaque source devient un document par les gestes de `memory.index` — le texte (`add_text_to_rag`),
>   un fichier désigné (`add_file_to_rag`, garde du gestionnaire), une page (`add_url_to_rag`) et un
>   fichier TÉLÉVERSÉ (`add_upload_to_rag`, neuf). Le téléversé a les mêmes règles qu'un fichier du
>   gestionnaire, écrites une fois (`index._document_text`) ; son texte entre, le fichier ne se garde
>   pas ;
> - **dans la card** : ce qui est entré (fragments, niveau, page tronquée) et ce qui est refusé
>   (`warning`) se disent sous les modalités ; la liste se relit sans recharger la page. Les gestes
>   des lignes passent par délégation, pour qu'une ligne neuve les porte aussi.
> **Attesté** : `tests_memory.UrlToRagTest` (la card et ses marques, aucune app touchée ; quatre
> sources en un envoi ; refus dits ; le fichier d'un autre compte ne se désigne pas).

> ✅ **Le NIVEAU d'un document se change après coup — livré le 2026-11-26** (Fabien : *« j'ai ajouté
> la 1ère page du site de mon labo à mon RAG privé, mais je ne peux pas le remonter au niveau du
> labo »*). Mesuré avant : `add_to_rag` savait déjà changer la portée sans toucher aux vecteurs,
> mais seulement si l'on redonnait le texte entier ; aucune route ni aucun geste ne l'offrait.
> - **la brique** `memory.index.set_rag_level` : les règles d'un ajout (`_scope_of` — privé, ou
>   l'unité principale seule) et la MÊME écriture que le ré-ajout (`_apply_scope`, sortie
>   d'`add_to_rag`) ; seuls les documents que l'utilisateur possède changent ;
> - **le geste** : la brique de portée commune des lignes possédées (`_owned_row_gestures.html`,
>   celle des skills, des prononciations, des thèmes) sur chaque ligne de « Mon RAG », bornée aux
>   niveaux du RAG ; route `common:rag_level` ; outil `set_rag_document_level` ; *(remplacé le
>   2026-12-01 par la modale des cards, ci-dessous ; la route reste celle de l'API)*
> - **le volet** lit enfin les faits du document (`data-f-*` : niveau et unité, origine, source,
>   fragments et vectorisés, date) au lieu du texte brut de la ligne.
> **Attesté** : `tests_memory.RagLevelTest` ; contre-épreuve (écriture neutralisée) rouge sur lui
> ET sur le test plus ancien du ré-ajout à un autre niveau.
> ✅ **Partager un document avec une PERSONNE — livré le 2026-12-01**, avec le reste du geste
> ci-dessous.

> ✅ **Un document du RAG se PARTAGE par LE geste des cards — livré le 2026-12-01** (Fabien : *« ok
> pour le même geste de partage pour le RAG. Tu te trompes, le niveau projet est juste un niveau
> parmi les niveaux. Il fait partie du geste […] Ou alors c'est un trou à combler. […] c'est le même
> geste (la même modale) pour l'utilisateur »*). C'était un trou : le RAG n'écrivait que privé et
> labo (`WRITE_LEVELS = ('user', 'unit')`), avec sa propre liste de portées sur la page.
> - **l'ancre** `RagDocument` (`common/models.py`, migration `common/0045`) : une ligne par
>   document (auteur, `source_id`), porteuse de la portée commune (`ScopedVisibility`). Elle
>   survit à un redécoupage ; la portée DESCEND aux fragments à chaque enregistrement
>   (`RagDocument.save`), la copie dénormalisée que `RagChunk` exige de rafraîchir. La migration
>   ancre les documents existants (2 sur la base réelle, 38 fragments, tous privés, aucune portée
>   divergente — compté avant) ; les fragments système, sans auteur, n'ont pas d'ancre. Un document
>   écrit par le code d'avant la migration la reçoit au premier changement de niveau
>   (`index.anchor_of`) ;
> - **la portée se pose par `sharing.partager`**, pour un ajout comme pour un changement de niveau
>   (`index._share`) : ses vérifications (une unité qui COUVRE le compte — département et
>   université compris —, un projet dont il est membre), sa mémoire datée, les membres d'un projet
>   prévenus. Les niveaux d'écriture (`index.write_levels`) sont ceux du rappel dont la portée est
>   offerte par le registre ; un niveau s'écrit comme le RAG (`project`) ou comme la portée commune
>   (`project:<id>`, lue par `sharing.scope_parts`). Sans cible : l'unité principale, le projet
>   unique ; à plusieurs projets, WAMA ne choisit pas. Une unité désignée suit la règle commune ;
>   un code d'unité se lit à UN endroit (`index._unit_by_code`, l'unité locale) ;
> - **la déclaration** vit au REGISTRE `rag` (`registries_builtin`) — son domicile : la page
>   (`url_name`), le libellé, et la ligne qui porte propriétaire et portée (`owner_model`, devenu
>   `common.RagDocument`). Il déclare aussi ce que la modale offre : `share_modes=('read',)` — la
>   collaboration n'aurait rien à accorder sur un document —, `share_scopes=('private', 'unit',
>   'project')` et `share_main_unit_only` : l'unité principale seule. **Ni le public ni une unité
>   ancêtre ne sont offerts** : l'un ouvrirait le rappel de tous les comptes au texte d'un seul,
>   l'autre celui de toute une université (relevé par les revérifications ; décidé par Fabien le
>   même jour : *« on peut les laisser fermés tant qu'on n'a pas encore l'usage »*, le projet gardé,
>   `WAMA_VISION_COMPLET §5.5`).
>   Le contrat d'une famille partagée par la modale se garde sur les déclarations
>   (`tests_registry_provenance.ModalSharedFamiliesTest`) ;
> - **le geste** : le bouton « Partager… » de chaque ligne de « Mon RAG » ouvre la modale des cards
>   (`wama-share.js`, surface = la clé du registre, lue par la page). La route `api_partage` résout
>   la surface par `sharing.shareable_model` (une surface de file, sinon une famille déclarée,
>   `sharing.instance_registries`) et offre les portées et modes déclarés (`offered_scopes`,
>   `offered_modes`) ; `sharing.partager` refuse une portée non déclarée — aucune famille n'est
>   nommée dans le service. Le sélecteur de portée propre au RAG (`rag_scopes`) est retiré ;
> - **les personnes** : `share_with_person` sur l'ancre — PROPOSÉ, jamais imposé (décision de
>   Fabien le même jour : « une notification avec acceptation […] s'aligne avec le reste ») : le
>   registre `rag` le déclare (`share_needs_acceptance`), une ligne `ObjectGrant` `offered` attend
>   la réponse du destinataire, prévenu avec « Accepter / Refuser » (cloche et page
>   `requests/<pk>/`, `access_requests.answer_offer`) ; rien n'entre dans son rappel avant son
>   accord. Le rappel lit ensuite ces partages (`store._q_shared_in_person`), avec « mon RAG »
>   quand on choisit ses niveaux ; le retrait du document retire ses partages et clôt ses
>   propositions ; « Mes partages » le liste (`sharing.instance_models`), et les
>   notifications — partage, réponse, retrait — mènent à « Mon RAG » (`sharing.instance_page`, lu
>   par `notifications._job_url`) avec un texte de document, pas de card ;
> - **chez qui le reçoit** : « Mon RAG » montre « Partagés avec moi » (`index.list_received_rag`) —
>   les documents d'autres comptes que son rappel peut retrouver, à son unité, à un de ses projets
>   ou à lui nommément. Il en garde la main : « Ne plus utiliser » le retire de SON rappel, le geste
>   « Retirer de ma file » d'une card reçue (`reception.hide`, route `api_reception`), que le rappel
>   lit (`store._q_set_aside_by`) ; « Utiliser à nouveau » l'y remet. Le document de l'auteur reste
>   intact. Un fichier y est dit par son seul nom, jamais par le chemin de son auteur ;
> - **le défaut de mes ajouts** reste dans les choix déclarés du profil (privé ou labo,
>   `UserProfile.rag_niveau_defaut`) : un partage au projet est un geste, jamais l'inertie ;
> - **l'assistant** : `set_rag_document_level` et les trois outils d'ajout prennent `project` et les
>   niveaux offerts (privé, unité principale, projet) ; `list_my_rag` dit la cible et les personnes
>   de chaque document, et ce qu'on a partagé au compte (`received`, avec `set_aside`) ;
> - **le nœud du Studio** range chacune de ses entrées, et refuse une card d'entrée en le disant ;
>   l'élément d'un autre compte rend 404, comme un élément absent.
> **Attesté** : `tests_memory.RagSharingTest` (projet comme niveau ; la modale partage au projet et la
> portée descend ; une personne rappelée, gardée après redécoupage, puis retirée ; le retrait emporte
> l'ancre et ses partages ; 404 pour un autre compte et « Mes partages » ; public et collaboration
> refusés ; « Partagés avec moi » et son geste ; l'unité principale seule ; le défaut des ajouts),
> `RagLevelTest` mis à jour, `ModalSharedFamiliesTest`.
> ✅ *(relevé du 2026-12-26 : livré le 22/12 pour une card ou un lot (`9eee97433`,
> `share_item(person=…)`) ; le cas d'un document du RAG n'est pas vérifié.)* Un outil de l'assistant
> pour partager à une PERSONNE (la modale n'en a pas, pour les cards non
> plus).

> 🔄 *(relevé du 2026-12-26 : livrée pour la CARD le 02/12 (`9bb1b3e97`, `a2e224582`) ; reste celui d'une
> CONVERSATION.)* **4ᵉ SURFACE décidée le 2026-09-30 (Fabien) : le fichier de CONTEXTE d'une card ou
> d'une
> conversation.** Le contexte « jetable » (`WAMA_LLM.md`, « CONTEXTE JETABLE ») n'entre PAS dans
> le RAG : il est lu pour l'appel, puis suit sa card ou sa conversation. L'utilisateur peut
> choisir de le GARDER — « + Ajouter à mon RAG » sur le fichier, même endpoint que ①, niveau par
> défaut du profil. Toujours un geste, jamais un ajout automatique (décision du 21/08). À
> implémenter avec le port « Contexte », après la fin du portage de la card v4.
> ✅ *(relevé du 2026-12-26 : livré le 02/12 (`9bb1b3e97`, `a2e224582`).)* **Précisé par Fabien le
> 2026-12-01** : *« ajouter des fichiers contextuels directement dans la
> card sans pour autant les ajouter à son RAG. Ça donnerait la flexibilité de pouvoir ajouter
> localement et ponctuellement du contexte […] À voir si on permet l'ajout au RAG dans le même
> temps »* — et, complémentaire, *« un sélecteur en modale à partir du RAG dans la card d'entrée
> v4 des apps »*. Deux gestes de la card d'entrée v4 de chaque app : ① le port « Contexte » (un ou
> des fichiers lus pour l'appel, qui suivent la card ; une case « garder aussi dans mon RAG »,
> décochée par défaut) ; ② « Depuis mon RAG » (choisir des documents déjà au RAG comme contexte de
> cette card, sans rien redéposer). Les deux passent par la lecture du contexte d'une app (chemin de
> prompt, `process_prompt_for`) — le même point que la lecture du RAG par le Describer (§7septies).
> Plan à valider avec Fabien avant construction. À distinguer du nœud de sortie « Ajouter au RAG »
> du Studio et de la card v4 de « Mon RAG », qui ALIMENTENT le RAG.
> ✅ **Livré le 2026-12-02 (Fabien : « ok, tu peux dérouler »), premier client le Describer** :
> - **un port, `context_document`** (`app_modes.INPUT_TYPES`, marqué `context`) : rôle référence ×
>   `document`, PLUSIEURS fichiers, jamais requis. Ce n'est pas `reference_document` : celui-là
>   nourrit le contenu d'une génération (le Writer), un seul fichier, dans une colonne. Une app
>   l'offre en le nommant dans les entrées de son domaine (le Describer) ; il entre sur les deux
>   chemins de `studio_node_ports` comme un port de l'APP (`_app_context_ports`), donc la card, le
>   Studio et l'outil d'ajout de l'assistant (`add_to_<app>`, argument du même nom) le reçoivent
>   de la même déclaration ;
> - **le rangement** : la table commune des entrées (`register_port_fields(…, table=…)`), par
>   `port_fields.store_received_ports` — le geste des ports secondaires des vues générées, pour une
>   vue écrite à la main ; la card le porte à la duplication et le libère au retrait sans une ligne
>   de plus ;
> - **① « garder aussi dans mon RAG »** : une case du volet du port, décochée par défaut ; cochée,
>   chaque fichier rangé entre aussi au RAG par le geste du gestionnaire (`add_file_to_rag`). La case
>   voyage avec l'envoi de la card (`media_paths.keep_in_rag_field`, miroir JS) ;
> - **② « Depuis mon RAG »** (`wama-rag-pick.js`, route `common:rag_documents`) : la liste des
>   documents que le compte peut lire — les siens et ceux qu'on lui a partagés, la règle de
>   « Partagés avec moi » (`index.pickable_rag`) ; un document choisi est relu, recomposé de ses
>   fragments sans leur recouvrement (`index.rag_document_text`), et entre dans le port comme un
>   `.txt`. Les deux gestes remplissent donc le MÊME port, et la card garde son contexte tel qu'il
>   était au choix — ce qui sert aussi la reproductibilité d'une passe ;
> - **la lecture** : `common/utils/card_context.card_context(élément)` TROUVE les fichiers des ports
>   marqués `context` que le modèle range, et les fait lire par la lecture des fichiers de référence
>   d'une consigne (`reference_comprehension.comprehend_files` : texte d'un document, description
>   d'une image, budget par fichier et global, un fichier illisible ignoré, ce qui est pris dit en
>   console) — une seule règle pour « des fichiers joints à un appel » (la première version la
>   recopiait, ramenée à la revérification du même jour) ; donnée au modèle par
>   `llm_utils.with_context` (ajouté au premier message système : « pour les noms, sigles et
>   faits, ni résumé ni recopié »), paramètre `context=` de `generate_meeting_summary`,
>   `generate_structured_summary` et `verify_text_coherence`. Le Describer le passe à son résumé
>   et à sa cohérence.
> - **plusieurs fichiers POUR un élément** (`app_registry.holds_several` : un port `multi` qui n'est
>   pas de travail) : ses fichiers partent ENSEMBLE avec chaque élément, jamais en lot — la card le
>   marque (`data-port-several`, lu par `WamaApp.addToQueue`), le Studio ne le compte ni en arrivée
>   ni en fichier unique (`generic_runner._file_arguments`), l'outil d'ajout le prend en liste
>   (`tool_api._deposit_on_card`). Relevé par le relecteur neuf de la revérification du même jour :
>   deux documents de contexte faisaient un LOT de deux descriptions ;
> - **« garder aussi dans mon RAG » par le TEXTE** (`index.add_document_text_to_rag`) : un lot de
>   N cards porte N copies du fichier, le RAG n'en garde qu'un document ;
> - **dans la card du Studio** (`compose_only`), le contexte n'a pas ses modalités propres : elle
>   retient des désignations, et sa modale ne charge pas de script ;
> - **l'assistant** : `add_text_to_rag` (le texte saisi dans la card de « Mon RAG »), à côté de
>   `read_rag_document`.
> **Attesté** : `tests_memory.CardContextTest` (toute app qui le nomme l'offre, aucune autre ; lu
> par la lecture commune, borné par son budget ; rangé, au RAG seulement si demandé, un document
> pour N cards ; plusieurs fichiers de contexte, un élément ; recomposition d'un long document),
> `UrlToRagTest.test_the_assistant_tool_is_the_same_gesture`, le miroir JS du suffixe
> (`tests_designation_js`) ; dix-sept contre-épreuves rouges,
> `RagSharingTest.test_from_my_rag_offers_what_i_may_read_and_nothing_before_my_answer`.
> ✅ **Restes soldés le 2026-12-03** (Fabien : « tu peux revérifier tout ça et terminer les restes ») :
> - **le contexte guide aussi la DESCRIPTION** (le plan du 2026-09-30, `WAMA_LLM.md` « CONTEXTE
>   « JETABLE » », point 4) : `describer.workers._context_of` le met dans les options de chaque backend
>   — document, audio, vidéo (`generate_structured_summary(context=)`), image et images-clés par un
>   modèle de vision Ollama (`vision_probe.describe_image_ollama(context=)`, même `with_context`).
>   ⚠ Il n'agit que là où un MODÈLE rédige : BLIP (le tirage « auto » des images-clés) ne reçoit
>   aucune consigne, et un document ou une transcription plus courts que la longueur demandée sont
>   rendus tels quels ; la console le DIT (`model_choice.say_context_unread`). Le résumé et la
>   cohérence, eux, le lisent toujours ;
> - **il est SURVEILLÉ** (`watched`, sur les images-clés, la description, le résumé et la
>   cohérence) et chaque fichier compte (`port_fields.watched_value`, lue par
>   `process_runs.snapshot` : un chemin seul, ou la liste dès deux fichiers). ⚠ Cette page disait que
>   l'ajouter « périmerait d'un coup les cards existantes » : FAUX, écrit sans lire
>   `process_runs._watched_changed`, qui ne compare que les réglages présents aux DEUX dates — et le
>   test le tient désormais ;
> - **la consigne lit plusieurs références** : `reference_field` d'une cible de `PROMPT_TARGETS`
>   nomme un champ, un PORT, ou une liste (`app_metadata._resolve_reference_files`). Le manifeste du
>   Writer l'emploie (`reference_document` + `context_document`), jumelle `writer_01` régénérée. Un port
>   de contexte y est replié à part, sous la MÊME règle que partout (`llm_utils.CONTEXT_RULE` : des noms
>   et des faits, pas une matière à reprendre) et avec son propre budget ;
> - **le générateur** range les ports qui accompagnent l'entrée par `store_received_ports`, dans les
>   deux formes d'ajout (`views_gen`) : « garder aussi dans mon RAG » y vaut comme ailleurs, et la
>   forme « le dépôt crée » ne recevait JUSQUE-LÀ aucun port secondaire (un contexte posté à
>   `describer_01` se perdait sans un mot) ;
> - **un seul aiguillage des sources vers le RAG** : `memory.index.add_source_to_rag` /
>   `add_sources_to_rag` (élément, adresse, téléversement, chemin, texte), appelé par `rag_ajouter`, la
>   card de « Mon RAG » et le nœud du Studio. Un refus n'arrête pas les autres sources ; le nœud du
>   Studio échoue quand même (une sortie non rangée n'est pas une réussite) et dit ce qui est entré.
>
> **Attesté** : `describer.tests_pipeline.CardContextReadByTheProcessesTest`,
> `tests_memory.CardContextTest` (surveillance, références multiples), `StudioRagOutputTest`,
> `tests_codegen_agreement.TheGeneratedUploadKeepsEveryPortThatGoesWithTheInputTest` (toute app) ; et en
> service le 2026-12-03 (navigateur, compte de test) : card de « Mon RAG », port « Contexte » à deux
> fichiers gardés au RAG, « Depuis mon RAG ».
> ⏳ **Ce qui reste** : le rappel AUTOMATIQUE du RAG déclaré par point d'usage (§7septies) — le contexte
> choisi en est le geste manuel ; griser BLIP quand un contexte est joint (`WamaInputMatch` juge ce que
> les modèles déclarent, et aucun ne déclare lire un contexte). ✅ **Décidé et appliqué le 2026-12-04**
> (Fabien) : « Mon RAG » est ouverte à tout compte connecté (`Registry.account_page`, comme « Mes
> souvenirs » le 2026-11-29). Elle était fermée sans le rôle qu'exige la politique des Registres : un tel
> compte recevait un partage dont il ne pouvait pas ouvrir la page.
> Un port tient des fichiers OU des désignations : « Depuis mon RAG » remplace des documents de la
> médiathèque en le DISANT, la médiathèque remplace des documents choisis au RAG comme elle le fait sur
> tout port.

### Le niveau LABO est OPÉRATIONNEL depuis le 2026-08-22 — ce qui manquait n'était pas le LDAP

> ⚠ **Correction d'un diagnostic que j'ai répété plusieurs fois** : j'écrivais « `OrgUnit` 0 en
> base, sync LDAP/SUPANN **prévue** ». C'était **faux sur la moitié qui compte**. Recadrage de
> Fabien (« le LDAP est en place depuis longtemps, je m'identifie via le LDAP ») puis mesure :

| Maillon | État réel au 22/08 avant correction |
|---|---|
| Authentification LDAP | ✅ en place de longue date (`django_auth_ldap`) |
| Remontée SUPANN → **profil** | ✅ **fonctionnait** — le profil de Fabien portait `establishment`, `org_entity_code` et **trois** `org_affiliations` |
| Arbre **`OrgUnit`** | ❌ **VIDE — le seul maillon cassé** |
| Commande de synchro | ❌ **inexistante** (`resolve_org_hierarchy` vivait sans appelant depuis sa création) |

**Livré** : `manage.py sync_org_units` (lecture seule côté annuaire, idempotente) — remonte la
chaîne `supannCodeEntiteParent` depuis `ou=structures`, crée les `OrgUnit` **parents d'abord**
puis rattache, et rafraîchit `org_entity_name`/`org_hierarchy` sur les profils. Bind **anonyme**
suffisant à l'UGE (vérifié) ; 612 entités exposées ; par défaut la commande ne synchronise que
les chaînes **utiles** (celles des codes portés par les profils), pas les 612.

⚠ **Deux réalités d'annuaire découvertes à la mesure, qui ne s'inventent pas :**
1. **Les rattachements multiples sont la NORME, pas l'exception.** L'annuaire UGE porte les codes
   **hérités** (`{IFSTTAR}LESCOT`) **à côté** des codes actuels (`CFR - LESCOT`) pour le **même**
   laboratoire — conséquence de la fusion IFSTTAR → Université Gustave Eiffel. `_resolve_unit`
   refuse alors de deviner (à raison : un partage parti dans la mauvaise entité ne se voit pas),
   ce qui rendait le niveau labo **inatteignable**. D'où `rag_unite_defaut` (`accounts.0016`) et
   un sélecteur d'unité sur « Mon RAG », affiché **seulement à partir de deux** rattachements.
2. **Un code peut être porté par un profil et ABSENT de l'annuaire** — `{EIFFEL}CFR - LESCOT`
   est dans ce cas. Ni la commande ni l'UI ne le taisent : la commande le signale, le profil
   l'affiche « inconnu de l'annuaire », et la page ne le propose pas comme cible (offrir un
   choix qui échouerait ensuite serait pire que ne pas l'offrir).

**Le profil AFFICHE enfin son rattachement** (demande de Fabien) : carte « Rattachement
institutionnel » — établissement, qualité, rattachements marqués reconnu/inconnu, chaîne
d'ancêtres, et le lien vers « Mon RAG ». Ces champs existaient depuis des mois **sans être
visibles nulle part** ; les montrer explique à l'utilisateur pourquoi le partage labo lui est
ouvert ou refusé. Ils restent en **lecture seule** (l'annuaire est autoritaire, rafraîchi au login).

Vérifié de bout en bout sur les **données réelles** (20 contrôles) : annuaire → profil →
`OrgUnit` (avec parent, donc héritage) → unités proposées → résolution → pages rendues.

## 7ter. Entrée au RAG — un GESTE de l'utilisateur, jamais un balayage (CORRIGÉ 2026-08-21)

> ⚠ **CORRECTION DE CONCEPTION.** La première version de cette section décrivait un **balayage** :
> `sync_memory --rag` dérivait ses sources de `detail_registry` et indexait les sorties texte de
> toutes les apps, **tous utilisateurs confondus** — 939 fragments écrits sans qu'aucun
> utilisateur n'ait rien demandé (transcriber 907, describer 19, reader 13, sur 3 comptes).
> Objection de Fabien, confirmée (§ suivant). Les 939 fragments ont été **PURGÉS** (939 → 0,
> souvenirs intacts) — un `RagChunk` est re-dérivable par construction (§3), la purge est donc
> sans perte : ce qui doit entrer au RAG y rentrera par le geste. Le balayage est **retiré**
> (`--rag` refuse désormais, avec l'explication et le renvoi ici).

**Le flux voulu** :

```
sortie d'app → (si l'utilisateur le veut) médiathèque → (ACTION EXPLICITE) → RAG
```

Cas d'usage nommé par Fabien : un scan de notes manuscrites passe par le reader (OCR), et c'est
**ce texte-là** que l'utilisateur ajoute au RAG — où il servira ensuite, par exemple, à rédiger un
compte-rendu depuis une transcription de réunion. La chaîne peut aller loin ; deux principes la
tiennent : **on n'extrait rien** (les apps l'ont déjà fait — ré-extraire produirait un second
texte, différent de celui que l'utilisateur voit), et **rien n'entre sans geste**.

**Le seul point d'entrée** (les gestes des surfaces, `add_item_to_rag` / `add_file_to_rag`,
2026-10-14, y aboutissent tous — §9quater) : `index.add_to_rag(user, texte, source_ref=…, niveau=…)` —
idempotent par `source_id`, `embedding=NULL` au geste (les vecteurs viennent par `reindex()`,
§5bis), et un changement de **niveau** met à jour la visibilité **sans perdre les vecteurs**
(changer la portée d'un document ne doit pas coûter un réindex). Ses pendants :
`remove_from_rag()` — ce qui entre par un geste sort par un geste — et `list_rag()`, la matière
de la future page de gestion (documents, niveau, `vectorises < fragments` ⇒ réindex à faire).
⚠ Ce que devient un document quand sa SOURCE disparaît (retrait, effacement RGPD, rétention…) :
la règle et sa carte complète sont plus bas, « Quand la source disparaît » — le SEUL endroit où
elle s'écrit.

**Ce qui survit de la première version** : le découpage sur frontière de phrase avec 120
caractères de recouvrement (sans lui, une phrase coupée en deux devient introuvable) ; la
réécriture complète quand le contenu change (légitime parce que re-dérivable — le même geste sur
un `MemoryItem` serait une faute) ; et le piège de vérification : tester un RAG demande des mots
du **corpus** (« consentement »), pas du domaine technique (« transcription » rendait 0 sur 907
fragments de transcriptions — ce sont des mots *méta*, ils décrivent le traitement, pas le
contenu).

### Quand la source disparaît — LA règle et sa carte (2026-12-25)

> Écrit le 2026-12-25 à la demande de Fabien (*« ça fait 4 fois qu'on me pose des questions sur la
> même chose […] fais la cartographie de tous les comportements concernés, des consignations et
> décisions prises »*). Les questions avaient été posées cas par cas (un fichier à l'effacement
> RGPD, puis au retrait ordinaire, puis le texte gardé deux fois) sans que la règle d'ensemble soit
> écrite nulle part : c'est ce qui donnait l'impression d'aller-retours. Le CODE, lui, n'a jamais
> fait marche arrière (`git log -S erase_items_from_rag`, `-S rag_documents_from` : 8a4aa6c37,
> 05c08918c, e242037d5, a5c29b961, chacun ajoute un cas).

**La règle** (décisions D0 à D5 ci-dessous ; concile du 2026-12-25 unanime sur sa forme) :
*un document du RAG est indépendant de sa source dès son entrée et ne sort que par un geste qui le
nomme ; toute suppression qui emporte la source d'un document du RAG de l'utilisateur le lui DIT et
lui PROPOSE de le retirer, case décochée ; seul l'effacement RGPD retire d'office, chez tout le
monde, ce qui est tiré de l'élément.* Deux natures d'acte, pas deux règles : l'effacement RGPD est
un DROIT de la personne (la donnée disparaît partout, y compris le texte mot pour mot des
fragments), le retrait ordinaire un CHOIX du seul propriétaire.

**Ce qui entre** (`memory/index.py`) :

| | geste | identifiant |
|---|---|---|
| E1 | « Ajouter au RAG » sur une card — ou sur un FICHIER GÉNÉRÉ, sortie d'une card, qui devient le même geste (`add_file_to_rag` cas ①) : le texte produit par l'app | `<app>:<pk>` (`add_item_to_rag`) |
| E2 | « Ajouter au RAG » sur un fichier texte qui n'est la sortie d'aucune card | `file:<compte>:<empreinte du chemin>` (`add_file_to_rag` cas ②) |
| E3 | case « Garder aussi dans mon RAG » d'un port de CONTEXTE au dépôt (décochée par défaut) : le texte d'un document de référence | `adhoc:<compte>:<empreinte du texte>` (`port_fields.store_received_ports`) |
| E4 | texte saisi, téléversement sur « Mon RAG », page web — aucune card ni fichier du compte derrière | `adhoc:…`, `url:…` |

**Ce qui se passe quand la source disparaît** (mesuré le 2026-12-25) :

| | cas | le RAG | décision |
|---|---|---|---|
| C1 | retrait ordinaire (🗑 card, lot, « Tout effacer ») ; une card partagée dont on se dessaisit compte aussi | la confirmation NOMME les E1/E2/E3 du compte et propose « l'en retirer aussi », DÉCOCHÉE (`rag_documents_from`, `api_released_files_preview`), et dit avec qui un document est PARTAGÉ (`shared`) ; l'assistant pareil (`preview_freed_files`, `remove_from_rag`) | ✅ D4 + D5 + D6 |
| C2 | « fichiers libérés » supprimés ensuite (`released_files.delete_released`) | rien, aucune mention | ✅ D4 (la question a déjà été posée en C1) |
| C3 | effacement RGPD (`share_removal.erase`) | E1 et E2 partent D'OFFICE chez tout le monde, **E3 du propriétaire aussi** (`erase_items_from_rag(owner=…)`, lu sur ses fichiers avant qu'ils partent) | ✅ D2 + D3 + D6 (Q1) |
| C4 | purge de la RÉTENTION (`retention.purge_element`) | la purge ne retire rien ; le PRÉAVIS (courriel J-N) nomme les documents tirés de ce qui va partir, cards et dossier temporaire (`retention.expiring_rag_documents`, `tasks._rag_notice`), une seule fois par compte ; ni une card PARTAGÉE, que la purge cède au lieu de la supprimer (`card_transfer.ceded_on_removal`), ni une épinglée (aucun modèle n'en déclare encore) — UNE lecture, `retention._announced`, pour la liste ET le compte du courriel ; le calendrier montre, lui, la card partagée à sa date (cédée, ou gardée quand elle ne peut changer de main) | ✅ D6 (Q2) |
| C5 | suppression dans le gestionnaire de fichiers (fichier, dossier vidé) ou la médiathèque (asset) | la confirmation nomme les documents et propose « l'en retirer aussi », décochée — la même brique que C1 (`common:api_rag_from_files`, `WamaApp.confirmRemoval` / `ragRemovalExtras` / `removeFromRag`), derrière la garde du gestionnaire (`is_path_allowed`) ; la médiathèque ne nomme que ce dont la source PART (`media_library.services.freed_file` : un fichier rendu à sa card ou gardé pour un autre porteur ne part pas) ; l'assistant les rend (`manage_user_file`, `manage_media_asset` : `rag`). Depuis le 2026-12-27 la fenêtre est celle d'une card : elle dit aussi ce qu'on en a TIRÉ, et qu'un asset partagé est cédé (`ROUTE §10.7.17`) ; une session du Lab la pose aussi | ✅ D6 (Q2) |
| C6 | suppression d'un compte | ses documents partent (clé en cascade, `RagDocument.user`) | — |
| C7 | document dont la source a disparu | « Mon RAG » le marque « source disparue », « Retirer » à côté — jamais retiré d'office (`index.sources_gone`, `list_rag` → `source_gone`, `list_my_rag`) ; un fichier d'un dossier connecté se lit là où il est (`index.source_disk_path`), et un dossier qui ne répond pas ne marque rien ; un `adhoc:` ou un `url:` n'a pas de source vérifiable, jamais marqué | ✅ D6 (Q3) |

✅ **Hors de la carte, dit puis réglé le 2026-12-25** : « Retirer de la médiathèque » depuis le menu « … »
d'une card (`remove_item_from_library`) posait un `confirm` nu ; il passe par la
confirmation commune (`WamaApp.confirmRemoval`, `{asset}` : la question du RAG quand le fichier PART),
comme la page de la médiathèque — `wama-card-menu.js`, garde V8
`tests_released_files.CardMenuLibraryRemovalAsksAboutTheRagTest`.

**Relu à neuf le 2026-12-25** (relecteur sans contexte, sur `94e14edc4`) — corrigé le soir même :
un fichier versé depuis un DOSSIER CONNECTÉ était toujours marqué « source disparue » (il était cherché
sous les médias) ; la lecture `common:api_rag_from_files` recopiait une garde de chemin sans portée par
compte (le dossier d'un autre compte se parcourait, son texte s'extrayait) — elle prend celle du
gestionnaire ; la médiathèque proposait de retirer le document d'un fichier qui ne partait pas ; le
préavis promettait une marque qu'un texte gardé ne reçoit jamais, et nommait les cards épinglées et
celles que la purge cède ; une proposition de partage en attente ne comptait pas comme un partage
(`sharing.persons_of` la compte) ; le texte gardé s'extrayait même pour un compte qui n'en a aucun ;
un retrait du RAG refusé s'affichait réussi ; deux recopies (le filtre du dossier temporaire du préavis,
l'enchaînement de la confirmation dans deux JS) ramenées à une brique.
✅ *(relevé du 2026-12-26 : tranchés, marche ① livrée ce jour (`776c8b839`, `LineageLink`) ; les marches
suivantes vivent en `ROUTE §10.7.17`.)* **Deux points, que Fabien rattache le 2026-12-25 à un mécanisme
UNIVERSEL de filiation** (*« toutes
les questions que tu me poses depuis le début du chantier sont dues au fait qu'on n'a pas mis en place
un mécanisme unique »*) — cartographie et proposition : `WAMA_APP_GENERATION_ROUTE §10.7.17` :
(1) après une CESSION (`card_transfer.transfer_card`), le texte gardé par le DÉPOSANT n'est pas lu par
l'effacement RGPD que fait le nouveau propriétaire (sa clé porte le compte du déposant, la relecture
se fait sous le propriétaire courant) ; (2) un document `adhoc:` est identifié par son texte : un
même texte téléversé à part sur « Mon RAG » part avec l'effacement (même identifiant, aucun compte
de ses origines). Le lien de filiation les tranche tous deux (marche ①).
✅ **Tranchés le 2026-12-26 par la filiation** (décision de Fabien : « une seule table, ta proposition
me convient », `ROUTE §10.7.17`) : chaque geste qui verse au RAG écrit son ORIGINE (`LineageLink`,
`services/lineage.py`) — le texte gardé au dépôt, la card ET son fichier. (1) l'effacement suit ce
lien, quel que soit le propriétaire courant : le texte gardé par le déposant part après une cession ;
(2) un document tiré de plusieurs gestes ne part qu'avec sa DERNIÈRE origine vivante — le même texte
téléversé à part reste, seul le lien de la card effacée part. La confirmation d'une suppression le
dit (« il vient aussi d'une autre source ») ; « source disparue » marque désormais un texte gardé
dont toutes les cards sont parties (il ne l'était jamais : rien ne le reliait à elles). Un document
d'avant la filiation (aucun lien) garde les règles d'avant. Gardes :
`tests_person_sharing.GdprErasureTest.test_the_text_its_depositor_kept_goes_even_after_a_cession`,
`…test_a_text_also_added_apart_stays_when_its_card_is_erased`,
`tests_released_files.RemovalAsksAboutTheRagTest.test_a_document_drawn_from_something_else_too_says_so_and_is_not_gone`,
`tests_memory.CardContextTest.test_a_document_that_leaves_takes_its_lineage_with_it`.
Remarques gardées : l'assistant apprend les documents APRÈS la suppression d'un fichier (la page,
avant) — conforme à D5, la suppression n'en retire aucun ; l'entrée POINTÉE d'une card (un lien) que
l'on supprime ne retire que le lien, son document passe « source disparue » alors que le fichier vit
dans le dossier connecté.

**Relu à neuf une seconde fois le 2026-12-25** (sur la correction `8fbd26031`, règle `/reverif §0 bis`) —
aucun bloquant ; corrigé : un DISTANT tombé laisse son point de montage, VIDE, que `isdir` voyait
vivant (ses documents passaient « source disparue » après un redémarrage de WSL) — une règle,
`remote_mounts.is_mounted` (celle d'`ensure_mounted`), lue par `user_files.mount_alive` et
`live_mount_path` (qui remonte aussi désormais un point vide, comme son docstring le promettait),
et `source_disk_path` n'est plus qu'une lecture de `live_mount_path(remount=False)` ; le COMPTE du
préavis (« N de vos médias seront supprimés ») comptait les cards cédées que sa liste écartait ; le
toast d'un retrait annonçait le nombre DEMANDÉ (un 200 sans rien retiré passait pour un succès) ; la
lecture parcourait un dossier connecté qu'aucune suppression ne peut vider (`api_delete_all` le
cherche sous les médias) ; la normalisation des chemins perdue ; une recopie de `_ceded_objects`
(`answer_cession`). Remarques gardées : « partagé ? » a deux sens légitimes — `_shared_now` (vu
EN CE MOMENT : le dessaisissement) et `sharing.persons_of` (ce qu'un retrait clôt, propositions
comprises) ; le préfiltre de C6 ne sert qu'à un compte sans aucun texte `adhoc:` (un préfiltre par
nom, `source_ref` de `add_document_text_to_rag`, reste à mesurer) ; le préavis coûte trois requêtes
par card de la fenêtre (`ceded_on_removal`) ; `delete_asset` et `freed_file` décident chacun
« ce fichier part-il ? » (`delete_file_unless_shared` / `is_referenced_elsewhere`), d'accord
aujourd'hui ; `resolve_mount_path` écrit un avertissement de journal par appel, donc par fichier
d'un dossier connecté sur « Mon RAG ».

**Relu à neuf une troisième fois le 2026-12-25** (sur `eef250850`) — corrigé : le toast annonçait des
FRAGMENTS sous le mot « documents » (`remove_from_rag` rend des fragments ; la route rend désormais
aussi `documents`) ; remonter un point vide se tentait à CHAQUE résolution d'un distant injoignable
(une page, un lot, une boucle) — un échec attend `user_files.REMOUNT_PAUSE`, dans
`live_mount_path` même ; `is_mounted` listait le nuage et lançait `mountpoint` à chaque appel —
`os.path.ismount`, un `stat`. Les quatre restes consignés ce jour-là, ✅ soldés le soir même (demande
de Fabien) : un dossier connecté qui ne répond pas — distant que le remontage n'a pas ramené, ou
partage monté par le SYSTÈME (`/etc/fstab`, `remote_mounts.declared_point`) et enregistré en LOCAL —
rend `(None, montage)` (`user_files.live_mount_path`) : l'arbre, la liste et la recherche de
l'assistant disent « non accessible » (`user_files.OFFLINE`), jamais un dossier vide ; la pause de
remontage n'a plus qu'un domicile (`user_files.REMOUNT_PAUSE` — `light_inputs` en tentait un second) ;
le préavis compte TOUT (il lisait au plus 1 000 éléments par modèle : un compte qui en avait plus
s'entendait annoncer 1 000), et ne décide un à un que les cards qui PEUVENT se céder
(`card_transfer.maybe_ceded_ids`, lecture groupée) ; la lecture d'un fichier d'un dossier connecté,
qu'aucune suppression du gestionnaire n'atteint, est retirée. L'outil `remove_from_rag` de
l'assistant rendait aussi des fragments sous `removed` : il rend les documents.

**Gardes de D6** (toutes contre-éprouvées, brique rendue inerte → rouge) :
`tests_released_files.RemovalAsksAboutTheRagTest` (partage dit, lecture par fichier et par dossier,
outil `manage_user_file`, marque « source disparue » de la page et de `list_my_rag`) ;
`tests_person_sharing.GdprErasureTest.test_the_text_its_owner_kept_in_the_rag_goes_with_it` (C3) ;
`tests_retention.TempFolderRetentionTest.test_the_notice_names_the_rag_documents_of_what_will_go` et
`…test_the_notice_leaves_out_a_card_the_purge_lets_live` (C4) ; après la relecture à neuf :
`RemovalAsksAboutTheRagTest.test_the_reading_never_walks_another_accounts_files`,
`…test_a_file_of_a_connected_folder_is_marked_only_when_it_is_gone`,
`…test_a_document_offered_to_a_person_says_so_before_it_is_removed`,
`media_library…ProvenanceEtRetraitTest.test_the_rag_question_names_the_file_only_when_the_removal_takes_it`,
et la moitié page dans V8, `tests_released_files.RemovalAsksAboutTheRagInThePageTest`
(`WamaApp.confirmRemoval`, `readRemoval` — `ragFromFiles` jusqu'au 2026-12-27 —, `removeFromRag` : les documents retirés, un refus dit),
`tests_assistant_reach.FindUserFilesTest.test_an_empty_mount_point_is_a_fallen_remote_and_a_failed_remount_waits`
et `…test_a_dropped_system_share_registered_as_local_reads_as_not_accessible`,
`tests_retention.TempFolderRetentionTest.test_the_notice_counts_every_card_with_no_ceiling`,
`tests_released_files.CardMenuLibraryRemovalAsksAboutTheRagTest`.
Geste navigateur `common.released_files` ⑦ (gestionnaire de fichiers) et ⑧ (« Mon RAG ») — ✅ joués
le 2026-12-25 au soir sur le serveur relancé (19/21 ; les deux rouges sont étrangers : la liste
« Inutilisés » de 747 fichiers ne charge pas en 60 s, et deux cards témoins d'un passage de 13 h 07
du geste de lot (`temoin_lot_nocturne_1/2.wav`) dont le fichier n'existe plus font des 404). La médiathèque (C5, asset) n'a pas de geste navigateur à elle : même brique JS.

Base réelle le 2026-12-25 (lecture seule) : **3 documents** au RAG (un E1, un E2, une page web),
aucun sans sa source — l'enjeu est la règle, pas un stock.

**Les décisions de Fabien, datées** :
- **D0** (2026-08-21) : rien n'entre sans geste ; ce qui entre par un geste sort par un geste.
- **D1** (2026-12-01) : la case E3, décochée par défaut.
- **D2** (2026-12-24) : effacement RGPD, « le propriétaire efface partout », un administrateur valide
  si d'autres s'en servent (`WAMA_COLLABORATION §4.8`).
- **D3** (2026-12-24 matin) : à l'effacement RGPD, les fichiers versés au RAG pour eux-mêmes (E2)
  « effacer aussi » — un fragment garde le texte mot pour mot.
- **D4** (2026-12-24 soir) : au retrait ordinaire, « garder au RAG » — verser est un geste à part.
- **D5** (2026-12-25) : « il suffit d'en informer l'utilisateur et lui demander la suppression aussi
  du fichier au RAG » → C1, `a5c29b961`.
- **D6** (2026-12-25 après-midi, « Oui pour les trois », après le concile) : Q1 A, Q2 A, Q3 A, et la
  confirmation dit quand un document est partagé → C1, C3, C4, C5, C7.

**Avis du concile du 2026-12-25** (forme « review », deux passages : 4 avis sur 7 agents —
`albert:gemma-4-31b-it` et `ilaas:gemma-4-31b` deux fois ; en échec : `albert:gpt-oss-120b`, limite
de débit, et `ollama:qwen4` trois fois sans réponse ; arbitre `ilaas:qwen-3.8-27b`, qui n'a pas
siégé). ⚠ Les quatre avis viennent d'une seule famille de modèles : leur unanimité est un accord,
pas une mesure.
- Cohérence : aucune contradiction entre D3 et D4/D5 (droit vs choix) — unanime.
- Règle : celle écrite ci-dessus, avec la clause d'indépendance ajoutée par le contradicteur.
- **Q1** (E3 à l'effacement RGPD) : **A**, E3 part d'office — le RGPD ne demande pas si l'on a
  voulu garder ; une copie mot pour mot de la donnée effacée est une faille. Unanime.
- **Q2** (rétention, gestionnaire, médiathèque) : **A**, informer et proposer — la case dans la
  confirmation du gestionnaire et de la médiathèque, la liste des documents du RAG dans la
  notification d'échéance de la rétention. Unanime.
- **Q3** : **A**, marque « source disparue » sur « Mon RAG », geste « Retirer » à côté, jamais de
  retrait seul. Unanime.
- Un seul chemin : une seule lecture « documents tirés de ce qui part » pour toutes les
  suppressions, une seule sortie (`remove_from_rag`).
- Relu contre le code : la sortie est DÉJÀ unique (`erase_items_from_rag` appelle `remove_from_rag`,
  l.740) ; les lectures sont deux (`rag_documents_from` pour le compte, E3 compris ;
  `erase_items_from_rag` pour tous, sans E3) sur les mêmes briques (`_item_sources`,
  `_file_sources`). La réserve du contradicteur (« un administrateur qui a versé la card d'un autre
  ne peut plus la retirer ») est **infirmée** : il est l'auteur de son document, et l'effacement le
  retire chez tout le monde. Remarque retenue : quand le document est PARTAGÉ, la case retire aussi
  l'accès des autres (ils sont prévenus, `close_all`), et la confirmation ne le disait pas — elle le
  dit depuis D6 (`index._sharing_of`, la case et la confirmation de « Mon RAG »).
- ✅ **Tranché par Fabien le 2026-12-25 (D6)** : A, A, A, et la mention du partage.

### Les NIVEAUX de RAG — écriture ET lecture (décision Fabien 2026-08-21)

**À l'écriture**, l'utilisateur choisit le niveau du document **au moment du geste** :

| Niveau | Qui voit | État |
|---|---|---|
| `'user'` (défaut) | moi seul | ✅ ouvert |
| `'unit'` | les membres de l'unité **et de ses sous-unités** (héritage `OrgUnit.parent`) | ✅ ouvert |
| `'project'` | les membres du projet (traverse les orgs) | **annoncé** — niveau suivant |
| `'public'` | tous | plus tard |

Le niveau **EST** la visibilité `ScopedVisibility` — aucun second modèle de scope. ⚠
**Multi-entités** (précision Fabien) : `org_affiliations` est une **liste** — plusieurs
labos/équipes par utilisateur, plusieurs entités par niveau. Une seule affiliation ⇒ résolue
seule ; **plusieurs ⇒ le geste doit nommer l'unité** (on ne devine pas : un partage parti dans la
mauvaise entité ne se voit pas) ; publier vers un **ancêtre** (département, université) est refusé
tant que les niveaux 3/4 ne sont pas ouverts.

**À la lecture**, `recall(..., rag_niveaux={'user','unit'})` filtre par niveau — le sélecteur
voulu : son RAG, celui du labo, les deux, **ou rien** (`set()` vide = choix légitime, pas une
erreur ; `None` = tout le visible). Chaque niveau reprend **la** branche correspondante de
`scoped_visible_q` — même logique, jamais une réimplémentation qui pourrait diverger. ⚠ Choix
documenté : `{'unit'}` seul **exclut** ses documents privés — « le RAG du labo » ≠ « le mien plus
celui du labo ». Exposé à l'assistant via `memory_recall(niveaux=…)`.

**Le DÉFAUT de niveaux vit sur le profil** (livré 2026-08-22, `accounts.0015`) — deux préférences
distinctes, et non une : `rag_niveau_defaut` (où partent mes ajouts, `'user'` par défaut — le
partage au labo est un geste, jamais l'inertie ; **plus lu depuis le 2026-12-08**, le niveau se
choisit au geste, privé sans choix — ci-dessous) et `rag_niveaux_rappel` (ce que l'IA consulte).
⚠ **`rag_niveaux_rappel` distingue TROIS états**, et c'est la raison de son `null=True` :
`NULL` = jamais choisi ⇒ tout le visible (comportement historique) · `[]` = décoché
volontairement ⇒ **ne rien rappeler** · `[…]` = la sélection. Un `default=list` aurait confondu
les deux premiers et **coupé le RAG de tous les profils existants** au déploiement — le vide n'est
significatif que s'il se distingue de l'absence. Lu par `laboratory_context()` : la préférence
n'est donc pas décorative, elle agit sur le rappel réel de l'assistant. Le sélecteur **à chaque
point d'usage** (par requête, en plus du défaut) reste à venir.

✅ **Le niveau d'un AJOUT se choisit au geste (2026-12-08)** — Fabien : *« Pour le RAG, ça ne va
pas du tout dans le menu déroulant. On ne peut choisir aucune option comme le niveau auquel on veut
l'ajouter »* ; et *« "Niveau de mes ajouts" n'a pas lieu d'être sur la page du RAG si on a
systématiquement un menu déroulant des niveaux en sous-menu contextuel du RAG »*. « Ajouter au RAG »
devient un SOUS-MENU des niveaux, partout où il est offert (menu « … » et clic droit d'une card,
sélection et arbre de fichiers) ; chaque ligne de « Mon RAG » porte un bouton « Niveau », relu au
clic droit (sa rangée est la rangée commune, `.btn-group-actions`) ; la card d'entrée de la page
choisit dans la même liste. **Une seule liste** : `index.rag_levels` — la portée commune bornée par
le registre du RAG (`sharing.scope_choices(user, RagDocument)` : ses `share_scopes`, l'unité
principale seule), et le niveau du document désigné, coché. Elle se lit à l'adresse du niveau
(`common:rag_level`, GET ; le POST change le niveau, inchangé), le document désigné comme à l'ajout
(élément, chemin — `index.path_source_id`, la règle d'`add_file_to_rag` —, ou `source_id`). Un
choix POSTE le niveau à la porte d'ajout : un document déjà au RAG y passe sans réindexation
(`add_to_rag`, « inchangé »). Les PERSONNES restent à « Partager… ». Le réglage « Niveau de mes
ajouts » quitte la page. **Un geste SANS niveau va au RAG PRIVÉ** (outils de l'assistant, Studio,
présélection de la card d'entrée) — Fabien, le soir même : *« ok pour Privé par défaut »*.
`gesture_level` ne lit plus `rag_niveau_defaut` (51 profils sur 51 le portaient à `user` : aucun
comportement ne change) ; la colonne part à la prochaine migration d'`accounts`
(`REMOVAL_LEDGER R292`). Gardes : `tests_memory` (liste, niveau courant
par élément et par chemin, passage sans réindexation, page, geste sans niveau = privé quel que soit
le profil), `tests_tool_effects`, `tests_queue_dnd.RagGestureUnderV8Test`
(sous V8 : lecture, coche, POST avec le niveau, bouton d'une ligne) ; geste nocturne
`check_tree_item_menu` ⑤ joué par le sous-menu.

**Testé, versionné** (`tests_memory.py`, 41 tests) — dont **le** test du niveau labo : un document
partagé au LABO par un de ses membres est rappelable par un membre d'une **ÉQUIPE** du labo
(héritage `parent`), et les trois gardes en face (sans affiliation : refus ; affiliations
multiples sans nom d'unité : refus motivé ; publication vers un ancêtre : refus).

### ⚠ OBJECTION DE FABIEN (2026-08-21) — l'entrée au RAG doit être un GESTE, pas un balayage

> Mots de Fabien : « *Si on veut ajouter un fichier au RAG, il faut le faire explicitement, pas
> ajouter toutes les sorties des apps au RAG.* » Il refusait d'abord d'y croire (« ce n'est pas
> possible qu'on ait fait ça comme ça »). **Vérification faite en base, c'est pourtant l'état
> réel** — et le voici, pour que le débat porte sur des chiffres :

```
RagChunk : 939   ·   source_kind : {'doc': 939}   ·   visibility : {'private': 939}
par utilisateur  : fabien.moreau 751 · regis.blanchet 116 · anonymous 72
exemples source_id : describer:12, describer:18, describer:28, …
```

**Ce que la section ci-dessus démontre, et qui reste vrai** : l'isolation tient. Le scoping fait
son travail, personne ne voit les fragments d'un autre.

**Ce qu'elle ne démontre pas** : le **consentement**. Les 116 fragments de `regis.blanchet` sont
entrés au RAG parce qu'un `sync_memory --rag` a balayé les sorties d'apps de **tous** les
utilisateurs — personne ne l'a demandé, et rien ne l'a annoncé. **Isolation ≠ consentement.** Pour
un laboratoire SHS dont les corpus sont des entretiens, la distinction n'est pas théorique : elle
est la différence entre un index technique et un traitement de données de recherche.

**La dérivation automatique reste le bon mécanisme** — c'est le *déclenchement* qui est en cause,
pas la détection des sources. Trois pistes, à arbitrer par qui possède ce module :

1. **Opt-in par objet** — un geste « ajouter au RAG » sur l'item (transcription, description, doc
   de médiathèque). C'est ce que décrit Fabien. ⚠ **Corrigé le 2026-09-26** : cette ligne disait
   que « l'encart RAG de l'accueil le promet déjà visuellement sans rien faire ». L'encart a été
   RETIRÉ depuis — précisément parce qu'il promettait sans rien faire (le pourquoi est resté dans
   le gabarit, ~~`home.html:698-709`~~ *(ce commentaire n'y est plus : 0 occurrence de « RAG » ni de
   « balayage » dans `wama/templates/home.html`, relevé le 2026-10-31)* : *l'entrée au RAG doit être un GESTE, pas un balayage*,
   arbitrage de Fabien du 21/08). Le constat était donc juste et sa cible n'existe plus ; c'est le
   portage du chat de l'accueil en brique commune qui l'a rendu visible, en raccourcissant le
   fichier de 282 lignes.
2. **Opt-in par utilisateur** — une préférence de profil « indexer mes sorties » (défaut : non).
   ⚠ Précédent à ne pas répéter : `UserProfile.prompt_enrich` existe **sans aucun endpoint ni case
   à cocher** — un champ sans surface reste mort.
3. **Statu quo assumé + information** — si le balayage est conservé, il doit au minimum être
   annoncé aux utilisateurs et réversible (un « retirer du RAG » par objet).

⚠ **Quelle que soit l'option, `indexer(user=…)` existe déjà** (`index.py:100`) mais **aucun appelant
ne le passe** : `sync_memory --rag` indexe globalement. Le paramètre est là, la porte est ouverte.

> ~~**Question ouverte** (non tranchée) : que faire des 939 fragments déjà indexés ?~~
> **✅ TRANCHÉ par Fabien le 2026-08-21** : « rien ne va dans le RAG concernant ces 939
> fragments ». **Purge totale exécutée** (939 → 0, souvenirs intacts), balayage retiré,
> remplacement par le geste explicite avec niveaux — la correction complète est en tête de §7ter.
> L'option 1 (opt-in **par objet**) est celle retenue ; le placement des surfaces d'UI reste à
> décider (jalon 14).

## 7quater. Hook B branché — et deux pièges du rappel lexical

`process_prompt(..., rag=True)` ajoute au prompt des extraits des documents de l'utilisateur,
**avec leur source citée** (`[transcriber:134] …`) : un contexte injecté sans provenance est
invérifiable, et c'est exactement ce qu'on reproche aux RAG opaques. **Opt-in** (`rag=False` par
défaut) et **data-gated** — sans rappel, le prompt sort inchangé. Aucune app ne l'active à ce
jour : le brancher ne change donc encore rien pour un utilisateur.

`rag_semantic=False` par défaut, pour deux raisons cumulées : un rappel sémantique embarque la
requête donc **charge l'embedder à chaque prompt**, sur le chemin interactif et sur un poste où une
série d'embeddings a précédé un crash (§5bis) ; et les 939 fragments n'ont pas encore de vecteur,
donc le sémantique ne rendrait rien de plus. À rebasculer après `--reindex`.
↳ *(relevé du 2026-12-26 : les 939 fragments sont purgés et la vectorisation tourne la nuit depuis le
16/10 (`b705890b3`), ce second motif tombe ; `rag_semantic` reste faux par défaut pour le seul
chargement de l'embedder.)*

### ⚠ Piège 1 — `rank > 0` ne veut PAS dire « ça correspond »

Quand **aucun** terme de la requête n'est connu du dictionnaire, Postgres rend un rang **plancher
de 1e-20 sur TOUTES les lignes**. Or `1e-20 > 0` : le filtre `_rank__gt=0` laissait donc tout
passer. Mesuré : « xyzzy quuxbaz » ramenait les **939** fragments, et le Hook B injectait du
contexte hors-sujet dans un prompt sans la moindre correspondance. Corrigé par un **seuil**
(`SEUIL_LEXICAL = 1e-6`) : six ordres de grandeur au-dessus du plancher, six en dessous du plus
faible vrai positif du corpus (0.06).

### ⚠ Piège 2 — `plainto_tsquery` fait un ET, donc tue les questions en langage naturel

`SearchQuery(phrase)` exige que **tous** les termes soient dans le **même** fragment. « que disent
mes entretiens sur le consentement ? » réclamait donc *disent* ET *entretiens* ET *consentement*
côte à côte → **0 résultat**, là où le seul mot « consentement » en rendait 8. Les termes sont
désormais combinés en **OU**, le RANG faisant le tri. Les mots vides sont écartés par le
dictionnaire français lui-même — inutile d'en tenir une liste.

### Ce que ça donne, sans complaisance

| Requête | Résultat |
|---|---|
| « que disent mes entretiens sur le consentement ? » | ✅ 3 extraits, tous sur le formulaire de consentement |
| « xyzzy quuxbaz » | ✅ 0 — aucun faux positif |
| « photo de chat » | 🟡 2, dont la bonne en 2ᵉ place |
| « anonymisation des données personnelles » | ❌ 3 extraits **hors sujet** (témoignages sur le handicap, appariés sur « personnelles ») |

**Le lexical seul est un REPLI, pas la cible.** Il est bon sur un mot rare et précis, médiocre sur
une requête conceptuelle — le OU ramène du bruit thématique que seul le classement sémantique
sait écarter. C'est précisément à quoi servent les vecteurs, et pourquoi `--reindex` reste la
prochaine marche qui compte. Ne pas conclure de « 3 résultats » que le RAG fonctionne.

## 7septies. Où le RAG SERT — cartographie mesurée (2026-11-29, demande de Fabien)

> *« Un nœud de sortie, c'est uniquement pour ajouter un média de sortie au RAG. Comment gère-t-on
> l'utilisation du RAG ? […] Il faudrait cartographier partout où le RAG peut être utile dans wama
> et vérifier comment il est servi. »* Relevé : tous les appels de `recall()` hors tests, et tous
> les appels d'un modèle de langage (`llm_chat`, `chat_with_*`, `enrich_generative`, les fonctions
> de résumé et de cohérence de `llm_utils`). L'ÉCRITURE (les entrées au RAG) est au §9quater.

**Ce qui est SERVI aujourd'hui — trois lectures, toutes dans l'assistant :**

| lecture | quand | comment |
|---|---|---|
| contexte du labo injecté à chaque tour | domaines `rag=True` : `science`, `design`, `methodology` (`assistant_skills.py:68-91`), sous-agents de ces postures compris | `laboratory_context` (`assistant_skills.py:177`), appelé `assistant_engine.py:2710` ; niveaux choisis par l'utilisateur (`rag_niveaux_rappel`) ; rappel hybride (`store.recall`, `semantic=True` par défaut, l.185) |
| outil `memory_recall` | TOUT domaine, `general` (le défaut) compris — quand le modèle le décide (consigne `assistant_engine.py:85`) | `tool_api.py:2711`, hybride ; mêmes surfaces que l'assistant : web, API v1, MCP, canaux |
| outil `charger_competence` | chargement d'une compétence | rend le contexte du labo de cette compétence (`tool_api.py:2893`) |

Mesuré le même jour : les documents d'utilisateur sont vectorisés par la passe de nuit
(`memory-reindex-nightly`, 01:45, `settings.py:1060`) — ceux de Fabien 28/28 et 10/10.

**Ce qui EXISTE sans servir — le « Hook B » des apps (§7quater) :** `process_prompt(rag=True)`.
Deux défauts, mesurés :
1. **injoignable** : `process_prompt_for` (`app_metadata.py:271-277`), la seule porte des apps, ne
   transmet jamais `rag` — aucune déclaration (`PROMPT_TARGETS`, facette `prompts`) ne peut
   l'allumer ;
2. **mal placé pour une génération** : il colle les extraits À LA FIN de la consigne finale
   (`prompt_pipeline.py:240-249`), APRÈS l'enrichissement. Pour `generative`, cette consigne part au
   modèle d'image ou de musique, qui ne lit pas des paragraphes de documents. Le contexte d'un
   utilisateur sert le modèle de LANGAGE qui enrichit (« un logo pour le labo » → il sait ce qu'est
   le labo), pas le modèle qui dessine. Pour `intent` (consommé par un LLM), la place est juste.

**Où il SERVIRAIT — les appels d'un modèle de langage, un par un :**

| où | appel | utile ? |
|---|---|---|
| enrichissement des consignes : imager, composer (`PROMPT_TARGETS`) | `enrich_generative` (`prompt_pipeline.py:185`) | ✅ comme contexte DE L'ENRICHISSEMENT, jamais dans la consigne finale |
| rédaction : Writer (jumelle `writer_01`, CV, rapport, page) | `writer_01/tasks.py:89` (« Rédige un document… ») | ✅ le cas le plus direct : écrire depuis ses propres documents |
| comptes-rendus et résumés : transcriber, describer, reader | `generate_meeting_summary`, `generate_structured_summary` (`transcriber/workers.py:857`, `describer/workers.py:239-249`, `reader/tasks.py:547`) | ✅ le cas fondateur de l'entrée au RAG (`memory/index.py:19-20` : « rédiger un compte-rendu depuis une transcription de réunion ») — projets, sigles, noms |
| cohérence et correction assistée : transcriber, describer | `verify_text_coherence` (un seul passage depuis le 2026-12-04 ; `transcriber/workers.py::_coherence_step`, `describer/workers.py`) | 🟡 comme LEXIQUE (noms propres, sigles du labo), pas comme faits à réécrire |
| traduction | `translator.py:113,156` | 🟡 terminologie seulement (le glossaire existe déjà : `glossary=`) |
| noms d'intervenants | `suggest_speaker_names` (`transcriber/views.py:670`) | ⚠ données personnelles : rien de l'annuaire n'est au RAG, à ne pas y mettre pour ça |
| concepts de détection (anonymizer, SAM3), mise en forme Markdown (`reader/tasks.py:164`), contrôle qualité (`qc.py`), charte graphique (`theme_charter.py`), descriptions et prospection de modèles | — | ❌ aucune connaissance de l'utilisateur n'y sert |
| Studio | nœud de sortie `rag_output` | lecture : rien de propre — un process d'app hérite de sa déclaration ; écriture : le nœud de SORTIE « Ajouter au RAG » (décidé le 2026-11-29, option B ; ✅ livré le 2026-12-01, §9quater) |

⏳ **Proposition, RETENUE par Fabien le 2026-12-01** (*« ok pour tes recommandations »* ; premier
client : le **Describer**, app ancienne qui mérite des améliorations, puis le **Writer**) : une
DÉCLARATION par point d'usage, lue par la brique commune — la
cible de consigne (`PROMPT_TARGETS` / facette `prompts`) ou le process (résumé, cohérence) dit
`rag` ; `process_prompt_for` le transmet ; le Hook B donne les extraits à l'ENRICHISSEMENT pour
`generative` et les garde dans la consigne pour `intent` ; les niveaux rappelés sont ceux du profil
(`rag_niveaux_rappel`), un réglage de card les surcharge ; les sources utilisées (`rag_sources`,
déjà rendues) se montrent sur la card. La page « Mon RAG » reste celle de l'ÉCRITURE et du
choix des niveaux.
🔄 **2026-12-02 — le geste MANUEL est livré, le rappel automatique reste** : le contexte d'une card
(fichiers joints ou documents choisis « Depuis mon RAG ») est lu par `card_context` et donné au
résumé et à la cohérence du Describer (`llm_utils.with_context`) — détail à la 4ᵉ surface (§9quater).
Le rappel déclaré par point d'usage (`rag` sur la cible ou le process) n'est pas écrit.

## 8. La mémoire « émotionnelle » — RÉSERVÉE, non implémentée (décision 2026-08-20)

Le 4ᵉ type de memorywire annote un souvenir d'une valence + intensité, pour (a) pondérer le rappel
par saillance et (b) adapter le ton. **Non retenu**, pour trois raisons :

1. C'est le seul type **sans producteur mécanique** : les trois autres constatent (un fait, un
   événement horodaté, une séquence d'actions), celui-ci **infère**. L'inférence serait écrite en
   mémoire permanente avec le même statut qu'un fait — ce que `RunOutcome` interdit explicitement
   (« on enregistre un fait, pas un jugement »).
2. Une inférence fausse est **indétectable après coup** : rien contre quoi la confronter.
3. Profiler l'état émotionnel d'un agent public sur son poste, dans un magasin qui a un scope
   `unit` donc **partageable au labo**, n'est neutre ni juridiquement ni socialement.

⚠ **Ne pas confondre deux objets homonymes.** L'émotion **objet de recherche** du Lescot (annotations
sur sujets/médias, protocole, instruments, annotateurs) est de la **donnée métier** : sa place est
dans le modèle de l'app ou la couche dataset (wama-data), avec sa provenance et son protocole.
Elle n'a aucun rapport avec « ce que l'IA croit deviner de l'humeur de l'utilisateur ». Les loger
dans le même champ serait la surcharge de champ déjà proscrite.

**Le bénéfice est obtenu sans l'inférence** : la pondération de saillance (`MemoryItem.salience`)
se **calcule depuis `RunOutcome`** — `corrige`/`relance`/`supprime` = friction sur ce résultat,
`telecharge` = il l'a emporté. Des gestes observés, pas des devinettes, conformément à la doctrine
« on ne se nourrit que de gestes que l'utilisateur fait déjà ». `salience` est donc **dérivé et
recalculable**, jamais saisi.

Le type reste **réservé dans la taxonomie** : si un usage recherche apparaît, il s'ajoute sans
migration de vocabulaire, et ce paragraphe évite de re-litiger la question.

## 9. Ce qu'on n'adopte pas, et pourquoi (état de l'art au 2026-08-20)

| | Licence | Le mur |
|---|---|---|
| **MemPalace** | MIT | Étoiles achetées (audit sur 42 497), benchmark surajusté (issue #29 : correction sur les questions ratées puis re-test sur le même jeu → « 100 % », ramené à 96,6 %), **la structure « palace » n'est pas impliquée** dans le score et dégrade le rappel en reproduction indépendante, **8 vulnérabilités dont 3 critiques** (issue #809) non corrigées. |
| **mem0** | Apache 2.0 | Self-host = conteneur API + Postgres/pgvector + **Neo4j**. Optimisations propriétaires hors du SDK OSS (dit par leur README). Vendeur VC unique → risque de relicence. |
| **Letta / MemGPT** | Apache 2.0 | C'est un **runtime d'agent**, pas une couche mémoire → même verdict que Hermes (§16.7) : 2ᵉ ordonnanceur à côté du `resource_governor` = corps étranger. |
| **Zep / Graphiti** | Apache 2.0 | Exige un **serveur de graphe externe** (Neo4j 5.26+/FalkorDB). Coût LLM par épisode très élevé. CE self-hosted de Zep retirée. |
| **cognee** | Apache 2.0 | Le graphe comme primitive de rappel principale = sur-ingénierie ; re-crée un modèle de données parallèle. |

**Ce qu'on emprunte quand même** : le *contrat* de memorywire (§5) ; la **rétention verbatim** et le
**rappel scopé** de MemPalace (ses deux bonnes idées) ; la **fenêtre de validité** de Graphiti — le
vrai apport du graphe temporel, qui coûte deux colonnes et non un serveur ; le **merge dédupliqué**
de mem0, mais proposé et non appliqué.

⚠ Tous les scores LOCOMO publiés sont **auto-mesurés** (Zep a publié une réfutation du papier mem0).
Ne rien arbitrer sur ces chiffres.

## 10. Jalons

| # | Jalon | État |
|---|---|---|
| 1 | Extension `vector` installée + activée sur `wama_db` | ✅ 2026-08-20 (pgvector 0.6.0) |
| 2 | `bge-m3` + `embed.py` | ✅ 2026-08-20 — le modèle **était déjà tiré** dans Ollama |
| 3 | Modèles + migration `common/0007` + `store.py` (5 opérations) | ✅ 2026-08-20 — **inerte, aucun appelant** |
| 4 | `project.py` + `manage.py sync_memory` : projection `RunOutcome` → `MemoryItem` | ✅ 2026-08-20 — mais **rien à projeter**, cf. §7bis |
| 5 | ~~Indexation RAG des sorties texte (balayage)~~ **REFONDU** : entrée par GESTE — `add_to_rag` / `remove_from_rag` / `list_rag` | ✅ 2026-08-21 — balayage **retiré**, 939 fragments **purgés** (§7ter) |
| 6 | Branchement `prompt_pipeline` **Hook B** (`rag=True`, opt-in) | ✅ 2026-08-21 — §7quater |
| 7 | wama-dev-ai : `memory.json` → `MemoryItem` (`provenance='dev-ai'`) | ✅ 2026-08-21 — **25 souvenirs, 0 approuvé** |
| 8 | Outil `memory_recall` dans `tool_api.py` | ✅ 2026-08-21 — 49 outils, scopé |
| 9 | Entrée au registre `common/mecanismes.py` | ✅ 2026-08-21 — 5 mécanismes + `common/memory/` **ajouté aux dossiers balayés** (il en était absent : 4 modules invisibles, « non rattachés : 0 » mentait) |
| 10 | ~~Entrée catalogue `AIModel` pour `bge-m3`~~ | ✅ **le jalon n'avait pas lieu d'être** — `bge-m3` y était déjà. Mais un VRAI défaut a été trouvé et corrigé : 3 modèles d'embedding étaient typés `llm`, donc **sélectionnables comme modèles de chat** à budget VRAM serré |
| 11 | Journal `/common/journal/` (couche 1) + captation générique (couche 2) | ✅ 2026-08-20 — §9bis |
| 12 | **tool_api : lecture générique** (`list_my_items` / `get_item_detail`) — §9ter | ✅ 2026-09-11 — 13 gardes ; les 2 réserves traitées (date ISO + bloc `raw` ; aucun adapter au listing). Reste la dépréciation des ~10 `get_<app>_status` |
| 13 | **Niveaux de RAG** — `rag_niveaux` dans `recall()` + `memory_recall(niveaux=…)` + niveaux à l'écriture | ✅ 2026-08-21 — 31 tests, héritage équipe→labo prouvé |
| 14 | **Surfaces du geste** : bouton « Ajouter au RAG » + **page de gestion** (défauts de niveaux, liste, retrait, état des vecteurs) | ✅ 2026-08-22 — **placement tranché : l'INSPECTEUR**, pas les cards (§9quater) ; page `/common/rag/` ; 10 tests — → menu « … » seul depuis le 2026-11-01 (§9quater) |

**Validation empirique du jalon 3** (2026-08-20, 21 contrôles, 0 échec) — écriture verbatim, dédup
par `content_hash`, garde-fou « approbation sans approbateur » refusée, brouillon LLM invisible au
rappel, isolation entre deux utilisateurs, `forget()` qui invalide sans supprimer, `merge()` qui
n'écrit rien, `expire()` en `dry_run` qui ne compte que du non-approuvé, et **rappel sémantique
sans mot commun** (« quel traitement pour du son Apple ? » → « pour un fichier m4a, décoder avant
Whisper ») — ce dernier prouve que le vectoriel apporte ce que le lexical ne peut pas trouver, et
que la fusion RRF classe bien les deux (`{'vecteur/memory': 1, 'lexical/memory': 1}`).

*(Le paragraphe « Rien n'appelle la brique » de la version du 20/08 est retiré — il contredisait
les jalons 6/8/14 livrés depuis : appelants réels dans `assistant_engine.py`, `common/views.py`,
`prompt_pipeline.py::_rappel_rag`, `sync_memory.py`.)*

## 11. Hors périmètre (tracé ailleurs)

- **Traçage des process + génération de code réutilisable hors WAMA** → scope **wama-data**. Point
  de jonction : le type `procedural`, dont le format de stockage est **déjà** `common/prompt_skills/`
  (ROADMAP §16.7 : « ce qui manque n'est pas le dossier mais **l'écrivain** » — cette brique est
  l'écrivain). *(Corrigé le 2026-10-31, en accord avec `WAMA_HARNESS §7.1` et `WAMA_LLM §0bis` :
  le procédural de DÉVELOPPEMENT s'écrit dans `.claude/skills/` — l'écrivain existe, c'est
  `/skill-forge`, contrôle `check_skills` ; `prompt_skills/` est un autre format, résolu par le
  CODE pour un modèle qui ne choisit pas. Deux formats, deux mécanismes de sélection.)*
- **Anonymisation du texte avant écriture** (PII dans un souvenir partagé au labo) → `ROADMAP §16.4`,
  Presidio + GLiNER FR. À rebrancher ici quand ce composant existera : un `MemoryItem` de scope
  `unit` ou `public` devra passer la porte privacy.

## 7quinquies. Corpus SYSTÈME — la doc de WAMA pour l'assistant ✅ (2026-10-03, décision de Fabien)

Mesuré ce jour : l'assistant ne lisait AUCUN document de WAMA. Livré, sans brique neuve de
classement ni second modèle de droits — `common/memory/docs_corpus.py` relie quatre pièces :

- **liste et garde** : `docs_catalog.DOCS` et `visible_to` — le prédicat du lecteur `/common/docs/`,
  appelé au rappel. Un membre n'atteint que la doc utilisateur, un administrateur tout, un
  visiteur rien ; une doc cachée se lit comme une doc inconnue ;
- **découpage** : `doc_sections.sections()` puis `split_text` ; chaque fragment garde la ligne et
  le titre de sa section, et la marque `[intention ⏳]` quand la section se déclare ;
- **substrat** : `RagChunk` (`source_kind='doc'`, `source_id='wama-doc:<clé>'`), SANS propriétaire
  et privé — donc invisible de `scoped_visible_q` : hors de « Mon RAG », de `memory_recall` et du
  contexte de laboratoire. Seul `recall(include_docs=True)` y mène ;
- **accès** : outils `search_docs` (hybride) et `read_doc` (sommaire ou section), transverses.

**Ce n'est pas le balayage retiré le 21/08** : la règle du GESTE protège le consentement sur ce
qu'un utilisateur a produit ; ici rien n'appartient à un utilisateur. La phrase « aucune autre
porte d'écriture » (§7ter) vaut donc pour le RAG DES UTILISATEURS, et reste entière.

**Les journaux datés (`Doc.journal`) n'entrent pas** : lisibles en entier par `read_doc`, jamais
rappelés par morceaux. Un extrait de doc de construction porte une mise en garde (trace datée).

**Actualisation** : `sync_memory --docs`, et la tâche nocturne `common.sync_docs_corpus` (01:25),
toutes deux SANS modèle ; un fragment inchangé garde son vecteur. Mesuré : 50 docs, 6 654
fragments, projection 2 s, vecteurs 79 s. Éprouvé par deux tours réels d'assistant (recherche,
lecture de section, réponse citée) ; 17 gardes dans `tests_docs_corpus.py`.

⏳ Restes : ~~les vecteurs des fragments NEUFS attendent `sync_memory --reindex` (geste explicite,
§5bis) — à décider : les calculer aussi la nuit~~ — décidé et câblé le 2026-10-16 (lot nocturne
01:45, encadré du §5bis) ; `WAMA_MECANISMES.md` et `docs/dev/briques.md` à
régénérer (`doc_facts`), tenus par une autre instance ; la doc UTILISATEUR ne compte qu'un doc.

**Défaut du découpage, corrigé le 2026-11-04 (`9ea761023`)** — trouvé par le council de
l'assistant (`WAMA_HARNESS §7.4`), dont les agents ne trouvaient pas `ROUTE §10.6` : `read_doc`
ne voyait que 33 sections de la route (~8 000 lignes), aucune après la §10.5. Une ligne qui
COMMENCE par du code en ligne (« ```` ```html ```` », l.4658) ouvrait un bloc de code jamais fermé,
et tout ce qui suivait n'était plus des titres — pour le lecteur, le RAG des docs, `check_docs`
et `doc_plans`. La règle de Markdown vit désormais une fois, `doc_sections.code_fence` (CommonMark
§4.5), lue aussi par le Writer (`document_sections`, et sa jumelle JS `brick-text-sections.js`).
Mesuré doc par doc : seule la route changeait (33 → 50 sections). Garde de corpus :
`tests_doc_sections.CorpusTest.test_no_document_of_the_corpus_ends_inside_a_code_block`.
⏳ Trois lectures voisines repèrent le code par MOTIFS (en ligne et blocs) plutôt que par lignes de
clôture, sur des réponses de modèle surtout : `fact_tags._CODE_OU_TAG`,
`assistant_engine._CODE_SPAN`, `insideCodeBlock` de `wama-assistant-voice.js` — sans effet mesuré
(0 balise de fait en ligne au corpus), non alignées.
