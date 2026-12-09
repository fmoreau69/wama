"""Une colonne quitte une table EN DEUX TEMPS — les opérations de migration qui le tiennent.

POURQUOI (2026-12-04). Un processus déjà lancé (gunicorn, workers) nomme TOUS les champs qu'il connaît
dans chaque requête. Un `RemoveField` ordinaire joué sous lui met ses pages en erreur jusqu'à la
prochaine relance : vécu sur `/anonymizer_01/`, par une substitution de `models` du bac à sable.

Le motif existait, écrit à la main (`accounts/0030`, `anonymizer/0050`) ; `DetachField` le porte :
  1. le champ quitte l'ÉTAT des migrations, la colonne reste — l'ancien code la lit encore ;
  2. elle accepte le vide, pour que le code neuf, qui ne la nomme plus, puisse créer une ligne.
La colonne se supprime par `DropRetiredColumns`, dans une migration jouée APRÈS la relance. Un champ qui
revient au modèle avant elle retrouve sa colonne (`RestoreField`). Toutes se défont : une jumelle se retire
en rejouant ses migrations à l'envers.
"""
import re

from django.db import migrations
from django.db.migrations.operations.base import Operation

_OPERATION = re.compile(r"migrations\.(RemoveField|AddField)\(\s*model_name='(\w+)',\s*name='(\w+)'")


def _bound(field, model, name, *, free=False):
    """Une copie de `field` posée sur `model` ; `free` : qui accepte le vide."""
    copy = field.clone()
    copy.null = copy.null or free
    copy.set_attributes_from_name(name)
    copy.model = model
    if field.remote_field and getattr(field.remote_field, 'model', None) is not None:
        copy.remote_field.model = field.remote_field.model
    return copy


def _alter(editor, model, name, *, to_free):
    """La colonne du champ accepte le vide (`to_free`), ou reprend sa contrainte d'origine."""
    field = model._meta.get_field(name)
    if field.column is None or field.null:         # plusieurs-à-plusieurs : pas de colonne ; déjà libre
        return
    pair = (field, _bound(field, model, name, free=True))
    editor.alter_field(model, *(pair if to_free else reversed(pair)))


class DetachField(migrations.RemoveField):
    """`RemoveField` qui laisse la colonne en base, sans valeur obligatoire."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = from_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            _alter(schema_editor, model, self.name, to_free=True)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            _alter(schema_editor, model, self.name, to_free=False)

    def describe(self):
        return f'Retire {self.name} from {self.model_name}, its column kept until the next restart'


class RestoreField(migrations.AddField):
    """`AddField` d'un champ dont la colonne est encore là (`DetachField` sans `DropRetiredColumns`)."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            field = model._meta.get_field(self.name)
            kind = field.db_type(schema_editor.connection) if field.column else None
            if kind:            # il a pu changer de type en revenant ; sans effet sur une colonne qui l'a déjà
                table, column = map(schema_editor.quote_name, (model._meta.db_table, field.column))
                schema_editor.execute(f'ALTER TABLE {table} ALTER COLUMN {column} TYPE {kind} USING {column}::{kind}')
            _alter(schema_editor, model, self.name, to_free=False)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        model = from_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            _alter(schema_editor, model, self.name, to_free=True)

    def describe(self):
        return f'Restore {self.name} to {self.model_name}, on the column it had left'


class DropRetiredColumns(Operation):
    """Le second temps : supprime des colonnes que plus aucun modèle ne déclare. `fields` : `{nom: champ}`,
    tels que le modèle les déclarait — ce qui permet de les rendre."""

    def __init__(self, model_name, fields):
        self.model_name, self.fields = model_name, fields

    def deconstruct(self):
        return type(self).__qualname__, [self.model_name, self.fields], {}

    def state_forwards(self, app_label, state):
        pass

    def _columns(self, app_label, state):
        model = state.apps.get_model(app_label, self.model_name)
        fields = [_bound(field, model, name, free=True) for name, field in self.fields.items()]
        for field in fields:
            # Une clé étrangère déclarée ici nomme sa cible en CHAÎNE (`'common.OrgUnit'`) : la migration
            # la résout dans l'état, comme le ferait le modèle (vu le 2026-12-09, première clé retirée).
            target = getattr(field.remote_field, 'model', None) if field.remote_field else None
            if isinstance(target, str):
                field.remote_field.model = state.apps.get_model(target)
            # Jamais attachée à un modèle, la copie n'a pas reçu sa colonne cible : la clé primaire,
            # comme Django la pose à l'attache (`ForeignObject.do_related_class`) — sans elle, rendre
            # la colonne échoue.
            if field.remote_field and getattr(field.remote_field, 'field_name', '') is None:
                field.remote_field.field_name = field.remote_field.model._meta.pk.name
        return model, fields

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model, fields = self._columns(app_label, to_state)
        declared = {f.column for f in model._meta.local_concrete_fields}
        wrong = sorted(declared & {f.column for f in fields})
        if wrong:
            raise ValueError(f'{app_label}.{self.model_name} déclare encore {", ".join(wrong)}')
        for field in fields:
            schema_editor.remove_field(model, field)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        model, fields = self._columns(app_label, to_state)
        for field in fields:
            schema_editor.add_field(model, field)

    def describe(self):
        return f'Drop the retired columns {", ".join(self.fields)} of {self.model_name}'


def in_two_steps(source: str, has_column) -> tuple:
    """`(la migration réécrite, les champs retirés)` — d'une migration que Django vient d'écrire, chaque
    `RemoveField` devient un `DetachField`, et l'`AddField` d'un champ dont la colonne est encore en base
    (`has_column(modèle, champ)`) un `RestoreField`."""
    retired, used = [], set()

    def rewritten(match):
        operation, model, name = match.groups()
        if operation == 'RemoveField':
            retired.append(name)
            own = 'DetachField'
        elif has_column(model, name):
            own = 'RestoreField'
        else:
            return match.group()
        used.add(own)
        return match.group().replace(f'migrations.{operation}', own)
    result = _OPERATION.sub(rewritten, source)
    if used:
        at = result.index('from django')
        line = f"from wama.common.utils.column_retirement import {', '.join(sorted(used))}\n"
        result = result[:at] + line + result[at:]
    return result, retired
