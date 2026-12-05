"""Lỗi của lớp Excel. Mọi lỗi có `message` tiếng Việt để đọc cho người dùng."""
from __future__ import annotations


class ExcelError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ExcelNotRunning(ExcelError):
    """Không có Excel nào đang mở. Ứng dụng không tự mở Excel."""


class ExcelBusy(ExcelError):
    """Excel đang bận (thường là đang sửa nội dung ô hoặc có hộp thoại)."""


class NotFound(ExcelError):
    """Không tìm thấy workbook/sheet/cột."""


class Ambiguous(ExcelError):
    """Có nhiều kết quả khớp, cần người dùng chọn."""

    def __init__(self, message: str, candidates: list[str]):
        super().__init__(message)
        self.candidates = candidates


class WriteBlocked(ExcelError):
    """Không được phép ghi (workbook chỉ đọc, sheet bị khóa, nhiều ô được chọn...)."""


class NeedsConfirmation(ExcelError):
    """Thao tác sẽ ghi đè dữ liệu có sẵn; cần xác nhận rõ ràng của người dùng."""

    def __init__(self, message: str, reason: str, address: str, current: str):
        super().__init__(message)
        self.reason = reason          # "overwrite" | "formula"
        self.address = address
        self.current = current


class UndoConflict(ExcelError):
    """Ô đã bị thay đổi sau thao tác cần hoàn tác."""
