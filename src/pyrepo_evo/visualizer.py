"""Visualization module: Graphviz DOT generation and Matplotlib evolution charts."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Set, Tuple

import graphviz
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from pyrepo_evo.ast_analyzer import ModuleASTReport
from pyrepo_evo.git_miner import CommitObject

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def build_commit_dag_dot(commits: List[CommitObject], limit: int = 25) -> graphviz.Digraph:
    """Build a Graphviz Digraph of recent Git commit DAG topology (parent -> child edges)."""
    dot = graphviz.Digraph(
        name="GitCommitDAG",
        comment="Recent Git Commit DAG mined via git cat-file -p",
        graph_attr={"rankdir": "RL", "splines": "ortho", "bgcolor": "white"},
        node_attr={"shape": "box", "style": "rounded,filled", "fontname": "Consolas", "fontsize": "10"},
    )
    subset = commits[:limit]
    sha_set = {c.sha for c in subset}
    palette = {
        "Merge": "#e0e7ff",
        "BugFix": "#fee2e2",
        "Feature": "#dcfce7",
        "Docs": "#fef3c7",
        "Test": "#f3e8ff",
        "Refactor": "#e0f2fe",
        "Other": "#f1f5f9",
    }
    for c in subset:
        short = c.sha[:7]
        subj = c.subject.replace('"', "'")[:28]
        label = f"{short} [{c.category}]\\n{subj}"
        dot.node(c.sha, label=label, fillcolor=palette.get(c.category, "#f1f5f9"))
        for p in c.parents:
            if p in sha_set:
                dot.edge(c.sha, p, color="#475569")
    return dot


def build_module_dependency_dot(
    reports: List[ModuleASTReport],
    package_name: str = "requests",
) -> Tuple[graphviz.Digraph, List[Tuple[str, str]]]:
    """Build a Graphviz Digraph of internal module import dependencies from AST reports."""
    dot = graphviz.Digraph(
        name="ModuleDependencies",
        comment=f"Internal module import graph for {package_name}",
        graph_attr={"rankdir": "LR", "bgcolor": "white"},
        node_attr={"shape": "ellipse", "style": "filled", "fillcolor": "#eff6ff", "color": "#2563eb"},
    )
    # Map short module stem -> canonical module name
    mod_names: Set[str] = set()
    for r in reports:
        stem = Path(r.file_path).stem
        if stem != "__init__":
            mod_names.add(stem)

    edges: List[Tuple[str, str]] = []
    for r in reports:
        src = Path(r.file_path).stem
        if src == "__init__":
            continue
        dot.node(src, label=f"{src}.py\\n({r.loc} LOC)")
        # Inspect raw source imports matching internal module names
        for imp in r.imports:
            if imp in mod_names and imp != src:
                edges.append((src, imp))
                dot.edge(src, imp)
    return dot, edges


def plot_commit_evolution(summary: Dict[str, object], out_path: Path, repository: str = "psf/requests") -> None:
    """Plot annual commit activity & category composition across repository history."""
    by_year: Dict[int, int] = summary["commits_by_year"]  # type: ignore[assignment]
    by_cat: Dict[str, int] = summary["commits_by_category"]  # type: ignore[assignment]

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7), dpi=220)

    # Left: Annual commit timeline
    ax1 = axes[0]
    years = sorted(by_year.keys())
    counts = [by_year[y] for y in years]
    bars = ax1.bar([str(y) for y in years], counts, color="#2563eb", alpha=0.88, width=0.68)
    ax1.plot(range(len(years)), counts, color="#dc2626", marker="o", lw=1.8, markersize=4.5, label="提交趋势线")
    for idx, cnt in enumerate(counts):
        if cnt == max(counts) or idx in {0, len(counts) - 1}:
            ax1.text(idx, cnt + max(counts) * 0.025, str(cnt), ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax1.set_title(f"{repository} 历年提交演化趋势（总提交 {summary['total_commits']} 次）", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xlabel("年份", fontsize=10)
    ax1.set_ylabel("年度提交次数", fontsize=10)
    ax1.tick_params(axis="x", rotation=45, labelsize=8.5)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(fontsize=9)

    # Right: Commit intent category distribution
    ax2 = axes[1]
    cats = list(by_cat.keys())
    vals = [by_cat[c] for c in cats]
    total = sum(vals)
    colors = ["#ef4444", "#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#06b6d4", "#64748b"]
    y_pos = np.arange(len(cats))
    ax2.barh(y_pos, vals, color=colors[: len(cats)], height=0.62)
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(cats, fontsize=9.5)
    ax2.invert_yaxis()
    for i, v in enumerate(vals):
        ax2.text(v + total * 0.008, i, f"{v} ({v/total*100:.1f}%)", va="center", fontsize=8.8)
    ax2.set_xlim(0, max(vals) * 1.28)
    ax2.set_title("历史提交意图语义分类分布", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_xlabel("提交数量", fontsize=10)
    ax2.grid(axis="x", linestyle="--", alpha=0.35)

    plt.tight_layout()
    plt.savefig(out_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close()


def plot_contributor_and_activity(summary: Dict[str, object], out_path: Path) -> None:
    """Plot Top-10 contributor concentration (Pareto) & weekday commit rhythm."""
    top_authors: List[Dict[str, object]] = summary["top_authors"][:10]  # type: ignore[index]
    by_weekday: Dict[str, int] = summary["commits_by_weekday"]  # type: ignore[assignment]
    total = int(summary["total_commits"])  # type: ignore[arg-type]

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.7), dpi=220)

    # Left: Top-10 authors + cumulative share curve
    ax1 = axes[0]
    names = [str(a["author"])[:16] for a in top_authors]
    cnts = [int(a["commits"]) for a in top_authors]
    cum_pct = np.cumsum(cnts) / total * 100.0
    x = np.arange(len(names))
    ax1.bar(x, cnts, color="#1d4ed8", alpha=0.85, width=0.62, label="个人提交数")
    ax1.set_xticks(x)
    ax1.set_xticklabels(names, rotation=38, ha="right", fontsize=8.3)
    ax1.set_ylabel("提交次数", fontsize=10, color="#1d4ed8")
    ax1.set_title(
        f"核心贡献者帕累托分析（Bus Factor = {summary['bus_factor_50']}，Top10 占比 {summary['top10_author_share']*100:.1f}%）",
        fontsize=10.5,
        fontweight="bold",
        pad=10,
    )
    ax1.grid(axis="y", linestyle="--", alpha=0.3)

    ax1_r = ax1.twinx()
    ax1_r.plot(x, cum_pct, color="#dc2626", marker="D", lw=2.0, markersize=4.5, label="累计贡献占比(%)")
    ax1_r.axhline(50, color="#059669", linestyle=":", lw=1.4, label="50% 巴士因子基线")
    ax1_r.set_ylim(0, 105)
    ax1_r.set_ylabel("累计占比 (%)", fontsize=10, color="#dc2626")
    ax1_r.legend(loc="center right", fontsize=8.3)

    # Right: Weekday commit pattern
    ax2 = axes[1]
    wd_labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    wd_vals = [int(by_weekday[str(i)]) for i in range(7)]
    wd_colors = ["#2563eb"] * 5 + ["#f59e0b", "#f59e0b"]
    ax2.bar(wd_labels, wd_vals, color=wd_colors, width=0.6)
    for i, v in enumerate(wd_vals):
        ax2.text(i, v + max(wd_vals) * 0.02, str(v), ha="center", va="bottom", fontsize=8.8)
    ax2.set_ylim(0, max(wd_vals) * 1.16)
    ax2.set_title("开源社区每周提交节律分布（工作日 vs 周末）", fontsize=11, fontweight="bold", pad=10)
    ax2.set_ylabel("提交次数", fontsize=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)

    plt.tight_layout()
    plt.savefig(out_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close()


def plot_release_ast_cst_evolution(releases: List[Dict[str, object]], out_path: Path) -> None:
    """Plot AST + LibCST structural, complexity, and quality evolution across major releases."""
    tags = [str(r["tag"]) for r in releases]
    locs = [int(r["ast"]["total_loc"]) for r in releases]
    fns = [int(r["ast"]["total_functions"]) for r in releases]
    avg_cc = [float(r["ast"]["avg_complexity"]) for r in releases]
    max_cc = [int(r["ast"]["max_complexity"]) for r in releases]
    doc_pct = [float(r["ast"]["docstring_ratio"]) * 100.0 for r in releases]
    comm_pct = [float(r["cst"]["comment_density"]) * 100.0 for r in releases]
    bare_exc = [int(r["cst"]["bare_except_count"]) for r in releases]

    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.8), dpi=220)
    x = np.arange(len(tags))

    # Left: Codebase size (LOC & Functions) + Max Complexity
    ax1 = axes[0]
    ax1.bar(x - 0.18, locs, width=0.36, color="#3b82f6", label="有效代码行数 (LOC)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(tags, rotation=32, ha="right", fontsize=8.8)
    ax1.set_ylabel("代码行数 (LOC)", fontsize=10, color="#1d4ed8")
    ax1.set_title("主要历史版本源码规模与圈复杂度演化（AST）", fontsize=11, fontweight="bold", pad=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)

    ax1_r = ax1.twinx()
    ax1_r.plot(x, max_cc, color="#dc2626", marker="o", lw=2.0, label="最大圈复杂度 (Max CC)")
    ax1_r.plot(x, avg_cc, color="#f59e0b", marker="s", lw=1.8, linestyle="--", label="平均圈复杂度 (Avg CC)")
    ax1_r.set_ylabel("McCabe 圈复杂度", fontsize=10, color="#dc2626")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8.2)

    # Right: LibCST Comment Density, AST Docstring Ratio & Bare Excepts
    ax2 = axes[1]
    ax2.plot(x, doc_pct, color="#059669", marker="o", lw=2.0, label="函数文档字符串覆盖率 (%)")
    ax2.plot(x, comm_pct, color="#7c3aed", marker="^", lw=2.0, label="LibCST 注释密度 (%)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(tags, rotation=32, ha="right", fontsize=8.8)
    ax2.set_ylabel("比例 (%)", fontsize=10)
    ax2.set_ylim(0, max(1, max(doc_pct), max(comm_pct)) * 1.32)
    ax2.set_title("代码可维护性指标与坏味道演化（AST + LibCST）", fontsize=11, fontweight="bold", pad=10)
    ax2.grid(True, linestyle="--", alpha=0.35)

    ax2_r = ax2.twinx()
    ax2_r.bar(x, bare_exc, width=0.38, color="#ef4444", alpha=0.32, label="裸 except: 数量")
    ax2_r.set_ylabel("bare except 数量", fontsize=10, color="#dc2626")
    ax2_r.set_ylim(0, max(bare_exc + [5]) * 1.45)
    h3, l3 = ax2.get_legend_handles_labels()
    h4, l4 = ax2_r.get_legend_handles_labels()
    ax2.legend(h3 + h4, l3 + l4, loc="upper left", fontsize=8.2)

    plt.tight_layout()
    plt.savefig(out_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close()


def plot_z3_quality_gate(z3_results: List[Dict[str, object]], out_path: Path) -> None:
    """Plot Z3 risk scores before/after optimal refactoring & minimal refactoring effort."""
    tags = [str(r["tag"]) for r in z3_results]
    cur_risk = [int(r["current_risk_score"]) for r in z3_results]
    after_risk = [int(r["optimal_refactoring_plan"].get("resulting_risk_score", 0)) for r in z3_results]  # type: ignore[union-attr]
    efforts = [int(r["min_refactoring_effort"]) for r in z3_results]

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.5), dpi=220)
    x = np.arange(len(tags))

    ax1 = axes[0]
    ax1.bar(x - 0.18, cur_risk, width=0.35, color="#ef4444", alpha=0.85, label="当前版本综合风险分")
    ax1.bar(x + 0.18, after_risk, width=0.35, color="#10b981", alpha=0.88, label="Z3 最小重构后风险分")
    ax1.axhline(40, color="#0f172a", linestyle="--", lw=1.5, label="质量门禁风险上限 (40)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(tags, rotation=32, ha="right", fontsize=8.8)
    ax1.set_ylabel("综合风险评分", fontsize=10)
    ax1.set_title("Z3 SMT 质量门禁风险评估与最优重构前后对比", fontsize=11, fontweight="bold", pad=10)
    ax1.legend(fontsize=8.3, loc="upper left")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)

    ax2 = axes[1]
    bars = ax2.bar(x, efforts, width=0.55, color="#6366f1", alpha=0.88)
    for i, e in enumerate(efforts):
        ax2.text(i, e + max(efforts + [1]) * 0.025, str(e), ha="center", va="bottom", fontsize=8.8, fontweight="bold")
    ax2.set_xticks(x)
    ax2.set_xticklabels(tags, rotation=32, ha="right", fontsize=8.8)
    ax2.set_ylabel("最小重构工作量 (Story Points)", fontsize=10)
    ax2.set_ylim(0, max(efforts + [10]) * 1.18)
    ax2.set_title("满足全部发布门禁约束的 Z3 最小重构代价求解", fontsize=11, fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)

    plt.tight_layout()
    plt.savefig(out_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close()
