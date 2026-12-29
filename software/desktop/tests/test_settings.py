"""Cấu hình lưu trên máy của app Desktop (địa chỉ máy chủ, camera)."""
from faceattend_desktop.settings import load_config, normalize_server, save_config


def test_save_then_load(tmp_path):
    p = tmp_path / "FaceAttend" / "config.json"
    assert load_config(p) == {"server": "http://127.0.0.1:8000", "camera": 0}  # chưa có file thì dùng mặc định
    save_config({"server": "192.168.1.10:8000/", "camera": "1"}, p)
    assert load_config(p) == {"server": "http://192.168.1.10:8000", "camera": 1}


def test_broken_file_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("hỏng", encoding="utf-8")
    assert load_config(p)["server"] == "http://127.0.0.1:8000"


def test_normalize_server():
    assert normalize_server("https://a.b/") == "https://a.b"
    assert normalize_server("  ") == "http://127.0.0.1:8000"
