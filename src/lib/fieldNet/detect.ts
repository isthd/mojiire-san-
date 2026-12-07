// 解答欄検出 AI：画像 → 回答欄。純粋関数（DOM を使わない）なので Web Worker でもテストでも動く。
import type { AnswerField, GrayImage } from '../answerFields';
import { FieldNet, loadLayers, type LayerMeta, type Tensor } from './net';

/** 学習と同じく、長辺をこの大きさにして調べる */
export const NET_SIDE = 768;
const STRIDE = 4;

/** 学習時（Pillow の BILINEAR）と同じ、縮小時に範囲を広げる双線形の縮小（横・縦の順に分けて計算） */
export function resizeGray(src: GrayImage, nw: number, nh: number): Float32Array {
  const pass = (data: Float32Array, w: number, h: number, outLen: number, inLen: number, horizontal: boolean) => {
    const scale = inLen / outLen;
    const support = Math.max(scale, 1);
    const ow = horizontal ? outLen : w;
    const oh = horizontal ? h : outLen;
    const out = new Float32Array(ow * oh);
    for (let i = 0; i < outLen; i++) {
      const center = (i + 0.5) * scale;
      const j0 = Math.max(0, Math.floor(center - support));
      const j1 = Math.min(inLen - 1, Math.ceil(center + support));
      const ws: number[] = [];
      let sum = 0;
      for (let j = j0; j <= j1; j++) {
        const t = Math.max(0, 1 - Math.abs((j + 0.5 - center) / support));
        ws.push(t);
        sum += t;
      }
      if (sum === 0) {
        ws.fill(0);
        ws[Math.min(ws.length - 1, Math.max(0, Math.round(center - 0.5) - j0))] = 1;
        sum = 1;
      }
      if (horizontal) {
        for (let y = 0; y < h; y++) {
          let acc = 0;
          for (let j = j0; j <= j1; j++) acc += ws[j - j0] * data[y * w + j];
          out[y * ow + i] = acc / sum;
        }
      } else {
        for (let x = 0; x < w; x++) {
          let acc = 0;
          for (let j = j0; j <= j1; j++) acc += ws[j - j0] * data[j * w + x];
          out[i * ow + x] = acc / sum;
        }
      }
    }
    return out;
  };
  const f = Float32Array.from(src.data);
  const a = pass(f, src.width, src.height, nw, src.width, true);
  return pass(a, nw, src.height, nh, src.height, false);
}

export interface NetBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  score: number;
  kind: number;
  vertical: boolean;
}

function iou(a: NetBox, b: NetBox): number {
  const iw = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0);
  const ih = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0);
  if (iw <= 0 || ih <= 0) return 0;
  const i = iw * ih;
  return i / ((a.x1 - a.x0) * (a.y1 - a.y0) + (b.x1 - b.x0) * (b.y1 - b.y0) - i);
}

/** ネットワークの出力（9 チャンネル）から欄を取り出す。重なる候補は確からしさで重みをつけて平均する */
export function decodeOutput(out: Tensor, thr = 0.45, nms = 0.3): NetBox[] {
  const { h, w, data } = out;
  const P = h * w;
  const cand: { s: number; b: NetBox; k: number[]; v: number }[] = [];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const s = 1 / (1 + Math.exp(-data[i]));
      if (s <= thr) continue;
      const cx = (x + 0.5) * STRIDE;
      const cy = (y + 0.5) * STRIDE;
      const d = (c: number) => STRIDE * Math.exp(Math.min(6, Math.max(-4, data[c * P + i])));
      cand.push({
        s,
        b: { x0: cx - d(5), y0: cy - d(6), x1: cx + d(7), y1: cy + d(8), score: s, kind: 0, vertical: false },
        k: [data[P + i], data[2 * P + i], data[3 * P + i]],
        v: data[4 * P + i],
      });
    }
  }
  cand.sort((a, b) => b.s - a.s);
  const used = new Uint8Array(cand.length);
  const res: NetBox[] = [];
  for (let i = 0; i < cand.length; i++) {
    if (used[i]) continue;
    const head = cand[i];
    let x0 = 0;
    let y0 = 0;
    let x1 = 0;
    let y1 = 0;
    const ks = [0, 0, 0];
    let vs = 0;
    let wsum = 0;
    for (let j = i; j < cand.length; j++) {
      if (used[j] || iou(head.b, cand[j].b) <= nms) continue;
      used[j] = 1;
      const c = cand[j];
      x0 += c.s * c.b.x0;
      y0 += c.s * c.b.y0;
      x1 += c.s * c.b.x1;
      y1 += c.s * c.b.y1;
      for (let k = 0; k < 3; k++) ks[k] += c.s * c.k[k];
      vs += c.s * c.v;
      wsum += c.s;
    }
    const kind = ks.indexOf(Math.max(...ks));
    res.push({ x0: x0 / wsum, y0: y0 / wsum, x1: x1 / wsum, y1: y1 / wsum, score: head.s, kind, vertical: vs / wsum > 0 });
  }
  return res;
}

let cached: FieldNet | null = null;

export function createNet(meta: readonly LayerMeta[], data: string): FieldNet {
  if (!cached) cached = new FieldNet(loadLayers(meta, data));
  return cached;
}

/** 画像をネットワークの入力（長辺 NET_SIDE・32 の倍数に端の画素を伸ばして埋める・正規化）にする */
export function prepareInput(img: GrayImage): { input: Tensor; scale: number } {
  const scale = NET_SIDE / Math.max(img.width, img.height);
  const nw = Math.max(1, Math.round(img.width * scale));
  const nh = Math.max(1, Math.round(img.height * scale));
  const small = resizeGray(img, nw, nh);
  const W = Math.ceil(nw / 32) * 32;
  const H = Math.ceil(nh / 32) * 32;
  const data = new Float32Array(W * H);
  for (let y = 0; y < H; y++) {
    const sy = Math.min(y, nh - 1);
    for (let x = 0; x < W; x++) data[y * W + x] = (small[sy * nw + Math.min(x, nw - 1)] - 200) / 64;
  }
  return { input: { c: 1, h: H, w: W, data }, scale };
}

const KINDS: AnswerField['kind'][] = ['box', 'underline', 'bracket'];

/** 回答欄を AI で検出する（座標は渡した画像のもの） */
export function detectWithNet(net: FieldNet, img: GrayImage, thr = 0.45): AnswerField[] {
  const { input, scale } = prepareInput(img);
  const out = net.forward(input);
  const fields: AnswerField[] = [];
  for (const b of decodeOutput(out, thr)) {
    const x0 = Math.max(0, b.x0 / scale);
    const y0 = Math.max(0, b.y0 / scale);
    const x1 = Math.min(img.width, b.x1 / scale);
    const y1 = Math.min(img.height, b.y1 / scale);
    if (x1 - x0 < 3 || y1 - y0 < 3) continue;
    fields.push({ x: x0, y: y0, width: x1 - x0, height: y1 - y0, kind: KINDS[b.kind] ?? 'box', vertical: b.vertical });
  }
  const rowTol = Math.max(img.width, img.height) * 0.01;
  return fields.sort((a, b) => (Math.abs(a.y - b.y) > rowTol ? a.y - b.y : a.x - b.x));
}
