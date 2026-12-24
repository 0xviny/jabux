import "jabux/ui": Badge

// Componente .tsx: prop booleana curta e valor padrão.
pub fn Tarefa(titulo: str, feita: bool = false, children: str = ""): str {
    return <li className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <span className={if feita { "text-slate-400 line-through" } else { "font-medium" }}>
            {titulo}
        </span>
        {if feita}
            <Badge variant="success">feita</Badge>
        {:else}
            <Badge variant="warning">pendente</Badge>
        {/if}
        {children}
    </li>
}
