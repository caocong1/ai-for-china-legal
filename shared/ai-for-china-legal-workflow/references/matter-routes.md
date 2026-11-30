# 总路由第 2 步：按事项类型的路由

总路由 `shared/ai-for-china-legal-workflow/SKILL.md` 第 2 步要求读本文件；前九行自总路由原文移入（v1.13.0 文本），v1.14.0 起新增的写在后面。路径相对语料仓根目录。

- 建设单位应对农民工欠薪投诉或先行垫付要求、应付工程款被协助执行通知书限制支付的：先读 `construction-legal/skills/_shared/construction-law-citations.md` 3.4 与六之二（法释〔2026〕12 号，含第 8 条）、`litigation-legal/skills/_shared/civil-procedure-citations.md` G 节，涉及人社部门处罚的并读 `regulatory-legal/skills/penalty-response`（LWC-2026-0022）；
- 企业或其人员已立案、被采取强制措施或有涉刑线索的（涉案期间合规建议、整改方案、内部核查）：使用 `criminal-compliance/skills/corporate-crime/incident-response`，评估整改路径的并读 `non-prosecution/applicability-assessment` 与 `compliance-plan`；先读该插件 `CLAUDE.md`、`_shared/legal-basis-conventions.md` 与 `_shared/criminal-law-citations.md` H、I、C2-1 节；财务造假涉刑的，并读 `search-playbooks.md`「上市（含已退市）公司财务造假涉刑 Playbook」（LWC-2026-0023）；
- 股权交易 / 并购的目标公司法律尽调使用 `commercial-legal/skills/equity-transaction-dd`；整家公司或用工群体的劳动用工合规调查使用 `employment-legal/skills/workforce-compliance-dd`；两者共用 `shared/references/due-diligence-playbook.md`；
- 重大税收违法失信、信用修复类意见使用 `regulatory-legal` 技能，并先读 `shared/research-gate/references/search-playbooks.md` 的信用修复 playbook；
- 行政处罚应对（含安全生产事故罚款、事故调查报告与批复、陈述申辩与听证、行政复议与诉讼）使用 `regulatory-legal/skills/penalty-response`，先读 `regulatory-legal/skills/_shared/administrative-law-citations.md`（2026 年更新见 I 节，安全生产见 C.6）与 `search-playbooks.md` 的安全生产事故行政处罚 playbook（LWC-2026-0019 未路由到这里，未加载对应技能）；
- 起诉状、答辩状、代理词、证据目录、财产保全与诉讼方案使用 `litigation-legal` 对应技能（答辩状与代理词各有装配步骤），结构见 `shared/references/document-structures.md`，拟提交法院的另附《AI 辅助使用情况说明》，拟提交仲裁机构的照样准备、由律师决定是否提交（研究闸门「提交法庭前的核验与说明」）。多份文书同时交付的，当事人、请求、事实与证据编号在各文书间逐一对账（LWC-2026-0021 一次交付 10 份文书，未读取文书结构与答辩装配）；
- 存量土地变性（划拨补办出让、改变用途）、城市更新与低效用地再开发、以土地作价出资或合作开发房地产，使用 `construction-legal/skills/land-use-redevelopment`；涉及国有企业投资与参股的，并读 `commercial-legal/skills/_shared/transaction-procedure-citations.md` 第八节；
- 律所服务报价、把中文文书翻译或改写为对外英文文书：没有专项技能，照样先做开工前确认（原稿待定数字、区间、称谓列为问题）；报价按 `search-playbooks.md` 的律所服务报价 playbook，英文对外文书按 `document-delivery-qa.md` 5.6（LWC-2026-0018、0020）；
- 修改轮（以律师返回稿为底稿、按新材料调整）同样读取领域技能与引用库，核对引用库的现行状态与常见错引；不能只加载总路由与开工前确认（LWC-2026-0014 的修改轮漏读，清单先漏列了已修订的文件）；
- 律所为客户做的培训课件（如新司法解释逐条解读）：按主题读领域技能与引用库（建工解释用 `construction-legal/skills/_shared/construction-law-citations.md` 六之二），条文以官方原文为准、公众号等评议只作线索；结构见 `shared/references/document-structures.md` 的培训课件骨架，PPTX 交付按 `document-delivery-qa.md` 的 PPTX 检查（LWC-2026-0024）；
- 律所或企业选用 AI 工具（厂商答疑、承诺函与隐私协议、上传前脱敏）的保密与数据合规评估：使用 `ai-governance/skills/ai-use-case-classification/use-case-inventory` 1.3 的供应商评估项与 `data-compliance/skills/_shared/data-protection-citations.md` 委托处理各行，按 `search-playbooks.md` 的 AI 工具厂商评估 playbook 检索；律师保密义务为《律师法》（2026 年修正）第四十一条。请求没有法律措辞、读完材料才看出属于这类的，读完即接管（LWC-2026-0026）；
- 劳动用工合规调查报告按客户补充资料修订的：在律师返回稿上用修订模式改，另出净稿与修改说明；只对新材料涉及的用工形态打开 `workforce-compliance-dd` 对应子技能与派遣外包对照表；律师稿的引用先用 `python3 scripts/check-stale-law.py --file` 查一遍（LWC-2026-0025、0006）；
