from django.utils import timezone
from decimal import Decimal
from rest_framework import serializers
from .models import AuditoriaPagamento, Aluno, Curso, Mensalidade, Pagamento, Professor, HorarioProfessor, ExcecaoDisponibilidade, Aula, RecorrenciaAula, Turma, FrequenciaAula, ConfiguracaoFinanceira, MultaMensalidade
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from . import academico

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

    def validate(self, data):
        if self.instance and ('ativo' in data or 'cursos' in data):
            cursos = data.get('cursos', self.instance.cursos.all()) if data.get('ativo', self.instance.ativo) else []
            academico.proteger_professor(self.instance, cursos)
        return data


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
    confirmar_turmas = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    turma_inicial = serializers.PrimaryKeyRelatedField(queryset=Turma.objects.filter(ativo=True), write_only=True, required=False)
    valor_mensalidade = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, allow_null=True, required=False)

    def validate(self, data):
        confirmados = data.pop('confirmar_turmas', [])
        if self.instance and 'curso' in data and data['curso'] != self.instance.curso:
            self.encerrar = academico.troca_curso(self.instance, data['curso'], confirmados)
        if self.instance and data.get('experimental', self.instance.experimental) != self.instance.experimental:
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

    def update(self, instance, validated_data):
        if getattr(self, 'encerrar', None):
            instance.turmas.remove(*self.encerrar)
        return super().update(instance, validated_data)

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
            'turma_inicial', 'confirmar_turmas',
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

        if self.instance and any(getattr(self.instance, k) != v for k, v in data.items()):
            if professor != self.instance.professor:
                raise serializers.ValidationError('Não é permitido transferir horários.')
            academico.proteger_horario(self.instance)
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

        if self.instance and self.instance.professor != professor:
            raise serializers.ValidationError('Não é permitido transferir exceções.')
        nova = ExcecaoDisponibilidade(**{
            k: data.get(k, getattr(self.instance, k, None))
            for k in ('professor', 'data', 'tipo', 'hora_inicio', 'hora_fim')
        })
        if nova.tipo == 'extra' and nova.data.weekday() == 6:
            raise serializers.ValidationError('Não há disponibilidade extraordinária aos domingos.')
        academico.proteger_excecao(self.instance, nova)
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
        if atual and (curso != atual.curso or horario.professor_id != atual.horario.professor_id):
            academico.verificar_impacto(atual.aulas.filter(status='agendada'), [])
        if atual and atual.recorrencias.filter(ativo=True).exists():
            if not ativo or curso != atual.curso or horario != atual.horario:
                raise serializers.ValidationError({'horario': 'Encerre as recorrências ativas antes de alterar curso ou horário.'})
            if 'alunos' in data:
                for serie in atual.recorrencias.filter(ativo=True):
                    academico.validar_serie(horario, serie.data_inicio, serie.data_fim,
                                             {a.pk for a in alunos}, serie.pk)
        return data


class FrequenciaAulaSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source='aluno.nome', read_only=True)

    class Meta:
        model = FrequenciaAula
        fields = ['id', 'aula', 'aluno', 'aluno_nome', 'status']
        read_only_fields = ['aula', 'aluno']

    def validate_status(self, value):
        if self.instance and self.instance.aula.status == 'falta' and value != 'falta':
            raise serializers.ValidationError('A aula foi encerrada como falta.')
        if self.instance and self.instance.aula.status == 'cancelada':
            raise serializers.ValidationError('Não é possível registrar frequência em aula cancelada.')
        return value


class AulaSerializer(serializers.ModelSerializer):
    aluno_experimental = serializers.BooleanField(source='aluno.experimental', read_only=True, allow_null=True)
    aluno_ativo = serializers.BooleanField(source='aluno.ativo', read_only=True, allow_null=True)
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
            'cortesia', 'data_original', 'status_anterior', 'cancelada_em', 'cancelada_por',
            'aluno_experimental', 'aluno_ativo',
        ]
        read_only_fields = ['recorrencia', 'cortesia', 'data_original', 'status_anterior',
                            'cancelada_em', 'cancelada_por']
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
        if not atual and status != 'agendada':
            raise serializers.ValidationError('Crie a aula como agendada.')
        if atual:
            if any(getattr(atual, k) != data[k] for k in ('aluno', 'turma', 'curso', 'professor', 'tipo') if k in data):
                raise serializers.ValidationError('Não é possível trocar participantes, curso, professor ou tipo.')
            mudou = any(getattr(atual, k) != data[k] for k in ('data', 'hora_inicio', 'horario') if k in data)
            if atual.status == 'cancelada' or (mudou and (atual.status != 'agendada' or status != 'agendada')):
                raise serializers.ValidationError('Somente uma aula agendada pode ser remarcada, sem mudar o status.')
            if status != atual.status:
                if status == 'cancelada':
                    if data.get('observacoes', atual.observacoes) != atual.observacoes:
                        raise serializers.ValidationError('O cancelamento deve preservar as observações.')
                    request = self.context.get('request')
                    if not request:
                        raise serializers.ValidationError('Informe o responsável pelo cancelamento.')
                    if atual.status == 'realizada' and request.data.get('confirmar_cancelamento') is not True:
                        raise serializers.ValidationError({'confirmar_cancelamento':
                            'A aula já foi realizada. Confirme explicitamente o cancelamento.'})
                    data.update(status_anterior=atual.status, cancelada_em=timezone.now(),
                                cancelada_por=f'{request.user.pk} - {request.user.get_username()}')
                elif atual.status != 'agendada' or status not in ('realizada', 'falta'):
                    raise serializers.ValidationError('Transição de status inválida.')
                elif turma and status == 'falta':
                    raise serializers.ValidationError('Registre as faltas individualmente na frequência.')
            if not mudou:
                return data
        if turma and not atual and horario != turma.horario:
            raise serializers.ValidationError({'turma': 'A turma deve utilizar seu horário cadastrado.'})
        participantes = academico.validar_vinculo(professor, curso, aluno, turma, atual)
        academico.validar_intervalo(professor, data_aula, inicio, tipo, horario, participantes,
                                     atual.pk if atual else None, ocupacoes=self.context.get("ocupacoes"))
        return data

    def update(self, instance, validated_data):
        aula = super().update(instance, validated_data)
        if aula.status == 'falta':
            aula.frequencias.update(status='falta')
        return aula


class AgendaProfessorSerializer(AulaSerializer):
    recorrente = serializers.SerializerMethodField()

    def get_recorrente(self, obj):
        return obj.recorrencia_id is not None

    # A agenda não expõe anotações livres da secretaria nem vínculos administrativos.
    class Meta(AulaSerializer.Meta):
        fields = [
            'id', 'aluno', 'aluno_nome', 'turma', 'turma_nome', 'modalidade', 'frequencias',
            'professor', 'professor_nome', 'curso', 'curso_nome', 'data', 'hora_inicio',
            'hora_fim', 'dia_semana', 'tipo', 'status', 'cortesia', 'recorrente',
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
        if atual and atual.aulas.exists() and (
            aluno != atual.aluno or turma != atual.turma or horario != atual.horario or data_inicio != atual.data_inicio
        ):
            raise serializers.ValidationError('Encerre a série e cadastre outra para preservar as ocorrências.')
        if ativo:
            ids = academico.validar_vinculo(horario.professor, (aluno or turma).curso, aluno, turma)
            academico.validar_serie(horario, data_inicio, data_fim, ids, atual.pk if atual else None)
        if duplicadas.filter(data_inicio=data_inicio).exists():
            raise serializers.ValidationError({'horario': 'Já existe uma recorrência para esse aluno ou turma nesse horário.'})
        return data
