import contextlib
import io
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from jabux import (
    JabuxError,
    _auto_module_path,
    _find_jabu,
    compile_source,
    main,
)

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
JABU = _find_jabu()


class BasicTemplateTests(unittest.TestCase):
    def test_dynamic_text_uses_builder_and_escapes(self):
        source = '''fn Greeting(nome: str): str {
    return <h1>Olá, {nome}!</h1>
}
'''

        generated = compile_source(source)

        self.assertIn("var __jx0: [str] = []", generated)
        self.assertIn('__jx0.add(escape_html("{nome}"))', generated)
        self.assertIn('return __jx0.join("")', generated)

    def test_literal_braces_survive(self):
        source = '''fn Page(): str {
    return <p>exemplo &#123;literal&#125;</p>
}
'''

        generated = compile_source(source)

        self.assertIn(r"exemplo \{literal\}", generated)

    def test_dynamic_attribute(self):
        source = '''fn Link(nome: str): str {
    return <a title={nome} href="/hello">oi</a>
}
'''

        generated = compile_source(source)

        self.assertIn('escape_html("{nome}")', generated)
        self.assertIn("href=", generated)

    def test_void_element_is_not_closed(self):
        source = '''fn Page(): str {
    return <main><img src="foto.png"></main>
}
'''

        generated = compile_source(source)

        self.assertNotIn("</img>", generated)
        self.assertIn("</main>", generated)

    def test_string_literals_are_not_templates(self):
        source = '''fn Page(): str {
    let exemplo = "<p>not a template</p>"
    return <main>ok</main>
}
'''

        generated = compile_source(source)

        self.assertIn('let exemplo = "<p>not a template</p>"', generated)
        self.assertIn('return __jx0.join("")', generated)

    def test_mismatched_tags_are_rejected(self):
        source = """fn Page(): str {
    return <main></section>
}
"""

        with self.assertRaisesRegex(JabuxError, "esperado </main>"):
            compile_source(source)


class StatementModeTests(unittest.TestCase):
    def test_let_template_uses_builder(self):
        source = '''fn Page(nome: str): str {
    let conteudo = <main><p>{nome}</p></main>
    return conteudo
}
'''

        generated = compile_source(source)

        self.assertIn("var __jx0: [str] = []", generated)
        self.assertIn('let conteudo = __jx0.join("")', generated)

    def test_let_with_type_annotation_uses_builder(self):
        source = '''fn Page(nome: str): str {
    let conteudo: str = <main><p>{nome}</p></main>
    return conteudo
}
'''

        generated = compile_source(source)

        self.assertIn("var __jx0: [str] = []", generated)
        self.assertIn('let conteudo: str = __jx0.join("")', generated)

    def test_template_in_argument_is_an_expression(self):
        source = '''fn Page(): str {
    return wrap(<p>oi</p>)
}
'''

        generated = compile_source(source)

        self.assertNotIn("__jx", generated)
        self.assertIn('wrap(("<p"', generated)

    def test_control_flow_in_argument_position_is_rejected(self):
        source = '''fn Page(ok: bool): str {
    return wrap(<p>{if ok}<br/>{/if}</p>)
}
'''

        with self.assertRaisesRegex(JabuxError, "frase inteira"):
            compile_source(source)

    def test_bare_assignment_is_not_a_statement(self):
        source = """fn Page(): str {
    x = <p>oi</p>
}
"""

        generated = compile_source(source)

        self.assertNotIn("__jx", generated)


class ComponentTests(unittest.TestCase):
    def test_props_follow_the_signature_order(self):
        source = '''fn Card(titulo: str, ativo: bool): str {
    return "<section>" + titulo + "</section>"
}
fn Page(): str {
    return <main><Card ativo={true} titulo="Olá" /></main>
}
'''

        generated = compile_source(source)

        self.assertIn('Card("Olá", true)', generated)

    def test_component_with_children_gets_a_nested_builder(self):
        source = '''fn Card(titulo: str, children: str): str {
    return <section>{titulo}{raw(children)}</section>
}
fn Page(): str {
    return <main><Card titulo="Oi"><p>filho</p></Card></main>
}
'''

        generated = compile_source(source)

        self.assertIn("var __jx2: [str] = []", generated)
        self.assertIn('__jx1.add(Card("Oi", __jx2.join("")))', generated)
        self.assertIn('__jx0.add(escape_html("{titulo}"))', generated)

    def test_component_without_content_passes_empty_children(self):
        source = '''fn Card(titulo: str, children: str): str {
    return "<section>" + children + "</section>"
}
fn Page(): str {
    return <main><Card titulo="Oi" /></main>
}
'''

        generated = compile_source(source)

        self.assertIn('Card("Oi", "")', generated)

    def test_raw_children_are_not_escaped(self):
        source = '''fn Card(children: str): str {
    return <div>{raw(children)}</div>
}
fn Page(): str {
    return <Card><p>ok</p></Card>
}
'''

        generated = compile_source(source)

        self.assertIn('__jx1.add(Card(__jx2.join("")))', generated)
        self.assertIn("__jx0.add(children)", generated)

    def test_missing_prop_is_rejected(self):
        source = """fn Card(titulo: str): str {
    return "<section>" + titulo + "</section>"
}
fn Page(): str {
    return <main><Card /></main>
}
"""

        with self.assertRaisesRegex(JabuxError, "sem a prop"):
            compile_source(source)

    def test_unknown_prop_is_rejected(self):
        source = """fn Card(titulo: str): str {
    return "<section>" + titulo + "</section>"
}
fn Page(): str {
    return <main><Card titulo="a" extra="b" /></main>
}
"""

        with self.assertRaisesRegex(JabuxError, "não tem a prop 'extra'"):
            compile_source(source)

    def test_children_without_parameter_are_rejected(self):
        source = """fn Card(titulo: str): str {
    return "<section>" + titulo + "</section>"
}
fn Page(): str {
    return <main><Card titulo="a"><p>x</p></Card></main>
}
"""

        with self.assertRaisesRegex(JabuxError, "não aceita filhos"):
            compile_source(source)

    def test_children_from_content_and_attribute_is_rejected(self):
        source = """fn Card(children: str): str {
    return "<section>" + children + "</section>"
}
fn Page(): str {
    return <Card children="<p>x</p>"><p>y</p></Card>
}
"""

        with self.assertRaisesRegex(JabuxError, "não dos dois"):
            compile_source(source)

    def test_unknown_component_is_rejected(self):
        source = """fn Page(): str {
    return <main><Nope /></main>
}
"""

        with self.assertRaisesRegex(JabuxError, "desconhecido"):
            compile_source(source)

    def test_component_signatures_come_from_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ui.jabu").write_text(
                "pub fn Card(titulo: str, children: str): str {\n"
                '    return "<section>" + titulo + children + "</section>"\n'
                "}\n",
                encoding="utf-8",
            )
            source = (
                'import "ui": Card\n'
                "fn Page(): str {\n"
                '    return <main><Card titulo="Oi"><p>filho</p></Card></main>\n'
                "}\n"
            )

            generated = compile_source(source, source_path=root / "page.jabux")

            self.assertIn('Card("Oi", __jx1.join(""))', generated)


class ControlFlowTests(unittest.TestCase):
    def test_if_else_becomes_jabu_blocks(self):
        source = """fn Page(ok: bool): str {
    return <main>{if ok}<p>sim</p>{:else}<p>nao</p>{/if}</main>
}
"""

        generated = compile_source(source)

        self.assertIn("if ok {", generated)
        self.assertIn("} else {", generated)
        self.assertIn('__jx0.add("<p>")', generated)

    def test_else_if_is_nested(self):
        source = """fn Page(n: int): str {
    return <main>{if n > 9}<p>alto</p>{:else if n > 5}<p>medio</p>{:else}<p>baixo</p>{/if}</main>
}
"""

        generated = compile_source(source)

        self.assertIn("if n > 9 {", generated)
        self.assertIn("} else if n > 5 {", generated)

    def test_for_becomes_a_loop(self):
        source = """fn Page(itens: [str]): str {
    return <ul>{for item in itens}<li>{item}</li>{/for}</ul>
}
"""

        generated = compile_source(source)

        self.assertIn("for item in itens {", generated)
        self.assertIn('__jx0.add(escape_html("{item}"))', generated)

    def test_for_with_index(self):
        source = """fn Page(itens: [str]): str {
    return <ul>{for i, item in itens}<li>{i}</li>{/for}</ul>
}
"""

        generated = compile_source(source)

        self.assertIn("for i, item in itens {", generated)

    def test_for_with_invalid_header_is_rejected(self):
        source = """fn Page(itens: [str]): str {
    return <ul>{for item}<li/>{/for}</ul>
}
"""

        with self.assertRaisesRegex(JabuxError, "for item in itens"):
            compile_source(source)

    def test_stray_closing_block_is_rejected(self):
        source = """fn Page(): str {
    return <main>{/if}</main>
}
"""

        with self.assertRaisesRegex(JabuxError, "começou fora de <main>"):
            compile_source(source)

    def test_unclosed_if_is_rejected(self):
        source = """fn Page(ok: bool): str {
    return <main>{if ok}<p>x</p></main>
}
"""

        with self.assertRaisesRegex(JabuxError, r"esperado \{/if\}"):
            compile_source(source)

    def test_block_inside_element_cannot_escape_it(self):
        source = """fn Page(ok: bool): str {
    return <main>{if ok}<p>x{/if}</p>{/if}</main>
}
"""

        with self.assertRaisesRegex(JabuxError, "começou fora de <p>"):
            compile_source(source)


class FragmentTests(unittest.TestCase):
    def test_fragment_has_no_wrapper(self):
        source = """fn Page(): str {
    return <main><><p>a</p><p>b</p></></main>
}
"""

        generated = compile_source(source)

        self.assertIn('__jx0.add("<p>")', generated)
        self.assertNotIn("</>", generated)

    def test_unclosed_fragment_is_rejected(self):
        source = """fn Page(): str {
    return <main><><p>a</p></main>
}
"""

        with self.assertRaisesRegex(JabuxError, "fragmento"):
            compile_source(source)


class ImportTests(unittest.TestCase):
    def test_injects_escape_import_when_missing(self):
        source = """fn Page(nome: str): str {
    return <p>{nome}</p>
}
"""

        generated = compile_source(source)

        self.assertIn("import jabux: escape_html", generated)

    def test_injected_import_uses_the_given_module_path(self):
        source = """fn Page(nome: str): str {
    return <p>{nome}</p>
}
"""

        generated = compile_source(source, module_path="../jabux")

        self.assertIn('import "../jabux": escape_html', generated)

    def test_nothing_is_injected_without_dynamic_values(self):
        source = """fn Page(): str {
    return <p>estático</p>
}
"""

        generated = compile_source(source)

        self.assertNotIn("import", generated)

    def test_reuses_a_module_alias(self):
        source = '''import "../jabux" as jx
fn Page(nome: str): str {
    return <p>{nome}</p>
}
'''

        generated = compile_source(source)

        self.assertIn('jx.escape_html("{nome}")', generated)
        self.assertNotIn("import", generated.split("as jx")[1])

    def test_reuses_an_aliased_escape_name(self):
        source = '''import "../jabux": escape_html as esc
fn Page(nome: str): str {
    return <p>{nome}</p>
}
'''

        generated = compile_source(source)

        self.assertIn('esc("{nome}")', generated)

    def test_adds_escape_next_to_an_existing_import(self):
        source = '''import "../jabux": page
fn Page(nome: str): str {
    return <p>{nome}</p>
}
'''

        generated = compile_source(source)

        self.assertIn('import "../jabux": escape_html', generated)

    def test_uses_the_html_module_path_as_a_hint(self):
        source = '''import "../jabux/html": Card
fn Page(nome: str): str {
    return <p>{nome}</p>
}
'''

        generated = compile_source(source)

        self.assertIn('import "../jabux": escape_html', generated)

    def test_legacy_module_name_still_works(self):
        source = '''import "../jabu_htmx.jabu" as escape_html, page
fn Page(nome: str): str {
    return <p>{nome}</p>
}
'''

        generated = compile_source(source)

        self.assertIn('escape_html("{nome}")', generated)


class CliTests(unittest.TestCase):
    def test_build_writes_the_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "app.jabux"
            source.write_text(
                "fn Page(): str {\n    return <p>oi</p>\n}\n", encoding="utf-8"
            )
            output = root / "out.jabu"

            code = main(["build", str(source), "-o", str(output)])

            self.assertEqual(code, 0)
            self.assertTrue(output.is_file())
            self.assertIn('join("")', output.read_text(encoding="utf-8"))

    def test_build_reports_template_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "app.jabux"
            source.write_text(
                "fn Page(): str {\n    return <main></section>\n}\n",
                encoding="utf-8",
            )

            code = main(["build", str(source), "-o", str(root / "out.jabu")])

            self.assertEqual(code, 1)

    def test_serve_refuses_an_occupied_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]

            code = main(["serve", "examples/index.jabux", "--port", str(port)])

        self.assertEqual(code, 1)


@unittest.skipUnless(JABU, "jabu não encontrado")
class JabuIntegrationTests(unittest.TestCase):
    def test_native_cli_builds_templates_without_python_compiler(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            (app / "main.jabux").write_text(
                "fn Page(nome: str): str {\n"
                "    return <p>{nome}</p>\n"
                "}\n",
                encoding="utf-8",
            )
            shutil.copy(ROOT / "jabux.jabu", app)

            result = subprocess.run(
                [JABU, "run", str(ROOT / "bin" / "jabux.jabu"), "build", str(app)],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("compilado", result.stdout)

            check = subprocess.run(
                [JABU, "check", str(app / "build" / "main.jabu")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_native_cli_creates_a_jabu_project(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder) / "site"
            result = subprocess.run(
                [JABU, "run", str(ROOT / "bin" / "jabux.jabu"), "new", str(app)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((app / "jabu.json").is_file())
            self.assertTrue((app / "jabux.config.jabu").is_file())
            self.assertTrue((app / "pages" / "index.jabux").is_file())
            self.assertTrue((app / "components" / "Layout.jabux").is_file())
            self.assertTrue((app / "components" / "Hero.jabux").is_file())
            self.assertTrue((app / "pages" / "404.jabux").is_file())
            self.assertTrue((app / "styles" / "globals.css").is_file())
            package = app / "jabu_modules" / "jabux"
            package.parent.mkdir(parents=True)
            shutil.copytree(
                ROOT,
                package,
                ignore=shutil.ignore_patterns(
                    "tests", "examples", "build", "__pycache__", "jabu_modules",
                    ".git", "registry",
                ),
            )
            config_check = subprocess.run(
                [JABU, "check", str(app / "jabux.config.jabu")],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                config_check.returncode,
                0,
                config_check.stdout + config_check.stderr,
            )
            build = subprocess.run(
                [
                    JABU,
                    "run",
                    str(package / "bin" / "jabux.jabu"),
                    "build",
                    ".",
                ],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            check = subprocess.run(
                [JABU, "check", str(app / "build" / "main.jabu")],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_native_cli_builds_pages_with_component_autoload_and_response(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            (app / "views" / "users").mkdir(parents=True)
            (app / "ui").mkdir()
            (app / "jabux.config.jabu").write_text(
                'pub fn config(): Config {\n'
                '    return Config { pages: "views", components: "ui" }\n'
                '}\n',
                encoding="utf-8",
            )
            (app / "views" / "index.jabux").write_text(
                'import jabu/http: Request, Response\n'
                'pub fn page(req: Request): Response {\n'
                '    return <main><Title name="home" /></main>\n'
                '}\n',
                encoding="utf-8",
            )
            (app / "views" / "users" / "[id].jabux").write_text(
                'import jabu/http: Request, Response\n'
                'pub fn page(req: Request): Response {\n'
                '    return <p>dynamic</p>\n'
                '}\n',
                encoding="utf-8",
            )
            (app / "views" / "users" / "new.jabux").write_text(
                'import jabu/http: Request, Response\n'
                'pub fn page(req: Request): Response {\n'
                '    return <p>static</p>\n'
                '}\n',
                encoding="utf-8",
            )
            (app / "ui" / "Title.jabux").write_text(
                'pub fn Title(name: str): str {\n'
                '    return <h1>{name}</h1>\n'
                '}\n',
                encoding="utf-8",
            )

            package = app / "jabu_modules" / "jabux"
            package.parent.mkdir(parents=True)
            shutil.copytree(
                ROOT,
                package,
                ignore=shutil.ignore_patterns(
                    "tests", "examples", "build", "__pycache__", "jabu_modules",
                    ".git", "registry",
                ),
            )
            build = subprocess.run(
                [
                    JABU,
                    "run",
                    str(package / "bin" / "jabux.jabu"),
                    "build",
                    ".",
                ],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            generated_page = (app / "build" / "views" / "index.jabu").read_text(
                encoding="utf-8"
            )
            self.assertIn('import "../ui/Title": Title', generated_page)
            self.assertIn("html(200,", generated_page)

            generated_main = (app / "build" / "main.jabu").read_text(
                encoding="utf-8"
            )
            self.assertLess(
                generated_main.index('get("/users/new"'),
                generated_main.index('get("/users/:id"'),
            )
            check = subprocess.run(
                [JABU, "check", str(app / "build" / "main.jabu")],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

            (app / "views" / "files").mkdir()
            (app / "views" / "files" / "[...slug].jabux").write_text(
                'import jabu/http: Request, Response\n'
                'pub fn page(req: Request): Response { return <p>files</p> }\n',
                encoding="utf-8",
            )
            catch_all = subprocess.run(
                [
                    JABU,
                    "run",
                    str(package / "bin" / "jabux.jabu"),
                    "build",
                    ".",
                ],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(catch_all.returncode, 0, catch_all.stdout + catch_all.stderr)
            # [...slug] takes the rest of the path, after the other pages
            self.assertIn('http.get("/files/*slug"', (app / "build" / "main.jabu").read_text(encoding="utf-8"))

            (app / "jabux.config.jabu").write_text(
                'pub fn config(): Config {\n'
                '    return Config { pages: "\\\\outside", components: "ui" }\n'
                '}\n',
                encoding="utf-8",
            )
            invalid_config = subprocess.run(
                [
                    JABU,
                    "run",
                    str(package / "bin" / "jabux.jabu"),
                    "build",
                    ".",
                ],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertIn(
                "caminhos devem ser relativos",
                invalid_config.stdout + invalid_config.stderr,
            )

    def test_generated_examples_pass_jabu_check(self):
        output_dir = ROOT / "build"
        output_dir.mkdir(exist_ok=True)
        for module in ("jabux.jabu", "html.jabu", "forms.jabu", "htmx.jabu",
                       "ui.jabu", "head.jabu", "state.jabu", "api.jabu",
                       "tailwind.jabu", "config.jabu"):
            shutil.copy(ROOT / module, output_dir / module)
        for example in sorted(EXAMPLES.glob("*.jabux")):
            with self.subTest(example=example.name):
                source = example.read_text(encoding="utf-8")
                generated = compile_source(
                    source,
                    source_path=example,
                    module_path=_auto_module_path(output_dir / "probe.jabu"),
                )
                output = output_dir / (example.stem + ".jabu")
                output.write_text(generated, encoding="utf-8", newline="\n")
                result = subprocess.run(
                    [JABU, "check", str(output)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"jabu check falhou em {example.name}:\n"
                    f"{result.stdout}{result.stderr}",
                )

    def test_runtime_modules_pass_jabu_check(self):
        for module in [
            ROOT / "jabux.jabu",
            ROOT / "html.jabu",
            ROOT / "forms.jabu",
            ROOT / "htmx.jabu",
            ROOT / "ui.jabu",
            ROOT / "head.jabu",
            ROOT / "state.jabu",
            ROOT / "api.jabu",
            ROOT / "tailwind.jabu",
            ROOT / "config.jabu",
        ]:
            with self.subTest(module=module.name):
                result = subprocess.run(
                    [JABU, "check", str(module)], capture_output=True, text=True
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"jabu check falhou em {module}:\n"
                    f"{result.stdout}{result.stderr}",
                )


if __name__ == "__main__":
    unittest.main()


class PackageRegressionTests(unittest.TestCase):
    def test_dynamic_children_attribute_is_escaped(self):
        source = """fn Box(children: str): str {
    return <div>{children}</div>
}
fn f(nome: str): str {
    return <Box children={nome}/>
}
"""
        generated = compile_source(source)
        self.assertIn('Box(escape_html("{nome}"))', generated)
        self.assertIn("__jx0.add(children)", generated)

    def test_dynamic_urls_are_filtered(self):
        generated = compile_source("let x = <a href={u}>x</a>\n")
        self.assertIn('escape_html(safe_url("{u}"))', generated)
        self.assertIn("import jabux: safe_url", generated)

    def test_two_raw_calls_do_not_break_the_code(self):
        generated = compile_source("let x = <p>{raw(a) + raw(b)}</p>\n")
        self.assertIn('escape_html("{raw(a) + raw(b)}")', generated)

    def test_script_body_is_literal(self):
        generated = compile_source("let x = <script>if (a) { b() }</script>\n")
        self.assertNotIn("escape_html", generated)

    def test_installed_package_components_are_found(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            package = app / "jabu_modules" / "jabux"
            package.mkdir(parents=True)
            shutil.copy(ROOT / "html.jabu", package)
            generated = compile_source(
                'import "jabux/html": Heading\nlet x = <Heading>oi</Heading>\n',
                source_path=app / "app.jabux",
            )
            self.assertIn("Heading(", generated)

    @unittest.skipUnless(JABU, "jabu não instalado")
    def test_new_project_builds_and_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder) / "site"
            self.assertEqual(main(["new", str(app)]), 0)
            package = app / "jabu_modules" / "jabux"
            shutil.copytree(
                ROOT, package,
                ignore=shutil.ignore_patterns("tests", "examples", "build", "__pycache__"),
            )
            self.assertEqual(main(["build", str(app)]), 0)
            result = subprocess.run(
                [JABU, "check", str(app / "build" / "main.jabu")],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class ReactSyntaxTests(unittest.TestCase):
    def test_class_name_and_html_for_become_html(self):
        generated = compile_source(
            'fn P(): str { return <label className="x" htmlFor="nome">Nome</label> }'
        )
        self.assertIn('class=\\"x\\"', generated)
        self.assertIn('for=\\"nome\\"', generated)
        self.assertNotIn("className", generated)

    def test_duplicate_class_and_class_name_is_rejected(self):
        with self.assertRaisesRegex(JabuxError, "repetido"):
            compile_source(
                'fn P(): str { return <div class="a" className="b"></div> }'
            )

    def test_key_is_accepted_and_not_rendered(self):
        generated = compile_source(
            "fn Item(nome: str): str { return <li>{nome}</li> }\n"
            "fn P(): str { return <ul><Item nome=\"a\" key=\"a\" />"
            "<li key={1}>b</li></ul> }"
        )
        self.assertNotIn("key", generated)

    def test_jsx_comment_disappears(self):
        generated = compile_source(
            "fn P(): str { return <main>{/* comentário */}<p>oi</p></main> }"
        )
        self.assertNotIn("comentário", generated)
        self.assertIn("<p>", generated)

    def test_boolean_prop_shorthand_and_default_props(self):
        generated = compile_source(
            'fn Button(label: str, variant: str = "primary", disabled: bool = false): str {\n'
            "    return <button>{label}</button>\n"
            "}\n"
            'fn P(): str { return <Button label="Oi" disabled /> }'
        )
        self.assertIn('Button("Oi", "primary", true)', generated)

    def test_missing_required_prop_still_rejected_with_defaults(self):
        with self.assertRaisesRegex(JabuxError, "sem a prop: label"):
            compile_source(
                'fn Button(label: str, variant: str = "primary"): str {\n'
                "    return <button>{label}</button>\n"
                "}\n"
                "fn P(): str { return <Button /> }"
            )

    def test_boolean_attribute_is_conditional(self):
        generated = compile_source(
            "fn P(off: bool): str { return <button disabled={off}>x</button> }"
        )
        self.assertIn('(if off { " disabled" } else { "" })', generated)
        self.assertNotIn('disabled=\\"', generated)

    def test_if_expression_in_attribute(self):
        generated = compile_source(
            'fn P(feita: bool): str { return <span className={if feita { "a" } else { "b" }}>x</span> }'
        )
        self.assertIn("if feita", generated)

    def test_response_return_wraps_template(self):
        generated = compile_source(
            "import jabu/http: Request, Response\n"
            "pub fn page(req: Request): Response { return <p>oi</p> }"
        )
        self.assertIn("return html(200,", generated)
        self.assertIn("import jabu/http: html", generated)

    def test_component_class_name_prop_is_kept(self):
        generated = compile_source(
            'fn Box(className: str = "", children: str = ""): str {\n'
            "    return <div>{children}</div>\n"
            "}\n"
            'fn P(): str { return <Box className="extra">oi</Box> }'
        )
        self.assertIn('Box("extra",', generated)


class EventAttributeTests(unittest.TestCase):
    def test_dynamic_event_attribute_is_rejected(self):
        with self.assertRaisesRegex(JabuxError, "não gera JavaScript"):
            compile_source(
                "fn P(): str { return <button onclick={acao}>oi</button> }"
            )

    def test_literal_event_attribute_is_rejected(self):
        # Sem JS no pacote: on* literal também é erro, não só o dinâmico.
        with self.assertRaisesRegex(JabuxError, "atributo 'onClick'"):
            compile_source(
                'fn P(): str { return <button onClick="oi()">oi</button> }'
            )

    def test_event_attribute_with_interpolation_is_rejected(self):
        with self.assertRaisesRegex(JabuxError, "hx-"):
            compile_source(
                'fn P(): str { return <form onsubmit="return {x}"></form> }'
            )

    def test_hx_attributes_still_work(self):
        generated = compile_source(
            'fn P(): str { return <button hx-post="/oi" hx-target="#a">oi</button> }'
        )
        self.assertIn('hx-post=\\"/oi\\"', generated)

    def test_component_on_click_prop_is_just_a_prop(self):
        generated = compile_source(
            "fn B(onClick: str): str { return <button hx-post={onClick}>oi</button> }\n"
            'fn P(): str { return <B onClick="/oi" /> }'
        )
        self.assertIn('B("/oi")', generated)


class OptionalPropTests(unittest.TestCase):
    def test_omitted_optional_prop_passes_none(self):
        generated = compile_source(
            "fn Card(titulo: str, subtitulo: str?): str {\n"
            "    return <section>{titulo}</section>\n"
            "}\n"
            'fn P(): str { return <Card titulo="Oi" /> }'
        )
        self.assertIn('Card("Oi", none)', generated)

    def test_supplied_optional_prop_passes_the_value(self):
        generated = compile_source(
            "fn Card(subtitulo: str?): str { return <section>oi</section> }\n"
            'fn P(): str { return <Card subtitulo="sub" /> }'
        )
        self.assertIn('Card("sub")', generated)

    def test_optional_prop_with_default_uses_the_default(self):
        generated = compile_source(
            'fn Card(sub: str? = "padrao"): str { return <section>oi</section> }\n'
            "fn P(): str { return <Card /> }"
        )
        self.assertIn('Card("padrao")', generated)

    def test_required_prop_still_rejected_next_to_optional(self):
        with self.assertRaisesRegex(JabuxError, "sem a prop: titulo"):
            compile_source(
                "fn Card(titulo: str, subtitulo: str?): str {\n"
                "    return <section>oi</section>\n"
                "}\n"
                "fn P(): str { return <Card /> }"
            )


class IfLetTests(unittest.TestCase):
    def test_if_let_becomes_jabu_if_let(self):
        generated = compile_source(
            "fn P(x: str?): str {\n"
            "    return <main>{if let v = x}<p>{v}</p>"
            "{:else}<p>sem</p>{/if}</main>\n"
            "}"
        )
        self.assertIn("if let v = x {", generated)
        self.assertIn("} else {", generated)

    def test_else_if_let_is_chained(self):
        generated = compile_source(
            "fn P(x: str?, y: str?): str {\n"
            "    return <main>{if let v = x}<p>{v}</p>"
            "{:else if let w = y}<p>{w}</p>"
            "{:else}<p>sem</p>{/if}</main>\n"
            "}"
        )
        self.assertIn("} else if let w = y {", generated)

    def test_malformed_if_let_is_rejected(self):
        with self.assertRaisesRegex(JabuxError, "if let nome = expressao"):
            compile_source(
                "fn P(x: str?): str { return <main>{if let}<p>x</p>{/if}</main> }"
            )
        with self.assertRaisesRegex(JabuxError, "if let nome = expressao"):
            compile_source(
                "fn P(x: str?): str { return <main>{if let v}<p>x</p>{/if}</main> }"
            )


class HtmlTypeTests(unittest.TestCase):
    def test_html_children_are_wrapped_and_rendered_raw(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(children: Html): str { return <section>{children}</section> }\n"
            "fn P(nome: str): str { return <Card><p>{nome}</p></Card> }"
        )
        self.assertIn("Card(html_confiavel(__jx2.join(\"\")))", generated)
        self.assertIn("__jx0.add(children.valor)", generated)
        self.assertIn("import jabux: html_confiavel", generated)

    def test_html_children_in_expression_mode_are_wrapped(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(children: Html): str { return <section>{children}</section> }\n"
            "fn P(): str { return wrap(<Card><p>oi</p></Card>) }"
        )
        self.assertIn("Card(html_confiavel(", generated)

    def test_html_prop_expression_is_not_escaped_again(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(corpo: Html): str { return <section>{corpo}</section> }\n"
            "fn P(h: Html): str { return <Card corpo={h} /> }"
        )
        self.assertIn("Card(h)", generated)
        self.assertIn("__jx0.add(corpo.valor)", generated)
        self.assertNotIn("escape_html", generated)

    def test_html_prop_literal_is_escaped_and_wrapped(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(corpo: Html): str { return <section>{corpo}</section> }\n"
            'fn P(): str { return <Card corpo="a & b" /> }'
        )
        self.assertIn('Card(html_confiavel("a &amp; b"))', generated)

    def test_html_children_attribute_expression_passes_through(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(children: Html): str { return <section>{children}</section> }\n"
            "fn P(h: Html): str { return <Card children={h} /> }"
        )
        self.assertIn("Card(h)", generated)
        self.assertNotIn("escape_html", generated)

    def test_html_children_without_content_wrap_empty(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(children: Html): str { return <section>{children}</section> }\n"
            "fn P(): str { return <Card /> }"
        )
        self.assertIn('Card(html_confiavel(""))', generated)

    def test_optional_html_children_without_content_pass_none(self):
        generated = compile_source(
            "import jabux: Html\n"
            "fn Card(children: Html?): str { return <section>oi</section> }\n"
            "fn P(): str { return <Card /> }"
        )
        self.assertIn("Card(none)", generated)

    def test_bare_html_prop_is_rejected(self):
        with self.assertRaisesRegex(JabuxError, "do tipo Html precisa de valor"):
            compile_source(
                "import jabux: Html\n"
                "fn Card(corpo: Html): str { return <section>{corpo}</section> }\n"
                "fn P(): str { return <Card corpo /> }"
            )

    def test_html_type_alias_is_recognized(self):
        generated = compile_source(
            "import jabux: Html as H\n"
            "fn Card(children: H): str { return <section>{children}</section> }\n"
            "fn P(nome: str): str { return <Card><p>{nome}</p></Card> }"
        )
        self.assertIn("Card(html_confiavel(", generated)
        self.assertIn("__jx0.add(children.valor)", generated)

    def test_core_module_defines_html_type_and_helpers(self):
        core = (ROOT / "jabux.jabu").read_text(encoding="utf-8")
        for snippet in (
            "pub struct Html",
            "pub fn texto_html",
            "pub fn html_confiavel",
            "pub fn raw_html",
            "pub fn juntar_html",
            "pub fn render_html",
        ):
            self.assertIn(snippet, core)
        golden = (ROOT / "tests" / "golden" / "jabux.jabu.golden").read_text(
            encoding="utf-8"
        )
        self.assertEqual(golden, core)


class TailwindTests(unittest.TestCase):
    def test_utilities_variants_and_arbitrary_values(self):
        from jabux import tailwind_css

        css = tailwind_css(
            "flex items-center gap-4 bg-violet-600 hover:bg-violet-500 "
            "md:grid-cols-3 dark:bg-slate-900 w-[320px] bg-black/50 -mt-2 "
            "w-1/2 text-sm font-semibold desconhecida-xyz".split(),
            preflight=False,
        )
        self.assertIn(".flex{display:flex}", css)
        self.assertIn(".bg-violet-600{background-color:#7c3aed}", css)
        self.assertIn(".hover\\:bg-violet-500:hover", css)
        self.assertIn("@media (min-width:768px)", css)
        self.assertIn(".md\\:grid-cols-3", css)
        self.assertIn("@media (prefers-color-scheme:dark)", css)
        self.assertIn(".w-\\[320px\\]{width:320px}", css)
        self.assertIn("rgb(0 0 0/0.5)", css)
        self.assertIn("margin-top:-0.5rem", css)
        self.assertIn("width:50%", css)
        self.assertNotIn("desconhecida", css)

    def test_custom_colors_and_container(self):
        from jabux import parse_colors, tailwind_css

        css = tailwind_css(
            ["bg-brand", "text-accent", "container"],
            parse_colors("brand:#7a3ce0,accent:#ff8a3d"),
            preflight=False,
        )
        self.assertIn(".bg-brand{background-color:#7a3ce0}", css)
        self.assertIn(".text-accent{color:#ff8a3d}", css)
        self.assertIn("@media (min-width:1280px){.container{max-width:1280px}}", css)

    def test_extract_classes_and_expand_apply(self):
        from jabux import expand_apply, extract_classes

        classes = extract_classes(
            'let x = <div className="flex gap-2">\nlet y = "bg-violet-600 text-white"'
        )
        self.assertIn("flex", classes)
        self.assertIn("bg-violet-600", classes)
        expanded = expand_apply(".botao{ @apply flex items-center gap-2; }")
        self.assertIn("display:flex", expanded)
        self.assertIn("gap:0.5rem", expanded)
        self.assertNotIn("@apply", expanded)

    def test_collect_project_css_bundles_colocated_and_utilities(self):
        from jabux import collect_project_css, load_project_config

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "styles").mkdir()
            (root / "components").mkdir()
            (root / "pages").mkdir()
            (root / "public").mkdir()
            (root / "jabux.config.jabu").write_text(
                'pub fn config(): Config {\n'
                '    return Config { colors: "brand:#7a3ce0" }\n'
                "}\n",
                encoding="utf-8",
            )
            (root / "styles" / "globals.css").write_text(
                ".botao { @apply flex gap-2; }\n", encoding="utf-8"
            )
            (root / "components" / "Card.css").write_text(
                ".card { color: red; }\n", encoding="utf-8"
            )
            (root / "pages" / "index.jabux").write_text(
                'pub fn page(req: Request): Response {\n'
                '    return <main className="bg-brand p-4">oi</main>\n'
                "}\n",
                encoding="utf-8",
            )
            (root / "public" / "solto.css").write_text(
                ".solto { color: blue; }\n", encoding="utf-8"
            )
            css = collect_project_css(root, load_project_config(root))
            self.assertIn("/* components/Card.css */", css)
            self.assertIn("/* styles/globals.css */", css)
            self.assertLess(css.index("Card.css"), css.index("globals.css"))
            self.assertIn("display:flex", css)
            self.assertIn(".bg-brand{background-color:#7a3ce0}", css)
            self.assertNotIn(".solto", css)

    @unittest.skipUnless(JABU, "jabu não encontrado")
    def test_tailwind_parity_between_python_and_jabu(self):
        from jabux import tailwind_css

        classes = (
            "flex items-center gap-4 px-4 py-2 bg-violet-600 "
            "hover:bg-violet-500 text-white rounded-xl shadow-lg "
            "md:grid-cols-3 dark:bg-slate-900 w-[320px] bg-black/50 -mt-2 "
            "w-1/3 opacity-75 scale-105 -translate-x-1/2 bg-gradient-to-r "
            "from-violet-600 to-fuchsia-500 border border-slate-200 "
            "max-w-7xl mx-auto grid sm:grid-cols-2 lg:grid-cols-4 text-4xl "
            "tracking-tight truncate line-clamp-2 group-hover:opacity-100 "
            "peer-checked:bg-emerald-500 first:pt-0 odd:bg-slate-50 !flex "
            "z-50 inset-x-0 sticky container animate-spin sr-only "
            "focus:ring-2 ring-brand space-x-4 divide-y divide-slate-200 "
            "backdrop-blur border-t desconhecida-xyz"
        ).split()
        expected = tailwind_css(classes, {"brand": "#7a3ce0"})
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "main.jabu"
            shutil.copy(ROOT / "tailwind.jabu", Path(folder) / "tailwind.jabu")
            literal = ", ".join(f'"{classe}"' for classe in classes)
            program.write_text(
                'import "tailwind": generate_css\n'
                "fn main() {\n"
                f"    print(generate_css([{literal}], \"brand:#7a3ce0\"))\n"
                "}\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [JABU, "run", str(program)], capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.strip(), expected)


@unittest.skipUnless(JABU, "jabu não encontrado")
class NativeJabuxProjectTests(unittest.TestCase):
    def test_native_cli_builds_jabux_api_and_css_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            (app / "pages" / "api").mkdir(parents=True)
            (app / "components").mkdir()
            (app / "styles").mkdir()
            (app / "public").mkdir()
            (app / "jabux.config.jabu").write_text(
                'import "jabux/config": Config\n'
                "pub fn config(): Config {\n"
                '    return Config { colors: "brand:#7a3ce0" }\n'
                "}\n",
                encoding="utf-8",
            )
            (app / "styles" / "globals.css").write_text(
                ".botao { @apply flex items-center gap-2; }\n", encoding="utf-8"
            )
            (app / "components" / "Botao.jabux").write_text(
                'pub fn Botao(label: str, variant: str = "primary", disabled: bool = false): str {\n'
                '    return <button className="rounded-lg bg-brand px-4 py-2 text-white" disabled={disabled}>{label}</button>\n'
                "}\n",
                encoding="utf-8",
            )
            (app / "pages" / "index.jabux").write_text(
                "import jabu/http: Request, Response\n"
                "pub fn page(req: Request): Response {\n"
                "    return <main className=\"p-4\">{/* oi */}"
                '<Botao label="Oi" key="x" disabled /></main>\n'
                "}\n",
                encoding="utf-8",
            )
            (app / "pages" / "api" / "oi.jabux").write_text(
                "import jabu/http: Request, Response\n"
                'import "jabux/api": json_ok\n'
                "pub fn get(req: Request): Response {\n"
                '    return json_ok("\\{\\"oi\\": true\\}")\n'
                "}\n",
                encoding="utf-8",
            )
            package = app / "jabu_modules" / "jabux"
            package.parent.mkdir(parents=True)
            shutil.copytree(
                ROOT,
                package,
                ignore=shutil.ignore_patterns(
                    "tests", "examples", "build", "__pycache__", "jabu_modules",
                    ".git", "registry",
                ),
            )
            build = subprocess.run(
                [JABU, "run", str(package / "bin" / "jabux.jabu"), "build", "."],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            generated = (app / "build" / "pages" / "index.jabu").read_text(
                encoding="utf-8"
            )
            self.assertIn('Botao("Oi", "primary", true)', generated)
            main = (app / "build" / "main.jabu").read_text(encoding="utf-8")
            self.assertIn('http.get("/api/oi"', main)
            css = (app / "public" / "jabux.css").read_text(encoding="utf-8")
            self.assertIn("/* styles/globals.css */", css)
            self.assertIn("display:flex", css)
            self.assertIn(".bg-brand{background-color:#7a3ce0}", css)
            # classes dos componentes prontos do pacote entram no bundle
            self.assertIn(".bg-violet-600{background-color:#7c3aed}", css)
            check = subprocess.run(
                [JABU, "check", str(app / "build" / "main.jabu")],
                cwd=app,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)


class ExtensaoAntigaTests(unittest.TestCase):
    # Arquivo com a extensão antiga não some em silêncio: os dois
    # compiladores nomeiam o arquivo e mandam renomear para .jabux,
    # com a mesma mensagem.
    MENSAGEM = (
        "jabux: arquivo não é mais aceito: pages/index.tsx — renomeie para "
        ".jabux (a sintaxe estilo React continua a mesma)"
    )

    def _projeto(self, app: Path) -> None:
        (app / "pages").mkdir(parents=True)
        (app / "jabu.json").write_text(
            '{\n  "name": "app",\n  "version": "0.1.0",\n'
            '  "main": "build/main.jabu",\n  "dependencies": {}\n}\n',
            encoding="utf-8",
        )
        (app / "pages" / "index.tsx").write_text(
            "import jabu/http: Request, Response\n"
            "pub fn page(req: Request): Response {\n"
            "    return <main>oi</main>\n"
            "}\n",
            encoding="utf-8",
        )

    def test_python_build_recusa_e_nomeia_o_arquivo(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            self._projeto(app)
            saida = io.StringIO()
            with contextlib.redirect_stderr(saida):
                codigo = main(["build", str(app)])
            self.assertEqual(codigo, 1)
            self.assertIn(self.MENSAGEM, saida.getvalue())
            self.assertFalse((app / "build" / "pages" / "index.jabu").exists())

    @unittest.skipUnless(JABU, "jabu não encontrado")
    def test_native_build_recusa_e_nomeia_o_arquivo(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            self._projeto(app)
            result = subprocess.run(
                [JABU, "run", str(ROOT / "bin" / "jabux.jabu"), "build", str(app)],
                cwd=app,
                capture_output=True,
                text=True,
            )
            # limitação conhecida da Jabu 1.14: sem API de código de saída,
            # o erro vai impresso e o processo termina com sucesso
            self.assertIn(self.MENSAGEM, result.stdout + result.stderr)
            self.assertIn("build terminou com erros", result.stdout + result.stderr)
            self.assertFalse((app / "build" / "pages" / "index.jabu").exists())
