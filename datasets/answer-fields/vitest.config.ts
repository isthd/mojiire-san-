// 回答欄のデータセット評価（npm run eval:fields）専用。ふだんの npm test には含めない（画像が多く時間がかかるため）
import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'node',
    include: ['datasets/answer-fields/eval.test.ts'],
    testTimeout: 600000,
    hookTimeout: 600000,
  },
});
