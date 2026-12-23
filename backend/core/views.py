import re

from django.utils import timezone
from django.shortcuts import get_object_or_404
from datetime import date, timedelta, datetime
from decimal import Decimal
from .models import Aluno, Mensalidade, Pagamento, Professor, Curso
from django.db.models import Count, Q
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from . import academico
from .access import Disponibilidade, Operador, Frequencia, Configuracao
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework import serializers as drf_serializers
from rest_framework.exceptions import APIException, ValidationError
from .services import (
    vincular_serie, gerar_aulas_recorrentes, gerar_mensalidades, efetivar_aluno, prever_mensalidades,
    GeracaoBloqueada, inicio_competencia,
)
from django.db import connection, transaction, models
from django.core.exceptions import ValidationError as DjangoValidationError
from .serializers import AlunoSerializer, CursoSerializer, MensalidadeSerializer, PagamentoSerializer, ProfessorSerializer
from django.http import JsonResponse
from .models import (
    Aula,
    HorarioProfessor,
    ExcecaoDisponibilidade,
    RecorrenciaAula,
    Turma,
    FrequenciaAula,
    ConfiguracaoFinanceira,
    MultaMensalidade, AuditoriaPagamento, OperacaoPagamento,
)
from .serializers import (
    AulaSerializer, AgendaProfessorSerializer,
    HorarioProfessorSerializer,
    ExcecaoDisponibilidadeSerializer,
    RecorrenciaAulaSerializer,
    TurmaSerializer,
    FrequenciaAulaSerializer,
    ConfiguracaoFinanceiraSerializer,
    MultaMensalidadeSerializer, AuditoriaPagamentoSerializer, FiltrosAuditoria,
)


@api_view(['GET'])
def dashboard_api(request):
    # O prefetch de pagamentos e multas precisa enxergar o mesmo instante das cobranças.
    iniciar_snapshot = not connection.in_atomic_block and connection.vendor == 'postgresql'
    with transaction.atomic():
        if iniciar_snapshot:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        return _dashboard(request)


def _academico_atual(agora):
    hoje = agora.date()
    agendadas = Aula.objects.filter(status='agendada')
    proximas = agendadas.filter(
        Q(data__gt=hoje) | Q(data=hoje, hora_inicio__gte=agora.time())
    ).select_related('professor', 'aluno', 'turma', 'curso').order_by('data', 'hora_inicio', 'pk')[:5]
    # Mesmo critério de realização e curso da efetivação, inclusive em turma.
    realizadas = Aula.objects.filter(tipo='experimental', status='realizada', curso_id=models.OuterRef('curso_id'))
    experimentais = Aluno.objects.filter(ativo=True, experimental=True).filter(
        models.Exists(realizadas.filter(aluno_id=models.OuterRef('pk'))) |
        models.Exists(realizadas.filter(frequencias__aluno_id=models.OuterRef('pk')))
    ).order_by('nome', 'pk')
    return {
        'hoje': hoje, 'aulas_hoje': agendadas.filter(data=hoje).count(),
        'proximas': [{'id': a.pk, 'data': a.data, 'hora_inicio': a.hora_inicio,
                      'aluno_nome': a.aluno.nome if a.aluno_id else None,
                      'turma_nome': a.turma.nome if a.turma_id else None,
                      'curso_nome': a.curso.nome, 'professor_nome': a.professor.nome} for a in proximas],
        'aguardando_efetivacao': list(experimentais.values('id', 'nome')),
    }


def _dashboard(request):
    agora = timezone.localtime()
    hoje = agora.date()
    mes_ref = request.GET.get('mes') or hoje.isoformat()[:7]
    try:
        inicio = inicio_competencia(mes_ref)
    except DjangoValidationError as exc:
        raise ValidationError({'mes': exc.messages})
    mes_anterior = (inicio - timedelta(days=1)).isoformat()[:7] if inicio > date.min else None

    registros = list(_mensalidades().filter(mes_referencia=mes_ref))
    resumos = [m.resumo_financeiro(hoje) for m in registros]
    total_recebido = sum(r['valor_pago'] for r in resumos)

    recebido_mes_anterior = sum(
        m.resumo_financeiro(hoje)['valor_pago']
        for m in _mensalidades().filter(mes_referencia=mes_anterior)
    )

    diferenca_receita = total_recebido - recebido_mes_anterior

    if recebido_mes_anterior > 0:
        variacao_receita = round(
            float(
                diferenca_receita
                / recebido_mes_anterior
                * 100
            ),
            2,
        )
    else:
        variacao_receita = None

    total_pendente = sum(r['saldo_pendente'] for r in resumos if r['status'] == 'pendente')
    total_atrasado = sum(r['saldo_pendente'] for r in resumos if r['status'] == 'atrasado')

    total_previsto = sum((r['valor_total'] for r in resumos), Decimal('0.00'))
    total_excedente = sum((r['valor_excedente'] for r in resumos), Decimal('0.00'))
    recebido_aplicado = total_recebido - total_excedente

    quantidade_mensalidades = len(registros)
    quantidade_pagas = sum(r['status'] == 'pago' for r in resumos)
    quantidade_pendentes = sum(r['status'] == 'pendente' for r in resumos)
    quantidade_atrasadas = sum(r['status'] == 'atrasado' for r in resumos)
    qtd_inadimplentes = len({m.aluno_id for m, r in zip(registros, resumos) if r['status'] == 'atrasado'})

    quantidade_alunos = Aluno.objects.filter(ativo=True).count()

    if total_previsto > 0:
        taxa_recebimento = round(
            float(recebido_aplicado / total_previsto * 100), 2
        )
        taxa_inadimplencia = round(
            float(total_atrasado / total_previsto * 100), 2
        )
    else:
        taxa_recebimento = None
        taxa_inadimplencia = None

    if quantidade_mensalidades > 0:
        ticket_medio = round(
            float(total_previsto / quantidade_mensalidades), 2
        )
    else:
        ticket_medio = None

    return JsonResponse({
        "mes": mes_ref,
        "academico_atual": _academico_atual(agora),
        "atrasadas": sorted([
            {"id": m.pk, "aluno_nome": m.aluno.nome, "vencimento": m.data_vencimento,
             "saldo": r["saldo_pendente"]}
            for m, r in zip(registros, resumos) if r["status"] == "atrasado"
        ], key=lambda item: item["vencimento"]),

        "receitas": {
            "recebido": float(total_recebido),
            "recebido_aplicado": float(recebido_aplicado),
            "excedente": float(total_excedente),
            "pendente": float(total_pendente),
            "saldo_pendente": float(total_pendente + total_atrasado),
            "atrasado": float(total_atrasado),
            "previsto": float(total_previsto),
        },

        "mensalidades": {
            "total": quantidade_mensalidades,
            "pagas": quantidade_pagas,
            "parcialmente_pagas": sum(r['parcialmente_pago'] for r in resumos),
            "com_excedente": sum(r['possui_excedente'] for r in resumos),
            "pendentes": quantidade_pendentes,
            "atrasadas": quantidade_atrasadas,
        },

        "alunos": {
            "ativos": quantidade_alunos,
            "inadimplentes": qtd_inadimplentes,
        },

        "indicadores": {
            "taxa_recebimento": taxa_recebimento,
            "taxa_inadimplencia": taxa_inadimplencia,
            "ticket_medio": ticket_medio,
        },

        "comparativo": {
            "mes_anterior": mes_anterior,
            "recebido_mes_anterior": float(recebido_mes_anterior),
            "diferenca_receita": float(diferenca_receita),
            "variacao_receita_percentual": variacao_receita,
        },
    })

@api_view(['GET', 'POST'])
@permission_classes([Operador])
@academico.escrita_academica
def lista_dados(request):

    if request.method == 'GET':
        if request.professor_id:
            return Response(list(_alunos_professor(request.professor_id).values('id', 'nome')))
        ativo = request.query_params.get('ativo', 'true')
        if ativo not in ('true', 'false'):
            raise ValidationError({'ativo': 'Informe true ou false.'})
        dados = Aluno.objects.filter(ativo=ativo == 'true')
        serializer = AlunoSerializer(dados, many=True)
        return Response(serializer.data)

    if request.method == 'POST':
        serializer = AlunoSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)

def _alunos_professor(pid):
    return Aluno.objects.filter(
        Q(aulas__professor_id=pid) | Q(frequencias__aula__professor_id=pid)
        | Q(turmas__horario__professor_id=pid)
    ).distinct()


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([Operador])
@transaction.atomic
@academico.escrita_academica
def editar_aluno(request, id):
    if request.professor_id:
        dados = _alunos_professor(request.professor_id).values('id', 'nome')
        return Response(get_object_or_404(dados, pk=id))


    try:
        alunos = Aluno.objects if request.method == 'GET' else Aluno.objects.select_for_update()
        aluno = alunos.get(id=id)
    except Aluno.DoesNotExist:
        return Response(
            {"erro": "Aluno não encontrado."},
            status=404
        )

    if request.method == 'GET':
        return Response(AlunoSerializer(aluno).data)

    if request.method == 'PATCH':
        serializer = AlunoSerializer(
            aluno,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=400)

    if request.method == 'DELETE':
        aluno.ativo = False
        aluno.save()

        return Response(
            {"mensagem": "Aluno inativado com sucesso."},
            status=200
        )

@api_view(['GET', 'POST'])
@permission_classes([Operador])
def lista_cursos(request):
    if request.method == 'GET':
        if request.professor_id:
            pid = request.professor_id
            dados = Curso.objects.filter(
                Q(professores=pid) | Q(aulas__professor_id=pid) | Q(turmas__horario__professor_id=pid)
            ).distinct()
            return Response(list(dados.values('id', 'nome')))
        dados = Curso.objects.annotate(
            quantidade_alunos=Count(
                'alunos',
                filter=Q(alunos__ativo=True)
            )
        )

        serializer = CursoSerializer(dados, many=True)
        return Response(serializer.data)

    if request.method == 'POST':
        serializer = CursoSerializer(data=request.data)

        if serializer.is_valid():
            curso = serializer.save()
            curso.quantidade_alunos = 0
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)


@swagger_auto_schema(
    methods=['post'],
    request_body=ProfessorSerializer,
)
@api_view(['GET', 'POST'])
@permission_classes([Operador])
def lista_professores(request):

    if request.method == 'GET':
        ativo = request.query_params.get('ativo', 'true')
        if ativo not in ('true', 'false'):
            raise ValidationError({'ativo': 'Informe true ou false.'})
        dados = Professor.objects.filter(ativo=ativo == 'true')
        if request.professor_id:
            dados = dados.filter(pk=request.professor_id)
        serializer = ProfessorSerializer(dados, many=True)
        return Response(serializer.data)

    if request.method == 'POST':
        serializer = ProfessorSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)

@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([Operador])
@academico.escrita_academica
def editar_professor(request, id):
    if request.method == 'GET':
        dados = Professor.objects.all()
        if request.professor_id:
            dados = dados.filter(pk=request.professor_id)
        return Response(ProfessorSerializer(get_object_or_404(dados, pk=id)).data)

    try:
        professor = Professor.objects.get(id=id)
    except Professor.DoesNotExist:
        return Response(
            {"erro": "Professor não encontrado."},
            status=404
        )

    if request.method == 'PATCH':
        serializer = ProfessorSerializer(
            professor,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=400)

    if request.method == 'DELETE':
        academico.proteger_professor(professor, [])
        professor.ativo = False
        professor.save()

        return Response(
            {"mensagem": "Professor inativado com sucesso."},
            status=200
        )

def _mensalidades():
    return Mensalidade.objects.select_related('aluno').prefetch_related(
        models.Prefetch('pagamento_set', queryset=Pagamento.objects.select_related('mensalidade__aluno')),
        'multas',
    )


@api_view(['GET', 'PATCH'])
@permission_classes([Configuracao])
def configuracao_financeira_api(request):
    if request.method == 'GET':
        config = ConfiguracaoFinanceira.objects.filter(pk=1).first() or ConfiguracaoFinanceira()
        return Response(ConfiguracaoFinanceiraSerializer(config).data)
    config = ConfiguracaoFinanceira.atual()
    serializer = ConfiguracaoFinanceiraSerializer(config, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['POST'])
def efetivar_aluno_api(request, id):
    try:
        aluno, efetivado = efetivar_aluno(id)
    except Aluno.DoesNotExist:
        return Response({'erro': 'Aluno não encontrado.'}, status=404)
    except DjangoValidationError as exc:
        raise ValidationError({'erro': exc.messages})
    return Response({'efetivado': efetivado, 'aluno': AlunoSerializer(aluno).data})


@api_view(['GET'])
def previa_mensalidades_api(request):
    try:
        return Response(prever_mensalidades(request.query_params.get('mes')))
    except DjangoValidationError as exc:
        raise ValidationError({'mes': exc.messages})


@api_view(['POST'])
def gerar_mensalidades_api(request):
    try:
        resultado = gerar_mensalidades(request.data.get('mes'))
    except GeracaoBloqueada as exc:
        return Response(exc.resultado, status=400)
    except DjangoValidationError as exc:
        raise ValidationError({'erro': exc.messages})
    return Response(resultado, status=201)


@api_view(['GET'])
def lista_mensalidades(request):
    validar_ids(request.query_params)
    dados = _mensalidades().all()
    mes = request.query_params.get('mes')
    aluno = request.query_params.get('aluno')
    if mes:
        dados = dados.filter(mes_referencia=mes)
    if aluno:
        dados = dados.filter(aluno_id=aluno)
    dados = list(dados.order_by('-mes_referencia', 'aluno__nome', 'pk'))
    return Response(MensalidadeSerializer(dados, many=True).data)


@api_view(['GET', 'PATCH'])
@transaction.atomic
def detalhe_mensalidade_api(request, mensalidade_id):
    if request.method == 'GET':
        return Response(MensalidadeSerializer(get_object_or_404(_mensalidades(), pk=mensalidade_id)).data)
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    serializer = MensalidadeSerializer(mensalidade, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    if 'juros_percentual' in serializer.validated_data or 'juros_tipo' in serializer.validated_data:
        serializer.save(juros_removidos=False)
    else:
        serializer.save()
    return Response(MensalidadeSerializer(mensalidade).data)


@api_view(['POST'])
@transaction.atomic
def remover_juros_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    try:
        mensalidade.validar_juros(remover=True)
    except DjangoValidationError as exc:
        raise ValidationError({'erro': exc.messages})
    mensalidade.juros_removidos = True
    mensalidade.save(update_fields=['juros_removidos'])
    return Response(MensalidadeSerializer(mensalidade).data)


@api_view(['GET', 'POST'])
@transaction.atomic
def multas_mensalidade_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    if request.method == 'POST':
        serializer = MultaMensalidadeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(mensalidade=mensalidade)
        return Response(serializer.data, status=201)
    return Response(MultaMensalidadeSerializer(mensalidade.multas.all(), many=True).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@transaction.atomic
def detalhe_multa_api(request, mensalidade_id, multa_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    multa = get_object_or_404(mensalidade.multas, pk=multa_id)
    if request.method == 'DELETE':
        multa.delete()
        return Response(status=204)
    if request.method == 'PATCH':
        serializer = MultaMensalidadeSerializer(multa, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
    return Response(MultaMensalidadeSerializer(multa).data)


def _resposta_pagamento(pagamento, status_http=200, anterior_id=None):
    dados = dict(PagamentoSerializer(pagamento).data)
    mensalidade = _mensalidades().get(pk=pagamento.mensalidade_id)
    dados['resumo_mensalidade'] = MensalidadeSerializer(mensalidade).data
    if anterior_id is not None and anterior_id != pagamento.mensalidade_id:
        anterior = _mensalidades().get(pk=anterior_id)
        dados['resumo_mensalidade_anterior'] = MensalidadeSerializer(anterior).data
    return Response(dados, status=status_http)


def _motivo(request):
    return drf_serializers.CharField(max_length=500, allow_blank=True).run_validation(request.data.get('motivo', ''))


class ConflitoPagamento(APIException):
    status_code = 409
    default_detail = 'Chave de idempotência já utilizada em outra operação.'


@transaction.atomic
def _registrar_pagamento(request, mensalidade_id=None):
    chave = request.headers.get('Idempotency-Key', '')
    if not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', chave):
        raise ValidationError({'Idempotency-Key': 'Informe uma chave válida para esta operação.'})
    if not isinstance(request.data, dict):
        raise ValidationError('Envie um objeto de pagamento.')
    dados = {campo: request.data[campo] for campo in request.data}
    if set(dados) - {'mensalidade', 'valor_pago', 'data_pagamento', 'forma_pagamento', 'numero_nota', 'saldo_confirmado'}:
        raise ValidationError('O pagamento contém campos não permitidos.')
    if mensalidade_id is not None:
        if str(dados.get('mensalidade', mensalidade_id)) != str(mensalidade_id):
            raise ValidationError({'mensalidade': 'A cobrança deve corresponder à URL.'})
        dados['mensalidade'] = mensalidade_id

    # Compare a intenção antes de resolver a data ou o saldo implícito.
    try:
        operacao, nova = OperacaoPagamento.reservar(chave, request.user, dados)
    except DjangoValidationError:
        raise ConflitoPagamento()
    except (ValueError, TypeError):
        raise ValidationError('Os campos do pagamento devem conter valores JSON válidos.')
    if not nova:
        return Response(operacao.resposta, status=201, headers={'Idempotency-Replayed': 'true'})

    if 'saldo_confirmado' in dados and (mensalidade_id is None or 'valor_pago' in dados):
        raise ValidationError('Use saldo_confirmado apenas na quitação sem valor_pago.')
    if mensalidade_id is not None:
        mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
        if 'valor_pago' not in dados:
            hoje = timezone.localdate()
            if 'data_pagamento' in dados and drf_serializers.DateField().run_validation(dados['data_pagamento']) != hoje:
                raise ValidationError({'valor_pago': 'Informe o valor para registrar pagamento em outra data.'})
            saldo = mensalidade.resumo_financeiro(hoje)['saldo_pendente']
            if 'saldo_confirmado' in dados:
                confirmado = drf_serializers.DecimalField(max_digits=20, decimal_places=2).run_validation(
                    dados.pop('saldo_confirmado'))
                if saldo != confirmado:
                    raise ConflitoPagamento('Saldo alterado. Atualize a mensalidade e confirme o novo valor.')
            if saldo <= 0:
                raise ValidationError({'erro': 'A mensalidade não possui saldo pendente.'})
            dados.update(valor_pago=saldo, data_pagamento=hoje)
    serializer = PagamentoSerializer(data=dados)
    serializer.is_valid(raise_exception=True)
    pagamento = Pagamento(**serializer.validated_data)
    pagamento.save(responsavel=request.user)
    resposta = _resposta_pagamento(pagamento, status_http=201)
    operacao.concluir(resposta.data)
    return resposta


@api_view(['POST'])
def registrar_pagamento_api(request, mensalidade_id):
    return _registrar_pagamento(request, mensalidade_id)


class AuditoriaPagamentoViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditoriaPagamentoSerializer
    queryset = AuditoriaPagamento.objects.all()

    def get_queryset(self):
        registros = super().get_queryset()
        filtros = FiltrosAuditoria(data=self.request.query_params)
        filtros.is_valid(raise_exception=True)
        dados = filtros.validated_data
        for campo in ('mensalidade', 'aluno'):
            if campo in dados:
                # Uma transferência pertence ao histórico da origem e do destino.
                registros = registros.filter(
                    Q(**{campo + '_id': dados[campo]}) | Q(**{'anterior__' + campo: dados[campo]})
                )
        if 'pagamento' in dados:
            registros = registros.filter(pagamento_id=dados['pagamento'])
        if 'tipo' in dados:
            registros = registros.filter(tipo=dados['tipo'])
        if 'data_inicio' in dados:
            registros = registros.filter(ocorrido_em__date__gte=dados['data_inicio'])
        if 'data_fim' in dados:
            registros = registros.filter(ocorrido_em__date__lte=dados['data_fim'])
        return registros


class PagamentoPaginacao(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class PagamentoViewSet(viewsets.ModelViewSet):
    serializer_class = PagamentoSerializer
    pagination_class = PagamentoPaginacao

    def get_queryset(self):
        queryset = Pagamento.objects.select_related('mensalidade__aluno').all()
        if self.action != 'list':
            return queryset
        parametros = self.request.query_params
        for parametro, campo in (('mensalidade', 'mensalidade_id'), ('aluno', 'mensalidade__aluno_id')):
            valor = parametros.get(parametro)
            if valor is not None:
                try:
                    valor = int(valor)
                    if valor <= 0:
                        raise ValueError
                except (ValueError, TypeError):
                    raise ValidationError({parametro: 'Informe um ID inteiro positivo.'})
                queryset = queryset.filter(**{campo: valor})
        mes = parametros.get('mes')
        if mes is not None:
            try:
                if len(mes) != 7:
                    raise ValueError
                date.fromisoformat(mes + '-01')
            except ValueError:
                raise ValidationError({'mes': 'Use o formato AAAA-MM.'})
            queryset = queryset.filter(mensalidade__mes_referencia=mes)
        forma = parametros.get('forma_pagamento')
        if forma is not None:
            if forma not in dict(Pagamento.FORMA_PAGAMENTO_CHOICES):
                raise ValidationError({'forma_pagamento': 'Forma de pagamento inválida.'})
            queryset = queryset.filter(forma_pagamento=forma)

        datas = {}
        for parametro, campo in (('data_inicio', 'data_pagamento__gte'), ('data_fim', 'data_pagamento__lte')):
            valor = parametros.get(parametro)
            if valor is not None:
                try:
                    data_validada = date.fromisoformat(valor)
                    if data_validada.isoformat() != valor:
                        raise ValueError
                except ValueError:
                    raise ValidationError({parametro: 'Use o formato AAAA-MM-DD.'})
                datas[parametro] = data_validada
                queryset = queryset.filter(**{campo: data_validada})
        if 'data_inicio' in datas and 'data_fim' in datas and datas['data_inicio'] > datas['data_fim']:
            raise ValidationError({'data_inicio': 'A data inicial não pode ser posterior à data final.'})
        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        if 'page' in request.query_params or 'page_size' in request.query_params:
            pagina = self.paginate_queryset(queryset)
            if pagina is not None:
                return self.get_paginated_response(self.get_serializer(pagina, many=True).data)
        return Response(self.get_serializer(queryset, many=True).data)

    def create(self, request, *args, **kwargs):
        return _registrar_pagamento(request)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        parcial = kwargs.pop('partial', False)
        pagamento = get_object_or_404(Pagamento.objects.select_for_update(), pk=kwargs['pk'])
        self.check_object_permissions(request, pagamento)
        anterior_id = pagamento.mensalidade_id
        # PUT também deve preservar a data original caso o campo seja omitido.
        dados = request.data.copy()
        if 'data_pagamento' not in dados:
            dados['data_pagamento'] = pagamento.data_pagamento.isoformat()
        serializer = self.get_serializer(pagamento, data=dados, partial=parcial)
        serializer.is_valid(raise_exception=True)
        for campo, valor in serializer.validated_data.items():
            setattr(pagamento, campo, valor)
        pagamento.save(responsavel=request.user, motivo=_motivo(request))
        return _resposta_pagamento(pagamento, anterior_id=anterior_id)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        pagamento = get_object_or_404(Pagamento.objects.select_for_update(), pk=kwargs['pk'])
        self.check_object_permissions(request, pagamento)
        pagamento.delete(responsavel=request.user, motivo=_motivo(request))
        return Response(status=204)


def validar_ids(params):
    for nome in ('professor', 'aluno', 'turma', 'curso', 'aula', 'remarcacao'):
        valor = params.get(nome)
        if valor and (not re.fullmatch(r'[0-9]{1,19}', valor) or not 0 < int(valor) < 2**63):
            raise ValidationError({nome: 'Informe um identificador inteiro positivo válido.'})


class FiltrosAcademicos:
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        validar_ids(request.query_params)
        if request.query_params.get('ativo') not in (None, '', 'true', 'false'):
            raise ValidationError({'ativo': 'Informe true ou false.'})


class AgendaViewSet(FiltrosAcademicos, viewsets.ModelViewSet):
    @academico.agenda()
    def create(self, *args, **kwargs):
        return super().create(*args, **kwargs)

    @academico.agenda()
    def update(self, *args, **kwargs):
        return super().update(*args, **kwargs)

    @academico.agenda()
    def destroy(self, *args, **kwargs):
        return super().destroy(*args, **kwargs)


class DisponibilidadeViewSet(AgendaViewSet):
    permission_classes = [Disponibilidade]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.professor_id and request.method in ('POST', 'PUT', 'PATCH'):
            if not isinstance(request.data, dict):
                raise ValidationError('Informe os dados da disponibilidade.')
            padrao = request.professor_id if request.method == 'PATCH' else None
            if str(request.data.get('professor', padrao)) != str(request.professor_id):
                self.permission_denied(request)

    def perform_destroy(self, instance):
        if isinstance(instance, HorarioProfessor):
            academico.proteger_horario(instance, excluir=True)
        else:
            academico.proteger_excecao(instance)
        super().perform_destroy(instance)


class HorarioProfessorViewSet(DisponibilidadeViewSet):
    serializer_class = HorarioProfessorSerializer

    def get_queryset(self):
        queryset = HorarioProfessor.objects.select_related(
            'professor'
        ).all()

        if self.request.professor_id:
            queryset = queryset.filter(professor_id=self.request.professor_id)
        professor_id = self.request.query_params.get('professor')
        dia = self.request.query_params.get('dia_semana')

        if professor_id:
            queryset = queryset.filter(professor_id=professor_id)

        if dia:
            queryset = queryset.filter(dia_semana=dia)

        return queryset


class ExcecaoDisponibilidadeViewSet(DisponibilidadeViewSet):
    serializer_class = ExcecaoDisponibilidadeSerializer

    def get_queryset(self):
        queryset = ExcecaoDisponibilidade.objects.select_related(
            'professor'
        ).all()

        if self.request.professor_id:
            queryset = queryset.filter(professor_id=self.request.professor_id)
        professor_id = self.request.query_params.get('professor')
        data = self.request.query_params.get('data')
        tipo = self.request.query_params.get('tipo')

        if professor_id:
            queryset = queryset.filter(professor_id=professor_id)

        if data:
            data_validada = drf_serializers.DateField().run_validation(data)
            queryset = queryset.filter(data=data_validada)

        if tipo:
            queryset = queryset.filter(tipo=tipo)

        return queryset


class TurmaViewSet(AgendaViewSet):
    permission_classes = [Operador]
    serializer_class = TurmaSerializer
    queryset = Turma.objects.select_related('curso', 'horario__professor').prefetch_related('alunos')

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.professor_id:
            queryset = queryset.filter(horario__professor_id=self.request.professor_id)
        for campo in ('curso', 'horario__professor', 'alunos'):
            parametro = {'horario__professor': 'professor', 'alunos': 'aluno'}.get(campo, campo)
            valor = self.request.query_params.get(parametro)
            if valor:
                queryset = queryset.filter(**{campo: valor})
        ativo = self.request.query_params.get('ativo')
        if ativo in ('true', 'false'):
            queryset = queryset.filter(ativo=(ativo == 'true'))
        return queryset.distinct()

    def perform_destroy(self, instance):
        academico.verificar_impacto([], instance.recorrencias.filter(ativo=True))
        instance.ativo = False
        instance.save(update_fields=['ativo'])


class FrequenciaAulaViewSet(FiltrosAcademicos, viewsets.ReadOnlyModelViewSet):
    permission_classes = [Frequencia]
    serializer_class = FrequenciaAulaSerializer
    queryset = FrequenciaAula.objects.select_related('aula', 'aluno')

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.professor_id:
            queryset = queryset.filter(aula__professor_id=self.request.professor_id)
        for campo in ('aula', 'aluno'):
            valor = self.request.query_params.get(campo)
            if valor:
                queryset = queryset.filter(**{campo: valor})
        return queryset

    @academico.agenda()
    def partial_update(self, request, *args, **kwargs):
        frequencia = self.get_object()
        serializer = self.get_serializer(frequencia, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class AulaPaginacao(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class AulaViewSet(AgendaViewSet):
    permission_classes = [Operador]
    serializer_class = AulaSerializer
    pagination_class = AulaPaginacao

    def perform_create(self, serializer):
        if (serializer.validated_data['data'] < timezone.localdate()
                and self.request.data.get('confirmar_retroativo') is not True):
            raise ValidationError({'confirmar_retroativo': 'Confirme o agendamento retroativo.'})
        aula = serializer.save()
        if 'repeticao' in self.request.data:
            vincular_serie(aula, self.request.data['repeticao'])

    @action(detail=True, methods=['post'], url_path='recorrencia')
    @academico.agenda()
    def configurar_recorrencia(self, request, pk=None):
        aula = self.get_object()
        vincular_serie(aula, request.data)
        return Response(self.get_serializer(aula).data)

    def get_serializer_class(self):
        if self.request.professor_id:
            return AgendaProfessorSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = Aula.objects.select_related(
            'aluno',
            'professor',
            'curso',
            'horario', 'turma',
        ).prefetch_related('frequencias__aluno').all()
        if self.request.professor_id:
            queryset = queryset.filter(professor_id=self.request.professor_id)

        parametros = self.request.query_params
        professor_id = parametros.get('professor')
        aluno_id = parametros.get('aluno')
        data_inicio = parametros.get('data_inicio')
        data_fim = parametros.get('data_fim')
        status_aula = parametros.get('status')

        if professor_id:
            queryset = queryset.filter(professor_id=professor_id)

        if aluno_id:
            queryset = queryset.filter(Q(aluno_id=aluno_id) | Q(frequencias__aluno_id=aluno_id)).distinct()

        turma_id = parametros.get('turma')
        if turma_id:
            queryset = queryset.filter(turma_id=turma_id)
        modalidade = parametros.get('modalidade')
        if modalidade in ('individual', 'turma'):
            queryset = queryset.filter(turma__isnull=(modalidade == 'individual'))

        datas = {}
        for chave, campo in [('data', 'data'), ('data_inicio', 'data__gte'), ('data_fim', 'data__lte')]:
            if parametros.get(chave):
                try:
                    datas[campo] = drf_serializers.DateField().run_validation(parametros[chave])
                except ValidationError as exc:
                    raise ValidationError({chave: exc.detail})
        queryset = queryset.filter(**datas)

        if data_inicio and data_fim and datas['data__gte'] > datas['data__lte']:
            raise ValidationError({
                'data_inicio': 'A data inicial não pode ser posterior à data final.'
            })

        if status_aula:
            queryset = queryset.filter(status=status_aula)

        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())

        # Mantém o formato de lista atual para não quebrar a interface existente.
        # A resposta paginada é ativada quando a requisição informa "page" ou "page_size".
        if 'page' in request.query_params or 'page_size' in request.query_params:
            pagina = self.paginate_queryset(queryset)
            serializer = self.get_serializer(pagina, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    def perform_destroy(self, instance):
        if instance.status != 'cancelada':
            serializer = self.get_serializer(instance, data={'status': 'cancelada'}, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()

@swagger_auto_schema(
    method='get',
    manual_parameters=[
        openapi.Parameter(
            'professor',
            openapi.IN_QUERY,
            description='ID do professor',
            type=openapi.TYPE_INTEGER,
            required=True,
        ),
        openapi.Parameter(
            'data',
            openapi.IN_QUERY,
            description='Data da consulta (AAAA-MM-DD)',
            type=openapi.TYPE_STRING,
            required=True,
        ),
        openapi.Parameter(
            'tipo',
            openapi.IN_QUERY,
            description='Tipo de aula: regular ou experimental',
            type=openapi.TYPE_STRING,
            required=False,
            default='regular',
        ),
        openapi.Parameter(
            'aluno',
            openapi.IN_QUERY,
            description='ID do aluno para verificar conflitos',
            type=openapi.TYPE_INTEGER,
            required=False,
        ),
    ],
)
@api_view(['GET'])
@permission_classes([Operador])
def disponibilidade_professor(request):
    validar_ids(request.query_params)
    remarcacao = request.query_params.get('remarcacao')
    if remarcacao and request.professor_id:
        return Response({'erro': 'Remarcação restrita à gestão.'}, status=403)
    if request.professor_id and (request.query_params.get('professor') != str(request.professor_id)
                                 or request.query_params.get('aluno') or request.query_params.get('turma')):
        return Response({'erro': 'Consulte apenas sua própria disponibilidade.'}, status=403)
    professor_id = request.query_params.get('professor')
    data_texto = request.query_params.get('data')
    tipo = request.query_params.get('tipo', 'regular')
    aluno_id = request.query_params.get('aluno')
    turma_id = request.query_params.get('turma')

    if aluno_id and turma_id:
        return Response({'erro': 'Informe aluno ou turma, não ambos.'}, status=400)

    if not professor_id or not data_texto:
        return Response(
            {'erro': 'Informe professor e data (AAAA-MM-DD).'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if tipo not in ('regular', 'experimental'):
        return Response(
            {'erro': 'Tipo deve ser regular ou experimental.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data_aula = drf_serializers.DateField().run_validation(data_texto)
    try:
        professor = Professor.objects.get(
            pk=professor_id,
            ativo=True,
        )
    except (Professor.DoesNotExist, ValueError, TypeError):
        return Response(
            {'erro': 'Professor não encontrado ou inativo.'},
            status=status.HTTP_404_NOT_FOUND,
        )

    if aluno_id:
        try:
            aluno = Aluno.objects.get(pk=aluno_id, ativo=True)
        except (Aluno.DoesNotExist, ValueError, TypeError):
            return Response(
                {'erro': 'Aluno não encontrado ou inativo.'},
                status=status.HTTP_404_NOT_FOUND,
            )
    else:
        aluno = None

    turma = get_object_or_404(Turma, pk=turma_id, ativo=True) if turma_id else None
    if turma and turma.horario.professor_id != professor.pk:
        raise ValidationError('Professor não corresponde à turma.')
    curso = (aluno or turma).curso if aluno or turma else None
    curso_id = request.query_params.get('curso')
    if curso_id:
        curso = get_object_or_404(Curso, pk=curso_id)
    atual = None
    if remarcacao:
        atual = get_object_or_404(Aula, pk=remarcacao, status='agendada', professor=professor)
        aluno, turma, curso, tipo = atual.aluno, atual.turma, atual.curso, atual.tipo
    try:
        participantes = academico.validar_vinculo(professor, curso, aluno, turma, atual) if curso else set()
    except ValidationError:
        return Response([])
    dias = academico.DIAS
    dia_semana = dias[data_aula.weekday()] if data_aula.weekday() < 6 else None

    if dia_semana is None:
        return Response([])

    duracao = timedelta(minutes=30 if tipo == 'experimental' else 60)

    horarios = HorarioProfessor.objects.filter(
        professor=professor,
        dia_semana=dia_semana,
        ativo=True,
    )

    candidatos = {
        horario.horario: horario
        for horario in horarios
    }

    extras = ExcecaoDisponibilidade.objects.filter(
        professor=professor,
        data=data_aula,
        tipo='extra',
    )

    for extra in extras:
        inicio_dt = datetime.combine(
            data_aula, extra.hora_inicio
        )
        limite_dt = datetime.combine(
            data_aula, extra.hora_fim
        )

        passo = timedelta(minutes=30 if tipo == 'experimental' else 60)
        candidato_dt = inicio_dt

        while candidato_dt + duracao <= limite_dt:
            candidatos.setdefault(candidato_dt.time(), None)
            candidato_dt += passo

    resultado = []
    for hora_inicio, horario in sorted(candidatos.items()):
        horario_id = horario.pk if horario else None
        if turma and not atual and horario_id != turma.horario_id:
            continue
        try:
            hora_fim = academico.validar_intervalo(professor, data_aula, hora_inicio, tipo,
                                                   horario, participantes, atual.pk if atual else None)
        except ValidationError:
            continue
        resultado.append({
            'data': data_aula.isoformat(),
            'hora_inicio': hora_inicio.strftime('%H:%M'),
            'hora_fim': hora_fim.strftime('%H:%M'),
            'tipo': tipo,
            'horario': horario_id,
            'extraordinario': horario_id is None,
        })

    return Response(resultado)


class RecorrenciaAulaViewSet(AgendaViewSet):
    serializer_class = RecorrenciaAulaSerializer

    def perform_destroy(self, instance):
        if instance.aulas.exists():
            raise ValidationError('A recorrência tem histórico. Encerre-a desativando o cadastro.')
        super().perform_destroy(instance)

    def get_queryset(self):
        queryset = RecorrenciaAula.objects.select_related(
            'aluno', 'aluno__curso', 'turma', 'turma__curso', 'horario', 'horario__professor'
        ).all()
        aluno_id = self.request.query_params.get('aluno')
        professor_id = self.request.query_params.get('professor')
        ativo = self.request.query_params.get('ativo')

        if aluno_id:
            queryset = queryset.filter(Q(aluno_id=aluno_id) | Q(turma__alunos__id=aluno_id)).distinct()
        turma_id = self.request.query_params.get('turma')
        if turma_id:
            queryset = queryset.filter(turma_id=turma_id)
        if professor_id:
            queryset = queryset.filter(horario__professor_id=professor_id)
        if ativo in ('true', 'false'):
            queryset = queryset.filter(ativo=(ativo == 'true'))
        return queryset


@api_view(['GET'])
def previa_recorrencias_api(request):
    return Response(gerar_aulas_recorrentes(request.query_params.get('mes'), previa=True))


@api_view(['POST'])
def gerar_aulas_recorrentes_api(request):
    mes = request.data.get('mes')
    if not mes:
        return Response(
            {'mes': 'Informe o mês no formato AAAA-MM.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    resultado = gerar_aulas_recorrentes(mes)
    if resultado['conflitos']:
        return Response(resultado, status=400)
    return Response(resultado, status=status.HTTP_201_CREATED)
