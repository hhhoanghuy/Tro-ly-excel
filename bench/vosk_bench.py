"""Đo Vosk (nhận diện kiểu streaming) trên bản ghi.

  python -m bench.vosk_bench --session spk01_quiet --name S4_vosk_vn04

Độ trễ sau khi thả phím = thời gian xử lý đoạn cuối + FinalResult, vì phần đầu đã được xử lý trong lúc nói
(mô phỏng: nạp đều các khối 0,1 s; chỉ đo khối cuối cùng). Cũng ghi tổng thời gian xử lý và RTF.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

import numpy as np
import psutil
import soundfile as sf

from .config import MODELS_DIR, ROOT, setup_console
from .dataset import export, load_sentences
from .scoring import score

RESULTS_DIR = ROOT / "results"
CHUNK = 1600  # 0,1 s


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    p.add_argument("--session", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--model", default=str(MODELS_DIR / "vosk-model-vn-0.4"))
    args = p.parse_args()

    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    manifest = export(args.session, load_sentences())
    refs = [json.loads(l) for l in manifest.read_text(encoding="utf-8").splitlines() if l.strip()]
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    model = Model(args.model)
    load_s = time.perf_counter() - t0
    rss1 = proc.memory_info().rss

    rows, tails, totals, durs = [], [], [], []
    first_partial = []
    for r in refs:
        audio, sr = sf.read(r["audio"], dtype="int16")
        assert sr == 16000
        pcm = audio.tobytes()
        rec = KaldiRecognizer(model, 16000)
        step = CHUNK * 2
        chunks = [pcm[i:i + step] for i in range(0, len(pcm), step)]
        t_all = time.perf_counter()
        for c in chunks[:-1]:
            rec.AcceptWaveform(c)
        t_tail = time.perf_counter()
        rec.AcceptWaveform(chunks[-1])
        text = json.loads(rec.FinalResult()).get("text", "")
        now = time.perf_counter()
        tail, total = now - t_tail, now - t_all
        rows.append({"id": r["id"], "hyp": text, "latency_s": round(tail, 3), "audio_s": r["duration_s"]})
        tails.append(tail); totals.append(total); durs.append(r["duration_s"])
        print(f"{r['id']:<8} {r['duration_s']:>5.1f}s  sau-thả {tail:5.3f}s  tổng {total:5.2f}s  {text}")

    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{args.name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
    summary = {
        "name": args.name, "model": args.model, "n": len(refs), "load_s": round(load_s, 2),
        "ram_model_delta_mb": round((rss1 - rss0) / 2**20), "ram_after_run_mb": round(proc.memory_info().rss / 2**20),
        "latency_after_release_avg_s": round(statistics.mean(tails), 3), "latency_after_release_max_s": round(max(tails), 3),
        "rtf": round(sum(totals) / sum(durs), 3), "scores": score(refs, {x["id"]: x for x in rows}, "spoken"),
    }
    (RESULTS_DIR / f"{args.name}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps({k: v for k, v in summary.items() if k != "scores"} | {"DICTATION": summary["scores"]["DICTATION"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
