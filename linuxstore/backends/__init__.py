from .flatpak import FlatpakBackend
from .snap import SnapBackend
from .appimage import AppImageBackend
from .native import NativeBackend
from .web import WebBackend
from .local import LocalBackend
from .aur import AurBackend

BACKEND_CLASSES = [FlatpakBackend, NativeBackend, LocalBackend, AurBackend, SnapBackend, AppImageBackend,
                   WebBackend]


def create_backends(config):
    return {cls.id: cls(config) for cls in BACKEND_CLASSES}
