"""Báo tiến trình từng bước của một lượt kiểm tra cho giao diện ("Đang tìm bài báo…", "Đang đối chiếu…").

Pipeline chỉ gọi ``report(text)``; không đăng ký gì thì không làm gì (CLI, test, script đánh giá không đổi).
Giao diện bọc lượt chạy trong ``reporting(callback)``. Callback gắn theo luồng: mỗi phiên Streamlit chạy ở luồng
riêng nên người này không thấy tiến trình của người khác.
"""

from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Callable, Iterator

_LOCAL = threading.local()


def report(text: str) -> None:
    callback = getattr(_LOCAL, "callback", None)
    if callback is not None:
        try:
            callback(text)
        except Exception:  # giao diện lỗi không được làm hỏng lượt kiểm tra
            pass


@contextmanager
def reporting(callback: Callable[[str], None]) -> Iterator[None]:
    previous = getattr(_LOCAL, "callback", None)
    _LOCAL.callback = callback
    try:
        yield
    finally:
        _LOCAL.callback = previous
