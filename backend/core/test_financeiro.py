from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone as utc
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, connections, transaction
from django.db.models.deletion import ProtectedError
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from .access import ADMIN, DOCENTE, GRUPOS, SECRETARIA
from .models import (
    Aluno, AuditoriaPagamento, ConfiguracaoFinanceira, ContaProfessor, Curso,
    HorarioProfessor, Mensalidade, MultaMensalidade, OperacaoPagamento, Pagamento,
    Professor, Turma,
)
from .services import efetivar_aluno, gerar_mensalidades


PAGAMENTOS = '/api/pagamentos/'
HISTORICO = '/api/auditoria-pagamentos/'
GERAR = '/api/mensalidades/gerar/'
PREVIA = '/api/mensalidades/previa/'


def operador(perfil):
    conta = User.objects.create_user(username=perfil)
    conta.groups.add(Group.objects.get_or_create(name=GRUPOS[perfil])[0])
    return conta


def aluno(curso, nome='Aluno', **dados):
    return Aluno.objects.create(
        curso=curso, nome=nome, data_nascimento=date(2000, 1, 1), telefone='123',
        endereco='Rua', dia_vencimento=10, **dados,
    )


def experimental_realizada(exp):
    from .models import Aula
    professor = Professor.objects.create(nome='Docente experimental')
    professor.cursos.add(exp.curso)
    horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario='09:00')
    horario.refresh_from_db()
    Aula.objects.create(aluno=exp, curso=exp.curso, professor=professor, horario=horario,
                        data=date(2026, 11, 2), hora_inicio=horario.horario,
                        tipo='experimental', status='realizada')


def registrar(client, mensalidade, chave, valor='100.00'):
    return client.post(PAGAMENTOS, {
        'mensalidade': mensalidade, 'forma_pagamento': 'pix', 'valor_pago': valor,
    }, format='json', HTTP_IDEMPOTENCY_KEY=chave)


class IntegridadeTests(APITestCase):
    def setUp(self):
        self.hoje = timezone.localdate()
        self.usuario = operador(SECRETARIA)
        self.client.force_login(self.usuario)
        self.curso = Curso.objects.create(nome='Violão')
        self.aluno = aluno(self.curso)
        self.m = Mensalidade.objects.get(aluno=self.aluno)
        self.base = f'/api/mensalidades/{self.m.pk}/'
        self.quitar = self.base + 'pagar/'
        self.chave = str(uuid4())

    def turma(self, *participantes):
        professor = Professor.objects.create(nome='Professor')
        professor.cursos.add(self.curso)
        horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario=time(10))
        turma = Turma.objects.create(nome='Coletivo', curso=self.curso, horario=horario)
        turma.alunos.add(*participantes)
        return turma

    def pagar(self, valor='100.00'):
        return registrar(self.client, self.m.pk, self.chave, valor)

    def tecnico(self):
        usuario = User.objects.create_user('tecnico', is_staff=True, is_superuser=True)
        self.client.force_login(usuario)
        return usuario

    def test_chave_obrigatoria_nos_dois_caminhos(self):
        for url in (PAGAMENTOS, self.quitar):
            r = self.client.post(url, {'mensalidade': self.m.pk, 'valor_pago': '12', 'forma_pagamento': 'pix'})
            self.assertEqual(r.status_code, 400)
            self.assertIn('Idempotency-Key', r.data)
        self.assertFalse(Pagamento.objects.exists())

    def test_reenvio_sequencial_recupera_resposta_original_apos_edicao(self):
        original = self.pagar()
        self.assertEqual(original.status_code, 201)
        self.client.patch(f"{PAGAMENTOS}{original.data['id']}/", {'valor_pago': '90'})
        repeticao = self.pagar()
        self.assertEqual(original.json(), repeticao.json())
        self.assertEqual(repeticao['Idempotency-Replayed'], 'true')
        self.assertEqual(Pagamento.objects.get().valor_pago, 90)
        self.assertEqual(AuditoriaPagamento.objects.count(), 2)

    def test_chave_alterada_ou_de_outro_operador(self):
        self.pagar()
        self.assertEqual(self.pagar('120.00').status_code, 409)
        self.client.force_login(operador(ADMIN))
        resposta = self.pagar()
        self.assertEqual(resposta.status_code, 409)
        self.assertNotIn('resumo_mensalidade', resposta.data)
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_quitacao_repetida_e_reenvio_apos_exclusao(self):
        def quitar():
            return self.client.post(self.quitar, {'forma_pagamento': 'pix'}, HTTP_IDEMPOTENCY_KEY=self.chave)
        r = quitar()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(quitar().json(), r.json())
        self.assertEqual(self.client.delete(f"{PAGAMENTOS}{r.data['id']}/").status_code, 204)
        self.assertEqual(quitar().json(), r.json())
        self.assertFalse(Pagamento.objects.exists())
        self.assertEqual(AuditoriaPagamento.objects.count(), 2)

    def test_saldo_confirmado_mudou(self):
        self.pagar()
        r = self.client.post(self.quitar, {'forma_pagamento': 'pix', 'saldo_confirmado': '200.00'},
                             HTTP_IDEMPOTENCY_KEY='quitar-restante')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Pagamento.objects.count(), 1)
        self.assertFalse(OperacaoPagamento.objects.filter(pk='quitar-restante').exists())
        r = self.client.post(self.quitar, {'forma_pagamento': 'pix', 'saldo_confirmado': '100.00'},
                             HTTP_IDEMPOTENCY_KEY='quitar-restante')
        self.assertEqual(r.data['valor_pago'], '100.00')

    def test_mesmos_dados_chaves_distintas_preservam_excedente(self):
        self.pagar('125.00')
        self.chave = str(uuid4())
        self.assertEqual(self.pagar('125.00').data['resumo_mensalidade']['valor_excedente'], '50.00')
        self.assertEqual(Pagamento.objects.count(), 2)
        self.assertEqual(AuditoriaPagamento.objects.count(), 2)

    def test_rollback_depois_da_auditoria(self):
        with patch('core.views._resposta_pagamento', side_effect=RuntimeError('falha simulada')):
            with self.assertRaises(RuntimeError):
                self.pagar('200.00')
        for model in (Pagamento, OperacaoPagamento, AuditoriaPagamento):
            self.assertFalse(model.objects.exists())
        self.m.refresh_from_db()
        self.assertNotEqual(self.m.status, 'pago')
        self.assertEqual(self.pagar('200.00').status_code, 201)

    def test_rollback_da_exclusao_se_falhar_auditoria(self):
        pk = self.pagar('200.00').data['id']
        with patch.object(AuditoriaPagamento, 'registrar', side_effect=RuntimeError('auditoria indisponível')):
            with self.assertRaises(RuntimeError):
                self.client.delete(f'{PAGAMENTOS}{pk}/')
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, 'pago')
        self.assertTrue(Pagamento.objects.filter(pk=pk).exists())
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_ciclo_completo_preserva_autor_e_filtra_as_duas_pontas(self):
        destino = Mensalidade.objects.get(aluno=aluno(self.curso, 'Outro'))
        pk = self.pagar().data['id']
        url = f'{PAGAMENTOS}{pk}/'
        self.client.patch(url, {'valor_pago': '12.34', 'motivo': 'Retificação'}, format='json')
        self.client.patch(url, {'mensalidade': destino.pk})
        self.client.delete(url, {'motivo': 'Estorno'}, format='json')
        operador_id = self.usuario.pk
        self.usuario.delete()
        self.client.force_login(operador(ADMIN))
        eventos = list(AuditoriaPagamento.objects.order_by('id'))
        self.assertEqual([e.tipo for e in eventos], ['criacao', 'edicao', 'transferencia', 'exclusao'])
        self.assertIsNone(eventos[0].anterior)
        self.assertEqual(eventos[1].anterior['valor_pago'], '100.00')
        self.assertEqual(eventos[1].posterior['valor_pago'], '12.34')
        self.assertEqual(eventos[1].motivo, 'Retificação')
        self.assertEqual(eventos[2].anterior['mensalidade'], self.m.pk)
        self.assertEqual(eventos[2].posterior['mensalidade'], destino.pk)
        self.assertEqual(eventos[3].motivo, 'Estorno')
        self.assertIsNone(eventos[3].posterior)
        for evento in eventos:
            self.assertTrue(timezone.is_aware(evento.ocorrido_em))
            self.assertEqual(evento.usuario_id, operador_id)
            self.assertEqual(evento.usuario_nome, SECRETARIA)
        for params, total in [
            ({'pagamento': pk}, 4), ({'mensalidade': self.m.pk}, 3), ({'aluno': destino.aluno_id}, 2),
            ({'tipo': 'transferencia'}, 1), ({'data_inicio': self.hoje, 'data_fim': self.hoje}, 4),
            ({'data_fim': self.hoje - timedelta(days=1)}, 0),
        ]:
            resposta = self.client.get(HISTORICO, params)
            self.assertEqual(len(resposta.data), total, params)
            for segredo in ('password', 'token', 'cookie', 'assinatura', self.chave):
                self.assertNotIn(segredo, resposta.content.decode())
        self.assertEqual(self.client.get(HISTORICO, {'tipo': 'desconhecido'}).status_code, 400)

    def test_auditoria_imutavel_para_operadores(self):
        self.pagar()
        evento = AuditoriaPagamento.objects.get()
        for conta in [self.usuario, operador(ADMIN)]:
            self.client.force_login(conta)
            url = f'{HISTORICO}{evento.pk}/'
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.delete(url).status_code, 405)
            self.assertEqual(self.client.patch(url, {}).status_code, 405)
            self.assertEqual(self.client.post(HISTORICO, {}).status_code, 405)
        with self.assertRaises(ValidationError):
            evento.delete()
        with self.assertRaises(ValidationError):
            evento.save()
        with self.assertRaises(ValidationError):
            AuditoriaPagamento.objects.all().delete()

    def test_professor_sem_acesso_inclusive_reenvio(self):
        self.pagar()
        docente = operador(DOCENTE)
        ContaProfessor.objects.create(usuario=docente, professor=Professor.objects.create(nome='Docente'))
        self.client.force_login(docente)
        self.assertEqual(self.pagar().status_code, 403)
        for url in (HISTORICO, f'{HISTORICO}{AuditoriaPagamento.objects.get().pk}/', PREVIA, self.base):
            self.assertEqual(self.client.get(url).status_code, 403)
        for url in (GERAR, self.quitar, f'/api/alunos/{self.aluno.pk}/efetivar/'):
            self.assertEqual(self.client.post(url).status_code, 403)

    def test_admin_cria_edita_e_exclui_com_autoria(self):
        user = self.tecnico()
        dados = {'mensalidade': self.m.pk, 'valor_pago': '30.00', 'data_pagamento': self.hoje,
                 'forma_pagamento': 'pix', '_save': 'Save'}
        base = '/admin/core/pagamento/'
        form = self.client.get(base + 'add/').context['adminform'].form
        dados['chave_operacao'] = str(form['chave_operacao'].value())
        self.assertEqual(self.client.post(base + 'add/', dados).status_code, 302)
        pk = Pagamento.objects.get().pk
        dados.update(valor_pago='200.00', motivo='Conferência')
        self.assertEqual(self.client.post(f'{base}{pk}/change/', dados).status_code, 302)
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, 'pago')
        self.assertEqual(self.client.post(f'{base}{pk}/delete/', {'post': 'yes'}).status_code, 302)
        self.assertEqual(AuditoriaPagamento.objects.filter(usuario_id=user.pk).count(), 3)
        self.assertEqual(AuditoriaPagamento.objects.get(tipo='edicao').motivo, 'Conferência')
        self.assertFalse(Pagamento.objects.exists())

    def test_admin_reenvio_do_formulario_nao_duplica(self):
        self.tecnico()
        url = '/admin/core/pagamento/add/'
        form = self.client.get(url).context['adminform'].form
        dados = {'mensalidade': self.m.pk, 'valor_pago': '45', 'data_pagamento': self.hoje,
                 'forma_pagamento': 'pix', 'chave_operacao': str(form['chave_operacao'].value())}
        for valor in ('45', '45', '123'):
            self.assertEqual(self.client.post(url, {**dados, 'valor_pago': valor}).status_code, 302)
        self.assertEqual(Pagamento.objects.get().valor_pago, 45)
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_admin_lote_auditado_e_cascata_protegida(self):
        self.pagar()
        self.chave = 'segunda'
        self.pagar()
        with self.assertRaises(ProtectedError):
            self.aluno.delete()
        with self.assertRaises(ProtectedError):
            self.m.delete()
        with self.assertRaises(ValidationError):
            Pagamento.objects.all().delete()
        user = self.tecnico()
        r = self.client.post('/admin/core/pagamento/', {
            'action': 'delete_selected', '_selected_action': list(Pagamento.objects.values_list('pk', flat=True)),
            'post': 'yes',
        })
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Pagamento.objects.exists())
        self.assertEqual(AuditoriaPagamento.objects.filter(tipo='exclusao', usuario_id=user.pk).count(), 2)
        self.m.refresh_from_db()
        self.assertNotEqual(self.m.status, 'pago')

    def test_validacoes_admin_aluno_pagamento_e_mensalidade(self):
        self.tecnico()
        url = '/admin/core/aluno/add/'
        r = self.client.post(url, {'nome': 'Inválido', 'curso': self.curso.pk, 'data_nascimento': '2000-01-01',
                                   'endereco': 'Rua', 'telefone': '1', 'dia_vencimento': 29, 'valor_mensalidade': '-1'})
        form = r.context['adminform'].form
        self.assertIn('dia_vencimento', form.errors)
        self.assertIn('valor_mensalidade', form.errors)
        r = self.client.post('/admin/core/pagamento/add/', {'chave_operacao': str(uuid4()), 'mensalidade': self.m.pk, 'valor_pago': 0,
                             'forma_pagamento': 'pix', 'data_pagamento': self.hoje})
        self.assertIn('valor_pago', r.context['adminform'].form.errors)
        r = self.client.post(f'/admin/core/mensalidade/{self.m.pk}/change/', {
            'valor': '100', 'desconto': '101', 'data_vencimento': self.hoje,
            'juros_percentual': 0, 'juros_tipo': 'unico', 'mes_referencia': '2025-99',
        })
        form = r.context['adminform'].form
        self.assertIn('desconto', form.errors)
        self.assertNotIn('aluno', form.fields)
        self.assertNotIn('mes_referencia', form.fields)

    def test_validacoes_orm_api_e_banco(self):
        for dados in ({'desconto': '201'}, {'valor': '-5'}, {'juros_percentual': '-1'},
                      {'mes_referencia': '2025-00'}, {'aluno': self.aluno.pk + 1}):
            self.assertEqual(self.client.patch(self.base, dados).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/alunos/{self.aluno.pk}/', {'dia_vencimento': 29}).status_code, 400)
        self.assertEqual(self.client.post(self.base+'multas/', {'valor': '0', 'motivo': 'Invalido'}).status_code, 400)
        self.m.mes_referencia = '2030-01'
        with self.assertRaises(ValidationError):
            self.m.save()
        for consulta, alteracoes in [
            (Aluno.objects.all(), {'dia_vencimento': 29}), (Aluno.objects.all(), {'valor_mensalidade': -1}),
            (Mensalidade.objects.all(), {'desconto': 300}), (Mensalidade.objects.all(), {'valor': -10}),
            (ConfiguracaoFinanceira.objects.all(), {'juros_percentual': -1}),
            (ConfiguracaoFinanceira.objects.all(), {'valor_turma': -1}),
        ]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                consulta.update(**alteracoes)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Mensalidade._base_manager.filter(pk=self.m.pk).update(mes_referencia='2026-13')
        with self.assertRaises(IntegrityError), transaction.atomic():
            MultaMensalidade.objects.bulk_create([MultaMensalidade(mensalidade=self.m, valor=0, motivo='Teste')])


    def test_previa_identifica_apenas_elegiveis(self):
        aluno(self.curso, 'Experimental', experimental=True)
        aluno(self.curso, 'Inativo', ativo=False)
        dados = self.client.get(PREVIA).data
        self.assertEqual(dados['alunos_elegiveis'], [{'id': self.aluno.pk, 'nome': self.aluno.nome}])
        self.assertEqual(dados['elegiveis'], 1)

    def test_efetivacao_valida_repetida_e_cobranca_preexistente(self):
        exp = aluno(self.curso, experimental=True, valor_mensalidade='135.00')
        experimental_realizada(exp)
        url = f'/api/alunos/{exp.pk}/efetivar/'
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertTrue(self.client.post(url).data['efetivado'])
        self.assertFalse(self.client.post(url).data['efetivado'])
        mensalidade = Mensalidade.objects.get(aluno=exp)
        self.assertEqual(mensalidade.mes_referencia, self.hoje.isoformat()[:7])
        self.assertEqual(mensalidade.valor, 135)
        outro = aluno(self.curso, experimental=True)
        experimental_realizada(outro)
        antiga = Mensalidade.objects.create(aluno=outro, valor='88', mes_referencia=self.hoje.isoformat()[:7],
                                             data_vencimento=self.hoje)
        efetivar_aluno(outro.pk)
        self.assertEqual(Mensalidade.objects.get(aluno=outro).valor, antiga.valor)

    def test_efetivacao_inativa_e_alternativas(self):
        exp = aluno(self.curso, experimental=True, ativo=False)
        url = f'/api/alunos/{exp.pk}/'
        self.assertEqual(self.client.post(url+'efetivar/').status_code, 400)
        self.assertEqual(self.client.patch(url, {'experimental': False, 'ativo': True}, format='json').status_code, 400)
        with self.assertRaises(ValidationError):
            Aluno.objects.filter(pk=exp.pk).update(experimental=False)
        exp.experimental = False
        with self.assertRaises(ValidationError):
            exp.save()
        self.tecnico()
        r = self.client.get(f'/admin/core/aluno/{exp.pk}/change/')
        self.assertNotIn('experimental', r.context['adminform'].form.fields)
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())

    def test_efetivacao_coletiva_valida_vinculo_e_preco(self):
        exp = aluno(self.curso, experimental=True)
        experimental_realizada(exp)
        turma = self.turma(exp)
        url = f'/api/alunos/{exp.pk}/efetivar/'
        self.assertEqual(self.client.post(url).status_code, 400)
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())
        config = ConfiguracaoFinanceira.atual()
        config.valor_turma = Decimal('125.00')
        config.save()
        turma.curso = Curso.objects.create(nome='Bateria')
        turma.save()
        self.assertEqual(self.client.post(url).status_code, 400)
        turma.curso = self.curso
        turma.save()
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(Mensalidade.objects.get(aluno=exp).valor, 125)

    def test_efetivacao_exige_vinculo_profissional_da_turma(self):
        exp = aluno(self.curso, experimental=True, valor_mensalidade='90.00')
        experimental_realizada(exp)
        turma = self.turma(exp)
        turma.horario.professor.cursos.clear()
        with self.assertRaises(ValidationError):
            efetivar_aluno(exp.pk)
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())

    def test_rollback_efetivacao(self):
        exp = aluno(self.curso, experimental=True)
        experimental_realizada(exp)
        with patch('django.db.models.query.QuerySet.update', side_effect=RuntimeError('erro')):
            with self.assertRaises(RuntimeError):
                efetivar_aluno(exp.pk)
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())

    def test_previa_e_geracao_revalidam_todos_os_impedimentos(self):
        a, b = aluno(self.curso, 'A'), aluno(self.curso, 'B')
        mes = {'mes': '2035-02'}
        self.assertTrue(self.client.get(PREVIA, mes).data['pode_gerar'])
        self.turma(a, b, aluno(self.curso, 'Exp', experimental=True), aluno(self.curso, 'Inativo', ativo=False))
        previa = self.client.get(PREVIA, mes)
        self.assertFalse(previa.data['pode_gerar'])
        self.assertEqual([i['aluno'] for i in previa.data['impedimentos']], [a.pk, b.pk])
        resposta = self.client.post(GERAR, mes)
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(resposta.data, previa.data)
        self.assertFalse(Mensalidade.objects.filter(mes_referencia='2035-02').exists())
        self.assertEqual(self.client.get('/api/dashboard/', mes).json()['alunos']['inadimplentes'], 0)
        self.assertEqual(self.client.get(PREVIA, {'mes': '2035-13'}).status_code, 400)
        self.assertEqual(self.client.post(GERAR, {'mes': '0000-02'}).status_code, 400)

    def test_geracao_rollback_se_falhar_segunda_cobranca(self):
        aluno(self.curso, 'Segundo')
        original = Mensalidade.save

        def salvar(obj, *args, **kwargs):
            if obj.aluno_id != self.aluno.pk:
                raise RuntimeError('erro simulado')
            return original(obj, *args, **kwargs)

        with patch.object(Mensalidade, 'save', salvar):
            with self.assertRaises(RuntimeError):
                gerar_mensalidades('2031-03')
        self.assertFalse(Mensalidade.objects.filter(mes_referencia='2031-03').exists())

    def test_acao_admin_respeita_alunos_selecionados(self):
        self.tecnico()
        a, b = aluno(self.curso, 'A', ativo=False), aluno(self.curso, 'B', ativo=False)
        Aluno.objects.filter(pk__in=[a.pk, b.pk]).update(ativo=True)
        r = self.client.post('/admin/core/aluno/', {
            'action': 'gerar_mensalidades_action', '_selected_action': [a.pk],
        })
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Mensalidade.objects.filter(aluno=a).exists())
        self.assertFalse(Mensalidade.objects.filter(aluno=b).exists())

    def test_virada_ano_local_em_matricula_pagamento_dashboard_e_auditoria(self):
        antes = datetime(2027, 1, 1, 2, 59, tzinfo=utc.utc)
        with patch('django.utils.timezone.now', return_value=antes):
            self.client.force_login(self.usuario)
            a = aluno(self.curso)
            self.assertEqual(a.data_matricula, date(2026, 12, 31))
            m = Mensalidade.objects.get(aluno=a)
            self.assertEqual(m.mes_referencia, '2026-12')
            r = registrar(self.client, m.pk, self.chave)
            self.assertEqual(r.data['data_pagamento'], '2026-12-31')
            self.assertEqual(self.client.get('/api/dashboard/').json()['mes'], '2026-12')
            self.assertEqual(len(self.client.get(HISTORICO, {'data_fim': '2026-12-31'}).data), 1)
        with patch('django.utils.timezone.now', return_value=antes + timedelta(minutes=1)):
            self.assertEqual(self.client.get('/api/dashboard/').json()['mes'], '2027-01')
            self.assertEqual(self.client.get(HISTORICO, {'data_inicio': '2027-01-01'}).data, [])
            self.assertEqual(registrar(self.client, m.pk, self.chave).json(), r.json())

    def test_fevereiro_bissexto_e_nao_bissexto(self):
        self.m.juros_tipo = 'mensal'
        self.m.juros_percentual = Decimal('1')
        for ano, fim in ((2024, 29), (2025, 28)):
            self.m.data_vencimento = date(ano, 1, 30)
            self.assertEqual(self.m.resumo_financeiro(date(ano, 2, fim-1))['valor_juros'], 2)
            self.assertEqual(self.m.resumo_financeiro(date(ano, 2, fim))['valor_juros'], 4)
        self.m.juros_tipo = 'diario'
        self.m.data_vencimento = date(2024, 2, 28)
        self.assertEqual(self.m.resumo_financeiro(date(2024, 3, 1))['valor_juros'], 4)

    def test_passagem_de_dia_sem_gravar_em_get(self):
        self.m.data_vencimento = date(2027, 1, 31)
        self.m.juros_percentual = Decimal('2')
        with patch('django.utils.timezone.now', return_value=datetime(2027, 2, 1, 2, 59, tzinfo=utc.utc)):
            self.client.force_login(self.usuario)
            self.m.save()
            self.assertEqual(self.client.get(self.base).data['valor_juros'], '0.00')
        with patch('django.utils.timezone.now', return_value=datetime(2027, 2, 1, 3, 0, tzinfo=utc.utc)):
            self.assertEqual(self.client.get(self.base).data['valor_juros'], '4.00')
            dados = self.client.get('/api/dashboard/', {'mes': self.m.mes_referencia}).json()
            self.assertEqual(dados['mensalidades']['atrasadas'], 1)
            self.assertEqual(dados['receitas']['atrasado'], 204)
            self.assertEqual(dados['receitas']['saldo_pendente'], 204)
            self.assertEqual(dados['atrasadas'][0]['id'], self.m.pk)
            self.assertEqual(dados['atrasadas'][0]['saldo'], '204.00')
            self.m.refresh_from_db()
            self.assertEqual(self.m.status, 'pendente')
            call_command('atualizar_status_mensalidades', verbosity=0)
            self.m.refresh_from_db()
            self.assertEqual(self.m.status, 'atrasado')


    def test_identidade_protegida_tambem_no_postgres(self):
        segundo = aluno(self.curso, experimental=True)
        for campo, novo in [('aluno_id', segundo.pk), ('mes_referencia', '2036-05')]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Mensalidade._base_manager.filter(pk=self.m.pk).update(**{campo: novo})
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("UPDATE core_mensalidade SET valor='NaN' WHERE id=%s", [self.m.pk])

    def test_admin_negociacao_juros_multas_e_historico(self):
        self.tecnico()
        url = f'/admin/core/mensalidade/{self.m.pk}/change/'
        self.m.data_vencimento = self.hoje - timedelta(days=2)
        self.m.save(update_fields=['data_vencimento'])
        dados = {'valor': '180', 'desconto': '30', 'data_vencimento': self.m.data_vencimento,
                 'juros_tipo': 'unico', 'juros_percentual': '2.00', '_save': 'Save'}
        r = self.client.post(url, dados)
        self.assertEqual(r.status_code, 302)
        self.m.refresh_from_db()
        self.assertEqual(self.m.resumo_financeiro()['valor_juros'], 3)
        r = self.client.post('/admin/core/multamensalidade/add/', {
            'mensalidade': self.m.pk, 'motivo': 'Extra', 'valor': '15', 'data_aplicacao': self.hoje,
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.m.resumo_financeiro()['valor_total'], 168)
        dados['juros_removidos'] = 'on'
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        self.m.refresh_from_db()
        self.assertEqual(self.m.resumo_financeiro()['valor_total'], 165)

    def test_admin_efetivar_e_preservar_preco_original(self):
        self.tecnico()
        exp = aluno(self.curso, experimental=True)
        experimental_realizada(exp)
        r = self.client.post('/admin/core/aluno/', {
            'action': 'efetivar_selecionados', '_selected_action': [exp.pk],
        })
        self.assertEqual(r.status_code, 302)
        exp.refresh_from_db()
        self.assertFalse(exp.experimental)
        gerada = Mensalidade.objects.get(aluno=exp)
        self.assertEqual(gerada.valor, 200)
        config = ConfiguracaoFinanceira.atual()
        config.valor_individual = Decimal('310')
        config.juros_percentual = Decimal('4')
        config.save()
        gerar_mensalidades()
        gerada.refresh_from_db()
        self.assertEqual(gerada.valor, 200)
        self.assertEqual(gerada.juros_percentual, 0)

    def test_erro_de_validacao_libera_chave(self):
        self.assertEqual(self.pagar('-1').status_code, 400)
        self.assertFalse(OperacaoPagamento.objects.exists())
        self.assertEqual(self.pagar('15.00').status_code, 201)
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_admin_rejeita_configuracao_e_multa_invalidas(self):
        self.tecnico()
        r = self.client.post('/admin/core/configuracaofinanceira/1/change/', {
            'valor_individual': '-10', 'valor_turma': '-1', 'juros_percentual': '-5', 'juros_tipo': 'mensal',
        })
        for campo in ('valor_individual', 'valor_turma', 'juros_percentual'):
            self.assertIn(campo, r.context['adminform'].form.errors)
        r = self.client.post('/admin/core/multamensalidade/add/', {
            'mensalidade': self.m.pk, 'motivo': 'Inválida', 'valor': '0', 'data_aplicacao': self.hoje,
        })
        self.assertIn('valor', r.context['adminform'].form.errors)
        self.assertFalse(MultaMensalidade.objects.exists())


class ConcorrenciaPostgresTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.usuario = operador(SECRETARIA)
        self.curso = Curso.objects.create(nome='Piano')
        self.aluno = aluno(self.curso)
        self.m = Mensalidade.objects.get(aluno=self.aluno)

    def disputa(self, operacoes, padroes):
        # Barreira dentro de cada transação, logo antes do SQL que disputa o recurso.
        barreira = Barrier(2, timeout=10)

        def executar(indice):
            client = APIClient()
            client.force_login(User.objects.get(pk=self.usuario.pk))
            pid = None

            def sincronizar(execute, sql, params, many, context):
                nonlocal pid
                if pid is None and all(p in sql for p in padroes[indice]):
                    self.assertTrue(connection.in_atomic_block)
                    pid = connection.connection.info.backend_pid
                    barreira.wait()
                return execute(sql, params, many, context)

            try:
                with connection.execute_wrapper(sincronizar):
                    resposta = operacoes[indice](client)
                self.assertIsNotNone(pid)
                return pid, resposta
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = list(pool.map(executar, [0, 1]))
        self.assertNotEqual(a[0], b[0])
        return a[1], b[1]

    def test_mesma_chave_simultanea(self):
        def pagar(c):
            return registrar(c, self.m.pk, 'mesma-chave')
        a, b = self.disputa([pagar, pagar], [('INSERT INTO', 'core_operacaopagamento')]*2)
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.assertEqual(a.json(), b.json())
        self.assertEqual(Pagamento.objects.count(), 1)
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_quitacao_concorrente_com_mesma_chave(self):
        def quitar(c):
            return c.post(f'/api/mensalidades/{self.m.pk}/pagar/', {'forma_pagamento': 'pix'},
                          HTTP_IDEMPOTENCY_KEY='quitacao')
        a, b = self.disputa([quitar, quitar], [('INSERT INTO', 'core_operacaopagamento')]*2)
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.assertEqual(a.json(), b.json())
        self.assertEqual(Pagamento.objects.get().valor_pago, 200)
        self.assertEqual(AuditoriaPagamento.objects.count(), 1)

    def test_duas_chaves_simultaneas_permitidas(self):
        def pagar(c):
            return registrar(c, self.m.pk, str(uuid4()), '125.00')
        a, b = self.disputa([pagar, pagar], [('core_mensalidade', 'FOR UPDATE')]*2)
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, 'pago')
        self.assertEqual(self.m.resumo_financeiro()['valor_excedente'], 50)
        self.assertEqual(AuditoriaPagamento.objects.count(), 2)

    def test_pagamento_e_exclusao_simultaneos(self):
        c = APIClient()
        c.force_login(self.usuario)
        pk = registrar(c, self.m.pk, 'anterior', '200.00').data['id']
        a, b = self.disputa([
            lambda c: registrar(c, self.m.pk, 'novo', '75.00'),
            lambda c: c.delete(f'{PAGAMENTOS}{pk}/'),
        ], [('core_mensalidade', 'FOR UPDATE')]*2)
        self.assertEqual((a.status_code, b.status_code), (201, 204))
        self.m.refresh_from_db()
        self.assertEqual(self.m.resumo_financeiro()['saldo_pendente'], 125)
        self.assertEqual(self.m.status, self.m.resumo_financeiro()['status'])
        self.assertEqual(AuditoriaPagamento.objects.count(), 3)

    def test_efetivacao_simultanea(self):
        exp = aluno(self.curso, experimental=True)
        experimental_realizada(exp)
        def efetivar(c):
            return c.post(f'/api/alunos/{exp.pk}/efetivar/')
        a, b = self.disputa([efetivar, efetivar], [('core_aluno', 'FOR UPDATE')]*2)
        self.assertCountEqual([a.data['efetivado'], b.data['efetivado']], [True, False])
        self.assertEqual(Mensalidade.objects.filter(aluno=exp).count(), 1)

    def test_geracao_simultanea(self):
        def gerar(c):
            return c.post(GERAR, {'mes': '2030-01'})
        a, b = self.disputa([gerar, gerar], [('core_aluno', 'FOR UPDATE')]*2)
        self.assertCountEqual([a.data['mensalidades_criadas'], b.data['mensalidades_criadas']], [0, 1])
        self.assertEqual(Mensalidade.objects.filter(mes_referencia='2030-01').count(), 1)

    def test_dashboard_consistente_durante_pagamento(self):
        # Depois da leitura de cobranças, outra conexão confirma uma receita.
        # O prefetch da mesma resposta ainda deve enxergar a situação anterior.
        self.client.force_login(self.usuario)
        url = '/api/dashboard/'

        def pagar():
            try:
                c = APIClient()
                c.force_login(self.usuario)
                return registrar(c, self.m.pk, 'durante-dashboard', '200.00').status_code
            finally:
                connections.close_all()

        executou = False
        def intercalar(execute, sql, params, many, context):
            nonlocal executou
            if not executou and 'FROM "core_pagamento"' in sql:
                executou = True
                with ThreadPoolExecutor(max_workers=1) as pool:
                    self.assertEqual(pool.submit(pagar).result(timeout=10), 201)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(intercalar):
            antes = self.client.get(url).json()
        self.assertTrue(executou)
        self.assertEqual(antes['mensalidades']['pagas'], 0)
        self.assertEqual(antes['receitas']['recebido'], 0)
        depois = self.client.get(url).json()
        self.assertEqual(depois['mensalidades']['pagas'], 1)
        self.assertEqual(depois['receitas']['recebido'], 200)
