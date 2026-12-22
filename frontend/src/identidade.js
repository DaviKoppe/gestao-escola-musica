// Personalização por instalação. Use um caminho público local para o logotipo.
const nome = "Gestão Musical"
export const identidade = {
    nome,
    titulo: nome,
    logotipo: "/marca.svg",
    principal: "#7138bd",
    navegacao: "#0f172a",
}

export function aplicarIdentidade() {
    document.title = identidade.titulo
    document.querySelector('link[rel="icon"]').href = identidade.logotipo
    const estilo = document.documentElement.style
    estilo.setProperty("--marca", identidade.principal)
    estilo.setProperty("--sidebar", identidade.navegacao)
    estilo.setProperty("--color-purple-500", identidade.principal)
    estilo.setProperty("--color-purple-600", identidade.principal)
}
