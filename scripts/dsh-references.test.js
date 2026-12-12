import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";
import { createReferences } from "./dsh-references.js";

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), "dsh-references-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const destination = join(root, "output", "_shared");
  function write(file, text) {
    const full = join(root, file);
    mkdirSync(dirname(full), { recursive: true });
    writeFileSync(full, text);
    return full;
  }
  return {
    root, destination, write,
    create: () => createReferences(root, "home-legal", destination),
    read: file => readFileSync(join(destination, file), "utf8"),
  };
}

test("flat references preserve domain identity and resolve transitive links and cycles", t => {
  const { destination, write, read, create } = fixture(t);
  write("home-legal/skills/_shared/local.md", "shared/references/guide.md");
  write("home-legal/skills/_shared/README.md", "ignored");
  write("shared/references/guide.md", "home-legal/skills/_shared/local.md and other-legal/skills/_shared/local.md");
  write("other-legal/skills/_shared/local.md", "`details.md` `optional.md` shared/references/guide.md");
  write("other-legal/skills/_shared/details.md", "skills/_shared/local.md third-legal/skills/_shared/local.md");
  write("other-legal/skills/_shared/unused.md", "unused");
  write("third-legal/skills/_shared/local.md", "third-legal/skills/_shared/local.md home-legal/skills/_shared/local.md");
  const rewrite = create();
  assert.equal(read("local.md"), "guide.md");
  assert.equal(read("guide.md"), "local.md and other-legal/local.md");
  assert.equal(read("other-legal/local.md"), "`details.md` `optional.md` ../guide.md");
  assert.equal(read("other-legal/details.md"), "local.md ../third-legal/local.md");
  assert.equal(read("third-legal/local.md"), "local.md ../local.md");
  assert.equal(existsSync(join(destination, "README.md")), false);
  assert.equal(existsSync(join(destination, "other-legal/unused.md")), false);
  assert.equal(rewrite("见 `skills/_shared/local.md`、[指南](shared/references/guide.md#part)"),
    "见 `../_shared/local.md`、[指南](../_shared/guide.md#part)");
  assert.equal(rewrite("other-legal/skills/_shared/local.md"), "../_shared/other-legal/local.md");
  assert.equal(rewrite("other-legal/skills/_shared/unused.md"), "../_shared/other-legal/unused.md");
  assert.equal(read("other-legal/unused.md"), "unused");
});

test("rejects missing, nonportable or escaping paths and never mounts a reference as a skill", t => {
  const { write, create } = fixture(t);
  write("home-legal/skills/_shared/local.md", "local");
  const rewrite = create();
  for (const path of [
    "other-legal/skills/_shared/missing.md", "shared/references/missing.md", "skills/_shared/missing.md",
    "../home-legal/skills/_shared/local.md", "/skills/_shared/local.md", "skills/_shared/../local.md",
    "skills/_shared/local.md/other.md", "skills/_shared/..\\local.md", "skills/_shared/NUL.md",
    "skills/_shared/SKILL.md", "other-legal/skills/_shared/skill.md",
  ]) assert.throws(() => rewrite(path), undefined, path);
});

for (const [name, content, error] of [
  ["Same.md", "global", /重名/],
  ["SKILL.md", "illegal", /SKILL\.md/i],
  ["transitive.md", "third-legal/skills/_shared/missing.md", /missing\.md/],
]) {
  test(`rejects invalid shared input ${name}`, t => {
    const { write, create } = fixture(t);
    write("home-legal/skills/_shared/same.md", "local");
    write(`shared/references/${name}`, content);
    assert.throws(create, error);
  });
}

test("rejects links in source files, source directories and destinations", t => {
  const { root, destination, write, create } = fixture(t);
  const outside = write("unrelated/extra.md", "private");
  mkdirSync(join(root, "home-legal/skills/_shared"), { recursive: true });
  const linked = join(root, "home-legal/skills/_shared/linked.md");
  symlinkSync(outside, linked);
  assert.throws(create, /链接/);
  rmSync(linked);
  symlinkSync(join(root, "unrelated"), join(root, "other-legal"), "dir");
  assert.throws(() => create()("other-legal/skills/_shared/extra.md"), /链接/);
  mkdirSync(dirname(destination), { recursive: true });
  symlinkSync(join(root, "unrelated"), destination, "dir");
  write("shared/references/extra.md", "public");
  assert.throws(create, /链接/);
  assert.equal(readFileSync(outside, "utf8"), "private");
});
