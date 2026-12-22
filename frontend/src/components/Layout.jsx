import { Outlet } from "react-router-dom"
import {
    SidebarProvider,
    SidebarInset,
    SidebarTrigger
} from "@/components/ui/sidebar"
import AppSidebar from "./AppSidebar"

import { useAuth } from "../services/auth"

function Layout() {
    const { usuario, sair } = useAuth()
    return (
        <SidebarProvider>
            <AppSidebar />

            <SidebarInset className="min-w-0">
                <header className="flex h-14 shrink-0 items-center gap-2 border-b bg-sidebar px-4">
                    <SidebarTrigger aria-label="Alternar menu" className="text-white hover:bg-slate-800 hover:text-white" />
                    <span className="ml-auto min-w-0 truncate text-sm text-white">{usuario.nome || usuario.username} · {usuario.perfil}</span>
                    <button onClick={sair} className="cursor-pointer rounded border border-slate-500 px-3 py-1 text-sm text-white">Sair</button>
                </header>

                <div className="flex flex-1 flex-col">
                    <Outlet />
                </div>
            </SidebarInset>
        </SidebarProvider>
    )
}

export default Layout