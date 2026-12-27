"""Run as a fresh process with AstrBot available; no providers or network needed."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).resolve().parents[1]


async def run():
    from core.config import PluginConfig
    from core.model import Song
    from core.platform.base import SearchError
    from core.selections import Selections
    from core.sender import MusicSender

    schema = json.loads((ROOT / "_conf_schema.json").read_text("utf-8"))
    options = {k: v["default"] for k, v in schema.items()}
    options["select_mode"] = "text"
    context = SimpleNamespace(get_all_stars=list)
    cfg = PluginConfig(options, context)
    options["send_modes"] = ["text(文本模式)"]
    assert cfg.real_send_modes == ["text"]
    players = {}
    for cmd, source in (("wy", "wy"), ("qq", "tx"), ("kg", "kg"), ("kw", "kw")):
        songs = [
            Song(str(i), name=f"{source}-{i}", source=source) for i in range(1, 8)
        ]
        players[cmd] = SimpleNamespace(
            platform=SimpleNamespace(display_name=source), fetch_songs=AsyncMock(return_value=songs)
        )
    selections = Selections(MusicSender(cfg))

    async def reply(text, sender="a", account="1"):
        event = SimpleNamespace(
            message_str=text,
            plugins_name=None,
            unified_msg_origin="test",
            get_sender_id=lambda: sender,
            get_self_id=lambda: account,
            get_platform_name=lambda: "test",
            stop_event=Mock(),
            send=AsyncMock(),
            plain_result=str,
        )
        response = await selections.handle(event, lambda word: players[word])
        if text in ("1 1", "1 2", "1 3", "1 ²"):
            event.stop_event.assert_not_called()
            event.send.assert_not_awaited()
        if response or not event.send.await_count:
            return response
        return event.send.await_args.args[0]

    try:
        assert await reply("搜歌 标题") is None
        for cmd, player in players.items():
            first = await reply(f"{cmd} “标题 2”")
            assert f"{player.platform.display_name}-1" in first
            assert player.fetch_songs.await_args.kwargs["keyword"] == "标题 2"
            await reply("重搜 新歌")
            assert player.fetch_songs.await_args.kwargs["keyword"] == "新歌"
        assert await reply("搜歌 其他") is None
        assert await reply("1", sender="b") is None
        assert await reply("1", account="2") is None
        assert "kw-6" in await reply("下页")
        assert "kw-6" in await reply("1 文本")
        assert not selections.pending
        assert all(p.fetch_songs.await_count == 2 for p in players.values())
        options["record_supported"] = ["test"]
        options["send_modes"] = ["record", "file", "text"]
        await reply("kg A")
        await reply("下页")
        assert "原列表" in await reply("1 语音")
        fallback = await reply("1")
        assert "未能发送音频" in fallback and "kg-6" in fallback
        for old in ("1 1", "1 2", "1 3", "1 ²"):
            assert await reply(old) is None
        text = await reply("1 文本")
        assert "kg-6" in text and "未能发送音频" not in text
        assert not selections.pending
        await reply("wy A")
        assert "序号应为" in await reply("qq B 99")
        assert await reply("1") is None
        options["timeout"] = 0
        await reply("wy A")
        await next(iter(selections.pending.values())).timer
        assert await reply("1 2") is None
        assert await reply("1", sender="b") is None
        assert "超时" in await reply("1")
        assert await reply("1") is None
        options["timeout"] = 30
        await reply("qq A")
        players["qq"].fetch_songs.side_effect = SearchError("fixture")
        assert "不可用" in await reply("重搜 测试")
        assert await reply("1") is None
        assert not selections.pending
    finally:
        await selections.close()
    print(
        "PASS: platform isolation, retry, expiry, paging, account and user scope"
    )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="ikun-offline-") as tmp:
        os.environ.update(ASTRBOT_ROOT=tmp, ASTRBOT_RELOAD="0")
        asyncio.run(run())
