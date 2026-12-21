"""
集めたデータ（data/items.json）から、サイトのページ（site/index.html）を作るスクリプト。

- 同じ作品の巻はシリーズにまとめる
- Amazonへのリンクは、APIがくれたURLをそのまま使う（規約で編集禁止）
- 値段の横に「いつ時点の値段か」と注意書きを出す（規約で必須）
"""
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "items.json")
TEMPLATE = os.path.join(ROOT, "template.html")
CAMPAIGNS = os.path.join(ROOT, "campaigns.txt")
OUT_DIR = os.path.join(ROOT, "site")

SITE_NAME = os.environ.get("SITE_NAME", "マンガセール速報")

# 「セール」とみなす条件
CHEAP_PRICE = 110      # この値段以下
BIG_DISCOUNT = 50      # 紙の本より何%以上安い
POINT_RATE = 20        # ポイント還元が何%以上

LABEL = re.compile(r"\s*[（(](?![0-9０-９]+[)）])[^（()）]*[)）]\s*$")       # 末尾の (ジャンプコミックスDIGITAL)
VOLUME = re.compile(
    r"[\s　]*(?:第?[0-9０-９]+(?:巻|集)?|[（(][0-9０-９]+[)）]|vol\.?\s*[0-9０-９]+|Vol\.?\s*[0-9０-９]+)"
    r"[\s　]*(?:【[^】]*】)?[\s　]*$"
)
NUM = re.compile(r"[（(]?([0-9０-９]+)[)）]?(?:巻|集)?[\s　]*(?:【[^】]*】)?[\s　]*$")
BRACKET = re.compile(r"【[^】]*】")
ZEN = str.maketrans("０１２３４５６７８９", "0123456789")


def series_of(title):
    """タイトルから「シリーズ名」と「巻数」を取り出す"""
    t = LABEL.sub("", title).strip()
    t = LABEL.sub("", t).strip()
    vol = None
    m = NUM.search(t)
    if m:
        vol = int(m.group(1).translate(ZEN))
    base = BRACKET.sub("", VOLUME.sub("", t)).strip(" 　:：-－")
    return (base or t), vol


def load_campaigns():
    """campaigns.txt から、今日やっているキャンペーンだけ読み込む"""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    out = []
    try:
        with open(CAMPAIGNS, encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split("|")]
                if len(parts) < 2:
                    continue
                end = date.fromisoformat(parts[2]) if len(parts) > 2 and parts[2] else None
                if end and end < today:
                    continue
                out.append({"name": parts[0], "key": parts[1],
                            "end": f"{end.month}/{end.day}" if end else ""})
    except FileNotFoundError:
        pass
    return out


def is_sale(x):
    price, pct, pts = x["price"], x.get("saving_percent") or 0, x.get("points") or 0
    point_rate = (pts * 100 // price) if price else 0
    return price == 0 or price <= CHEAP_PRICE or pct >= BIG_DISCOUNT or point_rate >= POINT_RATE


def main():
    try:
        with open(DATA, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        sys.exit("[エラー] data/items.json がありません（先に collect.py を動かしてね）")

    campaigns = load_campaigns()
    groups = {}
    for x in data["items"]:
        camp = [i for i, c in enumerate(campaigns) if any(c["key"] in n for n in (x.get("nodes") or []))]
        if not is_sale(x) and not camp:
            continue
        name, vol = series_of(x["title"])
        key = (name, (x.get("authors") or [""])[0])
        g = groups.setdefault(key, {"name": name, "authors": x.get("authors") or [], "vols": [], "camp": set(),
                                    "sale": False})
        g["camp"].update(camp)
        g["sale"] = g["sale"] or is_sale(x)
        g["vols"].append({
            "v": vol,
            "t": x["title"],
            "p": x["price"],
            "o": x.get("paper_price"),
            "s": x.get("saving_percent"),
            "pt": x.get("points") or 0,
            "u": x["url"],
            "i": x.get("image"),
        })

    series = []
    for g in groups.values():
        vols = sorted(g["vols"], key=lambda v: (v["v"] is None, v["v"] or 0, v["t"]))
        prices = [v["p"] for v in vols]
        nums = [v["v"] for v in vols if v["v"] is not None]
        series.append({
            "n": g["name"],
            "a": g["authors"][:2],
            "img": next((v["i"] for v in vols if v["i"]), None),
            "min": min(prices),
            "max": max(prices),
            "off": max((v["s"] or 0) for v in vols),
            "ptr": max(((v["pt"] * 100 // v["p"]) if v["p"] else 0) for v in vols),
            "range": [min(nums), max(nums)] if nums else None,
            "c": sorted(g["camp"]),
            "s": g["sale"],
            "vols": vols,
        })
    series.sort(key=lambda s: (-len(s["vols"]), s["min"]))

    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    for i, c in enumerate(campaigns):
        c["count"] = sum(1 for s in series if i in s["c"])
    payload = json.dumps({"updated": data["updated"], "campaigns": campaigns, "series": series}, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")  # ページの中に安全に埋め込むため
    page = page.replace("__SITE_NAME__", html.escape(SITE_NAME))
    page = page.replace("__UPDATED__", html.escape(data["updated"]))
    page = page.replace("__DATA__", payload)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    total_vols = sum(len(s["vols"]) for s in series)
    print(f"ページを作成: {len(series)} シリーズ / {total_vols} 冊")
    for c in campaigns:
        print(f"  キャンペーン「{c['name']}」: {c['count']} シリーズ")


if __name__ == "__main__":
    main()
