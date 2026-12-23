"""一覧画面のテスト。"""

import pytest

from helpers import add_contract, parse_html, read_contracts


def open_list(client, url="/contracts", **query):
    response = client.get(url, query_string=query or None)
    assert response.status_code == 200
    return parse_html(response)


def shown_rows(page):
    """一覧の各行を {見出し: 値} に変換する。"""
    headings = [heading.get_text(strip=True) for heading in page.select("thead th")]
    return [
        dict(zip(headings, (cell.get_text(strip=True) for cell in row.find_all("td")), strict=True))
        for row in page.select("tbody tr")
    ]


def shown_numbers(page):
    return [row["契約番号"] for row in shown_rows(page)]


def shown_total(page):
    return page.find(id="total-count").get_text(strip=True)


def find_link(page, text):
    return page.find("a", string=text)


def assert_search_result(app, client, query, matches):
    """検索結果の全ページが、条件に一致する契約だけであることを確認する。"""
    contracts = read_contracts(app)
    expected = [contract["number"] for contract in contracts if matches(contract)]
    assert 0 < len(expected) < len(contracts)  # 絞り込みを確認できる条件であること

    page = open_list(client, **query)
    assert shown_total(page) == f"{len(expected)}件"
    numbers = shown_numbers(page)
    while link := find_link(page, "次のページ"):
        page = open_list(client, link["href"])
        numbers += shown_numbers(page)
    assert numbers == expected
    return expected


# I-01
def test_list_page_shows_title(client):
    response = client.get("/contracts")

    assert response.status_code == 200
    assert parse_html(response).h1.get_text(strip=True) == "契約一覧"


# I-09
@pytest.mark.parametrize(
    ("number", "has_previous", "has_next"),
    [(1, False, True), (2, True, True), (3, True, False)],
)
def test_list_shows_ten_contracts_per_page(client, number, has_previous, has_next):
    page = open_list(client, page=number)

    assert len(shown_rows(page)) == 10
    assert shown_total(page) == "30件"
    assert (find_link(page, "前のページ") is not None) == has_previous
    assert (find_link(page, "次のページ") is not None) == has_next


# I-10
def test_list_is_sorted_by_number_without_gaps(app, client):
    # 登録した順ではなく、契約番号の順に並ぶことを確認する
    add_contract(app, number="C-2099-002")
    add_contract(app, number="C-2099-001")

    numbers = []
    for page_number in (1, 2, 3, 4):
        numbers += shown_numbers(open_list(client, page=page_number))

    assert numbers == sorted(contract["number"] for contract in read_contracts(app))


# I-11
def test_search_by_part_of_number(app, client):
    assert_search_result(
        app, client, {"number": "2027-00"}, lambda contract: "2027-00" in contract["number"]
    )


# I-12
def test_search_by_part_of_customer(app, client):
    assert_search_result(
        app, client, {"customer": "商事"}, lambda contract: "商事" in contract["customer"]
    )


# I-13
def test_search_requires_all_conditions(app, client):
    add_contract(app, number="C-2099-001", customer="検索商事", status="下書き")
    add_contract(app, number="C-2099-002", customer="検索商事", status="確認中")
    add_contract(app, number="C-2099-003", customer="検索工業", status="下書き")
    add_contract(app, number="C-2099-101", customer="検索商事", status="下書き")

    two_conditions = assert_search_result(
        app,
        client,
        {"customer": "検索商事", "status": "下書き"},
        lambda contract: contract["customer"] == "検索商事" and contract["status"] == "下書き",
    )
    assert two_conditions == ["C-2099-001", "C-2099-101"]

    page = open_list(client, customer="検索商事", status="下書き", number="2099-0")
    assert shown_numbers(page) == ["C-2099-001"]
    assert shown_total(page) == "1件"


# I-14
def test_next_page_keeps_search_conditions(client):
    first = open_list(client, status="下書き")
    assert shown_total(first) == "12件"

    second = open_list(client, find_link(first, "次のページ")["href"])

    assert shown_total(second) == "12件"
    assert [row["状態"] for row in shown_rows(second)] == ["下書き"] * 2
    assert second.select_one("#status option[selected]")["value"] == "下書き"
    assert not set(shown_numbers(first)) & set(shown_numbers(second))


# I-15
@pytest.mark.parametrize(
    "query",
    [
        {"number": "C-2099"},
        # % と _ は、任意の文字ではなく、文字そのものとして検索する
        {"number": "%"},
        {"customer": "_"},
        # 大文字と小文字を区別し、前後の空白も除去しない
        {"number": "c-2027"},
        {"customer": " 商事"},
        {"customer": "商事 "},
    ],
)
def test_search_without_matches_shows_message(client, query):
    page = open_list(client, **query)

    assert shown_total(page) == "0件"
    assert page.find(id="no-results").get_text(strip=True) == "該当する契約はありません"
    assert shown_rows(page) == []


# I-16
@pytest.mark.parametrize(
    ("page_value", "displayed_page"),
    [("0", 1), ("-1", 1), ("abc", 1), ("999", 3), ("1_0", 1), ("+2", 1), ("２", 1)],
)
def test_invalid_page_shows_nearest_page(client, page_value, displayed_page):
    page = open_list(client, page=page_value)

    assert shown_numbers(page) == shown_numbers(open_list(client, page=displayed_page))


# I-16
@pytest.mark.parametrize(
    ("query", "total"),
    [({}, "30件"), ({"number": "C-2027"}, "20件")],
)
def test_unknown_status_is_ignored(client, query, total):
    page = open_list(client, status="unknown", **query)

    assert shown_total(page) == total
    assert shown_numbers(page) == shown_numbers(open_list(client, **query))
    # 検索欄は、状態が「すべて」（先頭の選択肢）で、ほかの条件は残っている
    assert page.select_one("#status option[selected]") is None
    assert page.select_one("#status option").get_text() == "すべて"
    assert page.find(id="number")["value"] == query.get("number", "")


# I-19
def test_list_page_structure(app, client):
    add_contract(app, number="C-2099-001", amount=1200000)
    added = shown_rows(open_list(client, number="C-2099-001"))
    assert [row["契約金額"] for row in added] == ["1,200,000円"]

    page = open_list(client)

    assert [heading.get_text(strip=True) for heading in page.select("table th")] == [
        "契約番号", "契約名", "お客様名", "サービス種類", "開始日", "終了日", "契約金額", "状態", "詳細",
    ]
    for row, link in zip(shown_rows(page), page.select("tbody a"), strict=True):
        assert link.get_text() == f"{row['契約番号']} の詳細"
        assert link["href"] == f"/contracts/{row['契約番号']}"

    fields = page.select("form input, form select")
    assert [field["name"] for field in fields] == ["number", "customer", "status"]
    for field in fields:
        assert page.find("label", attrs={"for": field["id"]}) is not None

    # 初期化ボタンがないこと
    assert [button.get_text(strip=True) for button in page.find_all("button")] == ["検索する"]

    # 契約金額の合計がないこと。表の本体は契約ごとの金額だけで、その外側に全体や表示中の契約の合計がない
    contracts = read_contracts(app)
    displayed = contracts[:10]
    assert [(row["契約番号"], row["契約金額"]) for row in shown_rows(page)] == [
        (contract["number"], f"{contract['amount']:,}円") for contract in displayed
    ]
    page.select_one("tbody").extract()
    text_outside_rows = page.get_text().replace(",", "")
    for targets in (contracts, displayed):
        assert str(sum(contract["amount"] for contract in targets)) not in text_outside_rows
