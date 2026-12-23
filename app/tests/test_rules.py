"""業務ルール（バリデーションと状態遷移）の単体テスト。"""

import pytest

from contracts_app.rules import (
    CAN_DELETE, CAN_EDIT, STATUSES, check_deletion, check_status_change, selectable_statuses,
    validate,
)
from helpers import valid_input

REQUIRED_FIELDS = {
    "number", "name", "customer", "service", "start_date", "end_date", "amount", "owner",
}


def validate_with(**values):
    """指定した項目以外は正しい値にして検証する。"""
    return validate(valid_input(**values))


def assert_valid(**values):
    contract, errors = validate_with(**values)
    assert errors == {}
    return contract


def assert_only_error(field, **values):
    """指定した項目だけがエラーになり、理由が空でないことを確認する。"""
    _, errors = validate_with(**values)
    assert errors.keys() == {field}
    assert errors[field]


# U-01
def test_number_accepts_valid_format():
    assert assert_valid(number="C-2099-001")["number"] == "C-2099-001"


# U-01
@pytest.mark.parametrize(
    "value",
    ["", "c-2099-001", "C-2099-01", "C-2099-0001", "C2099001", "C-２０９９-００１"],
)
def test_number_rejects_invalid_format(value):
    assert_only_error("number", number=value)


# U-02、U-03、U-04
@pytest.mark.parametrize(("field", "max_length"), [("name", 50), ("customer", 50), ("owner", 30)])
def test_required_text_length(field, max_length):
    for value in ("あ", "あ" * max_length):
        assert assert_valid(**{field: value})[field] == value
    for value in ("", " ", "　", "あ" * (max_length + 1)):
        assert_only_error(field, **{field: value})


# U-05
def test_note_length():
    for value in ("", "あ" * 200):
        assert assert_valid(note=value)["note"] == value
    assert_only_error("note", note="あ" * 201)


# U-06
def test_service_choices():
    for value in ("導入支援", "保守", "研修"):
        assert assert_valid(service=value)["service"] == value
    for value in ("", "開発"):
        assert_only_error("service", service=value)


# U-07
@pytest.mark.parametrize("value", ["2027-01-31", "2028-02-29"])
def test_dates_accept_existing_dates(value):
    contract = assert_valid(start_date=value, end_date=value)
    assert (contract["start_date"], contract["end_date"]) == (value, value)


# U-07
@pytest.mark.parametrize("field", ["start_date", "end_date"])
@pytest.mark.parametrize(
    "value",
    [
        "", "20270131", "2027-W05-1", "2027/01/31", "2027-1-31",
        "2027-02-29", "2027-02-30", "２０２７-０１-３１",
    ],
)
def test_dates_reject_invalid_values(field, value):
    assert_only_error(field, **{field: value})


# U-08
def test_end_date_must_not_be_before_start_date():
    for end_date in ("2027-03-01", "2027-03-02"):
        assert_valid(start_date="2027-03-01", end_date=end_date)
    assert_only_error("end_date", start_date="2027-03-01", end_date="2027-02-28")


# U-09
@pytest.mark.parametrize(("value", "amount"), [("1", 1), ("999999999999", 999999999999)])
def test_amount_accepts_one_to_twelve_digits(value, amount):
    assert assert_valid(amount=value)["amount"] == amount


# U-09。5000桁の数字は、桁数を確かめる前に数値へ変換すると例外になる
@pytest.mark.parametrize(
    "value",
    ["", "0", "1000000000000", "-1", "1.5", "1,000", "１００", "120万円", "9" * 5000],
    ids=lambda value: value[:15] or "empty",
)
def test_amount_rejects_invalid_values(value):
    assert_only_error("amount", amount=value)


# U-10
def test_surrounding_spaces_are_removed_before_validation():
    clean = valid_input(name="あ" * 50, customer="い" * 50, owner="う" * 30, note="え" * 200)
    expected, errors = validate(clean)
    assert errors == {}

    contract, errors = validate({field: f" 　{value}　 " for field, value in clean.items()})

    assert errors == {}
    assert contract == expected


# U-11
def test_note_newlines_are_counted_as_one_character():
    contract = assert_valid(note="あ" * 99 + "\r\n" + "い" * 100)
    assert contract["note"] == "あ" * 99 + "\n" + "い" * 100

    assert_only_error("note", note="あ" * 100 + "\r\n" + "い" * 100)


# U-12
def test_all_required_fields_are_reported_at_once():
    empty_values = dict.fromkeys(valid_input(), "")

    for form in (empty_values, {}):
        _, errors = validate(form)
        assert errors.keys() == REQUIRED_FIELDS
        assert all(errors.values())


# U-13
@pytest.mark.parametrize(
    ("current", "allowed"),
    [
        ("下書き", {"下書き", "確認中"}),
        ("確認中", {"下書き", "確認中", "確定"}),
        ("確定", set()),
    ],
)
def test_status_changes(current, allowed):
    assert set(selectable_statuses(current)) == allowed
    for new in (*STATUSES, "", "承認済み"):
        reason = check_status_change(current, new)
        if new in allowed:
            assert reason is None
        else:
            assert reason


# U-14
def test_editable_and_deletable_statuses():
    assert {status for status in STATUSES if status in CAN_EDIT} == {"下書き", "確認中"}
    assert {status for status in STATUSES if status in CAN_DELETE} == {"下書き"}
    assert {status for status in STATUSES if check_deletion(status) is None} == {"下書き"}
