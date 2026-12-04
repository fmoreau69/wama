"""
Gabarit `apps.py` (palier A3b, route §10.3) — le `ready()` rendu depuis la facette `inspector`.

Rendable UNIQUEMENT quand la registration detail est DÉCLARATIVE (`inspector.detail_spec`,
posée par `register_app_detail_spec` — A3a) : une app à adapter code (logique irréductible,
ex. transcriber) n'est PAS régénérable ici et le rendu la refuse — jamais de fichier qui
perdrait une logique. Le rendu compose exclusivement des briques communes :
`register_batch_sync` (si `processing.batch_link_model`), `register_app_preview`
(`inspector.preview`), `register_app_detail_spec` (`inspector.detail_spec`).

Limite consignée : les kwargs étendus de `register_app_preview` (duration/width/height/
properties_field — describer, enhancer) ne sont pas retenus par PreviewRegistry, donc pas
extraits : leurs apps restent hors gabarit tant que la rétention n'est pas ajoutée (bac
« porter »).
"""
from __future__ import annotations

import pprint
from pathlib import Path


def apps_file_path(app_id: str) -> Path:
    import wama
    return Path(wama.__file__).parent / app_id / 'apps.py'


def _config_class(app_id: str) -> str:
    return ''.join(p.title() for p in app_id.split('_')) + 'Config'


def render_apps(manifest: dict) -> tuple:
    """(source, raison) — apps.py complet, ou (None, raison) si la facette ne porte pas de
    quoi le régénérer sans perte (detail code, item_model inconnu…)."""
    from ..builtin.app import _GEN_MARK
    app_id = manifest.get('key')
    body = manifest.get('body') or {}
    insp = body.get('inspector') or {}
    proc = body.get('processing') or {}
    item_model = proc.get('item_model')
    spec = insp.get('detail_spec')
    if not item_model:
        return None, 'processing.item_model absent'
    if insp.get('detail_registered') and not spec:
        return None, ('detail enregistré par ADAPTER CODE (logique irréductible) — '
                      'non régénérable, passer par register_app_detail_spec d\'abord')
    verbose = (body.get('identity') or {}).get('verbose_name') or manifest.get('name') or app_id
    link = proc.get('batch_link_model')
    preview = insp.get('preview') if insp.get('preview_registered') else None

    mark = _GEN_MARK.format(app_id=app_id)
    # UN ÉLÉMENT PAR DOMAINE À ROUTES PROPRES (`ROUTE §11 #42`, reste ii, 2026-11-16) : chacun
    # s'inscrit sous SA surface, comme dans l'app réelle (`audio_enhancer`) — `views_gen.element_bodies`.
    from .views_gen import element_bodies
    elements = element_bodies(body, app_id)
    modeles = list(dict.fromkeys(
        m for _s, _p, b in elements for m in ((b.get('processing') or {}).get('item_model'),
                                              (b.get('processing') or {}).get('batch_link_model'))
        if m))
    lignes = [
        '"""',
        f"{mark} — apps.py GÉNÉRÉ par write_back_app (facette inspector, gabarit A3b).",
        '',
        'Le ready() ne fait que COMPOSER des briques communes depuis des déclarations',
        '(batch_sync, preview, spec detail). Ne pas éditer à la main : rejouer write_back',
        'après modification du manifeste.',
        '"""',
        'from django.apps import AppConfig',
        '',
        '',
        f'class {_config_class(app_id)}(AppConfig):',
        "    default_auto_field = 'django.db.models.BigAutoField'",
        f"    name = 'wama.{app_id}'",
        f"    verbose_name = {verbose!r}",
        '',
        '    def ready(self):',
        f"        from .models import {', '.join(modeles)}",
    ]
    for _surface, _prefix, _body in elements:
        _proc, _insp = _body.get('processing') or {}, _body.get('inspector') or {}
        surface = _surface or app_id
        item_model, link = _proc.get('item_model'), _proc.get('batch_link_model')
        spec = _insp.get('detail_spec')
        preview = _insp.get('preview') if _insp.get('preview_registered') else None
        if link:
            lignes += [
                '        try:',
                '            from wama.common.utils.batch_sync import register_batch_sync',
                f'            register_batch_sync({link})',
                '        except Exception:',
                '            pass',
            ]
        else:
            # FK DIRECTE (forme converter) : pas de modèle de liaison, mais l'invariant « un lot
            # sans membre n'existe pas » vaut aussi — sans ce branchement, le lot vidé de la
            # jumelle survivait en base (trou A4 de l'audit 31/08 ; l'app réelle l'avait payé le
            # 28/08 sur clear_all). Détection par la MÊME lecture de facette que views_gen.
            from .views_gen import _donnees
            d = _donnees({**manifest, 'body': _body})
            if not d.get('_raison') and d.get('batch') and d.get('batch_fk'):
                lignes += [
                    '        try:',
                    '            from wama.common.utils.batch_sync import register_batch_sync',
                    f'            register_batch_sync({item_model}, direct_fk=True)',
                    '        except Exception:',
                    '            pass',
                ]
        if preview:
            # `file_field=None` se REJOUE (2026-11-24) : l'app qui n'a aucun média d'entrée à
            # décrire le déclare ainsi (le composer, `preview_registry.create_simple_adapter`) ;
            # omis, l'aperçu de la jumelle prenait le défaut `input_file`, une colonne qu'elle n'a
            # pas (mesuré sur composer_01).
            kwargs = ''.join(f", {k}={v!r}" for k, v in (('file_field', preview.get('file_field')),
                                                         ('user_field', preview.get('user_field')))
                             if v or (k == 'file_field' and k in preview))
            lignes += [
                '        from wama.common.utils.preview_utils import register_app_preview',
                f"        register_app_preview('{surface}', {item_model}{kwargs})",
            ]
        if spec:
            rendu = pprint.pformat(spec, width=88, sort_dicts=True).split('\n')
            lignes += [
                '        from wama.common.utils.detail_registry import register_app_detail_spec',
                f"        register_app_detail_spec('{surface}', {item_model}, {rendu[0]}"
                + (')' if len(rendu) == 1 else ''),
            ]
            if len(rendu) > 1:
                pad = ' ' * len(f"        register_app_detail_spec('{surface}', {item_model}, ")
                lignes += [pad + l for l in rendu[1:]]
                lignes[-1] += ')'
    # Les PISTES de marques temporelles (`inspector.tracks`, 2026-11-24 — marche 1 de `ROUTE §10.7`) :
    # la déclaration de l'app, rejouée telle quelle. Chaque piste est relue par `track_from_dict`
    # (un champ inconnu arrête le rendu) et écrite par sa représentation : des littéraux, rien
    # d'autre. Une piste déclarée pour un modèle que ce `ready()` n'importe pas n'est pas perdue en
    # silence : le rendu est refusé.
    tracks = insp.get('tracks') or {}
    if tracks:
        from wama.common.catalog.marks import (InvalidTracks, Track, track_from_dict, validate)
        unknown = sorted(set(tracks) - set(modeles))
        if unknown:
            return None, f"inspector.tracks : modèle(s) hors de l'app {', '.join(unknown)}"
        lignes.append('        from wama.common.catalog.marks import Track, register_tracks')
        for model_name in modeles:
            if model_name not in tracks:
                continue
            try:
                declared = [track_from_dict(t) for t in tracks[model_name]]
            except (InvalidTracks, TypeError) as exc:
                return None, f'inspector.tracks[{model_name}] : {exc}'
            problems = validate(declared)
            if problems:
                return None, f"inspector.tracks[{model_name}] : {' ; '.join(problems)}"
            lignes.append(f'        register_tracks({model_name}, (')
            for track in declared:
                shown = ', '.join(f'{name}={getattr(track, name)!r}'
                                  for name in Track.__dataclass_fields__
                                  if name in ('key', 'label')
                                  or getattr(track, name) != Track.__dataclass_fields__[name].default)
                lignes.append(f'            Track({shown}),')
            lignes.append('        ))')
    # Le CHAMP de chaque port qui ne porte pas son nom (`inspector.port_fields`, 2026-11-24,
    # `common/utils/port_fields`) : la déclaration de l'app, rejouée telle quelle — même règle que les
    # pistes, un modèle que ce `ready()` n'importe pas refuse le rendu.
    port_fields = insp.get('port_fields') or {}
    # … et l'ancienne colonne des ports passés dans la table commune des entrées
    # (`inspector.port_legacy_fields`, 2026-11-25), rejouée en `legacy=`.
    legacy_fields = insp.get('port_legacy_fields') or {}
    table_fields = insp.get('port_table') or {}
    # … et les anciens noms des ports renommés (`inspector.port_aliases`, 2026-11-26), en `aliases=`.
    alias_fields = insp.get('port_aliases') or {}
    # … et le cache texte déclaré d'un contenu (`inspector.port_caches`, 2026-12-01), en `caches=`.
    cache_fields = insp.get('port_caches') or {}
    if port_fields or legacy_fields or table_fields or alias_fields or cache_fields:
        unknown = sorted((set(port_fields) | set(legacy_fields) | set(table_fields)
                          | set(alias_fields) | set(cache_fields)) - set(modeles))
        if unknown:
            return None, f"inspector.port_fields : modèle(s) hors de l'app {', '.join(unknown)}"
        lignes.append('        from wama.common.utils.port_fields import register_port_fields')
        for model_name in modeles:
            if (model_name in port_fields or model_name in legacy_fields or model_name in table_fields
                    or model_name in alias_fields or model_name in cache_fields):
                mapping = {str(p): str(f) for p, f in dict(port_fields.get(model_name) or {}).items()}
                legacy = {str(p): str(f) for p, f in dict(legacy_fields.get(model_name) or {}).items()}
                table = tuple(str(p) for p in table_fields.get(model_name) or ())
                aliases = {str(o): str(p) for o, p in dict(alias_fields.get(model_name) or {}).items()}
                caches = {str(p): str(f) for p, f in dict(cache_fields.get(model_name) or {}).items()}
                lignes.append(f'        register_port_fields({model_name}, {mapping!r}'
                              + (f', table={table!r}' if table else '')
                              + (f', legacy={legacy!r}' if legacy else '')
                              + (f', aliases={aliases!r}' if aliases else '')
                              + (f', caches={caches!r}' if caches else '') + ')')
    item_model = proc.get('item_model')
    revisions = proc.get('revisions')
    if revisions is not None:
        # Sorties dont la copie se garde SANS QU'ON LE DEMANDE (`processing.revisions`) : l'état de
        # travail d'une app qui ajuste son dernier rendu (le Writer) ou qui s'édite à la main. Les
        # versions que l'utilisateur garde ne se déclarent pas. `fields` : ces seules sorties.
        fields = (revisions.get('fields') if isinstance(revisions, dict) else None) or ()
        kept_args = f', fields={tuple(fields)!r}' if fields else ''
        lignes += [
            '        from wama.common.services.revisions import keep_outputs',
            f"        keep_outputs('{app_id}'{kept_args})",
            '        from wama.common.services.retention import register_retention_model',
            f'        register_retention_model({item_model}._meta.label)',
        ]
    linked = proc.get('linked_files') or {}
    if linked:
        # Une sortie qui en DÉSIGNE d'autres (l'index des pistes séparées) : une version les pointe.
        lignes.append('        from wama.common.services.revisions import link_files')
        lignes.extend(f"        link_files('{app_id}', {str(field)!r}, "
                      + ', '.join(f'{role}={str(declared[role])!r}' for role in ('files', 'restored')
                                  if declared.get(role)) + ')'
                      for field, declared in sorted(linked.items()))
    lignes.append('')
    return '\n'.join(lignes), None
