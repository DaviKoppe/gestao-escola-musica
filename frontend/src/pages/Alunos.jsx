import { useEffect, useState } from "react"
import api from "../services/api"
import Aluno from "../models/Aluno"
import FormularioAluno from "../components/FormularioAluno"
import Quitacao from "../components/Quitacao"
import { mensagemFinanceira, reais, dataBR } from "../services/financeiro"
import Modal from "../components/Modal"

const botaoPrimario =
    "px-4 py-2 rounded-md bg-purple-500 text-white text-sm font-medium hover:bg-purple-600 transition-colors";
const botaoSecundario =
    "px-4 py-2 rounded-md bg-amber-500 text-white text-sm font-medium hover:bg-amber-600 transition-colors";
const botaoNeutro =
    "px-3 py-1.5 rounded-md border border-gray-300 text-gray-600 text-sm font-medium hover:bg-gray-100 transition-colors";
const botaoPerigo =
    "px-3 py-1.5 rounded-md bg-red-500 text-white text-sm font-medium hover:bg-red-600 transition-colors";
const botaoSucesso =
    "px-3 py-1.5 rounded-md bg-green-500 text-white text-sm font-medium hover:bg-green-600 transition-colors";
function Alunos() {
    const [experimental, setExperimental] = useState(false)
    const [alunos, setAlunos] = useState([])
    const [cursos, setCursos] = useState([])
    const [mensalidades, setMensalidades] = useState([])
    const [aluno, setAluno] = useState(new Aluno())
    const [idAlunoEditando, setIdAlunoEditando] = useState(null)
    const [idAlunoExpandido, setIdAlunoExpandido] = useState(null)
    const [pagando, setPagando] = useState(null)
    const [erro, setErro] = useState("")
    const [modalAberto, setModalAberto] = useState(false)

    useEffect(() => {
        api.get("/api/alunos/")
            .then((response) => setAlunos(response.data))

        api.get("/api/cursos/")
            .then((response) => setCursos(response.data))
            .catch((error) => console.log(error))

        api.get("/api/mensalidades/")
            .then((response) => setMensalidades(response.data))
    }, [])


    function abrirModalNovoAluno() {
        setExperimental(false)
        setErro("")
        setAluno(new Aluno())
        setIdAlunoEditando(null)
        setModalAberto(true)
    }

    function addAluno() {
        const novoAluno = {
            experimental,
            nome: aluno.nome,
            curso: aluno.curso,
            valor_mensalidade: aluno.mensalidade === "" ? null : aluno.mensalidade,
            data_nascimento: aluno.dataNascimento,
            telefone: aluno.telefone,
            endereco: aluno.endereco,
            dia_vencimento: aluno.diaVencimento
        }

        api.post(
            "/api/alunos/",
            novoAluno
        )
            .then((response) => {
                setAlunos([...alunos, response.data])
                setAluno(new Aluno())
                setModalAberto(false)

                api.get("/api/mensalidades/")
                    .then((response) => setMensalidades(response.data))
            })
            .catch((error) => {
                setErro(mensagemFinanceira(error))
            })
    }

    const excluirAluno = (id) => {
        api.delete(`/api/alunos/${id}/`)
            .then(() => {
                setAlunos(alunos.filter((aluno) => aluno.id !== id))
            })
            .catch((error) => {
                console.log("Erro ao excluir aluno:", error)
            })
    }

    const editarAluno = (id) => {
        setErro("")
        const alunoEncontrado = alunos.find((aluno) => aluno.id === id)
        if (alunoEncontrado) {
            setAluno(new Aluno(
                alunoEncontrado.nome,
                alunoEncontrado.curso,
                alunoEncontrado.valor_mensalidade,
                alunoEncontrado.data_nascimento,
                alunoEncontrado.telefone,
                alunoEncontrado.endereco,
                alunoEncontrado.dia_vencimento
            ))

            setIdAlunoEditando(id)
            setModalAberto(true)
        }
    }

    const atualizarAluno = (confirmar_turmas = []) => {
        const alunoAtualizado = {
            confirmar_turmas,
            nome: aluno.nome,
            curso: aluno.curso,
            valor_mensalidade: aluno.mensalidade === "" ? null : aluno.mensalidade,
            data_nascimento: aluno.dataNascimento,
            telefone: aluno.telefone,
            endereco: aluno.endereco,
            dia_vencimento: aluno.diaVencimento
        }

        api.patch(`/api/alunos/${idAlunoEditando}/`, alunoAtualizado)
            .then((response) => {
                setAlunos(alunos.map((aluno) => (aluno.id === idAlunoEditando ? response.data : aluno)))
                setIdAlunoEditando(null)
                setAluno(new Aluno())
                setModalAberto(false)
            })
            .catch(error => {
                const turmas = error.response?.data?.confirmar_turmas
                if (turmas?.[0]?.id) {
                    const nomes = turmas.map(t => t.nome + " (#" + t.id + ")").join(", ")
                    if (window.confirm("Trocar de curso e encerrar os vínculos com " + nomes + "?")) {
                        atualizarAluno(turmas.map(t => Number(t.id)))
                    }
                } else setErro(mensagemFinanceira(error))
            })
    }

    return (
        <div className="w-full px-6 py-10 text-left">
            <div className="mb-8">
                <h1 className="text-3xl font-semibold text-white">Bem-vindo(a)</h1>
                <p className="text-gray-500 mt-1">Aqui está um resumo da sua escola de música.</p>
            </div>

            <div className="flex items-center justify-between mb-4">
                <h2 className="text-xl font-medium text-gray-700">Alunos</h2>
                <button onClick={abrirModalNovoAluno} className={botaoPrimario}>
                    + Registrar Aluno
                </button>
            </div>

            <div className="flex flex-col gap-3">
                {alunos.map((aluno) => {
                    const cobrancas = mensalidades.filter(
                        (mensalidade) => mensalidade.aluno === aluno.id
                    )
                    return (
                        <div key={aluno.id} className="bg-white border border-gray-200 rounded-lg shadow-sm p-4">
                            <div className="flex items-center justify-between gap-4">
                                <div>
                                    <p className="font-medium text-gray-800">{aluno.nome}</p>
                                    <p className="text-sm text-gray-500">{aluno.curso_nome} · {aluno.experimental ? "Experimental" : "Regular"} · R$ {aluno.valor_mensalidade}</p>
                                </div>

                                <div className="flex gap-2 shrink-0">
                                    <button
                                        onClick={() =>
                                            setIdAlunoExpandido(
                                                idAlunoExpandido === aluno.id ? null : aluno.id
                                            )
                                        }
                                        className={botaoNeutro}
                                    >
                                        {idAlunoExpandido === aluno.id ? "Ocultar" : "Ver mais"}
                                    </button>

                                    <button onClick={() => editarAluno(aluno.id)} className={botaoNeutro}>
                                        Editar
                                    </button>

                                    <button onClick={() => excluirAluno(aluno.id)} className={botaoPerigo}>
                                        Excluir
                                    </button>
                                </div>
                            </div>

                            {idAlunoExpandido === aluno.id && (
                                <div className="mt-4 pt-4 border-t border-gray-100 text-sm text-gray-600 flex flex-col gap-1">
                                    <p>Data de Nascimento: {aluno.data_nascimento}</p>
                                    <p>Telefone: {aluno.telefone}</p>
                                    <p>Endereço: {aluno.endereco}</p>
                                    <p>Dia do vencimento: {aluno.dia_vencimento}</p>

                                    {cobrancas.map(mensalidade => (
                                        <div key={mensalidade.id} className="mt-3 bg-gray-50 rounded-md p-3">
                                            <h3 className="font-medium text-gray-700 mb-1">Mensalidade</h3>
                                            <p>{mensalidade.mes_referencia} · Saldo {reais(mensalidade.saldo_pendente)}</p>
                                            <p>Status: {mensalidade.status}</p>
                                            <p>Vencimento {dataBR(mensalidade.data_vencimento)}</p>

                                            {mensalidade.status !== "pago" && (
                                                <button
                                                    onClick={() => setPagando(mensalidade)}
                                                    className={`${botaoSucesso} mt-2`}
                                                >
                                                    Pagar
                                                </button>
                                            )}

                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>
                    )
                })}
            </div>

            {pagando && <Quitacao mensalidade={pagando} fechar={() => setPagando(null)}
                atualizar={atual => {
                    setPagando(atual)
                    setMensalidades(lista => lista.map(m => m.id === atual.id ? atual : m))
                }} />}
            <Modal
                aberto={modalAberto}
                aoFechar={() => setModalAberto(false)}
                titulo={idAlunoEditando !== null ? "Editar aluno" : "Novo aluno"}
            >
                {erro && <p role="alert" className="text-red-700 whitespace-pre-line">{erro}</p>}
                <FormularioAluno
                    aluno={aluno}
                    setAluno={setAluno}
                    cursos={cursos}
                    setCursos={setCursos}
                />

                <div className="flex gap-3 mt-4">
                    {idAlunoEditando === null ? <>
                        <label><input type="checkbox" checked={experimental} onChange={e => setExperimental(e.target.checked)} />
                            {" "}Cadastro experimental (sem mensalidade inicial)
                        </label>
                        <button onClick={addAluno} className={botaoPrimario}>
                            Salvar aluno
                        </button>
                    </> : (
                        <button onClick={() => atualizarAluno()} className={botaoSecundario}>
                            Atualizar aluno
                        </button>
                    )}
                </div>
            </Modal>
        </div>
    )
}

export default Alunos