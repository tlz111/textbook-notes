#!/usr/bin/env python3
"""A compact LaTeX-to-OMML converter for the LaTeX used in study notes.

The converter intentionally implements a practical math subset rather than
the whole TeX language. Unsupported commands degrade to readable text and
append a warning so the caller can fix the source.
"""

from __future__ import annotations

import re
from typing import Any
from xml.sax.saxutils import escape


M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
M_NS_DECL = f'xmlns:m="{M_NS}"'

GREEK = {
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ϵ",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "vartheta": "ϑ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "varpi": "ϖ",
    "rho": "ρ",
    "varrho": "ϱ",
    "sigma": "σ",
    "varsigma": "ς",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "ϕ",
    "varphi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "Gamma": "Γ",
    "Delta": "Δ",
    "Theta": "Θ",
    "Lambda": "Λ",
    "Xi": "Ξ",
    "Pi": "Π",
    "Sigma": "Σ",
    "Upsilon": "Υ",
    "Phi": "Φ",
    "Psi": "Ψ",
    "Omega": "Ω",
}

OPERATORS = {
    "cdot": "·",
    "cdots": "⋯",
    "ldots": "…",
    "vdots": "⋮",
    "dots": "…",
    "times": "×",
    "div": "÷",
    "pm": "±",
    "mp": "∓",
    "le": "≤",
    "leq": "≤",
    "ge": "≥",
    "geq": "≥",
    "ne": "≠",
    "neq": "≠",
    "approx": "≈",
    "sim": "∼",
    "simeq": "≃",
    "cong": "≅",
    "equiv": "≡",
    "propto": "∝",
    "to": "→",
    "gets": "←",
    "rightarrow": "→",
    "leftarrow": "←",
    "leftrightarrow": "↔",
    "longleftarrow": "⟵",
    "longleftrightarrow": "⟷",
    "Longrightarrow": "⟹",
    "Longleftarrow": "⟸",
    "Longleftrightarrow": "⟺",
    "Rightarrow": "⇒",
    "Leftarrow": "⇐",
    "Leftrightarrow": "⇔",
    "implies": "⇒",
    "iff": "⇔",
    "mapsto": "↦",
    "in": "∈",
    "notin": "∉",
    "subset": "⊂",
    "subseteq": "⊆",
    "supset": "⊃",
    "supseteq": "⊇",
    "cup": "∪",
    "cap": "∩",
    "emptyset": "∅",
    "varnothing": "∅",
    "infty": "∞",
    "partial": "∂",
    "nabla": "∇",
    "forall": "∀",
    "exists": "∃",
    "nexists": "∄",
    "neg": "¬",
    "land": "∧",
    "lor": "∨",
    "oplus": "⊕",
    "otimes": "⊗",
    "perp": "⊥",
    "parallel": "∥",
    "angle": "∠",
    "triangle": "△",
    "square": "□",
    "blacksquare": "■",
    "prime": "′",
    "ell": "ℓ",
    "hbar": "ℏ",
    "Re": "Re",
    "Im": "Im",
    "langle": "⟨",
    "rangle": "⟩",
    "lceil": "⌈",
    "rceil": "⌉",
    "lfloor": "⌊",
    "rfloor": "⌋",
    "lbrace": "{",
    "rbrace": "}",
    "lvert": "|",
    "rvert": "|",
    "vert": "|",
    "Vert": "‖",
    "lVert": "‖",
    "rVert": "‖",
    "mid": "|",
    "parallel": "∥",
    "backslash": "\\",
}

FUNCTIONS = {
    "sin",
    "cos",
    "tan",
    "cot",
    "sec",
    "csc",
    "arcsin",
    "arccos",
    "arctan",
    "sinh",
    "cosh",
    "tanh",
    "coth",
    "log",
    "ln",
    "lg",
    "exp",
    "arg",
    "deg",
    "dim",
    "ker",
    "hom",
    "Pr",
    "gcd",
    "det",
    "sgn",
}

LIMIT_FUNCTIONS = {"lim", "max", "min", "sup", "inf", "limsup", "liminf"}

NARY = {
    "int": ("∫", "subSup"),
    "iint": ("∬", "subSup"),
    "iiint": ("∭", "subSup"),
    "oint": ("∮", "subSup"),
    "sum": ("∑", "undOvr"),
    "prod": ("∏", "undOvr"),
    "coprod": ("∐", "undOvr"),
    "bigcup": ("⋃", "undOvr"),
    "bigcap": ("⋂", "undOvr"),
    "bigoplus": ("⨁", "undOvr"),
    "bigotimes": ("⨂", "undOvr"),
}

DELIMITER_COMMANDS = {
    "{": "{",
    "}": "}",
    "|": "‖",
    "langle": "⟨",
    "rangle": "⟩",
    "lceil": "⌈",
    "rceil": "⌉",
    "lfloor": "⌊",
    "rfloor": "⌋",
    "lbrace": "{",
    "rbrace": "}",
    "lvert": "|",
    "rvert": "|",
    "vert": "|",
    "Vert": "‖",
    "lVert": "‖",
    "rVert": "‖",
    "backslash": "\\",
}

STYLE_COMMANDS = {
    "mathrm": "upright",
    "operatorname": "upright",
    "mathit": "italic",
    "mathbf": "bold",
    "mathcal": "script",
    "mathscr": "script",
    "mathbb": "double-struck",
    "mathsf": "sans",
    "mathtt": "mono",
}

SPACE_COMMANDS = {
    ",": "\u2009",
    ":": "\u2005",
    ";": "\u2004",
    "!": "",
    " ": " ",
    "quad": "\u2003",
    "qquad": "\u2003\u2003",
    "enspace": "\u2002",
}


def warn(warnings: list[str] | None, message: str) -> None:
    if warnings is not None and message not in warnings and len(warnings) < 80:
        warnings.append(message)


def sym(text: str, style: str = "italic") -> dict[str, Any]:
    return {"t": "sym", "text": text, "style": style}


def space(text: str = " ") -> dict[str, Any]:
    return {"t": "space", "text": text}


def seq(items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    flat: list[dict[str, Any]] = []
    for item in items or []:
        if item is None:
            continue
        if item.get("t") == "seq":
            flat.extend(item.get("items", []))
        else:
            flat.append(item)
    return {"t": "seq", "items": flat}


def restyle(node: dict[str, Any], style: str) -> dict[str, Any]:
    if node.get("t") == "sym":
        node = dict(node)
        node["style"] = style
    elif node.get("t") == "seq":
        node = {"t": "seq", "items": [restyle(item, style) for item in node.get("items", [])]}
    else:
        for key in ("base", "num", "den", "body", "sub", "sup", "deg", "name"):
            value = node.get(key)
            if isinstance(value, dict):
                node = dict(node)
                node[key] = restyle(value, style)
            elif isinstance(value, list):
                node = dict(node)
                node[key] = [
                    [restyle(inner, style) for inner in item]
                    if isinstance(item, list)
                    else restyle(item, style)
                    for item in value
                ]
    return node


class LatexParser:
    def __init__(self, source: str, warnings: list[str] | None = None) -> None:
        self.source = source
        self.pos = 0
        self.size = len(source)
        self.warnings = warnings

    def parse(self) -> dict[str, Any]:
        node = self.parse_sequence()
        self.skip_space()
        if self.pos < self.size:
            warn(self.warnings, f"unparsed LaTeX tail: {self.source[self.pos:self.pos + 40]!r}")
        return node

    def skip_space(self) -> None:
        while self.pos < self.size and self.source[self.pos].isspace():
            self.pos += 1

    def parse_sequence(
        self,
        stop_chars: set[str] | None = None,
        stop_right: bool = False,
    ) -> dict[str, Any]:
        stop_chars = stop_chars or set()
        nodes: list[dict[str, Any]] = []
        while True:
            self.skip_space()
            if self.pos >= self.size:
                break
            char = self.source[self.pos]
            if char in stop_chars or char == "}":
                break
            if stop_right and self.source.startswith("\\right", self.pos):
                break
            atom = self.parse_atom()
            if atom is None:
                continue
            atom = self.attach_scripts(atom)
            if atom.get("t") == "nary" and atom.get("body") is None:
                atom["body"] = self.parse_nary_body()
            nodes.append(atom)
        return seq(nodes)

    def parse_nary_body(self) -> dict[str, Any]:
        self.skip_space()
        if self.pos >= self.size:
            return seq()
        if self.source[self.pos] in "+-=,;}]":
            return seq()
        if self.source.startswith("\\right", self.pos):
            return seq()
        return self.parse_sequence(stop_chars={"+", "-", "=", ",", ";"}, stop_right=True)

    def parse_atom(self) -> dict[str, Any] | None:
        self.skip_space()
        if self.pos >= self.size:
            return None
        char = self.source[self.pos]
        if char == "{":
            self.pos += 1
            body = self.parse_sequence()
            self.skip_space()
            if self.pos < self.size and self.source[self.pos] == "}":
                self.pos += 1
            else:
                warn(self.warnings, "unbalanced opening brace in LaTeX")
            return body
        if char == "}":
            return None
        if char == "\\":
            return self.parse_command()
        if char == "'":
            self.pos += 1
            return {"t": "prime"}
        if char == "&":
            self.pos += 1
            return None
        if char == "~":
            self.pos += 1
            return space(" ")
        if char == "^" or char == "_":
            self.pos += 1
            return {"t": "empty"}
        if char.isalpha():
            start = self.pos
            while self.pos < self.size and self.source[self.pos].isalpha():
                self.pos += 1
            return sym(self.source[start:self.pos])
        if char.isdigit() or (char == "." and self.pos + 1 < self.size and self.source[self.pos + 1].isdigit()):
            start = self.pos
            while self.pos < self.size:
                current = self.source[self.pos]
                if current.isdigit():
                    self.pos += 1
                elif current == "." and self.pos + 1 < self.size and self.source[self.pos + 1].isdigit():
                    self.pos += 1
                else:
                    break
            return sym(self.source[start:self.pos], "upright")
        self.pos += 1
        if char == "-":
            char = "−"
        elif char == "*":
            char = "∗"
        elif char == "'":
            char = "′"
        return sym(char, "upright")

    def attach_scripts(self, node: dict[str, Any]) -> dict[str, Any]:
        sub: dict[str, Any] | None = None
        sup: dict[str, Any] | None = None
        primes = ""
        while True:
            self.skip_space()
            if self.pos >= self.size:
                break
            char = self.source[self.pos]
            if char == "_":
                self.pos += 1
                sub = self.parse_argument()
                continue
            if char == "^":
                self.pos += 1
                sup = self.parse_argument()
                continue
            if char == "'":
                self.pos += 1
                primes += "′"
                continue
            break
        if primes:
            prime_node = sym(primes, "upright")
            if sup is None:
                sup = prime_node
            else:
                sup = seq([prime_node, sup])
        if node.get("t") == "empty":
            node = seq()
        if node.get("t") == "nary":
            node = dict(node)
            if sub is not None:
                node["sub"] = sub
            if sup is not None:
                node["sup"] = sup
            return node
        if node.get("t") == "limfunc":
            node = dict(node)
            if sub is not None:
                node["sub"] = sub
            if sup is not None:
                node["sup"] = sup
            return node
        if node.get("t") == "groupchr":
            if sub is not None and sup is None and node.get("pos") == "bot":
                return {"t": "limlow", "base": node, "lim": sub}
            if sup is not None and sub is None and node.get("pos") == "top":
                return {"t": "limupp", "base": node, "lim": sup}
        if sub is not None and sup is not None:
            return {"t": "subsup", "base": node, "sub": sub, "sup": sup}
        if sub is not None:
            return {"t": "sub", "base": node, "sub": sub}
        if sup is not None:
            return {"t": "sup", "base": node, "sup": sup}
        return node

    def parse_argument(self) -> dict[str, Any]:
        self.skip_space()
        if self.pos >= self.size:
            return seq()
        char = self.source[self.pos]
        if char == "{":
            return self.parse_atom() or seq()
        if char == "\\":
            return self.parse_command() or seq()
        if char == "}":
            return seq()
        # A TeX argument without braces is exactly one token, not a maximal
        # number or letter run. This makes \frac12 mean 1/2 rather than 12.
        self.pos += 1
        if char == "'":
            return {"t": "prime"}
        if char == "-":
            char = "−"
        elif char == "*":
            char = "∗"
        if char.isalpha():
            return sym(char)
        if char.isdigit() or char == ".":
            return sym(char, "upright")
        return sym(char, "upright")

    def read_group_raw(self) -> str:
        self.skip_space()
        if self.pos >= self.size or self.source[self.pos] != "{":
            if self.pos < self.size:
                char = self.source[self.pos]
                self.pos += 1
                return char
            return ""
        self.pos += 1
        start = self.pos
        depth = 1
        while self.pos < self.size:
            char = self.source[self.pos]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    text = self.source[start:self.pos]
                    self.pos += 1
                    return text
            self.pos += 1
        warn(self.warnings, "unbalanced group in LaTeX command argument")
        return self.source[start:]

    def parse_command(self) -> dict[str, Any] | None:
        self.pos += 1
        if self.pos >= self.size:
            return None
        if self.source[self.pos].isalpha():
            start = self.pos
            while self.pos < self.size and self.source[self.pos].isalpha():
                self.pos += 1
            name = self.source[start:self.pos]
            if self.pos < self.size and self.source[self.pos] == "*":
                self.pos += 1
        else:
            name = self.source[self.pos]
            self.pos += 1

        if name in SPACE_COMMANDS:
            value = SPACE_COMMANDS[name]
            return space(value) if value else {"t": "empty"}
        if name in ("frac", "dfrac", "tfrac"):
            return {"t": "frac", "num": self.parse_argument(), "den": self.parse_argument()}
        if name == "sqrt":
            self.skip_space()
            degree = None
            if self.pos < self.size and self.source[self.pos] == "[":
                self.pos += 1
                start = self.pos
                depth = 0
                while self.pos < self.size:
                    char = self.source[self.pos]
                    if char == "[":
                        depth += 1
                    elif char == "]":
                        if depth == 0:
                            break
                        depth -= 1
                    self.pos += 1
                degree_raw = self.source[start:self.pos]
                if self.pos < self.size and self.source[self.pos] == "]":
                    self.pos += 1
                degree = LatexParser(degree_raw, self.warnings).parse()
            return {"t": "rad", "body": self.parse_argument(), "deg": degree}
        if name == "text":
            return self.parse_text_content(self.read_group_raw())
        if name in STYLE_COMMANDS:
            style = STYLE_COMMANDS[name]
            if name == "operatorname":
                body = LatexParser(self.read_group_raw(), self.warnings).parse()
                return restyle(body, "upright")
            return restyle(self.parse_argument(), style)
        if name == "overline":
            return {"t": "bar", "body": self.parse_argument(), "pos": "top"}
        if name == "underline":
            return {"t": "bar", "body": self.parse_argument(), "pos": "bottom"}
        if name in ("bar", "hat", "widehat", "tilde", "widetilde", "vec", "dot", "ddot", "breve", "check"):
            accents = {
                "bar": "̅",
                "hat": "̂",
                "widehat": "̂",
                "tilde": "̃",
                "widetilde": "̃",
                "vec": "⃗",
                "dot": "̇",
                "ddot": "̈",
                "breve": "̆",
                "check": "̌",
            }
            return {"t": "acc", "chr": accents[name], "body": self.parse_argument()}
        if name == "boxed":
            return {"t": "box", "body": self.parse_argument()}
        if name in ("underbrace", "overbrace"):
            return {
                "t": "groupchr",
                "body": self.parse_argument(),
                "chr": "⏟" if name == "underbrace" else "⏞",
                "pos": "bot" if name == "underbrace" else "top",
            }
        if name == "left":
            begin = self.parse_delimiter()
            body = self.parse_sequence(stop_right=True)
            self.skip_space()
            if self.source.startswith("\\right", self.pos):
                self.pos += len("\\right")
                end = self.parse_delimiter()
            else:
                warn(self.warnings, "\\left without matching \\right")
                end = ""
            return {"t": "delim", "beg": begin, "end": end, "body": body}
        if name == "right":
            self.parse_delimiter()
            return None
        if name in {
            "big",
            "Big",
            "bigg",
            "Bigg",
            "bigl",
            "bigr",
            "Bigl",
            "Bigr",
            "biggl",
            "biggr",
            "Biggl",
            "Biggr",
            "bigm",
            "Bigm",
            "biggm",
            "Biggm",
        }:
            return sym(self.parse_delimiter(), "upright")
        if name == "begin":
            environment = self.read_group_raw().strip()
            if environment == "array":
                self.read_group_raw()  # column specification
            content = self.consume_environment(environment)
            return self.build_environment(environment, content)
        if name == "end":
            self.read_group_raw()
            return None
        if name in NARY:
            char, location = NARY[name]
            return {"t": "nary", "chr": char, "loc": location, "sub": None, "sup": None, "body": None}
        if name in LIMIT_FUNCTIONS:
            return {"t": "limfunc", "name": name, "sub": None, "sup": None}
        if name in FUNCTIONS:
            return sym(name + "\u2009", "upright")
        if name in GREEK:
            return sym(GREEK[name], "upright" if name[0].isupper() else "italic")
        if name in OPERATORS:
            value = OPERATORS[name]
            return sym(value, "upright")
        if name in DELIMITER_COMMANDS:
            return sym(DELIMITER_COMMANDS[name], "upright")
        if name in ("{", "}"):
            return sym(name, "upright")
        if name in ("displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle", "limits", "nolimits"):
            return None
        if name in ("phantom", "hphantom", "vphantom"):
            self.parse_argument()
            return None
        if name in ("tag", "label"):
            self.read_group_raw()
            return None
        if name in ("color",):
            self.read_group_raw()
            return None
        if name in ("hspace", "kern", "mkern"):
            self.read_group_raw()
            return None
        if name in ("not", "cancel", "bcancel", "xcancel"):
            warn(self.warnings, f"LaTeX command \\{name} is not represented in OMML; rendering its argument")
            return self.parse_argument()
        warn(self.warnings, f"unsupported LaTeX command: \\{name}")
        return sym(name, "upright")

    def parse_text_content(self, raw: str) -> dict[str, Any]:
        matches = list(_TEXT_MATH_RE.finditer(raw))
        if not matches:
            return {"t": "text", "text": raw}
        nodes: list[dict[str, Any]] = []
        position = 0
        for match in matches:
            if match.start() > position:
                nodes.append({"t": "text", "text": raw[position:match.start()]})
            tex = match.group(1) if match.group(1) is not None else match.group(2)
            nodes.append(LatexParser(tex or "", self.warnings).parse())
            position = match.end()
        if position < len(raw):
            nodes.append({"t": "text", "text": raw[position:]})
        return seq(nodes)

    def parse_delimiter(self) -> str:
        self.skip_space()
        if self.pos >= self.size:
            return ""
        char = self.source[self.pos]
        if char == "\\":
            self.pos += 1
            if self.pos >= self.size:
                return ""
            if self.source[self.pos].isalpha():
                start = self.pos
                while self.pos < self.size and self.source[self.pos].isalpha():
                    self.pos += 1
                name = self.source[start:self.pos]
            else:
                name = self.source[self.pos]
                self.pos += 1
            if name == ".":
                return ""
            return DELIMITER_COMMANDS.get(name, GREEK.get(name, OPERATORS.get(name, name)))
        if char == ".":
            self.pos += 1
            return ""
        self.pos += 1
        return char

    def consume_environment(self, environment: str) -> str:
        start = self.pos
        depth = 1
        search = self.pos
        while search < self.size:
            begin = self.source.find("\\begin{", search)
            end = self.source.find("\\end{", search)
            if end == -1:
                warn(self.warnings, f"\\begin{{{environment}}} without matching \\end")
                self.pos = self.size
                return self.source[start:]
            if begin != -1 and begin < end:
                depth += 1
                search = begin + 7
                continue
            depth -= 1
            if depth == 0:
                content = self.source[start:end]
                cursor = end + 5
                close = self.source.find("}", cursor)
                if close == -1:
                    warn(self.warnings, f"unbalanced \\end{{{environment}}}")
                    self.pos = self.size
                else:
                    self.pos = close + 1
                return content
            search = end + 5
        self.pos = self.size
        return self.source[start:]

    def build_environment(self, environment: str, content: str) -> dict[str, Any]:
        rows, row_cells = split_environment(content)
        if not rows:
            return seq()
        env = environment.rstrip("*")
        if env in ("aligned", "align", "split", "eqnarray", "gathered", "gather"):
            lines = []
            for row in rows:
                joined = " ".join(row)
                if joined.strip():
                    lines.append(LatexParser(joined.strip(), self.warnings).parse())
            return {"t": "eqarr", "rows": lines}
        if env in ("cases", "dcases"):
            matrix_rows = [
                [LatexParser(cell.strip(), self.warnings).parse() for cell in row]
                for row in rows
            ]
            return {"t": "matrix", "rows": matrix_rows, "beg": "{", "end": ""}
        delimiters = {
            "matrix": ("", ""),
            "smallmatrix": ("", ""),
            "pmatrix": ("(", ")"),
            "bmatrix": ("[", "]"),
            "Bmatrix": ("{", "}"),
            "vmatrix": ("|", "|"),
            "Vmatrix": ("‖", "‖"),
            "array": ("", ""),
        }
        if env in delimiters:
            begin, end = delimiters[env]
            matrix_rows = [
                [LatexParser(cell.strip(), self.warnings).parse() for cell in row]
                for row in rows
            ]
            return {"t": "matrix", "rows": matrix_rows, "beg": begin, "end": end}
        warn(self.warnings, f"unsupported environment: {environment}; flattening its rows")
        flattened = " ".join(" ".join(row) for row in rows)
        return LatexParser(flattened, self.warnings).parse()


def split_environment(content: str) -> tuple[list[list[str]], list[list[str]]]:
    rows: list[list[str]] = []
    current_row: list[str] = []
    current_cell: list[str] = []
    brace_depth = 0
    env_depth = 0
    index = 0
    length = len(content)
    while index < length:
        if content.startswith("\\begin{", index):
            env_depth += 1
            close = content.find("}", index + 7)
            if close == -1:
                current_cell.append(content[index:])
                break
            current_cell.append(content[index:close + 1])
            index = close + 1
            continue
        if content.startswith("\\end{", index):
            env_depth = max(0, env_depth - 1)
            close = content.find("}", index + 5)
            if close == -1:
                current_cell.append(content[index:])
                break
            current_cell.append(content[index:close + 1])
            index = close + 1
            continue
        char = content[index]
        if char == "{":
            brace_depth += 1
            current_cell.append(char)
            index += 1
            continue
        if char == "}":
            brace_depth = max(0, brace_depth - 1)
            current_cell.append(char)
            index += 1
            continue
        if brace_depth == 0 and env_depth == 0 and content.startswith("&", index):
            current_row.append("".join(current_cell))
            current_cell = []
            index += 1
            continue
        if brace_depth == 0 and env_depth == 0 and content.startswith("\\\\", index):
            current_row.append("".join(current_cell))
            current_cell = []
            if any(cell.strip() for cell in current_row):
                rows.append(current_row)
            current_row = []
            index += 2
            if index < length and content[index] == "[":
                close = content.find("]", index)
                if close != -1:
                    index = close + 1
            continue
        current_cell.append(char)
        index += 1
    current_row.append("".join(current_cell))
    if any(cell.strip() for cell in current_row):
        rows.append(current_row)
    return split_environment_cells(rows), rows


def split_environment_cells(rows: list[list[str]]) -> list[list[str]]:
    return [row for row in rows if any(cell.strip() for cell in row)]


def text_run(text: str) -> str:
    return f'<m:r><m:t xml:space="preserve">{escape(text)}</m:t></m:r>'


_BOLD = False


def style_run(text: str, style: str) -> str:
    escaped = escape(text)
    if style == "normal":
        if _BOLD:
            return (
                '<m:r><m:rPr><m:nor/><m:sty m:val="b"/></m:rPr>'
                f'<m:t xml:space="preserve">{escaped}</m:t></m:r>'
            )
        return f'<m:r><m:rPr><m:nor/></m:rPr><m:t xml:space="preserve">{escaped}</m:t></m:r>'
    rpr = ""
    if _BOLD:
        if style == "italic":
            rpr = '<m:rPr><m:sty m:val="bi"/></m:rPr>'
        elif style == "script":
            rpr = '<m:rPr><m:scr m:val="script"/><m:sty m:val="b"/></m:rPr>'
        elif style == "double-struck":
            rpr = '<m:rPr><m:scr m:val="double-struck"/><m:sty m:val="b"/></m:rPr>'
        elif style == "sans":
            rpr = '<m:rPr><m:scr m:val="sans-serif"/><m:sty m:val="b"/></m:rPr>'
        elif style == "mono":
            rpr = '<m:rPr><m:scr m:val="monospace"/><m:sty m:val="b"/></m:rPr>'
        else:
            rpr = '<m:rPr><m:sty m:val="b"/></m:rPr>'
    elif style == "upright":
        rpr = '<m:rPr><m:sty m:val="p"/></m:rPr>'
    elif style == "bold":
        rpr = '<m:rPr><m:sty m:val="b"/></m:rPr>'
    elif style == "script":
        rpr = '<m:rPr><m:scr m:val="script"/><m:sty m:val="p"/></m:rPr>'
    elif style == "double-struck":
        rpr = '<m:rPr><m:scr m:val="double-struck"/><m:sty m:val="p"/></m:rPr>'
    elif style == "sans":
        rpr = '<m:rPr><m:scr m:val="sans-serif"/><m:sty m:val="p"/></m:rPr>'
    elif style == "mono":
        rpr = '<m:rPr><m:scr m:val="monospace"/><m:sty m:val="p"/></m:rPr>'
    return f'<m:r>{rpr}<m:t xml:space="preserve">{escaped}</m:t></m:r>'


def render_node(node: dict[str, Any] | None) -> str:
    if node is None:
        return ""
    kind = node.get("t")
    if kind == "seq":
        return "".join(render_node(item) for item in node.get("items", []))
    if kind == "sym":
        return style_run(str(node.get("text", "")), str(node.get("style", "italic")))
    if kind == "text":
        return style_run(str(node.get("text", "")), "normal")
    if kind == "space":
        return text_run(str(node.get("text", " ")))
    if kind == "empty":
        return ""
    if kind == "prime":
        return style_run("′", "upright")
    if kind == "frac":
        return (
            "<m:f><m:fPr><m:type m:val=\"bar\"/></m:fPr>"
            f"<m:num>{render_node(node.get('num'))}</m:num>"
            f"<m:den>{render_node(node.get('den'))}</m:den></m:f>"
        )
    if kind == "rad":
        degree = node.get("deg")
        if degree is None:
            return (
                '<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/>'
                f"<m:e>{render_node(node.get('body'))}</m:e></m:rad>"
            )
        return (
            '<m:rad><m:radPr><m:degHide m:val="0"/></m:radPr>'
            f"<m:deg>{render_node(degree)}</m:deg><m:e>{render_node(node.get('body'))}</m:e></m:rad>"
        )
    if kind == "sup":
        return (
            f"<m:sSup><m:e>{render_node(node.get('base'))}</m:e>"
            f"<m:sup>{render_node(node.get('sup'))}</m:sup></m:sSup>"
        )
    if kind == "sub":
        return (
            f"<m:sSub><m:e>{render_node(node.get('base'))}</m:e>"
            f"<m:sub>{render_node(node.get('sub'))}</m:sub></m:sSub>"
        )
    if kind == "subsup":
        return (
            f"<m:sSubSup><m:e>{render_node(node.get('base'))}</m:e>"
            f"<m:sub>{render_node(node.get('sub'))}</m:sub>"
            f"<m:sup>{render_node(node.get('sup'))}</m:sup></m:sSubSup>"
        )
    if kind == "nary":
        char = node.get("chr", "∫")
        location = node.get("loc", "subSup")
        has_sub = node.get("sub") is not None
        has_sup = node.get("sup") is not None
        return (
            "<m:nary><m:naryPr>"
            f'<m:chr m:val="{escape(char)}"/>'
            f'<m:limLoc m:val="{location}"/>'
            f'<m:subHide m:val="{0 if has_sub else 1}"/>'
            f'<m:supHide m:val="{0 if has_sup else 1}"/>'
            "</m:naryPr>"
            f"<m:sub>{render_node(node.get('sub'))}</m:sub>"
            f"<m:sup>{render_node(node.get('sup'))}</m:sup>"
            f"<m:e>{render_node(node.get('body'))}</m:e></m:nary>"
        )
    if kind == "delim":
        begin = str(node.get("beg", ""))
        end = str(node.get("end", ""))
        return (
            "<m:d><m:dPr>"
            f'<m:begChr m:val="{escape(begin)}"/>'
            f'<m:endChr m:val="{escape(end)}"/>'
            "</m:dPr>"
            f"<m:e>{render_node(node.get('body'))}</m:e></m:d>"
        )
    if kind == "matrix":
        rows = node.get("rows", [])
        if not rows:
            return ""
        columns = max((len(row) for row in rows), default=1)
        matrix_pr = (
            "<m:mPr><m:mcs><m:mc><m:mcPr>"
            f'<m:count m:val="{columns}"/><m:mcJc m:val="center"/>'
            "</m:mcPr></m:mc></m:mcs></m:mPr>"
        )
        matrix_rows = []
        for row in rows:
            cells = "".join(f"<m:e>{render_node(cell)}</m:e>" for cell in row)
            cells += "<m:e/>" * (columns - len(row))
            matrix_rows.append(f"<m:mr>{cells}</m:mr>")
        matrix = f"<m:m>{matrix_pr}{''.join(matrix_rows)}</m:m>"
        begin = node.get("beg", "")
        end = node.get("end", "")
        if begin or end:
            return (
                "<m:d><m:dPr>"
                f'<m:begChr m:val="{escape(begin)}"/>'
                f'<m:endChr m:val="{escape(end)}"/>'
                f"</m:dPr><m:e>{matrix}</m:e></m:d>"
            )
        return matrix
    if kind == "eqarr":
        rows = node.get("rows", [])
        return "<m:eqArr>" + "".join(f"<m:e>{render_node(row)}</m:e>" for row in rows) + "</m:eqArr>"
    if kind == "acc":
        return (
            "<m:acc><m:accPr>"
            f'<m:chr m:val="{escape(str(node.get("chr", "̂")))}"/>'
            "</m:accPr>"
            f"<m:e>{render_node(node.get('body'))}</m:e></m:acc>"
        )
    if kind == "bar":
        position = node.get("pos", "top")
        return (
            f'<m:bar><m:barPr><m:pos m:val="{position}"/></m:barPr>'
            f"<m:e>{render_node(node.get('body'))}</m:e></m:bar>"
        )
    if kind == "box":
        return (
            '<m:box><m:boxPr><m:opEmu m:val="0"/><m:noBreak m:val="0"/></m:boxPr>'
            f"<m:e>{render_node(node.get('body'))}</m:e></m:box>"
        )
    if kind == "limfunc":
        name = render_node(sym(str(node.get("name", "")), "upright"))
        if node.get("sub") is not None:
            return (
                f"<m:limLow><m:e>{name}</m:e>"
                f"<m:lim>{render_node(node.get('sub'))}</m:lim></m:limLow>"
            )
        return name
    if kind == "groupchr":
        return (
            "<m:groupChr><m:groupChrPr>"
            f'<m:chr m:val="{escape(str(node.get("chr", "⏟")))}"/>'
            f'<m:pos m:val="{node.get("pos", "bot")}"/>'
            "</m:groupChrPr>"
            f"<m:e>{render_node(node.get('body'))}</m:e></m:groupChr>"
        )
    if kind == "limlow":
        return (
            f"<m:limLow><m:e>{render_node(node.get('base'))}</m:e>"
            f"<m:lim>{render_node(node.get('lim'))}</m:lim></m:limLow>"
        )
    if kind == "limupp":
        return (
            f"<m:limUpp><m:e>{render_node(node.get('base'))}</m:e>"
            f"<m:lim>{render_node(node.get('lim'))}</m:lim></m:limUpp>"
        )
    return style_run(str(node.get("text", "")), str(node.get("style", "upright")))


_TAG_RE = re.compile(r"\\tag\*?\{([^{}]*)\}")
_LABEL_RE = re.compile(r"\\label\{[^{}]*\}")
_NONUMBER_RE = re.compile(r"\\(?:nonumber|notag)\b")
_TEXT_MATH_RE = re.compile(r"\\\((.*?)\\\)|\$([^$]+)\$")


def latex_to_omml(
    latex: str,
    display: bool = False,
    warnings: list[str] | None = None,
    bold: bool = False,
) -> tuple[str, str | None]:
    """Return (OMML XML, optional tag)."""
    tag: str | None = None
    match = _TAG_RE.search(latex)
    if match:
        tag = match.group(1).strip()
    cleaned = _TAG_RE.sub("", latex)
    cleaned = _LABEL_RE.sub("", cleaned)
    cleaned = _NONUMBER_RE.sub("", cleaned)
    parser = LatexParser(cleaned.strip(), warnings)
    global _BOLD
    previous_bold = _BOLD
    _BOLD = bold
    try:
        body = render_node(parser.parse())
    finally:
        _BOLD = previous_bold
    if display:
        return f"<m:oMathPara {M_NS_DECL}><m:oMath>{body}</m:oMath></m:oMathPara>", tag
    return f"<m:oMath {M_NS_DECL}>{body}</m:oMath>", tag


if __name__ == "__main__":
    import sys

    test_warnings: list[str] = []
    result, result_tag = latex_to_omml(sys.stdin.read(), True, test_warnings)
    print(result)
    if result_tag:
        print(f"<!-- tag: {result_tag} -->")
    for warning in test_warnings:
        print(f"warning: {warning}", file=sys.stderr)
