#!/usr/bin/env python3
import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
import requests

API_ROOT = "https://api.weixin.qq.com"
KEYCHAIN_SERVICE = "com.kai.hotsearch-finance-daily.wechat"
TOKEN_ERRORS = {40001, 40014, 42001}
ROOT = Path(__file__).resolve().parent
TOKEN_CACHE = ROOT / ".cache" / "wechat_token.json"


class WeChatError(Exception):
    pass


def response_json(response):
    try:
        result = json.loads(response.content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise WeChatError(f"微信接口返回了非 UTF-8 JSON 内容（HTTP {response.status_code}）")
    if response.status_code != 200:
        raise WeChatError(f"微信接口请求失败（HTTP {response.status_code}）")
    return result


def check_error(result):
    code = result.get("errcode", 0)
    if not code:
        return
    message = result.get("errmsg", "未知错误")
    hints = {
        40013: "请检查 AppID。",
        40125: "请检查 AppSecret，必要时在公众号后台重置后重新配置。",
        40164: "请在公众号后台的 IP 白名单中加入本机当前公网 IP。",
        45003: "请检查并缩短文章标题。",
        45004: "请缩短摘要；中文摘要建议控制在 40 个汉字以内。",
        48001: "当前公众号没有该接口权限，请检查账号类型和接口权限。",
        89503: "此次调用需要公众号管理员确认。",
    }
    raise WeChatError(f"微信接口错误 {code}：{message}。{hints.get(code, '')}")


def keychain_value(account):
    result = subprocess.run(
        ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise WeChatError("尚未配置公众号凭据，请先运行 ./configure_wechat.sh")
    value = result.stdout.strip()
    if not value:
        raise WeChatError(f"钥匙串中的 {account} 为空，请重新运行 ./configure_wechat.sh")
    return value


class WeChatClient:
    def __init__(self):
        self._token = None

    def token(self, refresh=False):
        if self._token and not refresh:
            return self._token
        if not refresh and TOKEN_CACHE.is_file():
            try:
                cached = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
                if cached.get("expires_at", 0) > time.time() + 180:
                    self._token = cached["access_token"]
                    return self._token
            except (OSError, KeyError, ValueError):
                pass
        payload = {
            "grant_type": "client_credential",
            "appid": keychain_value("appid"),
            "secret": keychain_value("appsecret"),
            "force_refresh": False,
        }
        try:
            response = requests.post(
                f"{API_ROOT}/cgi-bin/stable_token",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=30,
            )
        except requests.RequestException as error:
            raise WeChatError(f"获取微信 access_token 失败：{error}")
        result = response_json(response)
        check_error(result)
        if not result.get("access_token"):
            raise WeChatError("微信未返回 access_token")
        self._token = result["access_token"]
        TOKEN_CACHE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = TOKEN_CACHE.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({
                "access_token": self._token,
                "expires_at": time.time() + result.get("expires_in", 7200),
            }),
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        temporary.replace(TOKEN_CACHE)
        return self._token

    def post(self, path, payload=None, files=None, retry=True):
        data = None
        headers = None
        if files is None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json; charset=utf-8"}
        try:
            response = requests.post(
                f"{API_ROOT}{path}",
                params={"access_token": self.token()},
                data=data,
                files=files,
                headers=headers,
                timeout=60,
            )
        except requests.RequestException as error:
            raise WeChatError(f"调用微信接口发生网络错误：{type(error).__name__}")
        result = response_json(response)
        if result.get("errcode") in TOKEN_ERRORS and retry:
            TOKEN_CACHE.unlink(missing_ok=True)
            self._token = None
            self.token(refresh=True)
            if files:
                for _, file_info in files.items():
                    file_info[1].seek(0)
            return self.post(path, payload=payload, files=files, retry=False)
        check_error(result)
        return result

    def upload_cover(self, path):
        with path.open("rb") as stream:
            result = self.post(
                "/cgi-bin/material/add_material",
                files={"media": (path.name, stream, "image/png")},
            )
        if not result.get("media_id"):
            raise WeChatError("封面上传成功但未返回 media_id")
        return result["media_id"]

    def upload_content_image(self, path):
        with path.open("rb") as stream:
            result = self.post(
                "/cgi-bin/media/uploadimg",
                files={"media": (path.name, stream, "image/png")},
            )
        if not result.get("url"):
            raise WeChatError("正文图片上传成功但未返回 URL")
        return result["url"]


def inline_text(text):
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r"\1（\2）", escaped)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)


def image_paths(text, directory):
    paths = []
    for target in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
        target = target.strip().split()[0].strip("<>")
        path = (directory / target).resolve()
        if directory not in path.parents or not path.is_file():
            raise WeChatError(f"正文配图不存在：{target}")
        if path.stat().st_size >= 1024 * 1024:
            raise WeChatError(f"正文配图超过微信 1MB 限制：{path.name}")
        paths.append((target, path))
    if not paths:
        raise WeChatError("文章没有可上传的配图")
    return paths


def markdown_to_wechat(text, directory, image_urls=None):
    image_urls = image_urls or {}
    blocks = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("- "):
            line = "• " + line[2:]
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            blocks.append(
                '<h2 style="margin:28px 0 14px;font-size:19px;line-height:1.5;color:#18372a;">'
                + inline_text(line[3:])
                + "</h2>"
            )
            continue
        image = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", line)
        if image:
            target = image.group(2).strip().split()[0].strip("<>")
            url = image_urls.get(target, target)
            blocks.append(
                f'<p style="margin:18px 0;text-align:center;"><img src="{html.escape(url, quote=True)}" '
                f'alt="{html.escape(image.group(1), quote=True)}" style="display:block;width:100%;height:auto;margin:0 auto;"/></p>'
            )
            continue
        item = re.match(r"^\d+\.\s+(.*)", line)
        if item:
            blocks.append(
                '<p style="margin:14px 0 4px;color:#555;font-size:14px;line-height:1.7;">'
                + inline_text(line)
                + "</p>"
            )
            continue
        if re.fullmatch(r"https?://\S+", line):
            blocks.append(
                f'<p style="margin:4px 0 14px;color:#777;font-size:12px;line-height:1.6;word-break:break-all;">{html.escape(line)}</p>'
            )
        else:
            blocks.append(
                f'<p style="margin:0 0 18px;color:#333;font-size:16px;line-height:1.85;letter-spacing:0.02em;">{inline_text(line)}</p>'
            )
    content = "\n".join(blocks)
    if len(content) >= 20000 or len(content.encode("utf-8")) >= 1024 * 1024:
        raise WeChatError("转换后的正文超过微信接口限制")
    return content


def load_article(directory):
    text = (directory / "article.md").read_text(encoding="utf-8")
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    title = metadata["title"].strip()
    digest = metadata.get("summary", "").strip()
    if len(title) > 32:
        raise WeChatError(f"文章标题为 {len(title)} 字，超过微信 32 字限制")
    if len(digest.encode("utf-8")) > 120:
        raise WeChatError(f"摘要为 {len(digest.encode('utf-8'))} 字节，超过微信 120 字节限制")
    return text, metadata, title, digest


def create_draft(directory):
    record_path = directory / "wechat_draft.json"
    if record_path.is_file():
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("media_id"):
            print(f"公众号草稿已存在，不重复添加：{record['media_id']}")
            return
    text, metadata, title, digest = load_article(directory)
    paths = image_paths(text, directory)
    cover = directory / "cover.png"
    if not cover.is_file():
        raise WeChatError("缺少封面 cover.png")
    client = WeChatClient()
    print("正在上传封面……")
    thumb_media_id = client.upload_cover(cover)
    print("正在上传正文图片……")
    image_urls = {target: client.upload_content_image(path) for target, path in paths}
    content = markdown_to_wechat(text, directory, image_urls)
    print("正在新建公众号草稿……")
    payload = {
        "articles": [{
            "article_type": "news",
            "title": title,
            "digest": digest,
            "content": content,
            "thumb_media_id": thumb_media_id,
            "need_open_comment": 0,
            "only_fans_can_comment": 0,
        }]
    }
    result = client.post("/cgi-bin/draft/add", payload=payload)
    if not result.get("media_id"):
        raise WeChatError("新建草稿成功但未返回 media_id")
    (directory / "wechat_content.html").write_text(content, encoding="utf-8")
    record_path.write_text(
        json.dumps({
            "media_id": result["media_id"],
            "title": title,
            "created_at": datetime.now().astimezone().isoformat(),
            "article": directory.name,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已写入公众号草稿箱：{title}；草稿 ID：{result['media_id']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.check:
            client = WeChatClient()
            client.token()
            print("公众号凭据验证通过，IP 白名单和 access_token 获取正常。")
            return
        if not args.directory:
            parser.error("请提供文章目录，或使用 --check")
        directory = args.directory.resolve()
        if args.render_only:
            text, _, title, _ = load_article(directory)
            image_paths(text, directory)
            content = markdown_to_wechat(text, directory)
            output = directory / "wechat_content.html"
            output.write_text(content, encoding="utf-8")
            print(f"本地微信 HTML 验收通过：{title}；{len(content)} 个字符；{output}")
            return
        create_draft(directory)
    except (OSError, KeyError, ValueError, WeChatError, json.JSONDecodeError) as error:
        print(f"公众号草稿处理失败：{error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
