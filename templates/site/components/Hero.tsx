import "jabux/ui": Badge, ButtonLink

// Componente .tsx com props padrão, no estilo React.
pub fn Hero(nome: str = "mundo", children: str = ""): str {
    return <section className="destaque">
        <Badge variant="primary">JabuX 0.5</Badge>
        <h1 className="mt-4 text-4xl font-bold tracking-tight text-white sm:text-5xl">
            Olá, {nome}!
        </h1>
        <p className="mt-3 max-w-2xl text-slate-300">
            Seu site em Jabu está no ar: componentes <code className="rounded bg-white/10 px-1.5 py-0.5 text-sm">.tsx</code>,
            Tailwind embutido e HTML pronto do servidor, sem React no navegador.
        </p>
        {children}
        <div className="mt-6 flex flex-wrap items-center gap-3">
            <ButtonLink href="/sobre">Conhecer</ButtonLink>
            <ButtonLink href="/contato" variant="ghost">Falar comigo</ButtonLink>
        </div>
    </section>
}
