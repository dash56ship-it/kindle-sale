"""
キーワードでKindle本を探して、1冊ずつの価格・セール情報が取れるか試すスクリプト。

使い方: python search_test.py "ショーハショーテン"
"""
import json
import sys

import requests

from test_one_book import MARKETPLACE, env, get_token

SEARCH_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"

RESOURCES = [
    "itemInfo.title",
    "itemInfo.contentInfo",
    "itemInfo.byLineInfo",
    "itemInfo.classifications",
    "offersV2.listings.price",
    "offersV2.listings.dealDetails",
    "offersV2.listings.loyaltyPoints",
    "offersV2.listings.type",
]


def main():
    keywords = " ".join(sys.argv[1:]).strip()
    if not keywords:
        sys.exit("[エラー] 探したい作品名を指定してね")
    token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
    res = requests.post(SEARCH_URL, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "x-marketplace": MARKETPLACE,
    }, json={
        "keywords": keywords,
        "searchIndex": "KindleStore",
        "itemCount": 10,
        "maxPrice": 33000,
        "marketplace": MARKETPLACE,
        "partnerTag": env("PARTNER_TAG"),
        "resources": RESOURCES,
    }, timeout=30)
    print(f"--- APIの返事 (ステータス {res.status_code}) ---")
    data = res.json()
    items = (data.get("searchResult") or {}).get("items") or []
    if not items:
        print(json.dumps(data, ensure_ascii=False, indent=2)[:3000])
        return
    print(f"\n=== 結果まとめ（{len(items)}件） ===")
    for it in items:
        title = (((it.get("itemInfo") or {}).get("title") or {}).get("displayValue")) or "(タイトル不明)"
        info = it.get("itemInfo") or {}
        pages = ((info.get("contentInfo") or {}).get("pagesCount") or {}).get("displayValue")
        print(f"\n■ {title}  [{it.get('asin')}] ページ数:{pages}")
        listings = ((it.get("offersV2") or {}).get("listings")) or []
        if not listings:
            print("  価格: なし")
        for l in listings:
            print(f"  価格情報: {json.dumps(l.get('price'), ensure_ascii=False)}")
            if l.get("dealDetails"):
                print(f"  セール情報: {json.dumps(l['dealDetails'], ensure_ascii=False)}")
            if l.get("loyaltyPoints"):
                print(f"  ポイント: {json.dumps(l['loyaltyPoints'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
