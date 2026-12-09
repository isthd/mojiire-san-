"""下書きの正解に、直し（edits.json）を当てて labels.json に書く。
  python -I apply_edits.py <dataset dir> <edits.json か、それを並べたフォルダ>

edits.json: { "<file>": { "del": [番号...], "kind": {"番号": "kagi"}, "set": {"番号": [x,y,w,h]},
                          "opt": [番号...], "vert": [番号...], "allvert": true（残した欄をすべて縦書きに）,
                          "add": [ {"rect": [x,y,w,h], "kind": "box", "vertical": false,
                                    "snap": true, "optional": false} ] } }
- 下書きの "bracket" は、kind で指定しなければ "paren" にする
- snap: おおよその位置から、近くの濃い罫線（±18px）を探して枠の内側に合わせる
- edits.json にある画像だけを labels.json に書く（直したページだけで評価できるように）
"""
import sys, json, pathlib
import numpy as np
import pymupdf

d = pathlib.Path(sys.argv[1])
src = pathlib.Path(sys.argv[2])
edits = {}
for f in sorted(src.glob("*.json")) if src.is_dir() else [src]:
    edits.update(json.load(open(f, encoding="utf-8")))
draft = {s["file"]: s for s in json.load(open(d / "labels.draft.json", encoding="utf-8"))["samples"]}


def gray(path):
    pix = pymupdf.Pixmap(path.read_bytes())
    if pix.n != 1:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def snap(g, rect, search=18, dark=150, frac=0.55):
    """rect の各辺の近くで、辺に沿って濃い画素が多い行・列を探し、線の内側に合わせる"""
    x, y, w, h = rect
    H, W = g.shape
    x0, y0, x1, y1 = x, y, x + w, y + h
    ink = g < dark
    # 辺の長さのうち、端を少し除いた範囲で数える
    def row_score(r, a, b):
        return ink[r, max(0, a):min(W, b)].mean() if 0 <= r < H else 0
    def col_score(c, a, b):
        return ink[max(0, a):min(H, b), c].mean() if 0 <= c < W else 0
    mx, my = int(w * 0.15), int(h * 0.15)
    def best(cands, score):
        hits = [p for p in cands if score(p) >= frac]
        return hits
    top = best(range(y0 - search, y0 + search), lambda r: row_score(r, x0 + mx, x1 - mx))
    bot = best(range(y1 - search, y1 + search), lambda r: row_score(r, x0 + mx, x1 - mx))
    lef = best(range(x0 - search, x0 + search), lambda c: col_score(c, y0 + my, y1 - my))
    rig = best(range(x1 - search, x1 + search), lambda c: col_score(c, y0 + my, y1 - my))
    # 線の内側：上の線なら一番下の行の次、下の線なら一番上の行の前
    def inner_lo(hits, guess):
        if not hits:
            return guess, False
        near = min(hits, key=lambda p: abs(p - guess))
        run = [near]
        while run[-1] + 1 in hits:
            run.append(run[-1] + 1)
        return run[-1] + 1, True
    def inner_hi(hits, guess):
        if not hits:
            return guess, False
        near = min(hits, key=lambda p: abs(p - guess))
        run = [near]
        while run[-1] - 1 in hits:
            run.append(run[-1] - 1)
        return run[-1], True
    ny0, a = inner_lo(top, y0)
    ny1, b = inner_hi(bot, y1)
    nx0, c = inner_lo(lef, x0)
    nx1, e = inner_hi(rig, x1)
    return [nx0, ny0, nx1 - nx0, ny1 - ny0], (a, b, c, e)


samples = []
for f, e in edits.items():
    s = draft[f]
    g = gray(d / "images" / f)
    dele = set(e.get("del", []))
    fields = []
    for i, fld in enumerate(s["fields"]):
        if i in dele:
            continue
        fld = dict(fld)
        fld["kind"] = e.get("kind", {}).get(str(i), "paren" if fld["kind"] == "bracket" else fld["kind"])
        if str(i) in e.get("set", {}):
            fld["rect"] = e["set"][str(i)]
        if i in e.get("vert", []) or e.get("allvert"):
            fld["vertical"] = True
        if i in e.get("opt", []):
            fld["optional"] = True
        fields.append(fld)
    for a in e.get("add", []):
        rect = a["rect"]
        if a.get("snap"):
            rect, ok = snap(g, rect)
            if not all(ok):
                print(f"{f}: 線が見つからない辺あり {a['rect']} -> {rect} {ok}")
        fld = {"rect": rect, "vertical": a.get("vertical", False), "kind": a["kind"]}
        if a.get("optional"):
            fld["optional"] = True
        fields.append(fld)
    samples.append({"file": f, "layout": s["layout"], "strip": False, "fields": fields})

json.dump({"samples": samples}, open(d / "labels.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(samples), "pages,", sum(len(s["fields"]) for s in samples), "fields")
