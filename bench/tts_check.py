"""Kiểm tra giọng TTS bằng cách cho STT nghe lại (round-trip): PhoWhisper nhận diện được bao nhiêu so với câu gốc.

  python -m bench.tts_check                 # mọi giọng trong results/tts/
  python -m bench.tts_check --voices Quoc_Tuan,Minh_Duc

Đo được: mức DỄ NGHE/RÕ LỜI (máy nghe ra đúng chữ không), mức âm lượng, đoạn im lặng/cắt cụt.
KHÔNG đo được: độ tự nhiên, ngữ điệu, "chất giọng quảng cáo" – phải do người nghe.
Lưu ý: STT hay trả chữ số ("125") trong khi câu gốc viết bằng chữ ("một trăm hai mươi lăm") nên WER bị đẩy lên; xem cột hyp.
"""
from __future__ import annotations

import argparse
import json

import jiwer
import soundfile as sf

from .config import ROOT, add_cuda_dlls, setup_console
from .recorder import analyze, resample
from .stt_bench import load_model, transcribe
from .textnorm import normalize
from .tts_bench import SENTENCES, OUT_DIR

MODEL = ROOT / "models" / "phowhisper-small-ct2-int8"


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    p.add_argument("--voices", help="tên thư mục giọng, cách nhau bằng dấu phẩy (mặc định: tất cả)")
    p.add_argument("--device", default="cuda")
    args = p.parse_args()
    dirs = [d for d in sorted(OUT_DIR.iterdir()) if d.is_dir()]
    if args.voices:
        want = {v.strip() for v in args.voices.split(",")}
        dirs = [d for d in dirs if d.name in want]
    if args.device == "cuda":
        add_cuda_dlls()
    model = load_model(str(MODEL), "int8", 4, args.device)
    transcribe(model, __import__("numpy").zeros(16000, dtype="float32"), 5)
    report = {}
    for d in dirs:
        refs, hyps, rows = [], [], []
        for sid, text in SENTENCES:
            f = d / f"{sid}.wav"
            if not f.exists():
                continue
            a, sr = sf.read(str(f), dtype="float32")
            a16 = resample(a, sr, 16000)
            hyp = transcribe(model, a16, 5)
            st = analyze(a16, 16000)
            w = jiwer.wer(normalize(text), normalize(hyp))
            refs.append(normalize(text)); hyps.append(normalize(hyp))
            rows.append({"id": sid, "wer": round(w * 100, 1), "hyp": hyp, "dur": st["duration_s"], "peak": st["peak_dbfs"],
                         "trail_s": st["trail_silence_s"]})
        if rows:
            report[d.name] = {"wer_total": round(jiwer.wer(refs, hyps) * 100, 1), "rows": rows}
            print(f"\n== {d.name}: WER nghe-lại {report[d.name]['wer_total']}%")
            for r in rows:
                print(f"  {r['id']} {r['wer']:5.1f}%  cuối-lặng {r['trail_s']:.2f}s  {r['hyp']}")
    (OUT_DIR / "roundtrip.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nTóm tắt:", {k: v["wer_total"] for k, v in report.items()})


if __name__ == "__main__":
    main()
