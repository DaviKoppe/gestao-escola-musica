import { NavLink, useLocation } from "react-router-dom";
import {
    Sidebar,
    useSidebar,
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

import Marca from "./Marca"
import { useAuth } from "../services/auth"

const grupos = {
    Início: [
        { acesso: "dashboard", titulo: "Visão geral", url: "/dashboard", icone: faChartLine },
        { acesso: "agenda_propria", titulo: "Meu painel", url: "/inicio", icone: faChartLine },
    ],
    Acadêmico: [
        { acesso: "agenda_propria", titulo: "Minha agenda", url: "/agenda", icone: faCalendarCheck },
        { acesso: "academico", titulo: "Alunos", url: "/alunos", icone: faUsers },
        { acesso: "academico", titulo: "Professores", url: "/professores", icone: faChalkboardUser },
        { acesso: "academico", titulo: "Turmas", url: "/turmas", icone: faUsers },
        { acesso: "academico", titulo: "Recorrências", url: "/recorrencias", icone: faCalendarCheck },
        { acesso: "academico", titulo: "Aulas", url: "/aulas", icone: faCalendarCheck },
        { titulo: "Disponibilidade", url: "/disponibilidade", icone: faCalendarCheck },
        { acesso: "academico", titulo: "Cursos", url: "/cursos", icone: faGuitar },
    ],
    Financeiro: [
        { acesso: "financeiro", titulo: "Mensalidades", url: "/mensalidades", icone: faDollarSign },
    ],
    Administração: [
        { acesso: "contas", titulo: "Contas", url: "/contas", icone: faUsers },
        { titulo: "Alterar senha", url: "/senha", icone: faKey },
    ],
}

export default function AppSidebar() {
    const { usuario } = useAuth()
    const { setOpenMobile } = useSidebar()
    const { pathname } = useLocation()
    return <Sidebar>
        <SidebarHeader className="px-4 py-4"><Marca /></SidebarHeader>
        <SidebarContent>
            <nav aria-label="Menu principal">
                {Object.entries(grupos).map(([nome, itens]) => {
                    const permitidos = itens.filter(i => !i.acesso || usuario.permissoes.includes(i.acesso))
                    return permitidos.length > 0 && <SidebarGroup key={nome}>
                        <SidebarGroupLabel className="text-slate-300 uppercase tracking-wide">{nome}</SidebarGroupLabel>
                        <SidebarGroupContent>
                            <SidebarMenu>
                                {permitidos.map(item => <SidebarMenuItem key={item.url}>
                                    <SidebarMenuButton isActive={pathname === item.url}
                                        render={<NavLink to={item.url} onClick={() => setOpenMobile(false)} />}>
                                        <FontAwesomeIcon icon={item.icone} className="w-4 h-4" />
                                        <span>{item.titulo}</span>
                                    </SidebarMenuButton>
                                </SidebarMenuItem>)}
                            </SidebarMenu>
                        </SidebarGroupContent>
                    </SidebarGroup>
                })}
            </nav>
        </SidebarContent>
    </Sidebar>
}
