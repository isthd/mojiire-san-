# -*- coding: utf-8 -*-
"""比べるための画像を、node から読めるグレースケールの生データにして書き出す。
使い方: python bench_dump.py 検証データのフォルダ 出力フォルダ 枚数"""
import json
import os
import sys

import numpy as np
from PIL import Image

from train import load_labels

src, out, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(out, exist_ok=True)
rows = load_labels(src)[:n]
index = []
for r in rows:
    img = Image.open(os.path.join(src, f"{r['id']}.jpg")).convert('L')
    open(os.path.join(out, f"{r['id']}.bin"), 'wb').write(np.asarray(img).tobytes())
    index.append({'id': r['id'], 'w': img.size[0], 'h': img.size[1], 'mode': r['mode'], 'fields': r['fields']})
json.dump(index, open(os.path.join(out, 'index.json'), 'w'))
print(len(index))
