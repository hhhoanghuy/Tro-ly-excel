"""OCR: ảnh → chữ + tọa độ + độ tin cậy.

Gói này KHÔNG được import vea.excel, vea.ui, vea.speech hay vea.ai (có test kiến trúc): thử được trên ảnh mẫu
mà không cần mở ứng dụng. Ảnh chỉ nằm trong bộ nhớ, không ghi file tạm.
"""
from .engines import ENGINES, OcrUnavailable, create_engine
from .image import annotate, load_image
from .types import OcrLine, OcrResult, OcrWord

__all__ = ["ENGINES", "OcrLine", "OcrResult", "OcrUnavailable", "OcrWord", "annotate", "create_engine", "load_image"]
