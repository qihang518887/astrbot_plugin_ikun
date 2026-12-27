import asyncio
import re
from contextlib import asynccontextmanager

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.core.message.components import File, Image, Record
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)

from .config import PluginConfig
from .model import Song
from .providers import Providers


@asynccontextmanager
async def progress(event, delay, message):
    async def notify():
        await asyncio.sleep(delay)
        try:
            await event.send(event.plain_result(message))
        except Exception as exc:  # optional feedback must not abort the operation
            logger.warning(f"点歌提示发送失败：{type(exc).__name__}")

    task = asyncio.create_task(notify())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class MusicSender:
    def __init__(self, config: PluginConfig):
        self.cfg = config
        self.providers = Providers(config)

    async def send_song_selection(
        self,
        event: AstrMessageEvent,
        songs: list[Song],
        title: str,
        page: int,
        pages: int,
    ) -> int | None:
        if self.cfg.select_mode == "image":
            try:
                from .cards import render_card

                image = Image.fromBytes(
                    await render_card(songs, title, page, pages, self.cfg.timeout)
                )
                if isinstance(event, AiocqhttpMessageEvent):
                    return await self._send_qq(
                        event, [{"type": "image", "data": {"file": image.file}}]
                    )
                await event.send(event.chain_result([image]))
                return None
            except Exception as exc:  # noqa: BLE001 - optional renderer and adapter fallback
                logger.warning(f"选歌图片不可用，改发文本：{type(exc).__name__}")
        lines = [f"【{title}】 {page}/{pages}"]
        for i, song in enumerate(songs, 1):
            details = [song.album] if song.album else []
            if song.duration:
                minutes, seconds = divmod(song.duration // 1000, 60)
                details.append(f"{minutes}:{seconds:02d}")
            lines.append(
                " · ".join(
                    [
                        f"{i}. {song.name or '未命名歌曲'} - {song.artists or '未知歌手'}",
                        *details,
                    ]
                )
            )
        lines.append(("上页 / 下页 · " if pages > 1 else "") + "重搜 歌名 / 取消点歌")
        lines.append(f"{self.cfg.timeout} 秒内回复本页序号，可附加 语音 / 文件 / 文本")
        msg = "\n".join(lines)
        if isinstance(event, AiocqhttpMessageEvent):
            return await self._send_qq(event, [{"type": "text", "data": {"text": msg}}])
        await event.send(event.plain_result(msg))
        return None

    @staticmethod
    async def _send_qq(event, message):
        raw = getattr(event.message_obj, "raw_message", None)
        route = (
            {"self_id": raw["self_id"]}
            if isinstance(raw, dict) and raw.get("self_id")
            else {}
        )
        if event.is_private_chat():
            result = await event.bot.api.call_action(
                "send_private_msg",
                user_id=event.get_sender_id(),
                message=message,
                **route,
            )
        else:
            result = await event.bot.api.call_action(
                "send_group_msg",
                group_id=event.get_group_id(),
                message=message,
                **route,
            )
        return result.get("message_id") if result else None

    async def send_song(
        self,
        event: AstrMessageEvent,
        song: Song,
        modes: list[str] | None = None,
        *,
        retry: bool = False,
    ) -> str | None:
        async with progress(event, 1, "任务收到，正在处理"):
            return await self._send(event, song, modes, retry)

    async def _send(self, event, song, modes, retry):
        platform = event.get_platform_name()
        supported = {
            "record": platform in self.cfg.record_supported,
            "file": platform in self.cfg.file_supported,
            "text": True,
        }
        order = modes if modes is not None else self.cfg.real_send_modes
        fallback = bool(order and order[0] in ("record", "file"))
        hint = "\n可在原列表重新选歌或换一种发送方式。" if retry else ""
        targets = [mode for mode in order if supported.get(mode)]
        audio_modes = [mode for mode in targets if mode != "text"]
        path = None
        attempted = False
        for mode in targets:
            if mode != "text" and not attempted:
                attempted = True
                path = await self.providers.resolve(song, audio_modes, event.plugins_name)
            try:
                if mode == "text":
                    text = song.to_lines()
                    if fallback:
                        text = "未能发送音频，以下仅为歌曲信息：\n" + text + hint
                    await event.send(event.plain_result(text))
                    return "fallback" if fallback else "text"
                elif not path:
                    continue
                elif mode == "record":
                    await event.send(
                        event.chain_result([Record.fromFileSystem(str(path))])
                    )
                else:
                    title = re.sub(
                        r'[\\/:*?"<>|\x00-\x1f]', "_", f"{song.name}_{song.artists}"
                    )
                    audio = File(name=title[:100] + path.suffix, file=str(path))
                    await event.send(event.chain_result([audio]))
            except Exception as exc:  # noqa: BLE001 - adapter-specific errors trigger the next mode
                logger.warning(f"{mode} 发送失败：{type(exc).__name__}")
                continue
            return mode
        if not targets:
            reason = "当前消息平台不支持所选发送方式。"
        elif attempted and path is None:
            reason = "没有匹配的音频，请检查解析扩展是否已启用并配置。"
        else:
            reason = "歌曲发送失败，请检查消息适配器。"
        await event.send(event.plain_result(reason + hint))
        return None
