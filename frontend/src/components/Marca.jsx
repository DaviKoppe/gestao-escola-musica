import { identidade } from "../identidade"

export default function Marca() {
    return <div className="flex items-center gap-3 text-base font-semibold">
        <img src={identidade.logotipo} width="36" height="36" className="size-9 object-contain" alt="" />
        <span className="break-words">{identidade.nome}</span>
    </div>
}
