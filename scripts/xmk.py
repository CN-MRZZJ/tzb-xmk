#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挑战杯「人才项目库」(xmk.tiaozhanbei.net) 检索与抓取客户端。

站点是纯服务端渲染 HTML + Anubis 工作量证明门禁，本脚本用纯 Python 完成：
  1. 解析页面内嵌的 anubis_challenge JSON
  2. 本地爆破 sha256(randomData + nonce) 满足 difficulty 前导十六进制零
  3. GET /.within.website/x/cmd/anubis/api/pass-challenge 换 7 天有效的 auth cookie
  4. cookie 落盘复用，失效时自动重新解锁

命令：pow / list / search / talent / detail / filters / dump / selftest
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import sys
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable

# 本机 requests/urllib3 版本不匹配时会刷 RequestsDependencyWarning，属噪音
warnings.filterwarnings("ignore")

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("需要 requests：pip install requests beautifulsoup4")

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover
    sys.exit("需要 beautifulsoup4：pip install beautifulsoup4")

BASE = "https://xmk.tiaozhanbei.net"
LIST_PATH = "/project/list/project/"
TALENT_PATH = "/project/list/talent/"
PAGE_SIZE = 20
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CACHE_DIR = Path(os.environ.get("XMK_CACHE", Path.home() / ".cache" / "xmk"))
COOKIE_FILE = CACHE_DIR / "cookies.json"
SKILL_DIR = Path(__file__).resolve().parent
FILTER_FILE = SKILL_DIR.parent / "references" / "filters.json"

FILTER_KEYS = {
    "match_key": "届次代码",
    "match_year": "参赛年份",
    "match_level": "比赛级别",
    "match_category": "比赛类别",
    "judgement_category": "二级类别",
    "award": "获奖情况",
    "project_transform": "转化情况",
    "province_key": "省份",
    "talent_category": "人才类型",
    "keyword": "关键词",
}

_print_lock = threading.Lock()


def log(*parts: Any) -> None:
    with _print_lock:
        print(*parts, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# Anubis 工作量证明
# --------------------------------------------------------------------------- #
def solve_challenge(random_data: str, difficulty: int) -> tuple[str, int]:
    """sha256(randomData + str(nonce)) 需有 difficulty 个十六进制前导 0。"""
    half, odd = difficulty // 2, difficulty % 2
    nonce = 0
    while True:
        digest = hashlib.sha256((random_data + str(nonce)).encode()).hexdigest()
        raw = bytes.fromhex(digest)
        if raw[:half] == b"\x00" * half and (not odd or raw[half] >> 4 == 0):
            return digest, nonce
        nonce += 1


CHALLENGE_RE = re.compile(
    r'<script id="anubis_challenge" type="application/json">(.*?)</script>', re.S
)


def is_challenge(html: str) -> bool:
    return "anubis_challenge" in html or "Making sure you&#39;re not a bot" in html


class XmkClient:
    """带 Anubis 解锁、cookie 复用、限速与重试的会话封装。"""

    def __init__(self, delay: float = 0.5, timeout: int = 30, quiet: bool = False) -> None:
        self.delay = delay
        self.timeout = timeout
        self.quiet = quiet
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": BASE + "/project/",
            }
        )
        self._lock = threading.Lock()
        self._last = 0.0
        self._load_cookies()

    # -- cookie 持久化 -------------------------------------------------------
    def _load_cookies(self) -> None:
        if not COOKIE_FILE.exists():
            return
        try:
            jar = json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        for item in jar:
            self.session.cookies.set(
                item["name"], item["value"], domain=item.get("domain"), path=item.get("path", "/")
            )

    def save_cookies(self) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        jar = [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain,
                "path": c.path,
                "expires": c.expires,
            }
            for c in self.session.cookies
        ]
        COOKIE_FILE.write_text(json.dumps(jar, ensure_ascii=False, indent=1), encoding="utf-8")

    def cookie_expiry(self) -> float | None:
        for c in self.session.cookies:
            if "anubis-auth" in c.name:
                return c.expires
        return None

    # -- 限速 ---------------------------------------------------------------
    def _throttle(self) -> None:
        with self._lock:
            wait = self.delay + random.uniform(0, self.delay * 0.4)
            elapsed = time.time() - self._last
            if elapsed < wait:
                time.sleep(wait - elapsed)
            self._last = time.time()

    # -- 解锁 ---------------------------------------------------------------
    def unlock(self, path: str = LIST_PATH + "?page=1") -> None:
        url = BASE + path
        resp = self.session.get(url, timeout=self.timeout)
        if not is_challenge(resp.text):
            # 部分入口（如 /project/ 首页）不在门禁范围，换一个必然受保护的列表页确认
            resp = self.session.get(BASE + LIST_PATH + "?page=1", timeout=self.timeout)
            if not is_challenge(resp.text):
                self.save_cookies()
                return
        m = CHALLENGE_RE.search(resp.text)
        if not m:
            raise RuntimeError("页面含 Anubis 门禁但未找到 challenge JSON，站点结构可能已变")
        payload = json.loads(m.group(1))
        challenge, rules = payload["challenge"], payload["rules"]
        t0 = time.time()
        digest, nonce = solve_challenge(challenge["randomData"], int(rules["difficulty"]))
        elapsed = int((time.time() - t0) * 1000)
        resp = self.session.get(
            BASE + "/.within.website/x/cmd/anubis/api/pass-challenge",
            params={
                "id": challenge["id"],
                "response": digest,
                "nonce": nonce,
                "redir": path,
                "elapsedTime": elapsed,
            },
            headers={"Referer": url},
            timeout=self.timeout,
        )
        if not self.quiet:
            log(f"[xmk] Anubis PoW difficulty={rules['difficulty']} nonce={nonce} {elapsed}ms")
        if resp.status_code >= 400:
            raise RuntimeError(f"Anubis pass-challenge 失败 HTTP {resp.status_code}")
        self.save_cookies()

    # -- 请求 ---------------------------------------------------------------
    def get(self, path: str, params: dict[str, Any] | None = None, retries: int = 3) -> str:
        url = BASE + path
        last_err: Exception | None = None
        for attempt in range(retries):
            self._throttle()
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(2.0 * (attempt + 1))
                last_err = RuntimeError(f"HTTP {resp.status_code}")
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code} for {resp.url}")
            if is_challenge(resp.text):
                # cookie 过期/被吊销：重新解锁后再试
                self.unlock()
                last_err = RuntimeError("anubis re-challenge")
                continue
            return resp.text
        raise RuntimeError(f"请求失败 {url} {params}: {last_err}")

    # -- 业务接口 -----------------------------------------------------------
    def list_page(self, params: dict[str, Any], talent: bool = False) -> dict[str, Any]:
        html = self.get(TALENT_PATH if talent else LIST_PATH, params)
        return parse_talent_list(html) if talent else parse_project_list(html, params)

    def detail(self, pid: str | int) -> dict[str, Any]:
        html = self.get(f"/project/{pid}/")
        return parse_detail(html, pid)


# --------------------------------------------------------------------------- #
# HTML 解析
# --------------------------------------------------------------------------- #
def _text(node: Any) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def _tds(tr: Any) -> list[str]:
    return [_text(td) for td in tr.find_all("td")]


def parse_project_list(html: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[dict[str, Any]] = []
    for tr in soup.select("tr[data-xmk-project-favorite-list-item]"):
        link = tr.find("a", href=re.compile(r"^/project/\d+/"))
        if not link:
            continue
        cells = _tds(tr)
        img = tr.find("img")
        rows.append(
            {
                "id": re.search(r"/project/(\d+)/", link["href"]).group(1),
                "title": _text(link),
                "school": cells[1] if len(cells) > 1 else "",
                "award": cells[2] if len(cells) > 2 else "",
                "year": cells[3] if len(cells) > 3 else "",
                "session": cells[4] if len(cells) > 4 else "",
                "level": cells[5] if len(cells) > 5 else "",
                "thumb": (img.get("src") if img else "") or "",
                "url": BASE + link["href"],
            }
        )
    total_node = soup.select_one("[data-xmk-project-favorite-result-count]")
    total = int(re.sub(r"[^\d]", "", total_node.get_text())) if total_node else None
    page_nums = [
        int(m.group(1))
        for a in soup.select('a[aria-label^="page "]')
        if (m := re.search(r"page (\d+)", a.get("aria-label", "")))
    ]
    return {
        "params": params or {},
        "total": total,                      # 关键词搜索模式下站点不返回总数 → None
        "count": len(rows),
        "last_page": max(page_nums) if page_nums else None,
        "has_next": bool(soup.select_one('a[aria-label="next page"]')),
        "items": rows,
    }


def parse_talent_list(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[dict[str, Any]] = []
    table = soup.find("table")
    if table is None:
        return {"params": {}, "total": None, "count": 0, "items": []}
    body = table.find("tbody")
    for tr in (body.find_all("tr") if body else []):
        link = tr.find("a", href=re.compile(r"^/project/\d+/"))
        cells = _tds(tr)
        if not link or len(cells) < 4:
            continue
        rows.append(
            {
                "id": re.search(r"/project/(\d+)/", link["href"]).group(1),
                "name": cells[0],
                "school": cells[1],
                "talent_category": cells[2],
                "title": cells[3],
                "award": cells[4] if len(cells) > 4 else "",
                "session": cells[5] if len(cells) > 5 else "",
                "level": cells[6] if len(cells) > 6 else "",
                "url": BASE + link["href"],
            }
        )
    total_node = soup.select_one("[data-xmk-project-favorite-result-count]")
    total = int(re.sub(r"[^\d]", "", total_node.get_text())) if total_node else None
    if total is None:
        m = re.search(r"共\s*<span[^>]*>([\d,]+)</span>\s*项", html)
        total = int(m.group(1).replace(",", "")) if m else None
    return {"params": {}, "total": total, "count": len(rows), "items": rows}


def _section_fields(soup: Any, heading: str) -> dict[str, str]:
    """提取某个 <h2> 标题 section 下所有 <h3>/<p> 键值对。"""
    out: dict[str, str] = {}
    for section in soup.find_all("section"):
        h2 = section.find("h2")
        if h2 is None or _text(h2) != heading:
            continue
        for block in section.find_all("div"):
            h3, p = block.find("h3"), block.find("p")
            if h3 is None or p is None:
                continue
            key, val = _text(h3), _text(p)
            if not key and val == "暂未公开":
                out.setdefault("_unpublished", "暂未公开")
                continue
            if key and key not in out:
                out[key] = val
    return out


def parse_detail(html: str, pid: str | int) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _text(h1) if h1 else ""

    school = ""
    if h1 is not None:
        holder = h1.find_parent("section") or h1.parent
        if holder is not None:
            for span in holder.find_all("span", class_=re.compile("font-semibold")):
                txt = _text(span)
                if txt:
                    school = txt
                    break

    tags = [
        _text(d)
        for d in soup.find_all("div", class_=re.compile(r"bg-gray-100\s+rounded-\[3px\]"))
    ]

    info = _section_fields(soup, "基础信息")          # 项目详情
    talent_info = _section_fields(soup, "参赛信息")    # 人才详情
    contact = _section_fields(soup, "联系方式")
    kind = "talent" if talent_info else "project"

    fields = dict(talent_info or info)
    fields.pop("_unpublished", None)

    related = []
    for a in soup.find_all("a", href=re.compile(r"^/project/\d+/")):
        h3 = a.find("h3")
        if h3 is None:
            continue
        box = a.find("div", class_=re.compile("text-secondary"))
        related.append({"id": re.search(r"/project/(\d+)/", a["href"]).group(1), "title": _text(h3)})
        if len(related) >= 10:
            break

    return {
        "id": str(pid),
        "type": kind,
        "title": title,
        "school": school,
        "award": fields.get("获奖情况", ""),
        "tags": [t for t in tags if t],
        "fields": fields,
        "intro": fields.get("简介", "") or fields.get("主要事迹", ""),
        "contact_published": contact.get("_unpublished") != "暂未公开",
        "related": related[:5],
        "url": f"{BASE}/project/{pid}/",
    }


# --------------------------------------------------------------------------- #
# 输出
# --------------------------------------------------------------------------- #
COLS = {
    "project": ["id", "title", "school", "award", "year", "session", "level"],
    "talent": ["id", "name", "school", "talent_category", "title", "award", "session"],
}


def print_rows(rows: Iterable[dict[str, Any]], kind: str = "project") -> None:
    cols = COLS[kind]
    header = " | ".join(cols)
    log(header)
    log("-" * min(len(header) * 2, 120))
    for r in rows:
        print(" | ".join(str(r.get(c, "")).replace("\n", " ") for c in cols))


def write_csv(rows: list[dict[str, Any]], path: Path, kind: str) -> None:
    cols = COLS[kind]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# 命令实现
# --------------------------------------------------------------------------- #
def build_params(args: argparse.Namespace) -> dict[str, Any]:
    mapping = {
        "match_key": getattr(args, "match_key", None),
        "match_year": getattr(args, "match_year", None),
        "match_level": getattr(args, "match_level", None),
        "match_category": getattr(args, "match_category", None),
        "judgement_category": getattr(args, "judgement_category", None),
        "award": getattr(args, "award", None),
        "project_transform": getattr(args, "project_transform", None),
        "province_key": getattr(args, "province_key", None),
        "talent_category": getattr(args, "talent_category", None),
        "keyword": getattr(args, "keyword", None),
    }
    return {k: v for k, v in mapping.items() if v}


def cmd_pow(args: argparse.Namespace) -> int:
    client = XmkClient(delay=args.delay, quiet=args.quiet)
    client.unlock()
    exp = client.cookie_expiry()
    if exp:
        log(f"[xmk] cookie 有效期至 {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(exp))}")
    log(f"[xmk] cookie 缓存: {COOKIE_FILE}")
    res = client.list_page({"page": 1})
    print(json.dumps({"total": res["total"], "count": res["count"]}, ensure_ascii=False))
    return 0


def collect_list(args: argparse.Namespace, talent: bool = False) -> list[dict[str, Any]]:
    client = XmkClient(delay=args.delay, quiet=args.quiet)
    params = build_params(args)
    start = getattr(args, "page", 1) or 1
    want = getattr(args, "pages", 1) or 1
    collected: list[dict[str, Any]] = []

    total = None
    page = start
    fetched = 0
    while True:
        if want > 0 and fetched >= want:
            break
        res = client.list_page({**params, "page": page}, talent=talent)
        if total is None:
            total = res["total"]
        if not res["items"]:
            break
        collected.extend(res["items"])
        fetched += 1
        if not args.quiet:
            log(f"[xmk] page {page}: {res['count']} 条" + (f" / 共 {total}" if total else ""))
        last = res.get("last_page")
        if last and page >= last:
            break
        if want < 0:
            if not res["items"]:
                break
            if total and page * PAGE_SIZE >= total:
                break
        page += 1
    return collected


def _emit(args: argparse.Namespace, rows: list[dict[str, Any]], kind: str) -> int:
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif args.csv:
        write_csv(rows, Path(args.csv), kind)
        log(f"[xmk] 已写入 {args.csv}（{len(rows)} 条）")
    elif args.jsonl:
        write_jsonl(rows, Path(args.jsonl))
        log(f"[xmk] 已追加 {args.jsonl}（{len(rows)} 条）")
    else:
        print_rows(rows, kind)
    if args.count_only:
        print(len(rows))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    rows = collect_list(args, talent=False)
    return _emit(args, rows, "project")


def cmd_talent(args: argparse.Namespace) -> int:
    rows = collect_list(args, talent=True)
    return _emit(args, rows, "talent")


def cmd_detail(args: argparse.Namespace) -> int:
    client = XmkClient(delay=args.delay, quiet=args.quiet)
    out = []
    for pid in args.ids:
        pid = pid.strip().rstrip("/")
        pid = pid.split("/")[-1]
        item = client.detail(pid)
        out.append(item)
        if not args.json:
            print(f"=== [{item['type']}] {item['title']} (id={item['id']})")
            print(f"    院校: {item['school']}  奖项: {item['award']}")
            if item["tags"]:
                print(f"    标签: {' / '.join(item['tags'])}")
            for k, v in item["fields"].items():
                if k == "简介":
                    continue
                print(f"    {k}: {v}")
            if item["intro"]:
                print(f"    简介/事迹: {item['intro'][:400]}")
            print(f"    联系方式公开: {'是' if item['contact_published'] else '否'}")
            print(f"    URL: {item['url']}")
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    elif args.jsonl:
        write_jsonl(out, Path(args.jsonl))
    if args.csv:
        flat = [{**{k: v for k, v in it.items() if k not in ("fields", "tags", "related")},
                 **it["fields"]} for it in out]
        write_csv(flat, Path(args.csv), "project")
    return 0


def cmd_filters(args: argparse.Namespace) -> int:
    if FILTER_FILE.exists():
        print(FILTER_FILE.read_text(encoding="utf-8"))
        return 0
    client = XmkClient(delay=args.delay, quiet=args.quiet)
    data = scrape_filters(client)
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


def scrape_filters(client: XmkClient) -> dict[str, Any]:
    html = client.get(LIST_PATH)
    out: dict[str, dict[str, str]] = {}
    for m in re.finditer(
        r'<a href="/project/list/project/\?([a-z_]+)=([^"&]+)"[^>]*>\s*([^<]+?)\s*</a>', html
    ):
        if m.group(1) == "page":
            continue
        out.setdefault(m.group(1), {})[m.group(2)] = m.group(3).strip()
    thtml = client.get(TALENT_PATH)
    t: dict[str, dict[str, str]] = {}
    for m in re.finditer(
        r'<a href="/project/list/talent/\?([a-z_]+)=([^"&]+)"[^>]*>\s*([^<]+?)\s*</a>', thtml
    ):
        if m.group(1) == "page":
            continue
        t.setdefault(m.group(1), {})[m.group(2)] = m.group(3).strip()
    return {"project": out, "talent": t}


def cmd_dump(args: argparse.Namespace) -> int:
    """全量落盘：列表逐页写 jsonl，可选再抓详情。"""
    client = XmkClient(delay=args.delay, quiet=args.quiet)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    list_file = out_dir / ("talent_list.jsonl" if args.talent else "project_list.jsonl")
    list_file.write_text("", encoding="utf-8")

    params = build_params(args)
    total = None
    page = args.start_page
    seen: set[str] = set()
    while True:
        if args.max_pages and (page - args.start_page) >= args.max_pages:
            break
        res = client.list_page({**params, "page": page}, talent=args.talent)
        if total is None:
            total = res["total"]
            log(f"[xmk] 总计 {total} 条，约 {math.ceil((total or 0)/PAGE_SIZE)} 页")
        if not res["items"]:
            break
        write_jsonl(res["items"], list_file)
        seen.update(i["id"] for i in res["items"])
        if page % 20 == 0:
            log(f"[xmk] page {page} 累计 {len(seen)} 条")
        if res.get("last_page") and page >= res["last_page"]:
            break
        if total and page * PAGE_SIZE >= total:
            break
        page += 1
    log(f"[xmk] 列表完成：{len(seen)} 条 → {list_file}")

    if args.with_detail:
        ids = sorted(seen, key=lambda x: int(x))
        if args.detail_limit:
            ids = ids[: args.detail_limit]
        detail_file = out_dir / "detail.jsonl"
        detail_file.write_text("", encoding="utf-8")
        done = 0

        def work(pid: str) -> dict[str, Any] | None:
            local = XmkClient(delay=args.delay, quiet=True)
            local.session.cookies.update(client.session.cookies)
            try:
                return local.detail(pid)
            except Exception as exc:  # noqa: BLE001
                log(f"[xmk] detail {pid} 失败: {exc}")
                return None

        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {pool.submit(work, pid): pid for pid in ids}
            for fut in as_completed(futures):
                item = fut.result()
                if item:
                    with detail_file.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(item, ensure_ascii=False) + "\n")
                done += 1
                if done % 100 == 0:
                    log(f"[xmk] 详情 {done}/{len(ids)}")
        log(f"[xmk] 详情完成 → {detail_file}")
    return 0


def cmd_selftest(args: argparse.Namespace) -> int:
    client = XmkClient(delay=args.delay, quiet=False)
    ok = True

    def check(name: str, cond: bool, extra: str = "") -> None:
        nonlocal ok
        ok &= cond
        log(f"[{'PASS' if cond else 'FAIL'}] {name} {extra}")

    client.unlock()
    res = client.list_page({"page": 1})
    check("列表首页返回 20 条", res["count"] == PAGE_SIZE, f"count={res['count']}")
    check("浏览模式有总数", bool(res["total"]), f"total={res['total']}")
    first = res["items"][0]
    check("列表字段齐全", all(first.get(k) for k in ("id", "title", "school", "award", "level")))

    sres = client.list_page({"keyword": "管道"})
    check("关键词搜索有结果", sres["count"] > 0, f"count={sres['count']}")

    t = client.list_page({"page": 1}, talent=True)
    check("人才库返回数据", t["count"] > 0, f"count={t['count']} total={t['total']}")

    d = client.detail(first["id"])
    check("详情解析出标题与院校", bool(d["title"]) and bool(d["school"]), f"{d['title'][:20]}/{d['school']}")
    check("详情字段非空", bool(d["fields"]), f"keys={list(d['fields'])[:6]}")
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--delay", type=float, default=0.5, help="每次请求前的基础间隔秒数（默认 0.5）")
    p.add_argument("--quiet", action="store_true", help="不打印进度到 stderr")


def add_filters(p: argparse.ArgumentParser) -> None:
    p.add_argument("--keyword", "-k", help="关键词（站点只匹配项目名称/人才姓名，不匹配学校名）")
    p.add_argument("--match-key", help="届次代码，如 tzb_tech_19 / tzb_inno_14")
    p.add_argument("--year", dest="match_year", help="参赛年份，如 2023")
    p.add_argument("--level", dest="match_level", choices=["nation", "province", "school"], help="比赛级别")
    p.add_argument("--category", dest="match_category", help="比赛类别代码，如 tzb_tech_main")
    p.add_argument("--judgement", dest="judgement_category", help="二级类别代码，如 t_main_b")
    p.add_argument("--award", help="奖项代码，如 prize_grand / medal_gold")
    p.add_argument("--transform", dest="project_transform", help="转化情况代码，如 trans_f")
    p.add_argument("--province", dest="province_key", help="省份代码，如 BJ / ZJ")
    p.add_argument("--talent-category", dest="talent_category", help="人才类型代码，如 talent_a")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="xmk.py",
        description="挑战杯人才项目库 (xmk.tiaozhanbei.net) 检索工具：自动过 Anubis 工作量证明。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pow", help="解锁 Anubis 并缓存 cookie（7 天有效）")
    add_common(p)
    p.set_defaults(func=cmd_pow)

    p = sub.add_parser("list", help="项目库列表/筛选")
    add_filters(p)
    add_common(p)
    p.add_argument("--page", type=int, default=1, help="起始页（默认 1，每页 20 条）")
    p.add_argument("--pages", type=int, default=1, help="抓取页数（-1 = 直到最后一页）")
    p.add_argument("--json", action="store_true")
    p.add_argument("--jsonl", help="追加写入 jsonl 文件")
    p.add_argument("--csv", help="写入 CSV")
    p.add_argument("--count-only", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("search", help="关键词搜索（等价 list --keyword）")
    add_filters(p)
    add_common(p)
    p.add_argument("keyword_pos", nargs="?", help="关键词（位置参数）")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--pages", type=int, default=1, help="抓取页数（-1 = 直到空页）")
    p.add_argument("--json", action="store_true")
    p.add_argument("--jsonl")
    p.add_argument("--csv")
    p.add_argument("--count-only", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("talent", help="人才库列表/筛选")
    add_filters(p)
    add_common(p)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--pages", type=int, default=1, help="抓取页数（-1 = 直到最后一页）")
    p.add_argument("--json", action="store_true")
    p.add_argument("--jsonl")
    p.add_argument("--csv")
    p.add_argument("--count-only", action="store_true")
    p.set_defaults(func=cmd_talent)

    p = sub.add_parser("detail", help="项目/人才详情")
    p.add_argument("ids", nargs="+", help="项目 ID 或完整 URL")
    add_common(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("--jsonl")
    p.add_argument("--csv")
    p.set_defaults(func=cmd_detail)

    p = sub.add_parser("filters", help="打印筛选枚举表（代码 → 中文名）")
    add_common(p)
    p.set_defaults(func=cmd_filters)

    p = sub.add_parser("dump", help="全量落盘（列表 jsonl，可选并发抓详情）")
    add_filters(p)
    add_common(p)
    p.add_argument("--out", default="./xmk_dump", help="输出目录")
    p.add_argument("--talent", action="store_true", help="抓人才库而非项目库")
    p.add_argument("--start-page", type=int, default=1)
    p.add_argument("--max-pages", type=int, default=0, help="最多抓多少页（0 = 全部）")
    p.add_argument("--with-detail", action="store_true", help="同时抓详情")
    p.add_argument("--detail-limit", type=int, default=0, help="详情条数上限（0 = 全部）")
    p.add_argument("--workers", type=int, default=4, help="详情并发数（默认 4，勿调太高）")
    p.set_defaults(func=cmd_dump)

    p = sub.add_parser("selftest", help="自检：解锁、列表、搜索、人才库、详情")
    add_common(p)
    p.set_defaults(func=cmd_selftest)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "search" and getattr(args, "keyword_pos", None):
        args.keyword = args.keyword_pos
    if args.cmd == "search" and not getattr(args, "keyword", None):
        sys.exit("search 需要一个关键词")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        log(f"[xmk] 错误: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
