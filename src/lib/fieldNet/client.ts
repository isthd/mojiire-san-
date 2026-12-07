// 解答欄検出 AI の呼び出し口。Web Worker で動かし、使えない環境では画面のスレッドで動かす
import type { AnswerField, GrayImage } from '../answerFields';

let worker: Worker | null = null;
let workerBroken = false;
let seq = 0;
const pending = new Map<number, { resolve: (f: AnswerField[]) => void; reject: (e: Error) => void }>();

function getWorker(): Worker | null {
  if (workerBroken || typeof Worker === 'undefined') return null;
  if (worker) return worker;
  try {
    worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
    worker.onmessage = (e: MessageEvent<{ id: number; fields?: AnswerField[]; error?: string }>) => {
      const p = pending.get(e.data.id);
      if (!p) return;
      pending.delete(e.data.id);
      if (e.data.fields) p.resolve(e.data.fields);
      else p.reject(new Error(e.data.error ?? 'AI の計算に失敗しました'));
    };
    worker.onerror = () => {
      // 読み込めない環境：以後は画面のスレッドで計算する
      workerBroken = true;
      worker = null;
      for (const p of pending.values()) p.reject(new Error('worker'));
      pending.clear();
    };
    return worker;
  } catch {
    workerBroken = true;
    return null;
  }
}

async function onMainThread(img: GrayImage): Promise<AnswerField[]> {
  const [{ createNet, detectWithNet }, { LAYERS, DATA }] = await Promise.all([import('./detect'), import('./weights')]);
  return detectWithNet(createNet(LAYERS, DATA), img);
}

/** 画像から回答欄を AI で検出する（座標は渡した画像のもの） */
export async function detectFieldsAI(img: GrayImage): Promise<AnswerField[]> {
  const w = getWorker();
  if (!w) return onMainThread(img);
  try {
    return await new Promise<AnswerField[]>((resolve, reject) => {
      const id = ++seq;
      pending.set(id, { resolve, reject });
      const data = img.data.slice();
      w.postMessage({ id, width: img.width, height: img.height, data }, [data.buffer]);
    });
  } catch (e) {
    if (workerBroken) return onMainThread(img);
    throw e;
  }
}
