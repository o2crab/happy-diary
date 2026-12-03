"""Claude Code の worktree を、フックの基準のディレクトリとして扱います。

フックは $CLAUDE_PROJECT_DIR(元のリポジトリ)から読まれ、sandbox の外で動きます。
EnterWorktree は worktree を .claude/worktrees/<名前> に作ります。その中は sandbox から
書き換えられるため、git が元のリポジトリの .git だけを使うと確かめてから基準にします。
確かめる .git ファイル、commondir、worktree ごとの設定ファイルは sandbox から
書き換えられないため、確かめた後に差し替えられることはありません。
Edit と Write のツールによる書き換えは、settings.json の ask ルールで確認します。

コマンドとしては、渡したパスの基準のディレクトリを出力します。
確かめられない worktree の中なら、理由を stderr に出して終了コード 1 で終わります。
"""

import os
import stat
import subprocess
import sys

WORKTREES = os.path.join(".claude", "worktrees")
# 見つかれば git が読む、worktree ごとの設定ファイルです。
ADMIN_CONFIGS = ("config", "config.worktree")


def git(project, *args, check=True):
    """元のリポジトリで git を実行し、出力の行を返します。"""
    return subprocess.run(  # noqa: S603 (引数はこのファイルの固定値)
        ["git", *args],  # noqa: S607 (PATH の git)
        cwd=project,
        capture_output=True,
        text=True,
        check=check,
    ).stdout.splitlines()


def candidate(path, project):
    """path を含む .claude/worktrees/<名前> を返します。含まなければ None です。"""
    parent = os.path.join(os.path.realpath(project), WORKTREES)
    rel = os.path.relpath(os.path.realpath(path), parent)
    name = rel.split(os.sep)[0]
    if rel == os.curdir or name in ("", os.curdir, os.pardir):
        return None
    return os.path.join(parent, name)


def read_regular(path):
    """リンクではない通常のファイルの中身を返します。"""
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"通常のファイルではありません: {path}")
    with open(path, encoding="utf-8") as file:
        return file.read().strip()


def check(worktree, project):
    """worktree が使ってよいものなら None、そうでなければ理由を返します。"""
    project = os.path.realpath(project)
    name = os.path.basename(worktree)
    # 途中にシンボリックリンクがあると、別の場所を指せます。
    if os.path.realpath(worktree) != os.path.join(project, WORKTREES, name):
        return "worktree のパスにシンボリックリンクがあります。"
    common = os.path.join(project, ".git")
    admin = os.path.join(common, "worktrees", name)
    try:
        # .git ファイルは sandbox から書き換えられるため、別の git ディレクトリ
        # (フックや認証の設定を含む)を指していないかを確かめます。
        if read_regular(os.path.join(worktree, ".git")) != f"gitdir: {admin}":
            return "worktree の .git が、元のリポジトリの管理ディレクトリを指していません。"
        commondir = read_regular(os.path.join(admin, "commondir"))
        if os.path.realpath(os.path.join(admin, commondir)) != common:
            return "worktree の commondir が、元のリポジトリの .git を指していません。"
    except (OSError, ValueError) as error:
        return f"worktree を確かめられません: {error}"
    if os.path.realpath(admin) != admin:
        return "worktree の管理ディレクトリにシンボリックリンクがあります。"
    if any(os.path.lexists(os.path.join(admin, config)) for config in ADMIN_CONFIGS):
        return "worktree ごとの git の設定ファイルがあります。"
    # この設定があると、git は worktree ごとの設定ファイルを読みます。
    if git(project, "config", "--bool", "extensions.worktreeConfig", check=False) == ["true"]:
        return "worktree ごとの git の設定が有効になっています。"
    if f"worktree {worktree}" not in git(project, "worktree", "list", "--porcelain"):
        return "git に登録された worktree ではありません。"
    return None


def root(path, project):
    """path の基準のディレクトリと、使えない場合の理由を返します。

    worktree の外なら project、確かめた worktree の中ならその worktree です。
    """
    worktree = candidate(path, project)
    if worktree is None:
        return os.path.realpath(project), None
    reason = check(worktree, project)
    return (None, reason) if reason else (worktree, None)


def main():
    try:
        found, reason = root(sys.argv[1], os.environ["CLAUDE_PROJECT_DIR"])
    except Exception as error:
        found, reason = None, f"確かめられません: {error!r}"
    if found is None:
        print(reason, file=sys.stderr)
        return 1
    print(found)
    return 0


if __name__ == "__main__":
    sys.exit(main())
