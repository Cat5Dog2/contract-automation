"""データアクセス。"""

import math
import sqlite3
from contextlib import closing, contextmanager
from typing import NamedTuple

from .seed import CONTRACTS

PAGE_SIZE = 10

# 入力の検証漏れに備え、データベース側でも制約を設ける（設計 3）。
# STRICT は、金額に小数や文字列が入るのを防ぐために付ける。
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS contracts (
    number     TEXT    NOT NULL PRIMARY KEY,
    name       TEXT    NOT NULL CHECK (name <> ''),
    customer   TEXT    NOT NULL CHECK (customer <> ''),
    service    TEXT    NOT NULL CHECK (service IN ('導入支援', '保守', '研修')),
    start_date TEXT    NOT NULL CHECK (start_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    end_date   TEXT    NOT NULL CHECK (end_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    amount     INTEGER NOT NULL CHECK (amount BETWEEN 1 AND 999999999999),
    owner      TEXT    NOT NULL CHECK (owner <> ''),
    status     TEXT    NOT NULL CHECK (status IN ('下書き', '確認中', '確定')),
    note       TEXT    NOT NULL,
    CHECK (end_date >= start_date)
) STRICT
"""

_INSERT = """
INSERT INTO contracts
    (number, name, customer, service, start_date, end_date, amount, owner, status, note)
VALUES
    (:number, :name, :customer, :service, :start_date, :end_date, :amount, :owner, :status, :note)
"""

# 契約番号は登録後に変更できないため、更新する項目に含めない
_UPDATE = """
UPDATE contracts SET
    name = :name, customer = :customer, service = :service, start_date = :start_date,
    end_date = :end_date, amount = :amount, owner = :owner, status = :status, note = :note
WHERE number = :number
"""

# 部分一致に LIKE を使うと、入力した % や _ が「任意の文字」として扱われるため、instr を使う
_SEARCH_CONDITION = """
    (:number = '' OR instr(number, :number) > 0)
    AND (:customer = '' OR instr(customer, :customer) > 0)
    AND (:status = '' OR status = :status)
"""


class SearchResult(NamedTuple):
    """検索結果の1ページ分。"""

    contracts: list
    total: int
    page: int
    last_page: int


def _connect(path):
    # isolation_level=None で自動の BEGIN を止める。更新時は transaction で BEGIN IMMEDIATE を実行する
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def transaction(path):
    """書き込みロックを取ってから処理する。途中で失敗した場合は、すべて取り消す。"""
    with closing(_connect(path)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection


def init_db(path):
    """テーブルがなければ作成し、契約が1件もなければシードデータを投入する。"""
    with transaction(path) as connection:
        connection.execute(_CREATE_TABLE)
        count = connection.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
        if count == 0:
            connection.executemany(_INSERT, CONTRACTS)


def reset_db(path):
    """すべての契約を削除し、シードデータに戻す。"""
    with transaction(path) as connection:
        connection.execute("DELETE FROM contracts")
        connection.executemany(_INSERT, CONTRACTS)


def search_contracts(path, *, number="", customer="", status="", page=1):
    """すべての条件に一致する契約を、契約番号の昇順で1ページ分取得する。

    空の条件は無視する。範囲外のページは、1ページ目または最終ページに読み替える。
    """
    conditions = {"number": number, "customer": customer, "status": status}
    with closing(_connect(path)) as connection:
        total = connection.execute(
            f"SELECT COUNT(*) FROM contracts WHERE {_SEARCH_CONDITION}", conditions
        ).fetchone()[0]
        last_page = max(math.ceil(total / PAGE_SIZE), 1)
        page = min(max(page, 1), last_page)
        contracts = connection.execute(
            f"SELECT * FROM contracts WHERE {_SEARCH_CONDITION}"
            " ORDER BY number LIMIT :limit OFFSET :offset",
            {**conditions, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE},
        ).fetchall()
    return SearchResult(contracts, total, page, last_page)


def get_contract(path, number):
    """契約を1件取得する。存在しない場合は None を返す。"""
    with closing(_connect(path)) as connection:
        return find_contract(connection, number)


def find_contract(connection, number):
    """開いている接続で契約を1件取得する。transaction の中で、保存の直前に確かめる場合に使う。"""
    return connection.execute("SELECT * FROM contracts WHERE number = ?", (number,)).fetchone()


def insert_contract(connection, contract):
    """契約を1件追加する。同じ契約番号がある場合は、追加せずに False を返す。"""
    try:
        connection.execute(_INSERT, contract)
    except sqlite3.IntegrityError as error:
        # 契約番号の重複以外の制約違反は、入力の検証漏れなので隠さない
        if error.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
            raise
        return False
    return True


def update_contract(connection, contract):
    """契約番号が一致する契約を、指定した内容に更新する。"""
    connection.execute(_UPDATE, contract)


def delete_contract(connection, number):
    """契約番号が一致する契約を削除する。"""
    connection.execute("DELETE FROM contracts WHERE number = ?", (number,))
