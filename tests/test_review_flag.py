from datetime import date

from src.review_flag import opposing_passages, stale_conflict_date, stale_support


def passage(status, relevance, supported, refuted, url="https://a.vn/1"):
    return {"status": status, "relevance": relevance, "url": url,
            "verifier_probabilities": {"SUPPORTED": supported, "REFUTED": refuted, "NOT_ENOUGH_INFO": 0.0}}


def response(label, *assessed):
    return {"verdict": {"label": label}, "retrieval": {"assessed": list(assessed)}}


WEAK = passage("supports", 0.70, 0.85, 0.13)
STRONG = passage("conflicts", 0.81, 0.01, 0.99, "https://b.vn/2")


def test_flags_single_weak_support_against_stronger_conflict():
    assert opposing_passages(response("SOURCE_FOUND", WEAK, passage("conflicts", 0.6, 0.1, 0.8), STRONG)) == [STRONG]


def test_no_flag_when_support_is_stronger_or_from_two_articles_or_other_label():
    assert not opposing_passages(response("SOURCE_FOUND", passage("supports", 0.95, 0.95, 0.0), STRONG))
    assert not opposing_passages(response("SOURCE_FOUND", WEAK, passage("supports", 0.7, 0.8, 0.1, "https://c.vn/3"), STRONG))
    assert not opposing_passages(response("SOURCE_CONFLICT", STRONG))
    assert not opposing_passages(response("SOURCE_FOUND", WEAK))


def test_passages_without_verifier_do_not_crash():
    plain = {"status": "supports", "relevance": 0.7, "url": "u", "verifier_probabilities": None}
    assert not opposing_passages(response("SOURCE_FOUND", plain))


def test_stale_conflict_uses_newest_conflicting_article():
    today = date(2026, 12, 15)
    old, newer = dict(STRONG, published_at="2026-11-18"), dict(STRONG, published_at="2026-12-03")
    assert stale_conflict_date(response("SOURCE_CONFLICT", old, newer), today) == date(2026, 12, 3)
    assert stale_conflict_date(response("SOURCE_CONFLICT", old, dict(STRONG, published_at="2026-12-14")), today) is None
    assert stale_conflict_date(response("SOURCE_CONFLICT", dict(STRONG, published_at=None)), today) is None
    assert stale_conflict_date(response("SOURCE_FOUND", old), today) is None


def test_stale_support_only_for_relative_time_claims():
    today = date(2026, 12, 16)
    old = dict(WEAK, published_at="2023-03-01")
    undated = dict(WEAK, published_at=None)
    fresh = dict(WEAK, published_at="2026-12-15")
    assert stale_support("Giá xăng giảm từ chiều nay", response("SOURCE_FOUND", old), today) == (True, date(2023, 3, 1))
    assert stale_support("Giá xăng giảm hôm nay", response("SOURCE_FOUND", undated), today) == (True, None)
    assert stale_support("Giá xăng giảm hôm nay", response("SOURCE_FOUND", old, fresh), today) == (False, None)
    assert stale_support("Ông A hiện nay là chủ tịch", response("SOURCE_FOUND", dict(WEAK, published_at="2026-12-01")), today) == (False, None)
    assert stale_support("Từ 1/7/2025 còn 34 tỉnh", response("SOURCE_FOUND", old), today) == (False, None)
    assert stale_support("Giá xăng giảm hôm nay", response("SOURCE_CONFLICT", old), today) == (False, None)


def test_stale_conflict_notice_only_for_claims_about_now():
    from src.source_view import summarize

    old = dict(STRONG, published_at="2025-03-07")
    data = response("SOURCE_CONFLICT", old)
    data.setdefault("queries", [])
    data["verdict"].setdefault("label_text", "x")
    data["verdict"].setdefault("explanation", "x")
    data["verdict"].setdefault("independent_sources", [])
    data["verdict"].setdefault("confidence", 0.5)
    today = date(2026, 12, 17)
    assert not summarize("Bộ Y tế khuyến cáo uống nước chanh chữa ung thư.", data, today=today)["notices"]
    assert summarize("Hôm nay Bộ Y tế khuyến cáo uống nước chanh.", data, today=today)["notices"]
