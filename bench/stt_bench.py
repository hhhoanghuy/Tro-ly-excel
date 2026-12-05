"""Đo STT (faster-whisper) trên bản ghi: độ chính xác, độ trễ sau khi thả phím, RAM, thời gian nạp model.

  python -m bench.stt_bench --session spk01_quiet --model small --name S1_small_int8
  python -m bench.stt_bench --session spk01_quiet --model small --beam 1 --name S1_small_greedy
  python -m bench.stt_bench --session spk01_quiet --model <thư mục CT2> --name S2_phowhisper_small

--model nhận tên Whisper (tiny/base/small/medium) hoặc đường dẫn thư mục model CTranslate2.
Độ trễ đo từ lúc có đủ âm thanh đến khi có toàn bộ văn bản (không gồm thời gian nói).
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import soundfile as sf

from .config import ROOT, TESTSET_CSV, add_cuda_dlls, setup_console
from .dataset import export, load_sentences
from .lexicon import hotwords as lexicon_hotwords, load as load_lexicon
from .scoring import score

RESULTS_DIR = ROOT / "results"


class PeakRss:
    """Lấy mẫu RSS của tiến trình để biết RAM đỉnh."""

    def __init__(self, interval: float = 0.02):
        self.proc, self.interval, self.peak, self._stop = psutil.Process(), interval, 0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(self.interval)

    def __enter__(self):
        self.peak = self.proc.memory_info().rss
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()


def gpu_used_mb() -> int | None:
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.split()
        return int(out[0])
    except Exception:  # noqa: BLE001
        return None


def load_model(name: str, compute_type: str, threads: int, device: str = "cpu"):
    if device == "cuda":
        add_cuda_dlls()
    from faster_whisper import WhisperModel
    return WhisperModel(name, device=device, compute_type=compute_type, cpu_threads=threads)


def transcribe(model, audio: np.ndarray, beam: int, language: str = "vi", hotwords: str | None = None,
               prompt: str | None = None) -> str:
    segments, _ = model.transcribe(
        audio, language=language, beam_size=beam, vad_filter=False, condition_on_previous_text=False,
        without_timestamps=True, hotwords=hotwords, initial_prompt=prompt, temperature=0.0)
    return " ".join(s.text.strip() for s in segments).strip()


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Đo STT")
    p.add_argument("--session", required=True)
    p.add_argument("--sentences", type=Path, default=TESTSET_CSV, help="file câu CSV (mặc định: bộ 120 câu)")
    p.add_argument("--model", default="small")
    p.add_argument("--name", required=True, help="tên lần chạy, ví dụ S1_small_int8")
    p.add_argument("--compute", default="int8")
    p.add_argument("--threads", type=int, default=4, help="số luồng CPU (máy có 4 nhân vật lý)")
    p.add_argument("--beam", type=int, default=5)
    p.add_argument("--device", default="cpu")
    p.add_argument("--lexicon", action="store_true", help="gợi ý từ vựng từ data/lexicon/ (hotwords)")
    p.add_argument("--prompt", help="initial_prompt ngắn gợi ý cho STT (ví dụ danh sách câu lệnh)")
    p.add_argument("--repeat", type=int, default=1, help="chạy lại để lấy độ trễ ổn định (lấy lần nhanh nhất mỗi câu)")
    args = p.parse_args()

    manifest = export(args.session, load_sentences(args.sentences))
    refs = [json.loads(l) for l in manifest.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not refs:
        raise SystemExit("Chưa có bản ghi nào trong phiên này.")
    hw = " ".join(lexicon_hotwords(load_lexicon())) if args.lexicon else None

    proc = psutil.Process()
    rss_before = proc.memory_info().rss
    vram_before = gpu_used_mb() if args.device == "cuda" else None
    t0 = time.perf_counter()
    with PeakRss() as load_peak:
        model = load_model(args.model, args.compute, args.threads, args.device)
    load_s = time.perf_counter() - t0
    rss_loaded = proc.memory_info().rss

    transcribe(model, np.zeros(16000, dtype=np.float32), args.beam, hotwords=hw, prompt=args.prompt)  # khởi động (warm-up)

    out_rows, lat_by_dur = [], []
    with PeakRss() as run_peak:
        cpu0 = proc.cpu_times()
        wall0 = time.perf_counter()
        for r in refs:
            audio, sr = sf.read(r["audio"], dtype="float32")
            assert sr == 16000, f"{r['id']}: sample rate {sr}"
            best, text = None, ""
            for _ in range(args.repeat):
                t = time.perf_counter()
                text = transcribe(model, audio, args.beam, hotwords=hw, prompt=args.prompt)
                d = time.perf_counter() - t
                best = d if best is None else min(best, d)
            out_rows.append({"id": r["id"], "hyp": text, "latency_s": round(best, 3), "audio_s": r["duration_s"]})
            lat_by_dur.append((r["duration_s"], best))
            print(f"{r['id']:<8} {r['duration_s']:>5.1f}s  {best:>5.2f}s  {text}")
        wall = time.perf_counter() - wall0
        cpu1 = proc.cpu_times()
        vram_after = gpu_used_mb() if args.device == "cuda" else None

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{args.name}.jsonl"
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out_rows) + "\n", encoding="utf-8")

    hyps = {x["id"]: x for x in out_rows}
    sc = score(refs, hyps, "spoken")   # chấm theo lời đã đọc; dạng viết cần module ITN (chưa có)
    near5 = [d for a, d in lat_by_dur if 4.0 <= a <= 6.5]
    cpu_s = (cpu1.user + cpu1.system) - (cpu0.user + cpu0.system)
    summary = {
        "name": args.name, "model": args.model, "compute": args.compute, "beam": args.beam, "threads": args.threads,
        "device": args.device, "lexicon": args.lexicon, "n": len(refs),
        "load_s": round(load_s, 2), "ram_after_load_mb": round(rss_loaded / 2**20), "ram_model_delta_mb": round((rss_loaded - rss_before) / 2**20),
        "ram_peak_run_mb": round(run_peak.peak / 2**20), "cpu_avg_pct_of_one_core": round(cpu_s / wall * 100),
        "vram_model_delta_mb": (vram_after - vram_before) if vram_after is not None and vram_before is not None else None,
        "latency_avg_s": round(statistics.mean(d for _, d in lat_by_dur), 3),
        "latency_max_s": round(max(d for _, d in lat_by_dur), 3),
        "latency_5s_clips_avg_s": round(statistics.mean(near5), 3) if near5 else None,
        "rtf": round(sum(d for _, d in lat_by_dur) / sum(a for a, _ in lat_by_dur), 3),
        "scores": sc,
    }
    (RESULTS_DIR / f"{args.name}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
