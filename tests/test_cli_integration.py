"""End-to-end integration test for CLI pipeline, Matplotlib charts, Graphviz DOT, and Z3/PySnooper."""

from pathlib import Path
import subprocess

from pyrepo_evo.cli import run_full_analysis


def test_end_to_end_pipeline_on_synthetic_repo(tmp_path: Path):
    repo = tmp_path / "sample_requests"
    (repo / "requests").mkdir(parents=True)
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Bob"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "bob@example.com"], check=True)

    # Release v1.0.0 with a bare except smell
    (repo / "requests" / "__init__.py").write_text("# init\n", encoding="utf-8")
    (repo / "requests" / "utils.py").write_text(
        "# utility helper\ndef parse(v):\n    try:\n        return int(v)\n    except:\n        return 0\n",
        encoding="utf-8",
    )
    (repo / "requests" / "api.py").write_text(
        "import utils\n\ndef fetch(x):\n    if x > 0:\n        return utils.parse(x)\n    return -1\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "Add initial requests API"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "tag", "v1.0.0"], check=True)

    # Release v2.0.0 fixing bare except and adding docstrings
    (repo / "requests" / "utils.py").write_text(
        '# utility helper\ndef parse(v: str) -> int:\n    """Parse int safely."""\n    try:\n        return int(v)\n    except ValueError:\n        return 0\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "Fix bare except in utils"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "tag", "v2.0.0"], check=True)

    out_dir = tmp_path / "out"
    fig_dir = tmp_path / "figs"
    res = run_full_analysis(repo, out_dir, fig_dir, tags=["v1.0.0", "v2.0.0"], enable_trace=True)

    assert res["history_summary"]["total_commits"] == 2
    assert len(res["release_evolution"]) == 2
    assert res["cst_refactor_demo"]["rewritten_bare_excepts"] == 1
    assert (out_dir / "analysis_results.json").exists()
    assert (out_dir / "pysnooper_trace.log").exists()
    assert (fig_dir / "commit_dag.dot").exists()
    assert (fig_dir / "module_deps.dot").exists()
    assert (fig_dir / "fig1_commit_evolution.png").exists()
    assert (fig_dir / "fig2_contributors_rhythm.png").exists()
    assert (fig_dir / "fig3_ast_cst_evolution.png").exists()
    assert (fig_dir / "fig4_z3_quality_gate.png").exists()
