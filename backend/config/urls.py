from django.contrib import admin
from django.urls import path, re_path

from core.views import (
    dashboard, registrar_pagamento_api, lista_mensalidades, editar_aluno, lista_cursos, efetivar_aluno, historico_aluno,
    registrar_pagamento, lista_dados, lista_professores, editar_professor, dashboard_api, AulaViewSet,
    HorarioProfessorViewSet, ExcecaoDisponibilidadeViewSet, disponibilidade_professor,
    RecorrenciaAulaViewSet, gerar_aulas_recorrentes_api, TurmaViewSet, FrequenciaAulaViewSet,
    configuracao_financeira_api, gerar_mensalidades_api, detalhe_mensalidade_api,
    remover_juros_api, multas_mensalidade_api, detalhe_multa_api, PagamentoViewSet,
)

from rest_framework import permissions
from rest_framework.routers import DefaultRouter
from drf_yasg.views import get_schema_view
from drf_yasg import openapi


schema_view = get_schema_view(
    openapi.Info(
        title="Título da API",
        default_version="v1",
        description="Documentação da API do projeto",
    ),
    public=True,
    permission_classes=(permissions.AllowAny,),
)

router = DefaultRouter()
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

urlpatterns = [
    path("admin/", admin.site.urls),

    path("dashboard/", dashboard, name="dashboard"),
    path("pagar/<int:mensalidade_id>/", registrar_pagamento, name="registrar_pagamento"),
    path("aluno/<int:aluno_id>/historico/", historico_aluno, name="historico_aluno"),
    path("aluno/<int:aluno_id>/efetivar/", efetivar_aluno, name="efetivar_aluno"),

    re_path(
        r"^swagger(?P<format>\.json|\.yaml)$",
        schema_view.without_ui(cache_timeout=0),
        name="schema-json",
    ),
    re_path(
        r"^swagger/$",
        schema_view.with_ui("swagger", cache_timeout=0),
        name="schema-swagger-ui",
    ),
    re_path(
        r"^redoc/$",
        schema_view.with_ui("redoc", cache_timeout=0),
        name="schema-redoc",
    ),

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
