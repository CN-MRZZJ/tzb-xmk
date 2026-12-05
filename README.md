# tzb-xmk

挑战杯「人才项目库」(`xmk.tiaozhanbei.net`) 检索与批量抓取工具 / agent skill。

站点对外是纯服务端渲染 HTML，且被 **Anubis v1.27 工作量证明门禁**保护（普通 HTTP 请求只会拿到
“Making sure you're not a bot”）。本项目用纯 Python 实现了 PoW 求解，无需浏览器：

- `sha256(randomData + str(nonce))` 前 `difficulty` 位十六进制为 0（当前难度 4，几十毫秒）
- 解出的 auth cookie 有效期约 **7 天**，落盘缓存、失效自动重解
- 之后就能像普通站点一样按页抓取、筛选、导出

实测数据规模：项目库 **54 398** 条（2 720 页）、人才库 **21 307** 条，每页 20 条。

## 安装

```bash
python -m pip install requests beautifulsoup4
git clone https://github.com/CN-MRZZJ/tzb-xmk.git
cd tzb-xmk
```

作为 agent skill 使用时，把整个目录放进 skills 目录即可（`SKILL.md` 已含 frontmatter）：

```bash
# Linux / macOS
cp -r tzb-xmk ~/.claude/skills/
# 本机 DSH / Codex 风格布局
cp -r tzb-xmk ~/.agents/skills/
```

## 快速开始

```bash
# 1) 过门禁并缓存 cookie（首次；之后 7 天免解）
python scripts/xmk.py pow

# 2) 关键词搜索 / 条件筛选
python scripts/xmk.py search 无人机 --pages 2
python scripts/xmk.py list --level nation --award prize_grand --year 2023 --pages -1

# 3) 详情、人才库、导出
python scripts/xmk.py detail 665 6938
python scripts/xmk.py talent --talent-category talent_a --pages 1
python scripts/xmk.py list --level nation --award prize_grand --pages -1 --csv grand.csv

# 4) 全量落盘（可分批断点续抓）
python scripts/xmk.py dump --out ./xmk_dump --start-page 1 --max-pages 500 --delay 0.6
python scripts/xmk.py dump --out ./xmk_dump --with-detail --detail-limit 200 --workers 4

# 自检（解锁 / 列表 / 搜索 / 人才库 / 详情 共 7 项）
python scripts/xmk.py selftest
```

## 命令一览

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `pow` | 过 Anubis，缓存 cookie，打印有效期与总量 | `--delay` `--quiet` |
| `list` | 项目库列表 / 筛选 | `--page --pages`（`-1` = 直到末页）+ 全部筛选参数 |
| `search <词>` | 关键词搜索（等价 `list --keyword`） | `--pages -1` |
| `talent` | 人才库列表 | `--talent-category` + 其余筛选 |
| `detail <id...>` | 项目 / 人才详情（可传完整 URL） | `--json --csv --jsonl` |
| `filters` | 打印筛选代码枚举表 | — |
| `dump` | 列表全量 jsonl，可选并发抓详情 | `--out --max-pages --with-detail --workers` |
| `selftest` | 7 项自检 | — |

筛选参数：`--keyword/-k`、`--match-key`（届次）、`--year`、`--level`（nation/province/school）、
`--category`、`--judgement`（学科二级类）、`--award`、`--transform`（转化情况）、`--province`、
`--talent-category`。完整代码表见 [`references/filters.json`](references/filters.json)。

输出：`--json`、`--jsonl FILE`（追加）、`--csv FILE`、`--count-only`。

## 输出字段

- 列表项：`id, title, school, award, year, session, level, thumb, url`
- 人才列表项：`id, name, school, talent_category, title, award, session, level, url`
- 详情：`id, type(project|talent), title, school, award, tags[], fields{}, intro, contact_published, related[], url`
  - 项目 `fields`：比赛名称 / 参赛年份 / 比赛级别 / 参赛类别 / 获奖情况 / 大类 / 小类 / 简介
  - 人才 `fields`：参赛项目 / 比赛名称 / 参赛年份 / 比赛级别 / 参赛类别 / 获奖情况 / 现职务 / 主要事迹 / 人才类型

## 已知边界

- **联系方式拿不到**：站点对全部项目只返回“暂未公开”，`contact_published` 恒为 `false`。
- **没有学校筛选参数**：`school` / `university` 会被忽略；按高校统计请拉列表后本地过滤。
- **关键词搜索只匹配项目名 / 人才姓名**：搜校名会得到 0 条；搜索视图也不返回总数。
- **无排序参数**：`sort` / `order` 无效，顺序由站点默认权重决定。
- **每页固定 20 条**，`per_page` / `page_size` 无效；`page` 越界返回末页而不报错。
- 站点为国赛官网，请保持礼貌抓取：默认 0.5 s 间隔 + 抖动，详情并发默认 4。

## 文档

- [`SKILL.md`](SKILL.md) — skill 说明：触发场景、工作流、踩坑、排错
- [`references/site-map.md`](references/site-map.md) — 端点、Anubis 协议细节、HTML 选择器、字段字典
- [`references/filters.json`](references/filters.json) — 筛选代码枚举

## 免责声明

仅供学习、研究与选题调研使用。请遵守站点服务条款与 robots 约定，控制请求频率；
抓取所得数据的版权归原权利人所有。作者不对使用者的行为负责。

## License

MIT
