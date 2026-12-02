"""`wyrd walls`: the HDL reader, the pattern hints, the report on a hand-made walls.json fixture,
the usage errors, and (skipped unless the programs are named) one run through a real Odin III.

The fixture in ``tests/data/walls/hand/`` is a made-up run of ``patterns.v`` in the files that
``odin3-flow --walls`` writes (12 seeds); its numbers belong to no real design.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

from wyrd import cli
from wyrd.walls import flow, hdl, hints, load, render, report

DATA = Path(__file__).parent / "data" / "walls"
HAND = DATA / "hand"
EXACT = DATA / "exact"  # one run with endpoints.tsv and trunk.tsv, no seeds
SRC = HAND / "src" / "patterns.v"
REAL = os.environ.get("WYRD_TEST_ODIN3"), os.environ.get("WYRD_TEST_ODIN3_FLOW")


def design(text: str | None = None) -> hdl.Design:
    if text is None:
        return hdl.load([SRC])
    d = hdl.Design()
    hdl.read_text("t.v", text, d)
    return d


def rules_at(d: hdl.Design, file: str, line: int) -> list[str]:
    return [h.rule for h in hints.hints_for(d, d.stmts_at(file, line)[:1])]


def build(mux_cost: dict[str, object] | None = None, limit: int | None = None) -> dict[str, object]:
    run = load.load(HAND)
    inp = report.Inputs(run, design(), load.find_blif(run.run_dir), mux_cost, limit)
    return report.build(inp)


def rows(doc: dict[str, object], key: str) -> list[dict[str, Any]]:
    value = doc[key]
    assert isinstance(value, list)
    return value


class TestHdl(unittest.TestCase):
    def test_widths_depth_and_direction(self) -> None:
        d = design()
        wide = d.decl("patterns.v", "wide")
        mem = d.decl("patterns.v", "mem")
        assert wide is not None and mem is not None
        self.assertEqual((wide.width, wide.direction), (16, "output"))
        self.assertEqual((mem.width, mem.depth), (16, 16))

    def test_statements_and_frames(self) -> None:
        d = design()
        (s,) = d.stmts_at("patterns.v", 18)
        self.assertEqual((s.kind, s.lhs, s.rhs), ("seq", ("wide",), "d"))
        self.assertEqual([(f.kind, f.text) for f in s.frames], [("if", "load")])
        arms = [s for s in d.stmts_of("sel")]
        self.assertEqual([a.frames[0].arm for a in arms], ["3'd0", "3'd1", "3'd2", "default"])
        self.assertEqual(len({a.frames[0].ident for a in arms}), 1)

    def test_parameter_widths(self) -> None:
        d = design("module m #(parameter W = 4)(input clk, output reg [W*2-1:0] q);\nendmodule\n")
        q = d.decl("t.v", "q")
        assert q is not None
        self.assertEqual(q.width, 8)

    def test_else_branch_and_unknown_constructs(self) -> None:
        d = design(
            "module m(input clk, input c, output reg [7:0] q);\n"
            "  genvar i;\n  function f; input x; f = x; endfunction\n"
            "  always @(posedge clk) if (c) q <= 8'd1; else q <= 8'd2;\nendmodule\n"
        )
        kinds = [[f.kind for f in s.frames] for s in d.stmts_of("q")]
        self.assertEqual(kinds, [["if"], ["else"]])


class TestHints(unittest.TestCase):
    def test_each_rule_on_its_pattern(self) -> None:
        d = design()
        self.assertEqual(rules_at(d, "patterns.v", 11), ["decode-feeds-enables"])
        self.assertEqual(rules_at(d, "patterns.v", 18), ["wide-register-one-strobe"])
        self.assertIn("permutation-behind-handshake", rules_at(d, "patterns.v", 21))
        self.assertEqual(rules_at(d, "patterns.v", 25), ["mux-wide-datapath"])
        self.assertEqual(rules_at(d, "patterns.v", 32), ["register-file-read"])
        self.assertEqual(rules_at(d, "patterns.v", 33), ["state-decode-as-output"])
        self.assertEqual(rules_at(d, "patterns.v", 35), ["counter-zero-detect"])

    def test_every_rule_is_listed(self) -> None:
        d = design()
        seen = {r for n in (11, 18, 21, 25, 32, 33, 35) for r in rules_at(d, "patterns.v", n)}
        self.assertEqual(seen, {name for name, _ in hints.RULES})

    def test_evidence_names_the_enable(self) -> None:
        d = design()
        (h,) = hints.hints_for(d, d.stmts_at("patterns.v", 18)[:1])
        self.assertIn("`load`", h.text)
        self.assertIn("16 bits", h.text)
        self.assertTrue(any("patterns.v:18" in e for e in h.evidence))

    def test_no_hint_for_a_narrow_register(self) -> None:
        d = design(
            "module m(input clk, input ld, input [3:0] a, output reg [3:0] q);\n"
            "  always @(posedge clk) if (ld) q <= a;\nendmodule\n"
        )
        self.assertEqual(rules_at(d, "t.v", 2), [])

    def test_two_arm_case_is_not_a_wide_mux(self) -> None:
        d = design(
            "module m(input clk, input s, input [15:0] a, b, output reg [15:0] q);\n"
            "  always @(posedge clk) begin\n    case (s)\n      1'b0: q <= a;\n"
            "      default: q <= b;\n    endcase\n  end\nendmodule\n"
        )
        self.assertEqual(rules_at(d, "t.v", 4), [])

    def test_compound_enable_is_not_one_strobe(self) -> None:
        d = design(
            "module m(input clk, input a, input b, input [15:0] x, output reg [15:0] q);\n"
            "  always @(posedge clk) if (a & b) q <= x;\nendmodule\n"
        )
        self.assertEqual(rules_at(d, "t.v", 2), [])

    def test_no_statements_no_hints(self) -> None:
        self.assertEqual(hints.hints_for(hdl.Design(), []), [])


class TestReport(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = build()

    def test_class_and_headroom(self) -> None:
        cls = self.doc["class"]
        assert isinstance(cls, dict)
        self.assertEqual((cls["class"], cls["runs"]), ("tall", 12))
        self.assertIn("median wall of 12 runs", str(cls["basis"]))
        head = self.doc["headroom"]
        assert isinstance(head, dict)
        s2, s5 = head["sentences"]
        self.assertEqual(
            s2["text"],
            "To gain 2% of the clock period, speed up 4 endpoints in 3 HDL words through at "
            "least 2 shared LUTs (median of 12 runs).",
        )
        self.assertEqual((s5["endpoints"], s5["words"], s5["break"]), (11.0, 6.0, 3.0))
        self.assertIn("0.80%", str(head["removal_text"]))

    def test_words_have_location_source_and_hints(self) -> None:
        words = {str(w["word"]): w for w in rows(self.doc, "words")}
        wide = words["reg:wide"]
        self.assertEqual(wide["where"]["file"], "patterns.v")
        self.assertEqual(wide["where"]["line"], 18)
        self.assertEqual(wide["where"]["source"], "if (load) wide <= d;")
        self.assertEqual(wide["hints"][0]["rule"], "wide-register-one-strobe")
        self.assertEqual(wide["share_of_runs"], 1.0)
        stmt = words["stmt:patterns.v:25"]
        self.assertEqual(stmt["where"]["source"], "3'd0: sel <= d;")
        self.assertEqual(stmt["hints"][0]["rule"], "mux-wide-datapath")
        self.assertEqual(words["out:tick"]["hints"][0]["rule"], "counter-zero-detect")

    def test_trunk_names_core_luts_with_fanout(self) -> None:
        trunk = self.doc["trunk"]
        assert isinstance(trunk, dict)
        self.assertEqual((trunk["break_5"], trunk["nolut_5"]), (3, 1))
        luts = trunk["luts"]
        self.assertEqual([x["lut"] for x in luts], ["la", "lb", "lc"])
        self.assertEqual([x["fanout"] for x in luts], [3, 1, 1])
        self.assertEqual(luts[0]["hdl"], "patterns.v:18")
        self.assertEqual(luts[0]["hints"][0]["rule"], "wide-register-one-strobe")
        self.assertEqual(luts[1]["hints"], [])  # same line as the first: hints given once

    def test_balls_and_crucial(self) -> None:
        balls = self.doc["balls"]
        assert isinstance(balls, dict)
        self.assertEqual((balls["count"], balls["main_luts"]), (3, 4))
        first = balls["shown"][0]
        self.assertEqual((first["ball"], first["luts"], first["on_wall_core"]), (1, 3, 3))
        self.assertEqual(first["statements"][0]["where"], "patterns.v:18")
        crucial = rows(self.doc, "crucial")
        self.assertEqual([c["where"] for c in crucial][:2], ["patterns.v:18", "patterns.v:25"])

    def test_look_at_ranks_core_lines_first(self) -> None:
        look = self.doc["look_at"]
        assert isinstance(look, list)
        self.assertEqual(
            [r["where"] for r in look][:3], ["patterns.v:18", "patterns.v:25", "patterns.v:21"]
        )
        self.assertEqual(look[0]["core_luts"], 2)
        self.assertEqual(look[0]["source"], "if (load) wide <= d;")
        self.assertNotIn("patterns.v:32", [r["where"] for r in look])

    def test_limit(self) -> None:
        doc = build(limit=2)
        self.assertEqual(len(rows(doc, "look_at")), 2)
        self.assertEqual(len(rows(doc, "words")), 2)

    def test_mux_pairing_marks_wall_trunk(self) -> None:
        mux: dict[str, object] = {
            "schema": "wyrd-mux-cost",
            "muxes": [
                {"file": "patterns.v", "line": 25, "construct": "case", "mux_bits": 48},
                {"file": "patterns.v", "line": 21, "construct": "?:", "mux_bits": 16},
                {"file": "patterns.v", "line": 32, "construct": "index", "mux_bits": 15},
            ],
        }
        paired = rows(build(mux_cost=mux), "mux_cost")
        self.assertEqual(
            [(r["where"], r["wall_trunk"]) for r in paired],
            [("patterns.v:25", True), ("patterns.v:21", False)],
        )
        self.assertIsNone(self.doc["mux_cost"])

    def test_json_is_schema_2(self) -> None:
        self.assertEqual((self.doc["schema"], self.doc["schema_version"]), ("wyrd-walls", 2))
        json.dumps(self.doc)

    def test_text_report(self) -> None:
        text = render.render(self.doc)
        for want in (
            "Slack wall: class tall",
            "To gain 5% of the clock period",
            "if (load) wide <= d;",
            "HINT (wide register loaded under one strobe; a hint to look, not a diagnosis)",
            "LUT la at patterns.v:18",
            "fan-out 3",
            "Critical balls: 3",
            "HDL lines to look at first",
            "1. patterns.v:18",
        ):
            self.assertIn(want, text)

    def test_no_source_gives_a_note_and_no_hints(self) -> None:
        run = load.load(HAND)
        doc = report.build(report.Inputs(run, hdl.Design()))
        self.assertTrue(any("No source files" in str(n) for n in rows(doc, "notes")))
        self.assertTrue(all(not w["hints"] for w in rows(doc, "words")))


def build_exact(src: bool = True, limit: int | None = None) -> dict[str, object]:
    run = load.load(EXACT)
    d = design() if src else hdl.Design()
    return report.build(report.Inputs(run, d, load.find_blif(run.run_dir), None, limit))


class TestExact(unittest.TestCase):
    """A single run with endpoints.tsv and trunk.tsv: exact words per endpoint and the trunk."""

    def setUp(self) -> None:
        self.doc = build_exact()

    def test_loaded(self) -> None:
        run = load.load(EXACT)
        self.assertEqual((len(run.endpoints), len(run.trunk_rows), len(run.luts)), (5, 4, 0))
        self.assertEqual(self.doc["word_source"], "endpoints.tsv")
        self.assertEqual(self.doc["runs"], 1)

    def test_words_list_their_endpoints_worst_first(self) -> None:
        wide = next(w for w in rows(self.doc, "words") if w["word"] == "reg:wide")
        eps = wide["endpoints"]
        self.assertEqual([e["endpoint"] for e in eps], ["wide[3]", "wide[4]"])
        self.assertEqual((eps[0]["rel_slack_pct"], eps[0]["hdl"]), (0.0, "patterns.v:18"))
        self.assertFalse(eps[0]["pad"])
        rd = next(w for w in rows(self.doc, "words") if w["word"] == "out:rd")
        self.assertTrue(rd["endpoints"][0]["pad"])
        outside = next(w for w in rows(self.doc, "words") if w["word"] == "stmt:patterns.v:11")
        self.assertEqual(outside["endpoints"], [])  # in10 only: not in the 5 % wall

    def test_word_location_from_the_endpoint_when_no_source_is_read(self) -> None:
        doc = build_exact(src=False)
        wide = next(w for w in rows(doc, "words") if w["word"] == "reg:wide")
        self.assertEqual((wide["where"]["file"], wide["where"]["line"]), ("patterns.v", 18))
        self.assertIsNone(wide["where"]["source"])
        rot = next(w for w in rows(doc, "words") if w["word"] == "reg:rot")
        self.assertIsNone(rot["where"]["file"])

    def test_trunk_from_the_file(self) -> None:
        t = self.doc["trunk"]
        assert isinstance(t, dict)
        self.assertIsNone(t["luts"])
        sr = t["single_run"]
        self.assertEqual(sr["source"], "trunk.tsv")
        top = sr["x5"][0]
        self.assertEqual(
            (top["lut"], top["hdl"], top["fanout"], top["in_min_cut"]),
            ("la", "patterns.v:18", 3, True),
        )
        self.assertEqual((top["paths_through"], top["share"]), (7, 0.6))
        self.assertEqual(top["name"], "patterns/$n1@patterns.v:18")
        self.assertEqual(top["source"], "if (load) wide <= d;")
        self.assertEqual([h["rule"] for h in top["hints"]], ["wide-register-one-strobe"])
        self.assertEqual([r["rank"] for r in sr["x5"]], [1, 2, 3])
        self.assertFalse(sr["x5"][1]["in_min_cut"])
        self.assertEqual(sr["x5"][2]["hints"], [])  # the hint of a line is given once
        self.assertEqual(len(sr["x2"]), 1)
        self.assertIn("other minimum cuts can exist", sr["min_cut_note"])
        self.assertIn("this run has 1", str(t["note"]))

    def test_no_note_about_missing_files(self) -> None:
        self.assertFalse(any("no endpoints.tsv" in str(n) for n in rows(self.doc, "notes")))

    def test_text_report(self) -> None:
        text = render.render(self.doc)
        for want in (
            "endpoint wide[3] (0% behind the slowest, at patterns.v:18)",
            "Trunk of this run (trunk.tsv",
            "1. LUT la at patterns.v:18: on 7 wall paths with a LUT (60%), "
            "fan-out 3, in one minimum cut",
            "2. LUT lc at patterns.v:25: on 5 wall paths with a LUT (40%), fan-out 2\n",
            "other minimum cuts can exist",
        ):
            self.assertIn(want, text)

    def test_text_report_prints_both_trunk_lists_and_marks_the_endpoint_location(self) -> None:
        text = render.render(self.doc)
        self.assertIn("LUTs on most 2 % wall paths", text)
        self.assertIn("LUTs on most 5 % wall paths", text)
        self.assertLess(text.index("most 5 % wall paths"), text.index("most 2 % wall paths"))
        text0 = render.render(build_exact(src=False))
        self.assertNotIn("(worst endpoint)", text0)  # no source text, nothing to mark
        wide = next(w for w in rows(self.doc, "words") if w["word"] == "reg:wide")
        self.assertNotIn("(worst endpoint)", str(wide["where"]["source"]))  # its own statement
        self.assertIn("no endpoint of this word within 5 %", text)

    def test_trunk_row_without_a_rank_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "run"
            shutil.copytree(EXACT, root)
            t = root / "walls" / "trunk.tsv"
            lines = t.read_text().splitlines()
            cols = lines[0].split("\t")
            bad = {c: "" for c in cols}
            bad.update(x="5", atom="zz", file_line="patterns.v:18", paths_through="9")
            t.write_text("\n".join(lines + ["\t".join(bad[c] for c in cols)]) + "\n")
            run = load.load(root)
            doc = report.build(report.Inputs(run, design(), None, None, None))
        trunk = doc["trunk"]
        assert isinstance(trunk, dict)
        sr = trunk["single_run"]
        self.assertEqual([r["rank"] for r in sr["x5"]], [1, 2, 3])
        self.assertNotIn("zz", [r["lut"] for r in sr["x5"]])
        self.assertNotIn("0. LUT", render.render(doc))

    def test_limit_applies_to_the_new_lists(self) -> None:
        doc = build_exact(limit=1)
        t = doc["trunk"]
        assert isinstance(t, dict)
        self.assertEqual(len(t["single_run"]["x5"]), 1)
        wide = next(w for w in rows(doc, "words") if w["word"] == "reg:wide")
        self.assertEqual(len(wide["endpoints"]), 1)

    def test_older_run_falls_back_and_says_so(self) -> None:
        doc = build()  # the hand run has neither file
        self.assertEqual(doc["word_source"], "walls.tsv")
        t = doc["trunk"]
        assert isinstance(t, dict)
        self.assertIsNone(t["single_run"])
        self.assertTrue(t["luts"])  # the wall core of the 12 runs, as before
        self.assertTrue(
            any("no endpoints.tsv and no trunk.tsv" in str(n) for n in rows(doc, "notes"))
        )
        self.assertTrue(all(w["endpoints"] == [] for w in rows(doc, "words")))
        self.assertNotIn("Trunk of this run", render.render(doc))

    def test_cli_json(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["walls", str(EXACT), "--src", str(HAND / "src"), "--json"])
        self.assertEqual(code, 0)
        doc = json.loads(out.getvalue())
        self.assertEqual((doc["schema_version"], doc["word_source"]), (2, "endpoints.tsv"))
        self.assertEqual(doc["trunk"]["single_run"]["x5"][0]["lut"], "la")


def build_with(patch: dict[str, object]) -> dict[str, object]:
    """The report of the hand run with top-level walls.json keys replaced or merged."""
    run = load.load(HAND)
    for k, v in patch.items():
        cur = run.doc.get(k)
        run.doc[k] = {**cur, **v} if isinstance(cur, dict) and isinstance(v, dict) else v
    return report.build(report.Inputs(run, design(), load.find_blif(run.run_dir), None, None))


class TestRunNotes(unittest.TestCase):
    def head(self, **kw: object) -> dict[str, Any]:
        h = build_with({"headroom": kw})["headroom"]
        assert isinstance(h, dict)
        return h

    def test_removal_gain_null_is_not_a_tie(self) -> None:
        h = self.head(removal_gain_pct=None)
        self.assertIsNone(h["removal_gain_pct"])
        self.assertIn("not defined", h["removal_text"])
        self.assertIn("shares a LUT", h["removal_text"])
        self.assertNotIn("ties", h["removal_text"])

    def test_removal_gain_zero_is_a_tie(self) -> None:
        h = self.head(removal_gain_pct=0.0, removal_gain_note="tie note from odin3")
        self.assertEqual(h["removal_text"], "tie note from odin3")
        self.assertIn("ties", self.head(removal_gain_pct=0.0)["removal_text"])

    def test_removal_gain_number(self) -> None:
        self.assertIn("1.50%", self.head(removal_gain_pct=1.5)["removal_text"])

    def notes(self, patch: dict[str, object]) -> str:
        return "\n".join(str(n) for n in rows(build_with(patch), "notes"))

    def test_truncated(self) -> None:
        text = self.notes({"report": {"truncated": True, "saturated_at": [5, 10]}})
        self.assertIn("lower bounds", text)
        self.assertIn("5, 10", text)

    def test_multi_clock(self) -> None:
        text = self.notes({"report": {"multi_clock": True, "clocks": 2}})
        self.assertIn("2 clocks", text)
        self.assertIn("all clock domains together", text)

    def test_failed_seeds(self) -> None:
        patch = {"failed_seeds": [{"seed": 4, "W": 80, "reason": "unroutable"}]}
        doc = build_with({**patch, "seeds_requested": 13})
        self.assertEqual(len(rows(doc, "failed_seeds")), 1)
        text = "\n".join(str(n) for n in rows(doc, "notes"))
        self.assertIn("1 of 13 seeds did not route", text)
        self.assertIn("unroutable", text)

    def test_no_name_map_says_words_are_endpoints_and_drops_hints(self) -> None:
        doc = build_with({"name_map": False})
        self.assertIs(doc["name_map"], False)
        self.assertIn("not an HDL word", "\n".join(str(n) for n in rows(doc, "notes")))
        self.assertTrue(all(w["hints"] == [] for w in rows(doc, "words")))
        self.assertIn("not HDL words", render.render(doc))
        self.assertTrue(any(w["hints"] for w in rows(build(), "words")))

    def test_partial_mapping_note(self) -> None:
        text = self.notes({"provenance": {"mapped5": 0.4}})
        self.assertIn("40%", text)

    def test_clean_run_has_no_run_notes(self) -> None:
        self.assertEqual(report.run_notes(load.load(HAND).doc), [])


class TestSingleRun(unittest.TestCase):
    """A run without seeds: no LUT table, so the trunk is a share only."""

    def test_single_run_wall(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            wd = Path(t) / "walls"
            wd.mkdir()
            doc = json.loads((HAND / "walls" / "walls.json").read_text())
            for k in ("seeds", "seeds_requested", "seeds_routed"):
                del doc[k]
            (wd / "walls.json").write_text(json.dumps(doc))
            (wd / "walls.tsv").write_text((HAND / "walls" / "walls.tsv").read_text())
            out = report.build(report.Inputs(load.load(Path(t)), design()))
        cls, trunk = out["class"], out["trunk"]
        assert isinstance(cls, dict) and isinstance(trunk, dict)
        self.assertEqual((cls["basis"], cls["runs"]), ("single run", 1))
        self.assertIn("flag", str(cls["caveat"]))
        self.assertIsNone(trunk["luts"])
        self.assertIn("--walls-seeds 10", str(trunk["note"]))
        self.assertIsNone(out["balls"])
        # register words carry the rank when there is no LUT table
        self.assertEqual(rows(out, "look_at")[0]["where"], "patterns.v:18")


class TestLoad(unittest.TestCase):
    def test_missing_walls_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as t, self.assertRaises(load.LoadError):
            load.load(Path(t))

    def test_walls_dir_itself_and_pass1(self) -> None:
        self.assertEqual(load.load(HAND / "walls").walls_dir, HAND / "walls")
        with tempfile.TemporaryDirectory() as t:
            for sub in ("walls", "pass1/walls"):
                d = Path(t) / sub
                d.mkdir(parents=True)
                (d / "walls.json").write_text(json.dumps({"wall": {}, "mark": sub}))
            self.assertEqual(load.load(Path(t)).doc["mark"], "walls")
            run = load.load(Path(t), prefer_pass1=True)
            self.assertEqual((run.doc["mark"], run.pass1), ("pass1/walls", True))

    def test_failed_walls_step_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "walls"
            d.mkdir()
            (d / "walls.json").write_text("{}")
            with self.assertRaises(load.LoadError):
                load.load(Path(t))

    def test_fanouts(self) -> None:
        fan = load.fanouts(HAND / "odin3" / "patterns.blif")
        self.assertEqual((fan["la"], fan["lb"], fan["z"]), (3, 1, 1))


class TestCli(unittest.TestCase):
    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["walls", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_text_from_run_dir(self) -> None:
        code, out, _ = self.run_cli(str(HAND), "--src", str(HAND / "src"))
        self.assertEqual(code, 0)
        self.assertIn("HDL lines to look at first", out)

    def test_json(self) -> None:
        code, out, _ = self.run_cli(str(HAND), "--src", str(SRC), "--json", "--limit", "3")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], len(doc["look_at"])), ("wyrd-walls", 3))

    def test_mux_cost_file(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "mux.json"
            f.write_text(json.dumps({"schema": "wyrd-mux-cost", "muxes": []}))
            code, out, _ = self.run_cli(str(HAND), "--src", str(SRC), "--mux-cost", str(f))
            self.assertEqual(code, 0)
            self.assertIn("Muxes on the wall", out)
            f.write_text("{}")
            code, _, err = self.run_cli(str(HAND), "--mux-cost", str(f))
            self.assertEqual(code, 1)
            self.assertIn("not a wyrd mux-cost", err)

    def test_design_run_ignores_a_missing_vpr_gui(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            machine = Path(t) / "machine.toml"
            machine.write_text('[tools]\nvpr_gui = "/no/such/vpr_gui"\n')
            saved = os.environ.get("WYRD_CONFIG")
            os.environ["WYRD_CONFIG"] = str(machine)
            try:
                code, _, err = self.run_cli(
                    str(SRC), "--odin3-flow", "/no/such/odin3-flow", "--out", str(Path(t) / "o")
                )
            finally:
                if saved is None:
                    os.environ.pop("WYRD_CONFIG")
                else:
                    os.environ["WYRD_CONFIG"] = saved
        self.assertEqual(code, 1)
        self.assertNotIn("vpr_gui", err)

    def test_usage_errors(self) -> None:
        self.assertEqual(self.run_cli(str(HAND), "--limit", "0")[0], 2)
        self.assertEqual(self.run_cli(str(HAND), "--seeds", "0")[0], 2)
        self.assertEqual(self.run_cli("nothing-here")[0], 2)
        self.assertEqual(self.run_cli(str(HAND), str(HAND))[0], 2)

    def test_run_dir_without_walls_fails(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            code, _, err = self.run_cli(t)
        self.assertEqual(code, 1)
        self.assertIn("--walls", err)


class TestFlow(unittest.TestCase):
    def test_argv_asks_for_walls_and_seeds(self) -> None:
        spec = flow.FlowSpec((Path("a.v"),), "top", Path("/o"), "odin3-flow", "no-such-odin3", 7)
        argv = flow.flow_argv(spec)
        self.assertEqual(argv[:3], ["odin3-flow", "a.v", "--top"])
        for want in ("--walls", "--walls-seeds", "7", "--target", "vtr"):
            self.assertIn(want, argv)
        self.assertEqual(argv[-2:], ["--out", "/o"])

    def test_missing_vtr_root_is_reported(self) -> None:
        spec = flow.FlowSpec((Path("a.v"),), None, Path("/o"), "odin3-flow", "odin3")
        saved = os.environ.pop("VTR_ROOT", None)
        try:
            with self.assertRaises(flow.FlowError):
                flow.run(spec)
        finally:
            if saved is not None:
                os.environ["VTR_ROOT"] = saved

    def test_missing_program_is_reported(self) -> None:
        spec = flow.FlowSpec(
            (Path("a.v"),), None, Path("/o"), "/no/such/odin3-flow", "odin3", vtr_root=Path("/v")
        )
        with self.assertRaises(flow.FlowError):
            flow.run(spec)


@unittest.skipUnless(
    all(REAL) and os.environ.get("VTR_ROOT"),
    "needs WYRD_TEST_ODIN3, WYRD_TEST_ODIN3_FLOW, VTR_ROOT",
)
class TestRealOdin3(unittest.TestCase):
    """One small design through odin3-flow --walls (Odin III, VPR), then the report."""

    def test_end_to_end(self) -> None:
        src = DATA / "src" / "strobe_reg.v"
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "out"
            code = io.StringIO()
            with contextlib.redirect_stdout(code):
                rc = cli.main(
                    [
                        "walls",
                        str(src),
                        "--top",
                        "strobe_reg",
                        "--seeds",
                        "10",
                        "--out",
                        str(out),
                        "--odin3",
                        str(REAL[0]),
                        "--odin3-flow",
                        str(REAL[1]),
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            doc = json.loads(code.getvalue())
            self.assertEqual((doc["schema"], doc["runs"]), ("wyrd-walls", 10))
            self.assertTrue(doc["words"])
            self.assertTrue(doc["look_at"])
            self.assertIsNotNone(doc["trunk"]["luts"])
            self.assertTrue((out / "walls" / "luts.tsv").is_file())


if __name__ == "__main__":
    unittest.main()
