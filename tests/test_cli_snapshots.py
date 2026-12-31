"""Snapshot selection for custom repositories."""

import subprocess

import pytest

from pyrepo_evo.cli import _pick_source_subdir, run_full_analysis


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True
    ).strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Tester")
    git(tmp_path, "config", "user.email", "tester@example.org")
    return tmp_path


def test_custom_root():
    files = ["src/app/main.py", "src/app2/main.py", "tests/test_app.py"]
    assert _pick_source_subdir(files, r".\src\app") == files[:1]
    assert _pick_source_subdir(files, ".") == files
    for root in ("", "../app", "/src", "C:/src"):
        with pytest.raises(ValueError, match="relative"):
            _pick_source_subdir(files, root)


def test_empty_repo_and_missing_root(repo):
    def analyze():
        return run_full_analysis(repo, repo / "out", repo / "fig", source_root="missing")

    with pytest.raises(ValueError, match="No commit"):
        analyze()
    git(repo, "commit", "--allow-empty", "-m", "Initial")
    with pytest.raises(ValueError, match="No Python files in missing at HEAD"):
        analyze()
    assert not (repo / "out/analysis_results.json").exists()


def test_untagged_snapshot_uses_checked_out_commit(repo):
    (repo / "app").mkdir()
    (repo / "app/main.py").write_text("def run():\n    return 1\n")
    git(repo, "add", "app")
    git(repo, "commit", "-m", "Add app")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "other")
    (repo / "app/extra.py").write_text("x = 1\n")
    git(repo, "add", "app")
    git(repo, "commit", "-m", "Extend app")
    git(repo, "checkout", "-q", "--detach", head)

    report = run_full_analysis(repo, repo / "out", repo / "fig", source_root="app", enable_trace=False)
    assert report["head_commit_sample"]["sha"] == head
    snapshot, = report["release_evolution"]
    assert snapshot["tag"] == "HEAD"
    assert snapshot["core_py_files"] == 1
    assert len(list((repo / "fig").glob("*.png"))) == 4
