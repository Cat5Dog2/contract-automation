"""登録のテスト。"""

import pytest

from contracts_app.routes import sign_confirmation
from helpers import add_contract, parse_html, read_contracts, shown_contract, valid_input

FIELDS = list(valid_input())


def open_form(client):
    response = client.get("/contracts/new")
    assert response.status_code == 200
    return parse_html(response)


def submit_form(client, values):
    """入力画面の「確認する」を押す。"""
    form = open_form(client).find("form", method="post")
    assert form.find("button").get_text(strip=True) == "確認する"
    return client.post(form["action"], data=values)


def open_confirmation(client, values):
    """正しい内容を入力し、確認画面を開く。"""
    response = submit_form(client, values)
    assert response.status_code == 200
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "登録内容の確認"
    return page


def find_confirmed(page):
    return page.find("input", attrs={"name": "confirmed"})["value"]


def press(client, page, text, **extra):
    """確認画面のボタンを押す。extra は、画面にはない値を一緒に送信する場合に指定する。"""
    button = page.find("button", string=text)
    form = button.find_parent("form")
    values = {field["name"]: field["value"] for field in form.find_all("input")}
    return client.post(button.get("formaction", form["action"]), data={**values, **extra})


def tamper(app, confirmed):
    """署名はそのままで、内容だけを別の契約に差し替える。"""
    with app.app_context():
        other = sign_confirmation("create", valid_input(name="改ざんした契約"))
    return ".".join([other.rsplit(".", 2)[0], *confirmed.rsplit(".", 2)[1:]])


def assert_restart_required(response):
    assert response.status_code == 400
    page = parse_html(response)
    assert page.find(role="alert").get_text(strip=True) == "もう一度、最初からやり直してください"
    # 内容を信頼できないため、入力内容を表示しない
    assert page.find("form") is None


def find_field(page, name):
    field = page.find(["input", "select", "textarea"], attrs={"name": name})
    assert field is not None
    return field


def shown_input(page):
    """入力画面の各欄に入っている値を、ブラウザと同じ解釈で取り出す。"""
    values = {}
    for name in FIELDS:
        field = find_field(page, name)
        if field.name == "select":
            selected = field.select_one("option[selected]")
            values[name] = selected["value"] if selected else ""
        elif field.name == "textarea":
            # ブラウザは、開始タグの直後の改行を1つだけ無視する
            values[name] = field.get_text().removeprefix("\n")
        else:
            values[name] = field["value"]
    return values


def find_field_errors(page):
    """aria-describedby で入力欄に関連付いたエラーを {項目: 理由} で返す。"""
    errors = {}
    for name in FIELDS:
        for element_id in find_field(page, name).get("aria-describedby", "").split():
            element = page.find(id=element_id)
            assert element is not None
            if "error" in element.get("class", []):
                errors[name] = element.get_text(strip=True)
    return errors


# I-21
def test_form_structure(client):
    page = open_form(client)

    form = page.find("form", method="post")
    assert form.has_attr("novalidate")
    # 状態の入力欄や、hiddenフィールドがないこと
    fields = form.find_all(["input", "select", "textarea"])
    assert [field["name"] for field in fields] == FIELDS
    for field in fields:
        assert form.find("label", attrs={"for": field["id"]}) is not None
        assert not field.has_attr("maxlength")
    for name in ("amount", "start_date", "end_date"):
        assert find_field(page, name)["type"] == "text"
    for name in ("start_date", "end_date"):
        hint = page.find(id=find_field(page, name)["aria-describedby"])
        assert hint.get_text() == "例：2027-01-31"
    assert [button.get_text(strip=True) for button in page.find_all("button")] == ["確認する"]
    assert page.find(role="alert") is None


# I-21
def test_list_page_links_to_form(client):
    page = parse_html(client.get("/contracts"))

    assert page.find("a", string="新しく登録する")["href"] == "/contracts/new"


# I-22
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("number", ""),
        ("name", ""),
        ("customer", ""),
        ("service", ""),
        ("start_date", ""),
        ("end_date", ""),
        ("amount", ""),
        ("owner", ""),
        ("number", "c-2099-001"),
        ("name", "あ" * 51),
        ("customer", "あ" * 51),
        ("start_date", "20270131"),
        ("end_date", "2027-02-30"),
        ("amount", "1,000"),
        ("owner", "あ" * 31),
        ("note", "あ" * 201),
        # 前後の空白や先頭の改行も、入力されたまま残す
        ("name", " 　"),
        ("note", "\n\n" + "あ" * 201 + " "),
        # HTMLの記号も、入力されたまま残す
        ("amount", '"><b>1</b>&amp;'),
    ],
)
def test_invalid_input_shows_error_and_keeps_values(app, client, field, value):
    before = read_contracts(app)
    values = valid_input(**{field: value})

    response = submit_form(client, values)

    assert response.status_code == 422
    page = parse_html(response)
    assert page.find(role="alert").get_text(strip=True)
    errors = find_field_errors(page)
    assert errors.keys() == {field}
    assert errors[field]
    assert shown_input(page) == values
    assert read_contracts(app) == before


# I-23
def test_registered_number_is_rejected(app, client):
    add_contract(app, number="C-2099-001", name="登録済みの契約", amount=1200000)
    before = read_contracts(app)
    values = valid_input(number="C-2099-001", name="別の契約", amount="999")

    response = submit_form(client, values)

    assert response.status_code == 422
    page = parse_html(response)
    assert page.find(role="alert") is not None
    assert find_field_errors(page) == {"number": "同じ契約番号があります"}
    assert shown_input(page) == values
    assert read_contracts(app) == before


# I-23
def test_registered_number_is_reported_with_other_errors(app, client):
    add_contract(app, number="C-2099-001")

    page = parse_html(submit_form(client, valid_input(number="C-2099-001", owner="")))

    assert find_field_errors(page).keys() == {"number", "owner"}


# I-24
def test_confirmation_shows_all_fields_without_saving(app, client):
    before = read_contracts(app)

    page = open_confirmation(client, valid_input(note="1行目\r\n2行目"))

    assert shown_contract(page) == {
        "契約番号": "C-2099-001",
        "契約名": "テスト用の契約",
        "お客様名": "テスト用のお客様",
        "サービス種類": "保守",
        "開始日": "2027-01-31",
        "終了日": "2027-12-31",
        "契約金額": "1,200,000円",
        "担当者": "テスト担当",
        "状態": "下書き",
        "備考": "1行目\n2行目",
    }
    # 送信される値は confirmed だけで、画面上の入力欄がないこと
    fields = page.find_all(["input", "select", "textarea"])
    assert [(field["type"], field["name"]) for field in fields] == [("hidden", "confirmed")]
    assert read_contracts(app) == before


# I-25、I-26（1801秒は有効期限を過ぎた時刻）
@pytest.mark.parametrize("seconds", [0, 1801])
def test_back_button_keeps_values(app, client, clock, seconds):
    before = read_contracts(app)
    values = valid_input(note="1行目\n2行目")
    page = open_confirmation(client, values)
    clock.advance(seconds)

    response = press(client, page, "戻る")

    assert response.status_code == 200
    form_page = parse_html(response)
    assert form_page.h1.get_text(strip=True) == "契約の登録"
    assert shown_input(form_page) == values
    assert find_field_errors(form_page) == {}
    assert form_page.find(role="alert") is None
    assert read_contracts(app) == before


# I-27
def test_back_button_requires_valid_signature(app, client):
    confirmed = find_confirmed(open_confirmation(client, valid_input()))

    assert_restart_required(client.post("/contracts/new"))
    assert_restart_required(client.post("/contracts/new", data={"confirmed": ""}))
    assert_restart_required(
        client.post("/contracts/new", data={"confirmed": tamper(app, confirmed)})
    )
