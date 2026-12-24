"""Formal release quality-gate verification and minimum-effort refactoring solver using Z3 SMT."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import icontract
import z3


@dataclass(frozen=True)
class QualityPolicy:
    """Declarative release quality policy constraints."""

    max_allowed_complexity: int = 15
    max_bare_excepts: int = 0
    max_mutable_defaults: int = 0
    min_docstring_percent: int = 60
    max_risk_score: int = 40


@dataclass(frozen=True)
class SnapshotQualityInput:
    """Snapshot code metrics fed into the Z3 policy verifier."""

    tag: str
    max_complexity: int
    bare_except_count: int
    mutable_default_count: int
    long_function_count: int
    docstring_percent: int  # integer 0..100


@icontract.require(lambda snap: 0 <= snap.docstring_percent <= 100)
@icontract.require(lambda snap: snap.max_complexity >= 0)
def verify_quality_gate_z3(
    snap: SnapshotQualityInput,
    policy: QualityPolicy = QualityPolicy(),
) -> Dict[str, object]:
    """Use Z3 Solver + Optimize to check quality gates and compute minimum refactoring effort."""
    # Step 1: Check whether current snapshot metrics already satisfy all policy gates (SAT/UNSAT)
    s_check = z3.Solver()
    cc = z3.Int("max_complexity")
    be = z3.Int("bare_excepts")
    md = z3.Int("mutable_defaults")
    doc = z3.Int("docstring_pct")
    risk = z3.Int("risk_score")

    # Bind observed snapshot measurements
    s_check.add(cc == snap.max_complexity)
    s_check.add(be == snap.bare_except_count)
    s_check.add(md == snap.mutable_default_count)
    s_check.add(doc == snap.docstring_percent)
    # Composite risk model: weighted sum of complexity excess, code smells, and doc gap
    s_check.add(
        risk
        == z3.If(cc > 10, (cc - 10) * 2, 0)
        + be * 12
        + md * 10
        + snap.long_function_count * 2
    )

    # Policy assertions
    s_check.add(cc <= policy.max_allowed_complexity)
    s_check.add(be <= policy.max_bare_excepts)
    s_check.add(md <= policy.max_mutable_defaults)
    s_check.add(doc >= policy.min_docstring_percent)
    s_check.add(risk <= policy.max_risk_score)

    passed = s_check.check() == z3.sat

    # Step 2: Formulate Z3 Optimize problem to find minimum-effort refactoring plan
    opt = z3.Optimize()
    d_cc = z3.Int("reduce_complexity")       # complexity points to split/reduce
    d_be = z3.Int("fix_bare_excepts")        # bare except handlers to fix
    d_md = z3.Int("fix_mutable_defaults")    # mutable defaults to fix
    d_long = z3.Int("split_long_functions")  # long functions to decompose
    d_doc = z3.Int("add_docstring_pct")      # docstring coverage % points to add

    opt.add(d_cc >= 0, d_cc <= snap.max_complexity)
    opt.add(d_be >= 0, d_be <= snap.bare_except_count)
    opt.add(d_md >= 0, d_md <= snap.mutable_default_count)
    opt.add(d_long >= 0, d_long <= snap.long_function_count)
    opt.add(d_doc >= 0, d_doc <= 100 - snap.docstring_percent)

    new_cc = snap.max_complexity - d_cc
    new_be = snap.bare_except_count - d_be
    new_md = snap.mutable_default_count - d_md
    new_long = snap.long_function_count - d_long
    new_doc = snap.docstring_percent + d_doc
    new_risk = (
        z3.If(new_cc > 10, (new_cc - 10) * 2, 0)
        + new_be * 12
        + new_md * 10
        + new_long * 2
    )

    opt.add(new_cc <= policy.max_allowed_complexity)
    opt.add(new_be <= policy.max_bare_excepts)
    opt.add(new_md <= policy.max_mutable_defaults)
    opt.add(new_doc >= policy.min_docstring_percent)
    opt.add(new_risk <= policy.max_risk_score)

    # Effort weights (engineering story points): complexity reduction=3, bare_except=2, mutable_default=2, long_fn=3, doc_pct=1
    total_effort = d_cc * 3 + d_be * 2 + d_md * 2 + d_long * 3 + d_doc * 1
    opt.minimize(total_effort)

    plan: Dict[str, int] = {}
    min_effort = 0
    opt_status = str(opt.check())
    if opt_status == "sat":
        model = opt.model()
        plan = {
            "reduce_complexity_points": model.eval(d_cc).as_long(),
            "fix_bare_excepts": model.eval(d_be).as_long(),
            "fix_mutable_defaults": model.eval(d_md).as_long(),
            "split_long_functions": model.eval(d_long).as_long(),
            "add_docstring_pct": model.eval(d_doc).as_long(),
            "resulting_risk_score": model.eval(new_risk).as_long(),
        }
        min_effort = model.eval(total_effort).as_long()

    raw_risk = (
        max(0, snap.max_complexity - 10) * 2
        + snap.bare_except_count * 12
        + snap.mutable_default_count * 10
        + snap.long_function_count * 2
    )

    return {
        "tag": snap.tag,
        "gate_passed": passed,
        "z3_check_status": "sat" if passed else "unsat",
        "current_risk_score": raw_risk,
        "min_refactoring_effort": min_effort,
        "optimal_refactoring_plan": plan,
    }


def batch_verify_releases(
    snapshots: List[SnapshotQualityInput],
    policy: QualityPolicy = QualityPolicy(),
) -> List[Dict[str, object]]:
    """Run Z3 formal quality gate verification across multiple historical releases."""
    return [verify_quality_gate_z3(s, policy) for s in snapshots]
