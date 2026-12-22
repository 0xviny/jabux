#!/usr/bin/env python3
"""JabuX: transforma templates `.jabux` em código Jabu comum.

O compilador gera dois formatos, dependendo de onde o template aparece:

* **statement**: quando o template é a frase inteira (`return <...>` ou
  `let x = <...>`), o gerador usa um acumulador `var __jx0: [str] = []`.
  É assim que `{if}` e `{for}` viram blocos Jabu de verdade;
* **expression**: em qualquer outro lugar (`f(<...>)`), o gerador concatena
  strings, e blocos de controle não são permitidos.

Uso pela linha de comando:

    python jabux.py build examples/index.jabux
    python jabux.py watch examples/index.jabux
    python jabux.py serve examples/index.jabux --port 8080
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

IDENT_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
IDENT_PART = IDENT_START + "0123456789"
VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
MODULE_NAMES = ("jabux", "jabu_htmx")
CHILDREN_PARAM = "children"
RAW_CALL = re.compile(r"raw\s*\((.*)\)", re.S)
FN_RE = re.compile(r"(?m)^[ \t]*(?:pub[ \t]+)?fn[ \t]+([A-Za-z_][A-Za-z0-9_]*)")


class JabuxError(Exception):
    def __init__(self, message: str, position: int):
        super().__init__(message)
        self.position = position


# --------------------------------------------------------------------------
# AST
# --------------------------------------------------------------------------


@dataclass
class Text:
    value: str


@dataclass
class Raw:
    value: str


@dataclass
class Expression:
    value: str
    position: int


@dataclass
class Attribute:
    name: str
    value: str | Expression | None
    position: int


@dataclass
class Element:
    name: str
    attributes: list[Attribute]
    children: list
    self_closing: bool
    position: int


@dataclass
class Fragment:
    children: list
    position: int


@dataclass
class IfBlock:
    condition: str
    then_branch: list
    else_branch: list | None
    position: int


@dataclass
class ForBlock:
    names: str
    iterable: str
    children: list
    position: int


@dataclass
class Terminator:
    kind: str
    payload: str
    position: int


@dataclass
class ImportRecord:
    path: str
    alias: str | None
    names: list[tuple[str, str | None]] | None


# --------------------------------------------------------------------------
# Leitura de código Jabu (strings, comentários, identificadores)
# --------------------------------------------------------------------------


def _skip_string(source: str, index: int) -> int:
    quote = source[index]
    index += 1
    while index < len(source):
        if source[index] == "\\":
            index += 2
        elif source[index] == quote:
            return index + 1
        else:
            index += 1
    return len(source)


def _skip_comment(source: str, index: int) -> int:
    if source.startswith("//", index):
        end = source.find("\n", index + 2)
        return len(source) if end < 0 else end + 1
    if source.startswith("/*", index):
        end = source.find("*/", index + 2)
        return len(source) if end < 0 else end + 2
    return index


def _skip_space(source: str, index: int) -> int:
    while index < len(source) and source[index].isspace():
        index += 1
    return index


def _read_identifier(source: str, index: int) -> tuple[str, int]:
    if index >= len(source) or source[index] not in IDENT_START:
        raise JabuxError("esperado um identificador", index)
    start = index
    index += 1
    while index < len(source) and source[index] in IDENT_PART + "-:.":
        index += 1
    return source[start:index], index


def _read_braced(source: str, index: int) -> tuple[str, int, int]:
    """Lê `{...}` e devolve (conteúdo, fim, posição da chave)."""
    if source[index] != "{":
        raise JabuxError("esperado '{'", index)
    start = index
    depth = 1
    index += 1
    content_start = index
    while index < len(source):
        comment_end = _skip_comment(source, index)
        if comment_end != index:
            index = comment_end
            continue
        if source[index] in "\"'":
            index = _skip_string(source, index)
            continue
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                content = source[content_start:index].strip()
                if not content:
                    raise JabuxError("expressão de template vazia", start)
                return content, index + 1, start
        index += 1
    raise JabuxError("expressão de template sem fechar", start)


# --------------------------------------------------------------------------
# Parser de template
# --------------------------------------------------------------------------


def _classify(content: str) -> tuple[str, str]:
    """Classifica o conteúdo de `{...}`: bloco de controle ou expressão."""
    text = content.strip()
    if text.startswith(":"):
        text = text[1:].strip()
    if text == "else":
        return "else", ""
    if text == "/if":
        return "/if", ""
    if text == "/for":
        return "/for", ""
    match = re.fullmatch(r"else\s+if\s+(.+)", text, re.S)
    if match:
        return "else-if", match.group(1).strip()
    match = re.fullmatch(r"if\s+(.+)", text, re.S)
    if match:
        return "if", match.group(1).strip()
    match = re.fullmatch(r"for\s+(.+)", text, re.S)
    if match:
        return "for", match.group(1).strip()
    return "expr", text


class TemplateParser:
    def __init__(self, source: str, start: int):
        self.source = source
        self.index = start

    def parse(self) -> tuple[int, int]:
        node = self._parse_node()
        return node, self.index

    # -- nós ------------------------------------------------------------

    def _parse_node(self):
        if self.source.startswith("<>", self.index):
            start = self.index
            self.index += 2
            children, _ = self._parse_children(frozenset(), "", start)
            return Fragment(children, start)
        return self._parse_element()

    def _parse_element(self) -> Element:
        start = self.index
        if self.source[self.index] != "<":
            raise JabuxError("esperado uma tag HTML ou componente", self.index)
        self.index += 1
        name, self.index = _read_identifier(self.source, self.index)
        attributes: list[Attribute] = []
        seen_attributes: set[str] = set()

        while True:
            self.index = _skip_space(self.source, self.index)
            if self.source.startswith("/>", self.index):
                self.index += 2
                return Element(name, attributes, [], True, start)
            if self.index < len(self.source) and self.source[self.index] == ">":
                self.index += 1
                break
            if self.index >= len(self.source):
                raise JabuxError(f"tag <{name}> sem fechar", start)

            attribute_position = self.index
            attribute_name, self.index = _read_identifier(self.source, self.index)
            if attribute_name in seen_attributes:
                raise JabuxError(
                    f"atributo '{attribute_name}' repetido", attribute_position
                )
            seen_attributes.add(attribute_name)
            self.index = _skip_space(self.source, self.index)

            value: str | Expression | None = None
            if self.index < len(self.source) and self.source[self.index] == "=":
                self.index = _skip_space(self.source, self.index + 1)
                if self.index >= len(self.source):
                    raise JabuxError("esperado um valor para o atributo", self.index)
                if self.source[self.index] in "\"'":
                    value, self.index = self._read_quoted_value()
                elif self.source[self.index] == "{":
                    content, self.index, position = _read_braced(self.source, self.index)
                    kind, payload = _classify(content)
                    if kind != "expr":
                        raise JabuxError(
                            f"{{{content}}} não pode aparecer num atributo",
                            position,
                        )
                    value = Expression(payload, position)
                else:
                    raise JabuxError(
                        "o valor do atributo precisa ser entre aspas ou `{...}`",
                        self.index,
                    )
            attributes.append(Attribute(attribute_name, value, attribute_position))

        is_component = name[0].isupper()
        if not is_component and name.lower() in VOID_ELEMENTS:
            return Element(name, attributes, [], False, start)

        if name.lower() in ("script", "style"):
            end = self.source.find(f"</{name}>", self.index)
            if end < 0:
                raise JabuxError(f"tag <{name}> sem fechar", start)
            body = self.source[self.index : end]
            self.index = end + len(name) + 3
            return Element(name, attributes, [Raw(body)], False, start)

        children, _ = self._parse_children(frozenset(), name, start)
        return Element(name, attributes, children, False, start)

    def _read_quoted_value(self) -> tuple[str, int]:
        quote = self.source[self.index]
        start = self.index + 1
        end = start
        while end < len(self.source):
            if self.source[end] == "\\":
                end += 2
            elif self.source[end] == quote:
                return self.source[start:end], end + 1
            else:
                end += 1
        raise JabuxError("valor de atributo sem fechar", start - 1)

    # -- filhos ---------------------------------------------------------

    def _parse_children(
        self, stop: frozenset[str], expected_tag: str | None, owner: int
    ) -> tuple[list, Terminator | None]:
        children: list = []
        while self.index < len(self.source):
            if self.source.startswith("</", self.index):
                close_start = self.index
                self.index += 2
                if self.index < len(self.source) and self.source[self.index] == ">":
                    name = ""
                    self.index += 1
                else:
                    name, self.index = _read_identifier(self.source, self.index)
                    self.index = _skip_space(self.source, self.index)
                    if self.index >= len(self.source) or self.source[self.index] != ">":
                        raise JabuxError(
                            "esperado '>' depois da tag de fechamento", self.index
                        )
                    self.index += 1
                shown = "</>" if name == "" else f"</{name}>"
                if expected_tag is None:
                    pending = "{/for}" if "/for" in stop else "{/if}"
                    raise JabuxError(
                        f"esperado {pending} antes de {shown}", close_start
                    )
                if expected_tag == "":
                    if name != "":
                        raise JabuxError(
                            "esperado </> para fechar o fragmento, "
                            f"encontrado {shown}",
                            close_start,
                        )
                    return children, None
                if name != expected_tag:
                    raise JabuxError(
                        f"esperado </{expected_tag}>, encontrado {shown}", close_start
                    )
                return children, None

            if self.source.startswith("<!--", self.index):
                end = self.source.find("-->", self.index + 4)
                if end < 0:
                    raise JabuxError("comentário HTML sem fechar", self.index)
                children.append(Raw(self.source[self.index : end + 3]))
                self.index = end + 3
                continue

            character = self.source[self.index]
            if character == "<":
                children.append(self._parse_node())
                continue

            if character == "{":
                content, after, position = _read_braced(self.source, self.index)
                self.index = after
                kind, payload = _classify(content)
                if kind in stop:
                    return children, Terminator(kind, payload, position)
                if kind == "if":
                    children.append(self._parse_if(payload, position))
                    continue
                if kind == "for":
                    children.append(self._parse_for(payload, position))
                    continue
                if kind != "expr":
                    label = {
                        "else": "{else}",
                        "else-if": "{else if}",
                        "/if": "{/if}",
                        "/for": "{/for}",
                    }[kind]
                    if expected_tag is None:
                        raise JabuxError(f"{label} não fecha este bloco", position)
                    owner = "<>" if expected_tag == "" else f"<{expected_tag}>"
                    raise JabuxError(
                        f"{label} fecha um bloco que começou fora de {owner}",
                        position,
                    )
                children.append(Expression(payload, position))
                continue

            text_start = self.index
            while (
                self.index < len(self.source)
                and self.source[self.index] not in "<{"
            ):
                self.index += 1
            children.append(Text(self.source[text_start : self.index]))

        if expected_tag is None:
            raise JabuxError("bloco `{...}` sem fechar", owner)
        if expected_tag == "":
            raise JabuxError("fragmento `<>` sem fechar", owner)
        raise JabuxError(f"tag <{expected_tag}> sem fechar", owner)

    # -- blocos de controle --------------------------------------------

    def _parse_if(self, condition: str, position: int) -> IfBlock:
        children, term = self._parse_children(
            frozenset({"else", "else-if", "/if"}), None, position
        )
        if term is None:
            raise JabuxError("{if} sem fechar", position)
        if term.kind == "/if":
            return IfBlock(condition, children, None, position)
        if term.kind == "else":
            else_children, term2 = self._parse_children(
                frozenset({"/if"}), None, position
            )
            if term2 is None:
                raise JabuxError("{if} sem fechar", position)
            return IfBlock(condition, children, else_children, position)
        nested = self._parse_if(term.payload, term.position)
        return IfBlock(condition, children, [nested], position)

    def _parse_for(self, payload: str, position: int) -> ForBlock:
        match = re.fullmatch(
            r"([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)?)"
            r"\s+in\s+(.+)",
            payload.strip(),
            re.S,
        )
        if not match:
            raise JabuxError(
                "use `{for item in itens}` (ou `{for i, item in itens}`)", position
            )
        children, term = self._parse_children(frozenset({"/for"}), None, position)
        if term is None:
            raise JabuxError("{for} sem fechar", position)
        return ForBlock(match.group(1), match.group(2).strip(), children, position)


# --------------------------------------------------------------------------
# Assinaturas de funções (para validar componentes)
# --------------------------------------------------------------------------


def _find_matching(source: str, start: int, opening: str, closing: str) -> int:
    depth = 0
    index = start
    while index < len(source):
        comment_end = _skip_comment(source, index)
        if comment_end != index:
            index = comment_end
            continue
        if source[index] in "\"'":
            index = _skip_string(source, index)
            continue
        if source[index] == opening:
            depth += 1
        elif source[index] == closing:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def _split_parameters(source: str, fn_name: str, position: int) -> list[str]:
    if not source.strip():
        return []
    values: list[str] = []
    start = 0
    depths = {"(": 0, "[": 0, "{": 0}
    pairs = {")": "(", "]": "[", "}": "{"}
    index = 0
    while index < len(source):
        comment_end = _skip_comment(source, index)
        if comment_end != index:
            index = comment_end
            continue
        if source[index] in "\"'":
            index = _skip_string(source, index)
            continue
        if source[index] in depths:
            depths[source[index]] += 1
        elif source[index] in pairs:
            depths[pairs[source[index]]] -= 1
        elif source[index] == "," and not any(depths.values()):
            values.append(source[start:index].strip())
            start = index + 1
        index += 1
    values.append(source[start:].strip())

    names: list[str] = []
    for value in values:
        match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*:", value)
        if not match:
            raise JabuxError(
                f"não consegui ler o parâmetro '{value}' de `fn {fn_name}` "
                "(todo parâmetro precisa de tipo: `nome: tipo`)",
                position,
            )
        names.append(match.group(1))
    return names


def _function_parameters(source: str) -> dict[str, list[str]]:
    functions: dict[str, list[str]] = {}
    index = 0
    while index < len(source):
        comment_end = _skip_comment(source, index)
        if comment_end != index:
            index = comment_end
            continue
        if source[index] in "\"'":
            index = _skip_string(source, index)
            continue

        if source.startswith("fn", index):
            before_ok = index == 0 or source[index - 1] not in IDENT_PART
            after = index + 2
            after_ok = after == len(source) or source[after] not in IDENT_PART
            if before_ok and after_ok:
                cursor = _skip_space(source, after)
                if cursor < len(source) and source[cursor] in IDENT_START:
                    name, cursor = _read_identifier(source, cursor)
                    cursor = _skip_space(source, cursor)
                    if cursor < len(source) and source[cursor] == "(":
                        params_start = cursor + 1
                        params_end = _find_matching(source, cursor, "(", ")")
                        if params_end < 0:
                            raise JabuxError(
                                f"lista de parâmetros de '{name}' sem fechar", cursor
                            )
                        parameters = _split_parameters(
                            source[params_start:params_end], name, cursor
                        )
                        functions[name] = parameters
                        index = params_end + 1
                        continue
        index += 1
    return functions


# --------------------------------------------------------------------------
# Imports (para achar `escape_html` e as assinaturas de componentes)
# --------------------------------------------------------------------------


IMPORT_RE = re.compile(
    r'(?m)^[ \t]*import[ \t]+(?:"([^"\r\n]+)"|([A-Za-z_][A-Za-z0-9_./-]*))'
    r"(?:[ \t]+as[ \t]+([^\r\n]+?)|[ \t]*:[ \t]*([^\r\n]+?))?[ \t]*$"
)


def _parse_name_list(text: str) -> list[tuple[str, str | None]]:
    names: list[tuple[str, str | None]] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(
            r"([A-Za-z_][A-Za-z0-9_]*)(?:[ \t]+as[ \t]+([A-Za-z_][A-Za-z0-9_]*))?",
            part,
        )
        if match:
            names.append((match.group(1), match.group(2)))
    return names


def _scan_imports(source: str) -> list[ImportRecord]:
    records: list[ImportRecord] = []
    for match in IMPORT_RE.finditer(source):
        path = match.group(1) or match.group(2)
        alias = match.group(3)
        names_text = match.group(4)
        if alias is not None and "," in alias:
            # sintaxe antiga: `import "x" as a, b` selecionava nomes
            names_text, alias = alias, None
        names = _parse_name_list(names_text) if names_text else None
        records.append(ImportRecord(path, alias, names))
    return records


def _clean_module_path(path: str) -> str:
    path = path.replace("\\", "/").rstrip("/")
    if path.endswith(".jabu"):
        path = path[: -len(".jabu")]
    return path


def _module_basename(path: str) -> str:
    return _clean_module_path(path).rsplit("/", 1)[-1]


def _import_line(path: str, helper: str = "escape_html") -> str:
    if "/" in path:
        return f'import "{path}": {helper}'
    return f"import {path}: {helper}"


@dataclass
class EscapePlan:
    reference: str
    inject: str | None = None


def _plan_escape(
    source: str, module_path: str, helper: str = "escape_html"
) -> EscapePlan:
    """Decide como o código gerado chama um helper e se falta um import."""
    core: list[ImportRecord] = []
    hint: str | None = None
    for record in _scan_imports(source):
        path = _clean_module_path(record.path)
        base = _module_basename(path)
        if base in MODULE_NAMES:
            core.append(record)
        elif base in ("html", "htmx"):
            parent = path.rsplit("/", 1)[0] if "/" in path else ""
            if parent and _module_basename(parent) in MODULE_NAMES:
                hint = hint or parent

    for record in core:
        path = _clean_module_path(record.path)
        base = _module_basename(path)
        if record.alias:
            if "," in record.alias:
                for name, alias in _parse_name_list(record.alias):
                    if name == helper:
                        return EscapePlan(alias or helper)
            else:
                return EscapePlan(f"{record.alias}.{helper}")
        if record.names is not None:
            for name, alias in record.names:
                if name == helper:
                    return EscapePlan(alias or helper)
            return EscapePlan(helper, _import_line(path, helper))
        return EscapePlan(f"{base}.{helper}")

    target = hint or module_path
    return EscapePlan(helper, _import_line(target, helper))


def _insert_import(source: str, line: str) -> str:
    newline = "\r\n" if "\r\n" in source else "\n"
    lines = source.split(newline)
    last = -1
    for index, text in enumerate(lines):
        if re.match(r"^[ \t]*import\b", text):
            last = index
    lines.insert(last + 1 if last >= 0 else 0, line)
    return newline.join(lines)


def _resolve_module(path: str, base_dir: Path) -> Path | None:
    """Mesma ordem da Jabu: arquivo vizinho e depois `jabu_modules`."""
    clean = _clean_module_path(path.removesuffix(".jabux"))
    if clean.startswith(("std/", "jabu/")):
        return None
    for extension in (".jabux", ".jabu"):
        local = (base_dir / (clean + extension)).resolve()
        if local.is_file():
            return local
    name, _, rest = clean.partition("/")
    if name in ("", ".", ".."):
        return None
    for directory in [base_dir, *base_dir.parents]:
        package = directory / "jabu_modules" / name
        if not package.is_dir():
            continue
        if not rest:
            rest = f"{name}.jabu"
            try:
                info = json.loads((package / "jabu.json").read_text(encoding="utf-8"))
                rest = info.get("main", rest)
            except (OSError, ValueError, AttributeError):
                pass
        else:
            rest += ".jabu"
        target = package / rest
        return target.resolve() if target.is_file() else None
    return None


def _merge_imported_functions(
    source: str, source_path: Path, functions: dict[str, list[str]]
) -> None:
    """Junta as assinaturas das funções importadas, para validar `<Card>`."""
    base_dir = Path(source_path).resolve().parent
    for record in _scan_imports(source):
        resolved = _resolve_module(record.path, base_dir)
        if resolved is None:
            continue
        try:
            text = resolved.read_text(encoding="utf-8")
        except OSError:
            continue
        for name, parameters in _function_parameters(text).items():
            functions.setdefault(name, parameters)


# --------------------------------------------------------------------------
# Gerador de código
# --------------------------------------------------------------------------


def _is_component(name: str) -> bool:
    return name[0].isupper()


def _escape_text(value: str) -> str:
    return html.escape(html.unescape(value), quote=False)


def _escape_attribute(value: str) -> str:
    return html.escape(html.unescape(value), quote=True)


def _flatten(expression: str) -> str:
    """Expressões viram conteúdo de string: nada de quebra de linha."""
    return re.sub(r"[\r\n]+", " ", expression).strip()


def _raw_inner(expression: str) -> str | None:
    text = expression.strip()
    match = RAW_CALL.fullmatch(text)
    if not match or _find_matching(text, text.index("("), "(", ")") != len(text) - 1:
        return None
    return match.group(1).strip()


def _jabu_string(value: str) -> str:
    escaped: list[str] = []
    replacements = {
        "\\": "\\\\",
        '"': '\\"',
        "\n": "\\n",
        "\r": "\\r",
        "\t": "\\t",
        "{": "\\{",
        "}": "\\}",
    }
    for character in value:
        escaped.append(replacements.get(character, character))
    return '"' + "".join(escaped) + '"'


def _join_parts(parts: list[str]) -> str:
    if not parts:
        return '""'
    if len(parts) == 1:
        return parts[0]
    return "(" + " + ".join(parts) + ")"


@dataclass
class Codegen:
    functions: dict[str, list[str]]
    escape: str
    escape_used: bool = False
    safe_url: str = "safe_url"
    safe_url_used: bool = False
    builders: int = 0
    source: str = field(default="", repr=False)
    local_functions: dict[str, list[str]] = field(default_factory=dict, repr=False)
    source_path: Path | None = field(default=None, repr=False)

    def new_builder(self) -> str:
        name = f"__jx{self.builders}"
        self.builders += 1
        return name


def _has_content(children: list) -> bool:
    return any(
        not (isinstance(child, Text) and not child.value.strip())
        for child in children
    )


URL_ATTRIBUTES = {
    "href", "src", "action", "formaction", "poster", "xlink:href",
    "hx-get", "hx-post", "hx-put", "hx-patch", "hx-delete",
}


def _attribute_value(attribute: Attribute, gen: Codegen) -> str:
    if isinstance(attribute.value, Expression):
        return _flatten(attribute.value.value)
    assert isinstance(attribute.value, str)
    return _jabu_string(html.unescape(attribute.value))


def _element_attribute(attribute: Attribute, gen: Codegen) -> str:
    """Valor `{...}` de um atributo HTML: escapado, e URL também é filtrada."""
    expression = attribute.value
    assert isinstance(expression, Expression)
    inner = _raw_inner(expression.value)
    if inner is not None:
        return inner
    gen.escape_used = True
    value = f'"{{{_flatten(expression.value)}}}"'
    if attribute.name.lower() in URL_ATTRIBUTES:
        gen.safe_url_used = True
        value = f"{gen.safe_url}({value})"
    return f"{gen.escape}({value})"


def _component_call(node: Element, gen: Codegen, render_children) -> str:
    parameters = gen.functions.get(node.name)
    if parameters is None:
        raise JabuxError(
            f"componente <{node.name}> desconhecido (defina `fn {node.name}(...)` "
            "no mesmo arquivo ou importe o módulo que o define)",
            node.position,
        )

    supplied: dict[str, Attribute] = {}
    for attribute in node.attributes:
        if attribute.value is None:
            raise JabuxError(
                f"a prop '{attribute.name}' de <{node.name}> precisa de valor",
                attribute.position,
            )
        supplied[attribute.name] = attribute

    unknown = [name for name in supplied if name not in parameters]
    if unknown:
        attribute = supplied[unknown[0]]
        raise JabuxError(
            f"<{node.name}> não tem a prop '{unknown[0]}'", attribute.position
        )

    missing = [
        name
        for name in parameters
        if name not in supplied and name != CHILDREN_PARAM
    ]
    if missing:
        raise JabuxError(
            f"<{node.name}> está sem a prop: {', '.join(missing)}", node.position
        )

    has_children_param = CHILDREN_PARAM in parameters
    has_content = _has_content(node.children)
    if has_content and not has_children_param:
        raise JabuxError(
            f"<{node.name}> não aceita filhos "
            f"(adicione o parâmetro `{CHILDREN_PARAM}: str` em `fn {node.name}`)",
            node.position,
        )
    if has_content and CHILDREN_PARAM in supplied:
        raise JabuxError(
            f"<{node.name}>: '{CHILDREN_PARAM}' vem do conteúdo ou do atributo, "
            "não dos dois",
            supplied[CHILDREN_PARAM].position,
        )

    arguments: list[str] = []
    for name in parameters:
        if name == CHILDREN_PARAM:
            if CHILDREN_PARAM in supplied:
                attribute = supplied[CHILDREN_PARAM]
                if isinstance(attribute.value, Expression):
                    # valor dinâmico em `children={...}` é texto: escapa
                    arguments.append(_expression_value(attribute.value, gen))
                else:
                    arguments.append(_jabu_string(_escape_text(attribute.value)))
            elif has_content:
                arguments.append(render_children())
            else:
                arguments.append('""')
        else:
            arguments.append(_attribute_value(supplied[name], gen))
    return f"{node.name}({', '.join(arguments)})"


def _expression_value(node: Expression, gen: Codegen) -> str:
    if node.value == CHILDREN_PARAM and _inside_children_component(node.position, gen):
        return CHILDREN_PARAM
    inner = _raw_inner(node.value)
    if inner is not None:
        return inner
    gen.escape_used = True
    return f'{gen.escape}("{{{_flatten(node.value)}}}")'


def _inside_children_component(position: int, gen: Codegen) -> bool:
    declarations = [m for m in FN_RE.finditer(gen.source, 0, position)]
    if not declarations:
        return False
    name = declarations[-1].group(1)
    return CHILDREN_PARAM in gen.local_functions.get(name, [])


# -- modo expression -------------------------------------------------------


def _render_expression(node, gen: Codegen) -> str:
    if isinstance(node, Text):
        return _jabu_string(_escape_text(node.value))
    if isinstance(node, Raw):
        return _jabu_string(node.value)
    if isinstance(node, Expression):
        return _expression_value(node, gen)
    if isinstance(node, Fragment):
        return _join_parts(
            [_render_expression(child, gen) for child in node.children]
        )
    if isinstance(node, (IfBlock, ForBlock)):
        raise JabuxError(
            "{{if}} e {{for}} só funcionam quando o template é a frase inteira: "
            "use `let x = <...>` ou `return <...>`",
            node.position,
        )
    if isinstance(node, Element) and _is_component(node.name):
        return _component_call(
            node, gen, lambda: _join_parts(
                [_render_expression(child, gen) for child in node.children]
            )
        )
    return _render_element_expression(node, gen)


def _render_element_expression(node: Element, gen: Codegen) -> str:
    parts = [_jabu_string("<" + node.name)]
    for attribute in node.attributes:
        if attribute.value is None:
            parts.append(_jabu_string(" " + attribute.name))
        elif isinstance(attribute.value, str):
            safe = _escape_attribute(attribute.value)
            parts.append(_jabu_string(f' {attribute.name}="{safe}"'))
        else:
            parts.append(_jabu_string(f' {attribute.name}="'))
            parts.append(_element_attribute(attribute, gen))
            parts.append(_jabu_string('"'))

    if node.self_closing:
        parts.append(_jabu_string("/>"))
        return _join_parts(parts)

    parts.append(_jabu_string(">"))
    parts.extend(_render_expression(child, gen) for child in node.children)
    if node.name.lower() not in VOID_ELEMENTS:
        parts.append(_jabu_string(f"</{node.name}>"))
    return _join_parts(parts)


# -- modo statement --------------------------------------------------------


def _render_statements(node, gen: Codegen, out: list[str], builder: str, level: int):
    pad = "    " * level

    if isinstance(node, Text):
        out.append(f"{pad}{builder}.add({_jabu_string(_escape_text(node.value))})")
        return
    if isinstance(node, Raw):
        out.append(f"{pad}{builder}.add({_jabu_string(node.value)})")
        return
    if isinstance(node, Expression):
        out.append(f"{pad}{builder}.add({_expression_value(node, gen)})")
        return
    if isinstance(node, Fragment):
        for child in node.children:
            _render_statements(child, gen, out, builder, level)
        return
    if isinstance(node, (IfBlock, ForBlock)):
        _control_statements(node, gen, out, builder, level)
        return
    if isinstance(node, Element) and _is_component(node.name):
        _component_statements(node, gen, out, builder, level)
        return
    _element_statements(node, gen, out, builder, level)


def _control_statements(node, gen: Codegen, out: list[str], builder: str, level: int):
    pad = "    " * level
    if isinstance(node, IfBlock):
        out.append(f"{pad}if {node.condition} {{")
        for child in node.then_branch:
            _render_statements(child, gen, out, builder, level + 1)
        _else_statements(node, gen, out, builder, level)
        out.append(f"{pad}}}")
        return
    out.append(f"{pad}for {node.names} in {node.iterable} {{")
    for child in node.children:
        _render_statements(child, gen, out, builder, level + 1)
    out.append(f"{pad}}}")


def _else_statements(node: IfBlock, gen: Codegen, out: list[str], builder: str, level: int):
    """Fecha o `if` com `} else {` — ou com `} else if ... {`, encadeado."""
    if node.else_branch is None:
        return
    pad = "    " * level
    branch = node.else_branch
    if len(branch) == 1 and isinstance(branch[0], IfBlock):
        nested = branch[0]
        out.append(f"{pad}}} else if {nested.condition} {{")
        for child in nested.then_branch:
            _render_statements(child, gen, out, builder, level + 1)
        _else_statements(nested, gen, out, builder, level)
        return
    out.append(f"{pad}}} else {{")
    for child in branch:
        _render_statements(child, gen, out, builder, level + 1)


def _element_statements(
    node: Element, gen: Codegen, out: list[str], builder: str, level: int
) -> None:
    pad = "    " * level
    pending = "<" + node.name

    def flush():
        nonlocal pending
        if pending:
            out.append(f"{pad}{builder}.add({_jabu_string(pending)})")
            pending = ""

    for attribute in node.attributes:
        if attribute.value is None:
            pending += " " + attribute.name
        elif isinstance(attribute.value, str):
            safe = _escape_attribute(attribute.value)
            pending += f' {attribute.name}="{safe}"'
        else:
            pending += f' {attribute.name}="'
            flush()
            out.append(
                f"{pad}{builder}.add({_element_attribute(attribute, gen)})"
            )
            pending = '"'

    if node.self_closing:
        pending += "/>"
        flush()
        return

    pending += ">"
    flush()

    for child in node.children:
        _render_statements(child, gen, out, builder, level)

    if node.name.lower() not in VOID_ELEMENTS:
        out.append(f"{pad}{builder}.add({_jabu_string(f'</{node.name}>')})")


def _component_statements(
    node: Element, gen: Codegen, out: list[str], builder: str, level: int
) -> None:
    pad = "    " * level
    lines: list[str] = []

    def render_children() -> str:
        nested = gen.new_builder()
        lines.append(f"{pad}var {nested}: [str] = []")
        for child in node.children:
            _render_statements(child, gen, lines, nested, level)
        return f'{nested}.join("")'

    call = _component_call(node, gen, render_children)
    lines.append(f"{pad}{builder}.add({call})")
    out.extend(lines)


def _render_statement(node, gen: Codegen, prefix: str, base_indent: str) -> str:
    builder = gen.new_builder()
    lines: list[str] = [f"var {builder}: [str] = []"]
    _render_statements(node, gen, lines, builder, 1)
    lines.append(f'{prefix}{builder}.join("")')
    return lines[0] + "\n" + "\n".join(base_indent + line for line in lines[1:])


# --------------------------------------------------------------------------
# Varredura por templates
# --------------------------------------------------------------------------


def _is_template_start(source: str, index: int) -> bool:
    if index >= len(source) or source[index] != "<":
        return False
    if index + 1 >= len(source):
        return False
    following = source[index + 1]
    return following in IDENT_START or following == ">"


def _read_word_back(source: str, index: int) -> tuple[str, int]:
    """Lê uma palavra para trás; `index` aponta para o último caractere."""
    end = index + 1
    while index >= 0 and source[index] in IDENT_PART:
        index -= 1
    return source[index + 1 : end], index


def _declaration_start(source: str, equals: int) -> int | None:
    """Acha o `let`/`var` de `let x = <...>` (ou `let x: str = <...>`).

    Devolve None quando o `=` não é uma declaração, como em `f(x = 1)`.
    """
    index = equals - 1
    while index >= 0 and source[index] in " \t":
        index -= 1
    if index < 0 or source[index] not in IDENT_PART:
        return None
    _, index = _read_word_back(source, index)
    while index >= 0 and source[index] in " \t":
        index -= 1

    if index >= 0 and source[index] == ":":
        # tem anotação de tipo: `let x: str = ...`
        index -= 1
        while index >= 0 and source[index] in " \t":
            index -= 1
        if index < 0 or source[index] not in IDENT_PART:
            return None
        _, index = _read_word_back(source, index)
        while index >= 0 and source[index] in " \t":
            index -= 1

    if index < 0 or source[index] not in IDENT_PART:
        return None
    keyword, index = _read_word_back(source, index)
    if keyword not in ("let", "var"):
        return None
    return index + 1


def _find_templates(source: str):
    """Produz (inicio_frase, inicio_template, fim, nó, modo)."""
    index = 0
    total = len(source)
    while index < total:
        comment_end = _skip_comment(source, index)
        if comment_end != index:
            index = comment_end
            continue
        if source[index] in "\"'":
            index = _skip_string(source, index)
            continue

        character = source[index]
        if character in IDENT_START:
            start = index
            index += 1
            while index < total and source[index] in IDENT_PART:
                index += 1
            if source[start:index] == "return":
                cursor = _skip_space(source, index)
                if _is_template_start(source, cursor):
                    node, end = TemplateParser(source, cursor).parse()
                    yield start, cursor, end, node, "statement"
                    index = end
            continue

        if character == "=":
            before = source[index - 1] if index > 0 else ""
            after = source[index + 1] if index + 1 < total else ""
            if before not in "=<>!" and after != "=":
                cursor = _skip_space(source, index + 1)
                if _is_template_start(source, cursor):
                    declaration = _declaration_start(source, index)
                    node, end = TemplateParser(source, cursor).parse()
                    if declaration is not None:
                        yield declaration, cursor, end, node, "statement"
                    else:
                        yield cursor, cursor, end, node, "expression"
                    index = end
                    continue
            index += 1
            continue

        if character in "(,":
            cursor = _skip_space(source, index + 1)
            if _is_template_start(source, cursor):
                node, end = TemplateParser(source, cursor).parse()
                yield cursor, cursor, end, node, "expression"
                index = end
                continue

        index += 1


# --------------------------------------------------------------------------
# Compilação
# --------------------------------------------------------------------------


def compile_source(
    source: str,
    *,
    source_path: str | Path | None = None,
    module_path: str = "jabux",
) -> str:
    """Compila o código `.jabux` para Jabu puro.

    `source_path` permite resolver `import`s relativos (para pegar as
    assinaturas dos componentes importados). `module_path` é o caminho usado
    no import automático de `escape_html`, quando for preciso.
    """
    functions = _function_parameters(source)
    local_functions = dict(functions)
    resolved_path = Path(source_path) if source_path is not None else None
    if resolved_path is not None:
        _merge_imported_functions(source, resolved_path, functions)

    plan = _plan_escape(source, module_path)
    url_plan = _plan_escape(source, module_path, "safe_url")
    gen = Codegen(
        functions=functions,
        escape=plan.reference,
        safe_url=url_plan.reference,
        source=source,
        local_functions=local_functions,
        source_path=resolved_path,
    )

    replacements: list[tuple[int, int, str]] = []
    for statement_start, template_start, end, node, mode in _find_templates(source):
        if mode == "statement":
            line_start = source.rfind("\n", 0, statement_start) + 1
            indent = source[line_start:statement_start]
            base_indent = indent if indent and indent.isspace() else ""
            prefix = source[statement_start:template_start]
            replacement = _render_statement(node, gen, prefix, base_indent)
        else:
            replacement = _render_expression(node, gen)
        replacements.append((statement_start, end, replacement))

    result = source
    for start, end, replacement in reversed(replacements):
        result = result[:start] + replacement + result[end:]

    if url_plan.inject and gen.safe_url_used:
        result = _insert_import(result, url_plan.inject)
    if plan.inject and gen.escape_used:
        result = _insert_import(result, plan.inject)
    return result


def _format_error(path: Path, source: str, error: JabuxError) -> str:
    line = source.count("\n", 0, error.position) + 1
    line_start = source.rfind("\n", 0, error.position) + 1
    column = error.position - line_start + 1
    return f"{path}:{line}:{column}: error: {error}"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _auto_module_path(output: Path) -> str:
    """Caminho do `jabux.jabu` relativo ao arquivo gerado."""
    start = output.resolve().parent
    for directory in [start, *start.parents]:
        for name in MODULE_NAMES:
            target = directory / f"{name}.jabu"
            if target.is_file():
                relative = Path(os.path.relpath(target, start)).as_posix()
                return relative[: -len(".jabu")]
    return "jabux"


def _find_jabu() -> str | None:
    found = shutil.which("jabu")
    if found:
        return found
    for name in ("jabu.exe", "jabu"):
        candidate = Path.home() / ".jabu" / "bin" / name
        if candidate.is_file():
            return str(candidate)
    return None


def _read_source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _build(source_path: Path, output_path: Path, module_path: str) -> bool:
    try:
        source = _read_source(source_path)
    except OSError as error:
        print(f"jabux: {error}", file=sys.stderr)
        return False
    try:
        generated = compile_source(
            source, source_path=source_path, module_path=module_path
        )
    except JabuxError as error:
        print(_format_error(source_path, source, error), file=sys.stderr)
        return False
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(generated, encoding="utf-8", newline="\n")
    except OSError as error:
        print(f"jabux: {error}", file=sys.stderr)
        return False
    print(f"compilado {source_path} -> {output_path}")
    return True


SKIPPED_DIRS = {"build", "jabu_modules", "__pycache__", "node_modules"}


def _project_root(path: Path) -> Path:
    start = path.resolve()
    start = start if start.is_dir() else start.parent
    for directory in [start, *start.parents]:
        if (directory / "jabu.json").is_file():
            return directory
    return Path.cwd().resolve()


def _project_files(root: Path) -> list[Path]:
    found = []
    for directory, folders, files in os.walk(root):
        folders[:] = sorted(
            f for f in folders if f not in SKIPPED_DIRS and not f.startswith(".")
        )
        found += [Path(directory) / f for f in sorted(files) if f.endswith((".jabu", ".jabux"))]
    return found


def _default_output(source_path: Path, root: Path) -> Path:
    try:
        relative = source_path.resolve().relative_to(root)
    except ValueError:
        relative = Path(source_path.name)
    return Path(os.path.relpath(root / "build" / relative.with_suffix(".jabu")))


def _entry(source: Path) -> Path:
    """Aceita um arquivo ou uma pasta (usa o "main" do jabu.json, ou main.jabux)."""
    if not source.is_dir():
        return source
    name = "main.jabux"
    try:
        info = json.loads((source / "jabu.json").read_text(encoding="utf-8"))
        name = str(Path(info.get("main", name)).with_suffix(".jabux"))
    except (OSError, ValueError, AttributeError):
        pass
    return source / name


def _build_all(args: argparse.Namespace) -> tuple[bool, Path]:
    """Compila o arquivo pedido e todos os outros do projeto, espelhados em build/."""
    source_path = _entry(Path(args.source))
    root = _project_root(source_path)
    output_path = Path(args.out) if args.out else _default_output(source_path, root)
    module_path = args.module_path or _auto_module_path(output_path)
    ok = _build(source_path, output_path, module_path)
    if args.out:
        return ok, output_path
    for other in _project_files(root):
        if other.resolve() == source_path.resolve():
            continue
        target = _default_output(other, root)
        if other.suffix == ".jabux":
            ok = _build(other, target, args.module_path or _auto_module_path(target)) and ok
        elif not other.with_suffix(".jabux").is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(other, target)
    return ok, output_path


def _snapshot(source: Path) -> dict[Path, float]:
    result = {}
    for path in _project_files(_project_root(_entry(source))):
        try:
            result[path] = path.stat().st_mtime
        except OSError:
            pass
    return result


def _cmd_build(args: argparse.Namespace) -> int:
    ok, _ = _build_all(args)
    return 0 if ok else 1


def _cmd_watch(args: argparse.Namespace) -> int:
    _build_all(args)
    print("[jabux] observando o projeto (Ctrl+C encerra)")
    last = _snapshot(Path(args.source))
    try:
        while True:
            time.sleep(0.4)
            current = _snapshot(Path(args.source))
            if current != last:
                last = current
                _build_all(args)
    except KeyboardInterrupt:
        print("\n[jabux] encerrando")
        return 0


STARTER = {
    "jabu.json": """{{
  "name": "{name}",
  "version": "0.1.0",
  "main": "main.jabux",
  "dependencies": {{
    "jabux": "{version}"
  }}
}}
""",
    "components/layout.jabux": """import "jabux/html": page

pub fn Layout(titulo: str, children: str): str {{
    let corpo = <>
        <nav><a href="/">Início</a></nav>
        {{children}}
    </>
    return page(titulo, corpo)
}}
""",
    "main.jabux": """import jabu/http: Request, Response, serve, get, html
import jabu/env
import "components/layout": Layout

fn home(req: Request): Response {{
    let nome = req.query.get("nome") ?? "mundo"
    return html(200, <Layout titulo="{name}">
        <h1>Olá, {{nome}}!</h1>
    </Layout>)
}}

fn main() {{
    let porta = (env.get("PORT") ?? "8080").to_int() catch 8080
    serve(porta, [get("/", home)]) catch e {{
        print(e)
    }}
}}
""",
    ".gitignore": "build/\njabu_modules/\n.env\n.env.*\n",
}


def _cmd_new(args: argparse.Namespace) -> int:
    folder = Path(args.folder)
    if folder.exists() and any(folder.iterdir()):
        print(f"jabux: a pasta {folder} não está vazia", file=sys.stderr)
        return 1
    name = re.sub(r"[^a-z0-9_]", "_", folder.resolve().name.lower())
    if not name[:1].isalpha():
        name = "site"
    version = json.loads(
        (Path(__file__).with_name("jabu.json")).read_text(encoding="utf-8")
    )["version"]
    for relative, content in STARTER.items():
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        text = content if relative == ".gitignore" else content.format(name=name, version=version)
        target.write_text(text, encoding="utf-8", newline="\n")
    print(f"projeto criado em {folder}. Agora:")
    print(f"  cd {folder}")
    print("  jabu install")
    print("  jabu run jabu_modules/jabux/bin/jabux.jabu build .")
    print("  jabu run build/main.jabu")
    return 0


def _start_server(jabu: str, output_path: Path, port: int) -> subprocess.Popen:
    environment = os.environ.copy()
    environment["PORT"] = str(port)
    kwargs: dict = {"env": environment}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([jabu, "run", str(output_path)], **kwargs)


def _stop_server(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
        )
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)


def _port_is_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        return listener.connect_ex(("127.0.0.1", port)) == 0


def _cmd_serve(args: argparse.Namespace) -> int:
    port = args.port
    if not 1 <= port <= 65535:
        print("jabux: a porta precisa estar entre 1 e 65535", file=sys.stderr)
        return 2
    if _port_is_in_use(port):
        print(
            f"jabux: a porta {port} já está em uso; escolha outra com --port",
            file=sys.stderr,
        )
        return 1

    jabu = args.jabu or _find_jabu()
    if not jabu:
        print(
            "jabux: não achei o `jabu` na PATH (use --jabu ou instale em ~/.jabu)",
            file=sys.stderr,
        )
        return 1

    process: subprocess.Popen | None = None
    ok, output_path = _build_all(args)
    if ok:
        process = _start_server(jabu, output_path, port)
        print(f"[jabux] http://localhost:{port}  (Ctrl+C encerra)")
    else:
        print("[jabux] corrija o erro; o watch continua ligado")

    last = _snapshot(Path(args.source))
    try:
        while True:
            time.sleep(0.4)
            current = _snapshot(Path(args.source))
            if current == last:
                continue
            last = current
            ok, output_path = _build_all(args)
            if not ok:
                print("[jabux] erro na compilação; o servidor continua no ar")
                continue
            _stop_server(process)
            process = _start_server(jabu, output_path, port)
            print(f"[jabux] reiniciado em http://localhost:{port}")
    except KeyboardInterrupt:
        print("\n[jabux] encerrando")
        _stop_server(process)
        return 0


def main(argv: list[str] | None = None) -> int:
    # a saída pode ser redirecionada (pipe/arquivo): queremos ver na hora
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass

    parser = argparse.ArgumentParser(
        prog="jabux", description="compilador de templates JabuX (.jabux)"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("source", type=Path, help="arquivo .jabux")
        sub.add_argument("-o", "--out", type=Path, help="arquivo .jabu de saída")
        sub.add_argument(
            "--module-path",
            help='caminho do import automático (padrão: relativo ao arquivo gerado)',
        )

    build = subparsers.add_parser("build", help="compila uma vez")
    common(build)
    build.set_defaults(handler=_cmd_build)

    watch = subparsers.add_parser("watch", help="compila de novo a cada mudança")
    common(watch)
    watch.set_defaults(handler=_cmd_watch)

    serve = subparsers.add_parser(
        "serve", help="compila, roda com `jabu run` e reinicia a cada mudança"
    )
    common(serve)
    serve.add_argument("--port", type=int, default=8080, help="PORTA do servidor")
    serve.add_argument("--jabu", help="caminho do executável jabu")
    serve.set_defaults(handler=_cmd_serve)

    new = subparsers.add_parser("new", help="cria um projeto novo")
    new.add_argument("folder", help="pasta do projeto")
    new.set_defaults(handler=_cmd_new)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
