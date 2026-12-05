"""Fast, cached thumbnails: images are decoded already reduced, never as full-size pixmaps."""
from collections import OrderedDict
import os
import threading

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap

_CACHE_LIMIT = 300
_cache: "OrderedDict[tuple, QImage]" = OrderedDict()
_lock = threading.Lock()


def _signature(path: str) -> tuple:
    try:
        stat = os.stat(path)
        return (path, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return (path, 0, 0)


def thumbnail_image(path: str, max_width: int, max_height: int) -> QImage:
    """The image reduced to fit max_width x max_height (aspect kept); a null image if unreadable."""
    key = _signature(path) + (max_width, max_height)
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
            return cached
        for other_key, other in _cache.items():                 # a bigger copy of the same file: just shrink it
            if other_key[:3] == key[:3] and not other.isNull() and                     other_key[3] >= max_width and other_key[4] >= max_height:
                smaller = other.scaled(max_width, max_height, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
                _cache[key] = smaller
                return smaller
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and (size.width() > max_width or size.height() > max_height):
        reader.setScaledSize(size.scaled(QSize(max_width, max_height), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if not image.isNull() and (image.width() > max_width or image.height() > max_height):
        image = image.scaled(max_width, max_height, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    with _lock:
        _cache[key] = image
        while len(_cache) > _CACHE_LIMIT:
            _cache.popitem(last=False)
    return image


def thumbnail_pixmap(path: str, max_width: int, max_height: int) -> QPixmap:
    image = thumbnail_image(path, max_width, max_height)
    return QPixmap.fromImage(image) if not image.isNull() else QPixmap()


class _Job(QRunnable):
    def __init__(self, loader, path, width, height, token):
        super().__init__()
        self.loader, self.path, self.width, self.height, self.token = loader, path, width, height, token

    def run(self):
        try:
            thumbnail_image(self.path, self.width, self.height)     # fills the cache off the UI thread
        except Exception:                                           # an unreadable file just has no icon
            pass
        try:
            self.loader.ready.emit(self.token)
        except RuntimeError:                                        # the loader was destroyed meanwhile
            pass


class ThumbnailLoader(QObject):
    """Decodes thumbnails in background threads; `ready(token)` fires (UI thread) once one is cached."""
    ready = Signal(object)

    def __init__(self, parent=None, threads=3):
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(threads)

    def request(self, path, width, height, token):
        self._pool.start(_Job(self, path, width, height, token))

    def cancel_pending(self):
        self._pool.clear()
