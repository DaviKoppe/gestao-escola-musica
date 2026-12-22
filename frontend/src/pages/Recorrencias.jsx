import { useState } from "react"
import { Link } from "react-router-dom"
import api from "../services/api"
import { competenciaAtual, dataBR } from "../services/financeiro"
import { erroAcademico, hora, mensagem, useAcademico } from "../services/academico"
import { Area } from "../components/Academico"
import Agendamento from "../components/Agendamento"

function Geracao() {
    const [mes, setMes] = useState(competenciaAtual)
    const [plano, setPlano] = useState(null)
    const [erro, setErro] = useState("")
    const [ocupado, setOcupado] = useState(false)
    async function consultar(gerar) {
        if (ocupado || (gerar && !window.confirm("Gerar todas as ocorrências de " + mes + "?"))) return
        setOcupado(true)
        setErro("")
        try {
            const resposta = gerar ? await api.post("/api/aulas/gerar-recorrencias/", { mes }) :
                await api.get("/api/aulas/previa-recorrencias/", { params: { mes } })
            setPlano(resposta.data)
        } catch (e) {
            setPlano(e.response?.data?.conflitos ? e.response.data : null)
            if (!e.response?.data?.conflitos) setErro(erroAcademico(e))
        } finally {
            setOcupado(false)
        }
    }
    return <fieldset className="painel" disabled={ocupado}>
        <h2>Geração mensal</h2>
        <div className="acoes">
            <label>Competência<input type="month" value={mes} onChange={e => {
                setMes(e.target.value)
                setPlano(null)
                setErro("")
            }} /></label>
            <button disabled={!mes} onClick={() => consultar(false)}>{ocupado ? "Consultando…" : "Consultar prévia"}</button>
        </div>
        {erro && <p role="alert">{erro}</p>}
        {plano && <>
            <p>{mes} · {plano.aulas_ja_existentes} já existentes · {plano.aulas_previstas} previstas</p>
            {!plano.pode_gerar && <div role="alert">
                <strong>Geração bloqueada. Resolva os conflitos e consulte novamente.</strong>
                {plano.conflitos.map((c, i) => <p key={i}>Série #{c.recorrencia} · {c.data && dataBR(c.data)} · {mensagem(c.erro)}</p>)}
            </div>}
            {plano.ocorrencias && <ul className="max-h-64 overflow-auto">
                {plano.ocorrencias.map(o => <li key={o.recorrencia + o.data}>
                    #{o.recorrencia} · {dataBR(o.data)} · {hora(o.hora_inicio)} · {o.nome} · {o.professor}
                    {o.cortesia && <strong> · Cortesia</strong>}
                </li>)}
            </ul>}
            {plano.pode_gerar && (plano.ocorrencias ?
                <button disabled={!plano.aulas_previstas} onClick={() => consultar(true)}>Confirmar geração</button> :
                <p role="status">{plano.aulas_criadas} aulas criadas. <Link to="/aulas">Abrir agenda</Link></p>)}
        </>}
    </fieldset>
}

export default function Recorrencias() {
    const estado = useAcademico("series turmas alunos professores horarios")
    const { dados, executar } = estado
    const [edicao, setEdicao] = useState(null)
    function editar(item) {
        estado.limpar()
        setEdicao(item)
    }
    return <Area titulo="Recorrências" estado={estado}>{dados && (edicao ?
        <Agendamento serie estado={estado} atual={edicao} fechar={() => setEdicao(null)} /> :
        <>
            <Geracao key={JSON.stringify(dados.series)} />
            <section className="painel">
                <button onClick={() => editar({})}>Nova recorrência</button>
                {!dados.series.length && <p>Nenhuma recorrência cadastrada.</p>}
                {dados.series.map(s => <article className="grid gap-2 border-t pt-3" key={s.id}>
                    <strong>#{s.id} · {s.turma_nome || s.aluno_nome} · {s.turma ? "Coletiva" : "Individual"} · {s.ativo ? "Ativa" : "Encerrada"}</strong>
                    <p>{s.curso_nome} · {s.professor_nome} · {s.dia_semana} {hora(s.hora_inicio)} · {dataBR(s.data_inicio)} até {s.data_fim ? dataBR(s.data_fim) : "sem data final"}</p>
                    <div className="acoes">
                        {s.ativo && <>
                            <button onClick={() => editar(s)}>Editar série</button>
                            <button className="secundario" onClick={() => {
                                if (window.confirm("Encerrar a série #" + s.id + "? As aulas geradas serão mantidas."))
                                    executar(() => api.patch("/recorrencias-aulas/" + s.id + "/", { ativo: false }), "Série encerrada.")
                            }}>Encerrar</button>
                        </>}
                        <button className="perigo" onClick={() => {
                            if (window.confirm("Excluir permanentemente a série #" + s.id + " sem histórico?"))
                                executar(() => api.delete("/recorrencias-aulas/" + s.id + "/"), "Série excluída.")
                        }}>Excluir série</button>
                    </div>
                </article>)}
            </section>
        </>)}</Area>
}
