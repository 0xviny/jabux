# Changelog

## Não lançado

### Novo
- CLI de `new` e `build` escrita em Jabu, sem Python no fluxo de uso.
- Módulos públicos do pacote na raiz, conforme a convenção de imports do Jabu.
- Projetos com `jabux.config.jabu`, rotas GET em `pages/` e componentes
  PascalCase com import automático.
- Handlers que retornam templates como `Response` convertem o resultado para
  `html(200, ...)` sem chamada manual.

### Corrigido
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
