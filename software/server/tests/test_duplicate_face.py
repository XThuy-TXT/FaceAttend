"""Mỗi gương mặt chỉ thuộc một nhân viên: chặn lúc đăng ký, từ chối khi dữ liệu cũ bị trùng."""
import numpy as np

from app.face_engine import FaceMatcher

RED, BLUE = (0, 0, 255), (255, 0, 0)


def vec(seed):
    return np.random.default_rng(seed).normal(size=128).astype(np.float32)


def add(client, code):
    return client.post("/api/employees", json={"code": code, "name": f"Tên {code}"}).json()["id"]


def enroll(client, jpeg_factory, emp_id, color):
    return client.post(f"/api/employees/{emp_id}/faces", files={"image": ("f.jpg", jpeg_factory(color), "image/jpeg")})


def recognize(client, jpeg_factory, color):
    return client.post("/api/recognize", files={"image": ("f.jpg", jpeg_factory(color), "image/jpeg")}).json()


def test_matcher_refuses_only_the_conflicting_face():
    m = FaceMatcher(0.4)
    m.load([(1, vec(1)), (2, vec(1) + 0.3 * vec(9)), (3, vec(3))])
    assert list(m.conflicts) == [(1, 2)]
    r = m.match(vec(1))
    assert not r.accepted and r.employee_id is None and r.duplicate_ids == (1, 2)
    assert m.match(vec(3)).employee_id == 3
    m.load([(1, vec(1)), (3, vec(3))])
    assert not m.conflicts and m.match(vec(1)).employee_id == 1


def test_enroll_same_face_for_second_employee_is_blocked(client, jpeg_factory):
    a, b = add(client, "NV1"), add(client, "NV2")
    assert enroll(client, jpeg_factory, a, RED).status_code == 201
    assert enroll(client, jpeg_factory, a, RED).status_code == 201  # thêm ảnh cho chính người đó vẫn được
    r = enroll(client, jpeg_factory, b, RED)
    assert r.status_code == 409 and "NV1" in r.json()["detail"]
    assert client.get(f"/api/employees/{b}").json()["faces"] == 0
    assert enroll(client, jpeg_factory, b, BLUE).status_code == 201


def test_inactive_owner_still_blocks_until_faces_removed(client, jpeg_factory):
    a, b = add(client, "NV1"), add(client, "NV2")
    enroll(client, jpeg_factory, a, RED)
    assert client.put(f"/api/employees/{a}", json={"active": 0}).status_code == 200
    r = enroll(client, jpeg_factory, b, RED)
    assert r.status_code == 409 and "đã nghỉ" in r.json()["detail"]
    client.delete(f"/api/employees/{a}/faces")
    assert enroll(client, jpeg_factory, b, RED).status_code == 201


def test_old_duplicates_are_listed_and_never_recorded(client, jpeg_factory):
    a, b = add(client, "NV1"), add(client, "NV2")
    enroll(client, jpeg_factory, a, BLUE)
    enroll(client, jpeg_factory, b, RED)
    # giả lập dữ liệu cũ: ảnh mặt của NV1 cũng nằm ở NV2
    db = client.app_ref.state.db
    db.add_embedding(b, dict(db.all_embeddings())[a])
    client.put(f"/api/employees/{b}", json={"name": "Tên NV2"})  # nạp lại bộ so khớp
    dup = client.get("/api/faces/duplicates").json()
    assert [e["code"] for e in dup[0]["employees"]] == ["NV1", "NV2"]
    r = recognize(client, jpeg_factory, BLUE)
    assert not r["recognized"] and r["reason"] == "duplicate_face" and "attendance" not in r
    assert client.get("/api/attendance").json() == []
    client.delete(f"/api/employees/{b}/faces")
    assert client.get("/api/faces/duplicates").json() == []
    assert recognize(client, jpeg_factory, BLUE)["employee"]["code"] == "NV1"
