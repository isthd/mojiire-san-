#!/usr/bin/env python3
"""回答欄の検出（src/lib/answerFields.ts）を評価・強化するためのデータセットを作る。

実際のフォント（IPA明朝・IPAゴシック）で、縦書き・横書きのプリントを描き、
写真らしい加工（傾き・明るさむら・影・ぼけ・ざらつき・JPEG・机の写り込み・細い切り抜き）を加える。
回答欄の位置（正解）は labels.json に書き出す。

  python3 datasets/answer-fields/generate.py            # 既定の枚数を作り直す
  python3 datasets/answer-fields/generate.py --count 80

必要なもの：Python 3, Pillow, numpy, IPAフォント（apt install fonts-ipafont-mincho fonts-ipafont-gothic）

正解の書き方（labels.json の fields）
  rect: [x, y, w, h]   文字を書ける範囲（かっこ・枠の内側。番号①などは除く）
  vertical: 縦書き向きの欄か
  kind: kagi（「　」）/ paren（（　））/ shell（〔　〕）/ box（枠）/ underline（下線）/ sheet（解答用紙のマス）
  optional: true のものは、見つけても見つけなくても数えない（画像の端で切れている欄など）
回答欄でないもの（「文章」のようなかぎかっこ、(1) の番号、傍線など）は正解に入れない。見つけたら誤検出として数える。
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIRS = ['/usr/share/fonts/opentype/ipafont-mincho', '/usr/share/fonts/opentype/ipafont-gothic',
             '/usr/share/fonts/truetype/fonts-japanese-mincho.ttf', '/usr/share/fonts/truetype/fonts-japanese-gothic.ttf']
MINCHO = '/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf'
GOTHIC = '/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'

TEXT = (
    'むかしむかしあるところにおじいさんとおばあさんが住んでいました。おじいさんは山へしばかりに、'
    'おばあさんは川へせんたくに行きました。わたしたちは毎日の生活の中で多くのことを学んでいる。'
    '筆者はこの文章で何を伝えようとしているのか、本文の言葉を使って答えなさい。次の文を読んで、'
    'あとの問いに答えなさい。春が来ると、野原には花がさき、鳥たちが歌い始める。けれども今は、'
    '冬の寒さがまだ残っていた。少年は窓の外を見つめながら、遠い町のことを考えていた。'
    '線部の意味として最も適切なものを選び、記号で答えなさい。言葉には人の心を動かす力がある。'
)
LABELS = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', 'ア', 'イ', 'ウ', 'エ', 'Ａ', 'Ｂ', 'Ｃ', '１', '２', '３']
QUOTES = ['ありがとう', '春', 'こころ', '大切なこと', '走れ', '雨ニモマケズ', 'そうだね', '友情', '言葉の力']


def rng_choice(r: random.Random, seq):
    return seq[r.randrange(len(seq))]


@dataclass
class Field:
    rect: list[float]
    vertical: bool
    kind: str
    optional: bool = False


@dataclass
class Page:
    img: Image.Image
    draw: ImageDraw.ImageDraw
    fields: list[Field] = field(default_factory=list)


class Glyphs:
    """1文字ずつ描く（縦書きのかっこ・長音は90°回す）"""

    def __init__(self, path: str, em: int):
        self.font = ImageFont.truetype(path, em)
        self.em = em

    def mask(self, ch: str, rotate: bool) -> Image.Image:
        m = Image.new('L', (self.em, self.em), 0)
        ImageDraw.Draw(m).text((0, 0), ch, font=self.font, fill=255)
        # フォントの上端の余白を除いて、em の正方形に収める
        return m.rotate(-90) if rotate else m

    def put(self, page: Page, ch: str, x: float, y: float, rotate=False, ink=0):
        m = self.mask(ch, rotate)
        page.img.paste(ink, (int(round(x)), int(round(y))), m)


# ---------- かぎかっこ・かっこを手で描く（教科書の書体に多い、足の短い形なども） ----------

def kagi(page: Page, x: float, y: float, em: float, vertical: bool, open_: bool, style: str, t: float, ink=0):
    """1マス（em×em、左上 x,y）にかぎかっこを描く。
    style: font（フォントの字形）/ short（足の短い ⊓ 形：写真の教科書のような形）/ long（長い片足）"""
    d = page.draw
    bar = em * 0.72
    if style == 'short':
        leg = em * 0.22
        if vertical:
            # ﹁：上に横棒、両端から短い足が下へ。﹂ はその上下反転
            x0 = x + (em - bar) / 2
            yb = y + em * (0.72 if open_ else 0.22)
            if open_:
                d.rectangle([x0, yb, x0 + bar, yb + t], fill=ink)
                d.rectangle([x0, yb, x0 + t, yb + leg], fill=ink)
                d.rectangle([x0 + bar - t, yb, x0 + bar, yb + leg], fill=ink)
            else:
                d.rectangle([x0, yb - t, x0 + bar, yb], fill=ink)
                d.rectangle([x0, yb - leg, x0 + t, yb], fill=ink)
                d.rectangle([x0 + bar - t, yb - leg, x0 + bar, yb], fill=ink)
        else:
            y0 = y + (em - bar) / 2
            xb = x + em * (0.72 if open_ else 0.28)
            if open_:
                d.rectangle([xb, y0, xb + t, y0 + bar], fill=ink)
                d.rectangle([xb, y0, xb + leg, y0 + t], fill=ink)
                d.rectangle([xb, y0 + bar - t, xb + leg, y0 + bar], fill=ink)
            else:
                d.rectangle([xb - t, y0, xb, y0 + bar], fill=ink)
                d.rectangle([xb - leg, y0, xb, y0 + t], fill=ink)
                d.rectangle([xb - leg, y0 + bar - t, xb, y0 + bar], fill=ink)
    else:  # long：片足の長い「（明朝・ゴシックの形）
        leg = em * 0.62
        hook = em * 0.45
        if vertical:
            # ﹁：横棒（左→右）と、右端から下への長い足。﹂：横棒と左端から上への足
            if open_:
                yb = y + em * 0.62
                xr = x + em * 0.78
                d.rectangle([xr - hook - leg * 0.3, yb, xr, yb + t], fill=ink)
                d.rectangle([xr - t, yb, xr, yb + leg * 0.6], fill=ink)
            else:
                yb = y + em * 0.38
                xl = x + em * 0.22
                d.rectangle([xl, yb - t, xl + hook + leg * 0.3, yb], fill=ink)
                d.rectangle([xl, yb - leg * 0.6, xl + t, yb], fill=ink)
        else:
            if open_:
                xl = x + em * 0.62
                y0 = y + em * 0.22
                d.rectangle([xl, y0, xl + t, y0 + leg], fill=ink)
                d.rectangle([xl, y0, xl + hook * 0.6, y0 + t], fill=ink)
            else:
                xr = x + em * 0.38
                y1 = y + em * 0.78
                d.rectangle([xr - t, y1 - leg, xr, y1], fill=ink)
                d.rectangle([xr - hook * 0.6, y1 - t, xr, y1], fill=ink)


OPEN_CLOSE = {'kagi': ('「', '」'), 'paren': ('（', '）'), 'shell': ('〔', '〕'), 'quote': ('「', '」')}


def bracket(page: Page, g: Glyphs, kind: str, x, y, em, vertical, open_, style, t):
    if kind in ('kagi', 'quote') and style != 'font':
        kagi(page, x, y, em, vertical, open_, style, t)
    else:
        g.put(page, OPEN_CLOSE[kind][0 if open_ else 1], x, y, rotate=vertical)


# ---------- ページを組む ----------

def vertical_page(r: random.Random, W: int, H: int) -> Page:
    page = Page(Image.new('L', (W, H), 255), None)  # type: ignore[arg-type]
    page.draw = ImageDraw.Draw(page.img)
    em = r.randint(26, 44)
    g = Glyphs(MINCHO if r.random() < 0.8 else GOTHIC, em)
    pitch = em * r.uniform(1.55, 2.1)
    style = rng_choice(r, ['font', 'short', 'short', 'long'])
    t = max(2, round(em * r.uniform(0.05, 0.08)))
    top = r.randint(60, 140)
    bottom = H - r.randint(60, 140)
    cells = int((bottom - top) // em)
    x = W - r.randint(60, 120) - em
    k = 0
    while x > 60:
        i = 0
        # 問題番号のような短い列や、段落の始まり
        if r.random() < 0.15:
            i = 1
        while i < cells:
            room = cells - i
            p = r.random()
            if p < 0.045 and room >= 8:
                i = vfield(page, g, r, 'kagi', x, top, i, em, style, t, room)
            elif p < 0.055 and room >= 8:
                i = vfield(page, g, r, 'paren', x, top, i, em, style, t, room)
            elif p < 0.065 and room >= 8:
                i = vbox(page, g, r, x, top, i, em, t, room)
            elif p < 0.085 and room >= 6:
                i = vquote(page, g, r, x, top, i, em, style, t, room)
            elif p < 0.095 and room >= 6:
                # 傍線（回答欄ではない）：文字の右に縦線
                n = r.randint(3, min(8, room))
                for j in range(n):
                    g.put(page, TEXT[(k + j) % len(TEXT)], x, top + (i + j) * em)
                page.draw.rectangle([x + em * 1.08, top + i * em, x + em * 1.08 + max(1, t - 1), top + (i + n) * em], fill=0)
                k += n
                i += n
            else:
                ch = TEXT[k % len(TEXT)]
                k += 1
                if ch in '、。':
                    g.put(page, ch, x + em * 0.55, top + i * em - em * 0.55)
                else:
                    g.put(page, ch, x, top + i * em)
                i += 1
            if r.random() < 0.02:
                break  # 段落の終わり
        x -= pitch
    return page


def vfield(page, g, r, kind, x, top, i, em, style, t, room) -> int:
    """縦書きの「①　　　」（kind=kagi）や︵　　︶"""
    bracket(page, g, kind, x, top + i * em, em, True, True, style, t)
    i += 1
    if kind == 'kagi' and r.random() < 0.75:
        g.put(page, rng_choice(r, LABELS), x, top + i * em)
        i += 1
    n = r.randint(3, max(3, min(12, room - 4)))
    page.fields.append(Field([x, top + i * em, em, n * em], True, kind))
    i += n
    bracket(page, g, kind, x, top + i * em, em, True, False, style, t)
    return i + 1


def vbox(page, g, r, x, top, i, em, t, room) -> int:
    """縦書きの文中の枠（中が空いた縦長の四角）"""
    n = r.randint(3, max(3, min(9, room - 2)))
    pad = em * 0.15
    x0, y0, x1, y1 = x - pad, top + i * em, x + em + pad, top + (i + n) * em
    page.draw.rectangle([x0, y0, x1, y1], outline=0, width=t)
    page.fields.append(Field([x0 + t, y0 + t, x1 - x0 - 2 * t, y1 - y0 - 2 * t], True, 'box'))
    return i + n + 1


def vquote(page, g, r, x, top, i, em, style, t, room) -> int:
    """回答欄ではない「文章」"""
    q = rng_choice(r, QUOTES)[: room - 2]
    bracket(page, g, 'quote', x, top + i * em, em, True, True, style, t)
    for j, ch in enumerate(q):
        g.put(page, ch, x, top + (i + 1 + j) * em)
    bracket(page, g, 'quote', x, top + (i + 1 + len(q)) * em, em, True, False, style, t)
    return i + len(q) + 2


def horizontal_page(r: random.Random, W: int, H: int) -> Page:
    page = Page(Image.new('L', (W, H), 255), None)  # type: ignore[arg-type]
    page.draw = ImageDraw.Draw(page.img)
    em = r.randint(24, 40)
    g = Glyphs(MINCHO if r.random() < 0.6 else GOTHIC, em)
    pitch = em * r.uniform(1.6, 2.2)
    style = rng_choice(r, ['font', 'font', 'short', 'long'])
    t = max(2, round(em * r.uniform(0.05, 0.08)))
    left = r.randint(60, 140)
    right = W - r.randint(60, 140)
    cells = int((right - left) // em)
    y = r.randint(80, 160)
    k = 0
    table_at = H * r.uniform(0.55, 0.75) if r.random() < 0.35 else H
    while y < min(table_at, H - 100):
        i = 0
        if r.random() < 0.3:
            g.put(page, '(', left, y)
            g.put(page, str(r.randint(1, 9)), left + em * 0.5, y)
            g.put(page, ')', left + em * 1.0, y)
            i = 2
        while i < cells:
            room = cells - i
            p = r.random()
            if p < 0.03 and room >= 8:
                i = hfield(page, g, r, 'kagi', left, y, i, em, style, t, room)
            elif p < 0.045 and room >= 8:
                i = hfield(page, g, r, rng_choice(r, ['paren', 'shell']), left, y, i, em, style, t, room)
            elif p < 0.055 and room >= 8:
                n = r.randint(4, min(12, room - 1))
                x0, x1 = left + i * em, left + (i + n) * em
                page.draw.rectangle([x0, y + em + 2, x1, y + em + 2 + max(1, t - 1)], fill=0)
                page.fields.append(Field([x0, y, x1 - x0, em], False, 'underline'))
                i += n + 1
            elif p < 0.065 and room >= 8:
                n = r.randint(4, min(10, room - 1))
                x0, y0, x1, y1 = left + i * em, y - em * 0.25, left + (i + n) * em, y + em * 1.25
                page.draw.rectangle([x0, y0, x1, y1], outline=0, width=t)
                page.fields.append(Field([x0 + t, y0 + t, x1 - x0 - 2 * t, y1 - y0 - 2 * t], False, 'box'))
                i += n + 1
            elif p < 0.09 and room >= 6:
                q = rng_choice(r, QUOTES)[: room - 2]
                bracket(page, g, 'quote', left + i * em, y, em, False, True, style, t)
                for j, ch in enumerate(q):
                    g.put(page, ch, left + (i + 1 + j) * em, y)
                bracket(page, g, 'quote', left + (i + 1 + len(q)) * em, y, em, False, False, style, t)
                i += len(q) + 2
            else:
                g.put(page, TEXT[k % len(TEXT)], left + i * em, y)
                k += 1
                i += 1
            if r.random() < 0.015:
                break
        y += pitch
    if table_at < H:
        answer_sheet(page, g, r, left, int(table_at) + 20, right, H - 80, em, t)
    return page


def hfield(page, g, r, kind, left, y, i, em, style, t, room) -> int:
    bracket(page, g, kind, left + i * em, y, em, False, True, style, t)
    i += 1
    if kind == 'kagi' and r.random() < 0.6:
        g.put(page, rng_choice(r, LABELS), left + i * em, y)
        i += 1
    n = r.randint(3, max(3, min(10, room - 4)))
    page.fields.append(Field([left + i * em, y, n * em, em], False, kind))
    i += n
    bracket(page, g, kind, left + i * em, y, em, False, False, style, t)
    return i + 1


def answer_sheet(page, g, r, x0, y0, x1, y1, em, t):
    """番号のマス＋回答のマスが並ぶ解答用紙"""
    rows = r.randint(3, 6)
    rh = int(min((y1 - y0) / rows, em * 2.4))
    if rh < em * 1.3:
        return
    nw = int(em * 1.8)
    d = page.draw
    d.rectangle([x0, y0, x1, y0 + rows * rh], outline=0, width=t)
    d.rectangle([x0 + nw, y0, x0 + nw + t - 1, y0 + rows * rh], fill=0)
    for j in range(rows):
        yy = y0 + j * rh
        if j:
            d.rectangle([x0, yy, x1, yy + t - 1], fill=0)
        g.put(page, f'{j + 1}', x0 + nw * 0.3, yy + (rh - em) / 2)
        filled = r.random() < 0.3
        if filled:
            for c in range(r.randint(2, 6)):
                g.put(page, TEXT[(j * 7 + c) % len(TEXT)], x0 + nw + em * (1 + c), yy + (rh - em) / 2)
        page.fields.append(Field([x0 + nw + t, yy + t, x1 - x0 - nw - 2 * t, rh - 2 * t], False, 'sheet'))


# ---------- 写真らしく加工する ----------

def photo(r: random.Random, page: Page, target_long: int, strip: bool):
    W, H = page.img.size
    a = np.asarray(page.img, dtype=np.float32) / 255.0  # 1=紙 0=インク
    ink = r.uniform(15, 70)
    paper = r.uniform(185, 245)
    img = paper - (1 - a) * (paper - ink)
    # 明るさむら（なめらかな傾き）と影
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    gx, gy = r.uniform(-1, 1), r.uniform(-1, 1)
    grad = 1 + r.uniform(0, 0.18) * ((xx / W - 0.5) * gx + (yy / H - 0.5) * gy)
    img = img * grad
    if r.random() < 0.35:
        cx, cy, rad = r.uniform(0, W), r.uniform(0, H), r.uniform(0.3, 0.8) * max(W, H)
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / rad
        img = img * (1 - r.uniform(0.1, 0.3) * np.clip(1 - dist, 0, 1))
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    fields = [Field(list(f.rect), f.vertical, f.kind, f.optional) for f in page.fields]

    # 机の写り込み（紙のふちが見える）
    if r.random() < 0.35:
        pad = int(max(W, H) * r.uniform(0.03, 0.1))
        desk = np.full((H + pad * 2, W + pad * 2), r.uniform(40, 110), np.float32)
        desk += np.random.default_rng(r.randrange(1 << 30)).normal(0, 12, desk.shape).astype(np.float32)
        desk = np.asarray(Image.fromarray(np.clip(desk, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)), np.float32)
        ox, oy = r.randint(0, pad * 2), r.randint(0, pad * 2)
        desk[oy:oy + H, ox:ox + W] = np.asarray(im, np.float32)
        im = Image.fromarray(desk.astype(np.uint8))
        for f in fields:
            f.rect[0] += ox
            f.rect[1] += oy
        W, H = im.size

    # 傾き
    deg = r.uniform(-2.5, 2.5) if r.random() < 0.7 else 0.0
    if deg:
        fillv = int(np.median(np.asarray(im)))
        im = im.rotate(deg, resample=Image.BICUBIC, fillcolor=fillv)
        th = math.radians(-deg)  # PIL は反時計回り。画像座標（y 下向き）では時計回り -deg
        c, s = math.cos(th), math.sin(th)
        for f in fields:
            x, y, w, h = f.rect
            du, dv = x + w / 2 - W / 2, y + h / 2 - H / 2
            cx, cy = du * c - dv * s + W / 2, du * s + dv * c + H / 2
            f.rect = [cx - w / 2, cy - h / 2, w, h]

    # 細い切り抜き（写真の一部だけを撮ったような画像）
    if strip:
        fs = [f for f in fields if f.kind in ('kagi', 'paren', 'box')] or fields
        f0 = rng_choice(r, fs)
        x, y, w, h = f0.rect
        if f0.vertical:
            cw = int(r.uniform(2.5, 5) * w)
            cx0 = int(max(0, min(W - cw, x + w / 2 - cw * r.uniform(0.2, 0.8))))
            ch_ = int(min(H, max(h * 2.5, H * r.uniform(0.35, 0.6))))
            cy0 = int(max(0, min(H - ch_, y + h / 2 - ch_ * r.uniform(0.3, 0.7))))
        else:
            ch_ = int(r.uniform(2.5, 5) * h)
            cy0 = int(max(0, min(H - ch_, y + h / 2 - ch_ * r.uniform(0.2, 0.8))))
            cw = int(min(W, max(w * 2.5, W * r.uniform(0.35, 0.6))))
            cx0 = int(max(0, min(W - cw, x + w / 2 - cw * r.uniform(0.3, 0.7))))
        im = im.crop((cx0, cy0, cx0 + cw, cy0 + ch_))
        kept = []
        for f in fields:
            x, y, w, h = f.rect
            x, y = x - cx0, y - cy0
            ix0, iy0, ix1, iy1 = max(0, x), max(0, y), min(cw, x + w), min(ch_, y + h)
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            m = (w if f.vertical else h) * 1.1
            whole = x - m >= 0 and y - m >= 0 and x + w + m <= cw and y + h + m <= ch_
            # 端で切れた欄（かっこが写っていない）は、見つけなくてもよい
            kept.append(Field([ix0, iy0, ix1 - ix0, iy1 - iy0], f.vertical, f.kind, f.optional or not whole))
        fields = kept
        W, H = im.size
    else:
        fields = [f for f in fields if 0 <= f.rect[0] and 0 <= f.rect[1] and f.rect[0] + f.rect[2] <= W and f.rect[1] + f.rect[3] <= H]
    # かっこ・枠が画像の端で切れている欄は、見つけなくてもよい
    for f in fields:
        x, y, w, h = f.rect
        m = (w if f.vertical else h) * 1.1
        if x - m < 0 or y - m < 0 or x + w + m > W or y + h + m > H:
            f.optional = True

    # ぼけ・縮小・ざらつき・JPEG
    if r.random() < 0.6:
        im = im.filter(ImageFilter.GaussianBlur(r.uniform(0.3, 1.2)))
    k = min(1.0, target_long / max(W, H))
    if strip:
        k = min(1.0, r.uniform(500, 900) / max(W, H))
    nw, nh = max(1, round(W * k)), max(1, round(H * k))
    im = im.resize((nw, nh), Image.LANCZOS)
    arr = np.asarray(im, np.float32)
    arr += np.random.default_rng(r.randrange(1 << 30)).normal(0, r.uniform(0, 6), arr.shape).astype(np.float32)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    for f in fields:
        f.rect = [round(v * k, 1) for v in f.rect]
    return im, fields


def make(i: int, seed: int):
    r = random.Random(seed * 1000 + i)
    W, H = 1240, 1754
    if r.random() < 0.25:
        W, H = H, W  # 横長のプリント
    vertical = r.random() < 0.55
    page = vertical_page(r, W, H) if vertical else horizontal_page(r, W, H)
    strip = r.random() < 0.3
    im, fields = photo(r, page, r.randint(900, 1600), strip)
    return im, fields, {'layout': 'vertical' if vertical else 'horizontal', 'strip': strip}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--count', type=int, default=48)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--out', default=HERE)
    args = ap.parse_args()
    img_dir = os.path.join(args.out, 'images')
    os.makedirs(img_dir, exist_ok=True)
    for f in os.listdir(img_dir):
        if f.startswith('syn-'):
            os.remove(os.path.join(img_dir, f))
    labels_path = os.path.join(args.out, 'labels.json')
    old = json.load(open(labels_path, encoding='utf-8')) if os.path.exists(labels_path) else {'samples': []}
    # 実写（real-）の正解は手で書いたものなのでそのまま残す
    samples = [s for s in old['samples'] if not s['file'].startswith('syn-')]
    for i in range(args.count):
        im, fields, meta = make(i, args.seed)
        name = f'syn-{i:03d}.jpg'
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=random.Random(i).randint(60, 90))
        open(os.path.join(img_dir, name), 'wb').write(buf.getvalue())
        samples.append({
            'file': name,
            **meta,
            'fields': [{'rect': f.rect, 'vertical': f.vertical, 'kind': f.kind, **({'optional': True} if f.optional else {})} for f in fields],
        })
    samples.sort(key=lambda s: s['file'])
    with open(labels_path, 'w', encoding='utf-8') as fp:
        json.dump({'version': 1, 'samples': samples}, fp, ensure_ascii=False, indent=1)
    print(f'{args.count} 枚を作りました → {img_dir}')


if __name__ == '__main__':
    main()
