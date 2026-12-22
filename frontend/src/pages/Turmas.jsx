import { useState } from "react"
import { Link } from "react-router-dom"
import api from "../services/api"
import { hora, horarioTexto, useAcademico } from "../services/academico"
import { Area, Historico, Opcoes } from "../components/Academico"

function Editor({ dados, turma, fechar, executar }) {
    const [curso, setCurso] = useState(turma.curso || "")
    const [professor, setProfessor] = useState(turma.professor || "")
    const [participantes, setParticipantes] = useState(turma.alunos ?? [])
    const docentes = dados.professores.filter(p => p.cursos.includes(curso))
    const horarios = dados.horarios.filter(h => h.ativo && h.professor === professor)
    const candidatos = [...dados.alunos, ...dados.inativos].filter(a =>
        (a.curso === curso && a.ativo) || participantes.includes(a.id))
    function salvar(e) {
        e.preventDefault()
        const valores = Object.fromEntries(new FormData(e.currentTarget))
        const removidos = turma.alunos?.filter(id => !participantes.includes(id)) ?? []
        if (removidos.length && !window.confirm("Remover os participantes " +
            removidos.map(id => [...dados.alunos, ...dados.inativos].find(a => a.id === id)?.nome || id).join(", ") +
            "? As frequências anteriores serão mantidas.")) return
        const payload = { nome: valores.nome, curso, horario: Number(valores.horario), alunos: participantes }
        executar(() => turma.id ? api.patch("/turmas/" + turma.id + "/", payload) :
            api.post("/turmas/", payload), "Turma salva.", fechar)
    }
    return <form className="painel" onSubmit={salvar}>
        <h2>{turma.id ? "Editar turma" : "Nova turma"}</h2>
        <div className="grade">
            <label>Nome da turma<input name="nome" required defaultValue={turma.nome} maxLength={150} /></label>
            <label>Curso<select value={curso} required onChange={e => {
                setCurso(Number(e.target.value))
                setProfessor("")
                setParticipantes([])
            }}><option value="">Selecione</option><Opcoes lista={dados.cursos} /></select></label>
            <label>Professor<select required value={professor} onChange={e => setProfessor(Number(e.target.value))}>
                <option value="">Selecione</option><Opcoes lista={docentes} /></select></label>
            <label>Horário semanal<select key={professor} name="horario" required defaultValue={professor === turma.professor ? turma.horario : ""}>
                <option value="">Selecione</option><Opcoes lista={horarios} texto={horarioTexto} /></select></label>
        </div>
        {professor && !horarios.length && <Link to={"/disponibilidade?professor=" + professor}>Cadastrar disponibilidade</Link>}
        <strong>Participantes · {participantes.length}</strong>
        <div className="grid gap-2 sm:grid-cols-2 max-h-64 overflow-y-auto">
            {!candidatos.length && <p>Selecione um curso com alunos ativos.</p>}
            {candidatos.map(a => <label key={a.id}>
                <input type="checkbox" checked={participantes.includes(a.id)} onChange={e => setParticipantes(
                    e.target.checked ? [...participantes, a.id] : participantes.filter(id => id !== a.id)
                )} /> {a.nome} #{a.id}{!a.ativo && " · inativo"}
            </label>)}
        </div>
        <div className="acoes"><button>Salvar turma</button><button type="button" className="secundario" onClick={fechar}>Cancelar</button></div>
    </form>
}

export default function Turmas() {
    const estado = useAcademico("turmas professores cursos horarios alunos inativos")
    const { dados, executar } = estado
    const [edicao, setEdicao] = useState(null)
    const [aberta, setAberta] = useState(null)
    const [busca, setBusca] = useState("")
    const [situacao, setSituacao] = useState("true")
    const [curso, setCurso] = useState("")
    const [professor, setProfessor] = useState("")
    const turmas = dados?.turmas.filter(t => t.nome.toLowerCase().includes(busca.toLowerCase())
        && (!situacao || String(t.ativo) === situacao) && (!curso || t.curso === Number(curso))
        && (!professor || t.professor === Number(professor)))
    function editar(t) {
        estado.limpar()
        setEdicao(t)
        window.scrollTo(0, 0)
    }
    return <Area titulo="Turmas" estado={estado}>{dados && <>
        {edicao ? <Editor dados={dados} turma={edicao} fechar={() => setEdicao(null)} executar={executar} /> :
            <div className="painel grade">
                <label>Pesquisar turma<input type="search" value={busca} onChange={e => setBusca(e.target.value)} /></label>
                <label>Situação<select value={situacao} onChange={e => setSituacao(e.target.value)}>
                    <option value="true">Ativas</option><option value="false">Inativas</option><option value="">Todas</option>
                </select></label>
                <label>Curso<select value={curso} onChange={e => setCurso(e.target.value)}><option value="">Todos</option><Opcoes lista={dados.cursos} /></select></label>
                <label>Professor<select value={professor} onChange={e => setProfessor(e.target.value)}><option value="">Todos</option><Opcoes lista={dados.professores} /></select></label>
                <button onClick={() => editar({})}>Nova turma</button>
            </div>}
        {!edicao && !turmas.length && <p className="painel">Nenhuma turma encontrada.</p>}
        {!edicao && turmas.map(t => <article key={t.id} className="painel">
            <h2>{t.nome} · #{t.id}{!t.ativo && " · Inativa"}</h2>
            <p>{t.curso_nome} · {t.professor_nome} · {t.dia_semana} {hora(t.hora_inicio)}</p>
            <p>Participantes ({t.alunos.length}) · {[...dados.alunos, ...dados.inativos].filter(a => t.alunos.includes(a.id))
                .map(a => a.nome + (a.ativo ? "" : " (inativo)")).join(", ") || "Nenhum"}</p>
            <div className="acoes">
                <button className="secundario" onClick={() => setAberta(aberta === t.id ? null : t.id)}>Aulas e frequências</button>
                {t.ativo && <>
                    <button onClick={() => editar(t)}>Editar turma</button>
                    <button className="perigo" onClick={() => {
                        if (window.confirm("Inativar a turma " + t.nome + " mantendo o histórico?"))
                            executar(() => api.delete("/turmas/" + t.id + "/"), "Turma inativada.")
                    }}>Inativar turma</button>
                </>}
            </div>
            {aberta === t.id && <Historico turma={t.id} />}
        </article>)}
    </>}</Area>
}
