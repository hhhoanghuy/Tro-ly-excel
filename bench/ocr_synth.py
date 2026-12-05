"""Sinh ảnh văn bản hành chính GIẢ kèm đáp án, để chạy thử và so sánh sơ bộ các bộ đọc.

python -m bench.ocr_synth [--out testdata/ocr/synth] [--count 8]

KHÔNG thay được ảnh chụp thật: chữ in sạch, một mẫu trình bày, biến dạng nhân tạo. Tên cơ quan, số hiệu bịa.
Mỗi ảnh có <tên>.json: {"variant", "fields": {tên: {"value", "box"}}, "lines": [{"text", "box"}]}.
Tên trường là MẪU cho phép đo, chưa phải cột chính thức của mục lục.
"""
from __future__ import annotations

import argparse
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path("C:/Windows/Fonts")
PAGE = (1080, 1520)                      # trang A4 chiếm gần hết khung dọc 1080p
FRAME = (1080, 1920)

AGENCIES = ["ỦY BAN NHÂN DÂN HUYỆN ĐÔNG ANH", "SỞ TÀI NGUYÊN VÀ MÔI TRƯỜNG", "ỦY BAN NHÂN DÂN XÃ THƯ LÂM",
            "BAN QUẢN LÝ DỰ ÁN ĐẦU TƯ XÂY DỰNG", "PHÒNG TÀI CHÍNH - KẾ HOẠCH", "TRUNG TÂM PHÁT TRIỂN QUỸ ĐẤT"]
PLACES = ["Đông Anh", "Hà Nội", "Thư Lâm", "Sóc Sơn", "Mê Linh"]
KINDS = [("QUYẾT ĐỊNH", "QĐ-UBND"), ("THÔNG BÁO", "TB-STNMT"), ("TỜ TRÌNH", "TTr-BQL"), ("BIÊN BẢN", "BB-HĐ"),
         ("KẾ HOẠCH", "KH-TTPTQĐ")]
SUBJECTS = ["Về việc phê duyệt phương án bồi thường, hỗ trợ khi thu hồi đất",
            "Về việc điều chỉnh kế hoạch sử dụng đất hàng năm của huyện",
            "Về việc phê duyệt dự toán chiếu sáng công cộng trên địa bàn",
            "Về việc giải quyết đơn kiến nghị của các hộ dân thôn Mạch Tràng",
            "Về việc bàn giao mặt bằng thực hiện dự án đường giao thông liên xã",
            "Về việc kiểm kê tài sản, vật kiến trúc phục vụ giải phóng mặt bằng"]
BODY = ["Căn cứ Luật Tổ chức chính quyền địa phương và các văn bản hướng dẫn thi hành;",
        "Căn cứ Nghị định của Chính phủ quy định về bồi thường, hỗ trợ và tái định cư;",
        "Xét đề nghị của Trưởng phòng Tài nguyên và Môi trường tại tờ trình kèm theo,",
        "Điều 1. Phê duyệt nội dung theo hồ sơ đã được thẩm định, gồm các hạng mục sau.",
        "Điều 2. Các đơn vị liên quan có trách nhiệm tổ chức thực hiện đúng tiến độ.",
        "Điều 3. Quyết định này có hiệu lực thi hành kể từ ngày ký ban hành."]
SIGNERS = ["Nguyễn Văn An", "Trần Thị Thu Trang", "Lê Minh Dũng", "Phạm Thị Giang", "Đỗ Quốc Khánh"]

VARIANTS = ["clean", "tilt", "blur", "noise", "dim", "small", "perspective", "jpeg"]


def _font(name: str, size: int):
    return ImageFont.truetype(str(FONTS / name), size)


def _page(rng: random.Random):
    page = Image.new("L", PAGE, 246)
    draw = ImageDraw.Draw(page)
    regular, bold, italic = _font("times.ttf", 28), _font("timesbd.ttf", 28), _font("timesi.ttf", 28)
    title_font, motto = _font("timesbd.ttf", 36), _font("timesbd.ttf", 24)
    lines: list[dict] = []
    fields: dict[str, dict] = {}

    def put(text, y, font, center=None, x=None, field=None, value=None):
        width = draw.textlength(text, font=font)
        x = center - width / 2 if center is not None else x
        draw.text((x, y), text, font=font, fill=25)
        box = [round(v) for v in draw.textbbox((x, y), text, font=font)]
        lines.append({"text": text, "box": box})
        if field:
            fields[field] = {"value": value or text, "box": box}

    agency, place = rng.choice(AGENCIES), rng.choice(PLACES)
    kind, code = rng.choice(KINDS)
    number = f"{rng.randint(1, 999)}/{code}"
    day, month, year = rng.randint(1, 28), rng.randint(1, 12), rng.randint(2015, 2026)
    words = agency.split()
    cut = len(words) // 2 + 1
    left, right = 270, 770
    put(" ".join(words[:cut]), 80, motto, center=left, field=None)
    put(" ".join(words[cut:]), 112, motto, center=left)
    fields["tac_gia"] = {"value": agency, "box": [min(lines[0]["box"][0], lines[1]["box"][0]), lines[0]["box"][1],
                                                  max(lines[0]["box"][2], lines[1]["box"][2]), lines[1]["box"][3]]}
    put("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 80, motto, center=right)
    put("Độc lập - Tự do - Hạnh phúc", 112, motto, center=right)
    put(f"Số: {number}", 180, regular, center=left, field="so_hieu", value=number)
    put(f"{place}, ngày {day} tháng {month} năm {year}", 180, italic, center=right, field="ngay",
        value=f"ngày {day} tháng {month} năm {year}")
    put(kind, 290, title_font, center=540)
    subject = rng.choice(SUBJECTS).split()
    parts = [" ".join(subject[:8]), " ".join(subject[8:])]
    top = len(lines)
    for i, part in enumerate(p for p in parts if p):
        put(part, 345 + 36 * i, bold, center=540)
    boxes = [l["box"] for l in lines[top:]]
    fields["tieu_de"] = {"value": " ".join(subject), "box": [min(b[0] for b in boxes), boxes[0][1],
                                                            max(b[2] for b in boxes), boxes[-1][3]]}
    y = 470
    for sentence in rng.sample(BODY, 5):
        row = ""
        for word in sentence.split():
            if draw.textlength(f"{row} {word}", font=regular) > 900:
                put(row, y, regular, x=90)
                y, row = y + 42, word
            else:
                row = f"{row} {word}".strip()
        put(row, y, regular, x=90)
        y += 62
    put("TM. ỦY BAN NHÂN DÂN", y + 60, bold, center=760)
    put(rng.choice(SIGNERS), y + 250, bold, center=760)
    return page, lines, fields


def _perspective_coefficients(src, dst):
    """Hệ số cho PIL: ánh xạ điểm ảnh ĐÍCH về điểm ảnh NGUỒN."""
    rows, values = [], []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); values.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y]); values.append(v)
    return np.linalg.solve(np.array(rows, float), np.array(values, float))


def _forward(coefficients, x: float, y: float) -> tuple[float, float]:
    """Điểm nguồn → điểm đích, từ hệ số đích→nguồn."""
    h = np.append(coefficients, 1.0).reshape(3, 3)
    u, v, w = np.linalg.inv(h) @ np.array([x, y, 1.0])
    return u / w, v / w


def _distort(page: Image.Image, variant: str, rng: random.Random):
    """→ (khung hình, hàm đổi hộp của trang sang hộp trên khung)."""
    frame = Image.new("L", FRAME, 90)
    off = ((FRAME[0] - PAGE[0]) // 2, (FRAME[1] - PAGE[1]) // 2)
    frame.paste(page, off)
    points = lambda b: [(b[0] + off[0], b[1] + off[1]), (b[2] + off[0], b[1] + off[1]),
                        (b[2] + off[0], b[3] + off[1]), (b[0] + off[0], b[3] + off[1])]
    move = lambda x, y: (x, y)
    if variant in ("tilt", "perspective"):
        w, h = FRAME
        if variant == "tilt":
            angle = np.radians(rng.choice([-2.5, 2.0, 3.0]))
            c, s, cx, cy = np.cos(angle), np.sin(angle), w / 2, h / 2
            turn = lambda x, y: (cx + c * (x - cx) - s * (y - cy), cy + s * (x - cx) + c * (y - cy))
            corners = [turn(*p) for p in [(0, 0), (w, 0), (w, h), (0, h)]]
        else:
            corners = [(rng.randint(30, 70), rng.randint(40, 90)), (w - rng.randint(0, 20), rng.randint(0, 30)),
                       (w, h), (0, h - rng.randint(10, 40))]
        coefficients = _perspective_coefficients([(0, 0), (w, 0), (w, h), (0, h)], corners)
        frame = frame.transform(FRAME, Image.Transform.PERSPECTIVE, tuple(coefficients), Image.Resampling.BICUBIC, fillcolor=90)
        move = lambda x, y: _forward(coefficients, x, y)
    elif variant == "blur":
        frame = frame.filter(ImageFilter.GaussianBlur(1.4))
    elif variant == "noise":
        noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 14, (FRAME[1], FRAME[0]))
        frame = Image.fromarray(np.clip(np.asarray(frame, float) + noise, 0, 255).astype(np.uint8))
    elif variant == "dim":
        shade = np.linspace(0.75, 0.32, FRAME[0])[None, :]
        frame = Image.fromarray((np.asarray(frame, float) * shade).astype(np.uint8))
    elif variant == "jpeg":
        buffer = io.BytesIO()
        frame.save(buffer, "JPEG", quality=28)
        frame = Image.open(buffer).convert("L")
    scale = 1.0
    if variant == "small":
        scale = 0.67                         # tương đương camera 720p
        frame = frame.resize((round(FRAME[0] * scale), round(FRAME[1] * scale)), Image.Resampling.LANCZOS)

    def box(b):
        moved = [move(*p) for p in points(b)]
        xs, ys = [p[0] * scale for p in moved], [p[1] * scale for p in moved]
        return [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]

    return frame.convert("RGB"), box


def make(out: Path, count: int, seed: int = 2026) -> int:
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for n in range(count):
        for variant in VARIANTS:
            rng = random.Random(f"{seed}-{n}")                 # cùng nội dung cho mọi biến thể
            page, lines, fields = _page(rng)
            image, box = _distort(page, variant, rng)
            stem = f"doc{n:02d}_{variant}"
            image.save(out / f"{stem}.png")
            truth = {"variant": variant, "synthetic": True,
                     "fields": {k: {"value": v["value"], "box": box(v["box"])} for k, v in fields.items()},
                     "lines": [{"text": l["text"], "box": box(l["box"])} for l in lines]}
            (out / f"{stem}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
            made += 1
    return made


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("testdata/ocr/synth"))
    p.add_argument("--count", type=int, default=8)
    a = p.parse_args()
    print(f"{make(a.out, a.count)} ảnh → {a.out}")


if __name__ == "__main__":
    main()
