"""URLと画面の対応付け。"""

import re

from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import db
from .rules import DUPLICATE_NUMBER_MESSAGE, INITIAL_STATUS, SERVICES, STATUSES, validate

bp = Blueprint("contracts", __name__)

_SEARCH_FIELDS = ("number", "customer", "status")

# 確認画面の有効期限（秒）
_CONFIRMATION_MAX_AGE = 30 * 60


@bp.app_template_filter("yen")
def format_yen(amount):
    """契約金額を 1,200,000円 の形式にする。"""
    return f"{amount:,}円"


def _parse_page(value):
    """半角数字だけのページ番号を数値にする。int だけでは 1_0 や全角数字も通過するため、先に形式を確かめる。"""
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(value)
    return int(value)


@bp.get("/")
def index():
    return redirect(url_for("contracts.list_contracts"))


@bp.get("/contracts")
def list_contracts():
    # 空の条件は除き、ページ移動のリンクには指定された条件だけを引き継ぐ
    conditions = {
        field: value for field in _SEARCH_FIELDS if (value := request.args.get(field))
    }
    # 定義されていない状態は、指定がないものとして扱う
    if conditions.get("status") not in STATUSES:
        conditions.pop("status", None)
    # _parse_page が ValueError を出した場合は、default の1ページ目になる
    page = request.args.get("page", default=1, type=_parse_page)
    result = db.search_contracts(current_app.config["DATABASE"], **conditions, page=page)
    return render_template("list.html", conditions=conditions, result=result, statuses=STATUSES)


def _confirmation_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="confirmation")


def sign_confirmation(operation, contract):
    """確認画面に表示する内容に署名を付ける。別の操作に流用されないよう、操作の種類も含める。"""
    return _confirmation_serializer().dumps({"operation": operation, "contract": contract})


def _load_confirmation(operation, max_age=None):
    """確認画面から届いた署名を検証し、確認済みの内容を返す。

    無効な場合は BadSignature を出す。max_age を指定すると、期限切れの場合に SignatureExpired を出す。
    """
    confirmed = _confirmation_serializer().loads(
        request.form.get("confirmed", ""), max_age=max_age
    )
    if confirmed["operation"] != operation:
        raise BadSignature("別の操作の署名")
    return confirmed["contract"]


@bp.errorhandler(BadSignature)
def show_invalid_confirmation(error):
    # 内容を信頼できないため、入力内容は表示しない
    return render_template("invalid_confirmation.html"), 400


def _save_completion_message(number, message):
    """完了メッセージを、契約番号ごとに預けておく。"""
    session["completion_messages"] = {**session.get("completion_messages", {}), number: message}


def _take_completion_message(number):
    """この契約の完了メッセージだけを取り出す。ほかの契約のメッセージは残す。"""
    messages = dict(session.get("completion_messages", {}))
    message = messages.pop(number, None)
    if message is not None:
        session["completion_messages"] = messages
    return message


def _render_form(values, errors=None, alert=None):
    """入力画面を表示する。values は、エラーになった値も含めてそのまま表示する。"""
    return render_template(
        "form.html", values=values, errors=errors or {}, alert=alert, services=SERVICES
    )


def _render_invalid_form(values, errors):
    alert = "入力内容に誤りがあります。各項目の説明を確認して、修正してください"
    return _render_form(values, errors, alert), 422


@bp.get("/contracts/new")
def new_contract():
    return _render_form({})


@bp.post("/contracts/new/confirm")
def confirm_new_contract():
    contract, errors = validate(request.form)
    if db.get_contract(current_app.config["DATABASE"], contract["number"]) is not None:
        errors["number"] = DUPLICATE_NUMBER_MESSAGE
    if errors:
        return _render_invalid_form(request.form, errors)
    return render_template(
        "confirm.html",
        contract={**contract, "status": INITIAL_STATUS},
        confirmed=sign_confirmation("create", contract),
    )


@bp.post("/contracts/new")
def return_to_new_contract():
    # 承認を待つ間に時間が過ぎても入力し直さずに済むよう、有効期限は確かめない
    return _render_form(_load_confirmation("create"))


@bp.post("/contracts")
def create_contract():
    try:
        confirmed = _load_confirmation("create", max_age=_CONFIRMATION_MAX_AGE)
    except SignatureExpired:
        # 期限切れでも署名は有効なため、確認済みの内容を入力画面に戻せる
        alert = "時間が過ぎました。内容を確かめて、もう一度『確認する』を押してください"
        return _render_form(_load_confirmation("create"), alert=alert), 400

    # 検証から保存までの間に、ほかの登録が割り込まないようにする
    with db.transaction(current_app.config["DATABASE"]) as connection:
        contract, errors = validate(confirmed)
        if db.find_contract(connection, contract["number"]) is not None:
            errors["number"] = DUPLICATE_NUMBER_MESSAGE
        if not errors and not db.insert_contract(
            connection, {**contract, "status": INITIAL_STATUS}
        ):
            errors["number"] = DUPLICATE_NUMBER_MESSAGE
    if errors:
        return _render_invalid_form(confirmed, errors)

    number = contract["number"]
    _save_completion_message(number, f"契約 {number} を登録しました")
    # 再読み込みしても登録が再実行されないよう、GETの画面へ移動させる
    return redirect(url_for("contracts.show_contract", number=number), 303)


@bp.get("/contracts/<number>")
def show_contract(number):
    contract = db.get_contract(current_app.config["DATABASE"], number)
    if contract is None:
        return render_template("not_found.html"), 404
    return render_template(
        "detail.html", contract=contract, completion_message=_take_completion_message(number)
    )
