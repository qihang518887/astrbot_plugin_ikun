"""Bounded, in-memory artwork for the current song selection page."""

import asyncio
import re
from io import BytesIO
from pathlib import Path

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps
from yarl import URL

_FONT = Path(__file__).resolve().parents[1] / "fonts" / "simhei.ttf"
_CDN = re.compile(
    r"y\.gtimg\.cn|p[0-9]+\.music\.126\.net|"
    r"(?:imge|img|imgessl|imgecdn)[0-9]*\.kugou\.com|"
    r"(?:img|star|artistpic|albumpic)[0-9]*(?:\.sycdn)?\.kuwo\.cn"
)
_LIMIT = 1_500_000
_PALETTES = (
    ("#ffaf7c", "#fff4be", "#d15e50", "#812f48"),
    ("#adcfea", "#fffbe8", "#5f85c1", "#293a79"),
    ("#fae598", "#ff7856", "#6db2a6", "#165965"),
    ("#cebbf9", "#fff0cd", "#9478cf", "#383363"),
    ("#a2dcca", "#ffffc0", "#5ca194", "#19514f"),
)


async def _fetch(session: aiohttp.ClientSession, value: str | None) -> bytes | None:
    if not value:
        return None
    try:
        url = URL(value)
        if (
            url.scheme != "https"
            or url.user is not None
            or url.port != 443
            or not _CDN.fullmatch(url.raw_host or "")
        ):
            return None
        async with session.get(url, allow_redirects=False) as response:
            if (
                response.status != 200
                or response.content_type
                not in {"image/jpeg", "image/png", "image/webp"}
                or (response.content_length or 0) > _LIMIT
            ):
                return None
            data = bytearray()
            async for chunk in response.content.iter_chunked(32_768):
                if len(data) + len(chunk) > _LIMIT:
                    return None
                data.extend(chunk)
            return bytes(data)
    except (aiohttp.ClientError, TimeoutError, ValueError, TypeError):
        return None


def _cover(data: bytes | None, index: int) -> Image.Image:
    if data:
        try:
            with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height <= 4_000_000:
                    image.draft("RGB", (224, 224))
                    return ImageOps.fit(image.convert("RGB"), (224, 224))
        except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
            pass
    sky, sun, mid, dark = _PALETTES[index]
    tile = Image.new("RGB", (224, 224), sky)
    art = ImageDraw.Draw(tile)
    x = (155, 70, 112, 164, 85)[index]
    art.ellipse((x - 45, 36, x + 45, 126), fill=sun)
    art.polygon([(0, 120), (66, 82), (160, 145), (224, 104), (224, 224), (0, 224)], mid)
    art.ellipse((-100, 151, 315, 325), dark)
    for y in range(166, 212, 12):
        w = (214 - y) // 2
        art.line((x - w, y, x + w, y), sky, 3)
    return tile


def _draw(songs, covers, title, page, pages, timeout) -> bytes:
    width, header, row = 1800, 322, 286
    bottom = header + row * len(songs)
    ink, mint, paper = "#123c3a", "#bdf7b2", "#f8f9f4"
    canvas = Image.new("RGB", (width, bottom + 210), paper)
    draw = ImageDraw.Draw(canvas)
    fonts = {
        size: ImageFont.truetype(str(_FONT), size) for size in (42, 48, 54, 64, 86)
    }

    def text(x, y, value, size, color, max_width=1500, bold=False):
        font = fonts[size]
        value = " ".join(str(value)[:256].split())
        if font.getlength(value) > max_width:
            lo, hi = 0, len(value)
            while lo + 1 < hi:
                n = (lo + hi) // 2
                if font.getlength(value[:n] + "…") <= max_width:
                    lo = n
                else:
                    hi = n
            value = value[:lo] + "…"
        draw.text(
            (x, y), value, color, font, anchor="lm", stroke_width=2 if bold else 0
        )

    draw.rectangle((0, 0, width, header), ink)
    for radius in range(370, 115, -23):
        draw.ellipse(
            (1512 - radius, 120 - radius, 1512 + radius, 120 + radius),
            outline="#326461",
            width=4,
        )
    draw.ellipse((1402, 10, 1622, 230), fill="#ffad83")
    draw.ellipse((1484, 92, 1540, 148), fill=ink)
    draw.rectangle((0, header, width, bottom), paper)
    for i, h in enumerate((19, 34, 24, 48, 26, 14)):
        x = 82 + i * 21
        draw.rounded_rectangle((x, 95 - h, x + 12, 95 + h), 6, mint)
    text(240, 94, "点歌台   /   选一首歌", 48, mint)
    text(76, 218, title.strip("【】 ") or "搜索结果", 86, paper, 1240, bold=True)
    mask = Image.new("L", (224, 224))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 223, 223), 30, 255)
    for i, (song, data) in enumerate(zip(songs, covers, strict=True)):
        y = header + i * row + row // 2
        if i:
            draw.line((80, y - row // 2, 1720, y - row // 2), "#dce5df", 3)
        text(78, y, f"{i + 1:02}", 54, "#397968", bold=True)
        canvas.paste(_cover(data, i), (205, y - 112), mask)
        text(479, y - 52, song.name or "未命名歌曲", 64, ink, 1000, bold=True)
        info = song.artists or "未知歌手"
        if song.album:
            info += f"  ·  {song.album}"
        text(479, y + 53, info, 48, "#526e6a", 1010)
        seconds = (song.duration or 0) // 1000
        duration = f"{seconds // 60:02}:{seconds % 60:02}" if seconds > 0 else "--:--"
        text(1544, y, duration, 48, "#397968", 195)
    draw.rectangle((0, bottom, width, canvas.height), "#e3f1df")
    prompt = f"{timeout} 秒内回复本页序号 · 1 语音 / 1 文件 / 1 文本"
    text(78, bottom + 66, prompt, 48, ink, 1310, bold=True)
    actions = "上页  /  下页  /  " if pages > 1 else ""
    text(78, bottom + 149, actions + "重搜  /  取消点歌", 42, "#35665d")
    draw.rounded_rectangle((1430, bottom + 50, 1720, bottom + 158), 54, ink)
    draw.text((1575, bottom + 104), f"{page} / {pages}", mint, fonts[54], anchor="mm")
    output = BytesIO()
    canvas.resize((width // 2, canvas.height // 2), Image.Resampling.LANCZOS).save(
        output, "PNG"
    )
    return output.getvalue()


async def render_card(songs, title: str, page: int, pages: int, timeout: int) -> bytes:
    """Render up to five page-local selections; missing art never blocks selection."""
    songs = songs[:5]
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=2),
        auto_decompress=False,
        cookie_jar=aiohttp.DummyCookieJar(),
    ) as session:
        covers = await asyncio.gather(
            *(_fetch(session, song.cover_url) for song in songs)
        )
    return await asyncio.to_thread(_draw, songs, covers, title, page, pages, timeout)
