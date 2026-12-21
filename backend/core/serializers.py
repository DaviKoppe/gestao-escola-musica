from django.utils import timezone
from decimal import Decimal
from rest_framework import serializers
from .models import AuditoriaPagamento, Aluno, Curso, Mensalidade, Pagamento, Professor, HorarioProfessor, ExcecaoDisponibilidade, Aula, RecorrenciaAula, Turma, FrequenciaAula, ConfiguracaoFinanceira, MultaMensalidade
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, transaction

class ProfessorSerializer(serializers.ModelSerializer):
    cursos = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Curso.objects.all(),
        required=False
    )

    class Meta:
        model = Professor
        fields = [
            'id',
            'nome',
            'data_nascimento',
            'cursos',
            'ativo',
        ]

class CursoSerializer(serializers.ModelSerializer):
    professores = serializers.SerializerMethodField()
    quantidade_alunos = serializers.IntegerField(read_only=True)

    class Meta:
        model = Curso
        fields = [
            'id',
            'nome',
            'quantidade_alunos',
            'professores',
        ]

    def get_professores(self, curso):
        professores_ativos = curso.professores.filter(ativo=True)
        return ProfessorSerializer(
            professores_ativos,
            many=True
        ).data

class AlunoSerializer(serializers.ModelSerializer):
    curso_nome = serializers.CharField(source='curso.nome', read_only=True)
    modalidade = serializers.CharField(read_only=True)
    turma_inicial = serializers.PrimaryKeyRelatedField(queryset=Turma.objects.filter(ativo=True), write_only=True, required=False)
    valor_mensalidade = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, allow_null=True, required=False)

    def validate(self, data):
        if self.instance and self.instance.experimental and data.get('experimental') is False:
            raise serializers.ValidationError({'experimental': 'Use a ação de efetivação.'})
        turma = data.get('turma_inicial')
        if turma:
            if self.instance:
                raise serializers.ValidationError({'turma_inicial': 'Use o cadastro de turmas para alterar integrantes.'})
            if turma.curso_id != data['curso'].pk:
                raise serializers.ValidationError({'turma_inicial': 'A turma deve corresponder ao curso do aluno.'})
            if not data.get('ativo', True):
                raise serializers.ValidationError({'turma_inicial': 'O aluno precisa estar ativo.'})
        return data

    @transaction.atomic
    def create(self, validated_data):
        from .services import criar_mensalidade
        turma = validated_data.pop('turma_inicial', None)
        aluno = Aluno(**validated_data)
        aluno.save(gerar_mensalidade_inicial=False)
        if turma:
            turma.alunos.add(aluno)
        if aluno.ativo and not aluno.experimental:
            try:
                criar_mensalidade(aluno, timezone.localdate().replace(day=1))
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'valor_mensalidade': exc.messages})
        return aluno

    def validate_dia_vencimento(self, value):
        if not 1 <= value <= 28:
            raise serializers.ValidationError(
                "Dia de vencimento deve estar entre 1 e 28."
            )
        return value

    class Meta:
        model = Aluno
        fields = [
            'id',
            'nome',
            'curso',
            'curso_nome',
            'data_nascimento',
            'responsavel',
            'telefone',
            'email',
            'endereco',
            'valor_mensalidade',
            'dia_vencimento',
            'ativo',
            'experimental',
            'modalidade',
            'turma_inicial',
        ]



class ConfiguracaoFinanceiraSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConfiguracaoFinanceira
        fields = ['valor_individual', 'valor_turma', 'juros_percentual', 'juros_tipo']


class MultaMensalidadeSerializer(serializers.ModelSerializer):
    class Meta:
        model = MultaMensalidade
        fields = ['id', 'mensalidade', 'valor', 'motivo', 'data_aplicacao']
        read_only_fields = ['mensalidade']

    def validate_data_aplicacao(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('A data da multa não pode estar no futuro.')
        return value


class AuditoriaPagamentoSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditoriaPagamento
        fields = ('id', 'pagamento_id', 'mensalidade_id', 'aluno_id', 'tipo', 'usuario_id',
                  'usuario_nome', 'ocorrido_em', 'anterior', 'posterior', 'motivo')
        read_only_fields = fields


class FiltrosAuditoria(serializers.Serializer):
    pagamento = serializers.IntegerField(min_value=1, required=False)
    mensalidade = serializers.IntegerField(min_value=1, required=False)
    aluno = serializers.IntegerField(min_value=1, required=False)
    tipo = serializers.ChoiceField(choices=AuditoriaPagamento.TIPOS, required=False)
    data_inicio = serializers.DateField(required=False)
    data_fim = serializers.DateField(required=False)

    def validate(self, dados):
        if 'data_inicio' in dados and 'data_fim' in dados and dados['data_inicio'] > dados['data_fim']:
            raise serializers.ValidationError('Período de auditoria inválido.')
        return dados


class PagamentoSerializer(serializers.ModelSerializer):
    aluno = serializers.IntegerField(source='mensalidade.aluno_id', read_only=True)
    aluno_nome = serializers.CharField(source='mensalidade.aluno.nome', read_only=True)
    mes_referencia = serializers.CharField(source='mensalidade.mes_referencia', read_only=True)
    valor_pago = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    data_pagamento = serializers.DateField(required=False, default=timezone.localdate)

    class Meta:
        model = Pagamento
        fields = [
            'id', 'mensalidade', 'aluno', 'aluno_nome', 'mes_referencia',
            'valor_pago', 'data_pagamento', 'forma_pagamento', 'numero_nota',
        ]

    def validate_data_pagamento(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('A data do pagamento não pode estar no futuro.')
        return value


class MensalidadeSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source='aluno.nome', read_only=True)
    multas = MultaMensalidadeSerializer(many=True, read_only=True)
    pagamentos = PagamentoSerializer(source='pagamento_set', many=True, read_only=True)
    valor = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    desconto = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    juros_percentual = serializers.DecimalField(max_digits=7, decimal_places=4, min_value=0, required=False)
    valor_base = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    valor_juros = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    valor_multas = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    valor_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    valor_pago = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    saldo_pendente = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    valor_excedente = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    pode_remover_juros = serializers.BooleanField(read_only=True)
    parcialmente_pago = serializers.BooleanField(read_only=True)
    possui_excedente = serializers.BooleanField(read_only=True)

    class Meta:
        model = Mensalidade
        fields = [
            'id', 'aluno', 'aluno_nome', 'valor', 'desconto',
            'data_vencimento', 'mes_referencia', 'status', 'modalidade',
            'juros_percentual', 'juros_tipo', 'juros_removidos', 'multas',
            'valor_base', 'valor_juros', 'valor_multas', 'valor_total',
            'valor_pago', 'saldo_pendente', 'valor_excedente', 'pode_remover_juros',
            'parcialmente_pago', 'possui_excedente', 'pagamentos',
        ]
        read_only_fields = ['aluno', 'mes_referencia', 'status', 'modalidade', 'juros_removidos']

    def validate(self, data):
        if {'aluno', 'mes_referencia', 'modalidade'} & self.initial_data.keys():
            raise serializers.ValidationError('Aluno, competência e modalidade da cobrança são imutáveis.')
        valor = data.get('valor', self.instance.valor)
        desconto = data.get('desconto', self.instance.desconto)
        if desconto > valor:
            raise serializers.ValidationError({'desconto': 'O desconto não pode superar o valor da mensalidade.'})
        if any(campo in data for campo in ('juros_percentual', 'juros_tipo')):
            try:
                self.instance.validar_juros()
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'juros_percentual': exc.messages})
        return data

    def to_representation(self, instance):
        dados = super().to_representation(instance)
        for campo, valor in instance.resumo_financeiro().items():
            dados[campo] = format(valor, '.2f') if hasattr(valor, 'quantize') else valor
        return dados


class HorarioProfessorSerializer(serializers.ModelSerializer):
    professor_nome = serializers.CharField(
        source='professor.nome',
        read_only=True
    )
    dia_semana_nome = serializers.CharField(
        source='get_dia_semana_display',
        read_only=True
    )

    class Meta:
        model = HorarioProfessor
        fields = [
            'id',
            'professor',
            'professor_nome',
            'dia_semana',
            'dia_semana_nome',
            'horario',
            'ativo',
        ]

    def validate(self, data):
        professor = data.get(
            'professor',
            getattr(self.instance, 'professor', None)
        )
        dia = data.get(
            'dia_semana',
            getattr(self.instance, 'dia_semana', None)
        )
        horario = data.get(
            'horario',
            getattr(self.instance, 'horario', None)
        )

        if professor and not professor.ativo:
            raise serializers.ValidationError(
                'Não é possível cadastrar horários para um professor inativo.'
            )

        duplicado = HorarioProfessor.objects.filter(
            professor=professor,
            dia_semana=dia,
            horario=horario,
        )

        if self.instance:
            duplicado = duplicado.exclude(pk=self.instance.pk)

        if duplicado.exists():
            raise serializers.ValidationError(
                'Esse professor já possui esse horário cadastrado.'
            )

        return data


class ExcecaoDisponibilidadeSerializer(
    serializers.ModelSerializer
):
    professor_nome = serializers.CharField(
        source='professor.nome',
        read_only=True
    )

    class Meta:
        model = ExcecaoDisponibilidade
        fields = [
            'id',
            'professor',
            'professor_nome',
            'data',
            'hora_inicio',
            'hora_fim',
            'tipo',
            'motivo',
        ]

    def validate(self, data):
        inicio = data.get(
            'hora_inicio',
            getattr(self.instance, 'hora_inicio', None)
        )
        fim = data.get(
            'hora_fim',
            getattr(self.instance, 'hora_fim', None)
        )

        if inicio and fim and fim <= inicio:
            raise serializers.ValidationError({
                'hora_fim': (
                    'O horário final deve ser posterior ao inicial.'
                )
            })

        professor = data.get(
            'professor',
            getattr(self.instance, 'professor', None)
        )

        if professor and not professor.ativo:
            raise serializers.ValidationError({
                'professor': 'O professor está inativo.'
            })

        return data


class TurmaSerializer(serializers.ModelSerializer):
    professor = serializers.IntegerField(source='horario.professor_id', read_only=True)
    professor_nome = serializers.CharField(source='horario.professor.nome', read_only=True)
    curso_nome = serializers.CharField(source='curso.nome', read_only=True)
    dia_semana = serializers.CharField(source='horario.dia_semana', read_only=True)
    hora_inicio = serializers.TimeField(source='horario.horario', read_only=True)

    class Meta:
        model = Turma
        fields = ['id', 'nome', 'curso', 'curso_nome', 'horario', 'professor',
                  'professor_nome', 'dia_semana', 'hora_inicio', 'alunos', 'ativo']

    def validate(self, data):
        atual = self.instance
        curso = data.get('curso', getattr(atual, 'curso', None))
        horario = data.get('horario', getattr(atual, 'horario', None))
        alunos = data.get('alunos', list(atual.alunos.all()) if atual else [])
        ativo = data.get('ativo', getattr(atual, 'ativo', True))
        if ativo:
            if not horario.ativo or not horario.professor.ativo:
                raise serializers.ValidationError({'horario': 'O horário ou professor está inativo.'})
            if not horario.professor.cursos.filter(pk=curso.pk).exists():
                raise serializers.ValidationError({'curso': 'O professor não está vinculado ao curso.'})
            if any(not aluno.ativo or aluno.curso_id != curso.pk for aluno in alunos):
                raise serializers.ValidationError({'alunos': 'Os alunos devem estar ativos e vinculados ao curso.'})
        if atual and atual.recorrencias.filter(ativo=True).exists():
            if curso != atual.curso or horario != atual.horario:
                raise serializers.ValidationError({'horario': 'Encerre as recorrências ativas antes de alterar curso ou horário.'})
        return data


class FrequenciaAulaSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source='aluno.nome', read_only=True)

    class Meta:
        model = FrequenciaAula
        fields = ['id', 'aula', 'aluno', 'aluno_nome', 'status']
        read_only_fields = ['aula', 'aluno']

    def validate_status(self, value):
        if self.instance and self.instance.aula.status == 'cancelada':
            raise serializers.ValidationError('Não é possível registrar frequência em aula cancelada.')
        return value


class AulaSerializer(serializers.ModelSerializer):
    modalidade = serializers.CharField(read_only=True)
    turma_nome = serializers.CharField(source='turma.nome', read_only=True, allow_null=True)
    frequencias = FrequenciaAulaSerializer(many=True, read_only=True)
    aluno_nome = serializers.CharField(
        source='aluno.nome',
        read_only=True, allow_null=True
    )
    professor_nome = serializers.CharField(
        source='professor.nome',
        read_only=True
    )
    curso_nome = serializers.CharField(
        source='curso.nome',
        read_only=True
    )
    hora_fim = serializers.TimeField(read_only=True)
    dia_semana = serializers.CharField(read_only=True)

    class Meta:
        model = Aula
        fields = [
            'id',
            'aluno',
            'aluno_nome',
            'turma',
            'turma_nome',
            'modalidade',
            'frequencias',
            'professor',
            'professor_nome',
            'curso',
            'curso_nome',
            'horario',
            'data',
            'hora_inicio',
            'hora_fim',
            'dia_semana',
            'tipo',
            'status',
            'observacoes',
            'recorrencia',
            'cortesia',
        ]
        read_only_fields = ['recorrencia', 'cortesia']
        validators = []

    def validate(self, data):
        atual = self.instance

        aluno = data.get(
            'aluno',
            getattr(atual, 'aluno', None)
        )
        turma = data.get('turma', getattr(atual, 'turma', None))
        professor = data.get(
            'professor',
            getattr(atual, 'professor', None)
        )
        curso = data.get(
            'curso',
            getattr(atual, 'curso', None)
        )
        data_aula = data.get(
            'data',
            getattr(atual, 'data', None)
        )
        inicio = data.get(
            'hora_inicio',
            getattr(atual, 'hora_inicio', None)
        )
        tipo = data.get(
            'tipo',
            getattr(atual, 'tipo', 'regular')
        )
        horario = data.get(
            'horario',
            getattr(atual, 'horario', None)
        )
        status = data.get(
            'status',
            getattr(atual, 'status', 'agendada')
        )

        if bool(aluno) == bool(turma):
            raise serializers.ValidationError('Informe exatamente um aluno ou uma turma.')
        if not all([professor, curso, data_aula, inicio]):
            raise serializers.ValidationError('Professor, curso, data e horário são obrigatórios.')
        if atual and (atual.turma_id or turma) and (
            atual.turma_id != getattr(turma, 'pk', None)
            or atual.aluno_id != getattr(aluno, 'pk', None)
        ):
            raise serializers.ValidationError('Não é possível trocar a turma ou modalidade de uma aula existente.')
        if turma:
            if status == 'falta':
                raise serializers.ValidationError({'status': 'Registre as faltas individualmente na frequência.'})
            if turma.curso_id != curso.pk or turma.horario.professor_id != professor.pk:
                raise serializers.ValidationError({'turma': 'Curso e professor devem corresponder à turma.'})
            if not atual or status == 'agendada':
                if not turma.ativo or horario != turma.horario:
                    raise serializers.ValidationError({'turma': 'A turma deve estar ativa e utilizar seu horário cadastrado.'})
            participantes = (list(atual.frequencias.values_list('aluno_id', flat=True))
                            if atual else list(turma.alunos.filter(ativo=True, curso=curso).values_list('id', flat=True)))
            if not atual and len(participantes) < 2:
                raise serializers.ValidationError({'turma': 'A turma precisa de pelo menos dois alunos ativos do curso.'})
        else:
            participantes = [aluno.pk]

        if aluno and not aluno.ativo:
            raise serializers.ValidationError({
                'aluno': 'Não é possível agendar para um aluno inativo.'
            })

        if not professor.ativo:
            raise serializers.ValidationError({
                'professor': 'Não é possível agendar com um professor inativo.'
            })

        if curso not in professor.cursos.all():
            raise serializers.ValidationError({
                'curso': 'Esse professor não está vinculado ao curso escolhido.'
            })

        if aluno and aluno.curso_id != curso.id:
            raise serializers.ValidationError({
                'curso': 'O curso escolhido não corresponde ao curso do aluno.'
            })

        if horario and (
                not horario.ativo
                or horario.professor_id != professor.id
                or horario.dia_semana != {
                    0: 'seg',
                    1: 'ter',
                    2: 'qua',
                    3: 'qui',
                    4: 'sex',
                    5: 'sab',
                }.get(data_aula.weekday())
                or horario.horario != inicio
        ):
            raise serializers.ValidationError({
                'horario': (
                    'O horário semanal está inativo ou não corresponde '
                    'ao professor, à data ou ao horário de início.'
                )
            })

        from datetime import datetime, timedelta

        duracao = timedelta(minutes=30 if tipo == 'experimental' else 60)
        inicio_dt = datetime.combine(data_aula, inicio)
        fim_dt = inicio_dt + duracao

        if fim_dt.date() != data_aula:
            raise serializers.ValidationError({
                'hora_inicio': 'A aula precisa terminar no mesmo dia.'
            })

        fim = fim_dt.time()

        bloqueios = ExcecaoDisponibilidade.objects.filter(
            professor=professor,
            data=data_aula,
            tipo='bloqueio',
            hora_inicio__lt=fim,
            hora_fim__gt=inicio,
        )

        if bloqueios.exists() and status != 'cancelada':
            raise serializers.ValidationError({
                'hora_inicio': (
                    'O professor possui um bloqueio nesse intervalo.'
                )
            })

        if not horario:
            extras = ExcecaoDisponibilidade.objects.filter(
                professor=professor,
                data=data_aula,
                tipo='extra',
                hora_inicio__lte=inicio,
                hora_fim__gte=fim,
            )

            if not extras.exists():
                raise serializers.ValidationError({
                    'hora_inicio': (
                        'Fora dos horários habituais, cadastre primeiro '
                        'uma disponibilidade extraordinária para o professor.'
                    )
                })

        # Detecta sobreposição com outras aulas ativas.
        conflitos = Aula.objects.filter(
            data=data_aula,
            status='agendada',
            hora_inicio__lt=fim,
            hora_fim__gt=inicio,
        ).filter(
            models.Q(professor=professor) | models.Q(aluno_id__in=participantes) | models.Q(frequencias__aluno_id__in=participantes)
        )

        if atual:
            conflitos = conflitos.exclude(pk=atual.pk)

        if status == 'agendada' and conflitos.exists():
            raise serializers.ValidationError(
                'O aluno ou o professor já possui uma aula nesse intervalo.'
            )

        return data

    @transaction.atomic
    def create(self, validated_data):
        aula = super().create(validated_data)
        if aula.turma_id:
            FrequenciaAula.objects.bulk_create([
                FrequenciaAula(aula=aula, aluno=aluno)
                for aluno in aula.turma.alunos.filter(ativo=True, curso=aula.curso)
            ])
        return aula


class AgendaProfessorSerializer(AulaSerializer):
    # A agenda não expõe anotações livres da secretaria nem vínculos administrativos.
    class Meta(AulaSerializer.Meta):
        fields = [
            'id', 'aluno', 'aluno_nome', 'turma', 'turma_nome', 'modalidade', 'frequencias',
            'professor', 'professor_nome', 'curso', 'curso_nome', 'data', 'hora_inicio',
            'hora_fim', 'dia_semana', 'tipo', 'status', 'cortesia',
        ]
        read_only_fields = fields


class RecorrenciaAulaSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source='aluno.nome', read_only=True, allow_null=True)
    turma_nome = serializers.CharField(source='turma.nome', read_only=True, allow_null=True)
    modalidade = serializers.SerializerMethodField()
    professor = serializers.IntegerField(source='horario.professor_id', read_only=True)
    professor_nome = serializers.CharField(source='horario.professor.nome', read_only=True)
    curso = serializers.SerializerMethodField()
    curso_nome = serializers.SerializerMethodField()
    dia_semana = serializers.CharField(source='horario.dia_semana', read_only=True)
    hora_inicio = serializers.TimeField(source='horario.horario', read_only=True)

    class Meta:
        model = RecorrenciaAula
        fields = [
            'id', 'aluno', 'aluno_nome', 'turma', 'turma_nome', 'modalidade',
            'horario', 'professor', 'professor_nome', 'curso', 'curso_nome',
            'dia_semana', 'hora_inicio', 'data_inicio', 'data_fim', 'ativo',
        ]
        validators = []

    def get_modalidade(self, obj):
        return 'turma' if obj.turma_id else 'individual'

    def get_curso(self, obj):
        return (obj.aluno or obj.turma).curso_id

    def get_curso_nome(self, obj):
        return (obj.aluno or obj.turma).curso.nome

    def validate(self, data):
        atual = self.instance
        aluno = data.get('aluno', getattr(atual, 'aluno', None))
        turma = data.get('turma', getattr(atual, 'turma', None))
        horario = data.get('horario', getattr(atual, 'horario', None))
        data_inicio = data.get('data_inicio', getattr(atual, 'data_inicio', None))
        data_fim = data.get('data_fim', getattr(atual, 'data_fim', None))
        ativo = data.get('ativo', getattr(atual, 'ativo', True))

        if bool(aluno) == bool(turma):
            raise serializers.ValidationError('Informe exatamente um aluno ou uma turma.')
        if ativo:
            if aluno and not aluno.ativo:
                raise serializers.ValidationError({'aluno': 'O aluno está inativo.'})
            if not horario or not horario.ativo or not horario.professor.ativo:
                raise serializers.ValidationError({'horario': 'O horário ou o professor está inativo.'})
            if turma and (not turma.ativo or turma.horario_id != horario.pk):
                raise serializers.ValidationError({'turma': 'A turma deve estar ativa e utilizar seu horário cadastrado.'})
            if (aluno or turma).curso_id not in horario.professor.cursos.values_list('id', flat=True):
                raise serializers.ValidationError({'horario': 'O professor não está vinculado ao curso.'})
        if data_inicio and data_fim and data_fim < data_inicio:
            raise serializers.ValidationError({'data_fim': 'A data final não pode ser anterior à data inicial.'})
        duplicadas = RecorrenciaAula.objects.filter(aluno=aluno, turma=turma, horario=horario)
        if atual:
            duplicadas = duplicadas.exclude(pk=atual.pk)
        if duplicadas.filter(data_inicio=data_inicio).exists() or (ativo and duplicadas.filter(ativo=True).exists()):
            raise serializers.ValidationError({'horario': 'Já existe uma recorrência para esse aluno ou turma nesse horário.'})
        return data
