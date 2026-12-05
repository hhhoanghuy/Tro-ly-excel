"""Bộ phân tích lệnh theo luật (D-003). CHỈ dùng cho văn bản của chế độ Command (D-002), không bao giờ cho Dictation.

parse("tìm nhân viên chưa có ngày sinh") → Intent("FIND_EMPTY", {"column": "ngày sinh"})
Không khớp chắc chắn → Intent("UNKNOWN") để hỏi lại; không đoán rồi thực thi.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..excel.textutil import normalize
from ..text.itn import Itn

def _make_itn() -> Itn:
    return Itn(extra_trig_next={"dòng", "hàng", "cột", "ô", "lần", "xuống", "lên"}, cell_ref_after={"ô", "o"},
               extra_trig_prev={"tự", "xuống", "lên"})


_itn = _make_itn()


def reload_lexicon() -> None:
    """Gọi sau khi người dùng sửa từ điển viết tắt."""
    global _itn
    _itn = _make_itn()
HONORIFICS = ("ong", "ba", "anh", "chi", "dong chi", "co", "chu", "bac")
FILLER_HEAD = ("giup toi", "gium toi", "cho toi", "nhan vien", "ma nhan vien", "ma so", "ma", "nguoi ten", "ten", "can bo", "ho so")


@dataclass
class Intent:
    name: str
    params: dict = field(default_factory=dict)
    confidence: float = 0.0
    text: str = ""                       # văn bản sau ITN
    state_changing: bool = False         # đổi dữ liệu Excel
    fuzzy: bool = False                  # khớp gần đúng với danh mục, không phải khớp chính xác
    canonical: str = ""                  # câu lệnh chuẩn mà khớp mờ nhắm tới (để hỏi lại)

    @property
    def known(self) -> bool:
        return self.name != "UNKNOWN"

    @property
    def needs_confirmation(self) -> bool:
        """Khớp mờ mà đổi dữ liệu, hoặc khớp mờ yếu → phải hỏi lại người dùng trước khi làm."""
        return self.fuzzy and (self.state_changing or self.confidence * 100 < FUZZY_AUTO)


def _tokens(text: str) -> tuple[list[str], list[str]]:
    """(token gốc đã qua ITN, token đã chuẩn hóa bỏ dấu thanh)."""
    orig = _itn(text).text.split()
    norm = [normalize(t, tones=False) for t in orig]
    keep = [(o, n) for o, n in zip(orig, norm) if n]
    return [o for o, _ in keep], [n for _, n in keep]


def _strip_prefix(orig: list[str], norm: list[str], prefixes: tuple[str, ...]) -> tuple[list[str], list[str]]:
    changed = True
    while changed and norm:
        changed = False
        for p in sorted(prefixes, key=lambda x: -len(x.split())):
            pw = p.split()
            if norm[:len(pw)] == pw and len(norm) > len(pw):
                orig, norm = orig[len(pw):], norm[len(pw):]
                changed = True
                break
    return orig, norm


_NUM = r"(?P<n>\d{1,3})"
_DIRECTIONS: list[tuple[str, str]] = [
    ("down", r"(xuong|sang|di|chuyen|nhay)( xuong)? (dong|hang|o)( phia| ben)? (duoi|tiep theo|ke tiep|tiep|sau)"),
    ("down", r"(xuong|chuyen xuong|di xuong|nhay xuong)( dong| hang| o)?( duoi| tiep theo| ke tiep)?"),
    ("down", r"(dong|hang|o) (tiep theo|ke tiep|ben duoi|phia duoi|duoi|sau)"),
    ("up", r"(len|ve|di len|chuyen len|nhay len)( dong| hang| o)?( tren| truoc| phia tren)?"),
    ("up", r"(dong|hang|o) (truoc|tren|phia tren|ben tren)"),
    ("right", r"(sang|qua|di|chuyen|nhay|dich)( sang)? (cot|o)( ben| phia)? phai"),
    ("right", r"(sang|qua|di|chuyen|dich)( sang)?( ben| phia)? phai"),
    ("right", r"(cot|o) (ben |phia )?phai"),
    ("right", r"(sang|qua|chuyen sang|chuyen qua) cot( tiep theo| ke tiep| sau)?"),
    ("right", r"cot (tiep theo|ke tiep|sau)"),
    ("left", r"(sang|qua|ve|quay lai|di|chuyen|nhay|lui|lui ve|dich)( sang| lai| ve)?( cot| o)?( ben| phia)? trai"),
    ("left", r"(cot|o) (ben |phia )?trai"),
    ("left", r"(quay lai|quay ve|ve|sang|chuyen ve|di ve|lui|lui ve) cot truoc"),
    ("left", r"cot truoc"),
    ("right", r"tien( toi| len)?"),
    ("right", r"o (tiep theo|ke tiep|sau)"),
    ("left", r"lui( lai| ve)?"),
]

# Danh mục lệnh đóng cho so khớp mờ khi STT nghe sai nhẹ ("rừng đọc" ≈ "dừng đọc"). Chỉ lệnh KHÔNG tham số.
# Viết CÓ dấu (để hỏi lại người dùng đọc đúng); so khớp dùng bản bỏ dấu.
_CATALOG_TONED: dict[tuple[str, str], list[str]] = {
    ("STOP_READING", ""): ["dừng đọc", "dừng lại", "ngừng đọc"],
    ("PAUSE_READING", ""): ["tạm dừng", "tạm dừng đọc"],
    ("RESUME_READING", ""): ["đọc tiếp", "tiếp tục đọc"],
    ("READ_ROW", ""): ["đọc dòng hiện tại", "đọc dòng này", "đọc hàng hiện tại", "đọc dòng đang chọn"],
    ("READ_CELL", ""): ["đọc ô đang chọn", "đọc nội dung ô đang chọn", "đọc ô hiện tại", "đọc nội dung ô"],
    ("READ_RESULTS", ""): ["đọc kết quả", "đọc lại kết quả", "đọc lại kết quả tìm kiếm"],
    ("UNDO", ""): ["hoàn tác", "hoàn tác thao tác vừa rồi"],
    ("CLEAR_FILTER", ""): ["bỏ lọc", "xóa bộ lọc", "hiện tất cả"],
    ("WRITE_PENDING", ""): ["ghi vào ô đang chọn", "ghi nội dung này vào ô đang chọn"],
    ("MOVE", "down"): ["xuống dòng", "xuống dòng tiếp theo", "chuyển xuống dòng tiếp theo", "dòng tiếp theo"],
    ("MOVE", "up"): ["lên dòng", "lên dòng trước", "lên dòng trên", "dòng trước"],
    ("MOVE", "right"): ["sang cột bên phải", "sang phải", "sang cột tiếp theo", "chuyển sang cột kế tiếp", "cột bên phải"],
    ("MOVE", "left"): ["sang cột bên trái", "sang trái", "quay lại ô bên trái", "quay về cột trước", "cột bên trái"],
}
_TONED = {normalize(p, tones=False): p for ps in _CATALOG_TONED.values() for p in ps}
_CATALOG: dict[tuple[str, str], list[str]] = {k: [normalize(p, tones=False) for p in ps] for k, ps in _CATALOG_TONED.items()}
FUZZY_MIN = 85.0         # điểm tối thiểu
FUZZY_MARGIN = 6.0       # phải hơn lệnh thuộc intent khác ít nhất ngần này
FUZZY_AUTO = 92.0        # từ mức này lệnh không đổi dữ liệu mới được chạy ngay; thấp hơn thì hỏi lại


class _M:
    """Khớp regex trên chuỗi token đã chuẩn hóa, trả lại token gốc theo nhóm."""

    def __init__(self, orig: list[str], norm: list[str]):
        self.orig, self.norm = orig, norm
        self.s = " ".join(norm)
        self.starts, pos = [], 0
        for n in norm:
            self.starts.append(pos)
            pos += len(n) + 1

    def match(self, pattern: str, full: bool = True):
        return (re.fullmatch if full else re.search)(pattern, self.s)

    def original(self, m: re.Match, group: str) -> str:
        a, b = m.span(group)
        idx = [i for i, st in enumerate(self.starts) if st >= a and st + len(self.norm[i]) <= b]
        return " ".join(self.orig[i] for i in idx)


_SPOKEN = {w: i for i, w in enumerate("một hai ba bốn năm sáu bảy tám chín mười".split(), 1)} | {"tư": 4}


# Từ đệm của lời nói tự nhiên ("cho tôi xuống hai dòng", "đọc tiếp đi", "thôi đừng đọc nữa"). So CÓ dấu: "hộ" (hộ GPMB) ≠ "hộ tôi".
_LEAD = ("cho tôi", "giúp tôi", "làm ơn", "vui lòng", "hãy", "bạn ơi", "trợ lý ơi", "ơi", "thôi", "tôi muốn", "tôi cần", "bạn")
_TRAIL = ("giúp tôi", "giùm tôi", "hộ tôi", "cho tôi", "giúp", "giùm", "đi", "nhé", "nhá", "nha", "với", "nào", "nữa", "luôn",
          "vậy", "thế", "ạ")


def _strip_fillers(text: str) -> str:
    orig = text.replace(",", " ").split()                    # giữ chữ hoa của họ tên
    w = [t.lower() for t in orig]
    a, b = 0, len(w)
    changed = True
    while changed and b - a > 1:
        changed = False
        for f in _LEAD:
            fw = f.split()
            if w[a:a + len(fw)] == fw and b - a > len(fw):
                a, changed = a + len(fw), True
                break
        for f in _TRAIL:
            fw = f.split()
            if w[b - len(fw):b] == fw and b - a > len(fw):
                b, changed = b - len(fw), True
                break
    return " ".join(orig[a:b])


def parse(text: str, fuzzy: bool = True) -> Intent:
    """Khớp chính xác trước; rồi bỏ từ đệm và khớp lại; không được thì (nếu fuzzy) so mờ với danh mục lệnh đóng."""
    it = _parse_exact(text)
    if it.known:
        return it
    plain = _strip_fillers(text)
    if plain != " ".join(text.replace(",", " ").split()):
        again = _parse_exact(plain)
        if again.known:
            again.text = it.text
            return again
    if not fuzzy:
        return it
    return _parse_fuzzy(it.text) or it


def _parse_fuzzy(shown: str) -> Intent | None:
    from rapidfuzz import fuzz
    norm = " ".join(normalize(t, tones=False) for t in shown.split() if normalize(t, tones=False))
    if not norm:
        return None
    count = None
    mnum = re.search(r"\b(\d{1,3})\b", norm)
    if mnum:
        count = int(mnum.group(1))
        norm = " ".join(re.sub(r"\b\d{1,3}\b", "", norm).split())
    best: dict[tuple[str, str], tuple[float, str]] = {}
    for key, phrases in _CATALOG.items():
        for ph in phrases:
            sc = fuzz.ratio(norm, ph)
            if key not in best or sc > best[key][0]:
                best[key] = (sc, ph)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    (key, (score, phrase)) = ranked[0]
    other = max((v[0] for k, v in best.items() if k[0] != key[0] or k[1] != key[1]), default=0.0)
    if score < FUZZY_MIN or score - other < FUZZY_MARGIN:
        return None
    name, direction = key
    params = {"direction": direction, "count": max(1, min(count or 1, 100))} if name == "MOVE" else {}
    return Intent(name, params, score / 100, shown, name in ("UNDO", "WRITE_PENDING"), True, _TONED.get(phrase, phrase))


def _parse_exact(text: str) -> Intent:
    orig, norm = _tokens(text)
    shown = " ".join(orig)
    if not norm:
        return Intent("UNKNOWN", {}, 0.0, shown)
    M = _M(orig, norm)

    def mk(name: str, conf: float = 1.0, changing: bool = False, **params) -> Intent:
        return Intent(name, params, conf, shown, changing)

    # --- an toàn trước: hoàn tác, dừng đọc
    if M.match(r"(hoan tac|huy|quay lai|khoi phuc)( lai)?( thao tac)?( vua (roi|xong|qua|do))?( do)?") and M.norm[0] in ("hoan", "huy", "quay", "khoi") \
            and (M.norm[0] != "hoan" or M.norm[1:2] == ["tac"]) and not M.match(r"(huy|quay lai|khoi phuc)"):
        return mk("UNDO", changing=True)
    if M.match(r"undo"):
        return mk("UNDO", changing=True)
    # "hoàn tất" là từ rất thông dụng và là cách STT hay nghe nhầm "hoàn tác" (đo ở Phase 1): KHÔNG chạy thẳng, luôn hỏi lại
    if M.match(r"hoan tat( lai)?( thao tac( vua (roi|xong))?)?"):
        return Intent("UNDO", {}, 0.8, shown, True, True, "hoàn tác")
    if M.match(r"(dung|ngung|thoi|im|tat)( lai)?( doc| noi)?( di| ngay| luon| nua)?"):
        return mk("STOP_READING")
    if M.match(r"tam (dung|ngung)( lai)?( doc)?"):
        return mk("PAUSE_READING")
    if M.match(r"(doc tiep|tiep tuc( doc)?)"):
        return mk("RESUME_READING")

    # --- ghi nhanh, ghi/sửa thẳng nội dung, xóa ô
    if M.match(r"(ghi|ghi lai|ghi vao|ghi vao day|ghi di|luu vao o)"):
        return mk("WRITE_PENDING", changing=True)
    m = M.match(r"(sua|doi|thay)( lai)?( o| noi dung)?( nay)? thanh (?P<v>.+)")
    if m:
        return mk("EDIT", changing=True, value=M.original(m, "v").strip(" .,"))
    m = M.match(r"ghi (la|chu) (?P<v>.+)")
    if m and orig[1].lower().startswith(("là", "chữ")):          # "ghi chú …" không phải lệnh ghi
        return mk("WRITE_TEXT", changing=True, value=M.original(m, "v").strip(" .,"))
    if M.match(r"sua( o| noi dung)?( nay| dang chon)?"):
        return mk("EDIT_HINT")
    if M.match(r"xoa( noi dung)?( o)?( nay| dang chon| hien tai)?"):
        return mk("CLEAR_CELL", changing=True)

    # --- hỏi trợ lý AI
    m = M.match(r"(hoi tro ly|hoi ai|tro ly oi|hoi) (?P<q>.+)")
    if m and orig[0].lower().startswith(("hỏi", "trợ")):      # "hội nghị …" bỏ dấu cũng thành "hoi …": không được gửi cho AI
        return mk("ASK_AI", query=M.original(m, "q").strip(" .,"))

    # --- tạo hồ sơ mới, hoàn tác thao tác file
    m = M.match(r"(tao|lap)( moi)? ho so( moi)? so (?P<n>\d{1,5}) du an (?P<p>.+)")
    if m:
        return mk("CREATE_DOSSIER", changing=True, number=m.group("n"), project=M.original(m, "p").strip(" .,"))
    if M.match(r"(hoan tac|huy)( thao tac)? (file|tep)( vua (roi|tao|xong))?"):
        return mk("UNDO_FILE", changing=True)

    # --- kiểm tra và báo cáo
    m = M.match(r"(kiem tra|ra soat)( loi)? ho so( so)? (?P<n>\d{1,5})")
    if m:
        return mk("CHECK", number=m.group("n"))
    if M.match(r"(kiem tra|ra soat)( loi)?( toan)?( bo)? (kho|ho so)( ho so)?( bi loi)?") or M.match(r"xuat bao cao( loi| thong ke| kiem tra)?( toan kho)?"):
        return mk("CHECK", number=None)
    if M.match(r"(xuat|tao|lap) (muc luc tong hop|muc luc toan kho|bang tong hop)"):
        return mk("CATALOGUE")

    # --- kho hồ sơ (toàn bộ thư mục), khác "tìm …" là tìm trong sheet đang mở
    m = M.match(r"(?P<q>.+?) (o|nam o|trong|thuoc) hop (nao|may|so may|bao nhieu)( vay| the)?")
    if m:
        return mk("FIND_BOX", query=M.original(m, "q").strip(" .,?"))
    m = M.match(r"(tim|tra|tra cuu)( kiem)? (trong kho|toan kho|kho) (?P<q>.+)") or M.match(r"tra kho (?P<q>.+)")
    if m:
        return mk("SEARCH_ARCHIVE", query=M.original(m, "q").strip(" .,?"))
    m = M.match(r"(tim|tra cuu)( kiem)? (?P<q>(van ban|ho so|quyet dinh|to trinh|bao cao|thong bao|ke hoach|hop dong|bien ban|cong van) .+)")
    if m:
        return mk("SEARCH_ARCHIVE", query=M.original(m, "q").strip(" .,?"))
    m = M.match(r"mo (ket qua|ho so|file|van ban)( so| thu)?( (?P<n>\d{1,3}|mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi))?( nay| do| dau tien)?") or M.match(r"mo (so|thu) (?P<n>\d{1,3})")
    if m:
        n = m.groupdict().get("n")
        if n and not n.isdigit():                       # số đọc bằng chữ: so CÓ dấu ("sau" ≠ "sáu")
            n = _SPOKEN.get(M.original(m, "n").strip(" .,?").lower())
        if n or not m.groupdict().get("n"):
            return mk("OPEN_RESULT", number=int(n) if n else None)

    # --- đổi số thứ tự: "chuyển số thứ tự 17 xuống 18"
    m = M.match(r"(chuyen|doi|dua|day)( van ban| muc)?( so thu tu| thu tu| so| stt)( so)? (?P<a>\d{1,5})"
                r" (xuong|len|sang|thanh|qua|ve|den|vao)( duoi| tren)?( so thu tu| thu tu| so| vi tri)?( so)? (?P<b>\d{1,5})")
    if m:
        return mk("MOVE_ITEM", changing=True, source=int(m.group("a")), target=int(m.group("b")))

    # --- hồ sơ GPMB (một hộ = một ô nhiều dòng, xem text/gpmb.py). Chỉ có tác dụng khi dòng đang chọn là hộ GPMB.
    g = _parse_gpmb(M)
    if g is not None:
        kind, params = g
        return Intent(kind, params, 1.0, shown, kind in ("GPMB_ADD", "GPMB_SET", "GPMB_REMOVE"))

    # --- đổi dòng, kết quả tìm kiếm, trợ giúp
    m = M.match(r"(sang|den|toi|di toi|di den|chuyen sang|chuyen den|nhay toi|nhay den|qua|chon)?( den| toi)? ?(dong|hang)( so)? (?P<r>\d{1,6})")
    if m:
        return mk("GOTO_ROW", row=int(m.group("r")))
    if M.match(r"(xuong |toi |den |sang )?(dong|hang) (moi|trong)( tiep theo)?"):
        return mk("GOTO_EMPTY_ROW")
    if M.match(r"(xem )?ket qua (tiep theo|ke tiep|tiep|sau)"):
        return mk("NEXT_RESULT")
    if M.match(r"(xem )?ket qua (truoc|phia truoc)"):
        return mk("PREV_RESULT")
    if M.match(r"(tro giup|huong dan( su dung)?|toi noi duoc gi)") or M.match(r"(toi )?(co the )?(noi|ra lenh|bao) (duoc )?(nhung )?(gi|lenh gi|cau gi|lenh nao)( duoc)?"):
        return mk("HELP")

    # --- ghi nội dung đang chờ vào ô
    if M.match(r"(ghi|dien|nhap|luu)( noi dung| van ban)?( nay)? vao o( dang chon| hien tai| nay)?"):
        return mk("WRITE_PENDING", changing=True)

    # --- đọc
    if M.match(r"doc (lai )?(cho toi nghe |cho toi |to len )?(thong tin |ho so |chi tiet )?(dong|hang)( hien tai| nay| dang chon| hien thoi)?") or \
            M.match(r"doc (lai )?thong tin (dong|hang)( hien tai| nay| dang chon)?"):
        return mk("READ_ROW")
    if M.match(r"doc (lai )?(noi dung )?o( dang chon| hien tai| nay)?") or             M.match(r"o (nay|dang chon|hien tai) (ghi|co|la|viet|chua) (gi|noi dung gi|cai gi)( vay| the| day)?"):
        return mk("READ_CELL")
    if M.match(r"doc (lai |cho (toi )?nghe )?(cac )?ket qua( tim kiem| tim| loc)?( do| vua roi| vua tim| vua loc)?"):
        return mk("READ_RESULTS")
    m = M.match(r"doc (lai )?(thong tin|ho so|chi tiet)( chi tiet)?( cua| ve)? (?P<q>.+)")
    if m:
        o, n = _strip_prefix(M.orig[M.norm.index(m.group("q").split()[0], len(M.norm) - len(m.group("q").split())):], m.group("q").split(), HONORIFICS + FILLER_HEAD)
        return mk("READ_RECORD", 0.95, query=" ".join(o))

    # --- bộ lọc
    if M.match(r"(bo|xoa|huy|tat|go)( het| bo)?( bo)? loc|hien (thi |lai )?(tat ca|toan bo)( danh sach)?"):
        return mk("CLEAR_FILTER")
    m = M.match(r"loc( danh sach| bang| du lieu)?( theo)? (?P<rest>.+)")
    if m:
        return mk("FILTER", 0.9, rest=M.original(m, "rest"))

    # --- tìm ô trống: "tìm nhân viên chưa có ngày sinh"
    m = M.match(r"(tim( kiem)?|liet ke|cho (toi )?(xem|biet)|hien thi|co)( cac| nhung| nhung nguoi| bao nhieu)?"
                r"( nhan vien| dong| ban ghi| nguoi| ho so| can bo)?( nao)? (chua|khong|thieu)( co)? (?P<col>.+)") or         M.match(r"(nhung )?(ai|nguoi nao|dong nao|nhan vien nao|can bo nao)( con)? (chua|khong|thieu)( co)? (?P<col>.+)")    # câu hỏi: "ai chưa có …"
    if m:
        return mk("FIND_EMPTY", 0.95, column=M.original(m, "col"))

    # --- đi tới ô
    m = M.match(r"(di|nhay|chuyen|quay lai|den|toi|chon|qua|sang)?( toi| den| lai)?( o)? (?P<a>[a-z]{1,3}\d{1,7})")
    if m and re.fullmatch(r"[a-z]{1,3}\d{1,7}", m.group("a")):
        return mk("GOTO_CELL", address=m.group("a").upper())
    m = M.match(r"(di|nhay|chuyen|quay lai|den|toi|chon|qua|sang)?( toi| den| lai)? o (?P<c>[a-z]) (?P<r>\d{1,7})")   # "ô d 4"
    if m:
        return mk("GOTO_CELL", address=f"{m.group('c')}{m.group('r')}".upper())
    # động từ bị nghe sai ("người tới ô a năm"): "<tối đa 2 từ lạ> tới/đến ô <ô>" vẫn đủ đặc trưng nhờ "tới ô" + địa chỉ ô
    m = M.match(r"(?:[a-z]+ ){0,2}(toi|den) o (?P<a>[a-z]{1,3}\d{1,7})")
    if m:
        return mk("GOTO_CELL", 0.85, address=m.group("a").upper())

    # --- di chuyển (có số lần)
    mc = M.match(r".*\b(\d{1,3})\b.*", full=True)
    count = int(mc.group(1)) if mc else 1
    s_no_num = re.sub(r"\b\d{1,3}\b", "", M.s)
    s_no_num = " ".join(w for w in s_no_num.split() if w != "them")       # "xuống thêm một dòng"
    s_no_unit = re.sub(r" (o|cot|dong|hang|lan)$", "", s_no_num)       # "sang trái 2 ô" → "sang trai"
    for direction, pat in _DIRECTIONS:
        if any(re.fullmatch(pat, s) for s in (M.s, s_no_num, s_no_unit)):
            return mk("MOVE", 0.95, direction=direction, count=max(1, min(count, 100)))

    # --- tìm kiếm
    m = M.match(r"(tim( kiem)?|tra cuu) (?P<q>.+)")
    if m:
        qn = m.group("q").split()
        start = len(M.norm) - len(qn)
        o, n = _strip_prefix(M.orig[start:], qn, HONORIFICS + FILLER_HEAD)
        if n:
            return mk("FIND", 0.95, query=" ".join(o))

    return Intent("UNKNOWN", {}, 0.0, shown)


_SPOKEN_RE = "mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi"
_GPMB_DOC = r"(thong bao|quyet dinh|cong van|bao cao|to trinh|ke hoach)"
_GPMB_NOT_ITEM = ("tim", "tra", "loc", "doc", "mo", "chuyen", "doi", "sua", "ghi", "xoa", "bo", "in", "xuat", "kiem", "hoi", "them", "sang", "den", "toi")


def _parse_gpmb(M: _M) -> tuple[str, dict] | None:
    """Lệnh cho hộ GPMB. Khớp TRỌN câu (fullmatch) và ngắn: câu trích yếu dài không bao giờ khớp."""
    if len(M.norm) > 14:
        return None
    m = M.match(r"them ho( moi)?( ten| la| cua)? (?P<name>.+)")
    if m and not re.search(r"\d", m.group("name")):
        return "GPMB_ADD", {"name": M.original(m, "name").strip(" .,")}
    if M.match(r"doc( lai)?( thong tin)? ho( nay| dang chon| hien tai)?"):
        return "GPMB_READ", {}
    if M.match(r"(ho nay )?(con )?(thieu|chua co) (gi|nhung gi|muc nao|nhung muc nao|giay to (gi|nao))( khong| nua| vay)?") or \
            M.match(r"(cac |nhung )?muc (nao )?(con )?trong( la gi| nhung gi)?"):
        return "GPMB_MISSING", {}
    m = M.match(r"(bo|xoa) muc (?P<item>.+)")
    if m:
        return "GPMB_REMOVE", {"item": M.original(m, "item").strip(" .,")}
    m = M.match(r"(dien |ghi |nhap |sua )?dien tich( thu hoi)?( la| bang)? (?P<v>\d+(,\d+)?)( m2| met vuong| m vuong| met)?")
    if m:
        return "GPMB_SET", {"field": "area", "value": m.group("v")}
    m = M.match(r"(dien |ghi |nhap |sua )?(vi tri )?xu dong( la)? (?P<v>.+)")
    if m:
        place = M.original(m, "v").strip(" .,")
        return "GPMB_SET", {"field": "place", "value": " ".join(w[:1].upper() + w[1:] for w in place.split())}
    m = M.match(r"(dien |ghi |nhap |sua )?(?P<item>" + _GPMB_DOC + r"( [a-z]+){0,7}?)( la)? so (?P<n>\d{1,3}( \d{3})+|\d{1,6})")   # ITN viết "5.735", chuẩn hóa thành "5 735"
    if m:
        return "GPMB_SET", {"field": "number", "item": M.original(m, "item"), "value": m.group("n").replace(" ", "")}
    m = M.match(r"(?P<item>[a-z]+( [a-z]+){0,8}?)( la| co)? (?P<c>\d{1,2}|" + _SPOKEN_RE + r") ban")
    if m and M.norm[0] not in _GPMB_NOT_ITEM:
        c = m.group("c")
        c = c if c.isdigit() else _SPOKEN.get(M.original(m, "c").lower())     # so CÓ dấu: "sau" không phải "sáu"
        if c:
            return "GPMB_SET", {"field": "count", "item": M.original(m, "item"), "value": str(c)}
    return None


_YES = {"đồng ý", "xác nhận", "chắc chắn", "có", "vâng", "dạ", "được", "ok", "okay", "đúng", "đúng rồi", "ghi đi", "làm đi"}
_NO = re.compile(r"(khong|huy|thoi|bo qua|dung lai|dung|khong dong y|sai roi)")


def parse_confirmation(text: str) -> bool | None:
    """Trả lời xác nhận: True = đồng ý, False = từ chối, None = không rõ (hỏi lại, không coi là đồng ý).

    "Đồng ý" so CÓ dấu: bỏ dấu thì tiếng ồn "u", "cỏ", "cổ" thành đồng ý xóa/ghi đè, còn "đúng" thành "dừng".
    """
    toned = normalize(text).removesuffix(" ạ")
    if toned in _YES:
        return True
    if _NO.fullmatch(normalize(toned, tones=False)):
        return False
    return None
