# -*- coding: utf-8 -*-
"""検出結果を画像に重ねる（緑=正解、赤=検出）。使い方: python bench_view.py フォルダ rule|ai 番号..."""
import json
import os
import sys

from PIL import Image, ImageDraw

d, who = sys.argv[1], sys.argv[2]
index = {r['id']: r for r in json.load(open(os.path.join(d, 'index.json')))}
pred = {p['id']: p for p in json.load(open(os.path.join(d, 'pred.json')))}
for i in map(int, sys.argv[3:]):
    r = index[i]
    im = Image.open(os.path.join(d, f'{i}.jpg')).convert('RGB')
    dr = ImageDraw.Draw(im)
    for x0, y0, x1, y1, k, v, ig in r['fields']:
        dr.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], outline=(150, 150, 150) if ig else (0, 190, 0), width=3)
    for x0, y0, x1, y1, k, v in pred[i][who]:
        dr.rectangle([x0, y0, x1, y1], outline=[(255, 0, 0), (255, 0, 255), (0, 0, 255)][k], width=2)
    im.save(os.path.join(d, f'view_{who}_{i}.png'))
