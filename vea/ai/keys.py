"""API key lưu trong Windows Credential Manager (không ghi vào file của dự án, không dùng biến môi trường)."""
from __future__ import annotations

import pywintypes
import win32cred

TARGET = "VoiceExcelAssistant/anthropic"


def save_key(key: str, target: str = TARGET) -> None:
    key = key.strip()
    if not key:
        raise ValueError("API key trống")
    win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": target, "UserName": "api-key",
                         "CredentialBlob": key, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)


def load_key(target: str = TARGET) -> str | None:
    try:
        cred = win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error:
        return None
    blob = cred.get("CredentialBlob")
    if not blob:
        return None
    return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)


def has_key(target: str = TARGET) -> bool:
    return load_key(target) is not None


def delete_key(target: str = TARGET) -> None:
    try:
        win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error:
        pass
