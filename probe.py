"""調査用: 本に付いている分類（キャンペーン名など）とIDを表示する。新しいキャンペーンの登録に使う

入力: ASIN（スペース区切り） … その本の分類を全部表示
      ? 言葉               … その言葉で検索し、名前に「日替」「セール」「Deal」を含む分類を表示
      node 分類ID          … その分類に入っている本を表示
      hits 分類ID(0=全体) 最高価格(0=なし) 言葉 / 言葉 ... … その分類の中で、言葉ごとのヒット数と、紙の価格・ページ数の有無を表示
      pt 条件 / 条件 ...    … 条件ごとに30冊見て、20%以上還元の割合と、還元本に多い分類を表示
                              条件は「言葉」か「@分類ID 言葉」。例: pt アクションコミックス / @3085855051 コミック
"""
import os
import re
import sys
import time
from collections import Counter

import requests

from amazon_api import API_URL, MARKETPLACE, env, get_token

SEARCH_URL = API_URL.replace("getItems", "searchItems")
args = os.environ.get("ASINS", "").split()
if not args:
    sys.exit("[エラー] ASINを指定してね")
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
BASE = {"marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
        "resources": ["itemInfo.title", "offersV2.listings.price", "offersV2.listings.dealDetails",
                      "offersV2.listings.loyaltyPoints",
                      "browseNodeInfo.browseNodes"]}


def call(url, **kw):
    r = requests.post(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                    "x-marketplace": MARKETPLACE}, json={**BASE, **kw}, timeout=30)
    time.sleep(1.2)
    if r.status_code != 200:
        print(f"[エラー] {r.status_code}: {r.text[:300]}")
        return []
    d = r.json()
    res = d.get("itemsResult") or d.get("searchResult") or {}
    if "totalResultCount" in res:
        print(f"ヒット数: {res['totalResultCount']}")
    return res.get("items") or []


def nodes(it):
    return (it.get("browseNodeInfo") or {}).get("browseNodes") or []


def line(it):
    l = ((it.get("offersV2") or {}).get("listings") or [{}])[0]
    p = ((l.get("price") or {}).get("money") or {}).get("amount")
    title = ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue")
    return f"■ {it.get('asin')} {p}円 {title} deal={l.get('dealDetails')}"


if args[0] == "?":
    count = Counter()
    for page in (1, 2, 3):
        for it in call(SEARCH_URL, keywords=" ".join(args[1:]), searchIndex="KindleStore", itemCount=10, itemPage=page):
            print(line(it))
            count.update((n.get("id"), n.get("displayName")) for n in nodes(it)
                         if any(w in (n.get("displayName") or "") for w in ("日替", "セール", "Deal", "deal", "Daily")))
    for (i, name), c in count.most_common(30):
        print(f"   {c}  {i}  {name}")
elif args[0] == "pt":
    high, low = Counter(), Counter()
    nh = nl = 0
    for cond in " ".join(args[1:]).split("/"):
        words, kw = cond.split(), {}
        if words[0].startswith("@"):
            kw["browseNodeId"] = words.pop(0)[1:]
        rates = []
        for page in (1, 2, 3):
            for it in call(SEARCH_URL, keywords=" ".join(words), searchIndex="KindleStore", itemCount=10,
                           itemPage=page, minPrice=33100, **kw):
                l = ((it.get("offersV2") or {}).get("listings") or [{}])[0]
                p = ((l.get("price") or {}).get("money") or {}).get("amount") or 0
                r = ((l.get("loyaltyPoints") or {}).get("points") or 0) * 100 // p if p else 0
                rates.append(int(r))
                names = {(n.get("id"), n.get("displayName")) for n in nodes(it)}
                if r >= 20:
                    high.update(names); nh += 1
                else:
                    low.update(names); nl += 1
        print(f"【{cond.strip()}】 {sum(r >= 20 for r in rates)}/{len(rates)}冊が20%以上 {sorted(rates, reverse=True)[:12]}")
    print(f"還元本 {nh}冊 / そのほか {nl}冊")
    for k, c in sorted(high.items(), key=lambda x: -(x[1] / max(nh, 1) - low[x[0]] / max(nl, 1)))[:25]:
        print(f"   還元本{c}/{nh} ほか{low[k]}/{nl}  {k[0]}  {k[1]}")
elif args[0] == "hits":
    BASE["resources"] = BASE["resources"] + ["itemInfo.contentInfo"]
    known = set()
    for q in " ".join(args[3:]).split("/"):
        q = q.strip()
        items = call(SEARCH_URL, searchIndex="KindleStore", itemCount=10, keywords=q, sortBy="Featured",
                     **({"browseNodeId": args[1]} if args[1] != "0" else {}), **({"maxPrice": int(args[2]) * 100} if args[2] != "0" else {}))
        new = [i for i in items if i.get("asin") not in known]
        known.update(i.get("asin") for i in items)
        print(f"【{q}】 1ページ目 {len(items)}冊（初めて見た本 {len(new)}冊）")
        for it in new:
            l = ((it.get("offersV2") or {}).get("listings") or [{}])[0]
            pr, pt = l.get("price") or {}, (l.get("loyaltyPoints") or {}).get("points")
            info = it.get("itemInfo") or {}
            pages = ((info.get("contentInfo") or {}).get("pagesCount") or {}).get("displayValue")
            print(f"  {(pr.get('money') or {}).get('amount')}円 紙{((pr.get('savingBasis') or {}).get('money') or {}).get('amount')}"
                  f" {pages}p {pt}pt {(info.get('title') or {}).get('displayValue')}"[:110])
            print("      分類: " + " / ".join(n.get("displayName") or "" for n in nodes(it))[:200])
elif args[0] == "vols":
    BASE["resources"] = BASE["resources"] + ["itemInfo.byLineInfo", "itemInfo.contentInfo"]
    # vols 分類ID(0=全体) 作品名 / 作品名 … その作品の本を最後のページまで見て、巻ごとの値段とページ数を表示
    for q in " ".join(args[2:]).split("/"):
        got = {}
        for page in range(1, 11):
            items = call(SEARCH_URL, searchIndex="KindleStore", itemCount=10, itemPage=page, keywords=q.strip(), sortBy="Featured",
                         **({"browseNodeId": args[1]} if args[1] != "0" else {}))
            got.update({i.get("asin"): i for i in items})
            if len(items) < 10:
                break
        print(f"【{q.strip()}】 {page}ページ {len(got)}冊")
        rows = []
        for it in got.values():
            info = it.get("itemInfo") or {}
            who = [f"{c.get('name')}" for c in ((info.get("byLineInfo") or {}).get("contributors") or [])]
            l = ((it.get("offersV2") or {}).get("listings") or [{}])[0]
            pr = l.get("price") or {}
            pages = ((info.get("contentInfo") or {}).get("pagesCount") or {}).get("displayValue")
            ids = {str(n.get("id")) for n in nodes(it)}
            rows.append(f"{(info.get('title') or {}).get('displayValue')} ｜ {' / '.join(who)} ｜ "
                        f"{(pr.get('money') or {}).get('amount')}円 紙{((pr.get('savingBasis') or {}).get('money') or {}).get('amount')} {pages}p"
                        f"{' ★クーポン' if '224629869051' in ids else ''}")
        for t in sorted(rows):
            print("  ・" + t[:170])
elif args[0] == "list":
    # list ファイル名 … 手作りリストの作品を、本番と同じ集め方で試す
    import collect
    from campaign_list import load_list
    found = {}
    collect.collect_list(token, env("PARTNER_TAG"), load_list(args[1]), collect.load_exclude(), found)
    print(f"合計 {len(found)} 冊 / APIを使った回数 {collect.calls}")
elif args[0] == "articles":
    # articles … 読みもの（下書きも含む）で紹介している本が、正しく取れるか試す
    import collect
    os.makedirs(collect.DATA_DIR, exist_ok=True)
    for k, b in collect.collect_article_books(token, env("PARTNER_TAG"), drafts=True).items():
        print(f"・{k} {b['price']}円 表紙{'あり' if b['image'] else 'なし'} リンク{'ID入り' if 'tag=' in (b['url'] or '') else 'IDなし'} {b['title']}")
elif args[0] == "page":
    # page c/9cc8dc … 公開中のセール別ページから、作品・巻・リンクの一覧を取り出す（APIは使わない）
    import json
    r = requests.get(f"https://sale.sokogaiiblog.com/{args[1]}/", timeout=30)
    r.encoding = "utf-8"
    d = json.loads(r.text.split('<script id="data" type="application/json">')[1].split("</script>")[0])
    print("時点", d["updated"], len(d["series"]))
    for s in d["series"]:
        print("@@" + json.dumps({"n": s["n"], "a": s["a"], "c": s["c"], "min": s["min"], "max": s["max"],
                                 "vols": [[v["v"], v["p"], v["t"], re.sub(r".*/dp/(\w+).*", r"\1", v["u"])] for v in s["vols"]]}, ensure_ascii=False))
elif args[0] == "series":
    # series 作品名 / 作品名 … 手作りリスト用。このサイトでの作品名のまとまりと、見つかった巻を表示
    from build import series_of
    BASE["resources"] = BASE["resources"] + ["itemInfo.byLineInfo"]
    for q in " ".join(args[1:]).split("/"):
        got = {}
        for page in range(1, 6):
            items = call(SEARCH_URL, searchIndex="KindleStore", itemCount=10, itemPage=page, keywords=q.strip(), sortBy="Featured")
            got.update({i.get("asin"): i for i in items})
            if len(items) < 10:
                break
        groups = {}
        for it in got.values():
            info = it.get("itemInfo") or {}
            title = (info.get("title") or {}).get("displayValue") or ""
            who = ((info.get("byLineInfo") or {}).get("contributors") or [{}])[0].get("name")
            p = ((((it.get("offersV2") or {}).get("listings") or [{}])[0].get("price") or {}).get("money") or {}).get("amount")
            name, vol = series_of(title)
            groups.setdefault((name, who), []).append((vol or 0, p, title))
        print(f"【{q.strip()}】 {len(got)}冊")
        for (name, who), v in sorted(groups.items(), key=lambda x: -len(x[1]))[:6]:
            v.sort(key=lambda x: x[0])
            print(f"  ・{name} ｜ {who} ｜ 巻 {[x[0] for x in v]} ｜ {v[0][1]}〜{v[-1][1]}円 ｜ 例 {v[-1][2]}"[:420])
elif args[0] == "diff":
    # diff 作品名 対象の最初の巻-最後の巻 / … … 対象の巻には付いていて、対象外の巻には付いていない分類を探す
    import re
    import unicodedata
    pos, neg, names = Counter(), Counter(), {}
    n_pos = n_neg = 0
    for q in " ".join(args[1:]).split("/"):
        word, span = q.strip().rsplit(" ", 1)
        lo, hi = map(int, span.split("-"))
        seen = {}
        for page in range(1, 8):
            items = call(SEARCH_URL, searchIndex="KindleStore", itemCount=10, itemPage=page, keywords=word, sortBy="Featured")
            seen.update({i.get("asin"): i for i in items})
            if len(items) < 10:
                break
        a = b = 0
        for it in seen.values():
            title = unicodedata.normalize("NFKC", ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue") or "")
            m = re.match(re.escape(unicodedata.normalize("NFKC", word)) + r"[ ]*\(?(\d+)\)?(?: |$)", title)
            if not m:
                continue
            ids = {n.get("id") for n in nodes(it)}
            names.update({n.get("id"): n.get("displayName") for n in nodes(it)})
            if lo <= int(m.group(1)) <= hi:
                pos.update(ids); n_pos += 1; a += 1
            else:
                neg.update(ids); n_neg += 1; b += 1
        print(f"【{word}】 対象 {a}冊 / 対象外 {b}冊")
    rank = sorted(pos, key=lambda i: neg[i] / max(n_neg, 1) - pos[i] / max(n_pos, 1))
    print(f"全体: 対象 {n_pos} / 対象外 {n_neg}")
    for i in rank[:40]:
        print(f"   候補 対象 {pos[i]}/{n_pos} 対象外 {neg[i]}/{n_neg}  {i}  {names[i]}")
elif args[0] == "names":
    # names 言葉 / 言葉 ... … 言葉ごとに10冊見て、付いている分類を多い順に表示（新しいセールの分類ID探し用）
    count, total = Counter(), 0
    for q in " ".join(args[1:]).split("/"):
        for it in call(SEARCH_URL, keywords=q.strip(), searchIndex="KindleStore", itemCount=10, sortBy="Featured"):
            print(line(it)[:90]); total += 1
            count.update({(n.get("id"), n.get("displayName")) for n in nodes(it)})
    for (i, name), c in count.most_common(400):
        print(f"   分類 {c}/{total}  {i}  {name}")
elif args[0] == "node":
    for it in call(SEARCH_URL, browseNodeId=args[1], searchIndex="KindleStore", itemCount=10,
                   **({"keywords": " ".join(args[2:])} if len(args) > 2 else {})):
        print(line(it))
else:
    for it in call(API_URL, itemIds=args[:10], itemIdType="ASIN"):
        print(line(it))
        for n in nodes(it):
            print(f"   {n.get('id')}  {n.get('displayName')}")
