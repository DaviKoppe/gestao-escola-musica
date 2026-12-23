import { useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { useAuth } from "../services/auth"
import api from "../services/api"
import { dataBR, hoje } from "../services/financeiro"
import { filtroFrequenciasPendentes, hora, useAcademico } from "../services/academico"
import { Area, Opcoes } from "../components/Academico"
import Semana from "../components/Semana"
import DetalhesAula from "../components/DetalhesAula"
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

function segunda(data) {
    const dia = new Date(data + "T12:00:00Z").getUTCDay()
    return deslocar(data, -((dia + 6) % 7))
}

export default function Aulas() {
    const { usuario } = useAuth()
    const gestao = usuario.permissoes.includes("academico")
    const estado = useAcademico(gestao ? "aulas alunos inativos professores turmas series" : "aulas alunos turmas", true)
    const { executar, dados } = estado
    const [params] = useSearchParams()
    const mes = /^\d{4}-(0[1-9]|1[012])$/.test(params.get("mes")) ? params.get("mes") : ""
    const [grade, setGrade] = useState(() => !mes && !params.has("pendentes") && !params.has("experimentais")
        && !params.has("dia") && !window.matchMedia("(max-width: 680px)").matches)
    const [inicio, setInicio] = useState(segunda(hoje()))
    const [selecionada, setSelecionada] = useState(() => Number(params.get("aula")) || null)
    const [sugestao, setSugestao] = useState(null)
    const [edicao, setEdicao] = useState(gestao && params.get("acao") === "nova" ? {} : null)
    const [f, setFiltros] = useState({ aluno: params.get("aluno"),
        inicio: mes ? mes + "-01" : params.get("dia"),
        fim: mes ? new Date(Date.UTC(Number(mes.slice(0, 4)), Number(mes.slice(5)), 0)).toISOString().slice(0, 10) : params.get("dia"),
        pendentes: params.has("pendentes"),
        experimentais: gestao && params.has("experimentais") })
    const [diretorio, setDiretorio] = useState(!gestao && params.has("diretorio"))

    function filtro(campo) {
        return { value: f[campo] || "", onChange: e => setFiltros({ ...f, [campo]: e.target.value }) }
    }
    const datas = Array.from({ length: 6 }, (_, i) => deslocar(inicio, i))
    function semana(passo) {
        const base = grade ? inicio : segunda(f.inicio || hoje())
        const nova = passo ? deslocar(base, passo * 7) : segunda(hoje())
        setInicio(nova)
        setFiltros({ ...f, inicio: nova, fim: deslocar(nova, 5) })
    }
    function abrir(aula) {
        estado.limpar()
        setSelecionada(aula.id)
    }
    function iniciar(aula, vaga) {
        estado.limpar()
        setSelecionada(null)
        setSugestao(vaga)
        setEdicao(aula)
        window.scrollTo(0, 0)
    }
    function finalizar(resposta) {
        setEdicao(null)
        setSugestao(null)
        if (!resposta) return
        const aula = resposta.data
        setInicio(segunda(aula.data))
        setFiltros({ professor: String(aula.professor) })
        if (aula.recorrencia) setSelecionada(aula.id)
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
    const professores = [...new Map([...(dados?.aulas || []).map(a => ({ id: a.professor, nome: a.professor_nome })),
        ...(dados?.professores || [])].map(p => [p.id, p])).values()]
    const professor = gestao ? Number(f.professor || dados?.professores[0]?.id || professores[0]?.id) : usuario.professor
    const detalhe = dados?.aulas.find(a => a.id === selecionada)
    const invalido = !grade && f.inicio && f.fim && f.inicio > f.fim
    const pendente = f.pendentes && filtroFrequenciasPendentes()
    const aulas = dados?.aulas.filter(a =>
        (!pendente || pendente(a))
        && (!f.experimentais || (a.tipo === "experimental" && a.status === "realizada" &&
            dados.alunos.some(x => x.experimental && x.curso === a.curso &&
                (x.id === a.aluno || a.frequencias.some(y => y.aluno === x.id)))))
        && (grade ? datas.includes(a.data) && a.professor === professor :
            (!f.inicio || a.data >= f.inicio) && (!f.fim || (a.data && a.data <= f.fim))
            && (!f.professor || a.professor === Number(f.professor)))
        && (!f.turma || a.turma === Number(f.turma))
        && (!f.status || a.status === f.status)
        && (!f.aluno || a.aluno === Number(f.aluno) || a.frequencias.some(x => x.aluno === Number(f.aluno))))
    return <Area titulo={gestao ? "Aulas" : "Minha agenda"} estado={estado}>{dados && <>
        {gestao && edicao ? <Agendamento estado={estado} atual={edicao} sugestao={sugestao} fechar={finalizar} /> :
            <section className="painel">
                <div className="acoes">
                    {gestao ? <button onClick={() => iniciar({})}>Agendar aula</button> :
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
                <button aria-pressed={grade} className={grade ? "" : "secundario"} onClick={() => {
                    if (!grade) setInicio(segunda(f.inicio || hoje()))
                    setGrade(true)
                }}>Grade semanal</button>
                <button aria-pressed={!grade} className={!grade ? "" : "secundario"} onClick={() => {
                    if (grade) setFiltros({ ...f, inicio, fim: datas[5], professor: String(professor || "") })
                    setGrade(false)
                }}>Lista</button>
                <button className="secundario" onClick={() => semana(-1)}>Semana anterior</button>
                <button onClick={() => semana(0)}>Esta semana</button>
                <button className="secundario" onClick={() => semana(1)}>Próxima semana</button>
                <button className="secundario" onClick={() => setFiltros({})}>Limpar filtros</button>
            </div>
            {f.pendentes && <strong>Frequências pendentes</strong>}
            {f.experimentais && <strong>Experimentais aguardando efetivação</strong>}
            <div className="grade">
                {grade ? <label>Semana de {dataBR(inicio)} até {dataBR(datas[5])}
                    <input type="date" value={inicio} onChange={e => { if (e.target.value) setInicio(segunda(e.target.value)) }} />
                </label> : <>
                    <label>De<input type="date" {...filtro("inicio")} /></label>
                    <label>Até<input type="date" {...filtro("fim")} /></label>
                </>}
                {gestao && <label>Professor<select {...filtro("professor")} value={grade ? professor || "" : f.professor || ""}>{!grade && <option value="">Todos</option>}<Opcoes lista={professores} /></select></label>}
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
        {grade && !edicao && <Semana datas={datas} professor={professor} aulas={aulas} dados={dados}
            abrir={abrir} agendar={gestao ? vaga => iniciar({}, vaga) : null} />}
        {!grade && !invalido && aulas.map(a => <article className="painel" key={a.id}>
            <div className="acoes">
                <strong>{a.data && dataBR(a.data)} · {hora(a.hora_inicio)} – {hora(a.hora_fim)} · {a.turma_nome || a.aluno_nome}</strong>
                <span className={"rounded-full text-xs px-3 py-1 " + situacoes[a.status][1]}>{situacoes[a.status][0]}</span>
                {(a.recorrencia || a.recorrente) && <span>Recorrente</span>}
                {a.cortesia && <strong>Cortesia</strong>}
            </div>
            <p>{a.curso_nome} · {a.professor_nome} · {a.turma ? "Coletiva" : "Individual"} · {a.tipo}</p>
            <button onClick={() => abrir(a)}>Detalhes e frequência</button>
        </article>)}
        {detalhe && <DetalhesAula aula={detalhe} estado={estado} gestao={gestao}
            fechar={() => setSelecionada(null)} remarcar={iniciar} alterar={alterar} registrar={registrar} efetivar={efetivar} />}
    </>}</Area>
}
