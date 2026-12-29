from dataclasses import dataclass, field


def duration_ms(value, *, seconds: bool = True) -> int | None:
    """Normalize numeric strings without letting bad metadata drop a whole search."""
    try:
        ms = round(float(value) * (1000 if seconds else 1))
    except (ValueError, TypeError, OverflowError):
        return None
    return ms if ms > 0 else None


def artist_names(entries) -> str:
    return "、".join(
        entry["name"]
        for entry in entries or []
        if isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and entry["name"]
    )


@dataclass(slots=True)
class Song:
    id: str
    """歌曲ID"""

    name: str | None = None
    """歌曲原始名称"""

    artists: str | None = None
    """歌手/艺人"""

    duration: int | None = None
    """时长（毫秒）"""

    title: str | None = None
    """可补充的显示名称"""

    author: str | None = None
    """可补充的作者/歌手名"""

    cover_url: str | None = None
    """封面图 URL"""

    file_hash: str | None = None
    """可选的曲目标识，不在聊天中展示。"""

    source: str | None = None
    """音源类型 (kg, kw, tx, wy)"""

    album: str | None = None
    """专辑名"""

    tiers: dict[str, bool] = field(default_factory=dict)
    """搜索结果中的音质档位，不代表播放权或商用授权。"""

    @property
    def platform_label(self) -> str:
        return {"wy": "网易云", "tx": "QQ音乐", "kg": "酷狗", "kw": "酷我"}.get(
            self.source, "未知平台"
        )

    def to_lines(self) -> str:
        """将 Song 信息整理成多行文本"""
        lines = [
            f"平台: {self.platform_label}",
            f"ID: {self.id}",
            f"名称: {self.name or self.title or '未知'}",
            f"艺人: {self.artists or self.author or '未知'}",
        ]
        if self.album:
            lines.append(f"专辑: {self.album}")
        if self.duration:
            mins, secs = divmod(self.duration // 1000, 60)
            lines.append(f"时长: {mins}:{secs:02d}")
        return "\n".join(lines)


@dataclass(slots=True)
class Platform:
    """平台信息"""

    name: str
    """ 平台名称 """
    display_name: str
    """ 平台显示名称 """
    keywords: list[str]
    """ 平台关键词 """
