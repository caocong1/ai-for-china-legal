# 跨平台适配指南

## 概述

AI for China Legal 支持多个 Agent 平台：Qwen Code、Kimi Code、OpenCode 等。本文档说明各平台的适配要点。

## Qwen Code

### 技能格式

```markdown
---
name: skill-name
description: 技能描述
argument-hint: "[参数提示]"
---

# 技能标题

## 目的
...

## 工作流
...

## 输出
...
```

### 安装方式

1. 添加市场源
2. 选择插件
3. 运行冷启动访谈

### 特性

- 支持 YAML frontmatter
- 支持 Markdown 格式
- 支持 MCP 协议

## Kimi Code

### 技能格式

```json
{
  "name": "skill-name",
  "description": "技能描述",
  "argument_hint": "参数提示",
  "content": "技能内容 Markdown"
}
```

### 安装方式

1. 添加技能源
2. 选择插件
3. 运行设置命令

### 特性

- JSON 格式技能定义
- 兼容 Qwen Code 技能
- 支持 MCP 协议

## OpenCode

### 技能格式

```yaml
name: skill-name
description: 技能描述
argument_hint: 参数提示
content: |
  技能内容 Markdown...
```

### 安装方式

1. 添加插件源
2. 安装插件
3. 运行初始化

### 特性

- YAML 格式技能定义
- 轻量级实现
- 支持基础 MCP 协议

## 墨律桌面版（DSH）

在语料仓根目录运行以下命令。转换器读取商事、劳动、家事、诉讼四个插件以及这些技能引用的参考文档。

```bash
npm run test:dsh
npm run convert -- --to dsh --input . --output ./dist/dsh
```

每个域只把父技能放进目录，例如 `legal-commercial/commercial-equity-transaction-dd/SKILL.md`。子技能按章节内联。域内与通用文档放在 `_shared/`，跨域参考按来源放在 `_shared/<来源插件>/`，不会挂载来源插件的其他技能。目录里的同名参考必须能区分来源。

输出请选择不存在或为空的目录。再次导出时使用新的目录，防止残留旧技能。遇到缺件、空域或重名时，转换中止。墨律的 `scripts/materialize-corpus-skills.mjs` 调用这个入口，合并核心技能预算并负责版本切换和回滚。桌面端仍独立执行模型传输确认和脱敏提醒。

`--to all` 仍只转换 Kimi、OpenCode 和 standalone，输入为单个插件的 `skills/` 目录。

## 跨平台兼容层

### 技能转换工具

```bash
# Qwen Code → Kimi Code
npm run convert -- --from qwen --to kimi --input ./skills --output ./kimi-skills

# Qwen Code → OpenCode
npm run convert -- --from qwen --to opencode --input ./skills --output ./opencode-skills
```

顶层路由和动态 intake 可分别转换并与领域技能一起分发：

```bash
node scripts/convert-skills.js --to all \
  --input ./shared/ai-for-china-legal-workflow \
  --output ./dist/ai-for-china-legal-workflow

node scripts/convert-skills.js --to all \
  --input ./shared/legal-document-intake \
  --output ./dist/shared-legal-document-intake
```

各平台应把 `ai-for-china-legal-workflow` 的 description 用于自动发现，使自然语言「请使用 ai-for-china-legal 法律工作流」触发总路由。无论平台名称如何变化，动态 intake 的 `known / derived / material_missing / optional_missing` 判定、可观察 `INTAKE_DECISION`、微信 `[CLARIFY:]` 中继和律师人审门槛保持一致；模型品牌与额度不写入 skill。

### 平台检测

```javascript
// 检测当前平台
const platform = process.env.AGENT_PLATFORM || 'qwen';

switch (platform) {
  case 'qwen':
    // Qwen Code 特定逻辑
    break;
  case 'kimi':
    // Kimi Code 特定逻辑
    break;
  case 'opencode':
    // OpenCode 特定逻辑
    break;
}
```

## MCP 协议兼容

所有平台都支持基础 MCP 协议。连接器配置如下：

```json
{
  "mcpServers": {
    "server-name": {
      "command": "node",
      "args": ["path/to/server.js"],
      "env": {}
    }
  }
}
```

## 测试

```bash
# 测试所有平台兼容性
npm run test:compatibility

# 测试特定平台
npm run test:compatibility -- --platform qwen
npm run test:compatibility -- --platform kimi
npm run test:compatibility -- --platform opencode
```

## 发布

```bash
# 发布到所有平台
npm run publish:all

# 发布到特定平台
npm run publish -- --platform qwen
npm run publish -- --platform kimi
npm run publish -- --platform opencode
```
