"""Dynamic execution tracer built on PySnooper for inspecting parsing & complexity logic."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict

import pysnooper

from pyrepo_evo.ast_analyzer import compute_cyclomatic_complexity
from pyrepo_evo.git_miner import parse_cat_file_commit


def run_pysnooper_demo_trace(
    sample_sha: str,
    sample_raw_commit: str,
    sample_py_source: str,
    log_path: str | Path,
) -> Dict[str, object]:
    """Trace commit parsing and AST complexity calculation dynamically using PySnooper."""
    log_file = Path(log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    if log_file.exists():
        log_file.unlink()

    @pysnooper.snoop(str(log_file), depth=1, prefix="[TRACE] ")
    def _traced_pipeline(sha: str, raw_commit: str, code_str: str) -> Dict[str, object]:
        commit_obj = parse_cat_file_commit(sha, raw_commit)
        tree = ast.parse(code_str)
        fn_nodes = [
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        complexities = {fn.name: compute_cyclomatic_complexity(fn) for fn in fn_nodes}
        max_cc = max(complexities.values()) if complexities else 0
        return {
            "sha": commit_obj.sha[:12],
            "author": commit_obj.author_name,
            "category": commit_obj.category,
            "functions_traced": len(complexities),
            "max_complexity": max_cc,
        }

    result = _traced_pipeline(sample_sha, sample_raw_commit, sample_py_source)
    result["trace_log_path"] = str(log_file)
    result["trace_lines"] = len(log_file.read_text(encoding="utf-8", errors="replace").splitlines())
    return result
