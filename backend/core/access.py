from datetime import timedelta

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import salted_hmac
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import ContaProfessor, LimiteLogin

ADMIN = 'administrador'
SECRETARIA = 'secretaria'
DOCENTE = 'professor'
PERFIS = (ADMIN, SECRETARIA, DOCENTE)
GRUPOS = {perfil: 'aideal:' + perfil for perfil in PERFIS}


def perfil_de(user):
    if not user.is_authenticated or not user.is_active or user.is_staff or user.is_superuser:
        return None
    return grupo_operacional(user)


def grupo_operacional(user):
    grupos = list(user.groups.filter(name__in=GRUPOS.values()).values_list('name', flat=True))
    if len(grupos) != 1:
        return None
    return grupos[0].split(':')[1]


def acesso(user):
    perfil = perfil_de(user)
    professor_id = None
    if perfil == DOCENTE:
        professor_id = ContaProfessor.objects.filter(
            usuario=user, professor__ativo=True
        ).values_list('professor_id', flat=True).first()
        if not professor_id:
            return None, None
    return perfil, professor_id


class Sessao(SessionAuthentication):
    def authenticate_header(self, request):
        return 'Session'


class Operador(BasePermission):
    perfis = PERFIS
    metodos_professor = SAFE_METHODS

    def has_permission(self, request, view):
        request.perfil, request.professor_id = acesso(request.user)
        return request.perfil in self.perfis and (
            request.perfil != DOCENTE or request.method in self.metodos_professor
        )


class Gestao(Operador):
    perfis = (ADMIN, SECRETARIA)


class Administrador(Operador):
    perfis = (ADMIN,)


class Configuracao(Gestao):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method in SAFE_METHODS or request.perfil == ADMIN
        )


class Disponibilidade(Operador):
    metodos_professor = (*SAFE_METHODS, 'POST', 'PUT', 'PATCH', 'DELETE')


class Frequencia(Operador):
    metodos_professor = (*SAFE_METHODS, 'PATCH')


class ContaPropria(Operador):
    metodos_professor = (*SAFE_METHODS, 'POST')


def permitir_tentativa(tipo, valor, limite):
    # Contador compartilhado entre processos. Nunca persiste nomes ou IPs em claro.
    chave = salted_hmac(tipo, valor, algorithm='sha256').hexdigest()
    agora = timezone.now()
    with transaction.atomic():
        registro, _ = LimiteLogin.objects.select_for_update().get_or_create(
            chave=chave, defaults={'expira': agora + timedelta(minutes=5)}
        )
        if registro.expira <= agora:
            registro.expira = agora + timedelta(minutes=5)
            registro.tentativas = 0
        if registro.tentativas >= limite:
            return False
        registro.tentativas += 1
        registro.save()
    return True


def pode_entrar(request, username):
    LimiteLogin.objects.filter(expira__lte=timezone.now()).delete()
    return permitir_tentativa('ip', request.META.get('REMOTE_ADDR', ''), 60) and (
        permitir_tentativa('usuario', username.strip().casefold(), 8)
    )


class AccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        add_never_cache_headers(response)
        return response

    def process_view(self, request, view, args, kwargs):
        match = request.resolver_match
        if match.namespace == 'admin':
            if request.user.is_authenticated and not request.user.is_superuser:
                return JsonResponse({'detail': 'Acesso técnico restrito.'}, status=403)
            if match.url_name == 'login' and request.method == 'POST':
                if not pode_entrar(request, request.POST.get('username', '')):
                    return JsonResponse({'detail': 'Tente novamente em cinco minutos.'}, status=429)
