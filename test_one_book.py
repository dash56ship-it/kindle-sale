"""
Kindleマンガ1冊の価格がCreators APIで取れるか試すスクリプト。

鍵はプログラムの中に書かず、環境変数（GitHubのSecrets）から読み込む:
  CREATORS_CLIENT_ID      … Client ID
  CREATORS_CLIENT_SECRET  … Client Secret
  CREATORS_VERSION        … Version（例: 3.3）
  PARTNER_TAG             … アソシエイトのトラッキングID（例: xxxx-22）

使い方: python test_one_book.py B0XXXXXXXX [B0YYYYYYYY ...]
"""
import json
import os
import sys

import requests

MARKETPLACE = "www.amazon.co.jp"
API_URL = "https://creatorsapi.amazon/catalog/v1/getItems"

# 鍵のバージョンごとの「入場券（トークン）」の発行窓口
TOKEN_ENDPOINTS = {
    "3.1": "https://api.amazon.com/auth/o2/token",    # 北米
    "3.2": "https://api.amazon.co.uk/auth/o2/token",  # ヨーロッパ
    "3.3": "https://api.amazon.co.jp/auth/o2/token",  # 日本・アジア
}

RESOURCES = [
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.classifications",
    "images.primary.large",
    "offersV2.listings.price",
    "offersV2.listings.dealDetails",
    "offersV2.listings.loyaltyPoints",
    "offersV2.listings.type",
    "browseNodeInfo.browseNodes",
]


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"[エラー] {name} が設定されていません（GitHubのSecretsを確認してね）")
    return value


def get_token(client_id, client_secret, version):
    url = TOKEN_ENDPOINTS.get(version)
    if not url:
        sys.exit(f"[エラー] Version「{version}」の窓口が分かりません。"
                 f"対応しているのは {', '.join(TOKEN_ENDPOINTS)} です。")
    res = requests.post(url, json={
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "creatorsapi::default",
    }, timeout=30)
    if res.status_code != 200:
        sys.exit(f"[エラー] トークン取得に失敗 ({res.status_code}): {res.text[:500]}")
    return res.json()["access_token"]


def get_items(token, partner_tag, asins):
    res = requests.post(API_URL, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "x-marketplace": MARKETPLACE,
    }, json={
        "itemIds": asins,
        "itemIdType": "ASIN",
        "marketplace": MARKETPLACE,
        "partnerTag": partner_tag,
        "resources": RESOURCES,
    }, timeout=30)
    print(f"--- APIの返事 (ステータス {res.status_code}) ---")
    try:
        data = res.json()
    except ValueError:
        sys.exit(res.text[:2000])
    print(json.dumps(data, ensure_ascii=False, indent=2)[:8000])
    return data


def summarize(data):
    print("\n=== 結果まとめ ===")
    items = (data.get("itemsResult") or {}).get("items") or []
    if not items:
        print("作品データが返ってきませんでした（上の返事にエラー内容があるはず）")
        return
    for it in items:
        title = (((it.get("itemInfo") or {}).get("title") or {}).get("displayValue")) or "(タイトル不明)"
        listings = ((it.get("offersV2") or {}).get("listings")) or []
        print(f"\n■ {title}  [{it.get('asin')}]")
        if not listings:
            print("  価格: 返ってこなかった（Kindle本は価格が取れない可能性あり）")
            continue
        for l in listings:
            price = l.get("price") or {}
            print(f"  価格情報: {json.dumps(price, ensure_ascii=False)}")
            if l.get("dealDetails"):
                print(f"  セール情報: {json.dumps(l['dealDetails'], ensure_ascii=False)}")
            if l.get("loyaltyPoints"):
                print(f"  ポイント: {json.dumps(l['loyaltyPoints'], ensure_ascii=False)}")


def main():
    asins = sys.argv[1:] or [os.environ.get("TEST_ASIN", "").strip()]
    asins = [a for a in asins if a]
    if not asins:
        sys.exit("[エラー] 調べたい本のASIN（B0から始まる10文字）を指定してね")
    token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
    print("トークン取得OK")
    summarize(get_items(token, env("PARTNER_TAG"), asins))


if __name__ == "__main__":
    main()
