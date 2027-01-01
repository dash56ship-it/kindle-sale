"""読みもの（記事）のページを作る。文章は articles/ の中のテキスト、表紙と値段は更新のたびにAPIから取る"""
import html
import json
import os
import re
from urllib.parse import quote

import priority

ROOT = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(ROOT, "articles")
DATA = os.path.join(ROOT, "data", "articles.json")  # 表紙と値段（保存せず、更新のたびに使い捨て）
REL = 'target="_blank" rel="nofollow sponsored noopener"'


def load_articles(drafts=False):
    """記事を新しい順に返す。下書きは drafts=True のときだけ含める"""
    out = []
    for name in sorted(os.listdir(FOLDER)) if os.path.isdir(FOLDER) else []:
        if not name.endswith(".txt"):
            continue
        a = {"id": name[:-4], "状態": "下書き", "タイトル": "", "日付": "", "lead": [], "works": []}
        with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
            for line in map(str.strip, f):
                key = line.split(":", 1)[0]
                if not line or (line.startswith("#") and not line.startswith("## ")):
                    continue
                if line.startswith("## "):
                    p = [x.strip() for x in line[3:].split("|")] + ["", "", "", ""]
                    a["works"].append({"name": p[0], "author": p[1], "asin": p[2], "total": p[3], "site": p[4] or p[0], "text": []})
                elif not a["works"] and not a["lead"] and key in ("状態", "タイトル", "日付"):
                    a[key] = line.split(":", 1)[1].strip()
                else:
                    (a["works"][-1]["text"] if a["works"] else a["lead"]).append(line)
        if a["状態"] == "公開" or drafts:
            out.append(a)
    return sorted(out, key=lambda a: (a["日付"], a["id"]), reverse=True)


def yen(n):
    return f"{int(n):,}<s>円</s>"


def offer(work, book, series, campaigns):
    """帯の中身を返す: (色, 小さい文字, 値段, 下の説明)。セール中ならサイトの一覧と同じ内容、そうでなければ1巻の値段"""
    names = {priority.norm(work["site"]), priority.norm(work["name"])}
    # 「原作：◯◯／漫画：◯◯」と書いてあるときは、どちらか1人でも合えば同じ作品とみなす
    writers = [priority.norm(x.split("：")[-1]) for x in work["author"].split("／") if x.strip()]
    s = next((s for s in series if s["s"] and priority.norm(s["n"]) in names
              and any(w in priority.norm(a) for a in s["a"] for w in writers)), None)
    if not s:
        return ("no", "1巻", yen(book["price"]), "") if book and book.get("price") else ("", "", "", "")
    many = len(s["vols"]) > 1
    if s["cp"] and (s["off"] < 50 if s["cp"] == 1 else s["cp"] > s["off"]):
        color, label = "cp", "クーポンで割引" if s["cp"] == 1 else f"クーポンで{s['cp']}%OFF"
    elif s["ptr"] >= 20 and s["off"] < 20:
        color, label = "pt", f"{s['ptr']}%ポイント還元"
    else:
        color, label = "", (f"{'最大' if many else ''}{s['off']}%OFF" if s["off"] > 0 else "セール価格")
    price = ("<s>各</s>" if many else "") + yen(s["min"]) if s["min"] == s["max"] else f"{int(s['min']):,}<s>円〜</s>"
    if s.get("part"):
        vols = f"{s['part']}冊が対象"
    elif s["range"]:
        a, b = s["range"]
        vols = f"{a}巻がセール中" if a == b else f"{a}〜{b}巻のうち{len(s['vols'])}冊がセール中" if b - a + 1 != len(s["vols"]) else f"{a}〜{b}巻がセール中"
    else:
        vols = "セール中"
    camp = next((campaigns[i] for i in s["c"]), None)
    until = f"（{camp['end']}まで）" if camp and camp.get("end") else ""
    return color, label, price, vols + until + ("。クーポン使用前の価格" if color == "cp" else "")


def work_keys(w):
    """作品名の照合用（全角・半角、大文字・小文字、空白の違いは無視する）"""
    return {priority.norm(w["name"]), priority.norm(w["site"])}


def related(w, here, arts, limit=2):
    """その作品に関係する、ほかの記事を最大2本: 1. その作品が主役の記事  2. その作品が登場する記事"""
    keys = work_keys(w)
    others = [a for a in arts if a is not here]
    hero = []
    for a in others:
        m = re.match(r"(.+?)好きにおすすめ", a["タイトル"])
        if m and priority.norm(m.group(1)) in keys:
            hero.append(a)
    also = [a for a in others if a not in hero and any(keys & work_keys(x) for x in a["works"])]
    return ([("この作品が好きなら", a) for a in hero] + [("この記事にも登場", a) for a in also])[:limit]


def work_html(i, w, book, series, campaigns, tag, links=()):
    link = (book or {}).get("url") or f"https://www.amazon.co.jp/dp/{w['asin']}" + (f"?tag={quote(tag)}" if tag else "")
    link = html.escape(link)
    color, label, price, under = offer(w, book, series, campaigns)
    img = (book or {}).get("image")
    cover = f'<img src="{html.escape(img)}" alt="{html.escape(w["name"])} 1巻の表紙" loading="lazy">' if img else f"<span>{html.escape(w['name'])}</span>"
    obi = f'<span class="obi {color}"><small>{label}</small>{price}</span>' if price else ""
    more = "".join(f'<p class="more">{label}：<a href="/r/{a["id"]}/">{html.escape(a["タイトル"])}</a></p>' for label, a in links)
    return f'''<section class="work">
  <a class="go" href="{link}" {REL}><span class="cover">{cover}</span>{obi}</a>
  <div class="head"><h2>{html.escape(w["name"])}</h2><p>{html.escape(w["author"])}{"　" + html.escape(w["total"]) if w["total"] else ""}</p>
  {f'<p class="on">{under}</p>' if under else ""}</div>
  <div class="text">{"".join(f"<p>{html.escape(t)}</p>" for t in w["text"])}
  <a class="buy" href="{link}" {REL}>『{html.escape(w["name"])}』をAmazonで見る</a>{more}</div>
</section>'''


def write_articles(out_dir, site_url, site_name, series, campaigns, updated, tag, drafts=False):
    """記事のページを作り、[{"url", "title"}, ...] を返す"""
    try:
        with open(DATA, encoding="utf-8") as f:
            books = json.load(f)
    except (FileNotFoundError, ValueError):
        books = {}
    with open(os.path.join(ROOT, "article.html"), encoding="utf-8") as f:
        template = f.read()
    arts = load_articles(drafts)
    done = []
    for a in arts:
        path = f"/r/{a['id']}/"
        others = "".join(f'<li><a href="/r/{o["id"]}/">{html.escape(o["タイトル"])}</a></li>' for o in arts if o is not a)
        y, m, d = (int(x) for x in a["日付"].split("-"))
        page = template
        for key, value in {
            "__TITLE__": html.escape(a["タイトル"]), "__PAGE_URL__": html.escape(site_url + path),
            "__DESCRIPTION__": html.escape(("、".join(w["name"] for w in a["works"]) + "を紹介。今の値段とセール情報つき。")),
            "__LEAD__": "".join(f"<p>{html.escape(t)}</p>" for t in a["lead"]),
            "__WORKS__": "\n".join(work_html(i, w, books.get(w["asin"]), series, campaigns, tag, related(w, a, arts)) for i, w in enumerate(a["works"], 1)),
            "__OTHERS__": f"<h2>ほかの読みもの</h2><ul>{others}</ul>" if others else "",
            "__DATE__": f"{y}年{m}月{d}日", "__UPDATED__": html.escape(updated),
            "__SHARE_TEXT__": quote(a["タイトル"]), "__SITE_NAME__": html.escape(site_name), "__SITE_URL__": html.escape(site_url),
        }.items():
            page = page.replace(key, value)
        out = os.path.join(out_dir, "r", a["id"])
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
            f.write(page)
        done.append({"url": path, "title": a["タイトル"]})
    return done
