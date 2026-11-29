#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export PATH="$HOME/.npm-global/bin:/opt/miniconda3/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export TZ="Asia/Shanghai"
TODAY="$(date +%F)"
OUTPUT_DIR="$ROOT/articles/$TODAY"
mkdir -p "$OUTPUT_DIR" "$ROOT/logs"

if [[ -f "$OUTPUT_DIR/article.md" ]] && python3 "$ROOT/validate_article.py" "$OUTPUT_DIR" > /dev/null 2>&1; then
    echo "$TODAY 的文章已经生成并通过验收：$OUTPUT_DIR"
    python3 "$ROOT/wechat_draft.py" "$OUTPUT_DIR"
    exit 0
fi

for attempt in 1 2 3; do
    if python3 "$ROOT/fetch_hot.py" "$OUTPUT_DIR/hotsearch.json"; then
        break
    fi
    if [[ "$attempt" == "3" ]]; then
        echo "三次抓取热搜均失败，本次不生成文章。" >&2
        exit 1
    fi
    sleep 10
done

PROMPT="$(<"$ROOT/daily_prompt.md")"
PROMPT="${PROMPT//\{\{DATE\}\}/$TODAY}"
PROMPT="${PROMPT//\{\{OUTPUT_DIR\}\}/$OUTPUT_DIR}"
PROMPT="${PROMPT//\{\{ROOT\}\}/$ROOT}"

echo "$(date '+%F %T %z') 开始生成 $TODAY 的文章"
if ! kimi -p "$PROMPT" > "$OUTPUT_DIR/run.log" 2>&1; then
    echo "Kimi 执行失败，详见 $OUTPUT_DIR/run.log" >&2
    exit 1
fi

python3 "$ROOT/validate_article.py" "$OUTPUT_DIR" | tee "$OUTPUT_DIR/validation.log"
echo "$(date '+%F %T %z') 完成：$OUTPUT_DIR/article.md"
python3 "$ROOT/wechat_draft.py" "$OUTPUT_DIR"
