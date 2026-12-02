"""A small Verilog reader for the pattern hints of `wyrd walls`.

It is not a parser of the language. It reads the statements a designer writes in `always` blocks
and `assign`s (assignment, `if`, `else`, `case`, `begin` / `end`, loops) and the declarations of
widths and array depths, and it keeps for each assignment the frames (`if` and `case` arms) it sits
in. A construct it does not know is skipped up to the next `;`. The hints use only this structure,
so a source it cannot read gives no hint, never a wrong one.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

_TOKEN = re.compile(
    r"\d*'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+|\d[\d_]*|[A-Za-z_$][\w$]*"
    r"|<=|>=|===|!==|==|!=|&&|\|\||<<<|>>>|<<|>>|\+:|-:|~\||\S"
)
_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_QUALIFIERS = {"input", "output", "inout", "reg", "wire", "logic", "signed", "unsigned", "var"}
_DECL_WORDS = {"input", "output", "inout", "reg", "wire", "logic"}
_OPEN = {"(": ")", "[": "]", "{": "}"}
_CLOSE = {")", "]", "}"}
_CASES = {"case", "casez", "casex"}
_LOOPS = {"for", "while", "repeat", "forever"}
_SKIP_BODY = {"function": "endfunction", "task": "endtask"}


@dataclass(frozen=True)
class Tok:
    text: str
    line: int


@dataclass(frozen=True)
class Frame:
    """One `if`, `else` or `case` arm that encloses a statement."""

    ident: int
    kind: str  # "if", "else" or "case"
    text: str  # the condition, or the case selector
    line: int
    arm: str = ""  # case label ("default" for the default arm)


@dataclass(frozen=True)
class Stmt:
    file: str
    line: int
    end: int
    kind: str  # "seq" (clocked always), "comb" (other always), "assign", "other"
    lhs: tuple[str, ...]
    lhs_indexed: bool
    rhs: str
    frames: tuple[Frame, ...]


@dataclass
class Decl:
    width: int = 1
    depth: int = 1
    direction: str = ""
    known: bool = True


@dataclass
class Design:
    """The statements and declarations of the source files of one design."""

    stmts: list[Stmt] = field(default_factory=list)
    decls: dict[tuple[str, str], Decl] = field(default_factory=dict)
    lines: dict[str, list[str]] = field(default_factory=dict)

    def line_text(self, file: str, line: int) -> str | None:
        rows = self.lines.get(file)
        if rows is None or not 1 <= line <= len(rows):
            return None
        return rows[line - 1].strip()

    def decl(self, file: str, name: str) -> Decl | None:
        return self.decls.get((file, name))

    def stmts_at(self, file: str, line: int) -> list[Stmt]:
        """The statements of ``file`` whose lines include ``line`` (the narrowest first)."""
        hit = [s for s in self.stmts if s.file == file and s.line <= line <= s.end]
        return sorted(hit, key=lambda s: s.end - s.line)

    def stmts_of(self, name: str) -> list[Stmt]:
        """The statements that assign the signal ``name``."""
        return [s for s in self.stmts if name in s.lhs]


def tokens(text: str) -> list[Tok]:
    """Tokens of ``text`` with comments blanked (line numbers kept)."""
    blank = _COMMENTS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    out: list[Tok] = []
    for n, row in enumerate(blank.split("\n"), 1):
        out.extend(Tok(m.group(0), n) for m in _TOKEN.finditer(row))
    return out


def _eval(expr: str, params: dict[str, int]) -> int | None:
    """An integer expression of numbers, parameters, + - * / and parentheses, or None."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return None
    return _eval_node(tree.body, params)


def _eval_node(node: ast.expr, params: dict[str, int]) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.Name):
        return params.get(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _eval_node(node.operand, params)
        return None if v is None else -v
    if isinstance(node, ast.BinOp):
        a, b = _eval_node(node.left, params), _eval_node(node.right, params)
        if a is None or b is None:
            return None
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.FloorDiv | ast.Div) and b != 0:
            return a // b
    return None


def _group(toks: list[Tok], i: int) -> tuple[list[Tok], int]:
    """The tokens inside the bracket group that opens at ``toks[i]`` and the index after it."""
    if i >= len(toks) or toks[i].text not in _OPEN:
        return [], i
    depth, j = 0, i
    while j < len(toks):
        if toks[j].text in _OPEN:
            depth += 1
        elif toks[j].text in _CLOSE:
            depth -= 1
            if depth == 0:
                return toks[i + 1 : j], j + 1
        j += 1
    return toks[i + 1 :], len(toks)


def _join(toks: list[Tok]) -> str:
    return " ".join(t.text for t in toks)


def _range_width(inner: list[Tok], params: dict[str, int]) -> int | None:
    parts = _join(inner).split(":")
    if len(parts) != 2:
        return None
    hi, lo = _eval(parts[0], params), _eval(parts[1], params)
    return None if hi is None or lo is None else abs(hi - lo) + 1


class _Reader:
    def __init__(self, file: str, toks: list[Tok]) -> None:
        self.file = file
        self.toks = toks
        self.i = 0
        self.stmts: list[Stmt] = []
        self.next_id = 0

    def _peek(self) -> str:
        return self.toks[self.i].text if self.i < len(self.toks) else ""

    def _skip_to_semicolon(self) -> None:
        depth = 0
        while self.i < len(self.toks):
            t = self.toks[self.i].text
            self.i += 1
            if t in _OPEN:
                depth += 1
            elif t in _CLOSE:
                depth -= 1
            elif t == ";" and depth <= 0:
                return

    def _skip_until(self, word: str) -> None:
        while self.i < len(self.toks) and self.toks[self.i].text != word:
            self.i += 1
        self.i += 1

    def module_items(self) -> None:
        while self.i < len(self.toks):
            t = self._peek()
            start = self.i
            if t in ("always", "always_ff", "always_comb", "always_latch"):
                self._always(t)
            elif t == "assign":
                self.i += 1
                self._assignment("assign", ())
            elif t == "initial":
                self.i += 1
                self._stmt("other", ())
            elif t in _SKIP_BODY:
                self._skip_until(_SKIP_BODY[t])
            else:
                self._skip_to_semicolon()
            if self.i <= start:
                self.i = start + 1

    def _always(self, word: str) -> None:
        self.i += 1
        kind = "seq" if word == "always_ff" else "comb"
        if self._peek() == "@":
            self.i += 1
            inner, self.i = _group(self.toks, self.i)
            if any(t.text in ("posedge", "negedge") for t in inner):
                kind = "seq"
        self._stmt(kind, ())

    def _stmt(self, kind: str, frames: tuple[Frame, ...]) -> None:
        t = self._peek()
        if not t:
            return
        if t == "begin":
            self._block(kind, frames)
        elif t == "if":
            self._if(kind, frames)
        elif t in _CASES:
            self._case(kind, frames)
        elif t in _LOOPS:
            self.i += 1
            _, self.i = _group(self.toks, self.i)
            self._stmt(kind, frames)
        elif t == ";":
            self.i += 1
        elif t in ("end", "endcase", "endmodule", "else"):
            return
        else:
            self._assignment(kind, frames)

    def _block(self, kind: str, frames: tuple[Frame, ...]) -> None:
        self.i += 1
        if self._peek() == ":":
            self.i += 2
        while self.i < len(self.toks) and self._peek() != "end":
            before = self.i
            self._stmt(kind, frames)
            if self.i == before:
                self.i += 1
        self.i += 1

    def _new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    def _if(self, kind: str, frames: tuple[Frame, ...]) -> None:
        line = self.toks[self.i].line
        self.i += 1
        cond, self.i = _group(self.toks, self.i)
        text = _join(cond)
        ident = self._new_id()
        self._stmt(kind, (*frames, Frame(ident, "if", text, line)))
        if self._peek() == "else":
            self.i += 1
            self._stmt(kind, (*frames, Frame(ident, "else", text, line)))

    def _case(self, kind: str, frames: tuple[Frame, ...]) -> None:
        line = self.toks[self.i].line
        self.i += 1
        sel, self.i = _group(self.toks, self.i)
        ident = self._new_id()
        while self.i < len(self.toks) and self._peek() != "endcase":
            label = self._label()
            if label is None:
                break
            self._stmt(kind, (*frames, Frame(ident, "case", _join(sel), line, label)))
        self.i += 1

    def _label(self) -> str | None:
        """Read a case arm label up to its colon; None at a stray token."""
        start, depth = self.i, 0
        while self.i < len(self.toks):
            t = self.toks[self.i].text
            if t in _OPEN:
                depth += 1
            elif t in _CLOSE:
                depth -= 1
            elif t == ":" and depth == 0:
                label = _join(self.toks[start : self.i])
                self.i += 1
                return label
            elif t in ("endcase", ";") and depth == 0:
                return None
            self.i += 1
        return None

    def _assignment(self, kind: str, frames: tuple[Frame, ...]) -> None:
        start, depth, op = self.i, 0, -1
        while self.i < len(self.toks):
            t = self.toks[self.i].text
            if t in _OPEN:
                depth += 1
            elif t in _CLOSE:
                depth -= 1
            elif depth == 0 and t in ("<=", "=") and op < 0:
                op = self.i
            elif t == ";" and depth <= 0:
                break
            self.i += 1
        body = self.toks[start : self.i]
        self.i += 1
        if op < 0 or op == start:
            return
        lhs = self.toks[start:op]
        names = _lhs_names(lhs)
        if not names:
            return
        rhs = self.toks[op + 1 : self.i - 1]
        last = body[-1].line if body else self.toks[start].line
        indexed = any(t.text == "[" for t in lhs)
        self.stmts.append(
            Stmt(self.file, self.toks[start].line, last, kind, names, indexed, _join(rhs), frames)
        )


def _lhs_names(lhs: list[Tok]) -> tuple[str, ...]:
    names: list[str] = []
    depth = 0
    for t in lhs:
        if t.text == "[":
            depth += 1
        elif t.text == "]":
            depth -= 1
        elif depth == 0 and re.fullmatch(r"[A-Za-z_]\w*", t.text) and t.text not in names:
            names.append(t.text)
    return tuple(names)


def _params(toks: list[Tok]) -> dict[str, int]:
    out: dict[str, int] = {}
    i = 0
    while i < len(toks):
        if toks[i].text in ("parameter", "localparam"):
            i += 1
            while i < len(toks) and toks[i].text not in (";", ")"):
                if toks[i].text == "[":
                    _, i = _group(toks, i)
                    continue
                if (
                    re.fullmatch(r"[A-Za-z_]\w*", toks[i].text)
                    and i + 1 < len(toks)
                    and toks[i + 1].text == "="
                ):
                    j = i + 2
                    while j < len(toks) and toks[j].text not in (",", ";", ")"):
                        j += 1
                    v = _eval(_join(toks[i + 2 : j]), out)
                    if v is not None:
                        out[toks[i].text] = v
                    i = j
                    continue
                i += 1
        else:
            i += 1
    return out


def _decls(file: str, toks: list[Tok], params: dict[str, int]) -> dict[tuple[str, str], Decl]:
    out: dict[tuple[str, str], Decl] = {}
    i = 0
    while i < len(toks):
        if toks[i].text not in _DECL_WORDS:
            i += 1
            continue
        direction = ""
        while i < len(toks) and toks[i].text in _QUALIFIERS:
            if toks[i].text in ("input", "output", "inout"):
                direction = toks[i].text
            i += 1
        width, known = 1, True
        if i < len(toks) and toks[i].text == "[":
            inner, i = _group(toks, i)
            w = _range_width(inner, params)
            width, known = (w, True) if w is not None else (1, False)
        i = _decl_names(file, toks, i, (width, known, direction), out)
    return out


def _decl_names(
    file: str,
    toks: list[Tok],
    i: int,
    head: tuple[int, bool, str],
    out: dict[tuple[str, str], Decl],
) -> int:
    width, known, direction = head
    while i < len(toks):
        name = toks[i].text
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or name in _DECL_WORDS:
            break
        i += 1
        depth = 1
        while i < len(toks) and toks[i].text == "[":
            inner, i = _group(toks, i)
            w = _range_width(inner, {})
            depth *= w if w is not None else 1
        if i < len(toks) and toks[i].text == "=":
            while i < len(toks) and toks[i].text not in (",", ";", ")"):
                i += 1
        merge(out, (file, name), Decl(width, depth, direction, known))
        if i < len(toks) and toks[i].text == ",":
            i += 1
            continue
        break
    return i


def merge(out: dict[tuple[str, str], Decl], key: tuple[str, str], new: Decl) -> None:
    """Combine a second declaration of a name (`output y;` then `reg [3:0] y;`)."""
    old = out.get(key)
    if old is None:
        out[key] = new
        return
    if (new.known and new.width > old.width) or not old.known:
        old.width, old.known = new.width, new.known
    old.depth = max(old.depth, new.depth)
    old.direction = old.direction or new.direction


def read_text(file: str, text: str, into: Design) -> None:
    """Add the statements and declarations of one source file."""
    toks = tokens(text)
    into.lines[file] = text.split("\n")
    params = _params(toks)
    for key, decl in _decls(file, toks, params).items():
        merge(into.decls, key, decl)
    rd = _Reader(file, toks)
    rd.module_items()
    into.stmts.extend(rd.stmts)


def load(paths: list[Path]) -> Design:
    """Read Verilog files; statements are keyed by the file's base name (as Odin III names it)."""
    design = Design()
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        read_text(p.name, text, design)
    return design
