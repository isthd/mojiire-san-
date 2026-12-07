# -*- coding: utf-8 -*-
"""手作りのプリント（render.mjs の出力）から、そのまま・スキャン風・写真風の確かめ用画像を作り、
bench_run.mjs で読める形（生のグレースケール＋index.json）で書き出す。
使い方: python realtest/make_variants.py 入力フォルダ 出力フォルダ"""
import json
import os
import random
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from augment import augment  # noqa: E402
from synth import Field  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
index = []
for r in json.load(open(os.path.join(src, 'labels.json'), encoding='utf-8')):
    page = Image.open(os.path.join(src, r['file'])).convert('L')
    fields = [Field(x0, y0, x1, y1, k, bool(v)) for x0, y0, x1, y1, k, v, ig in r['fields']]
    for j, mode in enumerate(['clean', 'scan', 'photo', 'photo']):
        random.seed(r['id'] * 100 + j)
        np.random.seed(r['id'] * 100 + j)
        a, fs, _ = augment(page, fields, 1024, mode=mode, crop=False)
        i = r['id'] * 10 + j
        open(os.path.join(out, f'{i}.bin'), 'wb').write(a.tobytes())
        Image.fromarray(a).save(os.path.join(out, f'{i}.jpg'), quality=92)
        index.append({'id': i, 'w': a.shape[1], 'h': a.shape[0], 'mode': mode, 'fields': fs})
json.dump(index, open(os.path.join(out, 'index.json'), 'w'))
print(len(index))
