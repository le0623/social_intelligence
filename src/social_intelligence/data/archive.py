from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class ArchiveTarget:
    id: int
    persona_key: str
    platform: str
    scope: str
    server_id: str
    server_name: str
    channel_id: str
    channel_name: str
    channel_url: str
    status: str
    message_count: int
    last_scraped_at: str
    created_at: str
    updated_at: str


class ArchiveStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS archive_targets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    persona_key TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    server_id TEXT NOT NULL DEFAULT '',
                    server_name TEXT NOT NULL DEFAULT '',
                    channel_id TEXT NOT NULL DEFAULT '',
                    channel_name TEXT NOT NULL DEFAULT '',
                    channel_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    message_count INTEGER NOT NULL DEFAULT 0,
                    last_scraped_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(persona_key, platform, scope, server_name, channel_name)
                );

                CREATE TABLE IF NOT EXISTS archive_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_id INTEGER NOT NULL,
                    ordinal INTEGER NOT NULL,
                    discord_message_id TEXT NOT NULL DEFAULT '',
                    server_id TEXT NOT NULL DEFAULT '',
                    channel_id TEXT NOT NULL DEFAULT '',
                    sender_name TEXT NOT NULL DEFAULT '',
                    sender_display_name TEXT NOT NULL DEFAULT '',
                    sender_username TEXT NOT NULL DEFAULT '',
                    sender_avatar_url TEXT NOT NULL DEFAULT '',
                    sender_tag_text TEXT NOT NULL DEFAULT '',
                    message_text TEXT NOT NULL DEFAULT '',
                    sent_at TEXT NOT NULL DEFAULT '',
                    sent_at_label TEXT NOT NULL DEFAULT '',
                    edited_at_label TEXT NOT NULL DEFAULT '',
                    reply_to_message_id TEXT NOT NULL DEFAULT '',
                    reply_to_sender_name TEXT NOT NULL DEFAULT '',
                    reply_to_text TEXT NOT NULL DEFAULT '',
                    reactions_json TEXT NOT NULL DEFAULT '[]',
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    embeds_json TEXT NOT NULL DEFAULT '[]',
                    links_json TEXT NOT NULL DEFAULT '[]',
                    mentions_json TEXT NOT NULL DEFAULT '[]',
                    message_key TEXT NOT NULL,
                    raw_payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(target_id) REFERENCES archive_targets(id) ON DELETE CASCADE,
                    UNIQUE(target_id, message_key)
                );

                CREATE INDEX IF NOT EXISTS idx_archive_targets_persona_platform
                ON archive_targets(persona_key, platform);

                CREATE INDEX IF NOT EXISTS idx_archive_messages_target_ordinal
                ON archive_messages(target_id, ordinal DESC);
                """
            )
            self._ensure_column(conn, "archive_targets", "server_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_targets", "channel_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_targets", "channel_url", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "discord_message_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "server_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "channel_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "sender_display_name", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "sender_username", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "sender_avatar_url", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "sender_tag_text", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "sent_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "edited_at_label", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "reply_to_message_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "reply_to_sender_name", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "reply_to_text", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "archive_messages", "reactions_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "archive_messages", "attachments_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "archive_messages", "embeds_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "archive_messages", "links_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "archive_messages", "mentions_json", "TEXT NOT NULL DEFAULT '[]'")

    def _ensure_column(self, conn: sqlite3.Connection, table_name: str, column_name: str, definition: str) -> None:
        existing_columns = {
            str(row["name"])
            for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name in existing_columns:
            return
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")

    def upsert_target(
        self,
        *,
        persona_key: str,
        platform: str,
        scope: str,
        server_id: str = "",
        server_name: str,
        channel_id: str = "",
        channel_name: str,
        channel_url: str = "",
        status: str = "pending",
    ) -> int:
        now = _now_iso()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id FROM archive_targets
                WHERE persona_key = ? AND platform = ? AND scope = ? AND server_name = ? AND channel_name = ?
                """,
                (persona_key, platform, scope, server_name, channel_name),
            ).fetchone()
            if row:
                conn.execute(
                    """
                    UPDATE archive_targets
                    SET status = ?, server_id = ?, channel_id = ?, channel_url = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status, server_id, channel_id, channel_url, now, int(row["id"])),
                )
                return int(row["id"])

            cursor = conn.execute(
                """
                INSERT INTO archive_targets (
                    persona_key, platform, scope, server_id, server_name, channel_id, channel_name, channel_url,
                    status, message_count, last_scraped_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?)
                """,
                (
                    persona_key,
                    platform,
                    scope,
                    server_id,
                    server_name,
                    channel_id,
                    channel_name,
                    channel_url,
                    status,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def replace_target_messages(
        self,
        *,
        target_id: int,
        messages: list[dict[str, Any]],
        status: str = "scraped",
    ) -> int:
        now = _now_iso()
        with self._connect() as conn:
            conn.execute("DELETE FROM archive_messages WHERE target_id = ?", (target_id,))
            for index, item in enumerate(messages, start=1):
                payload = dict(item)
                message_key = str(payload.get("message_key", "")).strip() or f"ordinal:{index}"
                conn.execute(
                    """
                    INSERT INTO archive_messages (
                        target_id, ordinal, discord_message_id, server_id, channel_id,
                        sender_name, sender_display_name, sender_username, sender_avatar_url, sender_tag_text,
                        message_text, sent_at, sent_at_label, edited_at_label,
                        reply_to_message_id, reply_to_sender_name, reply_to_text,
                        reactions_json, attachments_json, embeds_json, links_json, mentions_json,
                        message_key, raw_payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        target_id,
                        index,
                        str(payload.get("discord_message_id", "")).strip(),
                        str(payload.get("server_id", "")).strip(),
                        str(payload.get("channel_id", "")).strip(),
                        str(payload.get("sender_name", "")).strip(),
                        str(payload.get("sender_display_name", "")).strip(),
                        str(payload.get("sender_username", "")).strip(),
                        str(payload.get("sender_avatar_url", "")).strip(),
                        str(payload.get("sender_tag_text", "")).strip(),
                        str(payload.get("message_text", "")).strip(),
                        str(payload.get("sent_at", "")).strip(),
                        str(payload.get("sent_at_label", "")).strip(),
                        str(payload.get("edited_at_label", "")).strip(),
                        str(payload.get("reply_to_message_id", "")).strip(),
                        str(payload.get("reply_to_sender_name", "")).strip(),
                        str(payload.get("reply_to_text", "")).strip(),
                        json.dumps(payload.get("reactions", []), ensure_ascii=False),
                        json.dumps(payload.get("attachments", []), ensure_ascii=False),
                        json.dumps(payload.get("embeds", []), ensure_ascii=False),
                        json.dumps(payload.get("links", []), ensure_ascii=False),
                        json.dumps(payload.get("mentions", []), ensure_ascii=False),
                        message_key,
                        json.dumps(payload, ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute(
                """
                UPDATE archive_targets
                SET status = ?, message_count = ?, last_scraped_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, len(messages), now, now, target_id),
            )
        return len(messages)

    def list_targets(self, *, persona_key: str, platform: str | None = None) -> list[ArchiveTarget]:
        clauses = ["persona_key = ?"]
        params: list[Any] = [persona_key]
        if platform:
            clauses.append("platform = ?")
            params.append(platform)
        sql = (
            "SELECT id, persona_key, platform, scope, server_id, server_name, channel_id, channel_name, channel_url, status, "
            "message_count, last_scraped_at, created_at, updated_at "
            "FROM archive_targets WHERE "
            + " AND ".join(clauses)
            + " ORDER BY platform, server_name, channel_name"
        )
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            ArchiveTarget(
                id=int(row["id"]),
                persona_key=str(row["persona_key"]),
                platform=str(row["platform"]),
                scope=str(row["scope"]),
                server_id=str(row["server_id"] or ""),
                server_name=str(row["server_name"]),
                channel_id=str(row["channel_id"] or ""),
                channel_name=str(row["channel_name"]),
                channel_url=str(row["channel_url"] or ""),
                status=str(row["status"]),
                message_count=int(row["message_count"] or 0),
                last_scraped_at=str(row["last_scraped_at"] or ""),
                created_at=str(row["created_at"] or ""),
                updated_at=str(row["updated_at"] or ""),
            )
            for row in rows
        ]

    def list_messages(self, *, target_id: int, limit: int = 100) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 2000))
        return self._load_messages(target_id=target_id, limit=safe_limit)

    def export_messages(self, *, target_id: int) -> list[dict[str, Any]]:
        return self._load_messages(target_id=target_id, limit=0)

    def _load_messages(self, *, target_id: int, limit: int) -> list[dict[str, Any]]:
        limit_clause = ""
        params: tuple[Any, ...]
        if limit > 0:
            limit_clause = "LIMIT ?"
            params = (target_id, limit)
        else:
            params = (target_id,)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT ordinal, discord_message_id, server_id, channel_id,
                       sender_name, sender_display_name, sender_username, sender_avatar_url, sender_tag_text,
                       message_text, sent_at, sent_at_label, edited_at_label,
                       reply_to_message_id, reply_to_sender_name, reply_to_text,
                       reactions_json, attachments_json, embeds_json, links_json, mentions_json,
                       message_key, raw_payload_json, created_at
                FROM archive_messages
                WHERE target_id = ?
                ORDER BY ordinal ASC
                {limit_clause}
                """,
                params,
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            raw_payload = str(row["raw_payload_json"] or "{}")
            try:
                payload = json.loads(raw_payload)
            except json.JSONDecodeError:
                payload = {}
            try:
                reactions = json.loads(str(row["reactions_json"] or "[]"))
            except json.JSONDecodeError:
                reactions = []
            try:
                attachments = json.loads(str(row["attachments_json"] or "[]"))
            except json.JSONDecodeError:
                attachments = []
            try:
                embeds = json.loads(str(row["embeds_json"] or "[]"))
            except json.JSONDecodeError:
                embeds = []
            try:
                links = json.loads(str(row["links_json"] or "[]"))
            except json.JSONDecodeError:
                links = []
            try:
                mentions = json.loads(str(row["mentions_json"] or "[]"))
            except json.JSONDecodeError:
                mentions = []
            out.append(
                {
                    "ordinal": int(row["ordinal"] or 0),
                    "discord_message_id": str(row["discord_message_id"] or ""),
                    "server_id": str(row["server_id"] or ""),
                    "channel_id": str(row["channel_id"] or ""),
                    "sender_name": str(row["sender_name"] or ""),
                    "sender_display_name": str(row["sender_display_name"] or ""),
                    "sender_username": str(row["sender_username"] or ""),
                    "sender_avatar_url": str(row["sender_avatar_url"] or ""),
                    "sender_tag_text": str(row["sender_tag_text"] or ""),
                    "message_text": str(row["message_text"] or ""),
                    "sent_at": str(row["sent_at"] or ""),
                    "sent_at_label": str(row["sent_at_label"] or ""),
                    "edited_at_label": str(row["edited_at_label"] or ""),
                    "reply_to_message_id": str(row["reply_to_message_id"] or ""),
                    "reply_to_sender_name": str(row["reply_to_sender_name"] or ""),
                    "reply_to_text": str(row["reply_to_text"] or ""),
                    "reactions": reactions if isinstance(reactions, list) else [],
                    "attachments": attachments if isinstance(attachments, list) else [],
                    "embeds": embeds if isinstance(embeds, list) else [],
                    "links": links if isinstance(links, list) else [],
                    "mentions": mentions if isinstance(mentions, list) else [],
                    "message_key": str(row["message_key"] or ""),
                    "created_at": str(row["created_at"] or ""),
                    "raw": payload if isinstance(payload, dict) else {},
                }
            )
        return out

    def summarize(self, *, persona_key: str) -> dict[str, Any]:
        with self._connect() as conn:
            target_row = conn.execute(
                "SELECT COUNT(*) AS count FROM archive_targets WHERE persona_key = ?",
                (persona_key,),
            ).fetchone()
            message_row = conn.execute(
                """
                SELECT COALESCE(SUM(message_count), 0) AS count
                FROM archive_targets
                WHERE persona_key = ?
                """,
                (persona_key,),
            ).fetchone()
            last_row = conn.execute(
                """
                SELECT MAX(last_scraped_at) AS last_scraped_at
                FROM archive_targets
                WHERE persona_key = ?
                """,
                (persona_key,),
            ).fetchone()
        return {
            "target_count": int((target_row or {})["count"] if target_row else 0),
            "message_count": int((message_row or {})["count"] if message_row else 0),
            "last_scraped_at": str((last_row or {})["last_scraped_at"] if last_row else ""),
        }
