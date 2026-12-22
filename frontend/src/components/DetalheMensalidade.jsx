import { useState } from "react"
import api from "../services/api"
import { hoje, formas, dataBR, mensagemFinanceira, reais, referencia } from "../services/financeiro"
import { Juros } from "./PainelFinanceiro"

const totais = {
    valor: "Valor original", desconto: "Desconto", valor_base: "Valor base", valor_juros: "Juros",
    valor_multas: "Multas", valor_total: "Total atualizado", valor_pago: "Total pago",
    saldo_pendente: "Saldo pendente", valor_excedente: "Excedente",
}

export default function DetalheMensalidade({ m, atualizar, pagar, voltar, auditar }) {
    const [erro, setErro] = useState("")
    const [aviso, setAviso] = useState("")
    const [ocupado, setOcupado] = useState(false)
    const [multa, setMulta] = useState(null)
    const base = "/api/mensalidades/" + m.id + "/"
    async function executar(operacao, resumo = false) {
        if (ocupado) return
        setOcupado(true)
        setErro("")
        setAviso("")
        let gravado = false
        try {
            const resposta = await operacao()
            gravado = true
            atualizar(resumo ? resposta.data : (await api.get(base)).data)
            setMulta(null)
            setAviso("Mensalidade atualizada.")
        } catch (e) {
            setErro(gravado ? "Alteração salva. Recarregue a página para consultar o saldo." : mensagemFinanceira(e))
        } finally {
            setOcupado(false)
        }
    }
    function negociar(e) {
        e.preventDefault()
        const dados = Object.fromEntries(new FormData(e.currentTarget))
        executar(() => api.patch(base, dados), true)
    }
    function salvarMulta(e) {
        e.preventDefault()
        const dados = Object.fromEntries(new FormData(e.currentTarget))
        executar(() => multa.id ? api.patch(base + "multas/" + multa.id + "/", dados) : api.post(base + "multas/", dados))
    }
    function excluir(p) {
        const motivo = window.prompt("Motivo da exclusão (opcional)", "")
        if (motivo === null || !window.confirm("Excluir pagamento #" + p.id + " de " + reais(p.valor_pago) + "?")) return
        executar(() => api.delete("/api/pagamentos/" + p.id + "/", { data: { motivo } }))
    }
    return <fieldset disabled={ocupado} className="grid gap-4 min-w-0">
        <section className="painel">
            <div className="flex flex-wrap gap-3 justify-between">
                <h2>{referencia(m)}</h2><button className="neutro" onClick={voltar}>Voltar à lista</button>
            </div>
            <p>Aluno #{m.aluno} · Vencimento {dataBR(m.data_vencimento)} · {m.status}
                {m.parcialmente_pago && " · Pagamento parcial"}</p>
            <dl className="grid gap-2 grid-cols-2 md:grid-cols-3">
                {Object.entries(totais).map(([id, titulo]) => <div key={id} className="bg-gray-50 rounded-lg p-3">
                    <dt>{titulo}</dt><dd className="font-semibold text-gray-900">{reais(m[id])}</dd>
                </div>)}
            </dl>
            <div className="flex flex-wrap gap-2">
                {m.status !== "pago" && <button className="positivo" onClick={() => pagar()}>Pagar</button>}
                <button className="neutro" onClick={auditar}>Consultar auditoria</button>
            </div>
        </section>
        {(ocupado || erro || aviso) && <div className="painel sticky top-0 z-10" role={erro ? "alert" : "status"}>
            {ocupado ? "Atualizando…" : erro || aviso}
        </div>}
        <section className="painel">
            <h2>Histórico de pagamentos</h2>
            {!m.pagamentos.length && <p>Nenhum pagamento registrado.</p>}
            {m.pagamentos.map(p => <div key={p.id} className="flex flex-wrap gap-2 items-center border-t pt-3">
                <span className="grow">#{p.id} · {dataBR(p.data_pagamento)} · {formas[p.forma_pagamento]} · {reais(p.valor_pago)}
                    {p.numero_nota && " · Nota " + p.numero_nota}</span>
                <button className="neutro" onClick={() => pagar(p)}>Editar ou transferir</button>
                <button className="perigo" onClick={() => excluir(p)}>Excluir pagamento</button>
            </div>)}
        </section>
        <section className="painel">
            <h2>Negociação desta mensalidade</h2>
            <form className="grade" onSubmit={negociar} key={m.valor + "/" + m.desconto}>
                <label>Valor negociado (R$)<input type="number" name="valor" min="0" step="0.01" required defaultValue={m.valor} /></label>
                <label>Desconto (R$)<input type="number" name="desconto" min="0" step="0.01" required defaultValue={m.desconto} /></label>
                <button>Salvar negociação</button>
            </form>
            <p>Juros {m.juros_removidos ? "removidos" : Number(m.juros_percentual).toLocaleString("pt-BR", { maximumFractionDigits: 4 }) + "%"} · Edição disponível somente em atraso.</p>
            {m.status === "atrasado" && <form className="grade" onSubmit={negociar} key={m.juros_percentual + m.juros_tipo}>
                <Juros dados={m} />
                <button>Aplicar juros</button>
                {m.pode_remover_juros && <button type="button" className="perigo" onClick={() => {
                    if (window.confirm("Remover os juros desta mensalidade?")) executar(() => api.post(base + "remover-juros/"), true)
                }}>Remover juros</button>}
            </form>}
        </section>
        <section className="painel">
            <h2>Multas</h2>
            {m.multas.map(item => <div key={item.id} className="flex gap-2 flex-wrap items-center">
                <span className="grow">{dataBR(item.data_aplicacao)} · {item.motivo} · {reais(item.valor)}</span>
                <button className="neutro" onClick={() => setMulta(item)}>Editar multa</button>
                <button className="perigo" onClick={() => {
                    if (window.confirm("Excluir multa de " + reais(item.valor) + "?")) executar(() => api.delete(base + "multas/" + item.id + "/"))
                }}>Excluir multa</button>
            </div>)}
            {multa ? <form className="grade" key={multa.id ?? "nova"} onSubmit={salvarMulta}>
                <label>Multa (R$)<input type="number" min="0.01" step="0.01" required name="valor" defaultValue={multa.valor} /></label>
                <label>Aplicação<input type="date" required name="data_aplicacao" max={hoje()} defaultValue={multa.data_aplicacao || hoje()} /></label>
                <label>Motivo<input required maxLength={255} name="motivo" defaultValue={multa.motivo} /></label>
                <button>Salvar multa</button>
                <button type="button" className="neutro" onClick={() => setMulta(null)}>Cancelar</button>
            </form> : <button onClick={() => setMulta({})}>Adicionar multa</button>}
        </section>
    </fieldset>
}
