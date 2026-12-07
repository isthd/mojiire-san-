# -*- coding: utf-8 -*-
"""
合成した紙面を「アプリに入ってくる画像」らしくする：
  clean : PDF をそのまま画像にしたもの（切り抜きのみ）
  scan  : スキャナー（わずかな傾き・ざらつき・ぼけ・濃淡）
  photo : スマホの写真（机の上の紙・斜めから・明るさのむら・影・ぼけ・JPEG）
欄の座標も同じ変換で移す。
"""
from __future__ import annotations

import io
import math
import random

import numpy as np
from PIL import Image, ImageFilter

from synth import Field


def homography(src, dst):
    """4点の対応から 3x3 の射影変換（src→dst）"""
    A = []
    b = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b += [u, v]
    h = np.linalg.solve(np.array(A, float), np.array(b, float))
    return np.append(h, 1).reshape(3, 3)


def apply_h(H, pts):
    pts = np.asarray(pts, float)
    q = np.c_[pts, np.ones(len(pts))] @ H.T
    return q[:, :2] / q[:, 2:3]


def warp(img: Image.Image, H, size, fill=0, resample=Image.BICUBIC):
    """出力座標→入力座標の変換で img を写す"""
    Hi = np.linalg.inv(H)
    Hi = Hi / Hi[2, 2]
    return img.transform(size, Image.PERSPECTIVE, tuple(Hi.flatten()[:8]), resample=resample, fillcolor=fill)


def background(w, h):
    kind = random.random()
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = random.uniform(40, 200)
    if kind < 0.45:
        # 木目
        a = random.uniform(-0.3, 0.3)
        f = random.uniform(0.02, 0.12)
        t = yy * math.cos(a) + xx * math.sin(a)
        bg = base + 18 * np.sin(t * f + 3 * np.sin(t * f * 0.13)) + 8 * np.sin(t * f * 3.1)
    elif kind < 0.75:
        bg = np.full((h, w), base, np.float32)
    else:
        # 別の紙・布（明るい）
        bg = np.full((h, w), random.uniform(150, 235), np.float32)
    bg += np.random.normal(0, random.uniform(1, 8), (h, w))
    return np.clip(bg, 0, 255).astype(np.uint8)


def smooth_field(w, h, lo, hi, cells=4):
    g = np.random.uniform(lo, hi, (cells, cells)).astype(np.float32)
    im = Image.fromarray(((g - lo) / max(1e-6, hi - lo) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return lo + np.asarray(im, np.float32) / 255 * (hi - lo)


def shadow(w, h):
    m = Image.new('L', (w, h), 0)
    from PIL import ImageDraw

    d = ImageDraw.Draw(m)
    cx, cy = random.uniform(0, w), random.uniform(0, h)
    pts = [(cx + random.uniform(-w, w) * 0.6, cy + random.uniform(-h, h) * 0.6) for _ in range(random.randint(3, 6))]
    d.polygon(pts, fill=255)
    m = m.filter(ImageFilter.GaussianBlur(random.uniform(10, 60)))
    a = np.asarray(m, np.float32) / 255
    return 1 - a * random.uniform(0.15, 0.45)


def bend_dy(x, w, amount):
    """横の位置 x での縦のずれ（中央が0、両端が amount）"""
    return amount * ((x - w / 2) / (w / 2)) ** 2


def bend_image(a: np.ndarray, amount: float) -> np.ndarray:
    """列ごとに縦へずらす（out[y, x] = a[y - dy(x), x]、縦は線形補間）"""
    h, w = a.shape
    dy = bend_dy(np.arange(w), w, amount)
    ys = np.arange(h)[:, None] - dy[None, :]
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    t = np.clip(ys - np.floor(ys), 0, 1)
    xs = np.broadcast_to(np.arange(w)[None, :], (h, w))
    return a[y0, xs] * (1 - t) + a[y1, xs] * t


def to_jpeg(a: np.ndarray, q: int) -> np.ndarray:
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, 'JPEG', quality=q)
    return np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert('L'))


def augment(page: Image.Image, fields: list[Field], out_long=1024, mode=None, crop=True):
    W, H = page.size
    mode = mode or random.choices(['clean', 'scan', 'photo'], [0.2, 0.35, 0.45])[0]
    # 問題の一部だけを切り抜いた画像
    cx0, cy0, cx1, cy1 = 0, 0, W, H
    if crop and random.random() < 0.3:
        fw = random.uniform(0.45, 1)
        fh = random.uniform(0.3, 1)
        cx0 = random.uniform(0, 1 - fw) * W
        cy0 = random.uniform(0, 1 - fh) * H
        cx1, cy1 = cx0 + fw * W, cy0 + fh * H
    src = [(cx0, cy0), (cx1, cy0), (cx1, cy1), (cx0, cy1)]
    cw, ch = cx1 - cx0, cy1 - cy0
    k = out_long / max(cw, ch)
    if mode == 'photo':
        # 紙の周りに机が見える。斜めから撮った形
        pad = random.uniform(0.02, 0.2)
        ow, oh = cw * k * (1 + 2 * pad), ch * k * (1 + 2 * pad)
        s = out_long / max(ow, oh)
        ow, oh = int(ow * s), int(oh * s)
        pw, ph = cw * k * s, ch * k * s
        ox, oy = (ow - pw) / 2, (oh - ph) / 2
        j = random.uniform(0, 0.08)
        ang = math.radians(random.gauss(0, 3))
        cxm, cym = ow / 2, oh / 2
        dst = []
        for (u, v) in [(ox, oy), (ox + pw, oy), (ox + pw, oy + ph), (ox, oy + ph)]:
            u += random.uniform(-j, j) * pw
            v += random.uniform(-j, j) * ph
            du, dv = u - cxm, v - cym
            dst.append((cxm + du * math.cos(ang) - dv * math.sin(ang), cym + du * math.sin(ang) + dv * math.cos(ang)))
    else:
        ow, oh = int(cw * k), int(ch * k)
        dst = [(0, 0), (ow, 0), (ow, oh), (0, oh)]
        if mode == 'scan':
            ang = math.radians(max(-2.5, min(2.5, random.gauss(0, 0.8))))
            cxm, cym = ow / 2, oh / 2
            dst = [(cxm + (u - cxm) * math.cos(ang) - (v - cym) * math.sin(ang), cym + (u - cxm) * math.sin(ang) + (v - cym) * math.cos(ang)) for u, v in dst]
    Hm = homography(src, dst)

    paper = np.asarray(warp(page, Hm, (ow, oh), fill=0), np.float32)
    mask = np.asarray(warp(Image.new('L', (W, H), 255), Hm, (ow, oh), fill=0, resample=Image.BILINEAR), np.float32) / 255
    bend = 0.0
    if mode == 'photo':
        bg = background(ow, oh).astype(np.float32)
    else:
        bg = np.full((oh, ow), random.choice([255, page.getpixel((0, 0)), random.uniform(180, 255)]), np.float32)
    a = paper * mask + bg * (1 - mask)
    # 本や冊子を撮った写真：ページが反って横の線が弓なりになる
    if mode == 'photo' and random.random() < 0.35:
        bend = random.uniform(-0.025, 0.025) * oh
        a = bend_image(a, bend)

    if mode != 'clean':
        # 明るさのむら・影・濃さ
        if mode == 'photo':
            a *= smooth_field(ow, oh, random.uniform(0.55, 0.9), random.uniform(0.95, 1.1))
            if random.random() < 0.5:
                a *= shadow(ow, oh)
        else:
            a *= smooth_field(ow, oh, random.uniform(0.85, 1), 1.02)
        # コントラストとガンマ
        lo = random.uniform(0, 40)
        g = random.uniform(0.7, 1.4)
        a = lo + (255 - lo) * (np.clip(a, 0, 255) / 255) ** g
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        r = random.choice([0, 0.4, 0.7, 1.0, 1.4]) if mode == 'photo' else random.choice([0, 0, 0.4, 0.7])
        if r:
            im = im.filter(ImageFilter.GaussianBlur(r))
        a = np.asarray(im, np.float32)
        a += np.random.normal(0, random.choice([0, 2, 4, 7, 10]) if mode == 'photo' else random.choice([0, 2, 4]), a.shape)
        a = np.clip(a, 0, 255).astype(np.uint8)
        if random.random() < 0.7:
            a = to_jpeg(a, random.randint(35, 92))
    else:
        a = np.clip(a, 0, 255).astype(np.uint8)
        if random.random() < 0.3:
            a = to_jpeg(a, random.randint(60, 95))

    out = []
    for f in fields:
        c = apply_h(Hm, [(f.x0, f.y0), (f.x1, f.y0), (f.x1, f.y1), (f.x0, f.y1)])
        # 傾いた欄は外接矩形にすると隣の欄と重なるので、中心と辺の長さで、まっすぐな長方形にする
        cx, cy = c.mean(0)
        cy += bend_dy(cx, ow, bend)
        hw = (np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])) / 4
        hh = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 4
        x0, y0, x1, y1 = cx - hw, cy - hh, cx + hw, cy + hh
        area = max(1e-6, (x1 - x0) * (y1 - y0))
        vx0, vy0, vx1, vy1 = max(0, x0), max(0, y0), min(ow, x1), min(oh, y1)
        if vx1 <= vx0 or vy1 <= vy0:
            continue
        vis = (vx1 - vx0) * (vy1 - vy0) / area
        if vis < 0.15:
            continue
        ignore = f.ignore or vis < 0.97 or min(vx1 - vx0, vy1 - vy0) < 3
        out.append([round(vx0, 1), round(vy0, 1), round(vx1, 1), round(vy1, 1), f.kind, int(f.vertical), int(ignore)])
    return a, out, mode
