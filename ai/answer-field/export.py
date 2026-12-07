# -*- coding: utf-8 -*-
"""
学習したモデルをアプリ用に書き出す。
BatchNorm を畳み込みにまとめ、重みを16ビット浮動小数で src/lib/fieldNet/weights.ts に埋め込む。
使い方: python export.py runs/v1/best.pt
"""
import base64
import json
import os
import sys

import numpy as np
import torch
import torch.nn as nn

from model import FieldNet

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', '..', 'src', 'lib', 'fieldNet', 'weights.ts')


def fold(conv: nn.Conv2d, bn: nn.BatchNorm2d | None):
    w = conv.weight.detach().double().numpy()
    b = conv.bias.detach().double().numpy() if conv.bias is not None else np.zeros(w.shape[0])
    if bn is not None:
        g = bn.weight.detach().double().numpy() / np.sqrt(bn.running_var.detach().double().numpy() + bn.eps)
        w = w * g[:, None, None, None]
        b = (b - bn.running_mean.detach().double().numpy()) * g + bn.bias.detach().double().numpy()
    return w.astype(np.float32), b.astype(np.float32)


def collect(model: FieldNet):
    """名前 → (重み, バイアス, 畳み込みの設定)"""
    convs = {}
    for name, mod in model.named_modules():
        if isinstance(mod, nn.Sequential) and len(mod) >= 2 and isinstance(mod[0], nn.Conv2d) and isinstance(mod[1], nn.BatchNorm2d):
            convs[name] = (mod[0], mod[1])
    convs['head'] = (model.head, None)
    out = []
    for name, (conv, bn) in convs.items():
        w, b = fold(conv, bn)
        out.append(
            dict(
                name=name,
                cin=conv.in_channels,
                cout=conv.out_channels,
                k=conv.kernel_size[0],
                s=conv.stride[0],
                d=conv.dilation[0],
                g=conv.groups,
                w=w,
                b=b,
            )
        )
    return out


def main():
    ck = torch.load(sys.argv[1], map_location='cpu', weights_only=False)
    model = FieldNet()
    model.load_state_dict(ck['model'])
    model.eval()
    layers = collect(model)
    blobs = []
    meta = []
    off = 0
    for l in layers:
        arr = np.concatenate([l['w'].ravel(), l['b'].ravel()]).astype(np.float16)
        blobs.append(arr.tobytes())
        meta.append({k: l[k] for k in ('name', 'cin', 'cout', 'k', 's', 'd', 'g')} | {'off': off, 'nw': int(l['w'].size), 'nb': int(l['b'].size)})
        off += arr.size
    data = base64.b64encode(b''.join(blobs)).decode('ascii')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as fp:
        fp.write('// 自動生成（ai/answer-field/export.py）。手で書き換えないこと。\n')
        fp.write('// 解答欄検出ネットワーク（FieldNet）の重み。BatchNorm をまとめた畳み込みの重みとバイアスを 16 ビット浮動小数で並べたもの\n')
        fp.write(f'export const STEP = {ck.get("step", 0)};\n')
        fp.write('export const LAYERS = ' + json.dumps(meta, ensure_ascii=False) + ' as const;\n')
        fp.write(f"export const DATA = '{data}';\n")
    print('layers', len(meta), 'params', off, 'bytes', len(data), '->', OUT)


if __name__ == '__main__':
    main()
