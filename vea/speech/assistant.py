"""Bộ điều phối: lời nói → (đọc chính tả | lệnh) → Excel → câu trả lời bằng giọng nói.

Nguyên tắc (đều đã được duyệt ở các quyết định D-002, D-003, D-013, D-015):
- Dictation và Command tách bằng PHÍM bấm; văn bản Dictation KHÔNG BAO GIỜ được phân tích thành lệnh.
- Dictation chỉ tạo "bản nháp" (đã qua ITN) để người dùng xem/sửa; chỉ ghi vào Excel khi có lệnh "ghi vào ô đang chọn" (hoặc auto_write).
- Lệnh đổi dữ liệu (hoàn tác, ghi) và lệnh chỉ khớp gần đúng phải được xác nhận bằng lời trước khi thực hiện.
- Câu trả lời ngắn (TTS tạo âm thanh chậm hơn thời gian nói: câu dài phải chờ lâu mới có tiếng).
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import threading
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..excel import (Ambiguous, ExcelError, ExcelNotRunning, ExcelWorker, NeedsConfirmation, NotFound, Table, UndoConflict)
from ..excel.textutil import cell_address, normalize, parse_cell, strip_tones
from ..text.column_fit import Rules, fit
from ..text.itn import Itn, ItnResult, Span
from .commands import Intent, parse, parse_confirmation
from .gpmb_actions import GpmbMixin

MAX_SPOKEN_CHARS = 260
TIE_MARGIN = 3.0                 # hai kết quả cách nhau ít hơn ngần này điểm = mơ hồ, không đoán


@dataclass
class Config:
    auto_write: bool = False             # ghi thẳng Dictation vào ô đang chọn (mặc định TẮT: người dùng phải xác nhận)
    speak_after_move: bool = True
    max_fields_spoken: int = 6
    rules: Rules = field(default_factory=Rules)
    speak_dictation_ack: bool = True     # đọc xong chính tả thì đáp một câu ngắn
    confirm_timeout_asks: int = 2        # hỏi lại tối đa mấy lần khi trả lời xác nhận không rõ
    confirm_timeout_s: float = 45.0      # câu hỏi xác nhận quá hạn thì không còn hiệu lực


@dataclass
class Reply:
    kind: str                            # dictation | command | confirm | error | info
    display: str = ""
    speak: str = ""
    intent: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Dictation:
    raw: str
    itn: ItnResult
    edited: bool = False                 # người dùng đã tự sửa → ghi đúng như đã sửa


@dataclass
class _Awaiting:
    prompt: str
    on_yes: Callable[[], Reply]
    asks: int = 0
    created: float = field(default_factory=time.time)


def _clip(s: str, n: int = MAX_SPOKEN_CHARS) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


class Assistant(GpmbMixin):
    def __init__(self, stt, tts, excel: ExcelWorker, ui: Callable[..., None] | None = None, itn: Itn | None = None,
                 recorder=None, config: Config | None = None, archive=None):
        self.stt, self.tts, self.excel = stt, tts, excel
        self.archive = archive                      # ArchiveIndex (kho hồ sơ), có thể None
        self.started = time.time()                  # thao tác ghi trước thời điểm này thuộc phiên cũ
        self.ai = None                              # AiAssistant khi người dùng bật; None = không gửi gì ra ngoài
        self._proposal: Intent | None = None
        self.reports_dir = Path(__file__).resolve().parents[2] / "reports"
        self.open_file = os.startfile            # kiểm thử thay bằng hàm giả
        self.file_ops = None                     # () -> FileOps của thư mục kho hiện tại
        self.ui = ui or (lambda kind, **kw: None)
        self.itn = itn or Itn()
        self.recorder = recorder
        self.cfg = config or Config()
        self.pending: Dictation | None = None
        self.results: dict | None = None
        self.awaiting: _Awaiting | None = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipeline")
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ vào từ phím/ghi âm
    def on_ptt(self, ev) -> None:
        """Nối với KeyPoller: nhấn → bắt đầu ghi (và ngắt tiếng đang đọc); thả → xử lý; hủy → bỏ."""
        if ev.kind == "press":
            if self.tts:
                self.tts.stop()                               # người dùng nói thì máy im
            if self.recorder:
                self.recorder.begin()
            self.ui("status", state="recording", mode=ev.mode)
        elif ev.kind == "cancel":
            if self.recorder:
                self.recorder.cancel()
            self.ui("status", state="idle", note=f"Đã hủy ({ev.reason})")
        elif ev.kind == "release":
            take = self.recorder.end() if self.recorder else None
            self.ui("status", state="transcribing", mode=ev.mode)
            if take is not None:
                self._pool.submit(self.process_audio, take.audio, ev.mode)

    def process_audio(self, audio: np.ndarray, mode: str) -> Reply | None:
        try:
            res = self.stt.transcribe(audio, mode)
            if res.rejected:
                self.ui("status", state="idle", note=f"Không nhận được lời nói ({res.rejected})")
                if mode == "command":
                    return self._say(Reply("info", speak="Tôi không nghe rõ."))
                return None
            self.ui("recognized", text=res.text, mode=mode, seconds=res.seconds, model=res.model, device=res.device)
            return self.handle_text(res.text, mode)
        except Exception as e:  # noqa: BLE001 – không để luồng xử lý chết im lặng
            self.ui("error", message=f"{type(e).__name__}: {e}")
            return self._say(Reply("error", speak="Có lỗi khi xử lý. Hãy thử lại."))
        finally:
            self.ui("status", state="idle")

    # ------------------------------------------------------------------ lõi: xử lý một câu đã nhận diện
    def handle_text(self, text: str, mode: str) -> Reply:
        try:
            return self._handle(text, mode)
        except Exception as e:  # noqa: BLE001 – nút bấm gọi thẳng hàm này: lỗi không được biến mất im lặng
            logging.getLogger(__name__).exception("xử lý lệnh")
            self.awaiting = None
            self.ui("error", message=f"{type(e).__name__}: {e}")
            return self._say(Reply("error", display=f"Có lỗi, chưa làm được: {e}", speak="Có lỗi, tôi chưa làm được."))

    def _handle(self, text: str, mode: str) -> Reply:
        with self._lock:
            if self.awaiting is not None and time.time() - self.awaiting.created > self.cfg.confirm_timeout_s:
                self.awaiting = None
                if mode == "command" and parse_confirmation(text) is not None:
                    return self._say(Reply("info", display="Câu hỏi trước đã hết hạn, chưa làm gì.",
                                           speak="Câu hỏi đã hết hạn. Hãy ra lệnh lại."))
            if self.awaiting is not None and mode == "command":
                return self._say(self._answer_confirmation(text))
            if mode == "dictation":
                self.awaiting = None
                return self._dictation(text)
            intent = parse(text)
            if not intent.known and self.ai is not None and len(text.split()) >= 3:
                return self._say(self._ask_ai(text))         # câu nói tự do: để AI hiểu (chỉ khi người dùng đã bật)
            if not intent.known:
                return self._say(Reply("error", display=f"Chưa hiểu lệnh: “{intent.text}”", speak="Tôi chưa hiểu lệnh. Hãy nói lại.",
                                       intent="UNKNOWN"))
            if intent.needs_confirmation:
                canon = intent.canonical or intent.name
                return self._say(self._ask(f"Ý bạn là “{canon}”?", lambda: self._execute(intent), f"Nghe là “{intent.text}”"))
            return self._say(self._execute(intent))

    def _dictation(self, text: str) -> Reply:
        r = self.itn(text)
        self.pending = Dictation(text, r)
        rep = Reply("dictation", display=r.text, data={"raw": text, "spans": r.spans})
        if self.cfg.auto_write:
            return self._say(self._execute(Intent("WRITE_PENDING", {}, 1.0, text, True)))
        self.ui("dictation", raw=text, text=r.text, spans=r.spans)
        if self.cfg.speak_dictation_ack and self.tts:
            self.tts.speak("Đã nhận.")
        return rep

    def set_draft(self, text: str) -> None:
        """Người dùng sửa bản nháp trên giao diện. Từ đây không tự chỉnh nữa."""
        text = text.strip()
        if not text:
            self.pending = None
            return
        spans = []
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", text):
            spans = [Span(text, text, "date")]
        raw = self.pending.raw if self.pending else text
        self.pending = Dictation(raw, ItnResult(text, spans), edited=True)

    def preview(self) -> tuple[str, list[str]]:
        """Nội dung SẼ được ghi vào ô đang chọn (để người dùng xem trước)."""
        if not self.pending:
            return "", []
        if self.pending.edited:
            return self.pending.itn.text, []
        value, kind = self.suggest_value(self.pending)
        if kind == "date":
            return value.strftime("%d/%m/%Y"), []
        if kind == "number":
            return str(value), []
        try:
            return self._fit_to_column(value)
        except ExcelError:
            return value, []

    def _say(self, r: Reply) -> Reply:
        self.ui("reply", reply_kind=r.kind, display=r.display or r.speak, speak=r.speak, intent=r.intent)
        if r.speak and self.tts:
            self.tts.speak(_clip(r.speak))
        return r

    # ------------------------------------------------------------------ xác nhận bằng lời
    def _ask(self, prompt: str, on_yes: Callable[[], Reply], shown: str = "") -> Reply:
        self.awaiting = _Awaiting(prompt, on_yes)
        return Reply("confirm", display=f"{shown} {prompt} (nói “đồng ý” hoặc “hủy”)".strip(), speak=prompt)   # người gọi đọc bằng _say

    def _answer_confirmation(self, text: str) -> Reply:
        ans = parse_confirmation(text)
        aw = self.awaiting
        if ans is True:
            self.awaiting = None
            return self._execute_guarded(aw.on_yes)
        if ans is False:
            self.awaiting = None
            return Reply("info", display="Đã hủy.", speak="Đã hủy.")
        aw.asks += 1
        if aw.asks >= self.cfg.confirm_timeout_asks:
            self.awaiting = None
            return Reply("info", display="Không rõ câu trả lời, đã hủy.", speak="Tôi không rõ, đã hủy.")
        return Reply("confirm", display=aw.prompt, speak="Xin hãy nói đồng ý hoặc hủy.")

    def _execute_guarded(self, fn: Callable[[], Reply]) -> Reply:
        try:
            return fn()
        except ExcelError as e:
            return Reply("error", display=e.message, speak=_clip(e.message, 160))

    # ------------------------------------------------------------------ thực thi lệnh
    def _x(self, fn, timeout: float = 30.0):
        return self.excel.submit(fn).result(timeout=timeout)

    def _execute(self, it: Intent) -> Reply:
        try:
            handler = getattr(self, f"_do_{it.name.lower()}", None)
            if handler is None:
                return Reply("error", display=f"Chưa hỗ trợ lệnh {it.name}", speak="Lệnh này chưa được hỗ trợ.")
            rep = handler(it)
            rep.intent = it.name
            return rep
        except NeedsConfirmation as e:
            reason = e.reason                                  # không dùng `e` trong lambda: Python xóa `e` khi rời khối except
            word = "công thức" if reason == "formula" else "dữ liệu"
            address = e.address
            st = self._x(lambda c: c.state())              # khóa đúng ô đã hỏi: người dùng đổi ô trước khi trả lời cũng không ghi nhầm
            book, tab = st.active_workbook, st.active_sheet
            check = self._unchanged(address, book, tab)
            return self._ask(f"Ô {address} đang có {word} “{e.current}”. Ghi đè?",
                             lambda: check() or self._write_pending(reason, confirmed=True, address=address, workbook=book, sheet=tab))
        except Ambiguous as e:
            return Reply("error", display=f"{e.message}: {', '.join(e.candidates)}", speak=_clip(f"{e.message}: {', '.join(e.candidates[:3])}. Hãy nói rõ hơn.", 200),
                         intent=it.name)
        except ExcelError as e:
            return Reply("error", display=e.message, speak=_clip(e.message, 200), intent=it.name)

    def _unchanged(self, address: str, book: str, tab: str) -> Callable[[], Reply | None]:
        """Chụp nội dung ô lúc hỏi; trả về hàm kiểm tra lúc người dùng đồng ý (None = vẫn như cũ)."""
        before = self._x(lambda c: c.read_cell(address, book, tab).formula)

        def check() -> Reply | None:
            if self._x(lambda c: c.read_cell(address, book, tab).formula) == before:
                return None
            s = f"Ô {address} đã thay đổi từ lúc hỏi nên tôi không làm. Hãy ra lệnh lại."
            return Reply("error", display=s, speak=s)

        return check

    # --- điều hướng
    def _cell_phrase(self, c) -> str:
        return f"{c.address}: {c.text}" if c.text else f"{c.address}, ô trống"

    def _do_move(self, it: Intent) -> Reply:
        def go(c):
            clamped = False
            for _ in range(int(it.params.get("count", 1))):
                info, hit = c.move(it.params["direction"])
                clamped = clamped or hit
                if hit:
                    break
            return info, clamped
        info, clamped = self._x(go)
        s = self._cell_phrase(info) + (". Đã tới mép bảng." if clamped else "")
        return Reply("command", display=s, speak=s if self.cfg.speak_after_move else "")

    def _do_goto_cell(self, it: Intent) -> Reply:
        info = self._x(lambda c: c.goto(it.params["address"]))
        s = self._cell_phrase(info)
        return Reply("command", display=s, speak=s)

    # --- tìm kiếm / đọc
    def _row_phrase(self, t: Table, r: int, skip: str = "") -> str:
        parts = []
        for h, v in t.record(r).items():
            if v and h != skip:
                parts.append(f"{h}: {v}")
            if len(parts) >= self.cfg.max_fields_spoken:
                break
        return ". ".join(parts)

    def _name_column(self, t: Table) -> int:
        for i, h in enumerate(t.headers):
            if "tên" in normalize(h).split() or "ten" in normalize(h, tones=False).split():
                return i
        return 0

    def _do_find(self, it: Intent) -> Reply:
        q = it.params["query"]
        t, ms = self._x(lambda c: c.find(q))
        rows: dict[int, Any] = {}
        for m in ms:
            rows.setdefault(m.row_index, m)
        self.results = {"table": t, "matches": list(rows.values()), "query": q}
        if not rows:
            return Reply("command", display=f"Không tìm thấy “{q}”.", speak=f"Không tìm thấy {q}.")
        first = list(rows.values())[0]
        self._x(lambda c: c.goto(first.address))
        phrase = self._row_phrase(t, first.row_index)
        if len(rows) == 1:
            s = f"Tìm thấy 1 kết quả, dòng {first.excel_row}. {phrase}"
        else:
            s = f"Tìm thấy {len(rows)} kết quả. Kết quả đầu, dòng {first.excel_row}. {phrase}"
        return Reply("command", display=s, speak=s, data={"matches": [(m.address, m.cell_text, m.score) for m in rows.values()]})

    def _do_read_record(self, it: Intent) -> Reply:
        q = it.params["query"]
        t, ms = self._x(lambda c: c.find(q, limit=10))
        if not ms:
            return Reply("command", display=f"Không tìm thấy “{q}”.", speak=f"Không tìm thấy {q}.")
        top = ms[0]
        close = [m for m in ms if m.score >= top.score - TIE_MARGIN and m.row_index != top.row_index]
        if close:                                          # An/Ân/Ấn: không đoán
            names = [f"{m.cell_text} dòng {m.excel_row}" for m in [top] + close[:3]]
            s = f"Có {len(close) + 1} người gần giống: {'; '.join(names)}. Hãy nói rõ hơn."
            return Reply("command", display=s, speak=s)
        self._x(lambda c: c.goto(top.address))
        s = self._row_phrase(t, top.row_index)
        return Reply("command", display=s, speak=s)

    def _do_read_row(self, it: Intent) -> Reply:
        try:                                      # dòng của hộ GPMB: đọc tóm tắt, không đọc nguyên ô danh mục dài
            return self._do_gpmb_read(it)
        except ExcelError:
            pass
        rec = self._x(lambda c: c.read_row())
        row = self._x(lambda c: c.read_cell().address)
        parts = [f"{k}: {v}" for k, v in rec.items()][: self.cfg.max_fields_spoken]
        s = ". ".join(parts) or "Dòng này trống."
        return Reply("command", display=s, speak=s)

    def _do_read_cell(self, it: Intent) -> Reply:
        c = self._x(lambda c: c.read_cell())
        s = self._cell_phrase(c)
        return Reply("command", display=s, speak=s)

    def _do_read_results(self, it: Intent) -> Reply:
        if not self.results or not self.results["matches"]:
            return Reply("command", display="Chưa có kết quả tìm kiếm.", speak="Chưa có kết quả tìm kiếm.")
        t, ms = self.results["table"], self.results["matches"]
        nm = self._name_column(t)
        names = [t.text(m.row_index, nm) or m.cell_text for m in ms[:4]]
        s = f"Có {len(ms)} kết quả cho {self.results['query']}: " + "; ".join(f"dòng {m.excel_row} {n}" for m, n in zip(ms, names))
        return Reply("command", display=s, speak=s)

    def _do_find_empty(self, it: Intent) -> Reply:
        col = it.params["column"]
        t, c, rows = self._x(lambda x: x.find_empty(col))
        nm = self._name_column(t)
        self.results = {"table": t, "query": f"chưa có {t.headers[c]}",
                        "matches": [type("M", (), {"row_index": r, "excel_row": t.excel_row(r), "address": t.address(r, c),
                                                   "cell_text": ""})() for r in rows]}
        if not rows:
            return Reply("command", display=f"Mọi dòng đều có {t.headers[c]}.", speak=f"Mọi dòng đều có {t.headers[c]}.")
        names = [t.text(r, nm) or f"dòng {t.excel_row(r)}" for r in rows[:3]]
        more = f" và {len(rows) - 3} dòng khác" if len(rows) > 3 else ""
        self._x(lambda x: x.goto(t.address(rows[0], c)))
        s = f"{len(rows)} dòng chưa có {t.headers[c]}: {', '.join(names)}{more}."
        return Reply("command", display=s, speak=s)

    # --- lọc
    def _do_filter(self, it: Intent) -> Reply:
        words = it.params["rest"].split()
        t = self._x(lambda c: c.table())
        heads = {strip_tones(normalize(h)) for h in t.headers if h}
        exact = [k for k in range(1, len(words)) if strip_tones(normalize(" ".join(words[:k]))) in heads]
        order = exact[-1:] + list(range(len(words) - 1, 0, -1))   # trùng đúng tên cột trước ("phòng ban" | "kế toán"), rồi mới khớp gần
        for k in order:                                    # cột = tiền tố khớp tên cột; còn lại là giá trị
            try:
                t.find_column(" ".join(words[:k]))
            except ExcelError:
                continue
            col, value = " ".join(words[:k]), " ".join(words[k:])
            r = self._x(lambda c: c.apply_filter(col, value))
            s = f"Đã lọc: {r.column} là {value}, còn {r.visible_rows} dòng."
            return Reply("command", display=s, speak=s)
        return Reply("error", display="Không xác định được cột để lọc.", speak="Tôi không xác định được cột để lọc. Hãy nói tên cột rồi giá trị.")

    def _do_clear_filter(self, it: Intent) -> Reply:
        ok = self._x(lambda c: c.clear_filter())
        return Reply("command", display="Đã bỏ lọc." if ok else "Không có bộ lọc.", speak="Đã bỏ lọc." if ok else "Không có bộ lọc nào.")

    # --- ghi / hoàn tác
    def _do_undo(self, it: Intent) -> Reply:
        def peek(c):
            e = c.journal.last_undoable()
            active = (c.app.ActiveWorkbook.FullName, c.app.ActiveSheet.Name) if c.app.Workbooks.Count else ("", "")
            return e, active

        entry, active = self._x(peek)
        if entry is not None and (entry.created < self.started or (entry.workbook, entry.sheet) != active):
            # thao tác của phiên trước hoặc ở file/trang khác trang đang xem: nói rõ rồi mới làm
            name = entry.workbook.replace("/", "\\").rsplit("\\", 1)[-1]
            when = "từ lần mở trước, " if entry.created < self.started else ""
            return self._ask(_clip(f"Hoàn tác thao tác {when}ô {entry.address}, file {name}?", 200), self._undo_now)
        return self._undo_now()

    def _undo_now(self) -> Reply:
        try:
            r = self._x(lambda c: c.undo())
        except UndoConflict as e:
            return Reply("error", display=e.message, speak="Ô này đã được sửa sau đó nên tôi không hoàn tác để tránh mất dữ liệu.")
        except NotFound as e:
            return Reply("error", display=e.message, speak=e.message)
        if r.entry.kind != "move" and r.entry.note:
            s = f"Đã hoàn tác {r.entry.note}."
            return Reply("command", display=s, speak=s)
        if r.count > 1 or r.entry.group:
            s = "Đã hoàn tác đổi số thứ tự."
            return Reply("command", display=s, speak=s)
        s = f"Đã hoàn tác ô {r.address}" + (f", trở về {r.restored_text}" if r.restored_text else ", đã xóa nội dung vừa ghi")
        return Reply("command", display=s, speak=s)

    def _do_write_pending(self, it: Intent) -> Reply:
        return self._write_pending()

    def _write_pending(self, reason: str = "", confirmed: bool = False, address: str | None = None,
                       workbook: str | None = None, sheet: str | None = None) -> Reply:
        if not self.pending:
            return Reply("error", display="Chưa có nội dung nào để ghi.", speak="Chưa có nội dung để ghi. Hãy đọc chính tả trước.")
        value, kind = self.suggest_value(self.pending)
        changes: list[str] = []
        if self.pending.edited:
            if kind != "date":
                value, kind = self.pending.itn.text, "text"
        elif kind == "text":
            value, changes = self._fit_to_column(value, address, workbook, sheet)
        res = self._x(lambda c: c.write_cell(value, address, kind=kind, workbook=workbook, sheet=sheet, confirm_overwrite=confirmed,
                                             confirm_formula=confirmed and reason == "formula"))
        self.pending = None
        s = f"Đã ghi vào ô {res.address}."
        shown = "; ".join([f"{s} Nội dung: {res.new_text}", *changes, *res.notes])
        return Reply("command", display=shown, speak=s, data={"address": res.address, "value": res.new_text, "changes": changes})

    def _fit_to_column(self, text: str, address: str | None = None, workbook: str | None = None,
                       sheet: str | None = None) -> tuple[str, list[str]]:
        """Chỉnh theo cột của ô đang chọn (viết hoa, viết tắt, giá trị sẵn có) – xem text/column_fit.py."""
        def snapshot(c):
            cell = c.read_cell(address, workbook, sheet)
            return cell.address, c.table(workbook, sheet)
        address, t = self._x(snapshot)
        row, col = parse_cell(address)
        index, own = col - t.first_col, row - t.first_row
        column = [t.text(r, index) for r in range(len(t.rows)) if r != own] if 0 <= index < len(t.headers) else []
        cells = [t.text(r, c) for r in range(len(t.rows)) if r != own for c in range(len(t.headers))]
        return fit(text, column, cells, rules=self.cfg.rules)

    @staticmethod
    def suggest_value(d: Dictation) -> tuple[Any, str]:
        """Nếu cả câu là MỘT ngày / MỘT số thì ghi đúng kiểu; còn lại ghi nguyên văn dạng chữ."""
        w = d.itn.whole_value
        if w:
            if w.kind == "date":
                m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", w.written)
                if m:
                    try:
                        return dt.date(int(m[3]), int(m[2]), int(m[1])), "date"
                    except ValueError:
                        pass
            if w.kind == "number" and re.fullmatch(r"\d{1,3}(\.\d{3})*", w.written) and not w.written.startswith("0"):
                return int(w.written.replace(".", "")), "number"
        return d.itn.text.strip().rstrip(".").strip(), "text"

    # --- ghi thẳng / sửa / xóa
    def _do_write_text(self, it: Intent) -> Reply:
        self.pending = Dictation(it.params["value"], self.itn(it.params["value"]))
        self.ui("dictation", raw=self.pending.raw, text=self.pending.itn.text, spans=self.pending.itn.spans)
        return self._write_pending()

    _do_edit = _do_write_text                       # "sửa thành …": ô đã có dữ liệu nên luôn hỏi lại trước khi ghi đè

    def _do_edit_hint(self, it: Intent) -> Reply:
        s = "Hãy nói: sửa thành, rồi nội dung mới."
        return Reply("command", display=s, speak=s)

    def _do_clear_cell(self, it: Intent) -> Reply:
        cell = self._x(lambda c: c.read_cell())
        if cell.formula == "":
            return Reply("command", display=f"Ô {cell.address} đang trống.", speak=f"Ô {cell.address} đang trống.")
        book, tab, addr, formula = cell.workbook, cell.sheet, cell.address, cell.has_formula

        check = self._unchanged(addr, book, tab)

        def go() -> Reply:
            if changed := check():
                return changed
            self._x(lambda c: c.clear_cell(addr, workbook=book, sheet=tab, confirm_formula=formula))
            return Reply("command", display=f"Đã xóa ô {addr}.", speak=f"Đã xóa ô {addr}.")

        what = "công thức" if formula else "nội dung"
        return self._ask(_clip(f"Xóa {what} ô {addr}: “{cell.text}”?", 160), go)

    # --- đổi số thứ tự
    def _do_move_item(self, it: Intent) -> Reply:
        source, target = it.params["source"], it.params["target"]
        st = self._x(lambda c: c.state())
        book, tab = st.active_workbook, st.active_sheet
        plan = self._x(lambda c: c.move_item(source, target, book, tab, dry_run=True))
        way = "xuống" if target > source else "lên"
        warn = " Văn bản sẽ sang mục khác." if plan.crosses_section else ""
        many = f" {plan.rows} dòng sẽ thay đổi." if plan.rows > 2 else ""
        prompt = _clip(f"Chuyển số thứ tự {source} {way} {target}: {plan.title}?{many}{warn}", 200)

        def go() -> Reply:
            now = self._x(lambda c: c.move_item(source, target, book, tab, dry_run=True))
            if now.fingerprint != plan.fingerprint:
                s = "Bảng đã thay đổi từ lúc hỏi nên tôi không đổi. Hãy ra lệnh lại."
                return Reply("error", display=s, speak=s)
            done = self._x(lambda c: c.move_item(source, target, book, tab))
            self._x(lambda c: c.goto(done.first_address, book, tab))
            s = "Hoàn tất đổi số thứ tự."
            return Reply("command", display=f"{s} Số {source} đã chuyển {way} {target} ({done.rows} dòng).", speak=s)

        return self._ask(prompt, go)

    # --- đổi dòng, duyệt kết quả
    def _do_goto_row(self, it: Intent) -> Reply:
        def go(c):
            col = re.sub(r"\d", "", c.read_cell().address)
            return c.goto(f"{col}{it.params['row']}")
        info = self._x(go)
        s = self._cell_phrase(info)
        return Reply("command", display=s, speak=s)

    def _do_goto_empty_row(self, it: Intent) -> Reply:
        def go(c):
            row, col = parse_cell(c.read_cell().address)
            t = c.table()
            i = col - t.first_col
            if not 0 <= i < len(t.headers):
                i = 0
            target = next((t.excel_row(r) for r in range(len(t.rows)) if t.text(r, i) == ""), t.first_row + len(t.rows))
            return c.goto(cell_address(target, t.first_col + i))
        info = self._x(go)
        s = f"Đã tới ô trống {info.address}."
        return Reply("command", display=s, speak=s)

    # --- trợ lý AI
    def propose_command(self, lenh: str) -> str:
        """Công cụ của AI: ghi nhận một đề xuất; KHÔNG thực thi trong lúc AI đang chạy."""
        intent = parse(lenh, fuzzy=False)
        if not intent.known or intent.name in ("ASK_AI", "STOP_READING", "PAUSE_READING", "RESUME_READING"):
            return "Không hiểu lệnh đó; hãy dùng đúng cú pháp trong mô tả công cụ."
        if self._proposal is not None:
            return "Mỗi yêu cầu chỉ đề xuất được một lệnh."
        self._proposal = intent
        return "Đã ghi nhận. Ứng dụng sẽ thực hiện (và hỏi người dùng nếu lệnh sửa dữ liệu) sau câu trả lời của bạn."

    def _ask_ai(self, question: str) -> Reply:
        if self.ai is None:
            s = "Trợ lý AI đang tắt. Hãy bật trong phần Cài đặt."
            return Reply("command", display=s, speak=s)
        from ..ai import AiError
        self._proposal = None
        if self.tts:
            self.tts.speak("Đang hỏi trợ lý.")
        self.ui("status", state="transcribing", note="Đang hỏi AI…")
        try:
            answer = self.ai.ask(question)
        except AiError as e:
            return Reply("error", display=e.message, speak=e.message, intent="ASK_AI")
        proposal, self._proposal = self._proposal, None
        shown = answer.spoken + (f"\n{answer.detail}" if answer.detail else "")
        if proposal is not None:
            self_asking = proposal.name in ("MOVE_ITEM", "CLEAR_CELL", "CREATE_DOSSIER", "UNDO_FILE")
            if self_asking:                                      # các lệnh này tự hỏi xác nhận
                rep = self._execute(proposal)
                rep.speak = _clip(f"{answer.spoken} {rep.speak}", 260)
                rep.display = f"{shown}\n{rep.display}"
                rep.intent = "ASK_AI"
                return rep
            if proposal.state_changing:
                rep = self._ask(f"AI đề nghị: {proposal.text}. Làm không?", lambda: self._execute(proposal), shown)
                rep.speak = _clip(f"{answer.spoken} Tôi đề nghị: {proposal.text}. Làm không?", 260)
                rep.intent = "ASK_AI"
                return rep
            done = self._execute(proposal)
            return Reply(done.kind, display=f"{shown}\n{done.display}", speak=_clip(f"{answer.spoken} {done.speak}", 260), intent="ASK_AI")
        return Reply("command", display=shown, speak=_clip(answer.spoken, 260), intent="ASK_AI")

    def _do_ask_ai(self, it: Intent) -> Reply:
        return self._ask_ai(it.params["query"])

    # --- thao tác file trong kho
    def _files(self):
        ops = self.file_ops() if self.file_ops else None
        if ops is None:
            raise NotFound("Chưa chọn thư mục kho hồ sơ.")
        return ops

    def _rescan(self) -> None:
        try:
            if self.archive is not None:
                self.archive.scan(self._files().root)
        except Exception:  # noqa: BLE001 – thao tác file đã xong: lỗi cập nhật chỉ mục không được báo thành "chưa làm được"
            logging.getLogger(__name__).exception("quét lại kho")

    def _do_create_dossier(self, it: Intent) -> Reply:
        from ..files import FileOpError
        number, project = it.params["number"], it.params["project"]
        project = project[:1].upper() + project[1:]
        try:
            ops = self._files()
            op = ops.plan_new_dossier(number, project)
        except FileOpError as e:
            return Reply("error", display=e.message, speak=e.message)
        exists = self.archive is not None and self.archive.dossier_documents(number)["ho_so"]
        warn = f" Lưu ý: kho đã có hồ sơ số {number}." if exists else ""

        def go() -> Reply:
            try:
                ops.apply([op], {"number": number, "project": project})
            except FileOpError as e:
                return Reply("error", display=e.message, speak=e.message)
            self._rescan()
            self.open_file(op.dst)
            s = f"Đã tạo hồ sơ số {number}."
            return Reply("command", display=f"{s}\n{op.dst}", speak=s, data={"path": op.dst})

        return self._ask(_clip(f"Tạo hồ sơ số {number}, dự án {project}?{warn}", 220), go)

    def _do_undo_file(self, it: Intent) -> Reply:
        from ..files import FileOpError
        ops = self._files()
        batch = ops.last_batch()
        if batch is None:
            s = "Không có thao tác file nào để hoàn tác."
            return Reply("command", display=s, speak=s)

        def go() -> Reply:
            try:
                n = ops.undo()
            except FileOpError as e:
                return Reply("error", display=e.message, speak=e.message)
            self._rescan()
            s = f"Đã hoàn tác thao tác trên {n} file."
            return Reply("command", display=s, speak=s)

        return self._ask(f"Hoàn tác thao tác trên {len(batch['ops'])} file: {Path(batch['ops'][0]['dst']).name[:60]}?", go)

    # --- kiểm tra, báo cáo (chỉ tạo file mới)
    def _ready_archive(self) -> bool:
        return self.archive is not None and bool(self.archive.stats()["documents"])

    def check_summary(self, number: str | None = None) -> tuple[str, str]:
        """(câu nói, đường dẫn báo cáo)."""
        from ..reports import check_archive, export_report
        result = check_archive(self.archive, number)
        what = f"Hồ sơ số {number}" if number else f"Kho có {len(result.dossiers)} hồ sơ,"
        if not result.dossiers:
            return f"Không có hồ sơ số {number}.", ""
        if not result.issues:
            return f"{what} không phát hiện lỗi.", ""
        top = ", ".join(f"{n} {kind.lower()}" for kind, n in result.counts().most_common(3))
        path = export_report(result, self.reports_dir)
        return f"{what} có {len(result.issues)} chỗ cần xem: {top}. Đã lập báo cáo.", str(path)

    def _do_check(self, it: Intent) -> Reply:
        if not self._ready_archive():
            s = "Chưa có chỉ mục kho hồ sơ."
            return Reply("command", display=s, speak=s)
        s, path = self.check_summary(it.params.get("number"))
        if path:
            self.open_file(path)
        return Reply("command", display=f"{s}\n{path}".strip(), speak=s, data={"path": path})

    def _do_catalogue(self, it: Intent) -> Reply:
        if not self._ready_archive():
            s = "Chưa có chỉ mục kho hồ sơ."
            return Reply("command", display=s, speak=s)
        from ..reports import export_catalogue
        if self.tts:
            self.tts.speak("Đang lập mục lục.")
        path, total = export_catalogue(self.archive, self.reports_dir)
        self.open_file(str(path))
        s = f"Đã lập mục lục tổng hợp gồm {total} văn bản."
        return Reply("command", display=f"{s}\n{path}", speak=s, data={"path": str(path)})

    # --- kho hồ sơ
    def _hit_phrase(self, h) -> str:
        what = _clip(h.trich_yeu or h.so_kh, 90)
        parts = [what, f"số {h.so_kh}" if h.so_kh else "", f"ngày {h.ngay}" if h.ngay else "",
                 f"hồ sơ số {h.dossier}" if h.dossier else "", f"hộp {h.hop}" if h.hop else ""]
        return ", ".join(p for p in parts if p)

    def _do_search_archive(self, it: Intent) -> Reply:
        if self.archive is None or not self.archive.stats()["documents"]:
            s = "Chưa có chỉ mục kho hồ sơ. Hãy bấm Kho hồ sơ rồi chọn thư mục."
            return Reply("command", display=s, speak=s)
        q = it.params["query"]
        dossiers = self.archive.search_dossiers(q) if normalize(q).startswith("hồ sơ") else []
        hits = dossiers or self.archive.search_documents(q)
        self.ui("archive", query=q, hits=hits)
        if not hits:
            self.results = None
            return Reply("command", display=f"Không thấy “{q}” trong kho.", speak=f"Không thấy {q} trong kho.")
        self.results = {"archive": hits, "index": 0, "matches": [], "query": q}
        more = "hơn 50" if len(hits) >= 50 else str(len(hits))
        unit = "hồ sơ" if dossiers else "văn bản"
        s = f"Tìm thấy {more} {unit}. Đầu tiên: {self._hit_phrase(hits[0])}."
        return Reply("command", display=s, speak=s)

    def _do_find_box(self, it: Intent) -> Reply:
        if self.archive is None:
            return Reply("command", display="Chưa có kho hồ sơ.", speak="Chưa có kho hồ sơ.")
        q = it.params["query"]
        boxes = self.archive.find_boxes(q)
        if not boxes:
            s = f"Không thấy hộp của {q} trong danh mục."
            return Reply("command", display=s, speak=s)
        if len(boxes) == 1:
            b = boxes[0]
            s = f"Hồ sơ số {b.number}, {_clip(b.title, 80)}, ở hộp {', '.join(b.boxes[:6])}."
        else:
            listed = "; ".join(f"số {b.number} hộp {', '.join(b.boxes[:3])}" for b in boxes[:3])
            s = f"Có {len(boxes)} hồ sơ khớp: {listed}. Hãy nói tên rõ hơn."
        return Reply("command", display=f"{s} (theo file {boxes[0].source})", speak=s)

    def _do_open_result(self, it: Intent) -> Reply:
        hits = (self.results or {}).get("archive")
        if not hits:
            s = "Chưa có kết quả trong kho để mở."
            return Reply("command", display=s, speak=s)
        i = (it.params.get("number") or self.results["index"] + 1) - 1
        if not 0 <= i < len(hits):
            s = f"Chỉ có {len(hits)} kết quả."
            return Reply("command", display=s, speak=s)
        self.results["index"] = i
        self.open_hit(hits[i])
        s = f"Đã mở hồ sơ số {hits[i].dossier}, dòng {hits[i].row}." if hits[i].dossier else f"Đã mở file, dòng {hits[i].row}."
        return Reply("command", display=s, speak=s)

    def open_hit(self, hit) -> None:
        """Mở file chứa kết quả. Chưa có Excel thì mở bằng chương trình mặc định rồi gắn vào."""
        try:
            self._x(lambda c: c.open_workbook(hit.path, hit.row))
        except ExcelNotRunning:
            os.startfile(hit.path)                         # noqa: S606 – file do người dùng chọn trong kho của họ
            for _ in range(30):
                time.sleep(1)
                try:
                    self._x(lambda c: c.open_workbook(hit.path, hit.row))
                    return
                except ExcelError:
                    continue
            raise

    def _step_result(self, step: int) -> Reply:
        hits = (self.results or {}).get("archive")
        if hits:
            i = self.results["index"] + step
            if not 0 <= i < len(hits):
                s = "Đã hết kết quả." if step > 0 else "Đây là kết quả đầu tiên."
                return Reply("command", display=s, speak=s)
            self.results["index"] = i
            s = f"Kết quả {i + 1}: {self._hit_phrase(hits[i])}."
            return Reply("command", display=s, speak=s)
        if not self.results or not self.results["matches"]:
            return Reply("command", display="Chưa có kết quả tìm kiếm.", speak="Chưa có kết quả tìm kiếm.")
        ms, t = self.results["matches"], self.results["table"]
        i = self.results.get("index", 0) + step
        if not 0 <= i < len(ms):
            s = "Đã hết kết quả." if step > 0 else "Đây là kết quả đầu tiên."
            return Reply("command", display=s, speak=s)
        self.results["index"] = i
        m = ms[i]
        self._x(lambda c: c.goto(m.address))
        s = f"Kết quả {i + 1} trên {len(ms)}, dòng {m.excel_row}. {self._row_phrase(t, m.row_index)}"
        return Reply("command", display=s, speak=_clip(s, 140))

    def _do_next_result(self, it: Intent) -> Reply:
        return self._step_result(1)

    def _do_prev_result(self, it: Intent) -> Reply:
        return self._step_result(-1)

    def _do_help(self, it: Intent) -> Reply:
        s = "Bạn có thể nói: ghi, sửa thành, xóa ô, hoàn tác, tiến, lùi, xuống dòng, đến dòng số mấy, tìm, đọc dòng, chuyển số thứ tự. Hồ sơ GPMB: thêm hộ, diện tích, xứ đồng, quyết định thu hồi số, mấy bản, hộ này còn thiếu gì."
        return Reply("command", display=s, speak=s)

    # --- điều khiển đọc
    def _do_stop_reading(self, it: Intent) -> Reply:
        if self.tts:
            self.tts.stop()
        return Reply("command", display="Đã dừng đọc.")

    def _do_pause_reading(self, it: Intent) -> Reply:
        if self.tts:
            self.tts.pause()
        return Reply("command", display="Tạm dừng.")

    def _do_resume_reading(self, it: Intent) -> Reply:
        if self.tts:
            self.tts.resume()
        return Reply("command", display="Đọc tiếp.")

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
