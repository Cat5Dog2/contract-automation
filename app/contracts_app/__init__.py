"""練習用の契約管理アプリ。"""

import secrets

from flask import Flask

from . import commands, db, routes


def create_app(test_config=None):
    """アプリを組み立てる。テストでは test_config で設定を上書きする。"""
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE="/db/contracts.db",
        ANSWERS_PATH="/data/answers.md",
        # 署名鍵は起動のたびに作り直す。再起動すると、それまでの確認画面は無効になる
        SECRET_KEY=secrets.token_hex(32),
        TEMPLATES_AUTO_RELOAD=True,
    )
    if test_config is not None:
        app.config.from_mapping(test_config)

    db.init_db(app.config["DATABASE"])

    app.register_blueprint(routes.bp)
    app.cli.add_command(commands.reset_db_command)
    app.cli.add_command(commands.write_answers_command)
    return app
