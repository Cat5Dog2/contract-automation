"""詳細画面のテスト。"""

from helpers import add_contract, parse_html


# I-17
def test_detail_page_shows_all_fields(app, client):
    add_contract(
        app,
        number="C-2099-001",
        name="詳細表示の確認",
        customer="テスト用のお客様",
        service="研修",
        start_date="2027-01-31",
        end_date="2027-02-28",
        amount=1200000,
        owner="テスト担当",
        status="確認中",
        note="1行目\n2行目",
    )

    response = client.get("/contracts/C-2099-001")

    assert response.status_code == 200
    page = parse_html(response)
    labels = [element.get_text() for element in page.find_all("dt")]
    values = [element.get_text() for element in page.find_all("dd")]
    assert list(zip(labels, values, strict=True)) == [
        ("契約番号", "C-2099-001"),
        ("契約名", "詳細表示の確認"),
        ("お客様名", "テスト用のお客様"),
        ("サービス種類", "研修"),
        ("開始日", "2027-01-31"),
        ("終了日", "2027-02-28"),
        ("契約金額", "1,200,000円"),
        ("担当者", "テスト担当"),
        ("状態", "確認中"),
        ("備考", "1行目\n2行目"),
    ]
    assert page.find("a", string="一覧に戻る")["href"] == "/contracts"


# I-18
def test_detail_page_of_missing_contract_returns_404(client):
    response = client.get("/contracts/C-2099-999")

    assert response.status_code == 404
    assert parse_html(response).find(role="alert") is not None
