import { NavLink, useLocation } from "react-router-dom";
import {
    Sidebar,
    SidebarContent,
    SidebarGroup,
    SidebarGroupContent,
    SidebarGroupLabel,
    SidebarHeader,
    SidebarMenu,
    SidebarMenuButton,
    SidebarMenuItem,
} from "@/components/ui/sidebar"
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome"
import {
    faKey,
    faDollarSign,
    faUsers,
    faChartLine,
    faGuitar,
    faChalkboardUser,
    faCalendarCheck
} from '@fortawesome/free-solid-svg-icons';

import { useAuth } from "../services/auth"

const itens = [
    { acesso: "dashboard", titulo: "Dashboard", url: "/dashboard", icone: faChartLine },
    { acesso: "academico", titulo: "Alunos", url: "/alunos", icone: faUsers },
    { acesso: "academico", titulo: "Professores", url: "/professores", icone: faChalkboardUser },
    { acesso: "academico", titulo: "Turmas", url: "/turmas", icone: faUsers },
    { acesso: "academico", titulo: "Recorrências", url: "/recorrencias", icone: faCalendarCheck },
    { acesso: "academico", titulo: "Aulas", url: "/aulas", icone: faCalendarCheck },
    { titulo: "Disponibilidade", url: "/disponibilidade", icone: faCalendarCheck },
    { acesso: "academico", titulo: "Cursos", url: "/cursos", icone: faGuitar },
    { acesso: "financeiro", titulo: "Mensalidades", url: "/mensalidades", icone: faDollarSign },
    { acesso: "agenda_propria", titulo: "Minha agenda", url: "/agenda", icone: faCalendarCheck },
    { acesso: "contas", titulo: "Contas", url: "/contas", icone: faUsers },
    { titulo: "Alterar senha", url: "/senha", icone: faKey },
]

function AppSidebar() {
    const { usuario } = useAuth()
    const location = useLocation()

    return (
        <Sidebar>
            <SidebarHeader className="px-4 py-3">
                <span className="text-lg font-semibold">Gestão Escola de Música</span>
            </SidebarHeader>

            <SidebarContent>
                <SidebarGroup>
                    <SidebarGroupLabel>Navegação</SidebarGroupLabel>
                    <SidebarGroupContent>
                        <SidebarMenu>
                            {itens.filter(i => !i.acesso || usuario.permissoes.includes(i.acesso)).map((item) =>{
                                const ativo = location.pathname === item.url
                                return (
                                    <SidebarMenuItem key={item.url}>
                                        <SidebarMenuButton render={<NavLink to={item.url} />} isActive={ativo}>
                                            <FontAwesomeIcon icon={item.icone} className="w-4 h-4" />
                                            <span>{item.titulo}</span>
                                        </SidebarMenuButton>
                                    </SidebarMenuItem>
                                )
                            })}
                        </SidebarMenu>
                    </SidebarGroupContent>
                </SidebarGroup>
            </SidebarContent>
        </Sidebar>
    )
}

export default AppSidebar;