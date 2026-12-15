from scripts.build_verifier_v7_data import filter_pairs, grams


def row(premise, hypothesis, label="entailment"):
    return {"uid": "x", "premise": premise, "hypothesis": hypothesis, "label": label}


def test_filter_pairs_drops_leaks_duplicates_and_conflicts():
    leaked = "Ngày 3/4 Tổng cục Du lịch tổ chức tọa đàm tại Sầm Sơn"
    clean = row("Giá vàng trong nước sáng nay tăng thêm hai triệu đồng", "Giá vàng tăng")
    held = row("Câu này nằm trong phần kiểm tra của bộ dữ liệu", "Có câu kiểm tra")
    rows = [clean, dict(clean), row(leaked, "Có tọa đàm"), held,
            row("Một câu khác hẳn về thời tiết miền Bắc", "Trời lạnh"),
            row("Một câu khác hẳn về thời tiết miền Bắc", "trời lạnh.", "contradiction")]
    kept, dropped = filter_pairs(rows, {"dev": grams("Mở đầu. " + leaked.upper() + ", Thanh Hóa.")},
                                 {"câu này nằm trong phần kiểm tra của bộ dữ liệu"})
    assert kept == [clean]
    assert dropped == {"duplicate": 1, "overlap_dev": 1, "premise_in_vianli_dev_test": 1, "conflicting_labels": 2}
