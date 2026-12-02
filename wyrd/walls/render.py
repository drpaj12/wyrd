"""Plain-text form of a slack wall report document."""

from __future__ import annotations


def _d(obj: object) -> dict[str, object]:
    return obj if isinstance(obj, dict) else {}


def _l(obj: object) -> list[dict[str, object]]:
    return [x for x in obj if isinstance(x, dict)] if isinstance(obj, list) else []


def _s(obj: object) -> list[str]:
    return [str(x) for x in obj] if isinstance(obj, list) else []


def _l_ints(obj: object) -> list[int]:
    return [x for x in obj if isinstance(x, int)] if isinstance(obj, list) else []


def _fmt(x: object) -> str:
    if x is None:
        return "-"
    return f"{x:g}" if isinstance(x, float) else str(x)


def _where(w: dict[str, object]) -> str:
    return f"{w['file']}:{w['line']}" if w.get("file") else "(no source location)"


def _hint_lines(hints: object, indent: str) -> list[str]:
    out = []
    for h in _l(hints):
        out.append(f"{indent}HINT ({h['title']}; a hint to look, not a diagnosis):")
        out.append(f"{indent}  {h['text']}")
        out += [f"{indent}  evidence: {e}" for e in _s(h.get("evidence"))]
    return out


def _head(doc: dict[str, object]) -> list[str]:
    cls, wall = _d(doc["class"]), _d(doc["wall"])
    head = [
        f"Slack wall: class {cls['class']} ({cls['basis']}), CPD {_fmt(wall.get('cpd_ns'))} ns, "
        f"{_fmt(wall.get('endpoints'))} endpoints",
        f"  {cls['caveat']}",
        f"  Wall height h(1,2,5,10) = {_fmt(wall.get('h1'))}, {_fmt(wall.get('h2'))}, "
        f"{_fmt(wall.get('h5'))}, {_fmt(wall.get('h10'))} endpoints (run 1); "
        f"d10 = {_fmt(wall.get('d10_pct'))}%",
        "",
        "Headroom",
    ]
    head += [f"  {s['text']}" for s in _l(_d(doc["headroom"])["sentences"])]
    head.append(f"  {_d(doc['headroom'])['removal_text']}")
    return head


def _endpoint_line(e: dict[str, object]) -> str:
    bits = []
    if e.get("rel_slack_pct") is not None:
        bits.append(f"{_fmt(e['rel_slack_pct'])}% behind the slowest")
    if e.get("hdl"):
        bits.append(f"at {e['hdl']}")
    return f"      endpoint {e['endpoint']}" + (f" ({', '.join(bits)})" if bits else "")


def _words(doc: dict[str, object]) -> list[str]:
    title = "Wall words (endpoints within 2, 5, 10 % of the slowest)"
    if doc.get("name_map") is False:
        title = (
            "Wall endpoints (names of endpoints, not HDL words; within 2, 5, 10 % of the slowest)"
        )
    out = ["", title]
    for w in _l(doc["words"]):
        where = _d(w["where"])
        out.append(
            f"  {w['label']}: {w['endpoints_2pct']}/{w['endpoints_5pct']}/{w['endpoints_10pct']} "
            f"endpoints, {w['luts_5pct']} LUTs on the 5 % paths, at {_where(where)}"
            + (
                f", in {w['share_of_runs']:.0%} of runs"
                if w.get("share_of_runs") is not None
                else ""
            )
        )
        if where.get("source"):
            out.append(f"      {where['source']}")
        out += [_endpoint_line(e) for e in _l(w.get("endpoints"))]
        if not w.get("endpoints") and doc.get("word_source") == "endpoints.tsv":
            out.append("      (no endpoint of this word within 5 %; the counts include 10 %)")
        lines = [str(n) for n in _l_ints(where.get("lines"))]
        if len(lines) > 1:
            out.append(f"      assigned at lines {', '.join(lines)}")
        out += _hint_lines(w.get("hints"), "      ")
    return out


def _single_run(s: dict[str, object]) -> list[str]:
    out: list[str] = []
    cut_seen = False
    for key, pct in (("x5", 5), ("x2", 2)):
        rows = _l(s.get(key))
        if not rows:
            continue
        out.append(f"  Trunk of this run (trunk.tsv, the LUTs on most {pct} % wall paths):")
        for t in rows:
            cut = ", in one minimum cut" if t.get("in_min_cut") else ""
            share = f"{float(str(t['share'])):.0%}" if t.get("share") is not None else "-"
            out.append(
                f"    {t['rank']}. LUT {t['lut']} at {t['hdl'] or '(no source)'}: "
                f"on {t['paths_through']} wall paths with a LUT ({share}), "
                f"fan-out {_fmt(t['fanout'])}{cut}"
            )
            if t.get("source"):
                out.append(f"       {t['source']}")
            out += _hint_lines(t.get("hints"), "       ")
        cut_seen = cut_seen or any(t.get("in_min_cut") for t in rows)
    if cut_seen:
        out.append(f"    Note: {s['min_cut_note']}")
    return out


def _trunk(doc: dict[str, object]) -> list[str]:
    t = _d(doc["trunk"])
    out = [
        "",
        "Trunk and break size",
        f"  One LUT is on {_fmt(t['trunk_share_5'])} of the 5 % wall paths (share, run 1); "
        f"at least {_fmt(t['break_5'])} LUTs cut every 5 % wall path "
        f"(break ratio {_fmt(t['break_ratio_5'])}; paths without a LUT: {_fmt(t['nolut_5'])}).",
    ]
    out += _single_run(_d(t.get("single_run")))
    if t.get("note"):
        out.append(f"  {t['note']}")
    for lut in _l(t.get("luts")):
        out.append(
            f"  LUT {lut['lut']} at {lut['hdl'] or '(no source)'}: on the wall in "
            f"{lut['wall5_runs']} runs, fan-out {_fmt(lut['fanout'])}"
        )
        if lut.get("source"):
            out.append(f"      {lut['source']}")
        out += _hint_lines(lut.get("hints"), "      ")
    return out


def _balls(doc: dict[str, object]) -> list[str]:
    b = doc.get("balls")
    if not isinstance(b, dict):
        return []
    out = ["", f"Critical balls: {b['count']} (largest {b['main_luts']} LUTs)"]
    for ball in _l(b["shown"]):
        out.append(
            f"  ball {ball['ball']}: {ball['luts']} LUTs, {ball['on_wall_core']} on the wall core"
        )
        for s in _l(ball["statements"]):
            out.append(f"    {s['where']} ({s['luts']} LUTs)  {s['source'] or ''}".rstrip())
    return out


def _tail(doc: dict[str, object]) -> list[str]:
    out = []
    if doc["crucial"]:
        out += ["", "Most crucial HDL statements (cruciality over the runs)"]
        for c in _l(doc["crucial"]):
            out.append(
                f"  {c['where']}  cruciality {_fmt(c['cruciality'])}  {c['source'] or ''}".rstrip()
            )
    out += ["", "HDL lines to look at first"]
    for r in _l(doc["look_at"]):
        out.append(
            f"  {r['rank']}. {r['where']}  core LUTs {r['core_luts']}, wall LUTs {r['wall_luts']}, "
            f"wall endpoints {r['wall_endpoints']}"
            + (f"  [{', '.join(_s(r['hints']))}]" if r["hints"] else "")
        )
        if r["source"]:
            out.append(f"       {r['source']}")
    mux = doc.get("mux_cost")
    if isinstance(mux, list):
        out += ["", "Muxes on the wall (from the mux-cost report)"]
        out += [
            f"  {m['where']} {m['construct']} {m['mux_bits']} mux bits"
            + ("  WALL TRUNK" if m["wall_trunk"] else "")
            for m in _l(mux)
        ] or ["  none"]
    out += ["", *[f"Note: {n}" for n in _s(doc["notes"])]]
    return out


def render(doc: dict[str, object]) -> str:
    return "\n".join([*_head(doc), *_words(doc), *_trunk(doc), *_balls(doc), *_tail(doc)]).rstrip()
