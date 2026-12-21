import hashlib
import json

from django.db import models, transaction
from django.core.validators import MinValueValidator, MaxValueValidator, RegexValidator
from django.core.exceptions import ValidationError
from decimal import Decimal
from datetime import date
from django.utils import timezone

# Os limites superiores dos DecimalFields também excluem o NaN do numeric do PostgreSQL.
MAX_DINHEIRO = Decimal('99999999.99')
MAX_TAXA = Decimal('999.9999')


class ContaProfessor(models.Model):
    usuario = models.OneToOneField('auth.User', on_delete=models.CASCADE, related_name='vinculo_professor')
    professor = models.OneToOneField('Professor', on_delete=models.PROTECT, related_name='vinculo_conta')


class LimiteLogin(models.Model):
    chave = models.CharField(max_length=64, primary_key=True)
    expira = models.DateTimeField(db_index=True)
    tentativas = models.PositiveIntegerField(default=0)

class Curso(models.Model):
    nome = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome

class AlunosQuerySet(models.QuerySet):
    def bulk_create(self, objs, **kwargs):
        if 'experimental' in (kwargs.get('update_fields') or []):
            raise ValidationError('Use o serviço de efetivação.')
        return super().bulk_create(objs, **kwargs)

    def update(self, **kwargs):
        if 'experimental' in kwargs:
            raise ValidationError('Use o serviço de efetivação.')
        return super().update(**kwargs)


class Aluno(models.Model):
    objects = AlunosQuerySet.as_manager()
    ordering = ['nome']
    
    nome = models.CharField(max_length=255)
    curso = models.ForeignKey(Curso, on_delete=models.PROTECT, related_name='alunos')
    data_nascimento = models.DateField()
    responsavel = models.CharField(max_length=255, blank=True,null=True)
    telefone = models.CharField(max_length=20)
    email = models.CharField(blank=True,null=True)
    endereco = models.TextField()
    valor_mensalidade = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    dia_vencimento = models.IntegerField(validators=[MinValueValidator(1), MaxValueValidator(28)])
    data_matricula = models.DateField(default=timezone.localdate, editable=False)
    ativo = models.BooleanField(default=True)
    experimental = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(dia_vencimento__range=(1, 28)), name='aluno_dia_valido'),
            models.CheckConstraint(condition=models.Q(valor_mensalidade__range=(0, MAX_DINHEIRO)), name='aluno_valor_valido'),
        ]

    @property
    def modalidade(self):
        return 'turma' if self.turmas.filter(ativo=True).exists() else 'individual'

    def __str__(self):
        return self.nome

    @transaction.atomic
    def save(self, *args, **kwargs):
        gerar_inicial = kwargs.pop('gerar_mensalidade_inicial', True)
        novo = self._state.adding
        if not novo:
            anterior = Aluno.objects.select_for_update().get(pk=self.pk)
            if anterior.experimental and not self.experimental:
                raise ValidationError({'experimental': 'Use a ação de efetivação.'})
        self.full_clean(validate_constraints=False)
        super().save(*args, **kwargs)

        if novo and self.ativo and not self.experimental and gerar_inicial:
            from .services import criar_mensalidade
            criar_mensalidade(self, timezone.localdate().replace(day=1))

# Professor
class Professor(models.Model):
    nome = models.CharField(max_length=255)
    data_nascimento = models.DateField(blank=True, null=True)
    cursos = models.ManyToManyField(
        Curso,
        related_name='professores'
    )
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome

class HorarioProfessor(models.Model):
    DIA_SEMANA_CHOICES = [
        ('seg', 'Segunda'),
        ('ter', 'Terça'),
        ('qua', 'Quarta'),
        ('qui', 'Quinta'),
        ('sex', 'Sexta'),
        ('sab', 'Sábado'),
    ]

    professor = models.ForeignKey(
        Professor,
        on_delete=models.CASCADE,
        related_name='horarios'
    )
    dia_semana = models.CharField(
        max_length=3,
        choices=DIA_SEMANA_CHOICES
    )
    horario = models.TimeField()
    ativo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['professor', 'dia_semana', 'horario'],
                name='horario_professor_unico'
            )
        ]
        ordering = ['dia_semana', 'horario']

    def __str__(self):
        return f'{self.professor} - {self.get_dia_semana_display()} {self.horario}'


class Turma(models.Model):
    nome = models.CharField(max_length=150)
    curso = models.ForeignKey(Curso, on_delete=models.PROTECT, related_name='turmas')
    horario = models.ForeignKey(HorarioProfessor, on_delete=models.PROTECT, related_name='turmas')
    alunos = models.ManyToManyField(Aluno, related_name='turmas', blank=True)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome', 'id']

    def __str__(self):
        return self.nome


class RecorrenciaAula(models.Model):
    aluno = models.ForeignKey(
        Aluno,
        on_delete=models.PROTECT,
        related_name='recorrencias_aulas', null=True, blank=True
    )
    turma = models.ForeignKey(Turma, on_delete=models.PROTECT, related_name='recorrencias', null=True, blank=True)
    horario = models.ForeignKey(
        HorarioProfessor,
        on_delete=models.PROTECT,
        related_name='recorrencias'
    )
    data_inicio = models.DateField()
    data_fim = models.DateField(null=True, blank=True)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['aluno__nome', 'horario__dia_semana', 'horario__horario']
        constraints = [
            models.UniqueConstraint(
                fields=['aluno', 'horario', 'data_inicio'],
                name='recorrencia_aluno_horario_inicio_unica'
            ),
            models.UniqueConstraint(fields=['turma', 'horario', 'data_inicio'], name='recorrencia_turma_horario_inicio_unica'),
            models.CheckConstraint(condition=(models.Q(aluno__isnull=False, turma__isnull=True) | models.Q(aluno__isnull=True, turma__isnull=False)), name='recorrencia_aluno_ou_turma')
        ]

    def __str__(self):
        return f'{self.aluno or self.turma} - {self.horario}'


class Aula(models.Model):
    TIPO_CHOICES = [
        ('regular', 'Regular'),
        ('experimental', 'Experimental'),
    ]

    STATUS_CHOICES = [
        ('agendada', 'Agendada'),
        ('realizada', 'Realizada'),
        ('cancelada', 'Cancelada'),
        ('falta', 'Falta do aluno'),
    ]

    aluno = models.ForeignKey(
        Aluno,
        on_delete=models.PROTECT,
        related_name='aulas', null=True, blank=True
    )
    turma = models.ForeignKey(Turma, on_delete=models.PROTECT, related_name='aulas', null=True, blank=True)
    horario = models.ForeignKey(
        HorarioProfessor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aulas'
    )
    curso = models.ForeignKey(
        Curso,
        on_delete=models.PROTECT,
        related_name='aulas'
    )
    professor = models.ForeignKey(
        Professor,
        on_delete=models.PROTECT,
        related_name='aulas'
    )

    recorrencia = models.ForeignKey(
        'RecorrenciaAula',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aulas'
    )
    # Nula apenas para aulas avulsas ou séries antigas sem origem verificável.
    data_original = models.DateField(null=True, editable=False)
    status_anterior = models.CharField(max_length=15, blank=True, editable=False)
    cancelada_em = models.DateTimeField(null=True, editable=False)
    cancelada_por = models.CharField(max_length=200, blank=True, editable=False)
    cortesia = models.BooleanField(default=False)
    data = models.DateField(null=True, blank=True)
    hora_inicio = models.TimeField(null=True, blank=True)
    hora_fim = models.TimeField(null=True, blank=True)

    tipo = models.CharField(
        max_length=15,
        choices=TIPO_CHOICES,
        default='regular'
    )
    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='agendada'
    )
    observacoes = models.TextField(blank=True)

    DIA_SEMANA_CHOICES = HorarioProfessor.DIA_SEMANA_CHOICES

    dia_semana = models.CharField(
        max_length=3,
        choices=DIA_SEMANA_CHOICES,
        null=True,
        blank=True
    )

    class Meta:
        ordering = ['data', 'hora_inicio']
        constraints = [
            models.UniqueConstraint(
                fields=['recorrencia', 'data_original'],
                condition=models.Q(recorrencia__isnull=False),
                name='aula_recorrencia_origem_unica'
            ),
            models.CheckConstraint(condition=(models.Q(aluno__isnull=False, turma__isnull=True) | models.Q(aluno__isnull=True, turma__isnull=False)), name='aula_aluno_ou_turma')
        ]

    def __str__(self):
        return f'{self.aluno or self.turma} - {self.curso}'

    @property
    def modalidade(self):
        return 'turma' if self.turma_id else 'individual'

    def save(self, *args, **kwargs):
        if self.tipo == 'experimental' and self.hora_inicio:
            from datetime import datetime, timedelta

            inicio = datetime.combine(timezone.localdate(), self.hora_inicio)
            self.hora_fim = (inicio + timedelta(minutes=30)).time()

        elif self.tipo == 'regular' and self.hora_inicio:
            from datetime import datetime, timedelta

            inicio = datetime.combine(timezone.localdate(), self.hora_inicio)
            self.hora_fim = (inicio + timedelta(hours=1)).time()

        if self.data:
            dias = {
                0: 'seg',
                1: 'ter',
                2: 'qua',
                3: 'qui',
                4: 'sex',
                5: 'sab',
            }
            self.dia_semana = dias.get(self.data.weekday())

        from .academico import agenda, participantes, validar_intervalo
        with agenda():
            nova = self._state.adding
            campos = ('data', 'hora_inicio', 'horario_id')
            if nova and self.recorrencia_id:
                self.data_original = self.data
            if not nova:
                anterior = Aula.objects.get(pk=self.pk)
                imutaveis = ('data_original', 'recorrencia_id', 'cortesia', 'aluno_id', 'turma_id',
                             'professor_id', 'tipo', 'curso_id')
                if any(getattr(self, c) != getattr(anterior, c) for c in imutaveis):
                    raise ValidationError('A origem da ocorrência é imutável.')
                if anterior.status != self.status:
                    if self.status == 'cancelada':
                        if not self.cancelada_por or not self.cancelada_em or self.status_anterior != anterior.status:
                            raise ValidationError('Use o cancelamento com registro do responsável.')
                    elif anterior.status != 'agendada' or self.status not in ('realizada', 'falta'):
                        raise ValidationError('Transição inválida de status da aula.')
            if nova or any(getattr(self, c) != getattr(anterior, c) for c in campos):
                if not nova and (anterior.status != 'agendada' or self.status != 'agendada'):
                    raise ValidationError('Somente aulas agendadas podem ser remarcadas.')
                ids = (participantes(self.aluno, self.turma) if nova else
                       set(self.frequencias.values_list('aluno_id', flat=True)))
                if self.data and self.hora_inicio:
                    validar_intervalo(self.professor, self.data, self.hora_inicio, self.tipo,
                                      self.horario, ids, self.pk)
            super().save(*args, **kwargs)
            if nova:
                FrequenciaAula.objects.bulk_create([
                    FrequenciaAula(aula=self, aluno_id=pk) for pk in sorted(ids)
                ])


class FrequenciaAula(models.Model):
    STATUS_CHOICES = [
        ('pendente', 'Pendente'),
        ('presente', 'Presente'),
        ('falta', 'Falta'),
    ]
    aula = models.ForeignKey(Aula, on_delete=models.CASCADE, related_name='frequencias')
    aluno = models.ForeignKey(Aluno, on_delete=models.PROTECT, related_name='frequencias')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pendente')

    class Meta:
        ordering = ['aluno__nome', 'id']
        constraints = [
            models.UniqueConstraint(fields=['aula', 'aluno'], name='frequencia_aula_aluno_unica'),
        ]

    def __str__(self):
        return f'{self.aula} - {self.aluno}'


class ExcecaoDisponibilidade(models.Model):
    TIPO_CHOICES = [
        ('bloqueio', 'Indisponibilidade'),
        ('extra', 'Disponibilidade extraordinária'),
    ]

    professor = models.ForeignKey(
        Professor,
        on_delete=models.CASCADE,
        related_name='excecoes_disponibilidade'
    )
    data = models.DateField()
    hora_inicio = models.TimeField()
    hora_fim = models.TimeField()
    tipo = models.CharField(
        max_length=10,
        choices=TIPO_CHOICES
    )
    motivo = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['data', 'hora_inicio']

    def __str__(self):
        return (
            f'{self.professor} - {self.data} '
            f'{self.hora_inicio}-{self.hora_fim}'
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.hora_fim <= self.hora_inicio:
            raise ValidationError(
                'O horário final deve ser posterior ao horário inicial.'
            )
    
class ConfiguracaoFinanceira(models.Model):
    JUROS_CHOICES = [('unico', 'Único'), ('mensal', 'Mensal'), ('diario', 'Diário')]
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    valor_individual = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('200.00'), validators=[MinValueValidator(0)])
    valor_turma = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    juros_percentual = models.DecimalField(max_digits=7, decimal_places=4, default=Decimal('0'), validators=[MinValueValidator(0)])
    juros_tipo = models.CharField(max_length=10, choices=JUROS_CHOICES, default='unico')

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name='config_financeira_unica'),
            models.CheckConstraint(condition=models.Q(valor_individual__range=(0, MAX_DINHEIRO), valor_turma__range=(0, MAX_DINHEIRO),
                juros_percentual__range=(0, MAX_TAXA), juros_tipo__in=['unico', 'mensal', 'diario']), name='config_valores_validos'),
        ]

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def atual(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def __str__(self):
        return 'Configuração financeira'


COMPETENCIA = r'^[0-9]{4}-(0[1-9]|1[0-2])$'


class MensalidadesQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {'aluno', 'aluno_id', 'mes_referencia'} & kwargs.keys():
            raise ValidationError('Aluno e competência da cobrança são imutáveis.')
        return super().update(**kwargs)


class Mensalidade(models.Model):
    objects = MensalidadesQuerySet.as_manager()
    STATUS_CHOICES = [
        ('pendente','Pendente'),
        ('pago', 'Pago'),
        ('atrasado', 'Atrasado')
    ]

    aluno = models.ForeignKey(Aluno, on_delete=models.PROTECT)
    valor = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    desconto = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    data_vencimento = models.DateField()
    mes_referencia = models.CharField(max_length=12, validators=[
        RegexValidator(COMPETENCIA, 'Informe a competência AAAA-MM.'),
        RegexValidator('^0000-', 'Ano inválido.', inverse_match=True),
    ])
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pendente')
    modalidade = models.CharField(max_length=10, choices=[('individual', 'Individual'), ('turma', 'Turma')], null=True, blank=True)
    juros_percentual = models.DecimalField(max_digits=7, decimal_places=4, validators=[MinValueValidator(0)])
    juros_tipo = models.CharField(max_length=10, choices=ConfiguracaoFinanceira.JUROS_CHOICES)
    juros_removidos = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__range=(0, MAX_DINHEIRO), desconto__gte=0, desconto__lte=models.F('valor'),
                juros_percentual__range=(0, MAX_TAXA), juros_tipo__in=['unico', 'mensal', 'diario']), name='mensalidade_valores_validos'),
            models.CheckConstraint(condition=models.Q(mes_referencia__regex=COMPETENCIA)
                & ~models.Q(mes_referencia__startswith='0000-'), name='mensalidade_competencia_valida'),
            models.UniqueConstraint(fields=['aluno', 'mes_referencia'], name='mensalidade_aluno_mes_unica'),
        ]

    def clean(self):
        super().clean()
        if isinstance(self.desconto, Decimal) and isinstance(self.valor, Decimal):
            if self.desconto.is_finite() and self.valor.is_finite() and self.desconto > self.valor:
                raise ValidationError({'desconto': 'O desconto não pode superar o valor da mensalidade.'})

    def validar_juros(self, remover=False):
        resumo = self.resumo_financeiro()
        if resumo['status'] != 'atrasado' or (remover and not resumo['pode_remover_juros']):
            raise ValidationError('Altere juros apenas em cobranças atrasadas, sem repetir a isenção.')

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding:
            config = ConfiguracaoFinanceira.atual()
            if not self.modalidade:
                self.modalidade = self.aluno.modalidade
            if self.valor is None:
                self.valor = self.aluno.valor_mensalidade
                if self.valor is None:
                    self.valor = config.valor_turma if self.modalidade == 'turma' else config.valor_individual
                if self.valor is None:
                    raise ValidationError('Configure o valor padrão de turma ou informe um valor personalizado.')
            if self.juros_percentual is None:
                self.juros_percentual = config.juros_percentual
            if not self.juros_tipo:
                self.juros_tipo = config.juros_tipo
        else:
            anterior = Mensalidade.objects.select_for_update().get(pk=self.pk)
            if (anterior.aluno_id, anterior.mes_referencia) != (self.aluno_id, self.mes_referencia):
                raise ValidationError('Aluno e competência da cobrança são imutáveis.')
        self.full_clean(validate_constraints=False)
        super().save(*args, **kwargs)
        # Releia os dados persistidos, inclusive em gravações parciais.
        atual = Mensalidade.objects.get(pk=self.pk)
        atual.recalcular_status()
        self.status = atual.status

    def __str__(self):
        return f'{self.aluno} - {self.mes_referencia}'

    def resumo_financeiro(self, referencia=None):
        from .financeiro import calcular_mensalidade
        return calcular_mensalidade(self, referencia)

    def atualizar_status(self):
        self.status = self.resumo_financeiro()['status']

    def recalcular_status(self):
        anterior = self.status
        self.atualizar_status()
        if anterior != self.status:
            Mensalidade.objects.filter(pk=self.pk).update(status=self.status)


class MultaMensalidade(models.Model):
    mensalidade = models.ForeignKey(Mensalidade, on_delete=models.PROTECT, related_name='multas')
    valor = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    motivo = models.CharField(max_length=255)
    data_aplicacao = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ['data_aplicacao', 'id']
        constraints = [models.CheckConstraint(condition=models.Q(valor__range=(Decimal('0.01'), MAX_DINHEIRO)), name='multa_valor_positivo')]

    def clean(self):
        if isinstance(self.data_aplicacao, date) and self.data_aplicacao > timezone.localdate():
            raise ValidationError({'data_aplicacao': 'A data da multa não pode estar no futuro.'})

    @transaction.atomic
    def save(self, *args, **kwargs):
        mensalidade = Mensalidade.objects.select_for_update().get(pk=self.mensalidade_id)
        if not self._state.adding and not MultaMensalidade.objects.filter(pk=self.pk, mensalidade=mensalidade).exists():
            raise ValidationError('A mensalidade da multa não pode ser alterada.')
        self.full_clean(validate_constraints=False)
        super().save(*args, **kwargs)
        mensalidade.recalcular_status()

    @transaction.atomic
    def delete(self, *args, **kwargs):
        mensalidade = Mensalidade.objects.select_for_update().get(pk=self.mensalidade_id)
        resultado = super().delete(*args, **kwargs)
        mensalidade.recalcular_status()
        return resultado

    def __str__(self):
        return f'{self.mensalidade} - {self.motivo}'

class RegistroIndividual(models.QuerySet):
    def _bloquear(self, *args, **kwargs):
        raise ValidationError('Use a operação individual para preservar a auditoria.')

    update = delete = bulk_create = bulk_update = _bloquear


class Pagamento(models.Model):
    objects = RegistroIndividual.as_manager()
    mensalidade = models.ForeignKey(Mensalidade, on_delete=models.PROTECT)
    valor_pago = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    data_pagamento = models.DateField(default=timezone.localdate)

    FORMA_PAGAMENTO_CHOICES = [
        ('pix', 'Pix'),
        ('dinheiro', 'Dinheiro'),
        ('cartao', 'Cartão'),
    ]

    forma_pagamento = models.CharField(max_length=20, choices=FORMA_PAGAMENTO_CHOICES)
    numero_nota = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        ordering = ['-data_pagamento', '-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(valor_pago__lte=MAX_DINHEIRO, forma_pagamento__in=['pix', 'dinheiro', 'cartao']), name='pagamento_forma_valida'),
            models.CheckConstraint(condition=models.Q(valor_pago__gt=0), name='pagamento_valor_positivo'),
        ]

    def clean(self):
        super().clean()
        if isinstance(self.data_pagamento, date) and self.data_pagamento > timezone.localdate():
            raise ValidationError({'data_pagamento': 'A data do pagamento não pode estar no futuro.'})

    @transaction.atomic
    def save(self, *args, responsavel=None, motivo='', **kwargs):
        anterior = None
        if not self._state.adding:
            anterior = Pagamento.objects.select_for_update().get(pk=self.pk)
        self.full_clean(validate_constraints=False)
        ids = {self.mensalidade_id}
        if anterior:
            ids.add(anterior.mensalidade_id)
        cobrancas = list(Mensalidade.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
        super().save(*args, **kwargs)
        for cobranca in cobrancas:
            cobranca.recalcular_status()
        atual = Pagamento.objects.select_related('mensalidade').get(pk=self.pk)
        AuditoriaPagamento.registrar(anterior, atual, responsavel, motivo)

    @transaction.atomic
    def delete(self, *args, responsavel=None, motivo='', **kwargs):
        anterior = Pagamento.objects.select_for_update().get(pk=self.pk)
        mensalidade = Mensalidade.objects.select_for_update().get(pk=anterior.mensalidade_id)
        resultado = super().delete(*args, **kwargs)
        mensalidade.recalcular_status()
        AuditoriaPagamento.registrar(anterior, None, responsavel, motivo)
        return resultado

    def __str__(self):
        return f"{self.mensalidade} - {self.valor_pago}"


class OperacaoPagamento(models.Model):
    # Sem FK para pagamento ou usuário. O recibo sobrevive às exclusões.
    chave = models.CharField(max_length=128, primary_key=True)
    usuario_id = models.PositiveBigIntegerField()
    assinatura = models.CharField(max_length=64)
    resposta = models.JSONField(null=True)

    @classmethod
    def reservar(cls, chave, usuario, dados):
        # O índice único serializa criações simultâneas. A reserva e o recibo
        # sempre pertencem à mesma transação que o lançamento e a auditoria.
        if not transaction.get_connection().in_atomic_block:
            raise RuntimeError('Reserve a operação dentro de uma transação.')
        conteudo = json.dumps(dados, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        assinatura = hashlib.sha256(conteudo.encode()).hexdigest()
        operacao, nova = cls.objects.get_or_create(
            chave=chave, defaults={'usuario_id': usuario.pk, 'assinatura': assinatura},
        )
        if operacao.usuario_id != usuario.pk or operacao.assinatura != assinatura:
            raise ValidationError('Chave de idempotência já utilizada em outra operação.')
        return operacao, nova

    def concluir(self, resposta):
        self.resposta = resposta
        self.save(update_fields=['resposta'])


class AuditoriaPagamento(models.Model):
    TIPOS = [('criacao', 'Criação'), ('edicao', 'Edição'), ('transferencia', 'Transferência'), ('exclusao', 'Exclusão')]
    objects = RegistroIndividual.as_manager()
    pagamento_id = models.PositiveBigIntegerField(db_index=True)
    mensalidade_id = models.PositiveBigIntegerField(db_index=True)
    aluno_id = models.PositiveBigIntegerField(db_index=True)
    tipo = models.CharField(max_length=15, choices=TIPOS)
    usuario_id = models.PositiveBigIntegerField(null=True)
    usuario_nome = models.CharField(max_length=150, blank=True)
    ocorrido_em = models.DateTimeField(default=timezone.now, db_index=True)
    anterior = models.JSONField(null=True)
    posterior = models.JSONField(null=True)
    motivo = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ['-ocorrido_em', '-id']

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('A auditoria é somente leitura.')
        kwargs['force_insert'] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('A auditoria é permanente.')

    @staticmethod
    def dados(pagamento):
        if pagamento is None:
            return None
        return {
            'pagamento': pagamento.pk, 'mensalidade': pagamento.mensalidade_id,
            'aluno': pagamento.mensalidade.aluno_id, 'mes_referencia': pagamento.mensalidade.mes_referencia,
            'valor_pago': format(pagamento.valor_pago, '.2f'), 'data_pagamento': pagamento.data_pagamento.isoformat(),
            'forma_pagamento': pagamento.forma_pagamento, 'numero_nota': pagamento.numero_nota,
        }

    @classmethod
    def registrar(cls, anterior, posterior, responsavel, motivo):
        registro = posterior or anterior
        if not anterior:
            tipo = 'criacao'
        elif not posterior:
            tipo = 'exclusao'
        elif anterior.mensalidade_id != posterior.mensalidade_id:
            tipo = 'transferencia'
        else:
            tipo = 'edicao'
        cls.objects.create(
            pagamento_id=registro.pk, mensalidade_id=registro.mensalidade_id,
            aluno_id=registro.mensalidade.aluno_id, tipo=tipo,
            usuario_id=responsavel.pk if responsavel else None,
            usuario_nome=responsavel.get_username() if responsavel else '',
            anterior=cls.dados(anterior), posterior=cls.dados(posterior), motivo=motivo,
        )
