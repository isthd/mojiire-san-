// 「受け取りフォルダ」（iCloud Drive などのプリントを入れるフォルダ）の中身から、
// まだ取り込んでいない新しいプリントを選ぶ（ファイルの読み書きをしない部分）。
//
//   受け取りフォルダ/
//   ├── 数学 p.12.jpg        … 1つのファイル = 1つのプリント
//   ├── 理科のまとめ/         … フォルダ = 何ページかある1つのプリント（中の画像を名前の順にページにする）
//   │   ├── 1.jpg
//   │   └── 2.jpg
//   └── 文字入れさん/         … アプリが書き込んだプロジェクトのフォルダ（取り込まない）
//       ├── 数学 p.12/
//       └── 取り込み済み.json

/** 取り込んだプリントのプロジェクトを書き込むフォルダ（受け取りフォルダの中） */
export const OUTPUT_DIR = '文字入れさん';
/** 取り込み済みのファイルの一覧（ほかのパソコンからも同じフォルダを見るときに二重に取り込まないため） */
export const MARKER_FILE = '取り込み済み.json';
export const MARKER_FORMAT = 'mojiire-san-inbox';
/** 書き込み中・同期中のファイルを読まないよう、最後の変更からこれだけ待つ */
export const SETTLE_MS = 10_000;

export interface ListedFile {
  name: string;
  size: number;
  lastModified: number;
}

export interface ListedDir {
  name: string;
  files: ListedFile[];
  /** project.json がある（文字入れさんのプロジェクトのフォルダ） */
  isProject: boolean;
}

export interface Listing {
  files: ListedFile[];
  dirs: ListedDir[];
}

export interface PlannedPrint {
  /** 名前の候補（ファイル名・フォルダ名） */
  label: string;
  /** フォルダのプリントならそのフォルダ名。直下のファイルなら null */
  dir: string | null;
  /** ページの順に並べたファイル */
  files: ListedFile[];
  /** 取り込み済みとして記録するキー */
  keys: string[];
}

const PRINT_EXT = /\.(png|jpe?g|webp|pdf)$/i;
const HEIC_EXT = /\.(heic|heif)$/i;

/** 隠しファイル・一時ファイル（Office の ~$…・iCloud の .icloud など） */
function isHidden(name: string): boolean {
  return name.startsWith('.') || name.startsWith('~$') || /\.icloud$/i.test(name);
}

export function isPrintFileName(name: string): boolean {
  return !isHidden(name) && PRINT_EXT.test(name);
}

/** iPhone の写真（HEIC）。ブラウザで読めないことが多いので知らせる */
export function isHeicFileName(name: string): boolean {
  return !isHidden(name) && HEIC_EXT.test(name);
}

/**
 * ファイルを見分けるキー。更新日時は端末や同期のしかたで変わることがあるので、パスと大きさで見分ける
 * （同じ名前で中身を入れ替えたときも、大きさが変われば新しいプリントとして取り込む）。
 */
export function fileKey(dir: string | null, f: Pick<ListedFile, 'name' | 'size'>): string {
  return `${dir ? `${dir}/` : ''}${f.name}|${f.size}`;
}

const collator = new Intl.Collator('ja', { numeric: true, sensitivity: 'base' });

/** 名前の順（「2.jpg」は「10.jpg」より前） */
export function byName(a: ListedFile, b: ListedFile): number {
  return collator.compare(a.name, b.name);
}

function stem(name: string): string {
  return name.replace(/\.[^.]+$/, '');
}

/** いまフォルダにあるもののキーすべて（次の確認で「変わっていない」かを見るため） */
export function listingKeys(listing: Listing): Set<string> {
  const out = new Set<string>();
  for (const f of listing.files) if (isPrintFileName(f.name)) out.add(fileKey(null, f));
  for (const d of usableDirs(listing)) for (const f of d.files) if (isPrintFileName(f.name)) out.add(fileKey(d.name, f));
  return out;
}

function usableDirs(listing: Listing): ListedDir[] {
  return listing.dirs.filter((d) => !d.isProject && !isHidden(d.name) && d.name !== OUTPUT_DIR);
}

/**
 * 取り込むプリントを選ぶ。
 * @param imported 取り込み済みのキー
 * @param previous 前回の確認で見えていたキー（前回から変わっていなければ、書き込みが終わったとみなす）
 */
export function planImports(listing: Listing, imported: Set<string>, previous: Set<string>, now: number): PlannedPrint[] {
  const settled = (dir: string | null, f: ListedFile) =>
    f.size > 0 && (previous.has(fileKey(dir, f)) || now - f.lastModified >= SETTLE_MS);
  const out: PlannedPrint[] = [];

  for (const f of [...listing.files].sort(byName)) {
    if (!isPrintFileName(f.name)) continue;
    const key = fileKey(null, f);
    if (imported.has(key) || !settled(null, f)) continue;
    out.push({ label: stem(f.name), dir: null, files: [f], keys: [key] });
  }

  for (const d of [...usableDirs(listing)].sort((a, b) => collator.compare(a.name, b.name))) {
    const prints = d.files.filter((f) => isPrintFileName(f.name)).sort(byName);
    const fresh = prints.filter((f) => !imported.has(fileKey(d.name, f)));
    // フォルダの中の写真がまだ届いている途中かもしれないので、全部そろって落ち着いてから取り込む
    if (!fresh.length || !prints.every((f) => settled(d.name, f))) continue;
    out.push({ label: d.name, dir: d.name, files: fresh, keys: fresh.map((f) => fileKey(d.name, f)) });
  }
  return out;
}

/** 読めない形式（HEIC）で、まだ知らせていないファイルの数 */
export function countHeic(listing: Listing): number {
  let n = listing.files.filter((f) => isHeicFileName(f.name)).length;
  for (const d of usableDirs(listing)) n += d.files.filter((f) => isHeicFileName(f.name)).length;
  return n;
}

/** 取り込み済み.json の中身からキーを読む（壊れていれば空） */
export function parseMarker(text: string | null): string[] {
  if (!text) return [];
  try {
    const data = JSON.parse(text) as { format?: string; imported?: unknown };
    if (data?.format !== MARKER_FORMAT || !Array.isArray(data.imported)) return [];
    return data.imported.filter((k): k is string => typeof k === 'string');
  } catch {
    return [];
  }
}

export function markerText(keys: Iterable<string>): string {
  return JSON.stringify({ format: MARKER_FORMAT, version: 1, imported: [...new Set(keys)].sort() }, null, 1);
}

export interface PathFile extends ListedFile {
  /** "選んだフォルダ/…/ファイル名"（<input webkitdirectory> の webkitRelativePath） */
  path: string;
}

/**
 * 選んだフォルダの中身（パス付きのファイル一覧）を、フォルダを直接読んだときと同じ形にする。
 * 2段目より深いもの（「文字入れさん」の中のプロジェクトなど）は見ない。
 * パスにフォルダ名がない（フォルダを選べずファイルを選んだ）ときは、すべて直下のファイルとして扱う。
 */
export function listingFromPaths(files: PathFile[]): { root: string | null; listing: Listing; byKey: Map<string, number> } {
  const listing: Listing = { files: [], dirs: [] };
  const byKey = new Map<string, number>();
  const dirs = new Map<string, ListedDir>();
  const hasRoot = files.length > 0 && files.every((f) => f.path.includes('/'));
  const root = hasRoot ? files[0].path.split('/')[0] : null;
  files.forEach((f, i) => {
    const parts = f.path.split('/').filter(Boolean);
    const rel = hasRoot ? parts.slice(1) : [parts.at(-1) ?? f.name];
    const item: ListedFile = { name: f.name, size: f.size, lastModified: f.lastModified };
    if (rel.length === 1) {
      listing.files.push(item);
      byKey.set(fileKey(null, item), i);
      return;
    }
    let d = dirs.get(rel[0]);
    if (!d) {
      d = { name: rel[0], files: [], isProject: false };
      dirs.set(rel[0], d);
      listing.dirs.push(d);
    }
    if (rel.length !== 2) return;
    if (rel[1] === 'project.json') d.isProject = true;
    else {
      d.files.push(item);
      byKey.set(fileKey(d.name, item), i);
    }
  });
  return { root, listing, byKey };
}

// ---- スマホとパソコンの間のやりとり ----
// スマホはフォルダへ書き込めないので、書き込んだプロジェクトを ZIP にして、共有シートの「"ファイル"に保存」で
// 受け取りフォルダの「文字入れさん」フォルダへ保存してもらう。パソコンはその ZIP を見つけたら取り込んで、
// プロジェクトのフォルダを書き直し、ZIP を消す。スマホは確認のときに「文字入れさん」の中のプロジェクトも読み込む。

export type MergeAction = 'import' | 'replace' | 'copy' | 'skip';

interface Versioned {
  updatedAt: number;
}

/** パソコン：スマホから届いた（ZIP の）プロジェクトをどう取り込むか */
export function pcMergeAction(local: Versioned | undefined, incoming: Versioned & { base?: number }): MergeAction {
  if (!local) return 'import';
  if (incoming.updatedAt === local.updatedAt) return 'skip';
  // スマホが書き込み始めた版より後に、パソコンでも書き込んでいる → どちらも消さずに両方残す
  if (local.updatedAt > (incoming.base ?? 0)) return 'copy';
  return 'replace';
}

/**
 * スマホ：受け取りフォルダにあるプロジェクトをどう取り込むか。
 * @param base スマホが最後に iCloud とそろえた版。フォルダの版がそれと違えば、パソコンで書き込まれた
 *             （両方で書き込んだときは、スマホの分は「（スマホ）」として別に残っている）ので、フォルダのものにする
 */
export function phoneMergeAction(local: Versioned | undefined, incoming: Versioned, localUnsaved: boolean, base?: number): MergeAction {
  if (!local) return 'import';
  // スマホで書き込んで、まだ iCloud に保存していないものは上書きしない（保存したあと、パソコン側で両方残す）
  if (localUnsaved || incoming.updatedAt === local.updatedAt) return 'skip';
  if (base !== undefined) return incoming.updatedAt !== base ? 'replace' : 'skip';
  return incoming.updatedAt > local.updatedAt ? 'replace' : 'skip';
}
