"""Collect prices and stock, then append changes to the history.

Standard library only: the same command runs on GitHub Actions and on a Raspberry Pi.
    python scraper/scrape.py --data site/data
"""
import argparse
import gzip
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parsing import classify, is_size_option, pack_size  # noqa: E402

CONFIG = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))


class ShopError(Exception):
    """The shop could not be read completely; its previous data must be kept."""


class Gone(ShopError):
    """The page does not exist any more."""


class Client:
    """Slow, polite HTTP client. Honours Retry-After and gives up instead of insisting."""

    def __init__(self, delay, max_retries=2, max_wait=120):
        self.delay, self.max_retries, self.max_wait = delay, max_retries, max_wait
        self.last = 0.0

    def get(self, url):
        for attempt in range(self.max_retries + 1):
            time.sleep(max(0, self.last + self.delay - time.monotonic()))
            request = urllib.request.Request(url, headers={
                "User-Agent": CONFIG["user_agent"], "Accept-Encoding": "gzip"})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read()
                    if response.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    return body.decode("utf-8")
            except urllib.error.HTTPError as error:
                if error.code in (404, 410):
                    raise Gone(f"HTTP {error.code} sur {url}") from error
                if error.code not in (429, 500, 502, 503, 504) or attempt == self.max_retries:
                    raise ShopError(f"HTTP {error.code} sur {url}") from error
                retry_after = error.headers.get("Retry-After", "")
                wait = int(retry_after) if retry_after.isdigit() else 30
                if wait > self.max_wait:
                    raise ShopError(f"HTTP {error.code}, attente demandée {wait}s") from error
                time.sleep(wait + 2)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if attempt == self.max_retries:
                    raise ShopError(f"Connexion impossible : {error}") from error
                time.sleep(10)
            finally:
                self.last = time.monotonic()

    def get_json(self, url):
        try:
            return json.loads(self.get(url))
        except json.JSONDecodeError as error:
            raise ShopError(f"Réponse illisible sur {url}") from error


def money(value):
    """Shops use 0 or null for "no price"."""
    return round(float(value)) if value not in (None, "") and float(value) > 0 else None


def fetch_sapo(shop, client, skipped):
    for collection in shop["collections"]:
        for page in range(1, 20):
            url = f"{shop['base_url']}/collections/{collection}/products.json?limit=250&page={page}"
            batch = client.get_json(url).get("products") or []
            yield from (normalise_sapo(p, shop["base_url"]) for p in batch)
            if len(batch) < 250:
                break


def normalise_sapo(p, base_url):
    return {
        "handle": p["alias"],
        "title": html.unescape(p["name"]).strip(),
        "brand": p.get("vendor") or "",
        "url": f"{base_url}/{p['alias']}",
        "image": p.get("featured_image") if isinstance(p.get("featured_image"), str) else None,
        "options": [o["name"] for o in p.get("options", [])],
        "variants": [{
            "options": v.get("options") or [],
            "price": money(v.get("price")),
            "compare": money(v.get("compare_at_price")),
            "available": bool(v.get("available")),
            "qty": v.get("inventory_quantity") if v.get("inventory_management") else None,
        } for v in p.get("variants", [])],
    }


def fetch_shopify(shop, client, skipped):
    """Sitemap, then product pages: the read-only path the shop documents in /agents.md.

    Its collection pages and .json/.js endpoints answer 429, so they are not used.
    """
    index = client.get(f"{shop['base_url']}/sitemap.xml")
    sitemaps = [html.unescape(u) for u in re.findall(r"<loc>([^<]*sitemap_products[^<]*)</loc>", index)]
    if not sitemaps:
        raise ShopError("Sitemap des produits introuvable")
    wanted = {}
    for sitemap in sitemaps:
        for entry in re.findall(r"<url>(.*?)</url>", client.get(sitemap), re.S):
            url = re.search(r"<loc>([^<]*/products/([^<]+))</loc>", entry)
            title = re.search(r"<image:title>(.*?)</image:title>", entry, re.S)
            if url and find_type(url[2], html.unescape(title[1]) if title else url[2].replace("-", " ")):
                wanted[url[2]] = html.unescape(url[1])
    minutes = round(len(wanted) * shop["delay_seconds"] / 60)
    print(f"{shop['name']}: {len(wanted)} fiches à lire, environ {minutes} min", flush=True)
    failures = 0
    for handle, url in wanted.items():
        try:
            product = parse_shopify_page(client.get(url), handle, url)
        except Gone:
            continue
        except ShopError as error:
            skipped.add(handle)
            failures += 1
            print(f"  ignoré : {error}", file=sys.stderr, flush=True)
            if failures == 3 or len(skipped) > len(wanted) / 5:
                raise ShopError(f"Trop de fiches illisibles ({error})") from error
            continue
        failures = 0
        yield product


def parse_shopify_page(page, handle, url):
    variants, product = None, {}
    for block in re.findall(r'<script[^>]*type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list) and data and isinstance(data[0], dict) and {"price", "available", "options"} <= data[0].keys():
            variants = variants or data
        elif isinstance(data, dict) and data.get("@type") in ("Product", "ProductGroup") and not product:
            product = data
    if not variants or not product.get("name"):
        raise ShopError(f"Fiche illisible : {url}")
    image, brand = product.get("image"), product.get("brand")
    return {
        "handle": handle,
        "title": html.unescape(product["name"]).strip(),
        "brand": (brand.get("name") if isinstance(brand, dict) else brand) or "",
        "url": url,
        "image": (image[0] if image else None) if isinstance(image, list) else image,
        "options": [],  # the page does not name its options
        "variants": [{
            "options": v["options"],
            "price": money((v["price"] or 0) / 100),  # Shopify counts in hundredths, even for VND
            "compare": money((v.get("compare_at_price") or 0) / 100),
            "available": bool(v["available"]),
            "qty": None,
        } for v in variants],
    }


def find_type(handle, title):
    """Category and type of a product, honouring the manual corrections in config.json."""
    if handle in CONFIG["exclude_handles"]:
        return None
    forced = CONFIG["type_overrides"].get(handle)
    if forced:
        return {"glycinate": "magnesium", "creatine": "creatine"}.get(forced, "whey"), forced
    return classify(title)


def size_position(product):
    """Index of the option holding the pack size, or None when there is only one size."""
    for i, name in enumerate(product["options"]):
        if is_size_option(name):
            return i
    values = [v["options"] for v in product["variants"]]
    # Unnamed, or left as "Title": recognise it when every value reads as a size.
    for i in range(min(map(len, values), default=0)):
        if all(pack_size(v[i]) for v in values):
            return i
    return None


def build_offers(shop_id, product):
    """Split a product into one offer per pack size; flavours are grouped inside it."""
    kind = find_type(product["handle"], product["title"])
    if not kind:
        return []
    size_index = size_position(product)
    groups = {}
    for v in product["variants"]:
        if v["price"] is None:
            continue
        opts = v["options"]
        size = opts[size_index] if size_index is not None and size_index < len(opts) else ""
        flavour = " / ".join(o for o in opts if o != size and o != "Default Title")
        groups.setdefault(size, []).append({**v, "flavour": flavour})

    offers = []
    for size, variants in groups.items():
        in_stock = [v for v in variants if v["available"]]
        best = min(in_stock or variants, key=lambda v: v["price"])
        pack = pack_size(size, product["title"], min_grams=CONFIG["min_net_grams"])
        compare = best["compare"] if best["compare"] and best["compare"] > best["price"] else None
        slug = re.sub(r"[^a-z0-9]+", "-", size.lower()).strip("-")
        offers.append({
            "id": f"{shop_id}:{product['handle']}" + (f":{slug}" if slug else ""),
            "shop": shop_id,
            "category": kind[0],
            "type": kind[1],
            "title": product["title"],
            "size": size,
            "brand": product["brand"],
            "url": product["url"],
            "image": product["image"],
            "pack": pack,
            "price": best["price"],
            "compare": compare,
            "unitPrice": round(best["price"] / pack["value"]) if pack else None,
            "available": bool(in_stock),
            "inStock": len(in_stock),
            "flavours": [{"name": v["flavour"], "price": v["price"], "available": v["available"], "qty": v["qty"]}
                         for v in sorted(variants, key=lambda v: (not v["available"], v["flavour"]))],
        })
    return offers


FETCHERS = {"sapo": fetch_sapo, "shopify": fetch_shopify}


def collect(shop_id, shop, client=None):
    client = client or Client(shop["delay_seconds"])
    offers, skipped = {}, set()
    for product in FETCHERS[shop["platform"]](shop, client, skipped):
        for offer in build_offers(shop_id, product):
            offers[offer["id"]] = offer
    if not offers:
        raise ShopError("Aucun produit reconnu")
    return offers, skipped


def point(offer):
    return [offer["price"], offer["compare"], offer["inStock"]]


def merge(state, shop_id, offers, now, skipped=()):
    """Update the snapshot and append a history point only where something changed."""
    current, history = state["offers"], state["history"]
    known = [o for o in current.values() if o["shop"] == shop_id and not o.get("gone")]
    # A half-empty answer is far more likely to be a fault than half a shop vanishing.
    if len(known) >= 10 and len(offers) < len(known) / 2:
        raise ShopError(f"Réponse partielle : {len(offers)} offres au lieu de {len(known)}")
    for offer_id, offer in offers.items():
        offer["firstSeen"] = current.get(offer_id, {}).get("firstSeen", now)
        current[offer_id] = offer
    for offer in known:
        # An unreadable page says nothing about the product: keep what we knew.
        if offer["id"] not in offers and offer["id"].split(":")[1] not in skipped:
            offer.update(gone=True, available=False, inStock=0)
            for f in offer["flavours"]:
                f.update(available=False, qty=0 if f["qty"] is not None else None)
    for offer_id, offer in current.items():
        if offer["shop"] != shop_id:
            continue
        series = history.setdefault(offer_id, [])
        if not series or series[-1][1:] != point(offer):
            series.append([now, *point(offer)])


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(path)


def run(data_dir, shop_ids):
    data_dir.mkdir(parents=True, exist_ok=True)
    catalog_file, history_file = data_dir / "catalog.json", data_dir / "history.json"
    catalog = load(catalog_file, {"shops": {}, "offers": []})
    state = {"offers": {o["id"]: o for o in catalog["offers"]}, "history": load(history_file, {})}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    failures = 0
    for shop_id in shop_ids:
        shop = CONFIG["shops"][shop_id]
        status = catalog["shops"].setdefault(shop_id, {"lastSuccess": None})
        status.update(name=shop["name"], url=shop["base_url"], lastAttempt=now, error=None)
        try:
            offers, skipped = collect(shop_id, shop)
            merge(state, shop_id, offers, now, skipped)
            status["lastSuccess"] = now
            print(f"{shop['name']}: {len(offers)} offres")
        except ShopError as error:
            failures += 1
            status["error"] = str(error)
            print(f"{shop['name']}: ECHEC - {error}", file=sys.stderr)
    catalog["offers"] = sorted(state["offers"].values(), key=lambda o: o["id"])
    save(history_file, state["history"])
    save(catalog_file, catalog)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("site/data"))
    parser.add_argument("--shop", action="append", choices=list(CONFIG["shops"]))
    args = parser.parse_args()
    shops = args.shop or list(CONFIG["shops"])
    # One shop down is shown on the dashboard; only a total failure is an error.
    sys.exit(1 if run(args.data, shops) == len(shops) else 0)
