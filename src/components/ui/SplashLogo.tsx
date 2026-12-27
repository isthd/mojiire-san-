// アプリを開いたときに一度だけ出る、短いロゴの演出（約2秒・音つき）。タップするとすぐ閉じる。
// 動きは index.css の splash-*、音は lib/startupSound.ts。
import { useEffect, useState } from 'react';
import { playStartupSound } from '../../lib/startupSound';
import { useSettings } from '../../store/settingsStore';
import { cx } from './primitives';

const SHOWN_KEY = 'mojiire-splash-shown';
/** 消え始めるまでの時間・消えるのにかかる時間（ミリ秒） */
const HOLD = 1900;
const FADE = 320;

/** 開いたときだけ出す。再読み込み（アプリの自動更新を含む）や、裏のタブで開いたときは出さない */
function shouldShow(): boolean {
  if (useSettings.getState().app.splash === 'off' || document.visibilityState !== 'visible') return false;
  try {
    return sessionStorage.getItem(SHOWN_KEY) === null;
  } catch {
    return true;
  }
}

export function SplashLogo() {
  const [phase, setPhase] = useState<'show' | 'leave' | 'done'>(() => (shouldShow() ? 'show' : 'done'));

  useEffect(() => {
    if (phase === 'done') return;
    if (phase === 'leave') {
      const t = setTimeout(() => setPhase('done'), FADE);
      return () => clearTimeout(t);
    }
    try {
      sessionStorage.setItem(SHOWN_KEY, '1');
    } catch {
      /* 記録できなくても、次の再読み込みでまた出るだけ */
    }
    if (useSettings.getState().app.splash === 'sound') playStartupSound();
    const t = setTimeout(() => setPhase('leave'), HOLD);
    return () => clearTimeout(t);
  }, [phase]);

  if (phase === 'done') return null;
  return (
    <div className={cx('splash', phase === 'leave' && 'splash-leave')} aria-hidden="true" onClick={() => setPhase('leave')}>
      <div className="splash-stage">
        <span className="splash-ring" />
        <svg className="splash-icon" viewBox="0 0 512 512">
          <defs>
            <linearGradient id="splash-blue" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#3aa0ff" />
              <stop offset="1" stopColor="#0a6fe8" />
            </linearGradient>
            <linearGradient id="splash-shine">
              <stop offset="0" stopColor="#fff" stopOpacity="0" />
              <stop offset="0.5" stopColor="#fff" stopOpacity="0.75" />
              <stop offset="1" stopColor="#fff" stopOpacity="0" />
            </linearGradient>
            <clipPath id="splash-clip">
              <rect width="512" height="512" rx="112" />
            </clipPath>
          </defs>
          <g clipPath="url(#splash-clip)">
            <rect width="512" height="512" fill="url(#splash-blue)" />
            <g className="splash-paper">
              <rect x="104" y="96" width="304" height="320" rx="28" fill="#fff" />
              <path d="M160 176h192M160 232h140" stroke="#c7d7ea" strokeWidth="20" strokeLinecap="round" />
            </g>
            <text className="splash-x" x="300" y="300" fontFamily="Georgia,serif" fontSize="120" fontStyle="italic" fill="#0a84ff">
              x
            </text>
            <path
              className="splash-pen"
              pathLength={1}
              d="M168 336c40-52 72-52 96-12s52 36 84-20"
              fill="none"
              stroke="#ff3b30"
              strokeWidth="22"
              strokeLinecap="round"
            />
            <g transform="rotate(20 256 256)">
              <rect className="splash-shine" x="-260" y="-160" width="190" height="840" fill="url(#splash-shine)" />
            </g>
          </g>
        </svg>
        {[1, 2, 3].map((n) => (
          <svg key={n} className={`splash-star splash-star-${n}`} viewBox="0 0 24 24">
            <path d="M12 0c1 8 4 11 12 12-8 1-11 4-12 12-1-8-4-11-12-12 8-1 11-4 12-12z" fill="currentColor" />
          </svg>
        ))}
      </div>
      <div className="splash-name">
        {[...'文字入れさん'].map((c, i) => (
          <span key={i} style={{ animationDelay: `${0.5 + i * 0.05}s` }}>
            {c}
          </span>
        ))}
      </div>
    </div>
  );
}
