"""契約の業務ルール。Flaskとデータベースには依存させない。"""

import re
from datetime import date

SERVICES = ("導入支援", "保守", "研修")
STATUSES = ("下書き", "確認中", "確定")
INITIAL_STATUS = "下書き"

DUPLICATE_NUMBER_MESSAGE = "同じ契約番号があります"

# 状態は登録時に入力しないため、含めない
_INPUT_FIELDS = (
    "number", "name", "customer", "service", "start_date", "end_date", "amount", "owner", "note",
)

# \d は全角数字にも一致するため、[0-9] を使う
_NUMBER_PATTERN = re.compile(r"C-[0-9]{4}-[0-9]{3}")
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_AMOUNT_PATTERN = re.compile(r"[0-9]{1,12}")


def validate(form):
    """入力内容を検証し、(整えた値, {項目: エラーの理由}) を返す。

    エラーは最初の1件で止めず、すべての項目について返す。
    契約番号の重複は、データベースを参照する必要があるため、ここでは検証しない。
    """
    # 確認済みの内容を再度検証するときは契約金額が数値のため、文字列にそろえる
    contract = {field: str(form.get(field, "")) for field in _INPUT_FIELDS}
    # ブラウザは改行を \r\n で送信する。文字数を正しく数えるため、先に \n へそろえる
    contract["note"] = contract["note"].replace("\r\n", "\n").replace("\r", "\n")
    contract = {field: value.strip() for field, value in contract.items()}

    results = {
        "number": _check_number(contract["number"]),
        "name": _check_text("契約名", contract["name"], 50),
        "customer": _check_text("お客様名", contract["customer"], 50),
        "service": _check_service(contract["service"]),
        "start_date": _check_date("開始日", contract["start_date"]),
        "end_date": _check_date("終了日", contract["end_date"]),
        "amount": _check_amount(contract["amount"]),
        "owner": _check_text("担当者", contract["owner"], 30),
        "note": _check_length("備考", contract["note"], 200),
    }
    errors = {field: message for field, message in results.items() if message}

    # 形式をそろえた日付は、文字列のままで前後を比較できる
    if not errors.keys() & {"start_date", "end_date"} and contract["end_date"] < contract["start_date"]:
        errors["end_date"] = "終了日は、開始日と同じ日か、それより後にしてください"
    if "amount" not in errors:
        contract["amount"] = int(contract["amount"])
    return contract, errors


def _check_number(value):
    if not value:
        return "契約番号を入力してください"
    if not _NUMBER_PATTERN.fullmatch(value):
        return "契約番号は、C-2027-001 の形式（半角）で入力してください"
    return None


def _check_text(label, value, max_length):
    if not value:
        return f"{label}を入力してください"
    return _check_length(label, value, max_length)


def _check_length(label, value, max_length):
    if len(value) > max_length:
        return f"{label}は、{max_length}文字以内で入力してください（現在{len(value)}文字）"
    return None


def _check_service(value):
    if value not in SERVICES:
        return f"サービス種類は、{'、'.join(SERVICES)}のいずれかを選択してください"
    return None


def _check_date(label, value):
    if not value:
        return f"{label}を入力してください"
    # fromisoformat だけでは 20270131 や 2027-W05-1 も通過するため、先に形式を確かめる
    if not _DATE_PATTERN.fullmatch(value):
        return f"{label}は、2027-01-31 の形式（半角）で入力してください"
    try:
        date.fromisoformat(value)
    except ValueError:
        return f"{label}は、実在する日付を入力してください"
    return None


def _check_amount(value):
    if not value:
        return "契約金額を入力してください"
    # 桁数の多い数字列は数値への変換で例外になるため、先に桁数を確かめる
    if not _AMOUNT_PATTERN.fullmatch(value):
        return "契約金額は、12桁以内の半角数字のみで入力してください（例：1200000）"
    if int(value) < 1:
        return "契約金額は、1以上にしてください"
    return None
