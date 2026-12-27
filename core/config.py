from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from functools import cache
from types import MappingProxyType, UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from astrbot.api import logger
from astrbot.core.config.astrbot_config import AstrBotConfig
from astrbot.core.star.context import Context


class ConfigNode:
    @classmethod
    @cache
    def _schema(cls) -> dict[str, type]:
        return get_type_hints(cls)

    @classmethod
    @cache
    def _fields(cls) -> set[str]:
        return {k for k in cls._schema() if not k.startswith("_")}

    @staticmethod
    def _is_optional(tp: type) -> bool:
        if get_origin(tp) in (Union, UnionType):
            return type(None) in get_args(tp)
        return False

    def __init__(self, data: MutableMapping[str, Any]):
        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "_children", {})
        for key, tp in self._schema().items():
            if key.startswith("_"):
                continue
            if key in data:
                continue
            if hasattr(self.__class__, key):
                continue
            if self._is_optional(tp):
                continue
            logger.warning(f"[config:{self.__class__.__name__}] 缺少字段: {key}")

    def __getattr__(self, key: str) -> Any:
        if key in self._fields():
            value = self._data.get(key)
            tp = self._schema().get(key)

            if isinstance(tp, type) and issubclass(tp, ConfigNode):
                children: dict[str, ConfigNode] = self.__dict__["_children"]
                if key not in children:
                    if not isinstance(value, MutableMapping):
                        raise TypeError(
                            f"[config:{self.__class__.__name__}] "
                            f"字段 {key} 期望 dict，实际是 {type(value).__name__}"
                        )
                    children[key] = tp(value)
                return children[key]

            return value

        if key in self.__dict__:
            return self.__dict__[key]

        raise AttributeError(key)

    def __setattr__(self, key: str, value: Any) -> None:
        if key in self._fields():
            self._data[key] = value
            return
        object.__setattr__(self, key, value)

    def raw_data(self) -> Mapping[str, Any]:
        return MappingProxyType(self._data)

    def save_config(self) -> None:
        if not isinstance(self._data, AstrBotConfig):
            raise TypeError(
                f"{self.__class__.__name__}.save_config() 只能在根配置节点上调用"
            )
        self._data.save_config()


class PluginConfig(ConfigNode):
    song_limit: int
    select_mode: str
    send_modes: list[str]
    record_supported: list[str]
    file_supported: list[str]
    proxy: str
    timeout: int
    timeout_recall: bool
    provider_order: list[str]
    provider_timeout: int
    quality_tx: str
    quality_wy: str
    quality_kg: str
    quality_kw: str

    def __init__(self, config: AstrBotConfig, context: Context):
        super().__init__(config)
        self.context = context

    @property
    def http_proxy(self) -> str | None:
        return self.proxy or None

    @property
    def real_send_modes(self) -> list[str]:
        return [m.split("(", 1)[0].strip() for m in self.send_modes]

    @property
    def real_song_limit(self) -> int:
        return 1 if "single" in self.select_mode else self.song_limit
