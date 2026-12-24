"""Command-line entry point orchestrating Git mining, AST/LibCST analysis, Z3 verification, PySnooper, and charts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List

from pyrepo_evo.ast_analyzer import ModuleASTReport, aggregate_snapshot_ast, analyze_source_ast
from pyrepo_evo.cst_analyzer import aggregate_snapshot_cst, analyze_source_cst, refactor_bare_excepts_cst
from pyrepo_evo.git_miner import GitPlumbingMiner, summarize_commit_history
from pyrepo_evo.policy_verifier import QualityPolicy, SnapshotQualityInput, batch_verify_releases
from pyrepo_evo.tracer import run_pysnooper_demo_trace
from pyrepo_evo.visualizer import (
    build_commit_dag_dot,
    build_module_dependency_dot,
    plot_commit_evolution,
    plot_contributor_and_activity,
    plot_release_ast_cst_evolution,
    plot_z3_quality_gate,
)


DEFAULT_REQUESTS_TAGS = [
    "v0.10.0",
    "v1.0.0",
    "v2.0.0",
    "v2.10.0",
    "v2.20.0",
    "v2.25.0",
    "v2.28.0",
    "v2.31.0",
    "v2.32.3",
    "v2.34.2",
]


def _pick_source_subdir(files: List[str]) -> List[str]:
    """Select core library Python source files (excluding tests/docs/vendor packages)."""
    selected: List[str] = []
    for p in files:
        norm = p.replace("\\", "/")
        if "/packages/" in norm or norm.startswith("tests/") or norm.startswith("docs/"):
            continue
        if norm.startswith("src/requests/") or norm.startswith("requests/"):
            selected.append(norm)
    return selected


def run_full_analysis(
    repo_path: Path,
    out_dir: Path,
    figures_dir: Path,
    tags: List[str] | None = None,
    enable_trace: bool = True,
) -> Dict[str, object]:
    """Execute complete repository evolution & static/dynamic analysis pipeline."""
    out_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    miner = GitPlumbingMiner(repo_path)
    all_shas = miner.list_all_commit_shas()
    commits = miner.mine_commits_batch(all_shas)
    history_summary = summarize_commit_history(commits)

    # Also verify single-object inspection via `git cat-file -p <head_sha>`
    head_commit = miner.read_commit_via_cat_file(all_shas[0])

    # Determine release tags available in repository
    available_tags = set(miner.list_tags_sorted())
    target_tags = [t for t in (tags or DEFAULT_REQUESTS_TAGS) if t in available_tags]
    if not target_tags:
        all_sorted = miner.list_tags_sorted()
        step = max(1, len(all_sorted) // 8)
        target_tags = all_sorted[::step][-8:]

    release_reports: List[Dict[str, object]] = []
    latest_ast_reports: List[ModuleASTReport] = []
    z3_inputs: List[SnapshotQualityInput] = []
    cst_refactor_demo: Dict[str, object] = {}

    for tag in target_tags:
        py_files = _pick_source_subdir(miner.list_python_files_at_ref(tag))
        ast_list: List[ModuleASTReport] = []
        cst_list = []
        for fpath in py_files:
            src = miner.read_file_at_ref(tag, fpath)
            ast_rep = analyze_source_ast(src, file_path=fpath)
            cst_rep = analyze_source_cst(src, file_path=fpath)
            ast_list.append(ast_rep)
            cst_list.append(cst_rep)
            if not cst_refactor_demo and cst_rep.bare_except_count > 0:
                fixed_code, cnt = refactor_bare_excepts_cst(src)
                cst_refactor_demo = {
                    "tag": tag,
                    "file": fpath,
                    "rewritten_bare_excepts": cnt,
                    "original_lines": len(src.splitlines()),
                    "refactored_lines": len(fixed_code.splitlines()),
                }

        ast_agg = aggregate_snapshot_ast(ast_list)
        cst_agg = aggregate_snapshot_cst(cst_list)
        release_reports.append(
            {
                "tag": tag,
                "date": miner.get_tag_date(tag),
                "core_py_files": len(py_files),
                "ast": ast_agg,
                "cst": cst_agg,
            }
        )
        z3_inputs.append(
            SnapshotQualityInput(
                tag=tag,
                max_complexity=int(ast_agg["max_complexity"]),
                bare_except_count=int(cst_agg["bare_except_count"]),
                mutable_default_count=int(ast_agg["mutable_default_count"]),
                long_function_count=int(ast_agg["long_function_count"]),
                docstring_percent=int(round(float(ast_agg["docstring_ratio"]) * 100)),
            )
        )
        if tag == target_tags[-1]:
            latest_ast_reports = ast_list

    # Z3 formal quality gate verification across all selected releases
    policy = QualityPolicy()
    z3_results = batch_verify_releases(z3_inputs, policy=policy)

    # Graphviz DOT artifacts
    dag_dot = build_commit_dag_dot(commits, limit=20)
    (figures_dir / "commit_dag.dot").write_text(dag_dot.source, encoding="utf-8")
    dep_dot, dep_edges = build_module_dependency_dot(latest_ast_reports)
    (figures_dir / "module_deps.dot").write_text(dep_dot.source, encoding="utf-8")

    # Matplotlib high-res charts
    plot_commit_evolution(history_summary, figures_dir / "fig1_commit_evolution.png")
    plot_contributor_and_activity(history_summary, figures_dir / "fig2_contributors_rhythm.png")
    plot_release_ast_cst_evolution(release_reports, figures_dir / "fig3_ast_cst_evolution.png")
    plot_z3_quality_gate(z3_results, figures_dir / "fig4_z3_quality_gate.png")

    # Optional PySnooper dynamic trace demonstration
    trace_info: Dict[str, object] = {}
    if enable_trace:
        raw_head = miner.repo_path
        import subprocess

        raw_commit_txt = subprocess.run(
            ["git", "-C", str(raw_head), "cat-file", "-p", head_commit.sha],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout
        sample_src = (
            "def classify_risk(cc, smells):\n"
            "    if cc > 15 or smells > 0:\n"
            "        return 'HIGH'\n"
            "    elif cc > 8:\n"
            "        return 'MEDIUM'\n"
            "    return 'LOW'\n"
        )
        trace_info = run_pysnooper_demo_trace(
            head_commit.sha,
            raw_commit_txt,
            sample_src,
            out_dir / "pysnooper_trace.log",
        )

    full_report = {
        "repository": str(repo_path.name),
        "head_commit_sample": {
            "sha": head_commit.sha,
            "tree": head_commit.tree,
            "parents": list(head_commit.parents),
            "author": head_commit.author_name,
            "subject": head_commit.subject,
            "category": head_commit.category,
        },
        "history_summary": history_summary,
        "release_evolution": release_reports,
        "z3_quality_gates": z3_results,
        "cst_refactor_demo": cst_refactor_demo,
        "graphviz_artifacts": {
            "commit_dag_dot": str(figures_dir / "commit_dag.dot"),
            "module_deps_dot": str(figures_dir / "module_deps.dot"),
            "internal_dep_edge_count": len(dep_edges),
        },
        "pysnooper_trace": trace_info,
    }

    (out_dir / "analysis_results.json").write_text(
        json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return full_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Open-source Python repository evolution & static/dynamic analyzer.")
    parser.add_argument("--repo", required=True, help="Path to local cloned Git repository")
    parser.add_argument("--out", default="outputs", help="Directory for JSON/log outputs")
    parser.add_argument("--figures", default="docs/figures", help="Directory for charts and DOT graphs")
    parser.add_argument("--no-trace", action="store_true", help="Disable PySnooper dynamic trace log")
    args = parser.parse_args()

    res = run_full_analysis(
        repo_path=Path(args.repo),
        out_dir=Path(args.out),
        figures_dir=Path(args.figures),
        enable_trace=not args.no_trace,
    )
    hs = res["history_summary"]
    print(f"Analyzed {res['repository']}: {hs['total_commits']} commits, {hs['unique_authors']} authors.")
    print(f"Evaluated {len(res['release_evolution'])} historical releases with AST + LibCST + Z3.")


if __name__ == "__main__":
    main()
