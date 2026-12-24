import jabu/http: Request, Response
import "jabux/head": Head
import "jabux/ui": Alert, Button, Container, Input, Stack
import "jabux/forms": field, csrf_field, csrf_ok, required
import "jabux/state": state_str, set_state

fn pagina(req: Request, extra: str, erro: str): Response {
    let tarefas = ["Aprender Jabu", "Criar um componente .tsx", "Publicar o site"]
    return <>
        {raw("<!doctype html>")}
        <html lang="pt-BR">
            <head>
                <Head title="Tarefas" description="Exemplo JabuX 0.5 com .tsx, Tailwind, estado e CSRF" />
            </head>
            <body>
                <main className="py-10">
                    <Container className="max-w-2xl">
                        <Stack className="gap-6">
                            <header>
                                <p className="text-sm font-semibold uppercase tracking-widest text-brand">Exemplo JabuX</p>
                                <h1 className="mt-1 text-3xl font-bold tracking-tight">Tarefas</h1>
                                <p className="mt-2 text-slate-500">
                                    A última tarefa que você adiciona fica num cookie assinado
                                    (<code>jabux/state</code>); a API JSON mora em <code>/api/tarefas</code>.
                                </p>
                            </header>
                            {if erro != ""}
                                <Alert variant="danger">{erro}</Alert>
                            {/if}
                            <ul className="space-y-3">
                                <Tarefa titulo={tarefas[0]} feita />
                                <Tarefa titulo={tarefas[1]} feita />
                                <Tarefa titulo={tarefas[2]} />
                                {if extra != ""}
                                    <Tarefa titulo={extra} />
                                {/if}
                            </ul>
                            <form method="post" action="/" className="flex items-end gap-3">
                                {raw(csrf_field(req))}
                                <div className="flex-1">
                                    <Input name="titulo" label="Nova tarefa" placeholder="Ex.: escrever a documentação" required />
                                </div>
                                <Button type="submit">Adicionar</Button>
                            </form>
                        </Stack>
                    </Container>
                </main>
            </body>
        </html>
    </>
}

pub fn page(req: Request): Response {
    return pagina(req, state_str(req, "ultima_tarefa"), "")
}

pub fn post(req: Request): Response {
    if !csrf_ok(req) {
        return pagina(req, "", "O formulário expirou. Tente de novo.")
    }
    let titulo = field(req, "titulo")
    let erro = required(titulo, "Escreva o título da tarefa.")
    if erro != "" {
        return pagina(req, state_str(req, "ultima_tarefa"), erro)
    }
    return set_state(pagina(req, titulo, ""), "ultima_tarefa", titulo)
}
