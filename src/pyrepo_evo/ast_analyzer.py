"""Python AST static code analyzer for complexity, docstrings, type hints, and code smells."""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass, field
from typing import Dict, List, Set

import icontract


@dataclass
class FunctionMetric:
    """AST-derived complexity and style metrics for a single function/method."""

    name: str
    lineno: int
    end_lineno: int
    line_count: int
    cyclomatic_complexity: int
    has_docstring: bool
    has_type_annotation: bool
    has_mutable_default: bool


@dataclass
class ModuleASTReport:
    """Aggregated AST metrics for a single Python module."""

    file_path: str
    parse_ok: bool
    loc: int = 0
    num_classes: int = 0
    num_functions: int = 0
    bare_except_count: int = 0
    mutable_default_count: int = 0
    long_function_count: int = 0
    avg_complexity: float = 0.0
    max_complexity: int = 0
    docstring_ratio: float = 0.0
    type_hint_ratio: float = 0.0
    imports: List[str] = field(default_factory=list)
    functions: List[FunctionMetric] = field(default_factory=list)


BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.IfExp,
    ast.comprehension,
)


@icontract.require(lambda node: isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
@icontract.ensure(lambda result: result >= 1)
def compute_cyclomatic_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute McCabe cyclomatic complexity of a Python function AST node."""
    complexity = 1
    for child in ast.walk(node):
        if isinstance(child, BRANCH_NODES):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            # Each additional boolean operand adds a decision branch
            complexity += max(0, len(child.values) - 1)
    return complexity


def _has_mutable_default(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
    return any(isinstance(d, (ast.List, ast.Dict, ast.Set)) for d in defaults)


def _has_any_annotation(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    if node.returns is not None:
        return True
    all_args = (
        list(node.args.posonlyargs)
        + list(node.args.args)
        + list(node.args.kwonlyargs)
    )
    if node.args.vararg:
        all_args.append(node.args.vararg)
    if node.args.kwarg:
        all_args.append(node.args.kwarg)
    return any(a.annotation is not None for a in all_args)


def analyze_source_ast(
    source_code: str,
    file_path: str = "<memory>",
    long_fn_threshold: int = 50,
) -> ModuleASTReport:
    """Parse Python source with `ast` and extract structural, complexity, and smell metrics."""
    loc = len([ln for ln in source_code.splitlines() if ln.strip()])
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source_code, filename=file_path)
    except SyntaxError:
        return ModuleASTReport(file_path=file_path, parse_ok=False, loc=loc)

    num_classes = 0
    bare_excepts = 0
    imports_set: Set[str] = set()
    func_metrics: List[FunctionMetric] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            num_classes += 1
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            bare_excepts += 1
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports_set.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports_set.add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
            line_cnt = max(1, end_ln - node.lineno + 1)
            func_metrics.append(
                FunctionMetric(
                    name=node.name,
                    lineno=node.lineno,
                    end_lineno=end_ln,
                    line_count=line_cnt,
                    cyclomatic_complexity=compute_cyclomatic_complexity(node),
                    has_docstring=ast.get_docstring(node) is not None,
                    has_type_annotation=_has_any_annotation(node),
                    has_mutable_default=_has_mutable_default(node),
                )
            )

    n_fn = len(func_metrics)
    if n_fn > 0:
        avg_cc = round(sum(f.cyclomatic_complexity for f in func_metrics) / n_fn, 2)
        max_cc = max(f.cyclomatic_complexity for f in func_metrics)
        doc_ratio = round(sum(1 for f in func_metrics if f.has_docstring) / n_fn, 4)
        type_ratio = round(sum(1 for f in func_metrics if f.has_type_annotation) / n_fn, 4)
        mut_cnt = sum(1 for f in func_metrics if f.has_mutable_default)
        long_cnt = sum(1 for f in func_metrics if f.line_count > long_fn_threshold)
    else:
        avg_cc = 0.0
        max_cc = 0
        doc_ratio = 0.0
        type_ratio = 0.0
        mut_cnt = 0
        long_cnt = 0

    return ModuleASTReport(
        file_path=file_path,
        parse_ok=True,
        loc=loc,
        num_classes=num_classes,
        num_functions=n_fn,
        bare_except_count=bare_excepts,
        mutable_default_count=mut_cnt,
        long_function_count=long_cnt,
        avg_complexity=avg_cc,
        max_complexity=max_cc,
        docstring_ratio=doc_ratio,
        type_hint_ratio=type_ratio,
        imports=sorted(imports_set),
        functions=func_metrics,
    )


def aggregate_snapshot_ast(reports: List[ModuleASTReport]) -> Dict[str, object]:
    """Aggregate ModuleASTReport instances across all Python files of a release snapshot."""
    valid = [r for r in reports if r.parse_ok]
    all_fns = [fn for r in valid for fn in r.functions]
    n_fn = len(all_fns)
    top_complex = sorted(
        [(r.file_path, fn.name, fn.cyclomatic_complexity, fn.line_count) for r in valid for fn in r.functions],
        key=lambda x: x[2],
        reverse=True,
    )[:10]

    return {
        "files_total": len(reports),
        "files_parsed": len(valid),
        "total_loc": sum(r.loc for r in valid),
        "total_classes": sum(r.num_classes for r in valid),
        "total_functions": n_fn,
        "bare_except_count": sum(r.bare_except_count for r in valid),
        "mutable_default_count": sum(r.mutable_default_count for r in valid),
        "long_function_count": sum(r.long_function_count for r in valid),
        "avg_complexity": round(sum(f.cyclomatic_complexity for f in all_fns) / n_fn, 2) if n_fn else 0.0,
        "max_complexity": max((f.cyclomatic_complexity for f in all_fns), default=0),
        "docstring_ratio": round(sum(1 for f in all_fns if f.has_docstring) / n_fn, 4) if n_fn else 0.0,
        "type_hint_ratio": round(sum(1 for f in all_fns if f.has_type_annotation) / n_fn, 4) if n_fn else 0.0,
        "top_complex_functions": [
            {"file": f, "function": fn, "complexity": cc, "lines": lc}
            for f, fn, cc, lc in top_complex
        ],
    }
