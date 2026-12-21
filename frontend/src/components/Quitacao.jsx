import { useRef, useState } from "react"
import api from "../services/api"
import { useAuth } from "../services/auth"
import { mensagemFinanceira } from "../services/financeiro"
import Modal from "./Modal"

const campo = "w-full border rounded-md px-3 py-2 mt-1 bg-white text-gray-800"
const reais = valor => "R$ " + valor.replace(".", ",")

export default function Quitacao({ mensalidade, atualizar, fechar }) {
    const { usuario } = useAuth()
    const enviando = useRef(false)
    const [ocupado, setOcupado] = useState(false)
    const [erro, setErro] = useState("")
    const url = `/api/mensalidades/${mensalidade.id}/`
    const intencao = `aideal:quitacao:${usuario.id}:${mensalidade.id}`

    async function enviar(event) {
        event.preventDefault()
        if (enviando.current) return
        enviando.current = true
        const dados = Object.fromEntries(new FormData(event.currentTarget))
        setOcupado(true)
        setErro("")
        try {
            const { data: atual } = await api.get(url, { timeout: 15000 })
            atualizar(atual)
            if (atual.status === "pago") {
                setErro("A mensalidade já está quitada. Nenhum lançamento foi enviado.")
                return
            }
            const valor = reais(atual.saldo_pendente)
            const confirmar = `Confirmar a quitação de ${valor} para ${atual.aluno_nome} (${atual.mes_referencia}) via ${dados.forma_pagamento}?`
            if (!window.confirm(confirmar)) return

            // Só a chave sobrevive a falhas de comunicação e recargas desta aba.
            const chave = sessionStorage.getItem(intencao) || crypto.randomUUID()
            sessionStorage.setItem(intencao, chave)
            const resposta = await api.post(url + "pagar/", {
                ...dados, saldo_confirmado: atual.saldo_pendente,
            }, { headers: { "Idempotency-Key": chave }, timeout: 15000 })
            if (resposta.headers["idempotency-replayed"]) {
                const { data } = await api.get(url, { timeout: 15000 })
                atualizar(data)
                window.alert("Operação já processada. O saldo atual foi consultado sem lançar outro pagamento.")
            } else {
                atualizar(resposta.data.resumo_mensalidade)
            }
            sessionStorage.removeItem(intencao)
            fechar()
        } catch (error) {
            if (error.response?.status === 409) {
                sessionStorage.removeItem(intencao)
                setErro(mensagemFinanceira(error) + " Confira o histórico e o saldo antes de iniciar outra operação.")
                const consulta = await api.get(url, { timeout: 15000 }).catch(() => null)
                if (consulta) atualizar(consulta.data)
            } else {
                setErro(error.response ? mensagemFinanceira(error) :
                    "Sem confirmação. Confira a conexão e repita nesta aba com os mesmos dados.")
            }
        } finally {
            enviando.current = false
            setOcupado(false)
        }
    }

    return <Modal aberto aoFechar={() => !ocupado && fechar()} titulo="Quitar mensalidade">
        <form onSubmit={enviar} className="grid gap-3 text-sm text-gray-700">
            <p>{mensalidade.aluno_nome} · {mensalidade.mes_referencia}</p>
            <p>Total {reais(mensalidade.valor_total)} · Pago {reais(mensalidade.valor_pago)}</p>
            <strong>Saldo a quitar {reais(mensalidade.saldo_pendente)}</strong>
            <label>Forma de pagamento
                <select disabled={ocupado} className={campo} name="forma_pagamento">
                    <option value="pix">Pix</option>
                    <option value="dinheiro">Dinheiro</option>
                    <option value="cartao">Cartão</option>
                </select>
            </label>
            <label>Número da nota (opcional)
                <input disabled={ocupado} className={campo} name="numero_nota" maxLength={100} />
            </label>
            {erro && <p role="alert" className="text-red-700 whitespace-pre-line">{erro}</p>}
            <div className="flex gap-3">
                <button disabled={ocupado || mensalidade.status === "pago"}
                    className="rounded-md bg-purple-600 text-white px-4 py-2 disabled:opacity-50">
                    {ocupado ? "Aguarde…" : "Conferir e quitar"}
                </button>
                <button type="button" disabled={ocupado} onClick={fechar}>Cancelar</button>
            </div>
        </form>
    </Modal>
}
