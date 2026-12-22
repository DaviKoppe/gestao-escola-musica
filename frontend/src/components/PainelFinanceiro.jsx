import { useEffect, useState } from "react"
import api from "../services/api"
import { useAuth } from "../services/auth"
import { competenciaAtual, dataBR, formas, mensagemFinanceira, reais } from "../services/financeiro"

export function Juros({ dados }) {
    return <>
        <label>Juros (%)<input name="juros_percentual" defaultValue={dados.juros_percentual}
            type="number" min="0" step="0.0001" max="999.9999" required /></label>
        <label>Incidência<select name="juros_tipo" defaultValue={dados.juros_tipo}>
            <option value="unico">Única</option><option value="mensal">Mensal</option><option value="diario">Diária</option>
        </select></label>
    </>
}

const config = "/api/financeiro/configuracao/"

export function Configuracao() {
    const { usuario } = useAuth()
    const editar = usuario.permissoes.includes("configurar_financeiro")
    const [dados, setDados] = useState(null)
    const [aviso, setAviso] = useState("")
    const [erro, setErro] = useState("")
    const [ocupado, setOcupado] = useState(false)
    useEffect(() => {
        api.get(config).then(r => setDados(r.data)).catch(e => setErro(mensagemFinanceira(e)))
    }, [])

    async function salvar(e) {
        e.preventDefault()
        const valores = Object.fromEntries(new FormData(e.currentTarget))
        if (!valores.valor_turma) valores.valor_turma = null
        setOcupado(true)
        setErro("")
        setAviso("")
        try {
            setDados((await api.patch(config, valores)).data)
            setAviso("Padrões atualizados.")
        } catch (e) {
            setErro(mensagemFinanceira(e))
        } finally {
            setOcupado(false)
        }
    }
    return <section className="painel">
        <h2>Configurações financeiras</h2>
        <p>Os padrões valem para novas cobranças. Mensalidades já geradas permanecem inalteradas.</p>
        {!editar && <p>Somente leitura para a secretaria.</p>}
        {!dados && !erro && <p>Carregando…</p>}
        {dados && <form onSubmit={salvar} key={JSON.stringify(dados)}>
            <fieldset disabled={!editar || ocupado} className="grade">
                <label>Individual (R$)<input name="valor_individual" required type="number" min="0" step="0.01" defaultValue={dados.valor_individual} /></label>
                <label>Coletiva (R$, opcional)<input name="valor_turma" type="number" min="0" step="0.01" defaultValue={dados.valor_turma ?? ""} /></label>
                <Juros dados={dados} />
                {editar && <button>Salvar padrões</button>}
            </fieldset>
        </form>}
        {aviso && <p role="status">{aviso}</p>}
        {erro && <p role="alert">{erro}</p>}
    </section>
}

export function Geracao({ recarregar }) {
    const [mes, setMes] = useState(competenciaAtual)
    const [plano, setPlano] = useState(null)
    const [erro, setErro] = useState("")
    const [ocupado, setOcupado] = useState(false)
    async function consultar(gerar) {
        if (ocupado || (gerar && !window.confirm("Gerar mensalidades de " + mes + " para todos os elegíveis?"))) return
        setOcupado(true)
        setErro("")
        try {
            const base = "/api/mensalidades/"
            const { data } = gerar ? await api.post(base + "gerar/", { mes }) :
                await api.get(base + "previa/", { params: { mes } })
            setPlano(data)
            if (gerar) recarregar()
        } catch (e) {
            if (e.response?.data?.impedimentos) setPlano(e.response.data)
            else {
                setPlano(null)
                setErro(mensagemFinanceira(e))
            }
        } finally {
            setOcupado(false)
        }
    }
    return <section className="painel">
        <h2>Geração mensal</h2>
        <fieldset disabled={ocupado} className="flex flex-wrap items-end gap-3">
            <label>Competência<input type="month" value={mes} onChange={e => {
                setMes(e.target.value)
                setPlano(null)
                setErro("")
            }} /></label>
            <button disabled={!mes} onClick={() => consultar(false)}>{ocupado ? "Aguarde…" : "Consultar prévia"}</button>
        </fieldset>
        {erro && <p role="alert">{erro}</p>}
        {plano && <>
            <strong>{plano.mes} · {plano.elegiveis} elegíveis · {plano.mensalidades_ja_existentes} já existentes</strong>
            {plano.alunos_elegiveis && <ul className="max-h-60 overflow-auto">
                {plano.alunos_elegiveis.map(a => <li key={a.id}>{a.nome} · #{a.id}</li>)}
            </ul>}
            {!plano.pode_gerar && <div role="alert">
                <strong>Revise os cadastros e os valores da modalidade. Consulte a prévia novamente.</strong>
                {plano.impedimentos.map(i => <p key={i.aluno}>{i.nome} (#{i.aluno}) — {i.motivo}</p>)}
            </div>}
            {plano.mensalidades_criadas !== undefined ?
                <p role="status">Geração concluída · {plano.mensalidades_criadas} criadas</p> :
                <button disabled={ocupado || !plano.pode_gerar} onClick={() => consultar(true)}>Confirmar geração</button>}
        </>}
    </section>
}

const tipos = { criacao: "Criação", edicao: "Edição", transferencia: "Transferência", exclusao: "Exclusão" }

function Registro({ titulo, dados }) {
    return <div className="rounded-md bg-gray-50 p-3">
        <strong>{titulo}</strong>
        {dados ? <>
            <p>Aluno #{dados.aluno} · Mensalidade #{dados.mensalidade} · {dados.mes_referencia}</p>
            <p>{reais(dados.valor_pago)} · {formas[dados.forma_pagamento]} · {dataBR(dados.data_pagamento)}</p>
            <p>Nota {dados.numero_nota || "—"}</p>
        </> : <p>—</p>}
    </div>
}

export function Auditoria({ mensalidade }) {
    const [filtros, setFiltros] = useState(mensalidade ? { mensalidade } : {})
    const [eventos, setEventos] = useState([])
    const [erro, setErro] = useState("")
    const [ocupado, setOcupado] = useState(true)
    useEffect(() => {
        const controller = new AbortController()
        api.get("/api/auditoria-pagamentos/", { params: filtros, signal: controller.signal })
            .then(r => setEventos(r.data))
            .catch(e => { if (!controller.signal.aborted) setErro(mensagemFinanceira(e)) })
            .finally(() => { if (!controller.signal.aborted) setOcupado(false) })
        return () => controller.abort()
    }, [filtros])
    return <section className="painel">
        <h2>Auditoria de pagamentos</h2>
        <form className="grade" onSubmit={e => {
            e.preventDefault()
            setErro("")
            setOcupado(true)
            setFiltros(Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v)))
        }}>
            <label>Pagamento nº<input name="pagamento" type="number" min="1" /></label>
            <label>Mensalidade nº<input name="mensalidade" type="number" min="1" defaultValue={mensalidade} /></label>
            <label>Aluno nº<input name="aluno" type="number" min="1" /></label>
            <label>Operação<select name="tipo"><option value="">Todas</option>
                {Object.entries(tipos).map(([id, nome]) => <option key={id} value={id}>{nome}</option>)}
            </select></label>
            <label>De<input type="date" name="data_inicio" /></label>
            <label>Até<input type="date" name="data_fim" /></label>
            <button disabled={ocupado}>Filtrar histórico</button>
        </form>
        {erro ? <p role="alert">{erro}</p> : ocupado ? <p>Consultando…</p> : eventos.length === 0 ?
            <p>Nenhuma alteração encontrada.</p> : eventos.map(e => <article className="grid gap-2 border-t pt-3" key={e.id}>
                <strong>{tipos[e.tipo]} · Pagamento #{e.pagamento_id} · {e.usuario_nome || "Sem identificação"} · {new Date(e.ocorrido_em).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })}</strong>
                {e.motivo && <p>Motivo — {e.motivo}</p>}
                <div className="grid gap-2 md:grid-cols-2">
                    <Registro titulo="Antes" dados={e.anterior} />
                    <Registro titulo="Depois" dados={e.posterior} />
                </div>
            </article>)}
    </section>
}
