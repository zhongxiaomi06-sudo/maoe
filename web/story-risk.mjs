import ts from 'typescript';

const SCOPES = [
  'src/pages/index/index.tsx', 'src/pages/index/book.tsx',
  'src/pages/index/chapter.tsx', 'opencard/src/pages/index/index.tsx',
  'server/src/pantry/pantry.controller.ts', 'server/src/pantry/pantry.service.ts'
];
const RULES = [
  ['P1', 'READER_NAME_INPUT', /<Input\b[^>]*\bonInput\s*=.*\bonName\b/],
  ['P1', 'REVIEWED_NAME_READ', /getStorageSync\s*\(\s*REVIEWED_READER_STORAGE_KEY/],
  ['P0', 'REVIEW_NAME_REQUEST', /['"`]\/api\/pantry\/review-name['"`]/],
  ['P0', 'REVIEW_NAME_CONTROLLER', /@Post\s*\(\s*['"]review-name['"]\s*\)/],
  ['P1', 'ENDING_READER_NAME', /approvedReaderName\s*\?.*\.replace\s*\(/],
  ['P0', 'IN_MEMORY_PROGRESS', /new\s+Map\s*<\s*string\s*,\s*PantryProgress\s*>/],
  ['P0', 'SHARED_PREVIEW_GUEST', /['"]preview-guest['"]/],
  ['P1', 'KEEPSAKE_ID_SUCCESS', /(?:keepsake|纪念卡).*(?:\bid\b|成功|success)|(?:\bid\b|成功|success).*(?:keepsake|纪念卡)/i],
  ['P1', 'COMPLETED_STORY_RESET', /currentChapter\s*>=\s*4\s*\?\s*0/],
  ['P2', 'HARDCODED_CHAPTER_COUNT', /(?:currentChapter:\s*nextChapter\s*<\s*0\s*\?\s*4|completedChapters\s*:\s*\[\s*false\s*,\s*false\s*,\s*false\s*,\s*false\s*\]|completedChapters\s*\|\|\s*\[\s*false\s*,\s*false\s*,\s*false\s*,\s*false\s*\]|\/\s*4\s*章|\}\s*\/\s*4\s*章)/],
  ['P2', 'HARDCODED_STORY_COUNT', /(?:stories|storyCount|doneStories)\D{0,30}(?:===|>=|\/)\s*4\b/]
];
export function riskFindings(files) {
  const out = [], seen = new Set();
  for (const [source, text] of Object.entries(files || {})) {
    if (!SCOPES.some(p => source.endsWith(p)) || typeof text !== 'string') continue;
    ts.createSourceFile(source, text, ts.ScriptTarget.Latest, true,
      source.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
    const clean = text.replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, ' '))
      .replace(/\/\/[^\n]*/g, '');
    clean.split('\n').forEach((line, i) => {
      for (const [priority, code, re] of RULES) if (re.test(line)) {
        const key = `${priority}|${code}|${source}|${i + 1}`;
        if (!seen.has(key)) { seen.add(key); out.push({ priority, code, source, line: i + 1 }); }
      }
    });
  }
  return out;
}
