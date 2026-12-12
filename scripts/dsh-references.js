import { lstatSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join, posix } from "node:path";

// Match the whole path, including invalid segments, before validating its components.
const reference = /(?<![\w.\\/-])([\w.:%+@=~\\/-]*[\\/])?(skills[\\/]_shared|shared[\\/]references)[\\/]([\w.:%+@=~\\/-]+\.md)(?![\w\\/-])/gi;

function validateName(name) {
  if (!/^[a-z0-9_-][a-z0-9._-]*$/i.test(name) || name.endsWith(".")
      || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name)) {
    throw new Error(`非法参考路径：${name}`);
  }
}

function inspect(file) {
  const entry = lstatSync(file, { throwIfNoEntry: false });
  if (entry?.isSymbolicLink()) throw new Error(`参考路径不能包含符号链接：${file}`);
  return entry;
}

// The home domain and common references share one directory. Other domains
// are namespaced, since their legal-basis-conventions.md files differ.
export function createReferences(root, domain, destination) {
  validateName(domain);
  inspect(root);
  inspect(destination);
  const copied = new Map();

  function sourceDirectory(owner) {
    if (owner !== null) validateName(owner);
    let dir = root;
    const parts = owner === null ? ["shared", "references"] : [owner, "skills", "_shared"];
    for (const part of parts) {
      dir = join(dir, part);
      inspect(dir);
    }
    return dir;
  }

  function copy(owner, name) {
    validateName(name);
    if (/^(skill|readme)\.md$/i.test(name)) throw new Error(`非法参考文档：${name}`);
    const source = join(sourceDirectory(owner), name);
    const subdir = owner === null || owner === domain ? "" : owner;
    const target = posix.join(subdir, name);
    const key = target.toLowerCase();
    if (copied.has(key)) {
      if (copied.get(key) !== source) throw new Error(`_shared 重名：${target}`);
      return target;
    }
    if (!inspect(source)?.isFile()) throw new Error(`参考文档不存在：${source}`);
    copied.set(key, source); // Mark before descending through self-links or cycles.
    const output = join(destination, target);
    inspect(dirname(output));
    mkdirSync(dirname(output), { recursive: true });
    const text = rewrite(readFileSync(source, "utf8"), owner, subdir);
    writeFileSync(output, text, { flag: "wx" });
    return target;
  }

  function rewrite(text, owner, from) {
    if (from) {
      // Foreign documents may name a sibling without its directory. Ignore
      // unrelated filenames such as CLAUDE.md when no such sibling exists.
      for (const [, name] of text.matchAll(/`([\w.-]+\.md)`/gi)) {
        if (inspect(join(sourceDirectory(owner), name))) copy(owner, name);
      }
    }
    return text.replace(reference, (full, prefix, folder, name) => {
      const common = folder === "shared/references";
      if (full.includes("\\") || (common ? prefix : folder !== "skills/_shared")) {
        throw new Error(`非法参考路径：${full}`);
      }
      const scope = prefix ? prefix.slice(0, -1) : owner ?? domain;
      const target = copy(common ? null : scope, name);
      return from === null ? `../_shared/${target}` : posix.relative(from, target);
    });
  }

  for (const owner of [domain, null]) {
    const dir = sourceDirectory(owner);
    if (!inspect(dir)) continue;
    for (const name of readdirSync(dir).sort()) {
      if (/\.md$/i.test(name) && !/^README\.md$/i.test(name)) copy(owner, name);
    }
  }
  return text => rewrite(text, domain, null);
}
