# Phép đo bổ sung cho báo cáo (mục 5.5)

Chạy ngày 15/12/2026, 0 credit Tavily. Kết quả: `outputs/metrics/bao_cao_bo_sung/`.

Chuẩn bị: `git worktree add --detach D:/vfc_dev origin/dev` (commit 0b578f0), tạo `D:/vfc_exp/out`, tải shard
`data/train-00000-of-00029-64c4b5d20df8ef78.parquet` của `bkai-foundation-models/BKAINewsCorpus` (1,2 GB) thành `D:/vfc_exp/s0.parquet`.
Đường dẫn trong script là đường dẫn cố định của máy đã chạy; máy khác phải sửa `D:/vfc_dev`, `D:/vfc_exp` và
`D:/Vietnamese_Fact_Checking`. Bước 2 cần `.cache/realworld_web_snapshot_v2.jsonl` và `.cache/realdev_web_snapshot_v2.jsonl`:
hai file chứa nội dung bài báo nên không có trong git, xin nhóm để chạy lại. Thiếu chúng chỉ chạy được bước 1.

1. `openworld.py --levels 0,10000,50000,200000 --e2e 0,50000,200000`: kho mở rộng, ViFactCheck dev.
2. `dates.py`, rồi `webgate.py all`: 300 + 70 phát biểu thực tế (phát lại snapshot trong `.cache`), và neo thời gian trên 61 phát biểu dev.
3. `ci.py`: khoảng tin cậy bootstrap ghép cặp 2.000 lần, Wilson.

Không chỉnh cấu hình theo các kết quả này. RT-V2 đã chấm tập 300 từ ngày 15/12/2026, nên từ nay tập này không còn là tập chưa dùng.
