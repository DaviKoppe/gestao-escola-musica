"""Regras comuns às consultas, à agenda e à geração mensal."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps

from django.db import connection, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from .models import Aula, ExcecaoDisponibilidade, RecorrenciaAula, Turma

DIAS = ('seg', 'ter', 'qua', 'qui', 'sex', 'sab')


@contextmanager
def agenda():
    # Uma escola, uma ordem de entrada. Inclui intervalos ainda sem nenhuma linha
    # e alterações de turma. Em READ COMMITTED as consultas seguintes já veem
    # o commit anterior. O PostgreSQL libera o lock no commit ou rollback.
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(39003, 1)')
        yield


def escrita_academica(func):
    @wraps(func)
    def executar(request, *args, **kwargs):
        if request.method == 'GET':
            return func(request, *args, **kwargs)
        with agenda():
            return func(request, *args, **kwargs)
    return executar


def participantes(aluno, turma):
    if aluno:
        return {aluno.pk}
    return set(turma.alunos.filter(ativo=True, curso=turma.curso).values_list('pk', flat=True))


def validar_vinculo(professor, curso, aluno=None, turma=None, aula=None):
    if not professor.ativo:
        raise ValidationError('Não é possível agendar com um professor inativo.')
    if not professor.cursos.filter(pk=curso.pk).exists():
        raise ValidationError('Esse professor não está vinculado ao curso escolhido.')
    if aluno:
        if not aluno.ativo:
            raise ValidationError('Não é possível agendar para um aluno inativo.')
        if aluno.curso_id != curso.pk:
            raise ValidationError('O curso escolhido não corresponde ao curso do aluno.')
    if turma:
        if not turma.ativo or turma.curso_id != curso.pk or turma.horario.professor_id != professor.pk:
            raise ValidationError('A turma deve estar ativa e corresponder ao curso e ao professor.')
        if aula:
            ids = set(aula.frequencias.values_list('aluno_id', flat=True))
            if not ids or aula.frequencias.exclude(aluno__ativo=True, aluno__curso=curso).exists():
                raise ValidationError('Revise os participantes originais da aula antes de remarcar.')
            return ids
        ids = participantes(None, turma)
        if len(ids) < 2:
            raise ValidationError('A turma precisa de pelo menos dois alunos ativos do curso.')
        return ids
    return {aluno.pk} if aluno else set()


def validar_intervalo(professor, dia, inicio, tipo, horario, alunos, excluir=None, *, ocupacoes=None):
    if dia.weekday() == 6:
        raise ValidationError('A escola não funciona aos domingos.')
    if not professor.ativo:
        raise ValidationError('Não é possível agendar com um professor inativo.')
    if horario and (not horario.ativo or horario.professor_id != professor.pk
                    or horario.dia_semana != DIAS[dia.weekday()] or horario.horario != inicio):
        raise ValidationError('Horário inativo ou incompatível com o professor, a data ou o início.')
    fim_dt = datetime.combine(dia, inicio) + timedelta(minutes=30 if tipo == 'experimental' else 60)
    if fim_dt.date() != dia:
        raise ValidationError('A aula precisa terminar no mesmo dia.')
    fim = fim_dt.time()
    excecoes = ExcecaoDisponibilidade.objects.filter(professor=professor, data=dia)
    erros = []
    bloqueios = excecoes.filter(tipo='bloqueio', hora_inicio__lt=fim, hora_fim__gt=inicio)
    if bloqueios.exists():
        erros.append('O professor possui bloqueio nesse intervalo.')
    if not horario and not excecoes.filter(tipo='extra', hora_inicio__lte=inicio, hora_fim__gte=fim).exists():
        erros.append('Cadastre uma disponibilidade extraordinária para esse intervalo.')
    conflitos = Aula.objects.filter(data=dia, hora_inicio__lt=fim, hora_fim__gt=inicio).exclude(
        status='cancelada'
    ).exclude(pk=excluir).filter(
        Q(professor=professor) | Q(aluno_id__in=alunos) | Q(frequencias__aluno_id__in=alunos)
    )
    if ocupacoes is not None:
        conflitos = conflitos.select_related('professor', 'curso', 'aluno', 'turma').prefetch_related('frequencias')
    for aula in conflitos.order_by('pk').distinct():
        motivos = []
        if aula.professor_id == professor.pk:
            motivos.append('Professor')
        if aula.aluno_id in alunos or any(f.aluno_id in alunos for f in aula.frequencias.all()):
            motivos.append('Participante')
        motivo = ' e '.join(motivos)
        erros.extend(f'{parte} já possui uma aula nesse intervalo.' for parte in motivos)
        if ocupacoes is not None:
            ocupacoes.append((aula, motivo))
    if erros:
        raise ValidationError(erros)
    return fim


def simultaneos(a, b):
    return abs(datetime.combine(date.min, a) - datetime.combine(date.min, b)) < timedelta(hours=1)


def validar_serie(horario, inicio, fim, alunos, excluir=None):
    if horario.dia_semana not in DIAS:
        raise ValidationError('Não há recorrências aos domingos.')
    dia = DIAS.index(horario.dia_semana)
    if horario.horario.hour >= 23:
        raise ValidationError('A aula precisa terminar no mesmo dia.')
    outras = RecorrenciaAula.objects.filter(
        ativo=True, horario__dia_semana=horario.dia_semana
    ).exclude(pk=excluir).select_related('horario', 'aluno', 'turma')
    conflitos = []
    for outra in outras:
        primeiro = max(inicio, outra.data_inicio)
        ultimo = min(fim or date.max, outra.data_fim or date.max)
        if (ultimo - primeiro).days < (dia - primeiro.weekday()) % 7:
            continue
        if simultaneos(horario.horario, outra.horario.horario) and (
            horario.professor_id == outra.horario.professor_id
            or alunos & participantes(outra.aluno, outra.turma)
        ):
            conflitos.append(outra.pk)
    if conflitos:
        raise ValidationError({'horario': f'Conflito com recorrências {conflitos}.'})


def verificar_impacto(aulas, series, turmas=()):
    erros = {}
    for nome, registros in [('aulas', aulas), ('recorrências', series), ('turmas', turmas)]:
        ids = [item.pk for item in registros]
        if ids:
            erros[nome] = f'Resolva primeiro as seguintes {nome}: {ids}.'
    if erros:
        raise ValidationError(erros)


def proteger_horario(h, excluir=False):
    verificar_impacto(h.aulas.filter(status='agendada'),
                      h.recorrencias.all() if excluir else h.recorrencias.filter(ativo=True),
                      h.turmas.all() if excluir else h.turmas.filter(ativo=True))


def proteger_professor(professor, cursos):
    aulas = professor.aulas.filter(status='agendada').exclude(curso__in=cursos)
    turmas = Turma.objects.filter(horario__professor=professor, ativo=True).exclude(curso__in=cursos)
    series = RecorrenciaAula.objects.filter(horario__professor=professor, ativo=True).exclude(
        Q(aluno__curso__in=cursos) | Q(turma__curso__in=cursos)
    )
    verificar_impacto(aulas, series, turmas)


def proteger_excecao(anterior, nova=None):
    afetadas, series = [], []
    if anterior and anterior.tipo == 'extra':
        outras = ExcecaoDisponibilidade.objects.filter(
            professor=anterior.professor, tipo='extra', data=anterior.data
        ).exclude(pk=anterior.pk)
        for aula in anterior.professor.aulas.filter(
            status='agendada', data=anterior.data, horario=None,
            hora_inicio__gte=anterior.hora_inicio, hora_fim__lte=anterior.hora_fim,
        ):
            if (nova and nova.tipo == 'extra' and nova.data == aula.data
                    and nova.hora_inicio <= aula.hora_inicio and nova.hora_fim >= aula.hora_fim):
                continue
            if not outras.filter(hora_inicio__lte=aula.hora_inicio, hora_fim__gte=aula.hora_fim).exists():
                afetadas.append(aula)
    if nova and nova.tipo == 'bloqueio' and nova.data.weekday() < 6:
        afetadas.extend(nova.professor.aulas.filter(
            data=nova.data, status='agendada', hora_inicio__lt=nova.hora_fim, hora_fim__gt=nova.hora_inicio
        ))
        vigentes = RecorrenciaAula.objects.filter(
            ativo=True, horario__professor=nova.professor, horario__dia_semana=DIAS[nova.data.weekday()],
            data_inicio__lte=nova.data, horario__horario__lt=nova.hora_fim,
        ).filter(Q(data_fim=None) | Q(data_fim__gte=nova.data)).select_related('horario')
        for serie in vigentes:
            fim = datetime.combine(nova.data, serie.horario.horario) + timedelta(hours=1)
            if fim.time() > nova.hora_inicio and not serie.aulas.filter(data_original=nova.data).exists():
                series.append(serie)
    verificar_impacto(afetadas, series)


def troca_curso(aluno, curso, confirmados):
    turmas = aluno.turmas.filter(ativo=True).exclude(curso=curso)
    pendentes = Aula.objects.filter(
        Q(aluno=aluno) | Q(frequencias__aluno=aluno), status='agendada'
    ).exclude(curso=curso).distinct()
    series = aluno.recorrencias_aulas.filter(ativo=True)
    vinculos = {t.pk: t.nome for t in turmas}
    if pendentes.exists() or series.exists():
        verificar_impacto(pendentes, series, turmas)
    if vinculos and set(confirmados) != set(vinculos):
        raise ValidationError({
            'confirmar_turmas': [{'id': pk, 'nome': nome} for pk, nome in vinculos.items()],
            'curso': 'Confirme o encerramento dos vínculos indicados para trocar de curso.',
        })
    return vinculos
