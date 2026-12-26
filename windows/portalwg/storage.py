"""Хранилище профилей в profiles.json и активный конфиг active.conf."""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import constants
from .config import PortalConfigError, PortalTunnelConfiguration
from .logging_utils import PortalLog

VALID_SOURCES = ("warp", "imported", "manual", "qr")


class PortalProfileStoreError(Exception):
    def __init__(self, message: str = "Профиль не найден."):
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw:
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PortalProfile:
    """Сохранённый профиль: имя, канонический текст .conf и вычисленная сводка."""

    def __init__(
        self,
        id: Optional[str] = None,
        name: str = "",
        config_text: str = "",
        source: str = "manual",
        created_at: Optional[datetime] = None,
        updated_at: Optional[datetime] = None,
    ):
        self.id = (id or str(uuid.uuid4())).upper()
        self.name = name
        self.config_text = config_text
        self.source = source if source in VALID_SOURCES else "manual"
        now = datetime.now(timezone.utc)
        self.created_at = created_at or now
        self.updated_at = updated_at or self.created_at
        self.endpoint_summary = "—"
        self.is_amnezia = False
        self.peer_count = 0
        try:
            parsed = PortalTunnelConfiguration.parse(config_text)
        except PortalConfigError:
            parsed = None
        if parsed is not None:
            self.endpoint_summary = parsed.primary_endpoint or "—"
            self.is_amnezia = parsed.uses_amnezia_obfuscation
            self.peer_count = len(parsed.peers)
        self.created_at_ts = self.created_at.timestamp()
        self.updated_at_ts = self.updated_at.timestamp()

    @property
    def configuration(self) -> Optional[PortalTunnelConfiguration]:
        try:
            return PortalTunnelConfiguration.parse(self.config_text)
        except PortalConfigError:
            return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "configText": self.config_text,
            "source": self.source,
            "createdAt": _format_iso(self.created_at),
            "updatedAt": _format_iso(self.updated_at),
            "endpointSummary": self.endpoint_summary,
            "isAmnezia": self.is_amnezia,
            "peerCount": self.peer_count,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PortalProfile":
        if not isinstance(data, dict):
            raise ValueError("profile entry is not an object")
        raw_id = data.get("id")
        if not isinstance(raw_id, str) or not raw_id:
            raise ValueError("profile has no id")
        profile = cls(
            id=raw_id,
            name=str(data.get("name") or ""),
            config_text=str(data.get("configText") or ""),
            source=str(data.get("source") or "manual"),
            created_at=_parse_iso(data.get("createdAt")) or datetime.now(timezone.utc),
            updated_at=_parse_iso(data.get("updatedAt")) or _parse_iso(data.get("createdAt")) or datetime.now(timezone.utc),
        )
        endpoint = data.get("endpointSummary")
        if isinstance(endpoint, str):
            profile.endpoint_summary = endpoint
        is_amnezia = data.get("isAmnezia")
        if isinstance(is_amnezia, bool):
            profile.is_amnezia = is_amnezia
        peer_count = data.get("peerCount")
        if isinstance(peer_count, int) and not isinstance(peer_count, bool):
            profile.peer_count = peer_count
        return profile


class PortalProfileStore:
    """Хранилище профилей в profiles.json."""

    def __init__(self, file_path: Optional[Path] = None):
        self.file_path = Path(file_path) if file_path is not None else constants.profiles_file()
        self.profiles: List[PortalProfile] = []
        self.selected_profile_id: Optional[str] = None
        self.load()

    # ----------------------------------------------------------------- Чтение

    @property
    def selected_profile(self) -> Optional[PortalProfile]:
        if self.selected_profile_id is None:
            return None
        return self.profile(self.selected_profile_id)

    def profile(self, profile_id: str) -> Optional[PortalProfile]:
        target = str(profile_id or "").upper()
        for profile in self.profiles:
            if profile.id.upper() == target:
                return profile
        return None

    def unique_name(self, base: str) -> str:
        trimmed = (base or "").strip()
        root = trimmed if trimmed else "Профиль"
        existing = {p.name.lower() for p in self.profiles}
        if root.lower() not in existing:
            return root
        index = 2
        while f"{root} ({index})".lower() in existing:
            index += 1
        return f"{root} ({index})"

    # --------------------------------------------------------------- Изменение

    def add_profile(self, name: str, config_text: str, source: str = "manual") -> PortalProfile:
        canonical = PortalProfileStore.canonical_config_text(config_text)
        clean_name = (name or "").strip()
        profile = PortalProfile(
            name=clean_name if clean_name else "Профиль",
            config_text=canonical,
            source=source,
        )
        self.profiles.append(profile)
        self.selected_profile_id = profile.id
        self.persist()
        return profile

    def update_profile(self, profile_id: str, name: str, config_text: str) -> PortalProfile:
        index = next((i for i, p in enumerate(self.profiles) if p.id.upper() == str(profile_id or "").upper()), None)
        if index is None:
            raise PortalProfileStoreError("Профиль не найден.")
        canonical = PortalProfileStore.canonical_config_text(config_text)
        old = self.profiles[index]
        clean_name = (name or "").strip()
        updated = PortalProfile(
            id=old.id,
            name=clean_name if clean_name else old.name,
            config_text=canonical,
            source=old.source,
            created_at=old.created_at,
            updated_at=datetime.now(timezone.utc),
        )
        self.profiles[index] = updated
        self.persist()
        return updated

    def delete_profile(self, profile_id: str) -> None:
        target = str(profile_id or "").upper()
        index = next((i for i, p in enumerate(self.profiles) if p.id.upper() == target), None)
        if index is None:
            return
        removed = self.profiles.pop(index)
        if self.selected_profile_id is not None and self.selected_profile_id.upper() == target:
            if index < len(self.profiles):
                self.selected_profile_id = self.profiles[index].id
            else:
                self.selected_profile_id = self.profiles[-1].id if self.profiles else None
        self.persist()

    def select_profile(self, profile_id: str) -> None:
        target = str(profile_id or "").upper()
        if self.selected_profile_id is not None and self.selected_profile_id.upper() == target:
            return
        if self.profile(target) is None:
            return
        self.selected_profile_id = self.profile(target).id
        self.persist()

    # ---------------------------------------------------------- Персистентность

    def load(self) -> None:
        path = self.file_path
        if not path.exists():
            self.profiles = []
            self.selected_profile_id = None
            return
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("root is not an object")
            entries = data.get("profiles")
            if not isinstance(entries, list):
                raise ValueError("profiles is not an array")
            profiles = [PortalProfile.from_dict(item) for item in entries]
            self.profiles = profiles
            selected = data.get("selectedProfileID")
            if isinstance(selected, str) and any(p.id.upper() == selected.upper() for p in profiles):
                self.selected_profile_id = selected
            else:
                self.selected_profile_id = profiles[0].id if profiles else None
        except Exception as exc:  # noqa: BLE001
            PortalLog.error("Profiles", f"Не удалось прочитать profiles.json: {exc}")
            backup = path.with_name(f"profiles.corrupt-{int(time.time())}.json")
            try:
                os.replace(path, backup)
            except OSError:
                pass
            self.profiles = []
            self.selected_profile_id = None

    def persist(self) -> None:
        payload = {
            "profiles": [p.to_dict() for p in self.profiles],
            "selectedProfileID": self.selected_profile_id,
        }
        try:
            text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file_path.with_name(self.file_path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            os.replace(tmp, self.file_path)
        except OSError as exc:
            PortalLog.error("Profiles", f"Не удалось сохранить profiles.json: {exc}")

    # ------------------------------------------------------------ Проверка текста

    @staticmethod
    def canonical_config_text(text: str) -> str:
        parsed = PortalTunnelConfiguration.parse(text)
        parsed.validate_for_use()
        return parsed.normalized().serialized()


class PortalActiveConfig:
    """Чтение и запись активного конфига (active.conf)."""

    @staticmethod
    def write(text: str) -> bool:
        try:
            path = constants.active_config_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            os.replace(tmp, path)
            return True
        except OSError as exc:
            PortalLog.error("ActiveConfig", f"Не удалось записать active.conf: {exc}")
            return False

    @staticmethod
    def read() -> Optional[str]:
        try:
            text = constants.active_config_file().read_text(encoding="utf-8")
        except OSError:
            return None
        return text if text.strip() else None

    @staticmethod
    def remove() -> None:
        try:
            constants.active_config_file().unlink(missing_ok=True)
        except OSError:
            pass
