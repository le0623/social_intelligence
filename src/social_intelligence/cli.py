from __future__ import annotations

import asyncio
import csv
import json
import os
import re
import selectors
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import typer
from rich import print
from rich.console import Console
from rich.json import JSON

from social_intelligence.common.paths import (
    DISCORD_ARCHIVE_DB,
    DISCORD_EXPORTS_DIR,
    DISCORD_STATE_DIR,
    ensure_runtime_dirs,
)
from social_intelligence.common.settings import load_settings
from social_intelligence.data import ArchiveStore


app = typer.Typer(help="Unified social intelligence CLI.")
telegram_app = typer.Typer(
    help="Telegram archive and listener commands.",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
discord_app = typer.Typer(help="Discord archive and archive query commands.")
app.add_typer(telegram_app, name="telegram")
app.add_typer(discord_app, name="discord")
console = Console()


def _run_async(coro: Any) -> Any:
    return asyncio.run(coro)


def _archive_db_path(archive_root: str = "") -> Path:
    if archive_root.strip():
        root = Path(archive_root).expanduser()
        root.mkdir(parents=True, exist_ok=True)
        return root / "archive.sqlite3"
    ensure_runtime_dirs()
    return DISCORD_ARCHIVE_DB


def _state_path(name: str) -> Path:
    ensure_runtime_dirs()
    return DISCORD_STATE_DIR / f"{name}.json"


def _normalize_discord_channel_name(value: str) -> str:
    normalized = value.strip().lower().lstrip("#")
    if "・" in normalized:
        normalized = normalized.split("・")[-1].strip()
    return " ".join(normalized.split())


def _extract_discord_subnet_number(channel_name: str) -> int | None:
    match = re.search(r"・(\d+)\s*$", channel_name.strip())
    if not match:
        return None
    return int(match.group(1))


def _is_discord_channel_artifact(channel_name: str) -> bool:
    normalized = channel_name.strip()
    return bool(normalized) and (normalized.startswith("Text (") or "Invite to Channel" in normalized)


def _discord_channel_display_name(channel_name: str) -> str:
    cleaned = channel_name.replace("Invite to Channel", "").strip()
    if cleaned.startswith("Text (") and "・" in cleaned:
        cleaned = cleaned.split("・", 1)[-1].strip()
    return cleaned


def _find_discord_seed_channel_url(
    *,
    store: ArchiveStore,
    server_name: str,
    channel_name: str = "",
) -> str:
    targets = store.list_targets(persona_key="default", platform="discord")
    server_targets = [item for item in targets if item.server_name.strip().lower() == server_name.strip().lower()]
    if not server_targets:
        return ""
    wanted_channel = _normalize_discord_channel_name(channel_name)
    if wanted_channel:
        for item in server_targets:
            if _normalize_discord_channel_name(item.channel_name) == wanted_channel and item.channel_url:
                return item.channel_url
    for item in server_targets:
        if _normalize_discord_channel_name(item.channel_name) == "general" and item.channel_url:
            return item.channel_url
    for item in server_targets:
        if item.channel_url:
            return item.channel_url
    return ""


def _persist_discord_archive_result(*, store: ArchiveStore, result: Any) -> tuple[int, int]:
    target_id = store.upsert_target(
        persona_key="default",
        platform="discord",
        scope="server_channel",
        server_id=str(getattr(result, "server_id", "") or ""),
        server_name=str(getattr(result, "server_name", "") or ""),
        channel_id=str(getattr(result, "channel_id", "") or ""),
        channel_name=str(getattr(result, "channel_name", "") or ""),
        channel_url=str(getattr(result, "channel_url", "") or ""),
        status="scraped",
    )
    stored_count = store.replace_target_messages(
        target_id=target_id,
        messages=list(getattr(result, "messages", []) or []),
        status="scraped",
    )
    return target_id, stored_count


def _load_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_json_file(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def _run_streaming_subprocess(
    *,
    cmd: list[str],
    cwd: str,
    env: dict[str, str],
    hard_timeout_seconds: int,
    stall_timeout_seconds: int,
) -> tuple[int, list[str], str]:
    started_at = time.monotonic()
    last_output_at = started_at
    lines: list[str] = []
    process = subprocess.Popen(  # noqa: S603
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    selector = selectors.DefaultSelector()
    if process.stdout is not None:
        selector.register(process.stdout, selectors.EVENT_READ)
    try:
        while True:
            if process.poll() is not None:
                break
            now = time.monotonic()
            if now - started_at > max(60, hard_timeout_seconds):
                process.kill()
                return 124, lines, f"hard timeout after {hard_timeout_seconds}s"
            wait_seconds = min(5, max(1, stall_timeout_seconds // 3))
            events = selector.select(timeout=wait_seconds)
            if not events:
                if now - last_output_at > max(60, stall_timeout_seconds):
                    process.kill()
                    return 124, lines, f"stall timeout after {stall_timeout_seconds}s without output"
                continue
            for key, _ in events:
                line = key.fileobj.readline()
                if not line:
                    continue
                stripped = line.rstrip("\n")
                lines.append(stripped)
                console.print(stripped)
                console.file.flush()
                last_output_at = time.monotonic()
        if process.stdout is not None:
            for line in process.stdout:
                stripped = line.rstrip("\n")
                lines.append(stripped)
                console.print(stripped)
                console.file.flush()
        return int(process.returncode or 0), lines, ""
    finally:
        try:
            selector.close()
        except Exception:
            pass
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def _canonicalize_discord_subnet_targets(
    *,
    targets: list[Any],
    server_name: str,
    start_subnet: int,
    end_subnet: int,
) -> list[tuple[int, Any]]:
    grouped: dict[int, list[Any]] = {}
    for target in targets:
        if str(getattr(target, "server_name", "") or "") != server_name:
            continue
        subnet_number = _extract_discord_subnet_number(str(getattr(target, "channel_name", "") or ""))
        if subnet_number is None or subnet_number < start_subnet or subnet_number > end_subnet:
            continue
        grouped.setdefault(subnet_number, []).append(target)

    canonical: list[tuple[int, Any]] = []
    for subnet_number, items in grouped.items():
        items.sort(
            key=lambda item: (
                1 if _is_discord_channel_artifact(str(getattr(item, "channel_name", "") or "")) else 0,
                -int(getattr(item, "message_count", 0) or 0),
                str(getattr(item, "channel_name", "") or ""),
            )
        )
        canonical.append((subnet_number, items[0]))
    canonical.sort(key=lambda item: item[0])
    return canonical


@telegram_app.command("scrape")
def telegram_scrape(ctx: typer.Context) -> None:
    """Run the existing Telegram scraper CLI through the package entry point."""
    from social_intelligence.connectors.telegram.main import run as telegram_run

    argv_before = sys.argv[:]
    try:
        sys.argv = ["telegram-scrape", *ctx.args]
        _run_async(telegram_run())
    finally:
        sys.argv = argv_before


@telegram_app.command("listen")
def telegram_listen(ctx: typer.Context) -> None:
    """Run the existing Telegram listener CLI through the package entry point."""
    from social_intelligence.connectors.telegram.listener import run as telegram_listener_run

    argv_before = sys.argv[:]
    try:
        sys.argv = ["telegram-listen", *ctx.args]
        _run_async(telegram_listener_run())
    finally:
        sys.argv = argv_before


@discord_app.command("archive-channel")
def archive_discord_channel(
    server_name: str = typer.Option(..., "--server", help="Discord server name visible in browser profile."),
    channel_name: str = typer.Option("", "--channel", help="Optional Discord channel name."),
    limit: int = typer.Option(100, "--limit", min=1, max=5000, help="Maximum messages to scrape."),
    archive_root: str = typer.Option("", "--archive-root", help="Override archive storage root."),
    headless: bool | None = typer.Option(None, "--headless/--headed", help="Override browser mode."),
) -> None:
    from social_intelligence.connectors.discord.scraper import DiscordArchiveCollector

    settings = load_settings()
    store = ArchiveStore(_archive_db_path(archive_root))
    seed_channel_url = _find_discord_seed_channel_url(store=store, server_name=server_name, channel_name=channel_name)
    collector = DiscordArchiveCollector(
        chrome_profile_dir=str(settings.discord_chrome_profile_dir),
        chrome_executable_path=settings.chrome_executable_path,
        headless=settings.discord_headless if headless is None else headless,
    )

    def _on_progress(channel: str, collected: int, requested: int, scrolls: int, stagnant: int) -> None:
        console.print(
            f"[blue]Progress:[/blue] {channel} {collected}/{requested} messages (scrolls={scrolls}, stagnant={stagnant})"
        )
        console.file.flush()

    result = _run_async(
        collector.scrape_server_channel(
            server_name=server_name,
            channel_name=channel_name,
            limit=limit,
            seed_channel_url=seed_channel_url,
            on_progress=_on_progress,
        )
    )
    target_id, stored_count = _persist_discord_archive_result(store=store, result=result)
    print(
        JSON.from_data(
            {
                "ok": True,
                "archive_db_path": str(_archive_db_path(archive_root)),
                "target_id": target_id,
                "server_name": result.server_name,
                "channel_name": result.channel_name,
                "channel_url": result.channel_url,
                "stored_messages": stored_count,
                "discovered_channels": result.discovered_channels[:20],
            }
        )
    )


@discord_app.command("archive-subnets")
def archive_discord_subnets(
    server_name: str = typer.Option("Bittensor", "--server", help="Discord server name."),
    start_subnet: int = typer.Option(21, "--start-subnet", min=0),
    end_subnet: int = typer.Option(128, "--end-subnet", min=0),
    limit: int = typer.Option(5000, "--limit", min=1, max=5000),
    archive_root: str = typer.Option("", "--archive-root", help="Override archive storage root."),
    retry_count: int = typer.Option(2, "--retries", min=0, max=5),
    hard_timeout_seconds: int = typer.Option(2400, "--hard-timeout-seconds", min=120),
    stall_timeout_seconds: int = typer.Option(240, "--stall-timeout-seconds", min=60),
    headless: bool = typer.Option(True, "--headless/--headed"),
) -> None:
    from social_intelligence.connectors.discord.scraper import DiscordArchiveCollector

    if end_subnet < start_subnet:
        raise typer.BadParameter("--end-subnet must be greater than or equal to --start-subnet")

    settings = load_settings()
    store = ArchiveStore(_archive_db_path(archive_root))
    seed_channel_url = _find_discord_seed_channel_url(store=store, server_name=server_name)
    collector = DiscordArchiveCollector(
        chrome_profile_dir=str(settings.discord_chrome_profile_dir),
        chrome_executable_path=settings.chrome_executable_path,
        headless=headless,
    )
    discovered_channels = _run_async(
        collector.discover_server_channels(server_name=server_name, seed_channel_url=seed_channel_url)
    )
    subnet_refs = [
        ref
        for ref in discovered_channels
        if (subnet := _extract_discord_subnet_number(ref.channel_name)) is not None and start_subnet <= subnet <= end_subnet
    ]
    if not subnet_refs:
        raise RuntimeError(f"No Discord subnet channels discovered in server '{server_name}' for range {start_subnet}-{end_subnet}.")

    state_file = _state_path(f"discord-{server_name.lower().replace(' ', '-')}-subnets-{start_subnet}-{end_subnet}")
    state = _load_json_file(state_file)
    state.setdefault("server_name", server_name)
    state.setdefault("start_subnet", start_subnet)
    state.setdefault("end_subnet", end_subnet)
    state.setdefault("limit", limit)
    state.setdefault("channels", {})
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json_file(state_file, state)

    completed = 0
    failed = 0
    for index, channel_ref in enumerate(subnet_refs, start=1):
        channel_name = str(channel_ref.channel_name)
        channel_state = state["channels"].get(channel_name, {})
        if channel_state.get("status") == "done":
            completed += 1
            continue

        success = False
        attempts: list[dict[str, Any]] = list(channel_state.get("attempts", []))
        for attempt in range(1, retry_count + 2):
            cmd = [
                sys.executable,
                "-m",
                "social_intelligence.cli",
                "discord",
                "archive-channel",
                "--server",
                server_name,
                "--channel",
                channel_name,
                "--limit",
                str(limit),
            ]
            if archive_root.strip():
                cmd.extend(["--archive-root", archive_root])
            if headless:
                cmd.append("--headless")
            else:
                cmd.append("--headed")
            env = os.environ.copy()
            env["PYTHONPATH"] = "src"
            return_code, lines, failure_reason = _run_streaming_subprocess(
                cmd=cmd,
                cwd=os.getcwd(),
                env=env,
                hard_timeout_seconds=hard_timeout_seconds,
                stall_timeout_seconds=stall_timeout_seconds,
            )
            attempts.append(
                {
                    "attempt": attempt,
                    "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "return_code": return_code,
                    "failure_reason": failure_reason,
                    "log_line_count": len(lines),
                }
            )
            target_row = next(
                (
                    item
                    for item in store.list_targets(persona_key="default", platform="discord")
                    if item.server_name == server_name and item.channel_name == channel_name
                ),
                None,
            )
            if return_code == 0 and target_row is not None:
                state["channels"][channel_name] = {
                    "status": "done",
                    "target_id": target_row.id,
                    "server_id": target_row.server_id,
                    "channel_id": target_row.channel_id,
                    "channel_url": target_row.channel_url,
                    "message_count": target_row.message_count,
                    "last_scraped_at": target_row.last_scraped_at,
                    "attempts": attempts,
                }
                _write_json_file(state_file, state)
                completed += 1
                success = True
                break

            state["channels"][channel_name] = {
                "status": "retrying" if attempt <= retry_count else "failed",
                "message_count": int(getattr(target_row, "message_count", 0) or 0),
                "last_scraped_at": str(getattr(target_row, "last_scraped_at", "") or ""),
                "attempts": attempts,
            }
            _write_json_file(state_file, state)
            time.sleep(min(30, 5 * attempt))

        if not success:
            failed += 1

    state["completed_count"] = completed
    state["failed_count"] = failed
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json_file(state_file, state)
    print(
        JSON.from_data(
            {
                "ok": failed == 0,
                "server_name": server_name,
                "start_subnet": start_subnet,
                "end_subnet": end_subnet,
                "limit": limit,
                "resume_state_path": str(state_file),
                "completed_count": completed,
                "failed_count": failed,
                "discovered_subnet_count": len(subnet_refs),
            }
        )
    )


@discord_app.command("targets")
def discord_targets(
    archive_root: str = typer.Option("", "--archive-root", help="Override archive storage root."),
    server_name: str = typer.Option("", "--server", help="Optional server filter."),
) -> None:
    store = ArchiveStore(_archive_db_path(archive_root))
    targets = store.list_targets(persona_key="default", platform="discord")
    if server_name.strip():
        targets = [target for target in targets if target.server_name.strip().lower() == server_name.strip().lower()]
    print(
        JSON.from_data(
            {
                "ok": True,
                "count": len(targets),
                "items": [
                    {
                        "target_id": item.id,
                        "server_name": item.server_name,
                        "channel_name": item.channel_name,
                        "channel_id": item.channel_id,
                        "channel_url": item.channel_url,
                        "message_count": item.message_count,
                        "last_scraped_at": item.last_scraped_at,
                        "status": item.status,
                    }
                    for item in targets
                ],
            }
        )
    )


@discord_app.command("messages")
def discord_messages(
    target_id: int = typer.Option(..., "--target-id", min=1, help="Archive target id."),
    limit: int = typer.Option(100, "--limit", min=1, max=2000, help="Maximum messages to return."),
    archive_root: str = typer.Option("", "--archive-root", help="Override archive storage root."),
) -> None:
    store = ArchiveStore(_archive_db_path(archive_root))
    messages = store.list_messages(target_id=target_id, limit=limit)
    print(JSON.from_data({"ok": True, "target_id": target_id, "count": len(messages), "messages": messages}))


@discord_app.command("subnet-summary")
def discord_subnet_summary(
    server_name: str = typer.Option("Bittensor", "--server"),
    start_subnet: int = typer.Option(0, "--start-subnet", min=0),
    end_subnet: int = typer.Option(128, "--end-subnet", min=0),
    archive_root: str = typer.Option("", "--archive-root", help="Override archive storage root."),
) -> None:
    if end_subnet < start_subnet:
        raise typer.BadParameter("--end-subnet must be greater than or equal to --start-subnet")

    ensure_runtime_dirs()
    store = ArchiveStore(_archive_db_path(archive_root))
    canonical = _canonicalize_discord_subnet_targets(
        targets=store.list_targets(persona_key="default", platform="discord"),
        server_name=server_name,
        start_subnet=start_subnet,
        end_subnet=end_subnet,
    )
    rows: list[dict[str, Any]] = []
    total_messages = 0
    for subnet_number, target in canonical:
        message_count = int(getattr(target, "message_count", 0) or 0)
        total_messages += message_count
        rows.append(
            {
                "subnet": subnet_number,
                "channel_name": _discord_channel_display_name(str(target.channel_name)),
                "message_count": message_count,
                "target_id": int(target.id),
                "channel_id": str(target.channel_id or ""),
                "channel_url": str(target.channel_url or ""),
                "last_scraped_at": str(target.last_scraped_at or ""),
                "status": str(target.status or ""),
            }
        )

    json_path = DISCORD_EXPORTS_DIR / f"discord-{server_name.lower().replace(' ', '-')}-subnets-{start_subnet}-{end_subnet}-summary.json"
    csv_path = DISCORD_EXPORTS_DIR / f"discord-{server_name.lower().replace(' ', '-')}-subnets-{start_subnet}-{end_subnet}-summary.csv"
    payload = {
        "ok": True,
        "server_name": server_name,
        "start_subnet": start_subnet,
        "end_subnet": end_subnet,
        "subnet_count": len(rows),
        "total_messages": total_messages,
        "rows": rows,
    }
    _write_json_file(json_path, payload)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "subnet",
                "channel_name",
                "message_count",
                "target_id",
                "channel_id",
                "channel_url",
                "last_scraped_at",
                "status",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    print(JSON.from_data({**payload, "json_out": str(json_path), "csv_out": str(csv_path)}))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
