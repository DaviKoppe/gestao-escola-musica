import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import api, { mensagemErro } from "../services/api"
import { useAuth } from "../services/auth"

const semana = { seg: "Segunda", ter: "Terça", qua: "Quarta", qui: "Quinta", sex: "Sexta", sab: "Sábado" }
const semanal = "/horarios-professores/"
const excecoes = "/excecoes-disponibilidade/"

function Editor({ professor, gestao }) {
    const [horarios, setHorarios] = useState([])
    const [extras, setExtras] = useState([])
    const [edicao, setEdicao] = useState(null)
    const [erro, setErro] = useState("")
    const [aviso, setAviso] = useState("")
    const [ocupado, setOcupado] = useState(true)
    const [versao, setVersao] = useState(0)

    useEffect(() => {
        let ativo = true
        const params = { professor }
        Promise.all([api.get(semanal, { params }), api.get(excecoes, { params })])
            .then(([horas, datas]) => {
                if (!ativo) return
                setHorarios(horas.data)
                setExtras(datas.data)
            })
            .catch(e => { if (ativo) setErro(mensagemErro(e)) })
            .finally(() => { if (ativo) setOcupado(false) })
        return () => { ativo = false }
    }, [professor, versao])

    async function salvar(url, registro, dados) {
        if (!dados && !window.confirm("Excluir este horário ou exceção?")) return
        setErro("")
        setAviso("")
        setOcupado(true)
        try {
            if (!dados) await api.delete(url + registro.id + "/")
            else if (registro) await api.patch(url + registro.id + "/", dados)
            else await api.post(url, { professor, ...dados })
            setEdicao(null)
            setAviso(dados ? "Disponibilidade salva." : "Registro excluído.")
            setVersao(v => v + 1)
        } catch (e) {
            setErro(mensagemErro(e))
            setOcupado(false)
        }
    }

    function acoes(url, registro) {
        return <div className="flex flex-wrap gap-2 text-sm">
            <button onClick={() => { setEdicao(registro); setErro(""); setAviso("") }}>Editar</button>
            <button className="secundario" onClick={() => salvar(url, registro)}>Excluir</button>
        </div>
    }

    function formulario(url) {
        const fixo = url === semanal
        const atual = edicao && Boolean(edicao.dia_semana) === fixo ? edicao : null
        return <form key={url + (atual?.id || "novo")} className="painel" onSubmit={e => {
            e.preventDefault()
            const dados = Object.fromEntries(new FormData(e.currentTarget))
            if (fixo) dados.ativo = Boolean(dados.ativo)
            salvar(url, atual, dados)
        }}>
            <h2>{atual ? "Editar" : "Adicionar"} {fixo ? "horário semanal" : "exceção"}</h2>
            {fixo ? <>
                <label>Dia da semana<select name="dia_semana" defaultValue={atual?.dia_semana}>
                    {Object.entries(semana).map(([id, dia]) => <option key={id} value={id}>{dia}</option>)}
                </select></label>
                <label>Horário de início<input required type="time" name="horario" defaultValue={atual?.horario} /></label>
                <label><input type="checkbox" name="ativo" defaultChecked={atual?.ativo ?? true} /> Ativo</label>
            </> : <>
                <label>Data da exceção<input required type="date" name="data" defaultValue={atual?.data} /></label>
                <label>Tipo de exceção<select name="tipo" defaultValue={atual?.tipo}>
                    <option value="bloqueio">Bloqueio</option><option value="extra">Disponibilidade extra</option>
                </select></label>
                <div className="grid grid-cols-2 gap-2">
                    <label>De<input required type="time" name="hora_inicio" defaultValue={atual?.hora_inicio} /></label>
                    <label>Até<input required type="time" name="hora_fim" defaultValue={atual?.hora_fim} /></label>
                </div>
                <label>Motivo<input required name="motivo" maxLength={255} defaultValue={atual?.motivo} /></label>
            </>}
            <button disabled={Boolean(edicao && !atual)}>Salvar {fixo ? "horário" : "exceção"}</button>
            {atual && <button type="button" className="secundario" onClick={() => setEdicao(null)}>Cancelar edição</button>}
        </form>
    }

    return <fieldset disabled={ocupado} className="grid gap-4 min-w-0">
        <div aria-live="polite">
            {erro && <p role="alert">{erro}</p>}
            {aviso && <p role="status">{aviso}</p>}
        </div>
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {Object.entries(semana).map(([id, dia]) => {
                const itens = horarios.filter(h => h.dia_semana === id)
                return <section className="painel" key={id}>
                    <strong>{dia}</strong>
                    {!itens.length && <span>Sem horários</span>}
                    {itens.map(h => <div key={h.id} className="flex items-center justify-between flex-wrap gap-2">
                        <span>{h.horario.slice(0, 5)}{!h.ativo && " · inativo"}</span>
                        {acoes(semanal, h)}
                    </div>)}
                </section>
            })}
        </div>
        <div className="grid gap-4 lg:grid-cols-2">{formulario(semanal)}{formulario(excecoes)}</div>
        <section className="painel">
            <h2>Exceções por data</h2>
            {!extras.length && <p>Sem exceções.</p>}
            {extras.map(x => <div className="flex flex-wrap justify-between gap-2" key={x.id}>
                <span>{x.data.split("-").reverse().join("/")} · {x.hora_inicio.slice(0, 5)} – {x.hora_fim.slice(0, 5)}
                    {" · "}{x.tipo === "extra" ? "Disponível" : "Bloqueado"} {x.motivo}</span>
                {acoes(excecoes, x)}
            </div>)}
        </section>
        <Link className="underline" to={gestao ? "/aulas" : "/agenda"}>{gestao ? "Agendar aula" : "Minha agenda"}</Link>
    </fieldset>
}

export default function Disponibilidade() {
    const { usuario } = useAuth()
    const [params] = useSearchParams()
    const [professores, setProfessores] = useState([])
    const [selecao, setSelecao] = useState(params.get("professor"))
    const [erro, setErro] = useState("")
    const gestao = usuario.permissoes.includes("academico")
    useEffect(() => {
        api.get("/api/professores/").then(r => setProfessores(r.data)).catch(e => setErro(mensagemErro(e)))
    }, [])
    const professor = gestao ? professores.find(p => String(p.id) === selecao) || professores[0] : professores[0]
    return <main className="acesso grid content-start gap-3 p-5">
        <h2>Disponibilidade semanal</h2>
        <p>De segunda a sábado. Bloqueios têm prioridade sobre horários semanais e extras.</p>
        {erro && <p role="alert">{erro}</p>}
        {gestao && <label>Professor<select value={professor?.id || ""} onChange={e => setSelecao(e.target.value)}>
            {professores.map(p => <option key={p.id} value={p.id}>{p.nome}{!p.ativo && " · inativo"}</option>)}
        </select></label>}
        {professor ? <Editor key={professor.id} professor={professor.id} gestao={gestao} /> : <p>Nenhum professor disponível.</p>}
    </main>
}
