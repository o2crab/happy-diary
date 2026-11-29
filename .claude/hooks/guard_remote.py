"""git push と gh は、許可した形だけを通します(PreToolUse: Bash)。

この 2 つは sandbox の外で実行できるため、拒否する書き方を列挙せず、
許可する形に当てはまらないものをすべて終了コード 2 で止めます。
"""

import json
import os
import re
import shlex
import subprocess
import sys

BRANCH = re.compile(r"(feat|fix|chore|docs)/[A-Za-z0-9][A-Za-z0-9._/-]*")
# PR 番号かブランチ名。URL を許すと別のリポジトリを指定できます。
TARGET = re.compile(rf"[0-9]+|main|{BRANCH.pattern}")

# (値を取るフラグ, 値を取らないフラグ)。ファイルを読み書きするフラグ、
# --repo、--web、--jq(環境変数を読める)は入れません。
GH_FLAGS = {
    ("pr", "create"): ({"--head", "--base", "--title", "--body"}, {"--draft"}),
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

# コマンド名の前に置けるもの。読み飛ばして、実行されるコマンドを調べます。
PREFIXES = {"command", "env", "exec", "nice", "nohup", "time", "timeout", "!", "{"}


def segments(command):
    """引用符の外の区切りでコマンドを分け、単語の列にします。"""
    result, words, word, quote = [], [], "", ""
    for char in command:
        if quote:
            if char == quote:
                quote = ""
            else:
                word += char
        elif char in "'\"":
            quote = char
        elif char in " \t;&|()<>`\n":
            if word:
                words.append(word)
                word = ""
            if char not in " \t" and words:
                result.append(words)
                words = []
        else:
            word += char
    if word:
        words.append(word)
    if words:
        result.append(words)
    return result


def is_remote(words):
    """git push か gh を実行するコマンドかを調べます。"""
    while words and (
        words[0] in PREFIXES
        or re.match(r"[A-Za-z_]\w*=", words[0])
        or re.fullmatch(r"-.*|[0-9.]+[smhd]?", words[0])
    ):
        words = words[1:]
    if not words:
        return False
    name = os.path.basename(words[0])
    if name == "gh":
        return True
    if name != "git":
        return False
    args = words[1:]
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in ("-C", "-c") else args[1:]
    return args[:1] == ["push"]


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


def check_push(words, root):
    if len(words) != 5 or words[:4] != ["git", "push", "-u", "origin"]:
        return "push は git push -u origin <branch> の形だけを使えます。"
    branch = words[4]
    if not BRANCH.fullmatch(branch):
        return "push できるのは feat/、fix/、chore/、docs/ のブランチだけです。"
    # pre-push の検査は作業ツリーを sandbox の外で実行するため、差分を残させません。
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],  # noqa: S607 (PATH の git)
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    if status.stdout:
        return "未コミットや未追跡のファイルがあります。push の前に解消してください。"
    return None


def check_gh(words):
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
    return None


def check(command, root):
    """止める理由を返します。通す場合は None です。"""
    if not any(is_remote(words) for words in segments(command)):
        return None
    if shell_syntax(command):
        return (
            "git push と gh は単独で実行してください。連結、パイプ、リダイレクト、"
            "変数や置換は使えません(本文は引用符で囲んで直接書きます)。"
        )
    words = shlex.split(command)
    if words[:2] == ["git", "push"]:
        return check_push(words, root)
    return check_gh(words)


def main():
    command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    reason = check(command, os.environ["CLAUDE_PROJECT_DIR"])
    if reason is None:
        return 0
    print(f"コマンドを止めました: {reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
