from decimal import Decimal
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone
import django.core.validators


def verificar_duplicadas(apps, schema_editor):
    Mensalidade = apps.get_model('core', 'Mensalidade')
    duplicadas = Mensalidade.objects.using(schema_editor.connection.alias).values('aluno_id', 'mes_referencia').annotate(total=models.Count('pk')).filter(total__gt=1)
    if duplicadas.exists():
        raise RuntimeError('Existem mensalidades duplicadas. Revise os registros antes de aplicar a restrição; nenhum dado foi excluído.')


class Migration(migrations.Migration):
    dependencies = [('core', '0006_turmas_frequencia')]

    operations = [
        migrations.CreateModel(
            name='ConfiguracaoFinanceira',
            fields=[
                ('id', models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ('valor_individual', models.DecimalField(decimal_places=2, default=Decimal('200.00'), max_digits=10, validators=[django.core.validators.MinValueValidator(0)])),
                ('valor_turma', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, validators=[django.core.validators.MinValueValidator(0)])),
                ('juros_percentual', models.DecimalField(decimal_places=4, default=Decimal('0'), max_digits=7, validators=[django.core.validators.MinValueValidator(0)])),
                ('juros_tipo', models.CharField(choices=[('unico', 'Único'), ('mensal', 'Mensal'), ('diario', 'Diário')], default='unico', max_length=10)),
            ],
            options={'constraints': [models.CheckConstraint(condition=models.Q(id=1), name='config_financeira_unica')]},
        ),
        migrations.AddField(
            model_name='mensalidade', name='modalidade',
            field=models.CharField(blank=True, choices=[('individual', 'Individual'), ('turma', 'Turma')], max_length=10, null=True),
        ),
        migrations.AddField(
            model_name='mensalidade', name='juros_percentual',
            field=models.DecimalField(decimal_places=4, default=Decimal('0'), max_digits=7, validators=[django.core.validators.MinValueValidator(0)]),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='mensalidade', name='juros_tipo',
            field=models.CharField(choices=[('unico', 'Único'), ('mensal', 'Mensal'), ('diario', 'Diário')], default='unico', max_length=10),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='mensalidade', name='juros_removidos',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(verificar_duplicadas, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='mensalidade',
            constraint=models.UniqueConstraint(fields=['aluno', 'mes_referencia'], name='mensalidade_aluno_mes_unica'),
        ),
        migrations.CreateModel(
            name='MultaMensalidade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('valor', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('motivo', models.CharField(max_length=255)),
                ('data_aplicacao', models.DateField(default=django.utils.timezone.localdate)),
                ('mensalidade', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='multas', to='core.mensalidade')),
            ],
            options={'ordering': ['data_aplicacao', 'id']},
        ),
    ]
