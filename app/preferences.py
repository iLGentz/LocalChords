"""Preferenze dell'utente salvate in SQLite (tabella ``user_preferences``)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select

from app.config import DevicePreference, Settings
from app.db.base import utcnow
from app.db.models import UserPreference
from app.db.session import Database
from app.separation.models import MODELS

ProfileChoice = Literal["auto", "light", "balanced", "max"]


class ProcessingPreferences(BaseModel):
    device: DevicePreference = DevicePreference.AUTO
    profile: ProfileChoice = "auto"
    auto_separate: bool = True
    separation_model: str = "auto"
    """``auto`` (il migliore utilizzabile) oppure l'id di un modello del catalogo."""

    @field_validator("separation_model")
    @classmethod
    def _known_model(cls, value: str) -> str:
        if value != "auto" and value not in MODELS:
            raise ValueError(f"Modello di separazione sconosciuto: {value}")
        return value


_KEYS = tuple(ProcessingPreferences.model_fields)


LYRICS_FONT_MIN, LYRICS_FONT_MAX = 12, 32
LYRICS_HEIGHT_MIN, LYRICS_HEIGHT_MAX = 192, 1200


class DisplayPreferences(BaseModel):
    notation: Literal["american", "italian", "numeric"] = "american"
    instrument: Literal["guitar", "ukulele", "piano"] = "guitar"
    compact: bool = False
    # Finestra del testo (karaoke). I predefiniti riproducono l'aspetto originale:
    # parole a 16 px (accordi a 3/4) e altezza massima 448 px (28rem).
    lyrics_font_px: int = Field(default=16, ge=LYRICS_FONT_MIN, le=LYRICS_FONT_MAX)
    lyrics_height_px: int = Field(default=448, ge=LYRICS_HEIGHT_MIN, le=LYRICS_HEIGHT_MAX)


_DISPLAY_PREFIX = "display."


def load_display(db: Database) -> DisplayPreferences:
    keys = [_DISPLAY_PREFIX + k for k in DisplayPreferences.model_fields]
    with db.read_session() as s:
        rows = {
            r.key.removeprefix(_DISPLAY_PREFIX): r.value
            for r in s.scalars(select(UserPreference).where(UserPreference.key.in_(keys)))
        }
    try:
        return DisplayPreferences.model_validate(rows)
    except ValidationError:
        # Un valore fuori dai limiti non deve far perdere le altre preferenze.
        defaults = DisplayPreferences().model_dump()
        valid = {}
        for key, value in rows.items():
            try:
                DisplayPreferences.model_validate({**defaults, key: value})
            except ValidationError:
                continue
            valid[key] = value
        return DisplayPreferences.model_validate({**defaults, **valid})


def save_display(db: Database, prefs: DisplayPreferences) -> DisplayPreferences:
    with db.session() as s:
        for key, value in prefs.model_dump(mode="json").items():
            row = s.get(UserPreference, _DISPLAY_PREFIX + key)
            if row is None:
                s.add(UserPreference(key=_DISPLAY_PREFIX + key, value=value))
            else:
                row.value = value
                row.updated_at = utcnow()
    return prefs


def load(db: Database, settings: Settings) -> ProcessingPreferences:
    with db.read_session() as s:
        rows = {
            r.key: r.value
            for r in s.scalars(select(UserPreference).where(UserPreference.key.in_(_KEYS)))
        }
    data = {"device": settings.device, "separation_model": settings.separation_model, **rows}
    if data["separation_model"] != "auto" and data["separation_model"] not in MODELS:
        data["separation_model"] = "auto"  # modello tolto dal catalogo: si torna all'automatico
    try:
        return ProcessingPreferences.model_validate(data)
    except ValidationError:
        return ProcessingPreferences(device=settings.device)  # valori salvati non validi


def save(db: Database, prefs: ProcessingPreferences) -> ProcessingPreferences:
    with db.session() as s:
        for key, value in prefs.model_dump(mode="json").items():
            row = s.get(UserPreference, key)
            if row is None:
                s.add(UserPreference(key=key, value=value))
            else:
                row.value = value
                row.updated_at = utcnow()
    return prefs
