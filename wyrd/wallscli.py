"""`wyrd walls`: the slack wall of a routed run as a designer report, tied to the HDL lines."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from wyrd import settings
from wyrd.walls import flow, hdl, load, render, report

SOURCE_SUFFIXES = (".v", ".sv")


def add_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser(
        "walls", help="slack wall report: why the design will not get faster, per HDL line"
    )
    p.add_argument(
        "paths", nargs="+", help="a run directory of odin3-flow --walls, or Verilog files"
    )
    p.add_argument("--top", help="top module (Verilog files only)")
    p.add_argument(
        "--out", metavar="DIR", help="output directory of a flow run (default: walls-out)"
    )
    p.add_argument(
        "--seeds",
        type=int,
        default=flow.DEFAULT_SEEDS,
        metavar="N",
        help=f"VPR seeds of a flow run (default {flow.DEFAULT_SEEDS}; 10 or more names balls)",
    )
    p.add_argument(
        "--src",
        action="append",
        default=[],
        metavar="PATH",
        help="Verilog file or directory of the design (source lines and hints); repeatable",
    )
    p.add_argument("--pass1", action="store_true", help="read pass1/walls of a two-pass run")
    p.add_argument("--mux-cost", metavar="FILE", help="a `wyrd mux-cost --json` file to pair")
    p.add_argument("--json", action="store_true", help="print the report as JSON (schema 1)")
    p.add_argument("--limit", type=int, metavar="N", help="show at most N rows of each table")
    p.add_argument("--odin3", metavar="PATH", help="odin3 binary (default: machine settings)")
    p.add_argument(
        "--odin3-flow", metavar="PATH", help="odin3-flow script (default: machine settings)"
    )
    p.add_argument("--timeout", type=int, default=flow.DEFAULT_TIMEOUT_S, metavar="S")


def _err(msg: str) -> int:
    print(f"wyrd walls: {msg}", file=sys.stderr)
    return 2


def _fail(msg: str) -> int:
    print(f"wyrd walls: {msg}", file=sys.stderr)
    return 1


def _sources(given: list[str]) -> list[Path]:
    out: list[Path] = []
    for g in given:
        p = Path(g)
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.suffix in SOURCE_SUFFIXES)
        else:
            out.append(p)
    return out


def _mux(path: str | None) -> dict[str, object] | None:
    if path is None:
        return None
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "wyrd-mux-cost":
        raise ValueError(f"{path} is not a wyrd mux-cost --json report")
    return doc


def _run_flow(args: argparse.Namespace, files: list[Path]) -> Path:
    s = settings.load(None, {}, partial=True)
    spec = flow.FlowSpec(
        tuple(files),
        args.top,
        Path(args.out or "walls-out").resolve(),
        args.odin3_flow or s.tools["odin3_flow"],
        args.odin3 or s.tools["odin3"],
        args.seeds,
        s.vtr_root,
        args.timeout,
    )
    return flow.run(spec)


def main(args: argparse.Namespace) -> int:
    if args.limit is not None and args.limit < 1:
        return _err("--limit must be at least 1")
    if args.seeds < 1:
        return _err("--seeds must be at least 1")
    paths = [Path(p) for p in args.paths]
    design_files = all(p.suffix in SOURCE_SUFFIXES and p.is_file() for p in paths)
    if not design_files and (len(paths) != 1 or not paths[0].is_dir()):
        return _err("give one run directory or Verilog files")
    try:
        run_dir = _run_flow(args, paths) if design_files else paths[0]
        run = load.load(run_dir, args.pass1)
        srcs = paths if design_files else []
        srcs += _sources(args.src) or ([] if srcs else load.log_sources(run.run_dir))
        inp = report.Inputs(
            run, hdl.load(srcs), load.find_blif(run.run_dir), _mux(args.mux_cost), args.limit
        )
        doc = report.build(inp)
    except (flow.FlowError, load.LoadError, ValueError, OSError) as e:
        return _fail(str(e))
    print(json.dumps(doc, indent=1) if args.json else render.render(doc))
    return 0
