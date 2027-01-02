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


def related(w, here, arts):
    """その作品が主役の記事（「〇〇好きにおすすめ」の〇〇がその作品）を返す。登場するだけの記事には案内しない"""
    keys = work_keys(w)
    for a in arts:
        m = re.match(r"(.+?)好きにおすすめ", a["タイトル"])
        if a is not here and m and priority.norm(m.group(1)) in keys:
            return a
    return None


def work_html(i, w, book, series, campaigns, tag, hero=None):
    link = (book or {}).get("url") or f"https://www.amazon.co.jp/dp/{w['asin']}" + (f"?tag={quote(tag)}" if tag else "")
    link = html.escape(link)
    color, label, price, under = offer(w, book, series, campaigns)
    img = (book or {}).get("image")
    cover = f'<img src="{html.escape(img)}" alt="{html.escape(w["name"])} 1巻の表紙" loading="lazy">' if img else f"<span>{html.escape(w['name'])}</span>"
    obi = f'<span class="obi {color}"><small>{label}</small>{price}</span>' if price else ""
    more = f'<p class="more"><a href="/r/{hero["id"]}/">{html.escape(w["name"])}好きにおすすめの漫画はこちら</a></p>' if hero else ""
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
        others = "".join(f'<li><a href="/r/{o["id"]}/">{html.escape(o["タイトル"])}</a></li>' for o in [o for o in arts if o is not a][:5])
        y, m, d = (int(x) for x in a["日付"].split("-"))
        page = template
        for key, value in {
            "__TITLE__": html.escape(a["タイトル"]), "__PAGE_URL__": html.escape(site_url + path),
            "__DESCRIPTION__": html.escape(("、".join(w["name"] for w in a["works"]) + "を紹介。今の値段とセール情報つき。")),
            "__LEAD__": "".join(f"<p>{html.escape(t)}</p>" for t in a["lead"]),
            "__WORKS__": "\n".join(work_html(i, w, books.get(w["asin"]), series, campaigns, tag, related(w, a, arts)) for i, w in enumerate(a["works"], 1)),
            "__OTHERS__": f"<h2>ほかの読みもの</h2><ul>{others}</ul><a class=\"all\" href=\"/r/\">読みものをすべて見る</a>" if others else "",
            "__DATE__": f"{y}年{m}月{d}日", "__UPDATED__": html.escape(updated),
            "__SHARE_TEXT__": quote(a["タイトル"]), "__SITE_NAME__": html.escape(site_name), "__SITE_URL__": html.escape(site_url),
        }.items():
            page = page.replace(key, value)
        out = os.path.join(out_dir, "r", a["id"])
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
            f.write(page)
        done.append({"url": path, "title": a["タイトル"]})
    if arts:
        write_index(out_dir, site_url, site_name, arts, books, template)
    return done


def write_index(out_dir, site_url, site_name, arts, books, template):
    """読みものの一覧ページ /r/ を作る。記事が8本以上になったら、さがす欄も出す"""
    def item(a):
        covers = ""
        for w in a["works"][:4]:
            img = (books.get(w["asin"]) or {}).get("image")
            covers += "<i>" + (f'<img src="{html.escape(img)}" alt="" loading="lazy">' if img else html.escape(w["name"])) + "</i>"
        words = priority.norm(a["タイトル"] + "".join(w["name"] + w["author"] for w in a["works"]))
        return f'<a class="item" href="/r/{a["id"]}/" data-w="{html.escape(words)}"><b>{html.escape(a["タイトル"])}</b><span>{covers}</span></a>'

    find = """<input class="find" id="find" type="search" placeholder="作品名・作者名でさがす" aria-label="作品名・作者名でさがす">
  <p id="none" hidden>見つかりませんでした。別の作品名でさがしてみてください。</p>
  <script>
  document.getElementById("find").oninput = e => {
    const q = e.target.value.normalize("NFKC").replace(/[\\s・･]/g, "").toLowerCase();
    let n = 0;
    document.querySelectorAll(".item").forEach(x => { x.hidden = !x.dataset.w.includes(q); n += !x.hidden; });
    document.getElementById("none").hidden = n > 0;
  };
  </script>""" if len(arts) >= 8 else ""
    start, end = template.index("  <h1>"), template.index('  <div class="share">')
    body = f"""  <h1>読みもの</h1>
  <p class="sub">好きな漫画から、次に読む作品をさがせます。</p>
  {find}
  {"".join(item(a) for a in arts)}
  <div class="end"><a class="big" href="/">今セール中の漫画を見る</a></div>
"""
    page = (template[:start] + body + template[end:]).replace("この記事を共有", "このページを共有").replace('content="article"', 'content="website"')
    for key, value in {"__TITLE__": "読みもの", "__PAGE_URL__": html.escape(site_url + "/r/"),
                       "__DESCRIPTION__": "「〇〇好きにおすすめの漫画」の一覧。好きな漫画から、次に読む作品をさがせます。",
                       "__SHARE_TEXT__": quote(f"読みもの｜{site_name}"), "__SITE_NAME__": html.escape(site_name),
                       "__SITE_URL__": html.escape(site_url)}.items():
        page = page.replace(key, value)
    with open(os.path.join(out_dir, "r", "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
