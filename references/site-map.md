# xmk.tiaozhanbei.net 站点地图与协议细节

抓取对象：挑战杯「人才项目库」，纯服务端渲染 HTML（无 JSON API），前端为 Tailwind + Alpine.js。
所有结论均来自 2026-12 实测（Anubis v1.27.0，站点静态资源版本 `2026.05.28a`）。

## 1. 端点清单

| 用途 | 请求 | 说明 |
| --- | --- | --- |
| 项目人才库首页 | `GET /project/` | 推荐位 + 入口；**不在 Anubis 门禁内**，不能用来判断登录态 |
| 项目库列表 | `GET /project/list/project/?page=N&...` | 每页 20 条，`?page` 从 1 开始 |
| 人才库列表 | `GET /project/list/talent/?page=N&...` | 每页 20 条 |
| 详情（项目/人才共用） | `GET /project/{id}/` | `id` 为纯数字 |
| Anubis 门禁页 | 任意受保护 URL 返回 | 含内嵌 challenge JSON |
| Anubis 兑换 | `GET /.within.website/x/cmd/anubis/api/pass-challenge` | 参数 `id` `response` `nonce` `redir` `elapsedTime` |
| Anubis 前端脚本 | `GET /.within.website/x/cmd/anubis/static/js/main.mjs` | 逻辑参考，不必运行 |
| Anubis sha256 worker | `GET .../static/js/worker/sha256-webcrypto.mjs` | 揭示 PoW 拼接方式 |

不存在的端点（实测 404 / 参数被忽略）：
`/.within.website/x/cmd/anubis/api/make-challenge`、`/api/*`、`per_page`、`page_size`、`sort`、`order`、`school`、`university`。

## 2. Anubis 工作量证明协议

受保护页面 HTML 内嵌：

```html
<script id="anubis_challenge" type="application/json">
{"rules":{"algorithm":"fast","difficulty":4},
 "challenge":{"id":"01a24631-...","method":"fast","randomData":"<128 hex>",
              "difficulty":4,"issuedAt":"...","policyRuleHash":"5b699ef8e5d00f7d",
              "metadata":{"User-Agent":"...","X-Real-Ip":"..."},"spent":false}}
</script>
```

求解（worker 源码实证）：`sha256_hex(randomData + decimal(nonce))` 需前 `difficulty` 个十六进制字符为 `0`
（即前 `difficulty//2` 个字节为 0，若 `difficulty` 为奇数再校验半个字节）。`nonce` 从 0 递增。

兑换：`GET /.within.website/x/cmd/anubis/api/pass-challenge?id=<challenge.id>&response=<hash>&nonce=<n>&redir=<path>&elapsedTime=<ms>`
→ 302 到 `redir`，并下发 cookie：

- `techaro.lol-anubis-auth-347ddb4a`（JWT，`exp - iat = 604800` → **7 天**）
- `techaro.lol-anubis-cookie-verification-347ddb4a`（30 分钟）

JWT payload 示例：`{"action":"CHALLENGE","challenge":"<uuid>","exp":...,"iat":...,"method":"fast","policyRule":...,"restriction":"<hash>"}`。
`restriction` 与出口 IP/UA 绑定——**换网络后会重新挑战**。

难度实测 4（60k–360k 次哈希，24–330 ms）。若站点调高难度，脚本自动跟随 `rules.difficulty`。

## 3. 列表页结构

```html
<!-- 结果数量（仅浏览模式存在，关键词搜索模式没有） -->
<div>共 <span data-xmk-project-favorite-result-count="54398">54398</span> 项</div>

<!-- 数据行 -->
<table>
  <tbody>
    <tr data-xmk-project-favorite-list-item="">
      <td>…<img src="…/01.jpg"><div><a href="/project/665/">项目名</a></div></td>
      <td>高校</td><td>奖项</td><td>年份</td><td>届次</td><td>级别</td>
      <td><a href="/project/665/">详情</a></td>
    </tr>
```

- 选择器：`tr[data-xmk-project-favorite-list-item]`，`td` 顺序 = 项目名 / 高校 / 获奖 / 年份 / 届次 / 级别 / 详情。
- 总量：`[data-xmk-project-favorite-result-count]`。
- 分页：`a[aria-label="page N"]`、`a[aria-label="next page"]`；末页不足 20 条（54398 = 2719×20 + 18）。
- `page` 越界时返回**末页**内容，不报错。
- 人才库表体行**无** `data-` 属性，`td` 顺序 = 姓名 / 高校 / 人才类型 / 参赛项目 / 奖项 / 届次 / 级别 / 详情。

## 4. 详情页结构

```html
<h1 class="text-[24px] font-medium mb-4">项目名 或 人才姓名</h1>
<span class="ml-[6px] text-[14px] font-semibold">高校</span>
<div class="h-8 px-3 … bg-gray-100 rounded-[3px] …">国赛</div>   <!-- 标签：级别/类别/大类/小类 -->
<section><h2>基础信息</h2>            <!-- 项目页 -->
  <div><h3>比赛名称</h3><p>…</p></div> …
</section>
<section><h2>参赛信息</h2>            <!-- 人才页 -->
  <div><h3>参赛项目</h3><p>…</p></div> …
</section>
<section><h2>联系方式</h2><div><h3></h3><p>暂未公开</p></div>×3</section>
<aside><h2>热门项目</h2><a href="/project/1663/"><h3>…</h3>…</a></aside>
```

字段字典：

| 类型 | 键 |
| --- | --- |
| 项目（基础信息） | 比赛名称、参赛年份、比赛级别、参赛类别、获奖情况、大类、小类、简介 |
| 人才（参赛信息） | 参赛项目、比赛名称、参赛年份、比赛级别、参赛类别、获奖情况、现职务、主要事迹、人才类型 |
| 联系方式 | 3 个空标题 `<h3>` + `<p>暂未公开</p>`，全站均未公开 |

`type` 判定：存在"参赛信息"section → `talent`，否则 `project`。

## 5. 筛选参数

见 `filters.json`（在线重新生成：`python scripts/xmk.py filters`，文件缺失时脚本自动抓取）。

- `match_key`：10 个届次代码，`tzb_tech_13`…`tzb_tech_19`（科技作品赛）、`tzb_inno_13`…`tzb_inno_15`（创业计划赛）
- `match_year`：2019–2026
- `match_level`：`nation` / `province` / `school`
- `match_category`：`tzb_tech_main`、`tzb_inno_main`、`tzb_tech_ai`、`tzb_tech_black`、`tzb_tech_red`、`tzb_tech_jbgs`、`other`
- `judgement_category`：27 个（`t_main_a`…`t_main_j` 学科、`i_main_a`…`i_main_h` 创业类、`t_ai_yy_a`…`t_ai_yy_i` AI+ 场景）
- `award`：`prize_grand` 特等奖、`prize_first`/`prize_second`/`prize_third`、`prize_third_proposed` 拟授三等奖、`prize_champion` 擂主、`award_inspiring` 最具感染力奖、`medal_gold`/`medal_silver`/`medal_bronze` 金银铜奖、`no_award` 未获奖
- `project_transform`：`trans_a`…`trans_f`、`trans_z` 未转化
- `province_key`：32 个省级代码（`BJ` `TJ` `HE` `SX` `NM` `LN` `JL` `HL` `SH` `JS` `ZJ` `AH` `FJ` `JX` `SD` `HA` `HB` `HN` `GD` `GX` `HI` `SC` `CQ` `GZ` `YN` `XZ` `SN` `GS` `QH` `NX` `XJ` `BN`）
- `talent_category`（仅人才库）：`talent_a` 青年科技人才、`talent_b` 杰出校友、`talent_c` 优秀人才、`talent_s` 在读学生、`talent_z` 其他

参数可任意叠加，服务端 AND 组合；页内筛选链接不带 `page`（点击后回到第 1 页）。

## 6. 抓取实测参考

| 操作 | 请求数 | 备注 |
| --- | --- | --- |
| 一次解锁 | 1 + 1×(PoW) + 1 | 之后 7 天免解 |
| 项目库全量列表 | 2720 | 54398 条，0.5s 间隔 ≈ 25–30 min |
| 人才库全量列表 | 1066 | 21307 条 |
| 全量详情 | 54398 | 4 并发 + 0.5s 间隔 ≈ 数小时；建议先筛后抓 |
| 单页 HTML | ~60 KB | 详情页 ~25 KB |

实测数量级参考（便于校验抓取完整性）：
`?level=nation&award=prize_grand` → 617 条；`?level=nation&award=prize_grand&year=2023` → 172 条；
`?keyword=管道` → 20 条/页，第 50 页已空。
