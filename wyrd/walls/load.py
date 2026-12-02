"""Read the files `odin3-flow --walls` writes: `walls.json`, `walls.tsv`, `words-seeds.tsv`,
`luts.tsv`, `endpoints.tsv` and `trunk.tsv` (run 1, exact words and trunk), and the mapped BLIF (for
the fan-out of a LUT in a run that has no `trunk.tsv`)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

WALLS_DIR = "walls"
PASS1 = "pass1"


class LoadError(Exception):
    """The run has no wall to report; the message says why, in one line."""


@dataclass
class Run:
    run_dir: Path
    walls_dir: Path
    doc: dict[str, object]
    words: list[dict[str, str]] = field(default_factory=list)
    words_seeds: list[dict[str, str]] = field(default_factory=list)
    luts: list[dict[str, str]] = field(default_factory=list)
    pass1: bool = False
    endpoints: list[dict[str, str]] = field(default_factory=list)
    trunk_rows: list[dict[str, str]] = field(default_factory=list)


def read_tsv(path: Path) -> list[dict[str, str]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    if not lines:
        return []
    head = lines[0].split("\t")
    return [dict(zip(head, row.split("\t"), strict=False)) for row in lines[1:] if row]


def _walls_dir(path: Path, prefer_pass1: bool) -> tuple[Path, bool]:
    if (path / "walls.json").is_file():
        return path, path.name == WALLS_DIR and path.parent.name == PASS1
    pass1 = path / PASS1 / WALLS_DIR
    plain = path / WALLS_DIR
    order = [pass1, plain] if prefer_pass1 else [plain, pass1]
    for d in order:
        if (d / "walls.json").is_file():
            return d, d == pass1
    raise LoadError(f"no walls/walls.json in {path} (run odin3-flow with --walls)")


def load(path: Path, prefer_pass1: bool = False) -> Run:
    """The wall files of a run directory (or of a `walls/` directory itself)."""
    wdir, is_pass1 = _walls_dir(path, prefer_pass1)
    try:
        doc = json.loads((wdir / "walls.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LoadError(f"cannot read {wdir / 'walls.json'}: {e}") from e
    if not isinstance(doc, dict) or "wall" not in doc:
        raise LoadError(f"{wdir / 'walls.json'} holds no wall (the walls step failed?)")
    run_dir = wdir.parent.parent if is_pass1 else wdir.parent
    if wdir == path:
        run_dir = wdir.parent.parent if wdir.parent.name == PASS1 else wdir.parent
    return Run(
        run_dir,
        wdir,
        doc,
        read_tsv(wdir / "walls.tsv"),
        read_tsv(wdir / "words-seeds.tsv"),
        read_tsv(wdir / "luts.tsv"),
        is_pass1,
        read_tsv(wdir / "endpoints.tsv"),
        read_tsv(wdir / "trunk.tsv"),
    )


def _blif_lines(text: str) -> list[str]:
    return re.sub(r"\\\n", " ", text).split("\n")


def fanouts(blif: Path) -> dict[str, int]:
    """How many gates, latches, blocks and outputs read each net of a BLIF."""
    try:
        text = blif.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    out: dict[str, int] = {}
    for line in _blif_lines(text):
        words = line.split()
        if not words:
            continue
        if words[0] == ".names" and len(words) > 2:
            pins = words[1:-1]
        elif words[0] == ".latch" and len(words) > 2:
            pins = [words[1]]
        elif words[0] == ".subckt":
            pins = [w.split("=", 1)[1] for w in words[2:] if "=" in w]
        elif words[0] == ".outputs":
            pins = words[1:]
        else:
            continue
        for p in pins:
            out[p] = out.get(p, 0) + 1
    return out


def find_blif(run_dir: Path) -> Path | None:
    found = sorted((run_dir / "odin3").glob("*.blif"))
    return found[0] if found else None


def log_sources(run_dir: Path) -> list[Path]:
    """Verilog files named by the first line of the flow's Odin III log (only those that exist)."""
    log = run_dir / "odin3" / "odin3.log"
    try:
        first = log.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
    except OSError:
        return []
    found = re.search(r"read_verilog[^;]*", first)
    names = re.findall(r'"([^"]+\.s?v)"', found.group(0)) if found else []
    return [Path(n) for n in names if Path(n).is_file()]
