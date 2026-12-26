#!/usr/bin/env python3
"""比較舊版與新版英文語系檔，找出「內容變動」與「新增」的 Key，並整條輸出成待翻譯檔。

用法：
    python diff_locale.py 舊版英文.csv 新版英文.csv -o diff.csv
    python diff_locale.py 舊版英文.csv 新版英文.csv -o diff.csv --include-desc-changes

比較規則：
  - 內容變動：Key 在兩個檔案都有，且 Default（英文原文）不同。
    比較時會忽略 CRLF／LF 的差異，所以只有換行字元不同的不算變動。
  - 新增：Key 只存在於新版。
  - Desc（描述）有變但原文沒變的 Key，預設只在畫面上列出，不放進輸出檔；
    加上 --include-desc-changes 才會一併輸出。
  - 只存在於舊版的 Key（已刪除）只在畫面上列出，不放進輸出檔。
  - _Title、_Author 為中繼資料，不參與比較。

輸出檔為 CSV（Key,Desc,Default,English），每個 Key 整條輸出（多行內容會以引號包住，
換行保留原樣），英文欄（最後一欄）留白，直接在最後一欄填入翻譯即可。
翻譯完成後，請用 merge_locale.py 併回繁體中文語系檔。
"""
import argparse
import csv
import io
import sys

META_KEYS = ("_Title", "_Author")


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def read_locale(path):
    """讀取語系 CSV，回傳 (原始文字, 列清單)。"""
    try:
        raw = open(path, "rb").read()
    except OSError as e:
        die(f"無法讀取 {path}：{e}")
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        die(f"{path} 不是有效的 UTF-8：{e}")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as e:
        die(f"{path} 不是有效的 CSV：{e}")
    if not rows or rows[0][:3] != ["Key", "Desc", "Default"]:
        die(f"{path} 的標題列不是 Key,Desc,Default,…")
    bad = [(i + 1, len(r)) for i, r in enumerate(rows) if len(r) != 4]
    if bad:
        shown = "、".join(f"第 {i} 筆紀錄有 {n} 欄" for i, n in bad[:5])
        die(f"{path} 每筆紀錄必須是 4 欄：{shown}")
    return text, rows


def index_rows(rows, label):
    """以 Key 建立有序字典；重複的 Key 只保留第一筆並警告。"""
    out = {}
    for r in rows[1:]:
        if r[0] in out:
            print(f"警告：{label} 有重複的 Key（只採用第一筆）：{r[0]}", file=sys.stderr)
            continue
        out[r[0]] = r
    return out


def eol_of(text):
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    return "crlf" if crlf > lf else "lf"


def norm(x):
    """CRLF／CR 一律視為 LF。"""
    return x.replace("\r\n", "\n").replace("\r", "\n")


def to_style(x, style):
    x = norm(x)
    return x.replace("\n", "\r\n") if style == "crlf" else x


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="比較新舊英文語系檔，輸出變動與新增的 Key")
    ap.add_argument("old", help="舊版英文語系檔")
    ap.add_argument("new", help="新版英文語系檔")
    ap.add_argument("-o", "--output", default="diff.csv", help="輸出檔（預設 diff.csv）")
    ap.add_argument("--include-desc-changes", action="store_true",
                    help="Desc 有變但原文沒變的 Key 也一併輸出")
    ap.add_argument("--eol", choices=("auto", "lf", "crlf"), default="auto",
                    help="輸出檔的換行字元（預設 auto：與新版英文檔相同）")
    a = ap.parse_args()

    _, old_rows = read_locale(a.old)
    new_text, new_rows = read_locale(a.new)
    old, new = index_rows(old_rows, "舊版"), index_rows(new_rows, "新版")
    style = eol_of(new_text) if a.eol == "auto" else a.eol

    changed, added, desc_only = [], [], []
    for key, r in new.items():
        if key in META_KEYS:
            continue
        o = old.get(key)
        if o is None:
            added.append(key)
        elif norm(o[2]) != norm(r[2]):
            changed.append(key)
        elif norm(o[1]) != norm(r[1]):
            desc_only.append(key)
    removed = [k for k in old if k not in new and k not in META_KEYS]

    pick = set(changed) | set(added) | (set(desc_only) if a.include_desc_changes else set())
    out_rows = [[to_style(c, style) for c in new_rows[0]]]  # 標題列
    for key, r in new.items():  # 依新版檔案的順序輸出
        if key in pick:
            out_rows.append([to_style(r[0], style), to_style(r[1], style), to_style(r[2], style), ""])

    with open(a.output, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\r\n" if style == "crlf" else "\n").writerows(out_rows)

    print(f"舊版 Key：{len(old)}　新版 Key：{len(new)}")
    print(f"內容變動：{len(changed)}　新增：{len(added)}　"
          f"僅 Desc 變動：{len(desc_only)}　已刪除：{len(removed)}")
    print(f"已輸出 {len(out_rows) - 1} 筆到 {a.output}（換行字元：{style.upper()}）\n")
    for title, keys in (("內容變動", changed), ("新增", added)):
        if keys:
            print(f"[{title}]")
            for k in keys:
                print(f"  {k}")
    if desc_only:
        tail = "，已一併輸出" if a.include_desc_changes else "，未輸出（加上 --include-desc-changes 可輸出）"
        print(f"[僅 Desc 變動]{tail}")
        for k in desc_only:
            print(f"  {k}")
    if removed:
        print("[已刪除（只存在於舊版，未輸出）]")
        for k in removed:
            print(f"  {k}")


if __name__ == "__main__":
    main()
