from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class PersonaAccount:
    platform: str
    username: str = ""
    display_name: str = ""
    user_id: str = ""
    server_name: str = ""
    channel_names: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PersonaLabel:
    key: str
    value: str


@dataclass(slots=True)
class Persona:
    persona_id: str
    canonical_name: str
    aliases: list[str] = field(default_factory=list)
    labels: list[PersonaLabel] = field(default_factory=list)
    accounts: list[PersonaAccount] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def load_persona_file(path: str | Path) -> Persona:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    labels = [
        PersonaLabel(
            key=str(item.get("key", "")).strip(),
            value=str(item.get("value", "")).strip(),
        )
        for item in payload.get("labels", [])
        if isinstance(item, dict)
    ]
    accounts = [
        PersonaAccount(
            platform=str(item.get("platform", "")).strip(),
            username=str(item.get("username", "")).strip(),
            display_name=str(item.get("display_name", "")).strip(),
            user_id=str(item.get("user_id", "")).strip(),
            server_name=str(item.get("server_name", "")).strip(),
            channel_names=[str(value).strip() for value in item.get("channel_names", []) if str(value).strip()],
            tags=[str(value).strip() for value in item.get("tags", []) if str(value).strip()],
            metadata=item.get("metadata", {}) if isinstance(item.get("metadata", {}), dict) else {},
        )
        for item in payload.get("accounts", [])
        if isinstance(item, dict)
    ]
    return Persona(
        persona_id=str(payload.get("persona_id", "")).strip(),
        canonical_name=str(payload.get("canonical_name", "")).strip(),
        aliases=[str(value).strip() for value in payload.get("aliases", []) if str(value).strip()],
        labels=labels,
        accounts=accounts,
        metadata=payload.get("metadata", {}) if isinstance(payload.get("metadata", {}), dict) else {},
    )
