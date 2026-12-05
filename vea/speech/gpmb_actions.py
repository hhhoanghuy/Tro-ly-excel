"""Lệnh cho hồ sơ GPMB: một hộ = một dòng, ô "Trích yếu" là danh mục giấy tờ nhiều dòng (xem text/gpmb.py).

- "thêm hộ <tên>": dòng trống ngay dưới hộ cuối; chép danh mục của hộ ngay trên (bỏ số hiệu, diện tích, xứ đồng; giữ số bản).
  Luôn hỏi trước; ghi STT + tên + danh mục cùng một nhóm, hoàn tác một lần.
- "diện tích 432", "xứ đồng Cửa Đình", "quyết định thu hồi số 5735", "bàn giao mặt bằng 9 bản": sửa đúng MỘT dòng trong ô,
  giữ nguyên cách viết các dòng khác. Mục đang trống thì ghi luôn; mục đã có giá trị thì hỏi trước. Đều hoàn tác được.
- "bỏ mục <mục>": luôn hỏi trước.
- "đọc hộ này", "hộ này còn thiếu gì": chỉ đọc.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..excel import NotFound, WriteBlocked
from ..excel.textutil import cell_address, normalize, parse_cell, to_text
from ..text import gpmb


@dataclass
class GpmbRow:
    book: str
    tab: str
    row: int
    address: str          # ô danh mục (Trích yếu)
    text: str
    name: str
    stt: str


def _short(label: str, words: int = 5) -> str:
    w = label.split()
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


def _speakable(text: str) -> str:
    """Đọc chữ viết tắt trong nhãn thành lời: "kèm theo BB thẩm định" → "kèm theo biên bản thẩm định"."""
    for a, b in (("QĐ", "quyết định"), ("BB", "biên bản"), ("TB", "thông báo"), ("UBND", "ủy ban")):
        text = re.sub(rf"\b{a}\b", b, text)
    return text


def _columns(t) -> tuple[int | None, int | None, int | None]:
    """(cột STT, cột tên hộ, cột danh mục) theo tiêu đề."""
    stt = name = text = None
    for i, h in enumerate(t.headers):
        k = normalize(h, tones=False)
        if stt is None and k.replace(" ", "") in ("stt", "sothutu", "sott", "tt"):
            stt = i
        elif name is None and any(x in k for x in ("tac gia", "ho ten", "ho va ten", "ten chu ho", "chu ho")):
            name = i
        elif text is None and "trich yeu" in k:
            text = i
    return stt, name, text


def _cells(c, t, cols, row, book, tab) -> list:
    return [c.read_cell(cell_address(row, t.first_col + i), book, tab) if i is not None else None for i in cols]


def gpmb_row(c, row: int | None = None) -> GpmbRow:
    """Chạy trong luồng Excel: hộ GPMB ở dòng đang chọn (hoặc `row`)."""
    st = c.state()
    book, tab = st.active_workbook, st.active_sheet
    if row is None:
        row = parse_cell(c.read_cell().address)[0]
    t = c.table(book, tab)
    cols = _columns(t)
    if cols[2] is None:
        raise NotFound("Bảng này không có cột Trích yếu nên không phải hồ sơ GPMB.")
    stt, name, text = _cells(c, t, cols, row, book, tab)
    value = text.value if isinstance(text.value, str) else ""
    if text.has_formula or not gpmb.is_gpmb(value):
        raise NotFound(f"Dòng {row} không phải một hộ GPMB (ô {text.address} không có danh mục giấy tờ).")
    return GpmbRow(book, tab, row, text.address, value, name.text if name else "", stt.text if stt else "")


class GpmbMixin:
    """Trộn vào Assistant (dùng self._x, self._ask, self._unchanged)."""

    # --- chỉ đọc
    def _do_gpmb_read(self, it):
        h = self._x(lambda c: gpmb_row(c))
        s = gpmb.summary(h.text)
        lines = gpmb.parse(h.text)
        parts = [f"Hộ {h.name or 'không tên'}, số thứ tự {h.stt or 'chưa có'}"]
        parts.append(f"Diện tích {s['area']} mét vuông" if s["area"] else "Chưa có diện tích")
        parts.append(f"xứ đồng {s['place']}" if s["place"] else "chưa có xứ đồng")
        if s["numbers"]:
            parts.append("Số hiệu: " + ", ".join(f"{_short(l, 4)} {n.split('/')[0]}" for l, n in s["numbers"]))
        missing = self._gpmb_missing(lines)
        parts.append(f"Còn {len(missing)} mục cần điền" if missing else "Đủ các mục")
        text = ". ".join([parts[0], f"{parts[1]}, {parts[2]}", *parts[3:]]) + "."
        return self._reply_gpmb(text, f"{text}\n" + "\n".join(f"– {m}" for m in missing))

    def _do_gpmb_missing(self, it):
        h = self._x(lambda c: gpmb_row(c))
        missing = self._gpmb_missing(gpmb.parse(h.text))
        if not missing:
            return self._reply_gpmb(f"Hộ {h.name} đã điền đủ các mục.")
        spoken = f"Hộ {h.name} còn {len(missing)} mục: " + "; ".join(_short(m, 4) for m in missing[:6]) + ("…" if len(missing) > 6 else ".")
        return self._reply_gpmb(spoken, f"Hộ {h.name} (dòng {h.row}) còn {len(missing)} mục:\n" + "\n".join(f"– {m}" for m in missing))

    @staticmethod
    def _gpmb_missing(lines: list[gpmb.Line]) -> list[str]:
        return gpmb.missing(lines)

    def _reply_gpmb(self, speak: str, display: str = ""):
        from .assistant import Reply, _clip
        return Reply("command", display=display or speak, speak=_clip(speak, 260))

    # --- sửa một dòng
    def _gpmb_line(self, h: GpmbRow, it) -> tuple[int, gpmb.Line] | str:
        lines = gpmb.parse(h.text)
        field = it.params["field"] if it.name == "GPMB_SET" else "item"
        if field in ("area", "place"):
            key = gpmb.AREA if field == "area" else gpmb.PLACE
            i = next((k for k, l in enumerate(lines) if l.key.startswith(key)), None)
            return (i, lines[i]) if i is not None else f"Hộ này không có dòng {'diện tích' if field == 'area' else 'xứ đồng'}."
        item = it.params["item"]
        i, alts = gpmb.find_line(lines, item)
        if i is None:
            if len(alts) == 1:
                return f"Hộ này không có mục “{item}”. Gần nhất là: {_short(alts[0], 8)}. Hãy nói đúng tên mục."
            if alts:
                parts = [_speakable(p) for p in gpmb.distinct_parts(alts[:4])]
                return f"Có {len(parts)} mục gần giống “{item}”: " + "; ".join(_short(p, 8) for p in parts) + ". Hãy nói rõ hơn."
            return f"Hộ này không có mục “{item}”."
        return i, lines[i]

    def _gpmb_write(self, h: GpmbRow, new_text: str, note: str, done: str):
        from .assistant import Reply
        res = self._x(lambda c: c.write_cell(new_text, h.address, kind="text", workbook=h.book, sheet=h.tab,
                                             confirm_overwrite=True, note=note))
        return Reply("command", display=f"{done} (ô {res.address}).", speak=done)

    def _do_gpmb_set(self, it):
        from .assistant import Reply
        h = self._x(lambda c: gpmb_row(c))
        found = self._gpmb_line(h, it)
        if isinstance(found, str):
            return Reply("error", display=found, speak=found)
        i, line = found
        field, value = it.params["field"], it.params["value"]
        try:
            if field == "area":
                new_raw, old, shown = gpmb.with_value(line, value), line.value, f"{value} mét vuông"
            elif field == "place":
                new_raw, old, shown = gpmb.with_value(line, value), line.value, value
            elif field == "number":
                new_raw, old, shown = gpmb.with_number(line, value), line.number, value
            else:
                new_raw, old, shown = gpmb.with_count(line, int(value)), (line.count if line.count != "0" else ""), f"{value} bản"
        except ValueError as e:
            return Reply("error", display=str(e), speak=str(e))
        new_text = gpmb.replace_line(h.text, i, new_raw)
        label = "diện tích" if field == "area" else "xứ đồng" if field == "place" else _short(line.label, 5)
        if new_text == h.text:
            s = f"{label} đã là {shown}."
            return Reply("command", display=s, speak=s)
        note = f"{label} của hộ {h.name}"
        done = f"Đã ghi {label}: {shown}."
        if not old.strip(" .:-"):
            return self._gpmb_write(h, new_text, note, done)          # mục đang trống: ghi luôn (hoàn tác được)
        check = self._unchanged(h.address, h.book, h.tab)
        return self._ask(f"{label} đang là {old.strip()}. Đổi thành {shown}?",
                         lambda: check() or self._gpmb_write(h, new_text, note, done))

    def _do_gpmb_remove(self, it):
        from .assistant import Reply
        h = self._x(lambda c: gpmb_row(c))
        found = self._gpmb_line(h, it)
        if isinstance(found, str):
            return Reply("error", display=found, speak=found)
        i, line = found
        new_text = gpmb.replace_line(h.text, i, None)
        check = self._unchanged(h.address, h.book, h.tab)
        label = _short(line.label, 6)
        return self._ask(f"Bỏ mục {label} khỏi hộ {h.name}?",
                         lambda: check() or self._gpmb_write(h, new_text, f"bỏ mục {label} của hộ {h.name}", f"Đã bỏ mục {label}."))

    # --- thêm hộ
    def _do_gpmb_add(self, it):
        from .assistant import Reply
        name = it.params["name"]
        plan = self._x(lambda c: _plan_add(c, name))
        prompt = (f"Thêm hộ {name} vào dòng {plan['row']}, số thứ tự {plan['stt'][0]}, "
                  f"danh mục {plan['items']} mục chép từ hộ {plan['from_name']}?")

        def go():
            again = self._x(lambda c: _plan_add(c, name, plan["book"], plan["tab"], plan["row"]))
            if again["fingerprint"] != plan["fingerprint"]:
                s = "Bảng đã thay đổi từ lúc hỏi nên tôi không thêm. Hãy ra lệnh lại."
                return Reply("error", display=s, speak=s)
            items = [(a, v, k) for a, v, k in plan["cells"]]
            self._x(lambda c: c.write_cells(items, workbook=plan["book"], sheet=plan["tab"], note=f"thêm hộ {name}"))
            self._x(lambda c: c.goto(plan["text_address"], plan["book"], plan["tab"]))
            s = f"Đã thêm hộ {name} ở dòng {plan['row']}. Hãy đọc diện tích và các số hiệu."
            return Reply("command", display=s, speak=s)

        return self._ask(prompt, go)


def _plan_add(c, name: str, book: str | None = None, tab: str | None = None, row: int | None = None) -> dict:
    """Chạy trong luồng Excel: chọn dòng trống và mẫu danh mục cho hộ mới. Không ghi gì."""
    if book is None:
        st = c.state()
        book, tab = st.active_workbook, st.active_sheet
    t = c.table(book, tab)
    cols = _columns(t)
    if None in cols:
        raise NotFound("Bảng này thiếu cột STT, Tác giả (tên hộ) hoặc Trích yếu nên không thêm hộ GPMB được.")
    if row is None:
        row = parse_cell(c.read_cell().address)[0]
        here = _cells(c, t, cols, row, book, tab)[2]
        if isinstance(here.value, str) and gpmb.is_gpmb(here.value):
            row += 1                                         # đang đứng ở hộ cuối: thêm vào dòng ngay dưới
    target = _cells(c, t, cols, row, book, tab)
    if any(x.formula for x in target):
        raise WriteBlocked(f"Dòng {row} đã có dữ liệu. Hãy chọn dòng trống ngay dưới hộ cuối cùng.")
    src = None
    for r in range(row - 1, max(t.first_row, row - 60) - 1, -1):
        v = _cells(c, t, (None, None, cols[2]), r, book, tab)[2].value
        if isinstance(v, str) and gpmb.is_gpmb(v):
            src = r
            break
    if src is None:
        raise NotFound(f"Không thấy hộ GPMB nào phía trên dòng {row} để lấy mẫu danh mục.")
    s_stt, s_name, s_text = _cells(c, t, cols, src, book, tab)
    stt = _next_stt(s_stt.value)
    template = gpmb.blank_template(s_text.value)
    a = [cell_address(row, t.first_col + i) for i in cols]
    return {"book": book, "tab": tab, "row": row, "from_name": s_name.text or f"dòng {src}", "stt": stt,
            "items": sum(1 for l in gpmb.parse(template) if l.is_item), "text_address": a[2],
            "cells": [(a[0], stt[0], stt[1]), (a[1], name, "text"), (a[2], template, "text")],
            "fingerprint": (src, s_text.value, s_stt.value, tuple(x.formula for x in target))}


def _next_stt(v) -> tuple:
    """STT kế tiếp, giữ kiểu của hộ trên: số → số; chữ "07" → "08"."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v) + 1, "number"
    s = to_text(v).strip().rstrip(".")
    if s.isdigit():
        return str(int(s) + 1).zfill(len(s)), "text"
    raise WriteBlocked(f"Số thứ tự của hộ trên (“{s}”) không phải số nên không tự đánh số được.")
