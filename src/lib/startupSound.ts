// 起動時のロゴの音（「ピコン」＋「シャラン」）。音のファイルは使わず Web Audio で合成する。
// ブラウザは、画面に触れる前の音を止めることがある（iPad の Safari など）。
// そのときは、開いてから少しの間だけ、最初に触れたときに鳴らす。

/** 「シャラン」が鳴り始める時刻（秒）。ロゴの光が走るタイミングと合わせる（index.css の splash-*） */
const SHARAN_AT = 0.72;
/** 音の全体の長さ（秒）。余韻が消えるまで */
export const STARTUP_SOUND_LENGTH = 3;
/** 音が止められたとき、最初に触れるのを待つ時間（ミリ秒） */
const WAIT_FOR_TOUCH = 8000;

/** 鐘のような音を1つ鳴らす */
function bell(ctx: BaseAudioContext, out: AudioNode, at: number, freq: number, gain: number, decay: number, pan = 0) {
  const panner = ctx.createStereoPanner();
  panner.pan.value = pan;
  panner.connect(out);
  // [倍音の比率, 大きさ, 余韻の長さ]。高い倍音ほど早く消えると、澄んだ鈴の音になる
  for (const [ratio, level, length] of [
    [1, 1, 1],
    [2.76, 0.28, 0.45],
    [5.4, 0.1, 0.2],
  ]) {
    if (freq * ratio > 16000) continue;
    const osc = ctx.createOscillator();
    const env = ctx.createGain();
    const end = at + decay * length;
    osc.frequency.value = freq * ratio;
    env.gain.setValueAtTime(0, at);
    env.gain.linearRampToValueAtTime(gain * level, at + 0.004);
    env.gain.exponentialRampToValueAtTime(0.0001, end);
    osc.connect(env).connect(panner);
    osc.start(at);
    osc.stop(end + 0.02);
  }
}

/** t0（秒）から起動音を鳴らす予約をする */
export function scheduleStartupSound(ctx: BaseAudioContext, t0: number) {
  const master = ctx.createGain();
  master.gain.value = 1.1;
  master.connect(ctx.destination);

  // うすい残響（減っていくノイズを響きとして使う）
  const length = Math.floor(ctx.sampleRate * 1.4);
  const impulse = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let c = 0; c < 2; c++) {
    const d = impulse.getChannelData(c);
    for (let i = 0; i < length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / length) ** 3;
  }
  const reverb = ctx.createConvolver();
  reverb.buffer = impulse;
  const wet = ctx.createGain();
  wet.gain.value = 0.25;
  reverb.connect(wet).connect(master);

  const bus = ctx.createGain();
  bus.connect(master);
  bus.connect(reverb);

  // ピコン：ロゴが弾んで出る（ミ → シ）
  bell(ctx, bus, t0 + 0.06, 1318.5, 0.22, 0.28);
  bell(ctx, bus, t0 + 0.15, 1975.5, 0.26, 0.75);

  // シャラン：光が左から右へ走る（高い音へかけ上がる）
  const notes = [1318.5, 1661.2, 1975.5, 2489, 2637, 3322.4, 3951];
  notes.forEach((f, i) => {
    const last = i === notes.length - 1;
    bell(ctx, bus, t0 + SHARAN_AT + i * 0.045, f, 0.13 - i * 0.008, last ? 1.5 : 1.1, -0.6 + (i * 1.2) / (notes.length - 1));
  });
}

let started = false;

/** 起動音を鳴らす（1回の起動で一度だけ） */
export function playStartupSound() {
  if (started || typeof AudioContext === 'undefined') return;
  started = true;

  let ctx: AudioContext;
  try {
    ctx = new AudioContext();
  } catch {
    return; // 音が出せない環境では、ロゴだけを出す
  }
  // iPad / iPhone：ほかのアプリの音楽を止めず、消音モードにも従う
  const session = (navigator as unknown as { audioSession?: { type: string } }).audioSession;

  const events = ['pointerup', 'click', 'keydown'] as const;
  let done = false;
  const stopWaiting = () => {
    clearTimeout(giveUp);
    for (const e of events) window.removeEventListener(e, tryPlay, true);
  };
  const finish = () => {
    if (session) session.type = 'auto';
    void ctx.close().catch(() => {});
  };
  const play = () => {
    if (done || ctx.state !== 'running') return;
    done = true;
    stopWaiting();
    scheduleStartupSound(ctx, ctx.currentTime + 0.02);
    setTimeout(finish, STARTUP_SOUND_LENGTH * 1000 + 200);
  };
  const tryPlay = () => {
    ctx.resume().then(play, () => {});
  };
  const giveUp = setTimeout(() => {
    if (done) return;
    done = true;
    stopWaiting();
    finish();
  }, WAIT_FOR_TOUCH);

  if (session) session.type = 'ambient';
  for (const e of events) window.addEventListener(e, tryPlay, true);
  tryPlay();
}
