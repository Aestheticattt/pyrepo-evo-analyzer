"""Git plumbing repository miner using subprocess.run, git log, and git cat-file -p."""

from __future__ import annotations

import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import icontract


@dataclass(frozen=True)
class CommitObject:
    """Structured representation parsed directly from `git cat-file -p <sha>`."""

    sha: str
    tree: str
    parents: Tuple[str, ...]
    author_name: str
    author_email: str
    author_timestamp: int | None
    subject: str
    body: str
    category: str

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1

    @property
    def dt_utc(self) -> datetime | None:
        if self.author_timestamp is None:
            return None
        try:
            return datetime.fromtimestamp(self.author_timestamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None


COMMIT_CATEGORY_RULES: List[Tuple[str, re.Pattern[str]]] = [
    ("Merge", re.compile(r"^\s*merge\b", re.IGNORECASE)),
    (
        "BugFix",
        re.compile(r"\b(fix|fixes|fixed|bug|patch|issue|hotfix|revert|crash|error|broken)\b", re.IGNORECASE),
    ),
    (
        "Test",
        re.compile(r"\b(test|tests|pytest|ci|travis|workflow|coverage|flake8|lint)\b", re.IGNORECASE),
    ),
    (
        "Docs",
        re.compile(r"\b(doc|docs|readme|typo|comment|changelog|history|spelling)\b", re.IGNORECASE),
    ),
    (
        "Feature",
        re.compile(r"\b(add|added|feat|feature|support|implement|introduce|allow|enable)\b", re.IGNORECASE),
    ),
    (
        "Refactor",
        re.compile(r"\b(refactor|clean|cleanup|simplify|remove|deprecate|bump|update|upgrade)\b", re.IGNORECASE),
    ),
]


@icontract.require(lambda subject: isinstance(subject, str))
@icontract.ensure(lambda result: result in {"Merge", "BugFix", "Feature", "Docs", "Test", "Refactor", "Other"})
def classify_commit_message(subject: str, is_merge: bool = False) -> str:
    """Classify commit intent into semantic maintenance categories."""
    if is_merge:
        return "Merge"
    for label, pattern in COMMIT_CATEGORY_RULES:
        if pattern.search(subject):
            return label
    return "Other"


def _run_git(repo_path: Path, args: List[str]) -> str:
    """Execute a git command via subprocess.run with UTF-8 decoding."""
    proc = subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout


@icontract.require(lambda raw_text: isinstance(raw_text, str) and len(raw_text.strip()) > 0)
@icontract.require(lambda sha: isinstance(sha, str) and len(sha) >= 7)
@icontract.ensure(lambda sha, result: result.sha == sha)
@icontract.ensure(lambda result: result.author_timestamp is None or result.author_timestamp >= 0)
def parse_cat_file_commit(sha: str, raw_text: str) -> CommitObject:
    """Parse raw output of `git cat-file -p <sha>` into a CommitObject."""
    header_part, _, msg_part = raw_text.partition("\n\n")
    tree = ""
    parents: List[str] = []
    author_name = "Unknown"
    author_email = ""
    author_ts = None

    for line in header_part.splitlines():
        if line.startswith("tree "):
            tree = line[5:].strip()
        elif line.startswith("parent "):
            parents.append(line[7:].strip())
        elif line.startswith("author "):
            # Unix seconds already identify the UTC instant. Historical Git
            # objects can have nonstandard offsets such as +051800.
            m = re.match(r"^author\s+(.*?)\s+<([^>]*)>(?:\s+([0-9]{1,20})(?=\s|$))?", line)
            if m:
                author_name = m.group(1).strip()
                author_email = m.group(2).strip().lower()
                if m.group(3) is not None:
                    author_ts = int(m.group(3))

    msg_lines = msg_part.strip().splitlines()
    subject = msg_lines[0].strip() if msg_lines else ""
    body = "\n".join(msg_lines[1:]).strip() if len(msg_lines) > 1 else ""
    category = classify_commit_message(subject, is_merge=len(parents) > 1)

    return CommitObject(
        sha=sha,
        tree=tree,
        parents=tuple(parents),
        author_name=author_name,
        author_email=author_email,
        author_timestamp=author_ts,
        subject=subject,
        body=body,
        category=category,
    )


class GitPlumbingMiner:
    """Mines commit DAG, object metadata, and release snapshots via Git plumbing commands."""

    def __init__(self, repo_path: str | Path) -> None:
        self.repo_path = Path(repo_path)
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"Not a valid Git repository: {self.repo_path}")

    def list_all_commit_shas(self, max_count: Optional[int] = None) -> List[str]:
        """Use `git log --all --oneline --no-abbrev-commit` to list full commit hashes."""
        args = ["log", "--all", "--oneline", "--no-abbrev-commit"]
        if max_count is not None and max_count > 0:
            args.extend(["-n", str(max_count)])
        stdout = _run_git(self.repo_path, args)
        shas: List[str] = []
        for line in stdout.splitlines():
            if line.strip():
                shas.append(line.split(" ", 1)[0])
        return shas

    def read_commit_via_cat_file(self, sha: str) -> CommitObject:
        """Inspect a single commit object directly via `git cat-file -p <sha>`."""
        raw = _run_git(self.repo_path, ["cat-file", "-p", sha])
        return parse_cat_file_commit(sha, raw)

    def mine_commits_batch(self, shas: List[str]) -> List[CommitObject]:
        """Batch-read commit objects via `git cat-file --batch` (exact same raw format as `-p`)."""
        if not shas:
            return []
        proc = subprocess.run(
            ["git", "-C", str(self.repo_path), "cat-file", "--batch"],
            input=("\n".join(shas) + "\n").encode("utf-8"),
            capture_output=True,
            check=True,
        )
        data = proc.stdout
        pos = 0
        commits: List[CommitObject] = []
        n = len(data)
        while pos < n:
            nl = data.find(b"\n", pos)
            if nl == -1:
                break
            meta = data[pos:nl].decode("utf-8", errors="replace").split()
            pos = nl + 1
            if len(meta) >= 3 and meta[1] == "commit":
                sha = meta[0]
                size = int(meta[2])
                raw = data[pos : pos + size].decode("utf-8", errors="replace")
                pos += size + 1  # trailing newline
                commits.append(parse_cat_file_commit(sha, raw))
            elif len(meta) >= 3 and meta[1] in {"tree", "blob", "tag"}:
                size = int(meta[2])
                pos += size + 1
        return commits

    def list_python_files_at_ref(self, ref: str, subdir: str = "") -> List[str]:
        """List Python paths without Git quoting non-ASCII names or trimming spaces."""
        args = ["ls-tree", "-r", "-z", "--name-only", ref]
        if subdir:
            args.extend(["--", subdir])
        stdout = _run_git(self.repo_path, args)
        return [path for path in stdout.split("\0") if path.endswith(".py")]

    def read_file_at_ref(self, ref: str, file_path: str) -> str:
        """Read file content at any historical Git ref without modifying working tree."""
        return _run_git(self.repo_path, ["show", f"{ref}:{file_path}"])

    def list_tags_sorted(self) -> List[str]:
        """Return tags sorted chronologically by creator date."""
        stdout = _run_git(self.repo_path, ["tag", "--sort=creatordate"])
        return [t.strip() for t in stdout.splitlines() if t.strip()]

    def get_tag_date(self, tag: str) -> str:
        """Return ISO date (YYYY-MM-DD) for a Git tag."""
        stdout = _run_git(self.repo_path, ["log", "-1", "--format=%cs", tag])
        return stdout.strip()


@icontract.require(lambda commits: len(commits) > 0)
@icontract.ensure(lambda result: 0.0 <= result["top10_author_share"] <= 1.0)
def summarize_commit_history(commits: List[CommitObject]) -> Dict[str, object]:
    """Compute evolutionary statistics across mined Git commit objects."""
    by_year: Counter[int] = Counter()
    by_category: Counter[str] = Counter()
    by_author: Counter[str] = Counter()
    by_weekday: Counter[int] = Counter()
    by_hour: Counter[int] = Counter()
    year_category: Dict[int, Counter[str]] = defaultdict(Counter)
    merge_count = 0
    unknown_timestamp_count = 0
    first_dt = last_dt = None

    for c in commits:
        by_category[c.category] += 1
        by_author[c.author_name] += 1
        if c.is_merge:
            merge_count += 1

        dt = c.dt_utc
        if dt is None:
            unknown_timestamp_count += 1
            continue
        if first_dt is None or dt < first_dt:
            first_dt = dt
        if last_dt is None or dt > last_dt:
            last_dt = dt
        by_year[dt.year] += 1
        by_weekday[dt.weekday()] += 1
        by_hour[dt.hour] += 1
        year_category[dt.year][c.category] += 1

    total = len(commits)
    top_authors = by_author.most_common(15)
    top10_commits = sum(cnt for _, cnt in by_author.most_common(10))

    # Bus factor (minimum authors accounting for >= 50% of all commits)
    acc = 0
    bus_factor_50 = 0
    for _, cnt in by_author.most_common():
        acc += cnt
        bus_factor_50 += 1
        if acc >= total * 0.5:
            break

    return {
        "total_commits": total,
        "unknown_timestamp_count": unknown_timestamp_count,
        "unique_authors": len(by_author),
        "merge_commits": merge_count,
        "merge_ratio": round(merge_count / total, 4),
        "first_commit_date": first_dt.date().isoformat() if first_dt else None,
        "last_commit_date": last_dt.date().isoformat() if last_dt else None,
        "bus_factor_50": bus_factor_50,
        "top10_author_share": round(top10_commits / total, 4),
        "commits_by_year": dict(sorted(by_year.items())),
        "commits_by_category": dict(by_category.most_common()),
        "commits_by_weekday": {str(k): by_weekday[k] for k in range(7)},
        "commits_by_hour_utc": {str(k): by_hour[k] for k in range(24)},
        "top_authors": [{"author": name, "commits": cnt} for name, cnt in top_authors],
        "year_category_matrix": {
            str(y): dict(cnts) for y, cnts in sorted(year_category.items())
        },
    }
