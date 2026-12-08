# -*- coding: utf-8 -*-
"""従来の方法と AI の結果を、正解と比べて採点する（IoU 0.5 で対応づけ）。
使い方: python bench_score.py フォルダ"""
import json
import os
import sys
from collections import defaultdict

from train import iou

d = sys.argv[1]
index = {r['id']: r for r in json.load(open(os.path.join(d, 'index.json')))}
pred = json.load(open(os.path.join(d, 'pred.json')))


def score(preds, fields, stats, key):
    gts = [f for f in fields if not f[6]]
    igs = [f for f in fields if f[6]]
    matched = set()
    for p in preds:
        best, bi = 0, -1
        for gi, g in enumerate(gts):
            if gi in matched:
                continue
            o = iou(p[:4], g[:4])
            if o > best:
                best, bi = o, gi
        if best >= 0.5:
            matched.add(bi)
            stats[key]['tp'] += 1
            stats[key]['kind'] += int(p[4] == gts[bi][4])
            stats[key]['vert'] += int(p[5] == gts[bi][5])
            stats[key + '_k%d' % gts[bi][4]]['tp'] += 1
        elif not any(iou(p[:4], g[:4]) > 0.3 for g in igs):
            stats[key]['fp'] += 1
    stats[key]['fn'] += len(gts) - len(matched)
    for gi, g in enumerate(gts):
        if gi not in matched:
            stats[key + '_k%d' % g[4]]['fn'] += 1


stats = defaultdict(lambda: defaultdict(int))
for p in pred:
    r = index[p['id']]
    for who in ('rule', 'ai', 'app'):
        score(p[who], r['fields'], stats, who)
        score(p[who], r['fields'], stats, who + '_' + r['mode'])


def line(k):
    s = stats[k]
    tp, fp, fn = s['tp'], s['fp'], s['fn']
    pr = tp / max(1, tp + fp)
    rc = tp / max(1, tp + fn)
    f1 = 2 * pr * rc / max(1e-9, pr + rc)
    return f'{k:16s} 適合率 {pr:.3f}  再現率 {rc:.3f}  F1 {f1:.3f}  (正解 {tp} / 誤検出 {fp} / 見逃し {fn})'


for who in ('rule', 'ai', 'app'):
    print(line(who), f" 種類一致 {stats[who]['kind'] / max(1, stats[who]['tp']):.3f}  縦横一致 {stats[who]['vert'] / max(1, stats[who]['tp']):.3f}")
    for m in ('clean', 'scan', 'photo'):
        print('  ' + line(f'{who}_{m}'))
    for k, name in enumerate(['囲み', '下線', 'かっこ']):
        s = stats[f'{who}_k{k}']
        print(f'  {name} の再現率 {s["tp"] / max(1, s["tp"] + s["fn"]):.3f}')
