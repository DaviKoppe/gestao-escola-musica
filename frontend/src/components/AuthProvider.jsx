import { useCallback, useEffect, useRef, useState } from "react"
import api from "../services/api"
import { AuthContext } from "../services/auth"

export default function AuthProvider({ children }) {
    const [usuario, setUsuario] = useState(undefined)
    const [aviso, setAviso] = useState("")

    const consulta = useRef(null)

    const atualizar = useCallback((manterAviso = false) => {
        consulta.current?.abort()
        const controller = new AbortController()
        consulta.current = controller
        return api.get("/api/auth/me/", { signal: controller.signal })
            .then(({ data }) => {
                setUsuario(data)
                if (!manterAviso) setAviso("")
            })
            .catch(error => {
                if (controller.signal.aborted) return
                setUsuario(null)
                if (![401, 403].includes(error.response?.status)) {
                    setAviso("Falha na conexão. Verifique o servidor.")
                }
            })
    }, [])

    useEffect(() => {
        function acesso({ detail: { status, url } }) {
            if (url === "/api/auth/login/") return
            if (status === 401 || url === "/api/auth/me/") {
                setUsuario(null)
                setAviso(status === 403 ? "Acesso suspenso. Consulte a administração." : "")
            } else {
                setAviso("Operação negada. Confira seu acesso ou atualize a página.")
                atualizar(true)
            }
        }
        window.addEventListener("aideal:acesso", acesso)
        const foco = () => atualizar()
        window.addEventListener("focus", foco)
        atualizar()
        return () => {
            consulta.current?.abort()
            window.removeEventListener("aideal:acesso", acesso)
            window.removeEventListener("focus", foco)
        }
    }, [atualizar])

    async function entrar(dados) {
        await api.get("/api/auth/csrf/")
        const { data } = await api.post("/api/auth/login/", dados)
        consulta.current?.abort()
        setUsuario(data)
        setAviso("")
    }

    async function sair() {
        try {
            await api.post("/api/auth/logout/")
            consulta.current?.abort()
            setUsuario(null)
            setAviso("")
        } catch {
            setAviso("Não foi possível encerrar a sessão. Tente novamente.")
        }
    }

    if (usuario === undefined) return <p className="p-6">Verificando sessão…</p>
    return <AuthContext.Provider value={{ usuario, entrar, sair, atualizar }}>
        {aviso && <div role="alert" className="bg-amber-100 p-3 text-amber-950">{aviso}</div>}
        {children}
    </AuthContext.Provider>
}
