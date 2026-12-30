import pytest
from fastapi.testclient import TestClient

from main import app
from tests.helpers import auth_header, login


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _manager(client) -> str:
    return login(client, "manager", "Manager@12345")["access_token"]


def test_board_matches_the_demo_cards(client):
    token = _manager(client)
    board = client.get("/api/v1/assets/board", headers=auth_header(token))
    assert board.status_code == 200, board.text
    body = board.json()
    by_code = {card["pump"]["code"]: card for card in body["cards"]}
    gasoline = by_code["PUMP-01"]
    assert gasoline["tank"]["code"] == "T-01"
    assert gasoline["tank"]["percent"] == 76
    assert gasoline["tank"]["current_liters"] == "19000.000"
    assert gasoline["tank"]["capacity_liters"] == "25000.000"
    assert gasoline["tank"]["today_liters"] == "2850.000"
    assert gasoline["tank"]["card_band_label"] == "مستقر"
    assert [item["code"] for item in gasoline["nozzles"]] == ["N1", "N2"]
    assert gasoline["nozzles"][0]["current_meter"] == "680150.000"
    diesel = by_code["PUMP-D1"]
    assert diesel["pump"]["status"] == "maintenance"
    assert diesel["tank"]["percent"] == 22
    assert diesel["tank"]["card_band_label"] == "يحتاج صيانة"
    assert len(diesel["nozzles"]) == 2


def test_create_pump_on_free_tank(client):
    token = _manager(client)
    products = client.get("/api/v1/assets/board", headers=auth_header(token)).json()["products"]
    gasoline = next(item for item in products if item["code"] == "G95")
    tank_resp = client.post(
        "/api/v1/tanks",
        headers=auth_header(token),
        json={"name": "خزان للمضخة", "product_id": gasoline["id"], "capacity_liters": "8000"},
    )
    assert tank_resp.status_code == 201, tank_resp.text
    tank_id = tank_resp.json()["id"]
    created = client.post(
        "/api/v1/pumps",
        headers=auth_header(token),
        json={"code": "PUMP-NEW", "tank_id": tank_id},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["code"] == "PUMP-NEW"
    assert body["tank_id"] == tank_id


def test_two_pumps_cannot_share_a_tank(client):
    token = _manager(client)
    tanks = client.get("/api/v1/tanks", headers=auth_header(token)).json()["items"]
    tank = next(item for item in tanks if item["code"] == "T-01")
    response = client.post(
        "/api/v1/pumps",
        headers=auth_header(token),
        json={"code": "PUMP-99", "tank_id": tank["id"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "TANK_ALREADY_LINKED"
    assert "خزان" in response.json()["message"]


def test_new_nozzle_stays_on_its_pump(client):
    token = _manager(client)
    pumps = client.get("/api/v1/pumps", headers=auth_header(token)).json()["items"]
    pump = next(item for item in pumps if item["code"] == "PUMP-02")
    created = client.post(
        f"/api/v1/pumps/{pump['id']}/nozzles",
        headers=auth_header(token),
        json={"code": "N9", "label": "يمين", "initial_meter": "1234.500", "status": "ready"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["current_meter"] == "1234.500"
    board = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    by_code = {card["pump"]["code"]: card for card in board["cards"]}
    assert any(item["code"] == "N9" for item in by_code["PUMP-02"]["nozzles"])
    assert all(item["code"] != "N9" for item in by_code["PUMP-01"]["nozzles"])


def test_adjustment_round_trip_and_capacity_guard(client):
    token = _manager(client)
    products = client.get("/api/v1/assets/board", headers=auth_header(token)).json()["products"]
    gasoline = next(item for item in products if item["code"] == "G95")
    created = client.post(
        "/api/v1/tanks",
        headers=auth_header(token),
        json={"name": "خزان اختبار", "product_id": gasoline["id"], "capacity_liters": "5000"},
    )
    assert created.status_code == 201, created.text
    tank_id = created.json()["id"]
    assert created.json()["current_liters"] == "0.000"
    up = client.post(
        f"/api/v1/tanks/{tank_id}/adjustments",
        headers=auth_header(token),
        json={"liters_delta": "1000", "note": "زيادة تجريبية"},
    )
    assert up.status_code == 201, up.text
    assert up.json()["current_liters"] == "1000.000"
    down = client.post(
        f"/api/v1/tanks/{tank_id}/adjustments",
        headers=auth_header(token),
        json={"liters_delta": "-1000", "note": "عكس الزيادة"},
    )
    assert down.status_code == 201, down.text
    assert down.json()["current_liters"] == "0.000"
    events = client.get("/api/v1/inventory/events", headers=auth_header(token)).json()
    notes = [item["note"] for item in events["items"]]
    assert "زيادة تجريبية" in notes
    assert "عكس الزيادة" in notes
    refused = client.post(
        f"/api/v1/tanks/{tank_id}/adjustments",
        headers=auth_header(token),
        json={"liters_delta": "5001", "note": "فوق السعة"},
    )
    assert refused.status_code == 422
    assert refused.json()["code"] == "BALANCE_OUT_OF_RANGE"
    current = client.get("/api/v1/tanks", headers=auth_header(token)).json()["items"]
    tank = next(item for item in current if item["id"] == tank_id)
    assert tank["current_liters"] == "0.000"


def test_maintenance_changes_the_band_and_keeps_nozzles(client):
    token = _manager(client)
    pumps = client.get("/api/v1/pumps", headers=auth_header(token)).json()["items"]
    pump = next(item for item in pumps if item["code"] == "PUMP-02")
    before = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    before_card = next(card for card in before["cards"] if card["pump"]["code"] == "PUMP-02")
    nozzle_codes = [item["code"] for item in before_card["nozzles"]]
    updated = client.patch(
        f"/api/v1/pumps/{pump['id']}",
        headers=auth_header(token),
        json={"status": "maintenance"},
    )
    assert updated.status_code == 200, updated.text
    board = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    card = next(item for item in board["cards"] if item["pump"]["code"] == "PUMP-02")
    assert card["tank"]["card_band_label"] == "يحتاج صيانة"
    assert [item["code"] for item in card["nozzles"]] == nozzle_codes
    restored = client.patch(
        f"/api/v1/pumps/{pump['id']}",
        headers=auth_header(token),
        json={"status": "active"},
    )
    assert restored.status_code == 200


def test_operator_cannot_open_assets(client):
    token = login(client, "operator", "Operator@12345")["access_token"]
    assert client.get("/api/v1/assets/board", headers=auth_header(token)).status_code == 403
    assert client.get("/api/v1/tanks", headers=auth_header(token)).status_code == 403


def test_nozzle_with_shift_history_can_still_be_deleted_from_the_board(client):
    from tests.helpers import ensure_shift_template

    token = _manager(client)
    pumps = client.get("/api/v1/pumps", headers=auth_header(token)).json()["items"]
    pump = next(item for item in pumps if item["code"] == "PUMP-02")
    created = client.post(
        f"/api/v1/pumps/{pump['id']}/nozzles",
        headers=auth_header(token),
        json={"code": "N-DEL", "label": "احتياط", "initial_meter": "10.000", "status": "ready"},
    )
    assert created.status_code == 201, created.text
    deleted = client.delete(f"/api/v1/nozzles/{created.json()['id']}", headers=auth_header(token))
    assert deleted.status_code == 204, deleted.text

    products = client.get("/api/v1/products", headers=auth_header(token)).json()["items"]
    gasoline = next(item["id"] for item in products if item["code"] == "G95")
    tank = client.post(
        "/api/v1/tanks",
        headers=auth_header(token),
        json={"name": "خزان حذف المسدس", "product_id": gasoline, "capacity_liters": "5000.000"},
    )
    assert tank.status_code == 201, tank.text
    filled = client.post(
        f"/api/v1/tanks/{tank.json()['id']}/adjustments",
        headers=auth_header(token),
        json={"liters_delta": "1000.000", "note": "رصيد اختبار حذف المسدس"},
    )
    assert filled.status_code == 201, filled.text
    new_pump = client.post(
        "/api/v1/pumps",
        headers=auth_header(token),
        json={"code": "PUMP-DEL", "tank_id": tank.json()["id"]},
    )
    assert new_pump.status_code == 201, new_pump.text
    nozzle = client.post(
        f"/api/v1/pumps/{new_pump.json()['id']}/nozzles",
        headers=auth_header(token),
        json={"code": "N1", "label": "يمين", "initial_meter": "100.000"},
    )
    assert nozzle.status_code == 201, nozzle.text
    worker = client.post(
        "/api/v1/users",
        headers=auth_header(token),
        json={
            "full_name": "عامل حذف المسدس",
            "username": "asset.nozzle",
            "job_title": "موظف",
            "role_code": "operator",
            "password": "Staff@12345",
        },
    )
    assert worker.status_code == 201, worker.text
    template = ensure_shift_template(client, token)
    shift = client.post(
        "/api/v1/sessions",
        headers=auth_header(token),
        json={"template_id": template["id"], "business_date": "2026-11-20"},
    )
    assert shift.status_code == 201, shift.text
    assigned = client.post(
        f"/api/v1/sessions/{shift.json()['id']}/attendance",
        headers=auth_header(token),
        json={"user_id": worker.json()["id"], "nozzle_ids": [nozzle.json()["id"]], "check_in_at": "08:00"},
    )
    assert assigned.status_code == 201, assigned.text
    operator = login(client, "asset.nozzle", "Staff@12345")["access_token"]
    opened = client.post(
        "/api/v1/duties/open",
        headers=auth_header(operator),
        json={
            "session_id": shift.json()["id"],
            "nozzles": [{"nozzle_id": nozzle.json()["id"], "opening_meter": "100.000"}],
        },
    )
    assert opened.status_code == 201, opened.text
    closed = client.post(
        f"/api/v1/duties/{opened.json()['id']}/close",
        headers=auth_header(operator),
        json={"cash_handed": "15.00", "lines": [{"nozzle_id": nozzle.json()["id"], "closing_meter": "200.000"}]},
    )
    assert closed.status_code == 200, closed.text
    approved = client.post(f"/api/v1/duties/{opened.json()['id']}/approve", headers=auth_header(token))
    assert approved.status_code == 200, approved.text
    deleted_used = client.delete(f"/api/v1/nozzles/{nozzle.json()['id']}", headers=auth_header(token))
    assert deleted_used.status_code == 204, deleted_used.text
    still = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    card = next(item for item in still["cards"] if item["pump"]["code"] == "PUMP-DEL")
    assert all(item["id"] != nozzle.json()["id"] for item in card["nozzles"])
    history = client.get(f"/api/v1/duties/{opened.json()['id']}", headers=auth_header(token))
    assert history.status_code == 200, history.text
    assert history.json()["lines"][0]["nozzle_code"] == "N1"
    again = client.post(
        f"/api/v1/pumps/{new_pump.json()['id']}/nozzles",
        headers=auth_header(token),
        json={"code": "N1", "label": "يمين", "initial_meter": "200.000"},
    )
    assert again.status_code == 201, again.text
    gone_pump = client.delete(f"/api/v1/pumps/{new_pump.json()['id']}", headers=auth_header(token))
    assert gone_pump.status_code == 204, gone_pump.text
    pumps = client.get("/api/v1/pumps", headers=auth_header(token)).json()["items"]
    assert all(item["id"] != new_pump.json()["id"] for item in pumps)
    board_after_pump = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    assert any(item["id"] == tank.json()["id"] for item in board_after_pump["free_tanks"])
    gone_tank = client.delete(f"/api/v1/tanks/{tank.json()['id']}", headers=auth_header(token))
    assert gone_tank.status_code == 204, gone_tank.text
    tanks = client.get("/api/v1/tanks", headers=auth_header(token)).json()["items"]
    assert all(item["id"] != tank.json()["id"] for item in tanks)
    board = client.get("/api/v1/assets/board", headers=auth_header(token)).json()
    assert all(item["pump"]["code"] != "PUMP-DEL" for item in board["cards"])
    assert all(item["id"] != tank.json()["id"] for item in board["free_tanks"])
    missing = client.post(
        "/api/v1/pumps",
        headers=auth_header(token),
        json={"code": "PUMP-DEL", "tank_id": tank.json()["id"]},
    )
    assert missing.status_code == 404
    replacement = client.post(
        "/api/v1/tanks",
        headers=auth_header(token),
        json={"name": "خزان بديل", "product_id": gasoline, "capacity_liters": "5000.000"},
    )
    assert replacement.status_code == 201, replacement.text
    reused = client.post(
        "/api/v1/pumps",
        headers=auth_header(token),
        json={"code": "PUMP-DEL", "tank_id": replacement.json()["id"]},
    )
    assert reused.status_code == 201, reused.text
    history_after = client.get(f"/api/v1/duties/{opened.json()['id']}", headers=auth_header(token))
    assert history_after.status_code == 200, history_after.text
    assert history_after.json()["lines"][0]["nozzle_code"] == "N1"
    assert history_after.json()["lines"][0]["pump_code"] == "PUMP-DEL"
