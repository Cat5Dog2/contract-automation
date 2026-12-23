"""データアクセス。"""

import sqlite3
from contextlib import closing, contextmanager

from .seed import CONTRACTS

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


@contextmanager
def _transaction(path):
    """書き込みロックを取ってから処理する。途中で失敗した場合は、すべて取り消す。"""
    # isolation_level=None で自動の BEGIN を止め、BEGIN IMMEDIATE を自分で実行する
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection


def init_db(path):
    """テーブルがなければ作成し、契約が1件もなければシードデータを投入する。"""
    with _transaction(path) as connection:
        connection.execute(_CREATE_TABLE)
        count = connection.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
        if count == 0:
            connection.executemany(_INSERT, CONTRACTS)


def reset_db(path):
    """すべての契約を削除し、シードデータに戻す。"""
    with _transaction(path) as connection:
        connection.execute("DELETE FROM contracts")
        connection.executemany(_INSERT, CONTRACTS)
