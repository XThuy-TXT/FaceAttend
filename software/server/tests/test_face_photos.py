"""Xem và xoá từng ảnh khuôn mặt đã đăng ký."""
import sqlite3

import cv2
import numpy as np

from app.db import Database

RED, BLUE = (0, 0, 255), (255, 0, 0)


def add(client, code):
    return client.post("/api/employees", json={"code": code, "name": f"Tên {code}"}).json()["id"]


def enroll(client, jpeg_factory, emp_id, color):
    r = client.post(f"/api/employees/{emp_id}/faces", files={"image": ("f.jpg", jpeg_factory(color), "image/jpeg")})
    assert r.status_code == 201
    return r.json()["id"]


def recognized(client, jpeg_factory, color):
    r = client.post("/api/recognize", files={"image": ("f.jpg", jpeg_factory(color), "image/jpeg")})
    return r.json()["recognized"]


def test_list_view_and_delete_one(client, jpeg_factory):
    a, b = add(client, "NV1"), add(client, "NV2")
    f1, f2 = enroll(client, jpeg_factory, a, RED), enroll(client, jpeg_factory, a, RED)
    g = enroll(client, jpeg_factory, b, BLUE)
    assert [(f["id"], f["has_photo"]) for f in client.get(f"/api/employees/{a}/faces").json()] == [(f1, True), (f2, True)]

    r = client.get(f"/api/employees/{a}/faces/{f1}/photo")
    assert r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"] == "no-store"
    assert cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR) is not None

    # không xem hoặc xoá được ảnh của người khác qua mã nhân viên này
    assert client.get(f"/api/employees/{a}/faces/{g}/photo").status_code == 404
    assert client.delete(f"/api/employees/{a}/faces/{g}").status_code == 404

    assert client.delete(f"/api/employees/{a}/faces/{f1}").json() == {"deleted": f1, "faces": 1}
    assert client.delete(f"/api/employees/{a}/faces/{f1}").status_code == 404
    assert recognized(client, jpeg_factory, RED)
    client.delete(f"/api/employees/{a}/faces/{f2}")
    assert not recognized(client, jpeg_factory, RED)  # xoá ảnh cuối thì không nhận ra nữa
    assert recognized(client, jpeg_factory, BLUE)


def test_photos_need_login(client, jpeg_factory):
    a = add(client, "NV1")
    f = enroll(client, jpeg_factory, a, RED)
    client.headers.pop("Authorization")
    assert client.get(f"/api/employees/{a}/faces").status_code == 401
    assert client.get(f"/api/employees/{a}/faces/{f}/photo").status_code == 401
    assert client.delete(f"/api/employees/{a}/faces/{f}").status_code == 401


def test_old_database_keeps_samples(tmp_path):
    p = str(tmp_path / "old.db")
    db = Database(p)
    emp = db.create_employee({"code": "NV1", "name": "An"})["id"]
    db.add_embedding(emp, np.ones(128))
    db._conn.close()
    con = sqlite3.connect(p)  # CSDL tạo trước khi có cột ảnh
    con.execute("ALTER TABLE face_embeddings DROP COLUMN photo")
    con.commit()
    con.close()
    db = Database(p)
    face = db.list_faces(emp)[0]
    assert face["has_photo"] is False and db.face_photo(emp, face["id"]) is None
    assert len(db.all_embeddings()) == 1 and db.delete_face(emp, face["id"]) == 1
