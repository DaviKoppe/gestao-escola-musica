import { useEffect, useRef, useState } from "react"
import api from "../services/api"
import { dataBR } from "../services/financeiro"
import { configuracao, hora } from "../services/academico"
import { Frequencias } from "./Academico"
import Vigencia from "./Vigencia"
import Geracao from "./GeracaoAulas"

function Serie({ aula, estado }) {
    const { dados, executar } = estado
    const serie = dados.series.find(s => s.id === aula.recorrencia)
    function vincular(e) {
        e.preventDefault()
        const campos = Object.fromEntries(new FormData(e.currentTarget))
        if (window.confirm("Confirmar o vínculo semanal desta aula? As outras datas dependerão da geração mensal."))
            executar(() => api.post("/aulas/" + aula.id + "/recorrencia/", configuracao(campos)), "Série vinculada.")
    }
    if (!serie) {
        if (aula.status !== "agendada" || aula.tipo !== "regular" || !aula.horario) return null
        return <details>
            <summary className="cursor-pointer font-semibold">Configurar recorrência semanal</summary>
            <form className="grid gap-3 mt-3" onSubmit={vincular}>
                <Vigencia aula={aula} series={dados.series} />
                <button>Confirmar recorrência</button>
            </form>
        </details>
    }
    const agendadas = dados.aulas.filter(a => a.recorrencia === serie.id && a.status === "agendada")
    return <section className="grid gap-2 border-t pt-3">
        <h2>Série #{serie.id} · {serie.ativo ? "Ativa" : "Encerrada"}</h2>
        <p>{serie.dia_semana} · {hora(serie.hora_inicio)} · Desde {dataBR(serie.data_inicio)}
            {serie.data_fim && " até " + dataBR(serie.data_fim)}</p>
        <p>{agendadas.length} aula(s) agendada(s) nesta série. As datas previstas não reservam horários.</p>
        {serie.ativo && <>
            <details>
                <summary className="cursor-pointer font-semibold">Ajustar fim da vigência</summary>
                <form className="grade" onSubmit={e => {
                    e.preventDefault()
                    const fim = new FormData(e.currentTarget).get("fim") || null
                    if (window.confirm("Alterar a vigência da série para as próximas gerações? As aulas existentes serão mantidas."))
                        executar(() => api.patch("/recorrencias-aulas/" + serie.id + "/", { data_fim: fim }), "Vigência atualizada.")
                }}>
                    <label>Fim opcional<input type="date" name="fim" min={serie.data_inicio} defaultValue={serie.data_fim || ""} /></label>
                    <button>Salvar vigência</button>
                </form>
            </details>
            <button type="button" className="perigo" onClick={() => {
                if (window.confirm("Encerrar a série #" + serie.id + "? Todas as aulas já geradas serão mantidas."))
                    executar(() => api.patch("/recorrencias-aulas/" + serie.id + "/", { ativo: false }), "Série encerrada.")
            }}>Encerrar série</button>
            <Geracao key={serie.data_fim} serie={serie.id} inicial={(aula.data_original || aula.data).slice(0, 7)} atualizar={estado.atualizar} />
        </>}
    </section>
}

export default function DetalhesAula({ aula: a, estado, gestao, fechar, remarcar, alterar, registrar, efetivar }) {
    const dialog = useRef(null)
    const [editar, setEditar] = useState(false)
    useEffect(() => {
        const elemento = dialog.current
        elemento.showModal()
        return () => elemento.close()
    }, [])
    const { dados, executar, ocupado, erro, aviso } = estado
    function salvar(e) {
        e.preventDefault()
        const observacoes = new FormData(e.currentTarget).get("observacoes")
        executar(() => api.patch("/aulas/" + a.id + "/", { observacoes }), "Observações atualizadas.", () => setEditar(false))
    }
    return <dialog ref={dialog} className="detalhes" aria-labelledby="titulo-aula"
        onCancel={e => { e.preventDefault(); if (!ocupado) fechar() }}>
        <header><strong id="titulo-aula">Aula #{a.id} · {a.turma_nome || a.aluno_nome}</strong>
            <button disabled={ocupado} className="secundario" onClick={fechar}>Fechar</button></header>
        {(erro || aviso || ocupado) && <div className="retorno" role={erro ? "alert" : "status"}>
            {ocupado ? "Atualizando…" : erro || aviso}
        </div>}
        <fieldset disabled={ocupado} className="painel">
            <h2>{a.data && dataBR(a.data)} · {hora(a.hora_inicio)} – {hora(a.hora_fim)}</h2>
            <p>{a.professor_nome} · {a.curso_nome} · {a.turma ? "Coletiva" : "Individual"} · {a.tipo} · {a.status}
                {(a.recorrente || a.recorrencia) && " · Recorrente"}{a.cortesia && " · Cortesia"}</p>
            {a.data_original && <p>Data original · {dataBR(a.data_original)}</p>}
            {gestao && a.aluno && <p>Cadastro {a.aluno_experimental ? "experimental" : "regular"}</p>}
            {a.observacoes && <p>{a.observacoes}</p>}
            <strong>Participantes e frequências</strong>
            <Frequencias aula={a} registrar={registrar} />
            {gestao && a.status !== "cancelada" && <div className="acoes">
                {a.status === "agendada" && <>
                    <button onClick={() => alterar(a, "realizada")}>Marcar realizada</button>
                    {!a.turma && <button className="secundario" onClick={() => alterar(a, "falta")}>Registrar falta</button>}
                    <button className="secundario" onClick={() => setEditar(!editar)}>Editar observações</button>
                    <button className="secundario" onClick={() => remarcar(a)}>Remarcar</button>
                </>}
                {a.tipo === "experimental" && a.status === "realizada" &&
                    dados.alunos.filter(x => x.experimental && x.curso === a.curso &&
                        (a.aluno === x.id || a.frequencias.some(y => y.aluno === x.id))).map(x =>
                        <button key={x.id} onClick={() => efetivar(x)}>Efetivar {x.nome}</button>)}
                <button className="perigo" onClick={() => alterar(a, "cancelada")}>Cancelar aula</button>
            </div>}
            {gestao && editar && a.status === "agendada" && <form className="grade" onSubmit={salvar}>
                <label>Observações<input name="observacoes" defaultValue={a.observacoes} /></label>
                <button>Salvar observações</button>
            </form>}
            {gestao && <Serie aula={a} estado={estado} />}
        </fieldset>
    </dialog>
}
