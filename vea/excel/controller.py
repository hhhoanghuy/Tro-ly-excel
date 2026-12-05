"""Điều khiển Excel đang chạy qua COM (pywin32).

Nguyên tắc (D-015):
- Chỉ gắn vào Excel đang mở; không tự mở Excel, không Save, không đóng workbook.
- Mọi thao tác ghi: ô đơn, có kiểm tra an toàn, có xác nhận khi ghi đè, có Journal để hoàn tác.
- Không gọi từ nhiều luồng: dùng `ExcelWorker` (luồng STA riêng) khi tích hợp với giao diện.
"""
from __future__ import annotations

import datetime as dt
import re
import functools
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import pywintypes
import win32com.client

from .errors import (Ambiguous, ExcelBusy, ExcelNotRunning, NeedsConfirmation, NotFound, UndoConflict, WriteBlocked)
from .journal import JournalEntry, UndoJournal
from .search import Match, Table
from .textutil import cell_address, col_letters, excel_would_reinterpret, normalize, parse_cell, to_text

# HRESULT "Excel từ chối cuộc gọi" – gặp khi đang sửa ô, có hộp thoại hoặc đang tính toán
_BUSY_HRESULTS = {-2147418111, -2147417846}     # RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER
XL_CELLTYPE_VISIBLE = 12
XL_FILTER_VALUES = 7
_EPOCH = dt.datetime(1899, 12, 30)


def _excel_apps_from_windows() -> list:
    """Lấy đối tượng Excel.Application từ cửa sổ workbook (EXCEL7) bằng AccessibleObjectFromWindow.

    Cần vì GetActiveObject chỉ thấy Excel đã "đăng ký" trong ROT – Excel chỉ làm việc đó sau khi cửa sổ của nó được
    kích hoạt (đo trên máy này: Excel mới mở và chưa ai bấm vào → GetActiveObject lỗi MK_E_UNAVAILABLE).
    Trả về danh sách theo thứ tự cửa sổ trên cùng trước. Mỗi tiến trình Excel chỉ xuất hiện một lần.
    """
    import ctypes
    from ctypes import wintypes

    import pythoncom
    import win32gui
    import win32process

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    iid_idispatch = GUID(0x00020400, 0, 0, (0xC0, 0, 0, 0, 0, 0, 0, 0x46))
    OBJID_NATIVEOM = ctypes.c_long(-16).value & 0xFFFFFFFF

    tops: list[int] = []
    win32gui.EnumWindows(lambda h, _: tops.append(h) if win32gui.GetClassName(h) == "XLMAIN" and win32gui.IsWindowVisible(h) else None, None)
    apps, seen, blocked = [], set(), []
    for xl in tops:                               # EnumWindows đi từ cửa sổ trên cùng xuống
        pid = win32process.GetWindowThreadProcessId(xl)[1]
        if pid in seen:
            continue
        kids: list[int] = []
        win32gui.EnumChildWindows(xl, lambda h, _: kids.append(h) if win32gui.GetClassName(h) == "EXCEL7" else None, None)
        if not kids:
            continue                              # Excel đang ở màn hình bắt đầu, chưa có workbook
        ptr = ctypes.c_void_p()
        hr = ctypes.windll.oleacc.AccessibleObjectFromWindow(kids[0], OBJID_NATIVEOM, ctypes.byref(iid_idispatch), ctypes.byref(ptr))
        if hr != 0 or not ptr.value:
            continue
        try:
            window = win32com.client.Dispatch(pythoncom.ObjectFromAddress(ptr.value, pythoncom.IID_IDispatch))
            apps.append(window.Application)
        except (pywintypes.com_error, AttributeError):
            blocked.append(pid)                   # có cửa sổ Excel nhưng không với tới được: thường là đang có hộp thoại
        seen.add(pid)
    if not apps and blocked:
        raise ExcelBusy("Excel đang hiện một hộp thoại (hỏi lưu file, báo lỗi…) nên chưa điều khiển được. "
                        "Hãy đóng hộp thoại trong Excel rồi thử lại.")
    return apps


def find_running_excel():
    """Excel.Application đang chạy hoặc None. Thử đường ROT (nhanh) rồi tới đường cửa sổ.
    Ném ExcelBusy nếu thấy Excel nhưng đang bị hộp thoại chặn."""
    try:
        return win32com.client.GetActiveObject("Excel.Application")
    except pywintypes.com_error:
        pass
    apps = _excel_apps_from_windows()
    return apps[0] if apps else None


def _a(rng) -> str:
    """Địa chỉ A1 không có $. (Gọi COM động không truyền được tham số cho thuộc tính Address.)"""
    return str(rng.Address).replace("$", "")


def _is_busy(e: BaseException) -> bool:
    """Excel từ chối cuộc gọi. Khi có hộp thoại chặn, COM động còn ném AttributeError ("Excel.Application.Workbooks",
    "<unknown>.Application") thay vì com_error vì không tra được tên thuộc tính – cũng là "Excel đang bận"."""
    if isinstance(e, AttributeError):
        return str(e).startswith(("Excel.", "<unknown>."))
    return isinstance(e, pywintypes.com_error) and bool(e.args) and e.args[0] in _BUSY_HRESULTS


def retrying(fn: Callable) -> Callable:
    """Thử lại ngắn khi Excel bận; hết lượt thì báo ExcelBusy (không bỏ qua im lặng)."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        for i in range(8):
            try:
                return fn(*a, **kw)
            except (pywintypes.com_error, AttributeError) as e:
                if _is_busy(e):
                    time.sleep(0.15 * (i + 1) ** 0.5)
                    continue
                raise
        raise ExcelBusy("Excel đang bận (có thể đang sửa nội dung ô hoặc đang hiện hộp thoại). Hãy nhấn Enter/Esc trong Excel rồi thử lại.")
    return wrapper


def _validation_failure(cell) -> str | None:
    """None nếu ô không có quy tắc nhập liệu (Data Validation) hoặc giá trị hợp lệ; ngược lại là mô tả ngắn của quy tắc."""
    try:
        v = cell.Validation
        kind, f1 = v.Type, str(v.Formula1 or "")
    except pywintypes.com_error:                   # ô không có quy tắc
        return None
    try:
        if kind == 3 and not f1.startswith("="):
            # danh sách gõ tay: Excel qua COM báo sai (luôn "không hợp lệ") khi dấu ngăn cách vùng miền khác "," → tự so
            items = {x.strip().casefold() for x in re.split(r"[,;]", f1)}
            if str(cell.Value2 if cell.Value2 is not None else "").strip().casefold() in items:
                return None
        elif v.Value:
            return None
    except pywintypes.com_error:
        return None
    hint = ""
    try:
        if v.Type == 3 and v.Formula1:            # danh sách
            hint = f" (chỉ nhận: {str(v.Formula1).lstrip('=')[:80]})"
        elif v.ErrorMessage:
            hint = f" ({str(v.ErrorMessage)[:80]})"
    except pywintypes.com_error:
        pass
    return hint


@dataclass
class WorkbookInfo:
    name: str
    full_name: str
    read_only: bool
    sheets: list[str]
    active: bool


@dataclass
class ExcelState:
    ready: bool
    workbooks: list[WorkbookInfo]
    active_workbook: str | None
    active_sheet: str | None
    active_cell: str | None
    selection: str | None


@dataclass
class CellInfo:
    workbook: str
    sheet: str
    address: str
    value: Any
    text: str
    formula: str
    number_format: str
    has_formula: bool
    merged: bool
    merge_area: str | None
    locked: bool


@dataclass
class WriteResult:
    entry: JournalEntry
    address: str
    old_text: str
    new_text: str
    format_changed: bool
    notes: list[str] = field(default_factory=list)


@dataclass
class UndoResult:
    entry: JournalEntry
    address: str
    restored_text: str
    count: int = 1


@dataclass
class MovePlan:
    source: int
    target: int
    title: str               # mô tả ngắn văn bản được chuyển
    rows: int                # số dòng bị đổi nội dung
    crosses_section: bool    # đi qua dòng tiêu đề mục
    cells: int = 0
    first_address: str = ""
    fingerprint: int = 0     # nội dung vùng bị ảnh hưởng lúc lập kế hoạch


@dataclass
class FilterResult:
    column: str
    value: str
    matched_rows: int
    visible_rows: int
    created_autofilter: bool


class ExcelController:
    def __init__(self, app=None, journal: UndoJournal | None = None):
        self.app = app
        self.journal = journal or UndoJournal()
        self._created_filter: dict[tuple[str, str], bool] = {}

    @classmethod
    def attach(cls, journal: UndoJournal | None = None) -> "ExcelController":
        """Gắn vào Excel đang chạy. Ưu tiên cửa sổ Excel đang ở trên cùng; không bao giờ tự mở Excel."""
        app = find_running_excel()
        if app is None:
            raise ExcelNotRunning("Chưa mở Excel (hoặc chưa mở file nào). Hãy mở Excel và file cần làm việc rồi thử lại.")
        return cls(app, journal)

    # ------------------------------------------------------------------ trạng thái
    @retrying
    def workbooks(self) -> list[WorkbookInfo]:
        active = self._active_wb_name()
        out = []
        for i in range(1, self.app.Workbooks.Count + 1):
            wb = self.app.Workbooks(i)
            out.append(WorkbookInfo(wb.Name, wb.FullName, bool(wb.ReadOnly),
                                    [wb.Worksheets(j).Name for j in range(1, wb.Worksheets.Count + 1)], wb.Name == active))
        return out

    @retrying
    def state(self) -> ExcelState:
        wbs = self.workbooks()
        if not wbs:
            return ExcelState(bool(self.app.Ready), [], None, None, None, None)
        sel = None
        try:
            sel = _a(self.app.Selection)
        except (pywintypes.com_error, AttributeError):
            pass   # đang chọn biểu đồ/hình, không phải ô
        return ExcelState(bool(self.app.Ready), wbs, self.app.ActiveWorkbook.Name, self.app.ActiveSheet.Name,
                          _a(self.app.ActiveCell), sel)

    def _active_wb_name(self) -> str | None:
        try:
            return self.app.ActiveWorkbook.Name if self.app.Workbooks.Count else None
        except pywintypes.com_error as e:
            if _is_busy(e):
                raise
            return None

    @retrying
    def open_workbook(self, path: str, row: int | None = None) -> str:
        """Mở file (hoặc chuyển tới nếu đang mở) rồi chọn dòng. Không sửa, không lưu."""
        target = str(path).lower()
        wb = next((self.app.Workbooks(i) for i in range(1, self.app.Workbooks.Count + 1)
                   if str(self.app.Workbooks(i).FullName).lower() == target), None)
        if wb is None:
            name = str(path).replace("/", "\\").rsplit("\\", 1)[-1]
            if any(self.app.Workbooks(i).Name.lower() == name.lower() for i in range(1, self.app.Workbooks.Count + 1)):
                raise WriteBlocked(f"Excel đang mở một file khác trùng tên “{name}”. Hãy đóng file đó rồi thử lại.")
            wb = self.app.Workbooks.Open(str(path))
        wb.Activate()
        ws = wb.Worksheets(1)
        ws.Activate()
        if row:
            self.app.Goto(ws.Cells(row, 1), True)
            ws.Rows(row).Select()
            ws.Cells(row, 1).Activate()
        return wb.Name

    # ------------------------------------------------------------------ tìm workbook/sheet
    def _resolve_wb(self, name: str | None):
        if self.app.Workbooks.Count == 0:
            raise NotFound("Excel đang mở nhưng chưa có workbook nào.")
        if not name:
            return self.app.ActiveWorkbook
        q = normalize(name)
        cands = []
        for i in range(1, self.app.Workbooks.Count + 1):
            wb = self.app.Workbooks(i)
            n = normalize(wb.Name)
            n_noext = normalize(wb.Name.rsplit(".", 1)[0])
            if q in (n, n_noext):
                return wb
            if q and (q in n):
                cands.append(wb)
        if len(cands) == 1:
            return cands[0]
        if len(cands) > 1:
            raise Ambiguous(f"Có nhiều file khớp '{name}'", [w.Name for w in cands])
        raise NotFound(f"Không thấy file Excel '{name}'. Đang mở: {', '.join(w.name for w in self.workbooks())}")

    @staticmethod
    def _resolve_ws(wb, name: str | None):
        if not name:
            return wb.ActiveSheet
        q = normalize(name)
        cands = []
        for j in range(1, wb.Worksheets.Count + 1):
            ws = wb.Worksheets(j)
            n = normalize(ws.Name)
            if q == n:
                return ws
            if q and q in n:
                cands.append(ws)
        if len(cands) == 1:
            return cands[0]
        if len(cands) > 1:
            raise Ambiguous(f"Có nhiều sheet khớp '{name}'", [w.Name for w in cands])
        raise NotFound(f"Không thấy sheet '{name}' trong {wb.Name}")

    def _target(self, workbook: str | None, sheet: str | None):
        wb = self._resolve_wb(workbook)
        return wb, self._resolve_ws(wb, sheet)

    def _is_active(self, wb, ws) -> bool:
        return self.app.ActiveWorkbook.Name == wb.Name and self.app.ActiveSheet.Name == ws.Name

    # ------------------------------------------------------------------ đọc
    @retrying
    def read_cell(self, address: str | None = None, workbook: str | None = None, sheet: str | None = None) -> CellInfo:
        wb, ws = self._target(workbook, sheet)
        if address is None:
            if not self._is_active(wb, ws):
                raise NotFound("Chưa chỉ rõ ô; sheet này không phải sheet đang mở.")
            cell = self.app.ActiveCell
        else:
            cell = ws.Range(address)
        return self._cell_info(wb, ws, cell)

    @staticmethod
    def _display_text(cell) -> str:
        """Chữ hiển thị của ô. Cột hẹp làm Range.Text trả '#######' (Excel): khi đó dựng lại từ giá trị thật, không đọc dấu #."""
        t = str(cell.Text or "")
        if t and set(t) == {"#"}:
            v = cell.Value2
            fmt = str(cell.NumberFormat or "").lower()
            if isinstance(v, (int, float)) and any(ch in fmt for ch in "dmy") and "general" not in fmt and v > 0:
                try:
                    return to_text(_EPOCH + dt.timedelta(days=float(v)))
                except (OverflowError, ValueError):
                    pass
            return to_text(v)
        return to_text(t)

    def _cell_info(self, wb, ws, cell) -> CellInfo:
        merged = bool(cell.MergeCells)
        area = cell.MergeArea if merged else cell
        top = area.Cells(1, 1)
        v = top.Value2
        return CellInfo(wb.Name, ws.Name, _a(top), v, self._display_text(top) or to_text(v), str(top.Formula or ""),
                        str(top.NumberFormat or ""), bool(top.HasFormula), merged,
                        _a(area) if merged else None, bool(top.Locked))

    @retrying
    def read_range(self, address: str, workbook: str | None = None, sheet: str | None = None,
                   max_cells: int = 10_000) -> list[list[str]]:
        wb, ws = self._target(workbook, sheet)
        rng = ws.Range(address)
        if rng.Cells.Count > max_cells:
            raise WriteBlocked(f"Vùng quá lớn ({rng.Cells.Count} ô > {max_cells}); hãy chọn vùng nhỏ hơn.")
        v = rng.Value
        if not isinstance(v, tuple):
            return [[to_text(v)]]
        return [[to_text(x) for x in row] for row in v]

    @retrying
    def table(self, workbook: str | None = None, sheet: str | None = None, header_row: int | None = None,
              max_rows: int = 200_000) -> Table:
        """Chụp UsedRange thành Table. header_row: số dòng Excel của tiêu đề (None = tự phát hiện)."""
        wb, ws = self._target(workbook, sheet)
        ur = ws.UsedRange
        raw = ur.Value
        top, left = int(ur.Row), int(ur.Column)
        if raw is None:
            return Table(ws.Name, [], [], top, left, None)
        grid = [list(r) for r in raw] if isinstance(raw, tuple) else [[raw]]
        if len(grid) > max_rows:
            raise WriteBlocked(f"Bảng có {len(grid)} dòng, vượt giới hạn {max_rows}.")
        hdr_idx = self._detect_header(grid) if header_row is None else header_row - top
        if hdr_idx is not None and not (0 <= hdr_idx < len(grid)):
            hdr_idx = None
        ncols = max((len(r) for r in grid), default=0)
        if hdr_idx is None:
            headers = [f"Cột {col_letters(left + i)}" for i in range(ncols)]
            data, first = grid, top
        else:
            headers = [to_text(x) or f"Cột {col_letters(left + i)}" for i, x in enumerate(grid[hdr_idx])]
            data, first = grid[hdr_idx + 1:], top + hdr_idx + 1
        while data and all(x is None or to_text(x) == "" for x in data[-1]):
            data.pop()
        t = Table(ws.Name, headers, data, first, left, (top + hdr_idx) if hdr_idx is not None else None)
        t.hidden_rows = self._hidden_rows(ws, ur)
        return t

    @staticmethod
    def _detect_header(grid: list[list[Any]]) -> int | None:
        for i, row in enumerate(grid[:20]):
            vals = [x for x in row if x is not None and to_text(x) != ""]
            if len(vals) >= 2 and sum(isinstance(x, str) for x in vals) / len(vals) >= 0.6:
                return i
        return None

    @staticmethod
    def _hidden_rows(ws, ur) -> set[int]:
        """Dòng bị ẩn hoặc bị bộ lọc ẩn."""
        first, last = int(ur.Row), int(ur.Row) + int(ur.Rows.Count) - 1
        try:
            vis = ur.SpecialCells(XL_CELLTYPE_VISIBLE)
        except pywintypes.com_error:
            return set(range(first, last + 1))      # không ô nào hiển thị
        seen: set[int] = set()
        for k in range(1, vis.Areas.Count + 1):
            a = vis.Areas(k)
            seen.update(range(int(a.Row), int(a.Row) + int(a.Rows.Count)))
        return {r for r in range(first, last + 1) if r not in seen}

    # ------------------------------------------------------------------ tìm kiếm
    def find(self, query: str, column: str | None = None, workbook: str | None = None, sheet: str | None = None,
             limit: int = 20, header_row: int | None = None) -> tuple[Table, list[Match]]:
        t = self.table(workbook, sheet, header_row)
        cols = [t.find_column(column)] if column else None
        return t, t.search(query, cols, limit)

    def find_empty(self, column: str, workbook: str | None = None, sheet: str | None = None,
                   header_row: int | None = None) -> tuple[Table, int, list[int]]:
        t = self.table(workbook, sheet, header_row)
        c = t.find_column(column)
        return t, c, t.find_empty(c)

    def read_row(self, excel_row: int | None = None, workbook: str | None = None, sheet: str | None = None,
                 header_row: int | None = None) -> dict[str, str]:
        """Một dòng thành {tiêu đề: giá trị} (chỉ ô có dữ liệu). excel_row=None: dòng của ô đang chọn."""
        if excel_row is None:
            excel_row = parse_cell(self.read_cell(None, workbook, sheet).address)[0]
        t = self.table(workbook, sheet, header_row)
        r = excel_row - t.first_row
        if not (0 <= r < len(t.rows)):
            raise NotFound(f"Dòng {excel_row} không nằm trong vùng dữ liệu (dòng {t.first_row}–{t.first_row + len(t.rows) - 1}).")
        return {k: v for k, v in t.record(r).items() if v != ""}

    # ------------------------------------------------------------------ điều hướng
    @retrying
    def goto(self, address: str, workbook: str | None = None, sheet: str | None = None) -> CellInfo:
        wb, ws = self._target(workbook, sheet)
        wb.Activate()
        for _ in range(3):                           # đã gặp: Workbook.Activate() không đổi file đang hiện (Excel nhiều file, cửa sổ ẩn)
            if self.app.ActiveWorkbook.FullName == wb.FullName or not wb.Windows.Count:
                break
            wb.Windows(1).Activate()
        ws.Activate()
        cell = ws.Range(address).Cells(1, 1)
        cell.Select()
        return self._cell_info(wb, ws, self.app.ActiveCell)

    @retrying
    def move(self, direction: str, n: int = 1) -> tuple[CellInfo, bool]:
        """Di chuyển ô đang chọn. Trả về (ô mới, có bị chặn ở mép sheet không). Ô gộp: tính từ mép của vùng gộp."""
        d = {"down": (1, 0), "up": (-1, 0), "right": (0, 1), "left": (0, -1)}.get(direction)
        if d is None:
            raise ValueError(f"Hướng không hợp lệ: {direction}")
        wb, ws = self.app.ActiveWorkbook, self.app.ActiveSheet
        cur = self.app.ActiveCell
        area = cur.MergeArea
        r0, c0 = int(area.Row), int(area.Column)
        r1, c1 = r0 + int(area.Rows.Count) - 1, c0 + int(area.Columns.Count) - 1
        r = (r1 + n) if d[0] > 0 else (r0 - n) if d[0] < 0 else r0
        c = (c1 + n) if d[1] > 0 else (c0 - n) if d[1] < 0 else c0
        max_r, max_c = int(ws.Rows.Count), int(ws.Columns.Count)
        clamped = not (1 <= r <= max_r and 1 <= c <= max_c)
        r, c = min(max(r, 1), max_r), min(max(c, 1), max_c)
        ws.Cells(r, c).Select()
        return self._cell_info(wb, ws, self.app.ActiveCell), clamped

    # ------------------------------------------------------------------ ghi
    def _ensure_ready(self) -> None:
        if not self.app.Ready:
            raise ExcelBusy("Excel đang bận. Hãy đợi hoặc nhấn Esc trong Excel rồi thử lại.")

    @retrying
    def _prepare_write(self, address, workbook, sheet):
        self._ensure_ready()
        wb, ws = self._target(workbook, sheet)
        if wb.ReadOnly:
            raise WriteBlocked(f"File {wb.Name} đang mở ở chế độ chỉ đọc nên không ghi được.")
        if address is None:
            if not self._is_active(wb, ws):
                raise WriteBlocked("Chưa chỉ rõ ô cần ghi và đây không phải sheet đang mở.")
            cell = self.app.ActiveCell
        else:
            cell = ws.Range(address)
            if int(cell.Cells.Count) != 1 and not cell.MergeCells:
                raise WriteBlocked("Chỉ ghi vào một ô mỗi lần; vùng nhiều ô bị từ chối.")
        if cell.MergeCells:
            cell = cell.MergeArea.Cells(1, 1)
        if ws.ProtectContents and cell.Locked:
            raise WriteBlocked(f"Sheet {ws.Name} đang được bảo vệ và ô {_a(cell)} bị khóa.")
        return wb, ws, cell, {
            "formula": str(cell.Formula or ""), "has_formula": bool(cell.HasFormula), "format": str(cell.NumberFormat or "General"),
            "prefix": str(cell.PrefixCharacter or ""), "text": self._display_text(cell) or to_text(cell.Value2),
            "address": _a(cell)}

    def write_cell(self, value: Any, address: str | None = None, *, kind: str = "text", workbook: str | None = None,
                   sheet: str | None = None, confirm_overwrite: bool = False, confirm_formula: bool = False,
                   note: str = "", group: str = "") -> WriteResult:
        """Ghi một ô. kind: 'text' (nguyên văn) | 'number' | 'date'. note: mô tả để đọc khi hoàn tác; group: ghi cùng nhóm.

        Ném NeedsConfirmation nếu ô đã có dữ liệu (confirm_overwrite) hoặc công thức (confirm_formula).
        """
        if kind not in ("text", "number", "date"):
            raise ValueError(f"kind không hợp lệ: {kind}")
        wb, ws, cell, old = self._prepare_write(address, workbook, sheet)
        addr = old["address"]
        if old["has_formula"] and not confirm_formula:
            raise NeedsConfirmation(f"Ô {addr} đang chứa công thức {old['formula']}; ghi vào sẽ xóa công thức.", "formula", addr, old["formula"])
        if old["formula"] != "" and not old["has_formula"] and not confirm_overwrite:
            raise NeedsConfirmation(f"Ô {addr} đang có dữ liệu '{old['text']}'; ghi vào sẽ thay thế.", "overwrite", addr, old["text"])

        notes: list[str] = []
        new_fmt = None
        # Cột định dạng Text (thường gặp ở hồ sơ văn thư): ghi ngày/số kiểu giá trị sẽ hiện thành số serial ("46096").
        if old["format"] == "@" and kind == "date" and isinstance(value, dt.date):
            value, kind = value.strftime("%d/%m/%Y"), "text"
            notes.append("ô định dạng Text: ghi ngày dưới dạng chữ dd/mm/yyyy")
        elif old["format"] == "@" and kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            value, kind = to_text(float(value)), "text"
            notes.append("ô định dạng Text: ghi số dưới dạng chữ")
        if kind == "text":
            payload = to_text(value) if not isinstance(value, str) else value.strip()
            # ô nhiều dòng ("- Diện tích…", xuống dòng, "- Vị trí…") Excel giữ nguyên là chữ, không cần đổi định dạng;
            # nếu Excel vẫn đổi nội dung thì bước đọc lại bên dưới chặn và khôi phục
            if excel_would_reinterpret(payload) and old["format"] != "@" and "\n" not in payload:
                new_fmt = "@"
                notes.append("đặt định dạng Text để Excel không đổi thành số/ngày/công thức")
        elif kind == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("kind='number' cần số, không phải chuỗi/bool")
            payload = float(value)
        else:
            if isinstance(value, dt.datetime):
                d = value
            elif isinstance(value, dt.date):
                d = dt.datetime(value.year, value.month, value.day)
            else:
                raise ValueError("kind='date' cần datetime.date/datetime")
            payload = (d - _EPOCH).total_seconds() / 86400.0
            if old["format"] == "General":
                new_fmt = "dd/mm/yyyy"
                notes.append("đặt định dạng ngày dd/mm/yyyy")

        try:
            if new_fmt:
                cell.NumberFormat = new_fmt
            cell.Value2 = payload
            got = cell.Value2
            ok = (got == payload) if kind != "number" else (isinstance(got, (int, float)) and abs(got - payload) < 1e-9)
            if kind == "text" and got != payload:
                ok = False
            if not ok:
                raise WriteBlocked(f"Excel đã đổi nội dung khi ghi vào {addr} (ghi '{payload}', đọc lại '{got}'); đã khôi phục.")
            rule = _validation_failure(cell)
            if rule is not None:                       # ghi qua COM không bị Excel chặn như khi gõ tay: tự kiểm tra
                raise WriteBlocked(f"Ô {addr} không nhận giá trị này theo quy tắc nhập liệu của file{rule}; đã khôi phục.")
            entry = self.journal.add(workbook=wb.FullName, sheet=ws.Name, address=addr, old_formula=old["formula"],
                                     old_number_format=old["format"], old_prefix=old["prefix"],
                                     new_formula=str(cell.Formula or ""), kind=kind, note=note, group=group)
        except BaseException as e:
            self._restore(cell, old)            # không để ô ở trạng thái nửa vời
            if isinstance(e, pywintypes.com_error) and _is_busy(e):
                raise ExcelBusy("Excel đang bận khi ghi; ô đã được khôi phục, hãy thử lại.") from None
            raise
        return WriteResult(entry, addr, old["text"], self._display_text(cell) or to_text(cell.Value2), new_fmt is not None, notes)

    def write_cells(self, items: list[tuple[str, Any, str]], *, workbook: str | None = None, sheet: str | None = None,
                    note: str = "") -> list[WriteResult]:
        """Ghi nhiều ô TRỐNG trong một thao tác (hoàn tác cùng nhau). items: (địa chỉ, giá trị, kind).

        Kiểm tra hết trước khi ghi: ô nào đã có dữ liệu thì từ chối cả lệnh. Lỗi giữa chừng: khôi phục các ô đã ghi."""
        for address, _v, _k in items:
            _wb, _ws, _cell, old = self._prepare_write(address, workbook, sheet)
            if old["formula"] != "":
                raise WriteBlocked(f"Ô {old['address']} đã có dữ liệu “{old['text']}” nên không ghi đè; hãy chọn dòng trống.")
        group = f"cells-{time.time_ns()}"
        done: list[WriteResult] = []
        try:
            for address, value, kind in items:
                done.append(self.write_cell(value, address, kind=kind, workbook=workbook, sheet=sheet, note=note, group=group))
        except BaseException:
            _wb, ws = self._target(workbook, sheet)
            for r in reversed(done):
                e = r.entry
                self._restore(ws.Range(e.address), {"format": e.old_number_format, "formula": e.old_formula, "prefix": e.old_prefix})
                self.journal.mark_undone(e)
            raise
        return done

    def clear_cell(self, address: str | None = None, *, workbook: str | None = None, sheet: str | None = None,
                   confirm_formula: bool = False) -> WriteResult:
        """Xóa nội dung một ô (giữ định dạng). Hoàn tác được. Người gọi phải hỏi người dùng trước."""
        wb, ws, cell, old = self._prepare_write(address, workbook, sheet)
        addr = old["address"]
        if old["formula"] == "":
            raise NotFound(f"Ô {addr} đang trống.")
        if old["has_formula"] and not confirm_formula:
            raise NeedsConfirmation(f"Ô {addr} đang chứa công thức {old['formula']}; xóa sẽ mất công thức.", "formula", addr, old["formula"])
        (cell.MergeArea if cell.MergeCells else cell).ClearContents()
        entry = self.journal.add(workbook=wb.FullName, sheet=ws.Name, address=addr, old_formula=old["formula"],
                                 old_number_format=old["format"], old_prefix=old["prefix"], new_formula="", kind="clear")
        return WriteResult(entry, addr, old["text"], "", False)

    @staticmethod
    def _restore(cell, old: dict) -> None:
        # Chỉ đổi định dạng khi thật sự khác: sheet bảo vệ thường cấm đổi định dạng ngay cả ở ô mở khóa.
        if str(cell.NumberFormat or "General") != old["format"]:
            cell.NumberFormat = old["format"]
        if old["formula"] == "":
            cell.ClearContents()
        else:
            f = old["formula"]
            cell.Formula = ("'" + f) if old["prefix"] == "'" and not f.startswith("'") else f

    @retrying
    def undo(self, force: bool = False) -> UndoResult:
        e = self.journal.last_undoable()
        if e is None:
            raise NotFound("Không có thao tác nào để hoàn tác.")
        self._ensure_ready()
        wb = None
        for i in range(1, self.app.Workbooks.Count + 1):
            if self.app.Workbooks(i).FullName == e.workbook:
                wb = self.app.Workbooks(i)
        if wb is None:
            raise NotFound(f"File {e.workbook} đã đóng nên không hoàn tác được.")
        ws = self._resolve_ws(wb, e.sheet)
        if e.group:                                  # hoàn tác cả nhóm: kiểm tra hết trước, rồi mới khôi phục
            entries = [x for x in self.journal.entries if x.group == e.group and not x.undone]
            cells = [ws.Range(x.address) for x in entries]
            for x, cell in zip(entries, cells):
                if str(cell.Formula or "") != x.new_formula and not force:
                    raise UndoConflict(f"Ô {x.address} đã được sửa sau thao tác này; không hoàn tác để tránh mất dữ liệu mới.")
                if ws.ProtectContents and cell.Locked:
                    raise WriteBlocked(f"Sheet {ws.Name} đang được bảo vệ; không hoàn tác được.")
            for x, cell in zip(reversed(entries), reversed(cells)):
                self._restore(cell, {"format": x.old_number_format, "formula": x.old_formula, "prefix": x.old_prefix})
                self.journal.mark_undone(x)
            return UndoResult(e, entries[0].address, "", len(entries))
        cell = ws.Range(e.address)
        if str(cell.Formula or "") != e.new_formula and not force:
            raise UndoConflict(f"Ô {e.address} đã được sửa sau thao tác này (hiện là '{self._display_text(cell)}'); không hoàn tác để tránh mất dữ liệu mới.")
        if ws.ProtectContents and cell.Locked:
            raise WriteBlocked(f"Sheet {ws.Name} đang được bảo vệ; không hoàn tác được.")
        self._restore(cell, {"format": e.old_number_format, "formula": e.old_formula, "prefix": e.old_prefix})
        self.journal.mark_undone(e)
        return UndoResult(e, e.address, self._display_text(cell) or to_text(cell.Value2))

    # ------------------------------------------------------------------ đổi số thứ tự (chuyển cả văn bản)
    def move_item(self, source: int, target: int, workbook: str | None = None, sheet: str | None = None,
                  dry_run: bool = False) -> MovePlan:
        """Chuyển nội dung của mục có STT `source` tới vị trí STT `target`; các mục ở giữa dồn lại. Cột STT giữ nguyên.

        Chỉ các dòng có STT là số tham gia (dòng tiêu đề mục đứng yên). Từ chối nếu có công thức, ô gộp, ô khóa.
        Chuyển nội dung và định dạng số; không chuyển màu/chữ đậm, chiều cao dòng, ghi chú ô.
        """
        self._ensure_ready()
        wb, ws = self._target(workbook, sheet)
        if wb.ReadOnly and not dry_run:
            raise WriteBlocked(f"File {wb.Name} đang mở ở chế độ chỉ đọc.")
        t = self.table(wb.Name, ws.Name)
        stt = next((i for i, h in enumerate(t.headers) if normalize(h).replace(" ", "") in ("stt", "sốthứtự", "sốtt", "tt")), None)
        if stt is None:
            raise NotFound("Không thấy cột STT trong bảng này.")
        items: list[tuple[int, int]] = []                     # (dòng Excel, số thứ tự)
        for r in range(len(t.rows)):
            text = t.text(r, stt).rstrip(".")
            if text.isdigit():
                items.append((t.excel_row(r), int(text)))
        numbers = [n for _, n in items]
        for want in (source, target):
            if want not in numbers:
                raise NotFound(f"Không có số thứ tự {want}.")
            if numbers.count(want) > 1:
                raise Ambiguous(f"Có nhiều dòng cùng số thứ tự {want}", [f"dòng {r}" for r, n in items if n == want])
        if source == target:
            raise WriteBlocked("Hai số thứ tự giống nhau, không có gì để đổi.")
        a, b = numbers.index(source), numbers.index(target)
        lo, hi = min(a, b), max(a, b)
        rows = [items[i][0] for i in range(lo, hi + 1)]
        if len(rows) > 200:
            raise WriteBlocked(f"Phải đổi {len(rows)} dòng, quá nhiều cho một lệnh.")
        cols = [t.first_col + i for i in range(len(t.headers)) if i != stt]

        def state(cell) -> dict:
            if cell.MergeCells:
                raise WriteBlocked(f"Ô {_a(cell)} là ô gộp nên không đổi tự động được.")
            if cell.HasFormula:
                raise WriteBlocked(f"Ô {_a(cell)} có công thức nên không đổi tự động được.")
            if ws.ProtectContents and cell.Locked:
                raise WriteBlocked(f"Sheet {ws.Name} đang được bảo vệ.")
            return {"formula": str(cell.Formula or ""), "format": str(cell.NumberFormat or "General"),
                    "prefix": str(cell.PrefixCharacter or "")}

        old = [[state(ws.Cells(r, col)) for col in cols] for r in rows]
        new = list(old)
        new.insert(b - lo, new.pop(a - lo))
        changes = [(r, col, old[i][k], new[i][k]) for i, r in enumerate(rows) for k, col in enumerate(cols) if old[i][k] != new[i][k]]
        values = [s["formula"] for s in old[a - lo] if s["formula"]]
        # tên để đọc cho người dùng: ô có nhiều chữ nhất (thường là trích yếu) – nghe dễ hiểu hơn số ký hiệu hay ngày tháng
        title = max(values, key=lambda v: sum(ch.isalpha() for ch in v), default="dòng trống")
        crosses = (rows[-1] - rows[0] + 1) != len(rows)
        plan = MovePlan(source, target, " ".join(title.split())[:60], len(rows), crosses, len(changes), cell_address(rows[0], cols[0]),
                        hash((tuple(rows), tuple(s["formula"] for row in old for s in row))))
        if dry_run:
            return plan

        group = f"move-{time.time_ns()}"
        done: list[tuple] = []
        try:
            for r, col, before, after in changes:
                cell = ws.Cells(r, col)
                done.append((cell, before))
                self._restore(cell, after)
        except BaseException:
            for cell, before in reversed(done):
                self._restore(cell, before)          # không để bảng ở trạng thái đổi dở
            raise
        for (r, col, before, _), (cell, _b) in zip(changes, done):
            self.journal.add(workbook=wb.FullName, sheet=ws.Name, address=cell_address(r, col), old_formula=before["formula"],
                             old_number_format=before["format"], old_prefix=before["prefix"],
                             new_formula=str(cell.Formula or ""), kind="move", group=group,
                             note=f"đổi số thứ tự {source} → {target}")
        return plan

    # ------------------------------------------------------------------ lọc (chỉ đổi cách hiển thị, không đổi dữ liệu)
    @retrying
    def apply_filter(self, column: str, value: str, workbook: str | None = None, sheet: str | None = None,
                     header_row: int | None = None) -> FilterResult:
        wb, ws = self._target(workbook, sheet)
        t = self.table(wb.Name, ws.Name, header_row)
        if t.header_row is None:
            raise NotFound("Không xác định được dòng tiêu đề để lọc.")
        c = t.find_column(column)
        rows = t.rows_where(c, value)
        if not rows:
            raise NotFound(f"Không có dòng nào có '{column}' = '{value}'.")
        values = sorted({t.text(r, c) for r in rows})
        key = (wb.Name, ws.Name)
        created = not bool(ws.AutoFilterMode)
        if created:
            last_col = t.first_col + len(t.headers) - 1
            last_row = t.first_row + len(t.rows) - 1
            ws.Range(ws.Cells(t.header_row, t.first_col), ws.Cells(max(last_row, t.header_row + 1), last_col)).AutoFilter(1)
            self._created_filter[key] = True
        rng = ws.AutoFilter.Range
        ws.Range(rng.Address).AutoFilter(Field=c + 1 + (t.first_col - int(rng.Column)), Criteria1=values, Operator=XL_FILTER_VALUES)
        t2 = self.table(wb.Name, ws.Name, header_row)
        visible = len(t2.rows) - len([r for r in t2.hidden_rows if r >= t2.first_row])
        return FilterResult(t.headers[c], value, len(rows), visible, created)

    @retrying
    def clear_filter(self, workbook: str | None = None, sheet: str | None = None) -> bool:
        wb, ws = self._target(workbook, sheet)
        key = (wb.Name, ws.Name)
        if self._created_filter.pop(key, False):
            ws.AutoFilterMode = False          # xóa luôn mũi tên lọc do ứng dụng tạo
            return True
        if ws.FilterMode:
            ws.ShowAllData()                   # bộ lọc có sẵn của người dùng: chỉ bỏ điều kiện, giữ mũi tên
            return True
        return False
