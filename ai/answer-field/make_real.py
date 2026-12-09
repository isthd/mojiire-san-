# -*- coding: utf-8 -*-
"""手で正解をつけた本物のプリント（datasets/answer-fields 形式：images/ と labels.json）を学習データにする。

使い方: python make_real.py <データセットのフォルダ> <学習データの出力フォルダ> <確認用の出力フォルダ> [1ページあたりの枚数]

- ページを「学習用」と「確認用」に分ける（同じ単元のページが両方に入るよう、ファイル名の順で4枚に1枚を確認用にする）
- 学習用は、1ページを augment.py で何枚も（きれい・スキャン風・写真風に）加工して、make_dataset.py と同じ形で書き出す
- 確認用は、datasets/answer-fields と同じ形（images/ と labels.json）でそのまま書き出す（npm run eval:fields で評価できる）
- optional の欄（あってもなくてもよい欄）は、学習では ignore にする
"""
import json
import os
import random
import shutil
import sys

import numpy as np
from PIL import Image

from augment import augment
from synth import BOX, BRACKET, UNDERLINE, Field

KIND = {'box': BOX, 'underline': UNDERLINE, 'paren': BRACKET}
ID0 = 900_000  # 合成データの番号と重ならないように


def split(samples):
    """シリーズ（ファイル名の最後の番号より前）ごとに並べ、4枚に1枚を確認用にする"""
    groups = {}
    for s in samples:
        groups.setdefault(s['file'].rsplit('-', 1)[0], []).append(s)
    train, hold = [], []
    for g in groups.values():
        for i, s in enumerate(sorted(g, key=lambda s: s['file'])):
            (hold if i % 4 == 3 else train).append(s)
    return train, hold


def main():
    src, out_train, out_hold = sys.argv[1:4]
    copies = int(sys.argv[4]) if len(sys.argv) > 4 else 30
    samples = json.load(open(os.path.join(src, 'labels.json'), encoding='utf-8'))['samples']
    train, hold = split(samples)
    print('学習用', len(train), 'ページ／確認用', len(hold), 'ページ', flush=True)

    os.makedirs(os.path.join(out_hold, 'images'), exist_ok=True)
    for s in hold:
        shutil.copy(os.path.join(src, 'images', s['file']), os.path.join(out_hold, 'images', s['file']))
    with open(os.path.join(out_hold, 'labels.json'), 'w', encoding='utf-8') as fp:
        json.dump({'samples': hold}, fp, ensure_ascii=False, indent=1)

    os.makedirs(out_train, exist_ok=True)
    n = 0
    with open(os.path.join(out_train, 'labels_real.jsonl'), 'w', encoding='utf-8') as fp:
        for si, s in enumerate(train):
            page = Image.open(os.path.join(src, 'images', s['file'])).convert('L')
            fields = [
                Field(x, y, x + w, y + h, KIND[f['kind']], bool(f['vertical']), bool(f.get('optional')))
                for f in s['fields']
                for x, y, w, h in [f['rect']]
            ]
            for c in range(copies):
                random.seed(si * 1009 + c)
                np.random.seed(si * 7919 + c)
                # 1枚目は加工しない（切り抜きもしない）
                a, fs, mode = augment(page, fields, mode='clean' if c == 0 else None, crop=c != 0)
                i = ID0 + n
                Image.fromarray(a).save(os.path.join(out_train, f'{i}.jpg'), quality=93)
                fp.write(json.dumps({'id': i, 'w': a.shape[1], 'h': a.shape[0], 'mode': mode, 'src': s['file'], 'fields': fs}) + '\n')
                n += 1
            print(si + 1, '/', len(train), flush=True)
    print('書き出した枚数', n)


if __name__ == '__main__':
    main()
