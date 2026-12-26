#!/usr/bin/env python3
"""將（手動翻譯過的）差異項併回舊的繁體中文語系檔，並依新版英文語系檔的 Key 順序排列。

用法：
    python merge_locale.py 舊繁中.csv 新版英文.csv 已翻譯差異.csv -o 新繁中.csv

處理規則（依新版英文檔的 Key 順序逐一決定每一列）：
  1. Key 在「已翻譯差異」中：以差異檔的翻譯取代（舊繁中檔有這個 Key 就整列取代，
     沒有就直接插入）。Desc／Default 一律採用新版英文檔的內容。
     例外：差異檔的翻譯欄是空的，而舊繁中檔已有翻譯時，保留舊翻譯並警告。
  2. Key 不在差異檔、但舊繁中檔有：沿用舊翻譯；Desc／Default 更新為新版英文檔的內容。
     若 Default 與新版不同（代表原文變了卻沒有重新翻譯），會警告。
  3. Key 在新版英文檔，但差異檔與舊繁中檔都沒有：插入空翻譯並警告。
  4. 舊繁中檔有、但新版英文檔已經沒有的 Key：捨棄並警告。
  5. 標題列、_Title、_Author 沿用舊繁中檔（語言、標題、作者）。
輸出檔的換行字元預設與新版英文檔相同，所有欄位內的換行也會統一。
合併後建議再用 validate_locale.py 驗證一次。
結束碼：0 代表沒有需要處理的警告；2 代表有警告項目需要你確認（檔案仍會輸出）；1 代表輸入有誤。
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


def index_rows(rows, label, warns):
    out = {}
    for r in rows[1:]:
        if r[0] in out:
            warns.append(f"{label} 有重複的 Key（只採用第一筆）：{r[0]}")
            continue
        out[r[0]] = r
    return out


def eol_of(text):
    crlf = text.count("\r\n")
    return "crlf" if crlf > text.count("\n") - crlf else "lf"


def norm(x):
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
    ap = argparse.ArgumentParser(description="將已翻譯的差異項併回繁體中文語系檔")
    ap.add_argument("old_zh", help="目前（舊的）繁體中文語系檔")
    ap.add_argument("new_en", help="新版英文語系檔")
    ap.add_argument("diff", help="已手動翻譯的差異檔（diff_locale.py 的輸出）")
    ap.add_argument("-o", "--output", default="merged.csv", help="輸出檔（預設 merged.csv）")
    ap.add_argument("--eol", choices=("auto", "lf", "crlf"), default="auto",
                    help="輸出檔的換行字元（預設 auto：與新版英文檔相同）")
    a = ap.parse_args()

    warns = []
    _, zh_rows = read_locale(a.old_zh)
    en_text, en_rows = read_locale(a.new_en)
    _, diff_rows = read_locale(a.diff)
    zh = index_rows(zh_rows, "舊繁中檔", warns)
    en = index_rows(en_rows, "新版英文檔", warns)
    diff = index_rows(diff_rows, "差異檔", warns)
    style = eol_of(en_text) if a.eol == "auto" else a.eol

    out = [zh_rows[0]]  # 標題列沿用舊繁中檔（第 4 欄為翻譯語言）
    n_replace = n_insert = n_keep = 0
    stale, missing, empty_diff, desc_mismatch = [], [], [], []

    for key, e in en.items():
        if key in META_KEYS:  # 語言、標題、作者沿用舊繁中檔
            if key in zh:
                out.append(zh[key])
            else:
                out.append(e)
                warns.append(f"舊繁中檔沒有 {key}，已沿用新版英文檔的內容，請自行填寫")
            continue

        d, z = diff.get(key), zh.get(key)
        translation = None
        if d is not None:
            if norm(d[2]) != norm(e[2]):
                desc_mismatch.append(key)
            if d[3].strip() != "":
                translation = d[3]
                if z is not None:
                    n_replace += 1
                else:
                    n_insert += 1
            else:
                empty_diff.append(key)
        if translation is None:
            if z is not None and z[3] != "":
                translation = z[3]
                n_keep += 1
                if d is None and norm(z[2]) != norm(e[2]):
                    stale.append(key)
            else:
                translation = ""
                missing.append(key)
        out.append([key, e[1], e[2], translation])

    removed = [k for k in zh if k not in en and k not in META_KEYS]
    extra_diff = [k for k in diff if k not in en]

    with open(a.output, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n" if style == "crlf" else "\n")
        w.writerows([[to_style(c, style) for c in r] for r in out])

    print(f"已輸出 {len(out) - 1} 筆到 {a.output}（換行字元：{style.upper()}）")
    print(f"取代舊翻譯：{n_replace}　插入新 Key：{n_insert}　沿用舊翻譯：{n_keep}")
    groups = [
        ("警告", warns, ""),
        ("差異檔的翻譯欄是空的（已保留舊翻譯，若無舊翻譯則留白）", empty_diff, ""),
        ("原文已變動但差異檔沒有該 Key（沿用的是舊翻譯，可能已過時）", stale, ""),
        ("沒有任何翻譯（已插入空翻譯）", missing, ""),
        ("差異檔的 Default 與新版英文檔不同（已採用新版英文檔的原文，請確認翻譯對應的是哪個版本）", desc_mismatch, ""),
        ("舊繁中檔有、新版英文檔已沒有的 Key（已捨棄）", removed, ""),
        ("差異檔有、新版英文檔沒有的 Key（已忽略）", extra_diff, ""),
    ]
    for title, items, _ in groups:
        if items:
            print(f"\n[{title}] {len(items)} 筆")
            for it in items:
                print(f"  {it}")
    bad = stale or missing or empty_diff or extra_diff or desc_mismatch
    sys.exit(2 if bad else 0)


if __name__ == "__main__":
    main()
