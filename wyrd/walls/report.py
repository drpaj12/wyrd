"""The designer report of a slack wall run. JSON schema 2 (`wyrd-walls`)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from wyrd.walls import hdl, hints
from wyrd.walls.load import Run, fanouts

SCHEMA = "wyrd-walls"
SCHEMA_VERSION = 2  # 2: word_source, words[].endpoints, trunk.single_run
TOP_BALLS = 5
TOP_CRUCIAL = 5
TOP_RANK = 10
TOP_LINES = 3
TOP_ENDPOINTS = 3
MIN_SEEDS_NUMBER = 5
MIN_SEEDS_BALLS = 10
_LOC = re.compile(r"^(?P<file>.+):(?P<line>\d+)$")
_STMT_PREFIX = ("stmt:", "padstmt:")
_REG_PREFIX = ("reg:", "out:")


def _dict(obj: object, key: str) -> dict[str, object]:
    v = obj.get(key) if isinstance(obj, dict) else None
    return v if isinstance(v, dict) else {}


def _num(obj: object, key: str) -> float | None:
    v = obj.get(key) if isinstance(obj, dict) else None
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:g}"


def _int(text: str | None) -> int:
    try:
        return int(float(text)) if text not in (None, "") else 0
    except ValueError:
        return 0


def _has_rank(row: dict[str, str]) -> bool:
    try:
        return int(float(row.get("rank") or "")) >= 1
    except ValueError:
        return False


def _float(text: str | None) -> float | None:
    try:
        return float(text) if text not in (None, "") else None
    except ValueError:
        return None


def split_loc(text: str) -> tuple[str, int] | None:
    m = _LOC.match(text.strip())
    return (m.group("file"), int(m.group("line"))) if m else None


@dataclass
class Inputs:
    run: Run
    design: hdl.Design
    blif: Path | None = None
    mux_cost: dict[str, object] | None = None
    limit: int | None = None
    notes: list[str] = field(default_factory=list)


def _word_loc(word: str) -> tuple[str, int] | None:
    for p in _STMT_PREFIX:
        if word.startswith(p):
            return split_loc(word[len(p) :])
    return None


def _word_stmts(design: hdl.Design, word: str) -> list[hdl.Stmt]:
    loc = _word_loc(word)
    if loc is not None:
        return design.stmts_at(*loc)[:1] or []
    for p in _REG_PREFIX:
        if word.startswith(p):
            return design.stmts_of(word[len(p) :])
    return []


def _where(
    design: hdl.Design,
    word: str,
    stmts: list[hdl.Stmt],
    ends: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """Where a word is in the source: the statement of a `stmt:` word, the statements the reader
    found for a register or output, else (a run with endpoints.tsv) the source location Odin III
    gives the worst endpoint of the word."""
    loc = _word_loc(word)
    if loc is None and stmts:
        loc = (stmts[0].file, stmts[0].line)
    from_end = False
    if loc is None:
        loc = next((p for e in ends or [] if (p := split_loc(str(e.get("hdl") or "")))), None)
        from_end = loc is not None
    if loc is None:
        return {"file": None, "line": None, "source": None, "lines": []}
    text = design.line_text(*loc)
    return {
        "file": loc[0],
        "line": loc[1],
        "source": f"{text} (worst endpoint)" if from_end and text else text,
        "lines": sorted({s.line for s in stmts}) if stmts else [loc[1]],
    }


def _has_name_map(doc: dict[str, object]) -> bool:
    return doc.get("name_map") is not False


def _endpoint_rows(inp: Inputs) -> dict[str, list[dict[str, object]]]:
    """The endpoints within 5 % of the slowest, by word, worst first (endpoints.tsv; run 1)."""
    out: dict[str, list[dict[str, object]]] = defaultdict(list)
    for r in inp.run.endpoints:
        if r.get("in5") != "1":
            continue
        out[r.get("word", "")].append(
            {
                "endpoint": r.get("endpoint"),
                "pad": r.get("pad") == "1",
                "rel_slack_pct": _float(r.get("rel_slack_pct")),
                "slack_ns": _float(r.get("slack_ns")),
                "hdl": r.get("file_line") or None,
                "name": r.get("prov_name") or None,
            }
        )
    for v in out.values():
        v.sort(
            key=lambda e: (
                e["rel_slack_pct"] is None,
                e["rel_slack_pct"] or 0.0,
                str(e["endpoint"]),
            )
        )
    return out


def _word_rows(inp: Inputs) -> list[dict[str, object]]:
    seeds = {r["word"]: r for r in inp.run.words_seeds}
    ends = _endpoint_rows(inp)
    rows = []
    for r in inp.run.words:
        stmts = _word_stmts(inp.design, r["word"])
        mine = ends.get(r["word"], [])
        extra = seeds.get(r["word"], {})
        found = hints.hints_for(inp.design, stmts) if _has_name_map(inp.run.doc) else []
        rows.append(
            {
                "word": r["word"],
                "label": r.get("label", r["word"]),
                "endpoints_2pct": _int(r.get("endpoints_2pct")),
                "endpoints_5pct": _int(r.get("endpoints_5pct")),
                "endpoints_10pct": _int(r.get("endpoints_10pct")),
                "luts_5pct": _int(r.get("luts_5pct")),
                "runs_in_wall5": _int(extra.get("runs_in_wall5")) if extra else None,
                "share_of_runs": _float(extra.get("share_of_runs")),
                "where": _where(inp.design, r["word"], stmts, mine),
                "endpoints": mine[: inp.limit or TOP_ENDPOINTS],
                "hints": [h.as_dict() for h in found],
            }
        )
    return rows


def _seed_wall(doc: dict[str, object]) -> dict[str, object]:
    return _dict(_dict(doc, "seeds"), "wall")


def _median(seed_wall: dict[str, object], key: str) -> float | None:
    return _num(_dict(seed_wall, key), "median")


def class_block(doc: dict[str, object]) -> dict[str, object]:
    runs = int(_num(doc, "seeds_routed") or 1)
    sw = _seed_wall(doc)
    wall = _dict(doc, "wall")
    if runs >= 2 and sw.get("class"):
        cls, basis = sw["class"], f"median wall of {runs} runs"
        caveat = (
            "A class of the median wall: steady from 10 runs."
            if runs >= MIN_SEEDS_BALLS
            else "Fewer than 10 runs: a flag, not a measured class (10 runs make it steady)."
        )
    else:
        cls, basis = wall.get("class"), "single run"
        caveat = (
            "One run is a single placement and route: the class is a flag, "
            "and the class of the median over seeds is the better statement."
        )
    return {"class": cls, "basis": basis, "runs": runs, "caveat": caveat}


def _gain_row(doc: dict[str, object], x: int) -> dict[str, object]:
    sw = _seed_wall(doc)
    g = _dict(_dict(doc, "headroom"), f"gain{x}")
    runs = int(_num(doc, "seeds_routed") or 1)
    if runs >= 2:
        e, w, b = (_median(sw, f"h{x}"), _median(sw, f"words{x}"), _median(sw, f"break{x}"))
        basis = f"median of {runs} runs"
    else:
        e, w, b = _num(g, "E"), _num(g, "W"), _num(g, "B")
        basis = "single run"
    text = (
        f"To gain {x}% of the clock period, speed up {_fmt(e)} endpoints in {_fmt(w)} HDL "
        f"words through at least {_fmt(b)} shared LUTs ({basis})."
    )
    return {"x_pct": x, "endpoints": e, "words": w, "break": b, "basis": basis, "text": text}


def headroom_block(doc: dict[str, object]) -> dict[str, object]:
    head = _dict(doc, "headroom")
    removal = _num(head, "removal_gain_pct")
    note = head.get("removal_gain_note")
    note = note if isinstance(note, str) else None
    if removal is None:
        text = (
            "Fixing the worst path alone: not defined, every listed path shares a LUT "
            "with the worst path (no LUT-disjoint path in the report)."
        )
    elif removal == 0:
        text = note or "Fixing the worst path alone gains nothing: another path ties with it."
    else:
        text = f"Fixing the worst path alone would lower the period by {removal:.2f}%."
    return {
        "sentences": [_gain_row(doc, 2), _gain_row(doc, 5)],
        "removal_gain_pct": removal,
        "removal_text": text,
        "removal_note": note,
    }


@dataclass
class _Line:
    key: str
    wall_endpoints: int = 0
    wall_lut_runs: float = 0.0
    wall_luts: int = 0
    core_luts: int = 0
    ball_luts: int = 0
    crucial: float | None = None
    rho: float | None = None
    words: set[str] = field(default_factory=set)


def _lines(inp: Inputs, rows: list[dict[str, object]], runs: int) -> dict[str, _Line]:
    out: dict[str, _Line] = {}

    def line(key: str) -> _Line:
        return out.setdefault(key, _Line(key))

    for w in rows:
        where = w["where"]
        assert isinstance(where, dict)
        lines = where.get("lines") or []
        by_register = str(w["word"]).startswith(_REG_PREFIX)
        if where.get("file") and isinstance(lines, list) and not (by_register and inp.run.luts):
            for n in lines:
                a = line(f"{where['file']}:{n}")
                a.wall_endpoints += int(str(w["endpoints_5pct"]))
                a.words.add(str(w["label"]))
    for r in inp.run.luts:
        key = r.get("hdl", "")
        if not key:
            continue
        a = line(key)
        wall_runs = _int(r.get("wall5_runs"))
        if wall_runs:
            a.wall_luts += 1
            a.wall_lut_runs += wall_runs / max(runs, 1)
        a.core_luts += 1 if r.get("core") == "1" else 0
        a.ball_luts += 1 if r.get("ball") else 0
        c, rho = _float(r.get("cruciality")), _float(r.get("rho_N"))
        a.crucial = c if a.crucial is None or (c is not None and c > a.crucial) else a.crucial
        a.rho = rho if a.rho is None or (rho is not None and rho > a.rho) else a.rho
    return out


def _source(design: hdl.Design, key: str) -> str | None:
    loc = split_loc(key)
    return design.line_text(*loc) if loc else None


def rank_block(inp: Inputs, lines: dict[str, _Line]) -> list[dict[str, object]]:
    """Source lines to look at: core wall LUTs first, then wall LUT runs, then wall endpoints."""
    live = [a for a in lines.values() if a.wall_endpoints or a.wall_luts]
    live.sort(key=lambda a: (-a.core_luts, -a.wall_lut_runs, -a.wall_endpoints, a.key))
    rows = []
    for rank, a in enumerate(live[: inp.limit or TOP_RANK], 1):
        loc = split_loc(a.key)
        stmts = inp.design.stmts_at(*loc)[:1] if loc else []
        rows.append(
            {
                "rank": rank,
                "where": a.key,
                "source": _source(inp.design, a.key),
                "core_luts": a.core_luts,
                "wall_luts": a.wall_luts,
                "wall_lut_runs": round(a.wall_lut_runs, 3),
                "wall_endpoints": a.wall_endpoints,
                "hints": [h.rule for h in hints.hints_for(inp.design, stmts)],
            }
        )
    return rows


def trunk_block(inp: Inputs, runs: int) -> dict[str, object]:
    doc = inp.run.doc
    ties = _dict(doc, "ties")
    sw = _seed_wall(doc)
    out: dict[str, object] = {
        "trunk_share_2": _num(ties, "trunk2"),
        "trunk_share_5": _num(ties, "trunk5"),
        "break_2": _num(ties, "break2"),
        "break_5": _num(ties, "break5"),
        "break_ratio_5": _num(ties, "break_ratio5"),
        "nolut_5": _num(ties, "nolut5"),
        "break_5_median": _median(sw, "break5"),
        "trunk_share_5_median": _median(sw, "trunk5"),
        "luts": None,
        "single_run": _single_run_trunk(inp),
    }
    if not inp.run.luts:
        out["note"] = (
            f"The wall core over the runs is named from {MIN_SEEDS_BALLS} seeds "
            f"(--walls-seeds {MIN_SEEDS_BALLS}); this run has {runs}."
            if out["single_run"]
            else f"The LUTs of the trunk are named from {MIN_SEEDS_BALLS} seeds "
            f"(--walls-seeds {MIN_SEEDS_BALLS}); this run has {runs}."
        )
        return out
    core = [r for r in inp.run.luts if r.get("core") == "1"]
    core.sort(key=lambda r: (-_int(r.get("wall5_runs")), r.get("lut", "")))
    fan = fanouts(inp.blif) if inp.blif else {}
    luts = [_trunk_lut(inp, r, fan, runs) for r in core[: inp.limit or TOP_RANK]]
    seen: set[object] = set()
    for lut in luts:  # the hints of a line are given once, with its first LUT
        if lut["hdl"] in seen:
            lut["hints"] = []
        seen.add(lut["hdl"])
    out["luts"] = luts
    return out


MIN_CUT_NOTE = (
    '"in one minimum cut" marks a LUT that is in one fixed minimum cut of the 5 % wall paths '
    "(the one nearest the path starts); other minimum cuts can exist."
)


def _trunk_row(inp: Inputs, r: dict[str, str]) -> dict[str, object]:
    loc = split_loc(r.get("file_line", ""))
    stmts = inp.design.stmts_at(*loc)[:1] if loc else []
    return {
        "rank": _int(r.get("rank")),
        "lut": r.get("atom"),
        "name": r.get("prov_name") or None,
        "hdl": r.get("file_line") or None,
        "source": _source(inp.design, r.get("file_line", "")),
        "paths_through": _int(r.get("paths_through")),
        "share": _float(r.get("share")),
        "fanout": _int(r.get("fanout")),
        "in_min_cut": r.get("in_min_cut") == "1",
        "hints": [h.as_dict() for h in hints.hints_for(inp.design, stmts)],
    }


def _single_run_trunk(inp: Inputs) -> dict[str, object] | None:
    """The trunk of run 1 from trunk.tsv: for x = 2 and 5, the LUTs on most wall paths, with the
    HDL name and line, the fan-out and the minimum-cut mark as the file gives them. None when the
    run has no trunk.tsv (an older Odin III)."""
    if not inp.run.trunk_rows:
        return None
    lists: dict[str, list[dict[str, object]]] = {"x2": [], "x5": []}
    seen: set[str] = set()
    for r in inp.run.trunk_rows:
        key = f"x{r.get('x')}"
        if key not in lists or not _has_rank(r):
            continue  # another x, or a row without a rank: it cannot be placed in the list
        row = _trunk_row(inp, r)
        hdl_key = f"{key}:{row['hdl']}"
        if row["hdl"] and hdl_key in seen:  # hints of a line: once per list, with its first LUT
            row["hints"] = []
        if row["hdl"]:
            seen.add(hdl_key)
        lists[key].append(row)
    for key, rows in lists.items():
        rows.sort(key=lambda t: int(str(t["rank"])))
        lists[key] = rows[: inp.limit or TOP_RANK]
    return {"source": "trunk.tsv", "min_cut_note": MIN_CUT_NOTE, **lists}


def _trunk_lut(inp: Inputs, r: dict[str, str], fan: dict[str, int], runs: int) -> dict[str, object]:
    loc = split_loc(r.get("hdl", ""))
    stmts = inp.design.stmts_at(*loc)[:1] if loc else []
    return {
        "lut": r.get("lut"),
        "hdl": r.get("hdl") or None,
        "source": _source(inp.design, r.get("hdl", "")),
        "wall5_runs": _int(r.get("wall5_runs")),
        "share_of_runs": round(_int(r.get("wall5_runs")) / max(runs, 1), 3),
        "fanout": fan.get(r.get("lut", "")),
        "hints": [h.as_dict() for h in hints.hints_for(inp.design, stmts)],
    }


def _top_lines(rows: list[dict[str, str]]) -> list[tuple[str, int]]:
    count: dict[str, int] = defaultdict(int)
    for r in rows:
        if r.get("hdl"):
            count[r["hdl"]] += 1
    return sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_LINES]


def balls_block(inp: Inputs) -> dict[str, object] | None:
    seeds = _dict(inp.run.doc, "seeds")
    summary = _dict(seeds, "balls")
    if not inp.run.luts or not summary:
        return None
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in inp.run.luts:
        if r.get("ball"):
            groups[r["ball"]].append(r)
    ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    rows = []
    for num, members in ranked[: inp.limit or TOP_BALLS]:
        rows.append(
            {
                "ball": int(num),
                "luts": len(members),
                "on_wall_core": sum(1 for r in members if r.get("core") == "1"),
                "statements": [
                    {"where": k, "luts": n, "source": _source(inp.design, k)}
                    for k, n in _top_lines(members)
                ],
            }
        )
    return {
        "count": summary.get("count"),
        "main_luts": summary.get("main_luts"),
        "main_share_of_design": summary.get("main_share_of_design"),
        "shown": rows,
    }


def crucial_block(inp: Inputs, lines: dict[str, _Line]) -> list[dict[str, object]]:
    have = [a for a in lines.values() if a.crucial is not None and a.crucial > 0]
    have.sort(key=lambda a: (-(a.crucial or 0), a.key))
    return [
        {
            "where": a.key,
            "source": _source(inp.design, a.key),
            "cruciality": round(a.crucial or 0, 4),
            "rho_n": a.rho,
        }
        for a in have[: inp.limit or TOP_CRUCIAL]
    ]


def mux_pairing(inp: Inputs, lines: dict[str, _Line]) -> list[dict[str, object]] | None:
    """Muxes of a `wyrd mux-cost --json` report that are on the wall or are its trunk."""
    if inp.mux_cost is None:
        return None
    rows = inp.mux_cost.get("muxes")
    out: list[dict[str, object]] = []
    for m in rows if isinstance(rows, list) else []:
        key = f"{m.get('file')}:{m.get('line')}"
        a = lines.get(key)
        if a is None or not (a.wall_luts or a.wall_endpoints):
            continue
        out.append(
            {
                "where": key,
                "construct": m.get("construct"),
                "mux_bits": m.get("mux_bits"),
                "wall_trunk": a.core_luts > 0,
                "on_wall": True,
            }
        )
    return out


def failed_block(doc: dict[str, object]) -> list[dict[str, object]]:
    raw = doc.get("failed_seeds")
    return [dict(f) for f in raw if isinstance(f, dict)] if isinstance(raw, list) else []


def run_notes(doc: dict[str, object]) -> list[str]:
    """Plain statements on how far the numbers can be trusted (cut report, clocks, seeds, names)."""
    notes: list[str] = []
    rep = _dict(doc, "report")
    if rep.get("truncated"):
        sat = rep.get("saturated_at")
        where = (
            f" (margins {', '.join(str(x) for x in sat)} %)"
            if isinstance(sat, list) and sat
            else ""
        )
        notes.append(
            "The timing report was cut: counts at the margins it reaches are lower bounds"
            f"{where}. Raise --walls-paths."
        )
    if rep.get("multi_clock"):
        n = rep.get("clocks")
        notes.append(
            f"The design has {n if n else 'several'} clocks: "
            "the wall is over all clock domains together."
        )
    failed = failed_block(doc)
    if failed:
        got, want = _num(doc, "seeds_routed"), _num(doc, "seeds_requested")
        n_req = f"{int(want)}" if want else f"{int(got or 0) + len(failed)}"
        why = "; ".join(f"seed {f.get('seed')}: {f.get('reason', 'did not route')}" for f in failed)
        notes.append(
            f"{len(failed)} of {n_req} seeds did not route and are left out of the "
            f"statistics ({why})."
        )
    if not _has_name_map(doc):
        notes.append(
            "No name map: every wall word is an endpoint name, not an HDL word, so word counts "
            "and the words in the headroom sentences mean little, and no pattern hints are given "
            "(run with provenance on and without --timing-legacy)."
        )
    elif (m := _num(_dict(doc, "provenance"), "mapped5")) is not None and m < 1:
        notes.append(
            f"The name map covers {m:.0%} of the 5 % wall endpoints; the rest are unmapped."
        )
    return notes


def build(inp: Inputs) -> dict[str, object]:
    doc = inp.run.doc
    runs = int(_num(doc, "seeds_routed") or 1)
    rows = _word_rows(inp)
    lines = _lines(inp, rows, runs)
    notes = list(inp.notes)
    if not inp.design.lines:
        notes.append("No source files: no source line text and no pattern hints (give --src).")
    if runs < MIN_SEEDS_NUMBER:
        notes.append("Fewer than 5 runs: quote the median of 5 runs for the number.")
    if not inp.run.endpoints and not inp.run.trunk_rows:
        notes.append(
            "This run has no endpoints.tsv and no trunk.tsv (written by newer Odin III): the words "
            "are counts per word and the trunk is named from 10 seeds."
        )
    notes += run_notes(doc)
    seed_notes = _dict(doc, "seeds").get("notes")
    if isinstance(seed_notes, list):
        notes += [str(n) for n in seed_notes]
    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "run_dir": str(inp.run.run_dir),
        "pass1": inp.run.pass1,
        "runs": runs,
        "wall": _dict(doc, "wall"),
        "class": class_block(doc),
        "headroom": headroom_block(doc),
        "word_source": "endpoints.tsv" if inp.run.endpoints else "walls.tsv",
        "words": rows[: inp.limit] if inp.limit else rows,
        "trunk": trunk_block(inp, runs),
        "balls": balls_block(inp),
        "crucial": crucial_block(inp, lines),
        "look_at": rank_block(inp, lines),
        "mux_cost": mux_pairing(inp, lines),
        "report": _dict(doc, "report"),
        "name_map": _has_name_map(doc),
        "mapped5": _num(_dict(doc, "provenance"), "mapped5"),
        "failed_seeds": failed_block(doc),
        "notes": notes,
    }
