import { useEffect, useState } from "react"
import api, { mensagemErro } from "../services/api"

export default function Agenda() {
    const [aulas, setAulas] = useState(null)
    const [erro, setErro] = useState("")
    const [salvando, setSalvando] = useState(false)

    useEffect(() => {
        api.get("/aulas/").then(({ data }) => setAulas(data))
            .catch(error => setErro(mensagemErro(error)))
    }, [])

    async function registrar(id, status) {
        setErro("")
        setSalvando(true)
        try {
            const { data } = await api.patch(`/frequencias-aulas/${id}/`, { status })
            setAulas(atuais => atuais.map(aula => ({
                ...aula, frequencias: aula.frequencias.map(f => f.id === id ? data : f)
            })))
        } catch (error) {
            setErro(mensagemErro(error))
        } finally {
            setSalvando(false)
        }
    }

    return <main className="acesso grid content-start gap-4 p-5">
        <h2>Minha agenda</h2>
        {erro && <p role="alert">{erro}</p>}
        {!aulas && !erro && <p>Carregando aulas…</p>}
        {aulas?.length === 0 && <p>Nenhuma aula encontrada.</p>}
        {aulas?.map(aula => <article key={aula.id} className="painel">
            <div className="flex flex-wrap justify-between gap-2">
                <strong>{aula.data?.split("-").reverse().join("/") || "Sem data"} · {aula.hora_inicio?.slice(0, 5)} – {aula.hora_fim?.slice(0, 5)}</strong>
                <span>{aula.status}{aula.cortesia && " · cortesia"}</span>
            </div>
            <p>{aula.turma ? "Coletiva" : "Individual"} · {aula.tipo === "experimental" && "Experimental · "}{aula.curso_nome} · {aula.turma_nome || aula.aluno_nome}</p>
            {aula.frequencias.map(f => <label key={f.id} className="grid items-center gap-2 sm:grid-cols-2">
                {f.aluno_nome}
                <select disabled={salvando || ["cancelada", "falta"].includes(aula.status)} value={f.status}
                    onChange={e => registrar(f.id, e.target.value)}>
                    <option value="pendente">Pendente</option>
                    <option value="presente">Presente</option>
                    <option value="falta">Falta</option>
                </select>
            </label>)}
        </article>)}
    </main>
}
