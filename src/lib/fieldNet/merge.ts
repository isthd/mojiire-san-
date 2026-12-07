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

function same(a: Rect, b: Rect): boolean {
  return coverOf(a, b) > 0.5 || coverOf(b, a) > 0.5;
}

/**
 * 従来の方法で見つかった改行された欄（next つき）があれば、それと重なる AI の欄を置き換える。
 * それ以外は AI の結果をそのまま使う
 */
export function mergeWrapped(ai: AnswerField[], rule: AnswerField[]): AnswerField[] {
  const wrapped = rule.filter((f) => f.next);
  if (!wrapped.length) return ai;
  const rest = ai.filter((f) => !wrapped.some((w) => same(f, w) || (w.next && same(f, w.next))));
  return [...rest, ...wrapped];
}
