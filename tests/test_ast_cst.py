"""Unit tests for AST and LibCST static analyzers and format-preserving refactoring."""

import ast
from pyrepo_evo.ast_analyzer import (
    aggregate_snapshot_ast,
    analyze_source_ast,
    compute_cyclomatic_complexity,
)
from pyrepo_evo.cst_analyzer import (
    aggregate_snapshot_cst,
    analyze_source_cst,
    refactor_bare_excepts_cst,
)

SAMPLE_CODE = '''"""Module docstring."""
import os
from pathlib import Path

# Leading comment preserved by LibCST
@staticmethod
def risky_func(x: int, items=[]):
    """Docstring for risky_func."""
    if x > 0 and x < 10:
        with open("tmp.txt") as f:  # inline comment
            try:
                return f"{x}:{len(items)}"
            except:
                return None
    for i in range(x):
        if i % 2 == 0:
            items.append(i)
    return items
'''


def test_ast_metrics_and_smells():
    rep = analyze_source_ast(SAMPLE_CODE, file_path="sample.py")
    assert rep.parse_ok
    assert rep.num_functions == 1
    assert rep.bare_except_count == 1
    assert rep.mutable_default_count == 1
    assert rep.docstring_ratio == 1.0
    assert rep.type_hint_ratio == 1.0
    assert "os" in rep.imports and "pathlib" in rep.imports
    # Base(1) + If(1) + BoolOp(1) + With(1) + ExceptHandler(1) + For(1) + If(1) = 7
    assert rep.max_complexity == 7

    agg = aggregate_snapshot_ast([rep])
    assert agg["files_parsed"] == 1
    assert agg["bare_except_count"] == 1


def test_ast_syntax_error_handled_gracefully():
    bad = analyze_source_ast("def broken(:\n    pass", file_path="bad.py")
    assert not bad.parse_ok


def test_cst_metrics_and_safe_refactor():
    rep = analyze_source_cst(SAMPLE_CODE, file_path="sample.py")
    assert rep.parse_ok
    assert rep.comment_count == 2
    assert rep.decorator_count == 1
    assert rep.with_statement_count == 1
    assert rep.bare_except_count == 1
    assert rep.fstring_count == 1

    fixed, count = refactor_bare_excepts_cst(SAMPLE_CODE)
    assert count == 1
    assert "except Exception:" in fixed
    # Verify LibCST preserved original comments untouched
    assert "# Leading comment preserved by LibCST" in fixed
    assert "# inline comment" in fixed

    agg = aggregate_snapshot_cst([rep])
    assert agg["total_comments"] == 2
    assert agg["bare_except_count"] == 1


def test_cst_syntax_error_handled_gracefully():
    bad = analyze_source_cst("def broken(:\n", file_path="bad.py")
    assert not bad.parse_ok
