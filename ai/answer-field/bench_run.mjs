// 書き出した画像で、従来の方法・AI（TypeScript 版）・アプリ（AI ＋ 従来の方法の確かな欄）の検出結果を出す
// 使い方: node --import ./ai/answer-field/ts-hooks.mjs ai/answer-field/bench_run.mjs フォルダ
import { readFileSync, writeFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
const dir = process.argv[2];
const { detectAnswerFields } = await import('../../src/lib/answerFields.ts');
const { createNet, detectWithNet } = await import('../../src/lib/fieldNet/detect.ts');
const { mergeWrapped } = await import('../../src/lib/fieldNet/merge.ts');
const { LAYERS, DATA } = await import('../../src/lib/fieldNet/weights.ts');
const net = createNet(LAYERS, DATA);
const index = JSON.parse(readFileSync(dir + '/index.json', 'utf8'));
const out = [];
let tRule = 0;
let tAi = 0;
for (const r of index) {
  const img = { width: r.w, height: r.h, data: new Uint8Array(readFileSync(`${dir}/${r.id}.bin`)) };
  let t = performance.now();
  const rule = detectAnswerFields(img);
  tRule += performance.now() - t;
  t = performance.now();
  const ai = detectWithNet(net, img);
  tAi += performance.now() - t;
  const conv = (fs) => fs.map((f) => [f.x, f.y, f.x + f.width, f.y + f.height, ['box', 'underline', 'bracket'].indexOf(f.kind), f.vertical ? 1 : 0]);
  out.push({ id: r.id, rule: conv(rule), ai: conv(ai), app: conv(mergeWrapped(ai, rule)) });
}
writeFileSync(dir + '/pred.json', JSON.stringify(out));
console.log('images', index.length, 'rule ms/img', Math.round(tRule / index.length), 'ai ms/img', Math.round(tAi / index.length));
