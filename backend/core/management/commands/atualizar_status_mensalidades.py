from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Mensalidade


class Command(BaseCommand):
    help = 'Sincroniza o status persistido das mensalidades após a virada do dia na escola.'

    def handle(self, **options):
        alteradas = 0
        ids = Mensalidade.objects.order_by('pk').values_list('pk', flat=True)
        for pk in ids.iterator():
            with transaction.atomic():
                mensalidade = Mensalidade.objects.select_for_update().filter(pk=pk).first()
                if mensalidade:
                    anterior = mensalidade.status
                    mensalidade.recalcular_status()
                    alteradas += int(mensalidade.status != anterior)
        self.stdout.write(f'{alteradas} mensalidades atualizadas.')
