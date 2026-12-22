import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import api, { mensagemErro } from "../services/api"
import { useAuth } from "../services/auth"
import { competenciaAtual, dataBR, hoje, reais } from "../services/financeiro"
import { hora, horarioAtual, filtroFrequenciasPendentes } from "../services/academico"
import "./dashboard.css"

function Indicador({ nome, valor, legenda, destaque }) {
    return <div className={destaque ? "cartao destaque" : "cartao"}>
        <span>{nome}</span>
        <strong className="numero">{valor}</strong>
        {legenda && <small>{legenda}</small>}
    </div>
}

function ListaAulas({ titulo, aulas, docente = false }) {
    return <section className="cartao">
        <h2>{titulo}</h2>
        {!aulas.length && <p>Nenhuma aula neste período.</p>}
        <ul>{aulas.map(a => <li key={a.id}>
            <div><strong>{a.turma_nome || a.aluno_nome}</strong>
                <small>{a.curso_nome} · {docente ? a.status : a.professor_nome}</small></div>
            <time>{dataBR(a.data)} · {hora(a.hora_inicio)}</time>
        </li>)}</ul>
        <Link to={docente ? "/agenda" : "/aulas"}>Abrir agenda</Link>
    </section>
}

function Professor({ aulas }) {
    const dia = hoje()
    const horario = horarioAtual()
    const doDia = aulas.filter(a => a.data === dia && a.status !== "cancelada")
    const proximas = aulas.filter(a => a.status === "agendada" &&
        (a.data > dia || (a.data === dia && a.hora_inicio >= horario)))
    const pendentes = aulas.filter(filtroFrequenciasPendentes())
    const quantidade = pendentes.reduce((n, a) => n + a.frequencias.filter(f => f.status === "pendente").length, 0)
    return <>
        <div className="atalhos">
            <Link to="/agenda?pendentes=1">Registrar frequências</Link>
            <Link to="/disponibilidade">Minha disponibilidade</Link>
            <Link to="/agenda?diretorio=1">Meus alunos e turmas</Link>
        </div>
        <div className="metricas">
            <Indicador nome="Aulas de hoje" valor={doDia.length} legenda={dataBR(dia)} destaque />
            <Indicador nome="Realizadas hoje" valor={doDia.filter(a => a.status === "realizada").length} />
            <Indicador nome="Frequências pendentes" valor={quantidade} legenda="Aulas já iniciadas" />
        </div>
        <div className="colunas">
            <ListaAulas docente titulo="Próximas aulas" aulas={proximas.slice(0, 5)} />
            <ListaAulas docente titulo="Agenda de hoje" aulas={doDia} />
        </div>
        <section className="cartao">
            <h2>Frequências a registrar</h2>
            {!pendentes.length && <p>Sem pendências de frequência.</p>}
            <ul>{pendentes.slice(0, 5).map(a => <li key={a.id}>
                <span>{a.data && dataBR(a.data)} · {hora(a.hora_inicio)} · {a.turma_nome || a.aluno_nome}</span>
                <Link to={"/agenda?pendentes=1&dia=" + a.data}>Registrar frequência</Link>
            </li>)}</ul>
        </section>
    </>
}

function Gestao({ dados, mes, selecionar }) {
    const { academico_atual: atual, mensalidades: m, receitas, atrasadas } = dados
    const cobrancas = "/mensalidades?mes=" + mes
    const situacoes = [
        ["Pagas", "pago", m.pagas], ["Pendentes", "pendente", m.pendentes], ["Atrasadas", "atrasado", m.atrasadas],
    ]
    return <>
        <nav className="atalhos" aria-label="Ações rápidas">
            <Link to="/alunos?acao=novo">Cadastrar aluno</Link>
            <Link to="/aulas?acao=nova">Agendar aula</Link>
            <Link to={cobrancas + "&status=abertas"}>Registrar pagamento</Link>
            <Link to={cobrancas + "&status=atrasado"}>Consultar atrasadas</Link>
            <Link to="/aulas?experimentais=1">Gerenciar experimentais</Link>
        </nav>
        <h2>Situação atual · {dataBR(atual.hoje)}</h2>
        <div className="metricas">
            <Indicador nome="Alunos ativos" valor={dados.alunos.ativos} destaque />
            <Indicador nome="Aulas previstas para hoje" valor={atual.aulas_hoje} legenda="Com situação agendada" />
            <Indicador nome="Aguardando efetivação" valor={atual.aguardando_efetivacao.length} legenda="Experimentais com aula realizada" />
        </div>
        <div className="colunas">
            <ListaAulas titulo="Próximas aulas" aulas={atual.proximas} />
            <section className="cartao">
                <h2>Alunos experimentais</h2>
                {!atual.aguardando_efetivacao.length && <p>Ninguém aguardando efetivação.</p>}
                <ul>{atual.aguardando_efetivacao.slice(0, 5).map(a => <li key={a.id}>
                    <strong>{a.nome}</strong><Link to={"/aulas?experimentais=1&aluno=" + a.id}>Revisar aula</Link>
                </li>)}</ul>
                <Link to="/aulas?experimentais=1">Ver lista de efetivação</Link>
            </section>
        </div>
        <div className="cabecalho">
            <div><h2>Financeiro · {dataBR(mes)}</h2>
                <p>Valores por competência da mensalidade, independentemente da data de entrada em caixa.</p></div>
            <label>Competência <input type="month" required value={mes}
                onChange={e => { if (e.target.value && e.target.validity.valid) selecionar(e.target.value) }} /></label>
        </div>
        <div className="metricas">
            <Indicador nome="Total recebido" valor={reais(receitas.recebido)} destaque />
            <Indicador nome="Saldo em aberto" valor={reais(receitas.saldo_pendente)} legenda={"A vencer ou hoje · " + reais(receitas.pendente)} />
            <Indicador nome="Saldo atrasado" valor={reais(receitas.atrasado)} legenda="Incluído no saldo em aberto" />
        </div>
        <div className="colunas">
            <section className="cartao">
                <h2>Mensalidades · {m.total}</h2>
                {m.total ? situacoes.map(([titulo, status, qtd]) =>
                    <Link className="faixa" key={status} to={cobrancas + "&status=" + status}>
                        <span>{titulo}</span><progress aria-label={titulo} className={status} value={qtd} max={m.total} />
                        <strong>{qtd}</strong>
                    </Link>) : <p>Nenhuma mensalidade nesta competência.</p>}
                <Link to={cobrancas}>Ver mensalidades</Link>
            </section>
            <section className="cartao">
                <h2>Mensalidades atrasadas</h2>
                {!atrasadas.length && <p>Nenhuma mensalidade atrasada nesta competência.</p>}
                <ul>{atrasadas.slice(0, 5).map(a => <li key={a.id}>
                    <div><strong>{a.aluno_nome}</strong><small>Venceu em {dataBR(a.vencimento)}</small></div>
                    <strong>{reais(a.saldo)}</strong>
                </li>)}</ul>
                <Link to={cobrancas + "&status=atrasado"}>Ver todas as atrasadas</Link>
            </section>
        </div>
    </>
}

export default function Dashboard() {
    const { usuario } = useAuth()
    const gestao = usuario.permissoes.includes("dashboard")
    const [params, setParams] = useSearchParams()
    const mes = params.get("mes") || competenciaAtual()
    const setMes = valor => setParams({ mes: valor }, { replace: true })
    const [resultado, setResultado] = useState(null)
    const [versao, atualizar] = useState(0)
    const url = gestao ? "/api/dashboard/?mes=" + encodeURIComponent(mes) : "/aulas/"
    function recarregar() {
        setResultado(null)
        atualizar(v => v + 1)
    }
    useEffect(() => {
        let controller
        function consultar() {
            controller?.abort()
            controller = new AbortController()
            const { signal } = controller
            api.get(url, { signal, timeout: 20000 })
                .then(({ data }) => { if (!signal.aborted) setResultado({ url, data }) })
                .catch(e => { if (!signal.aborted) setResultado({ url, erro: mensagemErro(e) }) })
        }
        consultar()
        window.addEventListener("focus", consultar)
        const timer = setInterval(() => { if (!document.hidden) consultar() }, 60000)
        return () => {
            controller.abort()
            window.removeEventListener("focus", consultar)
            clearInterval(timer)
        }
    }, [url, versao])
    const carregando = resultado?.url !== url
    return <main className="visao">
        <header className="cabecalho">
            <h1>{gestao ? "Visão geral" : "Meu painel"}</h1>
            <button disabled={carregando} onClick={recarregar}>Atualizar</button>
        </header>
        {carregando ? <p role="status">Carregando indicadores…</p> :
            resultado.erro ? <section className="cartao" role="alert">
                <p>{resultado.erro}</p>
                {gestao && <button onClick={() => setMes(competenciaAtual())}>Competência atual</button>}
            </section> :
            gestao ? <Gestao dados={resultado.data} mes={mes} selecionar={setMes} /> :
                <Professor aulas={resultado.data} />}
    </main>
}
