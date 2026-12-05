"""Thao tác file: xem trước, không ghi đè, không xóa hẳn, trả lại khi lỗi, hoàn tác an toàn, lệnh giọng."""
from pathlib import Path

import openpyxl
import pytest

from test_archive import dossier
from test_assistant import FakeTts
from vea.archive import ArchiveIndex
from vea.files import FileOp, FileOpError, FileOps, safe_name, standard_name
from vea.speech.assistant import Assistant
from vea.speech.commands import parse


@pytest.fixture
def kho(tmp_path):
    root = tmp_path / "kho"
    dossier(root / "a" / "ten lung tung.xlsx", 6, "Chiếu sáng: thôn A/B", [("1/QĐ", "01/01/2024", "X", "Y")])
    dossier(root / "a" / "Hồ sơ số 07 Dự án Đúng chuẩn.xlsx", 7, "Đúng chuẩn", [("2/QĐ", "01/01/2024", "X", "Y")])
    index = ArchiveIndex(tmp_path / "i.db")
    index.scan(root)
    return root, index, FileOps(root, tmp_path / "ops.jsonl")


def names(root):
    return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*.xlsx") if ".thung_rac" not in p.parts)


def test_standard_names_are_safe_and_bounded(tmp_path):
    assert safe_name('a<b>c: d/e\\f|g?h*"i. ') == "a b c d e f g h i"
    assert standard_name("6", "Dự án X", tmp_path) == "Hồ sơ số 06 Dự án X.xlsx"
    long = standard_name("123", "rất dài " * 60, tmp_path)
    assert len(str(tmp_path / long)) <= 256 and long.endswith(".xlsx")


def test_preview_rename_apply_undo(kho):
    root, index, ops = kho
    before = names(root)
    plan = ops.plan_standard_names(index, root)
    assert [Path(p.dst).name for p in plan] == ["Hồ sơ số 06 Dự án Chiếu sáng thôn A B.xlsx"] and names(root) == before   # xem trước
    assert ops.apply(plan) == 1 and "a/Hồ sơ số 06 Dự án Chiếu sáng thôn A B.xlsx" in names(root)
    assert ops.undo() == 1 and names(root) == before
    with pytest.raises(FileOpError, match="Không có"):
        ops.undo()


def test_never_overwrites_and_stays_inside_root(kho, tmp_path):
    root, _, ops = kho
    src = root / "a" / "ten lung tung.xlsx"
    with pytest.raises(FileOpError, match="đã có"):
        ops.plan_transfer([src], root / "a")
    with pytest.raises(FileOpError, match="Ngoài"):
        ops.plan_transfer([src], tmp_path)
    with pytest.raises(FileOpError, match="Ngoài"):
        ops.apply([FileOp("move", str(src), str(tmp_path / "x.xlsx"))])
    (root / "b").mkdir()
    (root / "b" / "đích.xlsx").write_bytes(b"cu")
    with pytest.raises(FileOpError, match="không ghi đè"):
        ops.apply([FileOp("copy", str(src), str(root / "b" / "đích.xlsx"))])
    assert (root / "b" / "đích.xlsx").read_bytes() == b"cu"


def test_failure_midway_rolls_back(kho, monkeypatch):
    root, _, ops = kho
    (root / "b").mkdir()
    files = [root / "a" / "ten lung tung.xlsx", root / "a" / "Hồ sơ số 07 Dự án Đúng chuẩn.xlsx"]
    plan = ops.plan_transfer(files, root / "b")
    before = names(root)
    import os
    real = os.rename
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] == 2:
            raise PermissionError("đang mở")
        real(a, b)

    monkeypatch.setattr("vea.files.ops.os.rename", flaky)
    with pytest.raises(FileOpError, match="Đã trả lại"):
        ops.apply(plan)
    assert names(root) == before and ops.last_batch() is None


def test_create_dossier_is_indexable_and_undo_goes_to_trash_unless_edited(kho):
    root, index, ops = kho
    op = ops.plan_new_dossier("700", "Đường liên thôn")
    ops.apply([op], {"number": "700", "project": "Đường liên thôn"})
    ws = openpyxl.load_workbook(op.dst).active
    assert ws["A1"].value == "HỒ SƠ SỐ: 700\nDự án: Đường liên thôn" and ws["E2"].value.startswith("Trích yếu") and ws["A3"].value == "01"
    with pytest.raises(FileOpError, match="Đã có"):
        ops.plan_new_dossier("700", "Đường liên thôn")
    wb = openpyxl.load_workbook(op.dst)
    wb.active["B3"] = "9/QĐ"
    wb.save(op.dst)
    with pytest.raises(FileOpError, match="đã được sửa"):
        ops.undo()
    assert Path(op.dst).exists()
    op2 = ops.plan_new_dossier("701", "Cầu")
    ops.apply([op2], {"number": "701", "project": "Cầu"})
    ops.undo()
    assert not Path(op2.dst).exists() and list((root / ".thung_rac").glob("*701*"))         # không xóa hẳn


def test_voice_create_and_undo_file(kho):
    root, index, ops = kho
    assert parse("tạo hồ sơ số bảy trăm dự án đường liên thôn").params == {"number": "700", "project": "đường liên thôn"}
    assert parse("hoàn tác file").name == "UNDO_FILE" and parse("hoàn tác").name == "UNDO"
    opened, tts = [], FakeTts()
    a = Assistant(None, tts, None, archive=index)
    a.file_ops, a.open_file = (lambda: ops), opened.append
    r = a.handle_text("tạo hồ sơ số bảy trăm dự án đường liên thôn", "command")
    assert r.kind == "confirm" and not names(root).count("Hồ sơ mới/Hồ sơ số 700 Dự án Đường liên thôn.xlsx")
    r = a.handle_text("đồng ý", "command")
    assert r.speak == "Đã tạo hồ sơ số 700." and opened and "Hồ sơ mới/Hồ sơ số 700 Dự án Đường liên thôn.xlsx" in names(root)
    a.handle_text("hoàn tác file", "command")
    assert a.handle_text("đồng ý", "command").speak == "Đã hoàn tác thao tác trên 1 file."
    assert not any("700" in n for n in names(root))
    a.close()


def test_without_archive_folder_nothing_happens():
    a = Assistant(None, FakeTts(), None)
    r = a.handle_text("tạo hồ sơ số 5 dự án x", "command")
    assert r.kind == "error" and "Chưa chọn thư mục" in r.speak
    a.close()
