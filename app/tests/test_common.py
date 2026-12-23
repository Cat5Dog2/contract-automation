"""複数の画面に共通するテスト。"""

from flask import url_for

from helpers import NUMBER, add_contract, parse_html, read_contracts


def list_urls(app, method):
    """指定したメソッドを受け付けるURLを返す。

    あとから追加された画面も対象になるよう、登録されているURLをすべて取り出す。
    """
    values = {"number": NUMBER, "filename": "style.css"}
    with app.test_request_context():
        return {
            url_for(rule.endpoint, **{name: values[name] for name in rule.arguments})
            for rule in app.url_map.iter_rules()
            if method in rule.methods
        }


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
    urls = list_urls(app, "GET")
    assert {f"/contracts/{NUMBER}/edit", f"/contracts/{NUMBER}/delete"} <= urls

    for url in sorted(urls):
        response = client.get(url, follow_redirects=True)
        assert response.status_code == 200, url
        assert read_contracts(app) == before, url


# I-61
def test_post_only_urls_opened_directly_show_guidance(app, client):
    add_contract(app, status="下書き")
    before = read_contracts(app)
    # 一覧と登録の実行のように、同じURLがGETも受け付ける場合は除く
    urls = list_urls(app, "POST") - list_urls(app, "GET")
    assert {
        "/contracts/new/confirm",
        f"/contracts/{NUMBER}/edit/confirm",
        f"/contracts/{NUMBER}/update",
    } <= urls

    for url in sorted(urls):
        response = client.get(url)
        page = parse_html(response)
        assert response.status_code == 405, url
        assert page.h1.get_text() == "この画面は直接開けません", url
        assert page.find(role="alert").get_text(strip=True) == (
            "一覧に戻り、契約の内容を確かめてから、もう一度やり直してください"
        ), url
        assert page.find("a", string="一覧に戻る")["href"] == "/contracts", url
        # OPTIONS は、Flaskがすべてのルートに自動で追加する
        assert set(response.allow) == {"POST", "OPTIONS"}, url
        assert read_contracts(app) == before, url
