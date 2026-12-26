"""나눔 사진 저장: JPEG·PNG 만 받고, 저장 전에 메타데이터(촬영 위치 GPS·기기 정보·시각)를 지운다.

폰 사진의 EXIF 에는 찍은 곳의 좌표가 들어 있어, 그대로 공개하면 집 위치가 드러난다.
이미지 라이브러리 없이 파일 구조만 다룬다(그림 데이터는 그대로 둔다):
- JPEG: APP1~APP15(EXIF·XMP 등)·COM 세그먼트를 빼고 나머지(APP0 JFIF, 양자화표, 그림 데이터)는 그대로
- PNG: 필수·표시용 청크만 남기고 eXIf·tEXt·iTXt·zTXt·tIME 등은 뺀다
"""

from __future__ import annotations

import secrets
import struct
from pathlib import Path

from app.core.config import get_settings

MAX_PHOTO_BYTES = 5 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"pHYs", b"bKGD"}
NAME_PATTERN = r"^[0-9a-f]{32}\.(jpg|png)$"


class PhotoError(ValueError):
    pass


def photo_dir() -> Path:
    configured = get_settings().share_photo_dir
    path = Path(configured) if configured else Path(__file__).resolve().parents[2] / "data" / "share_photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def strip_jpeg(data: bytes) -> bytes:
    if not data.startswith(b"\xff\xd8"):
        raise PhotoError("JPEG 파일이 아니에요.")
    out = bytearray(b"\xff\xd8")
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            raise PhotoError("사진 파일이 손상됐어요.")
        marker = data[i + 1] if i + 1 < len(data) else None
        if marker is None:
            raise PhotoError("사진 파일이 손상됐어요.")
        if marker == 0xFF:  # 채움 바이트
            i += 1
            continue
        if marker == 0xDA:  # 그림 데이터 시작: 끝까지 그대로
            out += data[i:]
            return bytes(out)
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            out += data[i:i + 2]
            i += 2
            continue
        if i + 4 > len(data):
            raise PhotoError("사진 파일이 손상됐어요.")
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        end = i + 2 + length
        if length < 2 or end > len(data):
            raise PhotoError("사진 파일이 손상됐어요.")
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):  # APP1~15·주석은 버림
            out += data[i:end]
        i = end
    raise PhotoError("사진 파일이 손상됐어요.")


def strip_png(data: bytes) -> bytes:
    if not data.startswith(PNG_SIGNATURE):
        raise PhotoError("PNG 파일이 아니에요.")
    out = bytearray(PNG_SIGNATURE)
    i = len(PNG_SIGNATURE)
    while i + 8 <= len(data):
        length = struct.unpack(">I", data[i:i + 4])[0]
        kind = data[i + 4:i + 8]
        end = i + 12 + length
        if end > len(data):
            raise PhotoError("사진 파일이 손상됐어요.")
        if kind in PNG_KEEP:
            out += data[i:end]
        i = end
        if kind == b"IEND":
            return bytes(out)
    raise PhotoError("사진 파일이 손상됐어요.")


def clean_photo(data: bytes) -> tuple[bytes, str]:
    """(메타데이터를 지운 바이트, 확장자). 지원하지 않는 형식이면 PhotoError."""
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoError("사진이 너무 커요 (최대 5MB).")
    if data.startswith(b"\xff\xd8"):
        return strip_jpeg(data), "jpg"
    if data.startswith(PNG_SIGNATURE):
        return strip_png(data), "png"
    raise PhotoError("JPG·PNG 사진만 올릴 수 있어요.")


def save_photo(data: bytes) -> str:
    cleaned, ext = clean_photo(data)
    name = f"{secrets.token_hex(16)}.{ext}"
    (photo_dir() / name).write_bytes(cleaned)
    return name


def delete_photo(name: str | None) -> None:
    if name:
        (photo_dir() / name).unlink(missing_ok=True)
