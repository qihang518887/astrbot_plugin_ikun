# isort: skip_file
# Import order defines the round-robin order for combined search.
from .base import BaseMusicPlayer
from .ncm import NetEaseMusic
from .tx import QQMusic
from .kg import KuGouMusic
from .kw import KuwoMusic

__all__ = ["BaseMusicPlayer", "KuGouMusic", "KuwoMusic", "NetEaseMusic", "QQMusic"]
