# 解答欄検出 AI（FieldNet）

プリントの画像から回答欄（囲み・下線・かっこ、縦書き・横書き）を見つける、文字入れさん専用の AI。
外部のモデルや学習済みの重みは使わず、学習データの作成から学習・アプリへの組み込みまで、すべてここで作っている。

- アプリ側の推論は `src/lib/fieldNet/`（ライブラリを使わずに TypeScript だけで計算。Web Worker で動く）
- 重みは `src/lib/fieldNet/weights.ts`（`export.py` が書き出す。手で書き換えない）
- 改行された欄（続きつき）とかっこの欄は、従来の方法（`src/lib/answerFields.ts`）の結果を使う（`merge.ts`）。
  AI はかぎかっこ（「①　　」）を学習していないため。かぎかっこの評価は `datasets/answer-fields`（`npm run eval:fields`）
- AI が動かない環境では、従来の方法だけで探す

## しくみ

1. **学習データを作る**（`synth.py`・`augment.py`・`make_dataset.py`）
   PIL で日本語のプリント（算数ドリル・解答用紙・穴埋め・表・縦書きの国語など）を描き、
   描くときに欄の位置と種類をそのまま正解として記録する。
   きれいな画像・スキャン風・写真風（斜め・影・ゆがみ・ページの曲がり・ぼけ・JPEG）に加工する。
2. **モデル**（`model.py`）
   深さ方向の畳み込みを使った小さなネットワーク（約14.5万パラメータ、重み約390KB）。
   長辺768の画像を入れると、4画素ごとに「欄の中心らしさ」「種類」「縦書きか」「上下左右の辺までの距離」を出す。
3. **学習**（`train.py`） Intel Arc（XPU）で学習。
4. **書き出し**（`export.py`） BatchNorm を畳み込みにまとめ、16ビットで `weights.ts` に書く。

## 使いかた

Python 3 と `torch numpy pillow`（学習には XPU 版の torch）が必要。Windows のフォントを使う。
出力に日本語があるので `PYTHONIOENCODING=utf-8` をつけて実行する。

```
python make_dataset.py <出力フォルダ>/train 100000 140000      # 学習データ（番号の範囲）
python make_dataset.py <出力フォルダ>/val 0 1000                # 検証データ
python train.py --data <出力フォルダ> --out runs/v1 --epochs 8   # 学習（--resume で続きから、--init で重みだけ読み込み）
python tune.py runs/v1/last.pt <比較用フォルダ>...                # しきい値の調整
python export.py runs/v1/last.pt                                 # アプリへ書き出し
```

本物のプリント（`datasets/answer-fields` と同じ形で手で正解をつけたもの）も学習に使える。
`make_real.py` が 4枚に1枚を確認用に取り分け、残りを1ページ30通りに加工して学習データにする。
本物のプリントは著作物なので、画像も学習データもリポジトリには入れない（`datasets/answer-fields/downloaded/` は git の対象外）。

```
python make_real.py <データセット> <出力フォルダ>/real_dl <出力フォルダ>/real_dl_hold 30
python train.py --data <出力フォルダ> --train_dirs real_dl,train2 --limit 20000 --init runs/v2/last.pt --out runs/v3 --epochs 1.5 --lr 1e-3 --eval_every 500
```

しきい値を変えたら、`src/lib/fieldNet/detect.ts` と `train.py` の `decode` の既定値もそろえる。

## 比べかた

- `bench_dump.py` 検証データを node から読める形にする
- `realtest/` 手で作った HTML のプリント8枚（`render.mjs` で Edge を使って画像にし、きれい・スキャン・写真風の32枚にする）
- `node --import ./ts-hooks.mjs bench_run.mjs <フォルダ>` アプリと同じ TypeScript のコードで、従来の方法と AI を両方動かす
- `bench_score.py <フォルダ>` 適合率・再現率・F1（重なり50%以上で正解）
- `bench_view.py` 結果を画像に重ねて見る／`check_ts.mjs` TS と PyTorch の出力が一致するか確かめる

## 結果（2026-12-07、しきい値 0.45・重なり 0.3）

| | 従来の方法 F1 | AI F1 |
|---|---|---|
| 手作りのプリント（32枚・368欄） | 0.700 | **0.969** |
| 　うち写真風 | 0.690 | 0.957 |
| 合成の検証データ（300枚・2774欄） | 0.565 | **0.952** |
| 　うち写真風 | 0.377 | 0.917 |

アプリと同じ方法（AI ＋ 従来の方法の確かな欄、`bench_score.py` の app）では、手作りのプリントで F1 0.983（写真風 0.984）、合成の検証データで 0.948。

1枚あたり約0.8秒（パソコン、Web Worker で動くので画面は止まらない）。

学習の経過：本番の学習（4万枚）を10000ステップ → 第2版データ（3万枚、2段組・細かい文字・ページの曲がりを追加）を足して 11666 ステップ追加学習。
→ 第3版：本物のドリル166ページ（30通りに加工して4980枚）と第2版データを合わせた2万枚で 2000 ステップ追加学習（best.pt）。
取り分けた本物のドリル52ページ（726欄）で、アプリと同じ方法の検出率 80.6%→93.3%、適合率 56.9%→79.7%。
`datasets/answer-fields` では検出率 97.4%・適合率 98.9%（第2版は 97.5%・97.9%）。
