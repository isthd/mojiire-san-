// 解答欄検出ネットワーク（FieldNet）の推論。外部のライブラリを使わずに畳み込みを計算する。
// 構成は ai/answer-field/model.py と同じ（BatchNorm は書き出し時に畳み込みへまとめてある）。

/** 画像のような 3 次元の値。data は画素ごとにチャンネルが並ぶ順（(y * w + x) * c + ch） */
export interface Tensor {
  c: number;
  h: number;
  w: number;
  data: Float32Array;
}

/** 畳み込みの層。w は計算しやすい順に並べ替えてある：
 *  通常 [出力][ky][kx][入力]・深さ方向 [ky][kx][チャンネル]・1x1 [出力][入力] */
export interface ConvLayer {
  name: string;
  cin: number;
  cout: number;
  k: number;
  s: number;
  d: number;
  g: number;
  w: Float32Array;
  b: Float32Array;
}

export interface LayerMeta {
  readonly name: string;
  readonly cin: number;
  readonly cout: number;
  readonly k: number;
  readonly s: number;
  readonly d: number;
  readonly g: number;
  readonly off: number;
  readonly nw: number;
  readonly nb: number;
}

/** 16 ビット浮動小数 → 32 ビット */
function halfToFloat(h: number): number {
  const s = h & 0x8000 ? -1 : 1;
  const e = (h >> 10) & 0x1f;
  const f = h & 0x3ff;
  if (e === 0) return s * f * 2 ** -24;
  if (e === 31) return f ? NaN : s * Infinity;
  return s * (1 + f / 1024) * 2 ** (e - 15);
}

function decodeBase64(b64: string): Uint8Array {
  if (typeof atob === 'function') {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  // Node（テスト）用
  const B = (globalThis as unknown as { Buffer: { from(s: string, e: string): Uint8Array } }).Buffer;
  return new Uint8Array(B.from(b64, 'base64'));
}

export function loadLayers(meta: readonly LayerMeta[], data: string): Map<string, ConvLayer> {
  const bytes = decodeBase64(data);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const f = (i: number) => halfToFloat(view.getUint16(i * 2, true));
  const map = new Map<string, ConvLayer>();
  for (const m of meta) {
    const w = new Float32Array(m.nw);
    const b = new Float32Array(m.nb);
    // PyTorch の並び [出力][入力/groups][ky][kx] を、計算しやすい並びに直す
    const k2 = m.k * m.k;
    const cinPer = m.cin / m.g;
    for (let co = 0; co < m.cout; co++) {
      for (let ci = 0; ci < cinPer; ci++) {
        for (let q = 0; q < k2; q++) {
          const v = f(m.off + (co * cinPer + ci) * k2 + q);
          if (m.g > 1) w[q * m.cout + co] = v;
          else w[(co * k2 + q) * cinPer + ci] = v;
        }
      }
    }
    for (let i = 0; i < m.nb; i++) b[i] = f(m.off + m.nw + i);
    map.set(m.name, { name: m.name, cin: m.cin, cout: m.cout, k: m.k, s: m.s, d: m.d, g: m.g, w, b });
  }
  return map;
}

/** 畳み込み（ゼロ埋め・パディング d*(k/2)）。groups は 1 か、深さ方向（cin=cout=groups）のみ */
export function conv(x: Tensor, L: ConvLayer, relu: boolean): Tensor {
  const { k, s, d, cin, cout } = L;
  const pad = d * (k >> 1);
  const oh = Math.floor((x.h + 2 * pad - d * (k - 1) - 1) / s) + 1;
  const ow = Math.floor((x.w + 2 * pad - d * (k - 1) - 1) / s) + 1;
  const out = new Float32Array(cout * oh * ow);
  const src = x.data;
  const W = L.w;
  const B = L.b;
  if (k === 1 && L.g === 1 && s === 1) {
    // 1x1：画素ごとに（出力チャンネル）×（入力チャンネル）の積和
    const n = oh * ow;
    for (let p = 0; p < n; p++) {
      const ib = p * cin;
      const ob = p * cout;
      for (let co = 0; co < cout; co++) {
        const wb = co * cin;
        let acc = B[co];
        let ci = 0;
        for (; ci + 3 < cin; ci += 4) {
          acc += W[wb + ci] * src[ib + ci] + W[wb + ci + 1] * src[ib + ci + 1] + W[wb + ci + 2] * src[ib + ci + 2] + W[wb + ci + 3] * src[ib + ci + 3];
        }
        for (; ci < cin; ci++) acc += W[wb + ci] * src[ib + ci];
        out[ob + co] = relu && acc < 0 ? 0 : acc;
      }
    }
    return { c: cout, h: oh, w: ow, data: out };
  }
  if (L.g > 1) {
    if (!(L.g === cin && L.g === cout)) throw new Error('unsupported groups');
    // 深さ方向：チャンネルごとに k×k の積和
    const C = cin;
    for (let oy = 0; oy < oh; oy++) {
      for (let ox = 0; ox < ow; ox++) {
        const ob = (oy * ow + ox) * C;
        for (let c = 0; c < C; c++) out[ob + c] = B[c];
        for (let ky = 0; ky < k; ky++) {
          const iy = oy * s + ky * d - pad;
          if (iy < 0 || iy >= x.h) continue;
          for (let kx = 0; kx < k; kx++) {
            const ix = ox * s + kx * d - pad;
            if (ix < 0 || ix >= x.w) continue;
            const ib = (iy * x.w + ix) * C;
            const wb = (ky * k + kx) * C;
            for (let c = 0; c < C; c++) out[ob + c] += W[wb + c] * src[ib + c];
          }
        }
        if (relu) for (let c = 0; c < C; c++) if (out[ob + c] < 0) out[ob + c] = 0;
      }
    }
    return { c: cout, h: oh, w: ow, data: out };
  }
  if (L.g !== 1) throw new Error('unsupported groups');
  // 通常の畳み込み：出力の画素ごとに、入力の k×k×cin の範囲を並べてから各出力チャンネルと積和
  const K = k * k * cin;
  const patch = new Float32Array(K);
  for (let oy = 0; oy < oh; oy++) {
    for (let ox = 0; ox < ow; ox++) {
      let q = 0;
      for (let ky = 0; ky < k; ky++) {
        const iy = oy * s + ky * d - pad;
        for (let kx = 0; kx < k; kx++) {
          const ix = ox * s + kx * d - pad;
          if (iy < 0 || iy >= x.h || ix < 0 || ix >= x.w) {
            for (let c = 0; c < cin; c++) patch[q++] = 0;
          } else {
            const ib = (iy * x.w + ix) * cin;
            for (let c = 0; c < cin; c++) patch[q++] = src[ib + c];
          }
        }
      }
      const ob = (oy * ow + ox) * cout;
      for (let co = 0; co < cout; co++) {
        const wb = co * K;
        let acc = B[co];
        let j = 0;
        for (; j + 3 < K; j += 4) acc += W[wb + j] * patch[j] + W[wb + j + 1] * patch[j + 1] + W[wb + j + 2] * patch[j + 2] + W[wb + j + 3] * patch[j + 3];
        for (; j < K; j++) acc += W[wb + j] * patch[j];
        out[ob + co] = relu && acc < 0 ? 0 : acc;
      }
    }
  }
  return { c: cout, h: oh, w: ow, data: out };
}

function addInPlace(a: Tensor, b: Tensor): Tensor {
  for (let i = 0; i < a.data.length; i++) a.data[i] += b.data[i];
  return a;
}

function reluInPlace(a: Tensor): Tensor {
  const d = a.data;
  for (let i = 0; i < d.length; i++) if (d[i] < 0) d[i] = 0;
  return a;
}

/** 最近傍で縦横2倍 */
function up2(x: Tensor): Tensor {
  const h = x.h * 2;
  const w = x.w * 2;
  const C = x.c;
  const out = new Float32Array(C * h * w);
  for (let y = 0; y < h; y++) {
    for (let xx = 0; xx < w; xx++) {
      const sb = ((y >> 1) * x.w + (xx >> 1)) * C;
      const db = (y * w + xx) * C;
      for (let c = 0; c < C; c++) out[db + c] = x.data[sb + c];
    }
  }
  return { c: C, h, w, data: out };
}

/** 画素ごと → チャンネルごと（(ch * h + y) * w + x）の並びにする */
export function toPlanar(x: Tensor): Tensor {
  const n = x.h * x.w;
  const out = new Float32Array(x.data.length);
  for (let p = 0; p < n; p++) for (let c = 0; c < x.c; c++) out[c * n + p] = x.data[p * x.c + c];
  return { ...x, data: out };
}

export class FieldNet {
  private layers: Map<string, ConvLayer>;

  constructor(layers: Map<string, ConvLayer>) {
    this.layers = layers;
  }

  private L(name: string): ConvLayer {
    const l = this.layers.get(name);
    if (!l) throw new Error('missing layer ' + name);
    return l;
  }

  /** 深さ方向 3x3 ＋ 1x1。形が同じなら残差をつなぐ */
  private sep(x: Tensor, name: string): Tensor {
    const dw = this.L(name + '.dw');
    const pw = this.L(name + '.pw');
    const y = conv(conv(x, dw, true), pw, false);
    if (dw.s === 1 && dw.cin === pw.cout) addInPlace(y, x);
    return reluInPlace(y);
  }

  private stage(x: Tensor, name: string, n: number): Tensor {
    for (let i = 0; i < n; i++) x = this.sep(x, `${name}.${i}`);
    return x;
  }

  /** 入力は正規化済みの 1 チャンネル画像（縦横は 32 の倍数）。出力はチャンネルごとの並び（toPlanar 済み） */
  forward(x: Tensor): Tensor {
    x = conv(x, this.L('stem.0'), true);
    x = this.sep(x, 'stem.1');
    const f4 = this.stage(x, 's4', 2);
    const f8 = this.stage(f4, 's8', 3);
    const f16 = this.stage(f8, 's16', 4);
    const f32 = this.stage(f16, 's32', 4);
    let p = conv(f32, this.L('l32'), true);
    p = this.sep(addInPlace(conv(f16, this.L('l16'), true), up2(p)), 'm16');
    p = this.sep(addInPlace(conv(f8, this.L('l8'), true), up2(p)), 'm8');
    p = this.sep(addInPlace(conv(f4, this.L('l4'), true), up2(p)), 'm4');
    return toPlanar(conv(p, this.L('head'), false));
  }
}
