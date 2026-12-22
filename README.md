# JabuX

**JabuX** é um framework para construir sites com a [Jabu](https://jabu.vinipires.dev)
no servidor. Ele adiciona uma camada de templates `.jabux` por cima da Jabu —
no espírito do React, mas renderizando HTML no servidor e deixando a
interatividade por conta do [HTMX](https://htmx.org/).

```jabu
import jabu/http: Request, Response

pub fn page(req: Request): Response {
    let nome = req.query.get("nome") ?? "mundo"
    return <html><body><h1>Olá, {nome}!</h1></body></html>
}
```

O retorno do template é convertido automaticamente em `html(200, ...)` quando
a função retorna `Response`. O template vira Jabu puro: acumuladores
`var __jx0: [str] = []`, `p.add(...)` e `p.join("")`, com `if` e `for` de
verdade. Texto dinâmico é escapado automaticamente.

## Começar um site

Precisa da [Jabu](https://jabu.vinipires.dev) 1.6 ou mais recente. O uso do
JabuX não exige Python nem outra linguagem instalada.

### Usar este checkout

Na raiz deste repositório, os exemplos já estão disponíveis. Não use o caminho
`jabu_modules/jabux/...` aqui: ele só existe depois de instalar o pacote em
outro projeto.

```text
jabu run bin/jabux.jabu build .
jabu run build/examples/index.jabu
```

Abra <http://localhost:8080>. Se essa porta já estiver ocupada, defina `PORT`
para uma porta livre antes de iniciar a aplicação.

### Criar um projeto com o pacote instalado

Depois que JabuX estiver publicado na registry, em uma pasta de projeto vazia:

```text
jabu init
jabu install jabux
jabu run jabu_modules/jabux/bin/jabux.jabu new ../meu_site
cd ../meu_site
jabu install
jabu run jabu_modules/jabux/bin/jabux.jabu build .
jabu run build/main.jabu
```

O projeto criado tem:

```
jabu.json                 dependências e entrada compilada
jabux.config.jabu         pastas do projeto
pages/index.jabux         rota /
components/Welcome.jabux  componente autoload
public/                   reservado para assets estáticos
.env.example              exemplo de variáveis locais
build/                    Jabu gerado (não edite)
```

Edite `pages/index.jabux` e rode o build novamente. Para iniciar:

```text
jabu run jabu_modules/jabux/bin/jabux.jabu build .
jabu run build/main.jabu
```

O comando nativo `build` compila todos os `.jabux` do projeto e espelha os
módulos `.jabu` necessários em `build/`. `pages/index.jabux` mapeia para `/`,
`pages/about.jabux` para `/about` e `pages/users/[id].jabux` para
`/users/:id`. Cada página exporta `pub fn page(req: Request): Response`.
Páginas são rotas GET; segmentos `[id]` são suportados, mas catch-all
`[...slug]` ainda não. Rotas estáticas têm precedência sobre dinâmicas.

Um projeto usa páginas por arquivo ou uma entrada manual `main.jabux`, não as
duas ao mesmo tempo. Para gerar o executável de produção: `jabu build
build/main.jabu`.

### Configuração, componentes e ambiente

`jabux.config.jabu` exporta `config(): Config`. Os caminhos configuráveis são
relativos à raiz do projeto e precisam ser strings literais:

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

O CLI lê os valores da configuração sem executar código Jabu; caminhos
calculados ou que saem da raiz são rejeitados. Arquivos em `components/` com
nome PascalCase são importados automaticamente quando usados como tags; o
módulo deve exportar uma função pública com o mesmo nome:

```jabu
pub fn Welcome(nome: str): str {
    return <h1>Olá, {nome}!</h1>
}
```

O runtime `jabu/env` carrega `.env` e `.env.local`; use `env.get("PORT")` para
ler variáveis. Variáveis definidas no processo têm precedência. O `.gitignore`
gerado mantém `.env.example` e ignora os arquivos de ambiente locais.
`public` fica preparado na configuração e no scaffold; o servidor ainda não
publica assets estáticos automaticamente.

## Estrutura do pacote

```text
jabux.jabu, config.jabu, html.jabu, forms.jabu, htmx.jabu  módulos públicos
src/compiler/                                  parser, AST e gerador
src/cli/                                       config, páginas e autoload
src/cli.jabu                                   comandos nativos new/build
bin/jabux.jabu                                 entrada para executar a CLI
examples/                                      aplicações de demonstração
tests/                                         testes e arquivos de referência
```

Os módulos públicos ficam na raiz porque o Jabu resolve `import jabux/html`
como `jabu_modules/jabux/html.jabu`; o compilador e a CLI ficam organizados
separadamente em `src/`.

## A sintaxe dos templates

### Texto e expressões

```jabu
let conteudo = <p>Olá, {nome}! Você tem {idade} anos.</p>
```

Tudo que está entre `{...}` é uma expressão Jabu e é **escapada** antes de
entrar no HTML. Para escrever chaves literais, use entidades HTML:
`&#123;` e `&#125;`.

### Atributos

```jabu
let link = <a title={nome} href="/sobre">Sobre</a>
let classe = <div class={"card " + class_if(ativo, "ativo")}>
```

Atributo entre aspas é texto fixo; entre `{...}` é expressão (também escapada).
Atributo sem valor vira `atributo` puro (`<input disabled>`).

### Componentes

Um componente é uma função Jabu cujo nome começa com maiúscula. Os atributos
têm que bater com os parâmetros:

```jabu
fn Card(titulo: str, children: str): str {
    return <section class="card">
        <h2>{titulo}</h2>
        <div>{raw(children)}</div>
    </section>
}

fn home(...) {
    let conteudo = <Card titulo="Notas">
        <p>Este parágrafo é filho do Card.</p>
    </Card>
}
```

Regras:

- **props** (atributos) são escapadas pelo componente — passe o valor cru;
- **filhos** (o conteúdo de dentro) entram no parâmetro `children: str` e já
  são HTML pronto, feito por templates — por isso usamos `raw(children)`;
- componente sem o parâmetro `children` não aceita filhos;
- faltando prop, sobrando prop ou componente sem `fn` correspondente, o
  compilador aponta o erro com linha e coluna.

Componentes importados também valem como tag: o compilador lê a assinatura do
módulo importado.

### Fragmentos

```jabu
let bloco = <>
    <p>Dois parágrafos</p>
    <p>sem elemento pai.</p>
</>
```

### Condicionais e loops

```jabu
let lista = <main>
    {if visitante}
        <p>Bem-vindo!</p>
    {:else if convidado}
        <p>Passe adiante.</p>
    {:else}
        <p>Olá!</p>
    {/if}

    <ul>
        {for item in itens}
            <li>{item}</li>
        {/for}
        {for i, item in itens}
            <li>{i}: {item}</li>
        {/for}
    </ul>
</main>
```

Esses blocos só funcionam quando o template é a frase inteira
(`return <...>` ou `let x = <...>`), porque aí o gerador consegue escrever
`if`/`for` Jabu. Em posição de argumento (`f(<...>)`) o template é uma
expressão e `{if}`/`{for}` são recusados com uma mensagem explicando isso.

### HTML confiável: `raw()`

```jabu
let bloco = <div>{raw(hx_get_button("Aumentar", "/valor", "#valor"))}</div>
```

`{raw(expr)}` coloca o valor sem escapar — use só para HTML que veio de
componentes ou helpers do framework. O resto escapa.

### Imports e o escape automático

```jabu
import "../jabux": class_if
import "../jabux/html": Page, Card, Heading, Paragraph, Link, InputField, FormPost
import "../jabux/htmx": hx_get_button
```

Se o template usar valor dinâmico e você não tiver importado `escape_html`,
o compilador injeta o import sozinho (`import "../jabux": escape_html`, com o
caminho relativo calculado a partir do arquivo gerado). Um alias
(`import "../jabux" as jx`) ou um nome renomeado
(`import "../jabux": escape_html as esc`) é aproveitado como está.

## O que o framework traz

| Import | O que tem |
|---|---|
| `jabux` | `escape_html`, `escape_attr`, `safe_url`, `raw`, `join`, `class_if`, `classes` |
| `jabux/html` | `page`/`Page`, `Card`, `Heading`, `Paragraph`, `Link`, `InputField`, `FormPost`, `base_css` |
| `jabux/htmx` | `htmx_script`, `hx_get_button`, `hx_post_button`, `hx_link` e versões `Hx*` |
| `jabux/forms` | `parse_form`, `field`, `cookie`, `set_cookie` |

Dentro de um componente, `{children}` já entra como HTML. `children={valor}` é escapado.

## Segurança

- Texto e atributos dinâmicos são escapados.
- `href`, `src`, `action` e `hx-*` dinâmicos só aceitam URL relativa, `http`, `https`, `mailto` e `tel`.
- `{raw(...)}` não escapa nada: nunca use com texto vindo do usuário.
- Ainda não há proteção CSRF. Os cookies saem com `SameSite=Lax`, mas sem `Secure`.

## Mais

- [O que falta para ser o "React da Jabu"](docs/roadmap.md)
- [Como publicar](docs/publicar.md)

Licença MIT.
