"""
Les OPÉRATIONS d'exploitation de WAMA — ce qu'un administrateur lance depuis la page
« Exploitation » (`common:operations`) ou par l'assistant (`dev_run_operation`), au lieu d'ouvrir
un terminal (2026-11-14, `ROADMAP §31.1`, demande de Fabien : « certaines fonctions pourraient être
intéressantes à exécuter depuis WAMA, comme les tests, check_docs »).

DÉCLARATIF ET PUR : ce module ne lance rien et n'importe ni Django ni les outils de développement —
la page le lit pour AFFICHER les opérations, le serveur de développement pour les LANCER
(`dev_inspect.dev_run_operation`, en tâche de fond, par `manage.py`). Une opération est une
commande de `manage.py` aux arguments FIGÉS ; au plus UN argument libre, borné par une expression
régulière — jamais une ligne de commande composée par l'appelant.

Toutes sont des CONTRÔLES (elles lisent, mesurent, écrivent au plus leur propre rapport), sauf
`tests`, qui joue un module de tests par le lanceur de WAMA (base de test, médias de test), et
`remount_shares`, qui refait le remontage des dossiers connectés que fait le démarrage
(`start_wama_prod.sh`) — sans rien créer ni retirer (2026-12-16, demande de Fabien : « un bouton
d'exécution sur une page qui va bien au niveau admin »).
"""
import re

#: `argv` : les arguments de `manage.py`, `{argument}` à la place de l'argument libre.
#: `argument` : `{'label', 'pattern', 'example'}` quand l'opération en prend un.
OPERATIONS = {
    'check_docs': {
        'label': 'Références de la documentation', 'icon': 'fa-link',
        'description': "Chaque fichier, symbole ou ligne que les docs et les skills citent existe-t-il encore ?",
        'argv': ['check_docs'],
    },
    'doc_facts': {
        'label': 'Blocs générés des docs', 'icon': 'fa-file-circle-check',
        'description': "Les blocs que WAMA génère dans ses docs sont-ils à jour des registres ? (ne régénère rien)",
        'argv': ['doc_facts', '--check'],
    },
    'manifest_export': {
        'label': 'Corpus de manifestes', 'icon': 'fa-boxes-stacked',
        'description': "Les manifestes versionnés disent-ils encore ce que disent les registres ? (n'écrit rien)",
        'argv': ['manifest_export', '--check'],
    },
    'manifest_roundtrip': {
        'label': 'Aller-retour des manifestes', 'icon': 'fa-arrows-rotate',
        'description': "Chaque app se retrouve-t-elle fidèlement dans son manifeste, facette par facette ?",
        'argv': ['manifest_roundtrip', '--all'],
    },
    'conformity': {
        'label': 'Conformité des apps', 'icon': 'fa-list-check',
        'description': "La grille de conformité, mesurée sur le code — elle met à jour le rapport que lit la page des apps.",
        'argv': ['check_app_conformity'],
    },
    'identifier_language': {
        'label': 'Langue des identifiants', 'icon': 'fa-language',
        'description': "Le relevé des identifiants français du code, contre ses budgets.",
        'argv': ['check_identifier_language'],
    },
    'tool_usage': {
        'label': 'Outils de l’assistant', 'icon': 'fa-stethoscope',
        'description': "Ce que les fils disent des outils de l'assistant : appels, échecs, durées, "
                       "et ce que disent les erreurs qui l'arrêtent — l'auto-diagnostic.",
        'argv': ['tool_usage'],
    },
    'remount_shares': {
        'label': 'Remonter les dossiers connectés', 'icon': 'fa-plug-circle-check',
        'description': "Reconnecte les partages réseau ouverts en invité et les dossiers distants "
                       "(nuages) de tous les comptes, comme au démarrage de WAMA — après une coupure "
                       "du stockage réseau, sans relancer WAMA. Un partage à mot de passe se "
                       "reconnecte depuis le gestionnaire de fichiers.",
        'argv': ['remount_shares'],
    },
    'tests': {
        'label': 'Tests ciblés', 'icon': 'fa-vial',
        'description': "Un ou plusieurs modules, classes ou méthodes de tests, séparés par une espace, par le "
                       "lanceur de WAMA — jamais la suite entière.",
        'argv': ['test', '{argument}', '--keepdb'],
        'argument': {'label': 'Tests à lancer',
                     'pattern': r'^(wama|wama_lab|wama_data)(\.\w+)+$',
                     # Plusieurs, séparés par une espace : UNE suite, une seule prise de la base de test.
                     'many': True,
                     'example': 'wama.common.tests.tests_user_settings'},
    },
}


#: Les NATURES des tuiles de la page — le mot que disent la facette de la barre commune et la
#: fiche du volet (`data-f-nature`), déclaré une fois.
NATURES = {'decision': 'Décision en attente', 'operation': 'Opération',
           'job': 'Opération lancée', 'report': 'Rapport nocturne',
           # L'état des lieux des process (2026-12-10, `process_supervision.overview`).
           'failure': 'Échec récent', 'served': 'Processus à relancer'}


#: L'état d'une opération lancée — `statut de la tâche: (libellé, ton)` ; le ton est celui des
#: badges d'état de WAMA (`success`, `info`, `warning`, `danger`, `secondary`).
JOB_STATES = {
    'running': ('En cours', 'info'), 'done': ('Terminée', 'success'),
    'failed': ('En échec', 'danger'), 'interrupted': ('Interrompue', 'warning'),
}


def job_row(job: dict, prefix: str) -> dict:
    """La tâche d'une opération telle que la page la montre : le LIBELLÉ de son opération (sa clé
    quand elle n'est plus déclarée), son état dit et son ton — rien n'est écrit dans le script."""
    key = str(job.get('tool', ''))[len(prefix):]
    label, tone = JOB_STATES.get(job.get('status'), (job.get('status') or '?', 'secondary'))
    return {**job, 'operation': key, 'label': OPERATIONS.get(key, {}).get('label', key),
            'state_label': label, 'tone': tone}


def operations() -> list:
    """Les opérations, dans l'ordre déclaré : `[{'key', 'label', 'icon', 'description', 'argument'}]`
    — ce que la page affiche et ce que l'assistant lit (`argument` : None quand il n'y en a pas). Le
    `pattern` rendu est celui de la SAISIE entière : le champ de la page refusait plusieurs labels que
    `command` accepte (neuvième relecture à neuf, 2026-12-26)."""
    def typed(argument):
        if not argument or not argument.get('many'):
            return argument
        one = argument['pattern'].removeprefix('^').removesuffix('$')
        return {**argument, 'pattern': rf'^\s*{one}(\s+{one})*\s*$'}
    return [{'key': key, 'label': spec['label'], 'icon': spec['icon'],
             'description': spec['description'], 'argument': typed(spec.get('argument'))}
            for key, spec in OPERATIONS.items()]


def command(key: str, argument: str = '') -> list:
    """Les arguments de `manage.py` pour l'opération `key` — `ValueError` (lisible) pour une
    opération inconnue, un argument manquant, de trop, ou qui sort de la forme déclarée."""
    spec = OPERATIONS.get(key)
    if spec is None:
        raise ValueError(f"opération inconnue : {key!r} (connues : {', '.join(OPERATIONS)})")
    argument = (argument or '').strip()
    declared = spec.get('argument')
    if declared is None:
        if argument:
            raise ValueError(f"« {spec['label']} » ne prend pas d'argument")
        return list(spec['argv'])
    words = argument.split() if declared.get('many') else [argument]
    if not words or not all(re.match(declared['pattern'], word) for word in words):
        raise ValueError(f"{declared['label']} attendu (par exemple {declared['example']}) : "
                         f"{argument!r} refusé")
    return [word for part in spec['argv'] for word in (words if part == '{argument}' else [part])]
