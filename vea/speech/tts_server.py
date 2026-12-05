"""Máy chủ TTS chạy trong venv riêng (.venv_tts) – tách khỏi tiến trình chính (lý do: vieneu kéo gradio/librosa/numba ~700 MB,
và TTS dùng nhiều CPU; tách riêng giúp lỗi TTS không làm sập ứng dụng).

Giao thức:  stdin  = các dòng JSON UTF-8:  {"cmd":"say","id":1,"text":"...","voice":"Quốc Tuấn"} | {"cmd":"cancel"} | {"cmd":"quit"}
            stdout = khung nhị phân  <BII (kiểu, id, độ dài) + dữ liệu:  1=âm thanh float32  2=kết thúc JSON  3=lỗi JSON  4=sẵn sàng JSON
Mọi thứ khác in ra stdout bị chuyển sang stderr để không làm hỏng khung.
"""
from __future__ import annotations

import json
import os
import queue
import struct
import sys
import threading
import time

AUDIO, END, ERROR, READY = 1, 2, 3, 4


def main() -> None:
    out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)                                       # print() của thư viện không được chen vào kênh nhị phân
    sys.stdin.reconfigure(encoding="utf-8")
    lock = threading.Lock()

    def send(kind: int, job: int, payload: bytes) -> None:
        with lock:
            out.write(struct.pack("<BII", kind, job, len(payload)) + payload)

    threads = int(os.environ.get("VEA_TTS_THREADS", "4"))
    try:
        from vieneu import Vieneu
        tts = Vieneu(mode="v3turbo", device="cpu", backend="onnx", precision="fp32", threads=threads)
        voices = [v[1] for v in tts.list_preset_voices()]
        list(tts.infer_stream("Xin chào."))              # khởi động
    except BaseException as e:  # noqa: BLE001
        send(ERROR, 0, json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False).encode())
        return
    send(READY, 0, json.dumps({"sample_rate": tts.sample_rate, "voices": voices}, ensure_ascii=False).encode())

    jobs: queue.Queue = queue.Queue()
    cancel = threading.Event()

    def reader() -> None:
        for line in sys.stdin:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("cmd") == "cancel":
                cancel.set()
            elif msg.get("cmd") == "say":
                jobs.put(msg)
            elif msg.get("cmd") == "quit":
                jobs.put(None)
                return
        jobs.put(None)

    threading.Thread(target=reader, daemon=True).start()
    while True:
        job = jobs.get()
        if job is None:
            return
        cancel.clear()
        t0 = time.perf_counter()
        n = 0
        first = None
        try:
            for ch in tts.infer_stream(job["text"], voice=job.get("voice")):
                if cancel.is_set():
                    break
                import numpy as np
                a = np.asarray(ch, dtype=np.float32).reshape(-1)
                if first is None:
                    first = time.perf_counter() - t0
                n += len(a)
                send(AUDIO, job["id"], a.tobytes())
            send(END, job["id"], json.dumps({"cancelled": cancel.is_set(), "samples": n, "first_s": first,
                                             "total_s": time.perf_counter() - t0}).encode())
        except BaseException as e:  # noqa: BLE001
            send(ERROR, job["id"], json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False).encode())


if __name__ == "__main__":
    main()
