from datetime import date, time, timedelta

from uuid import uuid4
from django.utils import timezone
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import (
    Aluno,
    Aula,
    Curso,
    ExcecaoDisponibilidade,
    HorarioProfessor,
    Mensalidade,
    Professor,
    RecorrenciaAula,
)
from .serializers import AulaSerializer


class TesteAutenticado(APITestCase):
    def setUp(self):
        from django.contrib.auth.models import Group, User
        from .access import GRUPOS, ADMIN
        user = User.objects.create_user(username='operador')
        user.groups.add(Group.objects.get(name=GRUPOS[ADMIN]))
        self.client.force_login(user)


class AulaAgendamentoTests(TesteAutenticado):
    def setUp(self):
        super().setUp()
        self.curso = Curso.objects.create(nome="Bateria")
        self.professor = Professor.objects.create(
            nome="Professor de teste",
            ativo=True,
        )
        self.professor.cursos.add(self.curso)

        self.aluno = Aluno.objects.create(
            nome="Aluno de teste",
            curso=self.curso,
            data_nascimento=date(2000, 1, 1),
            telefone="21999999999",
            email="aluno@example.com",
            endereco="Rua de teste",
            valor_mensalidade="190.00",
            dia_vencimento=10,
            ativo=True,
            experimental=False,
        )

        # 02/11/2026 é uma segunda-feira.
        self.data_aula = date(2026, 11, 2)
        self.horario = HorarioProfessor.objects.create(
            professor=self.professor,
            dia_semana="seg",
            horario=time(9, 0),
            ativo=True,
        )

    def payload(self, **overrides):
        data = {
            "aluno": self.aluno.pk,
            "professor": self.professor.pk,
            "curso": self.curso.pk,
            "horario": self.horario.pk,
            "data": self.data_aula.isoformat(),
            "hora_inicio": "09:00:00",
            "tipo": "regular",
            "status": "agendada",
            "observacoes": "",
        }
        data.update(overrides)
        return data

    def criar_aula(self, **overrides):
        serializer = AulaSerializer(data=self.payload(**overrides))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer.save()

    def test_agenda_aula_regular_com_duracao_de_60_minutos(self):
        aula = self.criar_aula()

        self.assertEqual(aula.hora_fim, time(10, 0))
        self.assertEqual(aula.dia_semana, "seg")
        self.assertEqual(aula.status, "agendada")

    def test_agenda_aula_experimental_com_duracao_de_30_minutos(self):
        aula = self.criar_aula(tipo="experimental")

        self.assertEqual(aula.hora_fim, time(9, 30))

    def test_impede_conflito_de_horario_do_mesmo_professor(self):
        self.criar_aula()

        outro_aluno = Aluno.objects.create(
            nome="Outro aluno",
            curso=self.curso,
            data_nascimento=date(2001, 1, 1),
            telefone="21988888888",
            endereco="Outra rua",
            valor_mensalidade="190.00",
            dia_vencimento=10,
        )
        serializer = AulaSerializer(data=self.payload(aluno=outro_aluno.pk))

        self.assertFalse(serializer.is_valid())
        self.assertIn("já possui uma aula", str(serializer.errors))

    def test_impede_conflito_de_horario_do_mesmo_aluno(self):
        self.criar_aula()
        outro_horario = HorarioProfessor.objects.create(
            professor=self.professor,
            dia_semana="seg",
            horario=time(9, 30),
        )
        serializer = AulaSerializer(data=self.payload(
            horario=outro_horario.pk,
            hora_inicio="09:30:00",
        ))

        self.assertFalse(serializer.is_valid())
        self.assertIn("já possui uma aula", str(serializer.errors))

    def test_respeita_bloqueio_de_disponibilidade(self):
        ExcecaoDisponibilidade.objects.create(
            professor=self.professor,
            data=self.data_aula,
            hora_inicio=time(9, 30),
            hora_fim=time(10, 30),
            tipo="bloqueio",
            motivo="Compromisso",
        )
        serializer = AulaSerializer(data=self.payload())

        self.assertFalse(serializer.is_valid())
        self.assertIn("bloqueio", str(serializer.errors).lower())

    def test_permite_agendamento_em_disponibilidade_extra(self):
        ExcecaoDisponibilidade.objects.create(
            professor=self.professor,
            data=self.data_aula,
            hora_inicio=time(14, 0),
            hora_fim=time(16, 0),
            tipo="extra",
            motivo="Reposição",
        )
        aula = self.criar_aula(
            horario=None,
            hora_inicio="14:00:00",
        )

        self.assertIsNone(aula.horario_id)
        self.assertEqual(aula.hora_fim, time(15, 0))

    def test_impede_agendamento_sem_horario_ou_disponibilidade_extra(self):
        serializer = AulaSerializer(data=self.payload(
            horario=None,
            hora_inicio="14:00:00",
        ))

        self.assertFalse(serializer.is_valid())
        self.assertIn("extraordinária", str(serializer.errors).lower())

    def test_rejeita_aluno_inativo(self):
        self.aluno.ativo = False
        self.aluno.save(update_fields=["ativo"])
        serializer = AulaSerializer(data=self.payload())

        self.assertFalse(serializer.is_valid())
        self.assertIn("aluno inativo", str(serializer.errors).lower())

    def test_rejeita_professor_inativo(self):
        self.professor.ativo = False
        self.professor.save(update_fields=["ativo"])
        serializer = AulaSerializer(data=self.payload())

        self.assertFalse(serializer.is_valid())
        self.assertIn("professor inativo", str(serializer.errors).lower())

    def test_rejeita_professor_sem_vinculo_com_o_curso(self):
        outro_curso = Curso.objects.create(nome="Violão")
        serializer = AulaSerializer(data=self.payload(curso=outro_curso.pk))

        self.assertFalse(serializer.is_valid())
        self.assertIn("não está vinculado", str(serializer.errors).lower())

    def test_rejeita_horario_semanal_inativo(self):
        self.horario.ativo = False
        self.horario.save(update_fields=["ativo"])
        serializer = AulaSerializer(data=self.payload())

        self.assertFalse(serializer.is_valid())
        self.assertIn("inativo", str(serializer.errors).lower())

    def test_cancelamento_preserva_aula_no_historico(self):
        aula = self.criar_aula()

        response = self.client.delete(
            reverse("aula-detail", kwargs={"pk": aula.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        aula.refresh_from_db()
        self.assertEqual(aula.status, "cancelada")
        self.assertTrue(Aula.objects.filter(pk=aula.pk).exists())


    def test_filtra_aulas_por_professor_aluno_e_status(self):
        aula = self.criar_aula()
        aula.status = "realizada"
        aula.save(update_fields=["status"])

        outro_professor = Professor.objects.create(
            nome="Outro professor",
            ativo=True,
        )
        outro_professor.cursos.add(self.curso)

        outro_aluno = Aluno.objects.create(
            nome="Outro aluno",
            curso=self.curso,
            data_nascimento=date(2001, 1, 1),
            telefone="21988888888",
            endereco="Outra rua",
            valor_mensalidade="190.00",
            dia_vencimento=10,
        )
        outro_horario = HorarioProfessor.objects.create(
            professor=outro_professor,
            dia_semana="seg",
            horario=time(9, 0),
        )
        serializer = AulaSerializer(data={
            **self.payload(),
            "aluno": outro_aluno.pk,
            "professor": outro_professor.pk,
            "horario": outro_horario.pk,
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        segunda_aula = serializer.save()

        resposta_professor = self.client.get(
            reverse("aula-list"),
            {"professor": self.professor.pk},
        )
        self.assertEqual(resposta_professor.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in resposta_professor.data], [aula.pk])

        resposta_aluno = self.client.get(
            reverse("aula-list"),
            {"aluno": self.aluno.pk},
        )
        self.assertEqual([item["id"] for item in resposta_aluno.data], [aula.pk])

        resposta_status = self.client.get(
            reverse("aula-list"),
            {"status": "agendada"},
        )
        self.assertEqual(
            [item["id"] for item in resposta_status.data],
            [segunda_aula.pk],
        )

    def test_filtra_aulas_por_intervalo_de_datas(self):
        primeira_aula = self.criar_aula()
        segunda_data = date(2026, 11, 9)
        segunda_aula = self.criar_aula(data=segunda_data.isoformat())

        resposta = self.client.get(
            reverse("aula-list"),
            {
                "data_inicio": "2026-11-02",
                "data_fim": "2026-11-02",
            },
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["id"] for item in resposta.data],
            [primeira_aula.pk],
        )
        self.assertNotIn(
            segunda_aula.pk,
            [item["id"] for item in resposta.data],
        )

    def test_rejeita_intervalo_de_datas_invertido(self):
        resposta = self.client.get(
            reverse("aula-list"),
            {
                "data_inicio": "2026-11-10",
                "data_fim": "2026-11-02",
            },
        )

        self.assertEqual(
            resposta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("data_inicio", resposta.data)

    def test_rejeita_data_em_formato_invalido(self):
        resposta = self.client.get(
            reverse("aula-list"),
            {"data_inicio": "02-11-2026"},
        )

        self.assertEqual(
            resposta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("data_inicio", resposta.data)

    def test_paginacao_sob_demanda_preserva_lista_padrao(self):
        for semana in range(21):
            data_aula = date(2026, 11, 2) + timedelta(weeks=semana)
            self.criar_aula(data=data_aula.isoformat())

        resposta_padrao = self.client.get(reverse("aula-list"))
        self.assertIsInstance(resposta_padrao.data, list)
        self.assertEqual(len(resposta_padrao.data), 21)

        resposta_paginada = self.client.get(
            reverse("aula-list"),
            {"page": 1, "page_size": 10},
        )

        self.assertEqual(resposta_paginada.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta_paginada.data["count"], 21)
        self.assertEqual(len(resposta_paginada.data["results"]), 10)
        self.assertIsNotNone(resposta_paginada.data["next"])




class RecorrenciaAulaTests(TesteAutenticado):
    def setUp(self):
        super().setUp()
        self.curso = Curso.objects.create(nome='Bateria')
        self.professor = Professor.objects.create(nome='Professor de teste', ativo=True)
        self.professor.cursos.add(self.curso)
        self.aluno = Aluno.objects.create(
            nome='Aluno de teste', curso=self.curso,
            data_nascimento=date(2000, 1, 1), telefone='21999999999',
            email='aluno@example.com', endereco='Rua de teste',
            valor_mensalidade='190.00', dia_vencimento=10,
            ativo=True, experimental=False,
        )
        self.horario = HorarioProfessor.objects.create(
            professor=self.professor, dia_semana='seg',
            horario=time(9, 0), ativo=True,
        )
    def criar_recorrencia(self, **overrides):
        dados = {
            'aluno': self.aluno.pk,
            'horario': self.horario.pk,
            'data_inicio': date(2026, 11, 1).isoformat(),
            'ativo': True,
        }
        dados.update(overrides)
        response = self.client.post(
            reverse('recorrencia-aula-list'),
            dados,
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response.data

    def test_cadastra_recorrencia_semanal(self):
        dados = self.criar_recorrencia()
        self.assertEqual(dados['aluno'], self.aluno.pk)
        self.assertEqual(dados['horario'], self.horario.pk)
        self.assertEqual(dados['dia_semana'], 'seg')

    def test_nao_permite_recorrencia_duplicada_ativa(self):
        self.criar_recorrencia()
        response = self.client.post(
            reverse('recorrencia-aula-list'),
            {
                'aluno': self.aluno.pk,
                'horario': self.horario.pk,
                'data_inicio': '2026-11-01',
                'ativo': True,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_gera_quatro_aulas_e_quinta_como_cortesia(self):
        self.criar_recorrencia()
        response = self.client.post(
            reverse('gerar-aulas-recorrentes'),
            {'mes': '2026-11'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        aulas = Aula.objects.filter(recorrencia__isnull=False).order_by('data')
        self.assertEqual(aulas.count(), 5)
        self.assertEqual(aulas.filter(cortesia=True).count(), 1)
        self.assertEqual(
            list(aulas.filter(cortesia=True).values_list('data', flat=True)),
            [date(2026, 11, 30)],
        )

    def test_geracao_de_recorrencias_e_idempotente(self):
        self.criar_recorrencia()
        url = reverse('gerar-aulas-recorrentes')
        primeira = self.client.post(url, {'mes': '2026-11'}, format='json')
        segunda = self.client.post(url, {'mes': '2026-11'}, format='json')
        self.assertEqual(primeira.data['aulas_criadas'], 5)
        self.assertEqual(segunda.data['aulas_criadas'], 0)
        self.assertEqual(segunda.data['aulas_ja_existentes'], 5)

    def test_nao_gera_aulas_antes_do_inicio_da_recorrencia(self):
        self.criar_recorrencia(data_inicio='2026-11-10')
        response = self.client.post(
            reverse('gerar-aulas-recorrentes'),
            {'mes': '2026-11'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['aulas_criadas'], 3)
        self.assertEqual(
            Aula.objects.filter(recorrencia__isnull=False, cortesia=True).count(),
            0,
        )

    def test_rejeita_mes_em_formato_invalido(self):
        response = self.client.post(
            reverse('gerar-aulas-recorrentes'),
            {'mes': '11/2026'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class StatusMensalidadeTests(TesteAutenticado):
    def test_mensalidade_vencida_aparece_atrasada_sem_bloquear_aluno(self):
        curso = Curso.objects.create(nome='Violão')
        aluno = Aluno.objects.create(
            nome='Aluno com mensalidade vencida',
            curso=curso,
            data_nascimento=date(2000, 1, 1),
            telefone='21999999999',
            endereco='Rua de teste',
            valor_mensalidade='190.00',
            dia_vencimento=10,
        )
        mensalidade = Mensalidade.objects.get(aluno=aluno)
        mensalidade.data_vencimento = timezone.localdate() - timedelta(days=1)
        mensalidade.save(update_fields=['data_vencimento'])

        resposta = self.client.get('/api/mensalidades/')

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        mensalidade.refresh_from_db()
        self.assertEqual(mensalidade.status, 'atrasado')
        self.assertTrue(aluno.ativo)


class TurmaAulaTests(TesteAutenticado):
    def setUp(self):
        super().setUp()
        from .models import Turma
        self.curso = Curso.objects.create(nome='Violão')
        self.professor = Professor.objects.create(nome='Professor')
        self.professor.cursos.add(self.curso)
        self.horario = HorarioProfessor.objects.create(professor=self.professor, dia_semana='seg', horario=time(14))
        self.alunos = [Aluno.objects.create(
            nome=f'Aluno {i}', curso=self.curso, data_nascimento=date(2000, 1, 1),
            telefone='21999999999', endereco='Rua', valor_mensalidade='190.00',
            dia_vencimento=10,
        ) for i in range(3)]
        self.turma = Turma.objects.create(nome='Violão coletivo', curso=self.curso, horario=self.horario)
        self.turma.alunos.set(self.alunos[:2])
        self.payload = {
            'confirmar_retroativo': True,
            'turma': self.turma.pk, 'professor': self.professor.pk,
            'curso': self.curso.pk, 'horario': self.horario.pk,
            'data': '2026-11-02', 'hora_inicio': '14:00',
            'tipo': 'regular', 'status': 'agendada',
        }

    def criar_aula(self):
        resposta = self.client.post(reverse('aula-list'), self.payload, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        return resposta.data

    def test_turma_cria_uma_aula_com_frequencia_por_aluno(self):
        dados = self.criar_aula()
        self.assertEqual(Aula.objects.count(), 1)
        self.assertEqual(dados['modalidade'], 'turma')
        self.assertIsNone(dados['aluno'])
        self.assertEqual(len(dados['frequencias']), 2)
        self.assertEqual(self.alunos[0].modalidade, 'turma')
        self.assertEqual(self.alunos[2].modalidade, 'individual')

    def test_frequencia_individual_e_historico_da_turma(self):
        dados = self.criar_aula()
        frequencia = dados['frequencias'][0]
        resposta = self.client.patch(reverse('frequencia-aula-detail', args=[frequencia['id']]), {'status': 'falta'}, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.turma.alunos.set(self.alunos[1:])
        aula = Aula.objects.get(pk=dados['id'])
        self.assertEqual(aula.frequencias.count(), 2)
        self.assertEqual(aula.frequencias.get(pk=frequencia['id']).status, 'falta')
        self.assertFalse(aula.frequencias.filter(aluno=self.alunos[2]).exists())

    def test_conflito_professor_com_turma(self):
        self.criar_aula()
        payload = {**self.payload, 'turma': None, 'aluno': self.alunos[2].pk}
        resposta = self.client.post(reverse('aula-list'), payload, format='json')
        self.assertEqual(resposta.status_code, 400)

    def test_conflito_participante_com_outro_professor(self):
        self.criar_aula()
        outro = Professor.objects.create(nome='Outro')
        outro.cursos.add(self.curso)
        horario = HorarioProfessor.objects.create(professor=outro, dia_semana='seg', horario=time(14))
        payload = {**self.payload, 'turma': None, 'aluno': self.alunos[0].pk,
                   'professor': outro.pk, 'horario': horario.pk}
        resposta = self.client.post(reverse('aula-list'), payload, format='json')
        self.assertEqual(resposta.status_code, 400)
        resposta = self.client.get(reverse('disponibilidade-professor'), {
            'professor': outro.pk, 'aluno': self.alunos[0].pk, 'data': '2026-11-02',
        })
        self.assertEqual(resposta.data, [])

    def test_filtra_aula_coletiva_por_participante(self):
        dados = self.criar_aula()
        resposta = self.client.get(reverse('aula-list'), {'aluno': self.alunos[0].pk})
        self.assertEqual([a['id'] for a in resposta.data], [dados['id']])

    def test_recorrencia_coletiva_idempotente_com_cortesia(self):
        resposta = self.client.post(reverse('recorrencia-aula-list'), {
            'turma': self.turma.pk, 'horario': self.horario.pk,
            'data_inicio': '2026-11-01',
        }, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        url = reverse('gerar-aulas-recorrentes')
        resposta = self.client.post(url, {'mes': '2026-11'}, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        self.assertEqual(resposta.data['aulas_criadas'], 5)
        self.assertEqual(Aula.objects.filter(turma=self.turma, cortesia=True).count(), 1)
        self.assertEqual(sum(a.frequencias.count() for a in Aula.objects.all()), 10)
        resposta = self.client.post(url, {'mes': '2026-11'}, format='json')
        self.assertEqual(resposta.data['aulas_criadas'], 0)

    def test_rejeita_turma_com_aluno_de_outro_curso(self):
        self.alunos[2].curso = Curso.objects.create(nome='Piano')
        self.alunos[2].save(update_fields=['curso'])
        resposta = self.client.patch(reverse('turma-detail', args=[self.turma.pk]), {
            'alunos': [self.alunos[0].pk, self.alunos[2].pk],
        }, format='json')
        self.assertEqual(resposta.status_code, 400)

    def test_rejeita_aula_com_aluno_e_turma(self):
        resposta = self.client.post(reverse('aula-list'), {
            **self.payload, 'aluno': self.alunos[0].pk,
        }, format='json')
        self.assertEqual(resposta.status_code, 400)

    def test_rejeita_turma_com_um_participante(self):
        self.turma.alunos.set(self.alunos[:1])
        resposta = self.client.post(reverse('aula-list'), self.payload, format='json')
        self.assertEqual(resposta.status_code, 400)


class FinanceiroTests(TesteAutenticado):
    def setUp(self):
        super().setUp()
        from .models import ConfiguracaoFinanceira
        self.config = ConfiguracaoFinanceira.atual()
        self.curso = Curso.objects.create(nome='Piano')

    def aluno(self, nome='Aluno', **kwargs):
        return Aluno.objects.create(**{
            'nome': nome, 'curso': self.curso, 'data_nascimento': date(2000, 1, 1),
            'telefone': '21999999999', 'endereco': 'Rua', 'dia_vencimento': 10,
            **kwargs,
        })

    def cobranca(self, tipo='unico', taxa='2.00', vencimento=date(2026, 1, 10), valor='200.00'):
        aluno = self.aluno(experimental=True)
        return Mensalidade.objects.create(aluno=aluno, mes_referencia='2026-01',
            data_vencimento=vencimento, valor=valor, juros_percentual=taxa, juros_tipo=tipo)

    def pagar(self, mensalidade, valor, data):
        from .models import Pagamento
        return Pagamento.objects.create(mensalidade=mensalidade, valor_pago=valor,
            data_pagamento=data, forma_pagamento='pix')

    def test_configuracao_preserva_valores_e_juros_anteriores(self):
        self.config.juros_percentual = '2.00'
        self.config.save()
        aluno = self.aluno()
        antiga = Mensalidade.objects.get(aluno=aluno)
        resposta = self.client.patch(reverse('configuracao-financeira'), {
            'valor_individual': '220.00', 'juros_percentual': '3.00', 'juros_tipo': 'diario',
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        from .services import criar_mensalidade
        proximo_mes = (timezone.localdate().replace(day=28) + timedelta(days=4)).replace(day=1)
        nova, criada = criar_mensalidade(aluno, proximo_mes)
        self.assertTrue(criada)
        antiga.refresh_from_db()
        self.assertEqual(str(antiga.valor), '200.00')
        self.assertEqual(str(antiga.juros_percentual), '2.0000')
        self.assertEqual(antiga.juros_tipo, 'unico')
        self.assertEqual(str(nova.valor), '220.00')
        self.assertEqual(nova.juros_tipo, 'diario')

    def test_geracao_para_todos_sem_duplicar_e_ignora_experimentais(self):
        primeiro = self.aluno('A')
        segundo = self.aluno('B', valor_mensalidade='175.00')
        self.aluno('Experimental', experimental=True)
        self.aluno('Inativo', ativo=False)
        proximo_mes = (timezone.localdate().replace(day=28) + timedelta(days=4)).replace(day=1)
        payload = {'mes': proximo_mes.strftime('%Y-%m')}
        primeira = self.client.post(reverse('gerar-mensalidades'), payload, format='json')
        segunda = self.client.post(reverse('gerar-mensalidades'), payload, format='json')
        self.assertEqual(primeira.status_code, 201, primeira.data)
        self.assertEqual(primeira.data['mensalidades_criadas'], 2)
        self.assertEqual(segunda.data['mensalidades_ja_existentes'], 2)
        self.assertEqual(segunda.data['mensalidades_criadas'], 0)
        self.assertEqual(str(Mensalidade.objects.get(aluno=segundo, mes_referencia=payload['mes']).valor), '175.00')

    def test_turma_inicial_usa_preco_coletivo(self):
        from .models import Turma
        self.config.valor_turma = '140.00'
        self.config.save()
        professor = Professor.objects.create(nome='Professor')
        professor.cursos.add(self.curso)
        horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario=time(10))
        turma = Turma.objects.create(nome='Piano coletivo', curso=self.curso, horario=horario)
        resposta = self.client.post('/api/alunos/', {
            'nome': 'Aluno coletivo', 'curso': self.curso.pk, 'data_nascimento': '2000-01-01',
            'telefone': '21999999999', 'endereco': 'Rua', 'dia_vencimento': 10, 'turma_inicial': turma.pk,
        }, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        mensalidade = Mensalidade.objects.get(aluno_id=resposta.data['id'])
        self.assertEqual(mensalidade.modalidade, 'turma')
        self.assertEqual(str(mensalidade.valor), '140.00')

    def test_turma_sem_preco_configurado_nao_cria_cobranca_nem_aluno(self):
        from .models import Turma
        professor = Professor.objects.create(nome='Professor')
        professor.cursos.add(self.curso)
        horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario=time(10))
        turma = Turma.objects.create(nome='Piano coletivo', curso=self.curso, horario=horario)
        resposta = self.client.post('/api/alunos/', {
            'nome': 'Sem preco', 'curso': self.curso.pk, 'data_nascimento': '2000-01-01',
            'telefone': '21999999999', 'endereco': 'Rua', 'dia_vencimento': 10, 'turma_inicial': turma.pk,
        }, format='json')
        self.assertEqual(resposta.status_code, 400, resposta.data)
        self.assertFalse(Aluno.objects.filter(nome='Sem preco').exists())

    def test_juros_unicos_sobre_saldo_antes_do_vencimento(self):
        m = self.cobranca()
        self.pagar(m, '100.00', date(2026, 1, 9))
        self.assertEqual(str(m.resumo_financeiro(date(2026, 1, 10))['valor_juros']), '0.00')
        self.assertEqual(str(m.resumo_financeiro(date(2026, 3, 15))['valor_juros']), '2.00')

    def test_juros_diarios_sem_capitalizar_e_pagamento_intermediario(self):
        m = self.cobranca(tipo='diario', taxa='1.00')
        self.pagar(m, '100.00', date(2026, 1, 12))
        resumo = m.resumo_financeiro(date(2026, 1, 14))
        self.assertEqual(str(resumo['valor_juros']), '6.00')
        self.assertEqual(str(resumo['saldo_pendente']), '106.00')

    def test_juros_mensais_com_pagamento_intermediario(self):
        m = self.cobranca(tipo='mensal', taxa='2.00')
        self.pagar(m, '100.00', date(2026, 1, 20))
        self.assertEqual(str(m.resumo_financeiro(date(2026, 2, 10))['valor_juros']), '4.00')
        self.assertEqual(str(m.resumo_financeiro(date(2026, 2, 11))['valor_juros']), '6.00')
        self.assertEqual(str(m.resumo_financeiro(date(2026, 3, 11))['valor_juros']), '8.00')

    def test_pagamento_integral_interrompe_juros_futuros(self):
        m = self.cobranca(tipo='diario', taxa='1.00')
        self.pagar(m, '204.00', date(2026, 1, 12))
        resumo = m.resumo_financeiro(date(2026, 4, 1))
        self.assertEqual(str(resumo['valor_juros']), '4.00')
        self.assertEqual(resumo['status'], 'pago')

    def test_remocao_de_juros_nao_remove_multas(self):
        m = self.cobranca(vencimento=timezone.localdate() - timedelta(days=1))
        resposta = self.client.post(reverse('multas-mensalidade', args=[m.pk]), {
            'valor': '30.00', 'motivo': 'Danos ao equipamento',
        }, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        resposta = self.client.post(reverse('remover-juros', args=[m.pk]))
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['valor_juros'], '0.00')
        self.assertEqual(resposta.data['valor_multas'], '30.00')
        self.assertEqual(resposta.data['saldo_pendente'], '230.00')
        self.assertFalse(resposta.data['pode_remover_juros'])
        self.assertEqual(self.client.post(reverse('remover-juros', args=[m.pk])).status_code, 400)

    def test_nao_remove_juros_de_mensalidade_em_dia(self):
        m = Mensalidade.objects.get(aluno=self.aluno())
        m.data_vencimento = timezone.localdate() + timedelta(days=5)
        m.save(update_fields=['data_vencimento'])
        self.assertEqual(self.client.post(reverse('remover-juros', args=[m.pk])).status_code, 400)

    def test_negociacao_individual_e_edicao_de_juros(self):
        m = self.cobranca(vencimento=timezone.localdate() - timedelta(days=1))
        resposta = self.client.patch(reverse('detalhe-mensalidade', args=[m.pk]), {
            'valor': '180.00', 'desconto': '10.00', 'juros_percentual': '5.00',
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['valor_total'], '178.50')
        self.assertEqual(str(self.config.atual().valor_individual), '200.00')

    def test_edita_e_exclui_multa_recalculando_saldo(self):
        m = self.cobranca(taxa='0')
        criada = self.client.post(reverse('multas-mensalidade', args=[m.pk]), {
            'valor': '25.00', 'motivo': 'Multa',
        }, format='json')
        url = reverse('detalhe-multa', args=[m.pk, criada.data['id']])
        self.assertEqual(self.client.patch(url, {'valor': '15.00'}, format='json').status_code, 200)
        self.assertEqual(self.client.get(reverse('detalhe-mensalidade', args=[m.pk])).data['saldo_pendente'], '215.00')
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(reverse('detalhe-mensalidade', args=[m.pk])).data['saldo_pendente'], '200.00')

    def test_pagamento_legado_quita_valor_com_multa_e_juros(self):
        m = self.cobranca(vencimento=timezone.localdate() - timedelta(days=1))
        self.client.post(reverse('multas-mensalidade', args=[m.pk]), {
            'valor': '20.00', 'motivo': 'Multa de teste',
        }, format='json')
        resposta = self.client.post(reverse('registrar_pagamento_api', args=[m.pk]), {'forma_pagamento': 'pix'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(resposta.status_code, 201, resposta.data)
        self.assertEqual(str(m.pagamento_set.get().valor_pago), '224.00')
        m.refresh_from_db()
        self.assertEqual(m.status, 'pago')
        self.assertEqual(self.client.post(reverse('registrar_pagamento_api', args=[m.pk]), {'forma_pagamento': 'pix'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code, 400)

    def test_dashboard_considera_saldo_juros_multas_e_pagamento_parcial(self):
        from .models import MultaMensalidade
        m = self.cobranca(vencimento=timezone.localdate() - timedelta(days=5))
        self.pagar(m, '100.00', timezone.localdate() - timedelta(days=6))
        MultaMensalidade.objects.create(mensalidade=m, valor='20.00', motivo='Multa', data_aplicacao=timezone.localdate())
        resposta = self.client.get(reverse('dashboard_api'), {'mes': m.mes_referencia})
        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()['receitas']
        self.assertEqual(dados['recebido'], 100.0)
        self.assertEqual(dados['atrasado'], 122.0)
        self.assertEqual(dados['previsto'], 222.0)

    def test_geracao_de_turma_usa_preco_padrao_sem_alterar_mensalidade_antiga(self):
        from .models import Turma
        aluno = self.aluno()
        antiga = Mensalidade.objects.get(aluno=aluno)
        self.config.valor_turma = '140.00'
        self.config.save()
        professor = Professor.objects.create(nome='Professor')
        professor.cursos.add(self.curso)
        horario = HorarioProfessor.objects.create(professor=professor, dia_semana='seg', horario=time(10))
        turma = Turma.objects.create(nome='Piano coletivo', curso=self.curso, horario=horario)
        turma.alunos.add(aluno)
        proximo_mes = (timezone.localdate().replace(day=28) + timedelta(days=4)).replace(day=1)
        resposta = self.client.post(reverse('gerar-mensalidades'), {'mes': proximo_mes.strftime('%Y-%m')}, format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        nova = Mensalidade.objects.get(aluno=aluno, mes_referencia=proximo_mes.strftime('%Y-%m'))
        antiga.refresh_from_db()
        self.assertEqual(str(antiga.valor), '200.00')
        self.assertEqual(antiga.modalidade, 'individual')
        self.assertEqual(str(nova.valor), '140.00')
        self.assertEqual(nova.modalidade, 'turma')


class PagamentosTests(TesteAutenticado):
    def setUp(self):
        super().setUp()
        from .models import Pagamento
        self.Pagamento = Pagamento
        self.curso = Curso.objects.create(nome='Guitarra')
        self.aluno = Aluno.objects.create(
            nome='Aluno pagador', curso=self.curso, data_nascimento=date(2000, 1, 1),
            telefone='21999999999', endereco='Rua', dia_vencimento=10, experimental=True,
        )
        self.hoje = timezone.localdate()
        self.mensalidade = self.cobranca(self.aluno, '2026-11')
        self.lista = reverse('pagamento-list')

    def cobranca(self, aluno, mes, **kwargs):
        return Mensalidade.objects.create(aluno=aluno, mes_referencia=mes, **{
            'valor': '200.00', 'data_vencimento': self.hoje + timedelta(days=5),
            'juros_percentual': '0', 'juros_tipo': 'unico', **kwargs,
        })

    def registrar(self, valor, **kwargs):
        resposta = self.client.post(self.lista, {
            'mensalidade': self.mensalidade.pk, 'valor_pago': valor,
            'forma_pagamento': 'pix', **kwargs,
        }, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(resposta.status_code, 201, resposta.data)
        return resposta.data

    def detalhe(self, pagamento_id):
        return reverse('pagamento-detail', args=[pagamento_id])

    def resumo(self, mensalidade=None):
        return self.client.get(reverse('detalhe-mensalidade', args=[(mensalidade or self.mensalidade).pk])).data

    def test_pagamentos_parciais_quitam_sem_apagar_historico(self):
        primeiro = self.registrar('80.00')
        resumo = primeiro['resumo_mensalidade']
        self.assertEqual(resumo['saldo_pendente'], '120.00')
        self.assertTrue(resumo['parcialmente_pago'])
        self.assertEqual(resumo['status'], 'pendente')
        segundo = self.registrar('120.00', forma_pagamento='dinheiro')
        resumo = segundo['resumo_mensalidade']
        self.assertEqual(resumo['status'], 'pago')
        self.assertEqual(resumo['saldo_pendente'], '0.00')
        self.assertFalse(resumo['parcialmente_pago'])
        self.assertEqual(len(resumo['pagamentos']), 2)
        self.assertEqual(self.Pagamento.objects.count(), 2)
        self.mensalidade.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pago')

    def test_parcial_atrasado_continua_atrasado(self):
        self.mensalidade.data_vencimento = self.hoje - timedelta(days=3)
        self.mensalidade.save(update_fields=['data_vencimento'])
        resumo = self.registrar('50.00')['resumo_mensalidade']
        self.assertEqual(resumo['status'], 'atrasado')
        self.assertTrue(resumo['parcialmente_pago'])
        self.assertEqual(resumo['saldo_pendente'], '150.00')

    def test_excedente_nao_transfere_credito_para_outra_mensalidade(self):
        outra = self.cobranca(self.aluno, '2026-12')
        self.registrar('200.00')
        resumo = self.registrar('25.00')['resumo_mensalidade']
        self.assertEqual(resumo['valor_pago'], '225.00')
        self.assertEqual(resumo['valor_excedente'], '25.00')
        self.assertTrue(resumo['possui_excedente'])
        self.assertEqual(resumo['status'], 'pago')
        self.assertEqual(self.resumo(outra)['saldo_pendente'], '200.00')

    def test_edicao_de_valor_reabre_mensalidade_e_corrige_historico(self):
        pagamento = self.registrar('200.00')
        resposta = self.client.patch(self.detalhe(pagamento['id']), {
            'valor_pago': '90.00', 'forma_pagamento': 'cartao', 'numero_nota': '123',
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['resumo_mensalidade']['saldo_pendente'], '110.00')
        self.assertEqual(resposta.data['forma_pagamento'], 'cartao')
        self.assertEqual(resposta.data['numero_nota'], '123')
        self.mensalidade.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pendente')

    def test_edicao_de_data_recalcula_juros_sem_capitalizacao(self):
        self.mensalidade.data_vencimento = self.hoje - timedelta(days=4)
        self.mensalidade.juros_tipo = 'diario'
        self.mensalidade.juros_percentual = '1.00'
        self.mensalidade.save()
        pagamento = self.registrar('100.00', data_pagamento=(self.hoje - timedelta(days=2)).isoformat())
        self.assertEqual(pagamento['resumo_mensalidade']['valor_juros'], '6.00')
        resposta = self.client.patch(self.detalhe(pagamento['id']), {
            'data_pagamento': (self.hoje - timedelta(days=5)).isoformat(),
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['resumo_mensalidade']['valor_juros'], '4.00')

    def test_transferir_pagamento_recalcula_as_duas_mensalidades(self):
        outra = self.cobranca(self.aluno, '2026-12')
        pagamento = self.registrar('200.00')
        resposta = self.client.patch(self.detalhe(pagamento['id']), {
            'mensalidade': outra.pk,
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['resumo_mensalidade']['status'], 'pago')
        self.assertEqual(resposta.data['resumo_mensalidade_anterior']['saldo_pendente'], '200.00')
        self.mensalidade.refresh_from_db()
        outra.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pendente')
        self.assertEqual(outra.status, 'pago')

    def test_exclusao_reabre_cobranca_atrasada_e_preserva_outros_pagamentos(self):
        self.mensalidade.data_vencimento = self.hoje - timedelta(days=1)
        self.mensalidade.save(update_fields=['data_vencimento'])
        primeiro = self.registrar('80.00')
        segundo = self.registrar('120.00')
        resposta = self.client.delete(self.detalhe(segundo['id']))
        self.assertEqual(resposta.status_code, 204)
        self.assertEqual(self.resumo()['saldo_pendente'], '120.00')
        self.assertEqual(self.resumo()['status'], 'atrasado')
        self.assertEqual(self.Pagamento.objects.get().pk, primeiro['id'])
        self.assertEqual(self.client.get(self.detalhe(segundo['id'])).status_code, 404)

    def test_exclusao_recalcula_juros_historicos(self):
        self.mensalidade.data_vencimento = self.hoje - timedelta(days=4)
        self.mensalidade.juros_tipo = 'diario'
        self.mensalidade.juros_percentual = '1.00'
        self.mensalidade.save()
        pagamento = self.registrar('100.00', data_pagamento=(self.hoje - timedelta(days=5)).isoformat())
        self.assertEqual(pagamento['resumo_mensalidade']['valor_juros'], '4.00')
        self.assertEqual(self.client.delete(self.detalhe(pagamento['id'])).status_code, 204)
        self.assertEqual(self.resumo()['valor_juros'], '8.00')

    def test_legacy_aceita_valor_explicito_e_quita_saldo_sem_valor(self):
        url = reverse('registrar_pagamento_api', args=[self.mensalidade.pk])
        primeiro = self.client.post(url, {'forma_pagamento': 'pix', 'valor_pago': '70.00'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(primeiro.status_code, 201, primeiro.data)
        self.assertEqual(primeiro.data['resumo_mensalidade']['saldo_pendente'], '130.00')
        segundo = self.client.post(url, {'forma_pagamento': 'pix'}, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(segundo.status_code, 201, segundo.data)
        self.assertEqual(segundo.data['valor_pago'], '130.00')
        self.assertEqual(segundo.data['resumo_mensalidade']['status'], 'pago')

    def test_legacy_exige_valor_para_pagamento_retroativo(self):
        resposta = self.client.post(reverse('registrar_pagamento_api', args=[self.mensalidade.pk]), {
            'forma_pagamento': 'pix', 'data_pagamento': (self.hoje - timedelta(days=1)).isoformat(),
        }, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(resposta.status_code, 400)
        self.assertFalse(self.Pagamento.objects.exists())

    def test_valida_valores_datas_e_forma_de_pagamento(self):
        for campo, valor in (
            ('valor_pago', '0.00'), ('valor_pago', '-10.00'), ('valor_pago', '0.001'),
            ('data_pagamento', (self.hoje + timedelta(days=1)).isoformat()),
            ('forma_pagamento', 'invalida'), ('mensalidade', 999999),
        ):
            with self.subTest(campo=campo, valor=valor):
                payload = {'mensalidade': self.mensalidade.pk, 'valor_pago': '20.00', 'forma_pagamento': 'pix'}
                payload[campo] = valor
                resposta = self.client.post(self.lista, payload, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid4()))
                self.assertEqual(resposta.status_code, 400, resposta.data)
        self.assertFalse(self.Pagamento.objects.exists())

    def test_edicao_invalida_nao_altera_pagamento(self):
        pagamento = self.registrar('80.00')
        resposta = self.client.patch(self.detalhe(pagamento['id']), {'valor_pago': '-1.00'}, format='json')
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(self.resumo()['valor_pago'], '80.00')

    def test_historico_filtra_aluno_mensalidade_mes_forma_e_periodo(self):
        primeiro = self.registrar('40.00', data_pagamento=(self.hoje - timedelta(days=2)).isoformat())
        segundo = self.registrar('50.00', forma_pagamento='dinheiro')
        outro = Aluno.objects.create(nome='Outro', curso=self.curso, data_nascimento=date(2000, 1, 1),
            telefone='21999999999', endereco='Rua', dia_vencimento=10, experimental=True)
        outra = self.cobranca(outro, '2026-12')
        terceiro = self.registrar('60.00', mensalidade=outra.pk)
        for filtro, ids in [
            ({'aluno': self.aluno.pk}, [segundo['id'], primeiro['id']]),
            ({'mensalidade': self.mensalidade.pk}, [segundo['id'], primeiro['id']]),
            ({'mes': '2026-12'}, [terceiro['id']]),
            ({'forma_pagamento': 'dinheiro'}, [segundo['id']]),
            ({'data_inicio': self.hoje.isoformat(), 'data_fim': self.hoje.isoformat()}, [terceiro['id'], segundo['id']]),
        ]:
            resposta = self.client.get(self.lista, filtro)
            self.assertEqual(resposta.status_code, 200, resposta.data)
            self.assertEqual([item['id'] for item in resposta.data], ids)
        detalhe = self.client.get(self.detalhe(primeiro['id']))
        self.assertEqual(detalhe.data['aluno_nome'], self.aluno.nome)

    def test_historico_aluno_inativo_e_paginacao(self):
        self.registrar('10.00')
        self.registrar('20.00')
        self.aluno.ativo = False
        self.aluno.save(update_fields=['ativo'])
        resposta = self.client.get(self.lista, {'aluno': self.aluno.pk, 'page': 1, 'page_size': 1})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data['count'], 2)
        self.assertEqual(len(resposta.data['results']), 1)
        self.assertEqual(len(self.resumo()['pagamentos']), 2)

    def test_dashboard_excedente_nao_inflaciona_previsao(self):
        self.registrar('250.00')
        resposta = self.client.get(reverse('dashboard_api'), {'mes': self.mensalidade.mes_referencia})
        dados = resposta.json()
        self.assertEqual(dados['receitas']['recebido'], 250.0)
        self.assertEqual(dados['receitas']['recebido_aplicado'], 200.0)
        self.assertEqual(dados['receitas']['excedente'], 50.0)
        self.assertEqual(dados['receitas']['previsto'], 200.0)
        self.assertEqual(dados['indicadores']['taxa_recebimento'], 100.0)
        self.assertEqual(dados['mensalidades']['com_excedente'], 1)

    def test_dashboard_pagamento_parcial_e_recalculo_apos_exclusao(self):
        pagamento = self.registrar('80.00')
        url = reverse('dashboard_api')
        filtros = {'mes': self.mensalidade.mes_referencia}
        dados = self.client.get(url, filtros).json()
        self.assertEqual(dados['receitas']['recebido'], 80.0)
        self.assertEqual(dados['receitas']['pendente'], 120.0)
        self.assertEqual(dados['mensalidades']['parcialmente_pagas'], 1)
        self.client.delete(self.detalhe(pagamento['id']))
        dados = self.client.get(url, filtros).json()
        self.assertEqual(dados['receitas']['recebido'], 0.0)
        self.assertEqual(dados['receitas']['pendente'], 200.0)
        self.assertEqual(dados['mensalidades']['parcialmente_pagas'], 0)

    def test_put_preserva_data_e_atualiza_pagamento(self):
        data = (self.hoje - timedelta(days=1)).isoformat()
        pagamento = self.registrar('70.00', data_pagamento=data)
        resposta = self.client.put(self.detalhe(pagamento['id']), {
            'mensalidade': self.mensalidade.pk, 'valor_pago': '75.00', 'forma_pagamento': 'pix',
        }, format='json')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['data_pagamento'], data)
        self.assertEqual(resposta.data['resumo_mensalidade']['saldo_pendente'], '125.00')

    def test_filtros_invalidos_retornam_400(self):
        for filtro in ({'aluno': 'abc'}, {'mes': '2026-13'}, {'data_inicio': '2026-02-30'},
                       {'data_inicio': '2026-12-02', 'data_fim': '2026-12-01'}, {'forma_pagamento': 'x'}):
            self.assertEqual(self.client.get(self.lista, filtro).status_code, 400)

    def test_edicao_e_exclusao_pelo_modelo_recalculam_status(self):
        pagamento = self.registrar('200.00')
        obj = self.Pagamento.objects.get(pk=pagamento['id'])
        obj.valor_pago = '50.00'
        obj.save(update_fields=['valor_pago'])
        self.mensalidade.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pendente')
        obj.valor_pago = '200.00'
        obj.save(update_fields=['valor_pago'])
        self.mensalidade.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pago')
        obj.delete()
        self.mensalidade.refresh_from_db()
        self.assertEqual(self.mensalidade.status, 'pendente')
