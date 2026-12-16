"""Ba mô hình chấm dùng CÙNG nhánh truy xuất và cùng reranker; chỉ verifier cuối khác."""

import src.source_attribution_factory as factory
import src.source_service as service


def test_every_engine_reranks_with_source_phobert(monkeypatch):
    calls = []
    monkeypatch.setattr(factory, "build_pipeline", lambda config, **kw: calls.append(kw) or kw)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    rt_v4, rt_v2 = object(), object()
    service.build_source_pipeline("phobert", phobert=rt_v4)
    service.build_source_pipeline("rt_v2", phobert=rt_v4, legacy=rt_v2)
    service.build_source_pipeline("gemma", phobert=rt_v4)
    assert calls[0]["verifier"] is rt_v4 and calls[0].get("scorer_verifier") is None  # reranker = verifier = RT-V4
    assert calls[1]["verifier"] is rt_v2 and calls[1]["scorer_verifier"] is rt_v4
    assert type(calls[2]["verifier"]).__name__ == "GemmaSourceVerifier" and calls[2]["scorer_verifier"] is rt_v4


def test_legacy_verifier_is_built_from_old_config(monkeypatch):
    seen = {}
    monkeypatch.setattr(factory, "build_verifier", lambda config: seen.update(config["verifier"]) or "v2")
    assert service.build_legacy_verifier() == "v2"
    assert seen["model_path"] == service.legacy_model_path() and "rt_v2" in seen["model_path"]
    assert seen["enabled"] is True
