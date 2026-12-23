"""テストの補助関数。"""

import sqlite3
from contextlib import closing, contextmanager

from bs4 import BeautifulSoup


def parse_html(response):
    return BeautifulSoup(response.get_data(as_text=True), "html.parser")


def shown_contract(page):
    """詳細画面と確認画面に表示された項目を {項目名: 値} に変換する。"""
    labels = [element.get_text() for element in page.find_all("dt")]
    values = [element.get_text() for element in page.find_all("dd")]
    return dict(zip(labels, values, strict=True))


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


def valid_input(**values):
    """登録の入力画面に入力する、正しい値を返す。指定した項目だけを差し替える。"""
    return {
        "number": "C-2099-001",
        "name": "テスト用の契約",
        "customer": "テスト用のお客様",
        "service": "保守",
        "start_date": "2027-01-31",
        "end_date": "2027-12-31",
        "amount": "1200000",
        "owner": "テスト担当",
        "note": "テスト用の備考",
        **values,
    }


def add_contract(app, **values):
    """契約を1件、データベースに直接追加する。指定しない項目には既定の値を使う。"""
    contract = {
        "number": "C-2099-001",
        "name": "テスト用の契約",
        "customer": "テスト用のお客様",
        "service": "保守",
        "start_date": "2027-01-31",
        "end_date": "2027-12-31",
        "amount": 1200000,
        "owner": "テスト担当",
        "status": "下書き",
        "note": "",
        **values,
    }
    with open_db(app) as connection:
        connection.execute(
            "INSERT INTO contracts VALUES (:number, :name, :customer, :service, :start_date,"
            " :end_date, :amount, :owner, :status, :note)",
            contract,
        )
    return contract
