"""調査用: 指定した本のAPIデータを全部表示する"""
import json
import os

import requests

from test_one_book import API_URL, MARKETPLACE, env, get_token

asins = os.environ.get("ASINS", "").split()
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
res = requests.post(API_URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                      "x-marketplace": MARKETPLACE}, json={
    "itemIds": asins, "itemIdType": "ASIN", "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
    "resources": ["itemInfo.title", "itemInfo.byLineInfo", "itemInfo.classifications", "itemInfo.contentInfo",
                  "itemInfo.contentRating", "itemInfo.externalIds", "itemInfo.features", "itemInfo.manufactureInfo",
                  "itemInfo.productInfo", "itemInfo.technicalInfo", "parentASIN", "offersV2.listings.price"],
}, timeout=30)
for it in (res.json().get("itemsResult") or {}).get("items") or []:
    print("=" * 40)
    print(json.dumps({"asin": it.get("asin"), "parentASIN": it.get("parentASIN"), "itemInfo": it.get("itemInfo"),
                      "price": ((it.get("offersV2") or {}).get("listings") or [{}])[0].get("price")},
                     ensure_ascii=False, indent=1))
