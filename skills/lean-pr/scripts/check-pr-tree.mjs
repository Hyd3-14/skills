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
//   - The '#' comments start in one shared column across the whole tree:
//     the longest file row (sign + glyphs + name, counted in code points)
//     plus two spaces. A row whose removal would shrink that maximum by
//     20 or more characters is an outlier: it is excluded from the column
//     (recomputed without it, recursively) and carries just two spaces
//     before its '#'.
//   - Directory rows follow the same sign rule and carry no counts.
//
// This script checks those mechanical rules against the actual changed-file
// list, so a wrong sign or count fails CI instead of relying on the author
// remembering the notation.
//
// Usage:
//   node check-pr-tree.mjs --body pr-body.md --files files.json
//   node check-pr-tree.mjs --body pr-body.md --git-diff origin/main...HEAD
//   node check-pr-tree.mjs --fix --body pr-body.md --files files.json
//
// --fix rewrites the body file in place, aligning every tree's '#'
// comment column, then runs the normal checks against the fixed body.
// It combines with --files / --git-diff / --base-dirs as usual, and
// cannot be used with a body read from stdin ('--body -').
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
//
// The body must also carry exactly one Artifact decision line (from the
// lean-pr skill's artifact decision table), in one of these forms:
//   Artifact: [name](URL)
//   Artifact: [name](URL) (preview-not-enabled)
//   Artifact: none (small-single-fact)
//   Artifact: none (body-suffices)
// The skip marker does NOT exempt this line: not creating an artifact is
// a decision that must stay visible, with its reason code, instead of a
// silent omission that depends on the author's judgement in the moment.
//
// The body's level-2 headings are checked too. When the repository has a
// PR template, every '## ' heading of the template must appear in the
// body, in the template's order. The template is taken from --template
// when given, else auto-detected at .github/pull_request_template.md or
// .github/PULL_REQUEST_TEMPLATE/default.md relative to the current
// directory. When no template exists, the lean-pr fallback applies: the
// body must carry '## ELI5' and '## Evidence', in that order (the
// smallest pair the skill's no-template format allows). Headings the
// expectation does not list are reported as warnings, not errors.
// --no-headings skips this check. The skip marker does NOT exempt it.

import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i++) {
    const key = argv[i];
    if (key === '--body' || key === '--files' || key === '--git-diff' || key === '--base-dirs' || key === '--template') {
      args[key.slice(2)] = argv[++i];
    } else if (key === '--fix') {
      args.fix = true;
    } else if (key === '--no-headings') {
      args['no-headings'] = true;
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
    let head = line;
    let headLen = [...line].length;
    let hashPos = null;
    let commentSuffix = '';
    const hashIdx = rest.indexOf('#');
    if (hashIdx >= 0) {
      comment = rest.slice(hashIdx + 1).trim();
      rest = rest.slice(0, hashIdx).trimEnd();
      head = line.slice(0, 1 + hashIdx).trimEnd();
      headLen = [...head].length;
      hashPos = [...line.slice(0, 1 + hashIdx)].length;
      commentSuffix = line.slice(1 + hashIdx + 1);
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
    rows.push({ lineNo: idx + 1, sign, token, isDir, depth, path, comment, head, headLen, hashPos, commentSuffix });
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

// Compute the shared '#' column for one tree block. File rows with a
// comment take part; directory rows and comment-less rows do not.
// Returns a Map from row to the character position (in code points from
// the start of the line) where its '#' must start. The column is the
// longest participating row's head length + 2. A row is an outlier when
// removing it shrinks the maximum head length by 20 or more characters;
// outliers are excluded and the column is recomputed without them
// (recursively), and an outlier row itself expects just two spaces
// before its '#'.
function commentColumns(rows) {
  const expected = new Map();
  let pool = rows.filter((r) => !r.isDir && r.hashPos !== null);
  const outliers = [];
  while (pool.length > 1) {
    const longest = pool.reduce((a, b) => (b.headLen > a.headLen ? b : a));
    const rest = pool.filter((r) => r !== longest);
    const nextMax = Math.max(...rest.map((r) => r.headLen));
    if (longest.headLen - nextMax >= 20) {
      outliers.push(longest);
      pool = rest;
    } else {
      break;
    }
  }
  if (pool.length > 0) {
    const column = Math.max(...pool.map((r) => r.headLen)) + 2;
    for (const row of pool) expected.set(row, column);
  }
  for (const row of outliers) expected.set(row, row.headLen + 2);
  return expected;
}

// Rewrite every tree block in the body so each file row's '#' starts at
// its expected column. Only the padding before '#' changes; the head,
// the comment text, and everything outside the blocks stay untouched.
function fixBody(body) {
  return body.replace(/(```diff[^\S\r\n]*\r?\n)([\s\S]*?)(```)/g, (match, open, block, close) => {
    const rows = parseTree(block);
    const expected = commentColumns(rows);
    if (expected.size === 0) return match;
    const lines = block.split(/\r?\n/);
    for (const [row, column] of expected) {
      lines[row.lineNo - 1] = row.head + ' '.repeat(column - row.headLen) + '#' + row.commentSuffix;
    }
    return open + lines.join('\n') + close;
  });
}

function expectedSign(file) {
  if (file.status === 'added') return '+';
  if (file.status === 'removed') return '-';
  if (file.additions > 0 && file.deletions === 0) return '+';
  if (file.additions === 0 && file.deletions > 0) return '-';
  return ' ';
}

const ARTIFACT_SKIP_CODES = ['small-single-fact', 'body-suffices'];

function checkArtifactLine(body) {
  const errors = [];
  const lines = body.split(/\r?\n/).filter((l) => /^\s*(?:[-*]\s*)?Artifact:/.test(l));
  if (lines.length === 0) {
    errors.push('no Artifact decision line found in the PR body (write `Artifact: [name](URL)` when an artifact is attached, or `Artifact: none (<reason-code>)` with a code from: ' + ARTIFACT_SKIP_CODES.join(', ') + ')');
    return errors;
  }
  if (lines.length > 1) {
    errors.push(`expected exactly one Artifact decision line, found ${lines.length}`);
    return errors;
  }
  const rest = lines[0].replace(/^\s*(?:[-*]\s*)?Artifact:\s*/, '').trim();
  const noneMatch = rest.match(/^none\s*\(([a-z-]+)\)$/);
  if (noneMatch) {
    if (!ARTIFACT_SKIP_CODES.includes(noneMatch[1])) {
      errors.push(`Artifact reason code ${JSON.stringify(noneMatch[1])} is not one of: ${ARTIFACT_SKIP_CODES.join(', ')}`);
    }
    return errors;
  }
  if (/^none\b/.test(rest)) {
    errors.push(`malformed Artifact line: ${JSON.stringify(lines[0].trim())} (expected ` + '`Artifact: none (<reason-code>)`' + ')');
    return errors;
  }
  const hasLink = /\[[^\]]+\]\(https?:\/\/[^)]+\)/.test(rest) || /https?:\/\/\S+/.test(rest);
  if (!hasLink) {
    errors.push(`Artifact line declares an artifact but carries no link: ${JSON.stringify(lines[0].trim())} (write ` + '`Artifact: [name](URL)`' + ', adding ` (preview-not-enabled)` when it was placed on the linked issue instead)');
  }
  return errors;
}

// Level-2 headings of a markdown text, in order. Fenced code blocks and
// HTML comments are stripped first, so a '## ' inside a tree block or a
// template's guidance comments does not count as a heading.
function extractHeadings(text) {
  const noComments = text.replace(/<!--[\s\S]*?-->/g, '');
  const headings = [];
  let inFence = false;
  for (const line of noComments.split(/\r?\n/)) {
    if (/^\s*```/.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    if (line.startsWith('## ')) headings.push(line.slice(3).trim());
  }
  return headings;
}

const FALLBACK_HEADINGS = ['ELI5', 'Evidence'];

// Decide which headings the body must carry. A repository template wins;
// without one, the lean-pr fallback pair (ELI5, Evidence) is the minimum.
function resolveHeadings(args) {
  let templatePath = args.template ?? null;
  if (!templatePath) {
    for (const candidate of ['.github/pull_request_template.md', '.github/PULL_REQUEST_TEMPLATE/default.md']) {
      if (existsSync(candidate)) {
        templatePath = candidate;
        break;
      }
    }
  }
  if (templatePath) {
    return { expected: extractHeadings(readFileSync(templatePath, 'utf8')), source: `template ${templatePath}` };
  }
  return { expected: FALLBACK_HEADINGS, source: 'lean-pr fallback (no repository template found)' };
}

function checkHeadings(body, resolved) {
  const errors = [];
  const actual = extractHeadings(body);
  let cursor = 0;
  for (const want of resolved.expected) {
    const foundAt = actual.indexOf(want, cursor);
    if (foundAt === -1) {
      if (actual.includes(want)) {
        errors.push(`heading ${JSON.stringify('## ' + want)} is out of order (expected order: ${resolved.expected.map((h) => '## ' + h).join(', ')})`);
      } else {
        errors.push(`heading ${JSON.stringify('## ' + want)} is missing from the PR body (required by ${resolved.source})`);
      }
      continue;
    }
    cursor = foundAt + 1;
  }
  const extras = actual.filter((h) => !resolved.expected.includes(h));
  return { errors, extras };
}

function check(body, files, baseDirs = null) {
  const errors = [...checkArtifactLine(body)];
  if (body.includes('pr-tree: skip')) {
    return { errors, skipped: true };
  }
  const blocks = extractDiffBlocks(body);
  if (blocks.length === 0) {
    errors.push('no ```diff tree block found in the PR body (add the change tree, or mark the PR with <!-- pr-tree: skip --> when the template allows omitting it)');
    return { errors, skipped: false };
  }
  let rows = blocks.flatMap((block, blockIdx) => parseTree(block).map((r) => ({ ...r, blockIdx })));
  for (const row of rows) {
    if (row.error) errors.push(`line ${row.lineNo}: ${row.error}`);
  }
  rows = rows.filter((r) => !r.error);

  // The '#' comment column is aligned across each tree: every file row's
  // '#' must start at the column computed for its block (outlier rows
  // expect their own head length + 2 instead).
  const expectedByBlock = new Map();
  for (const row of rows) {
    if (!expectedByBlock.has(row.blockIdx)) {
      expectedByBlock.set(row.blockIdx, commentColumns(rows.filter((r) => r.blockIdx === row.blockIdx)));
    }
    const expected = expectedByBlock.get(row.blockIdx);
    if (expected.has(row) && row.hashPos !== expected.get(row)) {
      errors.push(`line ${row.lineNo}: ${row.path} '#' comment starts at character ${row.hashPos} but the tree's comment column is ${expected.get(row)} (align the '#' column across the tree, or run with --fix)`);
    }
  }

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
  let body = readBody(args.body);
  if (args.fix) {
    if (args.body === '-') throw new Error('--fix cannot rewrite a body read from stdin; pass a file path as --body');
    const fixed = fixBody(body);
    if (fixed !== body) {
      writeFileSync(args.body, fixed);
      console.log(`pr-tree: --fix aligned the '#' comment columns in ${args.body}`);
      body = fixed;
    }
  }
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
  let headingsNote = 'headings not checked (--no-headings)';
  if (!args['no-headings']) {
    const resolved = resolveHeadings(args);
    const headings = checkHeadings(body, resolved);
    errors.push(...headings.errors);
    for (const extra of headings.extras) {
      console.error(`pr-tree: warning: heading ${JSON.stringify('## ' + extra)} is not in ${resolved.source}`);
    }
    headingsNote = `headings ok (${resolved.source})`;
  }
  if (errors.length > 0) {
    console.error('PR body check failed:');
    for (const e of errors) console.error(`  - ${e}`);
    process.exit(1);
  }
  if (skipped) {
    console.log(`pr-tree: skipped (<!-- pr-tree: skip --> marker present); artifact decision line ok; ${headingsNote}`);
    return;
  }
  console.log(`pr-tree: ok (${files.length} files match the tree; artifact decision line ok; ${headingsNote})`);
}

main();
