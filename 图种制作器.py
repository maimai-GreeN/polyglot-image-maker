#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图种制作器 —— 把任意文件藏进图片尾部，再从图片里完整取回。

原理：主流图片格式都有明确的结束标记，解码器读到结束标记就停止工作，
其后追加的字节不影响图片显示。本工具在图片末尾依次追加
[载荷数据][元信息][固定长度尾部索引]，提取时从文件末尾反查即可。

仅依赖 Python 标准库。用法见 README.md，或直接运行 `python 图种制作器.py -h`。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import struct
import sys
from pathlib import Path

__version__ = "1.0.0"

MAGIC = b"TUZHONG\x01"   # 8 字节标识
TAIL_SIZE = 12           # 文件末尾固定 12 字节：4 字节元信息长度 + 8 字节标识

# 支持的图片签名：返回 (默认扩展名, 显示名)
_SIGNATURES = (
    (b"\xff\xd8\xff", "jpg", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "png", "PNG"),
    (b"GIF87a", "gif", "GIF"),
    (b"GIF89a", "gif", "GIF"),
    (b"BM", "bmp", "BMP"),
)


class TuZhongError(Exception):
    """面向用户的友好错误。"""


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def detect_image(data: bytes) -> tuple[str, str] | None:
    """识别图片类型；不认识则返回 None。"""
    for sig, ext, label in _SIGNATURES:
        if data.startswith(sig):
            return ext, label
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "WebP"
    return None


def safe_name(name: str) -> str:
    """把载荷名清洗成不含路径、不含非法字符的安全文件名。"""
    name = os.path.basename(name.replace("\\", "/")).strip()
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name)
    name = name.strip(". ")
    return name or "载荷.bin"


def _unique_path(path: Path) -> Path:
    """避免覆盖已有文件：name.ext -> name (1).ext -> name (2).ext ..."""
    if not path.exists():
        return path
    for i in range(1, 10000):
        candidate = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise TuZhongError("同名文件太多，请手动指定输出路径")


def _build_footer(name: str, payload: bytes) -> bytes:
    nb = name.encode("utf-8")
    if len(nb) > 65535:
        raise TuZhongError("载荷文件名过长")
    body = (
        struct.pack(">H", len(nb))
        + nb
        + struct.pack(">Q", len(payload))
        + hashlib.sha256(payload).digest()
    )
    return MAGIC + body


# --------------------------------------------------------------------------- #
# 核心 API
# --------------------------------------------------------------------------- #
def make(image: str | Path, payload: str | Path, output: str | Path | None = None) -> dict:
    """把载荷附加到图片尾部，生成图种。返回本次制作的信息字典。"""
    image, payload = Path(image), Path(payload)
    if not image.is_file():
        raise TuZhongError(f"图片不存在：{image}")
    if not payload.is_file():
        raise TuZhongError(f"载荷文件不存在：{payload}")

    img_data = image.read_bytes()
    fmt = detect_image(img_data)
    if fmt is None:
        raise TuZhongError("这不是受支持的图片格式（支持 JPG / PNG / GIF / WebP / BMP）")
    ext, label = fmt

    payload_data = payload.read_bytes()
    if not payload_data:
        raise TuZhongError("载荷文件是空的，没什么可藏的")

    name = safe_name(payload.name)
    footer = _build_footer(name, payload_data)
    tail = struct.pack(">I", len(footer)) + MAGIC

    if output is None:
        out = _unique_path(image.with_name(f"{image.stem}_图种{image.suffix or '.' + ext}"))
    else:
        out = Path(output)
        if out.is_dir() or (not out.exists() and not out.suffix):
            # -o 指向目录（含尚不存在、无扩展名的目录名）
            out = _unique_path(out / f"{image.stem}_图种{image.suffix or '.' + ext}")
        elif out.exists():
            raise TuZhongError(f"输出文件已存在，拒绝覆盖：{out}")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(img_data + payload_data + footer + tail)

    return {
        "output": str(out),
        "format": label,
        "image_size": len(img_data),
        "payload_name": name,
        "payload_size": len(payload_data),
        "sha256": hashlib.sha256(payload_data).hexdigest(),
        "total_size": out.stat().st_size,
    }


def inspect(path: str | Path) -> dict:
    """读取图种元信息；不是图种则抛出 TuZhongError。"""
    p = Path(path)
    if not p.is_file():
        raise TuZhongError(f"文件不存在：{p}")
    data = p.read_bytes()
    if len(data) < TAIL_SIZE:
        raise TuZhongError("文件太短，不是图种")

    tail = data[-TAIL_SIZE:]
    if tail[4:] != MAGIC:
        raise TuZhongError("未检测到图种标记：这可能只是一张普通图片")
    footer_len = struct.unpack(">I", tail[:4])[0]
    if footer_len < len(MAGIC) + 2 + 8 + 32:
        raise TuZhongError("图种元信息损坏")

    start = len(data) - TAIL_SIZE - footer_len
    if start < 0:
        raise TuZhongError("图种元信息损坏")
    footer = data[start:-TAIL_SIZE]
    if not footer.startswith(MAGIC):
        raise TuZhongError("图种标识校验失败，文件可能被修改或截断")

    body = footer[len(MAGIC):]
    off = 0
    (name_len,) = struct.unpack(">H", body[off:off + 2]); off += 2
    name = body[off:off + name_len].decode("utf-8", errors="replace"); off += name_len
    (size,) = struct.unpack(">Q", body[off:off + 8]); off += 8
    sha = body[off:off + 32]; off += 32

    payload_start = start - size
    if payload_start < 0:
        raise TuZhongError("载荷长度超出文件范围，图种已损坏")

    img_data = data[:payload_start]
    fmt = detect_image(img_data)
    if fmt is None:
        raise TuZhongError("图片部分格式异常，图种已损坏")

    return {
        "path": str(p),
        "format": fmt[1],
        "image_size": payload_start,
        "payload_start": payload_start,
        "payload_name": safe_name(name),
        "payload_size": size,
        "sha256": sha.hex(),
        "total_size": len(data),
    }


def extract(path: str | Path, output: str | Path | None = None) -> dict:
    """从图种中取出载荷，并做 SHA-256 完整性校验。"""
    info = inspect(path)
    p = Path(path)
    data = p.read_bytes()
    payload = data[info["payload_start"]:info["payload_start"] + info["payload_size"]]
    if len(payload) != info["payload_size"]:
        raise TuZhongError("载荷不完整，图种可能被截断")

    digest = hashlib.sha256(payload).hexdigest()
    if digest != info["sha256"]:
        raise TuZhongError("SHA-256 校验失败，提取出的文件与制作时不一致")

    if output is None:
        out = _unique_path(p.parent / info["payload_name"])
    else:
        out = Path(output)
        if out.is_dir() or (not out.exists() and not out.suffix):
            # -o 指向目录（含尚不存在、无扩展名的目录名），保留载荷原文件名
            out = _unique_path(out / info["payload_name"])
        elif out.exists():
            raise TuZhongError(f"输出文件已存在，拒绝覆盖：{out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(payload)

    info["output"] = str(out)
    return info


# --------------------------------------------------------------------------- #
# 命令行
# --------------------------------------------------------------------------- #
def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n} B"


def _cmd_make(args):
    info = make(args.image, args.payload, args.output)
    print(f"✓ 已生成图种：{info['output']}")
    print(f"  图片：{info['format']}，{_human(info['image_size'])}")
    print(f"  载荷：{info['payload_name']}，{_human(info['payload_size'])}")
    print(f"  合计：{_human(info['total_size'])}  SHA-256：{info['sha256'][:16]}…")


def _cmd_info(args):
    info = inspect(args.file)
    print(f"图种信息：{info['path']}")
    print(f"  图片格式：{info['format']}（{_human(info['image_size'])}）")
    print(f"  隐藏载荷：{info['payload_name']}（{_human(info['payload_size'])}）")
    print(f"  SHA-256 ：{info['sha256']}")
    print(f"  文件大小：{_human(info['total_size'])}")


def _cmd_extract(args):
    info = extract(args.file, args.output)
    print(f"✓ 提取成功：{info['output']}")
    print(f"  {_human(info['payload_size'])}，SHA-256 校验通过：{info['sha256'][:16]}…")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="图种制作器",
        description="把任意文件附加到图片尾部做成「图种」，或从图种里把它取回来。",
    )
    parser.add_argument("--version", action="version", version=f"图种制作器 {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_make = sub.add_parser("制作", aliases=["make"], help="图片 + 载荷 → 图种")
    p_make.add_argument("image", help="载体图片（JPG/PNG/GIF/WebP/BMP）")
    p_make.add_argument("payload", help="要藏进去的文件")
    p_make.add_argument("-o", "--output", help="输出文件；若为目录（含无扩展名的新目录）则写入其中，默认「原名_图种.扩展名」")
    p_make.set_defaults(func=_cmd_make)

    p_info = sub.add_parser("查看", aliases=["info"], help="查看图种里藏了什么")
    p_info.add_argument("file", help="图种文件")
    p_info.set_defaults(func=_cmd_info)

    p_ext = sub.add_parser("提取", aliases=["extract"], help="从图种中取出载荷")
    p_ext.add_argument("file", help="图种文件")
    p_ext.add_argument("-o", "--output", help="输出文件；若为目录（含无扩展名的新目录）则保留载荷原名写入其中，默认存到图种所在目录")
    p_ext.set_defaults(func=_cmd_extract)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except TuZhongError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"✗ 文件读写失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
