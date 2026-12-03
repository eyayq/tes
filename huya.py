import requests
r = requests.get(
    "https://www.qiuba002.vip/api/categories",
    proxies={"https": "http://fz9k6u2ct9z0:bq2e2bjsa7w657l@104.207.56.172:3129"},
    headers={"User-Agent": UA},
    timeout=15,
)
print(r.status_code, r.text[:100])   
