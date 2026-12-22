import { useRef, useState } from "react"
import api from "../services/api"
import { useAuth } from "../services/auth"
import { formas, hoje, mensagemFinanceira, reais, referencia } from "../services/financeiro"
import Modal from "./Modal"

const campo = "w-full border rounded-md px-3 py-2 mt-1 bg-white text-gray-800"

export default function Quitacao({ mensalidade, atualizar, fechar, pagamento, opcoes = [] }) {
    const { usuario } = useAuth()
    const trava = useRef(false)
    const [ocupado, setOcupado] = useState(false)
    const [erro, setErro] = useState("")
    const [integral, setIntegral] = useState(!pagamento)
    const [valor, setValor] = useState(pagamento?.valor_pago ?? "")
    const [destino, setDestino] = useState(mensalidade)
    const [dia, setDia] = useState(hoje())
    const url = "/api/mensalidades/" + destino.id + "/"
    const intencao = "aideal:quitacao:" + usuario.id + ":" + destino.id
    const retroativo = dia !== hoje()
    const automatico = integral && !retroativo
    const acima = !pagamento && !integral && Number(valor) > Number(destino.saldo_pendente)

    async function enviar(event) {
        event.preventDefault()
        if (trava.current) return
        trava.current = true
        const dados = Object.fromEntries(new FormData(event.currentTarget))
        dados.mensalidade = destino.id
        setOcupado(true)
        setErro("")
        try {
            const { data: atual } = await api.get(url, { timeout: 15000 })
            setDestino(atual)
            if (destino.id === mensalidade.id) atualizar(atual)
            if (automatico && atual.status === "pago") {
                setErro("Mensalidade já quitada. Confira o histórico.")
                return
            }
            const quantia = automatico ? atual.saldo_pendente : dados.valor_pago
            if (automatico) dados.saldo_confirmado = quantia
            const transferir = pagamento && destino.id !== mensalidade.id
            const acao = transferir ? "Transferir de " + referencia(mensalidade) + " para " :
                pagamento ? "Alterar pagamento de " : "Registrar pagamento de "
            const excede = Number(quantia) > Number(atual.saldo_pendente)
            const aviso = excede ? (pagamento && !transferir
                ? "O valor supera o saldo atual, que já considera o lançamento anterior. O servidor recalculará o saldo."
                : "O valor ultrapassa o saldo. O excedente ficará nesta mensalidade.") : ""
            if (!window.confirm(acao + referencia(atual) + " no valor de " + reais(quantia) +
                " via " + formas[dados.forma_pagamento] + "?\n" + aviso)) return

            if (pagamento) {
                const { data } = await api.patch("/api/pagamentos/" + pagamento.id + "/", dados)
                if (data.resumo_mensalidade_anterior) atualizar(data.resumo_mensalidade_anterior)
                atualizar(data.resumo_mensalidade)
            } else {
                const chave = sessionStorage.getItem(intencao) || crypto.randomUUID()
                sessionStorage.setItem(intencao, chave)
                const resposta = await api.post(url + "pagar/", dados, {
                    headers: { "Idempotency-Key": chave }, timeout: 15000,
                })
                if (resposta.headers["idempotency-replayed"]) {
                    atualizar((await api.get(url)).data)
                    window.alert("Pagamento já processado. Saldo atualizado sem novo lançamento.")
                } else atualizar(resposta.data.resumo_mensalidade)
                sessionStorage.removeItem(intencao)
            }
            fechar()
        } catch (error) {
            if (!pagamento && error.response?.status === 409) {
                sessionStorage.removeItem(intencao)
                setErro(mensagemFinanceira(error) + " Confira o histórico antes de repetir.")
                const consulta = await api.get(url).catch(() => null)
                if (consulta) {
                    setDestino(consulta.data)
                    atualizar(consulta.data)
                }
            } else setErro(error.response ? mensagemFinanceira(error) :
                "Sem confirmação. Consulte o histórico e repita nesta aba com os mesmos dados.")
        } finally {
            trava.current = false
            setOcupado(false)
        }
    }

    return <Modal aberto aoFechar={() => !ocupado && fechar()} titulo={pagamento ? "Editar ou transferir pagamento" : "Registrar pagamento"}>
        <form onSubmit={enviar} className="max-h-[72vh] overflow-y-auto text-sm text-gray-700">
            <fieldset disabled={ocupado} className="grid gap-3">
                <p>{referencia(mensalidade)}</p>
                {pagamento && <label>Mensalidade de destino
                    <select className={campo} value={destino.id} onChange={e => setDestino(opcoes.find(m => m.id === Number(e.target.value)))}>
                        {opcoes.map(m => <option key={m.id} value={m.id}>{referencia(m)}</option>)}
                    </select>
                </label>}
                <strong>Total {reais(destino.valor_total)} · Saldo {reais(destino.saldo_pendente)}</strong>
                {!pagamento && <label><input type="checkbox" checked={integral} disabled={retroativo}
                    onChange={e => setIntegral(e.target.checked)} /> Quitar saldo atual</label>}
                {!automatico && <label>Valor do pagamento (R$)
                    <input className={campo} required type="number" min="0.01" step="0.01" name="valor_pago"
                        value={valor} onChange={e => setValor(e.target.value)} />
                </label>}
                {acima && <p className="text-amber-800">Valor acima do saldo. O excedente não será transferido.</p>}
                <label>Data do pagamento<input required className={campo} type="date" name="data_pagamento"
                    defaultValue={pagamento?.data_pagamento ?? hoje()} max={hoje()} onChange={e => {
                        setDia(e.target.value)
                        if (e.target.value !== hoje()) setIntegral(false)
                    }} /></label>
                <label>Forma de pagamento<select className={campo} name="forma_pagamento" defaultValue={pagamento?.forma_pagamento}>
                    {Object.entries(formas).map(([id, nome]) => <option key={id} value={id}>{nome}</option>)}
                </select></label>
                <label>Número da nota (opcional)<input className={campo} name="numero_nota" maxLength={100} defaultValue={pagamento?.numero_nota ?? ""} /></label>
                {pagamento && <label>Motivo (opcional)<input className={campo} name="motivo" maxLength={500} /></label>}
                {erro && <p role="alert" className="text-red-700">{erro}</p>}
                <div className="flex gap-3">
                    <button className="rounded-md bg-purple-600 text-white px-4 py-2">{ocupado ? "Aguarde…" : "Conferir pagamento"}</button>
                    <button type="button" onClick={fechar}>Cancelar</button>
                </div>
            </fieldset>
        </form>
    </Modal>
}
