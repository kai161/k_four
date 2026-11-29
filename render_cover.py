#!/usr/bin/env python3
import argparse
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def crop_png_top(source, target, crop_width, crop_height):
    data = source.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Chrome 输出不是有效 PNG")
    position = 8
    compressed = bytearray()
    header = None
    while position < len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        payload = data[position + 8:position + 8 + length]
        position += length + 12
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", payload)
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            break
    if not header:
        raise ValueError("PNG 缺少 IHDR")
    width, height, depth, color, compression, filtering, interlace = header
    if depth != 8 or color not in (2, 6) or compression or filtering or interlace:
        raise ValueError("暂不支持该 PNG 编码格式")
    if crop_width > width or crop_height > height:
        raise ValueError("原始 PNG 尺寸小于裁切尺寸")
    channels = 3 if color == 2 else 4
    stride = width * channels
    decoded = zlib.decompress(bytes(compressed))
    rows = bytearray(stride * height)
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        filter_type = decoded[start]
        scanline = decoded[start + 1:start + 1 + stride]
        row = bytearray(stride)
        for x, value in enumerate(scanline):
            left = row[x - channels] if x >= channels else 0
            up = previous[x]
            upper_left = previous[x - channels] if x >= channels else 0
            if filter_type == 0:
                predictor = 0
            elif filter_type == 1:
                predictor = left
            elif filter_type == 2:
                predictor = up
            elif filter_type == 3:
                predictor = (left + up) // 2
            elif filter_type == 4:
                predictor = paeth(left, up, upper_left)
            else:
                raise ValueError(f"未知 PNG 过滤器：{filter_type}")
            row[x] = (value + predictor) & 255
        rows[y * stride:(y + 1) * stride] = row
        previous = row
    cropped = bytearray()
    for y in range(crop_height):
        cropped.append(0)
        cropped.extend(rows[y * stride:y * stride + crop_width * channels])

    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)

    ihdr = struct.pack(">IIBBBBB", crop_width, crop_height, depth, color, 0, 0, 0)
    target.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(cropped), 9))
        + chunk(b"IEND", b"")
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("svg", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    svg = args.svg.resolve()
    output = args.output.resolve()

    try:
        ET.parse(svg)
        if not CHROME.is_file():
            raise ValueError(f"找不到 Chrome：{CHROME}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)
        raw_output = output.with_name(".cover-uncropped.png")
        raw_output.unlink(missing_ok=True)
        profile = Path(tempfile.mkdtemp(prefix=".chrome-cover-", dir=output.parent))
        command = [
            str(CHROME),
            "--headless",
            "--disable-gpu",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-extensions",
            "--disable-sync",
            "--hide-scrollbars",
            "--no-first-run",
            "--force-device-scale-factor=1",
            f"--user-data-dir={profile}",
            "--window-size=1200,762",
            f"--screenshot={raw_output}",
            svg.as_uri(),
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGTERM)
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                stdout, stderr = process.communicate()
        if not raw_output.is_file():
            raise ValueError(f"Chrome 未生成 PNG：{stderr.strip() or stdout.strip()}")
        crop_png_top(raw_output, output, 1200, 675)
        data = output.read_bytes()
        if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("Chrome 输出不是有效 PNG")
        width, height = struct.unpack(">II", data[16:24])
        if (width, height) != (1200, 675):
            raise ValueError(f"PNG 尺寸错误：{width}x{height}，应为 1200x675")
        print(f"已生成 {output}（{width}x{height}）" + ("；已结束未自行退出的 Chrome" if timed_out else ""))
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"配图渲染失败：{error}", file=sys.stderr)
        sys.exit(1)
    finally:
        if "raw_output" in locals():
            raw_output.unlink(missing_ok=True)
        if "profile" in locals():
            shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
