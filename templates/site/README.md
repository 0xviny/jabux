# Meu site

Feito com [Jabu](https://jabu.vinipires.dev) e JabuX 0.5: componentes `.jabux`
no estilo React, Tailwind embutido (sem Node), CSS co-localizado e HTMX,
tudo renderizado no servidor.

```sh
jabu dev
```

Abre em <http://localhost:8080>. Depois de mudar um arquivo, pare com Ctrl+C e rode `jabu dev` de novo.

- `pages/`: cada arquivo vira uma rota (`pages/index.jabux` é `/`, `pages/sobre.jabux` é `/sobre`); `pages/api/` é rota de API JSON
- `components/`: componentes como `Layout.jabux` e `Hero.jabux`, importados automaticamente
- `styles/globals.css`: seu CSS (com `@apply`); o build junta com o Tailwind em `public/jabux.css`
- `public/`: imagens e outros arquivos, servidos do jeito que estão; fotos
  PNG/JPG ganham variantes otimizadas em `public/_jabux/img/` no build —
  use `<Image>` de `jabux/image` para o `srcset` sair sozinho
- `jabux.config.jabu`: cores, origem do HTMX, headers de segurança, limite
  de pedidos, CORS e tamanhos de imagem
- `tests/`: testes nativos — rode `jabu test`
- `pages/404.jabux`: a página de quando nada serve
- `.env.example`: copie para `.env` e troque o `JABUX_SECRET`

Pra produção: `jabu run gerar` e depois `jabu start`.
