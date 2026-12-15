"""Deterministic image pipeline: cache -> article image -> category art."""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from PIL import Image

from .const import (
    CATEGORY_ASSETS,
    GC_GRACE_SECONDS,
    IMAGE_DIR,
    LOCAL_URL_PREFIX,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_PIXELS,
)
from .safe_fetch import FetchError, SafeFetcher
from .store import CuratorStore

_LOGGER = logging.getLogger(__name__)

_ARTICLE_FILE_RE = re.compile(r"^[0-9a-f]{20}\.jpg$")
_SKIP_URL_RE = re.compile(r"(logo|favicon|sprite|icon[-_./]|placeholder|blank\.|spacer|pixel\.|\.svg(\?|$))", re.IGNORECASE)
_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}
_TMP_PREFIX = ".tmp-"
MAX_WIDTH = 1280
ASSETS_DIR = Path(__file__).parent / "assets"


def category_asset_file(category: str) -> str:
    """Pick the bundled artwork for a category label."""
    label = f" {category.lower()} "
    padded = re.sub(r"[^a-z0-9]+", " ", label)
    for slug, keywords in CATEGORY_ASSETS.items():
        for kw in keywords:
            if (f" {kw} " in padded) if len(kw) <= 3 else (kw in padded):
                return f"category-{slug}.webp"
    return "category-news.webp"


def process_image(data: bytes) -> tuple[bytes, int, int]:
    """Decode, validate and re-encode untrusted image bytes (blocking).

    Raises ValueError if the bytes are not an acceptable raster image.
    """
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in _ALLOWED_FORMATS:
            raise ValueError(f"format not allowed: {img.format}")
        width, height = img.size
        if width * height > MAX_IMAGE_PIXELS:
            raise ValueError("image too large")
        if width < 300 or height < 150 or not 0.4 <= width / height <= 3.5:
            raise ValueError("image dimensions unsuitable")
        img.load()
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.split()[3])
            img = flat
        else:
            img = img.convert("RGB")
        if img.width > MAX_WIDTH:
            img.thumbnail((MAX_WIDTH, MAX_WIDTH * 2))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=82, optimize=True)  # re-encode strips metadata
    except ValueError:
        raise
    except Exception as err:
        raise ValueError(f"not a decodable image: {type(err).__name__}") from err
    return out.getvalue(), img.width, img.height


class ImageManager:
    """Owns <config>/www/curator and everything written to it."""

    def __init__(self, hass: HomeAssistant, store: CuratorStore, fetcher: SafeFetcher) -> None:
        """Initialise."""
        self.hass = hass
        self._store = store
        self._fetcher = fetcher
        self.directory = Path(hass.config.path("www", IMAGE_DIR))

    # --- setup -----------------------------------------------------------
    def setup_blocking(self) -> None:
        """Create the directory and install bundled category art."""
        self.directory.mkdir(parents=True, exist_ok=True)
        for asset in ASSETS_DIR.glob("category-*.webp"):
            target = self.directory / asset.name
            if not target.is_file() or target.stat().st_size != asset.stat().st_size:
                shutil.copyfile(asset, target)

    def file_exists(self, name: str) -> bool:
        """Whether an owned file is present (blocking)."""
        return self._owned_path(name) is not None

    def _owned_path(self, name: str) -> Path | None:
        if "/" in name or "\\" in name or name.startswith("."):
            return None
        path = self.directory / name
        if path.is_symlink() or not path.is_file():
            return None
        return path

    # --- article images --------------------------------------------------
    async def async_article_image(self, canonical: str, candidates: list[str]) -> dict[str, Any] | None:
        """Return a validated local image for an article, downloading if needed."""
        cached = self._store.cached_image(canonical)
        if cached and await self.hass.async_add_executor_job(self.file_exists, cached["file"]):
            return cached
        for url in candidates[:3]:
            if _SKIP_URL_RE.search(url):
                continue
            try:
                result = await self._fetcher.fetch(
                    url, max_bytes=MAX_IMAGE_BYTES, accept="image/*", require_https=True
                )
            except FetchError as err:
                _LOGGER.debug("Image fetch refused/failed: %s", err)
                continue
            if result.status != 200 or not result.body:
                continue
            try:
                name, width, height = await self.hass.async_add_executor_job(self._store_image, result.body)
            except (ValueError, OSError) as err:
                _LOGGER.debug("Image rejected: %s", err)
                continue
            record = {"file": name, "original_url": result.final_url, "width": width, "height": height}
            self._store.remember_image(canonical, record)
            return record
        return None

    def _store_image(self, data: bytes) -> tuple[str, int, int]:
        """Validate and atomically write an image (blocking)."""
        processed, width, height = process_image(data)
        name = hashlib.sha256(processed).hexdigest()[:20] + ".jpg"
        final = self.directory / name
        if not final.is_file():
            tmp = self.directory / f"{_TMP_PREFIX}{name}.{os.getpid()}"
            tmp.write_bytes(processed)
            os.replace(tmp, final)
        return name, width, height

    # --- cleanup ---------------------------------------------------------
    def gc_blocking(self, referenced: set[str], unreferenced: dict[str, float]) -> set[str]:
        """Delete owned article images unreferenced for longer than the grace period.

        Only files directly inside the integration directory that match our
        own content-hash naming are ever removed. Category art is never touched.
        """
        now = time.time()
        deleted: set[str] = set()
        try:
            entries = list(os.scandir(self.directory))
        except OSError:
            return deleted
        present: set[str] = set()
        for entry in entries:
            name = entry.name
            if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                continue
            if name.startswith(_TMP_PREFIX):
                if now - entry.stat(follow_symlinks=False).st_mtime > 3600:
                    os.unlink(entry.path)
                continue
            if not _ARTICLE_FILE_RE.match(name):
                continue
            present.add(name)
            if name in referenced:
                unreferenced.pop(name, None)
                continue
            since = unreferenced.setdefault(name, now)
            if now - since > GC_GRACE_SECONDS:
                os.unlink(entry.path)
                unreferenced.pop(name, None)
                deleted.add(name)
        for name in [n for n in unreferenced if n not in present]:
            del unreferenced[name]
        return deleted

    async def async_gc(self) -> None:
        """Run garbage collection against all feeds' references."""
        deleted = await self.hass.async_add_executor_job(
            self.gc_blocking, self._store.referenced_files(), self._store.data["unreferenced"]
        )
        if deleted:
            self._store.forget_files(deleted)

    def remove_all_blocking(self) -> None:
        """Remove every file this integration owns (on integration removal)."""
        try:
            entries = list(os.scandir(self.directory))
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                continue
            if _ARTICLE_FILE_RE.match(entry.name) or entry.name.startswith((_TMP_PREFIX, "category-")):
                os.unlink(entry.path)
        try:
            os.rmdir(self.directory)
        except OSError:
            pass


def local_path(file_name: str) -> str:
    """Public relative path for an owned file."""
    return f"{LOCAL_URL_PREFIX}/{file_name}"
