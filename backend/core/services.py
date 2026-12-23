from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from . import academico
from .models import Aluno, Aula, ConfiguracaoFinanceira, Mensalidade, RecorrenciaAula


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
    realizadas = Aula.objects.filter(tipo='experimental', status='realizada', curso=aluno.curso).filter(
        models.Q(aluno=aluno) | models.Q(pk__in=aluno.frequencias.values('aula_id'))
    )
    if not realizadas.select_for_update().exists():
        raise ValidationError('É necessária uma aula experimental realizada no curso do aluno.')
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
        'alunos_elegiveis': [{'id': a.pk, 'nome': a.nome} for a in alunos],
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


def datas_da_serie(serie, ano, mes):
    dia = academico.DIAS.index(serie.horario.dia_semana)
    datas = (date(ano, mes, n) for n in range(1, monthrange(ano, mes)[1] + 1))
    return [d for d in datas if d.weekday() == dia and serie.data_inicio <= d <= (serie.data_fim or date.max)]


@academico.agenda()
def vincular_serie(aula, dados):
    """Atribuição inicial explícita, sob o mesmo lock usado pela geração mensal."""
    from rest_framework.exceptions import ValidationError as Erro
    from .serializers import RecorrenciaAulaSerializer

    if aula.recorrencia_id or aula.status != 'agendada' or aula.tipo != 'regular':
        raise Erro('Escolha uma aula regular avulsa agendada.')
    h = aula.horario
    if not h or not aula.data or h.horario != aula.hora_inicio or h.professor_id != aula.professor_id:
        raise Erro('É necessário um horário semanal correspondente à aula.')
    if (aula.aluno or aula.turma).curso_id != aula.curso_id:
        raise Erro('O curso atual não corresponde à aula.')
    if not isinstance(dados, dict):
        raise Erro('Informe a vigência da série.')
    if 'serie' in dados:
        from rest_framework.serializers import IntegerField
        pk = IntegerField(min_value=1, max_value=2**63-1).run_validation(dados['serie'])
        serie = RecorrenciaAula.objects.filter(pk=pk, ativo=True, horario=h,
                                               aluno=aula.aluno, turma=aula.turma).first()
        if not serie or serie.aulas.filter(models.Q(data_original=None) | models.Q(data_original=aula.data)).exists():
            raise Erro('Série incompatível, origem em revisão ou ocorrência já vinculada.')
        validador = RecorrenciaAulaSerializer(serie, data={}, partial=True)
        validador.is_valid(raise_exception=True)
    else:
        validador = RecorrenciaAulaSerializer(data={
            'aluno': aula.aluno_id, 'turma': aula.turma_id, 'horario': h.pk,
            'data_inicio': dados.get('data_inicio'), 'data_fim': dados.get('data_fim'), 'ativo': True,
        })
        validador.is_valid(raise_exception=True)
        serie = validador.save()
    datas = datas_da_serie(serie, aula.data.year, aula.data.month)
    if aula.data not in datas:
        raise Erro('A aula deve coincidir com o dia semanal e estar dentro da vigência.')
    # O modelo impede mudanças de origem em save(). Esta transição só aceita
    # uma aula ainda sem origem e mantém as frequências e o identificador.
    vinculada = Aula.objects.filter(pk=aula.pk, recorrencia=None, data_original=None).update(
        recorrencia=serie, data_original=aula.data, cortesia=datas.index(aula.data) == 4)
    if not vinculada:
        raise Erro('Esta aula já possui origem.')
    aula.refresh_from_db()


@academico.agenda()
def gerar_aulas_recorrentes(mes_referencia, *, previa=False):
    """Gera as ocorrências semanais de um mês, sem duplicar aulas."""
    from rest_framework.exceptions import ValidationError
    from .serializers import AulaSerializer

    try:
        if not isinstance(mes_referencia, str):
            raise ValueError
        ano, mes = map(int, mes_referencia.split('-'))
        if mes_referencia != f'{ano:04d}-{mes:02d}' or not 1 <= mes <= 12:
            raise ValueError
        ultimo_dia = monthrange(ano, mes)[1]
        primeiro_dia = date(ano, mes, 1)
        ultimo_dia_mes = date(ano, mes, ultimo_dia)
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({'mes': 'Informe o mês no formato AAAA-MM.'})

    criadas = []
    existentes = 0

    plano, conflitos, propostas = [], [], {}
    recorrencias = RecorrenciaAula.objects.filter(
        ativo=True, data_inicio__lte=ultimo_dia_mes,
    ).filter(
        models.Q(data_fim__isnull=True) | models.Q(data_fim__gte=primeiro_dia)
    ).select_related('aluno', 'turma', 'horario__professor').order_by('pk')
    for serie in recorrencias:
        horario = serie.horario
        origens = set(serie.aulas.values_list('data_original', flat=True))
        if None in origens:
            conflitos.append({'recorrencia': serie.pk, 'erro': 'Revise a origem das aulas históricas desta série.'})
            continue
        if horario.dia_semana not in academico.DIAS:
            conflitos.append({'recorrencia': serie.pk, 'erro': 'Dia não permitido.'})
            continue
        alunos = academico.participantes(serie.aluno, serie.turma)
        ocorrencias = datas_da_serie(serie, ano, mes)
        for indice, dia in enumerate(ocorrencias):
            if dia in origens:
                existentes += 1
                continue
            referencia = {
                'recorrencia': serie.pk, 'data': dia.isoformat(), 'hora_inicio': horario.horario.isoformat(),
                'nome': (serie.aluno or serie.turma).nome, 'professor': horario.professor.nome,
                'curso': (serie.aluno or serie.turma).curso.nome,
            }
            for outra, participantes in propostas.setdefault(dia, []):
                if academico.simultaneos(horario.horario, outra.horario.horario) and (
                    horario.professor_id == outra.horario.professor_id or alunos & participantes
                ):
                    conflitos.append({**referencia, 'erro': f'Conflito com a série de {(outra.aluno or outra.turma).nome} às {outra.horario.horario:%H:%M} com {outra.horario.professor.nome}.'})
            propostas[dia].append((serie, alunos))
            ocupacoes = []
            serializer = AulaSerializer(context={'ocupacoes': ocupacoes}, data={
                'aluno': serie.aluno_id, 'turma': serie.turma_id, 'professor': horario.professor_id,
                'curso': (serie.aluno or serie.turma).curso_id, 'horario': horario.pk,
                'data': dia.isoformat(), 'hora_inicio': horario.horario.isoformat(),
            })
            if not serializer.is_valid():
                aulas = [{
                    'id': a.pk, 'inicio': a.hora_inicio.isoformat(), 'fim': a.hora_fim.isoformat(),
                    'professor': a.professor.nome, 'nome': (a.aluno or a.turma).nome,
                    'curso': a.curso.nome, 'motivo': motivo, 'status': a.status,
                    'vinculavel': (
                        a.status == 'agendada' and a.tipo == 'regular' and not a.recorrencia_id
                        and not a.data_original and a.horario_id == horario.pk and a.hora_inicio == horario.horario
                        and a.aluno_id == serie.aluno_id and a.turma_id == serie.turma_id
                        and a.curso_id == (serie.aluno or serie.turma).curso_id
                    ),
                } for a, motivo in ocupacoes]
                conflitos.append({**referencia, 'erro': serializer.errors, 'aulas': aulas})
            else:
                plano.append((serializer, serie, indice == 4))
    detalhes = {}
    if previa:
        detalhes['ocorrencias'] = [
            {'recorrencia': serie.pk, 'data': serializer.validated_data['data'].isoformat(),
             'hora_inicio': serie.horario.horario.isoformat(), 'cortesia': cortesia,
             'nome': (serie.aluno or serie.turma).nome, 'professor': serie.horario.professor.nome}
            for serializer, serie, cortesia in plano
        ]
    if not previa and not conflitos:
        for serializer, serie, cortesia in plano:
            criadas.append(serializer.save(recorrencia=serie, cortesia=cortesia).pk)
    return {
        **detalhes, 'mes': mes_referencia, 'conflitos': conflitos, 'pode_gerar': not conflitos,
        'aulas_previstas': len(plano), 'aulas_criadas': len(criadas),
        'aulas_ja_existentes': existentes, 'aulas_ids': criadas,
    }
