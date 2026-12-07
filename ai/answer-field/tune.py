# -*- coding: utf-8 -*-
"""
しきい値（欄とみなす確からしさ）と重なりのまとめ方を変えて、F1 がいちばん良くなる値を探す。
使い方: python tune.py ckpt.pt 比較用フォルダ（bench_dump.py / make_variants.py の出力）...
"""
import json
import os
import sys

import numpy as np
import torch
from PIL import Image

from model import FieldNet, normalize
from train import SIZE, decode, iou


def run(model, folder):
    index = json.load(open(os.path.join(folder, 'index.json')))
    outs = []
    with torch.no_grad():
        for r in index:
            a = np.frombuffer(open(os.path.join(folder, f"{r['id']}.bin"), 'rb').read(), np.uint8).reshape(r['h'], r['w'])
            img = Image.fromarray(a)
            s = SIZE / max(r['w'], r['h'])
            nw, nh = round(r['w'] * s), round(r['h'] * s)
            b = np.asarray(img.resize((nw, nh), Image.BILINEAR), np.float32)
            W, H = -(-nw // 32) * 32, -(-nh // 32) * 32
            x = b[np.clip(np.arange(H), 0, nh - 1)][:, np.clip(np.arange(W), 0, nw - 1)]
            o = model(torch.from_numpy(normalize(x))[None, None])[0].numpy()
            fields = [[f[0] * s, f[1] * s, f[2] * s, f[3] * s, *f[4:]] for f in r['fields']]
            outs.append((o, fields))
    return outs


def f1(outs, thr, nms):
    tp = fp = fn = 0
    for o, fields in outs:
        pred = decode(o, thr, nms)
        gts = [f for f in fields if not f[6]]
        igs = [f for f in fields if f[6]]
        used = set()
        for p in pred:
            best, bi = 0, -1
            for gi, g in enumerate(gts):
                if gi not in used:
                    v = iou(p[:4], g[:4])
                    if v > best:
                        best, bi = v, gi
            if best >= 0.5:
                used.add(bi)
                tp += 1
            elif not any(iou(p[:4], g[:4]) > 0.3 for g in igs):
                fp += 1
        fn += len(gts) - len(used)
    pr = tp / max(1, tp + fp)
    rc = tp / max(1, tp + fn)
    return 2 * pr * rc / max(1e-9, pr + rc), pr, rc


def main():
    torch.set_num_threads(4)
    m = FieldNet()
    m.load_state_dict(torch.load(sys.argv[1], map_location='cpu', weights_only=False)['model'])
    m.eval()
    sets = {os.path.basename(f.rstrip('/')): run(m, f) for f in sys.argv[2:]}
    for nms in (0.3, 0.45, 0.6):
        for thr in (0.2, 0.3, 0.35, 0.4, 0.5, 0.6):
            res = '  '.join(f'{k}: F1 {f:.3f} (P {p:.3f} R {r:.3f})' for k, (f, p, r) in ((k, f1(v, thr, nms)) for k, v in sets.items()))
            print(f'nms {nms} thr {thr}  {res}', flush=True)


if __name__ == '__main__':
    main()
