import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import api from "../services/api"
import { hoje } from "../services/financeiro"
import { configuracao, erroAcademico, horarioTexto } from "../services/academico"
import Vigencia from "./Vigencia"
import { Opcoes } from "./Academico"

function Vagas({ consulta, data, preferida, aoEscolher }) {
    const [vagas, setVagas] = useState(null)
    const [erro, setErro] = useState("")
    const domingo = new Date(data + "T12:00:00").getDay() === 0
    useEffect(() => {
        if (domingo) return
        const controller = new AbortController()
        api.get("/api/disponibilidade-professor/?" + consulta, { signal: controller.signal })
            .then(r => setVagas(r.data))
            .catch(e => { if (!controller.signal.aborted) setErro(erroAcademico(e)) })
        return () => controller.abort()
    }, [consulta, domingo])
    return <label>Horário disponível
        <select name="vaga" required key={vagas ? "pronto" : "busca"}
            defaultValue={JSON.stringify(vagas?.find(v => v.hora_inicio === preferida)) || ""}
            onChange={e => aoEscolher(e.target.value ? JSON.parse(e.target.value) : null)}>
            <option value="">{domingo ? "Fechado aos domingos" : !vagas ? "Consultando…" :
                vagas.length ? "Selecione" : "Sem vagas nesta data"}</option>
            {vagas?.map(v => <option key={v.hora_inicio} value={JSON.stringify(v)}>
                {v.hora_inicio} – {v.hora_fim}{v.extraordinario && " · Extra"}
            </option>)}
        </select>
        {erro && <span role="alert">{erro}</span>}
    </label>
}

export default function Agendamento({ estado, atual = {}, serie = false, sugestao, fechar }) {
    const { dados, executar } = estado
    const remarcando = !serie && Boolean(atual.id)
    const [coletiva, setColetiva] = useState(Boolean(atual.turma))
    const [destino, setDestino] = useState(atual.aluno || atual.turma || "")
    const [docente, setDocente] = useState(atual.professor || sugestao?.professor || "")
    const [tipo, setTipo] = useState(atual.tipo || sugestao?.tipo || "regular")
    const [data, setData] = useState(atual.data || sugestao?.data || hoje())
    const [repetir, setRepetir] = useState(false)
    const [escolha, setEscolha] = useState(null)
    const sugerido = dados.professores.find(p => p.id === sugestao?.professor)
    const opcoes = coletiva ? dados.turmas.filter(t => t.ativo && (!sugestao || (t.professor === sugestao.professor && t.horario === sugestao.horario))) :
        dados.alunos.filter(a => !sugerido || sugerido.cursos.includes(a.curso))
    const item = opcoes.find(o => o.id === destino)
    const curso = remarcando ? atual.curso : item?.curso
    const professor = remarcando ? atual.professor : coletiva ? item?.professor : docente
    const horarios = dados.horarios?.filter(h => h.ativo && h.professor === professor && (!coletiva || item?.horario === h.id))
    const destinoApi = coletiva ? { turma: destino, aluno: null } : { aluno: destino, turma: null }
    const filtro = remarcando ? { remarcacao: atual.id } : { [coletiva ? "turma" : "aluno"]: destino }
    const consulta = new URLSearchParams({ professor, data, tipo, ...filtro }).toString()

    const selecionada = escolha?.consulta === consulta ? escolha.vaga :
        sugestao?.data === data && sugestao.professor === professor ? sugestao : null

    function salvar(e) {
        e.preventDefault()
        const campos = Object.fromEntries(new FormData(e.currentTarget))
        if (serie) {
            const payload = { ...destinoApi, horario: Number(campos.horario), data_inicio: campos.data_inicio,
                data_fim: campos.data_fim || null, ativo: true }
            if (atual.id && !window.confirm("Atualizar a série para as próximas gerações? As aulas existentes serão mantidas.")) return
            executar(() => atual.id ? api.patch("/recorrencias-aulas/" + atual.id + "/", payload) :
                api.post("/recorrencias-aulas/", payload), "Recorrência salva.", fechar)
        } else {
            const vaga = JSON.parse(campos.vaga)
            const horario = { data, horario: vaga.horario, hora_inicio: vaga.hora_inicio }
            if (remarcando) {
                executar(() => api.patch("/aulas/" + atual.id + "/", horario), "Aula remarcada.", fechar)
            } else {
                const retroativo = data < hoje()
                if (retroativo && !window.confirm("Você está cadastrando uma aula em uma data que já passou. Deseja confirmar o agendamento retroativo?")) return
                const repeticao = repetir && tipo === "regular" ? configuracao(campos) : undefined
                if (repeticao && !window.confirm("Vincular esta aula à série semanal? As demais datas dependem da geração mensal.")) return
                executar(() => api.post("/aulas/", { ...destinoApi, ...horario, professor, curso, tipo, repeticao,
                    confirmar_retroativo: retroativo, observacoes: campos.observacoes }), repeticao ?
                    "Aula inicial agendada. Consulte a prévia para gerar as demais datas." : "Aula agendada.", fechar)
            }
        }
    }

    return <form onSubmit={salvar} className="painel">
        <h2>{serie ? atual.id ? "Editar recorrência" : "Nova recorrência" : remarcando ? "Remarcar aula" : "Agendar aula"}</h2>
        {sugestao && <p>Vaga selecionada · {sugerido?.nome} · {sugestao.data.split("-").reverse().join("/")} · {sugestao.hora_inicio} – {sugestao.hora_fim}</p>}
        {coletiva && !opcoes.length && <p>Não há turma ativa compatível com este horário. Confira o cadastro em Turmas.</p>}
        {remarcando ? <p>{atual.turma_nome || atual.aluno_nome} · {atual.curso_nome} · {atual.professor_nome} · {atual.tipo}</p> :
            <div className="grade">
                <label>Modalidade<select value={coletiva ? "turma" : "individual"} onChange={e => {
                    setColetiva(e.target.value === "turma")
                    setDestino("")
                    setDocente(sugestao?.professor || "")
                }}><option value="individual">Individual</option><option value="turma">Coletiva</option></select></label>
                <label>{coletiva ? "Turma" : "Aluno"}<select required value={destino} onChange={e => {
                    setDestino(Number(e.target.value))
                    setDocente(sugestao?.professor || "")
                }}>
                    <option value="">Selecione</option>
                    <Opcoes lista={opcoes} texto={o => o.nome + " #" + o.id + " · " + o.curso_nome +
                        (o.experimental ? " · Experimental" : "")} />
                </select></label>
                {coletiva ? <p>{item && item.professor_nome + " · " + item.dia_semana + " " + item.hora_inicio.slice(0, 5)}</p> :
                    <label>Professor<select required value={docente} onChange={e => setDocente(Number(e.target.value))}>
                        <option value="">Selecione</option>
                        <Opcoes lista={dados.professores.filter(p => p.cursos.includes(curso) || (!curso && p.id === sugerido?.id))} />
                    </select></label>}
                {!serie && <label>Tipo de aula<select value={tipo} onChange={e => { setTipo(e.target.value); setRepetir(false) }}>
                    <option value="regular">Regular · 60 minutos</option>
                    <option value="experimental">Experimental · 30 minutos</option>
                </select></label>}
            </div>}
        {serie ? <div className="grade">
            <label>Horário semanal<select required name="horario" key={consulta} defaultValue={coletiva ? item?.horario : atual.horario || ""}>
                <option value="">Selecione</option><Opcoes lista={horarios} texto={horarioTexto} />
            </select></label>
            <label>Início da vigência<input required name="data_inicio" type="date" defaultValue={atual.data_inicio} /></label>
            <label>Fim opcional<input type="date" name="data_fim" defaultValue={atual.data_fim ?? ""} /></label>
        </div> : <div className="grade">
            <label>Data da aula<input required type="date" min={remarcando ? hoje() : undefined} value={data} onChange={e => setData(e.target.value)} /></label>
            {professor && data ? <Vagas key={consulta} consulta={consulta} data={data} preferida={selecionada?.hora_inicio}
                aoEscolher={vaga => setEscolha({ consulta, vaga })} /> : <p>Escolha o professor ou a turma e uma data.</p>}
            {!remarcando && <label>Observações<input name="observacoes" /></label>}
        </div>}
        {!serie && !remarcando && <>
            <label><input type="checkbox" disabled={tipo !== "regular"} checked={repetir}
                onChange={e => setRepetir(e.target.checked)} /> Aula recorrente</label>
            {tipo !== "regular" && <p>A repetição semanal utiliza aulas regulares.</p>}
            {repetir && (selecionada?.horario && data ?
                <Vigencia key={consulta + selecionada.horario} aula={{ ...destinoApi, ...selecionada, data }} series={dados.series} /> :
                <p>Escolha um horário semanal. Vagas extraordinárias não permitem repetição.</p>)}
        </>}
        {remarcando && atual.recorrencia && <p>Somente esta ocorrência será alterada. A série e a data original serão preservadas.</p>}
        <div className="acoes">
            <button disabled={!professor || !destino || (!serie && !data) || (repetir && !selecionada?.horario)}>{serie ? "Salvar recorrência" :
                remarcando ? "Confirmar remarcação" : "Confirmar agendamento"}</button>
            <button type="button" className="secundario" onClick={() => fechar()}>Cancelar</button>
            <Link to={"/disponibilidade?professor=" + (professor || "")}>Gerenciar disponibilidade</Link>
        </div>
    </form>
}
