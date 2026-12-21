from uuid import uuid4

from django.shortcuts import redirect
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import OperacaoPagamento, Aluno, Professor, Aula, Mensalidade, Pagamento, Curso, RecorrenciaAula, Turma, FrequenciaAula, ConfiguracaoFinanceira, MultaMensalidade
from .services import gerar_mensalidades, efetivar_aluno

from django.contrib.auth.models import Group, User

# Contas e grupos operacionais passam exclusivamente pelas validações de contas.
admin.site.unregister([User, Group])


class EdicaoComBloqueio(admin.ModelAdmin):
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.method == 'POST' and transaction.get_connection().in_atomic_block:
            return qs.select_for_update(of=('self',))
        return qs


@admin.register(Aluno)
class AlunoAdmin(EdicaoComBloqueio):
    list_display = ('nome','telefone','ativo')
    search_fields = ('nome','telefone')
    list_filter = ('ativo',)

    actions = ['gerar_mensalidades_action', 'efetivar_selecionados']

    def get_readonly_fields(self, request, obj=None):
        return ('experimental', 'curso') if obj else ()

    @admin.action(description='Efetivar os alunos experimentais selecionados')
    def efetivar_selecionados(self, request, queryset):
        try:
            with transaction.atomic():
                total = 0
                for pk in queryset.order_by('pk').values_list('pk', flat=True):
                    _, efetivado = efetivar_aluno(pk)
                    total += int(efetivado)
        except ValidationError as exc:
            self.message_user(request, ' '.join(exc.messages), level=messages.ERROR)
            return
        self.message_user(request, f'{total} alunos efetivados.')

    def gerar_mensalidades_action(self, request, queryset):
        try:
            resultado = gerar_mensalidades(selecionados=list(queryset.values_list('pk', flat=True)))
        except ValidationError as exc:
            self.message_user(request, ' '.join(exc.messages), level=messages.ERROR)
            return
        self.message_user(request, f"{resultado['mensalidades_criadas']} mensalidades geradas.")
    
    gerar_mensalidades_action.short_description = "Gerar mensalidades do mês atual somente para os selecionados"

class ConsultaAcademica(admin.ModelAdmin):
    # A escrita passa pela API, com validação de vínculos e bloqueio da agenda.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Professor)
class ProfessorAdmin(ConsultaAcademica):
    list_display = ('nome',)
    search_fields = ('nome',)

@admin.register(Aula)
class AulaAdmin(ConsultaAcademica):
    list_display = ('aluno', 'turma', 'professor', 'dia_semana', 'horario', 'curso')
    list_filter = ('professor', 'dia_semana')

class MensalidadeForm(forms.ModelForm):
    class Meta:
        model = Mensalidade
        fields = ('valor', 'desconto', 'data_vencimento', 'juros_percentual', 'juros_tipo', 'juros_removidos')

    def clean(self):
        dados = super().clean()
        juros = {'juros_percentual', 'juros_tipo'} & set(self.changed_data)
        if juros or 'juros_removidos' in self.changed_data:
            remover = 'juros_removidos' in self.changed_data and dados.get('juros_removidos')
            if remover and juros:
                raise ValidationError('Altere a taxa ou remova os juros em operações separadas.')
            self.instance.validar_juros(remover=remover)
            if juros:
                dados['juros_removidos'] = False
        return dados


@admin.register(Mensalidade)
class MensalidadeAdmin(EdicaoComBloqueio):
    form = MensalidadeForm
    list_display = ('aluno', 'mes_referencia', 'valor', 'situacao')
    list_filter = ('mes_referencia',)
    readonly_fields = ('aluno', 'mes_referencia', 'modalidade', 'situacao')

    @admin.display(description='Situação atual')
    def situacao(self, obj):
        return dict(obj.STATUS_CHOICES)[obj.resumo_financeiro()['status']]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('aluno').prefetch_related('pagamento_set', 'multas')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ConfiguracaoFinanceira)
class ConfiguracaoFinanceiraAdmin(EdicaoComBloqueio):
    list_display = ('valor_individual', 'valor_turma', 'juros_percentual', 'juros_tipo')

    def has_add_permission(self, request):
        return not ConfiguracaoFinanceira.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MultaMensalidade)
class MultaMensalidadeAdmin(admin.ModelAdmin):
    list_display = ('mensalidade', 'valor', 'motivo', 'data_aplicacao')

    actions = None

    def get_readonly_fields(self, request, obj=None):
        return ('mensalidade',) if obj else ()


class PagamentoForm(forms.ModelForm):
    motivo = forms.CharField(required=False, max_length=500, label='Motivo da alteração (opcional)')

    class Meta:
        model = Pagamento
        fields = '__all__'


class NovoPagamentoForm(PagamentoForm):
    chave_operacao = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)


class ReenvioAdmin(Exception):
    pass


@admin.register(Pagamento)
class PagamentoAdmin(EdicaoComBloqueio):
    form = PagamentoForm
    list_display = ('mensalidade', 'valor_pago', 'data_pagamento', 'forma_pagamento', 'numero_nota')
    list_filter = ('forma_pagamento', 'data_pagamento')
    search_fields = ('mensalidade__aluno__nome', 'numero_nota')
    list_select_related = ('mensalidade__aluno',)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs['form'] = NovoPagamentoForm
        return super().get_form(request, obj, **kwargs)

    def add_view(self, request, form_url='', extra_context=None):
        try:
            return super().add_view(request, form_url, extra_context)
        except ReenvioAdmin as exc:
            # Interrompe também o log de inclusão padrão do Admin em reenvios.
            self.message_user(request, str(exc), level=messages.WARNING)
            return redirect('admin:core_pagamento_changelist')

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        motivo = form.cleaned_data.get('motivo', '')
        if not change:
            chave = str(form.cleaned_data['chave_operacao'])
            dados = {
                'origem': 'admin', 'mensalidade': obj.mensalidade_id, 'valor_pago': str(obj.valor_pago),
                'forma_pagamento': obj.forma_pagamento, 'data_pagamento': obj.data_pagamento.isoformat(),
                'numero_nota': obj.numero_nota, 'motivo': motivo,
            }
            try:
                operacao, nova = OperacaoPagamento.reservar(chave, request.user, dados)
            except ValidationError as exc:
                raise ReenvioAdmin(exc.messages[0])
            if not nova:
                raise ReenvioAdmin(f"Pagamento #{operacao.resposta['id']} já registrado. Nenhum novo lançamento.")
        obj.save(responsavel=request.user, motivo=motivo)
        if not change:
            operacao.concluir({'id': obj.pk})

    def delete_model(self, request, obj):
        obj.delete(responsavel=request.user)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        pagamentos = list(queryset.select_for_update(of=('self',)).order_by('pk'))
        ids = {p.mensalidade_id for p in pagamentos}
        list(Mensalidade.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
        for pagamento in pagamentos:
            pagamento.delete(responsavel=request.user)


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    list_display = ('nome',)



@admin.register(RecorrenciaAula)
class RecorrenciaAulaAdmin(ConsultaAcademica):
    list_display = ('aluno', 'turma', 'horario', 'data_inicio', 'data_fim', 'ativo')
    list_filter = ('ativo', 'horario__professor')
    search_fields = ('aluno__nome', 'horario__professor__nome')


@admin.register(Turma)
class TurmaAdmin(ConsultaAcademica):
    list_display = ('nome', 'curso', 'horario', 'ativo')
    filter_horizontal = ('alunos',)
    list_filter = ('ativo', 'curso')


@admin.register(FrequenciaAula)
class FrequenciaAulaAdmin(ConsultaAcademica):
    list_display = ('aula', 'aluno', 'status')
    list_filter = ('status',)
    readonly_fields = ('aula', 'aluno')
