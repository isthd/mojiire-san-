// 解答欄検出 AI を画面の処理とは別のスレッドで動かす（計算中も画面が固まらないように）
import { createNet, detectWithNet } from './detect';
import { DATA, LAYERS } from './weights';

interface Request {
  id: number;
  width: number;
  height: number;
  data: Uint8Array;
}

self.onmessage = (e: MessageEvent<Request>) => {
  const { id, width, height, data } = e.data;
  try {
    const net = createNet(LAYERS, DATA);
    const fields = detectWithNet(net, { width, height, data });
    self.postMessage({ id, fields });
  } catch (err) {
    self.postMessage({ id, error: err instanceof Error ? err.message : String(err) });
  }
};
