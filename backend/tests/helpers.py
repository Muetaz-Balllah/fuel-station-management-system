from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient


def login(client: TestClient, username: str, password: str, remember_me: bool = False) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password, "remember_me": remember_me},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def open_shift_window(*, hours: int = 3) -> tuple[str, str]:
    now = datetime.now(ZoneInfo("Africa/Tripoli")).replace(second=0, microsecond=0)
    end = now + timedelta(hours=hours)
    return now.strftime("%H:%M"), end.strftime("%H:%M")


def _parse_hhmm(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")[:2]
    return int(hour), int(minute)


def _window_bounds(starts_at: str, ends_at: str, day: datetime) -> tuple[datetime, datetime]:
    start_h, start_m = _parse_hhmm(starts_at)
    end_h, end_m = _parse_hhmm(ends_at)
    start = day.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
    end = day.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if (end_h, end_m) <= (start_h, start_m):
        end = end + timedelta(days=1)
    return start, end


def free_shift_window(items: list[dict], *, hours: int = 2) -> tuple[str, str]:
    tz = ZoneInfo("Africa/Tripoli")
    now = datetime.now(tz).replace(second=0, microsecond=0)
    start = now
    end = now + timedelta(hours=hours)
    active = [item for item in items if item.get("is_active", True)]
    changed = True
    while changed:
        changed = False
        for item in active:
            other_start, other_end = _window_bounds(item["starts_at"], item["ends_at"], now)
            if start < other_end and other_start < end:
                start = other_end
                end = start + timedelta(hours=hours)
                changed = True
    if start <= now and end <= now:
        start = now
        end = now + timedelta(hours=hours)
    return start.strftime("%H:%M"), end.strftime("%H:%M")


def ensure_shift_template(
    client: TestClient,
    token: str,
    *,
    name_ar: str = "صباحية",
    starts_at: str = "08:00",
    ends_at: str = "23:59",
) -> dict:
    listed = client.get("/api/v1/shift-templates", headers=auth_header(token))
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    found = next((item for item in items if item["name_ar"] == name_ar), None)
    if found is not None:
        return found
    created = client.post(
        "/api/v1/shift-templates",
        headers=auth_header(token),
        json={
            "name_ar": name_ar,
            "starts_at": starts_at,
            "ends_at": ends_at,
            "grace_minutes": 10,
            "is_active": True,
        },
    )
    if created.status_code != 201:
        free_start, free_end = free_shift_window(items)
        created = client.post(
            "/api/v1/shift-templates",
            headers=auth_header(token),
            json={
                "name_ar": name_ar,
                "starts_at": free_start,
                "ends_at": free_end,
                "grace_minutes": 10,
                "is_active": True,
            },
        )
    assert created.status_code == 201, created.text
    return created.json()
