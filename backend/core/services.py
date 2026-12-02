from datetime import date
from calendar import monthrange
from django.db import models, transaction
from django.core.exceptions import ValidationError
from .models import Aluno, Mensalidade, ConfiguracaoFinanceira


def criar_mensalidade(aluno, primeiro_dia, configuracao=None):
    mes_ref = primeiro_dia.strftime('%Y-%m')
    existente = Mensalidade.objects.filter(aluno=aluno, mes_referencia=mes_ref).first()
    if existente:
        return existente, False
    config = configuracao or ConfiguracaoFinanceira.atual()
    modalidade = aluno.modalidade
    valor = aluno.valor_mensalidade
    if valor is None:
        valor = config.valor_turma if modalidade == 'turma' else config.valor_individual
    if valor is None:
        raise ValidationError(f'Configure o valor padrão de turma ou informe o valor personalizado de {aluno.nome}.')
    if not 1 <= aluno.dia_vencimento <= 28:
        raise ValidationError(f'Corrija o dia de vencimento de {aluno.nome} para um dia entre 1 e 28.')
    vencimento = primeiro_dia.replace(day=aluno.dia_vencimento)
    mensalidade, criada = Mensalidade.objects.get_or_create(
        aluno=aluno, mes_referencia=mes_ref,
        defaults={
            'valor': valor, 'data_vencimento': vencimento, 'modalidade': modalidade,
            'juros_percentual': config.juros_percentual, 'juros_tipo': config.juros_tipo,
        },
    )
    if criada:
        mensalidade.recalcular_status()
    return mensalidade, criada


@transaction.atomic
def gerar_mensalidades(mes_referencia=None):
    if mes_referencia is None:
        primeiro_dia = date.today().replace(day=1)
    else:
        try:
            if not isinstance(mes_referencia, str) or len(mes_referencia) != 7:
                raise ValueError
            primeiro_dia = date.fromisoformat(mes_referencia + '-01')
        except ValueError:
            raise ValidationError('Informe o mês no formato AAAA-MM.')
    ultimo_dia = primeiro_dia.replace(day=monthrange(primeiro_dia.year, primeiro_dia.month)[1])
    config = ConfiguracaoFinanceira.atual()
    alunos = Aluno.objects.filter(ativo=True, experimental=False, data_matricula__lte=ultimo_dia).order_by('pk')
    criadas = []
    existentes = 0
    for aluno in alunos:
        mensalidade, criada = criar_mensalidade(aluno, primeiro_dia, config)
        if criada:
            criadas.append(mensalidade.pk)
        else:
            existentes += 1
    return {
        'mes': primeiro_dia.strftime('%Y-%m'),
        'mensalidades_criadas': len(criadas),
        'mensalidades_ja_existentes': existentes,
        'mensalidades_ids': criadas,
    }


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
