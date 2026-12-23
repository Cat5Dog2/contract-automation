"""登録のテスト。"""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from contracts_app import db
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


def sign(app, operation, contract):
    """画面操作では作れない署名付きデータを作る。"""
    with app.app_context():
        return sign_confirmation(operation, contract)


def tamper(app, confirmed):
    """署名はそのままで、内容だけを別の契約に差し替える。"""
    other = sign(app, "create", valid_input(name="改ざんした契約"))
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


def shown_total(client):
    return parse_html(client.get("/contracts")).find(id="total-count").get_text(strip=True)


def shown_messages(client, url):
    """画面を開き、表示された完了メッセージを返す。"""
    page = parse_html(client.get(url))
    return [element.get_text(strip=True) for element in page.find_all(role="status")]


def assert_duplicate_number(response):
    assert response.status_code == 422
    page = parse_html(response)
    assert page.find(role="alert") is not None
    assert find_field_errors(page) == {"number": "同じ契約番号があります"}
    # 先に成功した登録の完了メッセージを、失敗した画面に表示しない
    assert page.find(role="status") is None


def registered(values):
    """入力した値から、保存されるはずの契約を組み立てる。"""
    return {**values, "amount": int(values["amount"]), "status": "下書き"}


def assert_only_added(app, before, contract):
    """指定した契約だけが追加され、ほかの契約が変化していないことを確認する。"""
    # C-2099- で始まる契約番号は、シードデータより後に並ぶ
    assert read_contracts(app) == [*before, contract]


# I-28
def test_register_contract(app, client):
    before = read_contracts(app)
    values = valid_input(note="1行目\n2行目")

    response = press(client, open_confirmation(client, values), "登録する")

    assert response.status_code == 303
    assert response.location == "/contracts/C-2099-001"
    page = parse_html(client.get(response.location))
    messages = [element.get_text(strip=True) for element in page.find_all(role="status")]
    assert messages == ["契約 C-2099-001 を登録しました"]
    assert shown_contract(page)["状態"] == "下書き"
    assert shown_total(client) == "31件"
    assert_only_added(app, before, registered(values))

    # 契約番号で検索し、一覧と詳細に入力どおりの内容が表示されること
    result = parse_html(client.get("/contracts", query_string={"number": "C-2099-001"}))
    assert result.find(id="total-count").get_text(strip=True) == "1件"
    cells = [cell.get_text(strip=True) for cell in result.select("tbody td")]
    assert cells == [
        "C-2099-001", "テスト用の契約", "テスト用のお客様", "保守",
        "2027-01-31", "2027-12-31", "1,200,000円", "下書き", "C-2099-001 の詳細",
    ]
    detail = parse_html(client.get(result.select_one("tbody a")["href"]))
    assert shown_contract(detail) == {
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


# I-29
def test_register_boundary_values(app, client):
    before = read_contracts(app)
    values = valid_input(
        name="名" * 50,
        customer="客" * 50,
        start_date="2027-01-31",
        end_date="2027-01-31",
        amount="1",
        owner="担" * 30,
        note="備" * 200,
    )

    response = press(client, open_confirmation(client, values), "登録する")

    assert response.status_code == 303
    assert_only_added(app, before, registered(values))


# I-30
def test_register_ignores_values_outside_confirmed(app, client):
    before = read_contracts(app)
    values = valid_input()
    page = open_confirmation(client, values)

    response = press(client, page, "登録する", status="確定", name="別の契約名", number="C-2099-002")

    assert response.status_code == 303
    assert_only_added(app, before, registered(values))


# I-31
@pytest.mark.parametrize(
    ("field", "value"),
    [("number", "C-2099-1"), ("name", "あ" * 51), ("end_date", "2027-01-30"), ("amount", 0)],
)
def test_register_validates_signed_contract_again(app, client, field, value):
    before = read_contracts(app)
    confirmed = sign(app, "create", {**valid_input(amount=1200000), field: value})

    response = client.post("/contracts", data={"confirmed": confirmed})

    assert response.status_code == 422
    assert find_field_errors(parse_html(response)).keys() == {field}
    assert read_contracts(app) == before


# I-32
def test_reload_after_register_does_not_add_contract(app, client):
    response = press(client, open_confirmation(client, valid_input()), "登録する")
    assert client.get(response.location).status_code == 200
    after = read_contracts(app)

    reloaded = client.get(response.location)

    assert reloaded.status_code == 200
    # 完了メッセージは、登録した直後の1回だけ表示する
    assert parse_html(reloaded).find(role="status") is None
    assert read_contracts(app) == after
    assert shown_total(client) == "31件"


# I-33(a)
def test_same_confirmation_cannot_be_registered_twice(app, client):
    before = read_contracts(app)
    values = valid_input()
    page = open_confirmation(client, values)
    assert press(client, page, "登録する").status_code == 303

    assert_duplicate_number(press(client, page, "登録する"))

    assert_only_added(app, before, registered(values))


# I-33(b)
def test_second_confirmation_with_same_number_is_rejected(app, client):
    before = read_contracts(app)
    first_values = valid_input(name="先に登録する契約", amount="1000")
    second_values = valid_input(name="後から登録する契約", amount="2000")
    first = open_confirmation(client, first_values)
    second = open_confirmation(client, second_values)
    assert press(client, first, "登録する").status_code == 303

    response = press(client, second, "登録する")

    assert_duplicate_number(response)
    assert shown_input(parse_html(response)) == second_values
    assert_only_added(app, before, registered(first_values))


# I-33（完了メッセージは、登録した契約の詳細画面だけに表示し、ほかの画面を先に開いても失われない）
def test_completion_message_is_kept_until_detail_page_is_opened(app, client):
    add_contract(app, number="C-2099-009")
    numbers = ["C-2099-001", "C-2099-002"]
    for number in numbers:
        page = open_confirmation(client, valid_input(number=number))
        assert press(client, page, "登録する").status_code == 303

    # 詳細画面への移動より先に、失敗した画面、一覧画面、ほかの契約の詳細画面を開く
    assert_duplicate_number(press(client, page, "登録する"))
    assert shown_messages(client, "/contracts") == []
    assert shown_messages(client, "/contracts/C-2099-009") == []

    for number in numbers:
        assert shown_messages(client, f"/contracts/{number}") == [f"契約 {number} を登録しました"]
        assert shown_messages(client, f"/contracts/{number}") == []


# I-34
def test_simultaneous_registration_adds_only_one_contract(app, client):
    before = read_contracts(app)
    values = valid_input()
    confirmed = find_confirmed(open_confirmation(client, values))
    count = 8
    barrier = threading.Barrier(count)

    def register(_):
        thread_client = app.test_client()
        barrier.wait(timeout=10)
        return thread_client.post("/contracts", data={"confirmed": confirmed})

    with ThreadPoolExecutor(count) as executor:
        futures = [executor.submit(register, index) for index in range(count)]
        responses = [future.result() for future in futures]

    assert sorted(response.status_code for response in responses) == [303] + [422] * 7
    for response in responses:
        if response.status_code == 422:
            assert_duplicate_number(response)
    assert_only_added(app, before, registered(values))


# I-34（重複チェックをすり抜けても、主キー制約が拒否する）
def test_primary_key_rejects_duplicate_number(app, client, monkeypatch):
    page = open_confirmation(client, valid_input())
    add_contract(app, number="C-2099-001", name="先に登録された契約")
    before = read_contracts(app)
    monkeypatch.setattr(db, "find_contract", lambda connection, number: None)

    assert_duplicate_number(press(client, page, "登録する"))

    assert read_contracts(app) == before


# I-35
def test_register_requires_valid_signature(app, client):
    before = read_contracts(app)
    confirmed = find_confirmed(open_confirmation(client, valid_input()))
    contract = valid_input(amount=1200000)

    assert_restart_required(client.post("/contracts", data=valid_input()))
    for invalid in (
        tamper(app, confirmed),
        sign(app, "edit", contract),
        sign(app, "delete", contract),
    ):
        assert_restart_required(client.post("/contracts", data={"confirmed": invalid}))

    assert read_contracts(app) == before


# I-35（期限切れの場合も、別の操作の署名なら内容を表示しない）
def test_expired_signature_of_other_operation_is_rejected(app, client, clock):
    confirmed = sign(app, "edit", valid_input(amount=1200000))
    clock.advance(1801)

    assert_restart_required(client.post("/contracts", data={"confirmed": confirmed}))


# I-36
def test_register_within_time_limit(app, client, clock):
    before = read_contracts(app)
    values = valid_input()
    page = open_confirmation(client, values)
    clock.advance(1800)

    assert press(client, page, "登録する").status_code == 303

    assert_only_added(app, before, registered(values))


# I-36
def test_register_after_time_limit_keeps_values(app, client, clock):
    before = read_contracts(app)
    values = valid_input(note="1行目\n2行目")
    page = open_confirmation(client, values)
    clock.advance(1801)

    response = press(client, page, "登録する")

    assert response.status_code == 400
    form_page = parse_html(response)
    assert form_page.find(role="alert").get_text(strip=True) == (
        "時間が過ぎました。内容を確かめて、もう一度『確認する』を押してください"
    )
    assert shown_input(form_page) == values
    assert find_field_errors(form_page) == {}
    assert read_contracts(app) == before
