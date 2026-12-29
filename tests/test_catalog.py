"""Mẫu mục lục: học từ bảng, khớp tiêu đề, dựng dòng mới, soát lỗi. Dữ liệu giả."""
import json
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from vea.catalog import Column, Schema, build_row, check_rows, find_header, learn_schema
from vea.catalog.learn import clean_header

LIB = json.loads((Path(__file__).resolve().parents[1] / "data" / "ocr_rules" / "thu_vien_truong.json").read_text(encoding="utf-8"))["fields"]
HEAD8 = ["STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả \nvăn bản", "Trích yếu nội dung văn bản", "Số lượng bản", "Hộp số", "Ghi chú"]


def make_rows(n=40, seed=1):
    rng = random.Random(seed)
    rows = []
    for i in range(1, n + 1):
        has_no = rng.random() < 0.4
        rows.append([str(i), f"{rng.randint(1, 900)}/QĐ-UBND" if has_no else "", f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2022",
                     "Ủy ban nhân dân huyện Bắc Sơn" if rng.random() < 0.6 else "Sở Tài nguyên và Môi trường",
                     rng.choice(["Hồ sơ đấu giá", "Quyết định", "Tờ trình"]) + f" số {i}",
                     rng.choice(["01", "01", "01", "02"]), "", rng.choice(["Bản gốc", "Bản gốc", "Bản gốc", "Bản chính", "Bản photo"])])
    return rows


def learn(headers=HEAD8, rows=None):
    return learn_schema([clean_header(h) for h in headers], rows or make_rows(), LIB)


def by_id(schema):
    return {c.id: c for c in schema.columns}


def test_learns_types_defaults_and_fill_from_a_real_shaped_table():
    schema, notes = learn()
    c = by_id(schema)
    assert c["stt"].type == "serial"
    assert c["so_ky_hieu"].field_id == "so_ky_hieu" and "scan" in c["so_ky_hieu"].fill
    assert c["ngay"].type == "date" and c["tac_gia"].field_id == "tac_gia" and c["trich_yeu"].field_id == "trich_yeu"
    assert c["so_luong_ban"].type == "int" and c["so_luong_ban"].pad == 2 and c["so_luong_ban"].default == "01"
    assert c["ghi_chu"].type == "choice" and c["ghi_chu"].default == "Bản gốc" and "Bản photo" in c["ghi_chu"].choices
    assert "hop_so" in c and any("Hộp số" in n for n in notes)            # cột chưa biết: nói rõ sẽ để trống
    assert schema.style.get("abbreviate") is False                        # mục lục viết đủ “Ủy ban nhân dân”


def test_header_row_is_found_below_title_rows():
    grid = [["MỤC LỤC HỒ SƠ", "", "", ""], ["", "", "", ""], HEAD8[:4], ["1", "a", "b", "c"]]
    assert find_header(grid) == 2


# ---- 10 biến thể mà một cơ quan khác có thể dùng
def variants():
    base = [list(r) for r in make_rows()]
    out = {}
    out["đổi tên cột"] = (["TT", "Số hiệu", "Ngày ban hành", "Cơ quan ban hành", "Trích yếu", "Số lượng", "Hộp số", "Ghi chú"], base)
    out["đổi thứ tự"] = ([HEAD8[i] for i in (0, 4, 3, 2, 1, 7, 5, 6)], [[r[i] for i in (0, 4, 3, 2, 1, 7, 5, 6)] for r in base])
    out["thêm cột Số tờ"] = (HEAD8[:5] + ["Số tờ"] + HEAD8[5:], [r[:5] + [str(random.Random(i).randint(1, 30))] + r[5:] for i, r in enumerate(base)])
    out["thiếu Hộp số"] = ([h for h in HEAD8 if h != "Hộp số"], [r[:6] + r[7:] for r in base])
    out["thiếu Số lượng và Hộp số"] = ([h for h in HEAD8 if h not in ("Số lượng bản", "Hộp số")], [r[:5] + r[7:] for r in base])
    out["tiêu đề viết hoa không dấu"] = (["STT", "SO KY HIEU", "NGAY THANG", "TAC GIA", "TRICH YEU", "SO LUONG BAN", "HOP SO", "GHI CHU"], base)
    out["tiêu đề xuống dòng"] = (["STT", "Số,\nký hiệu\nvăn bản", "Ngày\ntháng", "Tác giả", "Trích yếu\nnội dung", "Số lượng\nbản", "Hộp số", "Ghi chú"], base)
    out["thêm Thời hạn bảo quản"] = (HEAD8 + ["Thời hạn bảo quản"], [r + ["Vĩnh viễn"] for r in base])
    out["ít cột (4 cột)"] = (HEAD8[:5], [r[:5] for r in base])
    out["số thứ tự gọi là Số TT"] = (["Số TT"] + HEAD8[1:], base)
    return out


@pytest.mark.parametrize("name", list(variants()))
def test_variant_tables_match_or_report_clearly(name):
    headers, rows = variants()[name]
    schema, notes = learn(headers, rows)
    ids = {c.field_id for c in schema.columns}
    # mọi cột của bảng đều thành cột trong mẫu; các trường quen thuộc có mặt trong bảng đều được nhận ra
    assert len(schema.columns) == len([h for h in headers if h.strip()])
    flat = " ".join(clean_header(h).lower() for h in headers)
    for fid, hint in (("so_ky_hieu", ("số", "so ")), ("ngay", ("ngày", "ngay")), ("tac_gia", ("tác giả", "cơ quan", "tac gia")), ("trich_yeu", ("trích yếu", "trich yeu"))):
        if any(h in flat for h in hint):
            assert fid in ids, f"{name}: không nhận ra {fid}"
    assert any(c.type == "serial" for c in schema.columns), f"{name}: không nhận ra cột số thứ tự"
    # khớp lại chính tiêu đề của bảng
    matched = schema.match_headers([clean_header(h) for h in headers])
    assert len(matched) == len(schema.columns)
    assert len(set(matched.values())) == len(matched)                     # mỗi tiêu đề chỉ dùng một lần


def test_unrecognised_columns_are_reported_not_guessed():
    schema, notes = learn(["STT", "Màu sắc lạ", "Ngày tháng văn bản"], [[str(i), f"x{i % 9}", "01/02/2022"] for i in range(1, 15)])
    assert by_id(schema)["mau_sac_la"].field_id == "" and by_id(schema)["mau_sac_la"].fill[-1] == "voice"
    assert any("Màu sắc lạ" in n for n in notes)


def test_schema_roundtrip_and_validation(tmp_path):
    schema, _ = learn()
    schema.save(tmp_path / "m.json")
    assert Schema.load(tmp_path / "m.json").to_dict() == schema.to_dict()
    with pytest.raises(ValueError):
        Column(id="a", label="A", type="lạ")
    with pytest.raises(ValueError):
        Column(id="a", label="A", fill=["đoán"])


# ---- dựng dòng mới
def sv(value, status="ok", reasons=()):
    return NS(value=value, status=status, reasons=list(reasons))


def test_build_row_uses_scan_previous_default_and_serial_without_guessing():
    schema, _ = learn()
    schema.column("ghi_chu").fill = ["previous", "default", "voice"]                 # như bảng thật: 80% dòng giống dòng trên
    schema.column("so_luong_ban").fill = ["previous", "default", "voice"]
    previous = {"stt": "41", "ghi_chu": "Bản photo", "so_luong_ban": "02", "tac_gia": "X"}
    row = build_row(schema, {"so_ky_hieu": sv("12/QĐ-UBND"), "ngay": sv("05/12/2024", "review", ["một khung"]), "tac_gia": sv("")}, previous)
    c = row.cells
    assert c["stt"].value == "42" and c["stt"].source == "serial"
    assert c["so_ky_hieu"].value == "12/QĐ-UBND" and not c["so_ky_hieu"].review
    assert c["ngay"].review and "một khung" in c["ngay"].note
    assert c["tac_gia"].value == "" and c["tac_gia"].source == "empty"      # quét trống, không có “như dòng trên” → để trống
    assert c["ghi_chu"].value == "Bản photo" and c["ghi_chu"].source == "previous"
    assert c["so_luong_ban"].value == "02"
    assert c["hop_so"].value == "" and c["hop_so"].source == "empty"
    first = build_row(schema, {}, None).cells                                  # bảng chưa có dòng nào
    assert first["stt"].value == "1" and first["ghi_chu"].value == "Bản gốc" and first["so_luong_ban"].value == "01"


def test_scanned_int_is_padded_like_the_table():
    schema = Schema("m", [Column("n", "Số lượng", type="int", field_id="n", fill=["scan"], pad=2)])
    assert build_row(schema, {"n": sv("3")}, None).cells["n"].value == "03"


# ---- soát lỗi
def test_check_rows_reports_real_problems_only():
    schema, _ = learn()
    rows = [{"stt": "1", "ngay": "05/12/2024", "so_luong_ban": "01", "ghi_chu": "Bản gốc", "so_ky_hieu": "12/QĐ"},
            {"stt": "3", "ngay": "31/02/2024", "so_luong_ban": "một", "ghi_chu": "Bản góc", "so_ky_hieu": "12/qđ"},
            {"stt": "4", "ngay": "", "so_luong_ban": "", "ghi_chu": "", "so_ky_hieu": ""}]
    kinds = {(i.row, i.kind) for i in check_rows(schema, rows)}
    assert kinds == {(1, "serial"), (1, "date"), (1, "int"), (1, "choice"), (1, "duplicate")}
    clean = [{"stt": str(i), "ngay": "01/02/2022", "so_luong_ban": "01", "ghi_chu": "Bản gốc"} for i in range(1, 6)]
    assert check_rows(schema, clean) == []


def test_catalog_package_does_not_pull_excel_ui_speech_or_ai():
    code = ("import sys, vea.catalog; bad=[m for m in sys.modules if m.split('.')[:2] in "
            "(['vea','excel'],['vea','ui'],['vea','speech'],['vea','ai'])]; print(bad)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1])
    assert out.stdout.strip() == "[]", out.stdout + out.stderr
