// AI の検出結果に、従来の方法（罫線の解析）でしか分からない「改行された欄（続きつき）」を合わせる
import type { AnswerField } from '../answerFields';

type Rect = { x: number; y: number; width: number; height: number };

/** a の面積のうち b と重なる割合 */
function coverOf(a: Rect, b: Rect): number {
  const iw = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
  const ih = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
  if (iw <= 0 || ih <= 0) return 0;
  return (iw * ih) / Math.max(1, a.width * a.height);
}

/**
 * AI の欄 ai を、従来の方法の確かな欄 sure で置き換えてよいか（同じ欄か）。
 * - ai の大半が sure の中にある：sure が ai を含んでいるので置き換えてよい
 * - sure の大半が ai の中にある：ai が sure と同じくらいの大きさのときだけ。
 *   大きな ai の中に小さな sure が入っているだけ（大きな欄の中の小さなかっこ候補など）では、ai を消さない
 */
function same(ai: Rect, sure: Rect): boolean {
  if (coverOf(ai, sure) > 0.5) return true;
  return coverOf(sure, ai) > 0.5 && coverOf(ai, sure) > 0.3;
}

/**
 * AI の結果に、従来の方法の結果のうち確かなものを合わせる。
 * - 改行された欄（next つき）：AI では分からないので、重なる AI の欄を置き換える
 * - かっこの欄：従来の方法は開きかっこと閉じかっこの組と間の空白を確かめているので確か。
 *   AI が見のがしやすい「①　　」のようなかぎかっこもあるため、重なる AI の欄を置き換える
 */
export function mergeWrapped(ai: AnswerField[], rule: AnswerField[]): AnswerField[] {
  const sure = rule.filter((f) => f.next || f.kind === 'bracket');
  if (!sure.length) return ai;
  const rest = ai.filter((f) => !sure.some((w) => same(f, w) || (w.next && same(f, w.next))));
  return [...rest, ...sure];
}
