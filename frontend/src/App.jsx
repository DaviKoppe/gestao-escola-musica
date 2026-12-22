import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom"
import Layout from "./components/Layout"
import AuthProvider from "./components/AuthProvider"
import { useAuth } from "./services/auth"
import Alunos from "./pages/Alunos"
import Cursos from "./pages/Cursos"
import Mensalidades from "./pages/Mensalidades"
import Professores from "./pages/Professores"
import Dashboard from "./pages/Dashboard"
import Turmas from "./pages/Turmas"
import Recorrencias from "./pages/Recorrencias"
import Aulas from "./pages/Aulas"
import Acesso from "./pages/Acesso"
import Contas from "./pages/Contas"
import Disponibilidade from "./pages/Disponibilidade"
import Agenda from "./pages/Agenda"

function Rotas() {
    const { usuario } = useAuth()
    if (!usuario) return <Routes>
        <Route path="/login" element={<Acesso />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
    const pode = nome => usuario.permissoes.includes(nome)
    const inicio = pode("dashboard") ? "/dashboard" : "/inicio"
    return <Routes>
        <Route element={<Layout key={usuario.id + usuario.perfil + usuario.professor} />}>
            <Route path="/senha" element={<Acesso />} />
            {pode("contas") && <Route path="/contas" element={<Contas />} />}
            {(pode("academico") || pode("agenda_propria")) && <Route path="/disponibilidade" element={<Disponibilidade />} />}
            {pode("agenda_propria") && <Route path="/inicio" element={<Dashboard />} />}
            {pode("agenda_propria") && <Route path="/agenda" element={<Agenda />} />}
            {pode("dashboard") && <Route path="/dashboard" element={<Dashboard />} />}
            {pode("financeiro") && <Route path="/mensalidades" element={<Mensalidades />} />}
            {pode("academico") && <>
                <Route path="/alunos" element={<Alunos />} />
                <Route path="/cursos" element={<Cursos />} />
                <Route path="/professores" element={<Professores />} />
                <Route path="/turmas" element={<Turmas />} />
                <Route path="/recorrencias" element={<Recorrencias />} />
                <Route path="/aulas" element={<Aulas />} />
            </>}
            <Route path="*" element={<Navigate to={inicio} replace />} />
        </Route>
    </Routes>
}

export default function App() {
    return <BrowserRouter><AuthProvider><Rotas /></AuthProvider></BrowserRouter>
}
