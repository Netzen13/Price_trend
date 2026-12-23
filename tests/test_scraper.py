import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scraper"))
import scrape  # noqa: E402
from parsing import classify, pack_size  # noqa: E402


def variant(options, price=100000, available=True, compare=None, qty=5):
    return {"options": options, "price": price, "compare": compare, "available": available, "qty": qty}


def product(title, variants, options=("Hương vị",), handle="p"):
    return {"handle": handle, "title": title, "brand": "B", "url": "https://x/p", "image": None,
            "options": list(options), "variants": variants}


def offer(i, price=100, stock=1):
    return {"id": f"s:{i}", "shop": "s", "price": price, "compare": None, "inStock": stock,
            "available": stock > 0, "flavours": [{"name": "", "price": price, "available": stock > 0, "qty": stock}]}


class Classify(unittest.TestCase):
    def test_types(self):
        for title, expected in {
            "Dymatize ISO 100 Hydrolyzed, 100% Whey Protein Isolate": "hydrolyzed",
            "ON Platinum Hydrowhey, 3.5 Lbs": "hydrolyzed",
            "APS ISOMORPH 28 | Pure Whey Isolate": "isolate",
            "Allmax Isoflex 5lbs": "isolate",
            "Viên NOW Creatine Monohydrate 750 mg": "creatine",
            "CanPrev Magnesium Bis-Glycinate 200 Gentle": "glycinate",
            "Now Magnesium Citrate": None,
            "NOW Magtein | Magnesium L-Threonate": None,
            "CanPrev Zinc Bis-Glycinate 25mg": None,
            "ON Gold Standard 100% Whey 5lbs": None,
            "Redcon1 Ration Whey Protein Blend 5lbs": None,
            "Muscletech Hydroxycut Elite": None,
            "Sample BiotechUSA Iso Whey Zero 1 serving": None,
            "JiMMYBAR! Creatine Functional Protein Bar 58g": None,
        }.items():
            with self.subTest(title):
                self.assertEqual((classify(title) or (None, None))[1], expected)


class PackSize(unittest.TestCase):
    def test_sizes(self):
        for text, expected in {
            "ISO 100, 5 Lbs (2.27 kg)": ("kg", 2.27),
            "PVL ISO Gold, 1,85 Lbs (840 gram)": ("kg", 0.84),
            "Nutricost 5Lbs (68 Servings)": ("kg", 2.268),
            "PVL Creatine, 300G - Unflavored": ("kg", 0.3),
            "Nutricost Creatine 3000 mg, 180 Capsules": ("caps", 180),
            "CanPrev 200 Gentle - 240 viên": ("caps", 240),
            "120 Veg Capsules": ("caps", 120),
            "NutraBio Creatine + HMB, 30 Servings": ("serv", 30),
            "Creatine 5g": None,
            "Magnesium Glycinate 200mg": None,
        }.items():
            with self.subTest(text):
                got = pack_size(text)
                self.assertEqual(got and (got["kind"], got["value"]), expected)


class Offers(unittest.TestCase):
    def test_cheapest_flavour_in_stock_sets_the_price(self):
        o, = scrape.build_offers("s", product("Whey Isolate 1kg", [
            variant(["A"], 900, available=False), variant(["B"], 1200), variant(["C"], 1000, compare=1500)]))
        self.assertEqual((o["price"], o["compare"], o["inStock"], o["unitPrice"]), (1000, 1500, 2, 1000))

    def test_one_offer_per_size(self):
        offers = scrape.build_offers("s", product("Creatine Powder", [
            variant(["300 Grams", "Kiwi"]), variant(["300 Grams", "Cola"]), variant(["500 Grams", "Kiwi"])],
            options=("Size", "Hương vị")))
        self.assertEqual([(o["id"], len(o["flavours"])) for o in offers], [("s:p:300-grams", 2), ("s:p:500-grams", 1)])
        self.assertEqual(offers[0]["flavours"][0]["name"], "Cola")

    def test_size_hidden_in_unnamed_option(self):
        offers = scrape.build_offers("s", product("Perfect Creatine", [
            variant(["1000 g (200 Servings)"]), variant(["400 g (80 Servings)"])], options=("Title",)))
        self.assertEqual([o["pack"]["value"] for o in offers], [1.0, 0.4])

    def test_zero_price_and_fake_discount_are_dropped(self):
        self.assertEqual(scrape.build_offers("s", product("Creatine 300g", [variant(["A"], None)])), [])
        o, = scrape.build_offers("s", product("Creatine 300g", [variant(["A"], 500, compare=400)]))
        self.assertIsNone(o["compare"])


class Merge(unittest.TestCase):
    def setUp(self):
        self.state = {"offers": {}, "history": {}}
        scrape.merge(self.state, "s", {f"s:{i}": offer(i) for i in range(10)}, "t1")

    def again(self, when, changes=None, drop=(), skipped=()):
        offers = {f"s:{i}": offer(i) for i in range(10) if i not in drop}
        offers.update(changes or {})
        scrape.merge(self.state, "s", offers, when, skipped)

    def test_point_only_on_change(self):
        self.again("t2")
        self.assertEqual(self.state["history"]["s:1"], [["t1", 100, None, 1]])
        self.again("t3", {"s:1": offer(1, price=90)})
        self.assertEqual(self.state["history"]["s:1"][-1], ["t3", 90, None, 1])
        self.assertEqual(self.state["offers"]["s:1"]["firstSeen"], "t1")

    def test_vanished_product_goes_out_of_stock_then_returns(self):
        self.again("t2", drop=[3])
        self.assertTrue(self.state["offers"]["s:3"]["gone"])
        self.assertEqual(self.state["history"]["s:3"][-1], ["t2", 100, None, 0])
        self.again("t3")
        self.assertNotIn("gone", self.state["offers"]["s:3"])
        self.assertEqual(self.state["history"]["s:3"][-1], ["t3", 100, None, 1])

    def test_unreadable_page_is_not_a_vanished_product(self):
        before = copy.deepcopy(self.state)
        self.again("t2", drop=[3], skipped={"3"})
        self.assertEqual(self.state, before)

    def test_partial_answer_is_refused(self):
        before = copy.deepcopy(self.state)
        with self.assertRaises(scrape.ShopError):
            self.again("t2", drop=range(1, 10))
        self.assertEqual(self.state, before)


def page(handle, price=79000000):
    variants = [{"options": ["Vanilla"], "price": price, "compare_at_price": None, "available": True}]
    meta = {"@type": "Product", "name": f"Creatine {handle} 300g", "brand": {"name": "B"}, "image": ["https://x/i.jpg"]}
    return (f'<script type="application/json">{json.dumps(variants)}</script>'
            f'<script type="application/ld+json">{json.dumps(meta)}</script>')


class Shopify(unittest.TestCase):
    shop = {"name": "S", "platform": "shopify", "base_url": "https://x", "delay_seconds": 0}

    def fetch(self, count, broken=(), gone=()):
        urls = "".join(f"<url><loc>https://x/products/creatine-{i}</loc></url>" for i in range(count))

        def get(url):
            if url.endswith("/sitemap.xml"):
                return "<loc>https://x/sitemap_products_1.xml?a=1&amp;b=2</loc>"
            if "sitemap_products" in url:
                assert "&b=2" in url
                return urls + "<url><loc>https://x/products/shaker</loc></url>"
            i = int(url.rsplit("-", 1)[1])
            if i in gone:
                raise scrape.Gone(url)
            return "<html></html>" if i in broken else page(i)
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            return scrape.collect("s", self.shop, mock.Mock(get=get))

    def test_reads_relevant_pages_and_converts_price(self):
        offers, skipped = self.fetch(4)
        self.assertEqual((len(offers), offers["s:creatine-0"]["price"], skipped), (4, 790000, set()))

    def test_one_bad_page_is_skipped_and_removed_page_is_not(self):
        offers, skipped = self.fetch(10, broken=[2], gone=[5])
        self.assertEqual((len(offers), skipped), (8, {"creatine-2"}))

    def test_gives_up_after_three_failures(self):
        with self.assertRaises(scrape.ShopError):
            self.fetch(30, broken=[4, 5, 6])


class Run(unittest.TestCase):
    def test_failed_shop_keeps_its_prices_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            data = Path(tmp)
            good = {f"gymstore:{i}": {**offer(i), "id": f"gymstore:{i}", "shop": "gymstore"} for i in range(3)}
            with mock.patch.object(scrape, "collect", return_value=(good, set())):
                self.assertEqual(scrape.run(data, ["gymstore"]), 0)
            first = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
            with mock.patch.object(scrape, "collect", side_effect=scrape.ShopError("HTTP 429")):
                self.assertEqual(scrape.run(data, ["gymstore"]), 1)
            second = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(second["offers"], first["offers"])
            self.assertEqual(second["shops"]["gymstore"]["error"], "HTTP 429")
            self.assertEqual(second["shops"]["gymstore"]["lastSuccess"], first["shops"]["gymstore"]["lastSuccess"])


if __name__ == "__main__":
    unittest.main()
