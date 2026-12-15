"""Đoạn chỉ được "xác nhận" khi bài của nó có ngày và tên riêng mà claim nêu."""

from src.schemas import Evidence, RetrievedEvidence
from src.source_attribution import AttributionThresholds, SourceAttributionPipeline

ARTICLE = [
    "Fox News ngày 20/11 cho biết trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu.",
    "Lãnh đạo Hạ viện chưa bình luận về số liệu này.",
]


class _Retriever:
    def search(self, claim, top_k=3):
        return [RetrievedEvidence(Evidence(document_id="web-a", passage_id="web-a-p1", content=ARTICLE[0],
                                           source="Báo", url="https://vnexpress.net/a.html"), 0.9)]

    def article_passages(self, document_id):
        return ARTICLE


class _Scorer:
    def score(self, claim, passages):
        return [0.9] * len(passages)


class _AlwaysSupports:
    def predict_probabilities_batch(self, claim, evidences):
        return [[0.95, 0.03, 0.02]] * len(evidences)


def label(claim, **options):
    return SourceAttributionPipeline(_Retriever(), _Scorer(), _AlwaysSupports(),
                                     AttributionThresholds(relevance=0.55, support=0.6), **options).run(claim).label


def test_date_absent_from_article_blocks_support():
    claim = "Trong ngày 25/11, trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    only_missing = "Từ tháng 8, trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    assert label(only_missing) == "SOURCE_FOUND"
    assert label(only_missing, require_claim_dates=True) != "SOURCE_FOUND"
    assert label(claim, require_claim_dates=True) != "SOURCE_FOUND"


def test_entity_absent_from_whole_article_is_a_mismatch():
    claim = "Theo Ba Lan ngày 20/11, trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    assert label(claim) == "SOURCE_FOUND"
    assert label(claim, require_claim_entities=True) == "SOURCE_CONFLICT"


def test_entity_elsewhere_in_article_keeps_support():
    claim = "Lãnh đạo Hạ Viện nói trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    assert label(claim, require_claim_entities=True, require_claim_dates=True) == "SOURCE_FOUND"


def test_name_matching_ignores_punctuation_and_needs_the_words_in_order():
    from src.source_attribution import name_in_text

    assert name_in_text("Jack Ma Mã Vân", "Tỉ phú Jack Ma (Mã Vân), người sáng lập Alibaba")
    assert name_in_text("Lộc Ninh", "xã Lộc Ninh.")
    assert not name_in_text("Hàn Quốc", "Ông Nguyễn Quốc Hội nói về Cửa Hàn")


def test_country_name_is_not_required():
    claim = "Tại Việt Nam, trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    assert label(claim, require_claim_entities=True) == "SOURCE_FOUND"


def test_bare_year_is_not_required():
    """Báo thường không nhắc lại năm ("bão số 3 năm 2024")."""
    claim = "Trong năm 2026, trung bình 23 nghị sĩ vắng mặt tại mỗi cuộc bỏ phiếu."
    assert label(claim, require_claim_dates=True) == "SOURCE_FOUND"
