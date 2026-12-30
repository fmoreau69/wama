"""La clé d'un POSTE D'ACQUISITION (2026-12-30, `ROADMAP §32.8`) : elle n'ouvre que les routes qui la citent, celles d'une
prise. Partout ailleurs elle n'est le jeton de personne.
"""
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from wama.common.services import sending_computers


class SendOnlyKey(BaseAuthentication):
    """`Authorization: Token wama-envoi-…` ; `request.auth` est alors le poste."""

    def authenticate(self, request):
        words = get_authorization_header(request).decode('latin-1').split()
        if len(words) != 2 or words[0].lower() != 'token' or not words[1].startswith(sending_computers.PREFIX):
            return None
        computer = sending_computers.bearer_of(words[1])
        if computer is None:
            raise AuthenticationFailed("Cette clé d'envoi a été retirée : télécharger de nouveau le relais.")
        return computer.user, computer

    def authenticate_header(self, request):
        return 'Token'
