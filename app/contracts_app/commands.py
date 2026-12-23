"""CLIコマンド。"""

from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext

from .db import reset_db
from .seed import CONTRACTS

_STATUSES = ("下書き", "確認中", "確定")
_SERVICES = ("導入支援", "保守", "研修")


@click.command("reset-db")
@with_appcontext
def reset_db_command():
    """データを初期状態（シードデータ30件）に戻す。"""
    reset_db(current_app.config["DATABASE"])
    click.echo(f"データを初期状態に戻しました（{len(CONTRACTS)}件）")


@click.command("write-answers")
@with_appcontext
def write_answers_command():
    """シードデータを集計し、正解データを出力する。"""
    path = Path(current_app.config["ANSWERS_PATH"])
    # 改行コードを固定し、どのOSで実行しても同じ内容にする
    path.write_text(_build_answers(), encoding="utf-8", newline="\n")
    click.echo(f"正解データを出力しました：{path}")


def _build_answers():
    lines = [
        "# 正解データ",
        "",
        "`flask write-answers` が、シードデータから生成したファイル。手作業で編集しない。",
        "②でAIに集計させる際は、このファイルをAIに参照させない。",
        "",
        "## 全体",
        "",
        *_table("区分", [("全体", CONTRACTS)]),
        "",
        "## 状態別",
        "",
        *_table("状態", _group_by("status", _STATUSES)),
        "",
        "## サービス種類別",
        "",
        *_table("サービス種類", _group_by("service", _SERVICES)),
    ]
    return "\n".join(lines) + "\n"


def _group_by(column, values):
    return [(value, [c for c in CONTRACTS if c[column] == value]) for value in values]


def _table(heading, groups):
    lines = [f"| {heading} | 件数 | 契約金額の合計 |", "|---|---:|---:|"]
    for label, contracts in groups:
        total = sum(contract["amount"] for contract in contracts)
        lines.append(f"| {label} | {len(contracts)} | {total:,}円 |")
    return lines
