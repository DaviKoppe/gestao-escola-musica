import { useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { useAuth } from "../services/auth"
import api from "../services/api"
import { dataBR, hoje } from "../services/financeiro"
import { filtroFrequenciasPendentes, hora, useAcademico } from "../services/academico"
import { Area, Frequencias, Opcoes } from "../components/Academico"
import Agendamento from "../components/Agendamento"

const situacoes = {
    agendada: ["Agendada", "bg-blue-100 text-blue-800"],
    realizada: ["Realizada", "bg-green-100 text-green-800"],
    cancelada: ["Cancelada", "bg-red-100 text-red-800"],
    falta: ["Falta", "bg-amber-100 text-amber-800"],
}

function deslocar(data, dias) {
    const dia = new Date(data + "T12:00:00Z")
    dia.setUTCDate(dia.getUTCDate() + dias)
    return dia.toISOString().slice(0, 10)
}

export default function Aulas() {
    const { usuario } = useAuth()
    const gestao = usuario.permissoes.includes("academico")
    const estado = useAcademico(gestao ? "aulas alunos inativos professores turmas" : "aulas alunos turmas")
    const { executar, dados } = estado
    const [params] = useSearchParams()
    const [edicao, setEdicao] = useState(gestao && params.get("acao") === "nova" ? {} : null)
    const [f, setFiltros] = useState({ aluno: params.get("aluno"),
        inicio: params.get("dia"), fim: params.get("dia"), pendentes: params.has("pendentes"),
        experimentais: gestao && params.has("experimentais") })
    const [diretorio, setDiretorio] = useState(!gestao && params.has("diretorio"))

    function filtro(campo) {
        return { value: f[campo] || "", onChange: e => setFiltros({ ...f, [campo]: e.target.value }) }
    }
    function semana(passo) {
        const base = passo && f.inicio ? f.inicio : hoje()
        const dia = new Date(base + "T12:00:00Z").getUTCDay()
        const inicio = deslocar(base, passo * 7 - ((dia + 6) % 7))
        setFiltros({ ...f, inicio, fim: deslocar(inicio, 6) })
    }
    function alterar(a, status) {
        const cancelar = status === "cancelada"
        const realizada = cancelar && a.status === "realizada"
        const aviso = realizada ? "Esta aula já foi realizada. As frequências serão preservadas. " : ""
        if (!window.confirm(aviso + (cancelar ? "Cancelar" : "Marcar como " + status) +
            " a aula #" + a.id + " de " + (a.turma_nome || a.aluno_nome) + "?")) return
        executar(() => api.patch("/aulas/" + a.id + "/", { status, confirmar_cancelamento: realizada }),
            "Aula " + status + (a.tipo === "experimental" ? ". Situação cadastral mantida." : "."))
    }
    function efetivar(aluno) {
        if (!window.confirm("Confirmar a efetivação de " + aluno.nome + " e a primeira mensalidade?")) return
        executar(() => api.post("/api/alunos/" + aluno.id + "/efetivar/"),
            r => r.data.efetivado ? "Aluno efetivado. Confira a cobrança em Mensalidades." : "Aluno já efetivado.")
    }
    function registrar(id, status) {
        executar(() => api.patch("/frequencias-aulas/" + id + "/", { status }), "Frequência registrada.")
    }
    const alunos = dados ? [...dados.alunos, ...(dados.inativos || [])] : []
    const invalido = f.inicio && f.fim && f.inicio > f.fim
    const pendente = f.pendentes && filtroFrequenciasPendentes()
    const aulas = dados?.aulas.filter(a =>
        (!pendente || pendente(a))
        && (!f.experimentais || (a.tipo === "experimental" && a.status === "realizada" &&
            dados.alunos.some(x => x.experimental && x.curso === a.curso &&
                (x.id === a.aluno || a.frequencias.some(y => y.aluno === x.id)))))
        && (!f.inicio || a.data >= f.inicio) && (!f.fim || (a.data && a.data <= f.fim))
        && (!f.professor || a.professor === Number(f.professor))
        && (!f.turma || a.turma === Number(f.turma))
        && (!f.status || a.status === f.status)
        && (!f.aluno || a.aluno === Number(f.aluno) || a.frequencias.some(x => x.aluno === Number(f.aluno))))
    const professores = [...new Map(dados?.aulas.map(a => [a.professor, { id: a.professor, nome: a.professor_nome }])).values()]

    return <Area titulo={gestao ? "Aulas" : "Minha agenda"} estado={estado}>{dados && <>
        {gestao && edicao ? <Agendamento estado={estado} atual={edicao} fechar={() => setEdicao(null)} /> :
            <section className="painel">
                <div className="acoes">
                    {gestao ? <button onClick={() => { estado.limpar(); setEdicao({}) }}>Agendar aula</button> :
                        <button onClick={() => setDiretorio(!diretorio)}>Meus alunos e turmas</button>}
                    <button className="secundario" onClick={estado.atualizar}>Atualizar agenda</button>
                    <Link to="/disponibilidade">Gerenciar disponibilidade</Link>
                    {gestao && <Link to="/recorrencias">Recorrências</Link>}
                </div>
                {diretorio && <>
                    <strong>Alunos autorizados</strong>
                    <p>{alunos.map(a => a.nome + " #" + a.id).join(", ") || "Nenhum aluno vinculado."}</p>
                    <strong>Turmas</strong>
                    {dados.turmas.length === 0 && <p>Nenhuma turma vinculada.</p>}
                    {dados.turmas.map(t => <p key={t.id}>{t.nome} · {t.curso_nome} · {t.dia_semana} {hora(t.hora_inicio)}
                        {!t.ativo && " · Inativa"} — {alunos.filter(a => t.alunos.includes(a.id)).map(a => a.nome).join(", ")}</p>)}
                </>}
            </section>}
        <section className="painel">
            <div className="acoes">
                <button className="secundario" onClick={() => semana(-1)}>Semana anterior</button>
                <button onClick={() => semana(0)}>Esta semana</button>
                <button className="secundario" onClick={() => semana(1)}>Próxima semana</button>
                <button className="secundario" onClick={() => setFiltros({})}>Limpar filtros</button>
            </div>
            {f.pendentes && <strong>Frequências pendentes</strong>}
            {f.experimentais && <strong>Experimentais aguardando efetivação</strong>}
            <div className="grade">
                <label>De<input type="date" {...filtro("inicio")} /></label>
                <label>Até<input type="date" {...filtro("fim")} /></label>
                {gestao && <label>Professor<select {...filtro("professor")}><option value="">Todos</option><Opcoes lista={professores} /></select></label>}
                <label>Aluno<select {...filtro("aluno")}><option value="">Todos</option><Opcoes lista={alunos} /></select></label>
                <label>Turma<select {...filtro("turma")}><option value="">Todas</option><Opcoes lista={dados.turmas} /></select></label>
                <label>Situação<select {...filtro("status")}><option value="">Todas</option>
                    {Object.entries(situacoes).map(([id, [nome]]) => <option key={id} value={id}>{nome}</option>)}
                </select></label>
            </div>
            {invalido ? <p role="alert">O início deve anteceder ou coincidir com o fim.</p> :
                !aulas.length ? <p>Sem aulas neste período ou filtro.</p> :
                    <p>{Object.entries(situacoes).map(([id, [nome]]) =>
                        nome + " · " + aulas.filter(a => a.status === id).length).join("   /   ")}</p>}
        </section>
        {!invalido && aulas.map((a, i) => <article key={a.id} className="painel">
            {(!i || aulas[i - 1].data !== a.data) && <h2>{a.data ? new Date(a.data + "T12:00:00").toLocaleDateString("pt-BR",
                { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "Sem data"}</h2>}
            <div className="acoes">
                <strong>{hora(a.hora_inicio)} – {hora(a.hora_fim)} · #{a.id} · {a.turma_nome || a.aluno_nome}</strong>
                <span className={"rounded-full text-xs px-3 py-1 " + situacoes[a.status][1]}>{situacoes[a.status][0]}</span>
                {a.cortesia && <strong className="text-purple-700">Cortesia</strong>}
                {a.data_original && a.data_original !== a.data && <span>Original em {dataBR(a.data_original)}</span>}
            </div>
            <p>{a.curso_nome} · {a.professor_nome} · {a.turma ? "Coletiva" : "Individual"} · {a.tipo === "experimental" ? "Experimental" : "Regular"}
                {gestao && a.aluno && (a.aluno_experimental ? " · Cadastro experimental" : " · Cadastro regular")}</p>
            {a.observacoes && <p>{a.observacoes}</p>}
            <Frequencias aula={a} registrar={registrar} />
            {gestao && !edicao && a.status !== "cancelada" && <div className="acoes">
                {a.status === "agendada" && <>
                    <button onClick={() => alterar(a, "realizada")}>Marcar realizada</button>
                    {!a.turma && <button className="secundario" onClick={() => alterar(a, "falta")}>Registrar falta</button>}
                    <button className="secundario" onClick={() => {
                        estado.limpar()
                        setEdicao(a)
                        window.scrollTo(0, 0)
                    }}>Remarcar</button>
                </>}
                {a.tipo === "experimental" && a.status === "realizada" &&
                    dados.alunos.filter(x => x.experimental && x.curso === a.curso &&
                        (a.aluno === x.id || a.frequencias.some(y => y.aluno === x.id))).map(x =>
                        <button key={x.id} onClick={() => efetivar(x)}>Efetivar {x.nome}</button>)}
                <button className="perigo" onClick={() => alterar(a, "cancelada")}>Cancelar aula</button>
            </div>}
        </article>)}
    </>}</Area>
}
