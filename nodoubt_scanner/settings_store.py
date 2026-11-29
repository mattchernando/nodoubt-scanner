"""Camera settings saved per camera and restored on the next launch."""

from __future__ import annotations

from nodoubt_scanner.db import Database
from nodoubt_scanner.models import CameraSettings

_LAST_CAMERA = "last_camera_id"


class SettingsStore:
    def __init__(self, db: Database):
        self.db = db

    def load_camera(self, camera_id: str) -> CameraSettings | None:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT * FROM camera_settings WHERE camera_id = ?",
                (camera_id,),
            ).fetchone()
        if row is None:
            return None
        return CameraSettings(
            camera_id=row["camera_id"],
            width=int(row["width"]),
            height=int(row["height"]),
            exposure=float(row["exposure"]),
            exposure_auto=bool(row["exposure_auto"]),
            focus=float(row["focus"]),
            focus_auto=bool(row["focus_auto"]),
        )

    def save_camera(self, settings: CameraSettings) -> None:
        with self.db.lock:
            self.db.conn.execute(
                """
                INSERT INTO camera_settings (
                    camera_id, width, height, exposure, exposure_auto, focus, focus_auto
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(camera_id) DO UPDATE SET
                    width = excluded.width,
                    height = excluded.height,
                    exposure = excluded.exposure,
                    exposure_auto = excluded.exposure_auto,
                    focus = excluded.focus,
                    focus_auto = excluded.focus_auto
                """,
                (
                    settings.camera_id,
                    int(settings.width),
                    int(settings.height),
                    float(settings.exposure),
                    1 if settings.exposure_auto else 0,
                    float(settings.focus),
                    1 if settings.focus_auto else 0,
                ),
            )
            self.db.conn.commit()

    def load_last_camera_id(self) -> str | None:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                (_LAST_CAMERA,),
            ).fetchone()
        if row is None or not row[0]:
            return None
        return str(row[0])

    def save_last_camera_id(self, camera_id: str) -> None:
        with self.db.lock:
            self.db.conn.execute(
                """
                INSERT INTO app_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (_LAST_CAMERA, camera_id),
            )
            self.db.conn.commit()
