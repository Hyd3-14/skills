#!/usr/bin/env node
// check-pr-tree.mjs — verify the file tree in a PR body against the PR's real diff.
//
// The tree notation (from the lean-pr skill):
//   - The tree is a ```diff fenced block built from branch glyphs (├──, └──, │).
//   - The leading sign of each row states the direction of the change:
//     '+' additions only, '-' deletions only, ' ' both. A new file is '+',
//     a deleted file is '-'.
//   - Every file row carries a trailing '#' comment with both the line
//     counts ('# +40 -2') and a short summary of the file's role or change.
//     A comment with counts only, or only the new/deleted marker, fails.
//     New files are marked 新規, deleted files 削除.
//   - Directory rows follow the same sign rule and carry no counts.
//
// This script checks those mechanical rules against the actual changed-file
// list, so a wrong sign or count fails CI instead of relying on the author
// remembering the notation.
//
// Usage:
//   node check-pr-tree.mjs --body pr-body.md --files files.json
//   node check-pr-tree.mjs --body pr-body.md --git-diff origin/main...HEAD
//
// --files takes a JSON array shaped like the GitHub API response for
// "List pull requests files": [{filename, additions, deletions, status}].
// status is one of added / removed / modified / renamed / copied / changed.
// --git-diff runs `git diff --numstat -z` and `--name-status -z` for a range
// and builds the same list locally.
// --base-dirs takes a text file listing the directories of the base tree
// (one per line, trailing slash). It enables the directory sign check;
// --git-diff derives the same list from the range's base ref automatically.
//
// A body containing the HTML comment <!-- pr-tree: skip --> is exempt
// (for typo-only or wording-only PRs where the template allows omitting
// the tree). The exemption is reported, never silent.

import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i++) {
    const key = argv[i];
    if (key === '--body' || key === '--files' || key === '--git-diff' || key === '--base-dirs') {
      args[key.slice(2)] = argv[++i];
    } else {
      throw new Error(`unknown argument: ${key}`);
    }
  }
  if (!args.body) throw new Error('--body is required');
  if (!args.files && !args['git-diff']) throw new Error('one of --files or --git-diff is required');
  return args;
}

function readBody(path) {
  if (path === '-') return readFileSync(0, 'utf8');
  return readFileSync(path, 'utf8');
}

function filesFromGitDiff(range) {
  const numstat = execFileSync('git', ['diff', '--numstat', '-z', range], { encoding: 'utf8' });
  const counts = new Map();
  for (const entry of numstat.split('\0')) {
    if (!entry) continue;
    const m = entry.match(/^(\d+|-)\t(\d+|-)\t(.+)$/s);
    if (!m) continue;
    counts.set(m[3], {
      additions: m[1] === '-' ? 0 : Number(m[1]),
      deletions: m[2] === '-' ? 0 : Number(m[2]),
    });
  }
  const nameStatus = execFileSync('git', ['diff', '--name-status', '-z', range], { encoding: 'utf8' });
  const parts = nameStatus.split('\0').filter(Boolean);
  const files = [];
  for (let i = 0; i < parts.length; i++) {
    const code = parts[i];
    if (code.startsWith('R') || code.startsWith('C')) {
      const oldPath = parts[++i];
      const newPath = parts[++i];
      const c = counts.get(newPath) ?? counts.get(oldPath) ?? { additions: 0, deletions: 0 };
      files.push({ filename: newPath, status: code.startsWith('R') ? 'renamed' : 'copied', ...c });
    } else {
      const path = parts[++i];
      const c = counts.get(path) ?? { additions: 0, deletions: 0 };
      const status = code === 'A' ? 'added' : code === 'D' ? 'removed' : 'modified';
      files.push({ filename: path, status, ...c });
    }
  }
  return files;
}

function extractDiffBlocks(body) {
  const blocks = [];
  const fence = /```diff[^\S\r\n]*\r?\n([\s\S]*?)```/g;
  let m;
  while ((m = fence.exec(body)) !== null) blocks.push(m[1]);
  return blocks;
}

// Parse one tree block into rows with reconstructed paths.
// Row shape: sign + prefix(glyphs) + token + optional '# comment'.
// Depth is the number of 4-column groups in the prefix; a token with no
// glyph prefix sits at depth 0.
function parseTree(block) {
  const rows = [];
  const stack = [];
  const lines = block.split(/\r?\n/);
  lines.forEach((line, idx) => {
    if (!line.trim()) return;
    const sign = line[0];
    if (!['+', '-', ' '].includes(sign)) {
      rows.push({ lineNo: idx + 1, error: `row does not start with a sign character (+, -, or space): ${JSON.stringify(line)}` });
      return;
    }
    let rest = line.slice(1);
    let comment = '';
    const hashIdx = rest.indexOf('#');
    if (hashIdx >= 0) {
      comment = rest.slice(hashIdx + 1).trim();
      rest = rest.slice(0, hashIdx).trimEnd();
    }
    const tokenMatch = rest.match(/^(.*?)(\S+)\s*$/);
    if (!tokenMatch) {
      rows.push({ lineNo: idx + 1, error: `could not parse row: ${JSON.stringify(line)}` });
      return;
    }
    const prefix = tokenMatch[1];
    const token = tokenMatch[2];
    const depth = Math.round([...prefix].length / 4);
    const isDir = token.endsWith('/');
    const parents = stack.slice(0, depth);
    const path = [...parents, token].join('');
    if (isDir) {
      stack[depth] = token;
      stack.length = depth + 1;
    }
    rows.push({ lineNo: idx + 1, sign, token, isDir, depth, path, comment });
  });
  return rows;
}

function parseCounts(comment) {
  // The notation writes the non-zero side only for one-sided changes
  // ('# +49 新規', '# -12 削除') and both sides otherwise ('# +40 -2').
  const normalized = comment.replace(/−/g, '-');
  const add = normalized.match(/\+(\d+)/);
  const del = normalized.match(/(?<![\w+])-(\d+)/);
  if (!add && !del) return null;
  return {
    additions: add ? Number(add[1]) : 0,
    deletions: del ? Number(del[1]) : 0,
  };
}

// A file row's comment must carry a summary as well as the counts: strip
// the count tokens (+N / -M), the new/deleted markers (新規 / 削除, or the
// English 'new file' / 'deleted'), and all punctuation and whitespace —
// if nothing is left, the row has no summary.
function summaryRemainder(comment) {
  return comment
    .replace(/−/g, '-')
    .replace(/[+-]\d+/g, '')
    .replace(/新規/g, '')
    .replace(/削除/g, '')
    .replace(/new file/gi, '')
    .replace(/deleted/gi, '')
    .replace(/[\s\p{P}\p{S}]+/gu, '');
}

function expectedSign(file) {
  if (file.status === 'added') return '+';
  if (file.status === 'removed') return '-';
  if (file.additions > 0 && file.deletions === 0) return '+';
  if (file.additions === 0 && file.deletions > 0) return '-';
  return ' ';
}

function check(body, files, baseDirs = null) {
  const errors = [];
  if (body.includes('pr-tree: skip')) {
    return { errors, skipped: true };
  }
  const blocks = extractDiffBlocks(body);
  if (blocks.length === 0) {
    errors.push('no ```diff tree block found in the PR body (add the change tree, or mark the PR with <!-- pr-tree: skip --> when the template allows omitting it)');
    return { errors, skipped: false };
  }
  let rows = blocks.flatMap(parseTree);
  for (const row of rows) {
    if (row.error) errors.push(`line ${row.lineNo}: ${row.error}`);
  }
  rows = rows.filter((r) => !r.error);

  // A lone depth-0 directory that no real path starts with is a virtual
  // root (usually the repository name). Strip it from every path.
  const actualFirst = new Set(files.map((f) => f.filename.split('/')[0]));
  const firstRow = rows[0];
  if (firstRow && firstRow.isDir && firstRow.depth === 0 && !actualFirst.has(firstRow.token.replace(/\/$/, ''))) {
    const root = firstRow.token;
    for (const row of rows) {
      if (row.path.startsWith(root)) row.path = row.path.slice(root.length);
    }
    rows = rows.filter((r) => r !== firstRow);
  }

  const fileRows = rows.filter((r) => !r.isDir);
  const dirRows = rows.filter((r) => r.isDir);
  const byPath = new Map(files.map((f) => [f.filename, f]));
  const seen = new Set();

  for (const row of fileRows) {
    const file = byPath.get(row.path);
    if (!file) {
      errors.push(`line ${row.lineNo}: ${row.path} is in the tree but not in the PR diff`);
      continue;
    }
    if (seen.has(row.path)) {
      errors.push(`line ${row.lineNo}: ${row.path} appears more than once in the tree`);
      continue;
    }
    seen.add(row.path);
    const want = expectedSign(file);
    if (row.sign !== want) {
      errors.push(`line ${row.lineNo}: ${row.path} starts with ${JSON.stringify(row.sign)} but the change direction requires ${JSON.stringify(want)} (status=${file.status}, +${file.additions} -${file.deletions})`);
    }
    const counts = parseCounts(row.comment);
    if (!counts) {
      errors.push(`line ${row.lineNo}: ${row.path} has no line counts in its '#' comment (expected counts +${file.additions} -${file.deletions})`);
    } else if (counts.additions !== file.additions || counts.deletions !== file.deletions) {
      errors.push(`line ${row.lineNo}: ${row.path} counts are +${counts.additions} -${counts.deletions} but the diff is +${file.additions} -${file.deletions}`);
    }
    if (counts && summaryRemainder(row.comment) === '') {
      errors.push(`line ${row.lineNo}: ${row.path} has line counts in its '#' comment but no summary (write counts and a short summary, e.g. '# +40 -2 <summary>')`);
    }
    if (file.status === 'added' && !row.comment.includes('新規')) {
      errors.push(`line ${row.lineNo}: ${row.path} is a new file but its comment does not say 新規`);
    }
    if (file.status === 'removed' && !row.comment.includes('削除')) {
      errors.push(`line ${row.lineNo}: ${row.path} is a deleted file but its comment does not say 削除`);
    }
  }
  for (const file of files) {
    if (!seen.has(file.filename)) {
      errors.push(`${file.filename} is in the PR diff but missing from the tree`);
    }
  }

  for (const row of dirRows) {
    if (parseCounts(row.comment)) {
      errors.push(`line ${row.lineNo}: directory ${row.path} carries line counts; directory rows must not`);
    }
    // Whether a directory already existed cannot be derived from the file
    // list alone (an existing directory can hold only new files). The sign
    // check runs only when the caller supplies the base tree's directories
    // (--base-dirs, or --git-diff which reads them from the base ref).
    if (!baseDirs) continue;
    const want = baseDirs.has(row.path) ? ' ' : '+';
    if (row.sign !== want) {
      errors.push(`line ${row.lineNo}: directory ${row.path} starts with ${JSON.stringify(row.sign)} but requires ${JSON.stringify(want)} (${want === ' ' ? 'the directory exists in the base tree' : 'the directory is new'})`);
    }
  }
  return { errors, skipped: false };
}

function main() {
  const args = parseArgs(process.argv);
  const body = readBody(args.body);
  const files = args.files
    ? JSON.parse(readFileSync(args.files, 'utf8'))
    : filesFromGitDiff(args['git-diff']);
  let baseDirs = null;
  if (args['base-dirs']) {
    baseDirs = new Set(readFileSync(args['base-dirs'], 'utf8').split(/\r?\n/).filter(Boolean));
  } else if (args['git-diff']) {
    const base = args['git-diff'].split(/\.\.\.?/)[0];
    const out = execFileSync('git', ['ls-tree', '-r', '-d', '--name-only', base], { encoding: 'utf8' });
    baseDirs = new Set(out.split('\n').filter(Boolean).map((d) => d + '/'));
  }
  const { errors, skipped } = check(body, files, baseDirs);
  if (skipped) {
    console.log('pr-tree: skipped (<!-- pr-tree: skip --> marker present)');
    return;
  }
  if (errors.length > 0) {
    console.error('PR body tree check failed:');
    for (const e of errors) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log(`pr-tree: ok (${files.length} files match the tree)`);
}

main();
