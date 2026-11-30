import { describe, expect, it } from 'vitest';
import { iosVersion } from './inputFiles';

describe('iosVersion', () => {
  it('iPhone の版を読む', () => {
    expect(iosVersion('Mozilla/5.0 (iPhone; CPU iPhone OS 18_4 like Mac OS X) AppleWebKit/605.1.15 Version/18.4 Mobile/15E148 Safari/604.1', 5)).toBe(18.04);
    expect(iosVersion('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile Safari/604.1', 5)).toBe(17.05);
    // iOS 26 の Safari は OS の版を 18_6 のまま名乗る
    expect(iosVersion('Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile/15E148 Safari/604.1', 5)! >= 18.04).toBe(true);
  });
  it('パソコン向けの表示の iPad は Version/ から読む', () => {
    expect(iosVersion('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.3 Safari/605.1.15', 5)).toBe(18.03);
  });
  it('Mac・Windows・Android は null', () => {
    expect(iosVersion('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.3 Safari/605.1.15', 0)).toBeNull();
    expect(iosVersion('Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36', 5)).toBeNull();
  });
});
