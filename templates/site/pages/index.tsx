import jabu/http: Request, Response
import "jabux/ui": Button, Card, Stack

// A rota /. Teste também /?nome=Ana
pub fn page(req: Request): Response {
    let nome = req.query.get("nome") ?? "mundo"
    let passos = [
        "Edite pages/index.tsx",
        "Crie uma página nova em pages/ (.tsx ou .jabux)",
        "Use classes do Tailwind direto no className",
        "Coloque imagens em public/ e CSS em styles/",
    ]
    return <Layout titulo="Início" descricao="Site feito com Jabu e JabuX" atual="/">
        <Stack className="gap-8">
            <Hero nome={nome}>
                <div className="mt-6 flex items-center gap-3">
                    <Button hxGet="/contador?valor=1" hxTarget="#contador" hxSwap="outerHTML">
                        Clique aqui
                    </Button>
                    <span id="contador"></span>
                </div>
            </Hero>
            <Card title="Próximos passos">
                <ol className="list-decimal space-y-2 pl-5 text-slate-300">
                    {for passo in passos}
                        <li key={passo}>{passo}</li>
                    {/for}
                </ol>
            </Card>
        </Stack>
    </Layout>
}
