"""Dựng pipeline kiểm tra nguồn cho giao diện (Streamlit app.py và Gradio app_gradio_nguon.py dùng chung).

Ba lựa chọn cho bước chấm cuối, CÙNG một nhánh truy xuất (kho cục bộ cửa sổ 3 câu + web Tavily/RSS → rerank bằng
PhoBERT của chế độ kiểm tra nguồn) và cùng luật quyết định, nên khác biệt chỉ do mô hình chấm:
* ``phobert`` – PhoBERT do nhóm fine-tune cho kiểm tra nguồn (configs/source_attribution.yaml, hiện RT-V4);
* ``rt_v2``   – PhoBERT RT-V2 cũ (configs/config.yaml), để so sánh với model trước;
* ``gemma``   – Gemma 4 qua Gemini API (cần GEMINI_API_KEY).
"""

from __future__ import annotations

import os
from pathlib import Path
import re

from src.env_loader import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENGINES = ("phobert", "rt_v2", "gemma")


def model_name(model_path: str) -> str:
    """"models/rt_v4_augmented/best_model" → "RT-V4"."""
    match = re.search(r"rt_v(\d+)", model_path)
    return f"RT-V{match.group(1)}" if match else Path(model_path).parent.name


def legacy_model_path() -> str:
    import yaml

    with (ROOT / "configs" / "config.yaml").open(encoding="utf-8") as file:
        return yaml.safe_load(file)["verification"]["model_path"]


def build_legacy_verifier(config: dict | None = None):
    """RT-V2 cũ dưới dạng verifier từng đoạn (``predict_probabilities_batch``), cùng cách chuẩn hóa ngày như RT-V4."""
    from src.source_attribution_factory import build_verifier, load_config

    config = config or load_config()
    return build_verifier(dict(config, verifier=dict(config["verifier"], enabled=True, model_path=legacy_model_path())))


def engine_label(engine: str, config: dict | None = None) -> str:
    if engine == "rt_v2":
        return f"PhoBERT {model_name(legacy_model_path())} (model cũ)"
    if engine == "gemma":
        from src.llm_source_verifier import DEFAULT_MODEL

        model = os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        return f"Gemma 4 ({model})" if model.startswith("gemma-4") else f"LLM {model}"
    from src.source_attribution_factory import load_config

    config = config or load_config()
    return f"PhoBERT {model_name(config['verifier']['model_path'])}"


def gemma_available() -> bool:
    load_dotenv(ROOT / ".env")
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def build_source_pipeline(engine: str = "phobert", phobert=None, legacy=None, use_web: bool | None = None):
    """``phobert``: PhoBERT kiểm tra nguồn đã nạp (dùng chung mọi engine, luôn làm reranker);
    ``legacy``: RT-V2 đã nạp (chỉ cần cho engine ``rt_v2``); ``use_web``: None = theo config."""
    if engine not in ENGINES:
        raise ValueError(f"engine phải là một trong {ENGINES}")
    from src.source_attribution_factory import build_pipeline, build_verifier, load_config

    config = load_config()
    if phobert is None and config["verifier"].get("enabled"):
        phobert = build_verifier(config)
    if engine == "phobert":
        return build_pipeline(config, verifier=phobert, use_verifier=phobert is not None, use_web=use_web)
    if engine == "rt_v2":
        legacy = legacy if legacy is not None else build_legacy_verifier(config)
        return build_pipeline(config, verifier=legacy, use_verifier=True, scorer_verifier=phobert, use_web=use_web)
    from src.llm_source_verifier import GemmaSourceVerifier

    return build_pipeline(config, verifier=GemmaSourceVerifier(), use_verifier=True, scorer_verifier=phobert,
                          use_web=use_web)
