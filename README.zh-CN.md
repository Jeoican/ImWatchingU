<div align="center">

# ImWatchingU

**谁取关了谁，哪首歌悄悄从歌单里消失了 —— 以及内容被删之前的那份留存。**

一个自托管的社媒账号监控工具。它定期轮询各平台的公开主页，把每次结果和上一次快照做比对，只报告真正发生的变化：歌单增删了哪首歌、粉丝数动了多少、谁关注了 TA、谁取关了 TA。同时把发过的东西本身留下来 —— 原图、作者互动过的评论、作品 BGM —— 帖子在平台上被删掉之后，内容库里仍然读得到。

[English](README.md) | 简体中文

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-1.65-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![iOS](https://img.shields.io/badge/iOS-16%2B-black?logo=apple&logoColor=white)](#ios-客户端)
[![Dependencies](https://img.shields.io/badge/web%20framework-none-lightgrey)](#为什么不用-web-框架)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

---

## 它能做什么

| | 网易云音乐 | 微博 | 抖音 | 小红书 |
|---|---|---|---|---|
| 粉丝数 / 关注数 | ✅ | ✅ | ✅ | ⚠️ 需登录 |
| 歌单歌曲增删 | ✅ | — | — | — |
| 精确到人（谁关注了 TA / 谁取关了 TA） | ⚠️ 关注列表可读，粉丝列表需登录 | ⚠️ 需登录 | ❌ 暂未实现 | ❌ 暂未实现 |
| 内容归档（正文、原图） | — | ✅ | ✅ | ✅ |
| 作者互动评论 | — | ✅ | — | — |
| 作品 BGM | — | — | ✅ | — |
| 不登录能否使用 | ✅ | ✅ | ✅ | ❌ |

三条设计原则贯穿整个项目：

**不编造历史。** 第一次采集只建立基线，不会凭空生成任何"变更"事件。数据库里的每一条记录，都对应一次真实观测到的差异。

**失败要说出来。** 遇到私密主页、登录态过期这类情况，会在运行日志里明确报错，而不是悄悄写个 0 糊弄过去。

**归档只增不删。** 内容一旦入库就永不物理删除；平台上删帖时只改 `state`，正文、原图、评论原样留着。

## 界面

看板为每个监控目标展示一张卡片：当前数值、近 7 天增减、30 天趋势曲线。另有几个页签——**内容库**（原图九宫格、单帖详情、评论串）、**音乐**（被监控歌单的播放器）、**变更记录**、**设置**（目标、登录、Token、通知）。可以点一下立刻巡检、增删改监控目标，也能在网页上直接完成扫码登录，全程不用碰终端。

> _仓库不含 `data/`（已 gitignore），所以没有附带实际运行截图。_

## 快速开始

### 方式一：Docker（推荐）

一个容器同时跑定时巡检和 Web 看板。

```bash
git clone https://github.com/Jeoican/ImWatchingU.git
cd ImWatchingU

cp config.example.yaml config.yaml
# 编辑 config.yaml，填入要监控的账号，把 enabled 改成 true

docker compose up -d --build
open http://localhost:8080
```

### 方式二：本机运行（不用 Docker）

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium

cp config.example.yaml config.yaml

# 把主页链接解析成配置里需要的 id
.venv/bin/python -m imwatching.cli resolve netease "https://music.163.com/#/user/home?id=xxxxx"
.venv/bin/python -m imwatching.cli resolve weibo   "https://weibo.com/u/xxxxx"
.venv/bin/python -m imwatching.cli resolve douyin  "https://v.douyin.com/xxxxx"

.venv/bin/python -m imwatching.cli check     # 立刻巡检一次
.venv/bin/python -m imwatching.cli report    # 生成 report.html
.venv/bin/python -m imwatching.webapp        # 打开看板（:8080）
```

> macOS 上默认用本机安装的 Google Chrome（`SW_BROWSER_CHANNEL=chrome`）。
> 其他系统把它设为空字符串即可改用 Playwright 自带的 Chromium。

## 配置说明

```yaml
poll_interval_minutes: 60      # 巡检间隔（分钟）。下限 30，平台对高频访问敏感
browser_headless: true

targets:
- name: netease-someone
  platform: netease
  id: "1234567890"             # 数字 uid
  enabled: false
  options:
    watch_playlists: all       # all = 所有歌单；或写 ["歌单id", ...] 只盯几个
    metrics: [followers, following]
    people: [following, followers]   # 精确到人；粉丝列表需登录
    max_users: 500             # 列表最多读多少人（大号粉丝可能千万级）

- name: weibo-someone
  platform: weibo
  id: "1234567890"
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # 留存正文、原图、作者互动评论

- name: douyin-someone
  platform: douyin
  id: "MS4wLjABAAAA..."        # sec_uid，不是抖音号，用 resolve 解析
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # 图文、视频封面、BGM

- name: xhs-someone
  platform: xiaohongshu
  id: "000000000000000000000000"   # 24 位 user_id
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # 笔记、原图
```

`config.yaml` 本身是 gitignore 的——里面是你的真实账号 id。仓库里只跟踪 `config.example.yaml`。

### 配置项速查

| 字段 | 取值 | 含义 |
|---|---|---|
| `watch_playlists` | `all` 或 `["<id>", ...]` | 盯哪些歌单，逐首歌曲比对 |
| `metrics` | `followers`、`following`、`posts`、`works`、`likes`、`notes` | 数值型指标。可用项因平台而异——微博有 `posts`，抖音有 `works`/`likes`，小红书有 `notes` |
| `people` | `following`、`followers` | 精确到人，产生"某某关注了 TA""某某取关了 TA"这类事件。**只有网易云和微博实现了**；给抖音、小红书配上只会每轮多出一条"暂不支持" |
| `max_users` | 整数，默认 500 | 列表最多读多少人。日志会明确标注实际读取数量 |
| `archive` | 布尔，默认 true | 微博 / 抖音 / 小红书是否留存正文、图片、评论、BGM |
| `ignore_empty` | 布尔，默认 true | 跳过新建的空歌单，避免刚建就刷屏 |

### 数据变动推送（微信 / Bark）

项目会在每轮巡检结束后，把**本轮所有变更合并成一条消息**推送；没有变更就不发。
定时巡检和网页上手动点「立即巡检」都会触发。通知发送失败只记状态，不影响巡检本身。

配置示例（密钥不要写进文件）：

```yaml
notify:
  enabled: true
  channels:
    serverchan: true   # 微信：Server酱 Turbo
    bark: true         # iPhone：Bark
  max_names_per_group: 10
  # dashboard_url: http://your-domain:8080   # 可选，消息末尾附看板链接
```

密钥只从环境变量读取：

| 变量 | 用途 |
|---|---|
| `SW_NOTIFY_SERVERCHAN_KEY` | Server酱 Turbo 的 `SCT` 开头 SendKey，推送到微信服务号（免费版每天 5 条） |
| `SW_NOTIFY_BARK_KEY` | Bark App 里的 device key，推送到 iPhone 系统通知 |
| `SW_NOTIFY_BARK_SERVER` | 自建 Bark 服务地址，默认 `https://api.day.app` |
| `SW_NOTIFY_PROXY` | 访问推送服务用的 HTTP 代理，如 `http://host.docker.internal:7890` |
| `SW_DASHBOARD_URL` | 可选，看板公网地址 |

也可以直接在网页的「通知推送」面板里填密钥（写进容器内 `data/notify.json`，不进 git）；
环境变量优先级更高。

#### Bark 连不上怎么办（TLS 握手被断开）

容器里如果报这样的错：

```
URLError: [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol
```

说明容器到 `api.day.app` 的 TLS 握手被出口网络掐断了，**不是 key 写错**。先确认：

```bash
docker compose exec socialwatch curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 https://api.day.app/ping
docker compose exec socialwatch curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 https://sctapi.ftqq.com/
```

前者 `000` + `exit=35`、后者 `200`，就是典型症状：Server酱 通、Bark 不通。

两条解决路，任选其一：

1. **Bark 经 Server酱 中转（最省事）**
   在 Server酱控制台的「消息通道」里绑定你的 Bark DeviceToken，然后在网页通知面板勾上
   「经 Server酱 中转」。之后程序只请求 `sctapi.ftqq.com`（`channel=8`），由 Server酱
   服务端转发到你的 Bark App。微信 + Bark 同时开启时会合成**一次**请求（`channel=9|8`），
   不多占额度。

2. **给通知配代理**
   宿主机上已有代理（Clash 等）时，把代理地址填进「网络代理」一栏，或用环境变量：

   ```bash
   SW_NOTIFY_PROXY=http://host.docker.internal:7890
   ```

   注意 `host.docker.internal` 在 macOS/Windows 的 Docker Desktop 上可用；Linux 需要
   `--add-host=host.docker.internal:host-gateway`。另外很多代理只监听 `127.0.0.1`，
   容器里连不到，需要让代理监听 `0.0.0.0` 或改用第一条方案。

配置好后可以用一条命令验证链路（不会跑巡检、不会产生假变更）：

```bash
.venv/bin/python -m imwatching.cli notify-test
# 容器内：docker compose exec socialwatch python -m imwatching.cli notify-test
```

网页通知面板里的「测试」按钮失败时，会自动做一次连通性探测，直接告诉你是哪个域名不通。

## 登录

四个平台里，有三个要拿到会话才能读超出公开计数以外的数据。两种方式：

**在网页上完成** —— 点顶部的平台徽章，选「开始登录」。容器内部会通过 Xvfb 起一个真实浏览器，二维码直接显示在网页里，用手机 App 扫一下即可。Cookie 会写进 `data/state.json`，**立即生效，不用重启容器**。

**用命令行** —— 在本机弹出 Chrome：

```bash
.venv/bin/python -m imwatching.cli login xiaohongshu
.venv/bin/python -m imwatching.cli export-state     # 给容器用：写入 data/state.json
docker compose restart                              # 容器自动注入
```

### 会话有效性判定

"有 cookie" 不等于"已登录"。微博（`SUB`）、小红书（`web_session`）、抖音（`ttwid`）这三个平台，未登录访客也会拿到对应的追踪 cookie。

所以程序改为探测"只有登录后才会出现"的特征——微博查接口返回的 `isLogin` 字段、小红书是否被重定向到 `/login`、抖音有没有 `sessionid`。游客态实测都能被正确识别为未登录。

会话会过期（通常几周，抖音更短）。`cli.py status` 会显示各平台的登录状态，以及连续失败的目标。

## 内容归档

对微博、抖音、小红书，除了数字变化，程序还会把发出来的东西本身存下来。

- **正文** —— 纯文本 + 原始 HTML（保留表情）、发布时间、互动数、转发原文。
- **图片落盘，不进 SQLite** —— 微博单张原图能到 4126×5556、4.6MB，塞进库会让每次查询都被大 BLOB 拖慢；库里只存相对路径、体积、校验和。
- **原图优先** —— 小红书详情页默认给的是 1080 宽压缩档（约 186KB），采集端会反推 `ci.xiaohongshu.com` 上的真原图（4284×5712、约 4.4MB），HEIC 按原像素转 JPEG。历史存量可以用 `cli.py upgrade-media` 重新拉一遍。
- **评论只留作者互动过的** —— 热门帖能有 725 条评论，全抓必触发风控。只保留作者本人回复、作者点赞、以及作者回复之下的追评。
- **抖音 BGM** —— 图文和视频作品的背景音乐一并下载归档，内容库里可以直接播。

### 三种状态，不是两种

| 状态 | 含义 |
|---|---|
| `alive` | 平台仍可见 |
| `deleted` | 确认已删除（微博 `/ajax/statuses/show` 返回 `error_code=20101`） |
| `hidden` | 抓取窗口之外，无法判定存活——微博 `mymblog` 有硬上限，实测 `statuses_count=90` 但只有前 45 条可翻 |

把 `hidden` 并进 `deleted`，就会把"抓不到"报成"被删了"。这个区分是刻意的。

删帖不会删归档行：图片、正文、评论都还在。

## 音乐

被监控的网易云歌单同时是一个音乐库。

- 歌单与歌曲元数据全部读本地快照——不打上游、零延迟，1033 首的歌曲表也不会塞进 `/api/state`。
- 只有点开要播放时才实时打 `weapi` 换地址：链接带时效签名，必须现用现取，不能缓存。
- 上游给的是 `http://` CDN，这里统一升级成 `https://`，iOS ATS 不用放行明文域名，`AVPlayer` 直接能播。
- 歌词走同一个接口，带时间轴，喂给播放器的滚动歌词。

## iOS 客户端

`ios/` 是一个 SwiftUI App（iOS 16+，`SocialWatch.xcodeproj`），连的是同一套 HTTP API。

- 看板卡片与变更流水
- 内容库：九宫格 → 详情，双指缩放、渐进式解码、保存到相册
- 全屏播放器：封面、滚动歌词、后台播放与锁屏控制
- 抖音式的沉浸式上下滑 feed，逐帖播 BGM
- 本地缓存与启动探针，冷启动不闪空页
- Token 只存在本机，App 不保存密码

服务器地址填一次即可（形如 `jeoi.tech:5671`）。裸 IP / `localhost` 按内网明文 HTTP 处理，域名强制走 HTTPS。

## 访问鉴权

默认**不启用**：没配 Token 时接口照旧开放，方便本机试用，也避免升级时把自己锁在门外。配好第一枚 Token 后自动转为强制鉴权，所有 `/api/*` 都需要凭证。

| 客户端 | 凭证 | 原因 |
|---|---|---|
| App / 脚本 | `Authorization: Bearer sw_...` | 干净，不受浏览器策略影响 |
| 网页 | `sw_session` HttpOnly Cookie | `<img src="/api/archive/media">` 是浏览器原生加载，发不出自定义请求头，只能靠 Cookie |

三个豁免：`/api/health`（容器 healthcheck 带不了 Token）、`/api/auth/status`（前端启动时先问要不要弹登录框）、`/api/auth/login`（登录本身不能要求已登录）。

Token 明文只在签发那一刻出现，服务端只存 sha256 哈希，写在 `data/auth.json`。服务端按文件指纹自动重读，宿主机上签发/吊销会立刻反映到容器内，不用重启。

```bash
imwatching token issue  -n iphone-14pro --note "主力机"   # 明文只显示一次
imwatching token list                                     # 只看得到名称和时间
imwatching token revoke -n iphone-14pro                   # 立即生效，网页 Cookie 同时失效
imwatching token disable                                  # 临时关门
```

## 部署

内置的 compose 只有一个服务，正式环境前面必须挂反代。

```
手机 / 浏览器 ──HTTPS──> Caddy :443 ──HTTP(回环)──> socialwatch :8080
```

- 容器端口绑到回环（`127.0.0.1:8080:8080`），公网端口交给反代。把明文 HTTP 发布出去，等于让凭证在公网上裸奔。
- `deploy/Caddyfile.example` 与 `deploy/README.md` 给了 TLS 终结、HTTP→HTTPS 跳转和上线检查清单。

本项目的实际部署是一台 iStoreOS NAS：容器在 `127.0.0.1:8891`，Caddy 用 acme.sh 手动签的证书对外服务 `jeoi.tech:5671`。注意：Caddyfile 里写成 `tls <cert> <key>` 时 **Caddy 不会自动续期**，续期是 acme.sh 的 cron 在负责，且前提是 80/443（或 DNS-01 钩子）可达；这两个端口不通，证书到期就真的到期了。

## 命令一览

| 命令 | 说明 |
|---|---|
| `cli.py check [--target 名称]` | 立即巡检一次 |
| `cli.py report` | 重新生成自包含的 `report.html` |
| `cli.py log [--limit N]` | 查看变更日志 |
| `cli.py status` | 登录状态与连续失败告警 |
| `cli.py resolve 平台 链接` | 把主页链接解析成配置里的 id |
| `cli.py login 平台` | 交互式登录，保存 cookie |
| `cli.py export-state` | 汇总会话到 `state.json` |
| `cli.py upgrade-media` | 把小红书归档里的压缩档重拉成真原图 |
| `cli.py notify-test` | 验证推送链路 |
| `cli.py token issue/list/revoke/disable/enable` | 管理访问 Token |

完整写法是 `python -m imwatching.cli <子命令>`。安装成包之后也可以直接用 `imwatching <子命令>`。

## HTTP API

看板本身就是靠这套接口驱动的，全部返回 JSON，你也可以直接拿来脚本调用。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 看板页面 |
| GET | `/api/state` | 全量状态：卡片、事件、运行记录、登录态、归档概况（8 秒缓存） |
| GET | `/api/events` | 变更事件，支持 `?limit=` `?target=` `?platform=` 过滤 |
| GET | `/api/health` | 健康检查：连续失败 ≥3 次的目标会列出 |
| GET | `/api/archive/list` | 归档列表，游标分页，支持 `?target=` `?platform=` `?state=` |
| GET | `/api/archive/item` | 单条内容详情，含图片与评论 |
| GET | `/api/archive/media` | 图片原图 / 缩略图，支持 `ETag` 与 304 |
| GET | `/api/archive/audio` | 作品 BGM 流，支持 Range |
| GET | `/api/music/playlists` | 被监控歌单及曲目数 |
| GET | `/api/music/songs` | 某歌单的歌曲表（读快照） |
| GET | `/api/music/url` | 按歌曲 id 取临时播放地址 |
| GET | `/api/music/lyric` | 带时间轴的歌词 |
| GET | `/api/img` | 头像/封面图片代理，带域名白名单与逐跳重定向校验 |
| POST | `/api/check` | 手动触发巡检，body 可传 `{"target": "平台:id"}` 只跑某个 |
| POST | `/api/login/start` | 启动扫码登录会话 |
| GET | `/api/login/status` | 查询登录会话状态 |
| GET | `/api/login/shot` | 取登录画面截图（base64 JPEG） |
| POST | `/api/login/cancel` | 取消登录会话 |
| POST | `/api/targets` | 新增目标 |
| PUT | `/api/targets/{idx}` | 修改目标（启停、选项） |
| DELETE | `/api/targets/{idx}` | 删除目标（历史记录保留） |
| GET / POST | `/api/auth/*` | 登录状态、换 Cookie、Token 签发与吊销 |
| GET / POST | `/api/notify*` | 通知状态、保存、测试、连通性探测 |

配置变更采用**原子写入**——先写临时文件、校验、再原地替换，写到一半崩溃也不会损坏 `config.yaml`。

## 数据存储

`data/watch.db`，SQLite，WAL 模式 + 30 秒 busy timeout：

- `snapshot` —— 每次采集的原始数值与歌曲 id 列表，用于比对和画趋势线。与上一条完全相同的 detail 存成 NULL，读取时回溯最近的非空行：歌单歌曲表单份约 90KB，几十轮不变，这一条把库里绝大部分冗余消掉了
- `event` —— 一条真实变更一行，例如 `2026-11-17 09:12 · 歌单「深夜」· 移除「某首歌」— 歌手（专辑）`，或 `粉丝数 1000 → 1012（+12）`
- `run_log` —— 每轮巡检的成功/失败与耗时，方便排查
- `content` / `content_media` / `content_comment` / `content_music` —— 归档

图片落在 `data/archive/<目标>/<post_id>/<seq>.jpg`（可用 `SW_ARCHIVE_ROOT` 指到别的盘）。把 `config.yaml` 和 `data/` 一起拷到另一台机器，就能接着跑。

## 项目结构

```
ImWatchingU/
├── imwatching/                # 核心包
│   ├── config.py              # 统一的路径解析（配置/数据/前端/归档都在这里定位）
│   ├── cli.py                 # 命令行入口
│   ├── webapp.py              # Web 服务（纯标准库 HTTP）+ JSON API
│   ├── loginsession.py        # 网页扫码登录：Xvfb + 有界面浏览器 + 实时截图
│   ├── scheduler.py           # 容器内定时调度器
│   ├── runner.py              # 巡检执行器，CLI / Web / 调度器共用
│   ├── notify.py              # 变更汇总推送（Server酱→微信 / Bark→iPhone）
│   ├── core/                  # 与平台无关的领域逻辑
│   │   ├── engine.py          #   变更比对与事件生成
│   │   ├── store.py           #   SQLite 存储层（WAL 模式）
│   │   ├── report.py          #   报表数据聚合
│   │   ├── archive.py         #   归档表结构与媒体落盘
│   │   ├── archive_collect.py #   各平台的帖子采集
│   │   ├── archive_query.py   #   归档读取（供 API）
│   │   ├── media_upgrade.py   #   压缩档重拉为原图
│   │   ├── music.py           #   歌单读取、播放地址、歌词
│   │   ├── thumbs.py          #   缩略图生成
│   │   └── auth.py            #   Token 清单、Cookie、校验
│   └── platforms/             # 平台采集适配
│       ├── browser.py         #   浏览器会话层（抖音/微博/小红书）
│       ├── netease.py         #   网易云歌单与歌曲采集
│       ├── netease_social.py  #   网易云关注 / 粉丝列表（AES-CBC + RSA）
│       └── weibo_social.py    #   微博关注 / 粉丝列表
├── ios/SocialWatch/           # SwiftUI 客户端（iOS 16+）
├── web/index.html             # 看板前端（无构建步骤，改完刷新即生效）
├── scripts/verify_docker.py   # Docker 配置静态校验
├── config.example.yaml        # 配置样例
├── Dockerfile / docker-compose.yml
├── entrypoint.sh / run.sh
└── pyproject.toml
```

分层思路：`core/` 不依赖任何具体平台，`platforms/` 只管"怎么把数据抓回来"，比对、存储、归档、报表这些逻辑与平台无关的部分都放在 `core/`。新增一个平台时，只需要在 `platforms/` 下加一个采集模块。

### 为什么不用 Web 框架

整个看板就是 `http.server` 加 `sqlite3`——没有 Flask，没有 FastAPI，没有 npm。镜像更小、启动更快，也少了一层依赖版本冲突的坑（这个项目在容器里踩过不少）。`web/index.html` 是单文件，打开就能改，刷新即生效。

### 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SW_PROFILE_ROOT` | `data/browser` | 浏览器 profile 根目录。**容器与宿主机必须不同** |
| `SW_BROWSER_CHANNEL` | `chrome` | 设为空字符串则用 Playwright 自带的 Chromium（容器内用） |
| `SW_BROWSER_NO_SANDBOX` | 未设置 | 设为 `1` 加 `--no-sandbox`（以 root 运行时需要） |
| `SW_STATE_FILE` | `data/state.json` | 注入的登录态 |
| `SW_ARCHIVE_ROOT` | `data/archive` | 原图与音频的落盘位置 |
| `SW_AUTH_FILE` | `data/auth.json` | Token 清单（只存 sha256） |
| `SW_PUBLIC_BASE_URL` | 未设置 | 对外基址，用于生成分享链接 |
| `SW_NOTIFY_*` | 未设置 | Server酱 / Bark 密钥、代理、看板地址 |
| `PORT` / `HOST` | `8080` / `0.0.0.0` | 看板监听地址 |

## 容器化的几个坑

这些是实际踩过、然后修掉的问题，留在这里省得你再踩一遍。

| 现象 | 原因与解决 |
|---|---|
| 容器内 chromium 起不来 | 以 root 运行需要加 `--no-sandbox --disable-dev-shm-usage`（`SW_BROWSER_NO_SANDBOX=1`） |
| headless 启动失败，找不到浏览器 | Playwright 默认去找单独的 headless shell，要显式指定完整的 chromium |
| **跑完容器，宿主机登录态没了** | Linux Chromium 会覆写 macOS 的 profile（cookie 加密格式不同）。容器用 `data/browser_container`，宿主机用 `data/browser` |
| bind mount 上的文件不能 rename | 改成"写临时文件 → 校验 → 原地覆盖" |
| SQLite 报 database is locked | 开启 WAL 模式 + `busy_timeout=30000` |
| 归档写入把 Web 查询全堵住 | 归档连接改成 autocommit，不包大事务；否则一轮十几分钟都持着写锁 |
| 浏览器 profile 被占用 | 巡检、登录检测、账号解析、失败重试各用独立 profile 目录 |
| 镜像和 Playwright 版本对不上 | `playwright==1.65.0` 与 `mcr.microsoft.com/playwright/python:v1.65.0-noble` 严格对应 |

profile 隔离这条尤其值得重复一遍：宿主机和容器共用 `data/browser` 会让**两边**的登录态同时失效，因为两套 Chromium 的 cookie 加密方式不一样。

实测（Mac mini）：镜像 2.6GB，首次构建约 10 分钟，之后有层缓存几秒；Chromium 常驻时容器内存约 1GB；四个目标（其中三个带归档）跑一轮巡检约 60–70 秒。

## 定时运行

Docker 里内置调度器会自己管。裸机运行时，可以用 cron，或者用附带的 launchd 模板（macOS，默认每小时一次，改 `StartInterval` 即可调整）：

```bash
# 复制模板，把里面的 /path/to/ImWatchingU 换成你的项目绝对路径
cp com.socialwatch.plist.example ~/Library/LaunchAgents/com.socialwatch.plist
launchctl load ~/Library/LaunchAgents/com.socialwatch.plist
launchctl list | grep socialwatch

# 停用
launchctl unload ~/Library/LaunchAgents/com.socialwatch.plist
```

`run.sh` 负责跑一轮巡检 + 刷新报表，把失败追加到 `data/alert.log`，日志超过 5MB 自动轮转。

## 注意事项

- **巡检间隔别低于 30 分钟。** 这四个平台都对高频访问敏感，请求太密会触发风控，整轮直接失败。
- **小红书必须登录**，而且会话通常几周就过期。过期后每轮都报 "登录态已失效"，直到你重新扫码。
- **抖音的 sec_uid 不是抖音号。** 用 `cli.py resolve` 从主页链接解析。
- **精确到人只覆盖网易云和微博。** 抖音、小红书没有可用的列表采集，配了 `people` 只会每轮多两条失败日志。
- **歌单消失后不会从列表里蒸发。** 被删或改成私密，在公开页上是同一个现象；程序会把该歌单标成「已消失」（名称划线），保留最后一次采到的曲目清单与时间，并停止计入当前歌单数。
- **歌单被清空会表现为整批删除。** 这是"真删了"的正确读数；但上游偶发返回空列表时看起来完全一样——如果几百首被删、一小时后又原样加回，先在 App 里核对一下再信。
- **网易云偶尔拿不到歌曲名。** 未登录时少数歌曲会显示为 `歌曲(id 12345)`，id 本身是准确的。
- **大号粉丝列表是限量读取，不是全量。** 千万粉的账号不可能完整枚举，日志里始终会写明实际读了多少条。
- **私密主页会被标注，不会瞎猜。** 对方隐藏了关注列表，程序照常记录数字，并明确说明列表本身不可见。
- **归档里是别人公开发布的内容**，而且常常是全分辨率原图。它跑在你自己的盘上、用你自己的 Token；别重新发布，也别把链接发出去。
- **仅供个人观察公开数据**，别拿去做批量采集或商用。

## License

MIT，详见 [LICENSE](LICENSE)。

<div align="center">
<sub>与网易云、微博、字节跳动、小红书均无隶属关系。请合理使用。</sub>
</div>
