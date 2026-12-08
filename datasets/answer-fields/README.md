# 回答欄の検出データセット

「回答欄」ボタンの自動認識（`src/lib/answerFields.ts`）を評価し、取りこぼしを見つけて直すためのデータセットです。

```
datasets/answer-fields/
├── images/          評価に使う画像（real-*.jpg は実際の写真、syn-*.jpg は generate.py で作った画像）
├── labels.json      正解（画像ごとの回答欄の位置）
├── generate.py      syn-*.jpg と、その正解を作り直す
├── eval.test.ts     検出して正解と比べ、種類ごとの検出率と誤検出の数を表にする
├── visualize.py     正解（緑）と検出結果（赤）を重ねた画像を out/ に作る
└── out/             評価の結果（git には入れない）
```

## 使い方

```sh
npm run eval:fields                          # アプリと同じ方法（解答欄検出 AI ＋ 従来の方法）で評価。表が出て、out/predictions.json ができる
FIELDS_DETECTOR=rule npm run eval:fields     # 従来の方法（answerFields.ts）だけで評価
python3 datasets/answer-fields/visualize.py  # 重ねた画像を out/ に作る（ファイル名を渡すとその画像だけ）
npm run dataset:fields                       # syn-*.jpg を作り直す（Python 3・Pillow・numpy・IPAフォントが必要）
```

`npm test` には入っていません（画像が多く時間がかかるため）。検出の処理を変えたら `npm run eval:fields` も通してください。
評価は「正解の欄の半分以上を覆い、検出した欄の 4 割以上が正解の欄にあり、縦書き・横書きの向きも同じ」なら一致とみなします。

## うまく見つからない欄を足すには

1. **実際の写真**：`images/real-NNN.jpg` として置き、`labels.json` に正解を書く（長辺 1600px 以下にする）。
   `generate.py` で作り直しても `real-` の正解は消えません。
2. **作る画像**：`generate.py` に、その形の欄を描く処理を足す（縦書きは `vertical_page`、横書きは `horizontal_page`）。
3. `npm run eval:fields` で見のがしを確かめ、`answerFields.ts` を直す。
4. 調整しすぎていないか、別の乱数で作った画像でも確かめる：

```sh
mkdir -p /tmp/heldout && echo '{"samples":[]}' > /tmp/heldout/labels.json
python3 datasets/answer-fields/generate.py --seed 2 --count 60 --out /tmp/heldout
FIELDS_DATASET=/tmp/heldout npm run eval:fields
```

## 正解（labels.json）の書き方

```json
{ "file": "real-001.jpg", "layout": "vertical", "strip": true,
  "fields": [ { "rect": [63, 446, 26, 181], "vertical": true, "kind": "kagi" } ] }
```

- `rect`：文字を書ける範囲 `[x, y, 幅, 高さ]`（かっこ・枠の内側。①などの番号は含めない）
- `kind`：`kagi`（「　」）・`paren`（（　））・`shell`（〔　〕）・`box`（枠）・`underline`（下線）・`sheet`（解答用紙のマス）
- `optional: true`：見つけても見つけなくても数えない（閉じかっこが写っていない、画像の端で切れている欄など）
- 回答欄でないもの（「会話」のような文字入りのかっこ、(1) の番号、傍線）は書かない。見つけたら誤検出として数える

## 作る画像の中身

- 縦書き（国語のプリント）：本文の列に「①　　」（番号つき・なし）、︵　︶、縦長の枠、文字入りの「　」、傍線
- 横書き：「①　　」、（　）、〔　〕、下線、枠、文字入りの「　」、(1) の番号、解答用紙の表
- かぎかっこの形：フォントの字形、足の短い ⊓ 形（教科書の書体）、片足の長い形
- 写真らしさ：傾き（±2.5°）、明るさむら・影、机の写り込み、ぼけ、ざらつき、JPEG、細い切り抜き、縮小（長辺 900〜1600px）

## アプリと同じ方法の結果（2026-12-08）

アプリは解答欄検出 AI（`src/lib/fieldNet/`、作り方は `ai/answer-field/README.md`）で探し、
従来の方法の結果のうち確かなもの（改行された欄・かっこの欄）を合わせている（`src/lib/fieldNet/merge.ts`）。

| | 従来の方法だけ | AI だけ | アプリ（AI ＋ 従来の方法） |
| --- | --- | --- | --- |
| 「　」縦書き | 97.4% | 52.4% | 98.6% |
| 「　」横書き | 87.9% | 43.2% | 93.9% |
| （　）縦書き | | 58.5% | 100.0% |
| 合計 | 89.9% | 64.4% | 97.5% |
| 適合率 | 99.3% | 94.6% | 97.9% |

AI はかぎかっこを学習していないので、かぎかっこは従来の方法に頼っている。

## 従来の方法の結果（2026-11-30）

| 種類 | 直す前 | 今 |
| --- | --- | --- |
| 「　」縦書き | 7.0% | 97.4% |
| 「　」横書き | 2.9% | 87.9% |
| 下線 | 35.6% | 63.6% |
| 合計 | 33.7% | 89.9% |
| 適合率（誤検出でない割合） | 96.9% | 99.3% |

別の乱数（`--seed 2`、60枚）でも、合計 36.8% → 91.7%、適合率 93.3% → 98.9%。

まだ弱いところ：

- 縦書きの文中の小さな縦長の枠（□）：約50%。上下の辺が短く、罫線として拾えない
- 文字がとても小さく写った写真（1文字が 15px 未満）のかぎかっこ
