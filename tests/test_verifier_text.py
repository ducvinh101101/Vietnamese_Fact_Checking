"""Chuẩn hóa cách viết ngày trước khi đưa cặp claim–đoạn vào verifier."""

import pytest

from src.verifier_text import NormalizingVerifier, canonical_dates


@pytest.mark.parametrize("raw, expected", [
    ("Sáng 21.11, tại Đà Nẵng", "Sáng 21/11, tại Đà Nẵng"),
    ("đêm 20 rạng sáng 21-11, phía Nga", "đêm 20 rạng sáng 21/11, phía Nga"),
    ("có hiệu lực từ ngày 1-7-2027.", "có hiệu lực từ ngày 1/7/2027."),
    ("kỷ niệm (22.11.1946 - 22.11.2026)", "kỷ niệm (22/11/1946 - 22/11/2026)"),
    ("ngày 05/08/2026", "ngày 5/8/2026"),
    ("ngày 21 tháng 11 năm 2026", "ngày 21/11/2026"),
    ("Ngày 2 tháng 9, lễ", "Ngày 2/9, lễ"),
])
def test_dates_get_one_format(raw, expected):
    assert canonical_dates(raw) == expected


@pytest.mark.parametrize("text", [
    "lượng khách tăng gấp 3-5 lần",
    "độ sâu từ 2,5-3m",
    "lãi suất 8-10% mỗi năm",
    "giá 12.5 triệu đồng",
    "tăng 1.200 tỷ USD",
    "tỉ số 2-1 nghiêng về Việt Nam",
    "quốc lộ 1.10 km",
    "ngày 35-13 không hợp lệ",
    "tháng 11 năm 2026",
])
def test_non_dates_are_untouched(text):
    assert canonical_dates(text) == text


def test_different_dates_stay_different():
    assert canonical_dates("ngày 21.11") != canonical_dates("ngày 22/11")


def test_wrapper_normalizes_both_sides():
    class Spy:
        def predict_probabilities_batch(self, claim, evidences):
            self.seen = (claim, evidences)
            return [[1.0, 0.0, 0.0]] * len(evidences)

    spy = Spy()
    assert NormalizingVerifier(spy).predict_probabilities_batch("Sáng 21.11", ["Sáng 21/11", "ngày 3-5-2026"]) == [[1.0, 0.0, 0.0]] * 2
    assert spy.seen == ("Sáng 21/11", ["Sáng 21/11", "ngày 3/5/2026"])
