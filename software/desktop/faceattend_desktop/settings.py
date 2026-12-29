"""Lưu cấu hình Desktop (địa chỉ máy chủ, camera) vào file JSON để bản .exe chạy không cần tham số dòng lệnh."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULTS = {"server": "http://127.0.0.1:8000", "camera": 0}


def config_path() -> Path:
    """Windows: %APPDATA%\\FaceAttend\\config.json; máy khác: ~/.config/faceattend/config.json."""
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "FaceAttend" / "config.json"
    return Path.home() / ".config" / "faceattend" / "config.json"


def normalize_server(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULTS["server"]
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url


def load_config(path: Path | None = None) -> dict:
    p = path or config_path()
    cfg = dict(DEFAULTS)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg["server"] = normalize_server(str(data.get("server", cfg["server"])))
            cfg["camera"] = int(data.get("camera", cfg["camera"]))
    except (OSError, ValueError, TypeError):
        pass
    return cfg


def save_config(cfg: dict, path: Path | None = None) -> Path:
    p = path or config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    out = {"server": normalize_server(cfg.get("server", "")), "camera": int(cfg.get("camera", 0))}
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
