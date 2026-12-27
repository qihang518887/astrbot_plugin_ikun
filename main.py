import asyncio

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star
from astrbot.core.config.astrbot_config import AstrBotConfig

from .core.config import PluginConfig
from .core.platform import BaseMusicPlayer
from .core.platform.base import SearchError
from .core.selections import Selections
from .core.sender import MusicSender, progress
from .core.utils import parse_send_mode


class MusicPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.cfg = PluginConfig(config, context)
        self.players: list[BaseMusicPlayer] = []
        self.sender = MusicSender(self.cfg)
        self.selections = Selections(self.sender)
        self._tasks = set()
        self._closing = False

    async def initialize(self):
        for cls in BaseMusicPlayer.get_all_subclass():
            self.players.append(cls(self.cfg))

    async def terminate(self):
        self._closing = True
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.selections.close()
        for player in self.players:
            await player.close()

    def get_player(
        self, name: str | None = None, word: str | None = None
    ) -> BaseMusicPlayer | None:
        key = (name or word or "").strip().lower()
        for player in self.players:
            platform = player.platform
            if key in (
                s.lower()
                for s in (platform.display_name, platform.name, *platform.keywords)
            ):
                return player
        return None

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_search_song(self, event: AstrMessageEvent):
        text = event.message_str.strip()
        if text == "点歌帮助":
            event.stop_event()
            reply = (
                "点歌 · 平台简称 + 空格 + 歌名\n"
                "wy 网易云 · qq QQ音乐 · kg 酷狗 · kw 酷我\n"
                "示例：qq 歌名，或 qq 歌名 2 直接选第二首\n"
                "列表：上页 / 下页 / 重搜 新歌名 / 取消点歌\n"
                "回复本页序号，可加模式，如 1 文本、2 语音、3 文件。\n"
                "语音与文件需要可用的音频扩展。"
            )
        elif text == "点歌扩展":
            if not event.is_admin():
                return
            event.stop_event()
            reply = self.sender.providers.status(event.plugins_name)
        else:
            reply = await self.selections.handle(event, self.get_player)
        if reply:
            # The scheduler skips downstream response stages for stopped events.
            await event.send(event.plain_result(reply))

    @filter.llm_tool()
    async def play_song_by_name(
        self,
        event: AstrMessageEvent,
        song_name: str = "",
        platform: str = "",
        send_mode: str = "",
    ):
        """
        当用户想听歌或点歌时，根据歌名（可含歌手）搜索并发送歌曲。支持指定是发语音还是发文件。
        Args:
            song_name(string): 必填，歌曲名称或包含歌手的关键词
            platform(string): 音源平台，可选值：wy(网易云)、qq(QQ音乐)、kg(酷狗)、kw(酷我)，留空默认网易云
            send_mode(string): 发送模式/方式，可选值：record(语音)、file(文件)、text(歌曲信息)，留空则按默认配置发送
        """
        player = self.get_player(name=platform or "wy")
        if not player:
            return "未识别平台，请指定 wy、qq、kg 或 kw。"
        if not song_name or not song_name.strip():
            return "请先指定歌名。"
        modes = parse_send_mode(send_mode)
        if send_mode and not modes:
            return "未识别发送模式，请指定语音、文件或文本。"
        if self._closing:
            return "点歌插件正在重载，请稍后再试。"

        background = False

        async def run():
            try:
                async with progress(event, 2, "正在搜索歌曲…"):
                    songs = await player.fetch_songs(keyword=song_name.strip(), limit=1)
                if songs:
                    return await self._deliver(event, songs[0], modes)
                reason = "没找到相关歌曲。"
            except SearchError:
                reason = "搜索平台暂时不可用，请稍后再试。"
            except Exception as exc:
                logger.warning(f"点歌处理异常：{type(exc).__name__}")
                reason = "点歌处理出错，未确认送达。"

            # After the tool returns, the model can no longer relay failures.
            if background:
                try:
                    await event.send(event.plain_result(reason))
                except Exception as exc:
                    logger.warning(f"点歌提示发送失败：{type(exc).__name__}")
            return reason

        task = asyncio.create_task(run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        try:
            await asyncio.wait({task}, timeout=1)
        except asyncio.CancelledError:
            task.cancel()
            raise
        if task.done():
            return task.result()
        background = True
        return "点歌请求正在后台处理，尚未确认发送，请勿重复调用。"

    async def _deliver(self, event, song, modes):
        sent = await self.sender.send_song(event, song, modes=modes)
        if not sent:
            return "未发送歌曲，已向用户说明原因。"
        if sent == "fallback":
            return "仅向用户发送了歌曲信息（非音频），请勿声称歌曲已播放。"
        kind = {"record": "语音", "file": "文件", "text": "歌曲信息（非音频）"}[sent]
        return f"已向适配器发送《{song.name}》的{kind}。"
