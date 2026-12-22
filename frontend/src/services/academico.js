import { useCallback, useEffect, useRef, useState } from "react"
import api from "./api"
import { hoje } from "./financeiro"

export function horarioAtual() {
    return new Date().toLocaleTimeString("pt-BR", { timeZone: "America/Sao_Paulo", hour12: false })
}

export function filtroFrequenciasPendentes() {
    const dia = hoje()
    const horaLocal = horarioAtual()
    return aula => aula.status !== "cancelada" && aula.data &&
        (aula.data < dia || (aula.data === dia && aula.hora_inicio && aula.hora_inicio <= horaLocal)) &&
        aula.frequencias.some(f => f.status === "pendente")
}

const rotas = {
    alunos: "/api/alunos/", inativos: "/api/alunos/?ativo=false", cursos: "/api/cursos/",
    professores: "/api/professores/", turmas: "/turmas/", aulas: "/aulas/",
    horarios: "/horarios-professores/", series: "/recorrencias-aulas/",
}

export function mensagem(valor) {
    if (valor == null) return ""
    return typeof valor === "object" ? Object.values(valor).map(mensagem).join(" ") : String(valor)
}

export function erroAcademico(e) {
    return typeof e.response?.data === "object" ? mensagem(e.response.data) :
        "Não foi possível concluir. Confira a conexão e atualize a página."
}

export const hora = h => h?.slice(0, 5) || "—"
export const horarioTexto = h => h.dia_semana_nome + " · " + hora(h.horario)

export function useAcademico(recursos) {
    const [dados, setDados] = useState(null)
    const [erro, setErro] = useState("")
    const [aviso, setAviso] = useState("")
    const [ocupado, setOcupado] = useState(false)
    const trava = useRef(false)

    const carregar = useCallback(async signal => {
        const pares = await Promise.all(recursos.split(" ").map(async nome =>
            [nome, (await api.get(rotas[nome], { signal })).data]))
        return Object.fromEntries(pares)
    }, [recursos])

    useEffect(() => {
        const controller = new AbortController()
        carregar(controller.signal).then(resultado => {
            if (!controller.signal.aborted) setDados(resultado)
        }).catch(e => {
            if (!controller.signal.aborted) setErro(erroAcademico(e))
        })
        return () => controller.abort()
    }, [carregar])

    async function atualizar() {
        setOcupado(true)
        setAviso("")
        setErro("")
        try {
            setDados(await carregar())
        } catch (e) {
            setErro(erroAcademico(e))
        } finally {
            setOcupado(false)
        }
    }

    async function executar(acao, sucesso, concluir) {
        if (trava.current) return
        trava.current = true
        setOcupado(true)
        setErro("")
        setAviso("")
        let gravado = false
        try {
            const resposta = await acao()
            gravado = true
            concluir?.(resposta)
            setAviso(typeof sucesso === "function" ? sucesso(resposta) : sucesso)
            setDados(await carregar())
        } catch (e) {
            setErro(gravado ? "Alteração salva. Recarregue para visualizar os dados atuais." : erroAcademico(e))
        } finally {
            trava.current = false
            setOcupado(false)
        }
    }
    return { dados, executar, atualizar, ocupado, erro, aviso, limpar: () => { setErro(""); setAviso("") } }
}
