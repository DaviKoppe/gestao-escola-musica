import { useState } from "react"
import api, { mensagemErro } from "../services/api"
import { useAuth } from "../services/auth"
import "./acesso.css"

export default function Acesso() {
    const { usuario, entrar } = useAuth()
    const [mensagem, setMensagem] = useState("")
    const [ocupado, setOcupado] = useState(false)

    async function enviar(event) {
        event.preventDefault()
        const form = event.currentTarget
        const dados = Object.fromEntries(new FormData(form))
        setOcupado(true)
        setMensagem("")
        try {
            if (usuario) {
                await api.post("/api/auth/alterar-senha/", dados)
                form.reset()
                setMensagem("Senha alterada.")
            } else {
                await entrar(dados)
            }
        } catch (error) {
            setMensagem(mensagemErro(error))
        } finally {
            setOcupado(false)
        }
    }

    return <main className="acesso grid min-h-[85svh] place-items-center p-4">
        <form className="painel w-full max-w-sm" onSubmit={enviar}>
            <p className="font-bold tracking-widest text-blue-700">AIDEAL</p>
            <h2>{usuario ? "Alterar senha" : "Acesso à escola"}</h2>
            {usuario
                ? <label>Senha atual<input required name="senha_atual" type="password" autoComplete="current-password" /></label>
                : <label>Usuário<input required name="username" autoComplete="username" /></label>}
            <label>{usuario ? "Nova senha" : "Senha"}
                <input required name="senha" type="password" autoComplete={usuario ? "new-password" : "current-password"} />
            </label>
            <button disabled={ocupado}>{usuario ? "Salvar senha" : "Entrar"}</button>
            <p aria-live="polite">{mensagem}</p>
        </form>
    </main>
}
