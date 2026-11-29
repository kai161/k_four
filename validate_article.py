#!/usr/bin/env python3
import argparse
import json
import re
import struct
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


def fail(message):
    raise ValueError(message)


def validate_png(path):
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        fail(f"配图不是有效 PNG：{path.name}")
    width, height = struct.unpack(">II", data[16:24])
    if width < 600 or height < 300:
        fail(f"配图尺寸过小：{width}x{height}")
    if width * 9 != height * 16:
        fail(f"配图应为 16:9 横版，实际为 {width}x{height}")
    return width, height


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    article_path = directory / "article.md"
    metadata_path = directory / "metadata.json"
    hot_path = directory / "hotsearch.json"

    try:
        text = article_path.read_text(encoding="utf-8")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        hotsearch = json.loads(hot_path.read_text(encoding="utf-8"))
        if not re.search(r"(?m)^#\s+\S", text):
            fail("正文缺少一级标题")
        chinese_count = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", text))
        if not 800 <= chinese_count <= 1300:
            fail(f"正文汉字数为 {chinese_count}，应在 800～1300 之间")

        image_links = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
        if not image_links:
            fail("正文没有 Markdown 配图")
        images = []
        for link in image_links:
            target = link.strip().split()[0].strip("<>")
            if urlsplit(target).scheme or target.startswith("//"):
                fail(f"配图必须是本地文件：{target}")
            path = (directory / unquote(target)).resolve()
            if directory not in path.parents or not path.is_file():
                fail(f"配图不存在或超出文章目录：{target}")
            if path.suffix.lower() != ".png":
                fail(f"配图必须使用 PNG：{target}")
            images.append((path.name,) + validate_png(path))

        sources = metadata.get("sources")
        if not isinstance(sources, list) or len(sources) < 2:
            fail("metadata.json 至少需要两个信息来源")
        hosts = set()
        for source in sources:
            url = source.get("url", "") if isinstance(source, dict) else ""
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                fail(f"无效来源 URL：{url}")
            hosts.add(parsed.netloc)
            if url not in text:
                fail(f"正文未列出信息来源：{url}")
        if len(hosts) < 2:
            fail("信息来源至少需要两个不同网站")
        if not re.search(r"(?m)^##\s*(信息来源|参考资料|来源)\s*$", text):
            fail("正文缺少“信息来源”章节")

        topic = metadata.get("hot_search_title")
        rank = metadata.get("hot_search_rank")
        matching = [item for item in hotsearch["topics"] if item.get("title") == topic]
        if not matching or matching[0].get("rank") != rank:
            fail("metadata.json 中的选题与当天热搜榜单不匹配")
        expected_date = directory.name if re.fullmatch(r"\d{4}-\d{2}-\d{2}", directory.name) else directory.parent.name
        if metadata.get("date") != expected_date:
            fail("metadata.json 日期与文章目录不一致")
        if not metadata.get("title") or not metadata.get("finance_concept"):
            fail("metadata.json 缺少文章标题或财经概念")

        print(
            f"验证通过：{chinese_count} 个汉字；"
            f"配图 {', '.join(f'{name} {width}x{height}' for name, width, height in images)}；"
            f"{len(hosts)} 个不同来源网站"
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"验收失败：{error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
