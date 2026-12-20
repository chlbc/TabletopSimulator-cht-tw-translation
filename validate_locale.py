#!/usr/bin/env python3
"""驗證翻譯後的語系 CSV 是否與原始英文語系檔結構一致。

用法：
    python validate_locale.py 原始檔.csv 翻譯檔.csv
    python validate_locale.py 原始檔.csv 翻譯檔.csv --allow-empty --strict

檢查項目（[E] 為錯誤、[W] 為警告）：
  1. 編碼：UTF-8、是否含 BOM、換行字元是否為 LF／CRLF 混用
  2. 原始碼層級的 CSV 語法：每筆紀錄的逗號（欄位）數量、引號是否成對、
     引號欄位內的引號是否以 "" 跳脫、未加引號欄位是否含有引號／逗號／換行、
     結尾引號後是否有多餘文字、檔案結尾是否有未關閉的引號
  3. 標題列與欄位數：必須為 4 欄，且前 3 欄標題與原始檔相同
  4. Key：原始檔的 Key 是否全部存在、有無多出的 Key、有無重複、順序是否相同
  5. Key／Desc／Default 三欄內容是否與原始檔完全相同（不可被誤改）
  6. 翻譯欄：是否留白、前後有無多餘空白、有無殘留的「⏎」符號
  7. 佔位符：{0}、{1:N0} 等大括號；[b]、[FF0000] 等方括號；
     <Left Click> 等角括號代號與換行數量是否與原文一致
"""
import argparse
import csv
import io
import re
import sys
from collections import Counter

EXPECTED_COLS = 4
BRACE = re.compile(r"\{[^{}\n]*\}")
SQUARE = re.compile(r"\[/?[A-Za-z0-9]{1,8}\]")
ANGLE = re.compile(r"<[^<>\n]{1,40}>")


class Report:
    def __init__(self, limit):
        self.errors = []
        self.warnings = []
        self.limit = limit

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def dump(self):
        for tag, items in (("E", self.errors), ("W", self.warnings)):
            counts = Counter(m.split("：", 1)[0] for m in items)
            shown = Counter()
            for m in items:
                cat = m.split("：", 1)[0]
                shown[cat] += 1
                if shown[cat] <= self.limit:
                    print(f"[{tag}] {m}")
            for cat, n in counts.items():
                if n > self.limit:
                    print(f"[{tag}] {cat}：另有 {n - self.limit} 筆未顯示")


def read_text(path, rep, label):
    data = open(path, "rb").read()
    if data.startswith(b"\xef\xbb\xbf"):
        rep.warn(f"編碼：{label} 含 UTF-8 BOM（遊戲可能不接受，建議無 BOM）")
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        rep.error(f"編碼：{label} 不是有效的 UTF-8（{e}）")
        text = data.decode("utf-8", errors="replace")
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf and lf:
        rep.warn(f"換行：{label} 同時含有 CRLF（{crlf}）與 LF（{lf}）")
    if cr:
        rep.warn(f"換行：{label} 含有 {cr} 個單獨的 CR")
    if "\ufffd" in text:
        rep.error(f"編碼：{label} 含有無法解碼的字元（U+FFFD）")
    return text


def scan_raw(text, rep, label):
    """逐字掃描原始文字，檢查引號與每筆紀錄的欄位數。回傳每筆紀錄的起始行號與欄位數。"""
    records = []  # (起始行號, 欄位數)
    i, n, line = 0, len(text), 1
    rec_line, fields = 1, 1
    state = "start"  # start / unquoted / quoted / after_quote
    saw_content = False
    while i < n:
        c = text[i]
        if state == "start":
            if c == '"':
                state = "quoted"
            elif c == ",":
                fields += 1
            elif c in "\r\n":
                pass  # 於下方統一處理紀錄結束
            else:
                state = "unquoted"
        elif state == "unquoted":
            if c == '"':
                rep.error(f"引號：{label} 第 {line} 行：未加引號的欄位中出現引號")
            elif c == ",":
                fields += 1
                state = "start"
        elif state == "quoted":
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    i += 1  # "" 跳脫
                else:
                    state = "after_quote"
        elif state == "after_quote":
            if c == ",":
                fields += 1
                state = "start"
            elif c in "\r\n":
                pass
            else:
                rep.error(f"引號：{label} 第 {line} 行：結尾引號後出現多餘文字「{c}」"
                          "（引號欄位中的引號必須寫成 \"\"）")
                state = "unquoted"
        # 紀錄結束（只在不在引號內時）
        if c in "\r\n" and state in ("start", "unquoted", "after_quote"):
            if c == "\r" and i + 1 < n and text[i + 1] == "\n":
                i += 1
            records.append((rec_line, fields))
            line += 1
            rec_line, fields, state = line, 1, "start"
            i += 1
            continue
        if c == "\n":
            line += 1
        elif c == "\r" and not (i + 1 < n and text[i + 1] == "\n"):
            line += 1
        i += 1
    if state == "quoted":
        rep.error(f"引號：{label} 檔案結尾仍有未關閉的引號（該筆紀錄起始於第 {rec_line} 行）")
    elif state != "start" or fields > 1:
        records.append((rec_line, fields))
    return records


def parse(text, rep, label):
    try:
        return list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as e:
        rep.error(f"CSV：{label} 解析失敗：{e}")
        return []


def tokens(pattern, s):
    return sorted(pattern.findall(s))


def main():
    ap = argparse.ArgumentParser(description="驗證翻譯語系 CSV")
    ap.add_argument("original", help="原始英文語系檔")
    ap.add_argument("translated", help="翻譯後的語系檔")
    ap.add_argument("--allow-empty", action="store_true", help="允許翻譯欄留白（翻譯進行中使用）")
    ap.add_argument("--strict", action="store_true", help="把警告也視為失敗")
    ap.add_argument("--limit", type=int, default=20, help="每類訊息最多顯示幾筆（預設 20）")
    a = ap.parse_args()

    rep = Report(a.limit)
    o_text = read_text(a.original, rep, "原始檔")
    t_text = read_text(a.translated, rep, "翻譯檔")

    # 1. 原始碼層級：引號與逗號數量
    for label, text in (("原始檔", o_text), ("翻譯檔", t_text)):
        recs = scan_raw(text, rep, label)
        for ln, cnt in recs:
            if cnt != EXPECTED_COLS:
                rep.error(f"欄位數：{label} 第 {ln} 行起的紀錄有 {cnt} 欄"
                          f"（應為 {EXPECTED_COLS} 欄，即 {EXPECTED_COLS - 1} 個欄位分隔逗號）")

    o_rows, t_rows = parse(o_text, rep, "原始檔"), parse(t_text, rep, "翻譯檔")
    if not o_rows or not t_rows:
        rep.dump()
        print("\n結果：失敗（無法解析）")
        sys.exit(1)

    # 2. 標題列
    o_head, t_head = o_rows[0], t_rows[0]
    if len(t_head) != EXPECTED_COLS:
        rep.error(f"標題：翻譯檔標題列有 {len(t_head)} 欄，應為 {EXPECTED_COLS} 欄")
    if t_head[:3] != o_head[:3]:
        rep.error(f"標題：前 3 欄標題不同，原始 {o_head[:3]}，翻譯 {t_head[:3]}")
    if t_head[3:] != o_head[3:]:
        rep.warn(f"標題：第 4 欄標題由 {o_head[3:]} 變為 {t_head[3:]}")

    # 3. 欄位數（csv 模組層級）
    o_body = [r for r in o_rows[1:]]
    t_body = [r for r in t_rows[1:]]
    for idx, r in enumerate(t_body, start=2):
        if len(r) != EXPECTED_COLS:
            rep.error(f"欄位數：翻譯檔第 {idx} 筆紀錄（Key={r[0] if r else '?'}）有 {len(r)} 欄")

    # 4. Key 比對
    o_keys = [r[0] for r in o_body if r]
    t_keys = [r[0] for r in t_body if r]
    o_set, t_set = set(o_keys), set(t_keys)
    for k in o_keys:
        if k not in t_set:
            rep.error(f"缺少 Key：{k}")
    for k in t_keys:
        if k not in o_set:
            rep.error(f"多餘 Key：{k}")
    for k, c in Counter(t_keys).items():
        if c > 1:
            rep.error(f"重複 Key：{k} 出現 {c} 次")
    for k, c in Counter(o_keys).items():
        if c > 1:
            rep.warn(f"原始檔重複 Key：{k} 出現 {c} 次")
    if o_set == t_set and o_keys != t_keys:
        rep.warn("順序：Key 皆齊全，但排列順序與原始檔不同")

    # 5. 逐 Key 比對內容
    t_map = {}
    for r in t_body:
        if r and r[0] not in t_map and len(r) == EXPECTED_COLS:
            t_map[r[0]] = r
    for r in o_body:
        if len(r) != EXPECTED_COLS or r[0] not in t_map:
            continue
        t = t_map[r[0]]
        key = r[0]
        if t[1] != r[1]:
            rep.error(f"Desc 被修改：{key}")
        if t[2] != r[2]:
            rep.error(f"Default（原文）被修改：{key}")
        src, dst = r[2], t[3]
        if key.startswith("_"):
            continue  # _Title／_Author 為中繼資料，不做佔位符比對
        if dst == "":
            if not a.allow_empty:
                rep.error(f"翻譯留白：{key}")
            continue
        if dst != dst.strip() and src == src.strip():
            rep.warn(f"前後空白：{key} 翻譯前後含有空白或換行")
        if "⏎" in dst:
            rep.error(f"殘留符號：{key} 含有「⏎」，應改為真正的換行")
        if tokens(BRACE, src) != tokens(BRACE, dst):
            rep.error(f"佔位符 {{}}：{key} 原文 {tokens(BRACE, src)} ≠ 翻譯 {tokens(BRACE, dst)}")
        if tokens(SQUARE, src) != tokens(SQUARE, dst):
            rep.error(f"標籤 []：{key} 原文 {tokens(SQUARE, src)} ≠ 翻譯 {tokens(SQUARE, dst)}")
        if tokens(ANGLE, src) != tokens(ANGLE, dst):
            rep.warn(f"角括號 <>：{key} 原文 {tokens(ANGLE, src)} ≠ 翻譯 {tokens(ANGLE, dst)}"
                     "（若是刻意翻譯的可見文字可忽略）")
        if src.count("\n") != dst.count("\n"):
            rep.error(f"換行數：{key} 原文 {src.count(chr(10))} 行 ≠ 翻譯 {dst.count(chr(10))} 行")

    rep.dump()
    print(f"\n原始 Key：{len(o_keys)}　翻譯 Key：{len(t_keys)}　"
          f"錯誤：{len(rep.errors)}　警告：{len(rep.warnings)}")
    failed = bool(rep.errors) or (a.strict and bool(rep.warnings))
    print("結果：" + ("失敗" if failed else "通過"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
