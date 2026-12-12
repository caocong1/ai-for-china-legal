import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { parse } from "yaml";

const cli = fileURLToPath(new URL("./convert-skills.js", import.meta.url));
const domains = ["commercial", "employment", "family", "litigation"];

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), "legal-dsh-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const output = join(root, "dist/dsh");
  function write(relative, content) {
    const file = join(root, relative);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, content);
  }
  function skill(domain, dir, name, body = "正文") {
    write(`${domain}-legal/skills/${dir}/SKILL.md`,
      `---\r\nname: ${name}\r\ndescription: >-\r\n  说明: 一\r\n  二\r\n---\r\n${body}\r\n`);
  }
  for (const domain of domains) skill(domain, "parent", domain);
  function run() {
    const result = spawnSync(process.execPath, [cli, "--to", "dsh", "--input", root, "--output", output],
      { encoding: "utf8" });
    assert.ifError(result.error);
    return result;
  }
  return { root, output, write, skill, run };
}

test("dsh flattens only four domains, inlines children and resolves domain-qualified references", t => {
  const { output, write, skill, run } = fixture(t);
  skill("commercial", "parent", "commercial", [
    "child/SKILL.md，`/commercial-legal:child`",
    "`/employment-legal:child`，`employment-legal/skills/parent/child/SKILL.md`",
    "`/family-legal:parent`，`/commercial-legal:absent`",
    "employment-legal/skills/_shared/list.md",
  ].join("\n"));
  skill("commercial", "parent/child", "local-review", "子技能内容");
  skill("employment", "parent/child", "remote-review");
  skill("ip", "other", "excluded");
  write("employment-legal/skills/_shared/list.md", "外域清单");
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(readdirSync(output).sort(), domains.map(d => `legal-${d}`));
  const base = join(output, "legal-commercial");
  assert.deepEqual(readdirSync(base).sort(), ["_shared", "commercial"]);
  const text = readFileSync(join(base, "commercial/SKILL.md"), "utf8");
  assert.deepEqual(parse(text.split("---")[1]), { name: "commercial", description: "说明: 一 二" });
  assert.match(text, /# 子技能：local-review[\s\S]*子技能内容/);
  assert.equal(text.match(/子技能：remote-review/g)?.length, 2);
  assert.match(text, /`family` 技能/);
  assert.match(text, /本环境未提供该技能/);
  assert.match(text, /不能代替墨律的模型传输确认/);
  assert.doesNotMatch(text, /\x60\x60|\/commercial-legal:|child\/SKILL\.md/);
  assert.match(text, /\.\.\/_shared\/employment-legal\/list\.md/);
  assert.equal(readFileSync(join(base, "_shared/employment-legal/list.md"), "utf8"), "外域清单");
});

test("rewrites shortcuts in the catalog and preserves quoted description values", t => {
  const { output, write, run } = fixture(t);
  write("family-legal/skills/parent/SKILL.md",
    '---\nname: family\ndescription: "Review: /family-legal:parent #1"\n---\n正文\n');
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  const text = readFileSync(join(output, "legal-family/family/SKILL.md"), "utf8");
  assert.equal(parse(text.split("---")[1]).description, "Review: `family` 技能 #1");
});

for (const [label, change] of [
  ["empty domain", ({ root }) => rmSync(join(root, "family-legal/skills/parent"), { recursive: true })],
  ["missing parent", ({ root, skill }) => {
    rmSync(join(root, "family-legal/skills/parent/SKILL.md"));
    skill("family", "parent/child", "orphan");
  }],
  ["empty description", ({ write }) => write("family-legal/skills/parent/SKILL.md", "---\nname: test\ndescription:\nargument-hint: some\n---\n正文")],
  ["duplicate name", ({ skill }) => skill("family", "parent", "employment")],
  ["invalid name", ({ skill }) => skill("litigation", "parent", "../outside")],
  ["reserved name", ({ skill }) => skill("litigation", "parent", "con")],
  ["missing reference", ({ skill }) => skill("family", "parent", "family", "ip-legal/skills/_shared/missing.md")],
  ["unknown child", ({ skill }) => skill("family", "parent", "family", "skills/parent/gone/SKILL.md")],
  ["ambiguous shortcut", ({ skill }) => {
    skill("family", "parent", "family", "/commercial-legal:same");
    skill("commercial", "parent/same", "first");
    skill("commercial", "another", "another");
    skill("commercial", "another/same", "second");
  }],
]) {
  test(`dsh rejects ${label} without partial output`, t => {
    const f = fixture(t);
    change(f);
    const result = f.run();
    assert.equal(result.status, 1);
    assert.match(result.stderr, /DSH/);
    assert.equal(existsSync(f.output), false);
  });
}

test("dsh never overwrites an existing nonempty destination", t => {
  const { write, run, output } = fixture(t);
  write("dist/dsh/previous", "旧版");
  assert.equal(run().status, 1);
  assert.deepEqual(readdirSync(output), ["previous"]);
  assert.equal(readFileSync(join(output, "previous"), "utf8"), "旧版");
});

test("all still uses a single skills folder and only the three legacy targets", t => {
  const { root, output, write } = fixture(t);
  write("demo/skills/review/SKILL.md", "---\nname: review\ndescription: Review\n---\n## 目的\n核查\n## 输出格式\n清单\n");
  const result = spawnSync(process.execPath,
    [cli, "--to", "all", "--input", join(root, "demo/skills"), "--output", output], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(readdirSync(output).sort(), ["kimi", "opencode", "standalone"]);
  assert.equal(JSON.parse(readFileSync(join(output, "kimi/manifest.json"), "utf8")).skills[0].name, "review");
  assert.equal(parse(readFileSync(join(output, "opencode/plugin.yaml"), "utf8")).skills[0].name, "review");
  assert.match(readFileSync(join(output, "standalone/review/prompts/user-template.md"), "utf8"), /清单/);
});
