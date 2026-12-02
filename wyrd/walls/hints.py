"""Pattern hints: plain words when the HDL around a wall word matches a known designer pattern.

A hint rests on structure read from the source (`wyrd.walls.hdl`): which condition guards an
assignment, how wide the target is, how many registers one decode enables. It never rests on the
timing numbers, and it is a hint to look, not a diagnosis. The rules and their thresholds are
listed in `docs/user/walls.md`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from wyrd.walls import hdl

WIDE_BITS = 8  # a "wide" register or datapath
PERMUTATION_BITS = 16
DEEP_ARRAY = 8  # array entries that make a read mux "deep"
MIN_ENABLED = 3  # registers one decode must enable
MIN_ARMS = 3  # case arms that assign one wide target
MAX_LISTED = 4
HANDSHAKE = re.compile(r"(start|valid|vld|ready|rdy|ack|req|done|busy|strobe|stb|\bgo\b)", re.I)
_IDENT = re.compile(r"[A-Za-z_]\w*")
_SIMPLE = re.compile(r"^\s*\(?\s*[!~]?\s*[A-Za-z_]\w*\s*\)?\s*$")
_SLICE = re.compile(r"\[\s*\d+\s*:\s*\d+\s*\]")
_NUMBER = re.compile(r"^\s*(\d+|\d*'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_]+)\s*$")
_KEYWORDS = {"if", "else", "begin", "end", "case", "posedge", "negedge", "or", "and"}


@dataclass(frozen=True)
class Hint:
    rule: str
    title: str
    text: str
    evidence: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "rule": self.rule,
            "title": self.title,
            "text": self.text,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True)
class Unit:
    """The statements a wall word or trunk comes from, with the design they are in."""

    design: hdl.Design
    stmts: tuple[hdl.Stmt, ...]

    def registers(self, file: str) -> set[str]:
        return {n for s in self.design.stmts if s.file == file and s.kind == "seq" for n in s.lhs}

    def width(self, s: hdl.Stmt) -> int:
        """Declared width of the target of ``s`` (0 when unknown or only part of it is written)."""
        if s.lhs_indexed or len(s.lhs) != 1:
            return 0
        d = self.design.decl(s.file, s.lhs[0])
        return d.width if d is not None and d.known else 0


Rule = Callable[[Unit], "Hint | None"]


def _names(text: str) -> list[str]:
    return [n for n in _IDENT.findall(text) if n not in _KEYWORDS]


def _where(s: hdl.Stmt) -> str:
    return f"{s.file}:{s.line}"


def wide_register_one_strobe(u: Unit) -> Hint | None:
    for s in u.stmts:
        w = u.width(s)
        if s.kind != "seq" or w < WIDE_BITS:
            continue
        for f in s.frames:
            if f.kind == "if" and _SIMPLE.match(f.text) and "==" not in f.text:
                return Hint(
                    "wide-register-one-strobe",
                    "wide register loaded under one strobe",
                    f"Register {s.lhs[0]} is {w} bits wide and is loaded when `{f.text.strip()}` "
                    "is true, so that one signal is the enable of every bit. The bits arrive "
                    "together and the strobe fans out to all of them.",
                    (
                        f"{_where(s)}: {s.lhs[0]} <= ...",
                        f"enable `{f.text.strip()}` (line {f.line})",
                    ),
                )
    return None


def _decode_frames(u: Unit, s: hdl.Stmt) -> list[hdl.Frame]:
    regs = u.registers(s.file)
    out = []
    for f in s.frames:
        names = _names(f.text)
        case_on_regs = f.kind == "case" and names and all(n in regs for n in names)
        if_on_regs = f.kind in ("if", "else") and "==" in f.text and any(n in regs for n in names)
        if case_on_regs or if_on_regs:
            out.append(f)
    return out


def decode_feeds_enables(u: Unit) -> Hint | None:
    for s in u.stmts:
        if s.kind != "seq":
            continue
        for f in _decode_frames(u, s):
            enabled = sorted(
                {
                    n
                    for t in u.design.stmts
                    if t.file == s.file
                    and t.kind == "seq"
                    and any(g.ident == f.ident for g in t.frames)
                    for n in t.lhs
                }
            )
            if len(enabled) >= MIN_ENABLED:
                listed = ", ".join(enabled[:MAX_LISTED]) + (
                    ", ..." if len(enabled) > MAX_LISTED else ""
                )
                what = "case" if f.kind == "case" else "condition"
                return Hint(
                    "decode-feeds-enables",
                    "state or instruction decode feeding many enables",
                    f"The decode of `{f.text.strip()}` (line {f.line}) chooses which of "
                    f"{len(enabled)} registers load: its outputs are their enables, so the "
                    "decode sits at the start of all those paths.",
                    (f"{what} on `{f.text.strip()}` at line {f.line}", f"registers: {listed}"),
                )
    return None


def mux_in_front_of_wide(u: Unit) -> Hint | None:
    for s in u.stmts:
        w = u.width(s)
        if w < WIDE_BITS or s.kind == "other":
            continue
        for f in s.frames:
            if f.kind != "case":
                continue
            arms = sum(
                1
                for t in u.design.stmts
                if t.file == s.file
                and s.lhs[0] in t.lhs
                and any(g.ident == f.ident for g in t.frames)
            )
            if arms >= MIN_ARMS:
                return Hint(
                    "mux-wide-datapath",
                    "mux in front of a wide datapath",
                    f"{s.lhs[0]} ({w} bits) takes one of {arms} sources chosen by "
                    f"`{f.text.strip()}`: a {arms}-way mux on every bit, with the select "
                    "reaching all of them.",
                    (
                        f"case on `{f.text.strip()}` at line {f.line}",
                        f"{arms} arms assign {s.lhs[0]}",
                    ),
                )
        if s.rhs.count("?") >= 2:
            return Hint(
                "mux-wide-datapath",
                "mux in front of a wide datapath",
                f"{s.lhs[0]} ({w} bits) is chosen by a chain of `?:` operators: a mux "
                "on every bit.",
                (f"{_where(s)}: {s.rhs.count('?') + 1} sources",),
            )
    return None


def register_file_read(u: Unit) -> Hint | None:
    for s in u.stmts:
        for (file, name), d in u.design.decls.items():
            if file != s.file or d.depth < DEEP_ARRAY:
                continue
            for m in re.finditer(rf"\b{re.escape(name)}\s*\[([^\]]*)\]", s.rhs):
                if _names(m.group(1)):
                    return Hint(
                        "register-file-read",
                        "register-file read through a deep mux",
                        f"`{name}` has {d.depth} entries of {d.width} bits and is read with the "
                        f"address `{m.group(1).strip()}`: every bit of the result is a "
                        f"{d.depth}-to-1 mux.",
                        (f"{_where(s)}: {name}[{m.group(1).strip()}]",),
                    )
    return None


def permutation_behind_handshake(u: Unit) -> Hint | None:
    for s in u.stmts:
        if s.kind != "seq" or u.width(s) < PERMUTATION_BITS:
            continue
        shaped = ("{" in s.rhs and len(_SLICE.findall(s.rhs)) >= 2) or (
            "<<" in s.rhs and ">>" in s.rhs
        )
        guard = next((f for f in s.frames if f.kind == "if" and HANDSHAKE.search(f.text)), None)
        if shaped and guard is not None:
            return Hint(
                "permutation-behind-handshake",
                "permutation round behind a handshake",
                f"{s.lhs[0]} ({u.width(s)} bits) is rebuilt from slices of itself or shifts "
                f"when `{guard.text.strip()}` is true: a round of wiring and mixing that "
                "starts from a handshake signal.",
                (f"{_where(s)}: {s.rhs[:60]}", f"guard `{guard.text.strip()}` (line {guard.line})"),
            )
    return None


def state_decode_as_output(u: Unit) -> Hint | None:
    for s in u.stmts:
        if s.kind not in ("assign", "comb"):
            continue
        outs = [n for n in s.lhs if (d := u.design.decl(s.file, n)) and d.direction == "output"]
        regs = u.registers(s.file) - _counters(u, s.file)
        for m in re.finditer(r"([A-Za-z_]\w*)\s*(==|!=)\s*([^&|?:;]+)", s.rhs):
            literal = m.group(3).replace(" ", "").rstrip(")")
            if outs and m.group(1) in regs and _NUMBER.match(literal):
                return Hint(
                    "state-decode-as-output",
                    "state decode used as an output",
                    f"Output {outs[0]} is a compare of register {m.group(1)} with a constant: "
                    "the decode of the state is on the path to the pin.",
                    (f"{_where(s)}: {s.rhs[:60]}",),
                )
    return None


def _counters(u: Unit, file: str) -> set[str]:
    """Registers that a clocked statement sets from themselves plus or minus something."""
    seq = [s for s in u.design.stmts if s.file == file and s.kind == "seq" and len(s.lhs) == 1]
    return {s.lhs[0] for s in seq if re.search(rf"\b{re.escape(s.lhs[0])}\b\s*[+-]", s.rhs)}


def _counter_compare(text: str, counters: set[str]) -> str | None:
    for c in sorted(counters):
        c_re = re.escape(c)
        if re.search(rf"\b{c_re}\b\s*(==|!=)", text) or re.search(rf"(~\||!)\s*{c_re}\b", text):
            return c
    return None


def counter_zero_detect(u: Unit) -> Hint | None:
    for s in u.stmts:
        counters = _counters(u, s.file)
        one_bit = (
            not s.lhs_indexed and s.lhs and (d := u.design.decl(s.file, s.lhs[0])) and d.width == 1
        )
        hit = _counter_compare(s.rhs, counters) if one_bit else None
        if hit is None:
            for f in s.frames:
                hit = _counter_compare(f.text, counters)
                if hit:
                    break
        if hit is not None:
            return Hint(
                "counter-zero-detect",
                "counter compare used as a strobe",
                f"Counter {hit} is compared with a constant and the result acts as a strobe "
                "(it gates or sets another signal): the compare sits behind the counter's "
                "carry or borrow chain.",
                (f"{_where(s)}: {s.rhs[:60] or 'guard'}",),
            )
    return None


RULES: tuple[tuple[str, Rule], ...] = (
    ("wide-register-one-strobe", wide_register_one_strobe),
    ("decode-feeds-enables", decode_feeds_enables),
    ("mux-wide-datapath", mux_in_front_of_wide),
    ("register-file-read", register_file_read),
    ("permutation-behind-handshake", permutation_behind_handshake),
    ("state-decode-as-output", state_decode_as_output),
    ("counter-zero-detect", counter_zero_detect),
)


def hints_for(design: hdl.Design, stmts: list[hdl.Stmt]) -> list[Hint]:
    """Every rule that matches the statements, in the order of ``RULES``."""
    if not stmts:
        return []
    unit = Unit(design, tuple(stmts))
    found = (rule(unit) for _, rule in RULES)
    return [h for h in found if h is not None]
