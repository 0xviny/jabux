# Meu site

Feito com [Jabu](https://jabu.vinipires.dev) e JabuX.

```sh
jabu dev
```

Abre em <http://localhost:8080>. Depois de mudar um arquivo, pare com Ctrl+C e rode `jabu dev` de novo.

- `pages/`: cada arquivo vira uma rota (`pages/sobre.jabux` é `/sobre`)
- `components/`: componentes como o `Layout`
- `public/`: imagens, CSS e outros arquivos, servidos do jeito que estão
- `pages/404.jabux`: a página de quando nada serve

Pra produção: `jabu run gerar` e depois `jabu start`.
