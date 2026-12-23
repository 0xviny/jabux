<div align="center">

<img src="assets/banner.png" alt="JabuX" width="640">

**Sites em [Jabu](https://jabu.vinipires.dev) com componentes no estilo JSX, renderizados no servidor, com [HTMX](https://htmx.org/).**

![Versão](https://img.shields.io/badge/vers%C3%A3o-0.4.0-7A3CE0)
![Jabu](https://img.shields.io/badge/Jabu-1.11%2B-2BD67B)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-FF8A3D)

</div>

```jabu
import jabu/http: Request, Response

pub fn page(req: Request): Response {
    let nome = req.query.get("nome") ?? "mundo"
    return <html><body><h1>Olá, {nome}!</h1></body></html>
}
```

## Sumário

- [O que é](#o-que-é)
- [Requisitos](#requisitos)
- [Começo rápido](#começo-rápido)
- [Estrutura de um projeto](#estrutura-de-um-projeto)
- [Comandos](#comandos)
- [Páginas e rotas](#páginas-e-rotas)
- [Templates](#templates)
- [Componentes](#componentes)
- [HTMX](#htmx)
- [Formulários e cookies](#formulários-e-cookies)
- [Configuração e ambiente](#configuração-e-ambiente)
- [API](#api)
- [Segurança](#segurança)
- [Limitações](#limitações)
- [Problemas comuns](#problemas-comuns)
- [Contribuindo](#contribuindo)

## O que é

O JabuX adiciona arquivos `.jabux` à Jabu: você escreve HTML dentro do código e o compilador gera Jabu puro. Não há React rodando no navegador. O HTML sai pronto do servidor e a interatividade fica com o HTMX.

- Componentes são funções comuns, usadas como tags.
- Texto dinâmico é escapado automaticamente.
- Cada arquivo em `pages/` vira uma rota, com rota dinâmica, pega-tudo e página 404.
- Imagens, CSS e o que mais estiver em `public/` saem do jeito que estão.
- Para usar, basta a Jabu. Não precisa de Node nem de Python.

## Requisitos

[Jabu](https://jabu.vinipires.dev) 1.11 ou mais recente. Pra atualizar: `jabu update`.

**Windows** (PowerShell):

```powershell
irm https://jabu.vinipires.dev/install.ps1 | iex
```

**Linux, macOS e Termux:**

```sh
curl -fsSL https://jabu.vinipires.dev/install.sh | sh
```

No Linux, macOS e Termux também é preciso um compilador C (`build-essential`, `xcode-select --install` ou `pkg install clang`). Confira a instalação com `jabu version`.

## Começo rápido

```sh
jabu init jabux:site meu-site
cd meu-site
jabu dev
```

Abra <http://localhost:8080>. O `jabu init` baixa o JabuX, cria o projeto com um layout, três páginas, a 404 e o CSS, e já instala tudo. O `jabu dev` compila os `.jabux` e sobe o servidor.

Depois de mudar um arquivo, pare com Ctrl+C e rode `jabu dev` de novo.

### Rodar os exemplos deste repositório

```sh
git clone https://github.com/0xviny/jabux
cd jabux
jabu run bin/jabux.jabu build .
jabu run build/examples/index.jabu
```

O exemplo do contador é `build/examples/counter.jabu`.

## Estrutura de um projeto

```text
meu-site/
├── jabu.json                  dependências e os scripts dev, gerar e start
├── jabux.config.jabu          pastas do projeto
├── pages/
│   ├── index.jabux            rota /
│   ├── contato.jabux          /contato, com GET e POST
│   └── 404.jabux              quando nenhuma página serve
├── components/
│   └── Layout.jabux           componente importado automaticamente
├── public/
│   └── estilo.css             servido em /estilo.css
├── .env.example               exemplo de variáveis locais
└── build/                     Jabu gerado (não edite)
```

## Comandos

| Comando | O que faz |
|---|---|
| `jabu init jabux:site <pasta>` | Cria um projeto novo |
| `jabu dev` | Compila e sobe o servidor |
| `jabu run gerar` | Só compila os `.jabux` pra `build/` |
| `jabu start` | Sobe o que já foi compilado |
| `jabu build build/main.jabu` | Gera o executável de produção |

Os três do meio são scripts do `jabu.json` do projeto. Sem eles, o comando de sempre continua valendo: `jabu run jabu_modules/jabux/bin/jabux.jabu build .` (e `new <pasta>` pra criar um projeto).

## Páginas e rotas

| Arquivo | Rota |
|---|---|
| `pages/index.jabux` | `/` |
| `pages/about.jabux` | `/about` |
| `pages/users/[id].jabux` | `/users/:id` |
| `pages/docs/[...pagina].jabux` | `/docs/*pagina`: pega o resto, como `/docs/guias/api` |
| `pages/404.jabux` | quando nenhuma rota serve |

Cada página exporta `pub fn page(req: Request): Response`. Quando a função retorna `Response`, o template vira `html(200, ...)` sozinho. Os parâmetros chegam em `req.params`: `req.params.get("id")`, `req.params.get("pagina")`.

- Pra responder a outros métodos, a página exporta também `post`, `put`, `patch` ou `delete`, com a mesma cara do `page`. Um formulário na mesma página fica assim:

```jabu
import jabu/http: Request, Response
import "jabux/forms": field

pub fn page(req: Request): Response {
    return <form method="post"><input name="nome" /><button>Enviar</button></form>
}

pub fn post(req: Request): Response {
    return <p>Valeu, {field(req, "nome")}!</p>
}
```

- A `404.jabux` é escrita como qualquer página. O JabuX responde com o status 404 sozinho.
- Rotas fixas têm precedência sobre as dinâmicas, e o pega-tudo fica por último.
- Os arquivos de `public/` são servidos na raiz: `public/logo.png` é `/logo.png`. Vale imagem, fonte, PDF, qualquer coisa. Arquivo escondido (começando com `.`) e `..` não passam.

### Rotas manuais

Para registrar as rotas você mesmo, use um `main.jabux` na raiz **no lugar de** `pages/` (apague a pasta, não misture os dois). O `build` gera `build/main.jabu`. Lá dá pra usar tudo da `jabu/http`, como `http.static("/", "public")` e `http.fallback(...)`.

## Templates

### Texto e atributos

```jabu
let texto = <p>Olá, {nome}! Você tem {idade} anos.</p>
let link = <a title={nome} href="/sobre">Sobre</a>
let caixa = <div class={"card " + class_if(ativo, "ativo")}></div>
let campo = <input disabled>
```

Tudo em `{...}` é uma expressão Jabu, escapada antes de entrar no HTML. Entre aspas é texto fixo. Para escrever chaves literais, use `&#123;` e `&#125;`.

### Condicionais e loops

```jabu
return <main>
    {if visitante}
        <p>Bem-vindo!</p>
    {:else if convidado}
        <p>Pode entrar.</p>
    {:else}
        <p>Olá!</p>
    {/if}

    <ul>
        {for i, item in itens}
            <li>{i}: {item}</li>
        {/for}
    </ul>
</main>
```

`{if}` e `{for}` só funcionam quando o template é a frase inteira (`return <...>` ou `let x = <...>`). Em posição de argumento, como `f(<...>)`, o compilador recusa.

### Fragmentos

```jabu
let bloco = <>
    <p>Dois parágrafos</p>
    <p>sem elemento pai.</p>
</>
```

### HTML confiável

```jabu
let bloco = <div>{raw(hx_get_button("Aumentar", "/valor", "#valor"))}</div>
```

`raw()` insere sem escapar. Use só com HTML gerado por componentes ou pelo framework, **nunca** com texto do usuário.

## Componentes

Um componente é uma função cujo nome começa com maiúscula. Os atributos precisam bater com os parâmetros.

```jabu
fn Card(titulo: str, children: str): str {
    return <section class="card">
        <h2>{titulo}</h2>
        <div>{children}</div>
    </section>
}
```

```jabu
<Card titulo="Notas">
    <p>Este parágrafo é filho do Card.</p>
</Card>
```

- Props são escapadas: passe o valor cru.
- O conteúdo interno chega em `children: str`, já como HTML.
- Sem o parâmetro `children`, o componente não aceita filhos.
- Prop faltando ou sobrando gera erro de compilação com linha e coluna.

### Importação automática

Um arquivo em `components/` com nome PascalCase é importado quando usado como tag. Ele precisa exportar uma função pública com o mesmo nome:

```jabu
// components/Welcome.jabux
pub fn Welcome(nome: str): str {
    return <h1>Olá, {nome}!</h1>
}
```

```jabu
<Welcome nome={nome} />
```

## HTMX

A função `page` (e o componente `Page`) já inclui o script do HTMX. Um contador completo, como `main.jabux`:

```jabu
import jabu/http: Request, Response, serve, get, html
import "jabux/html": Page, Paragraph

fn botao(valor: int): str {
    return <button hx-get="/valor?n={valor}" hx-target="#contador">Aumentar</button>
}

fn home(req: Request): Response {
    let conteudo = <Page title="Contador">
        <div id="contador">
            <Paragraph>Valor: 0</Paragraph>
            {raw(botao(1))}
        </div>
    </Page>
    return html(200, conteudo)
}

fn valor(req: Request): Response {
    let n = (req.query.get("n") ?? "0").to_int() catch 0
    let parcial = <>
        <Paragraph>Valor: {n}</Paragraph>
        {raw(botao(n + 1))}
    </>
    return html(200, parcial)
}

fn main() {
    serve(8080, [get("/", home), get("/valor", valor)]) catch e {
        print("servidor parou: {e}")
    }
}
```

Veja também [`examples/counter.jabux`](examples/counter.jabux).

## Formulários e cookies

Formulários com `POST` precisam de rotas manuais:

```jabu
import jabu/http: Request, Response, serve, get, post, html
import "jabux/html": Page, Heading, FormPost, InputField
import "jabux/forms": field

fn home(req: Request): Response {
    let conteudo = <Page title="Formulário">
        <FormPost action="/enviar">
            <InputField name="nome" label="Nome" value="" />
            <button type="submit">Enviar</button>
        </FormPost>
    </Page>
    return html(200, conteudo)
}

fn enviar(req: Request): Response {
    let nome = field(req, "nome")
    let conteudo = <Page title="Recebido">
        <Heading>Olá, {nome}!</Heading>
    </Page>
    return html(200, conteudo)
}

fn main() {
    serve(8080, [get("/", home), post("/enviar", enviar)]) catch e {
        print("servidor parou: {e}")
    }
}
```

Para cookies, use `cookie(req, "nome")` para ler e `set_cookie(response, "nome", "valor")` para gravar. A Jabu permite um `Set-Cookie` por resposta.

## Configuração e ambiente

`jabux.config.jabu`:

```jabu
import "jabux/config": Config

pub fn config(): Config {
    return Config {
        pages: "pages",
        components: "components",
        public: "public",
    }
}
```

Os valores precisam ser strings literais com caminhos relativos, sem sair do projeto. O CLI lê o arquivo sem executá-lo.

O runtime `jabu/env` carrega `.env` e `.env.local`. Variáveis do processo têm precedência. Para mudar a porta nos projetos com `pages/`:

```sh
# .env
PORT=3000
```

## API

| Módulo | Função | Descrição |
|---|---|---|
| `jabux` | `escape_html(value)`, `escape_attr(value)` | Escapam texto e atributos |
| | `safe_url(url)` | Troca URLs perigosas por `#` |
| | `raw(value)` | Marca HTML como confiável |
| | `join(parts)` | Junta uma lista de trechos |
| | `class_if(cond, name)` | Devolve a classe se a condição for verdadeira |
| | `classes(a, b)` | Junta duas classes, ignorando vazias |
| `jabux/html` | `page(title, content)` / `<Page title>` | Documento completo com CSS e HTMX |
| | `<Card titulo>` | Cartão com título |
| | `<Heading>`, `<Paragraph>` | `<h1>` e `<p>` |
| | `<Link href>` | Link com URL validada |
| | `<InputField name label value />` | Campo com rótulo |
| | `<FormPost action>` | Formulário `POST` |
| | `base_css()` | CSS padrão, com modo escuro |
| `jabux/htmx` | `htmx_script()` | Tag do script do HTMX |
| | `hx_get_button(label, url, target)` | Botão com `hx-get` |
| | `hx_post_button(label, url, target)` | Botão com `hx-post` |
| | `hx_link(label, url, target)` | Link que busca um fragmento |
| | `<HxGetButton>`, `<HxPostButton>`, `<HxLink>` | Versões em componente |
| `jabux/forms` | `parse_form(body)` | Corpo do formulário como mapa |
| | `field(req, name)` | Um campo, sem espaços nas pontas |
| | `cookie(req, name)`, `set_cookie(res, name, value)` | Lê e grava cookies |

## Segurança

- Texto e atributos dinâmicos são escapados.
- `href`, `src`, `action` e `hx-*` dinâmicos aceitam só URL relativa, `http`, `https`, `mailto` e `tel`.
- `raw()` não escapa nada.
- **Não há proteção CSRF.** Os cookies saem com `HttpOnly` e `SameSite=Lax`, mas sem `Secure`.

## Limitações

- O servidor atende uma requisição por vez.
- Um `panic` (conta que estoura, índice fora da lista) derruba o servidor. Valide a entrada e use um supervisor que reinicie o processo.
- Não há recarga automática.

Os próximos passos estão no roadmap em [`docs/roadmap.md`](docs/roadmap.md).

## Problemas comuns

| Problema | Solução |
|---|---|
| `jabu_modules/jabux/...` não existe | Rode `jabu install`. No clone do repositório, use `bin/jabux.jabu` |
| `str has no ...` ou erro em `http.static` | Sua Jabu é antiga: rode `jabu update` (o JabuX 0.4 pede a 1.11) |
| `a pasta ... não está vazia` | O `new` só cria em pasta nova ou vazia |
| `não misture pages/ com main.jabux` | Escolha um dos dois modos de rota |
| Porta 8080 ocupada | Defina `PORT` (ou troque o número em `serve`, nas rotas manuais) |
| Windows bloqueia o programa | É o Controle Inteligente de Aplicativos. Veja o [README da Jabu](https://github.com/jabulang/jabu#instalação) |

## Contribuindo

```text
src/compiler/   parser, AST e gerador
src/cli/        configuração, páginas e importação automática
src/cli.jabu    comandos new e build
templates/site/ o projeto do jabu init jabux:site e do new
bin/jabux.jabu  entrada da CLI
*.jabu (raiz)   módulos públicos
examples/       aplicações de demonstração
tests/          testes e arquivos de referência
```

Antes de abrir um pull request:

```sh
jabu check jabux.jabu
jabu run tests/core.jabu
jabu run tests/forms.jabu
python -m unittest discover -s tests -v   # só para quem mantém o projeto
```

## Licença

[MIT](LICENSE) © 0xviny
