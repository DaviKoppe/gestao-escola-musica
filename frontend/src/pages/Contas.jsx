import { useEffect, useState } from "react"
import api, { mensagemErro } from "../services/api"
import { useAuth } from "../services/auth"

const nova = { username: "", nome: "", ativo: true, perfil: "secretaria", professor: "" }

export default function Contas() {
    const { usuario, atualizar } = useAuth()
    const [contas, setContas] = useState([])
    const [professores, setProfessores] = useState([])
    const [conta, setConta] = useState(nova)
    const [mensagem, setMensagem] = useState("")
    const [ocupado, setOcupado] = useState(false)

    useEffect(() => {
        Promise.all([api.get("/api/contas/"), api.get("/api/professores/")])
            .then(([usuarios, docentes]) => {
                setContas(usuarios.data)
                setProfessores(docentes.data)
            }).catch(error => setMensagem(mensagemErro(error)))
    }, [])

    function campo(nome) {
        return {
            value: conta[nome] ?? "",
            onChange: event => setConta({ ...conta, [nome]: event.target.value })
        }
    }

    async function salvar(event, redefinir = false) {
        event.preventDefault()
        const form = event.currentTarget
        const senha = new FormData(form).get("senha")
        setMensagem("")
        setOcupado(true)
        try {
            if (redefinir) {
                await api.post(`/api/contas/${conta.id}/redefinir-senha/`, { senha })
                form.reset()
                setMensagem("Senha redefinida.")
            } else {
                const { nome, username, ativo, perfil, professor } = conta
                const dados = { nome, username, ativo, perfil, professor: perfil === "professor" ? professor : null }
                const { data } = conta.id
                    ? await api.patch(`/api/contas/${conta.id}/`, dados)
                    : await api.post("/api/contas/", { ...dados, senha })
                setContas(atuais => [...atuais.filter(c => c.id !== data.id), data])
                setConta(data)
                setMensagem("Conta salva.")
            }
            if (conta.id === usuario.id) await atualizar()
        } catch (error) {
            setMensagem(mensagemErro(error))
        } finally {
            setOcupado(false)
        }
    }

    return <main className="acesso grid gap-4 p-5 md:grid-cols-2">
        <section className="painel">
            <h2>Contas da escola</h2>
            <button disabled={ocupado} onClick={() => { setConta(nova); setMensagem("") }}>Nova conta</button>
            {contas.map(c => <div key={c.id} className="flex items-center justify-between gap-2 border-t pt-3">
                <div className="break-all">{c.username} · {c.perfil}{!c.ativo && " · inativa"}</div>
                <button disabled={ocupado} className="secundario" onClick={() => { setConta(c); setMensagem("") }}>Editar</button>
            </div>)}
        </section>
        <section className="grid content-start gap-3">
            <form key={conta.id || "nova"} className="painel" onSubmit={salvar}>
                <h2>{conta.id ? "Editar conta" : "Nova conta"}</h2>
                <label>Usuário<input required {...campo("username")} autoComplete="off" /></label>
                <label>Nome<input {...campo("nome")} /></label>
                <label>Perfil<select {...campo("perfil")}>
                    <option value="secretaria">Secretaria</option>
                    <option value="professor">Professor</option>
                    <option value="administrador">Administrador</option>
                </select></label>
                {conta.perfil === "professor" && <label>Professor<select required {...campo("professor")}>
                    <option value="">Selecione o cadastro</option>
                    {professores.filter(p => p.ativo || p.id === conta.professor).map(p =>
                        <option key={p.id} value={p.id}>{p.nome} (#{p.id}){!p.ativo && " · inativo"}</option>)}
                </select></label>}
                {!conta.id && <label>Senha inicial<input type="password" name="senha" autoComplete="new-password" required /></label>}
                <label><input type="checkbox" checked={conta.ativo} onChange={e => setConta({ ...conta, ativo: e.target.checked })} /> Conta ativa</label>
                <button disabled={ocupado}>Salvar conta</button>
            </form>
            {conta.id && conta.id !== usuario.id && <form key={conta.id + "-senha"} className="painel" onSubmit={e => salvar(e, true)}>
                <label>Nova senha para {contas.find(c => c.id === conta.id)?.username}
                    <input required name="senha" type="password" autoComplete="new-password" />
                </label>
                <button disabled={ocupado} className="secundario">Redefinir senha e encerrar sessões</button>
            </form>}
            <p aria-live="polite">{mensagem}</p>
        </section>
    </main>
}
