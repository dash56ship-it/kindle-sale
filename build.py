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
from collections import Counter
import hashlib
import shutil
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

import priority
from articles import write_articles
from campaign_list import in_campaign, list_entry, load_banners, load_campaigns

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "items.json")
TEMPLATE = os.path.join(ROOT, "template.html")
# 新しいデザイン（売り場＋帯）。この日時より後の更新から切り替わる
NEW_TEMPLATE = os.path.join(ROOT, "template_new.html")
NEW_DESIGN_FROM = os.environ.get("NEW_DESIGN_FROM", "2026-12-27T12:00")
OUT_DIR = os.path.join(ROOT, "site")

SITE_NAME = os.environ.get("SITE_NAME", "漫画の窓口（セール速報）")
SITE_URL = os.environ.get("SITE_URL", "https://sale.sokogaiiblog.com").rstrip("/")
STATIC_DIR = os.path.join(ROOT, "static")  # カード用の画像など、そのまま公開するファイル

# 「新着」の判定用。前回のページと一緒に公開した seen.json（作品ごとの「初めて見た日時」）を読み込む。
# 規約上、作品名などのデータは保存しないので、作品は元に戻せない記号（ハッシュ）に変えて覚える。
SEEN_FILE = "seen.json"
NEW_HOURS = 24  # 初めて見てからこの時間以内なら「NEW」
JST = timezone(timedelta(hours=9))


def seen_key(name, author):
    salt = os.environ.get("SEEN_SALT", "")
    return hashlib.sha256(f"{salt}|{name}|{author}".encode("utf-8")).hexdigest()[:16]


def load_seen():
    """前回公開した seen.json を取ってくる。取れなければ None"""
    try:
        r = requests.get(f"{SITE_URL}/{SEEN_FILE}", timeout=20)
        if r.status_code == 200:
            return r.json().get("seen", {})
    except (requests.RequestException, ValueError):
        pass
    return None

# ジャンル（Amazonの分類名と同じ名前）
GENRES = ["少年マンガ", "青年マンガ", "少女マンガ", "女性マンガ"]  # この順に並べて見せる
# 同じ作品がたくさん並ぶときの精査: この冊数以上あって、ほとんど（この割合以上）が
# 「紙の本の価格なし・110円以下」なら、1話ずつ・分冊で売っている本とみなして作品ごと外す
SCRUTINY_VOLS = 8
SCRUTINY_RATIO = 0.8
FULL_PAGES = 120  # ページ数がこれ以上と分かっている本は、1話ずつの本ではなくふつうの単行本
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


# 番号のあとに作品名や副題がもう一度付いた題名: 「モブサイコ100（３） モブサイコ１００」「傑作集（1） 富江」
VOLUME_MID = re.compile(r"^(.+?)[\s　]*[（(]([0-9０-９]+)[)）][\s　]+(\S.*)$")
# これが付くものは、ふつうの巻とは別の本
SPECIAL = re.compile(r"特装|限定|付き|アンソロジー|ファンブック|ガイド|外伝")
# 「森の戦士ボノロン かめのこ島の巻」のように、番号の代わりに「○○の巻」で分かれている題名
NO_MAKI = re.compile(r"^(.+?)[\s　]+\S.*の巻$")


def split_title(title):
    """末尾の番号だけを見て「シリーズ名」と「巻数」に分ける"""
    t = LABEL.sub("", title).strip()
    t = LABEL.sub("", t).strip()
    vol = None
    m = NUM.search(t)
    if m:
        vol = int(m.group(1).translate(ZEN))
    base = BRACKET.sub("", VOLUME.sub("", t)).strip(" 　:：-－")
    return (base or t), vol


def series_of(title):
    """タイトルから「シリーズ名」と「巻数」を取り出す"""
    t = LABEL.sub("", LABEL.sub("", title).strip()).strip()
    m = VOLUME_MID.match(t)
    if m and not SPECIAL.search(t):
        base = BRACKET.sub("", m.group(1)).strip(" 　:：-－")
        if base:
            return base, int(m.group(2).translate(ZEN))
    m = NO_MAKI.match(t)
    if m:
        return m.group(1), None
    return split_title(title)


def author_set(authors):
    """作者名の書き方の違い（全角・半角、空白、「A・B」とまとめた書き方）をそろえる"""
    return {priority.norm(a) for name in authors or [] for a in re.split(r"[・×/／、,&＆]", name) if a.strip()}


def same_series(name1, authors1, name2, authors2):
    """作品名が同じで、作者が1人でも重なっていれば同じ作品"""
    return priority.norm(name1) == priority.norm(name2) and (not authors1 or not authors2 or bool(authors1 & authors2))


class Grouper:
    """本を作品ごとにまとめる。同じ名前でも作者がまったく違えば別の作品にする"""

    def __init__(self):
        self.names = {}

    def key(self, title, authors):
        name = priority.norm(series_of(title)[0])
        who = author_set(authors)
        groups = self.names.setdefault(name, [])
        for i, known in enumerate(groups):
            if not known or not who or known & who:
                known |= who
                return name, i
        groups.append(set(who))
        return name, len(groups) - 1


def is_sale(x):
    price, pct, pts = x["price"], x.get("saving_percent") or 0, x.get("points") or 0
    point_rate = (pts * 100 // price) if price else 0
    return price <= CHEAP_PRICE or pct >= BIG_DISCOUNT or point_rate >= POINT_RATE


def drop_episodes(vols):
    """単行本と単話が同じ名前で売られている作品から、単話だけ外す"""
    # 「作品名【単行本】（1）」と「作品名（1）」がある作品は、【単行本】のほうだけ残す
    books = [v for v in vols if "単行本" in v["t"]]
    if books:
        return books
    # クーポン対象の巻がある作品では、対象外で、紙の価格もページ数も分からない200円以下の本は単話とみなす
    if any(v["cp"] for v in vols):
        return [v for v in vols if v["cp"] or v["o"] or v["full"] or v["p"] > 200]
    return vols


# Kindle+のキャンペーンページ。リンクはアソシエイトの公式ツールで作ったもの（tag= 入り）に差し替えてもよい
KU_LINK = "https://www.amazon.co.jp/kindle-dbs/hz/subscribe/ku/"
KU_END = "2027-01-04"


def write_kindle_plus(tag, urls):
    """終了日までは案内を、過ぎたらトップページへ送るだけのページを作る"""
    out = os.path.join(OUT_DIR, "kindle-plus")
    os.makedirs(out, exist_ok=True)
    if datetime.now(JST).strftime("%Y-%m-%d") <= KU_END:
        link = KU_LINK
        if tag and "tag=" not in link:
            link += ("&" if "?" in link else "?") + "tag=" + quote(tag)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kindle_plus.html"), encoding="utf-8") as f:
            page = f.read().replace("__LINK__", html.escape(link))
        urls.append(SITE_URL + "/kindle-plus/")
    else:
        page = ('<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"><meta name="robots" content="noindex">'
                '<meta name="viewport" content="width=device-width, initial-scale=1"><title>キャンペーンは終了しました</title></head>'
                '<body><p>このキャンペーンは終了しました。</p><p><a href="/">セール中のマンガを見る</a></p></body></html>')
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def main():
    try:
        with open(DATA, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        sys.exit("[エラー] data/items.json がありません（先に collect.py を動かしてね）")

    campaigns = load_campaigns()
    groups, grouper = {}, Grouper()
    for x in data["items"]:
        camp = [i for i, c in enumerate(campaigns) if in_campaign(c, x)]
        if not is_sale(x) and not camp:
            continue
        name, vol = series_of(x["title"])
        key = grouper.key(x["title"], x.get("authors"))
        g = groups.setdefault(key, {"names": Counter(), "old": set(), "authors": x.get("authors") or [], "vols": [], "camp": set(),
                                    "sale": False, "coupon": 0, "part": 0, "genre": set(), "rank": 1, "fav": False})
        g["fav"] = g["fav"] or priority.is_favorite(x)
        g["names"][name] += 1
        g["old"].add((split_title(x["title"])[0], (x.get("authors") or [""])[0]))  # NEWの記録に使う名前
        g["rank"] = min(g["rank"], priority.rank(x))
        g["camp"].update(camp)
        g["genre"].update(i for i, name in enumerate(GENRES) if name in (x.get("nodes") or []))
        coupon = max([campaigns[i]["coupon"] for i in camp], default=0)
        g["coupon"] = max(g["coupon"], coupon)
        for i in camp:  # 「◯冊だけ対象（どの巻かは不明）」の作品
            if campaigns[i].get("list"):
                g["part"] = list_entry(campaigns[i]["list"], x)[3]
        g["sale"] = g["sale"] or is_sale(x) or coupon > 0
        g["vols"].append({
            "v": vol,
            "t": x["title"],
            "p": x["price"],
            "o": x.get("paper_price"),
            "s": x.get("saving_percent"),
            "pt": x.get("points") or 0,
            "u": x["url"],
            "i": x.get("image"),
            "cp": coupon,
            "full": str(x.get("pages") or "").isdigit() and int(x["pages"]) >= FULL_PAGES,
        })

    for g in groups.values():
        g["name"] = g["names"].most_common(1)[0][0]
        g["vols"] = drop_episodes(g["vols"])

    # まとめ漏れの点検: 作者が同じで、名前の出だしも同じ「1冊だけの作品」がたくさんあれば表示する
    alike = Counter((priority.norm(g["name"])[:6], priority.norm((g["authors"] or [""])[0]))
                    for g in groups.values() if len(g["vols"]) == 1)
    print("  まとめ漏れかも: " + " / ".join(f"{n[0]}…({n[1]}) {c}件" for n, c in alike.most_common(40) if c >= 3))

    dropped = []
    for key_ in list(groups):
        vols = groups[key_]["vols"]
        if len(vols) >= SCRUTINY_VOLS:
            if groups[key_]["fav"]:  # 推しの作者・作品は、電子版しか無くても外さない
                continue
            looks_episode = sum(1 for v in vols if not v["o"] and not v["full"] and 0 < v["p"] <= CHEAP_PRICE)
            if looks_episode >= len(vols) * SCRUTINY_RATIO:
                dropped.append((groups[key_]["name"], len(vols)))
                del groups[key_]
    if dropped:
        print(f"  精査で外した作品（1話ずつ・分冊の可能性が高い）: {len(dropped)} 作品")
        for name, n in sorted(dropped, key=lambda d: -d[1])[:40]:
            print(f"    {n:>3}冊 {name}")

    for g in groups.values():
        for v in g["vols"]:
            v.pop("full")
            v.pop("cp")

    prev = load_seen()
    now = datetime.now(JST)
    seen_out = {}
    series = []
    for key_, g in groups.items():
        vols = sorted(g["vols"], key=lambda v: (v["v"] is None, v["v"] or 0, v["t"]))
        prices = [v["p"] for v in vols]
        keys = [seen_key(*k) for k in sorted(g["old"])]
        if prev is None:
            first = "2000-01-01T00:00"   # 初回は全部「前からあった」扱い（全部NEWにならないように）
        else:
            known = [prev[k] for k in keys if prev.get(k)]
            first = min(known) if known else now.strftime("%Y-%m-%dT%H:%M")
        if g["sale"]:
            seen_out.update({k: first for k in keys})
        is_new = prev is not None and (now - datetime.fromisoformat(first).replace(tzinfo=JST)) < timedelta(hours=NEW_HOURS)
        nums = [v["v"] for v in vols if v["v"] is not None]
        series.append({
            "n": g["name"],
            "a": g["authors"][:2],
            "img": next((v["i"] for v in vols if v["i"]), None),
            "min": min(prices),
            "max": max(prices),
            "off": min(99, max((v["s"] or 0) for v in vols)),  # 1円の本が「100%OFF」と出ないように
            "ptr": max(((v["pt"] * 100 // v["p"]) if v["p"] else 0) for v in vols),
            "range": [min(nums), max(nums)] if nums else None,
            "sum": sum(prices),
            "osum": sum(v["o"] for v in vols) if all(v["o"] for v in vols) else None,
            "c": sorted(g["camp"]),
            "s": g["sale"],
            "cp": g["coupon"],
            "part": g["part"],
            "r": g["rank"],
            "g": sorted(g["genre"]),
            "t": first,
            "new": is_new,
            "vols": vols,
        })
    series.sort(key=lambda s: (s["r"], -len(s["vols"]), s["min"]))

    for i, c in enumerate(campaigns):
        c["count"] = sum(1 for s in series if i in s["c"])
        c["id"] = hashlib.md5(c["name"].encode("utf-8")).hexdigest()[:6]  # 共有URL用の短い名前
        for k in ("node", "label", "price", "key", "max", "off", "words", "pt", "list"):
            c.pop(k, None)
    genres = [{"name": n.replace("マンガ", ""), "count": sum(1 for s in series if s["s"] and i in s["g"])}
              for i, n in enumerate(GENRES)]
    os.makedirs(OUT_DIR, exist_ok=True)
    live = [(i, c) for i, c in enumerate(campaigns) if c["count"] > 0]
    camp_links = "".join(f'<a href="/c/{c["id"]}/">{html.escape(c["name"])}</a>' for _, c in live)
    tag = os.environ.get("PARTNER_TAG", "").strip()
    banners = ""
    for b in load_banners():
        if b["url"].startswith("/"):  # サイトの中のページへの案内
            banners += (f'<a class="banner" href="{html.escape(b["url"])}">'
                        f'<b>{html.escape(b["name"] + (f"（{b['end']}まで）" if b["end"] else ""))}</b>'
                        f'<span>{html.escape(b["text"])}</span></a>')
            continue
        url = b["url"] + (("&" if "?" in b["url"] else "?") + "tag=" + quote(tag) if tag else "")
        until = f"（{b['end']}まで）" if b["end"] else ""
        banners += (f'<a class="banner" href="{html.escape(url)}" target="_blank" rel="nofollow sponsored noopener">'
                    f'<b>{html.escape(b["name"] + until)}</b><span>{html.escape(b["text"])}</span></a>')
    common = {"updated": data["updated"], "site": SITE_NAME, "url": SITE_URL,
              "campaigns": campaigns, "genres": genres, "bulk": BULK_VOLS}

    def write_page(path, page_series, title, desc, lead, preset=None):
        page_url = SITE_URL + "/" + (path + "/" if path else "")
        payload = json.dumps({**common, "page": page_url, "preset": preset, "series": page_series},
                             ensure_ascii=False, separators=(",", ":"))
        payload = payload.replace("</", "<\\/")  # ページの中に安全に埋め込むため
        page = template
        page = page.replace("__TITLE__", html.escape(title))
        page = page.replace("__PAGE_URL__", html.escape(page_url))
        page = page.replace("__LEAD__", lead)
        page = page.replace("__BANNERS__", banners)
        page = page.replace("__CAMPAIGN_LINKS__", f"<p class=\"camplinks\">開催中のセール：{camp_links}</p>" if camp_links else "")
        page = page.replace("__SITE_NAME__", html.escape(SITE_NAME))
        page = page.replace("__SITE_URL__", html.escape(SITE_URL))
        page = page.replace("__DESCRIPTION__", html.escape(desc))
        page = page.replace("__SHARE_TEXT__", quote(title))
        page = page.replace("__UPDATED__", html.escape(data["updated"]))
        page = page.replace("__DATA__", payload)
        out = os.path.join(OUT_DIR, path) if path else OUT_DIR
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
            f.write(page)
        return page_url

    new_design = now.strftime("%Y-%m-%dT%H:%M") >= NEW_DESIGN_FROM
    print(f"  デザイン: {'新' if new_design else '旧'}")
    with open(NEW_TEMPLATE if new_design else TEMPLATE, encoding="utf-8") as f:
        template = f.read()

    # 読みもの（記事）。公開中の記事があるときだけ、上のタブに「読みもの」を出す
    articles = write_articles(OUT_DIR, SITE_URL, SITE_NAME, series, campaigns, data["updated"], tag,
                              drafts=bool(os.environ.get("SHOW_DRAFTS")))
    template = template.replace("__READS_TAB__", '<a href="/r/">読みもの</a>' if articles else "")
    print(f"  読みもの: {len(articles)} ページ")

    # トップページ
    sale_count = sum(1 for x in series if x["s"])
    urls = [write_page("", series, f"{SITE_NAME}｜Kindleマンガのセールまとめ",
                       f"Kindleマンガのセール・ポイント還元を1日2回自動でまとめています。"
                       f"今セール中の作品は{sale_count}作品（{data['updated']}時点）。", "")]

    # キャンペーンごとのページ（検索で「〇〇セール 対象作品」と探す人向け）
    for i, c in live:
        page_series = [x for x in series if i in x["c"]]
        until = f"{c['end']}まで" if c["end"] else ""
        title = f"{c['name']} 対象作品一覧（{c['count']}作品）｜{SITE_NAME}"
        desc = (f"Kindleの「{c['name']}」{until}開催中。対象のマンガ{c['count']}作品をまとめました。"
                f"価格は{data['updated']}時点のものです。")
        lead = (f'<section class="lead"><h2>{html.escape(c["name"])}</h2>'
                f'<p>{html.escape(until + "開催中・" if until else "")}対象{c["count"]}作品</p>'
                + (f'<p>Amazonの商品ページでクーポンを適用すると{"割引になります。割引率は作品ごとに違い、クーポンは予告なく終わることがあります" if c["coupon"] == 1 else str(c["coupon"]) + "%OFF"}。表示価格はクーポン使用前です</p>' if c["coupon"] else "") +
                f'<a href="/">← すべてのセールを見る</a></section>')
        urls.append(write_page(f"c/{c['id']}", page_series, title, desc, lead, preset=i))

    urls += [SITE_URL + a["url"] for a in ([{"url": "/r/"}] if articles else []) + articles]
    urls.append(SITE_URL + "/about/")
    write_kindle_plus(tag, urls)
    # 検索エンジン向けのサイトの地図
    today = datetime.now(JST).strftime("%Y-%m-%d")
    with open(os.path.join(OUT_DIR, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        for u in urls:
            f.write(f"  <url><loc>{html.escape(u)}</loc><lastmod>{today}</lastmod></url>\n")
        f.write("</urlset>\n")
    with open(os.path.join(OUT_DIR, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
    print(f"  キャンペーンページ: {len(live)} ページ")
    if os.path.isdir(STATIC_DIR):
        shutil.copytree(STATIC_DIR, OUT_DIR, dirs_exist_ok=True)
    if new_design:  # 運営者情報やKindle+のページも、新しいデザインの色と文字に合わせる
        for name in ("about/index.html", "kindle-plus/index.html", "404.html"):
            path = os.path.join(OUT_DIR, name)
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as f:
                page = f.read()
            for old, new in (("#ff5a36", "#17204a"), ("#fff8ef", "#ffffff"), ("#2b2118", "#17204a"), ("#f0e3d3", "#d8dbe8"),
                             ("#7a6a5c", "#5d6484"), ("#ffb300", "#ffdd2d"), ("M+PLUS+Rounded+1c:wght@500;700;800", "Noto+Sans+JP:wght@500;700;900"),
                             ("M PLUS Rounded 1c", "Noto Sans JP"), ("ogp-v3", "ogp-v6")):
                page = page.replace(old, new)
            with open(path, "w", encoding="utf-8") as f:
                f.write(page)
    with open(os.path.join(OUT_DIR, SEEN_FILE), "w", encoding="utf-8") as f:
        json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M"), "seen": seen_out}, f, separators=(",", ":"))
    print(f"  新着: {sum(1 for x in series if x['new'] and x['s'])} シリーズ"
          f"（前回の記録 {'あり' if prev is not None else 'なし（初回）'}）")
    total_vols = sum(len(s["vols"]) for s in series)
    print(f"ページを作成: {len(series)} シリーズ / {total_vols} 冊")
    for c in campaigns:
        print(f"  キャンペーン「{c['name']}」: {c['count']} シリーズ")
    print(f"  先に見せる作品: {sum(1 for s in series if s['s'] and s['r'] == 0)} / 後ろに回す作品: {sum(1 for s in series if s['s'] and s['r'])}")
    print("  ジャンル: " + " / ".join(f"{g['name']} {g['count']}" for g in genres))
    print(f"  まとめ買い向き（{BULK_VOLS}冊以上）: {sum(1 for x in series if x['s'] and len(x['vols']) >= BULK_VOLS)} シリーズ")


if __name__ == "__main__":
    main()
