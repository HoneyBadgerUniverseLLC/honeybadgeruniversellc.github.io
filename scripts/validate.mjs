#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { Script } from 'node:vm';
import { parse } from 'parse5';
import { format } from 'prettier';

const root = process.cwd();
const site = 'https://honeybadgeruniverse.com';
const errors = [];
const fail = (file, message) => errors.push(`${file}: ${message}`);
const read = (file) => fs.readFileSync(path.join(root, file), 'utf8');

function walk(dir = '.') {
  return fs.readdirSync(path.join(root, dir), { withFileTypes: true }).flatMap((entry) => {
    if (entry.name.startsWith('.') || entry.name === 'node_modules') return [];
    const file = path.join(dir, entry.name);
    return entry.isDirectory() ? walk(file) : [file];
  });
}

function* descendants(node) {
  yield node;
  for (const child of node.childNodes ?? []) yield* descendants(child);
}

const attrs = (node) =>
  Object.fromEntries((node.attrs ?? []).map(({ name, value }) => [name, value]));
const text = (node) =>
  [...descendants(node)]
    .filter((child) => child.nodeName === '#text')
    .map((child) => child.value)
    .join('');

const files = walk();
const pages = new Map();
for (const file of files.filter((file) => file.endsWith('.html'))) {
  const document = parse(read(file), {
    onParseError: (error) =>
      fail(file, `HTML parse error ${error.code} at line ${error.startLine}`),
  });
  const nodes = [...descendants(document)].filter((node) => node.tagName);
  const ids = new Set();
  for (const node of nodes) {
    const { id } = attrs(node);
    if (!id) continue;
    if (ids.has(id)) fail(file, `duplicate id: ${id}`);
    ids.add(id);
  }
  pages.set(file, { nodes, ids });
}

function checkLocalReference(file, value) {
  if (!value) return;
  let url;
  try {
    url = new URL(value, `${site}/${file}`);
  } catch {
    fail(file, `invalid link or asset URL: ${value}`);
    return;
  }
  if (url.origin !== site) return;
  let target;
  try {
    target = decodeURIComponent(url.pathname).replace(/^\/+/, '');
    const diskPath = path.join(root, target);
    if (fs.statSync(diskPath).isDirectory()) target = path.join(target, 'index.html');
    if (!fs.statSync(path.join(root, target)).isFile()) throw new Error('not a file');
    if (
      url.hash &&
      pages.has(target) &&
      !pages.get(target).ids.has(decodeURIComponent(url.hash.slice(1)))
    ) {
      fail(file, `missing fragment: ${value}`);
    }
  } catch {
    fail(file, `missing local file or invalid path: ${value}`);
  }
}

async function checkCss(file, css) {
  try {
    await format(css, { parser: 'css' });
  } catch (error) {
    fail(file, `invalid stylesheet: ${error.message}`);
  }
  for (const [, , value] of css.matchAll(/url\(\s*(['"]?)([^)'"]+)\1\s*\)/g)) {
    checkLocalReference(file, value.trim());
  }
}

for (const [file, { nodes }] of pages) {
  const tags = (name) => nodes.filter((node) => node.tagName === name);
  if (!/^<!doctype html>/i.test(read(file).trimStart())) fail(file, 'missing doctype');
  if (!attrs(tags('html')[0] ?? {}).lang) fail(file, 'missing html language');
  if (!tags('title').some((node) => text(node).trim())) fail(file, 'missing page title');
  if (!tags('meta').some((node) => attrs(node).name === 'viewport')) fail(file, 'missing viewport');
  if (tags('h1').length !== 1) fail(file, 'expected exactly one h1');
  if (tags('main').length !== 1) fail(file, 'expected exactly one main landmark');

  for (const node of nodes) {
    const a = attrs(node);
    if (node.tagName === 'img' && !('alt' in a)) fail(file, 'image without alt attribute');
    if (a.target === '_blank' && !/\b(noopener|noreferrer)\b/.test(a.rel ?? '')) {
      fail(file, `target="_blank" without safe rel: ${a.href}`);
    }
    for (const value of [a.href, a.src, a.poster]) checkLocalReference(file, value);
    if (node.tagName === 'style') await checkCss(file, text(node));
    if (node.tagName === 'script' && !a.src) {
      try {
        if (a.type === 'application/ld+json') JSON.parse(text(node));
        else if (!a.type || a.type === 'text/javascript') new Script(text(node));
      } catch (error) {
        fail(file, `invalid inline script: ${error.message}`);
      }
    }
  }
}

const styles = files.filter((file) => file.endsWith('.css'));
const scripts = files.filter((file) => /\.[cm]?js$/.test(file));
for (const file of styles) await checkCss(file, read(file));
for (const file of scripts) {
  try {
    execFileSync(process.execPath, ['--check', file], { stdio: 'pipe' });
  } catch (error) {
    fail(file, `script syntax: ${error.stderr?.toString().trim() || error.message}`);
  }
}
for (const file of files.filter((file) => file.endsWith('.json'))) {
  try {
    JSON.parse(read(file));
  } catch (error) {
    fail(file, `invalid JSON: ${error.message}`);
  }
}

if (errors.length) {
  console.error(errors.join('\n'));
  process.exitCode = 1;
} else {
  console.log(
    `Validated ${pages.size} HTML pages, ${styles.length} stylesheets, ${scripts.length} scripts and local links/assets.`,
  );
}
