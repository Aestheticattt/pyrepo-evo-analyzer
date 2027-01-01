"""Unit & contract tests for GitPlumbingMiner and commit history summarization."""

from pathlib import Path
import subprocess
import pytest
import icontract

from pyrepo_evo.git_miner import (
    GitPlumbingMiner,
    classify_commit_message,
    parse_cat_file_commit,
    summarize_commit_history,
)


SAMPLE_RAW_COMMIT = (
    "tree 4b825dc642cb6eb9a060e54bf8d69288fbee4904\n"
    "parent 1111111111111111111111111111111111111111\n"
    "author Kenneth Reitz <me@kennethreitz.org> 1609459200 +0000\n"
    "committer Kenneth Reitz <me@kennethreitz.org> 1609459200 +0000\n"
    "\n"
    "Fix timeout handling in Session.send\n"
    "\n"
    "Detailed commit description body.\n"
)


def test_classify_commit_message_categories():
    assert classify_commit_message("Merge pull request #123", is_merge=True) == "Merge"
    assert classify_commit_message("Fix crash on empty header") == "BugFix"
    assert classify_commit_message("Add support for HTTP/2") == "Feature"
    assert classify_commit_message("Update README typo") == "Docs"
    assert classify_commit_message("Add pytest coverage workflow") == "Test"
    assert classify_commit_message("Refactor adapter pooling") == "Refactor"
    assert classify_commit_message("Release v2.32.0") == "Other"


def test_parse_cat_file_commit_valid_and_contract_violation():
    obj = parse_cat_file_commit("abcdef1234567890", SAMPLE_RAW_COMMIT)
    assert obj.sha == "abcdef1234567890"
    assert obj.author_name == "Kenneth Reitz"
    assert obj.category == "BugFix"
    assert not obj.is_merge
    assert obj.dt_utc.year == 2021

    with pytest.raises(icontract.ViolationError):
        parse_cat_file_commit("short", SAMPLE_RAW_COMMIT)
    with pytest.raises(icontract.ViolationError):
        parse_cat_file_commit("abcdef1234567890", "   ")


def test_nonstandard_timezone_preserves_author_and_utc_buckets():
    # The author header of psf/requests 5e6ecdad ends in a six-digit offset.
    raw = SAMPLE_RAW_COMMIT.replace("1609459200 +0000", "1313584730 +051800", 1)
    commit = parse_cat_file_commit("5e6ecdad", raw)
    assert commit.author_timestamp == 1313584730
    assert commit.author_name == "Kenneth Reitz"
    assert commit.author_email == "me@kennethreitz.org"
    assert commit.dt_utc.isoformat() == "2011-08-17T12:38:50+00:00"

    summary = summarize_commit_history([commit])
    assert summary["commits_by_year"] == {2011: 1}
    assert summary["year_category_matrix"] == {"2011": {"BugFix": 1}}
    assert summary["commits_by_weekday"]["2"] == summary["commits_by_hour_utc"]["12"] == 1
    assert summary["first_commit_date"] == summary["last_commit_date"] == "2011-08-17"


@pytest.mark.parametrize("timestamp", ["invalid", "", "99999999999999999999"])
def test_unusable_timestamp_is_distinct_from_unix_epoch(timestamp):
    invalid = parse_cat_file_commit("abcdef1", SAMPLE_RAW_COMMIT.replace("1609459200", timestamp, 1))
    epoch = parse_cat_file_commit("abcdef2", SAMPLE_RAW_COMMIT.replace("1609459200 +0000", "0 -0800", 1))

    summary = summarize_commit_history([invalid, epoch])
    assert summary["total_commits"] == 2
    assert summary["unique_authors"] == 1
    assert summary["commits_by_category"] == {"BugFix": 2}
    assert summary["unknown_timestamp_count"] == 1
    assert summary["commits_by_year"] == {1970: 1}
    assert summary["first_commit_date"] == summary["last_commit_date"] == "1970-01-01"

    undated = summarize_commit_history([invalid])
    assert undated["first_commit_date"] is undated["last_commit_date"] is None
    assert undated["commits_by_year"] == undated["year_category_matrix"] == {}
    assert sum(undated["commits_by_weekday"].values()) == 0
    assert sum(undated["commits_by_hour_utc"].values()) == 0


def test_git_plumbing_miner_on_temp_repo(tmp_path: Path):
    repo = tmp_path / "demo_repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Alice"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "alice@example.com"], check=True)

    (repo / "mod.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "mod.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "Add initial module"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "tag", "v0.1.0"], check=True)

    (repo / "mod.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "mod.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "Fix type hints"], check=True, capture_output=True)

    miner = GitPlumbingMiner(repo)
    shas = miner.list_all_commit_shas()
    assert len(shas) == 2

    head_obj = miner.read_commit_via_cat_file(shas[0])
    assert head_obj.category == "BugFix"

    batch = miner.mine_commits_batch(shas)
    assert len(batch) == 2
    summary = summarize_commit_history(batch)
    assert summary["total_commits"] == 2
    assert summary["bus_factor_50"] == 1
    assert miner.list_tags_sorted() == ["v0.1.0"]
    assert "mod.py" in miner.list_python_files_at_ref("v0.1.0")
    assert "def add(a, b):" in miner.read_file_at_ref("v0.1.0", "mod.py")
    assert len(miner.get_tag_date("v0.1.0")) == 10


def test_list_python_files_preserves_unicode_and_spaces(tmp_path: Path):
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init")
    git("config", "core.quotePath", "true")
    (tmp_path / "示例").mkdir()
    source = "def add(a, b):\n    return a + b\n"
    module = "示例/计算 工具.py"
    (tmp_path / module).write_text(source, encoding="utf-8")
    (tmp_path / "示例/说明.txt").write_text("notes", encoding="utf-8")
    (tmp_path / " leading.py").write_text("", encoding="utf-8")
    git("add", ".")
    git("-c", "user.name=Alice", "-c", "user.email=alice@example.com", "commit", "-m", "Add modules")

    miner = GitPlumbingMiner(tmp_path)
    assert set(miner.list_python_files_at_ref("HEAD")) == {" leading.py", module}
    assert miner.list_python_files_at_ref("HEAD", subdir="示例") == [module]
    assert miner.read_file_at_ref("HEAD", module) == source


def test_invalid_repo_path_raises(tmp_path: Path):
    with pytest.raises(ValueError):
        GitPlumbingMiner(tmp_path)
