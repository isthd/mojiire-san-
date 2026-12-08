// 回答欄の検出をデータセット（images/ と labels.json）で評価する。
//   npm run eval:fields
// 種類ごとの検出率（見つけた正解の割合）と、誤検出の数を表にして出し、out/predictions.json に検出結果を書き出す。
// （python3 datasets/answer-fields/visualize.py で、正解と検出結果を重ねた画像を out/ に作れる）
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import jpeg from 'jpeg-js';
import { describe, expect, it } from 'vitest';
import { detectAnswerFields, rgbaToGray, type AnswerField, type GrayImage } from '../../src/lib/answerFields';
import { createNet, detectWithNet } from '../../src/lib/fieldNet/detect';
import { mergeWrapped } from '../../src/lib/fieldNet/merge';
import { DATA, LAYERS } from '../../src/lib/fieldNet/weights';

// FIELDS_DATASET で別のデータセット（generate.py --seed 2 --out <dir> で作った確認用など）を評価できる
const HERE = process.env.FIELDS_DATASET ?? dirname(fileURLToPath(import.meta.url));
/** アプリ（src/canvas/autoFields.ts）と同じく、長辺をこの大きさまで縮めて検出する */
const DETECT_SIDE = 1600;

interface Label {
  rect: [number, number, number, number];
  vertical: boolean;
  kind: string;
  optional?: boolean;
}
interface Sample {
  file: string;
  layout: string;
  strip: boolean;
  fields: Label[];
}

function load(file: string) {
  const raw = jpeg.decode(readFileSync(join(HERE, 'images', file)), { useTArray: true });
  const k = Math.min(1, DETECT_SIDE / Math.max(raw.width, raw.height));
  if (k < 1) throw new Error(`${file}: 長辺 ${DETECT_SIDE}px 以下の画像にしてください`);
  return rgbaToGray(new Uint8ClampedArray(raw.data.buffer), raw.width, raw.height);
}

function inter(a: Label['rect'], b: AnswerField): number {
  const w = Math.min(a[0] + a[2], b.x + b.width) - Math.max(a[0], b.x);
  const h = Math.min(a[1] + a[3], b.y + b.height) - Math.max(a[1], b.y);
  return w > 0 && h > 0 ? w * h : 0;
}

/** 正解の欄の半分以上を覆い、検出した欄の 4 割以上が正解の欄にあり、向き（縦書き・横書き）も同じなら一致 */
function matches(g: Label, p: AnswerField): boolean {
  if (g.vertical !== p.vertical) return false;
  const i = inter(g.rect, p);
  return i >= g.rect[2] * g.rect[3] * 0.5 && i >= p.width * p.height * 0.4;
}

interface Result {
  file: string;
  found: Label[];
  missed: Label[];
  falsePositives: AnswerField[];
  predictions: AnswerField[];
}

/** FIELDS_DETECTOR=rule で従来の方法だけを評価する。既定はアプリと同じ（解答欄検出 AI ＋ 従来の方法の続きつきの欄） */
function detect(img: GrayImage): AnswerField[] {
  const rule = detectAnswerFields(img);
  if (process.env.FIELDS_DETECTOR === 'rule') return rule;
  return mergeWrapped(detectWithNet(createNet(LAYERS, DATA), img), rule);
}

function evaluate(s: Sample): Result {
  const predictions = detect(load(s.file));
  const used = new Set<AnswerField>();
  const found: Label[] = [];
  const missed: Label[] = [];
  for (const g of s.fields) {
    const p = predictions.find((q) => !used.has(q) && matches(g, q));
    if (p) used.add(p);
    if (g.optional) continue;
    (p ? found : missed).push(g);
  }
  // 任意の欄（端で切れたものなど）に重なる検出は誤検出に数えない
  const falsePositives = predictions.filter(
    (p) => !used.has(p) && !s.fields.some((g) => g.optional && inter(g.rect, p) > 0),
  );
  return { file: s.file, found, missed, falsePositives, predictions };
}

const samples: Sample[] = JSON.parse(readFileSync(join(HERE, 'labels.json'), 'utf8')).samples;
const results = samples.map(evaluate);

function report() {
  const key = (g: Label) => `${g.kind}${g.vertical ? '（縦）' : ''}`;
  const rows = new Map<string, { n: number; hit: number }>();
  for (const r of results) {
    for (const [list, hit] of [
      [r.found, 1],
      [r.missed, 0],
    ] as const) {
      for (const g of list) {
        const row = rows.get(key(g)) ?? { n: 0, hit: 0 };
        row.n++;
        row.hit += hit;
        rows.set(key(g), row);
      }
    }
  }
  const total = [...rows.values()].reduce((a, b) => ({ n: a.n + b.n, hit: a.hit + b.hit }), { n: 0, hit: 0 });
  const fp = results.reduce((a, r) => a + r.falsePositives.length, 0);
  const pred = results.reduce((a, r) => a + r.predictions.length, 0);
  const lines = ['種類              検出率'];
  for (const [k, v] of [...rows].sort()) lines.push(`${k.padEnd(14, '　')} ${v.hit}/${v.n}  ${((v.hit / v.n) * 100).toFixed(1)}%`);
  lines.push(`合計             ${total.hit}/${total.n}  ${((total.hit / total.n) * 100).toFixed(1)}%`);
  lines.push(`誤検出           ${fp}（検出 ${pred} のうち）  適合率 ${(((pred - fp) / Math.max(1, pred)) * 100).toFixed(1)}%`);
  const worst = results
    .filter((r) => r.missed.length || r.falsePositives.length)
    .sort((a, b) => b.missed.length + b.falsePositives.length - (a.missed.length + a.falsePositives.length))
    .slice(0, 8)
    .map((r) => `  ${r.file}: 見のがし ${r.missed.length}・誤検出 ${r.falsePositives.length}`);
  if (worst.length) lines.push('うまくいかなかった画像', ...worst);
  console.log(lines.join('\n'));
  mkdirSync(join(HERE, 'out'), { recursive: true });
  writeFileSync(
    join(HERE, 'out', 'predictions.json'),
    JSON.stringify(Object.fromEntries(results.map((r) => [r.file, r.predictions])), null, 1),
  );
  return { recall: total.hit / total.n, precision: (pred - fp) / Math.max(1, pred), rows };
}

describe('回答欄の検出（データセット）', () => {
  const { recall, precision, rows } = report();

  it('実際の写真：縦書きの「①　」の欄を見つける', () => {
    const r = results.find((x) => x.file === 'real-001.jpg')!;
    expect(r.missed).toEqual([]);
    expect(r.falsePositives).toEqual([]);
  });

  it('縦書きのかぎかっこの欄（「①　　」）を見つける', () => {
    const v = rows.get('kagi（縦）')!;
    expect(v.hit / v.n).toBeGreaterThanOrEqual(0.93);
  });

  it('横書きのかぎかっこの欄を見つける', () => {
    const v = rows.get('kagi')!;
    expect(v.hit / v.n).toBeGreaterThanOrEqual(0.85);
  });

  it('全体の検出率と適合率が下がっていない', () => {
    if (process.env.FIELDS_DETECTOR === 'rule') {
      // 従来の方法だけ。2026-11-30 時点：検出率 89.9%、適合率 99.3%
      expect(recall).toBeGreaterThanOrEqual(0.88);
      expect(precision).toBeGreaterThanOrEqual(0.98);
      return;
    }
    // アプリと同じ方法（AI ＋ 従来の方法の確かな欄）。2026-12-08 時点：検出率 97.5%、適合率 97.9%
    expect(recall).toBeGreaterThanOrEqual(0.96);
    expect(precision).toBeGreaterThanOrEqual(0.97);
  });
});
