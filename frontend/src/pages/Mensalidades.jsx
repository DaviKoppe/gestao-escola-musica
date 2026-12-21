import { useEffect, useState } from "react";
import api from "../services/api"
import Quitacao from "../components/Quitacao"
import { competenciaAtual, mensagemFinanceira } from "../services/financeiro"

const botaoSucesso =
    "px-3 py-1.5 rounded-md bg-green-500 text-white text-sm font-medium hover:bg-green-600 transition-colors";
const estilosPorStatus = {
    pago: "bg-green-100 text-green-700",
    pendente: "bg-amber-100 text-amber-700",
    atrasado: "bg-red-100 text-red-700",
};

const textoPorStatus = {
    pago: "Pago",
    pendente: "Pendente",
    atrasado: "Atrasado",
};

function Mensalidades() {
    const [mensalidades, setMensalidades] = useState([]);
    const [aviso, setAviso] = useState("")
    const [mensalidadeSelecionada, setMensalidadeSelecionada] = useState(null);
    const [filtro, setFiltro] = useState("todas");

    const mensalidadesFiltradas = mensalidades.filter((mensalidade) => {
        if (filtro === "todas") {
            return true;
        }

        return mensalidade.status === filtro;
    });

    useEffect(() => {
        api.get("/api/mensalidades/")
            .then(({ data }) => setMensalidades(data))
            .catch(error => setAviso(mensagemFinanceira(error)))
    }, [])

    async function conferir() {
        try {
            const { data } = await api.get("/api/mensalidades/previa/", { params: { mes: competenciaAtual() } })
            setAviso(data.pode_gerar ? "Nenhum impedimento cadastral nesta competência." :
                data.impedimentos.map(i => `${i.nome} (#${i.aluno}) — ${i.motivo}`).join("\n"))
        } catch (error) {
            setAviso(mensagemFinanceira(error))
        }
    }

    function classeFiltro(valor) {
        const ativo = filtro === valor;
        return ativo
            ? "px-3 py-1.5 rounded-md bg-purple-500 text-white text-sm font-medium transition-colors"
            : "px-3 py-1.5 rounded-md bg-white border border-gray-300 text-gray-600 text-sm font-medium hover:bg-gray-100 transition-colors";
    }

    return (
        <div className="w-full px-6 py-10 text-left">
            <div className="mb-8">
                <h1 className="text-3xl font-semibold text-white">Mensalidades</h1>
                <p className="text-gray-400 mt-1">Acompanhe e registre os pagamentos dos alunos.</p>
            </div>

            <button onClick={conferir} className="text-sm text-purple-300 mb-3">Verificar impedimentos de {competenciaAtual()}</button>
            {aviso && <p role="status" className="whitespace-pre-line text-amber-200">{aviso}</p>}
            <div className="flex gap-2 mb-6">
                <button onClick={() => setFiltro("todas")} className={classeFiltro("todas")}>
                    Todas
                </button>

                <button onClick={() => setFiltro("pendente")} className={classeFiltro("pendente")}>
                    Pendentes
                </button>

                <button onClick={() => setFiltro("pago")} className={classeFiltro("pago")}>
                    Pagas
                </button>

                <button onClick={() => setFiltro("atrasado")} className={classeFiltro("atrasado")}>
                    Atrasadas
                </button>
            </div>

            <div className="flex flex-col gap-3">
                {mensalidadesFiltradas.map((mensalidade) => (
                    <div key={mensalidade.id} className="bg-white border border-gray-200 rounded-lg shadow-sm p-4">
                        <div className="flex items-center justify-between gap-4">
                            <div>
                                <div className="flex items-center gap-2">
                                    <p className="font-medium text-gray-800">{mensalidade.aluno_nome}</p>
                                    <span className={`text-xs font-medium rounded-full px-2.5 py-1 ${estilosPorStatus[mensalidade.status]}`}>
                                        {textoPorStatus[mensalidade.status]}
                                    </span>
                                </div>

                                <p className="text-sm text-gray-500 mt-1">
                                    Total R$ {mensalidade.valor_total} · Saldo R$ {mensalidade.saldo_pendente} · Vencimento: {mensalidade.data_vencimento} · Ref: {mensalidade.mes_referencia}
                                </p>
                            </div>

                            {mensalidade.status !== "pago" && (
                                <button
                                    onClick={() => setMensalidadeSelecionada(mensalidade)}
                                    className={`${botaoSucesso} shrink-0`}
                                >
                                    Pagar
                                </button>
                            )}
                        </div>
                    </div>
                ))}

                {mensalidadesFiltradas.length === 0 && (
                    <p className="text-gray-400">Nenhuma mensalidade encontrada para esse filtro.</p>
                )}
            </div>

            {mensalidadeSelecionada && <Quitacao mensalidade={mensalidadeSelecionada}
                fechar={() => setMensalidadeSelecionada(null)}
                atualizar={atual => {
                    setMensalidadeSelecionada(atual)
                    setMensalidades(lista => lista.map(m => m.id === atual.id ? atual : m))
                }} />}
        </div>
    )
}

export default Mensalidades