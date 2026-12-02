"""Run `odin3-flow --walls` for a design (Odin III and VPR as programs; no Odin III Python)."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_S = 7200
DEFAULT_SEEDS = 10


class FlowError(Exception):
    """The flow did not run to the end; the message says why, in one line."""


@dataclass(frozen=True)
class FlowSpec:
    files: tuple[Path, ...]
    top: str | None
    out: Path
    odin3_flow: str
    odin3: str
    seeds: int = DEFAULT_SEEDS
    vtr_root: Path | None = None
    timeout_s: int = DEFAULT_TIMEOUT_S


def flow_argv(spec: FlowSpec) -> list[str]:
    argv = [spec.odin3_flow, *map(str, spec.files)]
    if spec.top:
        argv += ["--top", spec.top]
    argv += ["--target", "vtr", "--walls", "--walls-seeds", str(spec.seeds)]
    found = shutil.which(spec.odin3)
    if found:
        argv += ["--odin3", found]
    return [*argv, "--out", str(spec.out)]


def _tail(path: Path) -> str:
    try:
        lines = [x for x in path.read_text(encoding="utf-8", errors="replace").splitlines() if x]
    except OSError:
        return ""
    return lines[-1][:300] if lines else ""


def run(spec: FlowSpec) -> Path:
    """Run the flow; return the run directory. Raise ``FlowError``."""
    env = dict(os.environ)
    if spec.vtr_root is not None:
        env["VTR_ROOT"] = str(spec.vtr_root)
    if "VTR_ROOT" not in env:
        raise FlowError("VTR_ROOT is not set (machine.toml [tools] vtr_root or the environment)")
    try:
        done = subprocess.run(
            flow_argv(spec), env=env, timeout=spec.timeout_s, check=False, capture_output=True
        )
    except subprocess.TimeoutExpired as e:
        raise FlowError(f"odin3-flow ran over {spec.timeout_s} s") from e
    except OSError as e:
        raise FlowError(f"cannot run {spec.odin3_flow}: {e.strerror or e}") from e
    if done.returncode != 0:
        why = _tail(spec.out / "walls" / "walls.log") or _tail(spec.out / "odin3" / "odin3.log")
        raise FlowError(f"odin3-flow failed (exit {done.returncode}): {why}")
    return spec.out
