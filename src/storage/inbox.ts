// 「受け取りフォルダ」：iCloud Drive・OneDrive などの、プリントの写真・PDF を入れるフォルダを見ておき、
// 新しいプリントが入ったら自動で取り込む。取り込んだプリントは、同じフォルダの中の「文字入れさん」フォルダへ
// プロジェクトのフォルダとして書き込み、書き込みを編集するたびに自動で上書きする（iCloud Drive 側も自動で新しくなる）。
//
// 使えるのはフォルダを直接読み書きできるパソコンの Chrome / Edge だけ（File System Access API）。
// アプリ（タブ）を開いている間、フォルダを確認する（変更の通知が使えるブラウザではすぐ、それ以外は20秒ごと）。
// iPad / iPhone の Safari ではフォルダを見ておけないので、ファイルを選んだときに新しいものだけ取り込む。
import { create } from 'zustand';
import {
  countHeic,
  fileKey,
  isPrintFileName,
  listingFromPaths,
  listingKeys,
  MARKER_FILE,
  markerText,
  OUTPUT_DIR,
  parseMarker,
  planImports,
  type ListedFile,
  type Listing,
  type PlannedPrint,
} from '../lib/inboxScan';
import { PROJECT_FILE } from '../lib/folderLayout';
import { toast } from '../store/toastStore';
import { getKV, setKV } from './db';
import { canPickDirectory, ensurePermission, readTextAt, tryGetDir, writeFileAt, type DirHandle } from './fsAccess';
import { importPrint } from './printImport';
import { buildBundle, writeBundles } from './projectFolder';
import { onProjectChange } from './projectRepo';

const KV_DIR = 'inboxDir';
const KV_STATE = 'inboxState';
/** フォルダを確認する間隔（変更の通知が使えないブラウザ用） */
const POLL_MS = 20_000;
/** 編集してからフォルダへ上書きするまで待つ時間（続けて編集している間は何度も書かない） */
const SYNC_DELAY = 6_000;
/** 同じプリントの取り込みに何回失敗したらあきらめるか */
const MAX_FAILURES = 3;

interface Persisted {
  /** 取り込み済みのファイルのキー */
  imported: string[];
  /** 受け取りフォルダへ書き込んだプロジェクト → 「文字入れさん」フォルダの中のフォルダ名 */
  synced: Record<string, string>;
  /** 編集したが、まだフォルダへ書き込めていないプロジェクト（許可がない間など） */
  dirty: string[];
  /** スマホ・iPad：前に確認したフォルダ（フォルダを見ておけない端末で、ボタンを押して確認する） */
  picked?: PickedFolder | null;
}

export interface PickedFolder {
  /** 選んだフォルダの名前（ファイルを選んだときは null） */
  name: string | null;
  /** 確認した日時 */
  at: number;
}

export type InboxStatus =
  /** フォルダを見ておけない端末（iPad / iPhone など） */
  | 'unsupported'
  /** 受け取りフォルダを決めていない */
  | 'off'
  | 'watching'
  /** 再読み込みのあと、フォルダを使う許可をもう一度もらう必要がある */
  | 'paused'
  /** フォルダが見つからない（移動・削除された） */
  | 'missing';

interface InboxUI {
  status: InboxStatus;
  dirName: string | null;
  /** いま行っていること（取り込み中など） */
  activity: string | null;
  lastChecked: number | null;
  /** 読めない形式（HEIC）のファイルの数 */
  heic: number;
  /** プロジェクトを取り込むたびに増える（ホーム画面の一覧を読み直すため） */
  revision: number;
  /** スマホ・iPad：前に確認したフォルダ */
  picked: PickedFolder | null;
}

export const useInbox = create<InboxUI>(() => ({
  status: 'off',
  dirName: null,
  activity: null,
  lastChecked: null,
  heic: 0,
  revision: 0,
  picked: null,
}));

const set = (patch: Partial<InboxUI>) => useInbox.setState(patch);

let root: DirHandle | null = null;
let persisted: Persisted = { imported: [], synced: {}, dirty: [] };
/** 前回の確認で見えていたファイル */
let previous = new Set<string>();
const failures = new Map<string, number>();
let pollTimer: ReturnType<typeof setInterval> | null = null;
let observer: { disconnect(): void } | null = null;
let observeTimer: ReturnType<typeof setTimeout> | null = null;
const syncTimers = new Map<string, ReturnType<typeof setTimeout>>();
let initialized: Promise<void> | null = null;

/** フォルダへの読み書きは1つずつ順に行う */
let queue: Promise<unknown> = Promise.resolve();
function enqueue<T>(job: () => Promise<T>): Promise<T> {
  const p = queue.then(job, job);
  queue = p.catch(() => undefined);
  return p;
}

async function savePersisted(): Promise<void> {
  try {
    await setKV(KV_STATE, persisted);
  } catch (e) {
    console.warn('inbox state save failed', e);
  }
}

// ---- フォルダの中身を読む ----

interface ReadListing {
  listing: Listing;
  handles: Map<string, FileSystemFileHandle>;
}

async function describe(h: FileSystemFileHandle): Promise<ListedFile> {
  const f = await h.getFile();
  return { name: h.name, size: f.size, lastModified: f.lastModified };
}

async function readListing(dir: DirHandle): Promise<ReadListing> {
  const listing: Listing = { files: [], dirs: [] };
  const handles = new Map<string, FileSystemFileHandle>();
  const add = async (h: FileSystemFileHandle, parent: string | null, into: ListedFile[]) => {
    // 写真・PDF 以外は名前だけ（大きさを調べるためにファイルを開かない）
    if (!isPrintFileName(h.name)) {
      into.push({ name: h.name, size: 0, lastModified: 0 });
      return;
    }
    try {
      const f = await describe(h);
      into.push(f);
      handles.set(fileKey(parent, f), h);
    } catch (e) {
      // まだダウンロードされていない・ほかのアプリが使っているなど。次の確認でもう一度試す
      console.warn('inbox: cannot read', h.name, e);
    }
  };
  for await (const h of dir.values()) {
    if (h.kind === 'file') {
      await add(h as FileSystemFileHandle, null, listing.files);
      continue;
    }
    if (h.name === OUTPUT_DIR || h.name.startsWith('.')) {
      listing.dirs.push({ name: h.name, files: [], isProject: false });
      continue;
    }
    const files: ListedFile[] = [];
    let isProject = false;
    for await (const c of (h as DirHandle).values()) {
      if (c.kind !== 'file') continue;
      if (c.name === PROJECT_FILE) isProject = true;
      else await add(c as FileSystemFileHandle, h.name, files);
    }
    listing.dirs.push({ name: h.name, files, isProject });
  }
  return { listing, handles };
}

async function outputDir(dir: DirHandle): Promise<FileSystemDirectoryHandle> {
  return dir.getDirectoryHandle(OUTPUT_DIR, { create: true });
}

async function readMarker(dir: DirHandle): Promise<string[]> {
  const out = await tryGetDir(dir, OUTPUT_DIR);
  if (!out || out === 'file') return [];
  return parseMarker(await readTextAt(out, MARKER_FILE));
}

async function writeMarker(dir: DirHandle, keys: Iterable<string>): Promise<void> {
  await writeFileAt(await outputDir(dir), MARKER_FILE, new Blob([markerText(keys)], { type: 'application/json' }));
}

// ---- 取り込み ----

function defaultName(): string {
  const d = new Date();
  return `プリント ${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** カメラで撮った写真など、意味のないファイル名か（IMG_1234 など） */
function isGenericName(name: string): boolean {
  return !name || /^(image|photo|img|scan|dsc|pxl|写真|スキャン)[\s_\-]*[\d_\-\s]*$/i.test(name);
}

async function importPlan(dir: DirHandle, plan: PlannedPrint, handles: Map<string, FileSystemFileHandle>): Promise<void> {
  const files: File[] = [];
  for (let i = 0; i < plan.files.length; i++) {
    const h = handles.get(plan.keys[i]);
    if (!h) return; // 読めなかったファイルがある。次の確認でもう一度
    const f = await h.getFile();
    files.push(f.type ? f : new File([f], f.name, { type: /\.pdf$/i.test(f.name) ? 'application/pdf' : guessImageType(f.name) }));
  }
  const label = plan.label;
  const show = (m: string) => set({ activity: `「${label}」${m}` });
  show('を取り込み中…');
  const id = plan.keys.join('\n');
  let result: Awaited<ReturnType<typeof importPrint>>;
  try {
    result = await importPrint(files, {
      name: isGenericName(label) ? defaultName() : label,
      folderId: null,
      // フォルダのプリントは、自分でつけたフォルダ名をそのまま使う（ファイルはホームの読み込みと同じく、読み取ったタイトルにする）
      autoName: !plan.dir || isGenericName(label),
      onBusy: (m) => show(`：${m}`),
    });
  } catch (e) {
    const n = (failures.get(id) ?? 0) + 1;
    failures.set(id, n);
    console.error('inbox import failed', e);
    if (n < MAX_FAILURES) return;
    toast(`受け取りフォルダの「${label}」を取り込めませんでした`, 'error');
    result = { meta: null, failed: [], sorted: false, autoNamed: false, subject: null };
  }
  failures.delete(id);

  // 取り込めなかったもの（壊れた画像など）も、何度も試さないよう取り込み済みにする
  persisted.imported = [...new Set([...persisted.imported, ...plan.keys])];
  await savePersisted();
  if (!result.meta) {
    if (result.failed.length) toast(`受け取りフォルダの「${label}」は読み込めませんでした（PNG・JPEG・WebP・PDF に対応）`, 'error');
    await writeMarker(dir, [...persisted.imported, ...(await readMarker(dir))]);
    return;
  }
  set({ revision: useInbox.getState().revision + 1 });
  await writeProject(dir, result.meta.id);
  await writeMarker(dir, [...persisted.imported, ...(await readMarker(dir))]);
  toast(`新しいプリント「${result.meta.name}」を取り込みました${result.subject ? `（${result.subject}）` : ''}`);
}

function guessImageType(name: string): string {
  if (/\.png$/i.test(name)) return 'image/png';
  if (/\.webp$/i.test(name)) return 'image/webp';
  return 'image/jpeg';
}

// ---- 「文字入れさん」フォルダへの書き込み ----

/** プロジェクトを受け取りフォルダの「文字入れさん」フォルダへ書き込む（前に書いたものは上書き） */
async function writeProject(dir: DirHandle, projectId: string): Promise<void> {
  let bundle;
  try {
    bundle = await buildBundle(projectId, null);
  } catch {
    // 削除されたプロジェクト
    delete persisted.synced[projectId];
    persisted.dirty = persisted.dirty.filter((id) => id !== projectId);
    await savePersisted();
    return;
  }
  const out = await outputDir(dir);
  const [name] = await writeBundles(out, [bundle]);
  const before = persisted.synced[projectId];
  persisted.synced[projectId] = name;
  persisted.dirty = persisted.dirty.filter((id) => id !== projectId);
  await savePersisted();
  // 名前を変えたときは、前の名前のフォルダを消す（同じプロジェクトのものだけ）
  if (before && before !== name) {
    const old = await tryGetDir(out, before);
    if (old && old !== 'file') {
      try {
        if (JSON.parse((await readTextAt(old, PROJECT_FILE)) ?? 'null')?.id === projectId) {
          await out.removeEntry(before, { recursive: true });
        }
      } catch {
        /* 消せなくても困らない */
      }
    }
  }
}

function scheduleSync(projectId: string, delay = SYNC_DELAY): void {
  const t = syncTimers.get(projectId);
  if (t) clearTimeout(t);
  syncTimers.set(
    projectId,
    setTimeout(() => {
      syncTimers.delete(projectId);
      if (!root || useInbox.getState().status !== 'watching') return;
      const dir = root;
      void enqueue(() => writeProject(dir, projectId)).catch(handleError);
    }, delay),
  );
}

onProjectChange((projectId, change) => {
  if (!(projectId in persisted.synced)) return;
  if (change === 'delete') {
    // iCloud Drive 側のフォルダは消さない（間違えて消したときに戻せるように）。以後は上書きしない
    delete persisted.synced[projectId];
    persisted.dirty = persisted.dirty.filter((id) => id !== projectId);
    void savePersisted();
    return;
  }
  if (!persisted.dirty.includes(projectId)) {
    persisted.dirty = [...persisted.dirty, projectId];
    void savePersisted();
  }
  scheduleSync(projectId);
});

// ---- 確認の流れ ----

let scanning = false;

/** 受け取りフォルダを確認して、新しいプリントを取り込む */
export async function checkInbox(): Promise<void> {
  if (!root || scanning || useInbox.getState().status !== 'watching') return;
  scanning = true;
  const dir = root;
  try {
    await enqueue(async () => {
      const { listing, handles } = await readListing(dir);
      const imported = new Set([...persisted.imported, ...(await readMarker(dir))]);
      const plans = planImports(listing, imported, previous, Date.now());
      previous = listingKeys(listing);
      set({ heic: countHeic(listing) });
      for (const plan of plans) {
        if (root !== dir) return;
        await importPlan(dir, plan, handles);
      }
    });
    set({ lastChecked: Date.now() });
  } catch (e) {
    handleError(e);
  } finally {
    scanning = false;
    set({ activity: null });
  }
}

function handleError(e: unknown): void {
  const name = e instanceof DOMException ? e.name : '';
  if (name === 'NotAllowedError' || name === 'SecurityError') {
    stopTimers();
    set({ status: 'paused', activity: null });
  } else if (name === 'NotFoundError') {
    stopTimers();
    set({ status: 'missing', activity: null });
  } else {
    console.error('inbox error', e);
  }
}

function stopTimers(): void {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = null;
  observer?.disconnect();
  observer = null;
  if (observeTimer) clearTimeout(observeTimer);
  observeTimer = null;
}

const checkIfVisible = () => {
  if (document.visibilityState === 'visible') void checkInbox();
};

function startWatching(dir: DirHandle): void {
  stopTimers();
  root = dir;
  set({ status: 'watching', dirName: dir.name });
  pollTimer = setInterval(checkIfVisible, POLL_MS);
  // 変更の通知（FileSystemObserver）が使えるブラウザでは、ファイルが入ったらすぐ確認する
  const FSO = (window as unknown as { FileSystemObserver?: new (cb: () => void) => { observe(h: unknown, o: unknown): Promise<void>; disconnect(): void } })
    .FileSystemObserver;
  if (typeof FSO === 'function') {
    try {
      const o = new FSO(() => {
        if (observeTimer) clearTimeout(observeTimer);
        observeTimer = setTimeout(checkIfVisible, 1500);
      });
      o.observe(dir, { recursive: true }).catch(() => undefined);
      observer = o;
    } catch {
      /* 通知が使えなければ一定間隔の確認だけ */
    }
  }
  // 許可がない間に編集したものを書き込む
  for (const id of persisted.dirty) scheduleSync(id, 500);
  void checkInbox();
}

let listening = false;
function listenVisibility(): void {
  if (listening) return;
  listening = true;
  document.addEventListener('visibilitychange', checkIfVisible);
  window.addEventListener('focus', checkIfVisible);
}

/** 起動時に一度呼ぶ。前に決めた受け取りフォルダがあれば、許可が残っていれば見始める */
export function initInbox(): Promise<void> {
  if (!initialized) {
    initialized = (async () => {
      if (!canPickDirectory()) {
        set({ status: 'unsupported' });
        try {
          persisted = { imported: [], synced: {}, dirty: [], ...((await getKV<Persisted>(KV_STATE)) ?? {}) };
          set({ picked: persisted.picked ?? null });
        } catch {
          /* 取り込み済みの記録がなくても動く */
        }
        return;
      }
      listenVisibility();
      try {
        persisted = { imported: [], synced: {}, dirty: [], ...((await getKV<Persisted>(KV_STATE)) ?? {}) };
        const dir = (await getKV<DirHandle>(KV_DIR)) ?? null;
        if (!dir) return;
        root = dir;
        set({ dirName: dir.name });
        const perm = await dir.queryPermission?.({ mode: 'readwrite' });
        if (perm === 'granted') startWatching(dir);
        else set({ status: 'paused' });
      } catch (e) {
        console.warn('inbox init failed', e);
      }
    })();
  }
  return initialized;
}

/** 「再開」ボタン：もう一度許可をもらって見始める（ボタンを押した直後に呼ぶこと） */
export async function resumeInbox(): Promise<boolean> {
  await initInbox();
  const dir = root;
  if (!dir) return false;
  if (!(await ensurePermission(dir, 'readwrite'))) return false;
  try {
    await dir.values().next();
  } catch (e) {
    handleError(e);
    return false;
  }
  startWatching(dir);
  return true;
}

/**
 * 受け取りフォルダを決める。
 * @param includeExisting いまフォルダに入っているプリントも取り込むか（false ならこれから入るものだけ）
 */
export async function setInboxFolder(dir: DirHandle, includeExisting: boolean): Promise<void> {
  await initInbox();
  if (!(await ensurePermission(dir, 'readwrite'))) throw new DOMException('denied', 'NotAllowedError');
  stopTimers();
  const same = root ? await root.isSameEntry(dir).catch(() => false) : false;
  if (!same) {
    persisted = { imported: [], synced: {}, dirty: [] };
    previous = new Set();
  }
  root = dir;
  await setKV(KV_DIR, dir);
  if (!includeExisting) {
    await enqueue(async () => {
      const { listing } = await readListing(dir);
      const keys = listingKeys(listing);
      previous = keys;
      persisted.imported = [...new Set([...persisted.imported, ...keys])];
      await writeMarker(dir, [...persisted.imported, ...(await readMarker(dir))]);
    });
  }
  await savePersisted();
  startWatching(dir);
}

/** 選んだフォルダに、取り込めるプリントがいくつ入っているか（ほかのパソコンで取り込み済みのものは除く） */
export async function countPrintsIn(dir: DirHandle): Promise<number> {
  const { listing } = await readListing(dir);
  const imported = new Set(await readMarker(dir));
  return planImports(listing, imported, listingKeys(listing), Date.now()).length;
}

/** 受け取りフォルダをやめる（フォルダの中身はそのまま） */
export async function stopInbox(): Promise<void> {
  stopTimers();
  for (const t of syncTimers.values()) clearTimeout(t);
  syncTimers.clear();
  root = null;
  persisted = { imported: [], synced: {}, dirty: [] };
  previous = new Set();
  await setKV(KV_DIR, null).catch(() => undefined);
  await savePersisted();
  set({ status: canPickDirectory() ? 'off' : 'unsupported', dirName: null, lastChecked: null, heic: 0, activity: null, picked: null });
}

/** 取り込んだプリントのうち、受け取りフォルダへ書き込んでいるプロジェクトか */
export function isSyncedProject(projectId: string): boolean {
  return projectId in persisted.synced;
}

// ---- スマホ・iPad：ボタンを押してフォルダを選ぶと、新しいプリントだけ取り込む ----
// iPhone / iPad の Safari（iOS 18.4 から）は <input webkitdirectory> でフォルダの中身を読めるが、
// フォルダを覚えておいたり書き込んだりはできないので、確認のたびにフォルダを選んでもらう。

export interface PickedResult {
  /** 取り込んだプリントの名前 */
  imported: string[];
  /** 取り込み済みで飛ばしたプリントの数 */
  skipped: number;
  failed: string[];
  heic: number;
}

let checkingPicked = false;

/**
 * 選んだフォルダの中身（またはファイル）のうち、まだ取り込んでいないプリントを取り込む。
 * フォルダの分け方はパソコンと同じ（直下のファイル1つ = 1プリント、中のフォルダ = 複数ページのプリント、「文字入れさん」は見ない）。
 */
export async function checkPickedFiles(list: File[]): Promise<PickedResult> {
  await initInbox();
  const out: PickedResult = { imported: [], skipped: 0, failed: [], heic: 0 };
  if (checkingPicked) return out;
  checkingPicked = true;
  try {
    const { root: folder, listing, byKey } = listingFromPaths(
      list.map((f) => ({ path: f.webkitRelativePath || f.name, name: f.name, size: f.size, lastModified: f.lastModified })),
    );
    out.heic = countHeic(listing);
    const imported = new Set(persisted.imported);
    // 選んだ時点でファイルはそろっているので、すべて「落ち着いた」ものとして扱う
    const all = planImports(listing, new Set(), listingKeys(listing), Date.now());
    const plans = planImports(listing, imported, listingKeys(listing), Date.now());
    out.skipped = all.length - plans.length;
    for (let i = 0; i < plans.length; i++) {
      const plan = plans[i];
      const files = plan.keys.map((k) => list[byKey.get(k)!]).map(withType);
      const count = plans.length > 1 ? `（${i + 1}/${plans.length}）` : '';
      set({ activity: `「${plan.label}」を取り込み中…${count}` });
      try {
        const r = await importPrint(files, {
          name: isGenericName(plan.label) ? defaultName() : plan.label,
          folderId: null,
          autoName: !plan.dir || isGenericName(plan.label),
          onBusy: (m) => set({ activity: `「${plan.label}」${count}：${m}` }),
        });
        if (r.meta) out.imported.push(r.meta.name);
        else out.failed.push(plan.label);
      } catch (e) {
        console.error('inbox import failed', e);
        out.failed.push(plan.label);
        continue; // 次の確認でもう一度
      }
      for (const k of plan.keys) imported.add(k);
      persisted.imported = [...imported];
      await savePersisted();
      set({ revision: useInbox.getState().revision + 1 });
    }
    // 前に選んだフォルダとして覚える（ホーム画面に「確認する」を出すため）。フォルダを選ばずファイルを選んだときは前の名前のまま
    persisted.picked = { name: folder ?? persisted.picked?.name ?? null, at: Date.now() };
    await savePersisted();
    set({ picked: persisted.picked, heic: out.heic });
    return out;
  } finally {
    checkingPicked = false;
    set({ activity: null });
  }
}

function withType(f: File): File {
  if (f.type) return f;
  return new File([f], f.name, { type: /\.pdf$/i.test(f.name) ? 'application/pdf' : guessImageType(f.name) });
}
