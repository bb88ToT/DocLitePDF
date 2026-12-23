"""Local JSON state & history persistence (satisfies offline data retention)."""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class HistoryEntry:
    id: str
    timestamp: str
    op_type: str  # "merge" | "split" | "compress"
    summary: str
    input_files: List[str]
    output_files: List[str]
    input_size: int
    output_size: int
    page_count: int


@dataclass
class AppState:
    output_dir: str = ""
    appearance_mode: str = "Light"
    # Merge workspace
    merge_items: List[Dict[str, str]] = field(default_factory=list)
    merge_output_name: str = "合并文档.pdf"
    # Split workspace
    split_file: str = ""
    split_mode: str = "ranges"
    split_ranges: str = "1-2"
    split_combine: bool = True
    split_chunk_size: int = 2
    # Compress workspace
    compress_file: str = ""
    compress_mode: str = "target"
    compress_target_mb: str = "2.0"
    # Operation history
    history: List[Dict[str, Any]] = field(default_factory=list)


def get_app_base_dir() -> Path:
    """Return directory containing the executable (frozen) or project root (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def get_default_storage_path() -> Path:
    """Prefer portable ./data/app_state.json next to app; fall back to LOCALAPPDATA if read-only."""
    portable_dir = get_app_base_dir() / "data"
    try:
        portable_dir.mkdir(parents=True, exist_ok=True)
        probe = portable_dir / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return portable_dir / "app_state.json"
    except Exception:
        fallback_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
        fallback_dir = fallback_root / "DocLitePDF"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        return fallback_dir / "app_state.json"


def get_default_output_dir() -> str:
    out = get_app_base_dir() / "output"
    try:
        out.mkdir(parents=True, exist_ok=True)
        return str(out)
    except Exception:
        fallback = Path.home() / "Documents" / "DocLitePDF_Output"
        fallback.mkdir(parents=True, exist_ok=True)
        return str(fallback)


class StateManager:
    """Load, update, and persist application state and operation history to JSON."""

    MAX_HISTORY = 100

    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path = storage_path or get_default_storage_path()
        self.state = self.load()

    def load(self) -> AppState:
        state = AppState(output_dir=get_default_output_dir())
        if not self.storage_path.exists():
            return state
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return state
            for key in asdict(state).keys():
                if key in raw:
                    setattr(state, key, raw[key])
            if not state.output_dir:
                state.output_dir = get_default_output_dir()
            # Filter out deleted files from merge queue
            state.merge_items = [
                item
                for item in state.merge_items
                if isinstance(item, dict) and item.get("path") and Path(item["path"]).exists()
            ]
            if state.split_file and not Path(state.split_file).exists():
                state.split_file = ""
            if state.compress_file and not Path(state.compress_file).exists():
                state.compress_file = ""
        except Exception:
            return AppState(output_dir=get_default_output_dir())
        return state

    def save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self.state), ensure_ascii=False, indent=2)
        tmp = self.storage_path.with_suffix(".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self.storage_path)

    def add_history(
        self,
        op_type: str,
        summary: str,
        input_files: List[str],
        output_files: List[str],
        input_size: int,
        output_size: int,
        page_count: int,
    ) -> HistoryEntry:
        entry = HistoryEntry(
            id=uuid.uuid4().hex[:8],
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            op_type=op_type,
            summary=summary,
            input_files=list(input_files),
            output_files=list(output_files),
            input_size=input_size,
            output_size=output_size,
            page_count=page_count,
        )
        self.state.history.insert(0, asdict(entry))
        self.state.history = self.state.history[: self.MAX_HISTORY]
        self.save()
        return entry

    def delete_history(self, entry_id: str) -> None:
        self.state.history = [h for h in self.state.history if h.get("id") != entry_id]
        self.save()

    def clear_history(self) -> None:
        self.state.history = []
        self.save()
