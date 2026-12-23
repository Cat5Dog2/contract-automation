"""URLと画面の対応付け。"""

import re

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for,
)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import db
from .rules import (
    CAN_DELETE, CAN_EDIT, DUPLICATE_NUMBER_MESSAGE, INITIAL_STATUS, SERVICES, STATUSES,
    check_deletion, check_status_change, selectable_statuses, validate,
)

bp = Blueprint("contracts", __name__)

_SEARCH_FIELDS = ("number", "customer", "status")

# 確認画面の有効期限（秒）
_CONFIRMATION_MAX_AGE = 30 * 60

_INVALID_MESSAGE = "入力内容に誤りがあります。各項目の説明を確認して、修正してください"
_EXPIRED_MESSAGE = "時間が過ぎました。内容を確かめて、もう一度『確認する』を押してください"
_CHANGED_MESSAGE = "契約の内容が変わっています。詳細画面で今の内容を確認してください"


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


def sign_confirmation(operation, contract, original=None):
    """確認画面に表示する内容に署名を付ける。別の操作に流用されないよう、操作の種類も含める。

    編集と削除では、確認画面を表示した時点の契約内容を original に指定する。
    """
    return _confirmation_serializer().dumps(
        {"operation": operation, "contract": contract, "original": original}
    )


def _load_confirmation(operation, number=None, max_age=None):
    """確認画面から届いた署名を検証し、sign_confirmation で署名した内容を返す。

    無効な場合は BadSignature を出す。number を指定すると、別の契約の署名も無効とする。
    max_age を指定すると、期限切れの場合に SignatureExpired を出す。
    """
    confirmed = _confirmation_serializer().loads(
        request.form.get("confirmed", ""), max_age=max_age
    )
    if confirmed["operation"] != operation:
        raise BadSignature("別の操作の署名")
    if number is not None and confirmed["contract"]["number"] != number:
        raise BadSignature("別の契約の署名")
    return confirmed


@bp.errorhandler(BadSignature)
def show_invalid_confirmation(error):
    # 内容を信頼できないため、入力内容は表示しない
    return render_template("invalid_confirmation.html"), 400


@bp.errorhandler(404)
def show_not_found(error):
    return render_template("not_found.html"), 404


@bp.app_errorhandler(405)
def show_method_not_allowed(error):
    # URLの照合で起きるエラーは、bp.errorhandler では受け取れない
    response = error.get_response()
    # 受け付けるメソッドを伝える Allow ヘッダーを残すため、本文だけを差し替える
    response.set_data(render_template("method_not_allowed.html"))
    return response


@bp.errorhandler(409)
def show_conflict(error):
    number = request.view_args["number"]
    return render_template("conflict.html", number=number, reason=error.description), 409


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


def _render_form(values, errors=None, alert=None, original=None):
    """入力画面を表示する。values は、エラーになった値も含めてそのまま表示する。

    編集では、編集前の契約を original に指定する。
    """
    return render_template(
        "form.html",
        values=values,
        errors=errors or {},
        alert=alert,
        services=SERVICES,
        original=original,
        statuses=selectable_statuses(original["status"]) if original else [],
    )


def _render_invalid_form(values, errors, original=None):
    return _render_form(values, errors, _INVALID_MESSAGE, original), 422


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
    return _render_form(_load_confirmation("create")["contract"])


@bp.post("/contracts")
def create_contract():
    try:
        confirmed = _load_confirmation("create", max_age=_CONFIRMATION_MAX_AGE)["contract"]
    except SignatureExpired:
        # 期限切れでも署名は有効なため、確認済みの内容を入力画面に戻せる
        confirmed = _load_confirmation("create")["contract"]
        return _render_form(confirmed, alert=_EXPIRED_MESSAGE), 400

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
        abort(404)
    return render_template(
        "detail.html",
        contract=contract,
        can_edit=contract["status"] in CAN_EDIT,
        can_delete=contract["status"] in CAN_DELETE,
        completion_message=_take_completion_message(number),
    )


def _reject_status_change(current, new):
    """状態遷移ルールに反する場合は、409で中断する。"""
    reason = check_status_change(current, new)
    if reason:
        abort(409, reason)


def _get_editable_contract(number):
    """編集前の契約を取得する。存在しない場合は404、編集できない状態の場合は409で中断する。"""
    contract = db.get_contract(current_app.config["DATABASE"], number)
    if contract is None:
        abort(404)
    # 状態を変えない編集もできなければ、編集できない契約と判断できる
    _reject_status_change(contract["status"], contract["status"])
    return contract


def _find_confirmed_contract(connection, number, original):
    """保存や削除の直前に、現在の契約を取得する。

    存在しない場合は404、確認画面を表示した時点の内容 original と異なる場合は409で中断する。
    """
    current = db.find_contract(connection, number)
    if current is None:
        abort(404)
    if dict(current) != original:
        abort(409, _CHANGED_MESSAGE)
    return current


def _find_status_error(original, status):
    """選ばれた状態に変更できない場合に、状態の欄に表示するエラーを返す。

    契約は編集できるため、中断せずに入力画面へ戻し、ほかの入力内容が失われないようにする。
    """
    reason = check_status_change(original["status"], status)
    return {"status": reason} if reason else {}


@bp.get("/contracts/<number>/edit")
def edit_contract(number):
    original = _get_editable_contract(number)
    return _render_form(original, original=original)


@bp.post("/contracts/<number>/edit/confirm")
def confirm_edited_contract(number):
    original = _get_editable_contract(number)
    status = request.form.get("status", "")
    status_error = _find_status_error(original, status)
    # 契約番号は変更できないため、送信された値ではなくURLの値を使う
    contract, errors = validate({**request.form.to_dict(), "number": number})
    if status_error:
        errors = {**errors, **status_error}
        return _render_form(request.form, errors, _INVALID_MESSAGE, original), 409
    if errors:
        return _render_invalid_form(request.form, errors, original)
    contract["status"] = status
    if contract == dict(original):
        alert = "変更した項目がありません"
        return _render_form(request.form, alert=alert, original=original), 422
    return render_template(
        "confirm_edit.html",
        original=original,
        contract=contract,
        confirmed=sign_confirmation("edit", contract, dict(original)),
    )


@bp.post("/contracts/<number>/edit")
def return_to_edit_contract(number):
    # 登録と同じく、有効期限は確かめない
    contract = _load_confirmation("edit", number)["contract"]
    original = _get_editable_contract(number)
    # 確認画面の表示後に契約の状態が変わり、選んだ状態に変更できなくなっている場合がある
    errors = _find_status_error(original, contract["status"])
    return _render_form(contract, errors, _INVALID_MESSAGE if errors else None, original)


@bp.post("/contracts/<number>/update")
def update_contract(number):
    try:
        confirmed = _load_confirmation("edit", number, max_age=_CONFIRMATION_MAX_AGE)
    except SignatureExpired:
        contract = _load_confirmation("edit", number)["contract"]
        original = _get_editable_contract(number)
        errors = _find_status_error(original, contract["status"])
        return _render_form(contract, errors, _EXPIRED_MESSAGE, original), 400

    status = confirmed["contract"]["status"]
    # 検証から保存までの間に、ほかの変更が割り込まないようにする
    with db.transaction(current_app.config["DATABASE"]) as connection:
        # 二重送信の2回目も、1回目の保存で内容が変わっているため、ここで拒否される
        current = _find_confirmed_contract(connection, number, confirmed["original"])
        _reject_status_change(current["status"], status)
        contract, errors = validate(confirmed["contract"])
        if not errors:
            db.update_contract(connection, {**contract, "status": status})
    if errors:
        return _render_invalid_form(confirmed["contract"], errors, current)

    _save_completion_message(number, f"契約 {number} を変更しました")
    return redirect(url_for("contracts.show_contract", number=number), 303)


def _reject_deletion(status):
    """削除できない状態の場合は、409で中断する。"""
    reason = check_deletion(status)
    if reason:
        abort(409, reason)


@bp.get("/contracts/<number>/delete")
def confirm_deletion(number):
    contract = db.get_contract(current_app.config["DATABASE"], number)
    if contract is None:
        abort(404)
    _reject_deletion(contract["status"])
    snapshot = dict(contract)
    return render_template(
        "confirm_delete.html",
        contract=contract,
        confirmed=sign_confirmation("delete", snapshot, snapshot),
    )


@bp.post("/contracts/<number>/delete")
def delete_contract(number):
    try:
        confirmed = _load_confirmation("delete", number, max_age=_CONFIRMATION_MAX_AGE)
    except SignatureExpired:
        # 期限切れでも、別の操作や別の契約の署名は、無効な署名として拒否する
        _load_confirmation("delete", number)
        return render_template("expired_deletion.html", number=number), 400

    # 検証から削除までの間に、ほかの変更が割り込まないようにする
    with db.transaction(current_app.config["DATABASE"]) as connection:
        # 二重送信の2回目は、1回目で契約がなくなっているため、404になる
        current = _find_confirmed_contract(connection, number, confirmed["original"])
        _reject_deletion(current["status"])
        db.delete_contract(connection, number)

    # 詳細画面はなくなるため、一覧画面に表示する。flash の内容は、一覧画面を開くまで残る
    flash(f"契約 {number} を削除しました")
    return redirect(url_for("contracts.list_contracts"), 303)
