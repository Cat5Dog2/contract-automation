"""URLと画面の対応付け。"""

import re

from flask import Blueprint, current_app, redirect, render_template, request, url_for

from . import db
from .rules import DUPLICATE_NUMBER_MESSAGE, SERVICES, STATUSES, validate

bp = Blueprint("contracts", __name__)

_SEARCH_FIELDS = ("number", "customer", "status")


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
    # 確認画面はT4-2で実装する。それまでは、入力画面に戻す
    return _render_form(request.form)


@bp.get("/contracts/<number>")
def show_contract(number):
    contract = db.get_contract(current_app.config["DATABASE"], number)
    if contract is None:
        return render_template("not_found.html"), 404
    return render_template("detail.html", contract=contract)
