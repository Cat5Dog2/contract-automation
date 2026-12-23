"""テストの補助関数。"""

from bs4 import BeautifulSoup


def parse_html(response):
    return BeautifulSoup(response.get_data(as_text=True), "html.parser")
