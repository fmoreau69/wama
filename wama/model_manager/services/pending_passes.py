"""
LES PASSAGES DE BANC INTERROMPUS — ce qu'un modèle a DÉJÀ répondu quand sa source l'a empêché de finir.

Décision de Fabien, 2026-12-26 : « il faut garder un lot d'évaluation tant qu'il n'a pas été au bout quand
la raison est clairement un problème de disponibilité du fournisseur (quota). La suppression ne serait
faite qu'au succès ». Un banc n'a pas de card où garder ses réponses : une mesure qu'une panne ou le
plafond du jour laissait inachevée ne se rangeait pas, ET perdait tout ce qui avait répondu — une paire
FLORES+ (1 012 phrases) ne pouvait donc jamais finir chez une source qui sert 800 appels de fond par jour.

Un JOURNAL par (protocole, modèle, référence), sous `logs/` comme les tentatives du banc de code
(`code_bench.attempts_path`) : un état de travail, la note vit en base. On n'y fait qu'AJOUTER des lignes,
au moment où chaque réponse arrive : un processus tué ne perd rien, deux passages du même modèle ne
s'effacent pas, un fichier illisible un instant n'est jamais écrasé. Ses lignes :
  • `item` — la RÉPONSE d'un élément, un refus du modèle compris (`network_retry.replied`), jamais une
    panne ni une erreur de la machine (mémoire de la carte, moteur) : elles se redemandent ; sa durée, sa date, et l'EMPREINTE de ce qui a été demandé : une
    phrase, une page ou une consigne qui change ne reprend pas une réponse à une autre question ;
  • `counted` — ces éléments sont entrés aux échecs gardés (`internal_quality.fold_failed_attempts`) : le
    passage qui les reprend ne les compte pas deux fois ; `failures` — ces échecs eux-mêmes, tant que le
    modèle n'a aucune note où les ranger ;
  • `ranged` — ces éléments sont dans la note : leurs réponses ne servent plus.
Le fichier s'efface quand il n'a plus rien à dire, donc au succès, et pas avant.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

#: Au-delà, une réponse gardée se redemande : un nom servi par un fournisseur (ou une étiquette `latest`)
#: désigne un autre modèle au fil des mois, et une note ne mêle pas deux modèles.
RESUME_DAYS = 30


def folder() -> Path:
    """Le dossier des passages interrompus — jetable dans une suite de tests, qui n'écrit jamais dans
    l'arbre du code."""
    from django.conf import settings
    from wama.common.services.runtime_side import running_tests
    if running_tests():
        import tempfile
        return Path(tempfile.gettempdir()) / f'wama_test_bench_passes_{os.getpid()}'
    return Path(settings.BASE_DIR) / 'logs' / 'bench_passes'


def fingerprint(*asked) -> str:
    """L'empreinte de ce qui est DEMANDÉ pour un élément (phrase, langues et consigne ; page et réglages)."""
    return hashlib.sha256(json.dumps(asked, ensure_ascii=False).encode('utf-8')).hexdigest()[:16]


def file_fingerprint(path) -> str:
    """L'empreinte du CONTENU d'un fichier demandé ('' s'il ne se lit pas : la page échouera d'elle-même)."""
    try:
        with open(path, 'rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()
    except OSError:
        return ''


def _read(path: Path) -> tuple:
    """`(éléments, échecs, en-tête)` d'un journal. Une ligne coupée par un arrêt est sautée ; un fichier
    absent est vide ; un fichier qui ne se lit pas LÈVE (`OSError`) — l'appelant décide."""
    items, failures, about = {}, {}, {}
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except FileNotFoundError:
        return items, failures, about
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if 'item' in entry:
            items[entry['item']] = entry
        elif 'model_key' in entry:
            about = entry
        for item in entry.get('counted') or ():
            if item in items:
                items[item]['counted'] = True
        for item in entry.get('ranged') or ():
            items.pop(item, None)
        if 'failures' in entry:
            failures = entry['failures']
    return items, failures, about


class PendingPass:
    """Le passage interrompu d'UN modèle sur UNE référence. `failures` : les échecs gardés en attendant
    une première note (`FAILED_ATTEMPTS_KEY`), {} dès qu'une note les porte."""

    def __init__(self, protocol: str, model_key: str, reference: str):
        self.about = {'protocol': protocol, 'model_key': model_key, 'reference': reference}
        name = re.sub(r'[^A-Za-z0-9.]+', '-', f'{protocol}_{model_key}').strip('-')
        self.path = folder() / f'{name}_{fingerprint(protocol, model_key, reference)}.jsonl'
        self.items, self.failures, self.readable = {}, {}, True
        self.reload()

    def reload(self) -> None:
        """Relit le journal : un autre passage du même modèle a pu y écrire depuis."""
        try:
            self.items, self.failures, _about = _read(self.path)
            self.readable = True
        except OSError as exc:
            self.readable = False
            # Rien ne se reprend cette fois, et rien n'est écrasé : le journal ne fait que s'allonger.
            logger.warning('[bench] passage interrompu illisible, non repris : %s (%s)', self.path.name, exc)

    def answered(self, prints: dict) -> dict:
        """`{élément: {'answer', 'seconds', 'at', 'counted'}}` des éléments de `prints` (`{élément:
        empreinte}`) déjà répondus à la MÊME demande, depuis moins de `RESUME_DAYS` jours."""
        since = (datetime.now(timezone.utc) - timedelta(days=RESUME_DAYS)).isoformat(timespec='seconds')
        return {item: self.items[item] for item, asked in prints.items()
                if (self.items.get(item) or {}).get('asked') == asked and self.items[item]['at'] >= since}

    def keep(self, item: str, asked: str, answer: dict, seconds: float) -> None:
        """Garde la réponse d'un élément, dès qu'elle arrive."""
        self._append({'item': item, 'asked': asked, 'answer': answer, 'seconds': round(float(seconds), 3),
                      'at': datetime.now(timezone.utc).isoformat(timespec='seconds')})

    def count(self, items, failures: dict = None) -> None:
        """Les réponses de `items` sont entrées aux échecs gardés — ceux de la note, ou `failures` tant
        que le modèle n'en a pas."""
        # Illisible, le journal porte des échecs qu'on ne connaît pas : ne pas les remplacer.
        self._append({'counted': list(items), **({'failures': dict(failures or {})} if self.readable else {})})

    def drop(self, items) -> None:
        """Les éléments `items` sont RANGÉS, et la note porte les échecs : leurs réponses partent. Le
        journal est relu — un autre passage a pu y écrire — et ne s'efface que s'il ne garde plus rien."""
        self._append({'ranged': list(items), 'failures': {}})
        try:
            kept, failures, _about = _read(self.path)
            if not kept and not failures:
                self.path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning('[bench] passage interrompu non nettoyé : %s (%s)', self.path.name, exc)

    def _append(self, entry: dict) -> None:
        """Une ligne de plus, en UNE écriture. Un disque qui refuse n'arrête pas la mesure en cours."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            head = '' if self.path.exists() else json.dumps(self.about) + '\n'
            with open(self.path, 'a', encoding='utf-8', newline='\n') as f:
                # Le saut de ligne d'abord : une ligne coupée avant elle n'emporte pas celle-ci.
                # En ASCII : ni séparateur de ligne Unicode, ni demi-caractère qui ne s'écrirait pas.
                f.write(f'{head}\n{json.dumps(entry)}\n')
        except OSError as exc:
            logger.warning('[bench] réponse non gardée : %s (%s)', self.path.name, exc)


def waiting_failures(model_keys=None) -> list:
    """`[(model_key, échecs gardés)]` des modèles qu'une panne empêche d'avoir leur première note — la
    disponibilité de leur source les compte (`internal_quality.evaluation_failures`)."""
    wanted = None if model_keys is None else set(model_keys)
    found = []
    for path in sorted(folder().glob('*.jsonl')):
        try:
            _items, failures, about = _read(path)
        except OSError:
            continue
        if failures and about.get('model_key') and (wanted is None or about['model_key'] in wanted):
            found.append((about['model_key'], failures))
    return found
