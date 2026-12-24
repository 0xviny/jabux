<div align="center">

<img src="assets/banner.png" alt="JabuX" width="640">

**Framework web em [Jabu](https://jabu.vinipires.dev) no estilo React/Next: componentes `.jabux`, Tailwind embutido sem Node, UI pronta e [HTMX](https://htmx.org/) — renderizado no servidor.**

![Versão](https://img.shields.io/badge/vers%C3%A3o-0.5.0-7A3CE0)
![Jabu](https://img.shields.io/badge/Jabu-1.14%2B-2BD67B)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-FF8A3D)

</div>

```jabux
// pages/index.jabux
import jabu/http: Request, Response
import "jabux/ui": Button, Card

pub fn page(req: Request): Response {
    let nome = req.query.get("nome") ?? "mundo"
    return <main className="mx-auto max-w-2xl px-4 py-10">
        <Card title="JabuX">
            <h1 className="text-3xl font-bold tracking-tight">Olá, {nome}!</h1>
            <Button className="mt-4" hxGet="/contador?valor=1" hxTarget="#contador">
                Clique aqui
            </Button>
            <span id="contador"></span>
        </Card>
    </main>
}
```

## Sumário

- [O que é](#o-que-é)
- [Requisitos](#requisitos)
- [Começo rápido](#começo-rápido)
- [Estrutura de um projeto](#estrutura-de-um-projeto)
- [Comandos](#comandos)
- [Páginas e rotas](#páginas-e-rotas)
- [Sintaxe estilo React em arquivos .jabux](#sintaxe-estilo-react-em-arquivos-jabux)
- [Componentes](#componentes)
- [CSS e Tailwind embutido](#css-e-tailwind-embutido)
- [Componentes de UI](#componentes-de-ui)
- [Imagens otimizadas](#imagens-otimizadas)
- [Middleware, limite e CORS](#middleware-limite-e-cors)
- [Head e metadados](#head-e-metadados)
- [HTMX](#htmx)
- [Estado no servidor](#estado-no-servidor)
- [Formulários, CSRF e cookies](#formulários-csrf-e-cookies)
- [Rotas de API JSON](#rotas-de-api-json)
- [Configuração e ambiente](#configuração-e-ambiente)
- [API](#api)
- [Segurança](#segurança)
- [Limitações](#limitações)
- [Problemas comuns](#problemas-comuns)
- [Contribuindo](#contribuindo)

## O que é

O JabuX é o framework web da Jabu com a experiência de desenvolvimento do
React/Next: você escreve componentes `.jabux` com `className`, props com valor
padrão e classes do Tailwind, e o compilador gera Jabu puro. A diferença
honesta: **não há React rodando no navegador**. A Jabu compila para nativo,
o HTML sai pronto do servidor (SSR) e a interatividade fica com o HTMX.

- Componentes são funções comuns, usadas como tags, com props tipadas e validadas.
- Tailwind embutido, sem Node: o build gera `public/jabux.css` só com as classes usadas.
- CSS co-localizado (`styles/globals.css`, `components/Card.css`) com `@apply`.
- UI pronta (`jabux/ui`), Head/metadados (`jabux/head`), estado no servidor
  (`jabux/state`), formulários com CSRF e rotas de API JSON.
- Cada arquivo em `pages/` vira uma rota, com rota dinâmica, pega-tudo e 404.
- Texto dinâmico é escapado automaticamente; URLs perigosas viram `#`.
- Imagens otimizadas no build (`jabux/image`, estilo `next/image`), middleware
  com headers de segurança, limite de pedidos e CORS configuráveis.
- **Nada de JavaScript no pacote**: só Jabu e JabuX (o único script referenciado
  é o do HTMX, e a origem dele é configurável — CDN, arquivo local ou desligado).
- Para usar, basta a Jabu. Não precisa de Node nem de Python.

## Requisitos

[Jabu](https://jabu.vinipires.dev) 1.14 ou mais recente. Pra atualizar: `jabu update`.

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

Abra <http://localhost:8080>. O `jabu init` baixa o JabuX, cria o projeto com
`Layout.jabux`, `Hero.jabux`, páginas `.jabux`, contato com CSRF, 404 e CSS
com Tailwind, e já instala tudo. O `jabu dev` compila, gera o CSS e sobe o servidor.

Depois de mudar um arquivo, pare com Ctrl+C e rode `jabu dev` de novo.

### Rodar os exemplos deste repositório

```sh
git clone https://github.com/0xviny/jabux
cd jabux
jabu run bin/jabux.jabu build .
jabu run build/examples/index.jabu
```

O exemplo do contador é `build/examples/counter.jabu`. O app completo da 0.5
fica em [`examples/tarefas/`](examples/tarefas/) (`.jabux` + Tailwind + UI +
estado + CSRF + API JSON).

## Estrutura de um projeto

```text
meu-site/
├── jabu.json                  dependências e os scripts dev, gerar e start
├── jabux.config.jabu          pastas, css/tailwind liga-desliga e cores
├── pages/
│   ├── index.jabux            rota /
│   ├── sobre.jabux            /sobre
│   ├── contato.jabux          /contato, com GET e POST
│   ├── api/tarefas.jabux      /api/tarefas, rota de API JSON
│   └── 404.jabux              quando nenhuma página serve
├── components/
│   ├── Layout.jabux           componente importado automaticamente
│   └── Hero.jabux
├── styles/
│   └── globals.css            seu CSS (com @apply)
├── public/
│   ├── favicon.svg            servido em /favicon.svg
│   └── jabux.css              gerado no build (não edite)
├── .env.example               PORT e JABUX_SECRET
└── build/                     Jabu gerado (não edite)
```

## Comandos

| Comando | O que faz |
|---|---|
| `jabu init jabux:site <pasta>` | Cria um projeto novo |
| `jabu dev` | Compila (templates + CSS) e sobe o servidor |
| `jabu run gerar` | Só compila pra `build/` e gera `public/jabux.css` |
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
| `pages/api/tarefas.jabux` | `/api/tarefas` (API JSON) |
| `pages/404.jabux` | quando nenhuma rota serve |

Cada página exporta `pub fn page(req: Request): Response`. Quando a função retorna `Response`, o template vira `html(200, ...)` sozinho. Os parâmetros chegam em `req.params`: `req.params.get("id")`, `req.params.get("pagina")`.

- Pra responder a outros métodos, a página exporta também `post`, `put`, `patch` ou `delete`, com a mesma cara do `page`.
- A `404` é escrita como qualquer página. O JabuX responde com o status 404 sozinho.
- Rotas fixas têm precedência sobre as dinâmicas, e o pega-tudo fica por último.
- Os arquivos de `public/` são servidos na raiz: `public/logo.png` é `/logo.png`. Arquivo escondido (começando com `.`) e `..` não passam.

### Rotas manuais

Para registrar as rotas você mesmo, use um `main.jabux` na raiz **no lugar de** `pages/` (apague a pasta, não misture os dois). O `build` gera `build/main.jabu`. Lá dá pra usar tudo da `jabu/http`, como `http.static("/", "public")` e `http.fallback(...)`.

## Sintaxe estilo React em arquivos .jabux

Tudo é arquivo `.jabux` — só Jabu e JabuX, sem JavaScript no projeto. A
sintaxe dos templates aceita o que você espera do JSX:

```jabux
pub fn Cartao(titulo: str, destaque: bool = false, children: str = ""): str {
    return <section className="rounded-2xl border p-6 shadow-sm">
        {/* comentário JSX some do HTML */}
        <h2 className="text-lg font-semibold">{titulo}</h2>
        <label htmlFor="nome">Nome</label>
        <input id="nome" disabled={destaque} />
        {children}
    </section>
}

// uso: prop com padrão omitida, key em lista, booleana curta
<Cartao titulo="Notas" destaque />
<ul>
    {for item in itens}
        <li key={item.id} className="py-1">{item.nome}</li>
    {/for}
</ul>
```

- `className` vira `class` e `htmlFor` vira `for` (só em elemento HTML; em
  componente, `className` é uma prop comum). `class=` continua funcionando.
- `key=` é aceito em elemento e componente e não é renderizado.
- Prop booleana curta: `<Button disabled />` passa `true`.
- Atributo booleano condicional: `disabled={expr}` só entra no HTML se for verdade.
- Comentário JSX `{/* ... */}` não aparece no HTML.
- Props com valor padrão: `variant: str = "primary"`. Prop sem padrão
  continua obrigatória, e faltar/sobrar prop é erro de compilação.
- Prop opcional: `apelido: str?` pode faltar no uso e chega como `none`
  (abra com `if let` ou `??`).
- `{if let nome = req.query.get("nome")}` ... `{:else}` ... `{/if}` abre um
  opcional direto no template (vale também `{:else if let ...}`).
- Atributo de evento (`onclick`, `onClick`...) é **erro de compilação**: não há
  JavaScript no pacote. Interatividade é HTMX (`hx-get`, `hx-post`...) ou
  formulário. Em componente, `onClick` continua sendo só o nome de uma prop.
- `style="color: red"` (string) funciona; `style` como objeto, não — use
  classes do Tailwind. Spread de props (`{...props}`) também não existe.

### Texto, atributos, condicionais e loops

```jabux
let texto = <p>Olá, {nome}! Você tem {idade} anos.</p>
let caixa = <div className={cx(["card", class_if(ativo, "card-ativo")])}></div>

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
            <li key={i}>{i}: {item}</li>
        {/for}
    </ul>
</main>
```

Tudo em `{...}` é uma expressão Jabu, escapada antes de entrar no HTML. Entre
aspas é texto fixo. Para chaves literais, use `&#123;` e `&#125;`. `{if}` e
`{for}` só funcionam quando o template é a frase inteira (`return <...>` ou
`let x = <...>`); em posição de argumento, o compilador recusa. Fragmentos
`<>...</>` não geram elemento pai. `raw()` insere HTML sem escapar — só com
HTML gerado por componentes ou pelo framework, **nunca** com texto do usuário.

## Componentes

Um componente é uma função cujo nome começa com maiúscula. Os atributos precisam bater com os parâmetros.

```jabux
// components/Welcome.jabux
pub fn Welcome(nome: str, apelido: str = "", children: str = ""): str {
    return <section className="rounded-2xl border p-6">
        <h1 className="text-2xl font-bold">Olá, {nome}!</h1>
        {children}
    </section>
}
```

```jabux
<Welcome nome={nome}>
    <p>Este parágrafo é filho do Welcome.</p>
</Welcome>
```

- Props são escapadas: passe o valor cru.
- O conteúdo interno chega em `children: str`, já como HTML. Com
  `children: Html` (tipo do núcleo `jabux`), os filhos chegam tipados como
  HTML pronto e `{children}` entra sem re-escapar; prop tipada `Html` também
  nunca é escapada de novo. Para montar `Html` na mão: `texto_html(s)` escapa,
  `html_confiavel(s)`/`raw_html(s)` embrulham HTML em que você confia,
  `juntar_html([...])` junta pedaços e `render_html(h)` volta para `str`.
- Sem o parâmetro `children`, o componente não aceita filhos.
- Um arquivo em `components/` com nome PascalCase (`.jabux` ou `.jabu`)
  é importado automaticamente quando usado como tag. Ele precisa exportar uma
  função pública com o mesmo nome do arquivo.

## CSS e Tailwind embutido

Não precisa de Node, PostCSS nem `tailwind.config.js`. No build, o JabuX:

1. Junta o CSS próprio do projeto — qualquer `.css` fora de `public/`, como
   `styles/globals.css` ou `components/Card.css` ao lado do `Card.jabux` — em
   ordem alfabética, expandindo `@apply`.
2. Varre os literais de classe dos fontes (`.jabux`/`.jabu`) e gera só
   as utilidades usadas, com preflight enxuto.
3. Grava tudo em `public/jabux.css`, que o `<Head>`/`<Styles />` linka.

```jabux
<div className="flex items-center justify-between gap-4 rounded-2xl bg-violet-600 p-6 text-white shadow-lg hover:bg-violet-500 dark:bg-violet-800 md:p-8">
    <span className="text-sm font-medium">Plano</span>
    <span className="w-[320px] max-w-full truncate">valor arbitrário também</span>
</div>
```

Cobertura do motor: layout flex/grid, espaçamento, tamanhos e frações
(`w-1/2`), tipografia, paleta completa de cores com opacidade
(`bg-black/50`), bordas/raios/sombras/gradientes, variantes `hover:`,
`focus:`, `active:`, `disabled:`, `checked:`, `first:`/`last:`/`odd:`/`even:`,
`group-hover:`, `peer-checked:`, `dark:` (prefers-color-scheme), responsivo
`sm:`/`md:`/`lg:`/`xl:`/`2xl:` (e `max-md:` etc.), transições, animações
(`animate-spin`...), transforms, `container`, `sr-only` e valores arbitrários
(`w-[320px]`, `bg-[#171226]`, `grid-cols-[1fr_2fr]`). Classe desconhecida é
ignorada, sem quebrar o build.

```css
/* styles/globals.css */
body {
  @apply bg-slate-50 text-slate-900 antialiased dark:bg-slate-950 dark:text-slate-100;
}
.botao {
  @apply inline-flex items-center gap-2 rounded-lg px-4 py-2 font-medium;
}
```

Como no Tailwind, a varredura é textual: classe montada por concatenação
(`"bg-" + cor`) não é detectada — escreva o literal inteiro (um mapa de
variantes com literais completos funciona). `@apply` aceita utilidades sem
variantes. Cores da sua marca e liga/desliga ficam no `jabux.config.jabu`
(veja [Configuração](#configuração-e-ambiente)): `colors: "brand:#7a3ce0"`
gera `bg-brand`, `text-brand`, `ring-brand` etc.

## Componentes de UI

`jabux/ui` traz os componentes que todo app repete, com props padrão e
`className` para ajustar:

```jabux
import "jabux/ui": Alert, Badge, Button, Card, Input, NavLink, Stack

<Card title="Conta">
    <Stack>
        <Input name="email" label="E-mail" type="email" error={erro} required />
        <div className="flex items-center gap-3">
            <Button type="submit">Salvar</Button>
            <Button variant="ghost">Cancelar</Button>
            <Badge variant="success">ativo</Badge>
        </div>
    </Stack>
</Card>
<NavLink href="/sobre" current={req.path == "/sobre"}>Sobre</NavLink>
```

`Button` (variant `primary`/`secondary`/`ghost`/`danger`/`outline`, size
`sm`/`md`/`lg`, `disabled`, `hxGet`/`hxPost`/`hxTarget`/`hxSwap`),
`ButtonLink`, `Input`, `Textarea`, `Select`, `Badge`, `Alert`
(`info`/`success`/`warning`/`danger`), `Card`, `Container`, `Stack`, `Row`,
`Divider`, `Spinner` e `NavLink` (com `aria-current="page"` quando ativo).
As classes deles entram no bundle automaticamente.

## Imagens otimizadas

`jabux/image` é o `next/image` do JabuX, usando o `jabu/image` da Jabu 1.14 —
sem JavaScript e sem serviço externo. No build, cada imagem raster de
`public/` (PNG/JPG) ganha variantes menores em `public/_jabux/img/`
(redimensionadas com Lanczos, orientação EXIF corrigida, sem EXIF/GPS nas
variantes); o componente monta o `srcset` sozinho:

```jabux
import "jabux/image": Image

<Image src="/fotos/praia.jpg" alt="Praia ao entardecer" largura={1600} altura={900} />
<Image src="/hero.png" alt="Capa" largura={800} altura={400} prioridade />
<Image src="/divisor.png" alt="" decorativa />
```

- `alt` é obrigatório; imagem decorativa usa `alt="" decorativa`.
- `largura`/`altura` viram `width`/`height` (sem salto de layout) e liberam o
  `srcset` com as variantes menores que a original, mais a original.
- Sem `prioridade`, a imagem carrega com `loading="lazy"`; com, `eager` +
  `fetchpriority="high"` (hero/LCP). Sempre `decoding="async"`.
- SVG e imagem externa não ganham variantes: saem como `<img>` simples.
- Config: `imagens: "off"` desliga a geração; `larguras: "320,640,960,1280"`
  define os tamanhos gerados. Funções puras `variante`, `srcset` e
  `sizes_padrao` também são públicas, para montar na mão.

## Middleware, limite e CORS

Com páginas por arquivo, o servidor gerado já aplica o middleware do
`jabu/http` conforme o `jabux.config.jabu` — na ordem: registro, limite,
CORS, headers de segurança, rotas, `public/`, 404.

```jabu
pub fn config(): Config {
    return Config {
        seguranca: "on",     // headers de segurança em toda resposta (padrão)
        registro: "off",     // "on": loga método + caminho + IP de cada pedido
        limite: "120/60",    // até 120 pedidos por 60s por IP (429 depois); "off" desliga
        cors: "https://meusite.com",  // origens que podem chamar a API; "*" libera geral
        htmx: "cdn",         // "cdn" | "local" (/htmx.js) | "off" | URL/caminho
    }
}
```

Os headers padrão: `X-Content-Type-Options: nosniff`,
`Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy: camera=(), microphone=(), geolocation=()` e
`X-Frame-Options: DENY`. Em rotas manuais, as mesmas peças estão em
`jabux/middleware`: `http.after(seguranca())`, `http.before(registro())`,
`headers_seguranca("sem-frame")` (sem o `X-Frame-Options`, para widget
embutível), `aplicar_seguranca(res)` e `linha_registro(req)`. Limite e CORS
em rotas manuais são o `http.limit`/`http.allow_from` da própria Jabu, direto
na lista de rotas.

## Head e metadados

```jabux
import "jabux/head": Head

<html lang="pt-BR">
    <head>
        <Head title={titulo} description={descricao} image="/og.png" url="https://meusite.com/">
            <link rel="icon" href="/favicon.svg" />
        </Head>
    </head>
    <body>...</body>
</html>
```

O `<Head>` gera charset, viewport, `<title>`, description, Open Graph,
Twitter card, canonical, o link de `/jabux.css` e o script do HTMX. Filhos
extras entram no fim. `<Styles />` é só o link do CSS, `meta_tags(...)` só as
meta tags e `<Document title="...">...</Document>` o documento inteiro.

## HTMX

O `<Head>` (e o `page` do módulo `html`) já inclui o script do HTMX. A origem
é configurável: `htmx: "cdn"` (padrão), `"local"` (você coloca o arquivo em
`public/htmx.js` e nada vem de fora), `"off"` (nenhum script) ou um
caminho/URL seu — no config do projeto e/ou na prop `<Head htmx="local">`.
É o único JavaScript referenciado pelo framework, e ele é opcional: o pacote
em si é só Jabu e JabuX. Um
contador completo:

```jabux
// pages/index.jabux
pub fn page(req: Request): Response {
    return <Layout titulo="Contador">
        <div id="contador">
            <p>Valor: 0</p>
            <button hx-get="/contador?valor=1" hx-target="#contador" hx-swap="outerHTML">
                Aumentar
            </button>
        </div>
    </Layout>
}

// pages/contador.jabux — só o fragmento que muda
pub fn page(req: Request): Response {
    let valor = query_int(req, "valor", 0)
    return <div id="contador">
        <p>Valor: {valor}</p>
        <button hx-get={"/contador?valor={valor + 1}"} hx-target="#contador" hx-swap="outerHTML">
            Aumentar
        </button>
    </div>
}
```

## Estado no servidor

Não há hooks de cliente: o estado vive no servidor e viaja na requisição.
`jabux/state` guarda valores num cookie assinado com HMAC (legível, mas não
adulterável) ou lê da query string:

```jabux
import "jabux/state": state_int, set_state, query_int

pub fn page(req: Request): Response {
    let visitas = state_int(req, "visitas", 0) + 1
    let resposta = <p>Visita nº {visitas}</p>
    return set_state(resposta, "visitas", "{visitas}")
}
```

O segredo vem da variável `JABUX_SECRET`. Sem ela, o JabuX usa um segredo de
desenvolvimento conhecido — **defina `JABUX_SECRET` em produção**. A Jabu
permite um `Set-Cookie` por resposta, então um estado por resposta.

### Sessões

Sobre o estado assinado há sessão pronta: um id aleatório com prazo de
validade, assinado com HMAC. O servidor não guarda nada — o id é a chave para
você guardar os dados onde quiser.

```jabux
import "jabux/state": session_id, start_session, end_session

pub fn page(req: Request): Response {
    let id = session_id(req)          // "" se não houver, expirou ou adulterou
    let resposta = <p>Sessão: {id}</p>
    return start_session(req, resposta)        // mantém a válida ou cria (7 dias)
    // logout: return end_session(resposta)
}
```

Trocar o `JABUX_SECRET` invalida as sessões antigas — rotação de segredo é
logout geral, de propósito.

## Formulários, CSRF e cookies

```jabux
import "jabux/forms": field, csrf_field, csrf_ok, required, email_error, first_error
import "jabux/ui": Button, Input, Stack

pub fn page(req: Request): Response {
    return <form method="post" action="/contato">
        {raw(csrf_field(req))}
        <Stack>
            <Input name="nome" label="Seu nome" required />
            <Input name="email" label="E-mail" type="email" required />
            <Button type="submit">Enviar</Button>
        </Stack>
    </form>
}

pub fn post(req: Request): Response {
    if !csrf_ok(req) {
        return <p>O formulário expirou. Tente de novo.</p>
    }
    let nome = field(req, "nome")
    let email = field(req, "email")
    let erro = first_error([
        required(nome, "Informe seu nome."),
        email_error(email, "Esse e-mail não parece válido."),
    ])
    if erro != "" {
        return <p>{erro}</p>
    }
    return <p>Valeu, {nome}!</p>
}
```

O token CSRF é um HMAC do `JABUX_SECRET` (stateless, sem sessão). Validadores
devolvem a mensagem de erro ou `""`: `required`, `is_email`, `email_error`,
`min_length`, `max_length` e `first_error`. Para cookies comuns, `cookie(req, "nome")`
lê e `set_cookie(resposta, "nome", "valor")` grava (HttpOnly, SameSite=Lax;
com `JABUX_COOKIE_SECURE=on` no ambiente, ganha `Secure` para produção atrás
de HTTPS). `set_cookie_max_age` define prazo e `clear_cookie` apaga.

## Rotas de API JSON

Arquivos em `pages/api/` exportam os métodos HTTP (sem `page`) e respondem JSON:

```jabux
// pages/api/tarefas.jabux
import jabu/http: Request, Response
import jabu/json
import "jabux/api": json_ok, json_created, json_error

pub fn get(req: Request): Response {
    return json_ok("\{\"tarefas\": []\}")
}

pub fn post(req: Request): Response {
    let dados = json.parse(req.body) catch e {
        return json_error(400, "mande um JSON válido: {e}")
    }
    let titulo = json.text(dados, "titulo") ?? ""
    if titulo.trim() == "" {
        return json_error(422, "campo 'titulo' é obrigatório")
    }
    var corpo = json.object()
    corpo = json.set(corpo, "titulo", json.str(titulo.trim()))
    return json_created(json.encode(corpo))
}
```

`json_error(status, mensagem)` responde `{"erro": "mensagem"}`. Para montar e
ler JSON, use a `jabu/json` direto.

## Configuração e ambiente

`jabux.config.jabu`:

```jabu
import "jabux/config": Config

pub fn config(): Config {
    return Config {
        pages: "pages",
        components: "components",
        public: "public",
        css: "on",
        tailwind: "on",
        colors: "brand:#7a3ce0,accent:#ff8a3d",
        htmx: "cdn",          // "cdn" | "local" | "off" | caminho/URL
        seguranca: "on",      // headers de segurança
        registro: "off",      // log método + caminho + IP
        limite: "off",        // ou "120/60" pedidos/segundos por IP
        cors: "off",          // ou "*" ou "https://meusite.com"
        imagens: "on",        // variantes de imagem no build
        larguras: "320,640,960,1280",
    }
}
```

Os valores precisam ser strings literais. Caminhos são relativos, sem sair do
projeto. `css: "off"` desliga o CSS co-localizado, `tailwind: "off"` desliga
as utilidades (os dois desligados = nenhum `jabux.css` é gerado). Valores
inválidos são erro de build nomeando o campo. O CLI lê o arquivo sem
executá-lo.

O runtime `jabu/env` carrega `.env` e `.env.local`. Variáveis do processo têm precedência:

```sh
# .env
PORT=3000
JABUX_SECRET=um-segredo-longo-e-aleatorio
```

## API

| Módulo | Função | Descrição |
|---|---|---|
| `jabux` | `escape_html(value)`, `escape_attr(value)` | Escapam texto e atributos |
| | `safe_url(url)` | Troca URLs perigosas por `#` |
| | `raw(value)` | Marca HTML como confiável |
| | `cx([classes])` | Junta classes ignorando as vazias |
| | `class_if(cond, name)`, `classes(a, b)` | Classes condicionais |
| | `join(parts)` | Junta uma lista de trechos |
| | `Html`, `texto_html`, `html_confiavel`, `raw_html`, `juntar_html`, `render_html` | HTML tipado, sem re-escape |
| `jabux/image` | `<Image src alt largura altura prioridade decorativa>` | Imagem otimizada com srcset |
| | `variante`, `srcset`, `sizes_padrao` | Peças puras do srcset |
| `jabux/middleware` | `seguranca()`, `registro()` | Closures p/ `http.after`/`http.before` |
| | `headers_seguranca`, `aplicar_seguranca`, `linha_registro` | Peças puras |
| `jabux/ui` | `<Button>`, `<ButtonLink>` | Botões com variant/size/disabled/hx* |
| | `<Input>`, `<Textarea>`, `<Select>` | Campos com label, erro e required |
| | `<Badge>`, `<Alert>`, `<Card>` | Rótulo, aviso e cartão |
| | `<Container>`, `<Stack>`, `<Row>`, `<Divider>`, `<Spinner>` | Layout |
| | `<NavLink href current>` | Link de navegação com estado ativo |
| `jabux/head` | `<Head title description image url>` | Metadados + OG + CSS + HTMX |
| | `<Styles />`, `meta_tags(...)`, `<Document>` | Peças do head/documento |
| `jabux/state` | `state_str`, `state_int`, `set_state` | Estado em cookie assinado |
| | `session_id`, `start_session`, `end_session` | Sessão assinada com expiração |
| | `query_str`, `query_int` | Estado na query string |
| `jabux/forms` | `parse_form(body)`, `field(req, name)` | Lê o formulário |
| | `csrf_token`, `csrf_field`, `csrf_ok` | Proteção CSRF |
| | `required`, `is_email`, `min_length`, ... | Validação |
| | `cookie`, `set_cookie`, `set_cookie_max_age`, `clear_cookie` | Cookies (Secure via ambiente) |
| `jabux/api` | `json_ok`, `json_created`, `json_error` | Respostas JSON |
| `jabux/tailwind` | `generate_css(classes, colors)` | Motor de utilidades |
| | `utility_css`, `extract_classes`, `expand_apply`, `preflight` | Peças do motor |
| `jabux/html` | `page(title, content)` / `<Page title>` | Documento com CSS padrão e HTMX |
| | `<Card titulo>`, `<Heading>`, `<Paragraph>`, `<Link>`, `<InputField>`, `<FormPost>` | Componentes clássicos |
| | `base_css()` | CSS padrão, com modo escuro |
| `jabux/htmx` | `htmx_script(origem)` | Script do HTMX: cdn/local/off/URL |
| | `hx_get_button`, `hx_post_button`, `hx_link` (+ versões `<Hx...>`) | Atalhos HTMX |
| `jabux/config` | `Config { pages, components, public, css, tailwind, colors, htmx, seguranca, registro, limite, cors, imagens, larguras }` | Configuração do projeto |

## Segurança

- Texto e atributos dinâmicos são escapados.
- `href`, `src`, `action` e `hx-*` dinâmicos aceitam só URL relativa, `http`, `https`, `mailto` e `tel`.
- `raw()` não escapa nada.
- Formulários têm CSRF (`csrf_field` + `csrf_ok`) e o estado é assinado com
  HMAC — os dois dependem do `JABUX_SECRET`: defina um segredo forte em produção.
- Cookies saem com `HttpOnly` e `SameSite=Lax`; em produção atrás de HTTPS,
  defina `JABUX_COOKIE_SECURE=on` para ganharem `Secure`. Assinado não é
  criptografado: trate o valor como legível.
- Headers de segurança vêm ligados (`seguranca: "on"`); limite de pedidos por
  IP e CORS são opt-in no config (`limite`, `cors`) — ligue o limite em APIs
  públicas e libere CORS só para as origens que você conhece.
- Atributo de evento (`onclick` etc.) nem compila: sem JavaScript no pacote,
  sem handler inline para injetar.

## Limitações

- Não é React no navegador: sem hooks de cliente, sem `style` objeto, sem
  spread de props. Estado é do servidor; interatividade é HTMX.
- Classes Tailwind montadas por concatenação não são detectadas pelo scanner;
  `@apply` não aceita variantes (`hover:` etc.).
- O servidor atende uma requisição por vez.
- Um `panic` (conta que estoura, índice fora da lista) derruba o servidor. Valide a entrada e use um supervisor que reinicie o processo.
- Não há recarga automática: mudou um arquivo, rode `jabu dev` de novo.
- Um único `Set-Cookie` por resposta.
- A Jabu não tem API de código de saída: um build que falha imprime o erro,
  mas o processo termina com sucesso. Confira a saída do build antes de
  subir o servidor (o `jabu run testar` compensa com `jabu check` no
  código gerado).

Os próximos passos estão no roadmap em [`docs/roadmap.md`](docs/roadmap.md).

## Problemas comuns

| Problema | Solução |
|---|---|
| `jabu_modules/jabux/...` não existe | Rode `jabu install`. No clone do repositório, use `bin/jabux.jabu` |
| Classe do Tailwind não gerou CSS | A classe precisa aparecer como literal inteiro num fonte; concatenação (`"bg-" + cor`) não é detectada. Rode o build de novo |
| `/jabux.css` 404 | Rode o build (`jabu dev`/`jabu run gerar`); confira `css`/`tailwind` e `public` no `jabux.config.jabu` |
| `<Button>` está sem a prop | Prop sem valor padrão é obrigatória; confira a assinatura do componente |
| CSRF sempre falha | O formulário precisa de `{raw(csrf_field(req))}` e o POST de `csrf_ok(req)`; o `JABUX_SECRET` precisa ser o mesmo entre GET e POST |
| `str has no ...` ou erro em `http.static` | Sua Jabu é antiga: rode `jabu update` (o JabuX 0.5 pede a 1.14) |
| `a pasta ... não está vazia` | O `new` só cria em pasta nova ou vazia |
| `não misture pages/ com main.jabux` | Escolha um dos dois modos de rota |
| `arquivo não é mais aceito: ...` | Renomeie o arquivo nomeado para `.jabux`; a sintaxe estilo React continua a mesma |
| Porta 8080 ocupada | Defina `PORT` (ou troque o número em `serve`, nas rotas manuais) |
| Windows bloqueia o programa | É o Controle Inteligente de Aplicativos. Veja o [README da Jabu](https://github.com/jabulang/jabu#instalação) |

## Contribuindo

```text
src/compiler/   parser, AST e gerador (.jabux)
src/cli/        configuração, páginas, componentes, CSS e imagens
src/cli.jabu    comandos new e build
templates/site/ o projeto do jabu init jabux:site e do new
bin/jabux.jabu  entrada da CLI
*.jabu (raiz)   módulos públicos (jabux, ui, head, state, forms, api, tailwind, image, middleware, html, htmx, config)
examples/       aplicações de demonstração (incl. examples/tarefas)
tests/          testes e arquivos de referência
jabux.py        espelho de manutenção em Python (mesma sintaxe e mesmo Tailwind)
```

Antes de abrir um pull request, rode tudo de uma vez:

```sh
jabu run testar
```

Isso roda, em sequência: `jabu fmt --check` (formatação dos `.jabu`),
`jabu test tests/modulos_test.jabu` (testes nativos), a suíte Python de
manutenção, `jabu check bin/jabux.jabu`, o build da raiz e o `jabu check`
dos exemplos gerados. Para formatar:
`jabu fmt`. O mesmo comando roda no CI (`.github/workflows/testes.yml`).
Python é só para quem mantém o projeto; quem usa o JabuX precisa só da Jabu.

## Licença

[MIT](LICENSE) © 0xviny
