# Changelog

## 0.5.0

O JabuX vira um framework estilo React/Next sobre SSR + HTMX: a experiência
de desenvolvimento do React (componentes `.tsx`, Tailwind, UI pronta, Head,
estado, formulários protegidos, API JSON), sem React rodando no navegador —
a Jabu compila para nativo e o HTML sai pronto do servidor. Retrocompatível
com a 0.4.0: projetos existentes continuam compilando. Pede a Jabu 1.14 ou
mais nova (image, middleware HTTP, testes nativos, `match`, closures e tipos
literais). Nada de JavaScript no pacote: só Jabu e JabuX.

### Novo
- Arquivos `.tsx` de primeira classe em `pages/`, `components/`, imports e
  build, convivendo com `.jabux` no mesmo projeto.
- Sintaxe React nos templates: `className` → `class`, `htmlFor` → `for`,
  `key=` aceito e não renderizado, prop booleana curta (`<Button disabled />`),
  comentário JSX `{/* ... */}`, atributo booleano condicional
  (`disabled={expr}` só entra se for verdade) e props com valor padrão
  (`variant: str = "primary"`; prop sem padrão continua obrigatória).
- Tailwind embutido, sem Node: motor de utilitários próprio que varre os
  literais de classe dos fontes e gera `public/jabux.css` só com o usado —
  layout flex/grid, espaçamento, tamanhos e frações, tipografia, paleta de
  cores com opacidade (`bg-black/50`), bordas/raios/sombras, gradientes,
  variantes `hover:`/`focus:`/`dark:`/responsivo `sm:`–`2xl:`/`group-hover:`,
  valores arbitrários (`w-[320px]`, `bg-[#171226]`), preflight enxuto e
  cores customizadas pelo `jabux.config.jabu` (`colors`, `tailwind`, `css`).
- CSS co-localizado: qualquer `.css` do projeto fora de `public/` (como
  `styles/globals.css` ou `components/Card.css`) entra no bundle, em ordem
  alfabética, antes das utilidades, com `@apply` expandido.
- `jabux/ui`: componentes prontos com props padrão — `Button`, `ButtonLink`,
  `Input`, `Textarea`, `Select`, `Badge`, `Alert`, `Card`, `Container`,
  `Stack`, `Row`, `Divider`, `Spinner` e `NavLink` com estado ativo
  (`aria-current="page"`).
- `jabux/head`: `<Head title description image url>` com metadados, Open
  Graph, Twitter card, link do CSS e script do HTMX; `<Styles />`,
  `meta_tags(...)` e `<Document>`.
- `jabux/state`: estado no servidor honesto — cookie assinado com HMAC
  (`state_str`, `state_int`, `set_state`) ou query string (`query_int`),
  com o segredo vindo de `JABUX_SECRET`.
- Formulários protegidos: `csrf_token`, `csrf_field` e `csrf_ok` em
  `jabux/forms`, mais validação (`required`, `is_email`, `email_error`,
  `min_length`, `max_length`, `first_error`).
- Rotas de API JSON: arquivos em `pages/api/` exportam
  `get`/`post`/`put`/`patch`/`delete` (sem `page`); atalhos em `jabux/api`
  (`json_ok`, `json_created`, `json_error`).
- `cx([...])` no núcleo, para juntar classes ignorando as vazias.
- `jabux/tailwind` público: `generate_css`, `utility_css`,
  `extract_classes`, `expand_apply` e `preflight`.
- Template novo refeito: `Layout.tsx` + `Hero.tsx`, `pages/index.tsx`,
  contato com CSRF e validação, `styles/globals.css` com `@apply`, cores da
  marca no config e `.env.example`.
- Exemplo novo em `examples/tarefas/`: `.tsx` + Tailwind + UI + estado +
  CSRF + API JSON.
- `jabux/image`: componente `<Image>` estilo `next/image` sobre o
  `jabu/image` — variantes responsivas geradas no build em
  `public/_jabux/img/` (Lanczos, orientação EXIF corrigida, sem EXIF/GPS),
  `srcset`/`sizes` automáticos, `width`/`height` anti-CLS, lazy/eager com
  `prioridade` e `alt` obrigatório (`decorativa` para imagem decorativa).
- Middleware de verdade no servidor gerado: headers de segurança ligados por
  padrão, registro de pedidos, limite por IP (`limite: "120/60"`, 429) e CORS
  (`cors`) configuráveis no `jabux.config.jabu`; peças públicas em
  `jabux/middleware` para rotas manuais.
- Origem do HTMX configurável (`htmx: "cdn" | "local" | "off" | URL`): dá
  para servir o `htmx.js` do próprio `public/` ou não referenciar script
  nenhum. É o único JavaScript citado pelo framework, e é opcional.
- Tipo `Html` no núcleo (ideia do PR jabu/web): `children: Html` e props
  `Html` nunca são re-escapados; `texto_html`, `html_confiavel`, `raw_html`,
  `juntar_html` e `render_html` montam HTML tipado. `children: str` segue igual.
- Props opcionais (`apelido: str?` pode faltar, chega `none`) e
  `{if let x = expr}`/`{:else if let ...}` nos templates.
- Atributo de evento (`onclick`, `onClick`...) é erro de compilação nos dois
  compiladores: interatividade é HTMX ou formulário, sem handler inline.
- Sessões sobre o estado assinado: `session_id`, `start_session` (id
  aleatório + expiração, assinado com HMAC) e `end_session`; cookies ganham
  `Secure` com `JABUX_COOKIE_SECURE=on`, mais `set_cookie_max_age`/`clear_cookie`.
- Props de UI com tipos literais da Jabu (`variant: "primary" | "ghost" | ...`,
  `size`, `type`): valor fora da lista não compila. Atenção: passar uma
  variável `str` genérica para essas props também deixa de compilar — use o
  literal ou tipe a variável com os mesmos valores fixos.
- Testes nativos da Jabu (`tests/modulos_test.jabu`, `jabu test`), código
  formatado com `jabu fmt` e um comando único para validar tudo:
  `jabu run testar` (fmt --check + jabu test + suíte Python + check + build),
  o mesmo que roda no CI.

### Mudado
- O template não usa mais `public/estilo.css`: o CSS vai para
  `styles/globals.css` e o build gera `public/jabux.css`.
- O compilador Python (manutenção) ganhou a mesma sintaxe, o mesmo motor de
  Tailwind e a conversão de template para `Response` do compilador nativo.

## 0.4.0

Pede a Jabu 1.11 ou mais nova.

### Novo
- `jabu init jabux:site meu-site` cria um projeto pronto (layout, três páginas, 404, CSS e favicon) e instala tudo. O `jabux new` cria o mesmo projeto.
- Projetos novos vêm com os scripts `jabu dev` (compila e sobe), `jabu run gerar` e `jabu start`.
- `public/` é servido sozinho, imagens inclusive: `public/logo.png` é `/logo.png`.
- `pages/404.jabux`: a página de quando nada serve, com o status 404 sozinho.
- Rota pega-tudo: `pages/docs/[...pagina].jabux` atende `/docs/guias/api`.
- Uma página pode exportar `post`, `put`, `patch` e `delete` além do `page`, pra formulário na mesma página.
- Foto do pacote no marketplace da Jabu.
- CLI de `new` e `build` escrita em Jabu, sem Python no fluxo de uso.
- Módulos públicos do pacote na raiz, conforme a convenção de imports do Jabu.
- Projetos com `jabux.config.jabu`, rotas GET em `pages/` e componentes
  PascalCase com import automático.
- Handlers que retornam templates como `Response` convertem o resultado para
  `html(200, ...)` sem chamada manual.

### Corrigido
- Pastas chamadas `docs`, `tests`, `registry` ou `templates` dentro de `pages/` eram ignoradas no build. Agora só contam na raiz do projeto.
- O `build` com caminho absoluto (`/home/ana/site`) falhava ao criar as pastas de `build/`.
- A versão do `jabu.json` estava 0.1.0.
- Componentes com nomes como `Link` não são mais confundidos com elementos HTML vazios pelo compilador nativo.
- O `serve` legado recusa portas ocupadas em vez de anunciar um servidor que não pode aceitar conexões.

## 0.3.0

### Mudanças que quebram a 0.2
- `html.jabu` e `htmx.jabu` foram para a raiz: `import "jabux/html"` agora funciona com o pacote instalado.
- `jabu_htmx.jabu` foi removido.
- A saída espelha o projeto em `build/` (`examples/a.jabux` vira `build/examples/a.jabu`).

### Novo
- `jabux new`, projetos com vários arquivos, `build .`, `watch .`, `serve .`
- `jabux/forms`: `parse_form`, `field`, `cookie`, `set_cookie`
- `safe_url`, aplicado automaticamente em `href`, `src`, `action` e `hx-*` dinâmicos

### Corrigido
- O compilador não achava componentes de pacotes instalados.
- `children={valor}` entrava no HTML sem escape (XSS).
- `{raw(a) + raw(b)}` gerava código quebrado.
- Chaves dentro de `<script>` e `<style>` eram tratadas como expressão.
- No Linux e no macOS, o `serve` deixava o servidor antigo no ar ao recarregar.
