# -*- coding: utf-8 -*-
"""
解答欄検出 AI の学習用に、プリント（テスト・問題集・解答用紙）の紙面を合成する。

紙面は部品（見出し・問題文・答えの枠・表・解答用紙・図・読解文・枠囲みの説明など）を
ランダムに組み合わせて描き、描いたときに「どこが空いた解答欄か」を正確に記録する。
文字が書かれた欄・番号のかっこ・傍線・方眼・図などは「解答欄でないもの」として混ぜる。

出力する欄は (x0, y0, x1, y1, kind, vertical, ignore)。
  kind     : 0=囲み欄(box) 1=下線(underline) 2=かっこ(bracket)
  vertical : 縦書き向きの欄か
  ignore   : 学習で正解・不正解のどちらにも数えない（画像の端で切れた欄など）
"""
from __future__ import annotations

import math
import os
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = 'C:/Windows/Fonts'
MINCHO = ['msmincho.ttc', 'yumin.ttf', 'BIZ-UDMinchoM.ttc', 'HGRME.TTC', 'HGRMB.TTC', 'NotoSerifJP-VF.ttf']
GOTHIC = ['msgothic.ttc', 'YuGothM.ttc', 'YuGothR.ttc', 'BIZ-UDGothicR.ttc', 'meiryo.ttc', 'HGRGM.TTC', 'NotoSansJP-VF.ttf']
BOLD = ['YuGothB.ttc', 'BIZ-UDGothicB.ttc', 'meiryob.ttc', 'yumindb.ttf', 'HGRGE.TTC', 'HGRSGU.TTC']
KYOKASHO = ['UDDigiKyokashoN-R.ttc', 'UDDigiKyokashoN-B.ttc', 'HGRKK.TTC', 'HGRPRE.TTC']
HAND = ['UDDigiKyokashoN-R.ttc', 'HGRGY.TTC', 'HGRPP1.TTC', 'HGRSKP.TTF']

BOX, UNDERLINE, BRACKET = 0, 1, 2

_font_cache: dict = {}
_ink_cache: dict = {}


def font(name: str, size: float) -> ImageFont.FreeTypeFont:
    size = max(6, int(round(size)))
    key = (name, size)
    f = _font_cache.get(key)
    if f is None:
        f = ImageFont.truetype(os.path.join(FONT_DIR, name), size)
        _font_cache[key] = f
    return f


def ink_box(f: ImageFont.FreeTypeFont, ch: str):
    """文字を (0,0)（anchor='la'）に描いたときのインクの範囲。インクがなければ None"""
    key = (f.path, f.size, ch)
    if key in _ink_cache:
        return _ink_cache[key]
    s = f.size
    im = Image.new('L', (s * 3, s * 3), 0)
    ImageDraw.Draw(im).text((s, s), ch, fill=255, font=f)
    b = im.getbbox()
    r = None if b is None else (b[0] - s, b[1] - s, b[2] - s, b[3] - s)
    _ink_cache[key] = r
    return r


# ---------------------------------------------------------------- 文章のもと

_WORDS: list[str] = []
_KANA: list[str] = []


def _load_words():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, '..', '..', 'src', 'data', 'readings.txt')
    ok = lambda s: all('\u3040' <= c <= '\u30ff' or '\u4e00' <= c <= '\u9fff' for c in s)
    with open(path, encoding='utf-8') as fp:
        for i, line in enumerate(fp):
            if i % 7:
                continue
            parts = line.rstrip('\n').split('\t')
            if len(parts) != 2:
                continue
            w, k = parts
            if 2 <= len(w) <= 4 and ok(w):
                _WORDS.append(w)
            if 2 <= len(k) <= 6 and ok(k):
                _KANA.append(k)


_load_words()

PARTICLES = ['の', 'を', 'に', 'が', 'は', 'と', 'で', 'から', 'より', 'も', 'へ']
ENDINGS = ['なさい。', 'ましょう。', 'です。', 'ます。', 'でしょう。', 'か。', 'こと。', 'た。', 'ている。', 'ない。']
VERBS = ['答え', '書き', '求め', '選び', '説明し', '計算し', '読み', '考え', '調べ', 'まとめ', '直し', '記号で答え']
UNITS = ['cm', 'm', 'km', 'g', 'kg', '円', '個', '本', '人', '度', '°', '℃', 'cm²', 'm²', 'L', 'mL', '倍', '分', '秒', '%', '枚', '台', 'J', 'N', '時間', '日']
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
KATA = 'アイウエオカキクケコ'
SUBJECTS = ['数学', '国語', '理科', '社会', '英語', '算数', '漢字', '計算', '地理', '歴史']
TITLES = ['確認プリント', '小テスト', '練習問題', 'まとめテスト', '復習プリント', '単元テスト', 'ワークシート', '定期テスト', '宿題', '学習プリント']
EN_WORDS = ['apple', 'study', 'school', 'water', 'friend', 'music', 'run', 'book', 'happy', 'teacher', 'library', 'yesterday', 'answer', 'question']


def word() -> str:
    return random.choice(_WORDS)


def kana() -> str:
    return random.choice(_KANA)


def sentence(n: int | None = None) -> str:
    n = n or random.randint(2, 5)
    s = ''
    for _ in range(n):
        s += word() if random.random() < 0.75 else kana()
        s += random.choice(PARTICLES)
    if random.random() < 0.5:
        s += random.choice(VERBS) + random.choice(ENDINGS)
    else:
        s += word() + random.choice(ENDINGS)
    if random.random() < 0.3:
        s = s.replace(random.choice(PARTICLES), '、', 1)
    return s


def instruction() -> str:
    a = random.choice([
        '次の{w}を{v}なさい。', '次の問いに答えなさい。', '{w}について、次の問いに答えなさい。',
        '次の計算をしなさい。', '次の方程式を解きなさい。', '次の文を読んで、あとの問いに答えなさい。',
        '次の——線の漢字の読みを、ひらがなで書きなさい。', '□にあてはまる数を書きなさい。',
        '（　）にあてはまる言葉を書きなさい。', '次の{w}の{w2}を求めなさい。', '右の図を見て、{w}を答えなさい。',
        '次の英文を日本語にしなさい。', '{w}と{w2}の関係を説明しなさい。', '正しいものを選び、記号で答えなさい。',
    ])
    return a.format(w=word(), w2=word(), v=random.choice(VERBS))


def math_expr() -> str:
    r = random.randint
    return random.choice([
        f'{r(2, 9)}x + {r(1, 20)} = {r(10, 60)}',
        f'{r(10, 99)} + {r(10, 99)}',
        f'{r(10, 99)} × {r(2, 9)}',
        f'{r(100, 999)} − {r(10, 99)}',
        f'{r(2, 9)}/{r(2, 9)} + {r(1, 9)}/{r(2, 9)}',
        f'x² − {r(2, 9)}x + {r(1, 9)} = 0',
        f'{r(2, 9)}(x − {r(1, 9)}) = {r(1, 30)}',
        f'y = {r(2, 5)}x + {r(1, 9)}',
        f'{r(1, 9)}.{r(1, 9)} × {r(1, 9)}.{r(1, 9)}',
        f'√{r(2, 50)} × √{r(2, 9)}',
        f'{r(100, 900)} ÷ {r(2, 9)}',
    ])


def qnum(i: int, style: int) -> str:
    return [f'({i})', f'（{i}）', f'{CIRCLED[(i - 1) % 20]}', f'{i}.', f'問{i}', f'{i}', f'[{i}]'][style]


# ---------------------------------------------------------------- 紙面


@dataclass
class Field:
    x0: float
    y0: float
    x1: float
    y1: float
    kind: int
    vertical: bool = False
    ignore: bool = False


@dataclass
class Style:
    body: str
    bold: str
    fs: float  # 本文の文字の大きさ（px）
    line: int  # 罫線の太さ
    thick: int  # 太い枠
    ink: int  # 印刷の濃さ
    qstyle: int
    hand_p: float  # 空欄に手書きの答えが書かれている割合
    dashed_p: float


class Page:
    def __init__(self, w: int, h: int, style: Style, vertical: bool, paper: int | None = None, margin: int | None = None):
        self.w, self.h = w, h
        self.paper = random.randint(238, 255) if paper is None else paper
        self.img = Image.new('L', (w, h), self.paper)
        self.d = ImageDraw.Draw(self.img)
        # 座標の大小が逆になった長方形も描けるようにする
        _rect = self.d.rectangle

        def rectangle(xy, *a, **kw):
            x0, y0, x1, y1 = xy
            return _rect([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], *a, **kw)

        self.d.rectangle = rectangle
        self.s = style
        self.vertical = vertical
        self.fields: list[Field] = []
        self.margin = int(w * random.uniform(0.05, 0.1)) if margin is None else margin

    # ---- 基本の描画

    def text(self, x, y, s, size=None, name=None, fill=None, anchor='la'):
        f = font(name or self.s.body, size or self.s.fs)
        self.d.text((x, y), s, fill=self.s.ink if fill is None else fill, font=f, anchor=anchor)
        return self.d.textbbox((x, y), s, font=f, anchor=anchor)

    def text_w(self, s, size=None, name=None) -> float:
        f = font(name or self.s.body, size or self.s.fs)
        return f.getlength(s)

    def hline(self, x0, x1, y, t=None, dashed=False, fill=None):
        t = t or self.s.line
        fill = self.s.ink if fill is None else fill
        if dashed:
            seg, gap = random.choice([(3 * t + 3, 2 * t + 2), (t + 1, t + 2), (6 * t + 4, 3 * t + 2)])
            x = x0
            while x < x1:
                self.d.rectangle([x, y, min(x1, x + seg), y + t - 1], fill=fill)
                x += seg + gap
        else:
            self.d.rectangle([x0, y, x1, y + t - 1], fill=fill)

    def vline(self, x, y0, y1, t=None, dashed=False, fill=None):
        t = t or self.s.line
        fill = self.s.ink if fill is None else fill
        if dashed:
            seg, gap = random.choice([(3 * t + 3, 2 * t + 2), (t + 1, t + 2)])
            y = y0
            while y < y1:
                self.d.rectangle([x, y, x + t - 1, min(y1, y + seg)], fill=fill)
                y += seg + gap
        else:
            self.d.rectangle([x, y0, x + t - 1, y1], fill=fill)

    def rect(self, x0, y0, x1, y1, t=None, dashed=False, radius=0, fill=None):
        t = t or self.s.line
        if radius:
            self.d.rounded_rectangle([x0, y0, x1, y1], radius=radius, outline=self.s.ink, width=t, fill=fill)
            return
        if fill is not None:
            self.d.rectangle([x0, y0, x1, y1], fill=fill)
        self.hline(x0, x1, y0, t, dashed)
        self.hline(x0, x1, y1 - t + 1, t, dashed)
        self.vline(x0, y0, y1, t, dashed)
        self.vline(x1 - t + 1, y0, y1, t, dashed)

    def add(self, x0, y0, x1, y1, kind, vertical=False):
        if x1 - x0 >= 4 and y1 - y0 >= 4:
            self.fields.append(Field(x0, y0, x1, y1, kind, vertical))

    # ---- 欄を埋める（手書きの答え・印刷された答え）

    def scribble(self, x0, y0, x1, y1, vertical=False):
        """欄の中に手書きらしい答えを書く（欄の外にははみ出さない）"""
        box = (int(x0), int(y0), int(x1) + 1, int(y1) + 1)
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            return
        crop = self.img.crop(box)
        old = self.d
        self.d = ImageDraw.Draw(crop)
        try:
            self._scribble(x0 - box[0], y0 - box[1], x1 - box[0], y1 - box[1], vertical)
        finally:
            self.d = old
            self.img.paste(crop, box[:2])

    def _scribble(self, x0, y0, x1, y1, vertical=False):
        w, h = x1 - x0, y1 - y0
        col = random.choice([random.randint(20, 70), random.randint(60, 120)])
        if random.random() < 0.5:
            # 手書き風フォントの文字
            if vertical:
                size = min(w * 0.7, h / 3)
                if size < 6:
                    return
                n = max(1, min(int(h * random.uniform(0.3, 0.85) / size), 8))
                s = kana()[:n] if random.random() < 0.6 else word()[:n]
                f = font(random.choice(HAND), size)
                y = y0 + h * 0.1
                for ch in s:
                    self.d.text((x0 + (w - size) / 2 + random.uniform(-1, 1), y), ch, fill=col, font=f)
                    y += size * 1.05
            else:
                size = min(h * 0.7, w / 2)
                if size < 6:
                    return
                s = random.choice([kana(), word(), str(random.randint(1, 999)), random.choice(EN_WORDS), random.choice(KATA)])
                f = font(random.choice(HAND), size)
                self.d.text((x0 + random.uniform(0.05, 0.3) * w, y0 + (h - size) / 2), s, fill=col, font=f)
            return
        # 曲線のなぐり書き
        n = random.randint(2, 6)
        pw = random.randint(1, 3)
        for _ in range(n):
            if vertical:
                cx = x0 + w * random.uniform(0.3, 0.7)
                cy = y0 + h * random.uniform(0.1, 0.8)
            else:
                cx = x0 + w * random.uniform(0.08, 0.7)
                cy = y0 + h * random.uniform(0.3, 0.7)
            r = min(w, h) * random.uniform(0.15, 0.4)
            pts = []
            a = random.uniform(0, 6.28)
            for k in range(random.randint(4, 12)):
                a += random.uniform(-2, 2)
                pts.append((cx + math.cos(a) * r * random.uniform(0.3, 1), cy + math.sin(a) * r * random.uniform(0.3, 1)))
            self.d.line(pts, fill=col, width=pw, joint='curve')

    def maybe_fill(self, x0, y0, x1, y1, kind, vertical=False, p=None):
        """空欄として記録するか、手書きで埋めて欄にしない"""
        p = self.s.hand_p if p is None else p
        if random.random() < p:
            self.scribble(x0, y0, x1, y1, vertical)
        else:
            self.add(x0, y0, x1, y1, kind, vertical)


# ---------------------------------------------------------------- 横書きの行（文と空欄の並び）

def inline_line(p: Page, x: float, y: float, segs: list, fs: float | None = None, x_max: float | None = None) -> float:
    """1行を描いて右端の x を返す。y は行の上端。
    segs: ('t',文字) ('br',全角幅,かっこの種類) ('brt',文字,種類) ('ul',全角幅) ('ult',文字) ('bx',全角幅) ('bxt',文字) ('sq',個数) ('num',番号)"""
    fs = fs or p.s.fs
    x_max = x_max or (p.w - p.margin)
    f = font(p.s.body, fs)
    base = y
    for seg in segs:
        k = seg[0]
        if x > x_max:
            break
        if k in ('t', 'num'):
            s = seg[1]
            # 行からはみ出す分は切る
            while s and x + f.getlength(s) > x_max:
                s = s[:-1]
            p.d.text((x, base), s, fill=p.s.ink, font=f)
            x += f.getlength(s)
        elif k in ('br', 'brt'):
            pair = seg[2]
            o, c = pair
            oi = ink_box(f, o)
            ci = ink_box(f, c)
            if oi is None or ci is None:
                continue
            gapw = seg[1] * fs if k == 'br' else f.getlength(seg[1]) + fs * random.uniform(0.3, 1)
            if x + f.getlength(o) + gapw + f.getlength(c) > x_max:
                break
            p.d.text((x, base), o, fill=p.s.ink, font=f)
            gx0 = x + oi[2]
            x += f.getlength(o)
            if k == 'brt':
                p.d.text((x + (gapw - f.getlength(seg[1])) / 2, base), seg[1], fill=p.s.ink, font=f)
            cx = x + gapw
            p.d.text((cx, base), c, fill=p.s.ink, font=f)
            gx1 = cx + ci[0]
            top = base + min(oi[1], ci[1])
            bot = base + max(oi[3], ci[3])
            if k == 'br':
                p.maybe_fill(gx0 + 1, top, gx1 - 1, bot, BRACKET)
            x = cx + f.getlength(c)
        elif k in ('ul', 'ult'):
            # 下線は文字の下（ベースラインより少し下）
            ly = base + fs * random.uniform(1.0, 1.15)
            if k == 'ul':
                lw = seg[1] * fs
                if x + lw > x_max:
                    break
                dashed = random.random() < p.s.dashed_p
                p.hline(x, x + lw, int(ly), dashed=dashed)
                p.maybe_fill(x, ly - fs * 1.35, x + lw, ly, UNDERLINE)
                x += lw + fs * 0.2
            else:
                s = seg[1]
                p.d.text((x, base), s, fill=p.s.ink, font=f)
                lw = f.getlength(s)
                p.hline(x, x + lw, int(ly), t=max(1, p.s.line - random.randint(0, 1)), dashed=random.random() < 0.2)
                x += lw
        elif k in ('bx', 'bxt'):
            bw = seg[1] * fs if k == 'bx' else f.getlength(seg[1]) + fs * 0.8
            bh = fs * random.uniform(1.25, 1.7)
            if x + bw > x_max:
                break
            by = base + fs * 0.5 - bh / 2
            t = p.s.line
            x += fs * 0.15
            p.rect(x, by, x + bw, by + bh, t, dashed=random.random() < p.s.dashed_p * 0.5)
            if k == 'bx':
                p.maybe_fill(x + t, by + t, x + bw - t + 1, by + bh - t + 1, BOX)
            else:
                p.d.text((x + fs * 0.4, base), seg[1], fill=p.s.ink, font=f)
            x += bw + fs * 0.15
        elif k == 'sq':
            # 漢字を書くマス（□□）
            sz = fs * random.uniform(1.2, 1.6)
            t = p.s.line
            by = base + fs * 0.5 - sz / 2
            for _ in range(seg[1]):
                if x + sz > x_max:
                    break
                p.rect(x, by, x + sz, by + sz, t)
                p.maybe_fill(x + t, by + t, x + sz - t + 1, by + sz - t + 1, BOX)
                x += sz - t + 1
            x += fs * 0.2
    return x


BRACKETS = [('（', '）'), ('（', '）'), ('〔', '〕'), ('［', '］'), ('【', '】'), ('「', '」'), ('〈', '〉')]


def blank_seg():
    r = random.random()
    if r < 0.4:
        return ('br', random.uniform(3, 10), random.choice(BRACKETS[:4]))
    if r < 0.75:
        return ('ul', random.uniform(4, 12))
    if r < 0.92:
        return ('bx', random.uniform(2.5, 8))
    return ('sq', random.randint(1, 3))


def distractor_seg():
    r = random.random()
    if r < 0.35:
        return ('brt', random.choice([word(), kana(), random.choice(KATA), str(random.randint(1, 99))]), random.choice(BRACKETS))
    if r < 0.7:
        return ('ult', word())
    return ('bxt', random.choice([word(), random.choice(KATA), str(random.randint(1, 9))]))


def mixed_segments(blanks=1, distract=0.3):
    segs = []
    n = random.randint(1, 3)
    pos = sorted(random.sample(range(n + blanks), blanks)) if blanks else []
    for i in range(n + blanks):
        if i in pos:
            segs.append(blank_seg())
        else:
            t = sentence(random.randint(1, 3))
            if random.random() < distract:
                cut = random.randint(1, max(1, len(t) - 1))
                segs += [('t', t[:cut]), distractor_seg(), ('t', t[cut:])]
            else:
                segs.append(('t', t))
    return segs


# ---------------------------------------------------------------- 部品（横書きの紙面）

def blk_header(p: Page, y: float) -> float:
    m = p.margin
    s = p.s
    big = s.fs * random.uniform(1.5, 2.4)
    title = f'{random.choice(SUBJECTS)}{random.choice(["", " ", "　"])}{random.choice(TITLES)}'
    p.text(m, y, title, size=big, name=s.bold)
    y += big * 1.4
    style = random.random()
    if style < 0.35:
        # 名前の下線
        sub = f'第{random.randint(1, 12)}回　{word()}'
        p.text(m, y, sub, size=s.fs * 0.85)
        nx = p.w * random.uniform(0.5, 0.62)
        b = p.text(nx, y, random.choice(['名前', '氏名', 'なまえ']), size=s.fs)
        lx0 = b[2] + s.fs * 0.5
        lx1 = p.w - m
        ly = int(b[3] + s.fs * 0.25)
        p.hline(lx0, lx1, ly)
        p.maybe_fill(lx0, ly - s.fs * 1.4, lx1, ly, UNDERLINE)
        y += s.fs * 1.8
    elif style < 0.7:
        # 年 組 番 名前 の表
        labels = random.choice([['年', '組', '番', '名前'], ['組', '番', '氏名'], ['番号', '名前'], ['クラス', '番号', '氏名']])
        cw = [s.fs * (random.uniform(1.6, 3) if l not in ('名前', '氏名') else random.uniform(7, 12)) for l in labels]
        ch = s.fs * random.uniform(1.8, 2.4)
        x = p.w - m - sum(cw) - sum(p.text_w(l) + s.fs * 0.8 for l in labels)
        t = s.line
        inline = random.random() < 0.5
        if inline:
            # 「 年 [  ] 組 [  ] 」の形：ラベルの右に空のマス
            for l, w in zip(labels, cw):
                b = p.text(x, y + ch * 0.5, l, anchor='lm')
                x = b[2] + s.fs * 0.3
                p.rect(x, y, x + w, y + ch, t)
                p.maybe_fill(x + t, y + t, x + w - t + 1, y + ch - t + 1, BOX)
                x += w + s.fs * 0.5
            y += ch + s.fs
        else:
            # 上の段にラベル、下の段に空のマス
            x = p.w - m - sum(cw)
            hh = s.fs * 1.4
            p.rect(x, y, x + sum(cw), y + hh + ch, t)
            p.hline(x, x + sum(cw), int(y + hh), t)
            for l, w in zip(labels, cw):
                p.text(x + w / 2, y + hh / 2, l, size=s.fs * 0.8, anchor='mm')
                p.maybe_fill(x + t, y + hh + t, x + w - t + 1, y + hh + ch - t + 1, BOX)
                x += w
                if x < p.w - m - 2:
                    p.vline(int(x), y, y + hh + ch, t)
            y += hh + ch + s.fs
    else:
        y += s.fs * 0.6
    # 点数の欄（「点」が中にあることも）
    if random.random() < 0.3:
        bw, bh = s.fs * random.uniform(3, 5), s.fs * random.uniform(2, 3)
        bx = p.w - m - bw
        top = style >= 0.7  # タイトルの横に置く
        uy0 = y - bh - s.fs * 0.3 if top else y
        uy1 = uy0 + bh
        p.rect(bx, uy0, bx + bw, uy1, s.thick)
        unit = random.random() < 0.6
        ux = bx + bw - s.thick - s.fs * 1.2
        if unit:
            p.text(ux, uy1 - s.fs * 1.2, '点', size=s.fs * 0.9)
        p.maybe_fill(bx + s.thick, uy0 + s.thick, (ux - s.fs * 0.2) if unit else bx + bw - s.thick, uy1 - s.thick, BOX)
        if not top:
            y += bh + s.fs * 0.5
    # 区切りの線（二重線のことも）
    if random.random() < 0.7:
        p.hline(m, p.w - m, int(y), s.line)
        if random.random() < 0.5:
            p.hline(m, p.w - m, int(y + s.line + random.randint(2, 4)), s.line)
        y += s.fs * 1.2
    return y


def section_head(p: Page, y: float, i: int) -> float:
    s = p.s
    x = p.margin
    r = random.random()
    if r < 0.15:
        # 色刷りの帯（灰色の網かけ）に番号と問題文
        band = random.randint(150, 235)
        p.d.rectangle([p.margin, y - s.fs * 0.25, p.w - p.margin, y + s.fs * 1.5], fill=band)
        if random.random() < 0.5:
            sz = s.fs * 1.3
            p.d.ellipse([x + s.fs * 0.2, y - s.fs * 0.1, x + s.fs * 0.2 + sz, y - s.fs * 0.1 + sz], fill=random.randint(40, 120))
            p.text(x + s.fs * 0.2 + sz / 2, y - s.fs * 0.1 + sz / 2, str(i), fill=p.paper, anchor='mm', name=s.bold)
            x += sz + s.fs * 0.8
        else:
            b = p.text(x + s.fs * 0.3, y + s.fs * 0.1, f'問{i}' if random.random() < 0.5 else str(i), name=s.bold)
            x = b[2] + s.fs * 0.8
        p.text(x, y + s.fs * 0.15, instruction())
        return y + s.fs * 2.4
    if r < 0.4:
        # 黒い四角に白抜きの番号
        sz = s.fs * 1.4
        p.d.rectangle([x, y, x + sz, y + sz], fill=s.ink)
        p.text(x + sz / 2, y + sz / 2, str(i), fill=p.paper, anchor='mm', name=s.bold)
        x += sz + s.fs * 0.5
    elif r < 0.55:
        sz = s.fs * 1.4
        p.rect(x, y, x + sz, y + sz, s.line)
        p.text(x + sz / 2, y + sz / 2, str(i), anchor='mm', name=s.bold)
        x += sz + s.fs * 0.5
    else:
        b = p.text(x, y + s.fs * 0.1, str(i), name=s.bold, size=s.fs * 1.1)
        x = b[2] + s.fs * 0.8
    p.text(x, y + s.fs * 0.15, instruction())
    return y + s.fs * 2.2


def answer_box(p: Page, x0, y0, x1, y1, vertical=False, lead=None, unit=None):
    """答えの囲み欄。lead は欄の先頭の番号、unit は欄の中の終わりの単位"""
    s = p.s
    t = s.thick if random.random() < 0.3 else s.line
    dashed = random.random() < p.s.dashed_p * 0.5
    shade = random.randint(215, 240) if random.random() < 0.08 else None
    p.rect(x0, y0, x1, y1, t, dashed=dashed, radius=int(min(x1 - x0, y1 - y0) * 0.15) if random.random() < 0.08 else 0, fill=shade)
    ix0, iy0, ix1, iy1 = x0 + t, y0 + t, x1 - t + 1, y1 - t + 1
    fs = min(s.fs, (iy1 - iy0) * 0.7) if not vertical else min(s.fs, (ix1 - ix0) * 0.7)
    if lead:
        if vertical:
            b = p.text((ix0 + ix1) / 2, iy0 + fs * 0.3, lead, size=fs * 0.9, anchor='mt')
            iy0 = b[3] + fs * 0.3
        else:
            b = p.text(ix0 + fs * 0.3, (iy0 + iy1) / 2, lead, size=fs * 0.9, anchor='lm')
            ix0 = b[2] + fs * 0.3
    if unit:
        if vertical:
            b = p.text((ix0 + ix1) / 2, iy1 - fs * 0.25, unit, size=fs * 0.9, anchor='mb')
            iy1 = b[1] - fs * 0.25
        else:
            b = p.text(ix1 - fs * 0.25, (iy0 + iy1) / 2, unit, size=fs * 0.9, anchor='rm')
            ix1 = b[0] - fs * 0.25
    if ix1 - ix0 > 4 and iy1 - iy0 > 4:
        p.maybe_fill(ix0, iy0, ix1, iy1, BOX, vertical)


def blk_questions_box(p: Page, y: float) -> float:
    """(1) 式　　答え [　　　　]  の並び"""
    s = p.s
    n = random.randint(2, 5)
    left = p.margin + s.fs
    bx1 = p.w - p.margin
    bw = (bx1 - left) * random.uniform(0.25, 0.5)
    bh = s.fs * random.uniform(1.8, 3)
    label = random.choice([None, '答え', '答', 'こたえ', 'A.'])
    below = random.random() < 0.25
    for i in range(1, n + 1):
        if y + bh + s.fs * 2 > p.h - p.margin:
            break
        b = p.text(left, y, qnum(i, s.qstyle))
        q = math_expr() if random.random() < 0.6 else sentence(2)
        p.text(b[2] + s.fs * 0.8, y, q)
        if below:
            yy = y + s.fs * 1.6
            bx0 = left + s.fs * 2
            if label:
                lb = p.text(bx0, yy + bh / 2, label, anchor='lm')
                bx0 = lb[2] + s.fs * 0.5
            unit = random.choice(UNITS) if random.random() < 0.25 else None
            answer_box(p, bx0, yy, bx0 + bw, yy + bh, unit=unit)
            y = yy + bh + s.fs * random.uniform(0.8, 1.8)
        else:
            bx0 = bx1 - bw
            if label:
                p.text(bx0 - s.fs * 0.5, y + s.fs * 0.5, label, anchor='rm')
            unit = random.choice(UNITS) if random.random() < 0.25 else None
            out_unit = unit and random.random() < 0.5
            if out_unit:
                p.text(bx1, y + s.fs * 0.5, unit, anchor='rm')
                answer_box(p, bx0 - s.fs * 2, y + s.fs * 0.5 - bh / 2, bx1 - s.fs * 2, y + s.fs * 0.5 + bh / 2)
            else:
                answer_box(p, bx0, y + s.fs * 0.5 - bh / 2, bx1, y + s.fs * 0.5 + bh / 2, unit=unit)
            y += max(bh, s.fs) + s.fs * random.uniform(1, 2.2)
    return y


def blk_inline(p: Page, y: float) -> float:
    s = p.s
    n = random.randint(2, 6)
    left = p.margin + s.fs
    for i in range(1, n + 1):
        if y + s.fs * 2 > p.h - p.margin:
            break
        segs = [('num', qnum(i, s.qstyle) + '　')] if random.random() < 0.85 else []
        segs += mixed_segments(blanks=random.choice([0, 1, 1, 1, 2]), distract=0.4)
        if random.random() < 0.3:
            # 文の終わりに答えの欄（答え（　　）・＿＿＿ cm など）
            segs.append(('t', random.choice(['　', '　答え', '　'])))
            segs.append(blank_seg())
            if random.random() < 0.4:
                segs.append(('t', random.choice(UNITS)))
        inline_line(p, left, y, segs)
        y += s.fs * random.uniform(2, 3)
    return y


def blk_grid_questions(p: Page, y: float) -> float:
    """計算問題を2〜4列に並べ、それぞれに答えの欄"""
    s = p.s
    cols = random.randint(2, 4)
    rows = random.randint(1, 4)
    left = p.margin + s.fs
    cw = (p.w - p.margin - left) / cols
    kind = random.choice(['box', 'ul', 'br', 'eq'])
    rh = s.fs * random.uniform(2.2, 4.5)
    for r in range(rows):
        if y + rh > p.h - p.margin:
            break
        for c in range(cols):
            i = r * cols + c + 1
            x = left + c * cw
            b = p.text(x, y, qnum(i, s.qstyle))
            ex = random.choice([f'{random.randint(10, 99)} + {random.randint(10, 99)}', f'{random.randint(2, 9)} × {random.randint(2, 9)}', f'{random.randint(10, 99)} − {random.randint(1, 9)}'])
            if kind == 'eq':
                # 式 = [  ]
                segs = [('t', ' ' + ex + ' = '), random.choice([('bx', random.uniform(2.5, 4)), ('ul', random.uniform(2.5, 4)), ('br', random.uniform(2.5, 4), BRACKETS[0])])]
                inline_line(p, b[2], y, segs, x_max=x + cw - s.fs * 0.3)
            else:
                p.text(b[2] + s.fs * 0.5, y, ex)
                yy = y + s.fs * 1.5
                aw = cw * random.uniform(0.5, 0.85)
                if kind == 'box':
                    answer_box(p, x + s.fs, yy, x + s.fs + aw, yy + s.fs * random.uniform(1.6, 2.6))
                elif kind == 'ul':
                    inline_line(p, x + s.fs, yy, [('ul', aw / s.fs - 1)], x_max=x + cw)
                else:
                    inline_line(p, x + s.fs, yy, [('br', aw / s.fs - 2, random.choice(BRACKETS[:3]))], x_max=x + cw)
        y += rh
    return y


def draw_table(p: Page, x0, y0, colw, rowh, cell_fn, outer=None, inner=None, shade_header=False, dashed_inner=False):
    """表を描く。cell_fn(r, c, x0, y0, x1, y1, t) でマスの中身を描く"""
    s = p.s
    outer = outer or s.thick
    inner = inner or s.line
    xs = [x0]
    for w in colw:
        xs.append(xs[-1] + w)
    ys = [y0]
    for h in rowh:
        ys.append(ys[-1] + h)
    if shade_header:
        p.d.rectangle([xs[0], ys[0], xs[-1], ys[1]], fill=random.randint(200, 232))
    for r in range(len(rowh)):
        for c in range(len(colw)):
            cell_fn(r, c, xs[c], ys[r], xs[c + 1], ys[r + 1], inner)
    for i, y in enumerate(ys):
        t = outer if i in (0, len(ys) - 1) else inner
        p.hline(xs[0], xs[-1], int(y - (t - 1) / 2), t, dashed=dashed_inner and 0 < i < len(ys) - 1)
    for i, x in enumerate(xs):
        t = outer if i in (0, len(xs) - 1) else inner
        p.vline(int(x - (t - 1) / 2), ys[0], ys[-1], t, dashed=dashed_inner and 0 < i < len(xs) - 1)
    return xs, ys


def cell_inner(x0, y0, x1, y1, t):
    h = (t + 1) // 2 + 1
    return x0 + h, y0 + h, x1 - h, y1 - h


def blk_table(p: Page, y: float) -> float:
    """値の表。見出しの行・列は文字、残りのマスは文字か空欄"""
    s = p.s
    cols = random.randint(3, 8)
    rows = random.randint(2, 5)
    avail = p.w - 2 * p.margin
    tw = avail * random.uniform(0.5, 1)
    head_w = s.fs * random.uniform(2, 5)
    colw = [head_w] + [(tw - head_w) / (cols - 1)] * (cols - 1)
    rh = s.fs * random.uniform(1.6, 2.8)
    if y + rh * rows > p.h - p.margin:
        return y
    blank_p = random.uniform(0.2, 0.8)
    big = random.random() < 0.3

    def cell(r, c, x0, y0, x1, y1, t):
        ix0, iy0, ix1, iy1 = cell_inner(x0, y0, x1, y1, t)
        fs = min(s.fs * (1.3 if big else 1), (iy1 - iy0) * 0.75)
        if r == 0 or c == 0:
            label = random.choice([word(), random.choice('xyabt'), str(random.randint(1, 20)), random.choice(['時間(分)', '道のり(m)', '重さ(g)', '人数'])])
            if r == 0 and c > 0 and random.random() < 0.6:
                label = str(c)
            p.text((x0 + x1) / 2, (y0 + y1) / 2, label, size=fs, anchor='mm')
        elif random.random() < blank_p:
            p.maybe_fill(ix0, iy0, ix1, iy1, BOX)
        else:
            p.text((x0 + x1) / 2, (y0 + y1) / 2, random.choice([str(random.randint(0, 200)), word()[:3], '…']), size=fs, anchor='mm')

    _, ys = draw_table(p, p.margin + random.uniform(0, avail - tw), y, colw, [rh] * rows, cell, shade_header=random.random() < 0.25, dashed_inner=random.random() < 0.1)
    return ys[-1] + s.fs * 1.5


def blk_answer_sheet(p: Page, y: float) -> float:
    """解答用紙：細い番号のマス＋広い回答のマス、の行を何列か並べる"""
    s = p.s
    groups = random.randint(1, 3)
    rows = random.randint(2, 7)
    avail = p.w - 2 * p.margin
    gw = avail / groups
    gap = s.fs * random.uniform(0, 1.5) if groups > 1 else 0
    rh = s.fs * random.uniform(2, 3.5)
    if y + rh * rows + s.fs * 3 > p.h - p.margin:
        rows = int((p.h - p.margin - y - s.fs * 3) // rh)
        if rows < 1:
            return y
    nw = s.fs * random.uniform(1.8, 3.5)
    # 大問の番号の列（縦につないだマス）を左に付けることも
    big_col = random.random() < 0.35
    lead_p = random.choice([0, 0, 0.3])
    unit_p = random.choice([0, 0.15, 0.4])
    k = [1]
    for g in range(groups):
        gx = p.margin + g * gw
        widths = ([s.fs * 1.6] if big_col else []) + [nw, gw - gap - nw - (s.fs * 1.6 if big_col else 0)]

        def cell(r, c, x0, y0, x1, y1, t):
            ix0, iy0, ix1, iy1 = cell_inner(x0, y0, x1, y1, t)
            if big_col and c == 0:
                return
            if c == len(widths) - 2:
                p.text((x0 + x1) / 2, (y0 + y1) / 2, qnum(k[0], s.qstyle), size=min(s.fs, (y1 - y0) * 0.6), anchor='mm')
                k[0] += 1
                return
            fs = min(s.fs, (iy1 - iy0) * 0.6)
            if random.random() < lead_p:
                b = p.text(ix0 + fs * 0.2, (iy0 + iy1) / 2, qnum(r + 1, 0), size=fs * 0.8, anchor='lm')
                ix0 = b[2] + fs * 0.3
            if random.random() < unit_p:
                b = p.text(ix1 - fs * 0.2, (iy0 + iy1) / 2 + fs * 0.1, random.choice(UNITS), size=fs * 0.9, anchor='rm')
                ix1 = b[0] - fs * 0.3
            p.maybe_fill(ix0, iy0, ix1, iy1, BOX)

        xs, ys = draw_table(p, gx, y, widths, [rh] * rows, cell)
        if big_col:
            # 縦につないだ大問番号のマス：中の横線を消して番号を書く
            p.d.rectangle([xs[0] + s.thick, ys[0] + s.thick, xs[1] - (s.line + 1) // 2 - 1, ys[-1] - s.thick], fill=p.paper)
            p.text((xs[0] + xs[1]) / 2, (ys[0] + ys[-1]) / 2, str(g + 1), name=s.bold, anchor='mm')
    return y + rh * rows + s.fs * 1.5


def blk_figure(p: Page, y: float) -> float:
    """図（解答欄でないもの）：三角形・円・方眼・グラフ・数直線・棒グラフ"""
    s = p.s
    hgt = s.fs * random.uniform(6, 14)
    if y + hgt > p.h - p.margin:
        return y
    avail = p.w - 2 * p.margin
    fw = min(avail * random.uniform(0.3, 0.55), hgt * 1.6)
    x0 = p.margin + random.uniform(0, avail - fw)
    kind = random.choice(['tri', 'circle', 'grid', 'graph', 'numline', 'bars', 'cube'])
    t = max(1, s.line)
    ink = s.ink
    if kind == 'tri':
        pts = [(x0 + random.uniform(0, fw * 0.3), y + hgt), (x0 + fw, y + hgt * random.uniform(0.8, 1)), (x0 + random.uniform(fw * 0.2, fw * 0.8), y)]
        p.d.polygon(pts, outline=ink, width=t + 1)
        for (px, py), l in zip(pts, 'ABC'):
            p.text(px, py, l, size=s.fs * 0.9, anchor='mm')
    elif kind == 'circle':
        r = min(fw, hgt) / 2
        p.d.ellipse([x0, y, x0 + 2 * r, y + 2 * r], outline=ink, width=t + 1)
        p.d.line([(x0 + r, y + r), (x0 + 2 * r, y + r)], fill=ink, width=t)
        p.text(x0 + r * 1.5, y + r - s.fs * 0.7, f'{random.randint(2, 15)}cm', size=s.fs * 0.8, anchor='mm')
    elif kind in ('grid', 'graph'):
        step = s.fs * random.uniform(0.8, 1.6)
        nx, ny = int(fw // step), int(hgt // step)
        light = random.randint(120, 200) if random.random() < 0.6 else ink
        for i in range(nx + 1):
            p.vline(int(x0 + i * step), y, y + ny * step, 1, fill=light, dashed=random.random() < 0.2)
        for j in range(ny + 1):
            p.hline(x0, x0 + nx * step, int(y + j * step), 1, fill=light)
        if kind == 'graph':
            ox, oy = x0 + step * random.randint(0, nx // 2), y + step * random.randint(ny // 2, ny)
            p.d.line([(x0, oy), (x0 + nx * step, oy)], fill=ink, width=t + 1)
            p.d.line([(ox, y), (ox, y + ny * step)], fill=ink, width=t + 1)
            p.text(ox - s.fs * 0.5, oy + s.fs * 0.5, 'O', size=s.fs * 0.8, anchor='mm')
            p.d.line([(x0, y + ny * step * random.random()), (x0 + nx * step, y + ny * step * random.random())], fill=ink, width=t + 1)
    elif kind == 'numline':
        yy = y + hgt / 2
        p.d.line([(x0, yy), (x0 + fw, yy)], fill=ink, width=t + 1)
        n = random.randint(5, 12)
        for i in range(n + 1):
            xx = x0 + fw * i / n
            p.d.line([(xx, yy - s.fs * 0.4), (xx, yy + s.fs * 0.4)], fill=ink, width=t)
            if random.random() < 0.6:
                p.text(xx, yy + s.fs * 1.1, str(i), size=s.fs * 0.8, anchor='mm')
        hgt = s.fs * 3
    elif kind == 'bars':
        n = random.randint(3, 7)
        bw = fw / (n * 1.6)
        p.d.line([(x0, y + hgt), (x0 + fw, y + hgt)], fill=ink, width=t)
        p.d.line([(x0, y), (x0, y + hgt)], fill=ink, width=t)
        for j in range(1, 5):
            p.hline(x0, x0 + fw, int(y + hgt * j / 5), 1, fill=random.randint(140, 200), dashed=True)
        for i in range(n):
            bh = hgt * random.uniform(0.2, 0.95)
            bx = x0 + bw * 0.5 + i * bw * 1.6
            fill = random.choice([None, random.randint(80, 220), random.randint(80, 220), random.randint(80, 220)])
            p.d.rectangle([bx, y + hgt - bh, bx + bw, y + hgt], outline=ink, width=t, fill=fill)
    else:
        a = min(fw, hgt) * 0.6
        o = a * 0.4
        p.rect(x0, y + o, x0 + a, y + o + a, t)
        p.d.line([(x0, y + o), (x0 + o, y), (x0 + o + a, y), (x0 + a, y + o)], fill=ink, width=t)
        p.d.line([(x0 + o + a, y), (x0 + o + a, y + a), (x0 + a, y + o + a)], fill=ink, width=t)
    # 図の横に答えの欄を置くことも
    if random.random() < 0.5 and x0 + fw + s.fs * 10 < p.w - p.margin:
        ax0 = max(x0 + fw + s.fs * 2, p.w - p.margin - s.fs * random.uniform(8, 14))
        label = random.choice(['答え', '考え方', '式', None])
        yy = y + s.fs * 0.5
        if label:
            p.text(ax0, yy, label)
            yy += s.fs * 1.5
        ah = min(hgt - (yy - y), s.fs * random.uniform(2, 8))
        if ah > s.fs * 1.5:
            answer_box(p, ax0, yy, p.w - p.margin, yy + ah)
    return y + hgt + s.fs * 1.5


def blk_reading(p: Page, y: float) -> float:
    """読解文：傍線・番号のかっこ付きの文が続く（解答欄はない）"""
    s = p.s
    n = random.randint(3, 10)
    framed = random.random() < 0.4
    x0 = p.margin + (s.fs if framed else 0)
    x1 = p.w - p.margin - (s.fs if framed else 0)
    ys = y
    y += s.fs * (0.8 if framed else 0)
    lh = s.fs * random.uniform(1.5, 2)
    for _ in range(n):
        if y + lh * 2 > p.h - p.margin:
            break
        segs = []
        while len(segs) < 6:
            segs.append(('t', sentence(2)))
            if random.random() < 0.3:
                segs.append(('ult', word()) if random.random() < 0.6 else ('brt', random.choice(['1', '2', 'A', 'B', 'ア', 'イ', word()]), random.choice(BRACKETS)))
        inline_line(p, x0, y, segs, x_max=x1)
        y += lh
    if framed:
        y += s.fs * 0.3
        p.rect(p.margin, ys, p.w - p.margin, y, s.line, radius=int(s.fs * 0.6) if random.random() < 0.4 else 0)
        y += s.fs
    return y + s.fs


def blk_frame_text(p: Page, y: float) -> float:
    """枠に囲まれた説明（ヒント・ポイント・語群）。中に文字があるので解答欄でない"""
    s = p.s
    n = random.randint(1, 3)
    h = s.fs * (1.6 * n + 1)
    if y + h > p.h - p.margin:
        return y
    w = (p.w - 2 * p.margin) * random.uniform(0.4, 1)
    x0 = p.margin + random.uniform(0, p.w - 2 * p.margin - w)
    p.rect(x0, y, x0 + w, y + h, s.line, radius=int(s.fs * 0.5) if random.random() < 0.4 else 0, dashed=random.random() < 0.2)
    yy = y + s.fs * 0.5
    for i in range(n):
        if random.random() < 0.5:
            t = '　'.join(f'{KATA[j]} {word()}' for j in range(random.randint(3, 5)))
        else:
            t = sentence(3)
        inline_line(p, x0 + s.fs * 0.5, yy, [('t', t)], x_max=x0 + w - s.fs * 0.5)
        yy += s.fs * 1.6
    return y + h + s.fs * 1.2


def blk_writing(p: Page, y: float) -> float:
    """記述の欄：罫線入りの大きな枠／罫線だけ（各行が欄）"""
    s = p.s
    n = random.randint(2, 6)
    lh = s.fs * random.uniform(1.8, 2.6)
    if y + lh * n + s.fs * 2 > p.h - p.margin:
        return y
    x0, x1 = p.margin + s.fs, p.w - p.margin
    p.text(x0, y, random.choice(['考え方', '理由', '感想', '説明', '式と答え']) + random.choice(['', '：', '（' + word() + '）']))
    y += s.fs * 1.6
    style = random.random()
    t = s.line
    if style < 0.3:
        # 罫線のない大きな枠（全体が1つの欄）
        answer_box(p, x0, y, x1, y + lh * n)
    elif style < 0.65:
        # 枠の中に罫線（各行が欄）
        p.rect(x0, y, x1, y + lh * n, s.thick)
        dashed = random.random() < 0.5
        for i in range(1, n):
            p.hline(x0, x1, int(y + lh * i), t, dashed=dashed, fill=s.ink if random.random() < 0.6 else random.randint(100, 170))
        for i in range(n):
            p.maybe_fill(x0 + s.thick, y + lh * i + (s.thick if i == 0 else t), x1 - s.thick + 1, y + lh * (i + 1) - (s.thick if i == n - 1 else 0), BOX)
    else:
        # 罫線だけ（下線の欄が並ぶ）
        dashed = random.random() < 0.4
        for i in range(1, n + 1):
            ly = int(y + lh * i)
            p.hline(x0, x1, ly, t, dashed=dashed)
            p.maybe_fill(x0, ly - min(lh * 0.9, s.fs * 1.5), x1, ly, UNDERLINE)
    return y + lh * n + s.fs * 1.5


def blk_kanji(p: Page, y: float) -> float:
    """漢字の書き取り：ふりがなの下にマス、または語の横に（　）"""
    s = p.s
    n = random.randint(3, 8)
    left = p.margin + s.fs
    cw = (p.w - p.margin - left) / min(n, 4)
    rows = (n + 3) // 4
    rh = s.fs * 4
    if y + rh * rows > p.h - p.margin:
        return y
    for i in range(n):
        x = left + (i % 4) * cw
        yy = y + (i // 4) * rh
        b = p.text(x, yy + s.fs, qnum(i + 1, s.qstyle))
        if random.random() < 0.5:
            k = kana()[:4]
            sz = s.fs * random.uniform(1.4, 1.9)
            p.text(b[2] + s.fs * 0.5, yy, k, size=s.fs * 0.6)
            inline_line(p, b[2] + s.fs * 0.5, yy + s.fs * 0.9, [('sq', min(len(k), 3))], x_max=x + cw)
        else:
            inline_line(p, b[2] + s.fs * 0.5, yy + s.fs, [('ult', word()), ('t', ' '), ('br', random.uniform(3, 5), BRACKETS[0])], x_max=x + cw)
    return y + rh * rows + s.fs


def blk_choice(p: Page, y: float) -> float:
    s = p.s
    p.text(p.margin + s.fs, y, sentence(2))
    y += s.fs * 1.8
    opts = [f'{KATA[j]}　{word()}' for j in range(random.randint(3, 5))]
    x = p.margin + s.fs * 2
    for o in opts:
        b = p.text(x, y, o)
        x = b[2] + s.fs * 1.5
        if x > p.w - p.margin - s.fs * 8:
            break
    y += s.fs * 1.8
    inline_line(p, p.w - p.margin - s.fs * 14, y, [('t', random.choice(['記号', '答え', ''])), blank_seg()])
    return y + s.fs * 2.2


H_BLOCKS = [
    (blk_questions_box, 3), (blk_inline, 4), (blk_grid_questions, 2), (blk_table, 2), (blk_answer_sheet, 2),
    (blk_figure, 2), (blk_reading, 2), (blk_frame_text, 1.5), (blk_writing, 1.5), (blk_kanji, 1.2), (blk_choice, 1),
]


def compose_columns(p: Page, y: float):
    """問題集のような2段組み：段ごとに小さな紙面を作って貼り合わせる"""
    gap = p.s.fs * random.uniform(1, 2.5)
    colw = (p.w - 2 * p.margin - gap) / 2
    m = int(p.s.fs * 0.6)
    hh = int(p.h - p.margin - y) + 2 * m
    if hh < p.s.fs * 10:
        return
    for c in range(2):
        sub = Page(int(colw) + 2 * m, hh, p.s, False, paper=p.paper, margin=m)
        compose_horizontal(sub, header=False)
        ox = p.margin + c * (colw + gap) - m
        oy = y - m
        p.img.paste(sub.img, (int(ox), int(oy)))
        for f in sub.fields:
            p.fields.append(Field(f.x0 + int(ox), f.y0 + int(oy), f.x1 + int(ox), f.y1 + int(oy), f.kind, f.vertical, f.ignore))
    if random.random() < 0.5:
        p.vline(int(p.w / 2), y, p.h - p.margin, 1)


def compose_horizontal(p: Page, header=True):
    y = p.margin
    if header and random.random() < 0.85:
        y = blk_header(p, y)
    if header and random.random() < 0.25:
        compose_columns(p, y)
        return
    sec = 1
    fns, ws = zip(*H_BLOCKS)
    # 解答用紙だけの紙面
    only = random.random() < 0.12
    while y < p.h - p.margin - p.s.fs * 4:
        if only:
            fn = blk_answer_sheet
        else:
            fn = random.choices(fns, ws)[0]
        if random.random() < 0.5 and not only:
            y = section_head(p, y, sec)
            sec += 1
        ny = fn(p, y)
        if ny <= y:
            y += p.s.fs * 2
        else:
            y = ny + p.s.fs * random.uniform(0.3, 1.5)


# ---------------------------------------------------------------- 縦書きの紙面

V_ROT = set('ー－―〜…‥（）「」『』〔〕［］【】〈〉＝→')


def vtext(p: Page, x: float, y: float, s: str, size=None, y_max=None) -> float:
    """縦に1列の文字を描く。x は列の中心、y は上端。下端の y を返す"""
    size = size or p.s.fs
    f = font(p.s.body, size)
    y_max = y_max or (p.h - p.margin)
    for ch in s:
        if y + size > y_max:
            break
        if ch in V_ROT:
            im = Image.new('L', (int(size * 1.5), int(size * 1.5)), 0)
            ImageDraw.Draw(im).text((size * 0.75, size * 0.75), ch, fill=255, font=f, anchor='mm')
            im = im.rotate(-90)
            p.img.paste(p.s.ink, (int(x - size * 0.75), int(y + size * 0.5 - size * 0.75)), im)
        elif ch in '、。':
            p.d.text((x + size * 0.5, y - size * 0.1), ch, fill=p.s.ink, font=f, anchor='ra')
        else:
            p.d.text((x, y), ch, fill=p.s.ink, font=f, anchor='ma')
        y += size * 1.05
    return y


def vbracket(p: Page, x: float, y: float, length: float, size: float, filled_text: str | None = None) -> float:
    """縦書きのかっこ ︵　︶ を描く（形で描く）。下端の y を返す"""
    t = max(1, p.s.line)
    w = size * 0.8
    hgt = size * 0.35
    shape = random.choice(['arc', 'square'])
    ink = p.s.ink
    if shape == 'arc':
        p.d.arc([x - w / 2, y, x + w / 2, y + hgt * 2], 180, 360, fill=ink, width=t)
        y2 = y + hgt + length
        p.d.arc([x - w / 2, y2 - hgt, x + w / 2, y2 + hgt], 0, 180, fill=ink, width=t)
    else:
        p.d.line([(x - w / 2, y + hgt), (x - w / 2, y), (x + w / 2, y), (x + w / 2, y + hgt)], fill=ink, width=t)
        y2 = y + hgt + length
        p.d.line([(x - w / 2, y2), (x - w / 2, y2 + hgt), (x + w / 2, y2 + hgt), (x + w / 2, y2)], fill=ink, width=t)
    if filled_text:
        vtext(p, x, y + hgt + size * 0.2, filled_text[: max(1, int(length / size))], size)
    else:
        p.maybe_fill(x - w / 2, y + hgt, x + w / 2 + 1, y2, BRACKET, True)
    return y2 + hgt


def vcolumn(p: Page, x: float, y: float, y_max: float, blanks=1) -> float:
    """縦書きの1列（文・空欄・傍線）"""
    s = p.s
    fs = s.fs
    segs = []
    for i in range(random.randint(1, 3)):
        segs.append(('t', sentence(random.randint(1, 3))))
        if i < blanks:
            segs.append(random.choice(['vbr', 'vbx', 'vul', 'vbr']))
        elif random.random() < 0.4:
            segs.append('side')
    for seg in segs:
        if y > y_max - fs:
            break
        if seg == 'vbr':
            L = fs * random.uniform(3, 7)
            if y + L + fs > y_max:
                break
            y = vbracket(p, x, y, L, fs)
        elif seg == 'vbx':
            L = fs * random.uniform(2.5, 6)
            if y + L > y_max:
                break
            bw = fs * random.uniform(1.3, 1.7)
            answer_box(p, x - bw / 2, y, x + bw / 2, y + L, vertical=True)
            y += L + fs * 0.2
        elif seg == 'vul':
            # 縦書きの下線にあたる、右側の線（傍線と同じ形）：ここでは文字のある傍線として描く（欄にしない）
            w = word()
            y0 = y
            y = vtext(p, x, y, w, fs, y_max)
            p.vline(int(x + fs * 0.65), y0, y, max(1, s.line))
        elif seg == 'side':
            w = word()
            y0 = y
            y = vtext(p, x, y, w, fs, y_max)
            p.vline(int(x + fs * 0.65), y0, y, max(1, s.line))
            if random.random() < 0.5:
                p.text(x + fs * 0.95, y0, CIRCLED[random.randint(0, 9)], size=fs * 0.6)
        else:
            y = vtext(p, x, y, seg[1], fs, y_max)
    return y


def compose_vertical(p: Page):
    s = p.s
    m = p.margin
    y = m
    if random.random() < 0.8:
        y = blk_header(p, y)
    top = y
    bottom = p.h - m
    fs = s.fs
    layout = random.random()
    # 答えの段（下の段）を作るか
    answer_row = layout < 0.65
    split = top + (bottom - top) * random.uniform(0.35, 0.6) if answer_row else bottom
    # 問題文の列（右から左）
    x = p.w - m - fs
    colgap = fs * random.uniform(1.8, 2.6)
    k = 1
    while x > m + fs:
        if random.random() < 0.3:
            vtext(p, x, top, qnum(k, 4 if random.random() < 0.5 else 2), fs, split - fs)
            k += 1
        else:
            vcolumn(p, x, top + (fs * random.uniform(0, 2) if random.random() < 0.5 else 0), split - fs, blanks=random.choice([0, 0, 1, 1, 2]))
        x -= colgap
    if not answer_row:
        return
    # 答えの段
    y0 = split + fs
    style = random.random()
    n = random.randint(3, 10)
    if style < 0.5:
        # 番号の下に縦長の枠が並ぶ
        bw = fs * random.uniform(1.6, 3.5)
        gap = fs * random.uniform(0.3, 2)
        bh = (bottom - y0) * random.uniform(0.4, 0.9) - fs * 1.5
        x = p.w - m - bw
        for i in range(n):
            if x < m:
                break
            p.text(x + bw / 2, y0, CIRCLED[i] if s.qstyle != 0 else f'({i + 1})', anchor='mt')
            unit = random.choice(UNITS[:6]) if random.random() < 0.1 else None
            answer_box(p, x, y0 + fs * 1.5, x + bw, y0 + fs * 1.5 + bh, vertical=True, unit=unit)
            x -= bw + gap
    else:
        # 縦書きの解答用紙（上に見出しのマス、下に縦長の回答のマス）
        cw = fs * random.uniform(1.8, 3)
        cols = min(n, int((p.w - 2 * m) // cw))
        hh = fs * random.uniform(1.6, 2.4)
        bh = (bottom - y0) * random.uniform(0.5, 0.95) - hh
        if cols < 1 or bh < fs * 3:
            return
        x0 = p.w - m - cw * cols
        lead_p = random.choice([0, 0.3])

        def cell(r, c, cx0, cy0, cx1, cy1, t):
            ix0, iy0, ix1, iy1 = cell_inner(cx0, cy0, cx1, cy1, t)
            if r == 0:
                p.text((cx0 + cx1) / 2, (cy0 + cy1) / 2, str(cols - c) if random.random() < 0.7 else CIRCLED[cols - c - 1], size=min(fs, (cy1 - cy0) * 0.6), anchor='mm')
                return
            if random.random() < lead_p:
                b = p.text((ix0 + ix1) / 2, iy0 + fs * 0.2, CIRCLED[cols - c - 1], size=fs * 0.8, anchor='mt')
                iy0 = b[3] + fs * 0.3
            p.maybe_fill(ix0, iy0, ix1, iy1, BOX, True)

        draw_table(p, x0, y0, [cw] * cols, [hh, bh], cell, shade_header=random.random() < 0.2)


# ---------------------------------------------------------------- 1枚の紙面


def make_page(seed: int):
    random.seed(seed)
    vertical = random.random() < 0.22
    landscape = random.random() < 0.15
    ppm = random.uniform(3.6, 6.5)  # 1mm あたりの画素
    w, h = (297, 210) if landscape else (210, 297)
    if random.random() < 0.2:
        w, h = (257, 364) if not landscape else (364, 257)  # B4
        ppm *= 0.8
    W, H = int(w * ppm), int(h * ppm)
    body = random.choice(MINCHO + GOTHIC + KYOKASHO)
    fs_mm = random.uniform(3.2, 5.5)
    if random.random() < 0.15:
        fs_mm = random.uniform(5.5, 8)  # 低学年向けの大きな文字
    elif random.random() < 0.15:
        fs_mm = random.uniform(2.6, 3.4)  # 文字の細かい問題集
    st = Style(
        body=body,
        bold=random.choice(BOLD),
        fs=fs_mm * ppm,
        line=max(1, int(round(random.uniform(0.15, 0.45) * ppm))),
        thick=max(1, int(round(random.uniform(0.3, 0.8) * ppm))),
        ink=random.choice([random.randint(0, 50), random.randint(0, 50), random.randint(40, 110)]),
        qstyle=random.randint(0, 6),
        hand_p=random.choice([0, 0.1, 0.25, 0.5, 0.9]),
        dashed_p=random.choice([0, 0, 0.15, 0.4]),
    )
    p = Page(W, H, st, vertical)
    if vertical:
        compose_vertical(p)
    else:
        compose_horizontal(p)
    # 紙面の外枠（大きな枠で全体を囲む）
    if random.random() < 0.1:
        o = p.margin * 0.5
        p.rect(o, o, W - o, H - o, st.line)
    return p
