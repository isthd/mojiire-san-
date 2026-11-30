#!/usr/bin/env python3
"""正解（緑・任意は水色）と検出結果（赤）を画像に重ねて out/ に書き出す。

  npm run eval:fields                                   # out/predictions.json を作る
  python3 datasets/answer-fields/visualize.py [ファイル名...]
"""

import json
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    labels = json.load(open(os.path.join(HERE, 'labels.json'), encoding='utf-8'))['samples']
    pred_path = os.path.join(HERE, 'out', 'predictions.json')
    preds = json.load(open(pred_path, encoding='utf-8')) if os.path.exists(pred_path) else {}
    only = set(sys.argv[1:])
    os.makedirs(os.path.join(HERE, 'out'), exist_ok=True)
    for s in labels:
        if only and s['file'] not in only:
            continue
        im = Image.open(os.path.join(HERE, 'images', s['file'])).convert('RGB')
        d = ImageDraw.Draw(im)
        for f in s['fields']:
            x, y, w, h = f['rect']
            d.rectangle([x, y, x + w, y + h], outline=(0, 180, 255) if f.get('optional') else (0, 190, 0), width=2)
        for f in preds.get(s['file'], []):
            x, y, w, h = f['x'], f['y'], f['width'], f['height']
            d.rectangle([x, y, x + w, y + h], outline=(230, 0, 0), width=1)
        im.save(os.path.join(HERE, 'out', os.path.splitext(s['file'])[0] + '.png'))
    print('out/ に書き出しました')


if __name__ == '__main__':
    main()
