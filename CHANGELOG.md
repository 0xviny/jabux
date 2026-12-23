# Changelog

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
