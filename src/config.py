"""Config loader: every column name, label, threshold and file name comes from config/settings.json."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    s: dict
    root: Path

    def raw(self, key: str) -> Path:
        return self.root / self.s["source"]["raw_dir"] / self.s["source"][key]

    @property
    def processed(self) -> Path:
        return self.root / "data" / "processed"

    @property
    def thr(self) -> int:
        return int(self.s["delay_threshold_minutes"])


def load(config_dir=None, root=None) -> Config:
    d = Path(config_dir or ROOT / "config")
    return Config(json.loads((d / "settings.json").read_text()), Path(root or d.parent))
