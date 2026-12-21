from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from .models import Aluno, ConfiguracaoFinanceira, Mensalidade


class GeracaoBloqueada(ValidationError):
    def __init__(self, resultado):
        self.resultado = resultado
        super().__init__([
            f"{item['nome']} (#{item['aluno']}): {item['motivo']}"
            for item in resultado['impedimentos']
        ])


def inicio_competencia(mes=None):
    if mes is None:
        return timezone.localdate().replace(day=1)
    try:
        inicio = date.fromisoformat(mes + '-01')
        if inicio.isoformat()[:7] != mes:
            raise ValueError
        return inicio
    except (ValueError, TypeError):
        raise ValidationError('Informe o mês no formato AAAA-MM.')


def _condicoes(aluno, config, inicio):
    turmas = [t for t in aluno.turmas.all() if t.ativo]
    modalidade = 'turma' if turmas else 'individual'
    if any(t.curso_id != aluno.curso_id for t in turmas):
        raise ValidationError('A turma ativa não corresponde ao curso do aluno.')
    valor = aluno.valor_mensalidade
    if valor is None:
        valor = config.valor_turma if turmas else config.valor_individual
    if valor is None or not Decimal(valor).is_finite() or Decimal(valor) < 0:
        raise ValidationError(f'Configure o preço de {modalidade} ou um valor personalizado válido.')
    if not 1 <= aluno.dia_vencimento <= 28:
        raise ValidationError('O vencimento deve estar entre os dias 1 e 28.')
    return {
        'modalidade': modalidade, 'valor': valor,
        'data_vencimento': inicio.replace(day=aluno.dia_vencimento),
        'juros_percentual': config.juros_percentual, 'juros_tipo': config.juros_tipo,
    }


def _criar(aluno, mes, condicoes):
    return Mensalidade.objects.get_or_create(aluno=aluno, mes_referencia=mes, defaults=condicoes)


@transaction.atomic
def criar_mensalidade(aluno, primeiro_dia, configuracao=None):
    aluno = Aluno.objects.select_for_update().get(pk=aluno.pk)
    mes = primeiro_dia.isoformat()[:7]
    existente = Mensalidade.objects.filter(aluno=aluno, mes_referencia=mes).first()
    if existente:
        return existente, False
    config = configuracao or ConfiguracaoFinanceira.atual()
    return _criar(aluno, mes, _condicoes(aluno, config, primeiro_dia))


@transaction.atomic
def efetivar_aluno(aluno_id):
    aluno = Aluno.objects.select_for_update().get(pk=aluno_id)
    if not aluno.ativo:
        raise ValidationError('Um aluno inativo não pode ser efetivado.')
    if not aluno.experimental:
        return aluno, False
    for turma in aluno.turmas.filter(ativo=True).select_related('horario__professor'):
        professor = turma.horario.professor
        if not turma.horario.ativo or not professor.ativo or not professor.cursos.filter(pk=turma.curso_id).exists():
            raise ValidationError('Revise o horário e o vínculo do professor com o curso da turma antes de efetivar.')
    inicio = inicio_competencia()
    condicoes = _condicoes(aluno, ConfiguracaoFinanceira.atual(), inicio)
    _criar(aluno, inicio.isoformat()[:7], condicoes)
    # Única transição autorizada. A cobrança já existe na mesma transação.
    Aluno._base_manager.filter(pk=aluno.pk).update(experimental=False)
    aluno.experimental = False
    return aluno, True


def _planejar(mes, selecionados=None, bloquear=False):
    inicio = inicio_competencia(mes)
    mes = inicio.isoformat()[:7]
    ultimo = inicio.replace(day=monthrange(inicio.year, inicio.month)[1])
    alunos = Aluno.objects.filter(ativo=True, experimental=False, data_matricula__lte=ultimo)
    if selecionados is not None:
        alunos = alunos.filter(pk__in=selecionados)
    if bloquear:
        alunos = alunos.select_for_update()
    # Mesma ordem em todas as gerações. Autocommit na prévia, locks na gravação.
    alunos = list(alunos.order_by('pk').prefetch_related('turmas'))
    config = ConfiguracaoFinanceira.atual() if bloquear else (
        ConfiguracaoFinanceira.objects.filter(pk=1).first() or ConfiguracaoFinanceira()
    )
    existentes = set(Mensalidade.objects.filter(
        mes_referencia=mes, aluno_id__in=[a.pk for a in alunos]
    ).values_list('aluno_id', flat=True))
    plano, impedimentos = [], []
    for aluno in alunos:
        try:
            condicoes = _condicoes(aluno, config, inicio)
        except ValidationError as exc:
            impedimentos.append({'aluno': aluno.pk, 'nome': aluno.nome, 'motivo': ' '.join(exc.messages)})
        else:
            if aluno.pk not in existentes:
                plano.append((aluno, condicoes))
    return {
        'mes': mes, 'elegiveis': len(alunos), 'mensalidades_ja_existentes': len(existentes),
        'impedimentos': impedimentos, 'pode_gerar': not impedimentos,
    }, plano


def prever_mensalidades(mes=None):
    return _planejar(mes)[0]


@transaction.atomic
def gerar_mensalidades(mes_referencia=None, *, selecionados=None):
    resultado, plano = _planejar(mes_referencia, selecionados, bloquear=True)
    if resultado['impedimentos']:
        raise GeracaoBloqueada(resultado)
    criadas = []
    for aluno, condicoes in plano:
        mensalidade, criada = _criar(aluno, resultado['mes'], condicoes)
        if criada:
            criadas.append(mensalidade.pk)
        else:
            resultado['mensalidades_ja_existentes'] += 1
    return {**resultado, 'mensalidades_criadas': len(criadas), 'mensalidades_ids': criadas}


def gerar_aulas_recorrentes(mes_referencia):
    """Gera as ocorrências semanais de um mês, sem duplicar aulas."""
    import calendar
    from datetime import datetime
    from django.db import transaction
    from rest_framework.exceptions import ValidationError
    from .models import Aula, RecorrenciaAula
    from .serializers import AulaSerializer

    try:
        if not isinstance(mes_referencia, str):
            raise ValueError
        ano, mes = map(int, mes_referencia.split('-'))
        if len(mes_referencia) != 7 or not 1 <= mes <= 12:
            raise ValueError
        ultimo_dia = calendar.monthrange(ano, mes)[1]
        primeiro_dia = date(ano, mes, 1)
        ultimo_dia_mes = date(ano, mes, ultimo_dia)
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({'mes': 'Informe o mês no formato AAAA-MM.'})

    criadas = []
    existentes = 0

    with transaction.atomic():
        recorrencias = RecorrenciaAula.objects.filter(
            ativo=True,
            data_inicio__lte=ultimo_dia_mes,
        ).filter(
            models.Q(data_fim__isnull=True) | models.Q(data_fim__gte=primeiro_dia)
        ).select_related('aluno', 'aluno__curso', 'turma', 'turma__curso', 'horario', 'horario__professor')

        for recorrencia in recorrencias:
            if not recorrencia.horario.ativo or not recorrencia.horario.professor.ativo:
                continue
            if recorrencia.aluno_id and not recorrencia.aluno.ativo:
                continue
            if recorrencia.turma_id and not recorrencia.turma.ativo:
                continue

            dia_semana = recorrencia.horario.get_dia_semana_display()
            dias = {'Segunda': 0, 'Terça': 1, 'Quarta': 2,
                    'Quinta': 3, 'Sexta': 4, 'Sábado': 5}
            weekday = dias.get(dia_semana)
            if weekday is None:
                continue

            ocorrencias = []
            for numero in range(1, ultimo_dia + 1):
                data_aula = date(ano, mes, numero)
                if (
                    data_aula.weekday() == weekday
                    and data_aula >= recorrencia.data_inicio
                    and (recorrencia.data_fim is None or data_aula <= recorrencia.data_fim)
                ):
                    ocorrencias.append(data_aula)

            for indice, data_aula in enumerate(ocorrencias):
                if Aula.objects.filter(recorrencia=recorrencia, data=data_aula).exists():
                    existentes += 1
                    continue

                payload = {
                    'aluno': recorrencia.aluno_id,
                    'turma': recorrencia.turma_id,
                    'professor': recorrencia.horario.professor_id,
                    'curso': (recorrencia.aluno or recorrencia.turma).curso_id,
                    'horario': recorrencia.horario_id,
                    'data': data_aula.isoformat(),
                    'hora_inicio': recorrencia.horario.horario.isoformat(),
                    'tipo': 'regular',
                    'status': 'agendada',
                    'observacoes': '',
                }
                serializer = AulaSerializer(data=payload)
                if not serializer.is_valid():
                    raise ValidationError({
                        'recorrencia': recorrencia.pk,
                        'data': data_aula.isoformat(),
                        'erro': serializer.errors,
                    })
                aula = serializer.save(
                    recorrencia=recorrencia,
                    cortesia=(indice == 4),
                )
                criadas.append(aula.pk)

    return {
        'mes': mes_referencia,
        'aulas_criadas': len(criadas),
        'aulas_ja_existentes': existentes,
        'aulas_ids': criadas,
    }
