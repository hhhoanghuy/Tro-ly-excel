"""Kiểm thử đường GẮN VÀO EXCEL ĐANG CHẠY (đường thật của sản phẩm, qua GetActiveObject + công cụ dòng lệnh).

Mở một cửa sổ Excel THẬT (hiện trên màn hình) trong vài chục giây, nên mặc định bị bỏ qua.
Chạy:  set VEA_TEST_ATTACH=1 && python -m pytest tests/test_excel_attach.py
Không chạy nếu đang có Excel khác mở (tránh gắn nhầm vào Excel của người dùng).
"""
import os
import subprocess
import time
from pathlib import Path

import pytest

win32com = pytest.importorskip("win32com.client")
pywintypes = pytest.importorskip("pywintypes")

from vea.excel import ExcelController, ExcelNotRunning, UndoJournal
from vea.excel.cli import main as cli_main
from vea.excel.controller import find_running_excel

_CANDIDATES = [Path(root, r"Microsoft Office\Root\Office16\EXCEL.EXE")             # Excel 64-bit, rồi 32-bit
               for root in (r"C:\Program Files", r"C:\Program Files (x86)")]
EXCEL = next((p for p in _CANDIDATES if p.exists()), _CANDIDATES[0])
pytestmark = pytest.mark.skipif(os.environ.get("VEA_TEST_ATTACH") != "1" or not EXCEL.exists(),
                                reason="đặt VEA_TEST_ATTACH=1 để mở Excel thật")


def _excel_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/NH"], capture_output=True, text=True).stdout
    return "EXCEL.EXE" in out


@pytest.fixture(scope="module")
def real_excel():
    if _excel_running():
        pytest.skip("Đang có Excel khác chạy; không thử để tránh gắn nhầm vào Excel của người dùng")
    with pytest.raises(ExcelNotRunning):
        ExcelController.attach()                                      # chưa mở Excel → báo rõ, không tự mở
    proc = subprocess.Popen([str(EXCEL)])
    app = None
    for _ in range(80):
        app = find_running_excel()
        if app is not None:
            break
        time.sleep(0.5)
    if app is None:
        pytest.fail("Không gắn được vào Excel vừa mở sau 40 giây (kể cả bằng cửa sổ)")
    app.DisplayAlerts = False
    wb = app.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Name = "DS"
    ws.Range("A1:C1").Value = ("Họ tên", "Phòng ban", "Ngày sinh")
    ws.Range("A2:C4").Value = (("Nguyễn Văn An", "Kế toán", 31118), ("Trần Thị Thu Trang", "Văn phòng", None), ("Lê Minh Dũng", "Kế toán", 29226))
    ws.Columns("C").ColumnWidth = 14                      # cột hẹp làm Range.Text của ô ngày thành "########"
    ws.Range("A2").Select()
    yield app
    try:
        for i in range(app.Workbooks.Count, 0, -1):
            app.Workbooks(i).Close(SaveChanges=False)
    finally:
        app.Quit()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass


def test_attach_finds_the_running_instance(real_excel, tmp_path):
    c = ExcelController.attach(UndoJournal(tmp_path / "j.jsonl"))
    assert c.state().active_sheet == "DS"
    t, m = c.find("nguyen van an")
    assert m[0].address == "A2"


def test_cli_read_only_commands_and_write_guard(real_excel, capsys):
    assert cli_main(["state"]) == 0
    assert "DS" in capsys.readouterr().out
    assert cli_main(["find", "tran thi thu trang"]) == 0
    assert "A3" in capsys.readouterr().out
    assert cli_main(["empty", "ngày sinh"]) == 0
    assert "1 dòng trống" in capsys.readouterr().out
    assert cli_main(["row"]) == 0                                       # dòng của ô đang chọn (A2)
    assert "Nguyễn Văn An" in capsys.readouterr().out
    assert cli_main(["write", "x", "C3"]) == 2                          # thiếu --allow-write: bị từ chối
    assert find_running_excel().ActiveWorkbook.Worksheets("DS").Range("C3").Value2 is None
    assert cli_main(["write", "x", "A2", "--allow-write"]) == 3         # ô có dữ liệu: cần xác nhận
    assert "CẦN XÁC NHẬN" in capsys.readouterr().out
    assert cli_main(["write", "05/03/1978", "C3", "--kind", "date", "--allow-write"]) == 0
    assert find_running_excel().ActiveWorkbook.Worksheets("DS").Range("C3").Text == "05/03/1978"
    assert cli_main(["undo", "--allow-write"]) == 0
    assert find_running_excel().ActiveWorkbook.Worksheets("DS").Range("C3").Value2 is None
