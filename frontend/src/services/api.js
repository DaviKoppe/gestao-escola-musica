import axios from "axios"
import { API_URL } from "../config"

const api = axios.create({
    baseURL: API_URL,
    xsrfCookieName: "csrftoken",
    xsrfHeaderName: "X-CSRFToken",
})

api.interceptors.response.use(response => response, error => {
    const status = error.response?.status
    if (status === 401 || status === 403) {
        window.dispatchEvent(new CustomEvent("aideal:acesso", {
            detail: { status, url: error.config.url }
        }))
    }
    return Promise.reject(error)
})

export function mensagemErro(error) {
    const dados = error.response?.data
    if (!dados || typeof dados !== "object") return "Não foi possível concluir. Atualize a página e tente novamente."
    return Object.values(dados).flat().join(" ")
}

export default api
