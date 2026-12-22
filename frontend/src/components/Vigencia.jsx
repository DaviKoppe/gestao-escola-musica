import { dataBR } from "../services/financeiro"
import { hora } from "../services/academico"

export default function Vigencia({ aula, series }) {
    const existente = series.find(s => s.ativo && s.horario === aula.horario &&
        s.aluno === aula.aluno && s.turma === aula.turma && s.data_inicio <= aula.data &&
        (!s.data_fim || s.data_fim >= aula.data))
    const dia = new Date(aula.data + "T12:00:00").toLocaleDateString("pt-BR", { weekday: "long" })
    return <>
        <strong>{dia === "sábado" ? "Todo" : "Toda"} {dia}, das {hora(aula.hora_inicio)} às {hora(aula.hora_fim)}.</strong>
        {existente ? <>
            <input type="hidden" name="serie" value={existente.id} />
            <p>Vincular à série ativa #{existente.id}, iniciada em {dataBR(existente.data_inicio)}
                {existente.data_fim && " até " + dataBR(existente.data_fim)}.</p>
        </> : <div className="grade">
            <label>Início da vigência<input required type="date" name="data_inicio" defaultValue={aula.data} max={aula.data} /></label>
            <label>Fim opcional<input type="date" name="data_fim" min={aula.data} /></label>
        </div>}
        <p>Somente esta aula ficará agendada. As outras datas exigem a confirmação da geração mensal.</p>
    </>
}
