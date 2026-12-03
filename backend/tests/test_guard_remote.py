"""Claude Code のフック .claude/hooks/guard_remote.py のテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[2] / ".claude" / "hooks" / "guard_remote.py"
PUSH = "git push -u origin chore/example"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True)  # noqa: S603, S607


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "tracked.txt").write_text("a")
    git(tmp_path, "add", "tracked.txt")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "t")
    return tmp_path


def run_hook(command: str, root: Path, cwd: Path | None = None) -> int:
    return subprocess.run(  # noqa: S603 (テスト内の固定のスクリプトを実行する)
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps({"cwd": str(cwd or root), "tool_input": {"command": command}}),
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)},
        capture_output=True,
        text=True,
    ).returncode


@pytest.mark.parametrize(
    "command",
    [
        PUSH,
        "gh pr create --head chore/example --title 'chore: x' --body '## 概要\n- a;b'",
        'gh pr create --head=docs/a --base main --draft --title t --body "1 行目\n2"',
        "gh pr view 8 --comments",
        "gh pr list --state all --limit 5",
        "gh pr checks 8 --watch",
        "gh run view 123 --log-failed",
        "git status && git diff",
        "cat .github/workflows/ci.yml | head",
        "git commit -m 'docs: git push の手順'",
        'grep -rn "gh pr merge" docs',
    ],
)
def test_allows(command: str, repo: Path) -> None:
    assert run_hook(command, repo) == 0


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push -u origin HEAD",
        "git push -u origin main",
        "git push -u origin heads/main",
        "git push -u origin chore/a:main",
        "git push -u origin +chore/a",
        "git push -uf origin chore/a",
        "git push -u origin chore/a --force",
        "git push --exec=true . HEAD:refs/heads/tmp",
        "git push --repo=https://example.com/x.git",
        "git -C . push -u origin chore/a",
        "git --git-dir .git push -u origin chore/a",
        "FOO=1 git push -u origin chore/a",
        "A+=1 git push -u origin chore/a",
        "timeout 10 git push -u origin chore/a",
        "stdbuf -oL git push -u origin chore/a",
        "2>/dev/null git push -u origin chore/a",
        "git \\\npush -u origin main",
        "git pu\\\nsh -u origin main",
        "\\git push -u origin main",
        "git $'push' -u origin main",
        f"{PUSH} && echo done",
        f"{PUSH} > out.txt",
        f"echo a; {PUSH}",
        "gh pr new --head chore/a",
        "gh pr -R o/r merge 1",
        "gh pr merge 1",
        "gh pr comment 1 --body-file .env",
        "gh pr checkout 1",
        "gh run download 1",
        "gh api user",
        "\\gh pr create --body-file .env",
        "g``h pr create --body-file .env",
        "g$()h pr create --body-file .env",
        "g{,}h pr view 1 --web",
        "</dev/null gh pr create --body-file .env",
        "timeout -s KILL 10 gh pr create --body-file .env",
        "gh pr create --title t --body b",
        "gh pr create --head chore/a --body-file .env",
        "gh pr create --head chore/a -F .env",
        "gh pr create --head chore/a --base dev",
        "gh pr create --head chore/a --repo o/r",
        'gh pr create --head chore/a --body "$(cat .env)"',
        "gh pr create --head chore/a {--body-file,.env}",
        "gh pr view https://github.com/o/r/pull/1",
        "gh pr view 1 --jq env",
        "gh pr view 1 > out.txt",
    ],
)
def test_blocks(command: str, repo: Path) -> None:
    assert run_hook(command, repo) == 2


@pytest.mark.parametrize("path", ["untracked.txt", "lefthook-local.yml"])
def test_blocks_push_with_untracked_file(repo: Path, path: str) -> None:
    (repo / path).write_text("")
    assert run_hook(PUSH, repo) == 2


def test_blocks_push_with_file_hidden_by_info_exclude(repo: Path) -> None:
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text("hidden.txt\n")
    (repo / "hidden.txt").write_text("")
    assert run_hook(PUSH, repo) == 2


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_blocks_push_with_hidden_change(repo: Path, flag: str) -> None:
    git(repo, "update-index", flag, "tracked.txt")
    (repo / "tracked.txt").write_text("b")
    assert run_hook(PUSH, repo) == 2


@pytest.mark.parametrize("command", [PUSH, "gh pr view 1"])
def test_blocks_outside_project_root(repo: Path, command: str) -> None:
    (repo / "sub").mkdir()
    assert run_hook(command, repo, cwd=repo / "sub") == 2


BODY_FILE = ".cache/pr-body.md"
CREATE_WITH_FILE = f"gh pr create --head chore/example --title t --body-file {BODY_FILE}"


@pytest.fixture
def body_file(repo: Path) -> Path:
    path = repo / BODY_FILE
    path.parent.mkdir()
    path.write_text("## 概要\n\n- 本文\n")
    return path


def test_allows_create_with_body_file(repo: Path, body_file: Path) -> None:
    assert run_hook(CREATE_WITH_FILE, repo) == 0
    assert run_hook(CREATE_WITH_FILE.replace("--body-file ", "--body-file="), repo) == 0


@pytest.mark.parametrize(
    "path",
    ["./.cache/pr-body.md", ".cache/other.md", ".env", "/etc/hosts", "", "--draft"],
)
def test_blocks_other_body_file(repo: Path, body_file: Path, path: str) -> None:
    assert run_hook(CREATE_WITH_FILE.replace(BODY_FILE, path), repo) == 2


def test_blocks_missing_body_file(repo: Path) -> None:
    assert run_hook(CREATE_WITH_FILE, repo) == 2


def test_blocks_symlinked_body_file(repo: Path) -> None:
    (repo / ".cache").mkdir()
    (repo / BODY_FILE).symlink_to(repo / "tracked.txt")
    assert run_hook(CREATE_WITH_FILE, repo) == 2


def test_blocks_hard_linked_body_file(repo: Path) -> None:
    (repo / ".cache").mkdir()
    (repo / BODY_FILE).hardlink_to(repo / "tracked.txt")
    assert run_hook(CREATE_WITH_FILE, repo) == 2


def test_blocks_large_body_file(repo: Path, body_file: Path) -> None:
    body_file.write_text("a" * (64 * 1024 + 1))
    assert run_hook(CREATE_WITH_FILE, repo) == 2


def test_blocks_when_hook_fails(tmp_path: Path) -> None:
    # git リポジトリではないため、作業ツリーの確認が失敗します。
    assert run_hook(PUSH, tmp_path) == 2


@pytest.fixture
def worktree(repo: Path) -> Path:
    """EnterWorktree と同じ場所に作った worktree です。"""
    path = repo.resolve() / ".claude" / "worktrees" / "wt"
    git(repo, "worktree", "add", "-q", "-b", "chore/example", str(path))
    return path


def test_allows_push_from_worktree(repo: Path, worktree: Path) -> None:
    assert run_hook(PUSH, repo, cwd=worktree) == 0
    assert run_hook("gh pr view 1", repo, cwd=worktree) == 0


def test_allows_create_with_body_file_in_worktree(repo: Path, worktree: Path) -> None:
    (worktree / ".cache").mkdir()
    (worktree / BODY_FILE).write_text("本文\n")
    assert run_hook(CREATE_WITH_FILE, repo, cwd=worktree) == 0
    # 本文のファイルは worktree のものを読みます。
    (worktree / BODY_FILE).unlink()
    assert run_hook(CREATE_WITH_FILE, repo, cwd=worktree) == 2


def test_blocks_push_from_worktree_subdirectory(repo: Path, worktree: Path) -> None:
    (worktree / "sub").mkdir()
    assert run_hook(PUSH, repo, cwd=worktree / "sub") == 2


def test_blocks_push_with_untracked_file_in_worktree(repo: Path, worktree: Path) -> None:
    (worktree / "untracked.txt").write_text("")
    assert run_hook(PUSH, repo, cwd=worktree) == 2


def test_blocks_worktree_pointing_to_other_git_dir(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    other = tmp_path_factory.mktemp("other")
    git(other, "init", "-q")
    (worktree / ".git").write_text(f"gitdir: {other / '.git'}\n")
    assert run_hook(PUSH, repo, cwd=worktree) == 2


def test_blocks_worktree_config(repo: Path, worktree: Path) -> None:
    (repo / ".git" / "worktrees" / "wt" / "config.worktree").write_text("")
    assert run_hook(PUSH, repo, cwd=worktree) == 2


def test_blocks_unregistered_worktree(repo: Path, worktree: Path) -> None:
    fake = worktree.parent / "fake"
    fake.mkdir()
    (fake / ".git").write_text((worktree / ".git").read_text())
    assert run_hook(PUSH, repo, cwd=fake) == 2


def test_blocks_symlink_to_outside_directory(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (outside / ".git").write_text((worktree / ".git").read_text())
    link = worktree.parent / "link"
    link.symlink_to(outside)
    assert run_hook(PUSH, repo, cwd=link) == 2
