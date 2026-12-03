#!/usr/bin/env bash
# EnterWorktree が作った worktree の mise.toml を、mise に信頼させます(PostToolUse: EnterWorktree)。
# mise run は worktree ごとに信頼を記録しようとし、その書き込みは sandbox の中では失敗します。
# 元のリポジトリの mise.toml と同じ内容のときだけ信頼するので、元のリポジトリを信頼しているのと同じ範囲です。
set -u

project="$(realpath "${CLAUDE_PROJECT_DIR:?}")"
input="$(cat)"
# path、name、cwd の順に候補を出します。
candidates="$(printf '%s' "$input" | python3 -I -c '
import json, os, sys
data = json.load(sys.stdin)
tool_input = data.get("tool_input") or {}
if tool_input.get("path"):
    print(tool_input["path"])
if tool_input.get("name"):
    print(os.path.join(sys.argv[1], ".claude", "worktrees", tool_input["name"]))
if data.get("cwd"):
    print(data["cwd"])
' "$project")" || exit 0

while IFS= read -r path; do
  [ -n "$path" ] || continue
  # 確かめた worktree の中なら、その worktree を返します(外なら project)。
  root="$(python3 -I "$(dirname "${BASH_SOURCE[0]}")/worktree.py" "$path")" || continue
  [ "$root" != "$project" ] && [ -f "$root/mise.toml" ] || continue
  # mise の信頼はパス単位で、後の書き換えは検査されません。そのため、人が信頼している
  # 元のリポジトリの mise.toml と同じ内容のときだけ信頼します。
  if ! cmp -s "$project/mise.toml" "$root/mise.toml"; then
    echo "worktree の mise.toml が元のリポジトリと違うため、信頼しませんでした。人が確認して mise trust を実行してください: ${root#"$project"/}/mise.toml" >&2
    exit 0
  fi
  mise trust --quiet "$root/mise.toml" >/dev/null 2>&1 \
    || echo "mise trust に失敗しました: ${root#"$project"/}" >&2
  exit 0
done <<<"$candidates"
exit 0
