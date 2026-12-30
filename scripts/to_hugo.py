#!/usr/bin/env python3
"""Docusaurus のコンテンツ (docs/, blog/, src/pages/*.md) を Hugo 用に変換する。

元ファイルは変更せず、hugo/content/ に書き出す（生成物なので git 管理外）。

変換内容:
  - :::warning[タイトル] ... ::: → GitHub 形式のアラート (> [!WARNING] タイトル)
  - フォルダ内の index.md / <フォルダ名>.md → _index.md（セクションのトップ）
  - <DocCardList /> → {{< children >}} ショートコード、@theme の import は削除
  - Docusaurus 専用の frontmatter（format, pagination_prev 等）を削除
  - ブログ: フォルダ名の日付を date に、<!-- truncate --> → <!--more-->
  - client-redirects の設定を、移動先ページの aliases に変換

使い方: python scripts/to_hugo.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hugo" / "content"
DATA_OUT = ROOT / "hugo" / "data" / "gen"

# Docusaurus 専用で Hugo では不要な frontmatter
DROP_KEYS = {"format", "pagination_prev", "pagination_next", "hide_table_of_contents", "sidebar_position"}

# docusaurus.config.ts の client-redirects と同じ内容（移動先 → 旧パス）
REDIRECTS = {
    "/blog/japan-finops-meetup-1": ["/posts/2023/11/japan-finops-meetup-1"],
    "/blog/japan-finops-meetup-2": ["/posts/2024/07/japan-finops-meetup-2"],
    "/blog/japan-finops-meetup-3": ["/posts/2023/11/japan-finops-meetup-3"],
    "/docs/introduction/what-is-finops": ["/ja"],
    "/docs/framework/capabilities/architecting-workload-placement": ["/docs/framework/capabilities/architecting-for-cloud"],
    "/docs/framework/capabilities/kpis-benchmarking": ["/docs/framework/capabilities/benchmarking"],
    "/docs/framework/capabilities/governance-policy-risk": ["/docs/framework/capabilities/cloud-policy-governance"],
    "/docs/framework/capabilities/sustainability": ["/docs/framework/capabilities/cloud-sustainability"],
    "/docs/framework/capabilities/automation-tools-services": ["/docs/framework/capabilities/finops-tools-services"],
    "/docs/framework/capabilities/usage-optimization": ["/docs/framework/capabilities/workload-optimization"],
    "/docs/framework/capabilities/finops-practice-operations": ["/docs/framework/capabilities/finops-parctice-operations"],
    "/docs/framework/domains/optimize-usage-cost": ["/docs/framework/domains/optimize-cloud-usage-cost"],
    "/docs/framework/domains/understand-usage-cost": ["/docs/framework/domains/understand-cloud-usage-cost"],
}

# index ページを持たないセクションに付けるタイトル
SECTION_TITLES = {
    "docs": "ドキュメント",
    "docs/introduction": "FinOps入門",
    "docs/assets": "アセット",
    "docs/wg": "ワーキンググループ資料",
    "blog": "ブログ",
}

ADMONITION_MAP = {"note": "NOTE", "info": "NOTE", "tip": "TIP", "warning": "WARNING", "caution": "WARNING", "danger": "CAUTION"}
ADMONITION_OPEN = re.compile(r"^:::(\w+)(?:\[(.*)\]|[ \t]+(.+))?\s*$")
FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.S)


def split_frontmatter(text: str) -> tuple[dict, str]:
    m = FRONTMATTER.match(text)
    if not m:
        return {}, text
    return yaml.safe_load(m.group(1)) or {}, text[m.end():]


def dump(meta: dict, body: str) -> str:
    fm = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=False).strip()
    return f"---\n{fm}\n---\n\n{body.lstrip()}"


def convert_admonitions(body: str) -> str:
    """:::type[title] ... ::: を > [!TYPE] title 形式に変換する（入れ子は非対応）。"""
    out: list[str] = []
    in_block = False
    for line in body.splitlines():
        if not in_block:
            m = ADMONITION_OPEN.match(line)
            if m and m.group(1).lower() in ADMONITION_MAP:
                title = (m.group(2) or m.group(3) or "").strip()
                out.append(f"> [!{ADMONITION_MAP[m.group(1).lower()]}]" + (f" {title}" if title else ""))
                in_block = True
                continue
            out.append(line)
        elif line.strip() == ":::":
            in_block = False
            out.append("")
        else:
            out.append(f"> {line}" if line.strip() else ">")
    if in_block:
        raise ValueError("閉じられていない ::: ブロックがあります")
    # アラート直後の空の引用行を詰める
    return re.sub(r"(> \[![A-Z]+\][^\n]*)\n>\n", r"\1\n", "\n".join(out)) + "\n"


def convert_body(body: str) -> str:
    body = re.sub(r"^import .+ from '@theme/.+';\s*$\n?", "", body, flags=re.M)
    body = re.sub(r"^<DocCardList\s*/>\s*$", "{{< children >}}", body, flags=re.M)
    body = body.replace("<!-- truncate -->", "<!--more-->")
    return convert_admonitions(body)


def clean_meta(meta: dict, body: str = "") -> dict:
    meta = {k: v for k, v in meta.items() if k not in DROP_KEYS}
    # Docusaurus と同じく、title がなければ本文の最初の「# 見出し」をタイトルにする
    if "title" not in meta:
        m = re.search(r"^# (.+?)\s*$", body, re.M)
        if m:
            meta["title"] = m.group(1)
    return meta


def add_aliases(meta: dict, url: str) -> None:
    aliases = REDIRECTS.get(url.rstrip("/"))
    if aliases:
        meta["aliases"] = aliases


GITHUB_REPO = "finops-jp/finops-jp.github.io"
NOREPLY = re.compile(r"^(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com$")


def github_login(sha: str, email: str) -> str:
    """コミット作者の GitHub ユーザー名を返す。わからなければ空文字。

    noreply アドレスならそこから取り、それ以外は GitHub API（gh コマンド）に
    コミット SHA を問い合わせる。送るのは公開リポジトリの SHA だけで、メールアドレスは外に出さない。
    """
    m = NOREPLY.match(email)
    if m:
        return m.group(1)
    try:
        out = subprocess.run(
            ["gh", "api", f"repos/{GITHUB_REPO}/commits/{sha}", "--jq", ".author.login // empty"],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_lastmod() -> dict[str, dict[str, str]]:
    """ファイルごとの最終コミットの日時・作者名・GitHub ユーザー名を集める。

    git log は1回だけ実行し、GitHub への問い合わせも作者（メールアドレス）ごとに1回だけにする。
    """
    try:
        log = subprocess.run(
            ["git", "log", "--format=@%H\t%cI\t%an\t%ae", "--name-only", "--", "docs", "blog"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return {}
    files: dict[str, tuple[str, str, str, str]] = {}
    commit = ("", "", "", "")
    for line in log.splitlines():
        if line.startswith("@"):
            commit = tuple(line[1:].split("\t", 3))  # type: ignore[assignment]
        elif line and line not in files:
            files[line] = commit
    logins: dict[str, str] = {}
    for sha, _, _, email in files.values():
        if email not in logins:
            logins[email] = github_login(sha, email)
    return {
        path: {"date": date, "author": name, "login": logins[email]}
        for path, (sha, date, name, email) in files.items()
    }


LASTMOD: dict[str, dict[str, str]] = {}


def add_source(meta: dict, src: Path) -> None:
    """Issue 作成リンクと最終更新（Docusaurus の showLastUpdateTime / Author）のために、元ファイルの情報を残す。"""
    rel = src.relative_to(ROOT).as_posix()
    meta["source"] = rel
    if rel in LASTMOD:
        info = LASTMOD[rel]
        meta["lastmod"] = info["date"]
        meta["lastmod_author"] = info["author"]
        if info["login"]:
            meta["lastmod_author_github"] = info["login"]


# 今回書き出したファイル。最後にこれ以外を消す。
# 出力先を丸ごと消して作り直すと hugo server がコンテンツの変更を拾えなくなるため、
# 内容が変わったファイルだけを書き換える。
WRITTEN: set[Path] = set()


def write_bytes(dest: Path, data: bytes) -> None:
    WRITTEN.add(dest.resolve())
    if dest.exists() and dest.read_bytes() == data:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def write(dest: Path, text: str) -> None:
    write_bytes(dest, text.encode("utf-8"))


def copy(src: Path, dest: Path) -> None:
    write_bytes(dest, src.read_bytes())


def remove_stale(root: Path) -> None:
    """今回書き出さなかったファイルと、空になったフォルダを消す。"""
    if not root.exists():
        return
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_file() and path.resolve() not in WRITTEN:
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def convert_docs() -> int:
    src_root = ROOT / "docs"
    count = 0
    for src in sorted(src_root.rglob("*")):
        rel = src.relative_to(src_root)
        if src.is_dir():
            continue
        if src.suffix not in {".md", ".mdx"}:
            copy(src, OUT / "docs" / rel)
            continue
        # index.md と、フォルダ名と同じ名前の md（about/about.md）はセクションのトップ
        is_index = src.stem == "index" or src.stem == src.parent.name
        dest_rel = rel.parent / "_index.md" if is_index else rel.with_suffix(".md")
        url = "/docs/" + (rel.parent.as_posix() if is_index else rel.with_suffix("").as_posix())
        meta, body = split_frontmatter(src.read_text(encoding="utf-8"))
        meta = clean_meta(meta, body)
        add_aliases(meta, url)
        add_source(meta, src)
        try:
            write(OUT / "docs" / dest_rel, dump(meta, convert_body(body)))
        except ValueError as e:
            sys.exit(f"{src}: {e}")
        count += 1
    return count


def convert_blog() -> int:
    src_root = ROOT / "blog"
    count = 0
    for post_dir in sorted(p for p in src_root.iterdir() if p.is_dir()):
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)", post_dir.name)
        if not m:
            continue
        date, slug = m.groups()
        dest_dir = OUT / "blog" / post_dir.name
        for f in post_dir.rglob("*"):
            if f.is_file() and f.name != "index.md":
                copy(f, dest_dir / f.relative_to(post_dir))
        index = dest_dir / "index.md"
        meta, body = split_frontmatter((post_dir / "index.md").read_text(encoding="utf-8"))
        meta = clean_meta(meta, body)
        meta.setdefault("slug", slug)
        meta["date"] = date
        add_aliases(meta, f"/blog/{meta['slug']}")
        add_source(meta, post_dir / "index.md")
        write(index, dump(meta, convert_body(body)))
        count += 1
    return count


def convert_pages() -> int:
    count = 0
    for src in sorted((ROOT / "src" / "pages").glob("*.md")):
        if src.stem == "markdown-page":  # Docusaurus のサンプル
            continue
        meta, body = split_frontmatter(src.read_text(encoding="utf-8"))
        write(OUT / f"{src.stem}.md", dump(clean_meta(meta, body), convert_body(body)))
        count += 1
    # React で書かれていたページは、Hugo のレイアウトで描画する
    write(OUT / "slides.md", dump({"title": "スライド資料", "layout": "slides"}, ""))
    write(OUT / "translation-status.md", dump({"title": "翻訳状況", "layout": "translation-status",
                                               "description": "FinOps Foundation コンテンツの翻訳カバー率"}, ""))
    return count


SLIDE_FIELD = re.compile(r"(\w+):\s*(?:'([^']*)'|\"([^\"]*)\"|\[([^\]]*)\])")


def parse_ts_array(file: str, name: str) -> list[dict]:
    """src/data/*.tsx の `const <name>: <Type>[] = [ {...}, ... ];` を辞書のリストとして読む。"""
    src = (ROOT / "src" / "data" / file).read_text(encoding="utf-8")
    m = re.search(rf"const {name}: \w+\[\] = \[(.*?)\n\];", src, re.S)
    if not m:
        sys.exit(f"src/data/{file}: {name} が見つかりません")
    items = []
    for block in re.findall(r"\{([^{}]*)\}", m.group(1)):
        item: dict = {}
        for f in SLIDE_FIELD.finditer(block):
            if f.group(4) is not None:  # 配列
                item[f.group(1)] = re.findall(r"['\"]([^'\"]*)['\"]", f.group(4))
            else:
                item[f.group(1)] = f.group(2) if f.group(2) is not None else f.group(3)
        if "title" in item:
            items.append(item)
    return items


def convert_data() -> int:
    """スライド一覧・イベント（src/data/*.tsx）と翻訳状況（.translation-status.json）を Hugo の data に書き出す。"""
    write(DATA_OUT / "events.json", json.dumps(parse_ts_array("events.tsx", "Events"), ensure_ascii=False, indent=1))
    slides = parse_ts_array("slides.tsx", "Slides")
    for slide in slides:
        slide.setdefault("tags", [])
    # slides.tsx の sortSlides と同じ: 日付の新しい順、favorite を先頭
    slides.sort(key=lambda s: s.get("date", ""), reverse=True)
    slides.sort(key=lambda s: "favorite" not in s["tags"])
    write(DATA_OUT / "slides.json", json.dumps(slides, ensure_ascii=False, indent=1))
    copy(ROOT / ".translation-status.json", DATA_OUT / "translation_status.json")
    return len(slides)


def ensure_section_indexes() -> None:
    for section, title in SECTION_TITLES.items():
        index = OUT / section / "_index.md"
        if index.resolve() not in WRITTEN:
            write(index, dump({"title": title}, ""))


def main() -> None:
    LASTMOD.update(git_lastmod())
    docs = convert_docs()
    blog = convert_blog()
    pages = convert_pages()
    ensure_section_indexes()
    slides = convert_data()
    remove_stale(OUT)
    remove_stale(DATA_OUT)
    print(f"docs: {docs}, blog: {blog}, pages: {pages}, slides: {slides} -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
