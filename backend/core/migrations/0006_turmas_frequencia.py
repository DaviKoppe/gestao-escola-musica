from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('core', '0005_recorrencia_aula')]

    operations = [
        migrations.CreateModel(
            name='Turma',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nome', models.CharField(max_length=150)),
                ('ativo', models.BooleanField(default=True)),
                ('alunos', models.ManyToManyField(blank=True, related_name='turmas', to='core.aluno')),
                ('curso', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='turmas', to='core.curso')),
                ('horario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='turmas', to='core.horarioprofessor')),
            ],
            options={'ordering': ['nome', 'id']},
        ),
        migrations.AlterField(
            model_name='aula', name='aluno',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='aulas', to='core.aluno'),
        ),
        migrations.AddField(
            model_name='aula', name='turma',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='aulas', to='core.turma'),
        ),
        migrations.AlterField(
            model_name='recorrenciaaula', name='aluno',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='recorrencias_aulas', to='core.aluno'),
        ),
        migrations.AddField(
            model_name='recorrenciaaula', name='turma',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='recorrencias', to='core.turma'),
        ),
        migrations.AddConstraint(
            model_name='aula',
            constraint=models.CheckConstraint(condition=(models.Q(aluno__isnull=False, turma__isnull=True) | models.Q(aluno__isnull=True, turma__isnull=False)), name='aula_aluno_ou_turma'),
        ),
        migrations.AddConstraint(
            model_name='recorrenciaaula',
            constraint=models.CheckConstraint(condition=(models.Q(aluno__isnull=False, turma__isnull=True) | models.Q(aluno__isnull=True, turma__isnull=False)), name='recorrencia_aluno_ou_turma'),
        ),
        migrations.AddConstraint(
            model_name='recorrenciaaula',
            constraint=models.UniqueConstraint(fields=['turma', 'horario', 'data_inicio'], name='recorrencia_turma_horario_inicio_unica'),
        ),
        migrations.CreateModel(
            name='FrequenciaAula',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('pendente', 'Pendente'), ('presente', 'Presente'), ('falta', 'Falta')], default='pendente', max_length=10)),
                ('aluno', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='frequencias', to='core.aluno')),
                ('aula', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='frequencias', to='core.aula')),
            ],
            options={'ordering': ['aluno__nome', 'id'], 'constraints': [models.UniqueConstraint(fields=['aula', 'aluno'], name='frequencia_aula_aluno_unica')]},
        ),
    ]
