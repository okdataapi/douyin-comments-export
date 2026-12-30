#!/usr/bin/env python3
"""抖音评论批量导出：视频链接、分享口令或视频 ID → CSV / Excel，可带楼中楼回复。

Export the comments (and replies) of one or many Douyin videos to CSV or Excel: no Douyin login, no cookies,
no browser. Data comes from the okdata API (https://okdata.online/?src=gh-douyin-comments-export); the key goes in OKDATA_API_KEY or a .env
file. Python 3.9+, standard library only (Excel output needs `pip install openpyxl`).

    python3 douyin_comments.py https://www.douyin.com/video/7718563066958811007
    python3 douyin_comments.py "<App 里复制的分享口令>" --pages 10 --replies --xlsx
    python3 douyin_comments.py --file videos.txt --all --budget 1
"""
from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

VERSION = "0.1.0"
SOURCE = "gh-douyin-comments-export"
SIGN_UP = f"https://okdata.online/zh/signup/?src={SOURCE}"
API = os.environ.get("OKDATA_BASE_URL", "https://api.okdata.online").rstrip("/")
COMMENTS, REPLIES, VIDEO = "douyin.list.video_comments", "douyin.list.comment_replies", "douyin.get.video"
# Built-in prices (USD per call) for when the free catalog cannot be read; the live catalog wins.
PRICES = {COMMENTS: Decimal("0.0025"), REPLIES: Decimal("0.0025"), VIDEO: Decimal("0.0025")}
FIELDS = ["video_id", "type", "comment_id", "reply_to", "published_at_beijing", "published_at_utc", "text",
          "likes", "replies", "ip_location", "author_name", "author_id"]
VIDEO_ID = re.compile(r"^\d{15,22}$")
VIDEO_IN_URL = re.compile(r"(?:/video/|/note/|/share/video/|modal_id=)(\d{15,22})")
ANY_LINK = re.compile(r"https?://[^\s，。]+")
STOP_RUN = {"unauthorized", "insufficient_balance", "key_budget_exceeded", "budget_reached"}
RETRY_STATUSES = {429, 500, 502, 503, 504}
BEIJING = timezone(timedelta(hours=8))


class ApiError(Exception):
    def __init__(self, code: str, message: str, *, charged: Optional[bool] = False, retry: str = "no",
                 retry_after: Optional[float] = None, amount: str = "0") -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.charged, self.retry, self.retry_after = code, charged, retry, retry_after
        self.amount = Decimal(str(amount or "0"))


class Okdata:
    """The okdata calls this script makes: one fresh Idempotency-Key per call, safe retries, a spending cap."""

    def __init__(self, key: str, budget: Optional[Decimal] = None, sleep: Callable[[float], None] = time.sleep) -> None:
        self.key, self.budget, self.sleep = key, budget, sleep
        self.spent, self.calls, self.balance = Decimal("0"), 0, None
        self.caps = dict(PRICES)

    def headers(self, idempotency_key: Optional[str]) -> Dict[str, str]:
        h = {"Accept": "application/json", "User-Agent": f"{SOURCE}/{VERSION}"}
        if self.key:
            h["Authorization"] = f"Bearer {self.key}"
        if idempotency_key:
            h["Idempotency-Key"] = idempotency_key
        return h

    def prices(self) -> Dict[str, Decimal]:
        """Current prices from the free catalog (no key, no charge); the built-in table if it cannot be read."""
        try:
            live: Dict[str, Decimal] = {}
            for e in request_json(f"{API}/v1/catalog", self.headers(None), self.sleep)["data"]["endpoints"]:
                for name in [e["id"], *(e.get("previousIds") or [])]:
                    live[name] = Decimal(str(e["maxCharge"]))
            self.caps = {k: live.get(k, v) for k, v in PRICES.items()}
        except (ApiError, KeyError, TypeError, ValueError, ArithmeticError):
            self.caps = dict(PRICES)
        return self.caps

    def call(self, endpoint: str, **params: Any) -> Dict[str, Any]:
        cap = self.caps.get(endpoint, Decimal("0"))
        if self.budget is not None and self.spent + cap > self.budget:
            raise ApiError("budget_reached", f"再调一次最多 ${cap}，会超过 --budget ${self.budget}")
        query = urlencode({k: v for k, v in params.items() if v is not None})
        self.calls += 1
        try:
            body = request_json(f"{API}/v1/{endpoint.replace('.', '/')}?{query}", self.headers(str(uuid.uuid4())), self.sleep)
        except ApiError as err:
            if err.charged:
                self.spent += err.amount
            raise
        billing = (body.get("meta") or {}).get("billing") or {}
        self.spent += Decimal(str(billing.get("amount") or "0"))
        self.balance = billing.get("balance_after", self.balance)
        return body


def _http_error(exc: HTTPError) -> ApiError:
    try:
        body = json.loads(exc.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = None
    if isinstance(body, dict) and "code" in body:
        return ApiError(str(body["code"]), str(body.get("message")), charged=body.get("charged", False),
                        retry=str(body.get("retry", "no")), retry_after=body.get("retry_after_seconds"),
                        amount=body.get("amount") or "0")
    return ApiError(f"http_{exc.code}", str(exc.reason), charged=None, retry="yes" if exc.code in RETRY_STATUSES else "no")


def request_json(url: str, headers: Dict[str, str], sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    """GET with up to 2 retries on the same Idempotency-Key, so a lost answer is replayed rather than run twice."""
    retries, waits, ambiguous = 0, 0, False
    while True:
        try:
            with urlopen(Request(url, headers=headers), timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("code") == "ok":
                return body
            err = (ApiError(str(body.get("code")), str(body.get("message"))) if isinstance(body, dict)
                   else ApiError("bad_response", "unexpected answer", charged=None, retry="same_key"))
        except HTTPError as exc:
            err = _http_error(exc)
        except (OSError, ValueError, http.client.HTTPException) as exc:  # network, timeout, cut-off or non-JSON body
            err = ApiError("connection_error", str(exc), charged=None, retry="same_key")
        ambiguous = ambiguous or err.charged is None
        if err.code == "rate_limited" and waits < 5:
            waits += 1
            sleep(_wait(err.retry_after, 1.0))
            continue
        if err.retry not in ("yes", "same_key") or retries == 2:
            if ambiguous and err.charged is False:
                err.charged = None  # an earlier attempt may still finish on the server
            raise err
        sleep(_wait(err.retry_after, 2.0 ** retries))
        retries += 1


def _wait(value: Any, default: float) -> float:
    try:
        return min(max(float(value), 0.0), 30.0)
    except (TypeError, ValueError):
        return default


def load_key() -> str:
    """OKDATA_API_KEY from the environment, else from a .env file in this folder or the current one."""
    key = os.environ.get("OKDATA_API_KEY", "").strip()
    for env in (Path.cwd() / ".env", Path(__file__).resolve().parent / ".env"):
        if key or not env.is_file():
            continue
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "OKDATA_API_KEY":
                key = value.strip().strip("'\"")
    return key


def use_utf8() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace" if stream is sys.stderr else "strict")


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def usd(amount: Any) -> str:
    return f"${Decimal(str(amount or '0')).normalize():f}"


def beijing(iso: Optional[str]) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso


def cell(value: Any) -> Any:
    """Text that starts like a spreadsheet formula gets a leading ' so Excel shows it instead of running it."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def next_cursor(body: Dict[str, Any]) -> Optional[str]:
    return (body.get("page") or {}).get("next_cursor") or None


def needs_lookup(target: str) -> bool:
    t = target.strip()
    return not (VIDEO_ID.match(t) or VIDEO_IN_URL.search(t))


def video_id(ok: Okdata, target: str) -> str:
    """A video ID from an ID, a douyin.com link, or a share text / v.douyin.com short link (one lookup call)."""
    t = target.strip()
    if VIDEO_ID.match(t):
        return t
    found = VIDEO_IN_URL.search(t)
    if found:
        return found.group(1)
    link = ANY_LINK.search(t)
    if not link:
        raise ApiError("invalid_params", f"认不出抖音视频链接或 ID：{t[:60]!r}")
    return str(ok.call(VIDEO, url=link.group(0))["data"]["item"]["id"])


def row(vid: str, kind: str, c: Dict[str, Any], reply_to: str = "") -> Dict[str, Any]:
    author = c.get("author") or {}
    return {"video_id": vid, "type": kind, "comment_id": c.get("id"), "reply_to": c.get("parent_id") or reply_to,
            "published_at_beijing": beijing(c.get("published_at")), "published_at_utc": c.get("published_at"),
            "text": c.get("text"), "likes": c.get("likes"), "replies": c.get("replies") if kind == "comment" else None,
            "ip_location": c.get("ip_location"), "author_name": author.get("name"), "author_id": author.get("id")}


def comment_rows(ok: Okdata, vid: str, args: argparse.Namespace) -> Iterator[Dict[str, Any]]:
    """Top-level comments page by page, each once; with --replies, each comment's replies right after it."""
    cursor, page, threads, seen = None, 0, 0, set()
    while args.all or page < args.pages:
        body = ok.call(COMMENTS, id=vid, cursor=cursor)
        page += 1
        items = body["data"]["items"]
        fresh = [c for c in items if str(c.get("id")) not in seen]
        seen.update(str(c.get("id")) for c in fresh)
        repeated = f"（{len(items) - len(fresh)} 条和前面重复，已去掉）" if len(fresh) < len(items) else ""
        log(f"  评论第 {page} 页：{len(items)} 条{repeated}，扣费 {usd((body.get('meta') or {}).get('billing', {}).get('amount'))}")
        for c in fresh:
            yield row(vid, "comment", c)
            wanted = args.reply_threads is None or threads < args.reply_threads
            if args.replies and wanted and (c.get("replies") or 0) > 0:
                threads += 1
                yield from reply_rows(ok, vid, str(c.get("id")), args.reply_pages)
        cursor = next_cursor(body)
        if not cursor or (items and not fresh):  # a page with nothing new: stop paying for more
            return


def reply_rows(ok: Okdata, vid: str, comment_id: str, pages: int) -> Iterator[Dict[str, Any]]:
    cursor = None
    for _ in range(pages):
        body = ok.call(REPLIES, id=comment_id, post_id=vid, cursor=cursor)
        items = body["data"]["items"]
        log(f"    回复 {comment_id}：{len(items)} 条")
        for r in items:
            yield row(vid, "reply", r, reply_to=comment_id)
        cursor = next_cursor(body)
        if not cursor:
            return


class Masker:
    """--hide-names: commenters become 用户1, 用户2… and @mentions in the text become @某用户."""

    def __init__(self) -> None:
        self.names: Dict[str, str] = {}

    def __call__(self, r: Dict[str, Any]) -> Dict[str, Any]:
        label = self.names.setdefault(str(r.get("author_id") or r.get("author_name")), f"用户{len(self.names) + 1}")
        text = re.sub(r"@[^\s@:：,，]+", "@某用户", r.get("text") or "")
        return {**r, "author_name": label, "author_id": "", "text": text}


def save(rows: List[Dict[str, Any]], base: Path, xlsx: bool, as_json: bool) -> List[str]:
    base.parent.mkdir(parents=True, exist_ok=True)
    files = [str(base.with_suffix(".csv"))]
    with open(files[0], "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel opens the Chinese text correctly
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({k: cell(v) for k, v in r.items()} for r in rows)
    if as_json:
        files.append(str(base.with_suffix(".jsonl")))
        with open(files[-1], "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    if xlsx:
        try:
            from openpyxl import Workbook  # optional dependency
        except ImportError:
            log("  没装 openpyxl，跳过 Excel（pip install openpyxl）；CSV 用 Excel 也能直接打开")
            return files
        wb = Workbook()
        ws = wb.active
        ws.append(FIELDS)
        for r in rows:
            ws.append([r.get(k) for k in FIELDS])
            for c in ws[ws.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"  # stored as text: a comment starting with = stays a comment
        files.append(str(base.with_suffix(".xlsx")))
        wb.save(files[-1])
    return files


def read_targets(args: argparse.Namespace) -> List[str]:
    targets = list(args.videos)
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            targets += [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return targets


def parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="抖音评论批量导出成 CSV / Excel（okdata API，不用登录抖音）。Export Douyin comments to CSV or Excel.")
    p.add_argument("videos", nargs="*", help="视频链接、分享口令或视频 ID，可以给多个 / video links, share texts or IDs")
    p.add_argument("--file", help="一行一条视频的文本文件 / a file with one video per line")
    p.add_argument("--pages", type=int, default=5, help="每条视频读几页评论，每页约 20 条（默认 5）")
    p.add_argument("--all", action="store_true", help="读到最后一页，花费受 --budget 限制")
    p.add_argument("--replies", action="store_true", help="同时导出楼中楼回复 / also export replies")
    p.add_argument("--reply-pages", type=int, default=1, help="每条评论读几页回复，每页约 20 条（默认 1）")
    p.add_argument("--reply-threads", type=int, help="最多给几条评论拉回复（按评论顺序，默认不限）")
    p.add_argument("--out", default="out", help="输出目录（默认 out）")
    p.add_argument("--xlsx", action="store_true", help="另存 Excel（需要 openpyxl）")
    p.add_argument("--json", action="store_true", help="另存 JSON Lines")
    p.add_argument("--hide-names", action="store_true", help="评论者昵称换成 用户1、用户2…（分享导出结果前用）")
    p.add_argument("--budget", type=Decimal, default=Decimal("0.5"), help="这次最多花多少美元（默认 0.5）")
    p.add_argument("--dry-run", action="store_true", help="只看计划和最多花多少，不调用收费接口")
    args = p.parse_args(argv)
    if args.pages < 1 or args.reply_pages < 1 or (args.reply_threads is not None and args.reply_threads < 0):
        p.error("--pages 和 --reply-pages 至少是 1，--reply-threads 不能是负数")
    args.targets = read_targets(args)
    if not args.targets:
        p.error("给至少一条视频链接、分享口令或 ID，或者用 --file")
    return args


def plan(args: argparse.Namespace, caps: Dict[str, Decimal]) -> Decimal:
    """Print what the run will fetch and return the most it can cost (0 for the open-ended parts)."""
    n, lookups = len(args.targets), sum(needs_lookup(t) for t in args.targets)
    threads = args.reply_threads if args.replies and args.reply_threads is not None else 0
    most = caps[VIDEO] * lookups + caps[REPLIES] * n * threads * args.reply_pages
    most += Decimal("0") if args.all else caps[COMMENTS] * n * args.pages
    pages = "读到最后一页" if args.all else f"最多 {args.pages} 页评论（约 {args.pages * 20} 条）"
    extra = f" + {lookups} 次短链解析" if lookups else ""
    open_ended = args.all or (args.replies and args.reply_threads is None)
    cost = f"花费受 --budget {usd(args.budget)} 限制" if open_ended else f"最多 {usd(most)}"
    log(f"计划：{n} 条视频，每条{pages}{extra}；{cost}")
    if args.replies:
        which = "每条有回复的评论" if args.reply_threads is None else f"前 {args.reply_threads} 条有回复的评论"
        log(f"  --replies：{which}再读 {args.reply_pages} 页回复，每页 {usd(caps[REPLIES])}")
    return most


def main(argv: Optional[List[str]] = None) -> int:
    use_utf8()
    args = parse_args(argv)
    key = load_key()
    ok = Okdata(key, budget=args.budget)
    most = plan(args, ok.prices())
    over = most > args.budget
    if over:
        log(f"最多要 {usd(most)}，超过了 --budget {usd(args.budget)}：调大 --budget 或减少 --pages / --reply-threads")
    if args.dry_run:
        return 3 if over else 0
    if not key:
        log(f"还没有 Key：到 {SIGN_UP} 注册，新注册的账户一般自带 $0.20 试用额度。")
        log("拿到后 export OKDATA_API_KEY=okd_...（或写进 .env），再跑同一条命令。")
        return 2
    if over:
        return 3
    mask = Masker() if args.hide_names else None
    stopped: Optional[ApiError] = None
    for i, target in enumerate(args.targets, 1):
        log(f"[{i}/{len(args.targets)}] {target[:80]}")
        rows: List[Dict[str, Any]] = []
        vid = ""
        try:
            vid = video_id(ok, target)
            for r in comment_rows(ok, vid, args):
                rows.append(mask(r) if mask else r)
        except ApiError as err:
            if err.code in STOP_RUN:
                stopped = err
            else:
                log(f"  跳过：{err}（扣费：{'是' if err.charged else '未知' if err.charged is None else '否'}）")
        if rows:
            files = save(rows, Path(args.out) / vid, args.xlsx, args.json)
            n_reply = sum(r["type"] == "reply" for r in rows)
            log(f"  评论 {len(rows) - n_reply} 条，回复 {n_reply} 条，存到 {', '.join(files)}")
        if stopped:
            break
    if stopped:
        log(f"停下了：{stopped}；已经拿到的已存好")
    balance = f"，余额 {usd(ok.balance)}" if ok.balance is not None else ""
    log(f"调用 {ok.calls} 次，共扣费 {usd(ok.spent)}{balance}。")
    return 1 if stopped and stopped.code != "budget_reached" else 0


if __name__ == "__main__":
    sys.exit(main())
