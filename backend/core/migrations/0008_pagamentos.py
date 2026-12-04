from decimal import Decimal
from django.db import migrations, models
import django.core.validators


def verificar_valores(apps, schema_editor):
    Pagamento = apps.get_model('core', 'Pagamento')
    if Pagamento.objects.using(schema_editor.connection.alias).filter(valor_pago__lte=0).exists():
        raise RuntimeError('Existem pagamentos com valor zero ou negativo. Revise os registros antes de migrar; nenhum dado foi excluído.')


class Migration(migrations.Migration):
    dependencies = [('core', '0007_financeiro_configuracoes_multas')]

    operations = [
        migrations.AlterModelOptions(
            name='pagamento',
            options={'ordering': ['-data_pagamento', '-id']},
        ),
        migrations.AlterField(
            model_name='pagamento', name='valor_pago',
            field=models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))]),
        ),
        migrations.RunPython(verificar_valores, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='pagamento',
            constraint=models.CheckConstraint(condition=models.Q(valor_pago__gt=0), name='pagamento_valor_positivo'),
        ),
    ]
