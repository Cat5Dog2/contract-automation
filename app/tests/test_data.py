"""データの準備と、CLIコマンドのテスト。"""

import re
from collections import Counter
from pathlib import Path

from contracts_app import create_app
from contracts_app.rules import validate
from contracts_app.seed import CONTRACTS
from helpers import open_db, read_contracts

# compose.yaml で、リポジトリの data/ を /data にマウントしている
REPOSITORY_ANSWERS_PATH = Path("/data/answers.md")


def change_contracts(app):
    """契約を1件ずつ追加・変更・削除する。"""
    with open_db(app) as connection:
        connection.execute("DELETE FROM contracts WHERE number = (SELECT MAX(number) FROM contracts)")
        connection.execute(
            "UPDATE contracts SET name = '変更後の契約名', amount = amount + 1"
            " WHERE number = (SELECT MIN(number) FROM contracts)"
        )
        connection.execute(
            "INSERT INTO contracts VALUES ('C-2099-001', '追加した契約', 'テスト用のお客様', '保守',"
            " '2027-01-31', '2027-01-31', 1200000, 'テスト担当', '下書き', '')"
        )


def run_command(runner, name):
    result = runner.invoke(args=[name])
    assert result.exit_code == 0, result.output


def parse_answers(text):
    """正解データの表を {区分: (件数, 金額の合計)} に変換する。"""
    rows = re.findall(r"^\| (\S+) \| (\d+) \| ([\d,]+)円 \|$", text, re.MULTILINE)
    assert len(rows) == 7  # 全体1行、状態別3行、サービス種類別3行
    return {label: (int(count), int(total.replace(",", ""))) for label, count, total in rows}


def aggregate_contracts(app):
    """正解データと照合するため、データベースから別途集計する。"""
    with open_db(app) as connection:
        rows = connection.execute(
            "SELECT '全体', COUNT(*), SUM(amount) FROM contracts"
            " UNION ALL SELECT status, COUNT(*), SUM(amount) FROM contracts GROUP BY status"
            " UNION ALL SELECT service, COUNT(*), SUM(amount) FROM contracts GROUP BY service"
        ).fetchall()
    return {label: (count, total) for label, count, total in rows}


# I-02
def test_first_start_inserts_seed_data(tmp_path):
    database = tmp_path / "new.db"
    assert not database.exists()

    app = create_app({"TESTING": True, "DATABASE": str(database)})

    contracts = read_contracts(app)
    assert len(contracts) == 30
    assert contracts == sorted(CONTRACTS, key=lambda contract: contract["number"])


# I-03
def test_restart_keeps_changes(app):
    initial = read_contracts(app)
    change_contracts(app)
    changed = read_contracts(app)
    assert changed != initial

    restarted = create_app({"TESTING": True, "DATABASE": app.config["DATABASE"]})

    assert read_contracts(restarted) == changed


# I-04
def test_seed_data_counts_match_requirements(app):
    contracts = read_contracts(app)

    assert Counter(contract["status"] for contract in contracts) == {
        "下書き": 12, "確認中": 10, "確定": 8,
    }
    assert Counter(contract["service"] for contract in contracts) == {
        "導入支援": 9, "保守": 14, "研修": 7,
    }


# I-05
def test_seed_data_has_eight_customers_with_two_or_more_contracts(app):
    customers = Counter(contract["customer"] for contract in read_contracts(app))

    assert len(customers) == 8
    assert min(customers.values()) >= 2


# I-06
def test_reset_db_restores_seed_data(app, runner):
    initial = read_contracts(app)
    change_contracts(app)
    assert read_contracts(app) != initial

    run_command(runner, "reset-db")
    assert read_contracts(app) == initial

    run_command(runner, "reset-db")
    assert read_contracts(app) == initial


# I-07
def test_write_answers_aggregates_seed_data(app, runner):
    answers_path = Path(app.config["ANSWERS_PATH"])

    run_command(runner, "write-answers")
    initial_answers = answers_path.read_text(encoding="utf-8")
    assert parse_answers(initial_answers) == aggregate_contracts(app)
    assert initial_answers == REPOSITORY_ANSWERS_PATH.read_text(encoding="utf-8")

    # 現在のデータではなく、シードデータから集計していることを確認する
    answers_path.unlink()
    change_contracts(app)
    run_command(runner, "write-answers")
    assert answers_path.read_text(encoding="utf-8") == initial_answers


# I-20
def test_seed_data_passes_validation():
    for seed in CONTRACTS:
        contract, errors = validate({**seed, "amount": str(seed["amount"])})

        assert errors == {}
        # 状態は登録時に入力しないため、検証の対象に含まれない
        assert {**contract, "status": seed["status"]} == seed
