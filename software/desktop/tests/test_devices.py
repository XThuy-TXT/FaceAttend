"""Màn hình thiết bị và kết quả mở cửa từ xa của Desktop (phần không cần giao diện)."""
from faceattend_desktop.client import ApiClient
from faceattend_desktop.logic import access_row, device_row, open_result

ST = {"id": "station-01", "kind": "station", "zone": "Cửa chính", "online": True, "door": "CLOSED", "relay": "OPEN",
      "last_seen": "2026-12-28T08:00:00"}
CMD = {"id": "a", "zone": "Cửa chính", "unlock_ms": 5000, "message": "Trạm không xác nhận"}


def test_device_row():
    assert device_row(ST) == ("station-01", "Trạm cửa", "Cửa chính", "Đang kết nối", "Đang mở", "Đang nhả khoá",
                              "2026-12-28 08:00:00")
    assert device_row({**ST, "relay": "CLOSED"})[4:6] == ("Đóng", "Đang khoá")
    assert device_row({**ST, "relay": "CLOSED", "door": "OPEN"})[4] == "Mở khi đã khoá"  # LCD trạm hiện "MO!"
    off = device_row({**ST, "online": False, "door": None, "relay": None, "last_seen": None})
    assert off[3:] == ("Mất kết nối", "Chưa rõ", "Chưa rõ", "Chưa từng kết nối")
    assert device_row({"id": "cam", "kind": "camera", "online": False})[4:6] == ("–", "–")


def test_open_result_only_ok_when_confirmed():
    assert open_result({**CMD, "status": "DONE"})[1] == "ok"
    text, tone = open_result({**CMD, "status": "FAILED"})
    assert tone == "err" and "Trạm không xác nhận" in text


def test_access_row_remote_failed():
    row = access_row({"ts": "2026-12-28T08:00:00", "zone": "Cửa chính", "method": "REMOTE", "result": "FAILED"})
    assert row[5] == "Lệnh thất bại"


class Scripted(ApiClient):
    def __init__(self, *statuses):
        super().__init__()
        self.statuses, self.sent = list(statuses), []

    def _req(self, method, path, params=None, json_body=None, **_):
        self.sent.append((method, path, json_body))
        return {**CMD, "status": self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]}


def test_open_door_wait_polls_until_done():
    api = Scripted("PENDING", "SENT", "DONE")
    assert api.open_door_wait(1, "x", interval=0)["status"] == "DONE"
    assert api.sent == [("POST", "/access/open", {"zone_id": 1, "reason": "x"}),
                        ("GET", "/access/open/a", None), ("GET", "/access/open/a", None)]


def test_open_door_wait_times_out():
    assert Scripted("PENDING").open_door_wait(1, timeout=0, interval=0.01)["status"] == "FAILED"
