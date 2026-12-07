# -*- coding: utf-8 -*-
"""合成データを作って保存する。
使い方: python make_dataset.py 出力フォルダ 開始番号 終了番号 [並列数]
画像は {番号}.jpg（グレースケール・長辺1024）、正解は labels.jsonl（1行1枚）"""
import json
import os
import random
import sys
from multiprocessing import Pool

import numpy as np
from PIL import Image

from augment import augment
from synth import make_page


def one(i):
    out = sys.argv[1]
    # 部品の組み合わせによっては描けないことがあるので、そのときは別の乱数で作り直す
    for k in range(20):
        try:
            p = make_page(i + k * 10_000_000)
            break
        except Exception:
            continue
    random.seed(i * 7919 + 1)
    np.random.seed((i * 104729 + 7) % (2**32))
    a, fields, mode = augment(p.img, p.fields)
    Image.fromarray(a).save(os.path.join(out, f'{i}.jpg'), quality=93)
    return {'id': i, 'w': a.shape[1], 'h': a.shape[0], 'mode': mode, 'vertical': p.vertical, 'fields': fields}


if __name__ == '__main__':
    out, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    procs = int(sys.argv[4]) if len(sys.argv) > 4 else 12
    os.makedirs(out, exist_ok=True)
    with Pool(procs) as pool, open(os.path.join(out, f'labels_{a}_{b}.jsonl'), 'w', encoding='utf-8') as fp:
        for n, r in enumerate(pool.imap(one, range(a, b), chunksize=8)):
            fp.write(json.dumps(r) + '\n')
            if n % 500 == 0:
                print(n, flush=True)
