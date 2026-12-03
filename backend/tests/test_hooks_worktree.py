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
    assert "指していません" in result.stderr


def test_root_fails_for_changed_commondir(repo: Path, worktree: Path, tmp_path: Path) -> None:
    (repo / ".git" / "worktrees" / "wt" / "commondir").write_text(str(tmp_path / "other"))
    assert resolve(worktree, repo).returncode == 1


def test_root_fails_for_symlinked_git_file(repo: Path, worktree: Path, tmp_path: Path) -> None:
    copy = tmp_path / "gitfile"
    copy.write_text((worktree / ".git").read_text())
    (worktree / ".git").unlink()
    (worktree / ".git").symlink_to(copy)
    assert resolve(worktree, repo).returncode == 1


def test_root_fails_when_worktree_config_is_enabled(repo: Path, worktree: Path) -> None:
    git(repo, "config", "extensions.worktreeConfig", "true")
    assert resolve(worktree, repo).returncode == 1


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


def run_with_fake_mise(
    hook: str, data: dict[str, object], repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[str, int]:
    """フックを、実行した場所と引数を記録する偽の mise で実行し、記録と終了コードを返します。"""
    bin_dir = tmp_path_factory.mktemp("bin")
    log = bin_dir / "log"
    fake = bin_dir / "mise"
    fake.write_text(f'#!/bin/sh\necho "$PWD $@" >> "{log}"\n')
    fake.chmod(0o755)
    result = subprocess.run(  # noqa: S603 (テスト内の固定のスクリプトを実行する)
        ["bash", str(HOOKS / hook)],  # noqa: S607 (PATH の bash)
        input=json.dumps(data),
        env={
            **os.environ,
            "CLAUDE_PROJECT_DIR": str(repo),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return (log.read_text() if log.exists() else ""), result.returncode


def run_trust(data: dict[str, object], repo: Path, tmp_path_factory: pytest.TempPathFactory) -> str:
    return run_with_fake_mise("trust_worktree.sh", data, repo, tmp_path_factory)[0]


def test_verify_checks_the_worktree(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    def verify(cwd: Path) -> tuple[str, int]:
        return run_with_fake_mise("verify.sh", {"cwd": str(cwd)}, repo, tmp_path_factory)

    # worktree に変更がなければ検査しません(元のリポジトリの .claude/worktrees は無視されます)。
    (repo / ".gitignore").write_text(".claude/worktrees/\n")
    assert verify(worktree) == ("", 0)
    (worktree / "tracked.txt").write_text("b")
    assert verify(worktree) == (f"{worktree} run check\n{worktree} run test\n", 0)
    # 元のリポジトリの直下では、元のリポジトリを検査します。
    assert verify(repo) == (f"{repo} run check\n{repo} run test\n", 0)
    # 確かめられない worktree では検査せず、終了コード 2 で Claude に伝えます。
    (worktree / ".git").write_text("gitdir: /tmp/elsewhere\n")
    assert verify(worktree) == ("", 2)


def test_format_stops_for_unverified_worktree(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    (worktree / ".git").write_text("gitdir: /tmp/elsewhere\n")
    data: dict[str, object] = {"tool_input": {"file_path": str(worktree / "tracked.txt")}}
    assert run_with_fake_mise("format.sh", data, repo, tmp_path_factory) == ("", 2)


@pytest.mark.parametrize(
    "data",
    [
        {"tool_input": {"name": "wt"}},
        {"tool_input": {"path": "{wt}"}},
        {"tool_input": {}, "cwd": "{wt}"},
        {"tool_input": {"name": "missing"}, "cwd": "{wt}"},
    ],
)
def test_trust_worktree(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory, data: dict[str, object]
) -> None:
    (repo / "mise.toml").write_text("[tools]\n")
    (worktree / "mise.toml").write_text("[tools]\n")
    data = json.loads(json.dumps(data).replace("{wt}", str(worktree)))
    expected = f"trust --quiet {worktree / 'mise.toml'}\n"
    assert run_trust(data, repo, tmp_path_factory).split(" ", 1)[1] == expected


def test_trust_skips_project_and_unverified_worktree(
    repo: Path, worktree: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    (repo / "mise.toml").write_text("")
    (worktree / "mise.toml").write_text("")
    assert run_trust({"tool_input": {}, "cwd": str(repo)}, repo, tmp_path_factory) == ""
    # 元のリポジトリと内容が違う mise.toml は信頼しません。
    (worktree / "mise.toml").write_text("[env]\n")
    assert run_trust({"tool_input": {"name": "wt"}}, repo, tmp_path_factory) == ""
    (worktree / "mise.toml").write_text("")
    (worktree / ".git").write_text("gitdir: /tmp/elsewhere\n")
    assert run_trust({"tool_input": {"name": "wt"}}, repo, tmp_path_factory) == ""
