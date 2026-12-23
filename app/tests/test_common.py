"""複数の画面に共通するテスト。"""

from flask import url_for

from helpers import NUMBER, add_contract, read_contracts


# I-08
def test_root_redirects_to_list(client):
    response = client.get("/")

    assert response.status_code == 302
    assert response.location == "/contracts"


# I-60
def test_get_requests_do_not_change_data(app, client):
    # 編集と削除の画面も開けるよう、「下書き」の契約を使う
    add_contract(app, status="下書き")
    before = read_contracts(app)
    values = {"number": NUMBER, "filename": "style.css"}
    # あとから追加された画面も対象になるよう、登録されているURLをすべて取り出す
    rules = [rule for rule in app.url_map.iter_rules() if "GET" in rule.methods]
    with app.test_request_context():
        urls = [
            url_for(rule.endpoint, **{name: values[name] for name in rule.arguments})
            for rule in rules
        ]
    assert {f"/contracts/{NUMBER}/edit", f"/contracts/{NUMBER}/delete"} <= set(urls)

    for url in urls:
        response = client.get(url, follow_redirects=True)
        assert response.status_code == 200, url
        assert read_contracts(app) == before, url
