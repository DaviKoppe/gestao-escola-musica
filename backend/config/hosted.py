from django.conf import settings
from django.http import FileResponse
from django.urls import include, path
from django.views.decorators.http import require_safe


@require_safe
def frontend(request):
    return FileResponse((settings.WHITENOISE_ROOT / "index.html").open("rb"), content_type="text/html")


# Rotas exatas de App.jsx. /aulas/ e /turmas/ com barra final pertencem ao DRF.
urlpatterns = [path(rota, frontend) for rota in (
    "", "login", "senha", "contas", "disponibilidade", "inicio", "agenda", "dashboard",
    "mensalidades", "alunos", "cursos", "professores", "turmas", "recorrencias", "aulas",
)]
urlpatterns.append(path("", include("config.urls")))
