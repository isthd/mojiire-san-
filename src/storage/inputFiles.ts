// 読み込むファイルを「パス付きの一覧」にそろえる（フォルダ選択・ファイル選択・ドラッグ＆ドロップ）。
import { walkDirectory, type DirHandle } from './fsAccess';
import type { InputFile } from './projectFolder';

export async function fromDirectory(dir: DirHandle): Promise<InputFile[]> {
  return (await walkDirectory(dir)).map((f) => ({ path: f.path, data: f.file }));
}

export function fromFileList(list: FileList | File[] | null | undefined): InputFile[] {
  return Array.from(list ?? []).map((f) => ({ path: f.webkitRelativePath || f.name, data: f }));
}

interface Entry {
  isFile: boolean;
  isDirectory: boolean;
  name: string;
  fullPath: string;
  file?(ok: (f: File) => void, ng: (e: unknown) => void): void;
  createReader?(): { readEntries(ok: (e: Entry[]) => void, ng: (e: unknown) => void): void };
}

async function walkEntry(entry: Entry, out: InputFile[]): Promise<void> {
  const path = entry.fullPath.replace(/^\/+/, '') || entry.name;
  if (entry.isFile && entry.file) {
    out.push({ path, data: await new Promise<File>((ok, ng) => entry.file!(ok, ng)) });
    return;
  }
  if (entry.isDirectory && entry.createReader) {
    const reader = entry.createReader();
    // readEntries は一度に最大100件ほどしか返さないので、空になるまで繰り返す
    for (;;) {
      const batch = await new Promise<Entry[]>((ok, ng) => reader.readEntries(ok, ng));
      if (!batch.length) break;
      for (const e of batch) await walkEntry(e, out);
    }
  }
}

/** ドロップされたもの（フォルダを含む）。フォルダが含まれていなければ null */
export async function fromDrop(dt: DataTransfer): Promise<InputFile[] | null> {
  const entries = Array.from(dt.items)
    .map((i) => (i as unknown as { webkitGetAsEntry?: () => Entry | null }).webkitGetAsEntry?.() ?? null)
    .filter((e): e is Entry => e !== null);
  if (!entries.some((e) => e.isDirectory)) return null;
  const out: InputFile[] = [];
  for (const e of entries) await walkEntry(e, out);
  return out;
}

/**
 * iPhone / iPad の版（18.4 → 18.04）。iPhone / iPad でなければ null、版が分からなければ 0。
 * iPad の Safari はパソコン向けの表示（Macintosh）を名乗るので、指で触れるかどうかで見分ける。
 */
export function iosVersion(ua: string, maxTouchPoints: number): number | null {
  const ios = /iP(ad|hone|od)/.test(ua) || (ua.includes('Macintosh') && maxTouchPoints > 1);
  if (!ios) return null;
  const m = /OS (\d+)[_.](\d+)/.exec(ua) ?? /Version\/(\d+)\.(\d+)/.exec(ua);
  return m ? Number(m[1]) + Number(m[2]) / 100 : 0;
}

/**
 * フォルダ選択の <input webkitdirectory> が使えるか。
 * iPhone / iPad は iOS 18.4 から使える（それより前はフォルダを選べない）
 */
export function supportsDirectoryInput(): boolean {
  const v = iosVersion(navigator.userAgent, navigator.maxTouchPoints);
  if (v !== null) return v >= 18.04;
  return 'webkitdirectory' in document.createElement('input');
}
