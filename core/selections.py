"""Short-lived, per-sender selection lists. Pages never repeat the search."""

import asyncio
import re
from dataclasses import dataclass
from weakref import WeakValueDictionary

from astrbot.api import logger

from .model import Song
from .platform.base import SearchError
from .sender import MusicSender, progress
from .utils import parse_send_mode

PAGE_SIZE = 5
STEPS = {"上页": -1, "上一页": -1, "下页": 1, "下一页": 1}


@dataclass
class Selection:
    title: str
    command: str
    keyword: str
    songs: list[Song]
    page: int = 1
    message_id: int | None = None
    account: int | None = None
    timer: asyncio.Task | None = None

    @property
    def pages(self):
        return (len(self.songs) + PAGE_SIZE - 1) // PAGE_SIZE

    def visible(self, page):
        return self.songs[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]


class Selections:
    def __init__(self, sender: MusicSender):
        self.sender = sender
        self.pending = {}
        self.expired = {}
        self.locks = WeakValueDictionary()

    async def close(self):
        for handle in self.expired.values():
            handle.cancel()
        self.expired.clear()
        timers = [s.timer for s in self.pending.values() if s.timer]
        self.pending.clear()
        for task in timers:
            task.cancel()
        await asyncio.gather(*timers, return_exceptions=True)

    async def _remove(self, key, bot):
        old = self.pending.pop(key, None)
        if not old:
            return
        if old.timer and old.timer is not asyncio.current_task():
            old.timer.cancel()
        if old.message_id is not None and self.sender.cfg.timeout_recall:
            try:
                route = {"self_id": old.account} if old.account else {}
                await bot.delete_msg(message_id=old.message_id, **route)
            except Exception as exc:  # noqa: BLE001 - recall is best effort
                logger.warning(f"撤回选歌列表失败：{type(exc).__name__}")

    async def _expire(self, key, bot):
        await asyncio.sleep(self.sender.cfg.timeout)
        async with self.locks.setdefault(key, asyncio.Lock()):
            if (
                key in self.pending
                and self.pending[key].timer is asyncio.current_task()
            ):
                await self._remove(key, bot)
                self.expired[key] = asyncio.get_running_loop().call_later(
                    10, self.expired.pop, key, None
                )

    async def _show(self, key, event, selection, page):
        visible = selection.visible(page)
        message_id = await self.sender.send_song_selection(
            event,
            visible,
            selection.title,
            page,
            selection.pages,
        )
        bot = getattr(event, "bot", None)
        await self._remove(key, bot)
        selection.page = page
        selection.message_id = message_id
        if message_id is not None:
            raw = getattr(event.message_obj, "raw_message", None)
            selection.account = raw.get("self_id") if isinstance(raw, dict) else None
        self.pending[key] = selection
        selection.timer = asyncio.create_task(self._expire(key, bot))

    async def handle(self, event, get_player):
        msg = event.message_str.strip()
        key = (event.get_self_id(), event.unified_msg_origin, event.get_sender_id())
        search = re.fullmatch(r"(wy|qq|kw|kg)\s+(.+)", msg, re.IGNORECASE)
        if not search and key not in self.pending and key not in self.expired:
            return
        async with self.locks.setdefault(key, asyncio.Lock()):
            current = self.pending.get(key)
            if key in self.expired:
                if not search and not re.fullmatch(
                    r"[1-5](?:\s+(?:语音|文件|文本))?|重搜|上页|下页", msg
                ):
                    return
                self.expired.pop(key).cancel()
                if not search:
                    event.stop_event()
                    return "选歌已超时，请重新搜索。"
            index = None
            if search:
                event.stop_event()
                await self._remove(key, getattr(event, "bot", None))
                cmd, keyword = search.groups()
                cmd = cmd.lower()
                parts = keyword.rsplit(maxsplit=1)
                if len(parts) == 2 and re.fullmatch(r"[0-9]{1,3}", parts[1]):
                    keyword, index = parts[0], int(parts[1])
                if (keyword[0], keyword[-1]) in {("“", "”"), ('"', '"')} and len(
                    keyword
                ) > 1:
                    keyword = keyword[1:-1].strip()
                    if not keyword:
                        return "请先指定歌名。"
            elif current and (msg == "重搜" or msg.startswith("重搜 ")):
                event.stop_event()
                await self._remove(key, getattr(event, "bot", None))
                cmd = current.command
                keyword = msg[2:].strip() or current.keyword
            elif current and msg in ("取消点歌", "取消"):
                event.stop_event()
                await self._remove(key, getattr(event, "bot", None))
                return "已取消点歌。"
            elif current and msg in STEPS:
                event.stop_event()
                page = current.page + STEPS[msg]
                if not 1 <= page <= current.pages:
                    return "已经是第一页。" if page < 1 else "已经是最后一页。"
                await self._show(key, event, current, page)
                return
            elif current and (
                choice := re.fullmatch(r"([0-9]{1,3})(?:\s+(\S{1,16}))?", msg)
            ):
                number, mode = choice.groups()
                modes = parse_send_mode(mode)
                if mode and not modes:
                    return
                event.stop_event()
                index = int(number)
                visible = current.visible(current.page)
                if not 1 <= index <= len(visible):
                    return f"本页序号应为 1–{len(visible)}。"
                bot = getattr(event, "bot", None)
                sent = await self.sender.send_song(
                    event, visible[index - 1], modes, retry=True
                )
                if sent in ("record", "file", "text"):
                    await self._remove(key, bot)
                elif self.pending.get(key) is current:
                    current.timer.cancel()
                    current.timer = asyncio.create_task(self._expire(key, bot))
                return
            else:
                return

            async with progress(event, 2, "正在搜索歌曲…"):
                result = await self._search(key, event, get_player, cmd, keyword, index)
            if isinstance(result, Song):
                await self.sender.send_song(event, result)
                return
            return result

    async def _search(self, key, event, get_player, cmd, keyword, index):
        limit = self.sender.cfg.real_song_limit
        player = get_player(word=cmd)
        if not player:
            return "搜索平台不可用。"
        title = player.platform.display_name
        try:
            songs = await player.fetch_songs(keyword=keyword, limit=limit, extra=cmd)
            songs = songs[:limit]
        except SearchError:
            return f"{title}暂时不可用，请稍后再试或换个平台。"
        if not songs:
            return f"搜索【{keyword}】无结果。"
        if index is not None and not 1 <= index <= len(songs):
            return f"搜索结果序号应为 1–{len(songs)}。"
        if index or len(songs) == 1:
            return songs[(index or 1) - 1]
        await self._show(key, event, Selection(title, cmd, keyword, songs), 1)
