"""一覧画面のテスト。"""

from helpers import parse_html


# I-01
def test_list_page_shows_title(client):
    response = client.get("/contracts")

    assert response.status_code == 200
    assert parse_html(response).h1.get_text(strip=True) == "契約一覧"
