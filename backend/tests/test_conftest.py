"""conftest.py が、git の環境変数からテストを切り離すことのテスト。"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).parents[1]


def git(root: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603 (テスト内の固定の引数)
        ["git", *args],  # noqa: S607 (PATH の git)
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def run_with_git_dir(tmp_path: Path, *options: str) -> Path:
    """git の pre-push フックが GIT_DIR を入れた状態で、git を使うテストを実行します。

    GIT_DIR は見張り用のリポジトリを指し、実行後のそのリポジトリを返します。
    """
    sentinel = tmp_path / "sentinel"
    sentinel.mkdir()
    git(sentinel, "init", "-q")
    subprocess.run(  # noqa: S603 (テスト内の固定のテストを実行する)
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            *options,
            "tests/test_guard_remote.py::test_allows_push_from_worktree",
        ],
        cwd=BACKEND,
        env={**os.environ, "GIT_DIR": str(sentinel / ".git")},
        capture_output=True,
        text=True,
        check=False,
    )
    return sentinel


def test_tests_ignore_git_dir_of_the_caller(tmp_path: Path) -> None:
    sentinel = run_with_git_dir(tmp_path)
    assert git(sentinel, "config", "core.bare") == "false"
    assert git(sentinel, "rev-list", "--all") == ""


def test_sentinel_detects_tests_using_git_dir(tmp_path: Path) -> None:
    # conftest.py がなければ、テスト内の git が見張り用のリポジトリを書き換えます。
    sentinel = run_with_git_dir(tmp_path, "--noconftest")
    assert git(sentinel, "rev-list", "--all") != ""
