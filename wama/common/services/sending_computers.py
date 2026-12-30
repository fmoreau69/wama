"""Les POSTES qui envoient des prises à WAMA (2026-12-30, `ROADMAP §32.8`) : leur clé, et où ils en sont.

Fabien : *« que wama suive l'avancée pour le guider sur d'éventuels problèmes »*. Un poste (le relais copié sur un PC, ou
WAMA lui-même qui écoute) dit chaque étape ; la page « En direct » la montre, avec quoi faire quand elle échoue.

LA CLÉ NE SAIT QU'ENVOYER : ouvrir une prise, l'écrire, la finir (WAMA répond par le nom des fichiers rangés), dire où l'on en
est. Ni lire un fichier, ni lister, ni lancer, ni effacer — celle du compte entier, posée en clair sur un PC partagé, savait
tout. Seule son empreinte est gardée ici ; retirer le poste la ferme.
"""
from __future__ import annotations

import hashlib
import secrets

from django.utils import timezone

PREFIX = 'wama-envoi-'
#: Ce qu'un poste peut dire de lui, dans l'ordre où il l'atteint ; `(libellé, est-ce fini)`.
PHASES = {
    'waiting': ('Pas encore lancé', False), 'python': ('Python du poste', False), 'install': ('Installation', False),
    'searching': ('Recherche des flux', False), 'listening': ('Écoute', False), 'sending': ("Envoi de la fin", False),
    'done': ('Terminé', True), 'failed': ('Arrêté', True),
}
#: `code -> que faire` : l'erreur qu'un poste rencontre, dite avec le geste qui la lève.
ADVICE = {
    'python_missing': "Python manque sur ce PC. L'installer depuis python.org en cochant « Add python.exe to PATH », puis relancer.",
    'python_old': 'Le Python de ce PC est trop ancien (3.9 au moins). En installer un récent depuis python.org, puis relancer.',
    'venv': "Le dossier du relais n'est pas inscriptible. Le copier ailleurs, par exemple dans Documents, puis relancer.",
    'pip': "Le PC n'a pas pu télécharger la librairie LSL. S'il passe par un proxy, l'écrire dans « proxy.txt », à côté du lanceur.",
    'liblsl': "La bibliothèque LSL ne se charge pas. Sous Windows, installer « Visual C++ Redistributable », puis relancer.",
    'no_stream': "Aucun flux LSL ne se diffuse. Vérifier que le logiciel de l'appareil est lancé et que son option LSL est cochée ; "
                 "le pare-feu du PC doit laisser passer LSL.",
    'disk': "Le disque est plein. Libérer de la place, puis relancer.",
    'pylsl_here': 'La librairie « pylsl » manque à WAMA : un administrateur l\'installe (manage.py install_library pylsl).',
}
#: Sans nouvelle depuis ce temps, un poste qui n'a pas fini est dit muet.
SILENT_S = 20
#: Un poste qui ne dit pas ses étapes est vu à ses envois ; un envoi par seconde ne s'écrit pas à chaque fois.
SEEN_EVERY_S = 5
MOST_STREAMS = 64


def _hashed(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def issue(user, name: str, software: str, here: bool = False):
    """Un poste de plus. Rend `(ligne, clé)` ; la clé ne se relit plus ensuite."""
    from wama.accounts.models import SendingComputer
    key = PREFIX + secrets.token_urlsafe(32)
    return SendingComputer.objects.create(user=user, name=str(name)[:80] or software, software=software, here=here,
                                          key_hash=_hashed(key)), key


def bearer_of(key: str):
    """Le poste qui porte cette clé, ou None. Un compte fermé n'envoie plus rien."""
    from wama.accounts.models import SendingComputer
    if not key.startswith(PREFIX):
        return None
    return SendingComputer.objects.select_related('user').filter(key_hash=_hashed(key), user__is_active=True).first()


def note(computer, said) -> dict:
    """Ce qu'un poste dit de lui. Rend `{stop}` : la personne a demandé la fin (WAMA qui écoute s'y plie ; un relais lancé
    sur un PC ne s'arrête que là-bas)."""
    said = said if isinstance(said, dict) else {}
    phase, code = said.get('phase'), said.get('code')
    if phase not in PHASES:
        raise ValueError('étape inconnue')
    streams = [{'name': str(s.get('name'))[:120], 'computer': str(s.get('computer') or '')[:120], 'count': int(s.get('count') or 0)}
               for s in (said.get('streams') or [])[:MOST_STREAMS] if isinstance(s, dict)]
    computer.report = {'phase': phase, 'said': str(said.get('said') or '')[:500], 'code': code if code in ADVICE else '',
                       'streams': streams}
    computer.seen_at = timezone.now()
    computer.save(update_fields=['report', 'seen_at'])
    computer.refresh_from_db(fields=['stop_asked'])
    return {'stop': computer.stop_asked}


def sent(computer, over: bool = False) -> None:
    """Une prise vient d'arriver de ce poste. RTMaps et un programme à soi ne disent pas leurs étapes (`note`) : leur envoi les dit
    pour eux ; celui qui les dit garde les siennes."""
    report, phase = computer.report or {}, 'done' if over else 'listening'
    if report and not report.get('by_sending'):
        return
    now = timezone.now()
    if report.get('phase') != phase or not computer.seen_at or (now - computer.seen_at).total_seconds() > SEEN_EVERY_S:
        type(computer).objects.filter(pk=computer.pk).update(report={'phase': phase, 'by_sending': True}, seen_at=now)


def described(computer) -> dict:
    report = computer.report or {}
    label, over = PHASES[report.get('phase') or 'waiting']
    # Une écoute que WAMA lance parle en quelques secondes ; muette depuis sa naissance, elle est morte. Un relais téléchargé, lui, attend.
    heard = computer.seen_at or (computer.created_at if computer.here else None)
    age = (timezone.now() - heard).total_seconds() if heard else None
    return {'id': computer.pk, 'name': computer.name, 'software': computer.software, 'here': computer.here,
            'phase': report.get('phase') or 'waiting', 'label': label, 'over': over, 'said': report.get('said') or '',
            'advice': ADVICE.get(report.get('code') or '', ''), 'streams': report.get('streams') or [],
            'silent': bool(not over and age is not None and age > SILENT_S), 'stopping': computer.stop_asked and not over}


def computers_of(user) -> list:
    return [described(c) for c in user.sending_computers.order_by('-pk')]


def ask_stop(user, pk) -> bool:
    return bool(user.sending_computers.filter(pk=pk, here=True).update(stop_asked=True))


def forget(user, pk) -> bool:
    """Retire le poste : sa clé ne vaut plus rien. Ses prises restent."""
    return bool(user.sending_computers.filter(pk=pk).delete()[0])
