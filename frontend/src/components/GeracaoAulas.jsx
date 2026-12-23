import { useState } from "react"
import { Link } from "react-router-dom"
import api from "../services/api"
import { competenciaAtual, dataBR } from "../services/financeiro"
import { erroAcademico, hora, mensagem } from "../services/academico"

export default function Geracao({ inicial, atualizar, serie }) {
    const [mes, setMes] = useState(inicial || competenciaAtual())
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
            if (gerar) await atualizar?.()
        } catch (e) {
            setPlano(e.response?.data?.conflitos ? e.response.data : null)
            if (!e.response?.data?.conflitos) setErro(erroAcademico(e))
        } finally {
            setOcupado(false)
        }
    }
    return <fieldset className="painel" disabled={ocupado}>
        <h2>Geração mensal</h2>
        <p>A prévia não reserva horários. A confirmação gera as aulas de todas as séries da escola na competência.</p>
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
                {plano.conflitos.map((c, i) => <section key={i} className="mt-3">
                    <strong>{[c.data && dataBR(c.data), c.hora_inicio && hora(c.hora_inicio),
                        c.nome, c.curso, c.professor].filter(Boolean).join(" · ")}</strong>
                    <p>{mensagem(c.erro)}</p>
                    {c.aulas?.map(a => <div key={a.id}>
                        <p>{a.motivo} · {hora(a.inicio)}–{hora(a.fim)} · {a.nome} · {a.curso} · Prof. {a.professor} · {a.status}</p>
                        <Link reloadDocument to={"/aulas?dia=" + c.data + "&aula=" + a.id}>Ver detalhes da aula</Link>
                        {a.vinculavel && <p>Nos detalhes, escolha “Configurar recorrência semanal” para vincular esta aula avulsa à série.</p>}
                    </div>)}
                </section>)}
            </div>}
            {serie && plano.ocorrencias && <strong>Série #{serie} · {plano.ocorrencias.filter(o => o.recorrencia === serie).length} previstas, ainda não agendadas</strong>}
            {plano.ocorrencias && <ul className="max-h-64 overflow-auto">
                {plano.ocorrencias.map(o => <li className={o.recorrencia === serie ? "font-bold" : ""} key={o.recorrencia + o.data}>
                    #{o.recorrencia} · {dataBR(o.data)} · {hora(o.hora_inicio)} · {o.nome} · {o.professor}
                    {o.cortesia && <strong> · Cortesia</strong>}
                </li>)}
            </ul>}
            {plano.pode_gerar && (plano.ocorrencias ?
                <button disabled={!plano.aulas_previstas} onClick={() => consultar(true)}>Confirmar geração</button> :
                <p role="status">{plano.aulas_criadas} aulas criadas. <Link reloadDocument to={"/aulas?mes=" + mes}>Abrir lista do mês</Link></p>)}
        </>}
    </fieldset>
}
