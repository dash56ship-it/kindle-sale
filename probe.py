"""調査用: キーワード×値段で検索して、何冊ヒットするか・何が取れるかを見る"""
import os
import time

import requests

from test_one_book import MARKETPLACE, env, get_token

SEARCH = "https://creatorsapi.amazon/catalog/v1/searchItems"
ARGS = os.environ.get("ASINS", "ジャンプコミックスDIGITAL 100").split()
KW, PRICE = " ".join(ARGS[:-1]), int(ARGS[-1])
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE}


def search(page, sort, lo, hi):
    body = {"keywords": KW, "searchIndex": "KindleStore", "itemCount": 10, "itemPage": page, "sortBy": sort,
            "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
            "resources": ["itemInfo.title", "offersV2.listings.price"]}
    if lo is not None: body["minPrice"] = lo
    if hi is not None: body["maxPrice"] = hi
    r = requests.post(SEARCH, headers=H, json=body, timeout=30)
    time.sleep(1.2)
    d = r.json().get("searchResult") or {}
    return d.get("totalResultCount"), d.get("items") or []


for label, sort, lo, hi in [("ちょうど指定の値段", "Featured", PRICE * 100, PRICE * 100),
                            ("1〜330円 安い順", "Price:LowToHigh", 100, 33000)]:
    titles, total = [], None
    for page in range(1, 11):
        total, items = search(page, sort, lo, hi)
        if not items:
            break
        titles += [((it.get("itemInfo") or {}).get("title") or {}).get("displayValue", "") for it in items]
    hit = [t for t in titles if "プラチナエンド" in t or "ショーハショーテン" in t]
    print(f"\n【{label}】 Amazon上のヒット数: {total} / 取れた冊数: {len(titles)}")
    print("  プラチナエンド・ショーハショーテン:", len(hit), hit[:4])
    if titles:
        print("  最後の方:", titles[-3:])
