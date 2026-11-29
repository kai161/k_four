#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
OUTPUT_DIR="$1"
RANK="$2"
DATE="2026-11-28"
mkdir -p "$OUTPUT_DIR"
cp "$ROOT/articles/$DATE/batch-hotsearch.json" "$OUTPUT_DIR/hotsearch.json"
TOPIC="$(python3 - "$OUTPUT_DIR/hotsearch.json" "$RANK" <<'PY'
import json, sys
with open(sys.argv[1], encoding='utf-8') as stream:
    topics = json.load(stream)['topics']
rank = int(sys.argv[2])
print(next(item['title'] for item in topics if item['rank'] == rank))
PY
)"
PROMPT="$(<"$ROOT/daily_prompt.md")"
PROMPT="${PROMPT//\{\{DATE\}\}/$DATE}"
PROMPT="${PROMPT//\{\{OUTPUT_DIR\}\}/$OUTPUT_DIR}"
PROMPT="${PROMPT//\{\{ROOT\}\}/$ROOT}"
PROMPT+=$'\n\n本次是五篇专题中的一篇，必须选择榜单中 rank 为 '"$RANK"' 的热搜：「'"$TOPIC"'」。不要改用其他话题，也不要复述或模仿同目录上一级的橘子滞销文章。封面必须采用新版杂志式大标题和强视觉焦点。'
kimi -p "$PROMPT" > "$OUTPUT_DIR/run.log" 2>&1
python3 "$ROOT/validate_article.py" "$OUTPUT_DIR" | tee "$OUTPUT_DIR/validation.log"
