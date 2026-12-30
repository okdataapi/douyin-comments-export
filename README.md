# 抖音评论怎么批量导出？贴视频链接，评论和楼中楼回复存成 Excel / CSV

抖音评论导出工具：把一条或多条抖音视频链接（App 里复制的分享口令原样粘贴也行）交给 `douyin_comments.py`，
评论（加 `--replies` 连楼中楼回复一起）存成 Excel 能直接打开的 CSV，也能另存 `.xlsx` 和 JSON Lines，带点赞数、回复数、发布时间和 IP 属地。
**不用登录抖音，不用 Cookie，不开浏览器，也不用自己写爬虫**：一个 Python 文件，只用标准库，Python 3.9 以上就能跑。

适合：抖音评论采集做口碑和舆情分析、把竞品视频底下的评论批量导出到 Excel、把评论喂给 AI 归纳大家在夸什么、吐槽什么。

[网页版：贴链接先看第一页评论](https://okdata.online/zh/tools/douyin-comments/?src=gh-douyin-comments-export) ·
[注册拿 Key](https://okdata.online/zh/signup/?src=gh-douyin-comments-export)（新注册的账户一般自带 $0.20 试用额度） ·
[评论接口文档](https://okdata.online/zh/apis/douyin/videos/comments/list/?src=gh-douyin-comments-export) ·
[回复接口文档](https://okdata.online/zh/apis/douyin/comments/replies/list/?src=gh-douyin-comments-export) ·
[English](#english)

## 安装

```bash
npx skills add okdataapi/douyin-comments-export     # 装成 AI 助手的 Skill（Claude Code、Codex、Cursor 等）
# 或者直接用脚本：
git clone https://github.com/okdataapi/douyin-comments-export && cd douyin-comments-export
```

## 用法

```bash
export OKDATA_API_KEY=okd_...      # 或者 cp .env.example .env 再填进去；不要写进代码或提交到仓库

python3 douyin_comments.py https://www.douyin.com/video/7718563066958811007          # 默认 5 页，约 100 条
python3 douyin_comments.py "7.69 复制打开抖音，看看【……】 https://v.douyin.com/xxxx/ 复制此链接"   # 分享口令原样粘贴
python3 douyin_comments.py <链接1> <链接2> --pages 10 --replies --xlsx               # 多条视频，带楼中楼回复，另存 Excel
python3 douyin_comments.py --file videos.txt --all --budget 1                        # 一行一条视频，读到最后一页，整次最多 $1
python3 douyin_comments.py <链接> --pages 20 --replies --dry-run                     # 只看计划和最多花多少，不调用
```

还没有 Key 也可以先跑：脚本只打印这次要读几页、最多花多少和去哪注册，不调用收费接口。

视频链接（`douyin.com/video/…`）、带 `modal_id` 的网页链接、`v.douyin.com` 短链、整段分享口令、一串数字的视频 ID 都行。
短链和分享口令要先解析出视频 ID，多一次调用。想先拿到一个博主所有视频的链接，用姊妹仓库
[douyin-user-videos-export](https://github.com/okdataapi/douyin-user-videos-export)。

## 真实运行

2026 年 12 月 18 日，导出一条即梦 AI 圣诞短片的评论（12 月 17 日 [抖音高赞视频榜](https://okdata.online/zh/tools/hot-search/douyin/videos-high-like/2026-12-17/?src=gh-douyin-comments-export) 第 3 名），
读 2 页评论，给前 3 条有回复的评论各读 1 页楼中楼回复：

```text
$ python3 douyin_comments.py https://www.douyin.com/video/7718563066958811007 --pages 2 --replies --reply-threads 3 --hide-names --json --budget 0.05
计划：1 条视频，每条最多 2 页评论（约 40 条）；最多 $0.0125
  --replies：前 3 条有回复的评论再读 1 页回复，每页 $0.0025
[1/1] https://www.douyin.com/video/7718563066958811007
  评论第 1 页：20 条，扣费 $0.0025
    回复 7718658241819722547：20 条
    回复 7718617431120495419：20 条
    回复 7718651799025091386：12 条
  评论第 2 页：20 条（8 条和前面重复，已去掉），扣费 $0.0025
  评论 32 条，回复 52 条，存到 out/7718563066958811007.csv, out/7718563066958811007.jsonl
调用 5 次，共扣费 $0.0125，余额 $…。
```

热门排序的评论翻页时会和前一页有重复：脚本按评论 ID 去重，遇到一整页都是重复的就不再往下翻，不再花钱。

导出的一部分在 [examples/7718563066958811007.csv](examples/7718563066958811007.csv)（用了 `--hide-names`，评论者昵称换成了 用户1、用户2……）。其中几行：

| type | published_at_beijing | text | likes | replies | ip_location |
|---|---|---|---:|---:|---|
| comment | 2026-12-13 13:36:08 | 麋鹿：你跟他费什么话 我上去顶死他 | 7277 | 111 | 河北 |
| reply | 2026-12-13 14:02:11 | 哈哈哈 | 6 | | 陕西 |
| comment | 2026-12-13 10:05:24 | 今年没圣诞礼物了，被交警扣掉了[尬笑] | 48349 | 343 | 浙江 |
| comment | 2026-12-13 13:00:50 | 警察视角[尴尬流汗] | 2048 | 38 | 浙江 |

## 导出哪些列

每条视频一个 `out/<视频 ID>.csv`（带 BOM，Excel 打开中文不乱码）；加 `--xlsx` 另存 `.xlsx`，加 `--json` 另存 `.jsonl`。

| 列 | 意思 |
|---|---|
| `video_id` | 视频 ID |
| `type` | `comment` 一级评论，`reply` 楼中楼回复（紧跟在它的评论后面） |
| `comment_id` | 评论或回复的 ID |
| `reply_to` | 回复的是哪一条（一级评论为空） |
| `published_at_beijing` / `published_at_utc` | 发布时间，北京时间和 UTC 各一列 |
| `text` | 评论正文，表情写成 `[比心]` 这样 |
| `likes` | 点赞数 |
| `replies` | 这条评论下的回复数（只有一级评论有） |
| `ip_location` | IP 属地，平台给了才有 |
| `author_name` / `author_id` | 评论者昵称和账号 ID（`--hide-names` 时换成 用户1、用户2……） |

以 `=`、`+`、`-`、`@` 开头的文字，CSV 里会在前面加一个 `'`，免得 Excel 把它当公式执行；要原样的文字用 `--xlsx` 或 `--json`。

## 花多少

| 做什么 | 接口 | 价格 |
|---|---|---|
| 评论，每页约 20 条 | `douyin.list.video_comments` | $0.0025 / 页 |
| 楼中楼回复（`--replies`），每页约 20 条 | `douyin.list.comment_replies` | $0.0025 / 页 |
| 解析短链或分享口令 | `douyin.get.video` | $0.0025 / 次 |

价格以 [接口目录](https://api.okdata.online/v1/catalog) 为准，脚本每次运行前会读一次。按次计费，没有订阅，详见 [计费说明](https://okdata.online/zh/docs/billing/?src=gh-douyin-comments-export)。

- 开跑前先打印最多花多少；超过 `--budget`（默认 $0.5）就不跑。
- `--all` 和不限 `--reply-threads` 的 `--replies` 事先算不出总数：读到 `--budget` 就停，已经拿到的照样存下。
- 每次调用带一个新的 `Idempotency-Key`；网络断了重试同一页时沿用同一个，服务端直接返回第一次的结果。

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| 视频 | | 链接、分享口令或视频 ID，可以给多个 |
| `--file` | | 一行一条视频的文本文件（`#` 开头的行跳过） |
| `--pages N` | 5 | 每条视频读几页评论 |
| `--all` | 关 | 读到最后一页（受 `--budget` 限制） |
| `--replies` | 关 | 同时导出楼中楼回复 |
| `--reply-pages N` | 1 | 每条评论读几页回复 |
| `--reply-threads N` | 不限 | 最多给几条评论读回复（按评论顺序） |
| `--hide-names` | 关 | 评论者昵称换成 用户1、用户2……，正文里的 @昵称 换成 @某用户 |
| `--xlsx` | 关 | 另存 Excel（需要 `pip install openpyxl`） |
| `--json` | 关 | 另存 JSON Lines |
| `--out` | `out` | 输出目录 |
| `--budget` | 0.5 | 这次最多花多少美元 |
| `--dry-run` | 关 | 只看计划和最多花多少 |

## 在 AI 助手里用

装成 Skill（`npx skills add okdataapi/douyin-comments-export`）后直接说：“把这几条抖音视频的评论导出成 Excel，带楼中楼回复，
再总结大家在夸什么、吐槽什么，先告诉我最多花多少。”写法见 [SKILL.md](SKILL.md)。

也可以把 okdata 的远程 MCP（`https://api.okdata.online/mcp`）接进 Claude Code、Cursor 等，让 AI 直接调同样的接口。
Claude Code 在项目里放一个 `.mcp.json`，Key 从环境变量 `OKDATA_API_KEY` 读，不写进文件：

```json
{
  "mcpServers": {
    "okdata": {
      "type": "http",
      "url": "https://api.okdata.online/mcp",
      "headers": { "Authorization": "Bearer ${OKDATA_API_KEY}" }
    }
  }
}
```

其他客户端看 [MCP 接入说明](https://okdata.online/zh/mcp/?src=gh-douyin-comments-export)。要做小红书、B 站、微博、TikTok、YouTube 等平台的评论分析，
用 [okdataapi/skills](https://github.com/okdataapi/skills) 里的 `okdata-comments`。

## 常见问题

**导出抖音评论要登录吗？** 不用。脚本用你的 okdata Key 调接口，不需要抖音账号、Cookie 或浏览器，你自己的抖音号完全不参与。

**能一次导出很多条视频的评论吗？** 能。命令后面给多个链接，或者用 `--file` 给一个列表，每条视频各存一个文件；整次花费受 `--budget` 限制。

**楼中楼回复怎么导出？** 加 `--replies`。每条有回复的评论默认读 1 页（约 20 条），要更多用 `--reply-pages`；只想要前几条热评的回复，用 `--reply-threads`。

**能导出全部评论吗？** 加 `--all` 一页页往下读；评论多的视频把 `--budget` 调大。翻到一整页都是重复评论时会自动停。

**导出的表里能去掉昵称吗？** 加 `--hide-names`。分享或公开导出结果前建议都加上。

---

## English

**Export Douyin comments to Excel or CSV, no login.** Give `douyin_comments.py` one or more Douyin (the Chinese TikTok) video links,
the share text copied from the app, or video IDs. It saves the comments, and with `--replies` the replies under them, to a CSV per video
that opens in Excel (`--xlsx` for an .xlsx file, `--json` for JSON Lines): text, likes, reply count, time and IP region.
No Douyin account, no cookies, no browser, no scraper to maintain: one Python 3.9+ file, standard library only.

```bash
git clone https://github.com/okdataapi/douyin-comments-export && cd douyin-comments-export
export OKDATA_API_KEY=okd_...
python3 douyin_comments.py "https://www.douyin.com/video/<id>" "<another link>" --pages 10 --replies --xlsx
```

A page of about 20 comments is $0.0025, pay per call with no subscription; the script prints the most a run can cost before it starts
and stops at `--budget`. Comments that repeat across pages are dropped. Without a key it prints the plan and where to sign up, and calls nothing.
[Get a key](https://okdata.online/signup/?src=gh-douyin-comments-export): a new account usually comes with $0.20 of trial credit.
[Endpoint docs](https://okdata.online/apis/douyin/videos/comments/list/?src=gh-douyin-comments-export) ·
[MCP server](https://okdata.online/mcp/?src=gh-douyin-comments-export)

## 说明

- 这是 [okdata](https://okdata.online/zh/?src=gh-douyin-comments-export) 的示例工具，和抖音没有关系；脚本只调用 okdata 的接口，本身没有爬虫。
- 只导出公开评论。请尊重评论者的隐私：分析说了什么，不要给评论者建档。
- 测试：`python3 -m unittest discover -s tests`（本地模拟服务器，不联网、不花钱）。
- 问题和建议请提 issue。MIT 许可证。
