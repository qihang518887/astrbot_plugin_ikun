from typing import ClassVar

from ..config import PluginConfig
from ..model import Platform, Song, artist_names, duration_ms
from ..quality import kugou_tiers
from .base import BaseMusicPlayer, SearchError, cover_url, search_rows


class KuGouMusic(BaseMusicPlayer):
    platform: ClassVar[Platform] = Platform(
        name="kugou",
        display_name="酷狗音乐",
        keywords=["kg", "酷狗"],
    )

    def __init__(self, config: PluginConfig):
        super().__init__(config)

    async def fetch_songs(
        self,
        keyword: str,
        limit: int = 5,
        extra: str | None = None,
    ) -> list[Song]:
        # 使用酷狗音乐的搜索API
        result = await self._request(
            url="https://songsearch.kugou.com/song_search_v2",
            method="GET",
            params={
                "keyword": keyword,
                "page": 1,
                "pagesize": limit,
                "userid": 0,
                "clientver": "",
                "platform": "WebFilter",
                "filter": 2,
                "iscorrection": 1,
                "privilege_filter": 0,
                "area_code": 1,
            },
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Referer": "https://www.kugou.com/",
            },
        )

        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(data, dict) or result.get("error_code") != 0:
            raise SearchError("酷狗搜索响应异常")

        song_list = search_rows(data.get("lists"))
        songs = []

        for s in song_list[:limit]:
            if not isinstance(s, dict):
                continue
            file_hash = s.get("FileHash") or s.get("hash")
            song_id = s.get("Audioid") or s.get("AudioID") or s.get("audio_id")
            if not song_id:
                continue
            trans = s.get("trans_param")
            cover = (
                (trans.get("union_cover") if isinstance(trans, dict) else None)
                or s.get("cover_url")
                or s.get("Image")
                or s.get("ImageUrl")
            )

            songs.append(
                Song(
                    id=str(song_id),
                    name=s.get("SongName") or s.get("song_name"),
                    artists=artist_names(s.get("Singers"))
                    or s.get("SingerName")
                    or s.get("singer_name"),
                    duration=duration_ms(s.get("Duration") or s.get("duration")),
                    album=s.get("AlbumName") or s.get("album_name"),
                    cover_url=cover_url(cover.replace("{size}", "400"))
                    if isinstance(cover, str)
                    else None,
                    source="kg",
                    tiers=kugou_tiers(s),
                    file_hash=file_hash,
                )
            )

        if song_list and not songs:
            raise SearchError("酷狗歌曲标识缺失")
        return songs
