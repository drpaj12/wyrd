# walls: why the design will not get faster, line by line

`wyrd walls` tells a designer how many paths must get faster before the clock can, which HDL lines those paths come
from, and, when the HDL around them has a familiar shape, a plain-words hint to look there. It reports; it does not
change the design. It is a command line tool that a person or an AI agent can call: one command, a plain report by
default and stable JSON with `--json`.

Purpose: Wyrd III purpose W2 (show the provenance answers to a person), answering W Q2.1 (which lines set the speed)
with the slack wall of Odin III. The measure itself, its definitions and its limits are on the Odin III page
[Slack walls and critical balls](https://drpaj12.github.io/odin3/slack-walls.html); this page is the designer's view of
it. It holds no results for any design.

## Run it

```bash
wyrd walls RUN_DIR                                   # a run directory of odin3-flow --walls
wyrd walls RUN_DIR --src design_dir --json           # with the sources (source lines, hints) and as JSON
wyrd walls design.v other.v --top top --seeds 10 --out OUT_DIR   # run odin3-flow --walls first
wyrd walls RUN_DIR --mux-cost mux.json               # mark the muxes that are on the wall
```

| Option | Meaning |
|---|---|
| `RUN_DIR` | the output directory of `odin3-flow ... --walls` (it holds `walls/`), or a `walls/` directory itself. The report reads `walls.json`, `walls.tsv` and, when they exist, `endpoints.tsv` and `trunk.tsv` (one run is enough for the exact words and trunk), `words-seeds.tsv` and `luts.tsv` (seeds) |
| `FILES`, `--top TOP`, `--seeds N`, `--out DIR` | Verilog files: run `odin3-flow --walls --walls-seeds N` (default 10) into `--out DIR` (default `walls-out`), then report. Needs VPR and `VTR_ROOT` (machine settings `[tools] vtr_root`) |
| `--src PATH` | a Verilog file or a directory of them (repeatable): gives the source line of each location and the pattern hints. Files given as the design need no `--src`. Without sources the report has locations only |
| `--pass1` | read `pass1/walls` of a two-pass run (the seeds are there; the top-level `walls` shows pass 2's single run) |
| `--mux-cost FILE` | a `wyrd mux-cost --json` file of the same design: muxes on the wall are listed, wall trunks marked |
| `--json`, `--limit N` | JSON (schema 2) instead of text; at most N rows of each table |
| `--odin3 PATH`, `--odin3-flow PATH`, `--timeout S` | the programs and the time limit of a flow run |

Exit codes: 0 ok, 1 the flow or the files failed, 2 usage error. Wyrd runs `odin3-flow` as a program and reads the
files it writes; it never changes the Odin III core. Run a large design through your usual memory limit (the heavy-run
wrapper of your machine): the flow runs as one plain process, and `--seeds N` is N VPR runs.

## What the report says

1. **Class and headroom.** The wall class (tall, medium or short), with its caveat: one run gives a flag, the median of
   several runs gives the class. Then the headroom sentences, "to gain x % of the clock period, speed up E endpoints
   in W HDL words through at least B shared LUTs", for x = 2 and 5 (medians over the seeds when there are any), and
   how much fixing the worst path alone would gain.
2. **Wall words.** An endpoint's word is the register or output it belongs to (`register s`), or the `file:line` of the
   statement the name map gives it. Per word: the endpoints within 2, 5 and 10 % of the slowest, the LUTs on the 5 %
   paths, the HDL location and the text of that source line, the share of runs it was on the wall, and the hints.
   When the run has `endpoints.tsv` (Odin III writes it for one run) each word also lists its worst endpoints inside
   the 5 % wall (the first three, or `--limit N`): the endpoint name, how far it is behind the slowest in % of CPD,
   and the source location Odin III gives the endpoint. For a register or output the reader found no statement for,
   that location is Odin III's location of the worst endpoint, marked "(worst endpoint)" in the source line, and not
   necessarily the word's own statement. Only endpoints within 5 % are listed: a word seen only within 10 % shows a note
   instead. `word_source` in the JSON says `endpoints.tsv` or `walls.tsv` (an older run:
   the counts per word only).
3. **Trunk and break size.** The share of wall paths through one LUT, and the fewest LUTs whose removal cuts every
   5 % wall path. When the run has `trunk.tsv` the report names the trunk of that single run: the LUTs on most 5 % wall
   paths (rank 1 is the trunk), each with its HDL line, the text of that line, the number and share of wall paths
   through it, its fan-out as `trunk.tsv` gives it, and the mark "in one minimum cut" for a LUT that is in the exact
   minimum cut of the break size. That is one fixed minimum cut, the one nearest the path starts; other minimum cuts can
   exist, so an unmarked LUT may be in another. The text report prints the list for x = 5 and the list
   for x = 2 (in the JSON `trunk.single_run.x5` and `x2`); a `trunk.tsv` row without a rank is skipped. With 10 or more seeds the report also names the wall core: the LUTs on a
   5 % wall path in at least 30 % of the runs, with the HDL line, its text, the fan-out of the LUT in the mapped BLIF,
   and the hints. A run without `trunk.tsv` gets the wall core from 10 seeds only, as before.
4. **Critical balls** (10 or more seeds). Groups of LUTs that are near-critical again and again: size, how many are in
   the wall core, and the HDL statements with most of their LUTs.
5. **Most crucial statements** (10 or more seeds). The HDL lines whose LUTs have the highest cruciality index.
6. **HDL lines to look at first.** One ranked list. The order is: LUTs of the wall core on the line (most first), then
   the LUT-runs of the line on the wall (each LUT counted in the share of runs in which it is on a 5 % wall path),
   then the wall endpoints whose word is the line. Without a LUT table (fewer than 10 seeds) the endpoints of the
   words alone give the order.
7. **Muxes on the wall** (with `--mux-cost`). Each mux of the mux-cost report whose HDL line carries wall LUTs or
   wall endpoints, marked `WALL TRUNK` when the line has LUTs of the wall core.

## Pattern hints

A hint is a plain-words sentence, with its evidence, when the structure of the source around a wall word or trunk
LUT matches one of seven patterns designers write. It rests only on what the source text shows (which condition guards
an assignment, how wide the target is, how many registers one decode enables), never on the timing numbers. It is a hint
to look, not a diagnosis: the same shape is harmless where it is not on the wall. The source is read by a small reader
(`wyrd/walls/hdl.py`) that knows `always` blocks, `assign`, `if` / `else`, `case`, loops, declarations with widths,
array depths and simple parameters; a construct it does not know is skipped, so unreadable source gives no hint rather
than a wrong one.

| Rule | Fires when | Thresholds |
|---|---|---|
| `wide-register-one-strobe` | a clocked assignment to a whole register is guarded by one plain condition (a single signal, or its negation) | register at least 8 bits |
| `decode-feeds-enables` | the assignment is in a `case` on registers, or an `if` comparing a register with `==`, and that same case or condition guards assignments to several registers | at least 3 registers |
| `mux-wide-datapath` | one register is assigned in the arms of one `case`, or by a chain of `?:` | at least 3 arms or 2 `?:`; target at least 8 bits |
| `register-file-read` | the right side reads an array with an address that is not a constant | array of at least 8 entries |
| `permutation-behind-handshake` | a clocked assignment, guarded by a signal with a handshake name (`start`, `valid`, `ready`, `ack`, `req`, `done`, `busy`, `strobe`, `go`), rebuilds the register from two or more bit slices in a concatenation, or from shifts both ways | register at least 16 bits |
| `state-decode-as-output` | an output port is assigned a compare of a register, other than a counter, with a constant | none |
| `counter-zero-detect` | a register that is counted up or down (`c <= c + 1`) is compared with a constant, and the result sets a one-bit signal or guards another assignment | none |

The patterns are the ones the stage of the study that looked at wall words described in words: a wide register
loaded under one strobe, an instruction or state decode feeding every enable, a mux in front of a wide datapath, a
register-file read through a deep mux, a permutation round behind a handshake, a state decode used as an output, and a
counter zero-detect used as a strobe. The thresholds are choices of this tool, listed above so they can be argued with.

## Example

`tests/data/walls/hand/` holds a made-up run (12 seeds) of `src/patterns.v`; its numbers belong to no real design.

```text
$ wyrd walls tests/data/walls/hand --src tests/data/walls/hand/src --limit 2
Slack wall: class tall (median wall of 12 runs), CPD 4 ns, 60 endpoints
  A class of the median wall: steady from 10 runs.
  Wall height h(1,2,5,10) = 2, 4, 12, 20 endpoints (run 1); d10 = 3.5%

Headroom
  To gain 2% of the clock period, speed up 4 endpoints in 3 HDL words through at least 2 shared LUTs (median of 12 runs).
  To gain 5% of the clock period, speed up 11 endpoints in 6 HDL words through at least 3 shared LUTs (median of 12 runs).
  Fixing the worst path alone would lower the period by 0.80%.

Wall words (endpoints within 2, 5, 10 % of the slowest)
  register wide: 3/8/12 endpoints, 6 LUTs on the 5 % paths, at patterns.v:18, in 100% of runs
      if (load) wide <= d;
      HINT (wide register loaded under one strobe; a hint to look, not a diagnosis):
        Register wide is 16 bits wide and is loaded when `load` is true, so that one signal is the enable of every bit. ...
        evidence: enable `load` (line 18)
```

## JSON

`--json` prints one object: `schema` (`wyrd-walls`), `schema_version` (2), `run_dir`, `pass1`, `runs`, `wall` (the
`wall` block of `walls.json`), `word_source`, `class` (`class`, `basis`, `runs`, `caveat`), `headroom` (`sentences` with `x_pct`,
`endpoints`, `words`, `break`, `basis`, `text`; `removal_gain_pct`, `removal_text`), `words` (per word: `word`,
`label`, the endpoint counts, `luts_5pct`, `runs_in_wall5`, `share_of_runs`, `where` with `file`, `line`, `source`,
`lines`, and `hints` with `rule`, `title`, `text`, `evidence`; and `endpoints`, the worst endpoints of the 5 % wall with
`endpoint`, `pad`, `rel_slack_pct`, `slack_ns`, `hdl`, `name`, empty without `endpoints.tsv`), `trunk` (the shares, break
sizes, `luts`: the wall core, null below 10 seeds, with a `note`; and `single_run`: null without `trunk.tsv`, else `source`,
`min_cut_note` and the lists `x2` and `x5`, each LUT with `rank`, `lut`, `name`, `hdl`, `source`, `paths_through`, `share`,
`fanout`, `in_min_cut` and `hints`), `balls` (null below 10 seeds), `crucial`, `look_at` (the ranked lines), `mux_cost` (null
without `--mux-cost`) and `notes`. The keys of a version do not change; a new key means a new `schema_version` (2 since `word_source`, `endpoints` and
`single_run` were added; no key of version 1 was removed or changed).

## Limits

* The words are source statements: Odin III hashes net names, several registers on one line share a word, and replicas
  of one module count as one. The report is as good as the name map; the Odin III page has the details.
* The trunk of a run without `trunk.tsv` is named only from 10 seeds (the LUT table); below that the report gives the share
  and the break size. `trunk.tsv` and `endpoints.tsv` are of run 1 only: with seeds they describe the first run, the
  wall core describes all runs.
* "In one minimum cut" marks one cut, not all of them (see Trunk and break size above).
* The hints read the text of the files you give. If they are not the files the run was made from, locations and hints
  are wrong; the report does not check. Names are matched per file, so two modules in one file that declare a signal
  of the same name with different widths are read with the last width.
* The class of one run is a flag. Slack is relative to the least slack of the run, not to a target period.

## Where the ideas come from

Each source has an entry, with the record it was checked against, in `wyrd/data/citations.toml` (the ids below) and
in `docs/CITATIONS.md` in the repository. The slack wall as a figure of speech and the word "height" are from Bai, Visweswariah,
Strenski and Hathaway, DAC 2002, DOI 10.1109/DAC.2002.1012594 (`bai2002uncertainty`). The criticality index is Van
Slyke 1963 (`vanslyke1963pert`) and Dodin and Elmaghraby 1985 (`dodin1985criticality`); its use on the edges and nodes
of a timing graph is Visweswariah et al. 2004 (`visweswariah2004ssta`); cruciality is argued for by Williams 1992
(`williams1992criticality`). VPR's slack and criticality are Marquardt, Betz and Rose, FPGA 2000
(`marquardt2000tvplace`). The picture of a wall moving once its trunk is fixed is the shifting bottleneck of Adams,
Balas and Zawack 1988 (`adams1988shifting`). The measured height, the class, the HDL words, the trunk, the break size,
the critical ball and the pattern hints are ours; the definitions are on the Odin III page.
