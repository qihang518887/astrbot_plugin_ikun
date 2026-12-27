import json
import re
from abc import ABC, abstractmethod
from typing import ClassVar

import aiohttp

from ..config import PluginConfig
from ..model import Platform, Song


class SearchError(Exception):
    """A transport, platform or schema failure, not a valid empty search."""


def cover_url(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    return re.sub(
        r"^http://(?=(?:p\d+\.music\.126\.net|imge\d*\.kugou\.com|img\d*\.kuwo\.cn)/)",
        "https://",
        value,
    )


def search_rows(value: object) -> list:
    if not isinstance(value, list):
        raise SearchError("搜索列表格式异常")
    return value


class BaseMusicPlayer(ABC):
    _registry: ClassVar[list[type["BaseMusicPlayer"]]] = []

    platform: ClassVar[Platform]

    HEADERS: ClassVar[dict[str, str]] = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; WOW64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/55.0.2883.87 Safari/537.36"
        )
    }

    def __init__(self, config: PluginConfig):
        self.cfg = config
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(
            proxy=self.cfg.http_proxy,
            timeout=timeout,
            cookie_jar=aiohttp.DummyCookieJar(),
        )

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if ABC not in cls.__bases__:
            BaseMusicPlayer._registry.append(cls)

    @classmethod
    def get_all_subclass(cls) -> list[type["BaseMusicPlayer"]]:
        return cls._registry

    @abstractmethod
    async def fetch_songs(
        self, keyword: str, limit: int, extra: str | None = None
    ) -> list[Song]:
        raise NotImplementedError

    async def close(self):
        if not self.session.closed:
            await self.session.close()

    async def _request(
        self,
        url: str,
        *,
        method: str = "GET",
        data: dict | bytes | None = None,
        headers: dict | None = None,
        params: dict | None = None,
    ) -> dict:
        try:
            async with self.session.request(
                method,
                url,
                data=data,
                headers=headers or self.HEADERS,
                params=params,
                allow_redirects=False,
            ) as resp:
                return await self._parse_response(resp)
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise SearchError("搜索连接失败") from exc

    async def _parse_response(self, resp: aiohttp.ClientResponse):
        if resp.status != 200:
            raise SearchError(f"HTTP {resp.status}")
        try:
            value = json.loads(await resp.text())
        except (ValueError, LookupError) as exc:
            raise SearchError("搜索响应格式异常") from exc
        if not isinstance(value, dict):
            raise SearchError("搜索响应格式异常")
        return value
