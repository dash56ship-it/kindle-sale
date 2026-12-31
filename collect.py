"""
Kindleマンガのセール作品を集めるスクリプト。

- data/items.json … 今回見つかった作品の一覧（ページを作るためだけに使う）

Amazonの規約で、APIのデータは24時間までしか保存できない。
なので値段の記録は取らず、data/ はGitHubに保存しない（.gitignore）。
ページを作ったら使い捨てにする。

Amazonのルールで、検索1回につき最大10件・10ページまで。
なので「キーワード × ページ」を何通りも回して、なるべく多く拾う。
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

from collections import Counter

import requests

import priority
from build import Grouper, author_set, same_series, series_of
from articles import load_articles
from campaign_list import in_campaign, in_list, load_campaigns
from amazon_api import API_URL, MARKETPLACE, env, get_token

SEARCH_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
JST = timezone(timedelta(hours=9))
# ジャンルの分類ID（同じキーワードでも、ジャンルで分けると別の100冊が返ってくる）
SHONEN, SEINEN, JOSEI = "2430812051", "2430869051", "2430737051"

# 大きいレーベル: セール中の本が多くて100冊の枠に収まらないので、値段・並び順で細かく分けて探す
#   (キーワード, ジャンルの分類ID or None)
BIG_QUERIES = [
    ("ジャンプコミックスDIGITAL", SHONEN), ("ヤングジャンプコミックスDIGITAL", SEINEN),
    ("マーガレットコミックスDIGITAL", None),
    ("週刊少年マガジンコミックス", None), ("講談社コミックス", SHONEN), ("講談社コミックス", JOSEI),
    ("アフタヌーンコミックス", None), ("モーニングコミックス", None), ("マガジンポケットコミックス", None),
    ("少年サンデーコミックス", None), ("ビッグコミックス", None),
    ("角川コミックス・エース", None), ("ヤングマガジンコミックス", None), ("ガンガンコミックス", None),
    ("ヤングアニマルコミックス", None), ("少年チャンピオン・コミックス", None),
    ("アクションコミックス", None),
]
# 小さいレーベル: ざっくり探せば足りる
SMALL_QUERIES = [
    "りぼんマスコットコミックスDIGITAL", "クイーンズコミックスDIGITAL", "BE・LOVEコミックス",
    "裏少年サンデーコミックス", "ドラゴンコミックスエイジ", "電撃コミックスNEXT",
    "ビームコミックス", "HARTA COMIX", "IKKI COMIX", "イブニングコミックス", "MFコミックス", "ガンガンコミックスUP!", "ジェッツコミックス", "秋田書店", "ヤングチャンピオン・コミックス",
    "バンチコミックス", "ゼノンコミックス", "バンブーコミックス", "ヤングキングコミックス", "マッグガーデン",
    "朝日コミックス", "一迅社",
    "コミック", "マンガ",
]
MAX_PRICE = int(os.environ.get("MAX_PRICE", "330"))  # 値下げセールは、この値段（円）以下を集める
POINT_RATE = int(os.environ.get("POINT_RATE", "20"))  # ポイント還元セールは、何%以上の還元を集める
# Amazonの検索では値段を「円×100」で指定する（例: 330円 → 33000）
YEN = 100
# よくあるセール価格（ピッタリその値段で探す）
SALE_PRICES = [99, 100, 110]
# 探し方: (並び順, 最低価格, 最高価格, 見るページ数, 種類)
#   cheap … 安くなっている本 / point … 高めでもポイントが多く付く本
BIG_PASSES = (
    [(sort, p * YEN, p * YEN, 10, "cheap") for p in SALE_PRICES for sort in ("Featured", "NewestArrivals")]
    + [("Featured", 1 * YEN, 98 * YEN, 10, "cheap"),
       ("Featured", 111 * YEN, MAX_PRICE * YEN, 10, "cheap"),
       ("Featured", (MAX_PRICE + 1) * YEN, None, 6, "point")]
)
SMALL_PASSES = [
    ("Featured", 1 * YEN, MAX_PRICE * YEN, 10, "cheap"),
    ("Featured", (MAX_PRICE + 1) * YEN, None, 6, "point"),
]
# 1回の更新でAPIを使う回数の上限（使いすぎて断られないためのブレーキ）
MAX_CALLS = int(os.environ.get("MAX_CALLS", "3200"))
calls = 0
# 「使いすぎ」の返事（429）がこの回数続いたら、その日の枠が無くなったとみなして、そこまでに集めた分でページを作る
BLOCKED_STOP = 5
blocked = 0
# 還元セールの深掘り: 還元が多い本ばかり集まっている分類を自動で見つけて、そこを集中的に探す
DIG_MIN_BOOKS = 4      # 還元の多い本がこの冊数以上入っている分類で、
DIG_PRECISION = 0.6    # 見かけた本のうち、この割合以上が高還元なら深掘りする
DIG_MAX_NODES = 6      # 深掘りする分類の数
DIG_MAX_CALLS = int(os.environ.get("DIG_MAX_CALLS", "250"))  # 深掘りに使うAPIの回数の上限
DIG_NODE_CALLS = 100   # 1つの分類に使う回数の上限（1か所で使い切らず、ほかの還元セールも拾うため）
# マンガの分類名（「青年マンガ」「少女コミック」など）。深掘りでは小説なども混ざるので、これが付いた本だけ拾う
MANGA_NODE = re.compile(r"(マンガ|漫画|コミック|コミックス)$")
# キャンペーンの分類で探すときのキーワード
CAMPAIGN_QUERIES = ["コミック", "マンガ", "ジャンプコミックスDIGITAL", "講談社コミックス",
                    "ヤングジャンプコミックスDIGITAL", "角川コミックス・エース"]
CAMPAIGN_CALLS = 120  # 1つのキャンペーンに使うAPIの回数の上限
POINT_SALE_CALLS = 200  # ポイント還元のキャンペーンは対象がとても多いので、多めに使う
# 「100円以下」のように値段の上限があるキャンペーンは、出版社がばらばらで本も多いので、ジャンル × 値段で細かく分けて探す
WIDE_QUERIES = ["少年マンガ", "青年マンガ", "女性マンガ", "コミック", "マンガ", "1巻"]
WIDE_CALLS = 300
# クーポンのセールは冊数がとても多いので、まず1巻を中心に「どの作品が対象か」だけ調べる。残りの巻は complete_series でそろえる
COUPON_LABELS = ["少年サンデーコミックス", "ビッグコミックス", "裏少年サンデーコミックス", "ゲッサン少年サンデーコミックス",
                 "ビッグコミックススペシャル", "マンガワンコミックス"]
COUPON_CALLS = 400
# 割引されていない巻や小説も混ざるKADOKAWAのセールは、安い順の値段帯 × レーベルで探す
OFF_QUERIES = ["角川コミックス・エース", "ドラゴンコミックスエイジ", "電撃コミックスNEXT", "MFC", "MFコミックス",
               "少年マンガ", "青年マンガ", "マンガ"]
# 出版社がいろいろ混ざるセール用
MIXED_QUERIES = ["少年マンガ", "青年マンガ", "女性マンガ", "コミック", "ヒーローズコミックス", "ぶんか社コミックス",
                 "講談社", "ムゲンコミックス"]
OFF_BANDS = [(1, 110), (111, 340), (341, 550)]  # 最後の値段は OFF_MAX とそろえる
OFF_CALLS = 150
OFF_MAX = 550
# 1話ずつの「単話」はサイトに載せない
SKIP_TITLE = re.compile(
    r"^[0-9０-９]+話|[0-9０-９]話[ 　(（]|第[0-9０-９]+話|最終話|話販売|単話|分冊版|話売り|マイクロ"
    r"|試読|試し読み|ためし読み|無料版|【無料】|むりょう|連載版|週刊配信|お試し|パック|番外編|読切|雑誌"
    # 「第1直」「第5局」「第3章」など、巻以外の「第○○」は1話ずつの本（「第1巻」「第2集」「第3部」は残す）
    r"|第[0-9０-９]+(?![巻集部版0-9０-９])[一-龥ァ-ヶ]"
)
# 「紙の本の価格」が無くて、この値段より安い本は「分冊版」とみなして載せない
# （分冊版は紙の本が無いので、Amazonが比較価格を出さない）
BUNSATSU_PRICE = int(os.environ.get("BUNSATSU_PRICE", "99"))
# ページ数がこれより少ない本は「1話だけの本」とみなして載せない
MIN_PAGES = int(os.environ.get("MIN_PAGES", "80"))
# ページ数がこれ以上あると分かっている本は、紙の価格が無くても「ふつうの単行本」とみなす（電子だけで復刊した名作など）
FULL_PAGES = 120

RESOURCES = [
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.contentInfo",
    "images.primary.large",
    "browseNodeInfo.browseNodes",
    "offersV2.listings.price",
    "offersV2.listings.dealDetails",
    "offersV2.listings.loyaltyPoints",
]

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


TOKEN_LIFE = 45 * 60  # ログインの有効期限は1時間。切れる前に取り直す
renewed = {"token": None, "at": time.time()}


def fresh_token(token, force=False):
    """使えるログイン（トークン）を返す。取り直しに失敗しても、そこまでに集めた分は捨てずに続ける"""
    if force or time.time() - renewed["at"] > TOKEN_LIFE:
        renewed["at"] = time.time()
        try:
            renewed["token"] = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
            print("  ログインを更新しました")
        except (SystemExit, requests.RequestException):
            print("  ログインの更新に失敗。今のログインのまま続けます")
    return renewed["token"] or token


def search(token, partner_tag, keywords, page, sort, min_price=None, max_price=None, node=None):
    global calls, blocked
    if calls >= MAX_CALLS or blocked >= BLOCKED_STOP:
        return None
    calls += 1
    body = {
        "keywords": keywords,
        "searchIndex": "KindleStore",
        "sortBy": sort,
        "itemCount": 10,
        "itemPage": page,
        "marketplace": MARKETPLACE,
        "partnerTag": partner_tag,
        "resources": RESOURCES,
    }
    if min_price is not None:
        body["minPrice"] = min_price
    if max_price is not None:
        body["maxPrice"] = max_price
    if node:
        body["browseNodeId"] = node
    for attempt in range(3):
        res = requests.post(SEARCH_URL, headers={
            "Authorization": f"Bearer {fresh_token(token)}",
            "Content-Type": "application/json",
            "x-marketplace": MARKETPLACE,
        }, json=body, timeout=30)
        if res.status_code == 429:  # 速すぎ。少し待って再挑戦
            time.sleep(3 * (attempt + 1))
            continue
        if res.status_code == 401 and attempt == 0:  # ログイン切れ。取り直してもう一度
            fresh_token(token, force=True)
            continue
        break
    if res.status_code == 429:
        blocked += 1
        if blocked == BLOCKED_STOP:
            print(f"★APIの枠を使い切ったようです（{calls}回目）。ここまでに集めた分でページを作ります")
    else:
        blocked = 0
    if res.status_code != 200:
        print(f"  [{keywords} p{page}] エラー {res.status_code}: {res.text[:200]}")
        return None
    return ((res.json().get("searchResult") or {}).get("items")) or []


def pick(item):
    """APIの返事から、サイトに必要なところだけ取り出す"""
    info = item.get("itemInfo") or {}
    title = ((info.get("title") or {}).get("displayValue")) or ""
    authors = [c.get("name") for c in ((info.get("byLineInfo") or {}).get("contributors") or []) if c.get("name")]
    nodes = [n.get("displayName") for n in ((item.get("browseNodeInfo") or {}).get("browseNodes") or [])
             if n.get("displayName")]
    node_ids = {n["id"]: n.get("displayName") or "" for n in ((item.get("browseNodeInfo") or {}).get("browseNodes") or [])
                if n.get("id")}
    pages = (((info.get("contentInfo") or {}).get("pagesCount") or {}).get("displayValue"))
    image = ((((item.get("images") or {}).get("primary") or {}).get("large") or {}).get("url"))
    listings = ((item.get("offersV2") or {}).get("listings")) or []
    if not listings:
        return None
    l = listings[0]
    price = l.get("price") or {}
    amount = ((price.get("money") or {}).get("amount"))
    if amount is None:
        return None
    return {
        "asin": item.get("asin"),
        "title": title,
        "authors": authors[:3],
        "image": image,
        "price": amount,
        "paper_price": (((price.get("savingBasis") or {}).get("money") or {}).get("amount")),
        "saving_percent": ((price.get("savings") or {}).get("percentage")),
        "points": ((l.get("loyaltyPoints") or {}).get("points")),
        "deal": l.get("dealDetails"),
        "url": item.get("detailPageURL"),
        "pages": pages,
        "nodes": nodes,
        "node_ids": node_ids,
    }


def load_exclude():
    """exclude.txt に書いた作品名・ASINは載せない（1行に1つ）"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exclude.txt")
    try:
        with open(path, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip() and not l.startswith("#")]
    except FileNotFoundError:
        return []


def is_shojo(p):
    """少女マンガの分類だけが付いた本（少年・青年マンガの分類も付いている本は残す）"""
    nodes = set(p["nodes"])
    if "コミックスDIGITAL" in p["title"]:  # 集英社の少女マンガ（マーガレット、りぼんなど）は載せる
        return False
    return bool(nodes & {"少女マンガ", "少女コミック"}) and not nodes & {"少年マンガ", "青年マンガ"}


# 小学館の単行本は「作品名（1）」、単話は「作品名 1」「作品名 1/2」のように番号の付け方が違う
SHOGAKUKAN = re.compile(r"サンデー|ビッグコミックス|IKKI|てんとう虫")


def is_shogakukan_episode(p):
    m = LABEL_IN_TITLE.search(p["title"])
    if not m or not SHOGAKUKAN.search(m.group(1)) or p["paper_price"]:
        return False
    if str(p["pages"] or "").isdigit() and int(p["pages"]) >= FULL_PAGES:
        return False
    name = priority.norm(p["title"][:m.start()])
    return bool(re.search(r"\d(\(\d+\))?$", name))


def is_excluded(p, excludes):
    """exclude.txt に当てはまるか（全角・半角、空白などの違いは無視）。推しは、作品名かASINで名指ししたときだけ外す"""
    title = priority.norm(p["title"])
    # 「単話:作品名」… 「作品名 36」「作品名 1(2)」のように、番号がカッコに入っていない単話だけ外す（単行本の「作品名（1）」は残す）
    episodes = [priority.norm(e.split(":", 1)[1]) for e in excludes if e.startswith("単話:")]
    if any(re.search(re.escape(w) + r"\d", title) for w in episodes):
        return True
    words = [priority.norm(e) for e in excludes if not e.startswith("単話:")]
    if priority.is_favorite(p):
        title = priority.norm(LABEL_IN_TITLE.sub("", p["title"]))
        return p["asin"] in excludes or any(w in title for w in words)
    authors = "|".join(priority.norm(a) for a in p["authors"])
    return p["asin"] in excludes or any(w in title or w in authors for w in words)


def point_rate(p):
    return (p["points"] or 0) * 100 // p["price"] if p["price"] else 0


def accept(p, kind):
    """その探し方で見つけた本を、サイトに載せる候補にするか"""
    if kind == "cheap":
        return p["price"] <= MAX_PRICE
    if kind == "point":
        return point_rate(p) >= POINT_RATE
    if kind == "dig":
        return point_rate(p) >= POINT_RATE and any(MANGA_NODE.search(n) for n in p["nodes"])
    if kind == "wide":
        return any(MANGA_NODE.search(n) for n in p["nodes"])  # 小説も混ざるので、マンガの分類が付いた本だけ
    return True  # campaign … キャンペーン対象はそのまま候補にする


LABEL_IN_TITLE = re.compile(r"[（(]([^（()）]*[^0-9０-９（()）][^（()）]*)[)）]\s*$")


def dig_targets(seen, done):
    """還元の多い本が集まっている分類を、(分類ID, 名前, 冊数, 探す言葉) で返す"""
    high, total, labels, names = Counter(), Counter(), {}, {}
    for p in seen.values():
        if p["price"] <= MAX_PRICE:
            continue
        is_high = point_rate(p) >= POINT_RATE
        m = LABEL_IN_TITLE.search(p["title"])
        for i, name in p["node_ids"].items():
            total[i] += 1
            names[i] = name
            if is_high:
                high[i] += 1
                if m:
                    labels.setdefault(i, Counter())[m.group(1).strip()] += 1
    out = []
    for i, n in high.most_common():
        if i not in done and n >= DIG_MIN_BOOKS and n / total[i] >= DIG_PRECISION:
            words = [w for w, _ in labels.get(i, Counter()).most_common(5)] + ["コミック"]
            out.append((i, names[i], n, words))
    return out


def incomplete_series(found, campaigns):
    """巻が抜けていそうな作品を、先にそろえたい順に返す: [((作品名, 作者), 探し方), ...]
    探し方は (種類, 最低価格, 最高価格, 分類ID)"""
    groups, grouper = {}, Grouper()
    for p in found.values():
        groups.setdefault(grouper.key(p["title"], p["authors"]), []).append(p)
    tasks = []
    for order, vols in enumerate(groups.values()):
        key = (series_of(vols[0]["title"])[0], set().union(*(author_set(p["authors"]) for p in vols)))
        if any(c["list"] and in_campaign(c, p) for c in campaigns for p in vols):
            continue  # 手作りリストの作品は、もうそろえてある
        camps = [c for c in campaigns if c["node"] and any(in_campaign(c, p) for p in vols)]
        coupon = next((c for c in camps if c["coupon"]), None)
        c = coupon or (camps[0] if camps else None)
        nums = {v for v in (series_of(p["title"])[1] for p in vols) if v is not None}
        gap = bool(nums) and (len(nums) < 3 or len(nums) < max(nums))
        if not (gap or (coupon and nums)):
            continue
        if coupon:
            how = ("wide", None, None, c["node"])
        elif c and c["off"]:
            how = ("wide", 1 * YEN, OFF_MAX * YEN, c["node"])
        elif c:
            how = ("campaign", 1 * YEN, c["max"] * YEN if c["max"] else None, c["node"])
        elif any(p["price"] <= MAX_PRICE for p in vols):
            how = ("cheap", 1 * YEN, MAX_PRICE * YEN, None)
        else:
            how = ("dig", (MAX_PRICE + 1) * YEN, None, None)
        back = min(priority.rank(p) for p in vols)  # メインのレーベルと推しを先に
        tasks.append(((back, 0 if coupon else 1, order), key, how))
    return [(key, how) for _, key, how in sorted(tasks, key=lambda t: t[0])]


def skip(p, excludes):
    """載せない本ならTrue"""
    if p["price"] == 0:  # 無料の本は載せない
        return True
    if is_shojo(p) and not priority.is_favorite(p):  # 少女マンガは、priority.txt の[推し]に書いたものだけ載せる
        return True
    if SKIP_TITLE.search(p["title"]):
        return True
    # Amazonのデータには、ふつうの単行本なのに「1ページ」と登録されている本が多い。
    # 紙の価格があるのに極端に少ないときは、登録ミスとみなしてページ数は見ない
    if str(p["pages"] or "").isdigit() and int(p["pages"]) < MIN_PAGES:
        if not ((p["paper_price"] or priority.is_favorite(p)) and int(p["pages"]) <= 5):
            return True
    full = str(p["pages"] or "").isdigit() and int(p["pages"]) >= FULL_PAGES
    if 0 < p["price"] < BUNSATSU_PRICE and not p["paper_price"] and not full:
        return True
    return is_shogakukan_episode(p) or is_excluded(p, excludes)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def collect_article_books(token, tag, drafts=False):
    """読みもの（記事）で紹介している本の、表紙と今の値段を集める。10冊で1回"""
    global calls
    asins = list(dict.fromkeys(w["asin"] for a in load_articles(drafts) for w in a["works"] if w["asin"]))
    books = {}
    for i in range(0, len(asins), 10):
        calls += 1
        try:
            r = requests.post(API_URL, headers={"Authorization": f"Bearer {fresh_token(token)}", "Content-Type": "application/json",
                                                "x-marketplace": MARKETPLACE},
                              json={"itemIds": asins[i:i + 10], "itemIdType": "ASIN", "marketplace": MARKETPLACE,
                                    "partnerTag": tag, "resources": RESOURCES}, timeout=30)
            items = ((r.json().get("itemsResult") or {}).get("items") or []) if r.status_code == 200 else []
        except (requests.RequestException, ValueError):
            items = []
        for p in filter(None, map(pick, items)):
            books[p["asin"]] = {k: p[k] for k in ("title", "image", "price", "url")}
        time.sleep(1.1)
    if asins:
        print(f"読みものの本: {len(books)} / {len(asins)} 冊")
    save(os.path.join(DATA_DIR, "articles.json"), books)
    return books


def collect_list(token, tag, entries, excludes, found):
    """手作りの対象リスト [(作品名, 最初の巻, 最後の巻, 冊数, 作者名), ...] の本を集めて found に足す。増えた冊数を返す"""
    start = len(found)
    for entry in entries:
        title, first, last, _, author = entry
        words = re.sub(r"[-‐－~～〜\s]+", " ", f"{title} {author}").strip()  # 記号が検索のじゃまをしないように外す
        got = set()

        def grab(query, page, sort):
            items = search(token, tag, query, page, sort) or []
            time.sleep(1.1)
            hit = 0
            for p in filter(None, map(pick, items)):
                if not in_list([entry], p) or skip(p, excludes):
                    continue
                hit += 1
                got.add(series_of(p["title"])[1])
                found.setdefault(p["asin"], p)
            return len(items), hit

        want = set(range(first, last + 1))
        for sort in ("Featured", "NewestArrivals"):
            empty = 0
            for page in range(1, 11):
                size, hit = grab(words, page, sort)
                empty = 0 if hit else empty + 1
                if size < 10 or empty >= 3 or got >= want:
                    break
            if got >= want:
                break
        for n in sorted(want - got)[:40]:
            if n not in got:
                grab(f"{words} {n}", 1, "Featured")
        lack = sorted(want - got)
        print(f"  {title}: {len(got)} / {len(want)} 巻" + (f"  見つからない巻 {lack}" if lack else ""))
    return len(found) - start


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
    tag = env("PARTNER_TAG")
    now = datetime.now(JST).strftime("%Y-%m-%d %H:%M")

    excludes = load_exclude()
    found = {}
    seen = {}  # 見かけた本すべて（還元の多い分類を見つけるため。保存はしない）

    def run(q, sort, pages, kind, lo=None, hi=None, node=None):
        new = 0
        for page in range(1, pages + 1):
            items = search(token, tag, q, page, sort, lo, hi, node)
            time.sleep(1.1)  # Amazonの回数制限（1秒1回）を守る
            if not items:
                break
            for it in items:
                p = pick(it)
                if p:
                    seen[p["asin"]] = p
                if p and p["asin"] not in found and accept(p, kind) and not skip(p, excludes):
                    found[p["asin"]] = p
                    new += 1
        return new

    collect_article_books(token, tag)
    # 先にキャンペーン（期間限定なので優先）、そのあとレーベルごとに探す
    for c in load_campaigns():
        if c["label"]:
            # レーベルは「/」で区切って何個でも書ける。複数あるときは対象も多いので、新しい順でも探す
            labels = c["label"].split("/")
            new = sum(run(q, sort, 10, "campaign", lo=c["price"] * YEN, hi=c["price"] * YEN)
                      for q in labels for sort in (("Featured", "NewestArrivals") if len(labels) > 1 else ("Featured",)))
        elif c["list"]:  # 手作りの対象リスト。作品名で探して、対象の巻だけを集める
            new = collect_list(token, tag, c["list"], excludes, found)
        elif c["node"]:
            new, start = 0, calls
            if c["max"] and not c["words"]:
                top = c["max"]
                bands = [(top * YEN, top * YEN), ((top - 1) * YEN, (top - 1) * YEN),
                         (1 * YEN, (top - 2) * YEN)]
                jobs = [(q, lo, hi, "wide") for q in WIDE_QUERIES for lo, hi in bands]
                limit = WIDE_CALLS
            elif c["pt"]:  # ポイント還元のセール。小説なども混ざるので、マンガの分類が付いた本だけ
                jobs = [(q, None, None, "wide") for q in c["words"]]
                limit = POINT_SALE_CALLS
            elif c["off"]:
                qs = OFF_QUERIES if "カドカワ" in c["key"] else MIXED_QUERIES
                jobs = [(q, lo * YEN, hi * YEN, "wide") for lo, hi in OFF_BANDS for q in qs]
                limit = OFF_CALLS
            elif c["coupon"]:
                words = [w for q in COUPON_LABELS for w in (f"{q} 1", q)] + [f"{q} {v}" for v in range(2, 16) for q in COUPON_LABELS[:2]]
                jobs = [(q, None, None, "wide") for q in words]
                limit = COUPON_CALLS
            else:
                words = c["words"] + ["コミック", "マンガ"] if c["words"] else CAMPAIGN_QUERIES + [q for q, _ in BIG_QUERIES]
                hi = c["max"] * YEN if c["max"] else None
                jobs = [(q, None, hi, "campaign") for q in dict.fromkeys(words)]
                limit = CAMPAIGN_CALLS
            for q, lo, hi, kind in jobs:
                left = limit - (calls - start)
                if left > 0:
                    new += run(q, "Featured", min(10, left), kind, lo, hi, c["node"])
        else:
            continue
        print(f"キャンペーン「{c['name']}」: 新しく {new} 件（合計 {len(found)} 件）")

    plan = [(q, node, BIG_PASSES) for q, node in BIG_QUERIES] + [(q, None, SMALL_PASSES) for q in SMALL_QUERIES]
    for q, node, passes in plan:
        if calls >= MAX_CALLS:
            print(f"APIを使う回数が上限（{MAX_CALLS}回）に達したので、ここで終了")
            break
        new = sum(run(q, sort, pages, kind, lo, hi, node) for sort, lo, hi, pages, kind in passes)
        print(f"「{q}」{'(ジャンル絞り)' if node else ''}: 新しく {new} 件（合計 {len(found)} 件）")

    # 還元セールの深掘り（1か所掘るたびに、次にどこを掘るか選び直す）
    done, dig_start = set(), calls
    while len(done) < DIG_MAX_NODES and calls - dig_start < DIG_MAX_CALLS and calls < MAX_CALLS:
        targets = dig_targets(seen, done)
        if not targets:
            break
        node, name, n, words = targets[0]
        done.add(node)
        print("  深掘りの候補: " + " / ".join(f"{t[1]}({t[0]}) {t[2]}冊" for t in targets[:8]))
        new, node_start = 0, calls
        # まず全部の言葉をおすすめ順で、回数が残っていれば新しい順でも探す
        for sort in ("Featured", "NewestArrivals"):
            for w in words:
                if calls - node_start >= 20 and new < 5:  # もう新しい本が出ない分類は、早めに切り上げて次へ
                    break
                left = min(DIG_MAX_CALLS - (calls - dig_start), DIG_NODE_CALLS - (calls - node_start))
                if left > 0:
                    new += run(w, sort, min(10, left), "dig", lo=(MAX_PRICE + 1) * YEN, node=node)
        print(f"還元の深掘り「{name}」({node}): 新しく {new} 件")
    # 巻の抜けをそろえる（作品名で探し直す）
    print(f"深掘りに使った回数: {calls - dig_start} 回")
    start, tasks = calls, incomplete_series(found, load_campaigns())
    coupon_nodes = {c["node"] for c in load_campaigns() if c["coupon"]}
    coupon_names = {key[0] for key, how in tasks if how[3] in coupon_nodes}
    added = checked = 0
    for key, (kind, lo, hi, node) in tasks:
        if calls >= MAX_CALLS or blocked >= BLOCKED_STOP:
            break
        checked += 1
        word = re.sub(r"[（）()【】\[\]「」『』]", " ", key[0]).strip()
        nums, full = set(), False

        def look(query, page, sort):
            """1ページ見て、同じ作品の本を足す。返り値は (返ってきた冊数, 同じ作品の冊数, 足した冊数)"""
            items = search(token, tag, query, page, sort, lo, hi, node) or []
            time.sleep(1.1)
            same = new = 0
            for p in filter(None, map(pick, items)):
                name, vol = series_of(p["title"])
                if not same_series(name, author_set(p["authors"]), *key):
                    continue
                same += 1
                nums.add(vol)
                if p["asin"] not in found and accept(p, kind) and not skip(p, excludes):
                    found[p["asin"]] = p
                    new += 1
            return len(items), same, new

        for sort in ("Featured", "NewestArrivals"):
            empty = 0
            for page in range(1, 11):
                size, same, new = look(word, page, sort)
                added += new
                # 名前の似た別の作品（MAJOR と MAJOR 2nd など）が先に並ぶことがあるので、4ページ続けて無ければやめる
                empty = 0 if same else empty + 1
                if size < 10 or empty >= 4:
                    break
            else:
                full = True
                continue  # 10ページ（100冊）いっぱいまで続いた長い作品は、新しい順でも見る
            break
        # クーポンは全巻対象が多いので、まだ抜けている巻は番号を付けて探す
        if node and kind == "wide" and key[0] in coupon_names and any(nums):
            n, tries = 1, 0
            # 100冊の上限に当たった作品は、最後の巻の先も1巻ずつ確かめる
            while n <= max(v or 0 for v in nums) + (1 if full else 0) and tries < 40:
                if n not in nums and calls < MAX_CALLS and blocked < BLOCKED_STOP:
                    added += look(f"{word} {n}", 1, "Featured")[2]
                    tries += 1
                n += 1
    print(f"巻の抜けをそろえた作品: {checked} / {len(tasks)} 作品、{added} 冊追加（{calls - start} 回）")

    not_manga = [p["title"] for a, p in seen.items() if a not in found and point_rate(p) >= POINT_RATE
                 and not any(MANGA_NODE.search(n) for n in p["nodes"])]
    print(f"マンガではないとみて外した還元本: {len(not_manga)} 冊 例: {not_manga[:8]}")
    print(f"APIを使った回数: {calls} 回")

    if not found:
        sys.exit("[エラー] 1件も取れませんでした")

    items = sorted(found.values(), key=lambda x: (x["price"], -(x["saving_percent"] or 0)))
    camp_ids = {c["node"] for c in load_campaigns() if c["node"]}
    for x in items:
        x["nids"] = [i for i in x.pop("node_ids", {}) if i in camp_ids]
    save(os.path.join(DATA_DIR, "items.json"), {"updated": now, "count": len(items), "items": items})

    cheap = sum(1 for x in items if x["price"] <= 110)
    free = sum(1 for x in items if x["price"] == 0)
    pt = sum(1 for x in items if point_rate(x) >= POINT_RATE)
    print(f"ポイント{POINT_RATE}%以上還元: {pt} 件（50%以上 {sum(1 for x in items if point_rate(x) >= 50)} 件）")
    with_pages = sum(1 for x in items if x.get("pages"))
    print(f"ページ数が分かった本: {with_pages} / {len(items)}")
    for w in os.environ.get("WATCH", "モブサイコ シンドバッド 高木さん MAJOR フリーレン からくりサーカス").split():
        print(f"確認用「{w}」: {sum(1 for x in items if w in x['title'])} 冊")
    print(f"\n=== 完了: {len(items)} 件（110円以下 {cheap} 件 / 無料 {free} 件） ===")
    for x in [i for i in items if i["price"] > 0][:20]:
        print(f"  {x['price']:>5}円 ({x['saving_percent']}%OFF) {x['title'][:40]}")


if __name__ == "__main__":
    main()
