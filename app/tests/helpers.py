"""テストの補助関数。"""

import sqlite3
from contextlib import closing, contextmanager

from bs4 import BeautifulSoup


def parse_html(response):
    return BeautifulSoup(response.get_data(as_text=True), "html.parser")


@contextmanager
def open_db(app):
    """事前準備と結果の確認のため、テスト用のデータベースを直接開く。"""
    with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
        with connection:
            yield connection


def read_contracts(app):
    """全契約を、契約番号の昇順で辞書のリストにして返す。"""
    with open_db(app) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("SELECT * FROM contracts ORDER BY number").fetchall()
    return [dict(row) for row in rows]
