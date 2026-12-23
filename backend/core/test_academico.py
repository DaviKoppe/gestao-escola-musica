from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from threading import Barrier

from django.db import IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from .access import DOCENTE, SECRETARIA
from .models import (
    Aula, ContaProfessor, Curso, ExcecaoDisponibilidade, HorarioProfessor, Mensalidade,
    Professor, RecorrenciaAula, Turma,
)
from .test_financeiro import aluno, operador


GERAR = '/api/aulas/gerar-recorrencias/'
PREVIA = '/api/aulas/previa-recorrencias/'
MES = {'mes': '2026-11'}
HORAS = '/horarios-professores/'
EXCECOES = '/excecoes-disponibilidade/'
DISP = '/api/disponibilidade-professor/'
SERIES = '/recorrencias-aulas/'


class Escola:
    def setUp(self):
        self.client = APIClient()
        self.usuario = operador(SECRETARIA)
        self.client.force_login(self.usuario)
        self.curso = Curso.objects.create(nome='Piano')
        self.a = aluno(self.curso, 'Ana')
        self.b = aluno(self.curso, 'Bia')
        self.p, self.q = [Professor.objects.create(nome=n) for n in ('Carlos', 'David')]
        for professor in (self.p, self.q):
            professor.cursos.add(self.curso)
        self.h = self.horario(self.p)
        self.outro = self.horario(self.q, time(9, 30))
        self.t = Turma.objects.create(nome='Dupla', curso=self.curso, horario=self.h)
        self.t.alunos.add(self.a, self.b)
        self.dados = dict(confirmar_retroativo=True, aluno=self.a.pk, curso=self.curso.pk, professor=self.p.pk,
                          data='2026-11-02', hora_inicio='09:00', horario=self.h.pk)
        self.coletiva = dict(self.dados, aluno=None, turma=self.t.pk)
        self.segunda = dict(self.dados, professor=self.q.pk, horario=self.outro.pk, hora_inicio='09:30')
        self.serie = dict(aluno=self.a.pk, horario=self.h.pk, data_inicio='2026-11-01')

    def horario(self, professor, inicio=time(9), dia='seg'):
        return HorarioProfessor.objects.create(professor=professor, dia_semana=dia, horario=inicio)

    def criar(self, dados=None, **alteracoes):
        resposta = self.client.post('/aulas/', dict(dados or self.dados, **alteracoes), format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        return Aula.objects.get(pk=resposta.data['id'])

    def recorrencia(self, **dados):
        r = self.client.post(SERIES, dict(self.serie, **dados), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return RecorrenciaAula.objects.get(pk=r.data['id'])

    def docente(self):
        user = operador(DOCENTE)
        ContaProfessor.objects.create(usuario=user, professor=self.p)
        self.client.force_login(user)


class AgendaTests(Escola, APITestCase):
    def test_retroativo_exige_confirmacao_booleana(self):
        dados = self.dados.copy()
        dados.pop('confirmar_retroativo')
        for extra in ({}, {'confirmar_retroativo': False}, {'confirmar_retroativo': 'false'}):
            r = self.client.post('/aulas/', {**dados, **extra}, format='json')
            self.assertEqual(r.status_code, 400)
            self.assertIn('confirmar_retroativo', r.data)
        self.assertFalse(Aula.objects.exists())

    def test_retroativo_preserva_data_status_e_conflitos(self):
        aula = self.criar(self.coletiva)
        self.assertEqual((aula.data, aula.status), (date(2026, 11, 2), 'agendada'))
        self.assertFalse(aula.frequencias.filter(status='presente').exists())
        r = self.client.post('/aulas/', self.segunda, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Participante', str(r.data))
        self.docente()
        r = self.client.post('/aulas/', dict(self.dados, data='2026-11-09'), format='json')
        self.assertEqual(r.status_code, 403)

    def test_integrada_individual_e_conflito_de_outra_serie(self):
        inicial = self.criar(repeticao={'data_inicio': self.dados['data'], 'data_fim': None})
        self.assertEqual(inicial.data_original, inicial.data)
        self.assertIsNotNone(inicial.recorrencia_id)
        self.assertEqual(self.client.get(PREVIA, MES).data['aulas_ja_existentes'], 1)
        outra = self.criar(self.segunda, aluno=self.b.pk)
        self.recorrencia(aluno=self.b.pk, horario=self.outro.pk)
        conflitos = self.client.get(PREVIA, MES).data['conflitos']
        self.assertEqual(len(conflitos), 1)
        detalhe = conflitos[0]['aulas'][0]
        self.assertEqual(detalhe['id'], outra.pk)
        self.assertTrue(detalhe['vinculavel'])
        self.assertEqual(self.client.post(GERAR, MES).data['conflitos'], conflitos)
        self.assertEqual(Aula.objects.count(), 2)
        self.client.patch(f'/aulas/{outra.pk}/', {'status': 'realizada'})
        detalhe = self.client.get(PREVIA, MES).data['conflitos'][0]['aulas'][0]
        self.assertFalse(detalhe['vinculavel'])


    def test_serie_separada_nao_gera_nem_associa_aula_avulsa(self):
        inicial = self.criar(self.coletiva)
        serie = self.recorrencia(aluno=None, turma=self.t.pk)
        self.assertFalse(serie.aulas.exists())
        self.docente()
        self.assertEqual([a['id'] for a in self.client.get('/aulas/').data], [inicial.pk])
        self.client.force_login(self.usuario)
        previa = self.client.get(PREVIA, MES).data
        self.assertFalse(previa['pode_gerar'])
        self.assertEqual(previa['conflitos'][0]['data'], '2026-11-02')
        self.assertEqual(self.client.post(GERAR, MES).status_code, 400)
        self.assertEqual(Aula.objects.count(), 1)

    def test_serie_integrada_coletiva_e_visibilidade_docente(self):
        inicial = self.criar(self.coletiva, repeticao={'data_inicio': '2026-11-02'})
        self.assertEqual(inicial.data_original, inicial.data)
        self.assertEqual(inicial.frequencias.count(), 2)
        self.assertEqual(self.client.get(PREVIA, MES).data['aulas_previstas'], 4)
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 4)
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 0)
        self.assertEqual(Aula.objects.filter(cortesia=True).count(), 1)
        self.docente()
        aulas = self.client.get('/aulas/').data
        self.assertEqual(len(aulas), 5)
        self.assertTrue(all(a['recorrente'] and len(a['frequencias']) == 2 for a in aulas))
        self.assertEqual(self.client.post(f'/aulas/{inicial.pk}/recorrencia/', {}).status_code, 403)

    def test_vinculo_explicito_recupera_serie_e_preserva_identidade(self):
        aula = self.criar(self.coletiva)
        frequencias = list(aula.frequencias.values_list('id', flat=True))
        serie = self.recorrencia(aluno=None, turma=self.t.pk)
        url = f'/aulas/{aula.pk}/recorrencia/'
        self.assertEqual(self.client.post(url, {'serie': serie.pk}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {'serie': serie.pk}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(f'/aulas/{aula.pk}/', {'data': '2026-12-07'}).status_code, 200)
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 4)
        aula.refresh_from_db()
        self.assertEqual(aula.data_original, date(2026, 11, 2))
        self.assertEqual(list(aula.frequencias.values_list('id', flat=True)), frequencias)
        self.assertEqual(serie.aulas.count(), 5)

    def test_serie_invalida_reverte_aula_e_frequencias(self):
        for dados in ({'data_inicio': '2026-11-03'}, {'serie': 9999}, {}):
            resposta = self.client.post('/aulas/', dict(self.dados, repeticao=dados), format='json')
            self.assertEqual(resposta.status_code, 400)
            self.assertFalse(Aula.objects.exists())
            self.assertFalse(RecorrenciaAula.objects.exists())
        self.recorrencia()
        dados = dict(self.dados, repeticao={'data_inicio': '2026-11-02'})
        self.assertEqual(self.client.post('/aulas/', dados, format='json').status_code, 400)
        self.assertFalse(Aula.objects.exists())

    def test_serie_vinculada_na_quinta_data(self):
        aula = self.criar(data='2026-11-30')
        r = self.client.post(f'/aulas/{aula.pk}/recorrencia/', {'data_inicio': '2026-11-01'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['cortesia'])
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 4)

    def test_dashboard_separa_agenda_atual_da_competencia(self):
        from datetime import datetime, timezone
        from unittest.mock import patch

        exp = aluno(self.curso, 'Teste', experimental=True)
        aula = self.criar(aluno=exp.pk, tipo='experimental')
        url = '/api/dashboard/'
        self.assertEqual(self.client.get(url).json()['academico_atual']['aguardando_efetivacao'], [])
        self.client.patch(f'/aulas/{aula.pk}/', {'status': 'realizada'})
        self.criar(self.coletiva, data='2026-11-09')
        with patch('django.utils.timezone.now', return_value=datetime(2026, 11, 9, 11, tzinfo=timezone.utc)):
            self.client.force_login(self.usuario)
            dados = self.client.get(url, {'mes': '2019-01'}).json()
            atual = dados['academico_atual']
            self.assertEqual(atual['aulas_hoje'], 1)
            self.assertEqual([a['turma_nome'] for a in atual['proximas']], [self.t.nome])
            self.assertEqual(atual['aguardando_efetivacao'], [{'id': exp.pk, 'nome': exp.nome}])
            self.assertEqual(dados['mensalidades']['total'], 0)
        self.docente()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_filtros_academicos_invalidos(self):
        for url, campo in [('/aulas/', 'aluno'), ('/turmas/', 'curso'), (SERIES, 'turma'),
                           ('/frequencias-aulas/', 'aula'), (HORAS, 'professor'), (EXCECOES, 'professor'),
                           (DISP, 'remarcacao'), ('/api/alunos/', 'ativo'), ('/api/mensalidades/', 'aluno')]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, {campo: 'abc'}).status_code, 400)
        consulta = {'professor': self.p.pk, 'data': '2026-11-02', 'remarcacao': ''}
        self.assertEqual(self.client.get(DISP, consulta).status_code, 200)
        for campo in ('data', 'data_inicio', 'data_fim'):
            self.assertEqual(self.client.get('/aulas/', {campo: '2026-02-30'}).status_code, 400)

    def test_alunos_inativos_apenas_sob_consulta_da_gestao(self):
        antigo = aluno(self.curso, 'Antigo', ativo=False)
        url = '/api/alunos/'
        self.assertNotIn(antigo.pk, [a['id'] for a in self.client.get(url).data])
        self.assertEqual([a['id'] for a in self.client.get(url, {'ativo': 'false'}).data], [antigo.pk])
        self.docente()
        self.assertNotIn(antigo.pk, [a['id'] for a in self.client.get(url, {'ativo': 'false'}).data])

    def test_previa_detalha_datas_e_cortesia(self):
        self.recorrencia()
        itens = self.client.get(PREVIA, MES).data['ocorrencias']
        self.assertEqual(len(itens), 5)
        self.assertEqual([i['data'] for i in itens if i['cortesia']], ['2026-11-30'])
        self.assertFalse(Aula.objects.exists())

    def test_consulta_remarcacao_coletiva_preserva_participantes(self):
        aula = self.criar(self.coletiva)
        sexta = self.horario(self.p, dia='sex')
        params = {'professor': self.p.pk, 'data': '2026-11-06', 'remarcacao': aula.pk}
        self.assertEqual(self.client.get(DISP, params).data[0]['horario'], sexta.pk)
        self.t.alunos.remove(self.a)
        outro = self.horario(self.q, dia='sex')
        self.criar(data=params['data'], professor=self.q.pk, horario=outro.pk)
        self.assertEqual(self.client.get(DISP, params).data, [])
        self.docente()
        self.assertEqual(self.client.get(DISP, params).status_code, 403)

    def test_professor_inativo_apenas_com_filtro_e_historico_preservado(self):
        aula = self.criar(self.segunda)
        self.client.patch(f'/aulas/{aula.pk}/', {'status': 'realizada'})
        url = '/api/professores/'
        self.assertEqual(self.client.delete(f'{url}{self.q.pk}/').status_code, 200)
        self.assertEqual([p['id'] for p in self.client.get(url).data], [self.p.pk])
        inativos = self.client.get(url, {'ativo': 'false'}).data
        self.assertEqual([p['id'] for p in inativos], [self.q.pk])
        self.assertEqual(inativos[0]['cursos'], [self.curso.pk])
        self.assertEqual(self.client.get(f'{url}{self.q.pk}/').data['id'], self.q.pk)
        aula.refresh_from_db()
        self.assertEqual(aula.professor_id, self.q.pk)
        self.docente()
        self.assertEqual(self.client.get(url, {'ativo': 'false'}).data, [])

    def test_curso_criado_tem_mesma_contagem_da_listagem(self):
        url = '/api/cursos/'
        r = self.client.post(url, {'nome': 'Flauta'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['quantidade_alunos'], 0)
        cursos = {c['id']: c for c in self.client.get(url).data}
        self.assertEqual(cursos[r.data['id']], r.data)
        self.assertEqual(cursos[self.curso.pk]['quantidade_alunos'], 2)

    def test_remarcacao_preserva_origem_cortesia_e_frequencias(self):
        serie = self.recorrencia(aluno=None, turma=self.t.pk)
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 5)
        aula = serie.aulas.get(cortesia=True)
        ids = list(aula.frequencias.values_list('pk', flat=True))
        sexta = self.horario(self.p, dia='sex')
        r = self.client.patch(f'/aulas/{aula.pk}/', {
            'data': '2026-12-04', 'horario': sexta.pk, 'data_original': '2026-12-04', 'cortesia': False,
        }, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.client.post(GERAR, MES).data['aulas_criadas'], 0)
        aula.refresh_from_db()
        self.assertEqual(aula.data_original, date(2026, 11, 30))
        self.assertEqual(aula.data, date(2026, 12, 4))
        self.assertTrue(aula.cortesia)
        self.assertEqual(list(aula.frequencias.values_list('pk', flat=True)), ids)
        self.assertEqual(serie.aulas.count(), 5)
        with self.assertRaises(IntegrityError), transaction.atomic():
            serie.aulas.exclude(pk=aula.pk).update(data_original=aula.data_original)

    def test_origem_incerta_bloqueia_geracao(self):
        serie = self.recorrencia()
        self.client.post(GERAR, MES)
        serie.aulas.update(data_original=None)
        self.assertEqual(self.client.post(GERAR, MES).status_code, 400)
        self.assertEqual(serie.aulas.count(), 5)

    def test_conflitos_multiplos_sem_geracao_parcial(self):
        self.recorrencia()
        self.criar(self.segunda)
        self.criar(aluno=self.b.pk, data='2026-11-30')
        previa = self.client.get(PREVIA, MES)
        self.assertEqual(len(previa.data['conflitos']), 2)
        r = self.client.post(GERAR, MES)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['conflitos'], previa.data['conflitos'])
        self.assertFalse(Aula.objects.filter(recorrencia__isnull=False).exists())

    def test_series_mesmo_dia_intervalos_vigencia_e_participantes(self):
        self.recorrencia(aluno=None, turma=self.t.pk, data_fim='2026-11-30')
        for dados in (dict(aluno=self.b.pk, horario=self.outro.pk),
                      dict(aluno=aluno(self.curso).pk, horario=self.horario(self.p, time(8, 30)).pk)):
            r = self.client.post(SERIES, dict(self.serie, **dados), format='json')
            self.assertEqual(r.status_code, 400)
        self.recorrencia(horario=self.outro.pk, data_inicio='2026-12-01')
        self.recorrencia(horario=self.horario(self.p, time(10)).pk, data_fim='2026-11-30')

    def test_series_legadas_conflitantes(self):
        self.recorrencia()
        RecorrenciaAula.objects.create(aluno=self.a, horario=self.outro, data_inicio=date(2026, 11, 1))
        self.assertEqual(len(self.client.post(GERAR, MES).data['conflitos']), 5)
        self.assertFalse(Aula.objects.exists())

    def test_troca_curso_exige_confirmacao_preserva_historico(self):
        aula = self.criar(self.coletiva)
        self.client.patch(f'/aulas/{aula.pk}/', {'status': 'realizada'})
        freq = aula.frequencias.get(aluno=self.a)
        url = f'/api/alunos/{self.a.pk}/'
        dados = {'curso': Curso.objects.create(nome='Violão').pk}
        m = Mensalidade.objects.get(aluno=self.a)
        r = self.client.patch(url, dados)
        self.assertEqual(r.status_code, 400)
        self.assertIn('Dupla', str(r.data['confirmar_turmas']))
        self.assertTrue(self.a.turmas.exists())
        r = self.client.patch(url, dict(dados, confirmar_turmas=[self.t.pk]), format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(self.a.turmas.exists())
        self.assertTrue(aula.frequencias.filter(pk=freq.pk).exists())
        self.assertEqual(Mensalidade.objects.get(aluno=self.a).pk, m.pk)

    def test_troca_bloqueada_por_aula_coletiva_e_serie_individual(self):
        self.criar(self.coletiva, data='2027-01-04')
        self.recorrencia()
        r = self.client.patch(f'/api/alunos/{self.a.pk}/', {
            'curso': Curso.objects.create(nome='Violão').pk, 'confirmar_turmas': [self.t.pk],
        }, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('aulas', r.data)
        self.assertIn('recorrências', r.data)
        self.assertTrue(self.a.turmas.exists())
        self.assertEqual(Aula.objects.get().status, 'agendada')

    def test_composicao_nao_muda_conflitos_de_aula_existente(self):
        aula = self.criar(self.coletiva)
        outra = aluno(self.curso)
        r = self.client.patch(f'/turmas/{self.t.pk}/', {'alunos': [outra.pk, self.b.pk]}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.post('/aulas/', self.segunda).status_code, 400)
        self.criar(self.segunda, aluno=outra.pk)
        self.assertEqual(set(aula.frequencias.values_list('aluno_id', flat=True)), {self.a.pk, self.b.pk})

    def test_horarios_proprios_e_isolamento(self):
        self.docente()
        r = self.client.post(HORAS, {'professor': self.p.pk, 'dia_semana': 'ter', 'horario': '11:00'})
        self.assertEqual(r.status_code, 201, r.data)
        url = HORAS + str(r.data['id']) + '/'
        self.assertEqual(self.client.patch(url, {'horario': '11:15'}).status_code, 200)
        self.assertEqual(self.client.patch(url, {'professor': self.q.pk}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual([h['id'] for h in self.client.get(HORAS).data], [self.h.pk])
        self.assertEqual(self.client.delete(HORAS + str(self.outro.pk) + '/').status_code, 404)
        dados = dict(professor=self.q.pk, data='2027-01-05', tipo='extra',
                     hora_inicio='09:00', hora_fim='12:00', motivo='Reposição')
        self.assertEqual(self.client.post(EXCECOES, dados).status_code, 403)
        self.assertEqual(self.client.post(EXCECOES, dict(dados, professor=self.p.pk)).status_code, 201)
        self.assertEqual(self.client.get(DISP, dados).status_code, 403)

    def test_domingo_nao_oferece_nem_aceita_extra_ou_remarcacao(self):
        dados = dict(professor=self.p.pk, data='2027-01-03', tipo='extra',
                     hora_inicio='09:00', hora_fim='12:00', motivo='Legado')
        self.assertEqual(self.client.post(EXCECOES, dados).status_code, 400)
        ExcecaoDisponibilidade.objects.create(professor_id=self.p.pk, data=dados['data'], tipo='extra',
                                             hora_inicio=time(9), hora_fim=time(12), motivo='Legado')
        self.assertEqual(self.client.get(DISP, {'professor': self.p.pk, 'data': dados['data']}).data, [])
        alteracao = dict(data=dados['data'], horario=None)
        self.assertEqual(self.client.post('/aulas/', dict(self.dados, **alteracao), format='json').status_code, 400)
        aula = self.criar()
        self.assertEqual(self.client.patch(f'/aulas/{aula.pk}/', alteracao, format='json').status_code, 400)
        self.assertEqual(self.client.post(HORAS, dict(professor=self.p.pk, dia_semana='dom', horario='09:00')).status_code, 400)

    def test_horario_protegido_bloqueio_e_serie(self):
        self.recorrencia()
        self.criar(data='2027-01-04')
        url = HORAS + str(self.h.pk) + '/'
        for r in (self.client.patch(url, {'ativo': False}), self.client.delete(url)):
            self.assertEqual(r.status_code, 400)
            self.assertTrue({'aulas', 'turmas', 'recorrências'} <= r.data.keys())
        r = self.client.post(EXCECOES, dict(professor=self.p.pk, data='2027-01-04', tipo='bloqueio',
                                             hora_inicio='09:30', hora_fim='11:00', motivo='Viagem'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('aulas', r.data)
        self.assertIn('recorrências', r.data)
        self.assertEqual(self.client.patch(f'/api/professores/{self.p.pk}/', {'cursos': []}, format='json').status_code, 400)

    def test_extra_usada_nao_pode_ser_retirada(self):
        extra = ExcecaoDisponibilidade.objects.create(professor=self.p, data=date(2027, 1, 5), tipo='extra',
                                                     hora_inicio=time(9), hora_fim=time(12), motivo='Ensaio')
        self.criar(data='2027-01-05', horario=None)
        url = EXCECOES + str(extra.pk) + '/'
        self.assertEqual(self.client.patch(url, {'hora_inicio': '09:30'}).status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 400)

    def test_status_cancelamento_e_historico(self):
        aula = self.criar(observacoes='Ensaio')
        url = f'/aulas/{aula.pk}/'
        self.assertEqual(self.client.patch(url, {'status': 'realizada', 'data': '2026-11-09'}).status_code, 400)
        self.client.patch(url, {'status': 'realizada'})
        freq = aula.frequencias.get()
        self.client.patch(f'/frequencias-aulas/{freq.pk}/', {'status': 'presente'})
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'cancelada'}).status_code, 400)
        self.assertEqual(self.client.delete(url, {'confirmar_cancelamento': True}, format='json').status_code, 204)
        aula.refresh_from_db()
        self.assertEqual((aula.status, aula.status_anterior, aula.observacoes), ('cancelada', 'realizada', 'Ensaio'))
        self.assertIsNotNone(aula.cancelada_em)
        self.assertIn(self.usuario.username, aula.cancelada_por)
        self.assertEqual(aula.frequencias.get().status, 'presente')
        self.assertEqual(self.client.patch(url, {'status': 'agendada'}).status_code, 400)
        self.assertEqual(self.client.get('/aulas/', {'status': 'realizada'}).data, [])
        self.criar()

    def test_frequencias_por_professor_e_modalidade(self):
        propria = self.criar()
        coletiva = self.criar(self.coletiva, data='2026-11-09')
        alheia = self.criar(self.segunda, data='2026-11-16')
        self.docente()
        for aula in (propria, coletiva):
            for freq in aula.frequencias.all():
                self.assertEqual(self.client.patch(f'/frequencias-aulas/{freq.pk}/', {'status': 'presente'}).status_code, 200)
            self.assertEqual(self.client.delete(f'/aulas/{aula.pk}/').status_code, 403)
        self.assertEqual(self.client.patch(f'/frequencias-aulas/{alheia.frequencias.get().pk}/', {'status': 'falta'}).status_code, 404)
        self.assertEqual(coletiva.frequencias.filter(status='presente').count(), 2)

    def test_homologacao_experimental(self):
        exp = aluno(self.curso, 'Lia', experimental=True, valor_mensalidade='135')
        url = f'/api/alunos/{exp.pk}/efetivar/'
        self.assertEqual(self.client.post(url).status_code, 400)
        r = self.client.post(HORAS, dict(professor=self.p.pk, horario='11:00', dia_semana='seg'), format='json')
        aula = self.criar(aluno=exp.pk, tipo='experimental', hora_inicio='11:00', horario=r.data['id'])
        self.assertEqual(self.client.post(url).status_code, 400)
        self.client.patch(f'/aulas/{aula.pk}/', {'status': 'realizada'})
        self.docente()
        self.assertEqual(self.client.patch(f'/frequencias-aulas/{aula.frequencias.get().pk}/', {'status': 'presente'}).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 403)
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())
        self.client.force_login(self.usuario)
        self.assertTrue(self.client.post(url).data['efetivado'])
        self.assertFalse(self.client.post(url).data['efetivado'])
        self.assertEqual(Mensalidade.objects.get(aluno=exp).valor, 135)
        aula.refresh_from_db()
        self.assertEqual((aula.tipo, aula.status, aula.hora_fim), ('experimental', 'realizada', time(11, 30)))
        self.criar(tipo='experimental')
        self.a.refresh_from_db()
        self.assertFalse(self.a.experimental)


    def test_cancelamento_nao_autoriza_efetivacao_ou_edicao_de_historico(self):
        exp = aluno(self.curso, experimental=True)
        aula = self.criar(aluno=exp.pk, tipo='experimental', observacoes='Experimental')
        url = f'/aulas/{aula.pk}/'
        self.client.patch(url, {'status': 'realizada'})
        dados = {'status': 'cancelada', 'confirmar_cancelamento': True}
        r = self.client.patch(url, dict(dados, observacoes=''), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.patch(url, dados, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/alunos/{exp.pk}/efetivar/').status_code, 400)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())

    def test_admin_somente_leitura_e_efetivacao_sem_aula(self):
        from django.contrib.auth.models import User
        tecnico = User.objects.create_superuser(username='tecnico')
        self.client.force_login(tecnico)
        exp = aluno(self.curso, experimental=True)
        self.client.post('/admin/core/aluno/', {'action': 'efetivar_selecionados', '_selected_action': [exp.pk]})
        exp.refresh_from_db()
        self.assertTrue(exp.experimental)
        self.assertFalse(Mensalidade.objects.filter(aluno=exp).exists())
        for modelo in ('aula', 'turma', 'frequenciaaula', 'recorrenciaaula', 'professor'):
            self.assertEqual(self.client.get(f'/admin/core/{modelo}/add/').status_code, 403)

    def test_consulta_e_agendamento_rejeitam_curso_incompativel(self):
        outro = Curso.objects.create(nome='Canto')
        dados = dict(self.dados, curso=outro.pk)
        self.assertEqual(self.client.get(DISP, dados).data, [])
        self.assertEqual(self.client.post('/aulas/', dados).status_code, 400)

    def test_turma_nao_pode_introduzir_sobreposicao_entre_series(self):
        terceiro = aluno(self.curso)
        self.recorrencia(aluno=None, turma=self.t.pk)
        self.recorrencia(aluno=terceiro.pk, horario=self.outro.pk)
        r = self.client.patch(f'/turmas/{self.t.pk}/', {'alunos': [self.a.pk, self.b.pk, terceiro.pk]}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.t.alunos.filter(pk=terceiro.pk).exists())

    def test_bloqueio_entre_previa_e_geracao_revalida(self):
        self.recorrencia()
        self.assertTrue(self.client.get(PREVIA, MES).data['pode_gerar'])
        self.criar(self.segunda)
        self.assertEqual(self.client.post(GERAR, MES).status_code, 400)
        self.assertEqual(Aula.objects.count(), 1)


class ConcorrenciaAgendaTests(Escola, TransactionTestCase):
    def disputa(self, primeira, segunda):
        self.assertEqual(connection.vendor, 'postgresql')
        barreira = Barrier(2, timeout=10)

        def executar(operacao):
            pid = None

            def sincronizar(execute, sql, params, many, context):
                nonlocal pid
                if pid is None and 'pg_advisory_xact_lock' in sql:
                    self.assertTrue(connection.in_atomic_block)
                    pid = connection.connection.info.backend_pid
                    barreira.wait()
                return execute(sql, params, many, context)

            try:
                client = APIClient()
                client.force_login(self.usuario)
                with connection.execute_wrapper(sincronizar):
                    resultado = operacao(client)
                self.assertIsNotNone(pid)
                return pid, resultado
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(executar, [primeira, segunda])
        self.assertNotEqual(a[0], b[0])
        return a[1], b[1]

    def agendar(self, dados):
        return lambda c: c.post('/aulas/', dados, format='json')

    def test_mesmo_professor(self):
        r = self.disputa(self.agendar(self.dados), self.agendar(dict(self.dados, aluno=self.b.pk)))
        self.assertCountEqual([x.status_code for x in r], [201, 400])
        self.assertEqual(Aula.objects.count(), 1)

    def test_mesmo_aluno(self):
        r = self.disputa(self.agendar(self.dados), self.agendar(self.segunda))
        self.assertCountEqual([x.status_code for x in r], [201, 400])
        self.assertEqual(Aula.objects.count(), 1)

    def test_coletiva_contra_individual(self):
        r = self.disputa(self.agendar(self.coletiva), self.agendar(dict(self.segunda, aluno=self.b.pk)))
        self.assertCountEqual([x.status_code for x in r], [201, 400])
        self.assertEqual(Aula.objects.count(), 1)

    def test_remarcacao_contra_individual(self):
        aula = self.criar(self.coletiva, data='2026-11-09')
        r = self.disputa(lambda c: c.patch(f'/aulas/{aula.pk}/', {'data': self.dados['data']}),
                         self.agendar(self.segunda))
        self.assertEqual(sum(x.status_code == 400 for x in r), 1)
        self.assertEqual(Aula.objects.filter(data=self.dados['data']).count(), 1)

    def test_geracao_simultanea(self):
        self.recorrencia()
        a, b = self.disputa(lambda c: c.post(GERAR, MES), lambda c: c.post(GERAR, MES))
        self.assertCountEqual([a.data['aulas_criadas'], b.data['aulas_criadas']], [0, 5])
        self.assertEqual(Aula.objects.count(), 5)
        self.assertEqual(Aula.objects.filter(cortesia=True).count(), 1)

    def test_geracao_contra_agendamento(self):
        self.recorrencia()
        r = self.disputa(lambda c: c.post(GERAR, MES), self.agendar(self.segunda))
        self.assertCountEqual([x.status_code for x in r], [201, 400])
        self.assertEqual(Aula.objects.filter(data=self.dados['data']).count(), 1)
        self.assertIn(Aula.objects.count(), [1, 5])
