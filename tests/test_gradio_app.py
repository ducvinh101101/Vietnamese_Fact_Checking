"""app_gradio_nguon.py: dựng được giao diện và trả đúng kết luận kiểm tra nguồn với pipeline nhỏ (không cần model)."""

import os

import pytest

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # không gọi api.gradio.app khi chạy test
pytest.importorskip("gradio")

import app_gradio_nguon
from src.hybrid_retriever import HybridSourceRetriever
from src.schemas import Evidence
from src.source_attribution import AttributionThresholds, SourceAttributionPipeline
from src.source_reranker import LexicalSourceScorer

CORPUS = [Evidence(document_id="d1", passage_id="d1-p1", source="Tuổi Trẻ", url="https://tuoitre.vn/b",
                   domain="tuoitre.vn", source_type="news",
                   content="Giá xăng RON 95 giảm 500 đồng mỗi lít từ chiều nay. Liên Bộ điều hành.")]


class Fixed:
    def __init__(self, vector):
        self.vector = vector

    def predict_probabilities_batch(self, claim, evidences):
        return [list(self.vector) for _ in evidences]


@pytest.fixture
def fake(monkeypatch):
    built = []

    def pipeline(engine):
        built.append(engine)
        vector = [1.0, 0.0, 0.0]
        return SourceAttributionPipeline(HybridSourceRetriever(CORPUS, window=1), LexicalSourceScorer(), Fixed(vector),
                                         AttributionThresholds(relevance=0.3, support=0.8))

    monkeypatch.setattr(app_gradio_nguon, "pipeline", pipeline)
    return built


def test_ui_builds():
    assert app_gradio_nguon.build_ui() is not None


def test_source_found_with_phobert_shows_probabilities(fake):
    main, assessed, queries = app_gradio_nguon.check("Giá xăng RON 95 giảm 500 đồng mỗi lít", next(iter(app_gradio_nguon.ENGINES)))
    assert fake == ["phobert"]
    assert "Có nguồn xác nhận" in main and "tuoitre.vn" in main and "Mở bài gốc" in main
    assert "Xác nhận 1.00" in main and "Gemma 4 chấm" not in main
    assert "Xác nhận" in assessed and queries.startswith("- `")


def test_gemma_shows_labels_and_requires_key(fake, monkeypatch):
    monkeypatch.setattr(app_gradio_nguon, "gemma_available", lambda: False)
    main, *_ = app_gradio_nguon.check("Giá xăng RON 95 giảm 500 đồng mỗi lít", "Gemma 4 – Gemini API")
    assert "GEMINI_API_KEY" in main and fake == []
    monkeypatch.setattr(app_gradio_nguon, "gemma_available", lambda: True)
    main, *_ = app_gradio_nguon.check("Giá xăng RON 95 giảm 500 đồng mỗi lít", "Gemma 4 – Gemini API")
    assert fake == ["gemma"] and "Gemma 4 chấm: Xác nhận" in main and "Xác nhận 1.00" not in main


def test_no_source_shows_relevance_not_match(fake):
    main, *_ = app_gradio_nguon.check("Bộ Y tế khuyến cáo uống nước chanh chữa khỏi ung thư gan", next(iter(app_gradio_nguon.ENGINES)))
    assert "Không tìm thấy nguồn" in main and "Liên quan cao nhất" in main


def test_short_claim_is_rejected(fake):
    main, *_ = app_gradio_nguon.check("ngắn", next(iter(app_gradio_nguon.ENGINES)))
    assert "ít nhất 10 ký tự" in main and fake == []


def test_rt_v2_option_uses_same_pipeline_builder(fake):
    name = next(label for label, engine in app_gradio_nguon.ENGINES.items() if engine == "rt_v2")
    main, *_ = app_gradio_nguon.check("Giá xăng RON 95 giảm 500 đồng mỗi lít", name)
    assert fake == ["rt_v2"] and "Có nguồn xác nhận" in main
