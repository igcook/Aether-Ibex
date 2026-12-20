"""
Atomic JSON persistence for IBEX // AETHER RK-2038.
Stores planner entries and settings in %APPDATA%\\IbexPlanner\\planner_data.json
with atomic os.replace() writes and one rolling backup (planner_data.bak.json).
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from config import BACKUP_DATA_FILE, DATA_FILE, VALID_CATEGORIES, VALID_PRIORITIES


def normalize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Ensure an entry matches the exact frontend/index.html planner schema."""
    category = entry.get("category", "Personal")
    if category not in VALID_CATEGORIES:
        category = "Personal"

    priority = entry.get("priority", "Standard")
    if priority not in VALID_PRIORITIES:
        priority = "Standard"

    return {
        "id": str(entry.get("id") or f"rk_{uuid.uuid4().hex[:8]}"),
        "title": str(entry.get("title", "")).strip(),
        "date": str(entry.get("date", "")).strip(),
        "endDate": str(entry.get("endDate", "") or "").strip(),
        "time": str(entry.get("time", "") or "").strip(),
        "category": category,
        "priority": priority,
        "annual": bool(entry.get("annual", False)),
        "notes": str(entry.get("notes", "") or "").strip(),
        "completed": bool(entry.get("completed", False)),
    }


class PlannerStorage:
    """Thread-safe atomic JSON storage for planner entries and settings."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        data_file: Path | None = None,
        backup_file: Path | None = None,
    ) -> None:
        self.data_file = Path(data_file) if data_file is not None else DATA_FILE
        self.backup_file = (
            Path(backup_file)
            if backup_file is not None
            else (
                self.data_file.with_name("planner_data.bak.json")
                if data_file is not None
                else BACKUP_DATA_FILE
            )
        )
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _default_doc(self) -> dict[str, Any]:
        return {
            "version": self.SCHEMA_VERSION,
            "entries": [],
            "settings": {},
        }

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.data_file.exists():
            return self._default_doc()
        try:
            raw = self.data_file.read_text(encoding="utf-8")
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                return self._default_doc()
            entries = doc.get("entries", [])
            settings = doc.get("settings", {})
            return {
                "version": int(doc.get("version", self.SCHEMA_VERSION)),
                "entries": [normalize_entry(e) for e in entries if isinstance(e, dict)],
                "settings": settings if isinstance(settings, dict) else {},
            }
        except (OSError, json.JSONDecodeError, ValueError):
            # Attempt recovery from rolling backup if primary file is corrupted
            if self.backup_file.exists():
                try:
                    raw = self.backup_file.read_text(encoding="utf-8")
                    doc = json.loads(raw)
                    if isinstance(doc, dict):
                        return {
                            "version": int(doc.get("version", self.SCHEMA_VERSION)),
                            "entries": [
                                normalize_entry(e)
                                for e in doc.get("entries", [])
                                if isinstance(e, dict)
                            ],
                            "settings": doc.get("settings", {})
                            if isinstance(doc.get("settings"), dict)
                            else {},
                        }
                except (OSError, json.JSONDecodeError, ValueError):
                    pass
            return self._default_doc()

    def _write_unlocked(self, doc: dict[str, Any]) -> None:
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.data_file.with_name(f"{self.data_file.name}.tmp")
        payload = json.dumps(doc, ensure_ascii=False, indent=2)

        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())

        if self.data_file.exists():
            try:
                shutil.copy2(self.data_file, self.backup_file)
            except OSError:
                pass

        os.replace(tmp_path, self.data_file)

    def load_all(self) -> dict[str, Any]:
        with self._lock:
            return self._read_unlocked()

    def load_entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read_unlocked()["entries"]

    def save_entries(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized = [normalize_entry(e) for e in entries if isinstance(e, dict)]
        with self._lock:
            doc = self._read_unlocked()
            doc["entries"] = normalized
            self._write_unlocked(doc)
        return normalized

    def load_settings(self) -> dict[str, Any]:
        with self._lock:
            return self._read_unlocked()["settings"]

    def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        clean = settings if isinstance(settings, dict) else {}
        with self._lock:
            doc = self._read_unlocked()
            doc["settings"] = {**doc.get("settings", {}), **clean}
            self._write_unlocked(doc)
            return dict(doc["settings"])

    def add_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        norm = normalize_entry(entry)
        with self._lock:
            doc = self._read_unlocked()
            doc["entries"].append(norm)
            self._write_unlocked(doc)
        return norm

    def find_best_match(
        self,
        query: str,
        date: str | None = None,
        prefer_incomplete: bool = False,
    ) -> dict[str, Any] | None:
        with self._lock:
            entries = self._read_unlocked()["entries"]
        return self._score_best_match(entries, query, date, prefer_incomplete)

    @staticmethod
    def _score_best_match(
        entries: list[dict[str, Any]],
        query: str,
        date: str | None = None,
        prefer_incomplete: bool = False,
    ) -> dict[str, Any] | None:
        q = (query or "").strip().lower()
        q_tokens = {tok for tok in q.split() if len(tok) > 1}
        best_entry: dict[str, Any] | None = None
        best_score = 0.0

        for entry in entries:
            title_l = entry.get("title", "").lower()
            score = 0.0
            if q and q == title_l:
                score += 10.0
            elif q and q in title_l:
                score += 6.0
            elif q_tokens:
                title_tokens = {tok.strip(".,!?:;'\"") for tok in title_l.split()}
                overlap = len(q_tokens & title_tokens)
                if overlap > 0:
                    score += 3.0 * (overlap / len(q_tokens))

            if date and entry.get("date") == date:
                score += 2.5 if score > 0 else 1.5

            if score > 0 and prefer_incomplete and not entry.get("completed", False):
                score += 0.5

            if score > best_score:
                best_score = score
                best_entry = entry

        return best_entry

    def complete_entry(self, query: str, date: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            doc = self._read_unlocked()
            match = self._score_best_match(doc["entries"], query, date, prefer_incomplete=True)
            if not match:
                return None
            for item in doc["entries"]:
                if item["id"] == match["id"]:
                    item["completed"] = True
                    self._write_unlocked(doc)
                    return dict(item)
        return None

    def delete_entry(self, query: str, date: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            doc = self._read_unlocked()
            match = self._score_best_match(doc["entries"], query, date, prefer_incomplete=False)
            if not match:
                return None
            doc["entries"] = [item for item in doc["entries"] if item["id"] != match["id"]]
            self._write_unlocked(doc)
            return dict(match)
