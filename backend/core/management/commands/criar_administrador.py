from getpass import getpass

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.access import ADMIN, GRUPOS
from core.accounts import ContaSerializer, existe_admin_ativo


class Command(BaseCommand):
    help = 'Cria o primeiro administrador operacional sem privilégios técnicos.'

    @transaction.atomic
    def handle(self, **options):
        Group.objects.select_for_update().get(name=GRUPOS[ADMIN])
        if existe_admin_ativo():
            raise CommandError('Já existe administrador ativo. Use a gestão de contas.')
        username = input('Usuário: ').strip()
        senha = getpass('Senha: ')
        if not senha or senha != getpass('Confirme a senha: '):
            raise CommandError('Senhas ausentes ou diferentes.')
        entrada = ContaSerializer(data={'username': username, 'senha': senha, 'perfil': ADMIN})
        if not entrada.is_valid():
            raise CommandError(str(entrada.errors))
        entrada.gravar()
        self.stdout.write(self.style.SUCCESS('Administrador operacional criado.'))
