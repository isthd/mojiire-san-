# -*- coding: utf-8 -*-
"""
解答欄検出ネットワーク（FieldNet）。

グレースケール画像を入れると、1/4 の大きさの格子の各点について
  0     : 欄の中心部である確からしさ（ロジット）
  1..3  : 欄の種類（囲み・下線・かっこ）のロジット
  4     : 縦書き向きの欄か（ロジット）
  5..8  : その点から欄の左・上・右・下の端までの距離（log(距離/4)）
を出す。アプリ側（TypeScript）でも同じ計算ができるよう、使う演算は
畳み込み（通常・深さ方向）・ReLU・足し算・2倍への最近傍拡大だけにしている。
"""
import torch
import torch.nn as nn
import torch.nn.functional as F

STRIDE = 4
OUT = 9


class ConvBN(nn.Sequential):
    def __init__(self, cin, cout, k=3, s=1, d=1, groups=1, relu=True):
        layers = [nn.Conv2d(cin, cout, k, s, padding=d * (k // 2), dilation=d, groups=groups, bias=False), nn.BatchNorm2d(cout)]
        if relu:
            layers.append(nn.ReLU(inplace=True))
        super().__init__(*layers)


class Sep(nn.Module):
    """深さ方向 3x3 ＋ 1x1。入出力が同じ形なら残差をつなぐ"""

    def __init__(self, cin, cout, s=1, d=1):
        super().__init__()
        self.dw = ConvBN(cin, cin, 3, s, d, groups=cin)
        self.pw = ConvBN(cin, cout, 1, relu=False)
        self.res = s == 1 and cin == cout

    def forward(self, x):
        y = self.pw(self.dw(x))
        return F.relu(y + x if self.res else y)


class FieldNet(nn.Module):
    def __init__(self, w=(16, 32, 64, 96, 128), fpn=48):
        super().__init__()
        c1, c2, c3, c4, c5 = w
        self.stem = nn.Sequential(ConvBN(1, c1, 3, 2), Sep(c1, c2, 2))  # 1/4
        self.s4 = nn.Sequential(Sep(c2, c2), Sep(c2, c2))
        self.s8 = nn.Sequential(Sep(c2, c3, 2), Sep(c3, c3), Sep(c3, c3))
        self.s16 = nn.Sequential(Sep(c3, c4, 2), Sep(c4, c4), Sep(c4, c4, d=2), Sep(c4, c4, d=4))
        self.s32 = nn.Sequential(Sep(c4, c5, 2), Sep(c5, c5), Sep(c5, c5, d=2), Sep(c5, c5, d=4))
        self.l32 = ConvBN(c5, fpn, 1)
        self.l16 = ConvBN(c4, fpn, 1)
        self.l8 = ConvBN(c3, fpn, 1)
        self.l4 = ConvBN(c2, fpn, 1)
        self.m16 = Sep(fpn, fpn)
        self.m8 = Sep(fpn, fpn)
        self.m4 = Sep(fpn, fpn)
        self.head = nn.Conv2d(fpn, OUT, 1)
        nn.init.constant_(self.head.bias, 0)
        with torch.no_grad():
            self.head.bias[0] = -4.0  # はじめは「欄でない」寄り
            self.head.bias[5:9] = 1.5

    def forward(self, x):
        x = self.stem(x)
        f4 = self.s4(x)
        f8 = self.s8(f4)
        f16 = self.s16(f8)
        f32 = self.s32(f16)
        up = lambda t: F.interpolate(t, scale_factor=2, mode='nearest')
        p = self.l32(f32)
        p = self.m16(self.l16(f16) + up(p))
        p = self.m8(self.l8(f8) + up(p))
        p = self.m4(self.l4(f4) + up(p))
        return self.head(p)


def normalize(x):
    """0..255 の画像を -1..1 程度に（アプリ側と同じ）"""
    return (x - 200.0) / 64.0


if __name__ == '__main__':
    import time

    m = FieldNet()
    n = sum(p.numel() for p in m.parameters())
    print('params', n)
    x = torch.randn(1, 1, 768, 768)
    m.eval()
    with torch.no_grad():
        t = time.time()
        for _ in range(3):
            y = m(x)
        print(y.shape, (time.time() - t) / 3)
    # 積和の回数
    macs = 0

    def hook(mod, inp, out):
        global macs
        if isinstance(mod, nn.Conv2d):
            k = mod.kernel_size[0] * mod.kernel_size[1] * mod.in_channels // mod.groups
            macs_ = out.numel() * k
            hook.total += macs_

    hook.total = 0
    for mod in m.modules():
        mod.register_forward_hook(hook)
    with torch.no_grad():
        m(x)
    print('GMAC', hook.total / 1e9)
