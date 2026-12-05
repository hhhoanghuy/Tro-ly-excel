"""Công cụ cho AI, gắn với kho hồ sơ và Excel đang mở. Tất cả là đọc, trừ `de_xuat_lenh` (chỉ ghi nhận, không thực thi)."""
from __future__ import annotations

from dataclasses import asdict

from .agent import AiTool

S = {"type": "string"}


def build_tools(bot) -> list[AiTool]:
    """`bot` là Assistant: dùng bot.archive, bot.excel, bot.propose_command."""

    def need_archive():
        if bot.archive is None or not bot.archive.stats()["documents"]:
            raise ValueError("Chưa có chỉ mục kho hồ sơ.")
        return bot.archive

    def brief(h) -> dict:
        d = asdict(h)
        d.pop("path")
        return {k: v for k, v in d.items() if v}

    def search(tu_khoa: str) -> list[dict]:
        return [brief(h) for h in need_archive().search_documents(tu_khoa, limit=25)]

    def dossiers(ten: str) -> list[dict]:
        return [{"so_ho_so": h.dossier, "ten": h.title, "so_van_ban": h.trich_yeu.rsplit("(", 1)[-1].rstrip(")")}
                for h in need_archive().search_dossiers(ten, limit=25)]

    def documents(so_ho_so: str) -> dict:
        return need_archive().dossier_documents(so_ho_so)

    def boxes(ten_ho_so: str) -> list[dict]:
        return [asdict(b) for b in need_archive().find_boxes(ten_ho_so)]

    def check(so_ho_so: str = "") -> dict:
        from ..reports import check_archive
        r = check_archive(need_archive(), so_ho_so or None)
        return {"so_ho_so_kiem_tra": len(r.dossiers), "tong_loi": dict(r.counts()),
                "vi_du": [{"ho_so": i.dossier, "dong": i.row, "loai": i.kind, "chi_tiet": i.detail} for i in r.issues[:40]]}

    def sheet(tu_dong: int = 1) -> dict:
        t = bot.excel.submit(lambda c: c.table()).result(timeout=30)
        rows = [{"dong": t.excel_row(r), **{k: v for k, v in t.record(r).items() if v}} for r in range(len(t.rows))
                if t.excel_row(r) >= tu_dong]
        active = bot.excel.submit(lambda c: c.state()).result(timeout=30)
        return {"file": active.active_workbook, "sheet": t.sheet, "o_dang_chon": active.active_cell, "tieu_de": t.headers,
                "tong_so_dong": len(t.rows), "dong": rows[:120]}

    return [
        AiTool("tim_van_ban", "Tìm văn bản trong toàn bộ kho hồ sơ theo từ khóa (số hiệu, trích yếu, tác giả, năm).",
               {"tu_khoa": S}, ["tu_khoa"], search),
        AiTool("tim_ho_so", "Tìm hồ sơ/dự án theo tên.", {"ten": S}, ["ten"], dossiers),
        AiTool("xem_ho_so", "Liệt kê các văn bản của một hồ sơ theo số hồ sơ.", {"so_ho_so": S}, ["so_ho_so"], documents),
        AiTool("tim_hop", "Tra số hộp của một hồ sơ theo tên (từ file danh mục).", {"ten_ho_so": S}, ["ten_ho_so"], boxes),
        AiTool("kiem_tra_loi", "Kiểm tra lỗi mục lục (trùng/thiếu số, ngày sai, thiếu trích yếu). Để trống so_ho_so = toàn kho.",
               {"so_ho_so": S}, [], check),
        AiTool("doc_sheet_dang_mo", "Đọc bảng trong sheet Excel đang mở (tối đa 120 dòng, từ dòng tu_dong).",
               {"tu_dong": {"type": "integer"}}, [], sheet),
        AiTool("de_xuat_lenh",
               "Đề xuất MỘT lệnh thao tác trên Excel đang mở, đúng cú pháp lệnh giọng nói, ví dụ: 'đến dòng 40', "
               "'chuyển số thứ tự 17 xuống 18', 'sửa thành Bản gốc', 'xóa ô', 'mở kết quả 1'. Ứng dụng sẽ hỏi người dùng trước khi sửa dữ liệu.",
               {"lenh": S}, ["lenh"], bot.propose_command),
    ]
