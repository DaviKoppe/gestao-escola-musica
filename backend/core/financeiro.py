"""Cálculos financeiros determinísticos por data, sem juros compostos."""
from calendar import monthrange
from datetime import timedelta
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal('0.00')
CENTAVO = Decimal('0.01')


def dinheiro(valor):
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _meses_cobrados(vencimento, referencia):
    """Primeira incidência no dia seguinte ao vencimento; depois a cada mês."""
    if referencia <= vencimento:
        return 0
    inicio = vencimento + timedelta(days=1)
    meses = (referencia.year - inicio.year) * 12 + referencia.month - inicio.month
    dia = min(inicio.day, monthrange(referencia.year, referencia.month)[1])
    return meses + (referencia.day >= dia)


def _incidencias(mensalidade, referencia):
    if referencia <= mensalidade.data_vencimento:
        return 0
    if mensalidade.juros_tipo == 'unico':
        return 1
    if mensalidade.juros_tipo == 'diario':
        return (referencia - mensalidade.data_vencimento).days
    return _meses_cobrados(mensalidade.data_vencimento, referencia)


def calcular_mensalidade(mensalidade, referencia=None):
    referencia = referencia or timezone.localdate()
    principal = max(ZERO, dinheiro(Decimal(mensalidade.valor) - Decimal(mensalidade.desconto)))
    taxa = Decimal(mensalidade.juros_percentual or ZERO) / 100
    juros = ZERO
    pago = ZERO
    incidencias_passadas = 0

    # Pagamentos da data de incidência reduzem as cobranças seguintes, não a
    # cobrança já iniciada naquele dia. Pagamentos anteriores ao vencimento
    # reduzem a base desde a primeira incidência.
    pagamentos = sorted(
        (p for p in mensalidade.pagamento_set.all() if p.data_pagamento <= referencia),
        key=lambda p: (p.data_pagamento, p.pk),
    )
    for pagamento in pagamentos:
        incidencias = _incidencias(mensalidade, pagamento.data_pagamento)
        juros += max(ZERO, principal - pago) * taxa * (incidencias - incidencias_passadas)
        incidencias_passadas = incidencias
        pago += Decimal(pagamento.valor_pago)

    incidencias = _incidencias(mensalidade, referencia)
    juros += max(ZERO, principal - pago) * taxa * (incidencias - incidencias_passadas)
    juros = ZERO if mensalidade.juros_removidos else dinheiro(juros)
    multas = sum((Decimal(m.valor) for m in mensalidade.multas.all() if m.data_aplicacao <= referencia), ZERO)
    total = dinheiro(principal + juros + multas)
    saldo = max(ZERO, total - pago)
    excedente = max(ZERO, pago - total)
    status = 'pago' if saldo == ZERO else ('atrasado' if referencia > mensalidade.data_vencimento else 'pendente')
    return {
        'valor_base': principal,
        'valor_juros': juros,
        'valor_multas': multas,
        'valor_total': total,
        'valor_pago': pago,
        'saldo_pendente': saldo,
        'valor_excedente': excedente,
        'possui_excedente': excedente > ZERO,
        'parcialmente_pago': pago > ZERO and saldo > ZERO,
        'status': status,
        'pode_remover_juros': status == 'atrasado' and not mensalidade.juros_removidos,
    }
