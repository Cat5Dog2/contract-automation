"""練習用の契約管理アプリ。"""

from flask import Flask

from . import routes


def create_app(test_config=None):
    """アプリを組み立てる。テストでは test_config で設定を上書きする。"""
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE="/db/contracts.db",
        ANSWERS_PATH="/data/answers.md",
        TEMPLATES_AUTO_RELOAD=True,
    )
    if test_config is not None:
        app.config.from_mapping(test_config)

    app.register_blueprint(routes.bp)
    return app
