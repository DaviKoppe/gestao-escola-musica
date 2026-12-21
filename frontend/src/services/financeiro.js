import { mensagemErro } from "./api"

const calendario = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit",
})

export const competenciaAtual = () => calendario.format(new Date()).slice(0, 7)

export function mensagemFinanceira(error) {
    const itens = error.response?.data?.impedimentos
    if (itens?.length) return itens.map(i => `${i.nome} (#${i.aluno}) — ${i.motivo}`).join("\n")
    return mensagemErro(error)
}
