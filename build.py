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
import hashlib
import shutil
import sys
from urllib.parse import quote

from campaign_list import in_campaign, load_campaigns

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "items.json")
TEMPLATE = os.path.join(ROOT, "template.html")
OUT_DIR = os.path.join(ROOT, "site")

SITE_NAME = os.environ.get("SITE_NAME", "漫画の窓口（セール速報）")
SITE_URL = os.environ.get("SITE_URL", "https://sale.sokogaiiblog.com").rstrip("/")
STATIC_DIR = os.path.join(ROOT, "static")  # カード用の画像など、そのまま公開するファイル

# ジャンル（Amazonの分類名と同じ名前）
GENRES = ["少年マンガ", "青年マンガ", "少女マンガ", "女性マンガ"]
# 「まとめ買い向き」とみなす冊数
BULK_VOLS = 10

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
        camp = [i for i, c in enumerate(campaigns) if in_campaign(c, x)]
        if not is_sale(x) and not camp:
            continue
        name, vol = series_of(x["title"])
        key = (name, (x.get("authors") or [""])[0])
        g = groups.setdefault(key, {"name": name, "authors": x.get("authors") or [], "vols": [], "camp": set(),
                                    "sale": False, "genre": set()})
        g["camp"].update(camp)
        g["genre"].update(i for i, name in enumerate(GENRES) if name in (x.get("nodes") or []))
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
            "sum": sum(prices),
            "osum": sum(v["o"] for v in vols) if all(v["o"] for v in vols) else None,
            "c": sorted(g["camp"]),
            "s": g["sale"],
            "g": sorted(g["genre"]),
            "vols": vols,
        })
    series.sort(key=lambda s: (-len(s["vols"]), s["min"]))

    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    for i, c in enumerate(campaigns):
        c["count"] = sum(1 for s in series if i in s["c"])
        c["id"] = hashlib.md5(c["name"].encode("utf-8")).hexdigest()[:6]  # 共有URL用の短い名前
        for k in ("node", "label", "price", "key"):
            c.pop(k, None)
    genres = [{"name": n.replace("マンガ", ""), "count": sum(1 for s in series if s["s"] and i in s["g"])}
              for i, n in enumerate(GENRES)]
    payload = json.dumps({"updated": data["updated"], "site": SITE_NAME, "url": SITE_URL,
                          "campaigns": campaigns, "genres": genres,
                          "bulk": BULK_VOLS, "series": series}, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")  # ページの中に安全に埋め込むため
    desc = (f"Kindleマンガのセール・無料・ポイント還元を1日2回自動でまとめています。"
            f"今セール中の作品は{sum(1 for x in series if x['s'])}作品（{data['updated']}時点）。")
    page = page.replace("__SITE_NAME__", html.escape(SITE_NAME))
    page = page.replace("__SITE_URL__", html.escape(SITE_URL))
    page = page.replace("__DESCRIPTION__", html.escape(desc))
    page = page.replace("__SHARE_TEXT__", quote(f"Kindleマンガのセール・無料・ポイント還元まとめ｜{SITE_NAME}"))
    page = page.replace("__UPDATED__", html.escape(data["updated"]))
    page = page.replace("__DATA__", payload)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    if os.path.isdir(STATIC_DIR):
        shutil.copytree(STATIC_DIR, OUT_DIR, dirs_exist_ok=True)
    total_vols = sum(len(s["vols"]) for s in series)
    print(f"ページを作成: {len(series)} シリーズ / {total_vols} 冊")
    for c in campaigns:
        print(f"  キャンペーン「{c['name']}」: {c['count']} シリーズ")
    print("  ジャンル: " + " / ".join(f"{g['name']} {g['count']}" for g in genres))
    print(f"  まとめ買い向き（{BULK_VOLS}冊以上）: {sum(1 for x in series if x['s'] and len(x['vols']) >= BULK_VOLS)} シリーズ")


if __name__ == "__main__":
    main()
