import { useState } from "react"
import Geracao from "../components/GeracaoAulas"
import api from "../services/api"
import { dataBR } from "../services/financeiro"
import { hora, useAcademico } from "../services/academico"
import { Area } from "../components/Academico"
import Agendamento from "../components/Agendamento"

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
                <p>Cadastrar uma série não gera aulas. Use a prévia mensal acima. Para incluir uma aula avulsa já agendada, abra os detalhes dela na agenda.</p>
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
