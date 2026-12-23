"""編集と状態遷移のテスト。"""

import pytest

from helpers import (
    add_contract, assert_restart_required, find_confirmed, find_field, find_field_errors, open_db,
    parse_html, press, read_contracts, shown_contract, shown_input, shown_messages, sign, tamper,
)

NUMBER = "C-2099-001"
DETAIL_URL = f"/contracts/{NUMBER}"
EDIT_URL = f"{DETAIL_URL}/edit"
UPDATE_URL = f"{DETAIL_URL}/update"

CHANGED_MESSAGE = "契約の内容が変わっています。詳細画面で今の内容を確認してください"


def open_form(client):
    """詳細画面の「編集する」から、入力画面を開く。"""
    link = parse_html(client.get(DETAIL_URL)).find("a", string="編集する")
    response = client.get(link["href"])
    assert response.status_code == 200
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "契約の編集"
    return page


def submit_form(client, **values):
    """指定した項目だけを書き換えて、入力画面の「確認する」を押す。"""
    page = open_form(client)
    form = page.find("form", method="post")
    assert form.find("button").get_text(strip=True) == "確認する"
    return client.post(form["action"], data={**shown_input(page), **values})


def open_confirmation(client, **values):
    """指定した項目だけを書き換えて、確認画面を開く。"""
    response = submit_form(client, **values)
    assert response.status_code == 200
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "変更内容の確認"
    return page


def shown_changes(page):
    """確認画面に表示された変更を {項目名: (変更前, 変更後)} に変換する。"""
    headings = [cell.get_text() for cell in page.select("table thead th")]
    assert headings == ["項目", "変更前", "変更後"]
    return {
        row.th.get_text(): tuple(cell.get_text() for cell in row.find_all("td"))
        for row in page.select("table tbody tr")
    }


def as_input(contract):
    """契約を、入力画面の各欄に入る値に変換する。契約番号の入力欄はない。"""
    return {field: str(value) for field, value in contract.items() if field != "number"}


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


def assert_only_changed(app, before, **values):
    """対象の契約の指定した項目だけが変わり、ほかの契約が変化していないことを確認する。"""
    assert read_contracts(app) == [
        {**contract, **values} if contract["number"] == NUMBER else contract
        for contract in before
    ]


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


def assert_status_must_be_reselected(response, status_code, expected):
    """入力画面に戻り、状態だけを選び直すよう求められ、ほかの入力内容は残ることを確認する。"""
    assert response.status_code == status_code
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "契約の編集"
    assert page.find(role="alert").get_text(strip=True)
    errors = find_field_errors(page)
    assert errors.keys() == {"status"}
    assert errors["status"]
    assert shown_input(page) == expected
    return page


def assert_missing(response):
    assert response.status_code == 404
    assert parse_html(response).find(role="alert").get_text(strip=True) == (
        "この契約は見つかりません。すでに削除されているかもしれません"
    )


# I-37
@pytest.mark.parametrize(
    ("status", "choices"),
    [("下書き", ["下書き", "確認中"]), ("確認中", ["確認中", "下書き", "確定"])],
)
def test_form_shows_current_values(app, client, status, choices):
    contract = add_contract(app, service="研修", status=status, note="1行目\n2行目")

    page = open_form(client)

    # 契約番号の入力欄がなく、文字として表示されること。契約金額は数字のみであること
    assert shown_input(page) == as_input(contract)
    assert shown_input(page)["amount"] == "1200000"
    assert shown_contract(page) == {"契約番号": NUMBER}
    options = find_field(page, "status").find_all("option")
    assert [option["value"] for option in options] == choices
    assert [option.get_text() for option in options] == choices


# I-37（登録の入力画面と同じ条件を、編集でも満たす）
def test_form_structure(app, client):
    add_contract(app)

    page = open_form(client)

    form = page.find("form", method="post")
    assert form.has_attr("novalidate")
    for field in form.find_all(["input", "select", "textarea"]):
        assert form.find("label", attrs={"for": field["id"]}) is not None
        assert not field.has_attr("maxlength")
    for name in ("amount", "start_date", "end_date"):
        assert find_field(page, name)["type"] == "text"
    assert page.find(role="alert") is None


# I-38
def test_confirmation_shows_only_changed_fields(app, client):
    add_contract(app, name="変更前の契約", amount=1200000, note="")
    before = read_contracts(app)

    page = open_confirmation(
        client, name="変更後の  契約", amount="980000", status="確認中", note="1行目\r\n2行目"
    )

    assert shown_changes(page) == {
        "契約名": ("変更前の契約", "変更後の  契約"),
        "契約金額": ("1,200,000円", "980,000円"),
        "状態": ("下書き", "確認中"),
        "備考": ("", "1行目\n2行目"),
    }
    # 送信される値は confirmed だけで、画面上の入力欄がないこと
    fields = page.find_all(["input", "select", "textarea"])
    assert [(field["type"], field["name"]) for field in fields] == [("hidden", "confirmed")]
    assert read_contracts(app) == before


# I-38（どの項目を変更しても、その項目だけが表示される）
@pytest.mark.parametrize(
    ("field", "value", "label", "shown"),
    [
        ("name", "別の契約名", "契約名", ("テスト用の契約", "別の契約名")),
        ("customer", "別のお客様", "お客様名", ("テスト用のお客様", "別のお客様")),
        ("service", "導入支援", "サービス種類", ("保守", "導入支援")),
        ("start_date", "2027-02-01", "開始日", ("2027-01-31", "2027-02-01")),
        ("end_date", "2028-02-29", "終了日", ("2027-12-31", "2028-02-29")),
        ("amount", "1", "契約金額", ("1,200,000円", "1円")),
        ("owner", "別の担当", "担当者", ("テスト担当", "別の担当")),
        ("status", "確認中", "状態", ("下書き", "確認中")),
        ("note", "追記", "備考", ("", "追記")),
    ],
)
def test_each_field_can_be_changed(app, client, field, value, label, shown):
    add_contract(app)
    before = read_contracts(app)

    page = open_confirmation(client, **{field: value})

    assert shown_changes(page) == {label: shown}
    assert press(client, page, "変更を保存する").status_code == 303
    assert_only_changed(app, before, **{field: 1 if field == "amount" else value})


# I-39
@pytest.mark.parametrize("values", [{}, {"note": "1行目\r\n2行目"}, {"name": " テスト用の契約　"}])
def test_unchanged_input_is_rejected(app, client, values):
    contract = add_contract(app, note="1行目\n2行目")
    before = read_contracts(app)

    response = submit_form(client, **values)

    assert response.status_code == 422
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "契約の編集"
    assert page.find(role="alert").get_text(strip=True) == "変更した項目がありません"
    assert find_field_errors(page) == {}
    # HTMLの解析では \r\n がそのまま残るため、改行コードをそろえて比べる
    shown = {name: value.replace("\r\n", "\n") for name, value in shown_input(page).items()}
    assert shown == {**as_input(contract), **values, "note": "1行目\n2行目"}
    assert read_contracts(app) == before


# I-40
def test_save_changes(app, client):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client, name="変更後の契約", amount="980000", note="1行目\r\n2行目")

    # confirmed 以外の値は無視される
    response = press(client, page, "変更を保存する", name="別の契約名", status="確定")

    assert response.status_code == 303
    assert response.location == DETAIL_URL
    detail = parse_html(client.get(response.location))
    messages = [element.get_text(strip=True) for element in detail.find_all(role="status")]
    assert messages == ["契約 C-2099-001 を変更しました"]
    assert shown_contract(detail) == {
        "契約番号": NUMBER,
        "契約名": "変更後の契約",
        "お客様名": "テスト用のお客様",
        "サービス種類": "保守",
        "開始日": "2027-01-31",
        "終了日": "2027-12-31",
        "契約金額": "980,000円",
        "担当者": "テスト担当",
        "状態": "下書き",
        "備考": "1行目\n2行目",
    }
    assert_only_changed(app, before, name="変更後の契約", amount=980000, note="1行目\n2行目")

    # 再読み込みしても、変更は再実行されず、完了メッセージも繰り返さない
    after = read_contracts(app)
    assert shown_messages(client, DETAIL_URL) == []
    assert read_contracts(app) == after


# I-37、I-40（契約番号を送信しても無視される）
def test_number_cannot_be_changed(app, client):
    add_contract(app)
    before = read_contracts(app)

    page = open_confirmation(client, number="C-2099-002", name="変更後の契約")

    assert shown_changes(page).keys() == {"契約名"}
    assert press(client, page, "変更を保存する").location == DETAIL_URL
    assert_only_changed(app, before, name="変更後の契約")


# I-41
@pytest.mark.parametrize(
    ("current", "new"), [("下書き", "確認中"), ("確認中", "下書き"), ("確認中", "確定")]
)
def test_allowed_status_changes(app, client, current, new):
    add_contract(app, status=current)
    before = read_contracts(app)

    page = open_confirmation(client, status=new)

    assert shown_changes(page) == {"状態": (current, new)}
    assert press(client, page, "変更を保存する").status_code == 303
    assert_only_changed(app, before, status=new)


# I-42（定義されていない状態も、同じように拒否する）
@pytest.mark.parametrize("status", ["確定", "承認済み", ""])
def test_disallowed_status_changes(app, client, status):
    contract = add_contract(app, status="下書き")
    before = read_contracts(app)

    response = submit_form(client, name=" 変更後の契約 ", status=status)

    # 入力された値をそのまま残し、状態だけを現在の状態に戻す
    expected = {**as_input(contract), "name": " 変更後の契約 ", "status": "下書き"}
    assert_status_must_be_reselected(response, 409, expected)

    confirmed = sign(app, "edit", {**contract, "status": status}, contract)
    assert_rejected(client.post(UPDATE_URL, data={"confirmed": confirmed}))
    assert read_contracts(app) == before


# I-42（ほかの項目のエラーも、まとめて表示する）
def test_disallowed_status_is_reported_with_other_errors(app, client):
    add_contract(app, status="下書き")

    response = submit_form(client, owner="", status="確定")

    assert response.status_code == 409
    assert find_field_errors(parse_html(response)).keys() == {"owner", "status"}


# I-43
def test_fixed_contract_cannot_be_edited(app, client):
    contract = add_contract(app, status="確認中")
    page = open_confirmation(client, status="確定")
    assert press(client, page, "変更を保存する").status_code == 303
    before = read_contracts(app)

    detail = parse_html(client.get(DETAIL_URL))
    assert shown_contract(detail)["状態"] == "確定"
    assert detail.find("a", string="一覧に戻る") is not None
    for text in ("編集する", "削除の確認へ"):
        assert detail.find(["a", "button"], string=text) is None

    reason = "状態が「確定」の契約は編集できません"
    fixed = {**contract, "status": "確定"}
    assert_rejected(client.get(EDIT_URL), reason)
    for status in ("確定", "確認中"):
        edited = {**fixed, "name": "変更後の契約", "status": status}
        data = {**as_input(edited), "confirmed": sign(app, "edit", edited, fixed)}
        for url in (f"{EDIT_URL}/confirm", EDIT_URL, UPDATE_URL):
            assert_rejected(client.post(url, data=data), reason)
    assert read_contracts(app) == before


# I-44（1801秒は有効期限を過ぎた時刻）
@pytest.mark.parametrize("seconds", [0, 1801])
def test_back_button_keeps_values(app, client, clock, seconds):
    contract = add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client, name="変更後の契約", status="確認中", note="1行目\r\n2行目")
    clock.advance(seconds)

    response = press(client, page, "戻る")

    assert response.status_code == 200
    form_page = parse_html(response)
    assert form_page.h1.get_text(strip=True) == "契約の編集"
    assert shown_input(form_page) == {
        **as_input(contract), "name": "変更後の契約", "status": "確認中", "note": "1行目\n2行目",
    }
    assert find_field_errors(form_page) == {}
    assert form_page.find(role="alert") is None
    assert read_contracts(app) == before


# I-44、I-47（確認画面の表示後に、選んだ状態へ変更できなくなった）
@pytest.mark.parametrize(
    ("button", "seconds", "status_code"),
    [("戻る", 0, 200), ("戻る", 1801, 200), ("変更を保存する", 1801, 400)],
)
def test_input_is_kept_if_selected_status_became_unavailable(
    app, client, clock, button, seconds, status_code
):
    contract = add_contract(app, status="確認中")
    changes = {"name": "変更後の契約", "note": "1行目\n2行目"}
    page = open_confirmation(client, **changes, status="確定")
    change_directly(app, status="下書き")
    before = read_contracts(app)
    clock.advance(seconds)

    response = press(client, page, button)

    expected = {**as_input(contract), **changes, "status": "下書き"}
    form_page = assert_status_must_be_reselected(response, status_code, expected)
    options = find_field(form_page, "status").find_all("option")
    assert [option["value"] for option in options] == ["下書き", "確認中"]
    assert read_contracts(app) == before

    # 状態を選び直さなくても、残った入力内容で確認画面へ進める
    form = form_page.find("form", method="post")
    page = parse_html(client.post(form["action"], data=shown_input(form_page)))
    assert shown_changes(page).keys() == {"契約名", "備考"}


# I-44、I-47（確認画面の表示後に、編集できなくなった）
@pytest.mark.parametrize(
    ("button", "seconds"), [("戻る", 0), ("戻る", 1801), ("変更を保存する", 1801)]
)
def test_input_is_not_kept_if_contract_became_uneditable(app, client, clock, button, seconds):
    add_contract(app, status="確認中")
    page = open_confirmation(client, name="変更後の契約", status="確定")
    clock.advance(seconds)

    change_directly(app, status="確定")
    before = read_contracts(app)
    assert_rejected(press(client, page, button), "状態が「確定」の契約は編集できません")
    assert read_contracts(app) == before

    delete_directly(app)
    before = read_contracts(app)
    assert_missing(press(client, page, button))
    assert read_contracts(app) == before


# I-45
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("customer", "あ" * 51),
        ("service", ""),
        ("start_date", "20270131"),
        ("end_date", "2027-01-30"),
        ("amount", "1,000"),
        ("owner", " 　"),
        ("note", "\n" + "あ" * 201),
    ],
)
def test_invalid_input_shows_error_and_keeps_values(app, client, field, value):
    contract = add_contract(app)
    before = read_contracts(app)

    response = submit_form(client, **{"status": "確認中", field: value})

    assert response.status_code == 422
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "契約の編集"
    assert page.find(role="alert").get_text(strip=True)
    errors = find_field_errors(page)
    assert errors.keys() == {field}
    assert errors[field]
    assert shown_input(page) == {**as_input(contract), "status": "確認中", field: value}
    assert read_contracts(app) == before


# I-46（「戻る」でも、同じように拒否する）
@pytest.mark.parametrize("url", [UPDATE_URL, EDIT_URL])
@pytest.mark.parametrize("seconds", [0, 1801])
def test_edit_requires_valid_signature(app, client, clock, url, seconds):
    contract = add_contract(app)
    other = add_contract(app, number="C-2099-002")
    before = read_contracts(app)
    edited = {**contract, "name": "変更後の契約"}
    confirmed = find_confirmed(open_confirmation(client, name="変更後の契約"))
    invalid_values = [
        "",
        tamper(confirmed, sign(app, "edit", {**contract, "name": "改ざん"}, contract)),
        sign(app, "create", edited, contract),
        sign(app, "delete", edited, contract),
        sign(app, "edit", {**other, "name": "変更後の契約"}, other),
    ]
    clock.advance(seconds)

    assert_restart_required(client.post(url, data=as_input(edited)))
    for invalid in invalid_values:
        assert_restart_required(client.post(url, data={"confirmed": invalid}))

    assert read_contracts(app) == before


# I-46（署名が有効でも、バリデーションに違反する内容は保存しない）
@pytest.mark.parametrize(
    ("field", "value"), [("name", "あ" * 51), ("end_date", "2027-01-30"), ("amount", 0)]
)
def test_update_validates_signed_contract_again(app, client, field, value):
    contract = add_contract(app)
    before = read_contracts(app)
    edited = {**contract, field: value}

    response = client.post(
        UPDATE_URL, data={"confirmed": sign(app, "edit", edited, contract)}
    )

    assert response.status_code == 422
    page = parse_html(response)
    assert find_field_errors(page).keys() == {field}
    assert shown_input(page) == as_input(edited)
    assert read_contracts(app) == before


# I-47
def test_save_within_time_limit(app, client, clock):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client, name="変更後の契約")
    clock.advance(1800)

    assert press(client, page, "変更を保存する").status_code == 303

    assert_only_changed(app, before, name="変更後の契約")


# I-47
def test_save_after_time_limit_keeps_values(app, client, clock):
    contract = add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client, name="変更後の契約", status="確認中")
    clock.advance(1801)

    response = press(client, page, "変更を保存する")

    assert response.status_code == 400
    form_page = parse_html(response)
    assert form_page.h1.get_text(strip=True) == "契約の編集"
    assert form_page.find(role="alert").get_text(strip=True) == (
        "時間が過ぎました。内容を確かめて、もう一度『確認する』を押してください"
    )
    assert shown_input(form_page) == {
        **as_input(contract), "name": "変更後の契約", "status": "確認中",
    }
    assert find_field_errors(form_page) == {}
    assert read_contracts(app) == before


# I-48（契約名が変更された、状態が「確定」に変更された）
@pytest.mark.parametrize("values", [{"name": "ほかで変更された契約"}, {"status": "確定"}])
def test_save_is_rejected_if_contract_was_changed(app, client, values):
    add_contract(app, status="確認中")
    page = open_confirmation(client, owner="別の担当")
    change_directly(app, **values)
    before = read_contracts(app)

    assert_rejected(press(client, page, "変更を保存する"), CHANGED_MESSAGE)

    assert read_contracts(app) == before


# I-48（削除され、同じ契約番号で内容の異なる契約に再作成された）
def test_save_does_not_affect_recreated_contract(app, client):
    add_contract(app)
    page = open_confirmation(client, owner="別の担当")
    delete_directly(app)
    add_contract(app, name="再作成された契約")
    before = read_contracts(app)

    assert_rejected(press(client, page, "変更を保存する"), CHANGED_MESSAGE)

    assert read_contracts(app) == before


# I-48（削除され、全項目が同じ契約に再作成された）
def test_save_accepts_identical_recreated_contract(app, client):
    add_contract(app)
    page = open_confirmation(client, owner="別の担当")
    delete_directly(app)
    add_contract(app)
    before = read_contracts(app)

    assert press(client, page, "変更を保存する").status_code == 303

    assert_only_changed(app, before, owner="別の担当")


# I-48（削除された）
def test_save_of_deleted_contract_returns_404(app, client):
    add_contract(app)
    page = open_confirmation(client, owner="別の担当")
    delete_directly(app)
    before = read_contracts(app)

    assert_missing(press(client, page, "変更を保存する"))

    assert read_contracts(app) == before


# I-49
def test_same_confirmation_cannot_be_saved_twice(app, client):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client, name="変更後の契約")
    assert press(client, page, "変更を保存する").status_code == 303

    assert_rejected(press(client, page, "変更を保存する"), CHANGED_MESSAGE)

    assert_only_changed(app, before, name="変更後の契約")
    # 1回目の完了メッセージは、詳細画面を開くまで失われない
    assert shown_messages(client, DETAIL_URL) == ["契約 C-2099-001 を変更しました"]


# I-50
def test_edit_of_missing_contract_returns_404(app, client):
    contract = add_contract(app)
    confirmed = sign(app, "edit", {**contract, "name": "変更後の契約"}, contract)
    delete_directly(app)
    before = read_contracts(app)

    assert_missing(client.get(EDIT_URL))
    data = {**as_input(contract), "confirmed": confirmed}
    for url in (f"{EDIT_URL}/confirm", EDIT_URL, UPDATE_URL):
        assert_missing(client.post(url, data=data))

    assert read_contracts(app) == before
