from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


class JsonlTelemetrySink:
    """Small, explicit JSONL sink shared by the runner and condition logic."""

    def __init__(self, output_path: Path) -> None:
        self.output_path = output_path
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, payload: Mapping[str, Any] | Any) -> None:
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
        }
        if is_dataclass(payload):
            record["payload"] = asdict(payload)
        elif isinstance(payload, Mapping):
            record["payload"] = dict(payload)
        else:
            raise TypeError("payload must be a mapping or dataclass instance")

        with self.output_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=True) + "\n")

