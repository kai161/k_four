#!/usr/bin/env python3
import argparse
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ENDPOINTS = (
    "https://top.baidu.com/api/board?platform=wise&tab=realtime",
    "https://top.baidu.com/api/board?platform=pc&tab=realtime",
)


def find_topics(value, topics):
    if isinstance(value, dict):
        word = value.get("word")
        rank = value.get("index")
        url = value.get("url")
        if isinstance(word, str) and isinstance(rank, int) and isinstance(url, str):
            topics[rank] = {"rank": rank, "title": word.strip(), "url": url}
        for child in value.values():
            find_topics(child, topics)
    elif isinstance(value, list):
        for child in value:
            find_topics(child, topics)


def fetch(endpoint):
    request = urllib.request.Request(
        endpoint,
        headers={"User-Agent": "Mozilla/5.0 (compatible; HotsearchFinanceDaily/1.0)"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.load(response)
    if not payload.get("success"):
        raise ValueError("热搜接口返回失败")
    topics = {}
    find_topics(payload.get("data", {}).get("cards", []), topics)
    result = [topics[rank] for rank in sorted(topics)]
    if len(result) < 5:
        raise ValueError("热搜接口返回的有效话题不足")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    errors = []
    for endpoint in ENDPOINTS:
        try:
            topics = fetch(endpoint)
            result = {
                "platform": "百度热搜",
                "source_url": endpoint,
                "fetched_at": datetime.now().astimezone().isoformat(),
                "topics": topics,
            }
            args.output.parent.mkdir(parents=True, exist_ok=True)
            temporary = args.output.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(args.output)
            print(f"已保存 {len(topics)} 条热搜：{args.output}")
            return
        except Exception as error:
            errors.append(f"{endpoint}: {error}")
    print("\n".join(errors), file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
