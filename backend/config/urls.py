from core import accounts
from core.views import (
    AuditoriaPagamentoViewSet,
    AulaViewSet,
    ExcecaoDisponibilidadeViewSet,
    FrequenciaAulaViewSet,
    HorarioProfessorViewSet,
    PagamentoViewSet,
    RecorrenciaAulaViewSet,
    TurmaViewSet,
    configuracao_financeira_api,
    dashboard_api,
    detalhe_mensalidade_api,
    detalhe_multa_api,
    disponibilidade_professor,
    editar_aluno,
    editar_professor,
    efetivar_aluno_api,
    gerar_aulas_recorrentes_api,
    gerar_mensalidades_api,
    lista_cursos,
    lista_dados,
    lista_mensalidades,
    lista_professores,
    multas_mensalidade_api,
    previa_mensalidades_api,
    previa_recorrencias_api,
    registrar_pagamento_api,
    remover_juros_api,
)
from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import HttpResponse
from django.urls import path
from django.views.decorators.http import require_safe
from rest_framework.routers import DefaultRouter

router = DefaultRouter()
router.register('api/auditoria-pagamentos', AuditoriaPagamentoViewSet, basename='auditoria-pagamento')
router.register('api/pagamentos', PagamentoViewSet, basename='pagamento')
router.register('turmas', TurmaViewSet, basename='turma')
router.register('frequencias-aulas', FrequenciaAulaViewSet, basename='frequencia-aula')

router.register(
    "aulas",
    AulaViewSet,
    basename="aula",
)

router.register(
    "horarios-professores",
    HorarioProfessorViewSet,
    basename="horario-professor",
)

router.register(
    "recorrencias-aulas",
    RecorrenciaAulaViewSet,
    basename="recorrencia-aula",
)

router.register(
    "excecoes-disponibilidade",
    ExcecaoDisponibilidadeViewSet,
    basename="excecao-disponibilidade",
)


@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse(status=503)
    return HttpResponse(status=204)


urlpatterns = [
    path("healthz", health),
    path("admin/", admin.site.urls),

    path("api/auth/csrf/", accounts.csrf, name="csrf"),
    path("api/auth/login/", accounts.entrar, name="login"),
    path("api/auth/logout/", accounts.sair, name="logout"),
    path("api/auth/me/", accounts.sessao, name="sessao"),
    path("api/auth/alterar-senha/", accounts.alterar_senha, name="alterar-senha"),
    path("api/contas/", accounts.contas, name="contas"),
    path("api/contas/<int:pk>/", accounts.detalhe_conta, name="detalhe-conta"),
    path("api/contas/<int:pk>/redefinir-senha/", accounts.redefinir_senha, name="redefinir-senha"),

    path("api/alunos/<int:id>/efetivar/", efetivar_aluno_api, name="efetivar-aluno"),
    path("api/mensalidades/previa/", previa_mensalidades_api, name="previa-mensalidades"),
    path("api/alunos/", lista_dados, name="lista_dados"),
    path("api/alunos/<int:id>/", editar_aluno, name="editar_aluno"),
    path("api/cursos/", lista_cursos, name="lista_cursos"),
    path("api/financeiro/configuracao/", configuracao_financeira_api, name="configuracao-financeira"),
    path("api/mensalidades/", lista_mensalidades, name="lista_mensalidades"),
    path("api/mensalidades/gerar/", gerar_mensalidades_api, name="gerar-mensalidades"),
    path("api/mensalidades/<int:mensalidade_id>/", detalhe_mensalidade_api, name="detalhe-mensalidade"),
    path("api/mensalidades/<int:mensalidade_id>/remover-juros/", remover_juros_api, name="remover-juros"),
    path("api/mensalidades/<int:mensalidade_id>/multas/", multas_mensalidade_api, name="multas-mensalidade"),
    path("api/mensalidades/<int:mensalidade_id>/multas/<int:multa_id>/", detalhe_multa_api, name="detalhe-multa"),
    path(
        "api/mensalidades/<int:mensalidade_id>/pagar/",
        registrar_pagamento_api,
        name="registrar_pagamento_api",
    ),
    path("api/professores/", lista_professores, name="lista_professores"),
    path("api/professores/<int:id>/", editar_professor, name="editar_professor"),
    path("api/dashboard/", dashboard_api, name="dashboard_api"),
    path("api/aulas/previa-recorrencias/", previa_recorrencias_api, name="previa-recorrencias"),
    path(
        "api/aulas/gerar-recorrencias/",
        gerar_aulas_recorrentes_api,
        name="gerar-aulas-recorrentes",
    ),
    path(
        "api/disponibilidade-professor/",
        disponibilidade_professor,
        name="disponibilidade-professor",
    ),
]

urlpatterns += router.urls
