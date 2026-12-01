"""Preferenze di visualizzazione: dimensione e altezza della finestra del testo."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.models import UserPreference
from app.db.session import Database
from app.preferences import load_display


def test_lyrics_size_defaults_match_original_look(client: TestClient) -> None:
    prefs = client.get("/api/settings/display").json()
    assert prefs["lyrics_font_px"] == 16 and prefs["lyrics_height_px"] == 448


def test_lyrics_size_is_saved_and_bounded(client: TestClient) -> None:
    base = client.get("/api/settings/display").json()
    saved = client.put(
        "/api/settings/display", json={**base, "lyrics_font_px": 24, "lyrics_height_px": 800}
    ).json()
    assert client.get("/api/settings/display").json() == saved
    assert saved["lyrics_font_px"] == 24 and saved["lyrics_height_px"] == 800
    for field, value in [
        ("lyrics_font_px", 11),
        ("lyrics_font_px", 33),
        ("lyrics_height_px", 191),
        ("lyrics_height_px", 1201),
    ]:
        res = client.put("/api/settings/display", json={**base, field: value})
        assert res.status_code == 422, (field, value)
    ok = client.put(
        "/api/settings/display", json={**base, "lyrics_font_px": 12, "lyrics_height_px": 1200}
    )
    assert ok.status_code == 200


def test_out_of_range_saved_value_keeps_other_prefs(db: Database) -> None:
    with db.session() as s:
        s.add(UserPreference(key="display.notation", value="italian"))
        s.add(UserPreference(key="display.lyrics_font_px", value=99))
    prefs = load_display(db)
    assert prefs.notation == "italian" and prefs.lyrics_font_px == 16
