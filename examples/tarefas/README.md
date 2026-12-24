# Exemplo: tarefas

App pequeno do JabuX 0.5: página `.jabux` com Tailwind, componente com prop
padrão e booleana curta, UI pronta (`jabux/ui`), Head/metadados, estado em
cookie assinado (`jabux/state`), formulário com CSRF e rota de API JSON em
`pages/api/tarefas.jabux`.

```sh
cp -r examples/tarefas meu-app
cd meu-app
jabu install
jabu dev
```

No clone do repositório, sem instalar: `jabu run ../../bin/jabux.jabu build .`
com um `jabu_modules/jabux` apontando para a raiz do repo.
