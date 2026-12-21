from datetime import date, time
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from .access import ADMIN, DOCENTE, GRUPOS, SECRETARIA
from .models import (
    Aluno, Aula, ConfiguracaoFinanceira, ContaProfessor, Curso, FrequenciaAula,
    HorarioProfessor, Mensalidade, Pagamento, Professor, Turma,
)

LOGIN = '/api/auth/login/'
ME = '/api/auth/me/'
LOGOUT = '/api/auth/logout/'
SENHA = '/api/auth/alterar-senha/'
CONTAS = '/api/contas/'
CONFIG = '/api/financeiro/configuracao/'


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AcessoTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.senha = token_urlsafe(24)
        cls.admin = cls.conta('direcao', ADMIN)
        cls.secretaria = cls.conta('recepcao', SECRETARIA)
        cls.docente = cls.conta('docente', DOCENTE)
        cls.proprio = cls.academico('Piano')
        cls.outro = cls.academico('Bateria')
        ContaProfessor.objects.create(usuario=cls.docente, professor=cls.proprio.professor)
        cls.frequencia = cls.proprio.frequencias.get()
        cls.aluno = cls.frequencia.aluno
        cls.mensalidade = Mensalidade.objects.get(aluno=cls.aluno)

    @classmethod
    def conta(cls, nome, perfil):
        user = User.objects.create_user(nome, password=cls.senha)
        user.groups.add(Group.objects.get(name=GRUPOS[perfil]))
        return user

    @classmethod
    def academico(cls, nome):
        professor = Professor.objects.create(nome=nome)
        curso = Curso.objects.create(nome=nome)
        professor.cursos.add(curso)
        horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario=time(9))
        turma = Turma.objects.create(nome=nome, curso=curso, horario=horario)
        aluno = Aluno.objects.create(nome=nome, curso=curso, data_nascimento=date(2000, 1, 1),
                                     telefone='123', endereco='Rua', dia_vencimento=10)
        turma.alunos.add(aluno)
        aula = Aula.objects.create(turma=turma, horario=horario, professor=professor,
                                   curso=curso, data=date(2026, 11, 2), hora_inicio=time(9))
        FrequenciaAula.objects.create(aula=aula, aluno=aluno)
        return aula

    def login(self, user, senha=None):
        return self.client.post(LOGIN, {'username': user.username, 'senha': senha or self.senha}, format='json')

    def test_login_sessao_logout(self):
        resposta = self.login(self.docente)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data['perfil'], DOCENTE)
        self.assertIn('agenda_propria', resposta.data['permissoes'])
        self.assertEqual(self.client.get(ME).data, resposta.data)
        self.assertEqual(self.client.post(LOGOUT).status_code, 204)
        self.assertEqual(self.client.get(ME).status_code, 401)

    def test_login_invalido_inativo_ou_sem_grupo(self):
        self.assertEqual(self.login(self.admin, token_urlsafe()).status_code, 401)
        self.secretaria.is_active = False
        self.secretaria.save()
        self.assertEqual(self.login(self.secretaria).status_code, 401)
        self.admin.groups.clear()
        self.assertEqual(self.login(self.admin).status_code, 401)

    def test_limite_de_login(self):
        for _ in range(8):
            self.assertEqual(self.login(self.admin, token_urlsafe()).status_code, 401)
        self.assertEqual(self.login(self.admin).status_code, 429)

    def test_csrf_e_rotacao(self):
        c = APIClient(enforce_csrf_checks=True)
        dados = {'username': self.admin.username, 'senha': self.senha}
        self.assertEqual(c.get('/api/auth/csrf/').status_code, 204)
        antigo = c.cookies['csrftoken'].value
        self.assertEqual(c.post(LOGIN, dados, format='json').status_code, 403)
        self.assertEqual(c.post(LOGIN, dados, format='json', HTTP_X_CSRFTOKEN=antigo).status_code, 200)
        novo = c.cookies['csrftoken'].value
        self.assertNotEqual(antigo, novo)
        self.assertEqual(c.patch(CONFIG, {}, format='json').status_code, 403)
        self.assertEqual(c.post(LOGOUT, HTTP_X_CSRFTOKEN=antigo).status_code, 403)
        self.assertEqual(c.post(LOGOUT, HTTP_X_CSRFTOKEN=novo).status_code, 204)

    def test_troca_de_senha_preserva_somente_sessao_atual(self):
        self.login(self.docente)
        outra = APIClient()
        outra.force_login(self.docente)
        nova = token_urlsafe()
        dados = {'senha_atual': self.senha, 'senha': nova}
        self.assertEqual(self.client.post(SENHA, {**dados, 'senha_atual': nova}).status_code, 400)
        self.assertEqual(self.client.post(SENHA, {**dados, 'senha': '1'}).status_code, 400)
        self.assertEqual(self.client.post(SENHA, dados).status_code, 204)
        self.assertEqual(self.client.get(ME).status_code, 200)
        self.assertEqual(outra.get(ME).status_code, 401)
        self.docente.refresh_from_db()
        self.assertTrue(self.docente.check_password(nova))

    def test_anonimo_e_cadastro_publico(self):
        for caminho in ['/', '/api/alunos/', '/api/professores/', '/api/cursos/', '/api/dashboard/',
                        '/api/pagamentos/', '/aulas/', '/frequencias-aulas/', '/api/mensalidades/',
                        '/turmas/', CONFIG, CONTAS, '/horarios-professores/', '/recorrencias-aulas/',
                        '/excecoes-disponibilidade/', '/api/disponibilidade-professor/']:
            self.assertEqual(self.client.get(caminho).status_code, 401, caminho)
        self.assertEqual(self.client.post(CONTAS, {}).status_code, 401)
        self.assertEqual(self.client.post('/api/auth/cadastro/', {}).status_code, 404)

    def test_admin_cria_conta_sem_privilegios_tecnicos(self):
        self.client.force_login(self.admin)
        dados = {'username': 'novo', 'senha': self.senha, 'perfil': SECRETARIA}
        self.assertEqual(self.client.post(CONTAS, {**dados, 'is_staff': True}).status_code, 400)
        self.assertEqual(self.client.post(CONTAS, {**dados, 'senha': '1'}).status_code, 400)
        r = self.client.post(CONTAS, dados, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        user = User.objects.get(pk=r.data['id'])
        self.assertTrue(user.check_password(self.senha))
        self.assertFalse(user.is_staff or user.is_superuser)
        for registro in [r.data, *self.client.get(CONTAS).data, self.client.get(ME).data]:
            self.assertFalse({'senha', 'password', 'groups', 'is_staff', 'is_superuser'} & registro.keys())
            self.assertNotIn(self.senha, str(registro))

    def test_vinculo_unico_e_obrigatorio(self):
        self.client.force_login(self.admin)
        dados = {'perfil': DOCENTE, 'username': 'novo', 'senha': self.senha}
        self.assertEqual(self.client.post(CONTAS, dados).status_code, 400)
        self.assertEqual(self.client.post(CONTAS, {**dados, 'professor': self.proprio.professor_id}).status_code, 400)
        self.assertFalse(ContaProfessor.objects.filter(professor=self.outro.professor).exists())
        dados['professor'] = self.outro.professor_id
        self.assertEqual(self.client.post(CONTAS, dados).status_code, 201)
        self.assertEqual(ContaProfessor.objects.count(), 2)

    def test_alteracao_perfil_e_inativacao_na_sessao_existente(self):
        self.client.force_login(self.admin)
        c = APIClient()
        c.force_login(self.secretaria)
        url = f'{CONTAS}{self.secretaria.pk}/'
        self.assertEqual(c.get('/api/dashboard/').status_code, 200)
        self.assertEqual(self.client.patch(url, {'perfil': DOCENTE, 'professor': self.outro.professor_id}).status_code, 200)
        self.assertEqual(c.get('/api/dashboard/').status_code, 403)
        self.assertEqual(c.get(ME).data['professor'], self.outro.professor_id)
        self.assertEqual(self.client.patch(url, {'ativo': False}, format='json').status_code, 200)
        self.assertEqual(c.get(ME).status_code, 401)
        self.assertEqual(self.client.patch(url, {'ativo': True}, format='json').status_code, 200)
        self.assertEqual(self.login(self.secretaria).status_code, 200)

    def test_redefinir_senha_revoga_sessao(self):
        self.client.force_login(self.admin)
        c = APIClient()
        c.force_login(self.docente)
        nova = token_urlsafe()
        url = f'{CONTAS}{self.docente.pk}/redefinir-senha/'
        self.assertEqual(self.client.post(url, {'senha': '1'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'senha': nova}).status_code, 204)
        self.assertEqual(c.get(ME).status_code, 401)
        self.assertEqual(self.login(self.docente).status_code, 401)
        self.assertEqual(self.login(self.docente, nova).status_code, 200)

    def test_ultimo_admin_protegido(self):
        self.client.force_login(self.admin)
        url = f'{CONTAS}{self.admin.pk}/'
        self.assertEqual(self.client.patch(url, {'perfil': SECRETARIA}).status_code, 400)
        self.assertEqual(self.client.patch(url, {'ativo': False}, format='json').status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.conta('outro-admin', ADMIN)
        self.assertEqual(self.client.patch(url, {'perfil': SECRETARIA}).status_code, 200)
        self.assertEqual(self.client.get(CONTAS).status_code, 403)

    def test_bootstrap_apenas_primeiro_admin(self):
        with self.assertRaises(CommandError):
            call_command('criar_administrador')
        self.admin.groups.clear()
        with patch('builtins.input', return_value='inicial'), patch(
            'core.management.commands.criar_administrador.getpass', return_value=self.senha
        ):
            call_command('criar_administrador')
        self.assertEqual(self.login(User.objects.get(username='inicial')).status_code, 200)

    def test_secretaria_financeiro_e_academico(self):
        self.client.force_login(self.secretaria)
        for rota in ['/api/alunos/', '/aulas/', '/turmas/', '/api/mensalidades/', CONFIG, '/api/dashboard/']:
            self.assertEqual(self.client.get(rota).status_code, 200, rota)
        self.assertEqual(self.client.post('/api/cursos/', {'nome': 'Canto'}).status_code, 201)
        dados = {'mensalidade': self.mensalidade.pk, 'valor_pago': '140.00', 'forma_pagamento': 'pix'}
        r = self.client.post('/api/pagamentos/', dados, HTTP_IDEMPOTENCY_KEY=token_urlsafe())
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.wsgi_request.user.pk, self.secretaria.pk)
        url = '/api/pagamentos/%s/' % r.data['id']
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.patch(url, {'valor_pago': '150.00'}).status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Pagamento.objects.exists())

    def test_secretaria_nao_eleva_privilegios(self):
        self.client.force_login(self.secretaria)
        self.assertEqual(self.client.patch(CONFIG, {'valor_individual': 1}).status_code, 403)
        self.assertEqual(self.client.get(CONTAS).status_code, 403)
        self.assertEqual(self.client.post(CONTAS, {}).status_code, 403)
        self.assertEqual(self.client.patch(f'{CONTAS}{self.secretaria.pk}/', {'perfil': ADMIN}).status_code, 403)
        self.assertEqual(self.client.post(f'{CONTAS}{self.admin.pk}/redefinir-senha/', {}).status_code, 403)
        self.assertEqual(self.client.get(ME).data['perfil'], SECRETARIA)

    def test_professor_dados_minimos_e_filtros(self):
        self.client.force_login(self.docente)
        for url, pk in [('/aulas/', self.proprio.pk), ('/turmas/', self.proprio.turma_id),
                        ('/api/alunos/', self.aluno.pk), ('/api/cursos/', self.proprio.curso_id),
                        ('/api/professores/', self.proprio.professor_id), ('/frequencias-aulas/', self.frequencia.pk)]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertEqual([obj['id'] for obj in r.data], [pk])
            for campo in ('valor_mensalidade', 'telefone', 'email', 'responsavel', 'endereco', 'pagamento'):
                self.assertNotIn(campo, str(r.data))
        self.assertEqual(set(self.client.get('/api/alunos/').data[0]), {'id', 'nome'})
        for url in ['/aulas/', '/turmas/']:
            self.assertEqual(self.client.get(url, {'professor': self.outro.professor_id}).data, [])
        self.assertEqual(self.client.get('/aulas/', {'aluno': self.outro.frequencias.get().aluno_id}).data, [])
        self.assertEqual(self.client.get('/frequencias-aulas/', {'aula': self.outro.pk}).data, [])
        self.assertEqual(self.client.get(f'/aulas/{self.outro.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/turmas/{self.outro.turma_id}/').status_code, 404)
        self.assertEqual(self.client.get('/aulas/?page=1').data['count'], 1)

    def test_consulta_individual_limitada_ao_vinculo(self):
        self.client.force_login(self.docente)
        for base, proprio, outro in [
            ('/api/alunos/', self.aluno.pk, self.outro.frequencias.get().aluno_id),
            ('/api/professores/', self.proprio.professor_id, self.outro.professor_id),
        ]:
            self.assertEqual(self.client.get(f'{base}{proprio}/').status_code, 200)
            self.assertEqual(self.client.get(f'{base}{outro}/').status_code, 404)
        aula = self.client.get(f'/aulas/{self.proprio.pk}/').data
        self.assertNotIn('observacoes', aula)
        self.assertNotIn('recorrencia', aula)

    def test_frequencia_somente_propria(self):
        self.client.force_login(self.docente)
        outra = self.outro.frequencias.get()
        url = f'/frequencias-aulas/{outra.pk}/'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {'status': 'falta'}).status_code, 404)
        r = self.client.patch(f'/frequencias-aulas/{self.frequencia.pk}/', {
            'status': 'presente', 'aluno': outra.aluno_id, 'aula': outra.aula_id,
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'presente')
        self.assertEqual(r.data['aula'], self.proprio.pk)
        self.assertEqual(r.data['aluno'], self.aluno.pk)
        outra.refresh_from_db()
        self.assertEqual(outra.status, 'pendente')

    def test_professor_nao_modifica_cadastros_ou_agenda(self):
        self.client.force_login(self.docente)
        for rota in ['/aulas/', '/turmas/', '/api/alunos/', '/api/professores/', '/api/cursos/',
                     '/api/aulas/gerar-recorrencias/', '/recorrencias-aulas/', '/horarios-professores/',
                     '/excecoes-disponibilidade/']:
            self.assertEqual(self.client.post(rota, {}).status_code, 403, rota)
        for rota in [f'/aulas/{self.proprio.pk}/', f'/api/alunos/{self.aluno.pk}/',
                     f'/turmas/{self.proprio.turma_id}/', f'/api/professores/{self.proprio.professor_id}/']:
            self.assertEqual(self.client.patch(rota, {}).status_code, 403)
            self.assertEqual(self.client.delete(rota).status_code, 403)
        self.assertEqual(self.client.get('/api/disponibilidade-professor/').status_code, 403)

    def test_professor_sem_financeiro_ou_contas(self):
        self.client.force_login(self.docente)
        base = f'/api/mensalidades/{self.mensalidade.pk}/'
        for rota in [CONTAS, CONFIG, '/api/dashboard/', '/api/pagamentos/', '/api/pagamentos/1/',
                     '/api/mensalidades/', base, base+'multas/', base+'multas/1/',
                     base+'remover-juros/', base+'pagar/', '/api/mensalidades/gerar/']:
            for metodo in (self.client.get, self.client.post, self.client.patch, self.client.delete):
                self.assertEqual(metodo(rota).status_code, 403, rota)

    def test_inativacao_professor_revoga_acesso_e_preserva_aula(self):
        self.client.force_login(self.docente)
        Professor.objects.filter(pk=self.proprio.professor_id).update(ativo=False)
        self.assertEqual(self.client.get('/aulas/').status_code, 403)
        self.assertEqual(self.client.get(ME).status_code, 403)
        self.assertEqual(self.login(self.docente).status_code, 401)
        self.assertTrue(Aula.objects.filter(pk=self.proprio.pk).exists())

    def test_admin_tecnico_separado(self):
        for conta in (self.secretaria, self.admin, self.docente):
            self.client.force_login(conta)
            self.assertEqual(self.client.get('/admin/').status_code, 403)
        tecnico = User.objects.create_superuser('tecnico', password=self.senha)
        self.client.force_login(tecnico)
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 404)
        self.assertEqual(self.client.get(CONTAS).status_code, 403)

    @override_settings(DEBUG=False)
    def test_rotas_legadas_e_documentacao_desativadas(self):
        for rota in ['/pagar/1/', '/dashboard/', '/aluno/1/historico/', '/aluno/1/efetivar/',
                     '/swagger/', '/swagger.json', '/swagger.yaml', '/redoc/']:
            self.assertEqual(self.client.get(rota).status_code, 404)
            self.assertEqual(self.client.post(rota).status_code, 404)

    def test_get_nao_grava_dados(self):
        self.client.force_login(self.admin)
        ConfiguracaoFinanceira.objects.all().delete()
        Mensalidade.objects.update(data_vencimento=date(2020, 1, 1), status='pendente')
        for rota in [CONFIG, '/api/dashboard/', '/api/mensalidades/', f'/api/mensalidades/{self.mensalidade.pk}/']:
            self.assertEqual(self.client.get(rota).status_code, 200)
        self.assertFalse(ConfiguracaoFinanceira.objects.exists())
        self.assertFalse(Mensalidade.objects.exclude(status='pendente').exists())
        for rota in [LOGIN, LOGOUT, SENHA, '/api/mensalidades/gerar/', '/api/aulas/gerar-recorrencias/',
                     f'/api/mensalidades/{self.mensalidade.pk}/pagar/', f'{CONTAS}{self.admin.pk}/redefinir-senha/']:
            self.assertEqual(self.client.get(rota).status_code, 405)
        self.assertFalse(Pagamento.objects.exists())
