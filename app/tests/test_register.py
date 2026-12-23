"""登録のテスト。"""

import pytest

from helpers import add_contract, parse_html, read_contracts, valid_input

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
