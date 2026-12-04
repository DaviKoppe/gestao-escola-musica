from django.shortcuts import render
from django.shortcuts import redirect, get_object_or_404
from datetime import date, timedelta, datetime
from decimal import Decimal
from django.utils.dateparse import parse_date
from .models import Aluno, Mensalidade, Pagamento, Professor, Curso
from django.db.models import Sum, Count, Q
import json
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import status, viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework import serializers as drf_serializers
from rest_framework.exceptions import ValidationError
from .services import gerar_aulas_recorrentes, gerar_mensalidades, criar_mensalidade
from django.db import transaction, models
from django.core.exceptions import ValidationError as DjangoValidationError
from .serializers import AlunoSerializer, CursoSerializer, MensalidadeSerializer, PagamentoSerializer, ProfessorSerializer
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from .models import (
    Aula,
    HorarioProfessor,
    ExcecaoDisponibilidade,
    RecorrenciaAula,
    Turma,
    FrequenciaAula,
    ConfiguracaoFinanceira,
    MultaMensalidade,
)
from .serializers import (
    AulaSerializer,
    HorarioProfessorSerializer,
    ExcecaoDisponibilidadeSerializer,
    RecorrenciaAulaSerializer,
    TurmaSerializer,
    FrequenciaAulaSerializer,
    ConfiguracaoFinanceiraSerializer,
    MultaMensalidadeSerializer,
)


def dashboard(request):
    hoje = date.today()
    mes_ref = request.GET.get('mes') or hoje.strftime("%Y-%m")

    mensalidades = Mensalidade.objects.filter(mes_referencia=mes_ref)
    alunos_experimentais = Aluno.objects.filter(
        experimental=True,
        ativo=True
    )
    registros = list(_mensalidades().filter(mes_referencia=mes_ref))
    _atualizar_statuses(registros)
    resumos = [m.resumo_financeiro() for m in registros]
    total_recebido = sum(r['valor_pago'] for r in resumos)
    total_pendente = sum(r['saldo_pendente'] for r in resumos if r['status'] == 'pendente')
    total_atrasado = sum(r['saldo_pendente'] for r in resumos if r['status'] == 'atrasado')

    agrupados = {}
    for mensalidade, resumo in zip(registros, resumos):
        if resumo['status'] == 'atrasado':
            item = agrupados.setdefault(mensalidade.aluno_id, {
                'aluno': mensalidade.aluno_id, 'aluno__nome': mensalidade.aluno.nome, 'total': 0,
            })
            item['total'] += resumo['saldo_pendente']
    inadimplentes = list(agrupados.values())
    
    mensalidades_atrasadas = mensalidades_atrasadas = mensalidades.filter(status='atrasado')
    
    qtd_inadimplentes = mensalidades.filter(status='atrasado') \
        .values('aluno') \
        .distinct() \
        .count()
    
    dados_grafico = (
        Pagamento.objects
        .filter(data_pagamento__lte=hoje)
        .values('mensalidade__mes_referencia')
        .annotate(total=Sum('valor_pago'))
        .order_by('mensalidade__mes_referencia')
    )

    context = {
        'total_recebido': total_recebido,
        'total_pendente': total_pendente,
        'total_atrasado': total_atrasado,
        'quantidade': mensalidades.count(),
        'inadimplentes': inadimplentes,
        'qtd_inadimplentes': qtd_inadimplentes,
        'mes_ref': mes_ref,
        'grafico_labels': json.dumps([d['mensalidade__mes_referencia'] for d in dados_grafico]),
        'grafico_valores': json.dumps([float(d['total']) for d in dados_grafico]),
        'mensalidades_atrasadas': mensalidades_atrasadas,
        'alunos_experimentais': alunos_experimentais,
    }

    return render(request, 'dashboard.html', context)


def dashboard_api(request):
    hoje = date.today()
    mes_ref = request.GET.get('mes') or hoje.strftime("%Y-%m")

    ano, mes = map(int, mes_ref.split("-"))

    if mes == 1:
        mes_anterior = f"{ano - 1}-12"
    else:
        mes_anterior = f"{ano}-{mes - 1:02d}"

    mensalidades = Mensalidade.objects.filter(
        mes_referencia=mes_ref
    )

    registros = list(_mensalidades().filter(mes_referencia=mes_ref))
    _atualizar_statuses(registros)
    resumos = [m.resumo_financeiro() for m in registros]
    total_recebido = sum(r['valor_pago'] for r in resumos)

    recebido_mes_anterior = sum(
        m.resumo_financeiro()['valor_pago']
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

    quantidade_mensalidades = mensalidades.count()
    quantidade_pagas = mensalidades.filter(status='pago').count()
    quantidade_pendentes = mensalidades.filter(status='pendente').count()
    quantidade_atrasadas = mensalidades.filter(status='atrasado').count()

    qtd_inadimplentes = mensalidades.filter(
        status='atrasado'
    ).values('aluno').distinct().count()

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

        "receitas": {
            "recebido": float(total_recebido),
            "recebido_aplicado": float(recebido_aplicado),
            "excedente": float(total_excedente),
            "pendente": float(total_pendente),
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

@transaction.atomic
def registrar_pagamento(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), id=mensalidade_id)

    if request.method == 'POST':
        forma = request.POST.get('forma_pagamento')
        nota = request.POST.get('numero_nota')

        saldo = mensalidade.resumo_financeiro()['saldo_pendente']
        if saldo > 0:
            serializer = PagamentoSerializer(data={
                'mensalidade': mensalidade.pk, 'valor_pago': saldo,
                'data_pagamento': date.today(), 'forma_pagamento': forma, 'numero_nota': nota,
            })
            if not serializer.is_valid():
                return JsonResponse(serializer.errors, status=400)
            serializer.save()

        return redirect('dashboard')

    return render(request, 'registrar_pagamento.html', {
        'mensalidade': mensalidade
    })

def historico_aluno(request, aluno_id):
    aluno = get_object_or_404(Aluno, id=aluno_id)

    pagamentos = Pagamento.objects.filter(
        mensalidade__aluno=aluno
    ).select_related('mensalidade').order_by('-data_pagamento', '-pk')

    return render(request, 'historico_aluno.html',{
        'aluno': aluno,
        'pagamentos': pagamentos
    })

@transaction.atomic
def efetivar_aluno(request, aluno_id):
    aluno = get_object_or_404(Aluno.objects.select_for_update(), id=aluno_id)
    if aluno.experimental:
        aluno.experimental = False
        aluno.save(update_fields=['experimental'])
        try:
            criar_mensalidade(aluno, date.today().replace(day=1))
        except DjangoValidationError as exc:
            transaction.set_rollback(True)
            return JsonResponse({'erro': exc.messages}, status=400)
    return redirect('dashboard')


@api_view(['GET', 'POST'])
def lista_dados(request):

    if request.method == 'GET':
        dados = Aluno.objects.filter(ativo=True)
        serializer = AlunoSerializer(dados, many=True)
        return Response(serializer.data)

    if request.method == 'POST':
        serializer = AlunoSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)

@api_view(['PATCH', 'DELETE'])
def editar_aluno(request, id):

    try:
        aluno = Aluno.objects.get(id=id)
    except Aluno.DoesNotExist:
        return Response(
            {"erro": "Aluno não encontrado."},
            status=404
        )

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
def lista_cursos(request):
    if request.method == 'GET':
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
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)


@swagger_auto_schema(
    methods=['post'],
    request_body=ProfessorSerializer,
)
@api_view(['GET', 'POST'])
def lista_professores(request):

    if request.method == 'GET':
        dados = Professor.objects.all()
        serializer = ProfessorSerializer(dados, many=True)
        return Response(serializer.data)

    if request.method == 'POST':
        serializer = ProfessorSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

        return Response(serializer.errors, status=400)

@api_view(['PATCH', 'DELETE'])
def editar_professor(request, id):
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


def _atualizar_statuses(mensalidades):
    # Não sobrescreve o status calculado por uma operação concorrente
    # usando pagamentos antigos carregados antes do bloqueio.
    for mensalidade in mensalidades:
        status_calculado = mensalidade.resumo_financeiro()['status']
        if status_calculado != mensalidade.status:
            with transaction.atomic():
                atual = Mensalidade.objects.select_for_update().get(pk=mensalidade.pk)
                atual.recalcular_status()
                mensalidade.status = atual.status


@api_view(['GET', 'PATCH'])
def configuracao_financeira_api(request):
    config = ConfiguracaoFinanceira.atual()
    serializer = ConfiguracaoFinanceiraSerializer(config)
    if request.method == 'PATCH':
        serializer = ConfiguracaoFinanceiraSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    return Response(serializer.data)


@api_view(['POST'])
def gerar_mensalidades_api(request):
    try:
        resultado = gerar_mensalidades(request.data.get('mes'))
    except DjangoValidationError as exc:
        raise ValidationError({'erro': exc.messages})
    return Response(resultado, status=201)


@api_view(['GET'])
def lista_mensalidades(request):
    dados = _mensalidades().all()
    mes = request.query_params.get('mes')
    aluno = request.query_params.get('aluno')
    if mes:
        dados = dados.filter(mes_referencia=mes)
    if aluno:
        dados = dados.filter(aluno_id=aluno)
    dados = list(dados.order_by('-mes_referencia', 'aluno__nome', 'pk'))
    _atualizar_statuses(dados)
    return Response(MensalidadeSerializer(dados, many=True).data)


@api_view(['GET', 'PATCH'])
@transaction.atomic
def detalhe_mensalidade_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    if request.method == 'PATCH':
        serializer = MensalidadeSerializer(mensalidade, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if 'juros_percentual' in serializer.validated_data or 'juros_tipo' in serializer.validated_data:
            serializer.save(juros_removidos=False)
        else:
            serializer.save()
    mensalidade.recalcular_status()
    return Response(MensalidadeSerializer(mensalidade).data)


@api_view(['POST'])
@transaction.atomic
def remover_juros_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    if not mensalidade.resumo_financeiro()['pode_remover_juros']:
        raise ValidationError({'erro': 'Só é possível remover juros de mensalidade atrasada sem isenção anterior.'})
    mensalidade.juros_removidos = True
    mensalidade.save(update_fields=['juros_removidos'])
    mensalidade.recalcular_status()
    return Response(MensalidadeSerializer(mensalidade).data)


@api_view(['GET', 'POST'])
@transaction.atomic
def multas_mensalidade_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    if request.method == 'POST':
        serializer = MultaMensalidadeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(mensalidade=mensalidade)
        mensalidade.recalcular_status()
        return Response(serializer.data, status=201)
    return Response(MultaMensalidadeSerializer(mensalidade.multas.all(), many=True).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@transaction.atomic
def detalhe_multa_api(request, mensalidade_id, multa_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), pk=mensalidade_id)
    multa = get_object_or_404(mensalidade.multas, pk=multa_id)
    if request.method == 'DELETE':
        multa.delete()
        mensalidade.recalcular_status()
        return Response(status=204)
    if request.method == 'PATCH':
        serializer = MultaMensalidadeSerializer(multa, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        mensalidade.recalcular_status()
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


@api_view(['POST'])
@transaction.atomic
def registrar_pagamento_api(request, mensalidade_id):
    mensalidade = get_object_or_404(Mensalidade.objects.select_for_update(), id=mensalidade_id)
    dados = request.data.copy()
    dados['mensalidade'] = mensalidade.pk
    if 'valor_pago' not in dados:
        # Compatibilidade com a tela antiga: sem valor, quita o saldo atual.
        if 'data_pagamento' in dados:
            data_pagamento = drf_serializers.DateField().run_validation(dados['data_pagamento'])
            if data_pagamento != date.today():
                raise ValidationError({'valor_pago': 'Informe o valor para registrar pagamento em outra data.'})
        saldo = mensalidade.resumo_financeiro()['saldo_pendente']
        if saldo <= 0:
            raise ValidationError({'erro': 'A mensalidade não possui saldo pendente.'})
        dados['valor_pago'] = saldo
    serializer = PagamentoSerializer(data=dados)
    serializer.is_valid(raise_exception=True)
    pagamento = serializer.save()
    return _resposta_pagamento(pagamento, status_http=201)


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

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pagamento = serializer.save()
        return _resposta_pagamento(pagamento, status_http=201)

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
        pagamento = serializer.save()
        return _resposta_pagamento(pagamento, anterior_id=anterior_id)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        pagamento = get_object_or_404(Pagamento.objects.select_for_update(), pk=kwargs['pk'])
        self.check_object_permissions(request, pagamento)
        pagamento.delete()
        return Response(status=204)


class HorarioProfessorViewSet(viewsets.ModelViewSet):
    serializer_class = HorarioProfessorSerializer

    def get_queryset(self):
        queryset = HorarioProfessor.objects.select_related(
            'professor'
        ).all()

        professor_id = self.request.query_params.get('professor')
        dia = self.request.query_params.get('dia_semana')

        if professor_id:
            queryset = queryset.filter(professor_id=professor_id)

        if dia:
            queryset = queryset.filter(dia_semana=dia)

        return queryset


class ExcecaoDisponibilidadeViewSet(viewsets.ModelViewSet):
    serializer_class = ExcecaoDisponibilidadeSerializer

    def get_queryset(self):
        queryset = ExcecaoDisponibilidade.objects.select_related(
            'professor'
        ).all()

        professor_id = self.request.query_params.get('professor')
        data = self.request.query_params.get('data')
        tipo = self.request.query_params.get('tipo')

        if professor_id:
            queryset = queryset.filter(professor_id=professor_id)

        if data:
            data_validada = parse_date(data)
            if not data_validada:
                return queryset.none()
            queryset = queryset.filter(data=data_validada)

        if tipo:
            queryset = queryset.filter(tipo=tipo)

        return queryset


class TurmaViewSet(viewsets.ModelViewSet):
    serializer_class = TurmaSerializer
    queryset = Turma.objects.select_related('curso', 'horario__professor').prefetch_related('alunos')

    def get_queryset(self):
        queryset = super().get_queryset()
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
        instance.ativo = False
        instance.save(update_fields=['ativo'])


class FrequenciaAulaViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = FrequenciaAulaSerializer
    queryset = FrequenciaAula.objects.select_related('aula', 'aluno')

    def get_queryset(self):
        queryset = super().get_queryset()
        for campo in ('aula', 'aluno'):
            valor = self.request.query_params.get(campo)
            if valor:
                queryset = queryset.filter(**{campo: valor})
        return queryset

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


class AulaViewSet(viewsets.ModelViewSet):
    serializer_class = AulaSerializer
    pagination_class = AulaPaginacao

    def get_queryset(self):
        queryset = Aula.objects.select_related(
            'aluno',
            'professor',
            'curso',
            'horario', 'turma',
        ).prefetch_related('frequencias__aluno').all()

        parametros = self.request.query_params
        professor_id = parametros.get('professor')
        aluno_id = parametros.get('aluno')
        data = parametros.get('data')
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

        if data:
            data_validada = parse_date(data)
            if not data_validada:
                raise ValidationError({
                    'data': 'Data inválida. Use o formato AAAA-MM-DD.'
                })
            queryset = queryset.filter(data=data_validada)

        if data_inicio:
            inicio_validado = parse_date(data_inicio)
            if not inicio_validado:
                raise ValidationError({
                    'data_inicio': 'Data inválida. Use o formato AAAA-MM-DD.'
                })
            queryset = queryset.filter(data__gte=inicio_validado)

        if data_fim:
            fim_validado = parse_date(data_fim)
            if not fim_validado:
                raise ValidationError({
                    'data_fim': 'Data inválida. Use o formato AAAA-MM-DD.'
                })
            queryset = queryset.filter(data__lte=fim_validado)

        if data_inicio and data_fim and inicio_validado > fim_validado:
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
        instance.status = 'cancelada'
        instance.save(update_fields=['status'])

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
def disponibilidade_professor(request):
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

    data_aula = parse_date(data_texto)
    if not data_aula:
        return Response(
            {'erro': 'Data inválida. Use AAAA-MM-DD.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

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

    turma = None
    participantes = [aluno.pk] if aluno else []
    if turma_id:
        turma = get_object_or_404(Turma, pk=turma_id, ativo=True)
        if turma.horario.professor_id != professor.pk:
            return Response({'erro': 'Professor não corresponde à turma.'}, status=400)
        participantes = list(turma.alunos.filter(ativo=True, curso=turma.curso).values_list('id', flat=True))
        if len(participantes) < 2:
            return Response([])

    dias = ['seg', 'ter', 'qua', 'qui', 'sex', 'sab']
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
        horario.horario: horario.id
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

    bloqueios = ExcecaoDisponibilidade.objects.filter(
        professor=professor,
        data=data_aula,
        tipo='bloqueio',
    )

    resultado = []

    for hora_inicio, horario_id in sorted(candidatos.items()):
        if turma and horario_id != turma.horario_id:
            continue
        inicio_dt = datetime.combine(
            data_aula, hora_inicio
        )
        fim_dt = inicio_dt + duracao

        if fim_dt.date() != data_aula:
            continue

        hora_fim = fim_dt.time()

        bloqueado = bloqueios.filter(
            hora_inicio__lt=hora_fim,
            hora_fim__gt=hora_inicio,
        ).exists()

        if bloqueado:
            continue

        conflitos = Aula.objects.filter(
            data=data_aula,
            status='agendada',
            hora_inicio__lt=hora_fim,
            hora_fim__gt=hora_inicio,
        )

        conflito_professor = conflitos.filter(
            professor=professor
        ).exists()

        conflito_aluno = (
            conflitos.filter(Q(aluno_id__in=participantes) | Q(frequencias__aluno_id__in=participantes)).exists()
            if participantes else False
        )

        if conflito_professor or conflito_aluno:
            continue

        if horario_id is None and not extras.filter(
                hora_inicio__lte=hora_inicio,
                hora_fim__gte=hora_fim,
        ).exists():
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


class RecorrenciaAulaViewSet(viewsets.ModelViewSet):
    serializer_class = RecorrenciaAulaSerializer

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


@api_view(['POST'])
def gerar_aulas_recorrentes_api(request):
    mes = request.data.get('mes')
    if not mes:
        return Response(
            {'mes': 'Informe o mês no formato AAAA-MM.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    resultado = gerar_aulas_recorrentes(mes)
    return Response(resultado, status=status.HTTP_201_CREATED)
