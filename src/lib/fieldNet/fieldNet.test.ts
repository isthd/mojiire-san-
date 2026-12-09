import { describe, expect, it } from 'vitest';
import type { AnswerField } from '../answerFields';
import { decodeOutput, resizeGray } from './detect';
import { mergeWrapped } from './merge';
import { conv, type ConvLayer, type Tensor } from './net';

/** 乱数（再現できるように） */
function rng(seed: number) {
  return () => {
    seed = (seed * 1103515245 + 12345) & 0x7fffffff;
    return seed / 0x7fffffff - 0.5;
  };
}

/** PyTorch と同じ並び（チャンネルごと・重みは [出力][入力/groups][ky][kx]）で素直に計算する */
function reference(x: Float32Array, c: number, h: number, w: number, L: Omit<ConvLayer, 'w'> & { wt: Float32Array }) {
  const pad = L.d * (L.k >> 1);
  const oh = Math.floor((h + 2 * pad - L.d * (L.k - 1) - 1) / L.s) + 1;
  const ow = Math.floor((w + 2 * pad - L.d * (L.k - 1) - 1) / L.s) + 1;
  const per = c / L.g;
  const outPer = L.cout / L.g;
  const out = new Float32Array(L.cout * oh * ow);
  for (let co = 0; co < L.cout; co++) {
    const g = Math.floor(co / outPer);
    for (let oy = 0; oy < oh; oy++) {
      for (let ox = 0; ox < ow; ox++) {
        let acc = L.b[co];
        for (let j = 0; j < per; j++) {
          const ci = g * per + j;
          for (let ky = 0; ky < L.k; ky++) {
            for (let kx = 0; kx < L.k; kx++) {
              const iy = oy * L.s + ky * L.d - pad;
              const ix = ox * L.s + kx * L.d - pad;
              if (iy < 0 || iy >= h || ix < 0 || ix >= w) continue;
              acc += L.wt[((co * per + j) * L.k + ky) * L.k + kx] * x[(ci * h + iy) * w + ix];
            }
          }
        }
        out[(co * oh + oy) * ow + ox] = acc;
      }
    }
  }
  return { out, oh, ow };
}

/** 重みを net.ts の並びに直す（loadLayers と同じ） */
function reorder(wt: Float32Array, cin: number, cout: number, k: number, g: number): Float32Array {
  const w = new Float32Array(wt.length);
  const k2 = k * k;
  const per = cin / g;
  for (let co = 0; co < cout; co++)
    for (let ci = 0; ci < per; ci++)
      for (let q = 0; q < k2; q++) {
        const v = wt[(co * per + ci) * k2 + q];
        if (g > 1) w[q * cout + co] = v;
        else w[(co * k2 + q) * per + ci] = v;
      }
  return w;
}

describe('FieldNet の畳み込み', () => {
  const cases = [
    { name: '通常 3x3・stride 2', cin: 3, cout: 5, k: 3, s: 2, d: 1, g: 1 },
    { name: '深さ方向 3x3・dilation 2', cin: 4, cout: 4, k: 3, s: 1, d: 2, g: 4 },
    { name: '深さ方向 3x3・stride 2', cin: 4, cout: 4, k: 3, s: 2, d: 1, g: 4 },
    { name: '1x1', cin: 6, cout: 3, k: 1, s: 1, d: 1, g: 1 },
  ];
  for (const cfg of cases) {
    it(`${cfg.name} が素直な計算と一致する`, () => {
      const r = rng(cfg.cin * 31 + cfg.k);
      const h = 10;
      const w = 14;
      const planar = Float32Array.from({ length: cfg.cin * h * w }, r);
      const wt = Float32Array.from({ length: (cfg.cout * cfg.cin * cfg.k * cfg.k) / cfg.g }, r);
      const b = Float32Array.from({ length: cfg.cout }, r);
      const ref = reference(planar, cfg.cin, h, w, { ...cfg, name: 'x', wt, b });
      // net.ts は画素ごとにチャンネルが並ぶ順
      const hwc = new Float32Array(planar.length);
      for (let c = 0; c < cfg.cin; c++) for (let p = 0; p < h * w; p++) hwc[p * cfg.cin + c] = planar[c * h * w + p];
      const x: Tensor = { c: cfg.cin, h, w, data: hwc };
      const y = conv(x, { ...cfg, name: 'x', w: reorder(wt, cfg.cin, cfg.cout, cfg.k, cfg.g), b }, false);
      expect([y.h, y.w]).toEqual([ref.oh, ref.ow]);
      for (let c = 0; c < cfg.cout; c++)
        for (let p = 0; p < y.h * y.w; p++) expect(y.data[p * cfg.cout + c]).toBeCloseTo(ref.out[c * y.h * y.w + p], 4);
    });
  }
});

describe('FieldNet の出力の読み取り', () => {
  it('中心部の点のまとまりから、1つの欄を取り出す', () => {
    const h = 20;
    const w = 30;
    const P = h * w;
    const data = new Float32Array(9 * P).fill(-8);
    // 欄 (40,20)-(80,44)。中心付近の 3 点を「欄」とする
    for (const [gx, gy] of [
      [14, 7],
      [15, 7],
      [14, 8],
    ]) {
      const i = gy * w + gx;
      const cx = (gx + 0.5) * 4;
      const cy = (gy + 0.5) * 4;
      data[i] = 4;
      data[2 * P + i] = 5; // 下線
      data[4 * P + i] = -3; // 横書き
      data[5 * P + i] = Math.log((cx - 40) / 4);
      data[6 * P + i] = Math.log((cy - 20) / 4);
      data[7 * P + i] = Math.log((80 - cx) / 4);
      data[8 * P + i] = Math.log((44 - cy) / 4);
    }
    const res = decodeOutput({ c: 9, h, w, data });
    expect(res).toHaveLength(1);
    const b = res[0];
    expect(b.kind).toBe(1);
    expect(b.vertical).toBe(false);
    expect(b.x0).toBeCloseTo(40, 3);
    expect(b.y0).toBeCloseTo(20, 3);
    expect(b.x1).toBeCloseTo(80, 3);
    expect(b.y1).toBeCloseTo(44, 3);
  });

  it('縮小は学習時（Pillow の BILINEAR）と同じ結果になる', () => {
    const src = [0, 37, 74, 111, 148, 185, 222, 3, 40, 11, 48, 85, 122, 159, 196, 233, 14, 51, 22, 59, 96, 133, 170, 207, 244, 25, 62, 33, 70, 107, 144, 181, 218, 255, 36, 73, 44, 81, 118, 155, 192, 229, 10, 47, 84];
    // Image.fromarray(9x5).resize((4, 3), Image.BILINEAR) の値
    const pillow = [36, 111, 177, 66, 53, 128, 194, 83, 70, 145, 172, 71];
    const a = resizeGray({ width: 9, height: 5, data: Uint8Array.from(src) }, 4, 3);
    a.forEach((v, i) => expect(Math.abs(v - pillow[i])).toBeLessThanOrEqual(1));
  });
});

describe('改行された欄の合わせ方', () => {
  const f = (x: number, y: number, width: number, height: number, extra: Partial<AnswerField> = {}): AnswerField => ({
    x,
    y,
    width,
    height,
    kind: 'box',
    vertical: false,
    ...extra,
  });

  it('従来の方法の続きつきの欄で、重なる AI の欄を置き換える', () => {
    const ai = [f(500, 100, 200, 40), f(0, 160, 150, 40), f(0, 300, 300, 40)];
    const rule = [f(505, 102, 195, 36, { next: { x: 2, y: 162, width: 145, height: 36 } }), f(0, 600, 10, 10)];
    const res = mergeWrapped(ai, rule);
    expect(res).toHaveLength(2);
    expect(res.some((r) => r.next)).toBe(true);
    expect(res.some((r) => r.y === 300)).toBe(true);
  });

  it('従来の方法のかっこの欄は、重なる AI の欄と置き換えて加える', () => {
    const ai = [f(100, 100, 200, 30, { kind: 'underline' }), f(0, 300, 50, 50)];
    const rule = [f(110, 98, 190, 34, { kind: 'bracket' }), f(400, 400, 20, 120, { kind: 'bracket', vertical: true })];
    const res = mergeWrapped(ai, rule);
    expect(res).toHaveLength(3);
    expect(res.filter((r) => r.kind === 'bracket')).toHaveLength(2);
    expect(res.some((r) => r.y === 300)).toBe(true);
  });

  it('大きな AI の欄の中に小さなかっこの欄があるだけなら、AI の欄を消さない', () => {
    const ai = [f(100, 100, 300, 100)];
    const rule = [f(150, 140, 40, 20, { kind: 'bracket' })];
    const res = mergeWrapped(ai, rule);
    expect(res).toHaveLength(2);
    expect(res.some((r) => r.width === 300)).toBe(true);
  });

  it('AI の欄が従来の方法のかっこの欄より少し大きいだけなら置き換える', () => {
    const ai = [f(100, 100, 200, 40)];
    const rule = [f(110, 104, 170, 32, { kind: 'bracket' })];
    expect(mergeWrapped(ai, rule)).toEqual(rule);
  });

  it('続きつきの欄・かっこの欄がなければ AI の結果のまま', () => {
    const ai = [f(0, 0, 10, 10)];
    expect(mergeWrapped(ai, [f(100, 100, 50, 50)])).toBe(ai);
  });
});
