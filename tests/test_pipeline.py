from pathlib import Path

import pytest

from src.pipeline import FactCheckingPipeline


def test_pipeline_returns_evidence_and_valid_label():
    root = Path(__file__).parents[1]
    pipeline = FactCheckingPipeline(str(root / "data/evidence/sample_evidence.jsonl"))
    result, evidence = pipeline.run("Có thay đổi lịch học trên phạm vi toàn quốc")
    assert result.label in {"SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"}
    assert len(evidence) == 3


def test_pipeline_rejects_blank_claim():
    root = Path(__file__).parents[1]
    pipeline = FactCheckingPipeline(str(root / "data/evidence/sample_evidence.jsonl"))
    with pytest.raises(ValueError, match="không được để trống"):
        pipeline.run("   ")


def test_rule_based_nei_has_no_citation():
    from src.fact_checker import RuleBasedFactChecker
    from src.schemas import Evidence, RetrievedEvidence

    item = RetrievedEvidence(Evidence(document_id="d", passage_id="p", content="Thời tiết đẹp", source="s", url="https://a.vn"), 1.0)
    result = RuleBasedFactChecker().verify("Giá vàng tăng mạnh tại Hà Nội", [item])
    assert result.label == "NOT_ENOUGH_INFO" and result.evidence_ids == []
