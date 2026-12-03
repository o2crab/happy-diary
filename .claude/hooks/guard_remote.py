"""git push と gh は、許可した形だけを通します(PreToolUse: Bash|Monitor)。

この 2 つは sandbox の外で実行できるため、拒否する書き方を列挙せず、
それらしいコマンドは許可する形に当てはまらなければ終了コード 2 で止めます。
"""

import json
import os
import re
import shlex
import stat
import subprocess
import sys

# -I では自分のディレクトリが import の対象にならないため、明示して足します。
# このディレクトリは sandbox から書き換えられません。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worktree

BRANCH = re.compile(r"(feat|fix|chore|docs)/[A-Za-z0-9][A-Za-z0-9._/-]*")
# PR 番号かブランチ名。URL を許すと別のリポジトリを指定できます。
TARGET = re.compile(rf"[0-9]+|main|{BRANCH.pattern}")

# (値を取るフラグ, 値を取らないフラグ)。ファイルを読み書きするフラグ(BODY_FILE を除く)、
# --repo、--web、--jq(環境変数を読める)は入れません。
GH_FLAGS = {
    ("pr", "create"): (
        {"--head", "--base", "--title", "--body", "--body-file"},
        {"--draft"},
    ),
    ("pr", "view"): ({"--json"}, {"--comments"}),
    ("pr", "list"): (
        {"--json", "--state", "--limit", "--head", "--base", "--author"},
        set(),
    ),
    ("pr", "diff"): (set(), {"--name-only", "--patch"}),
    ("pr", "checks"): ({"--json"}, {"--watch", "--required"}),
    ("run", "list"): (
        {"--json", "--limit", "--branch", "--workflow", "--status"},
        set(),
    ),
    ("run", "view"): (
        {"--json", "--job"},
        {"--log", "--log-failed", "--exit-status", "--verbose"},
    ),
}

# 複数行の本文を 1 行のコマンドで渡すための、唯一読めるファイルです。
# 改行を含むコマンドは sandbox の外で実行されないため、本文はここに書きます。
BODY_FILE = ".cache/pr-body.md"
BODY_MAX_BYTES = 64 * 1024

# それらしい語があっても通すコマンド。どれも sandbox の中で動きます。
LOCAL_GIT = {"add", "commit", "diff", "grep", "log", "show", "status"}
SEARCH = {"grep", "rg"}


def mentions_remote(command):
    """git push か gh を実行し得る語があるかを、引用符などを除いて調べます。

    書き方を解析して見落とさないよう、広めに拾います。
    """
    text = re.sub(r"\\\n|[\\'\"$`(){},]", "", command)

    def has(word):
        return re.search(rf"(?<![\w.-]){word}(?![\w.-])", text) is not None

    return has("gh") or (has("git") and has("push"))


def shell_syntax(command):
    """シェルが展開や分割をする文字があれば返します。"""
    quote = ""
    for char in command:
        if quote == "'":
            if char == "'":
                quote = ""
        elif quote == '"':
            if char == '"':
                quote = ""
            elif char in "$`\\":
                return char
        elif char in "'\"":
            quote = char
        elif char in ";&|<>()$`\\\n{}*?[]#":
            return char
    return quote


def git_lines(root, *args):
    result = subprocess.run(  # noqa: S603 (引数はこのファイルの固定値)
        ["git", *args],  # noqa: S607 (PATH の git)
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.splitlines()


def check_tree(root):
    """pre-push は作業ツリーを sandbox の外で実行するため、差分を残させません。"""
    extra = [name for name in os.listdir(root) if "lefthook" in name and name != "lefthook.yml"]
    if extra:
        return f"lefthook の追加の設定があります: {', '.join(extra)}"
    # .git/info/exclude や index のフラグで隠したファイルも見つけます。
    flagged = [
        line for line in git_lines(root, "ls-files", "-v") if line[0] == "S" or line[0].islower()
    ]
    dirty = (
        git_lines(root, "status", "--porcelain", "--untracked-files=no")
        + git_lines(root, "ls-files", "--others", "--exclude-per-directory=.gitignore")
        + flagged
    )
    if dirty:
        return f"未コミット、未追跡、変更を隠したファイルがあります: {', '.join(dirty[:5])}"
    return None


def check_push(words, root):
    if len(words) != 5 or words[:4] != ["git", "push", "-u", "origin"]:
        return "push は git push -u origin <branch> の形だけを使えます。"
    if not BRANCH.fullmatch(words[4]):
        return "push できるのは feat/、fix/、chore/、docs/ のブランチだけです。"
    return check_tree(root)


def check_body_file(path, root):
    """本文のファイルが、別のファイルを指していないかを調べます。"""
    if path != BODY_FILE:
        return f"--body-file には {BODY_FILE} だけを指定できます。"
    try:
        info = os.lstat(os.path.join(root, path))
    except FileNotFoundError:
        return f"{BODY_FILE} がありません。"
    # シンボリックリンクやハードリンクで、.env などを読ませないようにします。
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return f"{BODY_FILE} は、リンクではない通常のファイルにしてください。"
    if info.st_size > BODY_MAX_BYTES:
        return f"{BODY_FILE} が大きすぎます。"
    return None


def check_gh(words, root):
    key = tuple(words[1:3])
    if words[0] != "gh" or key not in GH_FLAGS:
        allowed = "、".join(f"gh {group} {name}" for group, name in GH_FLAGS)
        return f"使える gh コマンドは {allowed} だけです。"
    valued, boolean = GH_FLAGS[key]
    seen = {}
    args = iter(words[3:])
    for arg in args:
        flag, equals, value = arg.partition("=")
        if flag in valued:
            seen[flag] = value if equals else next(args, "")
        elif flag in boolean and not equals:
            continue
        elif key == ("pr", "create") or not TARGET.fullmatch(arg):
            return f"使えない引数です: {arg}"
    if key == ("pr", "create"):
        # --head がないと、gh が未 push のブランチを push することがあります。
        if not BRANCH.fullmatch(seen.get("--head", "")):
            return "gh pr create には --head <branch> を指定してください。"
        if seen.get("--base", "main") != "main":
            return "--base は main だけを指定できます。"
        if "--body-file" in seen:
            return check_body_file(seen["--body-file"], root)
    return None


def check(command, cwd, root):
    """止める理由を返します。通す場合は None です。"""
    if not mentions_remote(command):
        return None
    if shell_syntax(command):
        return (
            "git push と gh は単独で実行してください。連結、パイプ、リダイレクト、"
            "変数や置換は使えません(本文は引用符で囲んで直接書きます)。"
            "これらの語を含むほかのコマンドも同じです。"
        )
    words = shlex.split(command)
    if words[0] in SEARCH or (words[0] == "git" and words[1:2] and words[1] in LOCAL_GIT):
        return None
    # 別の場所にあるリポジトリの設定やフックを、sandbox の外で使わせません。
    # worktree(.claude/worktrees/<名前>)は、元のリポジトリの .git を使うと確かめてから許します。
    found, reason = worktree.root(cwd, root)
    if reason:
        return reason
    if os.path.realpath(cwd) != found:
        return "git push と gh はプロジェクトか worktree の直下で実行してください。"
    root = found
    if words[0] == "git":
        return check_push(words, root)
    return check_gh(words, root)


def main():
    # どんな失敗でも終了コード 2 にして、コマンドを通さないようにします。
    try:
        data = json.load(sys.stdin)
        command = data.get("tool_input", {}).get("command", "")
        reason = check(command, data["cwd"], os.environ["CLAUDE_PROJECT_DIR"])
    except Exception as error:
        reason = f"フックが失敗しました: {error!r}"
    if reason is None:
        return 0
    print(f"コマンドを止めました: {reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
