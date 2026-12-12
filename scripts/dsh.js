// DSH 只发现一层技能。父技能进入目录，子技能作为章节按首次引用顺序加载。
import {
  existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync,
  renameSync, rmSync, writeFileSync,
} from "node:fs";
import path from "node:path";
import { parse, stringify } from "yaml";
import { createReferences } from "./dsh-references.js";

const DOMAIN_MAP = {
  "commercial-legal": "legal-commercial",
  "employment-legal": "legal-employment",
  "family-legal": "legal-family",
  "litigation-legal": "legal-litigation",
};

function parseSkill(directory) {
  const file = path.join(directory, "SKILL.md");
  if (!lstatSync(file).isFile()) throw new Error(`技能须为普通文件：${file}`);
  const raw = readFileSync(file, "utf8").replace(/\r\n/g, "\n");
  const match = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(raw);
  if (!match) throw new Error(`缺少 frontmatter：${file}`);
  const data = parse(match[1], { prettyErrors: false });
  const body = raw.slice(match[0].length).trimEnd();
  if (typeof data?.name !== "string" || !/^[a-z][a-z0-9-]*$/.test(data.name)
      || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/.test(data.name)) {
    throw new Error(`非法技能名：${file}`);
  }
  if (typeof data.description !== "string" || !data.description.trim() || !body.trim()) {
    throw new Error(`缺少技能说明或正文：${file}`);
  }
  return { dir: path.basename(directory), name: data.name, description: data.description.replace(/\s+/g, " ").trim(), body };
}

function directories(root) {
  return readdirSync(root).sort().filter(name => {
    const dir = path.join(root, name);
    const entry = lstatSync(dir);
    if (entry.isSymbolicLink()) throw new Error(`不支持符号链接：${dir}`);
    return entry.isDirectory() && name !== "_shared";
  });
}

function collectDomain(root, domain) {
  const skills = path.join(root, domain, "skills");
  for (const dir of [path.join(root, domain), skills]) {
    if (!lstatSync(dir).isDirectory()) throw new Error(`语料目录无效：${dir}`);
  }
  const parents = [];
  for (const dir of directories(skills)) {
    const source = path.join(skills, dir);
    const parent = parseSkill(source);
    const children = [];
    for (const child of directories(source)) {
      const childDir = path.join(source, child);
      if (existsSync(path.join(childDir, "SKILL.md"))) children.push(parseSkill(childDir));
    }
    parents.push({ ...parent, children });
  }
  if (!parents.length) throw new Error(`分域没有父技能：${domain}`);
  return parents;
}

function buildIndex(allDomains) {
  const topLevelByDomainDir = new Map();
  const uniqueChildByDomainDir = new Map();
  const childByDomainParentDir = new Map();
  const names = new Set();
  for (const [domain, parents] of Object.entries(allDomains)) {
    for (const parent of parents) {
      if (names.has(parent.name)) throw new Error(`技能重名：${parent.name}`);
      names.add(parent.name);
      topLevelByDomainDir.set(`${domain}/${parent.dir}`, parent.name);
      const headings = new Set();
      for (const child of parent.children) {
        if (headings.has(child.name)) throw new Error(`子技能章节重名：${parent.name}/${child.name}`);
        headings.add(child.name);
        const ref = { parentName: parent.name, childName: child.name };
        childByDomainParentDir.set(`${domain}/${parent.dir}/${child.dir}`, ref);
        const key = `${domain}/${child.dir}`;
        uniqueChildByDomainDir.set(key, uniqueChildByDomainDir.has(key) ? "AMBIGUOUS" : ref);
      }
    }
  }
  return { topLevelByDomainDir, uniqueChildByDomainDir, childByDomainParentDir };
}

function rewriteRefs(text, ctx) {
  const unresolved = [];

  // 斜杠命令。目标可能是：本父技能的子技能目录名 / 本域或他域顶层技能目录名 /
  // 域内其他父技能的子技能（域内目录名唯一时才可安全定向）/ 语料仓悬空引用。
  text = text.replace(/(`?)\/([a-z]+-legal):([a-z0-9-]+)\1/g, (full, _quote, dom, target) => {
    const child = dom === ctx.corpusDomain && ctx.childrenByDir.get(target);
    if (child) return `「子技能：${child.name}」章节（见本文档）`;
    const mounted = ctx.topLevelByDomainDir.get(`${dom}/${target}`);
    if (mounted) return `\`${mounted}\` 技能`;
    const crossParent = ctx.uniqueChildByDomainDir.get(`${dom}/${target}`);
    if (crossParent === "AMBIGUOUS") {
      unresolved.push(full);
      return full;
    }
    if (crossParent) {
      return `\`${crossParent.parentName}\` 技能的「子技能：${crossParent.childName}」章节`;
    }
    // 语料仓中不存在的技能（悬空引用）：明示不可用，保持流程可降级。
    return `「${target}」（本环境未提供该技能，此步由律师线下执行或跳过）`;
  });

  // 子技能路径（含可选的域前缀 / skills 前缀 / 反引号内出现）。
  text = text.replace(
    /(`?)((?:([a-z-]+)\/)?skills\/([a-z0-9-]+)\/([a-z0-9-]+)\/SKILL\.md)(`?)/g,
    (full, open, ref, dom, parentDir, childDir, close) => {
      if ((!dom || dom === ctx.corpusDomain) && parentDir === ctx.parentDir) {
        const child = ctx.childrenByDir.get(childDir);
        if (child) return `${open}本文档「子技能：${child.name}」章节${close}`;
      }
      const cross = ctx.childByDomainParentDir.get(`${dom ?? ctx.corpusDomain}/${parentDir}/${childDir}`);
      if (cross) {
        // 输出自带反引号，吞掉原文包裹路径的一对反引号，避免嵌套。
        const [o, c] = open && close ? ["", ""] : [open, close];
        return `${o}\`${cross.parentName}\` 技能的「子技能：${cross.childName}」章节${c}`;
      }
      unresolved.push(ref);
      return full;
    }
  );

  // 裸 <childDir>/SKILL.md 形式。
  text = text.replace(/(?<![a-z0-9/-])([a-z0-9-]+)\/SKILL\.md/g, (full, childDir) => {
    const child = ctx.childrenByDir.get(childDir);
    if (child) return `本文档「子技能：${child.name}」章节`;
    return full;
  });

  if (unresolved.length) {
    throw new Error(`${ctx.corpusDomain}/${ctx.parentDir}: 未解析的旧引用：${unresolved.join("、")}`);
  }
  return ctx.references(text);
}

function preamble() {
  return `> **墨律桌面环境适配说明**（物化管线自动生成）：
> - 本文档已把全部子技能**内联**为「子技能」章节；原文对子技能路径或斜杠命令的引用均已改写为文档内引用。
> - 实践配置文件（\`CLAUDE.md\`）在本环境**不存在**：读取不到时一律按模板默认值处理，**不要**尝试创建或写入 CLAUDE.md。
> - \`../_shared/\` 参考文档随技能包提供（含本域引用库与语料仓跨插件参考：尽调 playbook、文档交付 QA、主体资格陷阱等）；若读取被沙箱拒绝，按各文档的默认约定处理。
> - 原文引用的 \`shared/research-gate/SKILL.md\` 与 \`shared/legal-document-intake/SKILL.md\` 在本环境由系统护栏承担（研究闸口、引用审计、\`[CLARIFY:]\` 澄清、人审标记、交叉复核）；不要尝试读取这两个路径，按护栏执行即可。
> - 委托人交付材料的授权不能代替墨律的模型传输确认。遵守用户指定的处理限制，发送前提醒脱敏。
> - 用户已明确输出格式与保存位置时不重复询问。目标不明、可能覆盖原件或涉及外部发送时以 \`[CLARIFY:]\` 确认。
`;
}

function composeParent(parent, ctx) {
  // 子技能按父文档正文首次引用顺序排列，未被引用的按目录名附后。
  const order = [];
  for (const c of parent.children) {
    const idx = parent.body.indexOf(c.dir);
    order.push({ c, idx: idx === -1 ? Number.MAX_SAFE_INTEGER : idx });
  }
  order.sort((a, b) => a.idx - b.idx || a.c.dir.localeCompare(b.c.dir));

  let doc = preamble() + "\n";
  doc += parent.body.trimEnd() + "\n";

  for (const { c } of order) {
    doc += `\n\n---\n\n# 子技能：${c.name}\n\n`;
    doc += `> 原独立子技能 \`${c.dir}\`：${c.description}\n\n`;
    doc += c.body.trimEnd() + "\n";
  }

  const description = rewriteRefs(parent.description, ctx);
  const header = stringify({ name: parent.name, description }, { lineWidth: 0, singleQuote: false });
  return `---\n${header}---\n\n${rewriteRefs(doc, ctx)}`;
}

// 只生成新目录，既有版本的切换、预算与回滚由使用方负责。
export function convertToDsh(root, output) {
  const allDomains = {};
  for (const domain of Object.keys(DOMAIN_MAP)) allDomains[domain] = collectDomain(root, domain);
  const index = buildIndex(allDomains);
  if (existsSync(output) && (!lstatSync(output).isDirectory() || readdirSync(output).length)) {
    throw new Error(`输出目录必须为空：${output}`);
  }
  mkdirSync(path.dirname(output), { recursive: true });
  const stage = mkdtempSync(`${output}.tmp-`);
  try {
    for (const [corpusDomain, parents] of Object.entries(allDomains)) {
      const target = path.join(stage, DOMAIN_MAP[corpusDomain]);
      mkdirSync(target);
      const references = createReferences(root, corpusDomain, path.join(target, "_shared"));
      for (const parent of parents) {
        const text = composeParent(parent, {
          ...index, references, corpusDomain, parentDir: parent.dir,
          childrenByDir: new Map(parent.children.map(c => [c.dir, c])),
        });
        const out = path.join(target, parent.name);
        mkdirSync(out);
        writeFileSync(path.join(out, "SKILL.md"), text);
      }
    }
    renameSync(stage, output);
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
  const parents = Object.values(allDomains).flat();
  const children = parents.reduce((count, parent) => count + parent.children.length, 0);
  console.log(`DSH 物化完成：${parents.length} 父技能（内联 ${children} 子技能）`);
}
