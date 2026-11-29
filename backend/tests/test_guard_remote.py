"""Claude Code のフック .claude/hooks/guard_remote.py のテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[2] / ".claude" / "hooks" / "guard_remote.py"
PUSH = "git push -u origin chore/example"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # noqa: S603, S607
    return tmp_path


def run_hook(command: str, root: Path) -> int:
    return subprocess.run(  # noqa: S603 (テスト内の固定のスクリプトを実行する)
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps({"tool_input": {"command": command}}),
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
        "FOO=1 git push -u origin chore/a",
        "timeout 10 git push -u origin chore/a",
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


def test_blocks_push_with_untracked_file(repo: Path) -> None:
    (repo / "lefthook-local.yml").write_text("")
    assert run_hook(PUSH, repo) == 2
