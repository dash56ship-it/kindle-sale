"""調査用: 本に付いている分類（キャンペーン名など）とIDを表示する。新しいキャンペーンの登録に使う

入力: ASIN（スペース区切り） … その本の分類を全部表示
      ? 言葉               … その言葉で検索し、名前に「日替」「セール」「Deal」を含む分類を表示
      node 分類ID          … その分類に入っている本を表示
"""
import os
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
elif args[0] == "node":
    for it in call(SEARCH_URL, browseNodeId=args[1], searchIndex="KindleStore", itemCount=10,
                   **({"keywords": " ".join(args[2:])} if len(args) > 2 else {})):
        print(line(it))
else:
    for it in call(API_URL, itemIds=args[:10], itemIdType="ASIN"):
        print(line(it))
        for n in nodes(it):
            print(f"   {n.get('id')}  {n.get('displayName')}")
