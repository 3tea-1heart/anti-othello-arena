"""Bot discovery and metadata.

A bot is a directory containing ``bot.json`` plus its entry file::

    bots/official/random/
      bot.json
      bot.py

Adding a bot never requires touching the engine, the referee or the frontend:
drop the directory in, run ``arena list-bots``, and it is discovered.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
BOTS_DIR = ROOT / "bots"

REQUIRED_FIELDS = ("id", "name", "author", "version", "language", "entry")

VALID_LANGUAGES = ("python", "cpp", "javascript", "rust", "java", "go", "binary")


@dataclass
class BotSpec:
    id: str
    name: str
    author: str
    version: str
    language: str
    entry: str
    path: Path
    meta: dict[str, Any] = field(default_factory=dict)

    # -------------------------------------------------------------- derived
    @property
    def versioned_id(self) -> str:
        return f"{self.id}@{self.version}"

    @property
    def class_name(self) -> str:
        return self.meta.get("class", "BotImpl")

    @property
    def strategy(self) -> str:
        return self.meta.get("strategy", "unknown")

    @property
    def strategy_family(self) -> str:
        return self.meta.get("strategy_family", "other")

    @property
    def sizes(self) -> list[int]:
        return list(self.meta.get("sizes", [8]))

    @property
    def modes(self) -> list[str]:
        return list(self.meta.get("modes", ["anti"]))

    @property
    def protocol(self) -> int:
        return int(self.meta.get("protocol", 1))

    @property
    def training_allowed(self) -> bool:
        return bool(self.meta.get("training_allowed", True))

    @property
    def official(self) -> bool:
        return bool(self.meta.get("official", False))

    @property
    def ranked(self) -> bool:
        return bool(self.meta.get("ranked", True))

    @property
    def source_license(self) -> str:
        return self.meta.get("source_license", "MIT")

    @property
    def source_hash(self) -> str:
        entry = self.path / self.entry
        if not entry.exists():
            return ""
        return hashlib.sha256(entry.read_bytes()).hexdigest()[:16]

    def supports(self, size: int, mode: str) -> bool:
        return size in self.sizes and mode in self.modes

    def to_dict(self) -> dict[str, Any]:
        d = {
            "id": self.id,
            "name": self.name,
            "author": self.author,
            "version": self.version,
            "language": self.language,
            "entry": self.entry,
            "path": str(self.path.relative_to(ROOT)).replace("\\", "/"),
            "strategy": self.strategy,
            "strategy_family": self.strategy_family,
            "sizes": self.sizes,
            "modes": self.modes,
            "protocol": self.protocol,
            "official": self.official,
            "ranked": self.ranked,
            "training_allowed": self.training_allowed,
            "source_license": self.source_license,
            "source_hash": self.source_hash,
        }
        for key in ("summary", "description", "strengths", "weaknesses", "tags", "build", "run"):
            if key in self.meta:
                d[key] = self.meta[key]
        return d


class Registry:
    def __init__(self, bots_dir: Path | str | None = None) -> None:
        self.bots_dir = Path(bots_dir) if bots_dir else BOTS_DIR
        self._bots: dict[str, BotSpec] = {}
        self.errors: list[str] = []

    # ------------------------------------------------------------- loading
    def discover(self) -> "Registry":
        self._bots.clear()
        self.errors.clear()
        if not self.bots_dir.exists():
            return self
        for meta_path in sorted(self.bots_dir.rglob("bot.json")):
            try:
                spec = self._load_spec(meta_path)
            except Exception as exc:  # noqa: BLE001 - report, never crash discovery
                self.errors.append(f"{meta_path}: {exc}")
                continue
            if spec.id in self._bots:
                self.errors.append(
                    f"duplicate bot id '{spec.id}' at {meta_path} "
                    f"(already loaded from {self._bots[spec.id].path})"
                )
                continue
            self._bots[spec.id] = spec
        return self

    @staticmethod
    def _load_spec(meta_path: Path) -> BotSpec:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        missing = [f for f in REQUIRED_FIELDS if f not in raw]
        if missing:
            raise ValueError(f"bot.json missing fields: {', '.join(missing)}")
        if raw["language"] not in VALID_LANGUAGES:
            raise ValueError(f"unknown language '{raw['language']}'")
        entry_path = meta_path.parent / raw["entry"]
        if not entry_path.exists():
            raise ValueError(f"entry file '{raw['entry']}' not found")
        return BotSpec(
            id=raw["id"],
            name=raw["name"],
            author=raw["author"],
            version=str(raw["version"]),
            language=raw["language"],
            entry=raw["entry"],
            path=meta_path.parent,
            meta=raw,
        )

    # -------------------------------------------------------------- queries
    def __len__(self) -> int:
        return len(self._bots)

    def __iter__(self) -> Iterator[BotSpec]:
        return iter(sorted(self._bots.values(), key=lambda b: (not b.official, b.id)))

    def __contains__(self, bot_id: str) -> bool:
        return bot_id in self._bots

    def get(self, bot_id: str) -> BotSpec:
        if bot_id not in self._bots:
            raise KeyError(f"unknown bot '{bot_id}' (try: arena list-bots)")
        return self._bots[bot_id]

    def ids(self) -> list[str]:
        return [b.id for b in self]

    def official(self) -> list[BotSpec]:
        return [b for b in self if b.official]

    def eligible(self, size: int, mode: str, *, training: bool = False) -> list[BotSpec]:
        out = []
        for b in self:
            if not b.supports(size, mode):
                continue
            if training and not b.training_allowed:
                continue
            out.append(b)
        return out

    # -------------------------------------------------------------- loading
    def load_instance(self, bot_id: str) -> Any:
        """Import a Python bot and return a fresh instance of its class."""
        spec = self.get(bot_id)
        if spec.language != "python":
            raise ValueError(
                f"bot '{bot_id}' is written in {spec.language}; run it as a subprocess "
                "via `arena play --external` or the tournament runner"
            )
        module_name = f"arena_bot_{spec.id.replace('-', '_')}_{spec.version.replace('.', '_')}"
        if module_name in sys.modules:
            del sys.modules[module_name]
        entry = spec.path / spec.entry
        module_spec = importlib.util.spec_from_file_location(module_name, entry)
        if module_spec is None or module_spec.loader is None:
            raise ImportError(f"cannot load {entry}")
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module
        module_spec.loader.exec_module(module)
        cls = getattr(module, spec.class_name, None)
        if cls is None:
            raise AttributeError(f"{entry} has no class '{spec.class_name}'")
        inst = cls()
        try:
            inst.meta = spec.meta
        except Exception:  # noqa: BLE001 - bots may use __slots__
            pass
        return inst


_registry: Registry | None = None


def get_registry(reload: bool = False) -> Registry:
    global _registry
    if _registry is None or reload:
        _registry = Registry().discover()
    return _registry
