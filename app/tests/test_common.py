"""複数の画面に共通するテスト。"""


# I-08
def test_root_redirects_to_list(client):
    response = client.get("/")

    assert response.status_code == 302
    assert response.location == "/contracts"
