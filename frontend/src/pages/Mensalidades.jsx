import { useEffect, useState } from "react"
import { useSearchParams } from "react-router-dom"
import api from "../services/api"
import Quitacao from "../components/Quitacao"
import DetalheMensalidade from "../components/DetalheMensalidade"
import { Auditoria, Configuracao, Geracao } from "../components/PainelFinanceiro"
import { dataBR, mensagemFinanceira, reais } from "../services/financeiro"
import "./financeiro.css"

const abas = ["Mensalidades", "Geração mensal", "Auditoria", "Configurações"]
const situacoes = { pendente: "Pendente", pago: "Paga", atrasado: "Atrasada" }
const estilos = { pago: "bg-green-100 text-green-700", pendente: "bg-amber-100 text-amber-700", atrasado: "bg-red-100 text-red-700" }
const modalidades = { individual: "Individual", turma: "Coletiva" }

export default function Mensalidades() {
    const [lista, setLista] = useState([])
    const [aba, setAba] = useState(abas[0])
    const [id, setId] = useState(null)
    const [pagando, setPagando] = useState(null)
    const [erro, setErro] = useState("")
    const [carregando, setCarregando] = useState(true)
    const [versao, setVersao] = useState(0)
    const [nome, setNome] = useState("")
    const [params] = useSearchParams()
    const [mes, setMes] = useState(params.get("mes") || "")
    const [status, setStatus] = useState(params.get("status") || "")
    const [modalidade, setModalidade] = useState("")

    useEffect(() => {
        const controller = new AbortController()
        api.get("/api/mensalidades/", { signal: controller.signal })
            .then(r => setLista(r.data))
            .catch(e => { if (!controller.signal.aborted) setErro(mensagemFinanceira(e)) })
            .finally(() => { if (!controller.signal.aborted) setCarregando(false) })
        return () => controller.abort()
    }, [versao])

    function recarregar() {
        setErro("")
        setCarregando(true)
        setVersao(v => v + 1)
    }

    function atualizar(atual) {
        setLista(itens => itens.map(m => m.id === atual.id ? atual : m))
    }

    const selecionada = lista.find(m => m.id === id)
    const filtradas = lista.filter(m => m.aluno_nome.toLowerCase().includes(nome.trim().toLowerCase())
        && (!mes || mes === m.mes_referencia) && (status === "abertas" ? m.status !== "pago" : !status || status === m.status)
        && (!modalidade || modalidade === m.modalidade))

    return <main className="w-full px-6 py-10 text-left">
        <h1 className="text-3xl font-semibold text-white mb-5">Financeiro</h1>
        <nav className="flex flex-wrap gap-2 mb-5">
            {abas.map(item => <button key={item} aria-pressed={aba === item}
                className={"rounded-md px-3 py-2 text-sm font-medium " + (aba === item ? "bg-purple-600 text-white" : "bg-white text-gray-700")}
                onClick={() => { setId(null); setAba(item) }}>{item}</button>)}
        </nav>
        <div className="acesso financeiro grid gap-3 text-sm">
            {erro && <div role="alert" className="painel">{erro}<button onClick={recarregar}>Tentar novamente</button></div>}
            {aba === "Configurações" && <Configuracao />}
            {aba === "Auditoria" && <Auditoria key={id} mensalidade={id ?? ""} />}
            {aba === "Geração mensal" && <Geracao recarregar={recarregar} />}
            {aba === "Mensalidades" && (selecionada ?
                <DetalheMensalidade m={selecionada} atualizar={atualizar} voltar={() => setId(null)}
                    auditar={() => setAba("Auditoria")} pagar={pagamento => setPagando({ id, pagamento })} /> :
                <>
                    <section className="painel">
                        <div className="grade">
                            <label>Pesquisar aluno<input type="search" value={nome} onChange={e => setNome(e.target.value)} /></label>
                            <label>Competência<input type="month" value={mes} onChange={e => setMes(e.target.value)} /></label>
                            <label>Situação<select value={status} onChange={e => setStatus(e.target.value)}>
                                <option value="">Todas</option>
                                <option value="abertas">Em aberto</option>
                                {Object.entries(situacoes).map(([chave, texto]) => <option key={chave} value={chave}>{texto}</option>)}
                            </select></label>
                            <label>Modalidade<select value={modalidade} onChange={e => setModalidade(e.target.value)}>
                                <option value="">Todas</option><option value="individual">Individual</option><option value="turma">Coletiva</option>
                            </select></label>
                            <button className="neutro" onClick={() => { setNome(""); setMes(""); setStatus(""); setModalidade("") }}>Limpar filtros</button>
                        </div>
                        <p>{carregando ? "Carregando…" : filtradas.length + " mensalidade(s)"}</p>
                    </section>
                    {!carregando && filtradas.map(m => <article className="painel" key={m.id}>
                        <div className="flex flex-wrap items-center gap-3">
                            <div className="grow">
                                <strong className="text-base">{m.aluno_nome}</strong>
                                <span className={"ml-3 rounded-full px-2 py-1 text-xs " + estilos[m.status]}>{situacoes[m.status]}</span>
                                {m.parcialmente_pago && <strong> · Pagamento parcial</strong>}
                                {m.possui_excedente && <strong> · Excedente {reais(m.valor_excedente)}</strong>}
                                <p className="my-1 text-gray-500">#{m.id} · {m.mes_referencia} · {modalidades[m.modalidade] || "Sem modalidade"} · Vencimento {dataBR(m.data_vencimento)}</p>
                                <p>Total {reais(m.valor_total)} · Pago {reais(m.valor_pago)} · <strong>Saldo {reais(m.saldo_pendente)}</strong></p>
                            </div>
                            <button onClick={() => setId(m.id)}>Detalhes</button>
                            {m.status !== "pago" && <button className="positivo" onClick={() => setPagando({ id: m.id })}>Pagar</button>}
                        </div>
                    </article>)}
                </>)}
        </div>
        {pagando && <Quitacao mensalidade={lista.find(m => m.id === pagando.id)} pagamento={pagando.pagamento}
            opcoes={lista} atualizar={atualizar} fechar={() => setPagando(null)} />}
    </main>
}
