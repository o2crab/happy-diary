"""テスト全体の設定。"""

import os

import pytest


@pytest.fixture(autouse=True)
def isolate_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """git の環境変数を消し、テスト内の git が一時ディレクトリだけを操作するようにします。

    worktree で git の pre-push フックからテストを実行すると、git が GIT_DIR に
    worktree の管理ディレクトリの絶対パスを入れます。残すと、テスト内の git init や
    git commit が、本物のリポジトリの設定やブランチを書き換えます。
    """
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
