import { useEffect, useState } from "react"
import api from "../services/api"
import { erroAcademico, hora } from "../services/academico"
import { dataBR, hoje } from "../services/financeiro"
import "./semana.css"

const dias = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]

function minutos(valor) {
    const [h, m, s = 0] = valor.split(":").map(Number)
    return h * 60 + m + s / 60
}

// Apenas distribuição visual. A API é quem decide se cada início está livre.
function distribuir(itens) {
    const grupos = []
    for (const item of itens.sort((a, b) => a.inicio - b.inicio)) {
        let grupo = grupos.at(-1)
        if (!grupo || item.inicio >= grupo.fim) {
            grupo = { fim: item.fim, colunas: [], itens: [] }
            grupos.push(grupo)
        }
        const livre = grupo.colunas.findIndex(fim => fim <= item.inicio)
        const coluna = livre < 0 ? grupo.colunas.length : livre
        grupo.colunas[coluna] = item.fim
        grupo.fim = Math.max(grupo.fim, item.fim)
        grupo.itens.push({ ...item, coluna })
    }
    return grupos.flatMap(g => g.itens.map(item => ({ ...item, largura: 100 / g.colunas.length })))
}

export default function Semana({ datas, professor, aulas, dados, abrir, agendar }) {
    const [compacta, setCompacta] = useState(true)
    const escala = (compacta ? 56 : 120) / 60
    const [tipo, setTipo] = useState("regular")
    const [resultado, setResultado] = useState(null)
    const chave = [professor, datas[0], tipo].join("/")
    const semana = datas.join(",")
    useEffect(() => {
        if (!professor) return
        const controller = new AbortController()
        async function consultar() {
            const datasSemana = semana.split(",")
            const vagas = []
            // A API consulta um dia por vez. Limite requisições simultâneas ao navegar.
            for (let i = 0; i < datasSemana.length; i += 2) {
                const par = await Promise.all(datasSemana.slice(i, i + 2).map(data =>
                    api.get("/api/disponibilidade-professor/", {
                        params: { data, professor, tipo }, signal: controller.signal,
                    }).then(r => r.data)
                ))
                if (controller.signal.aborted) return
                vagas.push(...par.flat())
            }
            return vagas
        }
        consultar().then(vagas => {
            if (!controller.signal.aborted) setResultado({ chave, dados, vagas })
        }).catch(e => {
            if (!controller.signal.aborted) setResultado({ chave, dados, erro: erroAcademico(e) })
        })
        return () => controller.abort()
    }, [chave, semana, dados, professor, tipo])
    const atual = resultado?.chave === chave && resultado.dados === dados ? resultado : null
    const itens = [...aulas, ...(atual?.vagas || [])].filter(a => a.hora_inicio && a.hora_fim)
        .map(a => ({ a, inicio: minutos(a.hora_inicio), fim: minutos(a.hora_fim) }))
    const inicio = itens.length ? Math.max(0, Math.floor(Math.min(...itens.map(i => i.inicio)) / 60)) : 8
    const fim = itens.length ? Math.min(24, Math.max(inicio + 1, Math.ceil(Math.max(...itens.map(i => i.fim)) / 60))) : 18
    const altura = (fim - inicio) * 60 * escala
    return <section className={"painel semana" + (compacta ? " compacta" : "")}>
        <div className="acoes legenda">
            <div role="group" aria-label="Densidade da agenda">
                <button type="button" aria-pressed={compacta} onClick={() => setCompacta(true)}>Compacta</button>
                <button type="button" aria-pressed={!compacta} onClick={() => setCompacta(false)}>Expandida</button>
            </div>
            <label><select aria-label="Consultar vagas para" value={tipo} onChange={e => setTipo(e.target.value)}>
                <option value="regular">Regular · 60 min</option><option value="experimental">Experimental · 30 min</option>
            </select></label>
            <span className="individual">Individual</span><span className="coletiva">Coletiva</span>
            <span className="experimental">Experimental</span><span className="livre">Disponível</span>
            <span>Sem vaga</span>
        </div>
        {!professor ? <p>Selecione um professor para consultar vagas.</p> :
            !atual ? <p role="status">Consultando disponibilidade…</p> :
                atual.erro ? <p role="alert">Não foi possível consultar as vagas. {atual.erro}</p> :
                    !atual.vagas.length && <p>Nenhuma vaga oferecida nesta semana.</p>}
        <div className="rolagem" tabIndex={0} role="region" aria-label="Agenda semanal">
            <div className="calendario" style={{ "--linha": 60 * escala + "px" }}>
                <div className="rotulo canto">Hora</div>
                {datas.map((d, i) => <div key={d} className={"rotulo " + (d === hoje() ? "agora" : "")}>
                    {dias[i]} {dataBR(d).slice(0, 5)}{d === hoje() && " · Hoje"}
                </div>)}
                <div className="eixo" style={{ height: altura }}>
                    {Array.from({ length: fim - inicio }, (_, i) =>
                        <span key={i} style={{ top: i * 60 * escala }}>{String(inicio + i).padStart(2, "0")}:00</span>)}
                </div>
                {datas.map(d => <div key={d} className="dia" style={{ height: altura }}>
                    {distribuir(itens.filter(i => i.a.data === d)).map(({ a, inicio: ini, fim: final, coluna, largura }) => {
                        const classe = !a.id ? "livre" : a.tipo === "experimental" ? "experimental" : a.turma ? "coletiva" : "individual"
                        const nome = a.id ? a.turma_nome || a.aluno_nome : "Disponível"
                        const periodo = hora(a.hora_inicio) + "–" + hora(a.hora_fim)
                        const info = [a.status, (a.recorrencia || a.recorrente) && "Recorrente", a.cortesia && "Cortesia"].filter(Boolean).join(" · ")
                        return <button key={a.id || a.hora_inicio} type="button" disabled={!a.id && (!agendar || d < hoje())}
                            className={"bloco " + classe + " " + (a.status || "")}
                            style={{ top: (ini - inicio * 60) * escala, height: (final - ini) * escala,
                                left: coluna * largura + "%", width: largura + "%" }}
                            title={[nome, periodo, info].join(" ")}
                            aria-label={[nome, periodo, info].join(" ")}
                            onClick={() => a.id ? abrir(a) : agendar({ ...a, professor, tipo })}>
                            <span>{periodo}</span><strong>{nome}</strong>
                            {a.id && !compacta && <span>{info}</span>}
                            {a.id && compacta && final - ini >= 45 && <span>{a.status}{a.cortesia ? " · Cortesia" : a.recorrencia || a.recorrente ? " · Série" : ""}</span>}
                        </button>
                    })}
                </div>)}
            </div>
        </div>
    </section>
}
