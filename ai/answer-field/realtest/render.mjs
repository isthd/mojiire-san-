// pages.html の各ページを画像にし、正解の欄（.fld・.ful・.fb）の位置を labels.json に書く
// 使い方: node render.mjs 出力フォルダ（playwright は 使い方動画/制作スクリプト のものを使う）
import { createRequire } from 'node:module';
import { writeFileSync, mkdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(here, '../../../使い方動画/制作スクリプト/package.json'));
const { chromium } = require('playwright-core');
const out = process.argv[2];
mkdirSync(out, { recursive: true });
// パソコンに入っている Edge を使う（playwright のブラウザを入れなくても動くように）
const exe = process.env.CHROME ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const browser = await chromium.launch({ executablePath: exe });
const page = await browser.newPage({ viewport: { width: 1240, height: 1754 }, deviceScaleFactor: 1 });
await page.goto(pathToFileURL(join(here, 'pages.html')).href);
await page.waitForTimeout(500);
const n = await page.locator('.page').count();
const labels = [];
for (let i = 0; i < n; i++) {
  const el = page.locator('.page').nth(i);
  await el.screenshot({ path: join(out, `real${i + 1}.png`) });
  const fields = await el.evaluate((root) => {
    const r0 = root.getBoundingClientRect();
    const res = [];
    for (const e of root.querySelectorAll('.fld, .ful, .fb')) {
      const r = e.getBoundingClientRect();
      const cs = getComputedStyle(e);
      const bl = parseFloat(cs.borderLeftWidth), bt = parseFloat(cs.borderTopWidth);
      const br = parseFloat(cs.borderRightWidth), bb = parseFloat(cs.borderBottomWidth);
      const kind = e.classList.contains('fld') ? 0 : e.classList.contains('ful') ? 1 : 2;
      const vertical = e.classList.contains('v') || !!e.closest('.fbr.v') || (kind === 2 && !!e.closest('.vert'));
      res.push([r.left - r0.left + bl, r.top - r0.top + bt, r.right - r0.left - br, r.bottom - r0.top - bb, kind, vertical ? 1 : 0, 0]);
    }
    return res;
  });
  labels.push({ id: i + 1, file: `real${i + 1}.png`, fields });
}
writeFileSync(join(out, 'labels.json'), JSON.stringify(labels, null, 1));
console.log('pages', n, 'fields', labels.map((l) => l.fields.length).join(','));
await browser.close();
