"""調査用: 本に付いている分類（キャンペーン名など）とIDを表示する。新しいキャンペーンの登録に使う"""
import os
import sys

import requests

from amazon_api import API_URL, MARKETPLACE, env, get_token

asins = os.environ.get("ASINS", "").split()
if not asins:
    sys.exit("[エラー] ASINを指定してね")
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
res = requests.post(API_URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                      "x-marketplace": MARKETPLACE}, json={
    "itemIds": asins[:10], "itemIdType": "ASIN", "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
    "resources": ["itemInfo.title", "browseNodeInfo.browseNodes"]}, timeout=30)
if res.status_code != 200:
    sys.exit(f"[エラー] {res.status_code}: {res.text[:500]}")
for it in (res.json().get("itemsResult") or {}).get("items") or []:
    print("■", ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue"))
    for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or []:
        print(f"   {n.get('id')}  {n.get('displayName')}")
