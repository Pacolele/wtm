"""`wtm new`: create a worktree like the picker's `n` key and print only its path."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from wtm.cli import main


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo with one commit at tmp/proj, and an empty registry."""
    path = tmp_path / "proj"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "first")
    monkeypatch.setenv("WTM_CONFIG", str(tmp_path / "repo.json"))
    monkeypatch.chdir(path)
    return path


def run_new(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(["new", *args])
    out, err = capsys.readouterr()
    return code, out, err


def test_creates_a_new_branch_next_to_the_repo_and_prints_only_the_path(repo, capsys):
    code, out, err = run_new(capsys, "feature/x")

    assert (code, err) == (0, "")
    assert out == f"{repo.parent / 'proj-wt' / 'feature-x'}\n"
    assert git(Path(out.strip()), "branch", "--show-current") == "feature/x"


def test_running_again_prints_the_existing_path(repo, capsys):
    _, first, _ = run_new(capsys, "topic")
    code, second, _ = run_new(capsys, "topic")

    assert code == 0
    assert second == first


def test_base_sets_the_start_point(repo, capsys):
    git(repo, "branch", "old")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "second")

    _, out, _ = run_new(capsys, "topic", "--base", "old")

    assert git(Path(out.strip()), "rev-parse", "HEAD") == git(repo, "rev-parse", "old")


def test_repo_by_registered_name_uses_its_worktree_root(repo, tmp_path, capsys, monkeypatch):
    root = tmp_path / "elsewhere"
    (tmp_path / "repo.json").write_text(
        json.dumps({"repos": {"p": {"path": str(repo), "worktree_root": str(root)}}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    code, out, _ = run_new(capsys, "topic", "--repo", "p")

    assert (code, out) == (0, f"{root / 'topic'}\n")


def test_repo_by_path_and_from_inside_a_worktree_resolve_to_the_main_checkout(repo, tmp_path, capsys, monkeypatch):
    _, first, _ = run_new(capsys, "one")
    monkeypatch.chdir(first.strip())

    _, from_worktree, _ = run_new(capsys, "two")
    monkeypatch.chdir(tmp_path)
    _, by_path, _ = run_new(capsys, "three", "--repo", str(repo))

    assert from_worktree == f"{repo.parent / 'proj-wt' / 'two'}\n"
    assert by_path == f"{repo.parent / 'proj-wt' / 'three'}\n"


def test_outside_a_repo_fails_with_a_message_on_stderr(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("WTM_CONFIG", str(tmp_path / "repo.json"))
    monkeypatch.chdir(tmp_path)

    code, out, err = run_new(capsys, "topic")

    assert (code, out) == (1, "")
    assert "not inside a git repository" in err


def test_unknown_repo_name_fails(repo, capsys):
    code, out, err = run_new(capsys, "topic", "--repo", "nope")

    assert (code, out) == (1, "")
    assert "no repo named 'nope'" in err


def test_detach_makes_a_worktree_without_a_branch(repo, capsys):
    git(repo, "branch", "old")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "second")

    code, out, err = run_new(capsys, "look-1", "--detach", "--base", "old")

    path = Path(out.strip())
    assert (code, err, path) == (0, "", repo.parent / "proj-wt" / "look-1")
    assert git(path, "rev-parse", "HEAD") == git(repo, "rev-parse", "old")
    assert git(path, "branch", "--show-current") == ""
    assert "look-1" not in git(repo, "branch", "--list")
    _, again, _ = run_new(capsys, "look-1", "--detach")
    assert again == out, "an existing detached worktree is reused"
