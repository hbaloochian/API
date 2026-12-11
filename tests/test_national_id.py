"""تست‌های واحد الگوریتم اعتبارسنجی کد ملی ایران."""
import sys
from pathlib import Path

# اجازه import از ریشه پروژه
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import is_valid_iranian_national_id, normalize_national_id


def test_normalize_persian_digits():
    assert normalize_national_id("۰۰۱۳۵۴۲۴۱۹") == "0013542419"
    assert normalize_national_id("  0013542419  ") == "0013542419"
    assert normalize_national_id(None) == ""


def test_valid_national_ids():
    # چند کد ملی نمونه معتبر (الگوریتم استاندارد)
    valid = [
        "0013542419",
        "0499370899",
        "0079028748",
    ]
    for nid in valid:
        assert is_valid_iranian_national_id(nid), f"expected valid: {nid}"


def test_invalid_length():
    assert not is_valid_iranian_national_id("123")
    assert not is_valid_iranian_national_id("12345678901")
    assert not is_valid_iranian_national_id("")


def test_all_same_digits():
    assert not is_valid_iranian_national_id("0000000000")
    assert not is_valid_iranian_national_id("1111111111")
    assert not is_valid_iranian_national_id("9999999999")


def test_bad_checksum():
    # تغییر رقم کنترل یک کد معتبر
    assert not is_valid_iranian_national_id("0013542410")
    assert not is_valid_iranian_national_id("0013542418")


def test_non_digit():
    assert not is_valid_iranian_national_id("abcdefghij")
    assert not is_valid_iranian_national_id("00135a2419")
