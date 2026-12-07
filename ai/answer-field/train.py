# -*- coding: utf-8 -*-
"""
FieldNet を合成データで学習する。
使い方: python train.py --data C:/.../mojiire-ai-data --out runs/v1 [--resume ckpt.pt]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from model import STRIDE, FieldNet, normalize

SIZE = 768  # アプリでも長辺をこの大きさにして調べる


def load_labels(folder):
    rows = []
    for path in sorted(glob.glob(os.path.join(folder, 'labels_*.jsonl'))):
        with open(path, encoding='utf-8') as fp:
            rows += [json.loads(l) | {'dir': folder} for l in fp]
    return rows


def prepare(img: Image.Image, fields, scale: float, ox: int, oy: int, size: int):
    """画像を scale 倍して (ox, oy) だけずらし、size×size に（はみ出しは切る・足りない分は端の画素を伸ばす）"""
    w, h = img.size
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    a = np.asarray(img.resize((nw, nh), Image.BILINEAR), np.float32)
    out = np.empty((size, size), np.float32)
    ys = np.clip(np.arange(size) - oy, 0, nh - 1)
    xs = np.clip(np.arange(size) - ox, 0, nw - 1)
    out[:] = a[ys][:, xs]
    fs = []
    for x0, y0, x1, y1, k, v, ig in fields:
        x0, x1 = x0 * scale + ox, x1 * scale + ox
        y0, y1 = y0 * scale + oy, y1 * scale + oy
        cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(size, x1), min(size, y1)
        if cx1 <= cx0 or cy1 <= cy0:
            continue
        vis = (cx1 - cx0) * (cy1 - cy0) / max(1e-6, (x1 - x0) * (y1 - y0))
        if vis < 0.15:
            continue
        # 画像の端で切れた欄（拡大して見えなくなった部分がある）は学習に使わない
        ig = ig or vis < 0.97
        fs.append([cx0, cy0, cx1, cy1, k, v, int(ig)])
    return out, fs


def targets(fields, size):
    """1/4 格子の正解：中心部(score)・重み・欄の端までの距離・種類・縦書き"""
    G = size // STRIDE
    score = np.zeros((G, G), np.float32)
    weight = np.ones((G, G), np.float32)
    box = np.zeros((4, G, G), np.float32)
    boxw = np.zeros((G, G), np.float32)
    kind = np.full((G, G), -1, np.int64)
    vert = np.zeros((G, G), np.float32)
    c = (np.arange(G) + 0.5) * STRIDE  # 格子点の画像座標
    # 大きい欄から順に書き、小さい欄で上書きする
    order = sorted(fields, key=lambda f: -(f[2] - f[0]) * (f[3] - f[1]))
    for x0, y0, x1, y1, k, v, ig in order:
        gx = np.where((c >= x0) & (c < x1))[0]
        gy = np.where((c >= y0) & (c < y1))[0]
        if ig:
            if len(gx) and len(gy):
                weight[gy[0]:gy[-1] + 1, gx[0]:gx[-1] + 1] = 0
            continue
        w, h = x1 - x0, y1 - y0
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if len(gx) and len(gy):
            # 欄の中で中心部以外は、「欄でない」を弱く学ぶ
            sl = (slice(gy[0], gy[-1] + 1), slice(gx[0], gx[-1] + 1))
            weight[sl] = np.minimum(weight[sl], 0.2)
            # 欄の端までの距離は、欄の中の広い範囲で学ぶ
            u = np.abs(c[gx] - cx) / (w / 2)
            vv = np.abs(c[gy] - cy) / (h / 2)
            m = (vv[:, None] < 0.85) & (u[None, :] < 0.85)
            yy, xx = np.nonzero(m)
            yy, xx = gy[yy], gx[xx]
            box[0, yy, xx] = c[xx] - x0
            box[1, yy, xx] = c[yy] - y0
            box[2, yy, xx] = x1 - c[xx]
            box[3, yy, xx] = y1 - c[yy]
            boxw[yy, xx] = 1
        # 中心部（各辺の中央の半分）。小さな欄でも中心の1点は必ず入れる
        ax = max(w * 0.25, 1)
        ay = max(h * 0.25, 1)
        cgx = np.where(np.abs(c - cx) <= ax)[0]
        cgy = np.where(np.abs(c - cy) <= ay)[0]
        if not len(cgx):
            cgx = np.array([min(G - 1, max(0, int(cx // STRIDE)))])
        if not len(cgy):
            cgy = np.array([min(G - 1, max(0, int(cy // STRIDE)))])
        sl = (slice(cgy[0], cgy[-1] + 1), slice(cgx[0], cgx[-1] + 1))
        score[sl] = 1
        weight[sl] = 1
        kind[sl] = k
        vert[sl] = v
        # 中心部は距離も必ず学ぶ
        for yy in range(cgy[0], cgy[-1] + 1):
            for xx in range(cgx[0], cgx[-1] + 1):
                box[:, yy, xx] = [c[xx] - x0, c[yy] - y0, x1 - c[xx], y1 - c[yy]]
                boxw[yy, xx] = 1
    box = np.maximum(box, 0.5)
    return score, weight, box, boxw, kind, vert


class FieldData(Dataset):
    def __init__(self, folder, rows, train=True, size=SIZE):
        self.folder = folder
        self.rows = rows
        self.train = train
        self.size = size

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        img = Image.open(os.path.join(r.get('dir', self.folder), f"{r['id']}.jpg")).convert('L')
        w, h = img.size
        s = self.size / max(w, h)
        ox = oy = 0
        if self.train:
            s *= random.uniform(0.7, 1.25)
            nw, nh = w * s, h * s
            ox = int(random.uniform(min(0, self.size - nw), max(0, self.size - nw) * 0.3))
            oy = int(random.uniform(min(0, self.size - nh), max(0, self.size - nh) * 0.3))
        a, fs = prepare(img, r['fields'], s, ox, oy, self.size)
        if self.train:
            # 明るさ・コントラストのゆらぎ
            a = (a - 128) * random.uniform(0.75, 1.15) + 128 + random.uniform(-25, 15)
            a = np.clip(a, 0, 255)
        score, weight, box, boxw, kind, vert = targets(fs, self.size)
        return (
            torch.from_numpy(normalize(a))[None],
            torch.from_numpy(score),
            torch.from_numpy(weight),
            torch.from_numpy(box),
            torch.from_numpy(boxw),
            torch.from_numpy(kind),
            torch.from_numpy(vert),
        )


def decode_dist(p):
    return STRIDE * torch.exp(p.clamp(-4, 6))


def loss_fn(out, score, weight, box, boxw, kind, vert):
    out = out.float()
    logit = out[:, 0]
    # 中心部：focal loss（正解の点の数で割る）
    p = torch.sigmoid(logit)
    ce = F.binary_cross_entropy_with_logits(logit, score, reduction='none')
    pt = p * score + (1 - p) * (1 - score)
    alpha = 0.25 * score + 0.75 * (1 - score)
    npos = score.sum().clamp(min=1)
    l_score = (alpha * (1 - pt) ** 2 * ce * weight).sum() / npos
    # 欄の端までの距離：IoU loss
    d = decode_dist(out[:, 5:9])
    pl, pt_, pr, pb = d[:, 0], d[:, 1], d[:, 2], d[:, 3]
    tl, tt, tr, tb = box[:, 0], box[:, 1], box[:, 2], box[:, 3]
    iw = torch.minimum(pl, tl) + torch.minimum(pr, tr)
    ih = torch.minimum(pt_, tt) + torch.minimum(pb, tb)
    inter = iw * ih
    union = (pl + pr) * (pt_ + pb) + (tl + tr) * (tt + tb) - inter
    iou = inter / union.clamp(min=1e-6)
    nb = boxw.sum().clamp(min=1)
    l_box = (-torch.log(iou.clamp(min=1e-6)) * boxw).sum() / nb
    # 種類・縦書き（中心部だけ）
    # Intel GPU（XPU）では真偽値での取り出しや F.cross_entropy が落ちるので、全体で計算して中心部だけ数える
    m = (kind >= 0).float()
    nm = m.sum().clamp(min=1)
    ls = F.log_softmax(out[:, 1:4], 1)
    oh = F.one_hot(kind.clamp(min=0), 3).permute(0, 3, 1, 2).float()
    l_kind = (-(ls * oh).sum(1) * m).sum() / nm
    l_vert = (F.binary_cross_entropy_with_logits(out[:, 4], vert, reduction='none') * m).sum() / nm
    total = l_score + l_box + 0.5 * l_kind + 0.5 * l_vert
    return total, dict(score=l_score.item(), box=l_box.item(), kind=l_kind.item(), vert=l_vert.item())


# ---------------------------------------------------------------- 出力から欄を取り出す（アプリ側と同じ手順）


def iou(a, b):
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def decode(out: np.ndarray, thr=0.45, nms=0.3):
    """out: (9, G, G) → [(x0,y0,x1,y1,score,kind,vertical)]（入力画像の座標）"""
    G_h, G_w = out.shape[1:]
    prob = 1 / (1 + np.exp(-out[0]))
    ys, xs = np.nonzero(prob > thr)
    cand = []
    for y, x in zip(ys, xs):
        cx, cy = (x + 0.5) * STRIDE, (y + 0.5) * STRIDE
        d = STRIDE * np.exp(np.clip(out[5:9, y, x], -4, 6))
        cand.append((prob[y, x], (cx - d[0], cy - d[1], cx + d[2], cy + d[3]), out[1:4, y, x], out[4, y, x]))
    cand.sort(key=lambda c: -c[0])
    used = [False] * len(cand)
    res = []
    for i, (s, b, k, v) in enumerate(cand):
        if used[i]:
            continue
        # 重なる候補をまとめ、確からしさで重みをつけて平均する
        acc = np.zeros(4)
        ks = np.zeros(3)
        vs = 0.0
        wsum = 0.0
        for j in range(i, len(cand)):
            if used[j]:
                continue
            if iou(b, cand[j][1]) > nms:
                used[j] = True
                wgt = cand[j][0]
                acc += wgt * np.array(cand[j][1])
                ks += wgt * cand[j][2]
                vs += wgt * cand[j][3]
                wsum += wgt
        bb = acc / wsum
        res.append((*bb, s, int(np.argmax(ks)), vs / wsum > 0))
    return res


def evaluate(model, folder, rows, size=SIZE, thr=0.45, limit=300, device='cpu'):
    """IoU 0.5 で対応づけた適合率・再現率・F1"""
    model.eval()
    tp = fp = fn = 0
    kind_ok = 0
    with torch.no_grad():
        for r in rows[:limit]:
            img = Image.open(os.path.join(folder, f"{r['id']}.jpg")).convert('L')
            w, h = img.size
            s = size / max(w, h)
            a, fs = prepare(img, r['fields'], s, 0, 0, size)
            out = model(torch.from_numpy(normalize(a))[None, None].to(device))[0].float().cpu().numpy()
            pred = decode(out, thr)
            gts = [f for f in fs if not f[6]]
            igs = [f for f in fs if f[6]]
            matched = set()
            for p in pred:
                best, bi = 0, -1
                for gi, g in enumerate(gts):
                    if gi in matched:
                        continue
                    o = iou(p[:4], g[:4])
                    if o > best:
                        best, bi = o, gi
                if best >= 0.5:
                    matched.add(bi)
                    tp += 1
                    kind_ok += int(p[5] == gts[bi][4])
                elif any(iou(p[:4], g[:4]) > 0.3 for g in igs):
                    pass
                else:
                    fp += 1
            fn += len(gts) - len(matched)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2 * prec * rec / max(1e-9, prec + rec)
    model.train()
    return dict(prec=prec, rec=rec, f1=f1, kind=kind_ok / max(1, tp), tp=tp, fp=fp, fn=fn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=os.environ.get('MOJIIRE_AI_DATA', 'data'), help='データのフォルダ（環境変数 MOJIIRE_AI_DATA でも指定できる）')
    ap.add_argument('--out', default='runs/v1')
    ap.add_argument('--epochs', type=float, default=30)
    ap.add_argument('--bs', type=int, default=12)
    ap.add_argument('--lr', type=float, default=3e-3)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--threads', type=int, default=8)
    ap.add_argument('--resume', default='')
    ap.add_argument('--init', default='', help='重みだけを読み込んで学習を始める（続きの学習）')
    ap.add_argument('--train_dirs', default='train', help='学習データのフォルダ（カンマ区切り）')
    ap.add_argument('--limit', type=int, default=0, help='学習に使う枚数（試し用）')
    ap.add_argument('--eval_every', type=int, default=1500)
    ap.add_argument('--device', default='xpu' if hasattr(torch, 'xpu') and torch.xpu.is_available() else 'cpu')
    args = ap.parse_args()
    torch.set_num_threads(args.threads)
    os.makedirs(args.out, exist_ok=True)
    train_rows = [r for d in args.train_dirs.split(',') for r in load_labels(os.path.join(args.data, d))]
    if args.limit:
        train_rows = train_rows[: args.limit]
    val_rows = load_labels(os.path.join(args.data, 'val'))
    print('train', len(train_rows), 'val', len(val_rows), flush=True)
    ds = FieldData(os.path.join(args.data, 'train'), train_rows)
    dl = DataLoader(ds, batch_size=args.bs, shuffle=True, num_workers=args.workers, drop_last=True, persistent_workers=True)
    dev = args.device
    model = FieldNet().to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    total = int(args.epochs * len(dl))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=total, pct_start=0.03)
    step = 0
    best = -1
    if args.init:
        model.load_state_dict(torch.load(args.init, weights_only=False, map_location=dev)['model'])
    if args.resume:
        ck = torch.load(args.resume, weights_only=False, map_location=dev)
        model.load_state_dict(ck['model'])
        opt.load_state_dict(ck['opt'])
        sched.load_state_dict(ck['sched'])
        step = ck['step']
        best = ck.get('best', -1)
    log = open(os.path.join(args.out, 'log.txt'), 'a', encoding='utf-8')
    t0 = time.time()
    avg = {}
    while step < total:
        for batch in dl:
            batch = [t.to(dev, non_blocking=True) for t in batch]
            out = model(batch[0])
            loss, parts = loss_fn(out, *batch[1:])
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            sched.step()
            step += 1
            for k, v in parts.items():
                avg[k] = avg.get(k, v) * 0.98 + v * 0.02
            if step % 50 == 0:
                msg = f'step {step}/{total} ' + ' '.join(f'{k}={v:.3f}' for k, v in avg.items()) + f' lr={sched.get_last_lr()[0]:.5f} {(time.time() - t0) / step:.2f}s/step'
                print(msg, flush=True)
                log.write(msg + '\n')
                log.flush()
            if step % args.eval_every == 0 or step == total:
                ev = evaluate(model, os.path.join(args.data, 'val'), val_rows, device=dev)
                msg = f'EVAL step {step} ' + json.dumps(ev)
                print(msg, flush=True)
                log.write(msg + '\n')
                log.flush()
                ck = dict(model=model.state_dict(), opt=opt.state_dict(), sched=sched.state_dict(), step=step, best=max(best, ev['f1']))
                torch.save(ck, os.path.join(args.out, 'last.pt'))
                if ev['f1'] > best:
                    best = ev['f1']
                    torch.save(ck, os.path.join(args.out, 'best.pt'))
            if step >= total:
                break


if __name__ == '__main__':
    main()
