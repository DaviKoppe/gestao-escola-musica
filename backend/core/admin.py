from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import Aluno, Professor, Aula, Mensalidade, Pagamento, Curso, RecorrenciaAula, Turma, FrequenciaAula, ConfiguracaoFinanceira, MultaMensalidade
from .services import gerar_mensalidades

from django.contrib.auth.models import Group, User

# Contas e grupos operacionais passam exclusivamente pelas validações de contas.
admin.site.unregister([User, Group])


@admin.register(Aluno)
class AlunoAdmin(admin.ModelAdmin):
    list_display = ('nome','telefone','ativo')
    search_fields = ('nome','telefone')
    list_filter = ('ativo',)

    actions = ['gerar_mensalidades_action']

    def gerar_mensalidades_action(self, request, queryset):
        try:
            resultado = gerar_mensalidades()
        except ValidationError as exc:
            self.message_user(request, ' '.join(exc.messages), level=messages.ERROR)
            return
        self.message_user(request, f"{resultado['mensalidades_criadas']} mensalidades geradas.")
    
    gerar_mensalidades_action.short_description = "Gerar mensalidades do mês atual"

@admin.register(Professor)
class ProfessorAdmin(admin.ModelAdmin):
    list_display = ('nome',)
    search_fields = ('nome',)

@admin.register(Aula)
class AulaAdmin(admin.ModelAdmin):
    list_display = ('aluno', 'turma', 'professor', 'dia_semana', 'horario', 'curso')
    list_filter = ('professor', 'dia_semana')

@admin.register(Mensalidade)
class MensalidadeAdmin(admin.ModelAdmin):
    list_display = ('aluno', 'mes_referencia', 'valor', 'status')
    list_filter = ('status', 'mes_referencia')
    readonly_fields = ('status', 'modalidade', 'juros_percentual', 'juros_tipo', 'juros_removidos')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        obj.recalcular_status()


@admin.register(ConfiguracaoFinanceira)
class ConfiguracaoFinanceiraAdmin(admin.ModelAdmin):
    list_display = ('valor_individual', 'valor_turma', 'juros_percentual', 'juros_tipo')

    def has_add_permission(self, request):
        return not ConfiguracaoFinanceira.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MultaMensalidade)
class MultaMensalidadeAdmin(admin.ModelAdmin):
    list_display = ('mensalidade', 'valor', 'motivo', 'data_aplicacao')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Pagamento)
class PagamentoAdmin(admin.ModelAdmin):
    list_display = ('mensalidade', 'valor_pago', 'data_pagamento', 'forma_pagamento', 'numero_nota')
    list_filter = ('forma_pagamento', 'data_pagamento')
    search_fields = ('mensalidade__aluno__nome', 'numero_nota')
    list_select_related = ('mensalidade__aluno',)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        # O delete em lote do ORM não chama o delete de cada modelo.
        # Bloqueia os pagamentos e as mensalidades em ordem determinística.
        pagamentos = list(queryset.select_for_update(of=('self',)).order_by('pk'))
        ids = {p.mensalidade_id for p in pagamentos}
        mensalidades = list(Mensalidade.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
        queryset.filter(pk__in=[p.pk for p in pagamentos]).delete()
        for mensalidade in mensalidades:
            mensalidade.recalcular_status()

@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    list_display = ('nome',)



@admin.register(RecorrenciaAula)
class RecorrenciaAulaAdmin(admin.ModelAdmin):
    list_display = ('aluno', 'turma', 'horario', 'data_inicio', 'data_fim', 'ativo')
    list_filter = ('ativo', 'horario__professor')
    search_fields = ('aluno__nome', 'horario__professor__nome')


@admin.register(Turma)
class TurmaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'curso', 'horario', 'ativo')
    filter_horizontal = ('alunos',)
    list_filter = ('ativo', 'curso')


@admin.register(FrequenciaAula)
class FrequenciaAulaAdmin(admin.ModelAdmin):
    list_display = ('aula', 'aluno', 'status')
    list_filter = ('status',)
    readonly_fields = ('aula', 'aluno')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
