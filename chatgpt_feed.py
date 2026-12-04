#!/usr/bin/env python3
"""ChatGPT (OpenAI Business Hub) produktu plūsma — Diamond Fashion.

Tie paši veikala dati kā Salidzini / Kaina24 / Hind, bet OpenAI JSONL formātā
(https://developers.openai.com/commerce/specs/file-upload/products), viena rinda katram
variantam (krāsa / izmērs), gzip saspiests. Viens fails; katrai valstij tās valoda un
saites uz attiecīgo mājaslapas valodu (/lv/, /lt/, /et/, /de/, /pl/, /fr/, /es/, /it/, /ro/),
pārējām piegādes valstīm angliski. Ar atgriešanas informāciju (14 dienas).

  python3 chatgpt_feed.py      # -> chatgpt-feed.jsonl.gz

Saite ChatGPT Business Hub (Products -> Add products -> Use a hosted URL):
  https://diamondfashionweb.github.io/salidzini/chatgpt-feed.jsonl.gz

Shopify tagi: chatgpt-exclude (neiekļaut ChatGPT), do-not-publish, internal-gift.
"""
import gzip
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from kaina24_feed import fetch_qty, plain_text  # noqa: E402
from salidzini_feed import SHOP, access_token, fetch_products, load_env  # noqa: E402

FILE = "chatgpt-feed.jsonl.gz"
LOG = "chatgpt_feed.log"
BRAND = "Diamond Fashion"
SELLER = "Diamond Fashion SIA"
EXCLUDE_TAGS = {"do-not-publish", "internal-gift", "chatgpt-exclude"}
# Valstis, uz kurām veikals piegādā (Shopify Markets), ISO 3166-1 alpha-2
ALL_COUNTRIES = ["LV", "LT", "EE", "FI", "SE", "DK", "NO", "IS", "PL", "DE", "AT", "CH", "CZ", "LI",
                 "SK", "HU", "SI", "HR", "RS", "ME", "MK", "AL", "BG", "RO", "MD", "UA", "GR", "IT",
                 "MT", "ES", "PT", "AD", "FR", "MC", "BE", "LU", "IE", "GB", "JE", "SJ", "NL"]
# (valoda, Shopify ceļa prefikss, valstis). Angļu ID bez sufiksa, citām valodām "<id>-<valoda>".
LOCAL = [
    ("lv", "/lv", ["LV"]),
    ("lt", "/lt", ["LT"]),
    ("et", "/et", ["EE"]),
    ("de", "/de", ["DE", "AT", "CH", "LI"]),
    ("pl", "/pl", ["PL"]),
    ("fr", "/fr", ["FR", "BE", "LU", "MC"]),
    ("es", "/es", ["ES", "AD"]),
    ("it", "/it", ["IT", "MT"]),
    ("ro", "/ro", ["RO", "MD"]),
]
_LOCAL_COUNTRIES = {c for _, _, cs in LOCAL for c in cs}
LOCALES = [("en", "", [c for c in ALL_COUNTRIES if c not in _LOCAL_COUNTRIES])] + LOCAL
# Atgriešana (https://diamondfashion.co/policies/refund-policy): 14 dienas; neattiecas uz
# bodijiem/apakšveļu un lietotām precēm
RETURN_DAYS = 14
NO_RETURN_TYPES = ("bodysuit", "bodijs", "body", "underwear", "apakšveļa")
MAX_EXTRA_IMAGES = 10


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line)
    with open(HERE / LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def money(v):
    return f"{float(v):.2f} EUR"


def skip_reason(p_en):
    tags = set(p_en.get("tags", []))
    title = p_en["title"]
    if "gift card" in (p_en.get("product_type") or "").lower() or "gift card" in title.lower():
        return "dāvanu karte"
    if tags & EXCLUDE_TAGS:
        return "izslēgšanas tags"
    if "TEST PRODUCT" in title.upper():
        return "testa prece"
    if not p_en.get("images"):
        return "nav bildes"
    return None


def build_rows(qty=None):
    curated = json.loads((HERE / "curated.json").read_text(encoding="utf-8"))
    en_products = fetch_products("")
    en_by_id = {p["id"]: p for p in en_products}
    skipped = [(r, p["title"]) for p in en_products if (r := skip_reason(p))]
    keep = {p["id"] for p in en_products if not skip_reason(p)}
    rows, per_lang = [], {}

    for lang, prefix, countries in LOCALES:
        if prefix:
            try:
                products = fetch_products(prefix)
            except Exception as e:  # noqa: BLE001 — tad šīm valstīm angliski
                log(f"  {lang.upper()} neizdevās, lieto EN: {type(e).__name__}: {e}")
                products, prefix = en_products, ""
        else:
            products = en_products
        suffix = "" if lang == "en" else f"-{lang}"
        n = 0
        for p in products:
            if p["id"] not in keep:
                continue
            en = en_by_id[p["id"]]
            # Kuras opcijas ir krāsa / izmērs — nosaka pēc angļu nosaukumiem (tulkojumos tie atšķiras)
            en_opts = [o["name"].lower() for o in en.get("options", [])]
            images = p.get("images") or en["images"]
            img_by_id = {i["id"]: i["src"] for i in images}
            title = re.sub(r"\s+", " ", p["title"]).strip()
            desc = plain_text(p.get("body_html"), limit=4900) or title
            used = (curated.get(str(p["id"])) or {}).get("used")
            has_var = len(p["variants"]) > 1
            opt_names = [o["name"] for o in p.get("options", [])]
            for v in p["variants"]:
                if float(v["price"]) <= 0:
                    continue
                if qty is not None and v["id"] in qty:
                    in_stock = qty[v["id"]] is None or qty[v["id"]] > 0  # None = neizsekots, pieejams
                else:
                    in_stock = v["available"]
                image = img_by_id.get(v.get("image_id")) or images[0]["src"]
                url = f"{SHOP}{prefix}/products/{quote(p['handle'], safe='-')}" + (f"?variant={v['id']}" if has_var else "")
                row = {
                    "item_id": f"{v['id']}{suffix}",
                    "title": (f"{title} – {v['title']}" if has_var else title)[:150],
                    "description": desc,
                    "url": url,
                    "brand": BRAND,
                    "seller_name": SELLER,
                    "seller_url": SHOP + prefix,
                    "image_url": image,
                    "availability": "in_stock" if in_stock else "out_of_stock",
                    "condition": "used" if used else "new",
                    "return_policy": f"{SHOP}{prefix}/policies/refund-policy",
                    "target_countries": countries,
                    "store_country": "LV",
                }
                no_return = used or any(t in (en.get("product_type") or "").lower() for t in NO_RETURN_TYPES)
                if no_return:
                    row["accepts_returns"] = False
                else:
                    row["accepts_returns"] = True
                    row["return_deadline_in_days"] = RETURN_DAYS
                price, cap = float(v["price"]), float(v.get("compare_at_price") or 0)
                if cap > price:
                    row["price"], row["sale_price"] = money(cap), money(price)
                else:
                    row["price"] = money(price)
                extra = [i["src"] for i in images if i["src"] != image][:MAX_EXTRA_IMAGES]
                if extra:
                    row["additional_image_urls"] = extra
                if v.get("barcode") and re.fullmatch(r"\d{8}|\d{12,14}", v["barcode"]):
                    row["gtin"] = v["barcode"]
                if v.get("sku"):
                    row["mpn"] = v["sku"]
                if p.get("product_type"):
                    row["product_category"] = p["product_type"]
                if has_var:
                    vd = {}
                    for i, name in enumerate(opt_names[:3]):
                        val = v.get(f"option{i + 1}")
                        if name and val:
                            vd[name.lower()] = val
                            kind = en_opts[i] if i < len(en_opts) else ""
                            if kind in ("color", "colour"):
                                row["color"] = val
                            elif "size" in kind and "size" not in row:
                                row["size"] = val
                    row["group_id"] = f"P{p['id']}{suffix}"
                    row["listing_has_variations"] = True
                    if vd:
                        row["variant_dict"] = vd
                rows.append(row)
                n += 1
        per_lang[lang] = n
    return rows, skipped, per_lang


def main():
    try:
        env = load_env()
        qty = None
        if env.get("SHOPIFY_STORE") and (env.get("SHOPIFY_ADMIN_TOKEN") or
                                         (env.get("SHOPIFY_CLIENT_ID") and env.get("SHOPIFY_CLIENT_SECRET"))):
            qty = fetch_qty(env, access_token(env))
        rows, skipped, per_lang = build_rows(qty)
        minimum = int(env.get("SHOPIFY_MIN_ITEMS", "50"))
        if per_lang.get("en", 0) < minimum:
            raise RuntimeError(f"tikai {per_lang.get('en', 0)} EN rindas (< {minimum}) — failu neaizvietoju")
        ids = [r["item_id"] for r in rows]
        if len(ids) != len(set(ids)):
            raise RuntimeError("dublēti item_id — failu neaizvietoju")
        data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
        (HERE / FILE).write_bytes(gzip.compress(data, compresslevel=9))
        in_stock = sum(r["availability"] == "in_stock" for r in rows if r["item_id"].isdigit())
        langs = ", ".join(f"{k.upper()} {v}" for k, v in per_lang.items())
        log(f"OK: {len(rows)} rindas ({langs}); EN noliktavā {in_stock}, "
            f"izslēgtas {len(skipped)} preces -> {FILE}")
    except Exception as e:  # noqa: BLE001
        log(f"KĻŪDA: {type(e).__name__}: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
