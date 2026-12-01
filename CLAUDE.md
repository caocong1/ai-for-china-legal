# CLAUDE.md

## 用本库处理具体法律事项时（先读）

被要求「使用 ai-for-china-legal 的法律 skill」处理一个具体事项（起草、审查、出意见、诉讼文书、尽调等）时：

1. 先读 `shared/ai-for-china-legal-workflow/SKILL.md`（总路由），按它的顺序执行。
2. 读完材料、第一次检索或派出子代理之前，按 `shared/legal-document-intake/SKILL.md` 列出会改变成果的问题，在回复中输出 `INTAKE_DECISION`，然后提问：直接问（Claude Code 用 `AskUserQuestion`），或生成问卷发给律师（默认网页问卷临时链接，也可出 Word）。操作员没说用哪种时，让操作员选。
3. 只在思考里判断「信息够了」不算完成 intake。此前 11 项任务都这样跳过了提问，缺口全部留到了《成稿说明》。

本文件以下部分是维护本仓库（编辑 skill）的说明。

用户要求迭代本库的业务 skill 或维护流程本身时，使用项目级 [iterate-china-legal-skills](.agents/skills/iterate-china-legal-skills/SKILL.md)，按维护工单回放并记录采纳决定。

---

AI for China Legal 指导文件。本项目是一个法律 AI 插件套件，包含 13 个第一方插件，覆盖商事合同、诉讼仲裁、劳动人事、数据合规、知识产权、监管合规、AI 治理、建设工程、婚姻家事、刑事合规、法考培训、法律援助和社区技能中心。

本项目的工作主要是编辑提示词内容（skills、agents、hooks）、插件元数据和连接器配置——不是应用程序代码。

## 项目结构

```
.claude-plugin/marketplace.json   # 市场清单
<plugin>/                         # 13 个插件
  .claude-plugin/plugin.json      # 插件元数据
  CLAUDE.md                       # 实践配置文件模板
  README.md                       # 插件说明
  skills/<name>/SKILL.md          # 技能定义（编排入口 + 子技能）
  skills/_shared/                 # 领域共享引用（法条规范、配置 schema）
managed-agent-cookbooks/          # 定时 Agent 配置 (YAML)
shared/                           # 共享法律研究基础设施
  research-gate/SKILL.md          # 研究闸门
  references/                     # 共享模板和 playbook
scripts/                          # 验证和部署脚本
connectors/                       # MCP 连接器
docs/                             # 给律师看的 skill 说明站（scripts/build-docs-site.py 生成）
  data/skills/parts/*.json        # 每个 skill 的律师版摘要（律师语言，校验脚本会查），记着依据的仓库提交；改了 SKILL.md 后用 scripts/digest-drift.py 查哪些摘要要更新，改完再重新生成
```

## 中国化原则

1. **成文法为主** — 所有法律分析基于中国现行成文法（法律、行政法规、部门规章、地方性法规）
2. **指导性案例参考** — 最高院指导性案例作为参考，不具有判例法约束力
3. **法院层级识别** — 自动识别基层法院/中院/高院/最高院四级体系
4. **行业监管特色** — 考虑中国特有的行业监管体系（网信办、工信部、市场监管总局等）
5. **执业环境适配** — 适配中国律师执业环境和律所管理模式

## 验证

运行验证脚本：

```bash
# JSON/YAML 合法性检查
python3 -c "import json,glob; [json.load(open(f)) for f in glob.glob('**/*.json', recursive=True)]"

# 已核实为过时或错误的法律表述（新发现的，核实官方原文后加进脚本的规则表）
python3 scripts/check-stale-law.py
# 修改轮查律师底稿：先抽文本，再 python3 scripts/check-stale-law.py --file <文本>

# 插件清单（13 个插件与市场清单）
claude plugin validate .

# 总路由是压缩后唯一重新附上的 skill：正文与恢复段须在前约 6,000 字符内
python3 scripts/check-skill-window.py

# 改动是否删掉了律师来源的出处（LWC 编号、核验日期戳）；有报出的逐条人工确认
python3 scripts/check-provenance-diff.py
```

复盘事项会话时，`python3 shared/feedback-refinement/scripts/intake_audit.py <会话转录.jsonl>` 列出可见区块、问卷链接交付与 `REVIEW_STATUS` 的时间点（只输出事件与时间，不输出内容）。

## 命名约定

- 插件名使用小写字母和连字符 (kebab-case)，如 `commercial-legal`
- Skill 名使用小写字母和连字符，如 `contract-review`
- 斜杠命令格式: `/<plugin>:<skill>`，如 `/commercial-legal:review`
- 文件名使用小写字母和连字符

## 文件格式

- 所有 JSON 文件使用 2 空格缩进
- 所有文本文件以换行符结尾
- 无尾部空格
- Markdown 表格保持列数一致
