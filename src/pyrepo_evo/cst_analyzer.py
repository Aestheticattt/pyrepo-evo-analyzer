"""LibCST concrete syntax tree analyzer and format-preserving refactoring transformer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import icontract
import libcst as cst


@dataclass
class ModuleCSTReport:
    """CST-level metrics that require preserving comments, whitespace, and exact syntax."""

    file_path: str
    parse_ok: bool
    total_lines: int = 0
    comment_count: int = 0
    comment_density: float = 0.0
    decorator_count: int = 0
    with_statement_count: int = 0
    bare_except_count: int = 0
    fstring_count: int = 0


class _CSTMetricsVisitor(cst.CSTVisitor):
    """Collects comments, decorators, context managers, bare excepts, and f-strings via LibCST."""

    def __init__(self) -> None:
        self.comment_count = 0
        self.decorator_count = 0
        self.with_statement_count = 0
        self.bare_except_count = 0
        self.fstring_count = 0

    def visit_Comment(self, node: cst.Comment) -> None:
        self.comment_count += 1

    def visit_Decorator(self, node: cst.Decorator) -> None:
        self.decorator_count += 1

    def visit_With(self, node: cst.With) -> None:
        self.with_statement_count += 1

    def visit_ExceptHandler(self, node: cst.ExceptHandler) -> None:
        if node.type is None:
            self.bare_except_count += 1

    def visit_FormattedString(self, node: cst.FormattedString) -> None:
        self.fstring_count += 1


class BareExceptSafeTransformer(cst.CSTTransformer):
    """Format-preserving LibCST transformer: rewrites bare `except:` to `except Exception:`."""

    def __init__(self) -> None:
        self.rewritten_count = 0

    def leave_ExceptHandler(
        self, original_node: cst.ExceptHandler, updated_node: cst.ExceptHandler
    ) -> cst.ExceptHandler:
        if updated_node.type is None:
            self.rewritten_count += 1
            return updated_node.with_changes(
                type=cst.Name("Exception"),
                whitespace_after_except=cst.SimpleWhitespace(" "),
            )
        return updated_node


@icontract.require(lambda source_code: isinstance(source_code, str))
def analyze_source_cst(source_code: str, file_path: str = "<memory>") -> ModuleCSTReport:
    """Parse Python source using LibCST and extract comment/syntax metrics."""
    lines = source_code.splitlines()
    total_lines = len(lines)
    try:
        module = cst.parse_module(source_code)
    except cst.ParserSyntaxError:
        return ModuleCSTReport(file_path=file_path, parse_ok=False, total_lines=total_lines)

    visitor = _CSTMetricsVisitor()
    module.visit(visitor)
    density = round(visitor.comment_count / max(1, total_lines), 4)

    return ModuleCSTReport(
        file_path=file_path,
        parse_ok=True,
        total_lines=total_lines,
        comment_count=visitor.comment_count,
        comment_density=density,
        decorator_count=visitor.decorator_count,
        with_statement_count=visitor.with_statement_count,
        bare_except_count=visitor.bare_except_count,
        fstring_count=visitor.fstring_count,
    )


@icontract.require(lambda source_code: isinstance(source_code, str))
def refactor_bare_excepts_cst(source_code: str) -> tuple[str, int]:
    """Safely rewrite bare `except:` handlers using LibCST while preserving all comments/formatting."""
    module = cst.parse_module(source_code)
    transformer = BareExceptSafeTransformer()
    modified = module.visit(transformer)
    return modified.code, transformer.rewritten_count


def aggregate_snapshot_cst(reports: List[ModuleCSTReport]) -> Dict[str, object]:
    """Aggregate LibCST reports across a release snapshot."""
    valid = [r for r in reports if r.parse_ok]
    total_lines = sum(r.total_lines for r in valid)
    total_comments = sum(r.comment_count for r in valid)
    return {
        "files_parsed": len(valid),
        "total_lines": total_lines,
        "total_comments": total_comments,
        "comment_density": round(total_comments / max(1, total_lines), 4),
        "decorator_count": sum(r.decorator_count for r in valid),
        "with_statement_count": sum(r.with_statement_count for r in valid),
        "bare_except_count": sum(r.bare_except_count for r in valid),
        "fstring_count": sum(r.fstring_count for r in valid),
    }
