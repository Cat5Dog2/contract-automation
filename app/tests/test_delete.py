"""削除のテスト。"""

import pytest

from helpers import (
    CHANGED_MESSAGE, DETAIL_URL, NUMBER, add_contract, assert_missing, assert_rejected,
    assert_restart_required, change_directly, delete_directly, find_confirmed, parse_html, press,
    read_contracts, shown_contract, shown_messages, sign, tamper,
)

DELETE_URL = f"{DETAIL_URL}/delete"


def open_confirmation(client):
    """詳細画面の「削除の確認へ」から、確認画面を開く。"""
    link = parse_html(client.get(DETAIL_URL)).find("a", string="削除の確認へ")
    response = client.get(link["href"])
    assert response.status_code == 200
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "削除内容の確認"
    return page


def search_total(client):
    """対象の契約番号で検索し、総件数の表示を返す。"""
    page = parse_html(client.get("/contracts", query_string={"number": NUMBER}))
    return page.find(id="total-count").get_text(strip=True)


def assert_only_deleted(app, before):
    """対象の契約だけが削除され、ほかの契約が変化していないことを確認する。"""
    remaining = [contract for contract in before if contract["number"] != NUMBER]
    assert len(remaining) == len(before) - 1
    assert read_contracts(app) == remaining


# I-51
def test_confirmation_shows_target_without_deleting(app, client):
    add_contract(app, name="削除する  契約", customer="削除のお客様")
    before = read_contracts(app)

    page = open_confirmation(client)

    assert shown_contract(page) == {
        "契約番号": NUMBER, "契約名": "削除する  契約", "お客様名": "削除のお客様",
    }
    assert [button.get_text(strip=True) for button in page.find_all("button")] == ["削除する"]
    # 送信される値は confirmed だけで、画面上の入力欄がないこと
    fields = page.find_all(["input", "select", "textarea"])
    assert [(field["type"], field["name"]) for field in fields] == [("hidden", "confirmed")]
    assert read_contracts(app) == before


# I-52
def test_delete_contract(app, client):
    add_contract(app)
    add_contract(app, number="C-2099-002")
    before = read_contracts(app)
    assert search_total(client) == "1件"

    # confirmed 以外の値は無視される
    response = press(client, open_confirmation(client), "削除する", number="C-2099-002")

    assert response.status_code == 303
    assert response.location == "/contracts"
    assert shown_messages(client, response.location) == ["契約 C-2099-001 を削除しました"]
    assert search_total(client) == "0件"
    assert_only_deleted(app, before)

    # 再読み込みしても、削除は再実行されず、完了メッセージも繰り返さない
    after = read_contracts(app)
    assert shown_messages(client, response.location) == []
    assert read_contracts(app) == after


# I-52（完了メッセージは、一覧画面を開くまで失われない）
def test_completion_message_is_kept_until_list_page_is_opened(app, client):
    add_contract(app)
    add_contract(app, number="C-2099-002")
    page = open_confirmation(client)
    assert press(client, page, "削除する").status_code == 303

    # 一覧画面への移動より先に、失敗した画面と、ほかの契約の詳細画面を開く
    response = press(client, page, "削除する")
    assert response.status_code == 404
    assert parse_html(response).find(role="status") is None
    assert shown_messages(client, "/contracts/C-2099-002") == []

    assert shown_messages(client, "/contracts") == ["契約 C-2099-001 を削除しました"]


# I-53
@pytest.mark.parametrize("status", ["確認中", "確定"])
def test_only_draft_can_be_deleted(app, client, status):
    contract = add_contract(app, status=status)
    before = read_contracts(app)

    detail = parse_html(client.get(DETAIL_URL))
    assert shown_contract(detail)["状態"] == status
    assert detail.find(["a", "button"], string="削除の確認へ") is None

    reason = f"状態が「{status}」の契約は削除できません"
    assert_rejected(client.get(DELETE_URL), reason)
    confirmed = sign(app, "delete", contract, contract)
    assert_rejected(client.post(DELETE_URL, data={"confirmed": confirmed}), reason)
    assert read_contracts(app) == before


# I-54
def test_back_link_returns_to_detail_page(app, client):
    add_contract(app)
    before = read_contracts(app)

    link = open_confirmation(client).find("a", string="戻る")

    assert link["href"] == DETAIL_URL
    response = client.get(link["href"])
    assert response.status_code == 200
    page = parse_html(response)
    assert page.h1.get_text(strip=True) == "契約の詳細"
    assert shown_contract(page)["契約番号"] == NUMBER
    assert read_contracts(app) == before


# I-55
@pytest.mark.parametrize("seconds", [0, 1801])
def test_delete_requires_valid_signature(app, client, clock, seconds):
    contract = add_contract(app)
    other = add_contract(app, number="C-2099-002")
    before = read_contracts(app)
    confirmed = find_confirmed(open_confirmation(client))
    altered = {**contract, "name": "改ざん"}
    invalid_values = [
        "",
        tamper(confirmed, sign(app, "delete", altered, altered)),
        sign(app, "create", contract, contract),
        sign(app, "edit", contract, contract),
        sign(app, "delete", other, other),
    ]
    clock.advance(seconds)

    assert_restart_required(client.post(DELETE_URL))
    for invalid in invalid_values:
        assert_restart_required(client.post(DELETE_URL, data={"confirmed": invalid}))

    assert read_contracts(app) == before


# I-56
def test_delete_within_time_limit(app, client, clock):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client)
    clock.advance(1800)

    assert press(client, page, "削除する").status_code == 303

    assert_only_deleted(app, before)


# I-56
def test_delete_after_time_limit_is_rejected(app, client, clock):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client)
    clock.advance(1801)

    response = press(client, page, "削除する")

    assert response.status_code == 400
    expired = parse_html(response)
    assert expired.find(role="alert").get_text(strip=True) == (
        "時間が過ぎました。もう一度、詳細画面からやり直してください"
    )
    assert expired.find("a", string=f"{NUMBER} の詳細")["href"] == DETAIL_URL
    assert expired.find("form") is None
    assert read_contracts(app) == before
    assert shown_messages(client, "/contracts") == []


# I-57（契約名が変更された、状態が「確定」に変更された）
@pytest.mark.parametrize("values", [{"name": "ほかで変更された契約"}, {"status": "確定"}])
def test_delete_is_rejected_if_contract_was_changed(app, client, values):
    add_contract(app)
    page = open_confirmation(client)
    change_directly(app, **values)
    before = read_contracts(app)

    assert_rejected(press(client, page, "削除する"), CHANGED_MESSAGE)

    assert read_contracts(app) == before


# I-57（削除され、同じ契約番号で内容の異なる契約に再作成された。画面に表示しない項目の違いも見逃さない）
@pytest.mark.parametrize("values", [{"name": "再作成された契約"}, {"note": "再作成された契約"}])
def test_delete_does_not_affect_recreated_contract(app, client, values):
    add_contract(app)
    page = open_confirmation(client)
    delete_directly(app)
    add_contract(app, **values)
    before = read_contracts(app)

    assert_rejected(press(client, page, "削除する"), CHANGED_MESSAGE)

    assert read_contracts(app) == before


# I-57（削除され、全項目が同じ契約に再作成された）
def test_delete_accepts_identical_recreated_contract(app, client):
    add_contract(app)
    page = open_confirmation(client)
    delete_directly(app)
    add_contract(app)
    before = read_contracts(app)

    assert press(client, page, "削除する").status_code == 303

    assert_only_deleted(app, before)


# I-57（削除された）
def test_delete_of_deleted_contract_returns_404(app, client):
    add_contract(app)
    page = open_confirmation(client)
    delete_directly(app)
    before = read_contracts(app)

    assert_missing(press(client, page, "削除する"))

    assert read_contracts(app) == before


# I-58
def test_same_confirmation_cannot_be_deleted_twice(app, client):
    add_contract(app)
    before = read_contracts(app)
    page = open_confirmation(client)
    assert press(client, page, "削除する").status_code == 303

    assert_missing(press(client, page, "削除する"))

    assert_only_deleted(app, before)


# I-59
def test_delete_of_missing_contract_returns_404(app, client):
    before = read_contracts(app)

    assert_missing(client.get("/contracts/C-2099-999/delete"))

    assert read_contracts(app) == before
