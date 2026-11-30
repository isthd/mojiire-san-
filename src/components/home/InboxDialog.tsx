// 「受け取りフォルダ」の設定ダイアログ。
// パソコン（Chrome / Edge）：iCloud Drive などのフォルダを選ぶと、新しいプリントが入るたびに自動で取り込み、
//   同じフォルダの中の「文字入れさん」フォルダへ書き込む（編集すると自動で上書き）
// スマホ・iPad：フォルダを見ておけないので、「確認する」を押してフォルダを選ぶと、新しいプリントだけ取り込む
import { FolderInput, FolderOpen, Pause, RefreshCw, Upload } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { OUTPUT_DIR } from '../../lib/inboxScan';
import { pickDirectory, type DirHandle } from '../../storage/fsAccess';
import { ACCEPT_ATTR } from '../../storage/imageImport';
import { checkInbox, checkPickedFiles, countPrintsIn, resumeInbox, setInboxFolder, stopInbox, useInbox } from '../../storage/inbox';
import { supportsDirectoryInput } from '../../storage/inputFiles';
import { toast } from '../../store/toastStore';
import { Button, Modal } from '../ui/primitives';

function dateTime(t: number): string {
  const d = new Date(t);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/**
 * スマホ・iPad：フォルダ（選べない端末ではファイル）を選んでもらい、新しいプリントだけ取り込む。
 * 選ぶ画面はボタンを押した直後にしか開けないので、open はボタンの onClick から呼ぶこと。
 */
export function usePickedCheck(onDone?: (importedAny: boolean) => void): { input: ReactNode; open: () => void; folder: boolean } {
  const ref = useRef<HTMLInputElement>(null);
  const [folder] = useState(supportsDirectoryInput);
  const run = async (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (!files.length) return;
    try {
      const r = await checkPickedFiles(files);
      const n = r.imported.length;
      if (n) toast(n === 1 ? `新しいプリント「${r.imported[0]}」を取り込みました` : `新しいプリントを${n}件取り込みました`);
      else if (r.skipped) toast('新しいプリントはありませんでした（すべて取り込み済み）');
      else if (!r.failed.length && !r.heic) toast('プリント（写真・PDF）が見つかりませんでした', 'error');
      if (r.failed.length) toast(`読み込めなかったものがあります：${r.failed.join('、')}`, 'error');
      if (r.heic) toast(`HEIC 形式の写真 ${r.heic}件は読み込めません（「設定」→「カメラ」→「フォーマット」→「互換性優先」で JPEG になります）`, 'error');
      onDone?.(n > 0);
    } catch (e) {
      console.error(e);
      toast('読み込みに失敗しました', 'error');
    }
  };
  const input = (
    <input
      ref={(el) => {
        ref.current = el;
        if (folder) el?.setAttribute('webkitdirectory', '');
      }}
      type="file"
      multiple
      // フォルダを選ぶときに種類をしぼると、iPhone ではフォルダを選べないことがある
      accept={folder ? undefined : ACCEPT_ATTR}
      hidden
      onChange={(e) => {
        void run(e.target.files);
        e.target.value = '';
      }}
    />
  );
  return { input, open: () => ref.current?.click(), folder };
}

function timeLabel(t: number | null): string {
  if (!t) return 'まだ確認していません';
  const d = new Date(t);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')} に確認しました`;
}

export function InboxDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { status, dirName, activity, lastChecked, heic, picked: lastPicked } = useInbox();
  /** フォルダを選んだあと、いま入っているものを取り込むか聞いているところ */
  const [picked, setPicked] = useState<{ dir: DirHandle; count: number } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const phone = usePickedCheck((any) => any && onClose());

  useEffect(() => {
    if (!open) {
      setPicked(null);
      setBusy(null);
    }
  }, [open]);

  const choose = async () => {
    try {
      const dir = await pickDirectory('readwrite');
      if (!dir) return;
      setBusy('フォルダを確認中…');
      const count = await countPrintsIn(dir);
      setBusy(null);
      if (count) setPicked({ dir, count });
      else await start(dir, false);
    } catch (e) {
      console.error(e);
      setBusy(null);
      toast(
        e instanceof DOMException && e.name === 'NotAllowedError'
          ? 'このフォルダは使えません。別のフォルダを選んでください'
          : 'フォルダを開けませんでした',
        'error',
      );
    }
  };

  const start = async (dir: DirHandle, includeExisting: boolean) => {
    setBusy('準備中…');
    try {
      await setInboxFolder(dir, includeExisting);
      setPicked(null);
      toast(`「${dir.name}」を受け取りフォルダにしました`);
    } catch (e) {
      console.error(e);
      toast('フォルダへの読み書きが許可されませんでした', 'error');
    } finally {
      setBusy(null);
    }
  };

  const resume = async () => {
    if (!(await resumeInbox())) toast('フォルダを使う許可がもらえませんでした', 'error');
  };

  const footer = (() => {
    if (status === 'unsupported') {
      return (
        <>
          {lastPicked && (
            <Button onClick={() => void stopInbox()} disabled={!!activity}>
              やめる
            </Button>
          )}
          <Button variant="primary" onClick={phone.open} disabled={!!activity}>
            {phone.folder ? <FolderOpen size={18} /> : <Upload size={18} />} {phone.folder ? 'フォルダを選んで確認' : 'ファイルを選ぶ'}
          </Button>
        </>
      );
    }
    if (picked) {
      return (
        <>
          <Button onClick={() => void start(picked.dir, true)} disabled={!!busy}>
            今ある{picked.count}件も取り込む
          </Button>
          <Button variant="primary" onClick={() => void start(picked.dir, false)} disabled={!!busy}>
            これから入るものだけ
          </Button>
        </>
      );
    }
    if (status === 'off') {
      return (
        <Button variant="primary" onClick={() => void choose()} disabled={!!busy}>
          <FolderOpen size={18} /> フォルダを選ぶ
        </Button>
      );
    }
    return (
      <>
        <Button onClick={() => void choose()} disabled={!!busy}>
          <FolderOpen size={18} /> 別のフォルダ
        </Button>
        {status === 'watching' ? (
          <Button variant="primary" onClick={() => void checkInbox()} disabled={!!busy || !!activity}>
            <RefreshCw size={18} /> 今すぐ確認
          </Button>
        ) : status === 'paused' ? (
          <Button variant="primary" onClick={() => void resume()} disabled={!!busy}>
            <FolderInput size={18} /> 再開する
          </Button>
        ) : null}
      </>
    );
  })();

  return (
    <Modal open={open} title="受け取りフォルダ（自動で取り込む）" onClose={onClose} footer={footer}>
      <div className="space-y-3 text-[14px] leading-relaxed text-neutral-700">
        {status === 'unsupported' ? (
          phone.folder ? (
            <>
              <p>
                <b>iCloud Drive</b> などの、プリントの写真・PDF を入れているフォルダを選ぶと、<b>まだ取り込んでいないプリントだけ</b>を取り込んで、名前と教科をつけます。
              </p>
              <ol className="list-decimal space-y-1 pl-5">
                <li>「フォルダを選んで確認」を押す</li>
                <li>「ブラウズ」→「iCloud Drive」→ 受け取りフォルダを開いて、右上の「開く」</li>
              </ol>
              {lastPicked && (
                <p className="rounded-xl bg-neutral-100 px-3 py-2 text-[13px]">
                  前回：{lastPicked.name ? `「${lastPicked.name}」` : 'ファイルを選んで'}確認（{dateTime(lastPicked.at)}）。ホーム画面の「新しいプリントを確認」からも確認できます
                </p>
              )}
              <ul className="list-disc space-y-1 pl-5 text-[13px] text-neutral-500">
                <li>スマホのブラウザは自分でフォルダを見に行けないため、確認のたびにフォルダを選びます（パソコンの Chrome・Edge なら自動）</li>
                <li>フォルダの中のファイル1つが1つのプリント、中のフォルダに入れた写真はまとめて1つのプリントになります</li>
                <li>写真アプリの写真は、共有 →「"ファイル"に保存」で受け取りフォルダへ入れられます</li>
              </ul>
            </>
          ) : (
            <>
              <p>
                この端末のブラウザではフォルダを選べないため、プリントを入れている <b>iCloud Drive</b> などのフォルダの写真・PDF をまとめて選んでください。
                <b>まだ取り込んでいないものだけ</b>を1つずつプリントとして取り込みます。
              </p>
              <ol className="list-decimal space-y-1 pl-5">
                <li>「ファイルを選ぶ」→（メニューが出たら「ファイルを選択」）→ 受け取りフォルダを開く</li>
                <li>右上の「選択」→ 写真・PDF をすべて選んで「開く」</li>
              </ol>
              <p className="text-[13px] text-neutral-500">iOS 18.4 以降にすると、フォルダごと選べるようになります。</p>
            </>
          )
        ) : picked ? (
          <>
            <p>
              「<b>{picked.dir.name}</b>」には、プリントが <b>{picked.count}件</b> 入っています。
            </p>
            <p>今入っているものも取り込みますか？ 「これから入るものだけ」にすると、このあと入れたプリントだけを取り込みます。</p>
          </>
        ) : status === 'off' ? (
          <>
            <p>
              <b>iCloud Drive</b> や <b>OneDrive</b> の中の、プリントの写真・PDF を入れるフォルダを選んでください。
              文字入れさんを開いている間、<b>新しいプリントが入ると自動で取り込み</b>、名前と教科をつけます。
            </p>
            <ul className="list-disc space-y-1 pl-5">
              <li>フォルダの中のファイル1つが1つのプリントになります（フォルダに入れた写真は、まとめて1つのプリントに）</li>
              <li>
                取り込んだプリントは、同じフォルダの中の「<b>{OUTPUT_DIR}</b>」フォルダに保存され、書き込むたびに自動で上書きされます。iCloud Drive
                で同期して、ほかの端末でも開けます
              </li>
              <li>iPhone で撮った写真は、ファイルアプリでこのフォルダに保存するだけで取り込まれます</li>
            </ul>
          </>
        ) : (
          <>
            <div className="rounded-xl bg-neutral-100 px-3 py-2.5">
              <p className="font-semibold text-neutral-900">「{dirName}」</p>
              <p className="text-[13px]">
                {status === 'watching'
                  ? activity ?? `新しいプリントを待っています · ${timeLabel(lastChecked)}`
                  : status === 'paused'
                    ? 'お休み中です。「再開する」を押して、フォルダを使うのを許可してください'
                    : 'フォルダが見つかりません。移動・削除したときは「別のフォルダ」で選び直してください'}
              </p>
            </div>
            <p>
              新しいプリントが入ると自動で取り込み、「{dirName}/{OUTPUT_DIR}」に保存します。取り込んだプリントは、書き込むたびに自動で上書きされます。
            </p>
            {status === 'paused' && (
              <p className="text-[13px] text-neutral-500">
                ブラウザを開き直すと、フォルダを使う許可がもう一度必要になります。許可するときに「毎回許可する」を選ぶと、次からは自動で再開します。
              </p>
            )}
            {heic > 0 && (
              <p className="rounded-xl bg-amber-50 px-3 py-2 text-[13px] text-amber-900">
                読み込めない HEIC 形式の写真が {heic}件 あります。iPhone の「設定」→「カメラ」→「フォーマット」を「互換性優先」にすると JPEG で保存されます。
              </p>
            )}
            <button type="button" className="inline-flex items-center gap-1 text-[13px] text-[#0a84ff] underline" onClick={() => void stopInbox()} disabled={!!busy}>
              <Pause size={14} aria-hidden /> 受け取りフォルダをやめる
            </button>
          </>
        )}
        {(busy || (status === 'unsupported' && activity)) && (
          <p className="rounded-xl bg-neutral-100 px-3 py-2 text-center font-medium" role="status">
            {busy ?? activity}
          </p>
        )}
      </div>
      {phone.input}
    </Modal>
  );
}

/** ホーム画面に出す、受け取りフォルダの状態（使っていないときは出さない） */
export function InboxStatusLine({ onOpen, className, style }: { onOpen: () => void; className?: string; style?: React.CSSProperties }) {
  const { status, dirName, activity, picked } = useInbox();
  const phone = usePickedCheck();
  if (status === 'off') return null;
  // スマホ・iPad：前に確認したことがあれば「新しいプリントを確認」（押すとすぐフォルダを選ぶ画面）
  if (status === 'unsupported') {
    if (!picked && !activity) return null;
    return (
      <>
        <button type="button" onClick={phone.open} disabled={!!activity} className={className} style={style}>
          <RefreshCw size={15} className={activity ? 'shrink-0 animate-spin' : 'shrink-0'} aria-hidden />
          <span className="truncate">
            {activity ?? `${picked?.name ? `「${picked.name}」の` : ''}新しいプリントを確認（前回 ${dateTime(picked!.at)}）`}
          </span>
        </button>
        {phone.input}
      </>
    );
  }
  const text =
    status === 'watching'
      ? activity ?? `「${dirName}」に入ったプリントを自動で取り込みます`
      : status === 'paused'
        ? `「${dirName}」の自動取り込みはお休み中（タップして再開）`
        : `受け取りフォルダ「${dirName}」が見つかりません`;
  return (
    <button
      type="button"
      onClick={() => (status === 'paused' ? void resumeInbox().then((ok) => !ok && onOpen()) : onOpen())}
      className={className}
      style={style}
    >
      {status === 'watching' && activity ? <RefreshCw size={15} className="shrink-0 animate-spin" aria-hidden /> : <FolderInput size={15} className="shrink-0" aria-hidden />}
      <span className="truncate">{text}</span>
    </button>
  );
}
