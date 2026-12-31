"""campaigns.txt（今やっているキャンペーンの一覧）を読み込む。collect.py と build.py で共通に使う"""
import os
from datetime import date, datetime, timedelta, timezone

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "campaigns.txt")


def load_list(name):
    """手作りの対象リスト（1行に「作品名 | 最初の巻-最後の巻 | ◯冊 | 作者名」）を読む: [(作品名, 最初, 最後, 冊数, 作者名), ...]
    冊数は「何冊かは分かるが、どの巻かは分からない」ときだけ書く。書いてなければ 0
    作者名は、作品名だけでは検索で見つからないときに書く"""
    out = []
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        for line in f:
            line = line.split("#")[0].strip()
            if "|" in line:
                title, span, part, author = ([x.strip() for x in line.split("|")] + ["", ""])[:4]
                lo, _, hi = span.partition("-")
                out.append((title, int(lo), int(hi or lo), int(part.rstrip("冊") or 0), author))
    return out


def list_entry(entries, item):
    """この本が当てはまる行を返す（なければ None）"""
    from build import series_of  # build.py もこのファイルを使うので、使うときに読み込む
    import priority
    name, vol = series_of(item.get("title", ""))
    if vol is None or ("文庫" in item["title"] and "コミック" not in item["title"]):  # 同じ題名の小説版は入れない
        return None
    return next((e for e in entries if priority.norm(e[0]) == priority.norm(name) and e[1] <= vol <= e[2]), None)


def in_list(entries, item):
    return list_entry(entries, item) is not None


def load_campaigns():
    """今日やっているキャンペーンだけ返す（終了日を過ぎたものは返さない）"""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    out = []
    try:
        with open(PATH, encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split("|")] + ["", "", "", "", "", "", "", ""]
                name, key, end_s, node = parts[0], parts[1], parts[2], parts[3]
                if not name or not key:
                    continue
                # 日付の前に ? を付けると「終了日は未確認」。サイトには出さず、その日を過ぎたら消すだけに使う
                unsure = end_s.startswith("?")
                end = date.fromisoformat(end_s.lstrip("?")) if end_s else None
                if end and end < today:
                    continue
                # 「レーベル名@値段」と書くと、分類ではなく「タイトルにレーベル名を含み、その値段の本」で見分ける
                label, price = None, None
                if "@" in key:
                    label, p = key.rsplit("@", 1)
                    price = int(p)
                out.append({"name": name, "key": key, "node": node, "label": label, "price": price,
                            "max": int(parts[4]) if parts[4] else None,
                            "coupon": int(parts[5]) if parts[5] else 0,
                            "off": int(parts[6]) if parts[6] else 0,
                            "words": parts[7].split(),
                            "pt": int(parts[8]) if parts[8] else 0,
                            "list": load_list(key[5:]) if key.startswith("list:") else None,
                            "until": end.isoformat() if end and not unsure else "",  # 残り日数の計算用
                            "end": f"{end.month}/{end.day}" if end and not unsure else ""})
    except FileNotFoundError:
        pass
    return out


def load_banners():
    """banners.txt から、今日やっている案内だけ返す"""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    out = []
    try:
        with open(os.path.join(os.path.dirname(PATH), "banners.txt"), encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                name, text, url, end_s = ([p.strip() for p in line.split("|")] + [""] * 4)[:4]
                end = date.fromisoformat(end_s) if end_s else None
                if end and end < today:
                    continue
                out.append({"name": name, "text": text, "url": url, "end": f"{end.month}/{end.day}" if end else ""})
    except FileNotFoundError:
        pass
    return out


def in_campaign(c, item):
    """その本がキャンペーンの対象か"""
    if c.get("list") is not None:
        return in_list(c["list"], item)
    if c.get("label"):
        return any(l in item.get("title", "") for l in c["label"].split("/")) and item.get("price") == c["price"]
    if c.get("max") is not None and item.get("price", 0) > c["max"]:
        return False
    if c.get("off"):  # 割引されていない巻も混ざるセール: ○%以上安い本か、110円以下の本だけ
        price, paper = item.get("price") or 0, item.get("paper_price") or 0
        pages = str(item.get("pages") or "")
        # 紙の価格が無い本は割引率が分からないので、120ページ以上の単行本が400円以下なら割引とみなす
        cheap_book = not paper and price <= 400 and pages.isdigit() and int(pages) >= 120
        if not (price <= 110 or cheap_book or (paper and (paper - price) / paper * 100 >= c["off"])):
            return False
    if c.get("pt") and (item.get("points") or 0) * 100 < c["pt"] * (item.get("price") or 0):  # ポイント還元が○%以上の本だけ
        return False
    # 分類IDがあるときは、IDだけで判定する。
    # 名前で見ると「Amazonマンガ毎週末セール 8月第4週」のような、終わったセールの分類にも当てはまってしまう
    if c.get("node"):
        return c["node"] in (item.get("node_ids") or {}) or c["node"] in (item.get("nids") or [])
    return any(c["key"] in n for n in (item.get("nodes") or []))
