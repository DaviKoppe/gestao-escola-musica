import { useEffect, useState } from "react"
import api from "../services/api"
import { dataBR } from "../services/financeiro"
import { erroAcademico, hora } from "../services/academico"
import "../pages/academico.css"

export function Area({ titulo, estado, children }) {
    return <main className="acesso academico p-5">
        <h1 className="text-3xl font-semibold text-white mb-5">{titulo}</h1>
        {(estado.erro || estado.aviso || estado.ocupado || !estado.dados) &&
            <div className="painel sticky top-0 z-10 mb-3" role={estado.erro ? "alert" : "status"}>
                {estado.erro || (estado.ocupado ? "Atualizando…" : estado.aviso || "Carregando…")}
                {estado.erro && !estado.dados && <button onClick={estado.atualizar}>Tentar novamente</button>}
            </div>}
        <fieldset disabled={estado.ocupado} className="grid gap-3 min-w-0">{children}</fieldset>
    </main>
}

export function Opcoes({ lista, texto = item => item.nome }) {
    return lista.map(item => <option key={item.id} value={item.id}>{texto(item)}</option>)
}

export function Frequencias({ aula, registrar, aluno }) {
    const itens = aula.frequencias.filter(f => !aluno || f.aluno === aluno)
    return <div className="flex flex-wrap gap-3">
        {!itens.length && <small>Sem registros de frequência.</small>}
        {itens.map(f => <label key={f.id}>{f.aluno_nome}
            {registrar && !["cancelada", "falta"].includes(aula.status) ?
                <select value={f.status} onChange={e => registrar(f.id, e.target.value)}>
                    <option value="pendente">Pendente</option>
                    <option value="presente">Presente</option>
                    <option value="falta">Falta</option>
                </select> : " · " + f.status}
        </label>)}
    </div>
}

export function Historico({ aluno, turma }) {
    const [aulas, setAulas] = useState(null)
    const [erro, setErro] = useState("")
    useEffect(() => {
        const controller = new AbortController()
        api.get("/aulas/", { params: { aluno, turma }, signal: controller.signal })
            .then(r => setAulas(r.data))
            .catch(e => { if (!controller.signal.aborted) setErro(erroAcademico(e)) })
        return () => controller.abort()
    }, [aluno, turma])
    return <section className="grid gap-2 mt-2">
        <strong>Histórico acadêmico</strong>
        {erro ? <p role="alert">{erro}</p> : !aulas ? "Carregando…" : !aulas.length ? "Sem aulas registradas." :
            aulas.map(a => <div className="border-t py-2" key={a.id}>
                <p>#{a.id} · {a.data && dataBR(a.data)} · {hora(a.hora_inicio)} · {a.curso_nome} · {a.professor_nome} · {a.turma_nome || "Individual"} · {a.tipo} · {a.status}{a.cortesia && " · cortesia"}</p>
                <Frequencias aula={a} aluno={aluno} />
            </div>)}
    </section>
}
