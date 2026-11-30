import { describe, expect, it } from 'vitest';
import {
  countHeic,
  fileKey,
  listingFromPaths,
  listingKeys,
  markerText,
  OUTPUT_DIR,
  parseMarker,
  pcMergeAction,
  phoneMergeAction,
  planImports,
  SETTLE_MS,
  type Listing,
} from './inboxScan';

const NOW = 1_800_000_000_000;
const old = NOW - SETTLE_MS * 10;
const f = (name: string, size = 100, lastModified = old) => ({ name, size, lastModified });

describe('planImports', () => {
  it('直下の画像・PDF を1つずつプリントにする（ほかのファイル・隠しファイルは無視）', () => {
    const listing: Listing = {
      files: [f('数学 p.12.jpg'), f('メモ.txt'), f('.DS_Store'), f('理科.PDF'), f('~$下書き.png'), f('写真.jpg.icloud')],
      dirs: [],
    };
    const plans = planImports(listing, new Set(), new Set(), NOW);
    expect(plans.map((p) => p.label)).toEqual(['数学 p.12', '理科']);
    expect(plans[0].keys).toEqual([fileKey(null, f('数学 p.12.jpg'))]);
  });

  it('取り込み済みのものは取り込まない', () => {
    const listing: Listing = { files: [f('a.jpg'), f('b.jpg')], dirs: [] };
    const plans = planImports(listing, new Set([fileKey(null, f('a.jpg'))]), new Set(), NOW);
    expect(plans.map((p) => p.label)).toEqual(['b']);
  });

  it('同じ名前でも大きさが変われば新しいプリントとして取り込む', () => {
    const listing: Listing = { files: [f('a.jpg', 200)], dirs: [] };
    expect(planImports(listing, new Set([fileKey(null, f('a.jpg', 100))]), new Set(), NOW)).toHaveLength(1);
  });

  it('書き込まれたばかりのファイルは、前回の確認から変わっていなければ取り込む', () => {
    const fresh = f('new.jpg', 100, NOW - 1000);
    const listing: Listing = { files: [fresh, f('empty.jpg', 0)], dirs: [] };
    expect(planImports(listing, new Set(), new Set(), NOW)).toHaveLength(0);
    expect(planImports(listing, new Set(), listingKeys(listing), NOW).map((p) => p.label)).toEqual(['new']);
  });

  it('フォルダは中の画像を名前の順（数字は数の順）にした1つのプリントにする', () => {
    const listing: Listing = {
      files: [],
      dirs: [
        { name: '理科のまとめ', files: [f('10.jpg'), f('2.jpg'), f('1.jpg'), f('説明.txt')], isProject: false },
        { name: '前に保存した', files: [f('project.json'), f('thumbnail.jpg')], isProject: true },
        { name: OUTPUT_DIR, files: [f('x.jpg')], isProject: false },
        { name: '.git', files: [f('x.png')], isProject: false },
      ],
    };
    const plans = planImports(listing, new Set(), new Set(), NOW);
    expect(plans).toHaveLength(1);
    expect(plans[0].label).toBe('理科のまとめ');
    expect(plans[0].dir).toBe('理科のまとめ');
    expect(plans[0].files.map((x) => x.name)).toEqual(['1.jpg', '2.jpg', '10.jpg']);
  });

  it('フォルダの中に届いている途中の写真があれば、そろうまで待つ', () => {
    const listing: Listing = {
      files: [],
      dirs: [{ name: 'p', files: [f('1.jpg'), f('2.jpg', 100, NOW - 500)], isProject: false }],
    };
    expect(planImports(listing, new Set(), new Set(), NOW)).toHaveLength(0);
  });

  it('取り込み済みのフォルダにあとから足された写真は、足されたものだけ取り込む', () => {
    const listing: Listing = { files: [], dirs: [{ name: 'p', files: [f('1.jpg'), f('2.jpg')], isProject: false }] };
    const plans = planImports(listing, new Set([fileKey('p', f('1.jpg'))]), new Set(), NOW);
    expect(plans[0].files.map((x) => x.name)).toEqual(['2.jpg']);
  });
});

describe('取り込み済み.json', () => {
  it('書いたものを読み戻せる', () => {
    expect(parseMarker(markerText(['b|1', 'a|2', 'a|2']))).toEqual(['a|2', 'b|1']);
  });
  it('壊れたもの・ほかの形式は空', () => {
    expect(parseMarker('{')).toEqual([]);
    expect(parseMarker('{"imported":["a"]}')).toEqual([]);
    expect(parseMarker(null)).toEqual([]);
  });
});

it('HEIC を数える', () => {
  expect(countHeic({ files: [f('IMG_1.HEIC'), f('a.jpg')], dirs: [{ name: 'd', files: [f('b.heif')], isProject: false }] })).toBe(2);
});

describe('listingFromPaths', () => {
  const p = (path: string, size = 100) => ({ path, name: path.split('/').at(-1)!, size, lastModified: old });
  it('選んだフォルダの直下とその中のフォルダに分ける', () => {
    const { root, listing, byKey } = listingFromPaths([
      p('受け取り/a.jpg'),
      p('受け取り/理科/1.jpg'),
      p('受け取り/理科/2.jpg'),
      p('受け取り/文字入れさん/数学/project.json'),
      p('受け取り/文字入れさん/数学/images/01.png'),
      p('受け取り/前の保存/project.json'),
    ]);
    expect(root).toBe('受け取り');
    const plans = planImports(listing, new Set(), listingKeys(listing), NOW);
    expect(plans.map((x) => x.label)).toEqual(['a', '理科']);
    expect(plans[1].keys.map((k) => byKey.get(k))).toEqual([1, 2]);
  });
  it('フォルダを選べずファイルを選んだときは、すべて直下のファイル', () => {
    const { root, listing } = listingFromPaths([p('a.jpg'), p('b.pdf')]);
    expect(root).toBeNull();
    expect(listing.files.map((f) => f.name)).toEqual(['a.jpg', 'b.pdf']);
  });
});

describe('スマホとパソコンのやりとり', () => {
  it('パソコン：なければ取り込み、スマホだけが書き込んだなら置き換え、両方で書き込んだら両方残す', () => {
    expect(pcMergeAction(undefined, { updatedAt: 5 })).toBe('import');
    expect(pcMergeAction({ updatedAt: 5 }, { updatedAt: 5, base: 3 })).toBe('skip');
    expect(pcMergeAction({ updatedAt: 3 }, { updatedAt: 9, base: 3 })).toBe('replace');
    expect(pcMergeAction({ updatedAt: 7 }, { updatedAt: 9, base: 3 })).toBe('copy');
    // 前の版が分からなければ、消さずに両方残す
    expect(pcMergeAction({ updatedAt: 3 }, { updatedAt: 9 })).toBe('copy');
  });
  it('スマホ：新しいものだけ置き換え、まだ保存していない書き込みは守る', () => {
    expect(phoneMergeAction(undefined, { updatedAt: 5 }, false)).toBe('import');
    expect(phoneMergeAction({ updatedAt: 3 }, { updatedAt: 5 }, false)).toBe('replace');
    expect(phoneMergeAction({ updatedAt: 5 }, { updatedAt: 3 }, false)).toBe('skip');
    expect(phoneMergeAction({ updatedAt: 3 }, { updatedAt: 5 }, true)).toBe('skip');
    // スマホで保存（版 9）したあと、パソコンでも書き込んでいて両方残った（フォルダは版 7 のまま）→ フォルダのものにする
    expect(phoneMergeAction({ updatedAt: 9 }, { updatedAt: 7 }, false, 9)).toBe('replace');
    // パソコンがスマホの保存をそのまま取り込んだ → そのまま
    expect(phoneMergeAction({ updatedAt: 9 }, { updatedAt: 9 }, false, 9)).toBe('skip');
  });
});
