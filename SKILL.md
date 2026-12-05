---
name: tzb-xmk
version: 1.0.0
description: |
  挑战杯「人才项目库」(xmk.tiaozhanbei.net) 检索与批量抓取。可用纯 Python 自动通过站点
  Anubis 工作量证明门禁，按届次/年份/级别/类别/奖项/省份/转化情况/关键词筛选项目，
  查询项目详情（简介、大类小类、联系方式是否公开），以及抓取人才库（姓名/高校/人才类型）。
  触发场景:
  (1) 用户要查挑战杯项目、获奖作品、某校/某届/某类别的参赛项目
  (2) 用户要按关键词搜挑战杯作品库，或统计历年特等奖/金奖分布
  (3) 用户要批量导出 xmk.tiaozhanbei.net 的项目/人才数据（CSV/JSONL）
  (4) 用户要做挑战杯选题调研、竞品项目分析、高校获奖对比
  触发词: 挑战杯, 项目库, 人才项目库, xmk, tiaozhanbei, 挑战杯项目, 课外学术科技作品竞赛,
  获奖作品查询, 挑战杯选题
---

# 挑战杯人才项目库检索（xmk.tiaozhanbei.net）

站点数据：项目库 **54398** 条、人才库 **21307** 条，全部为服务端渲染 HTML，每页 20 条。
入口页 `https://xmk.tiaozhanbei.net/project/list/project/`，被 **Anubis v1.27** 工作量证明门禁保护
（普通 HTTP 请求只会拿到 "Making sure you're not a bot"）。本 skill 的脚本已内置求解器，
一次解锁后 cookie 有效期约 **7 天**，缓存在 `~/.cache/xmk/cookies.json`。

## 依赖

```bash
python -m pip install requests beautifulsoup4
```

## 三步上手

```bash
# 1) 解锁并验证（首次必跑；之后 7 天内复用 cookie）
python scripts/xmk.py pow

# 2) 检索：关键词 / 筛选 / 组合
python scripts/xmk.py search 无人机 --pages 2
python scripts/xmk.py list --level nation --award prize_grand --year 2023 --pages -1

# 3) 详情 / 导出
python scripts/xmk.py detail 665 6938
python scripts/xmk.py dump --level nation --award prize_grand --out ./xmk_dump --with-detail
```

## 命令一览

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `pow` | 过 Anubis，缓存 cookie，打印有效期与总数 | `--delay` `--quiet` |
| `list` | 项目库列表/筛选 | `--page --pages`（`-1`=直到末页）+ 全部筛选参数 |
| `search <词>` | 关键词搜索（等价 `list --keyword`） | `--pages -1` 抓全 |
| `talent` | 人才库列表 | `--talent-category` + 其余筛选 |
| `detail <id...>` | 项目/人才详情（支持传完整 URL） | `--json --csv --jsonl` |
| `filters` | 打印筛选代码枚举表（离线读 `references/filters.json`） | — |
| `dump` | 全量落盘列表 jsonl，可选并发抓详情 | `--out --max-pages --with-detail --workers` |
| `selftest` | 自检 5 项：解锁/列表/搜索/人才库/详情 | — |

输出开关（`list`/`search`/`talent`/`detail`）：`--json`、`--jsonl FILE`（追加）、`--csv FILE`、`--count-only`。

## 筛选参数（完整代码表见 `references/filters.json`）

| CLI 参数 | URL 参数 | 例子 |
| --- | --- | --- |
| `--keyword/-k` | `keyword` | `无人机`、`人工智能` |
| `--match-key` | `match_key` | `tzb_tech_19`（第19届科技作品赛）、`tzb_inno_14`（第14届创业计划赛） |
| `--year` | `match_year` | `2019`…`2026` |
| `--level` | `match_level` | `nation` 国赛 / `province` 省赛 / `school` 校赛 |
| `--category` | `match_category` | `tzb_tech_main`、`tzb_inno_main`、`tzb_tech_ai`、`tzb_tech_black`、`tzb_tech_red`、`tzb_tech_jbgs`、`other` |
| `--judgement` | `judgement_category` | `t_main_a`…`t_main_j`（学科）、`i_main_a`…（创业类）、`t_ai_yy_a`…（AI+ 专项） |
| `--award` | `award` | `prize_grand` 特等奖、`prize_first` 一等奖、`medal_gold` 金奖、`no_award` 未获奖… |
| `--transform` | `project_transform` | `trans_a`…`trans_f`、`trans_z` 未转化 |
| `--province` | `province_key` | `BJ` `ZJ` `GD` … 32 个（含 `BN` 兵团） |
| `--talent-category` | `talent_category` | `talent_a` 青年科技人才、`talent_b` 杰出校友、`talent_s` 在读学生… |

筛选可任意组合，服务端按 AND 生效（例：`--level nation --award prize_grand --year 2023 --category tzb_tech_main`）。

## 字段

**列表项**：`id, title, school, award, year, session(如"第十八届"), level, thumb, url`
**人才列表项**：`id, name, school, talent_category, title(参赛项目), award, session, level, url`
**详情**：`id, type(project|talent), title, school, award, tags[], fields{}, intro, contact_published, related[], url`
- `type=project` 时 `fields` 键：比赛名称 / 参赛年份 / 比赛级别 / 参赛类别 / 获奖情况 / 大类 / 小类 / 简介
- `type=talent` 时 `fields` 键：参赛项目 / 比赛名称 / 参赛年份 / 比赛级别 / 参赛类别 / 获奖情况 / 现职务 / 主要事迹 / 人才类型
- 联系方式：站点只返回"暂未公开"，`contact_published` 恒为 `false`（不要承诺能拿到电话/邮箱）

## 站点机制要点（踩坑前先看这里）

1. **Anubis 门禁**：challenge 内嵌在受限页面的 `<script id="anubis_challenge">` 里，
   PoW 算法为 `sha256(randomData + str(nonce))` 前 `difficulty` 位十六进制为 0（当前 difficulty=4，几十毫秒可解）。
   求解后 GET `/.within.website/x/cmd/anubis/api/pass-challenge?id&response&nonce&redir&elapsedTime`
   拿到 `techaro.lol-anubis-auth-*` cookie。**没有** `api/make-challenge` 端点（会 404）。
   `/project/` 首页可能不在门禁范围，别拿它判断是否已解锁；用 `/project/list/project/?page=1`。
2. **cookie 7 天**：auth cookie 的 `exp` 约为签发后 604800 秒。脚本自动落盘并复用，过期后自动重解。
3. **每页固定 20 条，不能改**：`per_page`/`page_size` 参数被忽略。翻页只认 `?page=N`。
4. **越界页**：`page` 超过末页时返回末页数据（不报错），所以必须靠 `total` 或 `last_page` 判断结束。
5. **关键词搜索是另一套视图**：不返回总数、无"共 N 项"，且**只匹配项目名称/人才姓名**——
   `keyword=清华` 返回 0 条，查学校请用列表数据本地过滤或 `province_key`。
   搜索页分页链接形如 `?page=2&keyword=管道`，可正常翻页；越界返回空列表（终止条件）。
6. **没有排序参数**：`sort`/`order` 无效，顺序由站点默认权重决定（首页多为特等奖/名校）。
7. **没有 JSON API**：全部 SSR HTML，任何 `/api/...` 猜测都是 404。
8. **详情 URL 空间共享**：`/project/{id}/` 既可能是项目也可能是人才，靠页面 section 区分
   （项目有"基础信息"+"联系方式"，人才有"参赛信息"）。
9. **礼貌抓取**：默认 `--delay 0.5`（+随机抖动），并发 `--workers 4`，别用几十线程；站点是国赛官网。
   全量 2720 页列表在 0.5s 间隔下约 25–30 分钟；全量 54398 条详情在 4 并发下需数小时，
   先按筛选缩小范围再抓详情。

## 典型工作流

**1. 某高校某届获奖盘点**（学校无筛选参数，列表页本地过滤）

```bash
python scripts/xmk.py list --match-key tzb_tech_18 --level nation --pages -1 --json > g18.json
python -c "import json;d=json.load(open('g18.json'));print([x for x in d if x['school']=='东北大学'])"
```

**2. 特等奖选题趋势（近三届）**

```bash
for y in 2021 2023 2025; do
  python scripts/xmk.py list --level nation --award prize_grand --year $y --pages -1 \
    --jsonl "grand_$y.jsonl" --quiet
done
```

**3. 关键词深度调研**

```bash
python scripts/xmk.py search 大模型 --pages -1 --json > hit.json
python -c "import json;[print(x['id'],x['title']) for x in json.load(open('hit.json'))]" \
  | head -30
python scripts/xmk.py detail 226009 --json
```

**4. 全量落盘（分批、可断点）**

```bash
python scripts/xmk.py dump --out ./xmk_dump --start-page 1 --max-pages 500 --delay 0.6
python scripts/xmk.py dump --out ./xmk_dump --start-page 501 --max-pages 500 --delay 0.6
# 列表齐了再按需附带详情
python scripts/xmk.py dump --out ./xmk_dump --with-detail --detail-limit 200 --workers 4
```

## 排错

| 现象 | 处理 |
| --- | --- |
| 输出 `anubis re-challenge` 后失败 | 删 `~/.cache/xmk/cookies.json` 重跑 `pow`；公司网络/VPN 出口 IP 变化会触发重新挑战 |
| 全是 `Making sure you're not a bot` | 说明 cookie 未写入：确认 `~/.cache/xmk` 可写，或 `XMK_CACHE=<dir>` 指定目录 |
| 详情 `fields` 为空 | 该 id 可能是已下架/人才页结构变化 —— 先 `selftest` 确认解析器有效 |
| 请求 429/5xx | 调大 `--delay`（1.0–2.0），降 `--workers` 到 2 |
| 结果突然变少 | 站点可能改了筛选代码，跑 `python scripts/xmk.py filters` 重新对齐 `references/filters.json` |

## 文件

- `scripts/xmk.py` — 全部实现（Anubis 求解、会话、解析、CLI）
- `references/site-map.md` — 端点、HTML 选择器、字段字典、Anubis 协议细节
- `references/filters.json` — 筛选代码枚举（在线重新生成：`python scripts/xmk.py filters`，缓存文件缺失时自动抓取）
