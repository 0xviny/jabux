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
# Extensão antiga recusada no build: o arquivo é nomeado e o build para,
# pra nenhuma página sumir em silêncio. A sintaxe continua a mesma,
# só muda a extensão para .jabux.
EXTENSAO_RECUSADA = ".tsx"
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
    if text.startswith("/*") and text.endswith("*/"):
        return "comment", ""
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
    if match and "{" not in match.group(1):
        return "if", match.group(1).strip()
    match = re.fullmatch(r"for\s+(.+)", text, re.S)
    if match:
        return "for", match.group(1).strip()
    return "expr", text


def _is_event_attribute(name: str) -> bool:
    """`onclick`, `onClick`, `onsubmit`...: atributo de evento do HTML.

    Qualquer `on*` em elemento HTML é erro de compilação, literal ou
    dinâmico: o JabuX não gera JavaScript (interação é hx-* ou formulário).
    Em componente, `onClick` continua sendo só o nome de uma prop.
    """
    return (
        len(name) > 2
        and name[:2].lower() == "on"
        and name[2].isalpha()
    )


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
            if not name[0].isupper() and _is_event_attribute(attribute_name):
                raise JabuxError(
                    f"atributo '{attribute_name}' não é permitido: o JabuX não "
                    "gera JavaScript; use hx-* (ex.: hx-post=\"/rota\" "
                    "hx-target=\"#alvo\") ou um formulário com action e method",
                    attribute_position,
                )
            seen_name = attribute_name
            if not name[0].isupper():
                seen_name = {"className": "class", "htmlFor": "for"}.get(
                    attribute_name, attribute_name
                )
            if seen_name in seen_attributes:
                raise JabuxError(
                    f"atributo '{attribute_name}' repetido", attribute_position
                )
            seen_attributes.add(seen_name)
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
                if kind == "comment":
                    continue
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
        if re.match(r"let\b", condition) and not re.fullmatch(
            r"let\s+[A-Za-z_][A-Za-z0-9_]*\s*=(?!=)\s*\S.*", condition, re.S
        ):
            raise JabuxError(
                "use `{if let nome = expressao}` para abrir um opcional",
                position,
            )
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


def _split_parameters(
    source: str, fn_name: str, position: int, html_names: set[str] | None = None
) -> list[str]:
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
        default = _parameter_default(value)
        equals = _parameter_equals(value)
        type_end = equals if equals >= 0 else len(value)
        type_text = value[match.end() : type_end].strip()
        # A entrada viaja como "nome" + "?" (tipo opcional) + "#Html"
        # (tipo Html) + "=padrão", para o gerador saber o que fazer
        # quando a prop é omitida e se precisa embrulhar em Html.
        entry = match.group(1)
        if type_text.endswith("?"):
            entry += "?"
            type_text = type_text[:-1].strip()
        if (
            type_text == "Html"
            or type_text.endswith(".Html")
            or type_text in (html_names or set())
        ):
            entry += "#Html"
        if default is not None:
            entry += f"={default}"
        names.append(entry)
    return names


def _parameter_equals(value: str) -> int:
    """Posição do `=` de `nome: tipo = padrão`, ou -1 se não houver."""
    depths = {"(": 0, "[": 0, "{": 0}
    pairs = {")": "(", "]": "[", "}": "{"}
    index = 0
    while index < len(value):
        comment_end = _skip_comment(value, index)
        if comment_end != index:
            index = comment_end
            continue
        if value[index] in "\"'":
            index = _skip_string(value, index)
            continue
        if value[index] in depths:
            depths[value[index]] += 1
        elif value[index] in pairs:
            depths[pairs[value[index]]] -= 1
        elif (
            value[index] == "="
            and not any(depths.values())
            and value[index + 1 : index + 2] != "="
            and value[index - 1] not in "=<>!"
        ):
            return index
        index += 1
    return -1


def _parameter_default(value: str) -> str | None:
    """O valor padrão de `nome: tipo = padrão`, ou None se não houver."""
    equals = _parameter_equals(value)
    if equals < 0:
        return None
    return value[equals + 1 :].strip()


def _param_name(entry: str) -> str:
    match = re.match(r"[A-Za-z_][A-Za-z0-9_]*", entry)
    return match.group(0) if match else entry


def _param_default(entry: str) -> str | None:
    if "=" not in entry:
        return None
    return entry.split("=", 1)[1]


def _param_optional(entry: str) -> bool:
    """Tipo opcional (`nome: str?`): prop omitida vira `none`."""
    return "?" in entry.split("=", 1)[0]


def _param_is_html(entry: str) -> bool:
    """Tipo `Html`: filhos/prop são embrulhados e nunca re-escapados."""
    return "#Html" in entry.split("=", 1)[0]


def _html_type_names(source: str) -> set[str]:
    """Nomes locais do tipo `Html` neste arquivo (`Html as H` vira {"H"})."""
    names: set[str] = set()
    for record in _scan_imports(source):
        if _module_basename(record.path) not in MODULE_NAMES:
            continue
        for name, alias in record.names or []:
            if name == "Html":
                names.add(alias or name)
    return names


def _function_parameters(source: str) -> dict[str, list[str]]:
    html_names = _html_type_names(source)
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
                            source[params_start:params_end], name, cursor, html_names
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
    for suffix in (".jabu", ".jabux"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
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
    clean = _clean_module_path(path)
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
    html_wrap: str = "html_confiavel"
    html_wrap_used: bool = False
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


BOOLEAN_ATTRIBUTES = {
    "disabled", "checked", "selected", "readonly", "required", "autofocus",
    "autoplay", "controls", "loop", "muted", "open", "hidden", "multiple",
    "novalidate", "formnovalidate", "async", "defer",
}


def _boolean_attribute(attribute: Attribute) -> str | None:
    """`disabled={expr}` estilo React: o atributo só entra se for verdade."""
    if attribute.name.lower() not in BOOLEAN_ATTRIBUTES:
        return None
    if not isinstance(attribute.value, Expression):
        return None
    if _raw_inner(attribute.value.value) is not None:
        return None
    expr = _flatten(attribute.value.value)
    return f'(if {expr} {{ " {_html_attribute_name(attribute.name)}" }} else {{ "" }})'


URL_ATTRIBUTES = {
    "href", "src", "action", "formaction", "poster", "xlink:href",
    "hx-get", "hx-post", "hx-put", "hx-patch", "hx-delete",
}


def _html_attribute_name(name: str) -> str:
    """Sintaxe React em elemento HTML: `className`/`htmlFor` viram HTML."""
    return {"className": "class", "htmlFor": "for"}.get(name, name)


def _attribute_value(attribute: Attribute, gen: Codegen) -> str:
    if attribute.value is None:
        return "true"  # prop booleana curta: <Button disabled />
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
        if attribute.name == "key":
            continue  # key é só identidade na lista, não vira prop
        supplied[attribute.name] = attribute

    parameter_names = [_param_name(entry) for entry in parameters]
    unknown = [name for name in supplied if name not in parameter_names]
    if unknown:
        attribute = supplied[unknown[0]]
        raise JabuxError(
            f"<{node.name}> não tem a prop '{unknown[0]}'", attribute.position
        )

    missing = [
        _param_name(entry)
        for entry in parameters
        if _param_name(entry) not in supplied
        and _param_name(entry) != CHILDREN_PARAM
        and _param_default(entry) is None
        and not _param_optional(entry)
    ]
    if missing:
        raise JabuxError(
            f"<{node.name}> está sem a prop: {', '.join(missing)}", node.position
        )

    has_children_param = CHILDREN_PARAM in parameter_names
    has_content = _has_content(node.children)
    if has_content and not has_children_param:
        raise JabuxError(
            f"<{node.name}> não aceita filhos "
            f"(adicione o parâmetro `{CHILDREN_PARAM}: str` ou "
            f"`{CHILDREN_PARAM}: Html` em `fn {node.name}`)",
            node.position,
        )
    if has_content and CHILDREN_PARAM in supplied:
        raise JabuxError(
            f"<{node.name}>: '{CHILDREN_PARAM}' vem do conteúdo ou do atributo, "
            "não dos dois",
            supplied[CHILDREN_PARAM].position,
        )

    arguments: list[str] = []
    for entry in parameters:
        name = _param_name(entry)
        is_html = _param_is_html(entry)
        if name == CHILDREN_PARAM:
            if CHILDREN_PARAM in supplied:
                attribute = supplied[CHILDREN_PARAM]
                if is_html:
                    arguments.append(
                        _html_attribute_value(attribute, gen, node.name, name)
                    )
                elif isinstance(attribute.value, Expression):
                    # valor dinâmico em `children={...}` é texto: escapa
                    arguments.append(_expression_value(attribute.value, gen))
                elif attribute.value is None:
                    raise JabuxError(
                        f"<{node.name}>: a prop '{name}' precisa de valor "
                        f'(use {name}={{...}} ou {name}="...")',
                        attribute.position,
                    )
                else:
                    arguments.append(_jabu_string(_escape_text(attribute.value)))
            elif has_content:
                rendered = render_children()
                arguments.append(_wrap_html(gen, rendered) if is_html else rendered)
            elif _param_default(entry) is not None:
                arguments.append(_flatten(_param_default(entry) or '""'))
            elif _param_optional(entry):
                arguments.append("none")
            elif is_html:
                arguments.append(_wrap_html(gen, '""'))
            else:
                arguments.append('""')
        elif name in supplied:
            if is_html:
                arguments.append(
                    _html_attribute_value(supplied[name], gen, node.name, name)
                )
            else:
                arguments.append(_attribute_value(supplied[name], gen))
        elif _param_default(entry) is not None:
            # prop omitida com valor padrão na assinatura
            arguments.append(_flatten(_param_default(entry) or '""'))
        elif _param_optional(entry):
            # prop opcional omitida (`nome: str?`): passa `none`
            arguments.append("none")
        else:
            arguments.append('""')
    return f"{node.name}({', '.join(arguments)})"


def _wrap_html(gen: Codegen, inner: str) -> str:
    """Embrulha HTML já renderizado no tipo `Html` (`html_confiavel`)."""
    gen.html_wrap_used = True
    return f"{gen.html_wrap}({inner})"


def _html_attribute_value(
    attribute: Attribute, gen: Codegen, component: str, name: str
) -> str:
    """Valor de prop `Html`: expressão passa direto (já é Html, nunca
    re-escapa); texto literal é escapado e embrulhado."""
    if attribute.value is None:
        raise JabuxError(
            f"<{component}>: a prop '{name}' do tipo Html precisa de valor "
            f'(use {name}={{...}} ou {name}="...")',
            attribute.position,
        )
    if isinstance(attribute.value, Expression):
        return _flatten(attribute.value.value)
    return _wrap_html(gen, _jabu_string(_escape_text(attribute.value)))


def _expression_value(node: Expression, gen: Codegen) -> str:
    kind = _enclosing_param_kind(node.value, node.position, gen)
    if kind == "html":
        # parâmetro `Html` já é HTML pronto: entra cru via `.valor`
        return f"{node.value}.valor"
    if kind == "children":
        return CHILDREN_PARAM
    inner = _raw_inner(node.value)
    if inner is not None:
        if _enclosing_param_kind(inner, node.position, gen) == "html":
            return f"{inner}.valor"
        return inner
    gen.escape_used = True
    return f'{gen.escape}("{{{_flatten(node.value)}}}")'


def _enclosing_param_kind(name: str, position: int, gen: Codegen) -> str:
    """Como tratar `{nome}` dentro da `fn` que envolve o template:
    "html" (parâmetro `Html`), "children" (`children: str`, já
    renderizado) ou "" (expressão comum, escapada)."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        return ""
    declarations = [m for m in FN_RE.finditer(gen.source, 0, position)]
    if not declarations:
        return ""
    fn_name = declarations[-1].group(1)
    for entry in gen.local_functions.get(fn_name, []):
        if _param_name(entry) == name:
            if _param_is_html(entry):
                return "html"
            if name == CHILDREN_PARAM:
                return "children"
            return ""
    return ""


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
        if attribute.name == "key":
            continue
        attr_name = _html_attribute_name(attribute.name)
        boolean = _boolean_attribute(attribute)
        if boolean is not None:
            parts.append(boolean)
        elif attribute.value is None:
            parts.append(_jabu_string(" " + attr_name))
        elif isinstance(attribute.value, str):
            safe = _escape_attribute(attribute.value)
            parts.append(_jabu_string(f' {attr_name}="{safe}"'))
        else:
            parts.append(_jabu_string(f' {attr_name}="'))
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
        if attribute.name == "key":
            continue
        attr_name = _html_attribute_name(attribute.name)
        boolean = _boolean_attribute(attribute)
        if boolean is not None:
            flush()
            out.append(f"{pad}{builder}.add({boolean})")
        elif attribute.value is None:
            pending += " " + attr_name
        elif isinstance(attribute.value, str):
            safe = _escape_attribute(attribute.value)
            pending += f' {attr_name}="{safe}"'
        else:
            pending += f' {attr_name}="'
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


def _plan_response_html(source: str) -> EscapePlan:
    """Como chamar `http.html` para converter template em Response."""
    html_conflict = False
    for record in _scan_imports(source):
        if _clean_module_path(record.path) == "jabu/http":
            if record.alias:
                return EscapePlan(f"{record.alias}.html")
            if record.names is not None:
                for name, alias in record.names:
                    if name == "html":
                        return EscapePlan(alias or name)
            else:
                return EscapePlan(f"{_module_basename(record.path)}.html")
        if record.names:
            for name, alias in record.names:
                if name == "html" or alias == "html":
                    html_conflict = True
    if html_conflict:
        alias = "JxHttp"
        while alias in source:
            alias += "X"
        return EscapePlan(f"{alias}.html", f"import jabu/http as {alias}")
    return EscapePlan("html", "import jabu/http: html")


def _is_response_return(source: str, position: int, templates: list) -> bool:
    """O `return <...>` está numa função que devolve Response?"""
    if source[position : position + 6] != "return":
        return False
    candidate = -1
    index = 0
    template_index = 0
    while index < position:
        if template_index < len(templates):
            template = templates[template_index]
            if index == template[1] and template[2] > index:
                index = template[2]
                template_index += 1
                continue
            if template[2] <= index:
                template_index += 1
                continue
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
            after_ok = after >= len(source) or source[after] not in IDENT_PART
            if before_ok and after_ok:
                candidate = index
                index = after
                continue
        index += 1
    if candidate < 0:
        return False
    compact = ""
    index = candidate
    while index < position and source[index] != "{":
        if not source[index].isspace():
            compact += source[index]
        index += 1
    return "):Response" in compact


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
    html_plan = _plan_escape(source, module_path, "html_confiavel")
    gen = Codegen(
        functions=functions,
        escape=plan.reference,
        safe_url=url_plan.reference,
        html_wrap=html_plan.reference,
        source=source,
        local_functions=local_functions,
        source_path=resolved_path,
    )

    response_plan = _plan_response_html(source)
    response_used = False
    templates = list(_find_templates(source))
    replacements: list[tuple[int, int, str]] = []
    for statement_start, template_start, end, node, mode in templates:
        if mode == "statement":
            line_start = source.rfind("\n", 0, statement_start) + 1
            indent = source[line_start:statement_start]
            base_indent = indent if indent and indent.isspace() else ""
            prefix = source[statement_start:template_start]
            wrap_response = _is_response_return(source, statement_start, templates)
            if wrap_response:
                prefix = prefix + f"{response_plan.reference}(200, "
                response_used = True
            replacement = _render_statement(node, gen, prefix, base_indent)
            if wrap_response:
                replacement += ")"
        else:
            replacement = _render_expression(node, gen)
        replacements.append((statement_start, end, replacement))

    result = source
    for start, end, replacement in reversed(replacements):
        result = result[:start] + replacement + result[end:]

    if response_used and response_plan.inject:
        result = _insert_import(result, response_plan.inject)
    if url_plan.inject and gen.safe_url_used:
        result = _insert_import(result, url_plan.inject)
    if plan.inject and gen.escape_used:
        result = _insert_import(result, plan.inject)
    if html_plan.inject and gen.html_wrap_used:
        result = _insert_import(result, html_plan.inject)
    return result


def _format_error(path: Path, source: str, error: JabuxError) -> str:
    line = source.count("\n", 0, error.position) + 1
    line_start = source.rfind("\n", 0, error.position) + 1
    column = error.position - line_start + 1
    return f"{path}:{line}:{column}: error: {error}"


# --------------------------------------------------------------------------
# CSS + Tailwind embutido (sem Node)
#
# O motor varre os literais de classe dos fontes e gera só o CSS usado,
# no espírito do Tailwind: utilidades, variantes (hover:, dark:, md:),
# valores arbitrários (w-[320px]) e paleta de cores. Classe desconhecida
# é ignorada. O mesmo motor existe em Jabu (`tailwind.jabu`), para o CLI
# nativo; os testes comparam as duas saídas.
# --------------------------------------------------------------------------

_SPACING = {
    "0": "0px", "px": "1px", "0.5": "0.125rem", "1": "0.25rem",
    "1.5": "0.375rem", "2": "0.5rem", "2.5": "0.625rem", "3": "0.75rem",
    "3.5": "0.875rem", "4": "1rem", "5": "1.25rem", "6": "1.5rem",
    "7": "1.75rem", "8": "2rem", "9": "2.25rem", "10": "2.5rem",
    "11": "2.75rem", "12": "3rem", "14": "3.5rem", "16": "4rem",
    "20": "5rem", "24": "6rem", "28": "7rem", "32": "8rem", "36": "9rem",
    "40": "10rem", "44": "11rem", "48": "12rem", "52": "13rem",
    "56": "14rem", "60": "15rem", "64": "16rem", "72": "18rem",
    "80": "20rem", "88": "22rem", "96": "24rem",
}

_PALETTE = {
    "slate": "f8fafc f1f5f9 e2e8f0 cbd5e1 94a3b8 64748b 475569 334155 1e293b 0f172a 020617",
    "gray": "f9fafb f3f4f6 e5e7eb d1d5db 9ca3af 6b7280 4b5563 374151 1f2937 111827 030712",
    "zinc": "fafafa f4f4f5 e4e4e7 d4d4d8 a1a1aa 71717a 52525b 3f3f46 27272a 18181b 09090b",
    "neutral": "fafafa f5f5f5 e5e5e5 d4d4d4 a3a3a3 737373 525252 404040 262626 171717 0a0a0a",
    "stone": "fafaf9 f5f5f4 e7e5e4 d6d3d1 a8a29e 78716c 57534e 44403c 292524 1c1917 0c0a09",
    "red": "fef2f2 fee2e2 fecaca fca5a5 f87171 ef4444 dc2626 b91c1c 991b1b 7f1d1d 450a0a",
    "orange": "fff7ed ffedd5 fed7aa fdba74 fb923c f97316 ea580c c2410c 9a3412 7c2d12 431407",
    "amber": "fffbeb fef3c7 fde68a fcd34d fbbf24 f59e0b d97706 b45309 92400e 78350f 451a03",
    "yellow": "fefce8 fef9c3 fef08a fde047 facc15 eab308 ca8a04 a16207 854d0e 713f12 422006",
    "lime": "f7fee7 ecfccb d9f99d bef264 a3e635 84cc16 65a30d 4d7c0f 3f6212 365314 1a2e05",
    "green": "f0fdf4 dcfce7 bbf7d0 86efac 4ade80 22c55e 16a34a 15803d 166534 14532d 052e16",
    "emerald": "ecfdf5 d1fae5 a7f3d0 6ee7b7 34d399 10b981 059669 047857 065f46 064e3b 022c22",
    "teal": "f0fdfa ccfbf1 99f6e4 5eead4 2dd4bf 14b8a6 0d9488 0f766e 115e59 134e4a 042f2e",
    "cyan": "ecfeff cffafe a5f3fc 67e8f9 22d3ee 06b6d4 0891b2 0e7490 155e75 164e63 083344",
    "sky": "f0f9ff e0f2fe bae6fd 7dd3fc 38bdf8 0ea5e9 0284c7 0369a1 075985 0c4a6e 082f49",
    "blue": "eff6ff dbeafe bfdbfe 93c5fd 60a5fa 3b82f6 2563eb 1d4ed8 1e40af 1e3a8a 172554",
    "indigo": "eef2ff e0e7ff c7d2fe a5b4fc 818cf8 6366f1 4f46e5 4338ca 3730a3 312e81 1e1b4b",
    "violet": "f5f3ff ede9fe ddd6fe c4b5fd a78bfa 8b5cf6 7c3aed 6d28d9 5b21b6 4c1d95 2e1065",
    "purple": "faf5ff f3e8ff e9d5ff d8b4fe c084fc a855f7 9333ea 7e22ce 6b21a8 581c87 3b0764",
    "fuchsia": "fdf4ff fae8ff f5d0fe f0abfc e879f9 d946ef c026d3 a21caf 86198f 701a75 4a044e",
    "pink": "fdf2f8 fce7f3 fbcfe8 f9a8d4 f472b6 ec4899 db2777 be185d 9d174d 831843 500724",
    "rose": "fff1f2 ffe4e6 fecdd3 fda4af fb7185 f43f5e e11d48 be123c 9f1239 881337 4c0519",
}
_SHADES = ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950")

_FONT_SIZES = {
    "xs": ("0.75rem", "1rem"), "sm": ("0.875rem", "1.25rem"),
    "base": ("1rem", "1.5rem"), "lg": ("1.125rem", "1.75rem"),
    "xl": ("1.25rem", "1.75rem"), "2xl": ("1.5rem", "2rem"),
    "3xl": ("1.875rem", "2.25rem"), "4xl": ("2.25rem", "2.5rem"),
    "5xl": ("3rem", "1"), "6xl": ("3.75rem", "1"), "7xl": ("4.5rem", "1"),
    "8xl": ("6rem", "1"), "9xl": ("8rem", "1"),
}

_STATIC_UTILITIES = {
    # layout
    "block": "display:block", "inline-block": "display:inline-block",
    "inline": "display:inline", "flex": "display:flex",
    "inline-flex": "display:inline-flex", "grid": "display:grid",
    "inline-grid": "display:inline-grid", "hidden": "display:none",
    "contents": "display:contents", "table": "display:table",
    "static": "position:static", "fixed": "position:fixed",
    "absolute": "position:absolute", "relative": "position:relative",
    "sticky": "position:sticky", "visible": "visibility:visible",
    "invisible": "visibility:hidden", "collapse": "visibility:collapse",
    "box-border": "box-sizing:border-box", "box-content": "box-sizing:content-box",
    "float-left": "float:left", "float-right": "float:right",
    "float-none": "float:none", "clear-both": "clear:both",
    "clear-left": "clear:left", "clear-right": "clear:right",
    "clear-none": "clear:none", "overflow-auto": "overflow:auto",
    "overflow-hidden": "overflow:hidden", "overflow-visible": "overflow:visible",
    "overflow-scroll": "overflow:scroll", "overflow-x-auto": "overflow-x:auto",
    "overflow-x-hidden": "overflow-x:hidden", "overflow-y-auto": "overflow-y:auto",
    "overflow-y-hidden": "overflow-y:hidden",
    "flex-row": "flex-direction:row", "flex-row-reverse": "flex-direction:row-reverse",
    "flex-col": "flex-direction:column", "flex-col-reverse": "flex-direction:column-reverse",
    "flex-wrap": "flex-wrap:wrap", "flex-wrap-reverse": "flex-wrap:wrap-reverse",
    "flex-nowrap": "flex-wrap:nowrap", "flex-1": "flex:1 1 0%",
    "flex-auto": "flex:1 1 auto", "flex-initial": "flex:0 1 auto",
    "flex-none": "flex:none", "grow": "flex-grow:1", "grow-0": "flex-grow:0",
    "shrink": "flex-shrink:1", "shrink-0": "flex-shrink:0",
    "items-start": "align-items:flex-start", "items-end": "align-items:flex-end",
    "items-center": "align-items:center", "items-baseline": "align-items:baseline",
    "items-stretch": "align-items:stretch",
    "justify-start": "justify-content:flex-start",
    "justify-end": "justify-content:flex-end",
    "justify-center": "justify-content:center",
    "justify-between": "justify-content:space-between",
    "justify-around": "justify-content:space-around",
    "justify-evenly": "justify-content:space-evenly",
    "content-start": "align-content:flex-start", "content-end": "align-content:flex-end",
    "content-center": "align-content:center", "content-between": "align-content:space-between",
    "content-around": "align-content:space-around", "content-evenly": "align-content:space-evenly",
    "self-auto": "align-self:auto", "self-start": "align-self:flex-start",
    "self-end": "align-self:flex-end", "self-center": "align-self:center",
    "self-stretch": "align-self:stretch", "self-baseline": "align-self:baseline",
    "place-items-start": "place-items:start", "place-items-end": "place-items:end",
    "place-items-center": "place-items:center", "place-items-stretch": "place-items:stretch",
    "aspect-square": "aspect-ratio:1/1", "aspect-video": "aspect-ratio:16/9",
    "aspect-auto": "aspect-ratio:auto",
    # tipografia
    "italic": "font-style:italic", "not-italic": "font-style:normal",
    "underline": "text-decoration-line:underline",
    "overline": "text-decoration-line:overline",
    "line-through": "text-decoration-line:line-through",
    "no-underline": "text-decoration-line:none",
    "uppercase": "text-transform:uppercase", "lowercase": "text-transform:lowercase",
    "capitalize": "text-transform:capitalize", "normal-case": "text-transform:none",
    "text-left": "text-align:left", "text-center": "text-align:center",
    "text-right": "text-align:right", "text-justify": "text-align:justify",
    "font-sans": "font-family:ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,sans-serif",
    "font-serif": "font-family:ui-serif,Georgia,Cambria,'Times New Roman',serif",
    "font-mono": "font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace",
    "antialiased": "-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale",
    "truncate": "overflow:hidden;text-overflow:ellipsis;white-space:nowrap",
    "text-ellipsis": "text-overflow:ellipsis", "text-clip": "text-overflow:clip",
    "whitespace-normal": "white-space:normal", "whitespace-nowrap": "white-space:nowrap",
    "whitespace-pre": "white-space:pre", "whitespace-pre-line": "white-space:pre-line",
    "whitespace-pre-wrap": "white-space:pre-wrap",
    "break-normal": "overflow-wrap:normal;word-break:normal",
    "break-words": "overflow-wrap:break-word", "break-all": "word-break:break-all",
    "list-none": "list-style-type:none", "list-disc": "list-style-type:disc",
    "list-decimal": "list-style-type:decimal", "list-inside": "list-style-position:inside",
    "list-outside": "list-style-position:outside",
    "align-baseline": "vertical-align:baseline", "align-top": "vertical-align:top",
    "align-middle": "vertical-align:middle", "align-bottom": "vertical-align:bottom",
    "align-text-top": "vertical-align:text-top", "align-text-bottom": "vertical-align:text-bottom",
    # fundo / objetos
    "bg-fixed": "background-attachment:fixed", "bg-local": "background-attachment:local",
    "bg-scroll": "background-attachment:scroll", "bg-cover": "background-size:cover",
    "bg-contain": "background-size:contain", "bg-auto": "background-size:auto",
    "bg-center": "background-position:center", "bg-top": "background-position:top",
    "bg-bottom": "background-position:bottom", "bg-left": "background-position:left",
    "bg-right": "background-position:right", "bg-repeat": "background-repeat:repeat",
    "bg-no-repeat": "background-repeat:no-repeat",
    "bg-repeat-x": "background-repeat:repeat-x", "bg-repeat-y": "background-repeat:repeat-y",
    "object-contain": "object-fit:contain", "object-cover": "object-fit:cover",
    "object-fill": "object-fit:fill", "object-none": "object-fit:none",
    "object-scale-down": "object-fit:scale-down", "object-center": "object-position:center",
    "object-top": "object-position:top", "object-bottom": "object-position:bottom",
    "object-left": "object-position:left", "object-right": "object-position:right",
    # bordas / efeitos
    "border-solid": "border-style:solid", "border-dashed": "border-style:dashed",
    "border-dotted": "border-style:dotted", "border-double": "border-style:double",
    "border-none": "border-style:none", "outline-none": "outline:2px solid transparent;outline-offset:2px",
    "ring-inset": "--jx-ring-inset:inset",
    "shadow-sm": "box-shadow:0 1px 2px 0 rgb(0 0 0/0.05)",
    "shadow": "box-shadow:0 1px 3px 0 rgb(0 0 0/0.1),0 1px 2px -1px rgb(0 0 0/0.1)",
    "shadow-md": "box-shadow:0 4px 6px -1px rgb(0 0 0/0.1),0 2px 4px -2px rgb(0 0 0/0.1)",
    "shadow-lg": "box-shadow:0 10px 15px -3px rgb(0 0 0/0.1),0 4px 6px -4px rgb(0 0 0/0.1)",
    "shadow-xl": "box-shadow:0 20px 25px -5px rgb(0 0 0/0.1),0 8px 10px -6px rgb(0 0 0/0.1)",
    "shadow-2xl": "box-shadow:0 25px 50px -12px rgb(0 0 0/0.25)",
    "shadow-inner": "box-shadow:inset 0 2px 4px 0 rgb(0 0 0/0.05)",
    "shadow-none": "box-shadow:0 0 #0000",
    # interação
    "cursor-pointer": "cursor:pointer", "cursor-default": "cursor:default",
    "cursor-wait": "cursor:wait", "cursor-text": "cursor:text",
    "cursor-move": "cursor:move", "cursor-not-allowed": "cursor:not-allowed",
    "cursor-grab": "cursor:grab", "select-none": "user-select:none",
    "select-text": "user-select:text", "select-all": "user-select:all",
    "select-auto": "user-select:auto", "pointer-events-none": "pointer-events:none",
    "pointer-events-auto": "pointer-events:auto", "resize": "resize:both",
    "resize-none": "resize:none", "resize-x": "resize:horizontal",
    "resize-y": "resize:vertical", "appearance-none": "appearance:none",
    "sr-only": "position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border-width:0",
    "not-sr-only": "position:static;width:auto;height:auto;padding:0;margin:0;overflow:visible;clip:auto;white-space:normal",
    # transição / animação / transform
    "transition": "transition-property:color,background-color,border-color,text-decoration-color,fill,stroke,opacity,box-shadow,transform,filter,backdrop-filter;transition-timing-function:cubic-bezier(0.4,0,0.2,1);transition-duration:150ms",
    "transition-all": "transition-property:all;transition-timing-function:cubic-bezier(0.4,0,0.2,1);transition-duration:150ms",
    "transition-colors": "transition-property:color,background-color,border-color,text-decoration-color,fill,stroke;transition-timing-function:cubic-bezier(0.4,0,0.2,1);transition-duration:150ms",
    "transition-opacity": "transition-property:opacity;transition-timing-function:cubic-bezier(0.4,0,0.2,1);transition-duration:150ms",
    "transition-transform": "transition-property:transform;transition-timing-function:cubic-bezier(0.4,0,0.2,1);transition-duration:150ms",
    "transition-none": "transition-property:none",
    "ease-linear": "transition-timing-function:linear",
    "ease-in": "transition-timing-function:cubic-bezier(0.4,0,1,1)",
    "ease-out": "transition-timing-function:cubic-bezier(0,0,0.2,1)",
    "ease-in-out": "transition-timing-function:cubic-bezier(0.4,0,0.2,1)",
    "animate-none": "animation:none",
    "animate-spin": "animation:jx-spin 1s linear infinite",
    "animate-ping": "animation:jx-ping 1s cubic-bezier(0,0,0.2,1) infinite",
    "animate-pulse": "animation:jx-pulse 2s cubic-bezier(0.4,0,0.6,1) infinite",
    "animate-bounce": "animation:jx-bounce 1s infinite",
    "transform": "transform:translate(var(--jx-tx,0),var(--jx-ty,0)) rotate(var(--jx-rotate,0)) scale(var(--jx-scale,1))",
    "transform-none": "transform:none",
    "origin-center": "transform-origin:center", "origin-top": "transform-origin:top",
    "origin-bottom": "transform-origin:bottom", "origin-left": "transform-origin:left",
    "origin-right": "transform-origin:right",
    "border-t": "border-top-width:1px", "border-r": "border-right-width:1px",
    "border-b": "border-bottom-width:1px", "border-l": "border-left-width:1px",
    "border-x": "border-left-width:1px;border-right-width:1px",
    "divide-x": "border-left-width:1px", "divide-y": "border-top-width:1px",
    "border-y": "border-top-width:1px;border-bottom-width:1px",
    "backdrop-blur": "backdrop-filter:blur(8px)",
    "backdrop-blur-sm": "backdrop-filter:blur(4px)",
    "backdrop-blur-md": "backdrop-filter:blur(12px)",
    "backdrop-blur-lg": "backdrop-filter:blur(16px)",
    "backdrop-blur-none": "backdrop-filter:none",
    "sepia": "filter:sepia(100%)", "invert": "filter:invert(100%)",
    "text-balance": "text-wrap:balance", "text-pretty": "text-wrap:pretty",
    "bg-clip-text": "-webkit-background-clip:text;background-clip:text",
    "content-none": "content:none", "hyphens-auto": "hyphens:auto",
    "hyphens-none": "hyphens:none", "break-keep": "word-break:keep-all",
}

_KEYFRAMES = {
    "jx-spin": "@keyframes jx-spin{to{transform:rotate(360deg)}}",
    "jx-ping": "@keyframes jx-ping{75%,100%{transform:scale(2);opacity:0}}",
    "jx-pulse": "@keyframes jx-pulse{50%{opacity:0.5}}",
    "jx-bounce": "@keyframes jx-bounce{0%,100%{transform:translateY(-25%);animation-timing-function:cubic-bezier(0.8,0,1,1)}50%{transform:none;animation-timing-function:cubic-bezier(0,0,0.2,1)}}",
}

_VARIANT_PSEUDO = {
    "hover": ":hover", "focus": ":focus", "active": ":active",
    "visited": ":visited", "disabled": ":disabled", "checked": ":checked",
    "required": ":required", "read-only": ":read-only", "empty": ":empty",
    "first": ":first-child", "last": ":last-child", "odd": ":nth-child(odd)",
    "even": ":nth-child(even)", "focus-within": ":focus-within",
    "focus-visible": ":focus-visible", "target": ":target",
    "placeholder": "::placeholder", "before": "::before", "after": "::after",
    "selection": "::selection", "marker": "::marker",
}
_VARIANT_MEDIA = {
    "sm": "(min-width:640px)", "md": "(min-width:768px)",
    "lg": "(min-width:1024px)", "xl": "(min-width:1280px)",
    "2xl": "(min-width:1536px)", "max-sm": "(max-width:639px)",
    "max-md": "(max-width:767px)", "max-lg": "(max-width:1023px)",
    "max-xl": "(max-width:1279px)", "dark": "(prefers-color-scheme:dark)",
    "motion-safe": "(prefers-reduced-motion:no-preference)",
    "motion-reduce": "(prefers-reduced-motion:reduce)",
    "print": "print", "portrait": "(orientation:portrait)",
    "landscape": "(orientation:landscape)",
}

PREFLIGHT_CSS = (
    "*,::before,::after{box-sizing:border-box;border:0 solid #e5e7eb}"
    "html{line-height:1.5;-webkit-text-size-adjust:100%;font-family:ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}"
    "body{margin:0;line-height:inherit}"
    "h1,h2,h3,h4,h5,h6{font-size:inherit;font-weight:inherit;margin:0}"
    "p,figure,blockquote,dl,dd{margin:0}"
    "a{color:inherit;text-decoration:inherit}"
    "button,input,select,textarea{font:inherit;color:inherit;margin:0;padding:0;background:transparent}"
    "button{cursor:pointer}"
    "img,video{max-width:100%;height:auto;display:block}"
    "ul,ol{list-style:none;margin:0;padding:0}"
    "[hidden]{display:none}"
)


def _color_value(name: str, colors: dict[str, str]) -> str | None:
    """`violet-600`, `black`, `white`, `transparent` ou cor customizada."""
    if name in colors:
        return colors[name]
    if name == "black":
        return "#000"
    if name == "white":
        return "#fff"
    if name == "transparent":
        return "transparent"
    if name == "current":
        return "currentColor"
    if name == "inherit":
        return "inherit"
    hue, _, shade = name.rpartition("-")
    if hue in _PALETTE and shade in _SHADES:
        return "#" + _PALETTE[hue].split()[_SHADES.index(shade)]
    return None


def _with_opacity(color: str, opacity: str) -> str | None:
    if not opacity.isdigit() or not 0 <= int(opacity) <= 100:
        return None
    alpha = int(opacity) / 100
    alpha_text = ("%.2f" % alpha).rstrip("0").rstrip(".") or "0"
    if color.startswith("#") and len(color) in (4, 7):
        hex_part = color[1:]
        if len(hex_part) == 3:
            hex_part = "".join(c * 2 for c in hex_part)
        r, g, b = (int(hex_part[i : i + 2], 16) for i in (0, 2, 4))
        return f"rgb({r} {g} {b}/{alpha_text})"
    return f"color-mix(in srgb,{color} {opacity}%,transparent)"


def _spacing_value(key: str, negative: bool) -> str | None:
    value = _SPACING.get(key)
    if value is None:
        return None
    if negative and value != "0px":
        return "-" + value
    return value


def _fraction_value(key: str, negative: bool) -> str | None:
    match = re.fullmatch(r"(\d+)/(\d+)", key)
    if not match or int(match.group(2)) == 0:
        return None
    percent = int(match.group(1)) * 100 / int(match.group(2))
    text = ("%.6f" % percent).rstrip("0").rstrip(".")
    return ("-" if negative else "") + text + "%"


def _arbitrary(key: str) -> str | None:
    if key.startswith("[") and key.endswith("]") and len(key) > 2:
        return key[1:-1].replace("_", " ")
    return None


def _size_value(key: str, negative: bool, *, allow_auto: bool = True) -> str | None:
    arbitrary = _arbitrary(key)
    if arbitrary is not None:
        return ("-" + arbitrary) if negative and not arbitrary.startswith("-") else arbitrary
    fraction = _fraction_value(key, negative)
    if fraction is not None:
        return fraction
    spacing = _spacing_value(key, negative)
    if spacing is not None:
        return spacing
    keywords = {
        "full": "100%", "screen": "100vw", "svw": "100svw", "lvw": "100lvw",
        "dvw": "100dvw", "min": "min-content", "max": "max-content",
        "fit": "fit-content",
    }
    if allow_auto:
        keywords["auto"] = "auto"
    value = keywords.get(key)
    if value is not None and negative and value not in ("auto",):
        return "-" + value if value[0].isdigit() else value
    return value


def _resolve_utility(base: str, colors: dict[str, str]) -> str | None:
    """Declarações CSS de uma utilidade sem variantes, ou None."""
    if base in _STATIC_UTILITIES:
        return _STATIC_UTILITIES[base]
    if base == "container":
        return "width:100%"
    negative = base.startswith("-")
    name = base[1:] if negative else base

    def after(prefix: str) -> str | None:
        if name.startswith(prefix + "-"):
            return name[len(prefix) + 1 :]
        return None

    # espaçamento e posicionamento
    spacing_props = [
        ("gap-x", ["column-gap"]), ("gap-y", ["row-gap"]), ("gap", ["gap"]),
        ("px", ["padding-left", "padding-right"]),
        ("py", ["padding-top", "padding-bottom"]),
        ("pt", ["padding-top"]), ("pr", ["padding-right"]),
        ("pb", ["padding-bottom"]), ("pl", ["padding-left"]),
        ("p", ["padding"]),
        ("mx", ["margin-left", "margin-right"]),
        ("my", ["margin-top", "margin-bottom"]),
        ("mt", ["margin-top"]), ("mr", ["margin-right"]),
        ("mb", ["margin-bottom"]), ("ml", ["margin-left"]),
        ("m", ["margin"]),
        ("inset-x", ["left", "right"]), ("inset-y", ["top", "bottom"]),
        ("inset", ["top", "right", "bottom", "left"]),
        ("top", ["top"]), ("right", ["right"]), ("bottom", ["bottom"]),
        ("left", ["left"]), ("indent", ["text-indent"]),
        ("basis", ["flex-basis"]),
        ("space-x", ["margin-left"]), ("space-y", ["margin-top"]),
        ("divide-x", ["border-left-width"]), ("divide-y", ["border-top-width"]),
    ]
    for prefix, props in spacing_props:
        key = after(prefix)
        if key is None:
            continue
        if key == "auto" and prefix.startswith("m"):
            value = "auto"
        elif key == "full" and prefix in ("inset", "inset-x", "inset-y", "top", "right", "bottom", "left", "basis"):
            value = "-100%" if negative else "100%"
        else:
            value = _size_value(key, negative) if prefix in (
                "inset", "inset-x", "inset-y", "top", "right", "bottom", "left", "basis",
            ) else (
                _arbitrary(key) or _spacing_value(key, negative)
            )
            if value is not None and negative and _arbitrary(key) is not None and not value.startswith("-"):
                value = "-" + value
        if value is None:
            return None
        return ";".join(f"{prop}:{value}" for prop in props)

    # tamanhos
    size_props = [
        ("min-w", "min-width"), ("max-w", "max-width"),
        ("min-h", "min-height"), ("max-h", "max-height"),
        ("w", "width"), ("h", "height"), ("size", None),
    ]
    for prefix, prop in size_props:
        key = after(prefix)
        if key is None:
            continue
        if prefix == "max-w" and key in (
            "none", "xs", "sm", "md", "lg", "xl", "2xl", "3xl", "4xl", "5xl",
            "6xl", "7xl", "prose", "screen-sm", "screen-md", "screen-lg",
            "screen-xl", "screen-2xl",
        ):
            value = {
                "none": "none", "xs": "20rem", "sm": "24rem", "md": "28rem",
                "lg": "32rem", "xl": "36rem", "2xl": "42rem", "3xl": "48rem",
                "4xl": "56rem", "5xl": "64rem", "6xl": "72rem", "7xl": "80rem",
                "prose": "65ch", "screen-sm": "640px", "screen-md": "768px",
                "screen-lg": "1024px", "screen-xl": "1280px",
                "screen-2xl": "1536px",
            }[key]
        elif key == "screen" and prefix in ("h", "min-h", "max-h"):
            value = "100vh"
        elif key == "svh":
            value = "100svh"
        elif key == "dvh":
            value = "100dvh"
        elif key == "lvh":
            value = "100lvh"
        else:
            value = _size_value(key, negative)
        if value is None:
            return None
        if prop is None:
            return f"width:{value};height:{value}"
        return f"{prop}:{value}"

    # grade
    key = after("grid-cols")
    if key is not None:
        if key == "none":
            return "grid-template-columns:none"
        if key == "subgrid":
            return "grid-template-columns:subgrid"
        arbitrary = _arbitrary(key)
        if arbitrary is not None:
            return f"grid-template-columns:{arbitrary}"
        if key.isdigit() and 1 <= int(key) <= 12:
            return f"grid-template-columns:repeat({key},minmax(0,1fr))"
        return None
    key = after("grid-rows")
    if key is not None:
        if key == "none":
            return "grid-template-rows:none"
        arbitrary = _arbitrary(key)
        if arbitrary is not None:
            return f"grid-template-rows:{arbitrary}"
        if key.isdigit() and 1 <= int(key) <= 12:
            return f"grid-template-rows:repeat({key},minmax(0,1fr))"
        return None
    for prefix, prop in (
        ("col-span", "grid-column"), ("row-span", "grid-row"),
        ("col-start", "grid-column-start"), ("col-end", "grid-column-end"),
        ("row-start", "grid-row-start"), ("row-end", "grid-row-end"),
    ):
        key = after(prefix)
        if key is None:
            continue
        if key == "full" and "span" in prefix:
            return f"{prop}:1/-1"
        if key == "auto":
            return f"{prop}:auto"
        if key.isdigit():
            if "span" in prefix:
                return f"{prop}:span {key}/span {key}"
            return f"{prop}:{key}"
        return None
    key = after("order")
    if key is not None:
        if key == "first":
            return "order:-9999"
        if key == "last":
            return "order:9999"
        if key == "none":
            return "order:0"
        if key.isdigit():
            return f"order:{'-' if negative else ''}{key}"
        return None
    key = after("z")
    if key is not None:
        if key == "auto":
            return "z-index:auto"
        if key.isdigit():
            return f"z-index:{'-' if negative else ''}{key}"
        arbitrary = _arbitrary(key)
        return f"z-index:{arbitrary}" if arbitrary else None

    # tipografia
    key = after("text")
    if key is not None and key in _FONT_SIZES:
        size, leading = _FONT_SIZES[key]
        return f"font-size:{size};line-height:{leading}"
    key = after("font")
    if key is not None:
        weights = {
            "thin": "100", "extralight": "200", "light": "300",
            "normal": "400", "medium": "500", "semibold": "600",
            "bold": "700", "extrabold": "800", "black": "900",
        }
        if key in weights:
            return f"font-weight:{weights[key]}"
        arbitrary = _arbitrary(key)
        return f"font-weight:{arbitrary}" if arbitrary else None
    key = after("leading")
    if key is not None:
        named = {"none": "1", "tight": "1.25", "snug": "1.375",
                 "normal": "1.5", "relaxed": "1.625", "loose": "2"}
        if key in named:
            return f"line-height:{named[key]}"
        value = _spacing_value(key, False) or _arbitrary(key)
        return f"line-height:{value}" if value else None
    key = after("tracking")
    if key is not None:
        named = {"tighter": "-0.05em", "tight": "-0.025em", "normal": "0em",
                 "wide": "0.025em", "wider": "0.05em", "widest": "0.1em"}
        if key in named:
            return f"letter-spacing:{named[key]}"
        arbitrary = _arbitrary(key)
        return f"letter-spacing:{arbitrary}" if arbitrary else None

    # bordas e raios
    if name == "border":
        return "border-width:1px"
    border_sides = {
        "border-x": ["border-left-width", "border-right-width"],
        "border-y": ["border-top-width", "border-bottom-width"],
        "border-t": ["border-top-width"], "border-r": ["border-right-width"],
        "border-b": ["border-bottom-width"], "border-l": ["border-left-width"],
        "border": ["border-width"],
    }
    for prefix, props in border_sides.items():
        key = after(prefix)
        if key is None:
            continue
        if key in ("0", "2", "4", "8"):
            return ";".join(f"{prop}:{key}px" for prop in props)
        arbitrary = _arbitrary(key)
        if arbitrary is not None:
            return ";".join(f"{prop}:{arbitrary}" for prop in props)
        break
    radius_sizes = {
        "none": "0px", "sm": "0.125rem", "": "0.25rem", "md": "0.375rem",
        "lg": "0.5rem", "xl": "0.75rem", "2xl": "1rem", "3xl": "1.5rem",
        "full": "9999px",
    }
    if name == "rounded":
        return "border-radius:0.25rem"
    for prefix, props in (
        ("rounded-tl", ["border-top-left-radius"]),
        ("rounded-tr", ["border-top-right-radius"]),
        ("rounded-br", ["border-bottom-right-radius"]),
        ("rounded-bl", ["border-bottom-left-radius"]),
        ("rounded-t", ["border-top-left-radius", "border-top-right-radius"]),
        ("rounded-r", ["border-top-right-radius", "border-bottom-right-radius"]),
        ("rounded-b", ["border-bottom-right-radius", "border-bottom-left-radius"]),
        ("rounded-l", ["border-bottom-left-radius", "border-top-left-radius"]),
        ("rounded", ["border-radius"]),
    ):
        key = after(prefix)
        if key is None:
            continue
        value = radius_sizes.get(key) or _arbitrary(key)
        if value is None:
            return None
        return ";".join(f"{prop}:{value}" for prop in props)
    if name == "ring":
        return "box-shadow:0 0 0 3px var(--jx-ring-color,rgb(59 130 246/0.5))"
    key = after("ring")
    if key is not None and key in ("0", "1", "2", "4", "8"):
        return f"box-shadow:0 0 0 {key}px var(--jx-ring-color,rgb(59 130 246/0.5))"
    key = after("outline")
    if key is not None and key in ("0", "1", "2", "4", "8"):
        return f"outline-width:{key}px"

    # gradiente
    gradient_dirs = {
        "bg-gradient-to-t": "to top", "bg-gradient-to-tr": "to top right",
        "bg-gradient-to-r": "to right", "bg-gradient-to-br": "to bottom right",
        "bg-gradient-to-b": "to bottom", "bg-gradient-to-bl": "to bottom left",
        "bg-gradient-to-l": "to left", "bg-gradient-to-tl": "to top left",
        "bg-linear-to-t": "to top", "bg-linear-to-r": "to right",
        "bg-linear-to-b": "to bottom", "bg-linear-to-l": "to left",
    }
    if name in gradient_dirs:
        return (
            f"background-image:linear-gradient({gradient_dirs[name]},"
            "var(--jx-from,transparent),var(--jx-via,var(--jx-from,transparent)),"
            "var(--jx-to,transparent))"
        )

    # cores (com opacidade opcional: bg-black/50)
    color_props = [
        ("bg", "background-color"), ("text", "color"),
        ("border", "border-color"), ("ring", "--jx-ring-color"),
        ("fill", "fill"), ("stroke", "stroke"),
        ("decoration", "text-decoration-color"), ("caret", "caret-color"),
        ("accent", "accent-color"), ("from", "--jx-from"),
        ("via", "--jx-via"), ("to", "--jx-to"),
        ("divide", "border-color"), ("placeholder", "color"),
    ]
    for prefix, prop in color_props:
        key = after(prefix)
        if key is None:
            continue
        arbitrary = _arbitrary(key)
        if arbitrary is not None:
            if prefix == "text" and not arbitrary.startswith(("#", "rgb", "hsl", "oklch", "var(")):
                return f"font-size:{arbitrary}"
            return f"{prop}:{arbitrary}"
        color_name, slash, opacity = key.rpartition("/")
        if not slash:
            color_name, opacity = key, ""
        color = _color_value(color_name, colors)
        if color is None:
            continue
        if opacity:
            color = _with_opacity(color, opacity)
            if color is None:
                return None
        if prefix == "placeholder":
            return f"{prop}:{color}"
        return f"{prop}:{color}"

    # efeitos e transformações numéricas
    key = after("opacity")
    if key is not None and key.isdigit() and int(key) <= 100:
        value = ("%.2f" % (int(key) / 100)).rstrip("0").rstrip(".") or "0"
        return f"opacity:{value}"
    key = after("duration")
    if key is not None and key.isdigit():
        return f"transition-duration:{key}ms"
    key = after("delay")
    if key is not None and key.isdigit():
        return f"transition-delay:{key}ms"
    key = after("scale-x")
    if key is not None and key.isdigit():
        return f"--jx-scale-x:{int(key) / 100};transform:scaleX(var(--jx-scale-x))"
    key = after("scale-y")
    if key is not None and key.isdigit():
        return f"--jx-scale-y:{int(key) / 100};transform:scaleY(var(--jx-scale-y))"
    key = after("scale")
    if key is not None and key.isdigit():
        scale = ("%.2f" % (int(key) / 100)).rstrip("0").rstrip(".")
        return (
            f"--jx-scale:{'-' if negative else ''}{scale};"
            "transform:translate(var(--jx-tx,0),var(--jx-ty,0)) "
            "rotate(var(--jx-rotate,0)) scale(var(--jx-scale))"
        )
    key = after("rotate")
    if key is not None and key.isdigit():
        return (
            f"--jx-rotate:{'-' if negative else ''}{key}deg;"
            "transform:translate(var(--jx-tx,0),var(--jx-ty,0)) "
            "rotate(var(--jx-rotate)) scale(var(--jx-scale,1))"
        )
    for prefix, var, axis in (
        ("translate-x", "--jx-tx", "X"), ("translate-y", "--jx-ty", "Y"),
    ):
        key = after(prefix)
        if key is None:
            continue
        value = _size_value(key, negative)
        if value is None:
            return None
        return (
            f"{var}:{value};transform:translate(var(--jx-tx,0),var(--jx-ty,0)) "
            "rotate(var(--jx-rotate,0)) scale(var(--jx-scale,1))"
        )
    key = after("blur")
    if key is not None:
        sizes = {"none": "0", "sm": "4px", "": "8px", "md": "12px",
                 "lg": "16px", "xl": "24px", "2xl": "40px", "3xl": "64px"}
        if key in sizes:
            return f"filter:blur({sizes[key]})"
    if name == "blur":
        return "filter:blur(8px)"
    key = after("brightness")
    if key is not None and key.isdigit():
        return f"filter:brightness({int(key) / 100})"
    key = after("contrast")
    if key is not None and key.isdigit():
        return f"filter:contrast({int(key) / 100})"
    if name == "grayscale":
        return "filter:grayscale(100%)"
    if name == "grayscale-0":
        return "filter:grayscale(0)"
    key = after("line-clamp")
    if key is not None and key.isdigit():
        return (
            "overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;"
            f"-webkit-line-clamp:{key}"
        )
    if name == "line-clamp-none":
        return "overflow:visible;display:block;-webkit-line-clamp:none"
    return None


def _split_variants(token: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(token):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == ":" and depth == 0:
            parts.append(token[start:index])
            start = index + 1
    parts.append(token[start:])
    return parts


def _escape_selector(token: str) -> str:
    return re.sub(r"([^A-Za-z0-9_-])", r"\\\1", token)


def tailwind_css(
    classes,
    colors: dict[str, str] | None = None,
    *,
    preflight: bool = True,
) -> str:
    """Gera o CSS das utilidades usadas (estilo Tailwind, sem Node)."""
    custom = colors or {}
    seen: set[str] = set()
    plain: list[str] = []
    media: dict[str, list[str]] = {}
    keyframes: set[str] = set()
    container_used = False
    for token in classes:
        token = token.strip()
        if not token or token in seen:
            continue
        seen.add(token)
        parts = _split_variants(token)
        base = parts[-1]
        variants = parts[:-1]
        important = base.startswith("!")
        if important:
            base = base[1:]
        declarations = _resolve_utility(base, custom)
        if declarations is None:
            continue
        if important:
            declarations = ";".join(
                piece + "!important" for piece in declarations.split(";") if piece
            )
        pseudo = ""
        medias: list[str] = []
        valid = True
        for variant in variants:
            if variant in _VARIANT_PSEUDO:
                pseudo += _VARIANT_PSEUDO[variant]
            elif variant in _VARIANT_MEDIA:
                medias.append(_VARIANT_MEDIA[variant])
            elif variant == "group-hover":
                pseudo = ".group:hover " + pseudo
            elif variant == "peer-focus":
                pseudo = ".peer:focus ~ " + pseudo
            elif variant == "peer-checked":
                pseudo = ".peer:checked ~ " + pseudo
            else:
                valid = False
                break
        if not valid:
            continue
        if base == "container" and not variants:
            container_used = True
        for name in _KEYFRAMES:
            if f"animation:{name}" in declarations:
                keyframes.add(name)
        suffix = ""
        if re.match(r"^-?(space|divide)-[xy]-", base) or base.startswith("divide-"):
            suffix = " > :not([hidden]) ~ :not([hidden])"
        if pseudo.startswith(".group") or pseudo.startswith(".peer"):
            selector = f"{pseudo}.{_escape_selector(token)}{suffix}"
        else:
            selector = f".{_escape_selector(token)}{pseudo}{suffix}"
        rule = f"{selector}{{{declarations}}}"
        if medias:
            query = " and ".join(medias)
            media.setdefault(query, []).append(rule)
        else:
            plain.append(rule)
    chunks: list[str] = []
    if preflight:
        chunks.append(PREFLIGHT_CSS)
    chunks.extend(plain)
    if container_used:
        for width in (640, 768, 1024, 1280, 1536):
            chunks.append(
                f"@media (min-width:{width}px){{.container{{max-width:{width}px}}}}"
            )
    # mídia em ordem estável: responsivo crescente, depois o resto
    def media_order(query: str) -> tuple[int, str]:
        match = re.search(r"min-width:(\d+)px", query)
        return (int(match.group(1)) if match else 99999, query)

    for query in sorted(media, key=media_order):
        chunks.append(f"@media {query}{{{''.join(media[query])}}}")
    for name in sorted(keyframes):
        chunks.append(_KEYFRAMES[name])
    return "".join(chunks)


def extract_classes(source: str) -> list[str]:
    """Candidatas a utilidade: tokens dentro de strings do fonte.

    Como no Tailwind, a varredura é textual: classe montada por
    concatenação (`"bg-" + cor`) não é detectada; escreva o literal inteiro.
    """
    found: list[str] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char in "\"'":
            end = _skip_string(source, index)
            content = source[index + 1 : max(index + 1, end - 1)]
            content = content.replace('\\"', '"').replace("\\'", "'")
            for token in content.split():
                token = token.strip(",;")
                if token and all(
                    c.isalnum() or c in "-_:/.[]#%(),!" for c in token
                ):
                    found.append(token)
            index = end
        else:
            index += 1
    return found


def expand_apply(css: str, colors: dict[str, str] | None = None) -> str:
    """Expande `@apply flex gap-2;` dentro do CSS próprio do projeto."""
    custom = colors or {}

    def replace(match: re.Match) -> str:
        declarations: list[str] = []
        for token in match.group(1).split():
            resolved = _resolve_utility(token, custom)
            if resolved is not None:
                declarations.append(resolved)
        if not declarations:
            return ""
        return ";".join(declarations) + ";"

    return re.sub(r"@apply\s+([^;{}]+);", replace, css)


def parse_colors(spec: str) -> dict[str, str]:
    """`"brand:#7a3ce0, accent:#ff8a3d"` -> mapa de cores customizadas."""
    colors: dict[str, str] = {}
    for piece in (spec or "").split(","):
        name, sep, value = piece.partition(":")
        name, value = name.strip(), value.strip()
        if sep and name and value:
            colors[name] = value
    return colors


@dataclass
class ProjectConfig:
    pages: str = "pages"
    components: str = "components"
    public: str = "public"
    css: str = "on"
    tailwind: str = "on"
    colors: str = ""


def load_project_config(root: Path) -> ProjectConfig:
    """Lê o `jabux.config.jabu` sem executá-lo (campos string literais)."""
    config = ProjectConfig()
    path = Path(root) / "jabux.config.jabu"
    if not path.is_file():
        return config
    try:
        source = path.read_text(encoding="utf-8")
    except OSError:
        return config
    for field_name in ("pages", "components", "public", "css", "tailwind", "colors"):
        match = re.search(
            r"(?<![A-Za-z0-9_])" + field_name + r"\s*:\s*\"([^\"]*)\"", source
        )
        if match:
            setattr(config, field_name, match.group(1))
    return config


def collect_project_css(root: Path, config: ProjectConfig) -> str:
    """Bundle final: CSS próprio do projeto + utilidades Tailwind usadas.

    CSS co-localizado é qualquer `.css` fora de `public/` (servido como
    está), `build/` e `jabu_modules/`: `styles/globals.css`,
    `components/Card.css` ao lado do `Card.jabux`, etc.
    """
    root = Path(root)
    colors = parse_colors(config.colors)
    chunks: list[str] = []
    if config.css != "off":
        css_files: list[Path] = []
        for directory, folders, files in os.walk(root):
            folders[:] = sorted(
                f
                for f in folders
                if f not in SKIPPED_DIRS
                and not f.startswith(".")
                and not (Path(directory) / f / "jabu.json").is_file()
            )
            relative_dir = Path(directory).relative_to(root)
            if relative_dir.parts and relative_dir.parts[0] == config.public:
                folders[:] = []
                continue
            css_files += [
                Path(directory) / f for f in sorted(files) if f.endswith(".css")
            ]
        for css_file in sorted(css_files, key=lambda p: p.relative_to(root).as_posix()):
            try:
                text = css_file.read_text(encoding="utf-8")
            except OSError:
                continue
            label = css_file.relative_to(root).as_posix()
            chunks.append(f"/* {label} */\n" + expand_apply(text, colors).strip())
    if config.tailwind != "off":
        classes: list[str] = []
        for source_file in _project_files(root):
            if "jabu_modules" in source_file.parts:
                continue
            try:
                classes += extract_classes(source_file.read_text(encoding="utf-8"))
            except OSError:
                continue
        for module in ("ui.jabu", "html.jabu"):
            package_file = root / "jabu_modules" / "jabux" / module
            if package_file.is_file():
                try:
                    classes += extract_classes(
                        package_file.read_text(encoding="utf-8")
                    )
                except OSError:
                    pass
        chunks.append("/* utilidades (Tailwind embutido do JabuX) */\n" + tailwind_css(classes, colors))
    body = "\n".join(chunk for chunk in chunks if chunk.strip())
    return "/* Gerado pelo JabuX no build. Não edite: mude o CSS do projeto ou as classes. */\n" + body + "\n"


def generate_project_css(root: Path) -> Path | None:
    """Escreve `<public>/jabux.css`; devolve o caminho ou None se desligado."""
    root = Path(root)
    config = load_project_config(root)
    if config.css == "off" and config.tailwind == "off":
        return None
    if not config.public:
        return None
    target = root / config.public / "jabux.css"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(collect_project_css(root, config), encoding="utf-8", newline="\n")
    print(f"css gerado {target}")
    return target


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
            f
            for f in folders
            if f not in SKIPPED_DIRS
            and not f.startswith(".")
            and not (Path(directory) / f / "jabu.json").is_file()
        )
        found += [
            Path(directory) / f
            for f in sorted(files)
            if f.endswith((".jabu", ".jabux"))
        ]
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
        declared = str(info.get("main", name))
        if declared.endswith(".jabux"):
            name = declared
        else:
            name = str(Path(declared).with_suffix(".jabux"))
    except (OSError, ValueError, AttributeError):
        pass
    return source / name


def _arquivos_recusados(root: Path) -> list[str]:
    """Arquivos com a extensão antiga no projeto, relativos à raiz."""
    found = []
    for directory, folders, files in os.walk(root):
        folders[:] = sorted(
            f
            for f in folders
            if f not in SKIPPED_DIRS
            and not f.startswith(".")
            and not (Path(directory) / f / "jabu.json").is_file()
        )
        for name in sorted(files):
            if name.endswith(EXTENSAO_RECUSADA):
                found.append((Path(directory) / name).relative_to(root).as_posix())
    return sorted(found)


def _build_all(args: argparse.Namespace) -> tuple[bool, Path]:
    """Compila o arquivo pedido e todos os outros do projeto, espelhados em build/."""
    source_path = _entry(Path(args.source))
    root = _project_root(source_path)
    output_path = Path(args.out) if args.out else _default_output(source_path, root)
    recusados = _arquivos_recusados(root)
    if source_path.name.endswith(EXTENSAO_RECUSADA):
        try:
            exibido = source_path.resolve().relative_to(root).as_posix()
        except ValueError:
            exibido = source_path.as_posix()
        if exibido not in recusados:
            recusados.append(exibido)
    if recusados:
        for caminho in recusados:
            print(
                f"jabux: arquivo não é mais aceito: {caminho} — renomeie para "
                ".jabux (a sintaxe estilo React continua a mesma)",
                file=sys.stderr,
            )
        return False, output_path
    module_path = args.module_path or _auto_module_path(output_path)
    ok = _build(source_path, output_path, module_path)
    if args.out:
        return ok, output_path
    if (root / "jabux.config.jabu").is_file() or (root / "pages").is_dir():
        try:
            generate_project_css(root)
        except OSError as error:
            print(f"jabux: não consegui gerar o CSS: {error}", file=sys.stderr)
            ok = False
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
    "jabu.json": """{
  "name": "__NAME__",
  "version": "0.1.0",
  "main": "main.jabux",
  "scripts": {
    "dev": "jabu run jabu_modules/jabux/bin/jabux.jabu build . && jabu run build/main.jabu",
    "gerar": "jabu run jabu_modules/jabux/bin/jabux.jabu build .",
    "start": "jabu run build/main.jabu"
  },
  "dependencies": {
    "jabux": "__VERSION__"
  }
}
""",
    "jabux.config.jabu": """import "jabux/config": Config

pub fn config(): Config {
    return Config {
        pages: "pages",
        components: "components",
        public: "public",
        css: "on",
        tailwind: "on",
        colors: "brand:#7a3ce0,accent:#ff8a3d",
    }
}
""",
    "components/Layout.jabux": """import "jabux/head": Head
import "jabux/ui": Container

pub fn Layout(titulo: str, children: str = ""): str {
    return <>
        {raw("<!doctype html>")}
        <html lang="pt-BR">
            <head>
                <Head title={titulo} />
            </head>
            <body className="bg-slate-50 text-slate-900 antialiased dark:bg-slate-950 dark:text-slate-100">
                <main className="py-10">
                    <Container>{children}</Container>
                </main>
            </body>
        </html>
    </>
}
""",
    "main.jabux": """import jabu/http: Request, Response, serve, get, html, static
import jabu/env
import "components/Layout": Layout
import "jabux/ui": ButtonLink

fn home(req: Request): Response {
    let nome = req.query.get("nome") ?? "mundo"
    let conteudo = <Layout titulo="__NAME__">
        <p className="text-sm font-semibold uppercase tracking-widest text-brand">JabuX</p>
        <h1 className="mt-2 text-4xl font-bold tracking-tight">Olá, {nome}!</h1>
        <p className="mt-3 text-slate-500">Componentes .jabux e Tailwind embutido, renderizados no servidor.</p>
        <div className="mt-6">
            <ButtonLink href="/?nome=JabuX">Testar</ButtonLink>
        </div>
    </Layout>
    return html(200, conteudo)
}

fn main() {
    let porta = (env.get("PORT") ?? "8080").to_int() catch 8080
    serve(porta, [get("/", home), static("/", "public")]) catch e {
        print(e)
    }
}
""",
    "styles/globals.css": """body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
""",
    ".env.example": "# Troque em produção: segredo do CSRF e do estado assinado.\nJABUX_SECRET=troque-este-segredo\n",
    ".gitignore": "build/\njabu_modules/\n.env\n.env.local\npublic/jabux.css\n",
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
        text = content.replace("__NAME__", name).replace("__VERSION__", version)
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
        sub.add_argument("source", type=Path, help="arquivo .jabux ou pasta do projeto")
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
