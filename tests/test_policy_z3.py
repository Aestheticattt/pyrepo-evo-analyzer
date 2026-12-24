"""Tests for Z3 SMT quality-gate verifier, PySnooper tracer, and Graphviz visualizers."""

from pathlib import Path
import icontract
import pytest

from pyrepo_evo.ast_analyzer import analyze_source_ast
from pyrepo_evo.git_miner import parse_cat_file_commit
from pyrepo_evo.policy_verifier import (
    QualityPolicy,
    SnapshotQualityInput,
    batch_verify_releases,
    verify_quality_gate_z3,
)
from pyrepo_evo.tracer import run_pysnooper_demo_trace
from pyrepo_evo.visualizer import build_commit_dag_dot, build_module_dependency_dot


def test_z3_quality_gate_pass_and_fail_optimization():
    clean = SnapshotQualityInput(
        tag="v_clean",
        max_complexity=10,
        bare_except_count=0,
        mutable_default_count=0,
        long_function_count=2,
        docstring_percent=75,
    )
    res_clean = verify_quality_gate_z3(clean, QualityPolicy())
    assert res_clean["gate_passed"] is True
    assert res_clean["z3_check_status"] == "sat"
    assert res_clean["min_refactoring_effort"] == 0

    risky = SnapshotQualityInput(
        tag="v_risky",
        max_complexity=25,
        bare_except_count=2,
        mutable_default_count=1,
        long_function_count=12,
        docstring_percent=45,
    )
    res_risky = verify_quality_gate_z3(risky, QualityPolicy())
    assert res_risky["gate_passed"] is False
    assert res_risky["z3_check_status"] == "unsat"
    plan = res_risky["optimal_refactoring_plan"]
    assert plan["reduce_complexity_points"] >= 10
    assert plan["fix_bare_excepts"] == 2
    assert plan["fix_mutable_defaults"] == 1
    assert plan["add_docstring_pct"] == 15
    assert plan["resulting_risk_score"] <= 40
    assert res_risky["min_refactoring_effort"] > 0

    batch = batch_verify_releases([clean, risky])
    assert len(batch) == 2

    with pytest.raises(icontract.ViolationError):
        verify_quality_gate_z3(
            SnapshotQualityInput("bad", 5, 0, 0, 0, 150)
        )


def test_pysnooper_trace_and_graphviz_builders(tmp_path: Path):
    raw_c = (
        "tree 4b825dc642cb6eb9a060e54bf8d69288fbee4904\n"
        "author Dev <dev@example.com> 1700000000 +0000\n\n"
        "Add feature X\n"
    )
    trace_res = run_pysnooper_demo_trace(
        "1234567890abcdef",
        raw_c,
        "def f(a):\n    return 1 if a > 0 else 0\n",
        tmp_path / "trace.log",
    )
    assert trace_res["category"] == "Feature"
    assert trace_res["max_complexity"] == 2
    assert trace_res["trace_lines"] > 5

    c1 = parse_cat_file_commit("1234567890abcdef", raw_c)
    dag = build_commit_dag_dot([c1], limit=5)
    assert "GitCommitDAG" in dag.source

    r1 = analyze_source_ast("import utils\ndef a(): pass\n", file_path="pkg/api.py")
    r2 = analyze_source_ast("def b(): pass\n", file_path="pkg/utils.py")
    dep_dot, edges = build_module_dependency_dot([r1, r2])
    assert ("api", "utils") in edges
    assert "ModuleDependencies" in dep_dot.source
