from typing import ClassVar

from ..config import PluginConfig
from ..model import Platform, Song, duration_ms
from ..quality import kuwo_tiers
from .base import BaseMusicPlayer, SearchError, cover_url, search_rows


class KuwoMusic(BaseMusicPlayer):
    platform: ClassVar[Platform] = Platform(
        name="kuwo",
        display_name="酷我音乐",
        keywords=["kw", "酷我"],
    )

    def __init__(self, config: PluginConfig):
        super().__init__(config)

    async def fetch_songs(
        self,
        keyword: str,
        limit: int = 5,
        extra: str | None = None,
    ) -> list[Song]:
        # 使用酷我音乐的搜索API
        result = await self._request(
            url="https://search.kuwo.cn/r.s",
            method="GET",
            params={
                "client": "kt",
                "all": keyword,
                "pn": 0,
                "rn": limit,
                "ver": "kwplayer_ar_9.2.2.1",
                "vipver": "1",
                "show_copyright_off": "1",
                "newver": "1",
                "ft": "music",
                "cluster": "0",
                "strategy": "2012",
                "encoding": "utf8",
                "rformat": "json",
                "vermerge": "1",
                "mobi": "1",
                "issubtitle": "1",
            },
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Referer": "http://www.kuwo.cn/",
            },
        )

        if not isinstance(result, dict):
            raise SearchError("酷我搜索响应异常")

        song_list = search_rows(result.get("abslist"))
        songs = []

        for s in song_list[:limit]:
            if not isinstance(s, dict):
                continue
            song_id = str(s.get("MUSICRID") or s.get("rid") or "").removeprefix(
                "MUSIC_"
            )
            if not song_id:
                continue

            songs.append(
                Song(
                    id=song_id,
                    name=s.get("SONGNAME") or s.get("name") or s.get("songName"),
                    artists=s.get("ARTIST") or s.get("artist"),
                    duration=duration_ms(s.get("DURATION") or s.get("duration")),
                    album=s.get("ALBUM") or s.get("album"),
                    cover_url=cover_url(
                        s.get("albumpic") or s.get("pic") or s.get("hts_MVPIC")
                    ),
                    source="kw",
                    tiers=kuwo_tiers(s),
                )
            )

        if song_list and not songs:
            raise SearchError("酷我歌曲标识缺失")
        return songs
