"""Trợ lý AI tùy chọn (Claude API). Mặc định tắt; chỉ dùng các công cụ định sẵn."""
from .agent import AiAnswer, AiError, AiTool, AiAssistant
from .keys import delete_key, has_key, load_key, save_key

__all__ = ["AiAnswer", "AiError", "AiTool", "AiAssistant", "delete_key", "has_key", "load_key", "save_key"]
