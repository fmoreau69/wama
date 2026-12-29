"""Une marche de la ROUTE d'un modèle, par les fonctions mêmes de la surface de développement.

    plan <clé>                          où en est le modèle : chaque étape et ce qui reste (lecture seule)
    role <rôle> <clé> <compte> [f:m]    lance le rôle (`model` ou `backend`) AU PREMIER PLAN pour ce
                                        compte ; `--compact` réduit la matière de `backend` (un
                                        fournisseur qui coupe les longues requêtes) mais en retire
                                        l'usage publié par le modèle ; `f:m` = un modèle
                                        précis du niveau développement (`albert:gpt-oss-120b`), sinon
                                        le tirage du compte. La proposition attend ensuite « Valider ».

À lancer sous WSL, depuis la racine du dépôt, avec le venv de référence :
    PYTHONPATH=. venv_linux/bin/python .claude/skills/route-modele/route_step.py plan <clé>

Rien n'est validé ni appliqué ici : « Valider » reste le geste d'un administrateur.
"""
import os
import subprocess
import sys

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django  # noqa: E402

django.setup()

from wama import tool_api  # noqa: E402
from wama.common.services.dev_tools import CATALOG_ROLES  # noqa: E402


def show_plan(key: str) -> None:
    plan = tool_api.plan_model_integration(None, key)
    print('modèle :', plan.get('model'))
    for step in plan.get('route') or []:
        state = {True: 'fait', False: 'RESTE', None: '—'}[step['done']]
        print(f"  {step['label']:40s} {state:6s} {step['detail']}")
    print('étape :', plan.get('next_step'))
    print('geste :', plan.get('human_gesture'))
    print('reste :', plan.get('remaining'))


def run_role(role: str, key: str, login: str, wanted: str = '', compact: bool = False) -> int:
    from django.contrib.auth import get_user_model

    from wama.common.services import dev_tools
    from wama.common.services.development_models import ROLE_USER_ENV
    user = get_user_model().objects.filter(username=login).first()
    if user is None:
        print(f'compte inconnu : {login}')
        return 2
    resolved = dev_tools.catalog_argument(key)
    if resolved.get('error'):
        print(resolved)
        return 2
    provider, _, model = wanted.partition(':')
    try:
        chosen = dev_tools.role_model(user, provider, model) if wanted else dev_tools.role_model(user)
    except dev_tools.DevToolError as e:     # un choix sous le niveau est REFUSÉ, la raison le dit
        print('refusé :', e)
        return 2
    print('modèle du rôle :', chosen)
    args = {'catalog': resolved['key'], **({'compact': True} if compact and role == 'backend' else {})}
    argv = dev_tools.role_command(role, args, chosen.get('provider') or '', chosen.get('model') or '')
    print('commande :', ' '.join(argv))
    done = subprocess.run(argv, env={**os.environ, ROLE_USER_ENV: str(user.pk)},
                          cwd=str(dev_tools.outputs_dir().parent.parent))
    print('code de sortie :', done.returncode)
    return done.returncode


if __name__ == '__main__':
    compact = '--compact' in sys.argv
    sys.argv = [arg for arg in sys.argv if arg != '--compact']
    if len(sys.argv) >= 3 and sys.argv[1] == 'plan':
        show_plan(sys.argv[2])
    elif len(sys.argv) >= 5 and sys.argv[1] == 'role' and sys.argv[2] in CATALOG_ROLES:
        sys.exit(run_role(sys.argv[2], sys.argv[3], sys.argv[4],
                          sys.argv[5] if len(sys.argv) > 5 else '', compact=compact))
    else:
        print(__doc__)
        sys.exit(2)
