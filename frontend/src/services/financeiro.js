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

export const hoje = () => calendario.format(new Date())
export const dataBR = data => data.split("-").reverse().join("/")
const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" })
export const reais = valor => moeda.format(valor)
export const formas = { pix: "Pix", dinheiro: "Dinheiro", cartao: "Cartão" }
export const referencia = m => m.aluno_nome + " · " + m.mes_referencia + " · #" + m.id
