"""worktree の中で、フックが基準のディレクトリを正しく選ぶかのテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).parents[2] / ".claude" / "hooks"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True)  # noqa: S603, S607


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    git(root, "init", "-q")
    (root / "tracked.txt").write_text("a")
    git(root, "add", "tracked.txt")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "t")
    return root


@pytest.fixture
def worktree(repo: Path) -> Path:
    path = repo / ".claude" / "worktrees" / "wt"
    git(repo, "worktree", "add", "-q", "-b", "chore/example", str(path))
    return path


def resolve(path: Path, repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (テスト内の固定のスクリプトを実行する)
        [sys.executable, "-I", str(HOOKS / "worktree.py"), str(path)],
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)},
        capture_output=True,
        text=True,
    )


def test_root_outside_worktree_is_project(repo: Path, worktree: Path) -> None:
    (repo / "sub").mkdir()
    assert resolve(repo / "sub", repo).stdout.strip() == str(repo)
    assert resolve(Path("/etc/hosts"), repo).stdout.strip() == str(repo)


def test_root_inside_worktree_is_worktree(repo: Path, worktree: Path) -> None:
    assert resolve(worktree, repo).stdout.strip() == str(worktree)
    # まだないファイルのパスでも判定できます。
    assert resolve(worktree / "frontend" / "new.ts", repo).stdout.strip() == str(worktree)


def test_root_fails_for_unverified_worktree(repo: Path, worktree: Path) -> None:
    (worktree / ".git").write_text("gitdir: /tmp/elsewhere\n")
    result = resolve(worktree / "tracked.txt", repo)
    assert result.returncode == 1
    assert result.stdout == ""


def run_guard(file: Path, repo: Path) -> int:
    return subprocess.run(  # noqa: S603 (テスト内の固定のスクリプトを実行する)
        ["bash", str(HOOKS / "guard.sh")],  # noqa: S607 (PATH の bash)
        input=json.dumps({"tool_input": {"file_path": str(file)}}),
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)},
        capture_output=True,
        text=True,
    ).returncode


@pytest.mark.parametrize(
    "path",
    ["frontend/src/api/schema.ts", "frontend/src/design/tokens/colors.css", "uv.lock"],
)
def test_guard_blocks_generated_files_in_worktree(repo: Path, worktree: Path, path: str) -> None:
    assert run_guard(repo / path, repo) == 2
    assert run_guard(worktree / path, repo) == 2


def test_guard_allows_other_files_in_worktree(repo: Path, worktree: Path) -> None:
    assert run_guard(worktree / "frontend" / "src" / "App.tsx", repo) == 0
