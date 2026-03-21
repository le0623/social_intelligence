from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from typing import Any

from playwright.async_api import async_playwright


@dataclass(slots=True)
class DiscordChannelRef:
    server_id: str
    channel_id: str
    channel_name: str
    channel_url: str
    raw_label: str
    category_name: str = ""


@dataclass(slots=True)
class DiscordChannelScrapeResult:
    server_id: str
    server_name: str
    channel_id: str
    channel_name: str
    channel_url: str
    messages: list[dict[str, Any]]
    discovered_channels: list[str]


@dataclass(slots=True)
class DiscordServerScrapeResult:
    server_id: str
    server_name: str
    discovered_channels: list[DiscordChannelRef]
    channels: list[DiscordChannelScrapeResult]
    errors: list[dict[str, str]]


class DiscordArchiveCollector:
    def __init__(
        self,
        *,
        chrome_profile_dir: str,
        chrome_executable_path: str | None,
        headless: bool = True,
    ) -> None:
        self.chrome_profile_dir = chrome_profile_dir
        self.chrome_executable_path = chrome_executable_path
        self.headless = headless

    async def scrape_server_channel(
        self,
        *,
        server_name: str,
        channel_name: str = "",
        limit: int = 100,
        seed_channel_url: str = "",
        on_progress: Callable[[str, int, int, int, int], None] | None = None,
    ) -> DiscordChannelScrapeResult:
        profile_dir, temp_profile_dir = self._prepare_profile_dir()
        launch_options: dict[str, Any] = {"headless": self.headless}
        if self.chrome_executable_path:
            launch_options["executable_path"] = self.chrome_executable_path

        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                **launch_options,
            )
            page = context.pages[0] if context.pages else await context.new_page()
            try:
                await page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded", timeout=120000)
                await page.wait_for_timeout(2000)
                await self._ensure_logged_in(page)
                if seed_channel_url.strip():
                    await page.goto(seed_channel_url.strip(), wait_until="domcontentloaded", timeout=120000)
                    await page.wait_for_timeout(1800)
                else:
                    await self._open_server(page, server_name=server_name)
                discovered_channels = await self._discover_text_channels(page, wanted_channel_name=channel_name)
                channel_refs = discovered_channels
                chosen_ref = self._match_channel_ref(channel_refs, channel_name=channel_name)
                if not chosen_ref and channel_name.strip():
                    raise RuntimeError(
                        f"Discord channel '{channel_name}' was not found in server '{server_name}'."
                    )
                if not chosen_ref and channel_refs:
                    chosen_ref = channel_refs[0]
                if not chosen_ref:
                    raise RuntimeError(f"No text channels found in Discord server '{server_name}'.")
                await self._open_channel_ref(page, channel_ref=chosen_ref)
                await self._wait_for_channel_messages(page)
                messages = await self._collect_channel_messages(
                    page,
                    limit=limit,
                    on_progress=(
                        None
                        if on_progress is None
                        else lambda collected, requested, scrolls, stagnant: on_progress(
                            chosen_ref.channel_name,
                            collected,
                            requested,
                            scrolls,
                            stagnant,
                        )
                    ),
                )
                return DiscordChannelScrapeResult(
                    server_id=chosen_ref.server_id,
                    server_name=server_name,
                    channel_id=chosen_ref.channel_id,
                    channel_name=chosen_ref.channel_name,
                    channel_url=str(page.url),
                    messages=messages,
                    discovered_channels=[item.channel_name for item in channel_refs],
                )
            finally:
                try:
                    await context.close()
                except Exception:
                    pass
                if temp_profile_dir:
                    shutil.rmtree(temp_profile_dir, ignore_errors=True)

    async def discover_server_channels(
        self,
        *,
        server_name: str,
        seed_channel_url: str = "",
    ) -> list[DiscordChannelRef]:
        profile_dir, temp_profile_dir = self._prepare_profile_dir()
        launch_options: dict[str, Any] = {"headless": self.headless}
        if self.chrome_executable_path:
            launch_options["executable_path"] = self.chrome_executable_path

        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                **launch_options,
            )
            page = context.pages[0] if context.pages else await context.new_page()
            try:
                await page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded", timeout=120000)
                await page.wait_for_timeout(2000)
                await self._ensure_logged_in(page)
                if seed_channel_url.strip():
                    await page.goto(seed_channel_url.strip(), wait_until="domcontentloaded", timeout=120000)
                    await page.wait_for_timeout(1800)
                else:
                    await self._open_server(page, server_name=server_name)
                return await self._discover_text_channels(page)
            finally:
                try:
                    await context.close()
                except Exception:
                    pass
                if temp_profile_dir:
                    shutil.rmtree(temp_profile_dir, ignore_errors=True)

    async def scrape_server_channels(
        self,
        *,
        server_name: str,
        limit_per_channel: int = 100,
        channel_limit: int = 0,
        seed_channel_url: str = "",
        on_channel_started: Callable[[DiscordChannelRef, int, int], None] | None = None,
        on_channel_scraped: Callable[[DiscordChannelScrapeResult, int, int], None] | None = None,
        on_channel_error: Callable[[DiscordChannelRef, Exception, int, int], None] | None = None,
        on_channel_progress: Callable[[DiscordChannelRef, int, int, int, int, int, int], None] | None = None,
    ) -> DiscordServerScrapeResult:
        profile_dir, temp_profile_dir = self._prepare_profile_dir()
        launch_options: dict[str, Any] = {"headless": self.headless}
        if self.chrome_executable_path:
            launch_options["executable_path"] = self.chrome_executable_path

        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                **launch_options,
            )
            page = context.pages[0] if context.pages else await context.new_page()
            try:
                await page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded", timeout=120000)
                await page.wait_for_timeout(2000)
                await self._ensure_logged_in(page)
                if seed_channel_url.strip():
                    await page.goto(seed_channel_url.strip(), wait_until="domcontentloaded", timeout=120000)
                    await page.wait_for_timeout(1800)
                else:
                    await self._open_server(page, server_name=server_name)
                discovered_channels = await self._discover_text_channels(page)
                if channel_limit > 0:
                    discovered_channels = discovered_channels[:channel_limit]
                if not discovered_channels:
                    raise RuntimeError(f"No text channels found in Discord server '{server_name}'.")

                channel_results: list[DiscordChannelScrapeResult] = []
                errors: list[dict[str, str]] = []
                total_channels = len(discovered_channels)
                for index, channel_ref in enumerate(discovered_channels, start=1):
                    if on_channel_started is not None:
                        on_channel_started(channel_ref, index, total_channels)
                    try:
                        await self._open_channel_ref(page, channel_ref=channel_ref)
                        await self._wait_for_channel_messages(page)
                        messages = await self._collect_channel_messages(
                            page,
                            limit=limit_per_channel,
                            on_progress=(
                                None
                                if on_channel_progress is None
                                else lambda collected, requested, scrolls, stagnant: on_channel_progress(
                                    channel_ref,
                                    index,
                                    total_channels,
                                    collected,
                                    requested,
                                    scrolls,
                                    stagnant,
                                )
                            ),
                        )
                        channel_result = DiscordChannelScrapeResult(
                            server_id=channel_ref.server_id,
                            server_name=server_name,
                            channel_id=channel_ref.channel_id,
                            channel_name=channel_ref.channel_name,
                            channel_url=str(page.url),
                            messages=messages,
                            discovered_channels=[item.channel_name for item in discovered_channels],
                        )
                        if on_channel_scraped is not None:
                            on_channel_scraped(channel_result, index, total_channels)
                        channel_results.append(
                            DiscordChannelScrapeResult(
                                server_id=channel_result.server_id,
                                server_name=channel_result.server_name,
                                channel_id=channel_result.channel_id,
                                channel_name=channel_result.channel_name,
                                channel_url=channel_result.channel_url,
                                messages=[],
                                discovered_channels=channel_result.discovered_channels,
                            )
                        )
                    except Exception as exc:
                        if on_channel_error is not None:
                            on_channel_error(channel_ref, exc, index, total_channels)
                        errors.append(
                            {
                                "channel_name": channel_ref.channel_name,
                                "channel_id": channel_ref.channel_id,
                                "error": str(exc),
                            }
                        )
                server_id = discovered_channels[0].server_id if discovered_channels else ""
                return DiscordServerScrapeResult(
                    server_id=server_id,
                    server_name=server_name,
                    discovered_channels=discovered_channels,
                    channels=channel_results,
                    errors=errors,
                )
            finally:
                try:
                    await context.close()
                except Exception:
                    pass
                if temp_profile_dir:
                    shutil.rmtree(temp_profile_dir, ignore_errors=True)

    def _prepare_profile_dir(self) -> tuple[str, str | None]:
        source_root = Path(self.chrome_profile_dir)
        if not source_root.exists():
            return str(source_root), None

        temp_profile_dir = tempfile.mkdtemp(prefix="discord-archive-profile-")
        destination_root = Path(temp_profile_dir)
        keep_names = {
            "Local State",
            "Default",
            "Network",
            "Preferences",
            "First Run",
            "Safe Browsing",
            "Secure Preferences",
            "Variations",
        }
        for entry in source_root.iterdir():
            name = entry.name
            if name not in keep_names and not name.startswith("Profile "):
                continue
            target = destination_root / name
            try:
                if entry.is_dir():
                    shutil.copytree(entry, target, dirs_exist_ok=True)
                elif entry.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(entry, target)
            except Exception:
                continue
        return str(destination_root), temp_profile_dir

    async def _ensure_logged_in(self, page: Any) -> None:
        login_detected = await page.evaluate(
            """
            () => {
              return /\\/login/i.test(String(location.href || ''))
                || Boolean(document.querySelector('input[name="email"]'))
                || Boolean(document.querySelector('input[name="password"]'));
            }
            """
        )
        if login_detected:
            raise RuntimeError("Discord login required in Jake profile before scraping.")

    async def _open_server(self, page: Any, *, server_name: str) -> None:
        normalized = server_name.strip().lower()
        if not normalized:
            raise RuntimeError("server_name is required")

        for _ in range(4):
            clicked = await page.evaluate(
                """
                (wanted) => {
                  const norm = (value) => (value || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                  const candidates = Array.from(
                    document.querySelectorAll('div[role="treeitem"][data-list-item-id^="guildsnav___"]')
                  );
                  for (const node of candidates) {
                    const label = norm(node.getAttribute('aria-label') || '');
                    const text = norm(node.textContent || '');
                    const hiddenLabel = Array.from(node.querySelectorAll('span')).map((item) => norm(item.textContent || '')).join(' ');
                    const haystack = `${label} ${text} ${hiddenLabel}`.trim();
                    if (!haystack) continue;
                    if (
                      haystack === wanted
                      || haystack.includes(` ${wanted} `)
                      || haystack.startsWith(`${wanted} `)
                      || haystack.endsWith(` ${wanted}`)
                    ) {
                      node.click();
                      return true;
                    }
                  }
                  return false;
                }
                """,
                normalized,
            )
            if clicked:
                for _ in range(10):
                    await page.wait_for_timeout(500)
                    if "/channels/@me" not in str(page.url):
                        return
                    has_channel_list = await page.evaluate(
                        """
                        () => {
                          return Boolean(document.querySelector('a[href^="/channels/"]'))
                            && Boolean(document.querySelector('[data-list-id="channels"]'))
                            || Boolean(document.querySelector('nav[aria-label*="Channels" i]'));
                        }
                        """
                    )
                    if has_channel_list:
                        return
            await page.mouse.wheel(0, 800)
            await page.wait_for_timeout(500)
        raise RuntimeError(f"Discord server '{server_name}' was not found in the visible server list.")

    async def _discover_text_channels(self, page: Any, wanted_channel_name: str = "") -> list[DiscordChannelRef]:
        discovered: dict[str, DiscordChannelRef] = {}
        wanted_normalized = self._normalize_channel_lookup(wanted_channel_name)
        await self._scroll_channel_list_to_top(page)
        stable_rounds = 0
        for _ in range(160):
            expanded_count = await self._expand_visible_channel_categories(page)
            if expanded_count:
                await page.wait_for_timeout(300)
            snapshot = await page.evaluate(
                """
                () => {
                  const norm = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                  const cleanLine = (value) => norm(value).replace(/Invite to Channel/gi, '').trim();
                  const normalizeChannelName = (value) => {
                    const cleaned = cleanLine(value)
                      .replace(/^Text\\s*\\([^)]*\\)/i, '')
                      .replace(/^#+/, '')
                      .trim();
                    const pieces = cleaned.split('・').map((item) => cleanLine(item)).filter(Boolean);
                    if (pieces.length >= 3 && pieces[0].length <= 2) {
                      return pieces.slice(1).join('・');
                    }
                    return cleaned;
                  };
                  const extractLines = (link) =>
                    String(link.textContent || '')
                      .split(/\\r?\\n/)
                      .map(cleanLine)
                      .filter(Boolean);
                  const extractChannelName = (link) => {
                    const lines = extractLines(link);
                    const filtered = lines.filter((line) => !/^Text Channels$/i.test(line));
                    const candidate = filtered.length ? filtered[filtered.length - 1] : '';
                    return normalizeChannelName(candidate);
                  };
                  const extractCategoryName = (link) => {
                    const lines = extractLines(link);
                    const filtered = lines.filter((line) => !/^Text Channels$/i.test(line));
                    const categoryLine = filtered.find((line) => /^Text\\s*\\([^)]*\\)/i.test(line));
                    if (categoryLine) return categoryLine;
                    if (filtered.length < 2) return '';
                    return filtered[filtered.length - 2];
                  };
                  const channelScroller =
                    document.getElementById('channels')
                    || Array.from(document.querySelectorAll('div')).find((node) => {
                      try {
                        return node.scrollHeight > node.clientHeight + 200
                          && (String(node.id || '') === 'channels' || String(node.className || '').includes('scroller'))
                          && node.querySelector('a[href^="/channels/"]');
                      } catch (_) {
                        return false;
                      }
                    });
                  const channels = [];
                  const seen = new Set();
                  const links = Array.from(document.querySelectorAll('a[href^="/channels/"]'));
                  for (const link of links) {
                    const href = String(link.getAttribute('href') || '').trim();
                    const parts = href.split('/').filter(Boolean);
                    if (parts.length < 3 || parts[0] !== 'channels') continue;
                    if (parts[1] === '@me') continue;
                    const channelName = extractChannelName(link);
                    if (!channelName) continue;
                    const key = `${parts[1]}:${parts[2]}`;
                    if (seen.has(key)) continue;
                    seen.add(key);
                    channels.push({
                      server_id: parts[1],
                      channel_id: parts[2],
                      channel_name: channelName,
                      channel_url: `https://discord.com${href}`,
                      raw_label: norm(link.textContent || ''),
                      category_name: extractCategoryName(link),
                    });
                  }
                  let scrolled = false;
                  let reachedBottom = true;
                  if (channelScroller) {
                    const before = channelScroller.scrollTop || 0;
                    const maxTop = Math.max(0, (channelScroller.scrollHeight || 0) - (channelScroller.clientHeight || 0));
                    const nextTop = Math.min(maxTop, before + Math.max(500, (channelScroller.clientHeight || 0) * 0.9));
                    reachedBottom = before >= maxTop - 4;
                    if (nextTop > before) {
                      channelScroller.scrollTop = nextTop;
                      channelScroller.dispatchEvent(new Event('scroll', { bubbles: true }));
                      scrolled = true;
                      reachedBottom = nextTop >= maxTop - 4;
                    }
                  }
                  return { channels, scrolled, reached_bottom: reachedBottom };
                }
                """
            )
            for item in snapshot.get("channels", []):
                if not isinstance(item, dict):
                    continue
                channel_url = str(item.get("channel_url", "")).strip()
                if not channel_url:
                    continue
                discovered[channel_url] = DiscordChannelRef(
                    server_id=str(item.get("server_id", "")).strip(),
                    channel_id=str(item.get("channel_id", "")).strip(),
                    channel_name=str(item.get("channel_name", "")).strip(),
                    channel_url=channel_url,
                    raw_label=str(item.get("raw_label", "")).strip(),
                    category_name=str(item.get("category_name", "")).strip(),
                )
            if wanted_normalized and self._match_channel_ref(list(discovered.values()), channel_name=wanted_channel_name):
                break
            if snapshot.get("reached_bottom"):
                stable_rounds += 1
            else:
                stable_rounds = 0
            if stable_rounds >= 2 or not snapshot.get("scrolled"):
                break
            await page.wait_for_timeout(450)
        return list(discovered.values())

    async def _expand_visible_channel_categories(self, page: Any) -> int:
        return int(
            await page.evaluate(
                """
                () => {
                  const categories = Array.from(
                    document.querySelectorAll('[role="button"][aria-label*="(category)"][aria-expanded="false"]')
                  );
                  let expanded = 0;
                  for (const node of categories) {
                    try {
                      node.click();
                      expanded += 1;
                    } catch (_) {
                      // Ignore transient DOM issues while the rail rerenders.
                    }
                  }
                  return expanded;
                }
                """
            )
            or 0
        )

    async def _scroll_channel_list_to_top(self, page: Any) -> None:
        last_first_href = ""
        stagnant_steps = 0
        for _ in range(80):
            snapshot = await page.evaluate(
                """
                () => {
                  const links = Array.from(document.querySelectorAll('a[href^="/channels/"]'));
                  const firstHref = links.length ? String(links[0].getAttribute('href') || '') : '';
                  const channelScroller =
                    document.getElementById('channels')
                    || Array.from(document.querySelectorAll('div')).find((node) => {
                      try {
                        return node.scrollHeight > node.clientHeight + 200
                          && (String(node.id || '') === 'channels' || String(node.className || '').includes('scroller'))
                          && node.querySelector('a[href^="/channels/"]');
                      } catch (_) {
                        return false;
                      }
                    });
                  if (!channelScroller) {
                    return { ok: false, first_href: firstHref, scroll_top: 0 };
                  }
                  const before = channelScroller.scrollTop || 0;
                  const nextTop = Math.max(0, before - Math.max(240, (channelScroller.clientHeight || 0) * 0.5));
                  channelScroller.scrollTop = nextTop;
                  channelScroller.dispatchEvent(new Event('scroll', { bubbles: true }));
                  return {
                    ok: nextTop !== before,
                    first_href: firstHref,
                    scroll_top: nextTop,
                  };
                }
                """
            )
            current_first_href = str(snapshot.get("first_href", "") or "")
            if current_first_href and current_first_href == last_first_href:
                stagnant_steps += 1
            else:
                stagnant_steps = 0
                last_first_href = current_first_href or last_first_href
            if not snapshot.get("ok") and stagnant_steps >= 2:
                break
            if snapshot.get("scroll_top", 0) == 0 and stagnant_steps >= 3:
                break
            await page.wait_for_timeout(350)

    def _match_channel_ref(
        self,
        channel_refs: list[DiscordChannelRef],
        *,
        channel_name: str,
    ) -> DiscordChannelRef | None:
        normalized = self._normalize_channel_lookup(channel_name)
        if not normalized:
            return None
        for item in channel_refs:
            candidate = self._normalize_channel_lookup(item.channel_name)
            if candidate == normalized:
                return item
            if "・" in candidate and candidate.split("・")[-1] == normalized:
                return item
        return None

    def _normalize_channel_lookup(self, value: str) -> str:
        normalized = value.strip().lower().lstrip("#")
        normalized = " ".join(normalized.split())
        if normalized.startswith("text (") and "・" in normalized:
            normalized = normalized.split(")", 1)[-1].strip()
        return normalized

    async def _open_channel_ref(self, page: Any, *, channel_ref: DiscordChannelRef) -> None:
        await page.goto(channel_ref.channel_url, wait_until="domcontentloaded", timeout=120000)
        await page.wait_for_timeout(1500)

    async def _wait_for_channel_messages(self, page: Any) -> None:
        for _ in range(12):
            ready = await page.evaluate(
                """
                () => {
                  return document.querySelectorAll('li[id^="chat-messages-"]').length > 0;
                }
                """
            )
            if ready:
                return
            await page.wait_for_timeout(1000)

    async def _collect_channel_messages(
        self,
        page: Any,
        *,
        limit: int,
        on_progress: Callable[[int, int, int, int], None] | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 5000))
        collected: dict[str, dict[str, Any]] = {}
        last_oldest_id = ""
        stagnant_scrolls = 0
        last_reported_count = -1
        last_reported_scroll = 0
        started_at = time.monotonic()
        max_scrolls = max(2400, safe_limit * 2)
        scroll_index = 0

        def emit_progress() -> None:
            nonlocal last_reported_count, last_reported_scroll
            if on_progress is None:
                return
            count = len(collected)
            should_emit = (
                last_reported_count < 0
                or count >= safe_limit
                or count - last_reported_count >= 250
                or scroll_index - last_reported_scroll >= 200
                or stagnant_scrolls >= 8
            )
            if not should_emit:
                return
            last_reported_count = count
            last_reported_scroll = scroll_index
            on_progress(count, safe_limit, scroll_index, stagnant_scrolls)

        while scroll_index < max_scrolls:
            scroll_index += 1
            batch = await page.evaluate(
                """
                (maxMessages) => {
                  const norm = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                  const pathnameParts = String(location.pathname || '').split('/').filter(Boolean);
                  const serverId = pathnameParts.length >= 3 ? pathnameParts[1] : '';
                  const channelId = pathnameParts.length >= 3 ? pathnameParts[2] : '';
                  const safeText = (node) => norm(node ? (node.textContent || '') : '');
                  const cleanMessageText = (value) => {
                    return norm(value)
                      .replace(/\\(edited\\)\\s*(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\\s+[A-Za-z]+\\s+\\d{1,2},\\s+\\d{4}.*$/i, '')
                      .replace(/\\s*\\(edited\\)$/i, '')
                      .trim();
                  };
                  const extractMessageBody = (node, discordMessageId) => {
                    const exactContentNode = node.querySelector(`[id="message-content-${discordMessageId}"]`);
                    if (exactContentNode) {
                      return cleanMessageText(safeText(exactContentNode));
                    }
                    const clone = node.cloneNode(true);
                    const removableSelectors = [
                      '[id^="message-reply-context-"]',
                      'h3',
                      'time',
                      '[class*="timestamp"]',
                      '[id^="message-accessories-"]',
                      'img[class*="avatar"]',
                      '[class*="buttonContainer"]',
                      '[aria-label*="edited" i]',
                    ];
                    for (const selector of removableSelectors) {
                      for (const item of clone.querySelectorAll(selector)) {
                        item.remove();
                      }
                    }
                    return cleanMessageText(safeText(clone));
                  };
                  const parseList = (nodes, mapper) => {
                    const out = [];
                    const seen = new Set();
                    for (const node of nodes) {
                      const value = mapper(node);
                      if (!value) continue;
                      const key = JSON.stringify(value);
                      if (seen.has(key)) continue;
                      seen.add(key);
                      out.push(value);
                    }
                    return out;
                  };
                  const rows = [];
                  const seen = new Set();
                  let lastSenderName = '';
                  let lastSenderUsername = '';
                  let lastSenderAvatarUrl = '';
                  let lastSenderTagText = '';
                  const messageNodes = Array.from(document.querySelectorAll('li[id^="chat-messages-"]'));
                  for (const node of messageNodes) {
                    const messageId = String(node.id || '').trim();
                    const discordMessageId = messageId.split('-').pop() || '';
                    const authorNode =
                      node.querySelector(`[id="message-username-${discordMessageId}"]`)
                      || node.querySelector('h3 span[class*="username"]')
                      || node.querySelector('[id^="message-username-"]');
                    const authorText = norm(authorNode ? (authorNode.textContent || '') : '');
                    const authorDataText = norm(authorNode ? (authorNode.getAttribute('data-text') || '') : '');
                    const avatarNode = node.querySelector('img[class*="avatar"]');
                    const tagNode = node.querySelector('[class*="tagText"]');
                    const timeNode = node.querySelector('time');
                    const editedNode = node.querySelector('[aria-label*="edited" i], [class*="edited"]');
                    const contentNode =
                      node.querySelector(`[id="message-content-${discordMessageId}"]`)
                      || Array.from(node.querySelectorAll('[id^="message-content-"], [class*="messageContent"]')).find(
                        (item) => !item.closest('[id^="message-reply-context-"]')
                      );
                    const sentAt = norm(timeNode ? (timeNode.getAttribute('datetime') || '') : '');
                    const sentAtLabel = norm(timeNode ? (timeNode.textContent || '') : '');
                    const messageText = extractMessageBody(node, discordMessageId) || cleanMessageText(safeText(contentNode));
                    if (!messageText) continue;
                    const replyNode = node.querySelector('[id^="message-reply-context-"]');
                    const replyContentNode = replyNode ? replyNode.querySelector('[id^="message-content-"]') : null;
                    const replyContentId = replyContentNode ? String(replyContentNode.id || '') : '';
                    const replyToMessageId = replyContentId.startsWith('message-content-')
                      ? replyContentId.slice('message-content-'.length)
                      : '';
                    const replySenderNode = replyNode ? replyNode.querySelector('span[class*="username"]') : null;
                    const replyTextNode = replyNode ? replyNode.querySelector('[class*="repliedTextContent"]') : null;
                    const reactions = parseList(
                      node.querySelectorAll(
                        '[id^="message-accessories-"] button[aria-label], [id^="message-accessories-"] div[role="button"][aria-label]'
                      ),
                      (item) => ({
                        emoji: safeText(item.querySelector('img[alt], [role="img"]')) || safeText(item),
                        count: safeText(item.querySelector('[class*="reactionCount"], [aria-hidden="true"]')),
                        aria_label: norm(item.getAttribute('aria-label') || ''),
                      })
                    ).filter((item) => item.emoji && /reaction|\\d/.test(`${item.aria_label} ${item.count}`));
                    const accessoryRoot = node.querySelector('[id^="message-accessories-"]');
                    const attachments = accessoryRoot
                      ? parseList(
                          accessoryRoot.querySelectorAll('a[href], img[src], video[src], source[src]'),
                          (item) => ({
                            tag: String(item.tagName || '').toLowerCase(),
                            text: safeText(item),
                            href: norm(item.getAttribute('href') || ''),
                            src: norm(item.getAttribute('src') || ''),
                            alt: norm(item.getAttribute('alt') || ''),
                          })
                        )
                          .filter((item) => item.href || (item.src && !item.src.startsWith('/assets/')))
                      : [];
                    const embeds = accessoryRoot
                      ? parseList(
                          accessoryRoot.querySelectorAll('div[class*="embed"], article'),
                          (item) => ({
                            text: safeText(item),
                            href: norm(item.querySelector('a[href]') ? item.querySelector('a[href]').getAttribute('href') || '' : ''),
                          })
                        )
                      : [];
                    const links = parseList(
                      node.querySelectorAll(`[id="message-content-${discordMessageId}"] a[href], [id="message-content-${discordMessageId}"] [href]`),
                      (item) => ({
                        text: safeText(item),
                        href: norm(item.getAttribute('href') || ''),
                      })
                    );
                    const mentions = parseList(
                      node.querySelectorAll(`[id="message-content-${discordMessageId}"] [class*="mention"]`),
                      (item) => ({
                        text: safeText(item),
                        aria_label: norm(item.getAttribute('aria-label') || ''),
                      })
                    );
                    const senderName = authorText || authorDataText || lastSenderName || 'Unknown';
                    const senderUsername = authorDataText || authorText || lastSenderUsername || senderName;
                    const senderAvatarUrl = norm(avatarNode ? (avatarNode.getAttribute('src') || '') : '') || lastSenderAvatarUrl;
                    const senderTagText = safeText(tagNode) || lastSenderTagText;
                    lastSenderName = senderName || lastSenderName;
                    lastSenderUsername = senderUsername || lastSenderUsername;
                    lastSenderAvatarUrl = senderAvatarUrl || lastSenderAvatarUrl;
                    lastSenderTagText = senderTagText || lastSenderTagText;
                    const messageKey = discordMessageId || messageId || `${senderName.toLowerCase()}::${messageText.toLowerCase().slice(0, 160)}`;
                    if (seen.has(messageKey)) continue;
                    seen.add(messageKey);
                    rows.push({
                      message_key: messageKey,
                      discord_message_id: discordMessageId,
                      server_id: serverId,
                      channel_id: channelId,
                      sender_name: senderName || 'Unknown',
                      sender_display_name: senderName || 'Unknown',
                      sender_username: senderUsername || 'Unknown',
                      sender_avatar_url: senderAvatarUrl,
                      sender_tag_text: senderTagText,
                      sent_at: sentAt,
                      sent_at_label: sentAtLabel,
                      edited_at_label: norm(editedNode ? (editedNode.getAttribute('aria-label') || editedNode.textContent || '') : ''),
                      message_text: messageText,
                      reply_to_message_id: replyToMessageId,
                      reply_to_sender_name: safeText(replySenderNode),
                      reply_to_text: safeText(replyTextNode),
                      reactions,
                      attachments,
                      embeds,
                      links,
                      mentions,
                    });
                    if (rows.length >= maxMessages) break;
                  }
                  return rows;
                }
                """,
                safe_limit,
            )
            if isinstance(batch, list) and batch:
                for item in batch:
                    if not isinstance(item, dict):
                        continue
                    message_key = str(item.get("message_key", "")).strip()
                    message_text = str(item.get("message_text", "")).strip()
                    if not message_key or not message_text:
                        continue
                    if message_key not in collected:
                        payload = dict(item)
                        payload["message_key"] = message_key
                        payload["message_text"] = message_text
                        payload["sender_name"] = str(item.get("sender_name", "")).strip() or "Unknown"
                        payload["sent_at_label"] = str(item.get("sent_at_label", "")).strip()
                        collected[message_key] = payload
            emit_progress()
            if len(collected) >= safe_limit:
                break
            current_oldest_id = ""
            if isinstance(batch, list) and batch:
                first_item = batch[0]
                if isinstance(first_item, dict):
                    current_oldest_id = str(first_item.get("discord_message_id", "") or first_item.get("message_key", "")).strip()
            if current_oldest_id and current_oldest_id == last_oldest_id:
                stagnant_scrolls += 1
            else:
                stagnant_scrolls = 0
                last_oldest_id = current_oldest_id or last_oldest_id
            if stagnant_scrolls >= 24:
                emit_progress()
                break
            scrolled = await page.evaluate(
                """
                (useSmallSteps) => {
                  const messageNode = document.querySelector('li[id^="chat-messages-"]');
                  if (!messageNode) return false;
                  let current = messageNode.parentElement;
                  while (current) {
                    if (current.scrollHeight > current.clientHeight + 200) {
                      const delta = useSmallSteps
                        ? Math.max(240, current.clientHeight * 0.35)
                        : Math.max(600, current.clientHeight * 0.9);
                      const nextTop = Math.max(0, current.scrollTop - delta);
                      if (nextTop === current.scrollTop) {
                        return false;
                      }
                      current.scrollTop = nextTop;
                      current.dispatchEvent(new Event('scroll', { bubbles: true }));
                      return true;
                    }
                    current = current.parentElement;
                  }
                  return false;
                }
                """,
                stagnant_scrolls >= 8,
            )
            if not scrolled:
                emit_progress()
                break
            await page.wait_for_timeout(1200 if stagnant_scrolls >= 8 else 900)
            if time.monotonic() - started_at >= 3600:
                emit_progress()
                break
        messages = list(collected.values())
        if not messages:
            raise RuntimeError("No Discord messages were found in the selected channel.")
        messages.sort(key=self._message_sort_key)
        return messages[:safe_limit]

    def _message_sort_key(self, item: dict[str, Any]) -> tuple[int, str]:
        raw_message_id = str(item.get("discord_message_id", "")).strip()
        if raw_message_id.isdigit():
            return (int(raw_message_id), str(item.get("sent_at", "")))
        return (0, str(item.get("sent_at", "")))
