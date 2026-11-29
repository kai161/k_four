# 热搜财经文章生成器

每天从百度热搜中选择一个适合财经解读的话题，核查公开来源，生成约 1000 字的公众号文章和一张原创横版封面，并写入微信公众号草稿箱。

默认每天只生成一篇，**只保存草稿，不会自动群发或发布**。

## 工作环境

目前项目按 macOS 环境实现，需要：

- Python 3，以及 `requests` 包；
- 已安装并完成登录的 Kimi Code CLI，支持 `kimi -p` 非交互执行；
- Google Chrome，用于把 SVG 封面渲染成 PNG；
- 一个公众号的 AppID 和 AppSecret；
- 公众号后台已配置调用接口所需的本机公网 IP 白名单。

检查或安装依赖：

```bash
python3 -c "import requests"
python3 -m pip install requests  # 尚未安装 requests 时执行
kimi --version
kimi login                       # 尚未登录 Kimi 时执行
```

Chrome 默认位置为：

```text
/Applications/Google Chrome.app/Contents/MacOS/Google Chrome
```

如果安装位置不同，请修改 `render_cover.py` 中的 `CHROME` 路径。

## 1. 获取代码

```bash
git clone https://github.com/kai161/k_four.git
cd k_four
```

也可以直接在已有项目目录中运行。后文涉及定时任务的配置文件，默认项目路径为 `/Users/kai/kimi`；使用其他路径时需要修改 plist 中的绝对路径。

## 2. 配置公众号

在项目目录运行：

```bash
./configure_wechat.sh
```

按提示输入公众号 AppID 和 AppSecret。脚本会：

1. 把凭据保存到 macOS 钥匙串，不写入代码或配置文件；
2. 调用微信稳定版 access_token 接口；
3. 验证凭据和 IP 白名单是否可用。

如果返回 `40164`，请把错误中显示的本机当前公网 IP 添加到该公众号后台的 IP 白名单。家庭宽带的公网 IP 可能变化，变化后需要更新白名单。

## 3. 手动生成并写入草稿

```bash
./run_daily.sh
```

脚本会依次：

1. 抓取百度热搜并保存当天榜单；
2. 通过 Kimi 选择话题、检索和核查资料；
3. 生成文章、元数据及原创封面；
4. 检查字数、标题、摘要、来源和配图；
5. 上传封面与正文图片；
6. 调用微信 `draft/add` 接口新建草稿。

同一天已有通过验收的文章时，不会重复生成；已有草稿记录时，也不会重复添加草稿。

## 输出文件

默认输出到 `articles/年-月-日/`。主要文件如下：

```text
article.md            Markdown 正文
cover.svg             可编辑的原创封面
cover.png             1200×675 PNG 封面
metadata.json         标题、摘要、热搜排名和来源
hotsearch.json        抓取时的热搜榜单
wechat_content.html   实际发送给微信的 HTML 正文
wechat_draft.json     微信草稿 ID，用于避免重复添加
validation.log        本地验收结果
run.log               Kimi 生成过程日志
```

发布前请在公众号后台检查正文排版和封面裁剪，再手动群发或发布。

## 4. 设置每天自动运行

项目使用 macOS `launchd`，默认每天 **09:17** 执行。

先检查配置文件中的项目路径。`com.kai.hotsearch-finance-daily.plist` 当前默认：

```text
/Users/kai/kimi
```

然后安装并启动：

```bash
mkdir -p logs
cp com.kai.hotsearch-finance-daily.plist \
  "$HOME/Library/LaunchAgents/com.kai.hotsearch-finance-daily.plist"

launchctl bootstrap "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/com.kai.hotsearch-finance-daily.plist"
```

手动触发一次，用于检查定时任务：

```bash
launchctl kickstart -k \
  "gui/$(id -u)/com.kai.hotsearch-finance-daily"
```

查看任务状态：

```bash
launchctl print "gui/$(id -u)/com.kai.hotsearch-finance-daily"
```

查看运行日志：

```bash
cat logs/launchd.out.log
cat logs/launchd.error.log
```

电脑关机或用户未登录时不会正常执行。家庭宽带公网 IP 变化后，文章仍可生成，但写入微信草稿可能因 `40164` 失败。

如需卸载定时任务：

```bash
launchctl bootout "gui/$(id -u)/com.kai.hotsearch-finance-daily"
rm "$HOME/Library/LaunchAgents/com.kai.hotsearch-finance-daily.plist"
```

## 常用检查

```bash
# 检查 Shell 脚本语法
bash -n run_daily.sh configure_wechat.sh generate_selected.sh

# 验收文章；将路径换成实际文章目录
python3 validate_article.py articles/2026-11-29

# 只转换微信 HTML，不调用微信接口
python3 wechat_draft.py --render-only articles/2026-11-29

# 单独验证公众号凭据与 IP 白名单
python3 wechat_draft.py --check

# 检查 launchd 配置
plutil -lint com.kai.hotsearch-finance-daily.plist
```

## 常见问题

### `40164: invalid ip, not in whitelist`

当前公网 IP 不在公众号白名单中。把报错里的完整 IPv4 地址加入白名单，确认属于当前 AppID 对应的公众号，然后重新运行：

```bash
python3 wechat_draft.py articles/年-月-日
```

### `45004: description size out of limit`

摘要过长。项目按不超过 120 个 UTF-8 字节检查，建议摘要控制在 40 个汉字以内。

### Chrome 没有退出或封面生成失败

`render_cover.py` 会在超时后结束本次 Chrome 进程，并检查 PNG 的尺寸和编码。不要手动删除正在使用的临时目录。

### 不想上传草稿，只想生成文章

`run_daily.sh` 已接入草稿上传。只需生成时，可以单独使用 `generate_selected.sh`；该脚本是批量补稿辅助工具，使用前要确认其中的日期、榜单文件、输出目录和热搜排名。

## 凭据与生成物

AppID 和 AppSecret 保存在 macOS 钥匙串中。`.gitignore` 已排除：

- `.cache/` 中的 access_token 缓存；
- `articles/` 中的文章和草稿记录；
- `logs/` 中的运行日志；
- Chrome 临时目录和 Python 缓存。

不要把真实 AppSecret、access_token 或私钥提交到仓库。
