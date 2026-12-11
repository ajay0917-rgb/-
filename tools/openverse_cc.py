#!/usr/bin/env python3
"""Openverse 可商用素材搜尋／下載工具（只用標準函式庫）。

規則（寫死在程式裡，不能用參數關掉）：
  1. 每次呼叫 Openverse API 一律帶 license_type=commercial。
  2. 回傳結果再用白名單過濾一次，只留 cc0、pdm、by、by-sa、by-nd。
     - 任何含 nc 的授權（非商用）一律排除。
     - sampling+ 雖然被 Openverse 歸在 commercial，但它只允許「取樣」後商用，
       不能整段直接放進遊戲，所以也排除。
  3. 下載前重新向 API 查一次該作品的授權，不符合就拒絕下載。
  4. 每次下載都寫進授權清單 credits/授權清單.csv，並重新產生 credits/CREDITS.md。
  5. BY / BY-SA 需要標註出處 → 提醒放進遊戲 credits。
     ND（禁止改作）→ 標示「不可修改」：不能剪輯、變調、混音、裁切、調色。

用法：
  python tools/openverse_cc.py search audio "sword slash"
  python tools/openverse_cc.py search image "parchment texture" --n 10
  python tools/openverse_cc.py download audio <id>
  python tools/openverse_cc.py credits          # 重新產生 CREDITS.md
官方 API 文件：https://api.openverse.org/v1/
"""
import argparse
import csv
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.openverse.org/v1"
UA = "openverse-cc-tool/1.0 (game asset search; commercial licenses only)"

# Openverse 的 commercial 群組 = 所有不含 "nc" 的授權（含 sampling+）。
# 我們的白名單比它更嚴：
ALLOWED = {"cc0", "pdm", "by", "by-sa", "by-nd"}
NEEDS_CREDIT = {"by", "by-sa", "by-nd"}  # 需要標註出處
NO_MODIFY = {"by-nd"}                    # 禁止改作
SHARE_ALIKE = {"by-sa"}                  # 改作需以相同授權釋出

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DL_DIR = os.path.join(ROOT, "assets", "openverse")
CREDIT_DIR = os.path.join(ROOT, "credits")
LEDGER = os.path.join(CREDIT_DIR, "授權清單.csv")
CREDITS_MD = os.path.join(CREDIT_DIR, "CREDITS.md")

FIELDS = [
    "下載日期", "類型", "openverse_id", "標題", "作者", "作者網址",
    "授權", "授權版本", "授權網址", "來源網址", "檔案網址", "本機路徑",
    "需標註出處", "禁止修改", "相同方式分享", "標註文字",
]

ENDPOINT = {"audio": "audio", "image": "images"}


def license_label(lic, ver):
    if lic == "cc0":
        return "CC0 1.0"
    if lic == "pdm":
        return "Public Domain Mark 1.0"
    return f"CC {lic.upper()} {ver or ''}".strip()


def api_get(path, params=None):
    params = dict(params or {})
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code != 429:
                sys.exit(f"Openverse API 錯誤 {e.code}：{body}")
            m = re.search(r"(\d+) seconds", body)
            wait = int(m.group(1)) + 2 if m else 30
            if attempt == 3 or wait > 120:
                sys.exit(f"Openverse 限流中（429），稍後再試。伺服器訊息：{body}")
            print(f"（Openverse 限流，{wait} 秒後自動重試…）", file=sys.stderr)
            time.sleep(wait)


def check(item):
    """回傳 (是否可用, 原因)。"""
    lic = (item.get("license") or "").lower()
    if "nc" in lic:
        return False, f"{lic} 是非商用（NC）授權"
    if lic not in ALLOWED:
        return False, f"{lic} 不在可商用白名單（cc0/pdm/by/by-sa/by-nd）"
    return True, ""


def flags(lic):
    out = []
    if lic in NEEDS_CREDIT:
        out.append("需標註出處")
    if lic in NO_MODIFY:
        out.append("ND禁止修改")
    if lic in SHARE_ALIKE:
        out.append("SA改作需同授權")
    return "、".join(out) or "免標註（仍建議列出）"


def fmt_dur(ms):
    if not ms:
        return "?"
    s = ms / 1000
    return f"{s:.1f}s" if s < 60 else f"{int(s // 60)}:{int(s % 60):02d}"


def cmd_search(a):
    params = {
        "q": a.query,
        "license_type": "commercial",  # 規則 1：一律限定可商用
        "page_size": min(a.n * 2, 20),   # 多抓一些，過濾後再取前 n 筆
        "filter_dead": "true",
        "mature": "false",
    }
    if a.kind == "audio" and a.category != "any":
        params["category"] = a.category
    if a.length:
        params["length"] = a.length
    if a.source:
        params["source"] = a.source
    data = api_get(f"{ENDPOINT[a.kind]}/", params)
    results = data.get("results", [])
    kept, dropped = [], []
    for it in results:
        ok, why = check(it)
        (kept if ok else dropped).append((it, why))
    kept = kept[: a.n]
    print(f"查詢：{a.query}（{a.kind}，license_type=commercial）"
          f" 共 {data.get('result_count')} 筆，本頁顯示 {len(kept)} 筆可用")
    if dropped:
        print(f"已再排除 {len(dropped)} 筆：" + "；".join(sorted({w for _, w in dropped})))
    print()
    for i, (it, _) in enumerate(kept, 1):
        lic = it["license"]
        extra = f"  長度 {fmt_dur(it.get('duration'))}" if a.kind == "audio" else \
                f"  {it.get('width')}x{it.get('height')}"
        print(f"[{i}] {it.get('title') or '(無標題)'}")
        print(f"    作者：{it.get('creator') or '(未知)'}　授權：{license_label(lic, it.get('license_version'))}"
              f"　→ {flags(lic)}")
        print(f"    來源：{it.get('foreign_landing_url')}　（{it.get('source')}，{it.get('filetype') or '?'}{extra}）")
        print(f"    id：{it['id']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump([it for it, _ in kept], f, ensure_ascii=False, indent=1)
    return kept


def safe_name(s):
    s = re.sub(r"[^\w\-]+", "_", s or "untitled", flags=re.UNICODE).strip("_")
    return s[:60] or "untitled"


def read_ledger():
    if not os.path.exists(LEDGER):
        return []
    with open(LEDGER, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_credits(rows=None):
    rows = read_ledger() if rows is None else rows
    os.makedirs(CREDIT_DIR, exist_ok=True)
    need = [r for r in rows if r["需標註出處"] == "是"]
    free = [r for r in rows if r["需標註出處"] != "是"]
    L = ["# 素材出處（Credits）", "",
         "由 `tools/openverse_cc.py` 依 `credits/授權清單.csv` 自動產生，請勿手改。", "",
         "## 必須標註（CC BY / BY-SA / BY-ND）— 放進遊戲的 Credits 畫面", ""]
    L += [f"- {r['標註文字']}" + ("（未經修改）" if r["禁止修改"] == "是" else "") for r in need] or ["- （目前沒有）"]
    L += ["", "## 公眾領域／CC0（不強制標註，列出以示感謝）", ""]
    L += [f"- \"{r['標題']}\" by {r['作者']} — {r['授權']} — {r['來源網址']}" for r in free] or ["- （目前沒有）"]
    nd = [r for r in rows if r["禁止修改"] == "是"]
    if nd:
        L += ["", "## ⚠ ND 素材：只能原樣使用，不可剪輯、變調、混音、裁切、調色", ""]
        L += [f"- {r['本機路徑']}（{r['標題']}）" for r in nd]
    with open(CREDITS_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def cmd_download(a):
    # 規則 3：下載前重新查一次授權，不信任搜尋快取
    it = api_get(f"{ENDPOINT[a.kind]}/{a.id}/")
    ok, why = check(it)
    if not ok:
        sys.exit(f"拒絕下載：{why}。")
    lic, ver = it["license"], it.get("license_version")
    url = it.get("url")
    if not url:
        sys.exit("這筆沒有可下載的檔案網址。")
    ext = (it.get("filetype") or os.path.splitext(urllib.parse.urlparse(url).path)[1].lstrip(".") or "bin").lower()
    sub = os.path.join(DL_DIR, a.kind)
    os.makedirs(sub, exist_ok=True)
    path = os.path.join(sub, f"{safe_name(it.get('title'))}_{it['id'][:8]}.{ext}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
            f.write(r.read())
    except Exception as e:  # noqa: BLE001
        sys.exit(f"下載失敗（{e}）。可到來源頁手動下載：{it.get('foreign_landing_url')}\n"
                 "手動下載後仍要記錄授權：加上 --record-only 再跑一次。")
    record(it, a.kind, path)


def cmd_record_only(a):
    it = api_get(f"{ENDPOINT[a.kind]}/{a.id}/")
    ok, why = check(it)
    if not ok:
        sys.exit(f"拒絕記錄：{why}。")
    record(it, a.kind, a.path or "(手動下載)")


def record(it, kind, path):
    lic, ver = it["license"], it.get("license_version")
    rel = os.path.relpath(path, ROOT) if os.path.isabs(path) else path
    label = license_label(lic, ver)
    attribution = (f"\"{it.get('title')}\" by {it.get('creator') or 'Unknown'}"
                   f" ({it.get('foreign_landing_url')}), licensed under {label}"
                   + (f" ({it.get('license_url')})" if it.get("license_url") else ""))
    row = {
        "下載日期": datetime.date.today().isoformat(),
        "類型": kind,
        "openverse_id": it["id"],
        "標題": it.get("title") or "",
        "作者": it.get("creator") or "",
        "作者網址": it.get("creator_url") or "",
        "授權": label,
        "授權版本": ver or "",
        "授權網址": it.get("license_url") or "",
        "來源網址": it.get("foreign_landing_url") or "",
        "檔案網址": it.get("url") or "",
        "本機路徑": rel.replace(os.sep, "/"),
        "需標註出處": "是" if lic in NEEDS_CREDIT else "否",
        "禁止修改": "是" if lic in NO_MODIFY else "否",
        "相同方式分享": "是" if lic in SHARE_ALIKE else "否",
        "標註文字": attribution,
    }
    rows = [r for r in read_ledger() if r["openverse_id"] != it["id"]] + [row]
    os.makedirs(CREDIT_DIR, exist_ok=True)
    with open(LEDGER, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig：Excel 開啟不亂碼
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    write_credits(rows)
    print(f"已存：{row['本機路徑']}")
    print(f"已記入授權清單：{os.path.relpath(LEDGER, ROOT)}（{label}）")
    if lic in NEEDS_CREDIT:
        print("★ 提醒：這是需要標註出處的授權，請把下面這行放進遊戲的 Credits：")
        print(f"  {attribution}")
    if lic in SHARE_ALIKE:
        print("★ BY-SA：若你修改了這個素材，修改後的素材也必須以 CC BY-SA 釋出。")
    if lic in NO_MODIFY:
        print("⚠ ND（禁止改作）：只能原樣使用，不可剪輯、變調、混音、裁切、調色。")


def main():
    p = argparse.ArgumentParser(description="Openverse 可商用素材工具")
    sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("search")
    s.add_argument("kind", choices=["audio", "image"])
    s.add_argument("query")
    s.add_argument("--n", type=int, default=8)
    s.add_argument("--category", default="any",
                   help="audio 分類：sound_effect、music…；預設 any 不限（Freesound 多半沒填分類）")
    s.add_argument("--length", help="audio 長度：shortest,short,medium,long")
    s.add_argument("--source", help="限定來源，如 freesound,wikimedia_audio")
    s.add_argument("--json", help="另存結果 JSON")
    d = sp.add_parser("download")
    d.add_argument("kind", choices=["audio", "image"])
    d.add_argument("id")
    d.add_argument("--record-only", action="store_true", help="不下載，只把已手動下載的檔記進清單")
    d.add_argument("--path", help="搭配 --record-only：檔案的本機路徑")
    sp.add_parser("credits")
    a = p.parse_args()
    if a.cmd == "search":
        cmd_search(a)
    elif a.cmd == "download":
        cmd_record_only(a) if a.record_only else cmd_download(a)
    else:
        write_credits()
        print(f"已更新 {os.path.relpath(CREDITS_MD, ROOT)}")


if __name__ == "__main__":
    main()
