"""テストの補助関数。"""

import sqlite3
from contextlib import closing, contextmanager

from bs4 import BeautifulSoup

from contracts_app.routes import sign_confirmation

# add_contract で契約番号を指定しない場合の契約
NUMBER = "C-2099-001"
DETAIL_URL = f"/contracts/{NUMBER}"

CHANGED_MESSAGE = "契約の内容が変わっています。詳細画面で今の内容を確認してください"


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
        "number": NUMBER,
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


def change_directly(app, **values):
    """確認画面の表示後の変更を再現するため、データベースを直接更新する。"""
    with open_db(app) as connection:
        for field, value in values.items():
            connection.execute(
                f"UPDATE contracts SET {field} = ? WHERE number = ?", (value, NUMBER)
            )


def delete_directly(app):
    with open_db(app) as connection:
        connection.execute("DELETE FROM contracts WHERE number = ?", (NUMBER,))


def find_confirmed(page):
    return page.find("input", attrs={"name": "confirmed"})["value"]


def press(client, page, text, **extra):
    """確認画面のボタンを押す。extra は、画面にはない値を一緒に送信する場合に指定する。"""
    button = page.find("button", string=text)
    form = button.find_parent("form")
    # ブラウザは、ボタンの formmethod、フォームの method の順に送信方法を決め、どちらもなければGETで送信する
    assert button.get("formmethod", form.get("method", "get")).lower() == "post"
    values = {field["name"]: field["value"] for field in form.find_all("input")}
    return client.post(button.get("formaction", form["action"]), data={**values, **extra})


def sign(app, operation, contract, original=None):
    """画面操作では作れない署名付きデータを作る。"""
    with app.app_context():
        return sign_confirmation(operation, contract, original)


def tamper(confirmed, other):
    """confirmed の署名はそのままで、内容だけを other のものに差し替える。"""
    return ".".join([other.rsplit(".", 2)[0], *confirmed.rsplit(".", 2)[1:]])


def assert_restart_required(response):
    assert response.status_code == 400
    page = parse_html(response)
    assert page.find(role="alert").get_text(strip=True) == "もう一度、最初からやり直してください"
    # 内容を信頼できないため、入力内容を表示しない
    assert page.find("form") is None


def assert_rejected(response, reason=None):
    """409で、理由が表示されることを確認する。"""
    assert response.status_code == 409
    page = parse_html(response)
    shown_reason = page.find(role="alert").get_text(strip=True)
    assert shown_reason
    if reason is not None:
        assert shown_reason == reason
    assert page.find("a", string=f"{NUMBER} の詳細")["href"] == DETAIL_URL
    assert page.find("form") is None
    assert page.find(role="status") is None


def assert_missing(response):
    assert response.status_code == 404
    assert parse_html(response).find(role="alert").get_text(strip=True) == (
        "この契約は見つかりません。すでに削除されているかもしれません"
    )


def find_fields(page):
    """入力画面の入力欄を {項目: 要素} で返す。"""
    fields = page.find("form", method="post").find_all(["input", "select", "textarea"])
    return {field["name"]: field for field in fields}


def find_field(page, name):
    return find_fields(page)[name]


def shown_input(page):
    """入力画面の各欄に入っている値を、ブラウザと同じ解釈で取り出す。"""
    values = {}
    for name, field in find_fields(page).items():
        if field.name == "select":
            # ブラウザは、選択の指定がない場合に先頭の選択肢を選ぶ
            selected = field.select_one("option[selected]") or field.option
            values[name] = selected["value"]
        elif field.name == "textarea":
            # ブラウザは、開始タグの直後の改行を1つだけ無視する
            values[name] = field.get_text().removeprefix("\n")
        else:
            values[name] = field["value"]
    return values


def find_field_errors(page):
    """aria-describedby で入力欄に関連付いたエラーを {項目: 理由} で返す。"""
    errors = {}
    for name, field in find_fields(page).items():
        for element_id in field.get("aria-describedby", "").split():
            element = page.find(id=element_id)
            assert element is not None
            if "error" in element.get("class", []):
                errors[name] = element.get_text(strip=True)
    return errors


def shown_messages(client, url):
    """画面を開き、表示された完了メッセージを返す。"""
    page = parse_html(client.get(url))
    return [element.get_text(strip=True) for element in page.find_all(role="status")]
