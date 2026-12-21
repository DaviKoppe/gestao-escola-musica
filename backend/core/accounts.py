from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.debug import sensitive_variables
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .access import (
    ADMIN, SECRETARIA, DOCENTE, GRUPOS, PERFIS, Administrador, ContaPropria,
    acesso, grupo_operacional, perfil_de, pode_entrar,
)
from .models import ContaProfessor, Professor


def contas_operacionais():
    return User.objects.filter(
        is_staff=False, is_superuser=False, groups__name__in=GRUPOS.values()
    ).order_by('username')


def existe_admin_ativo(excluir=None):
    candidatos = contas_operacionais().filter(is_active=True, groups__name=GRUPOS[ADMIN])
    if excluir:
        candidatos = candidatos.exclude(pk=excluir)
    return any(u.has_usable_password() and perfil_de(u) == ADMIN for u in candidatos)


def dados_conta(user):
    return {
        'id': user.pk, 'username': user.username, 'nome': user.first_name,
        'ativo': user.is_active, 'perfil': grupo_operacional(user),
        'professor': getattr(getattr(user, 'vinculo_professor', None), 'professor_id', None),
    }


def dados_sessao(user):
    conta = dados_conta(user)
    if conta['perfil'] == DOCENTE:
        permissoes = ['agenda_propria', 'frequencia_propria']
    elif conta['perfil'] in (ADMIN, SECRETARIA):
        permissoes = ['dashboard', 'academico', 'financeiro']
        if conta['perfil'] == ADMIN:
            permissoes.extend(['contas', 'configurar_financeiro'])
    else:
        raise PermissionDenied()
    return {**conta, 'permissoes': permissoes}


def validar_senha(senha, user):
    try:
        validate_password(senha, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({'senha': exc.messages})


class SenhaSerializer(serializers.Serializer):
    senha = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class AlterarSenhaSerializer(SenhaSerializer):
    senha_atual = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)


class LoginSerializer(SenhaSerializer):
    username = serializers.CharField(max_length=150)


class ContaSerializer(serializers.ModelSerializer):
    nome = serializers.CharField(source='first_name', max_length=150, required=False, allow_blank=True)
    ativo = serializers.BooleanField(source='is_active', required=False)
    perfil = serializers.ChoiceField(choices=PERFIS)
    professor = serializers.PrimaryKeyRelatedField(queryset=Professor.objects.all(), required=False, allow_null=True)
    senha = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)

    class Meta:
        model = User
        fields = ('username', 'nome', 'ativo', 'perfil', 'professor', 'senha')

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError('Campo de conta não permitido.')
        user = self.instance or User()
        anterior = getattr(getattr(user, 'vinculo_professor', None), 'professor', None)
        perfil = attrs.get('perfil') or grupo_operacional(user)
        professor = attrs.get('professor', anterior if perfil == DOCENTE else None)
        if perfil == DOCENTE:
            if not professor or (not professor.ativo and attrs.get('is_active', user.is_active)):
                raise serializers.ValidationError({'professor': 'Selecione um professor ativo.'})
            if ContaProfessor.objects.filter(professor=professor).exclude(usuario_id=user.pk).exists():
                raise serializers.ValidationError({'professor': 'Professor já vinculado a outra conta.'})
        elif professor:
            raise serializers.ValidationError({'professor': 'Vínculo exclusivo do perfil professor.'})
        if self.instance:
            if 'senha' in attrs:
                raise serializers.ValidationError({'senha': 'Use a redefinição de senha.'})
            if perfil_de(user) == ADMIN and (perfil != ADMIN or not attrs.get('is_active', True)):
                if not existe_admin_ativo(excluir=user.pk):
                    raise serializers.ValidationError('Preserve ao menos um administrador ativo.')
        else:
            validar_senha(attrs['senha'], User(username=attrs['username'], first_name=attrs.get('first_name', '')))
        return {**attrs, 'perfil': perfil, 'professor': professor}

    def gravar(self):
        dados = self.validated_data.copy()
        perfil = dados.pop('perfil')
        professor = dados.pop('professor')
        if self.instance:
            user = self.instance
            for campo, valor in dados.items():
                setattr(user, campo, valor)
            user.save()
        else:
            user = User.objects.create_user(password=dados.pop('senha'), **dados)
        user.groups.set([Group.objects.get(name=GRUPOS[perfil])])
        if professor:
            ContaProfessor.objects.update_or_create(usuario=user, defaults={'professor': professor})
        else:
            ContaProfessor.objects.filter(usuario=user).delete()
        return User.objects.get(pk=user.pk)


@api_view(['GET'])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    return Response(status=204)


@api_view(['POST'])
@permission_classes([AllowAny])
@csrf_protect
@sensitive_variables()
def entrar(request):
    entrada = LoginSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    dados = entrada.validated_data
    if not pode_entrar(request, dados['username']):
        return Response({'detail': 'Muitas tentativas. Aguarde cinco minutos.'}, status=429)
    user = authenticate(request, username=dados['username'], password=dados['senha'])
    if not user or not acesso(user)[0]:
        return Response({'detail': 'Usuário ou senha inválidos.'}, status=401)
    login(request, user)
    return Response(dados_sessao(user))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sair(request):
    logout(request)
    return Response(status=204)


@api_view(['GET'])
@permission_classes([ContaPropria])
def sessao(request):
    return Response(dados_sessao(request.user))


@api_view(['POST'])
@permission_classes([ContaPropria])
@transaction.atomic
@sensitive_variables()
def alterar_senha(request):
    entrada = AlterarSenhaSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    dados = entrada.validated_data
    user = User.objects.select_for_update().get(pk=request.user.pk)
    if not user.check_password(dados['senha_atual']):
        raise serializers.ValidationError({'senha_atual': 'Senha atual incorreta.'})
    validar_senha(dados['senha'], user)
    user.set_password(dados['senha'])
    user.save(update_fields=['password'])
    update_session_auth_hash(request, user)
    return Response(status=204)


def bloquear_gestao(request):
    # Serializa alterações de contas, inclusive duas remoções do último administrador.
    Group.objects.select_for_update().get(name=GRUPOS[ADMIN])
    if perfil_de(User.objects.get(pk=request.user.pk)) != ADMIN:
        raise PermissionDenied()


@api_view(['GET', 'POST'])
@permission_classes([Administrador])
@transaction.atomic
@sensitive_variables()
def contas(request):
    if request.method == 'GET':
        return Response([dados_conta(u) for u in contas_operacionais().select_related('vinculo_professor')])
    bloquear_gestao(request)
    entrada = ContaSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    return Response(dados_conta(entrada.gravar()), status=201)


@api_view(['GET', 'PATCH'])
@permission_classes([Administrador])
@transaction.atomic
def detalhe_conta(request, pk):
    if request.method == 'GET':
        return Response(dados_conta(get_object_or_404(contas_operacionais(), pk=pk)))
    bloquear_gestao(request)
    user = get_object_or_404(contas_operacionais().select_for_update(of=('self',)), pk=pk)
    entrada = ContaSerializer(user, data=request.data, partial=True)
    entrada.is_valid(raise_exception=True)
    return Response(dados_conta(entrada.gravar()))


@api_view(['POST'])
@permission_classes([Administrador])
@transaction.atomic
@sensitive_variables()
def redefinir_senha(request, pk):
    bloquear_gestao(request)
    user = get_object_or_404(contas_operacionais().select_for_update(of=('self',)), pk=pk)
    entrada = SenhaSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    senha = entrada.validated_data['senha']
    validar_senha(senha, user)
    user.set_password(senha)
    user.save(update_fields=['password'])
    return Response(status=204)
