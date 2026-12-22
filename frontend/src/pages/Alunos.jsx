import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { Historico } from "../components/Academico"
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
    const [params] = useSearchParams()
    const [modalAberto, setModalAberto] = useState(params.get("acao") === "novo")

    const [turmas, setTurmas] = useState([])
    const [turma, setTurma] = useState(null)
    const [contato, setContato] = useState({})
    const [ativos, setAtivos] = useState(true)
    const [busca, setBusca] = useState("")
    const [ocupado, setOcupado] = useState(true)
    const [versao, setVersao] = useState(0)
    const compativeis = turmas.filter(t => t.curso === Number(aluno.curso))

    useEffect(() => {
        const controller = new AbortController()
        const config = { signal: controller.signal }
        Promise.all([
            api.get("/api/alunos/?ativo=" + ativos, config),
            api.get("/api/cursos/", config),
            api.get("/turmas/?ativo=true", config),
            api.get("/api/mensalidades/", config),
        ]).then(([a, c, t, m]) => {
            if (controller.signal.aborted) return
            setAlunos(a.data)
            setCursos(c.data)
            setTurmas(t.data)
            setMensalidades(m.data)
        }).catch(e => { if (!controller.signal.aborted) setErro(mensagemFinanceira(e)) })
            .finally(() => { if (!controller.signal.aborted) setOcupado(false) })
        return () => controller.abort()
    }, [ativos, versao])

    function atualizarLista() {
        setErro("")
        setModalAberto(false)
        setOcupado(true)
        setVersao(v => v + 1)
    }

    function abrirModalNovoAluno() {
        setExperimental(false)
        setTurma(null)
        setContato({})
        setErro("")
        setAluno(new Aluno())
        setIdAlunoEditando(null)
        setModalAberto(true)
    }

    async function salvar() {
        if (ocupado) return
        setOcupado(true)
        setErro("")
        const dados = {
            ...contato, nome: aluno.nome, curso: aluno.curso,
            valor_mensalidade: aluno.mensalidade === "" ? null : aluno.mensalidade,
            data_nascimento: aluno.dataNascimento, telefone: aluno.telefone,
            endereco: aluno.endereco, dia_vencimento: aluno.diaVencimento,
        }
        try {
            if (idAlunoEditando) {
                const url = "/api/alunos/" + idAlunoEditando + "/"
                try {
                    await api.patch(url, dados)
                } catch (e) {
                    const vinculos = e.response?.data?.confirmar_turmas
                    if (!vinculos?.[0]?.id) throw e
                    const nomes = vinculos.map(t => t.nome + " (#" + t.id + ")").join(", ")
                    if (!window.confirm("Trocar de curso e encerrar os vínculos com " + nomes + "?")) {
                        setOcupado(false)
                        return
                    }
                    await api.patch(url, { ...dados, confirmar_turmas: vinculos.map(t => Number(t.id)) })
                }
            } else {
                const inicial = compativeis.find(t => t.id === turma?.id)
                await api.post("/api/alunos/", { ...dados, experimental, turma_inicial: inicial?.id })
            }
            atualizarLista()
        } catch (e) {
            setErro(mensagemFinanceira(e))
            setOcupado(false)
        }
    }

    async function inativar(aluno) {
        if (!window.confirm("Inativar " + aluno.nome + " e preservar seu histórico?")) return
        setOcupado(true)
        try {
            await api.delete("/api/alunos/" + aluno.id + "/")
            atualizarLista()
        } catch (e) {
            setErro(mensagemFinanceira(e))
            setOcupado(false)
        }
    }

    const editarAluno = (id) => {
        setErro("")
        const alunoEncontrado = alunos.find((aluno) => aluno.id === id)
        if (alunoEncontrado) {
            setContato({ email: alunoEncontrado.email, responsavel: alunoEncontrado.responsavel })
            setAluno(new Aluno(
                alunoEncontrado.nome,
                alunoEncontrado.curso,
                alunoEncontrado.valor_mensalidade ?? "",
                alunoEncontrado.data_nascimento,
                alunoEncontrado.telefone,
                alunoEncontrado.endereco,
                alunoEncontrado.dia_vencimento
            ))

            setIdAlunoEditando(id)
            setModalAberto(true)
        }
    }

    const filtrados = alunos.filter(a => a.nome.toLowerCase().includes(busca.trim().toLowerCase()))
    return (
        <div className="w-full px-6 py-10 text-left">
            <h1 className="text-3xl font-semibold text-white mb-5">Alunos</h1>
            <div className="flex flex-wrap items-center gap-4 mb-4">
                <input type="search" className="bg-white text-gray-800 p-2 rounded" placeholder="Pesquisar aluno"
                    value={busca} onChange={e => setBusca(e.target.value)} />
                <label className="text-white"><input type="checkbox" checked={!ativos} disabled={ocupado}
                    onChange={() => { setAtivos(!ativos); setAlunos([]); atualizarLista() }} /> Somente inativos</label>
                {ativos && <button disabled={ocupado} onClick={abrirModalNovoAluno} className={botaoPrimario}>+ Registrar Aluno</button>}
            </div>
            {!modalAberto && erro && <p role="alert" className="text-red-200">{erro}</p>}
            {ocupado ? <p className="text-white">Atualizando…</p> : !filtrados.length && <p className="text-white">Nenhum aluno encontrado.</p>}
            <div className="flex flex-col gap-3">
                {filtrados.map((aluno) => {
                    const cobrancas = mensalidades.filter(
                        (mensalidade) => mensalidade.aluno === aluno.id
                    )
                    return (
                        <div key={aluno.id} className="bg-white border border-gray-200 rounded-lg shadow-sm p-4">
                            <div className="flex flex-wrap items-center justify-between gap-4">
                                <div>
                                    <p className="font-medium text-gray-800">{aluno.nome}</p>
                                    <p className="text-sm text-gray-500">{aluno.curso_nome} · {aluno.experimental ? "Experimental" : "Regular"} · {aluno.modalidade === "turma" ? "Coletiva" : "Individual"} · {aluno.valor_mensalidade == null ? "Preço padrão" : reais(aluno.valor_mensalidade)}</p>
                                </div>

                                <div className="flex flex-wrap gap-2">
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

                                    {ativos && <button disabled={ocupado} onClick={() => inativar(aluno)} className={botaoPerigo}>
                                        Inativar
                                    </button>}
                                </div>
                            </div>

                            {idAlunoExpandido === aluno.id && (
                                <div className="mt-4 pt-4 border-t border-gray-100 text-sm text-gray-600 flex flex-col gap-1">
                                    <p>Data de Nascimento: {aluno.data_nascimento}</p>
                                    <p>Telefone: {aluno.telefone}</p>
                                    <p>Endereço: {aluno.endereco}</p>
                                    <p>Dia do vencimento: {aluno.dia_vencimento}</p>

                                    <p>Turmas ativas · {turmas.filter(t => t.alunos.includes(aluno.id)).map(t => t.nome).join(", ") || "Nenhuma"}</p>
                                    <Link to="/turmas" className="text-purple-700 underline">Gerenciar vínculos nas turmas</Link>
                                    <Historico aluno={aluno.id} />
                                    {!cobrancas.length && <p>Sem mensalidades.</p>}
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
                aoFechar={() => !ocupado && setModalAberto(false)}
                titulo={idAlunoEditando !== null ? "Editar aluno" : "Novo aluno"}
            >
                <fieldset disabled={ocupado} className="max-h-[72vh] overflow-y-auto text-sm text-gray-700 grid gap-2">
                {erro && <p role="alert" className="sticky top-0 bg-white text-red-700 whitespace-pre-line">{erro}</p>}
                <FormularioAluno
                    aluno={aluno}
                    setAluno={novo => {
                        if (String(novo.curso) !== String(aluno.curso)) setTurma(null)
                        setAluno(novo)
                    }}
                    cursos={cursos}
                    setCursos={setCursos}
                />

                <label>Responsável<input className="border rounded w-full p-2" value={contato.responsavel ?? ""}
                    onChange={e => setContato({ ...contato, responsavel: e.target.value })} /></label>
                <label>Email<input className="border rounded w-full p-2" value={contato.email ?? ""}
                    onChange={e => setContato({ ...contato, email: e.target.value })} /></label>
                <p>Deixe a mensalidade vazia para usar o padrão da modalidade.</p>
                {!idAlunoEditando ? <label>Modalidade e turma inicial
                    <select className="border rounded w-full p-2" value={compativeis.some(t => t.id === turma?.id) ? turma.id : ""}
                        onChange={e => setTurma(compativeis.find(t => t.id === Number(e.target.value)))}>
                        <option value="">Individual</option>
                        {compativeis.map(t => <option value={t.id} key={t.id}>Coletiva · {t.nome} · {t.professor_nome}</option>)}
                    </select>
                </label> : <p>Para ajustar a modalidade, gerencie os participantes em Turmas.</p>}
                <div className="flex gap-3 mt-4">
                    {idAlunoEditando === null ? <>
                        <label><input type="checkbox" checked={experimental} onChange={e => setExperimental(e.target.checked)} />
                            {" "}Cadastro experimental (sem mensalidade inicial)
                        </label>
                        <button onClick={salvar} className={botaoPrimario}>
                            Salvar aluno
                        </button>
                    </> : (
                        <button onClick={salvar} className={botaoSecundario}>
                            Atualizar aluno
                        </button>
                    )}
                </div>
                </fieldset>
            </Modal>
        </div>
    )
}

export default Alunos