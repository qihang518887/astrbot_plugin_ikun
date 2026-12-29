import json
from typing import ClassVar

from ..config import PluginConfig
from ..model import Platform, Song, artist_names, duration_ms
from ..qq_sign import build_search_data, get_sign
from ..quality import qq_tiers
from .base import BaseMusicPlayer, SearchError, search_rows


class QQMusic(BaseMusicPlayer):
    platform: ClassVar[Platform] = Platform(
        name="qq",
        display_name="QQ音乐",
        keywords=["qq", "tx"],
    )

    def __init__(self, config: PluginConfig):
        super().__init__(config)

    async def fetch_songs(
        self,
        keyword: str,
        limit: int = 5,
        extra: str | None = None,
    ) -> list[Song]:
        # 构建请求数据
        data = build_search_data(keyword, page=1, limit=limit)
        sign = get_sign(data)

        # 将数据转换为bytes（与musicdl一致）
        data_bytes = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )

        # 使用洛雪音乐的签名方式调用QQ音乐API
        result = await self._request(
            url="https://u.y.qq.com/cgi-bin/musics.fcg",
            method="POST",
            data=data_bytes,
            headers={
                "User-Agent": "QQMusic 14090508(android 12)",
                "Content-Type": "application/json",
            },
            params={"sign": sign},
        )

        if not isinstance(result, dict) or result.get("code") != 0:
            raise SearchError("QQ音乐搜索响应异常")
        section = (
            result.get("music.search.SearchCgiService.DoSearchForQQMusicMobile")
            or result.get("req")
            or result
        )
        if not isinstance(section, dict) or section.get("code") != 0:
            raise SearchError("QQ音乐搜索失败")
        data = section.get("data")
        if (
            not isinstance(data, dict)
            or data.get("code", 0) != 0
            or not isinstance(data.get("body"), dict)
        ):
            raise SearchError("QQ音乐搜索数据异常")
        song_list = search_rows(data["body"].get("item_song"))

        songs = []
        for s in song_list[:limit]:
            if not isinstance(s, dict):
                continue
            song_id = s.get("mid") or s.get("songmid")
            if not song_id:
                continue
            album = s.get("album") or {}
            if not isinstance(album, dict):
                album = {}
            album_mid = album.get("mid") or s.get("albummid")
            cover_url = (
                f"https://y.gtimg.cn/music/photo_new/T002R500x500M000{album_mid}.jpg"
                if album_mid
                else ""
            )

            songs.append(
                Song(
                    id=str(song_id),
                    name=s.get("title") or s.get("name") or s.get("songname"),
                    artists=artist_names(s.get("singer")),
                    duration=duration_ms(s.get("interval")),
                    album=album.get("title") or album.get("name") or s.get("albumname"),
                    cover_url=cover_url,
                    source="tx",
                    tiers=qq_tiers(s.get("file")),
                )
            )

        if song_list and not songs:
            raise SearchError("QQ音乐歌曲标识缺失")
        return songs
