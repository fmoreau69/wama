"""
Moteur d'INGEST — validate → (sandbox) store → verify → promote → un-ingest.

Propriétés NON négociables (spec §2) :
  - IDEMPOTENT      : ré-ingérer (même kind+key) = UPDATE, jamais de doublon.
  - TRANSACTIONNEL  : tout-ou-rien (@transaction.atomic).
  - RÉVERSIBLE      : `un_ingest` retire la ligne (+ un_write_back si le kind écrit des dérivés).
  - TRAÇABLE        : `source` conservé ; les dérivés (quand projection) portent `_manifest_key`.
  - VERIFY          : `verify` diffe la projection-depuis-manifeste contre l'état courant des registres.

SANDBOX = un manifeste `visibility='private'` — une PORTÉE, réutilise EXACTEMENT ScopedVisibility.
La DEMANDE de promotion est un autre état (`Manifest.promotion_requested_at`), et `promote()` fait
passer le manifeste AU SYSTÈME (sans propriétaire), pas seulement au public (2026-10-18).

Le manifeste est la SOURCE AUTORITAIRE. Les entrées dérivées ne s'éditent JAMAIS à la main.
"""

from __future__ import annotations

from typing import Any, Optional

from django.db import transaction

from .envelope import Envelope
from .kinds import get_kind


# ── Validation ─────────────────────────────────────────────────────────────────
def validate(manifest: dict) -> list[str]:
    """Erreurs d'enveloppe + erreurs de body (déléguées au kind) + références pendantes.
    Liste vide = valide."""
    env = Envelope.from_dict(manifest)
    errs = list(env.envelope_errors())
    if env.manifest_kind:
        try:
            kind = get_kind(env.manifest_kind)
        except KeyError as e:
            return errs + [str(e)]
        body = manifest.get('body', {}) or {}
        try:
            errs += list(kind.validate(body) or [])
        except Exception as e:   # un validateur ne doit jamais casser l'ingest
            errs.append(f"validateur '{kind.kind}' a levé: {e!r}")
    # Composition (SPEC §7.3) : une référence pendante rend le manifeste INVALIDE — le corpus
    # est du matériel d'apprentissage, un exemple aux références cassées enseigne le faux.
    _, pendantes = resolve_requires(manifest)
    errs += [f"requires: référence pendante {p} (aucun manifeste extractible)" for p in pendantes]
    return errs


def resolve_requires(manifest: dict) -> tuple[list[dict], list[str]]:
    """Résout les références `requires` de l'ENVELOPPE (SPEC §7.3) — kind-agnostique.

    Retourne (résolus, pendantes) :
      - résolus  : les manifestes cités, extraits via `get_kind(kind).extract(key)` ;
      - pendantes: les références 'kind:key' qu'aucun extracteur ne sait produire
        (kind inconnu, extracteur absent, ou clé introuvable).
    """
    resolus, pendantes = [], []
    for ref in (manifest.get('requires') or []):
        kind_id, key = (ref or {}).get('kind'), (ref or {}).get('key')
        if not kind_id or not key:
            pendantes.append(repr(ref))
            continue
        try:
            kind = get_kind(kind_id)
            cible = kind.extract(key) if kind.extract else None
        except Exception:
            cible = None
        found = cible
        if not found:
            # Un manifeste VALIDÉ que rien ne sait encore extraire (2026-12-24, Fabien : « J'ai déjà
            # validé : beartype, diffq et samplerate ») : une librairie pip promue au système n'a de
            # paquet installé qu'après l'installation — celle que l'installation de la librairie qui
            # la REQUIERT pose justement d'abord. La référence se lit alors au magasin ; une
            # proposition en attente ne compte pas. Ici, et pas dans l'extraction : l'export au
            # corpus ne doit pas écrire ce que le paquet installé ne confirme pas.
            from .corpus import system_manifest
            found = system_manifest(kind_id, key, validated=True)
        if found:
            resolus.append(found)
        else:
            pendantes.append(f"{kind_id}:{key}")
    return resolus, pendantes


# ── Store (idempotent, transactionnel, sandbox par défaut) ──────────────────────
class KeyTaken(ValueError):
    """La clé désigne déjà le manifeste d'un AUTRE (un autre compte, ou le système) : un compte ne
    l'écrase pas. Le motif est destiné à l'utilisateur."""

    def __init__(self, kind: str, key: str):
        self.kind, self.key = kind, key
        super().__init__(f"La clé « {key} » désigne déjà un manifeste {kind} qui n'est pas le vôtre : "
                         f"choisissez-en une autre.")


@transaction.atomic
def ingest(manifest: dict, *, user=None, promote_to: Optional[str] = None,
           strict: bool = True):
    """Crée ou met à jour la ligne `Manifest` (idempotent sur kind+key).

    Par défaut le manifeste reste en SANDBOX (`visibility='private'`). Passer `promote_to` pour publier
    directement (project/unit/public) — sinon on teste d'abord, puis `promote()`.
    `strict=True` → lève ValueError si invalide ; sinon stocke quand même avec `errors` renseigné.
    """
    from ..models import Manifest  # import tardif (chargement des apps)

    errs = validate(manifest)
    if errs and strict:
        raise ValueError("Manifeste invalide:\n- " + "\n- ".join(errs))

    env = Envelope.from_dict(manifest)
    visibility = promote_to or env.visibility or 'private'

    obj, _created = Manifest.objects.select_for_update().get_or_create(
        manifest_kind=env.manifest_kind, key=env.key,
        defaults={'name': env.name},
    )
    # La clé est UNIQUE pour toute l'instance (`unique_together`) : un compte qui ingère sous la clé
    # d'un manifeste qui n'est pas le sien le prendrait — propriétaire et corps remplacés (verrou 0
    # de `WAMA_DATA_WORLD` point G, 2026-12-05 ; D16 le signalait). Sans compte (une proposition de
    # rôle, une commande), rien ne change : c'est la voie du système.
    if user is not None and not _created and obj.owner_id != getattr(user, 'pk', None):
        raise KeyTaken(env.manifest_kind, env.key)
    # Pour un COMPTE, la portée ne s'écrit pas par l'enveloppe : c'est le geste « Partager »
    # (`sharing.partager` : auteur, cible qui le couvre, bornes du registre, consentement) qui la
    # pose. Une ligne neuve naît privée, une ligne redéposée garde la sienne — ce que font ses
    # appelants (`user_datasets.save`, `proposals.propose`) ; la porte, elle, ne le vérifiait pas
    # (écart 9 de `WAMA_COLLABORATION §4.8`, 2026-12-07). Sans compte, c'est la voie du système.
    if user is not None:
        kept = ('private', '', '') if _created else (obj.visibility, obj.scope_project or '',
                                                     obj.scope_org_unit or '')
        asked = (visibility, env.scope_project or '', env.scope_org_unit or '')
        # Revenir au privé n'ouvre à personne, quel que soit le code de portée qui l'accompagne.
        if promote_to or (asked != kept and visibility != 'private'):
            raise ValueError("La portée d'un manifeste ne s'écrit pas à son dépôt : elle se pose par "
                             "le geste « Partager… ».")
    obj.name = env.name
    obj.world = env.world
    obj.schema_version = env.schema_version
    obj.description = env.description
    obj.owner = user if user is not None else obj.owner
    obj.visibility = visibility
    obj.scope_project = env.scope_project or ''
    obj.scope_org_unit = env.scope_org_unit or ''
    obj.projects = env.projects
    obj.source = env.source
    obj.requires = list(env.requires or [])
    obj.body = env.body
    obj.errors = errs
    obj.save()
    return obj


def promote(obj, *, by=None):
    """Passe un manifeste AU SYSTÈME : plus de propriétaire, portée publique, demande close.

    Promouvoir n'est pas partager (décisions de Fabien, 2026-10-18, `ROADMAP §29`) : un élément
    partagé à tous reste à son auteur ; un élément promu n'est plus à personne. Le geste est celui
    d'un admin, gardé par la vue. L'auteur reste nommé pour l'attribution (`source.proposed_by`,
    jamais écrasé par une promotion suivante), et le valideur aussi (`source.promoted_by`).

    Jusqu'à cette date, `promote(obj, visibility, scopes)` ne changeait que la portée, et son seul
    appelant (`proposals.apply`) donnait l'élément à l'admin qui validait : 8 des 13 manifestes
    du magasin appartenaient à leur valideur."""
    source = dict(obj.source or {})
    if obj.owner_id and not source.get('proposed_by'):
        source['proposed_by'] = obj.owner.get_username()
    if by is not None:
        source['promoted_by'] = by.get_username()
    obj.owner = None
    obj.visibility = 'public'
    obj.scope_project = obj.scope_org_unit = ''
    obj.promotion_requested_at = None
    obj.source = source
    obj.save(update_fields=['owner', 'visibility', 'scope_project', 'scope_org_unit',
                            'promotion_requested_at', 'source', 'updated_at'])
    # Le MÊME geste pour la ligne du registre (étape 3) : un modèle promu n'est plus à son auteur.
    from .ownership import promote_row
    promote_row(obj.manifest_kind, obj.key)
    return obj


# ── Extraction (LIT les registres → manifeste) ──────────────────────────────────
def extract(kind: str, key: str) -> Optional[dict]:
    """Produit le manifeste d'un objet EXISTANT en lisant les registres courants (round-trip)."""
    mk = get_kind(kind)
    if not mk.extract:
        raise NotImplementedError(f"kind '{kind}' n'implémente pas extract()")
    return mk.extract(key)


def write_back(manifest: dict, *, apply: bool = False, accept_losses: bool = False):
    """Projette (write-back) le manifeste vers l'état committé — geste EXPLICITE, jamais automatique
    (propriété de sûreté §2.1). `apply=False` = DRY-RUN (plan) ; `apply=True` = écrit. Délègue au kind.

    La garde des DEUX sens (2026-11-08, `manifests/losses.py`) : une application qui ferait
    DISPARAÎTRE un fait des registres — un manifeste en retard sur une modification faite depuis
    dans le code ou la base — est REFUSÉE sans rien écrire, sauf `accept_losses=True`. Le refus est
    `{'error', 'losses'}`. Les kinds qui écrivent en base sont MESURÉS : l'état est relu avant et
    après l'écriture, dans un point de sauvegarde qu'une perte annule. Le kind `app` écrit du code,
    qu'aucune transaction n'annule : la comparaison se fait AVANT, sur les facettes qu'il projette."""
    env = Envelope.from_dict(manifest)
    mk = get_kind(env.manifest_kind)
    if not mk.write_back:
        raise NotImplementedError(f"kind '{env.manifest_kind}' n'implémente pas write_back()")
    if not apply or accept_losses or not mk.extract:
        return mk.write_back(manifest, apply=apply)
    before = _current_state(mk, env.key)
    if before is None:                       # rien d'existant : aucune perte possible
        return mk.write_back(manifest, apply=apply)
    from .losses import lost_facts
    if env.manifest_kind == 'app':
        from .builtin.app import PROJECTED_FACETS
        body = manifest.get('body') or {}
        facets = [f for f in PROJECTED_FACETS if body.get(f)]
        current = before.get('body') or {}
        losses = lost_facts({f: current.get(f) for f in facets}, {f: body.get(f) for f in facets},
                            'body')
        if losses:
            return _loss_refusal(env, losses)
        return mk.write_back(manifest, apply=apply)
    with transaction.atomic():
        result = mk.write_back(manifest, apply=apply)
        after = _current_state(mk, env.key)
        losses = lost_facts(before, after) if after is not None else []
        if losses:
            transaction.set_rollback(True)
            return _loss_refusal(env, losses)
    return result


def _current_state(mk, key):
    """Le manifeste de l'état courant, ou None quand l'objet n'existe pas (ou ne s'extrait pas)."""
    try:
        return mk.extract(key) or None
    except Exception:
        return None


def _loss_refusal(env, losses) -> dict:
    from .losses import describe
    return {'kind': env.manifest_kind, 'key': env.key, 'losses': losses,
            'error': (f"application refusée : elle ferait disparaître {len(losses)} fait(s) des "
                      f"registres ({'; '.join(describe(losses, 3))}) — le manifeste est en retard "
                      f"sur une modification faite depuis ; le régénérer, ou accepter les pertes.")}


# ── Verify (diff manifeste ↔ état courant) ──────────────────────────────────────
def verify(manifest: dict) -> list[dict]:
    """Retourne la liste des écarts entre le manifeste fourni et l'état courant des registres.

    Si le kind fournit `verify`, on l'utilise. Sinon : on `extract` l'état courant et on diffe les `body`.
    Chaque écart = {path, manifest, current}. Liste vide = fidèle.
    """
    env = Envelope.from_dict(manifest)
    mk = get_kind(env.manifest_kind)
    if mk.verify:
        return list(mk.verify(manifest) or [])
    if not mk.extract:
        raise NotImplementedError(f"kind '{env.manifest_kind}' n'a ni verify ni extract")
    current = mk.extract(env.key) or {}
    return diff_dicts(manifest.get('body', {}) or {}, current.get('body', {}) or {})


# ── Un-ingest (réversible) ───────────────────────────────────────────────────────
@transaction.atomic
def un_ingest(kind: str, key: str) -> bool:
    from ..models import Manifest
    mk = get_kind(kind)
    qs = Manifest.objects.select_for_update().filter(manifest_kind=kind, key=key)
    obj = qs.first()
    if not obj:
        return False
    if mk.un_write_back:
        # `apply=True` EXPLICITE : révoquer, c'est appliquer. L'appel se faisait sans, donc la
        # révocation d'une `library` partait en dry-run — la ligne Manifest était supprimée mais
        # la projection n'était jamais défaite. Silencieux, parce que les deux hooks n'avaient pas
        # le même contrat (corrigé le 2026-08-05, cf. un_write_back_app).
        mk.un_write_back(obj.as_manifest(), apply=True)
    obj.delete()
    return True


# ── Utilitaire de diff récursif ──────────────────────────────────────────────────
def diff_dicts(a: Any, b: Any, path: str = '') -> list[dict]:
    """Écarts a(=manifeste) vs b(=courant). Ordre des listes ignoré pour les listes de scalaires."""
    out: list[dict] = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            out += diff_dicts(a.get(k, _MISSING), b.get(k, _MISSING), f"{path}.{k}" if path else k)
    elif isinstance(a, list) and isinstance(b, list):
        if _all_scalar(a) and _all_scalar(b):
            if sorted(map(_norm, a)) != sorted(map(_norm, b)):
                out.append({'path': path, 'manifest': a, 'current': b})
        else:
            n = max(len(a), len(b))
            for i in range(n):
                ai = a[i] if i < len(a) else _MISSING
                bi = b[i] if i < len(b) else _MISSING
                out += diff_dicts(ai, bi, f"{path}[{i}]")
    else:
        if _norm(a) != _norm(b):
            out.append({'path': path, 'manifest': _show(a), 'current': _show(b)})
    return out


class _Missing:
    def __repr__(self):
        return '∅'


_MISSING = _Missing()


def _all_scalar(xs) -> bool:
    return all(not isinstance(x, (dict, list)) for x in xs)


def _norm(x):
    if x is _MISSING:
        return _MISSING
    if isinstance(x, tuple):
        return list(x)
    return x


def _show(x):
    return '∅ (absent)' if x is _MISSING else x
