"""CSS / JS の読み込みURLに符号を付け直し、sitemap.xml の日付も更新する。

■ CSS / JS の符号

ブラウザは一度読んだ CSS や JS をしばらく使い回すため、ファイルを更新しても
古いままの見た目が表示されることがある（キャッシュ）。
読み込みURLの末尾を `style.css?v=a1b2c3d4` のように変えると、ブラウザは
別のファイルだと判断して必ず読み直す。

日付ではなく中身のハッシュを使っているので、

  - 中身を変えたときだけ符号が変わる（更新し忘れが起きない）
  - 中身が同じなら符号も同じ（不要な再ダウンロードが起きない）

■ sitemap.xml の日付

`<lastmod>` は「このページを最後に更新した日」を検索エンジンに伝えるもの。
手で直すと忘れやすいので、ここで一緒に面倒を見る。

中身が変わっていないのに日付だけ新しくすると、検索エンジンに嘘を伝えて
しまう。そこで **サイトの中身が実際に変わったときだけ** 今日の日付にする。
変わったかどうかは git に尋ねている（index.html・css・js に未コミットの
変更があるか）。git が使えない環境では、符号が変わったときだけ更新する。

使い方（HP フォルダで実行）:

    python tools/bump_assets.py

サイトを編集したあと、コミットする前に一度実行してください。
"""
from __future__ import annotations

import datetime
import hashlib
import re
import subprocess
import sys
from pathlib import Path

HP = Path(__file__).resolve().parent.parent
INDEX = HP / "index.html"
SITEMAP = HP / "sitemap.xml"

# 符号を付ける対象。(HTML内のパス, 実ファイル)
TARGETS = [
    ("css/style.css", HP / "css" / "style.css"),
    ("js/main.js", HP / "js" / "main.js"),
]

# 「サイトの中身」とみなすもの。これらが変わったら日付を更新する
CONTENT_PATHS = ["index.html", "css", "js", "img"]


def short_hash(path: Path) -> str:
    """ファイルの中身から8桁の符号を作る。

    改行コードを LF に揃えてから計算する。Windows の手元では CRLF、
    GitHub に入るのは LF と、同じファイルでも場所によって改行が変わる。
    揃えておかないと、clone し直しただけで符号が変わってしまう。
    実際に配信されるのは LF 版なので、そちらに合わせている。
    """
    # CR（文字コード13）を取り除くと CRLF が LF になる
    data = path.read_bytes().replace(bytes([13]), b"")
    return hashlib.sha256(data).hexdigest()[:8]


def has_uncommitted_changes() -> bool | None:
    """サイトの中身に未コミットの変更があるかを git に尋ねる。

    True / False を返す。git が使えない（インストールされていない、
    リポジトリではない等）ときは None を返す。
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(HP), "status", "--porcelain", "--", *CONTENT_PATHS],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return bool(done.stdout.strip())


def bump_assets() -> bool:
    """index.html の符号を付け直す。変更したら True。"""
    html = INDEX.read_text(encoding="utf-8")
    original = html

    for url, path in TARGETS:
        if not path.exists():
            print(f"  [skip] {url} が見つかりません")
            continue

        digest = short_hash(path)
        # href="css/style.css" も href="css/style.css?v=旧い符号" も拾う
        pattern = re.compile(re.escape(url) + r"(\?v=[0-9a-f]+)?")

        found = pattern.search(html)
        if not found:
            print(f"  [skip] index.html に {url} の読み込みが見つかりません")
            continue

        before = found.group(1) or "（符号なし）"
        html = pattern.sub(f"{url}?v={digest}", html)

        if before == f"?v={digest}":
            print(f"  {url}: 変更なし（?v={digest}）")
        else:
            print(f"  {url}: {before} -> ?v={digest}")

    if html == original:
        return False

    INDEX.write_text(html, encoding="utf-8")
    return True


def bump_sitemap(content_changed: bool) -> bool:
    """sitemap.xml の <lastmod> を今日にする。変更したら True。"""
    if not SITEMAP.exists():
        print("  [skip] sitemap.xml が見つかりません")
        return False

    # 改行コードをそのまま保つため newline="" で読み書きする
    xml = SITEMAP.read_text(encoding="utf-8", newline="")
    found = re.search(r"<lastmod>([^<]*)</lastmod>", xml)
    if not found:
        print("  [skip] sitemap.xml に <lastmod> が見つかりません")
        return False

    current = found.group(1)
    today = datetime.date.today().isoformat()

    if not content_changed:
        print(f"  sitemap.xml: 変更なし（{current}／サイトの中身は変わっていません）")
        return False
    if current == today:
        print(f"  sitemap.xml: 変更なし（{current}／すでに今日の日付です）")
        return False

    SITEMAP.write_text(
        xml.replace(found.group(0), f"<lastmod>{today}</lastmod>"),
        encoding="utf-8",
        newline="",
    )
    print(f"  sitemap.xml: {current} -> {today}")
    return True


def main() -> None:
    if not INDEX.exists():
        sys.exit(f"index.html が見つかりません: {INDEX}")

    dirty = has_uncommitted_changes()
    assets_changed = bump_assets()

    if dirty is None:
        # git に聞けないので、符号が変わったかどうかだけで判断する
        print("  [注意] git で変更を確認できませんでした。符号の変化だけで判断します")
        content_changed = assets_changed
    else:
        content_changed = dirty

    sitemap_changed = bump_sitemap(content_changed)

    if not assets_changed and not sitemap_changed:
        print("\n更新の必要はありませんでした")
        return

    updated = []
    if assets_changed:
        updated.append("index.html")
    if sitemap_changed:
        updated.append("sitemap.xml")
    print(f"\n完了 -> {' と '.join(updated)} を更新しました")


if __name__ == "__main__":
    main()
