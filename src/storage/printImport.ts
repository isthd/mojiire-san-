// 写真・PDF からプリントのプロジェクトを作る（ホームの「プリントを読み込む」と受け取りフォルダの自動取り込みで共通）。
//   1. ページを作る  2. 印刷されたページ番号の順に並べる  3. サムネイル  4. 文字を読み取って名前と教科をつける
import type { ProjectMeta } from '../types/model';
import { updateThumbnail } from './autosave';
import { importImageFiles, pickImageFiles } from './imageImport';
import { autoSortImportedPages, readPrint } from './printReader';
import { createProject, deleteProject, saveDocument, updateProjectMeta } from './projectRepo';

export interface PrintImportOptions {
  /** 名前（文字を読み取ってタイトルが見つかれば、そちらにする） */
  name: string;
  folderId: string | null;
  /** 最初から決まっている教科（教科タブを開いているときなど）。あれば読み取った教科より優先 */
  subject?: string | null;
  /** 文字を読み取ったタイトルを名前にするか */
  autoName?: boolean;
  onBusy?: (message: string) => void;
}

export interface PrintImportResult {
  /** 1ページも読み込めなかったときは null（プロジェクトは残さない） */
  meta: ProjectMeta | null;
  failed: string[];
  sorted: boolean;
  /** 読み取ったタイトルを名前にしたか */
  autoNamed: boolean;
  /** 読み取った教科（subject を指定したときは null） */
  subject: string | null;
}

export async function importPrint(list: FileList | File[], o: PrintImportOptions): Promise<PrintImportResult> {
  const files = pickImageFiles(list);
  const busy = o.onBusy ?? (() => undefined);
  const meta = await createProject(o.name, undefined, o.folderId, o.subject ? { subject: o.subject } : {});
  const imported = await importImageFiles(meta.id, files, (p) => busy(p.message));
  const { failed } = imported;
  if (!imported.pages.length) {
    await deleteProject(meta.id);
    return { meta: null, failed: failed.length ? failed : files.map((f) => f.name), sorted: false, autoNamed: false, subject: null };
  }
  // 写真を何枚も読み込んだときは、印刷されたページ番号の順に並べる
  const { pages, sorted } = await autoSortImportedPages(files, imported.pages, (d, t) =>
    busy(d < t ? `ページ番号を読み取り中… ${d + 1}/${t}` : 'ページ番号を読み取り中…'),
  );
  await saveDocument(meta.id, { pages });
  // 一覧ですぐ見えるよう、1ページ目のサムネイルを作っておく（切り抜き・補正後は編集画面で作り直される）
  await updateThumbnail(meta.id, { pages });

  // プリントの文字を読み取って、名前と教科をつける（読み取れなければ従来どおりの名前で未分類）
  busy('プリントを読み取り中…（初回は準備に少し時間がかかります）');
  const reading = await readPrint(files, pages);
  const patch: Partial<ProjectMeta> = { ocrText: reading?.text ?? '' };
  if ((o.autoName ?? true) && reading?.title) {
    patch.name = reading.title;
    patch.autoNamed = true;
  }
  if (!o.subject && reading?.subject) patch.subject = reading.subject;
  await updateProjectMeta(meta.id, patch);
  return {
    meta: { ...meta, ...patch },
    failed,
    sorted,
    autoNamed: !!patch.autoNamed,
    subject: patch.subject ?? null,
  };
}
