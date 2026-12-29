"""Versioned, local-file-only interface between independent AstrBot plugins."""

import asyncio
from pathlib import Path, PureWindowsPath

from astrbot.api import logger
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from .config import PluginConfig
from .model import Song
from .quality import select_quality


def _audio_path(name: str, result: str) -> Path:
    # Validate both path syntaxes, including drive-relative paths and NTFS streams.
    if (
        not isinstance(result, str)
        or ":" in result
        or PureWindowsPath(result).anchor
        or ".." in PureWindowsPath(result).parts
    ):
        raise ValueError("Invalid relative path")
    root = Path(get_astrbot_plugin_data_path()) / name
    if root.resolve(strict=True) != root:
        raise ValueError("Redirected provider data directory")
    path = (root / result).resolve(strict=True)
    if (
        path.is_relative_to(root)
        and path.suffix.lower()
        in {".mp3", ".flac", ".wav", ".ogg", ".m4a", ".opus", ".aac"}
        and path.is_file()
        and path.stat().st_size
    ):
        return path
    raise ValueError("Invalid audio file")


class Providers:
    def __init__(self, config: PluginConfig):
        self.cfg = config

    def _active(self, allowed):
        active = {}
        for meta in self.cfg.context.get_all_stars():
            name, instance = meta.name, meta.star_cls
            if not meta.activated or not name or instance is None:
                continue
            if allowed is not None and "*" not in allowed and name not in allowed:
                continue
            if name in {".", ".."} or any(c in name for c in "/\\:"):
                continue
            try:
                if getattr(instance, "ikun_provider_version", None) == 1 and callable(
                    getattr(instance, "ikun_resolve", None)
                ):
                    active[name] = instance
            except Exception as exc:  # noqa: BLE001 - an extension property must not break discovery
                logger.warning(f"点歌扩展 {name} 声明异常：{type(exc).__name__}")
        return active

    def _order(self, active):
        configured = self.cfg.provider_order
        if not configured:
            return sorted(active)
        return list(
            dict.fromkeys(
                name.strip()
                for name in configured
                if isinstance(name, str) and name.strip()
            )
        )

    def status(self, allowed) -> str:
        active = self._active(allowed)
        order = self._order(active)
        platforms = {"tx": "QQ音乐", "wy": "网易云", "kg": "酷狗", "kw": "酷我"}
        lines = ["点歌扩展 · 当前会话（按调用顺序）"]
        for i, name in enumerate(order, 1):
            if name not in active:
                lines.append(f"{i}. {name} · 不可用")
                continue
            try:
                sources = getattr(active[name], "ikun_sources", None)
            except Exception:  # noqa: BLE001 - third-party metadata
                lines.append(f"{i}. {name} · 平台声明异常")
                continue
            info = "平台未声明"
            if isinstance(sources, (tuple, list, set, frozenset)):
                info = (
                    "、".join(v for k, v in platforms.items() if k in sources)
                    or "未启用平台"
                )
            lines.append(f"{i}. {name} · 已启用 · {info}")
        if not order:
            lines.append("没有已启用的兼容扩展，仍可搜索和查看歌曲信息。")
        return "\n".join(lines)

    async def resolve(self, song: Song, modes: list[str], allowed) -> Path | None:
        if not modes:
            return None
        preference = getattr(self.cfg, f"quality_{song.source}", None) or "auto"
        quality = select_quality(preference, modes[0], song.tiers)
        for name in self._order(self._active(allowed)):
            provider = self._active(allowed).get(name)
            if provider is None:
                continue
            try:
                sources = getattr(provider, "ikun_sources", None)
                if (
                    isinstance(sources, (tuple, list, set, frozenset))
                    and song.source not in sources
                ):
                    continue
                request = {
                    "source": song.source,
                    "id": str(song.id),
                    "file_hash": song.file_hash,
                    "name": song.name,
                    "artists": song.artists,
                    "modes": list(modes),
                    "quality": quality,
                }
                result = await asyncio.wait_for(
                    provider.ikun_resolve(request), timeout=self.cfg.provider_timeout
                )
                if result is None or self._active(allowed).get(name) is not provider:
                    continue
                return _audio_path(name, result)
            except Exception as exc:  # noqa: BLE001 - isolate third-party failures without logging secrets
                logger.warning(f"点歌扩展 {name} 不可用：{type(exc).__name__}")
        return None
