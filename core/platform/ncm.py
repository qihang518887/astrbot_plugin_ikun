from typing import ClassVar

from ..model import Platform, Song, artist_names, duration_ms
from ..quality import netease_tiers
from .base import BaseMusicPlayer, SearchError, cover_url, search_rows


class NetEaseMusic(BaseMusicPlayer):
    platform: ClassVar[Platform] = Platform(
        name="netease", display_name="网易云音乐", keywords=["wy", "网易云"]
    )

    async def fetch_songs(self, keyword: str, limit=5, extra=None) -> list[Song]:
        result = await self._request(
            url="https://music.163.com/api/cloudsearch/pc",
            method="POST",
            data={"s": keyword, "limit": limit, "type": 1, "offset": 0},
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
                "Referer": "https://music.163.com/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        data = result.get("result") if isinstance(result, dict) else None
        if not isinstance(data, dict) or result.get("code", 200) != 200:
            raise SearchError("网易云音乐搜索响应异常")
        if data.get("songCount") == 0:
            return []

        songs = []
        rows = search_rows(data.get("songs"))
        for item in rows[:limit]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            album = item.get("al") or item.get("album") or {}
            if not isinstance(album, dict):
                album = {}
            songs.append(
                Song(
                    id=str(item["id"]),
                    name=item.get("name"),
                    artists=artist_names(item.get("ar") or item.get("artists")),
                    duration=duration_ms(
                        item.get("dt") or item.get("duration"), seconds=False
                    ),
                    album=album.get("name"),
                    cover_url=cover_url(album.get("picUrl")),
                    source="wy",
                    tiers=netease_tiers(item),
                )
            )
        if rows and not songs:
            raise SearchError("网易云歌曲标识缺失")
        return songs
