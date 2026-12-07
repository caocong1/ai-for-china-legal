# 中国大陆法律源 — 实测可访问性与引用策略

**验证日期**: 2026-05-26（2026-08-10 增补：商业库评估与官方源联邦路线见第 7 节，元典改为兜底定位，新增最高法公报/国家规章库条目；2026-10-15 增补：第 9 节税务 / 信用 / 上市公司公告源，源于 2026-09-13 实测；2026-11-16 增补：6.2 节元典 MCP 分类端点、7.1 节北大法宝 CLI 0.4.0 工具名，均据官方文档，未在本仓实测；2026-12-07 增补：执行信息公开网、企业信用公示系统、信用中国入口页对脚本请求的响应，需登录或验证的站点改走 `browser-assisted-lookup.md`）
**验证环境**: WebFetch（HTML → markdown）+ WebSearch（headless Linux）

---

## 1. 法律源优先级

| 级别 | 类型 | 首选源 | 抓取方式 | 状态 |
|------|------|--------|----------|------|
| L1 | 法律/司法解释全文 | `www.court.gov.cn/zixun/xiangqing/{id}.html`（也作 `fabu/xiangqing/{id}.html`） | curl 原页落盘：加 `--http1.1` 与连接、总超时；沙箱内可能卡住，改在沙箱外运行（2026-11-30 实测两种路径均 200）。WebFetch 返回摘要，只用于定位，不作核验文本（LWC-2026-0024） | ✅ 全文可抓 |
| L1 | 行政法规/部门规章 | `www.gov.cn/gongbao/.../content_{id}.html` | WebFetch | ⚠️ 已索引，待直测 |
| L1(备份) | 法律法规 | `flk.npc.gov.cn` | ❌ 页面不可 WebFetch；✅ JSON 接口可直连（`/law-search/search/list`、`flfgDetails?bbbs=`、`download/pc`、`enumData`，无 key 无验证码，2026-10 调研） | 动态 SPA；旧 `/api/` 已下线，`law-database` 连接器已改用 JSON 接口 |
| L2 | 入库案例 | `rmfyalk.court.gov.cn` | JSON API（需登录） | ✅ rmfyalk 连接器（共道账号登录后检索/详情；收录统计接口匿名可用） |
| L2 | 指导/公报/典型案例 | `www.court.gov.cn/shenpan/gengduo/` 等 | WebFetch | ✅ |
| L2 | 最高法公报 | `gongbao.court.gov.cn` | WebFetch / 浏览器 | ⚠️ 时好时坏：2026-08 经 http 协议可抓（https 被 WAF 拦截返回 502）；2026-09-13 实测 curl 与网页抓取均被 JS 防护拦截，2026-11-04 实测仍未能直读（LWC-2026-0012 的公报案例只能依转载核对）。以最近一次实测为准（见第 9 节）；抓不到原文的公报案例只按转载标「二手来源」，不作为已核实依据 |
| L3 | 裁判文书网 | `wenshu.court.gov.cn` | ⚠️ 检索需登录 | wenshu 浏览器连接器（本人扫码登录后人速检索，已实测可用）；连接器不可用时浏览器协同查询（`browser-assisted-lookup.md`），或转地方法院 |
| L3(替代) | 地方法院公开判决 | 各省高院/中院/金融法院官网 | WebFetch + site: | ✅ |
| L4 | 监管文件 | `www.gov.cn`、各监管局 | WebFetch + site: | ✅ |
| L5 | 律所文章 | zhonglun.com, junhe.com, grandall.com.cn | WebFetch | ⚠️ 部分 timeout |
| L5 | 法律公众号 | `mp.weixin.qq.com` | ❌ 直链不稳 | 搜狗微信 fallback |

## 2. 经实测的金牌 URL

以下 URL 经 WebFetch 实测能拿到全文，可在 skill 模板中直接引用：

| 法规/解释 | URL | 用途 |
|-----------|-----|------|
| 担保制度解释（法释〔2020〕28号） | `https://www.court.gov.cn/zixun/xiangqing/282721.html` | 第21条管辖、第25条保证方式 |
| 独立保函司法解释（法释〔2016〕24号） | `https://www.court.gov.cn/zixun-xiangqing-31291.html` | 第1条开立主体限于银行/非银金融机构 |

> 注：`/zixun-xiangqing-{id}.html`（旧式）和 `/zixun/xiangqing/{id}.html`（新式）两套 URL 都有效。

## 3. 关键入库案例编号

| 编号 | 主题 | 用途 |
|------|------|------|
| `2024-10-2-358-001` | 独立保函主体资格认定（担保公司不属于银行/非银金融机构） | 保函案件首选依据 |

## 4. 关键监管源

| 文件 | 找法 | 关键作用 |
|------|------|----------|
| 非银行金融机构行政许可事项实施办法（金融监管总局令〔2023〕第3号） | WebSearch `site:gov.cn` | 划定"非银行金融机构"范围，不含融资担保公司 |
| 融资担保公司监督管理条例（国务院令第683号） | WebSearch `site:gov.cn` | 融资担保公司业务范围，不含开立独立保函 |
| 招标投标法 + 实施条例 | WebSearch `site:gov.cn` | 投标保证金、弄虚作假依据 |
| 民法典 第686-693条（保证）+ 第388条（担保合同） | court.gov.cn 或 site:gov.cn | 保证合同主体规则、保证方式 |
| 民事诉讼法 第24条 | site:gov.cn | 合同纠纷管辖：被告住所地/合同履行地 |

## 5. 头部律所文章源（仅作线索）

| 律所 | URL |
|------|-----|
| 中伦 | zhonglun.com |
| 君合 | junhe.com |
| 金杜 | kmferguson.com |
| 大成 | grandall.com.cn |
| 康达 | kangdalawyers.com |
| 天同 | tiantonglaw.com |

## 6. MCP 连接器能力（如已配置）

### 6.1 law-database（flk 官方源，A 级，无需 Key）

直连国家法律法规数据库，**法规检索首选**：

| 能力 | 工具 | 说明 |
|------|------|------|
| 法规检索 | `search_laws` | 列表检索，支持类别/状态/发布/施行日期过滤 |
| 法条级检索 | `search_law_articles` | 正文关键词检索，对高命中法规抓全文并展开命中条文原文 |
| 法规全文 | `get_law_detail` | docx 全文，按"条"截断 |
| 单条法条 | `get_article_detail` | 法规名+条号定位条文（支持「188」「第一百八十八条」写法） |
| 引用核验 | `verify_citations` | 抽取《法规》第X条引用，核验存在性/时效性/条文并给出权威原文；案号如实标注无法在线核验 |
| 关联案例 | `search_cases_by_law` | 最高法指导/典型案例标题匹配 |

局限：flk 不收录部门规章/地方政府规章（转国家规章库 www.gov.cn/zhengce/xxgk/gjgzk）；行政法规另见司法部国家行政法规库 xzfg.moj.gov.cn；无案例库。收录地方性法规：2026-10-22 以 `get_article_detail` 取得设区的市城市更新条例条文。地方规范性文件不收录。

### 6.2 yuandian（元典智库，B 级商业库，需 API Key）— 兜底/最后选择

**定位：最后选择**。法规检索以 flk 官方源（6.1）优先；案例检索优先 wenshu 连接器与 court.gov.cn 指导/典型案例。元典（厂商宣称 1.7 亿+ 文书库）按调用计点——赠送积分 2026-09 到期后不再续费，连接器转入冷藏，仅在官方源与 wenshu 均不可用时启用。其幻觉校验接口（`verify_legal_citations`）为 VIP 专属，非 VIP 账号返回 403。

**API Key**：冷藏期间不调用，也不向用户索要 Key（`../SKILL.md` 第四步）。用户主动提供有效 Key 并要求使用时：未配置 `YUANDIAN_API_KEY` 的首次调用返回「需要元典 API Key」提示，以 `apiKey` 参数重试，连接器临时保存到系统临时目录（0600），后续调用免带。

**2026-10 调研**：元典已发布官方 DSH 插件（`yuandian_dsh_plugin`，MIT，2026-10-02，要求 DSH ≥0.1.2-rc.1 <0.2.0）；未实测。

**MCP 端点（2026-11-16 读官方文档 `open.chineselaw.com/llms-full.txt`（2026-11-13 生成）与 `/mcp-config` 页面；未在本仓实测）**：MCP 为 Streamable HTTP 的无状态 POST 模式，请求头 `Authorization: Bearer <API Key>` 与 `Accept: application/json, text/event-stream`（initialize 也要带）；不支持 GET / SSE，GET 返回 405。按类别分 5 个端点：

| Server | 类别 | 端点 |
|---|---|---|
| `yuandian-law` | 法律法规 | `https://open.chineselaw.com/mcp/law/stream` |
| `yuandian-case` | 案例文书 | `https://open.chineselaw.com/mcp/case/stream` |
| `yuandian-company` | 企业信息 | `https://open.chineselaw.com/mcp/company/stream` |
| `yuandian-securities` | 证券合规（上市公司公告、监管案例、证券法规与法条） | `https://open.chineselaw.com/mcp/securities/stream` |
| `yuandian-hallucination` | 幻觉校验（只暴露幻觉检测与余额查询工具） | `https://open.chineselaw.com/mcp/hallucination/stream` |

兼容入口 `https://open.chineselaw.com/mcp`，文档称启用时可暴露全部工具。官方 `mcpServers` 样例为每个 server 写 `"type": "http"`、`url` 和上述两个请求头，文档列出的可直接调用的客户端含 Claude、Codex、Cursor 等；只做引用核验时可以只接 `yuandian-hallucination`。幻觉校验的工具名不在公开接口目录中（2026-11-16 查询公开目录共 40 个接口，无此类），是否仍为 VIP 专属未核实。官方另提供统一 Skill `prc-legal-research`（`/downloads/prc-legal-research.zip`）：首次调用前实际探测对应 MCP，连接失败标 `[连接器未核验]` 并停止该分支；「未命中」只代表该次查询及返回上限内未命中。本仓 `connectors/yuandian` 调用的是 REST 接口（`/open/{routeKey}`，`X-API-Key`），不经上述 MCP 端点。

### 6.3 rmfyalk（人民法院案例库，A 级官方案例源，需登录）

**定位：权威案例首选**。入库案例（指导性案例/参考案例等，2026-08 收录 5521 篇）经最高法筛选，重质量不重数量。连接器通过浏览器持久会话调用站内 JSON API：

| 能力 | 工具 | 说明 |
|------|------|------|
| 案例检索 | `search_cases` | 全文/标题/案号/入库编号/关键词/基本案情等字段，精确/模糊 |
| 案例详情 | `get_case_detail` | 按 gid/案号/入库编号，含基本案情、裁判理由、裁判要旨 |
| 收录统计 | `get_library_stats` | 匿名可用 |

**登录**：检索/详情接口匿名返回 401——`npm run connector:rmfyalk:login` 打开可见窗口，用户本人完成共道统一认证（account.court.gov.cn），会话存本机 profile 后 headless 复用。

## 7. 商业库评估与官方源联邦路线（2026-08）

原则：**不为公开网页的二次聚合付费**；第三方结果只负责"发现"，最终回官方源确认。

| 产品 | 结论 | 说明 |
|------|------|------|
| 北大法宝 MCP (mcp.pkulaw.com) | 唯一建议试用的校验型辅助源 | 法规时效/版本校验、法条案号识别、官方源漏检补召回；支持 MCP/CLI；自助充值最低档约 18 元，验证无效即停。2026-09 起为 MCP 2.0，MCP 与 CLI 共用一个 Bearer Token，CLI 调用不经 LLM、不消耗 LLM token；CLI 0.4.0（2026-11-06）起命令直接写网关工具名，旧服务名与旧工具名 2027-02-03 起失效，工具表见 7.1（未在本仓实测；接入后须列入客户材料外传提示） |
| 元典开放平台 | 兜底/最后选择 | 见 6.2；赠送积分 2026-09 到期后冷藏；2026-10 有官方 DSH 插件；MCP 现按类别分 5 个端点（含独立的幻觉校验端点） |
| 企查查法律数据 MCP (agent.qcc.com/legal) | 第二校验源 + 企业数据（GSXT 替代） | 10 个工具含法条 / 案号引用核验（`get_legal_citation_verify` / `get_judicial_citation_verify`）；企业数据为另一 MCP；社区 DSH OAuth 插件（MIT，2026-08-19，要求 `dsh-mcp-client ^0.1.0-rc.6`）；付费；2026-10-15 调研，未实测 |
| 得理开放平台 | 观察 | 预付费 API（判决、法规、评注、专利、商标），企业账号 10 并发、个人 1 并发；MCP 支持仅见搜索摘要、页面未证实 |
| 法信 | 不作数据源 | 人民法院出版社独家内容（理解与适用、审判指导参考）确有增量，但服务协议禁止系统提取/建库，只适合人工查阅 |
| 法研开放平台 (data.court.gov.cn) | 观察 | 宣称标准接口，但个人套餐与下游授权不透明 |
| 法意 MCP (mcp.lawyee.net) | 观察 | 注册建设中，服务尚未开放 |
| 威科先行 / 律商联讯 | 不推荐 | 中国法数据无个人自助 API |

**官方源联邦检索路线（主方案）**：flk（已接入 law-database）→ 国家行政法规库 xzfg.moj.gov.cn → 国家规章库 gov.cn/zhengce/xxgk/gjgzk → 国务院政策文件库 sousuo.www.gov.cn/zcwjk → 人民法院案例库 rmfyalk（2026-08 曾实测公开 JSON API 可用；此后检索、详情接口匿名返回 401，须本人登录，见 6.3）→ 最高法公报 gongbao.court.gov.cn（可达性以第 1 节为准：2026-09-13、11-04 均未能直读）/ 最高检发布厅 spp.gov.cn。

### 7.1 北大法宝 MCP / CLI 工具名（2026-11-16 读 `@pkulaw/mcp-cli` 0.4.0 官方 npm 包；未在本仓实测）

- 包：`@pkulaw/mcp-cli`（MIT，源码 gitee.com/pkulaw/pkulaw-mcp-cli），0.4.0 于 2026-11-06 发布到 npm（包内 CHANGELOG 记 2026-11-05）；命令 `pkulaw-mcp`，要求 Node ≥ 18。
- 鉴权：`Authorization: Bearer <Access Token>`（mcp.pkulaw.com 控制台获取），网关 `https://apim-gateway.pkulaw.com`；环境变量 `PKULAW_MCP_AUTHORIZATION` 优先于 `~/.pkulaw/mcp/config.json`。
- 0.4.0 起业务命令直接写网关工具名（如 `pkulaw-mcp verify_law_citations …`），成功时标准输出只有业务 JSON；`--args-json` 整包传参，避免 `120.1` 这类条号和文号被改型。**旧的「服务 id + 旧工具名」命令和 `init`、`update`、`check` 在 2027-02-03 之前仍可用（stderr 提示新写法），当天起按未知命令失败。**

| 能力 | 工具 | 网关路径 |
|---|---|---|
| 修正生成幻觉（法条与司法解释引用校验） | `verify_law_citations`（入参 `user_law`、`answer_law`、`prompt`） | `/pku_citation_validator/mcp` |
| 法条识别与溯源 | `recognize_law_citations` | `/law_recognition/mcp` |
| 案号识别与溯源 | `recognize_case_numbers` | `/case_number_recognition/mcp` |
| 精准查找法条 | `get_law_article`、`get_law_articles_by_range` | `/mcp-fatiao/mcp` |
| 法规与法条沿革 | `list_law_versions`、`list_related_legal_materials`、`get_law_article_history`、`diff_law_article_versions`（同一条两个版本的逐字差异） | `/pkulaw-statute-history/mcp` |
| 法规检索 | `search_laws`、`search_law_articles`（语义）；`search_laws_by_keyword`、`search_law_articles_by_keyword`（关键词） | `/mcp-law-search-service/mcp`、`/mcp-law/mcp` |
| 案例检索 | `search_cases`（语义）；`search_cases_by_keyword`（关键词） | `/mcp-case-search-service/mcp`、`/mcp-case/mcp` |
| 检察文书、行政执法文书检索 | `search_procuratorate`、`search_enforcement` | `/pkulaw-procuratorate-doc/mcp`、`/pkulaw-enforcement-doc/mcp` |
| 法宝超链 | `add_law_links` | `/add-doc-link/mcp` |
| 积分与开通（不扣积分） | `get_points_balance`、`list_entitlements`、`get_points_usage` | `/pkulaw-account/mcp` |
| 问题反馈 | `submit_feedback`（README：只在用户明确同意后调用，不放进自动化脚本） | `/pkulaw-feedback/mcp` |

聚合入口 `pkulaw-search`（`/mcp-law-agg/mcp`）与上表工具重名，CLI 不单独注册。线上工具与字段以 `pkulaw-mcp tools list --json` 和 `pkulaw-mcp <工具名> --help` 为准。沿革工具可用于 `source-policy.md` 第 4 项的版本核对，结论仍回官方原文确认；调用时查询文本会发送到北大法宝网关，含客户材料的按外传处理。

## 8. 重测信号

以下信号出现时，应重测并更新验证日期：

- WebFetch `court.gov.cn` 任一示例 URL 返回 4xx/5xx
- `flk.npc.gov.cn` 重新可被 WebFetch 抓到内容（可能改为 SSR）
- `wenshu.court.gov.cn` 恢复正常
- `gongbao.court.gov.cn`：2026-08 经 http 协议可抓；2026-09-13 实测被 JS 防护拦截，2026-11-04 实测仍未能直读。可达性以第 9 节最近一次实测为准，每次使用前重测
- 有 X server 环境可用（届时可测试 chrome-devtools 抓取动态页）
- `fgk.chinatax.gov.cn` 任一规章全文或附件返回 4xx/5xx
- 巨潮资讯网 / 深交所公告接口对非浏览器客户端恢复可用（届时东方财富回退可降级为备选）
- `mnr.gov.cn` 恢复可连（2026-10-22 从本机 TLS 握手被重置）
- 成都市政府系网站（chengdu.gov.cn、mpnr.chengdu.gov.cn、区政府网站）对脚本请求放行（2026-10-22 返回 412）
- 到期日：2027-02-03 起北大法宝 CLI 旧命令按未知命令失败（7.1），届时改用新写法并复测（2026-11 调研）

## 9. 税务、信用与上市公司公告源（2026-09-13 实测，LWC-2026-0004）

| 源 | 用途 | 抓取方式 | 状态 |
|------|------|----------|------|
| 国家税务总局法规库 `fgk.chinatax.gov.cn` | 税务总局令、公告及其附件（如《纳税缴费信用管理办法》附件 .doc） | 原始 HTTP 抓取 + 去标签 | ✅ 全文与附件可直接抓 |
| 国务院政策文件库 `www.gov.cn/zhengce/` | 国办发等规范性文件（如国办发〔2025〕22号） | WebFetch / HTTP | ✅ |
| 国家发改委 `www.ndrc.gov.cn` | 发改委令（如第 36 号《信用修复管理办法》）、年度失信惩戒清单 PDF | HTTP 抓取 PDF | ✅ |
| 最高人民法院 `court.gov.cn` | 法释（如法释〔2024〕4号） | WebFetch | ✅ |
| 省税务局「重大税收违法失信主体」公布栏（如 `beijing.chinatax.gov.cn` 下 `zdsswfaj` 查询页） | 处罚决定文号、公布日期 | ❌ 返回防护脚本（脚本门控） | 浏览器协同查询（`browser-assisted-lookup.md`）；否则用条件性占位表 |
| 信用中国 `www.creditchina.gov.cn` | 失信记录、修复状态 | ❌ 查询接口返回 40001 令牌错误；2026-12-07 首页对脚本请求返回 412 | ✅ 浏览器协同查询可用（2026-12-07 实测：图形验证码一次，之后主体详情与失信明细可逐条读，`browser-assisted-lookup.md`） |
| 巨潮资讯网 `cninfo.com.cn`、深交所公告接口 | 上市公司公告原文 | ❌ 2026-09 被拦截 | 回退东方财富 |
| 东方财富网公告栏目 | 上市公司公告 PDF（含母公司补充披露、交易所监管函） | HTTP 抓取公告列表与 PDF 链接 | ✅ 回退可用（具体接口 URL 以当次实测为准） |
| 国家企业信用信息公示系统 `gsxt.gov.cn` | 企业登记、行政处罚、经营异常 | ❌ 2026-08 境外自动请求 24 次中 21 次 403（第三方可达性研究） | 改用企查查 / 元典企业数据；`connectors/gsxt` 仍为占位 |
| `lawtext/laws`（GitHub，每日自动更新 2,000+ 国家法律 Markdown / docx；地方法规卷 2026-04-19 停更） | 法律文本变化监测 | git 拉取 | ✅ 仅作变化信号；无许可声明，引用仍回官方源 |
| `law-crawler-unified`（MIT，2026-04） | flk + 外交部条约库 + 国务院规章库抓取 | 本地运行 | ✅ 规章 / 条约补充；未实测 |

**摘要型工具不可用于逐字核验**：WebFetch 内置摘要器对长条文只返回框架，不返回原文。条文核验必须取原文页面文本（原始 HTTP + 去标签，或连接器 `get_law_detail`），摘要工具只用于定位（见 `source-policy.md`）。

**版本时效陷阱（信用修复领域 2025–2026 几乎全部换版）**：发改委 2023 年第 58 号令已被 2026-04-01 施行的第 36 号令废止；2025 年版失信惩戒清单已被 2026 年版取代（2026-09-13 会话从 ndrc.gov.cn 抓到 PDF，文号记为发改财金〔2026〕447 号；2026-11-30 依发改委通知页原文已核实）；2014 / 2019 / 2021 年纳税信用管理公告已被 2025 年第 12 号公告废止。仅凭模型记忆会引用旧文件。

## 10. 自然资源、国资、金融与地方政府源（2026-10-22 实测，LWC-2026-0007）

| 源 | 用途 | 抓取方式 | 状态 |
|------|------|----------|------|
| 自然资源部 `mnr.gov.cn` | 部令、规范性文件 | ❌ 从本机 TLS 握手被重置 | 改用国家规章库、政策文件库、国务院公报；规范性文件用两份以上省市政府网转载本交叉核对（如广东省政府网、市县自然资源局），在成果中注明「转载本」 |
| 自然资源部公告 2024 年第 41 号（继续有效的规范性文件目录） | 判断国土资发系列文件是否仍有效 | 商务部全球法规网（policy.mofcom.gov.cn）转载可抓 | ✅ |
| 国务院国资委 `sasac.gov.cn` | 国资委令（如第 12、34、46 号）、32 号令 PDF、交易操作规则 | HTTP 抓取 | ✅ |
| 国资委未公开全文的规范性文件（如国资发改革规〔2023〕41 号） | 参股管理等 | 地方国资委转载本 | ⚠️ 成果中注明「转载本」 |
| 国家金融监督管理总局 `nfra.gov.cn` | 金规等部门规章 | 页面由脚本渲染，正文可经 `docId` 对应的 JSON 接口取得 | ✅ |
| 国务院公报 `www.gov.cn/gongbao/` 2026 年各期 | 银发〔2026〕171 号等联合发文 | HTTP 抓取 | ✅ |
| 财政部综合司 `zhs.mof.gov.cn` | 财综〔2009〕74 号等土地出让收支文件 | HTTP 抓取 | ✅ |
| 四川省人民政府 `sc.gov.cn` | 省级文件及失效标注 | HTTP 抓取 | ✅ |
| 成都市人民政府、市规划和自然资源局、区政府网站 | 地方规范性文件及失效标注 | ❌ curl 返回 412（反爬） | 用浏览器打开官方页面或下载官方附件；无浏览器时，只用政策工具箱、区县转载信息印证文号，原文标「未能核验」；同一文件的多份转载算一个来源，不算交叉印证（2026-11 调研） |
| 成都市公共资源交易服务中心 `cdggzy.com` | 土地出让公告（竞买条件、起始价、拍卖日期） | HTTP 抓取 | ✅ |
| 最高人民法院巡回法庭栏目（court.gov.cn） | 巡回法庭的参考观点 | WebFetch / HTTP | ✅ 引用时注明「参考观点，非司法解释」 |
| 最高人民法院公报 `gongbao.court.gov.cn` | 公报案例原文 | ❌ JS 防护，curl 与网页抓取均失败（2026-11-04 仍未能直读） | 按第 1 节「最高法公报」行处理：只按转载标「二手来源」，不作为已核实依据；拟提交法院的文书不引用 |

**转载本规则**：官方原发网站取不到时，以政府网站的转载本核对，至少两份互相一致，或与官方 PDF 一致，在成果的核验来源表中注明「转载本」及网站名称。商业数据库、律所文章的转载不算。

## 11. 诉讼、司法解释与主体信息源（2026-10-23 至 10-31 实测，LWC-2026-0008、0009）

| 源 | 用途 | 抓取方式 | 状态 |
|------|------|----------|------|
| 国家法律法规数据库 `flk.npc.gov.cn` | 法律、司法解释官方 Word 原件 | JSON 接口与下载接口 | ⚠️ 连续批量下载后会返回人机验证页；放慢节奏，分批取；已下载的原件落盘到事项目录（文件头记来源 URL 与抓取时间），同一事项后续轮次复用。**同名陷阱**：新司法解释可能未收录，按名称检索会返回同名的已废止旧文件。例：检索「最高人民法院关于审理建设工程施工合同纠纷案件适用法律问题的解释（二）」只返回 2018 年法释〔2018〕20 号（已废止），2026 年法释〔2026〕12 号未收录（2026-11-30 复查），按名称取「第 X 条」会拿到废止文本。取到后先核对公布日期、文号与状态；未收录的到最高法官网取（该解释为 `court.gov.cn/fabu/xiangqing/504221.html`）（LWC-2026-0024） |
| 最高人民法院官网 `court.gov.cn` | 司法解释发布稿、典型案例、司法文件（如法发〔2026〕10 号） | WebFetch / HTTP | ✅ 典型案例无案号，不是指导性案例，作说理参考 |
| 中国裁判文书网 | 普通判决原文 | ❌ 需登录 | wenshu 连接器或浏览器协同查询（`browser-assisted-lookup.md`）；都不可用时，维基文库「中国裁判文书网存档」等镜像只作线索；拟提交的文书只引已在官方页面核对的判决，镜像核对过的留给代理词并标注提交前核对 |
| 国家企业信用信息公示系统 | 主体登记信息 | ❌ 需验证码；2026-12-07 对脚本请求返回 521 | 浏览器协同查询，须用户实名登录（2026-12-07 实测：未登录时过验证后搜索仍返回 400；实名登录后可检索并读详情，`browser-assisted-lookup.md` 站点表）；不绕过。用户不愿登录的，请律师在日常浏览器里查并把结果交给 AI，或先用信用中国主体详情；都没有时，二手企业信息页（至少三处一致）只作线索，成果写明「二手来源」，不得据此认定「无经营异常、无失信记录」 |
| 中国执行信息公开网 `zxgk.court.gov.cn` | 失信被执行人、被执行人 | ❌ 失信查询每次弹出滑块验证；被执行人入口对脚本请求返回 412（2026-12-07） | 浏览器协同查询，验证由用户完成（`browser-assisted-lookup.md`）；未查到只写「截至某时按某条件未查到」 |
| 地方法院新闻、妇联与法院公众号 | 「司法指引」「通报会」类引语 | 公众号文章 | ⚠️ 先找法院官网首发原文；找不到的不作依据（0009：一篇普法问答被称作「某中院司法指引」） |

