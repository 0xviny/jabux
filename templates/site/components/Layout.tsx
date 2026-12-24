import "jabux/head": Head
import "jabux/ui": Container, NavLink

// O esqueleto de todas as páginas:
// <Layout titulo="..." atual="/sobre"> ... </Layout>
pub fn Layout(titulo: str, descricao: str = "", atual: str = "", children: str = ""): str {
    return <>
        {raw("<!doctype html>")}
        <html lang="pt-BR">
            <head>
                <Head title={titulo} description={descricao}>
                    <link rel="icon" href="/favicon.svg" />
                </Head>
            </head>
            <body className="flex min-h-screen flex-col">
                <header className="border-b border-white/10">
                    <Container className="flex items-center justify-between py-4">
                        <a href="/" className="text-lg font-bold tracking-tight text-white">
                            meu<span className="text-accent">site</span>
                        </a>
                        <nav className="flex items-center gap-5">
                            <NavLink href="/" current={atual == "/"}>Início</NavLink>
                            <NavLink href="/sobre" current={atual == "/sobre"}>Sobre</NavLink>
                            <NavLink href="/contato" current={atual == "/contato"}>Contato</NavLink>
                        </nav>
                    </Container>
                </header>
                <main className="flex-1 py-10">
                    <Container>{children}</Container>
                </main>
                <footer className="border-t border-white/10 py-6 text-sm text-slate-400">
                    <Container>
                        Feito com <a href="https://jabu.vinipires.dev" className="text-lilac hover:underline">Jabu</a> e JabuX
                    </Container>
                </footer>
            </body>
        </html>
    </>
}
