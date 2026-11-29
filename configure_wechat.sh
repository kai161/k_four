#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SERVICE="com.kai.hotsearch-finance-daily.wechat"

read -r -p "公众号 AppID: " APPID
read -r -s -p "公众号 AppSecret（输入时不显示）: " SECRET
echo
if [[ -z "$APPID" || -z "$SECRET" ]]; then
    echo "AppID 和 AppSecret 不能为空。" >&2
    exit 1
fi

security add-generic-password -U -s "$SERVICE" -a "appid" -w "$APPID" > /dev/null
security add-generic-password -U -s "$SERVICE" -a "appsecret" -w "$SECRET" > /dev/null
unset APPID SECRET
echo "凭据已保存到 macOS 钥匙串。正在验证 access_token..."
python3 "$ROOT/wechat_draft.py" --check
