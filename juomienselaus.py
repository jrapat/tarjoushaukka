import argparse
import json
import os
import re
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from playwright.sync_api import sync_playwright

# Tarkistetaan automaattisesti, ajetaanko skriptiä GitHub Actionsissa (CI) vai omalla koneella
is_ci = os.getenv("CI") is not None

HOME_STORE_URL = "https://www.k-ruoka.fi/kauppa/k-supermarket-hyrra"
HOME_STORE_SLUG = "k-supermarket-hyrra"
DISCOVERED_STORES_FILE = "discovered_stores.json"
MISS_CACHE_FILE = "drink_miss_cache.json"

MAX_DISTANCE_KM = 200.0
COOLDOWN_SECONDS = 48 * 3600
MISS_THRESHOLD = 3

# Oletuskauppamäärät (0 = ohita kategoria kokonaan)
CLI_DEFAULT_STORE_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else None
CLI_DRINK_STORE_COUNT = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else None

DEFAULT_STORE_COUNT = CLI_DEFAULT_STORE_COUNT if CLI_DEFAULT_STORE_COUNT is not None else 50
DRINK_STORE_COUNT = CLI_DRINK_STORE_COUNT if CLI_DRINK_STORE_COUNT is not None else 50

# Kategoriakohtaiset rajat (käytetään kun CLI-argumenttia ei ole pakotettu tai ylärajana isoille packeille)
CATEGORY_CONFIG = {
    "6-packit": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "24-packit (Limut)": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket"}},
    "24-packit (Novelle)": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket"}},
    "18-packit": {"max_stores": 75, "chains": {"k-citymarket", "k-supermarket"}},
    "18-packit (Tölkki)": {"max_stores": 75, "chains": {"k-citymarket", "k-supermarket"}},
    "7up 6-packit": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Mountain Dew 6-packit": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Muumilimu (0.5L)": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Muumilimu 6-pack (Tölkki)": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Dr. Pepper": {"max_stores": 150, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Nocco Julmust": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Volt Cola": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket", "k-market"}},
    "Olvi Hard Seltzer Cherry Pop": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket"}},
    "Koff Long Drink Vibe Cherry": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket"}},
    "Pirkka Lohifilee (n. 850 g)": {"max_stores": 100, "chains": {"k-citymarket", "k-supermarket"}},
    "NOCCO Joulukalenteri 2026": {"max_stores": 75, "chains": {"k-citymarket", "k-supermarket"}},
    "Red Bull Joulukalenteri": {"max_stores": 75, "chains": {"k-citymarket", "k-supermarket"}},
}

# Täydennetty etäisyyssanakirja Tuusulasta (km yhdensuuntaisesti)
TUUSULA_DISTANCES = {
    "K-Supermarket Kamppi": 32.0,
    "K-Supermarket Söderkulla": 35.0,
    "K-Market Kivikko": 23.0,
    "K-Supermarket Grani": 35.0,
    "K-Supermarket Mankkaa": 34.0,
    "K-Supermarket Lippulaiva": 41.0,
    "K-Market Iivisniemi": 42.0,
    "K-Market Latokaski": 39.0,
    "K-Supermarket Aurora": 31.0,
    "K-Supermarket Suurpelto": 36.0,
    "Hyrrä": 1,
    "Hyrylä": 1,
    "Lahela": 3,
    "Sahankulma": 4,
    "Parila": 5,
    "Järvenpää": 10,
    "Kinnari": 10,
    "Kyrölä": 10,
    "Saunakallio": 10,
    "Pajala": 11,
    "Kerava": 12,
    "Karuselli": 12,
    "Keravan asema": 12,
    "Kalevantori": 12,
    "Ahjontori": 12,
    "Haarajoki": 13,
    "Satukallio": 13,
    "Kellokoski": 14,
    "Kivistö": 14,
    "Jokela": 20,
    "Pornainen": 28,
    "Mäntsälä": 32,
    "Lähde": 22,
    "Rajamäki": 22,
    "Klaukkala": 22,
    "Nurmijärvi": 20,
    "Masi": 20,
    "Röykkä": 28,
    "Karppala": 25,
    "Nummela": 45,
    "Karkkila": 55,
    "Lohja": 45,
    "Kirkkonummi": 48,
    "Korso": 15,
    "Nikinmäki": 15,
    "Hakunila": 15,
    "Ilola": 15,
    "Kulomäki": 15,
    "Mikkola": 16,
    "Rekola": 16,
    "Oregano": 16,
    "Asola": 17,
    "Koivukylä": 17,
    "Tammisto": 18,
    "Jumbo": 18,
    "Tikkuri": 18,
    "Dixi": 18,
    "Kielotie": 18,
    "Jokiniemi": 18,
    "Simonkallio": 18,
    "Peltola": 18,
    "Yliveto": 18,
    "Riskiläkuja": 18,
    "Kastanja": 18,
    "Kartanonkoski": 18,
    "Ristipuro": 18,
    "Ylästö": 16,
    "Manteli": 20,
    "Honkatori": 22,
    "Martsari": 21,
    "Martinlaakson Ostari": 21,
    "Martinlaakso": 21,
    "Myyrmäki": 22,
    "Myyrvalinta": 22,
    "Louhela": 22,
    "Niipperi": 22,
    "Länsimäki": 22,
    "Pähkinärinne": 25,
    "Hämeenkylä": 24,
    "Pähkinä": 24,
    "Puistori": 20,
    "Heikinlaakso": 20,
    "Suutarila": 20,
    "Tapuli": 20,
    "Siltamäki": 21,
    "Töyrynummi": 21,
    "Torpparinmäki": 21,
    "Jakomäki": 22,
    "Viikki": 23,
    "Myllypuro": 24,
    "Vesala": 24,
    "Pukinmäki": 22,
    "Savela": 22,
    "Pikkusisko": 22,
    "Mustapekka": 25,
    "Konala": 25,
    "Kontumarket": 25,
    "Easton": 25,
    "Columbus": 25,
    "Basilika": 25,
    "Pohjois-Haaga": 26,
    "Haaga": 26,
    "Reimarla": 26,
    "Hertta": 26,
    "Derby": 26,
    "Leppävaara": 26,
    "Perkkaa": 27,
    "Redi": 27,
    "Tripla": 27,
    "Pasilan asema": 28,
    "Sture": 28,
    "Verkkosaari": 29,
    "Mäkelänkatu": 28,
    "Arabia": 26,
    "Arabianranta": 26,
    "Toukola": 26,
    "Naapuri": 26,
    "Kannelmäki": 25,
    "Maununneva": 25,
    "Pihlajisto": 24,
    "Siilitie": 24,
    "Latokartano": 23,
    "Myllypadontie": 24,
    "Kurkimäki": 26,
    "Mellunmäki": 26,
    "Rastila": 26,
    "Aurinkolahti": 27,
    "Roihuvuori": 27,
    "Herttoniemi": 27,
    "Sello": 28,
    "Lähderanta": 27,
    "Malmi": 28,
    "Malminmäki": 28,
    "Munkki": 28,
    "Merihaka": 29,
    "Kasarmi": 30,
    "Postitalo": 30,
    "Saari": 30,
    "Masurkka": 30,
    "Kasari": 30,
    "Iso Omena": 33,
    "Ruoholahti": 34,
    "Kivenlahti": 35,
    "Porvoo": 45,
    "Tarmola": 47,
    "Hyvinkäänkylä": 20,
    "Hyvinkää": 20,
    "Vieremä": 22,
    "Kumela": 48,
    "Riihimäki": 48,
    "Peltosaari": 48,
    "Munckinkatu": 48,
    "Hakalantori": 48,
    "Ukko-Pekka": 48,
    "Veturi": 48,
    "Turenki": 65,
    "Hämeensaari": 75,
    "Hämeenlinna": 75,
    "Tiiriö": 78,
    "Hattula": 82,
    "Forssa": 120,
    "Orimattila": 60,
    "Laune": 68,
    "Paavola": 70,
    "Karisma": 72,
    "Okeroinen": 67,
    "Heinola": 105,
    "Kouvola": 135,
    "Kotka": 130,
    "Pasaati": 130,
    "Valkeakoski": 115,
    "Ideapark": 135,
    "Lielahti": 150,
    "Turtola": 145,
    "Linnainmaa": 145,
    "Pirkkala": 145,
    "Nokia": 150,
    "HerkkuDuo": 145,
    "Pirkanpoika": 140,
    "Löytis": 140,
    "Jämsä": 205,
}

# Vakiokauppalista (slug + nimi), painottaen lähikauppoja ja K-Marketeja
SEED_STORE_SLUGS = [
    ("k-supermarket-hyrra", "K-Supermarket Hyrrä"),
    ("k-market-parila", "K-Market Parila"),
    ("k-market-lahela", "K-Market Lahela"),
    ("k-supermarket-karuselli", "K-Supermarket Karuselli"),
    ("k-citymarket-kerava", "K-Citymarket Kerava"),
    ("k-citymarket-jarvenpaa", "K-Citymarket Järvenpää"),
    ("k-supermarket-pajala", "K-Supermarket Pajala"),
    ("k-supermarket-korso", "K-Supermarket Korso"),
    ("k-supermarket-nikinmaki", "K-Supermarket Nikinmäki"),
    ("k-supermarket-hakunila", "K-Supermarket Hakunila"),
    ("k-citymarket-koivukyla", "K-Citymarket Koivukylä"),
    ("k-citymarket-jumbo", "K-Citymarket Jumbo"),
    ("k-citymarket-tammisto", "K-Citymarket Tammisto"),
    ("k-supermarket-yliveto", "K-Supermarket Yliveto"),
    ("k-citymarket-kivisto", "K-Citymarket Kivistö"),
    ("k-market-dixi", "K-Market Dixi"),
    ("k-market-tikkuri", "K-Market Tikkuri"),
    ("k-citymarket-myyrmaki", "K-Citymarket Myyrmäki"),
    ("k-supermarket-martinlaakson-ostari", "K-Supermarket Martinlaakson Ostari"),
    ("k-supermarket-martsari", "K-Supermarket Martsari"),
    ("k-citymarket-malmi", "K-Citymarket Malmi"),
    ("k-citymarket-easton", "K-Citymarket Easton"),
    ("k-citymarket-columbus", "K-Citymarket Columbus"),
    ("k-supermarket-redi", "K-Supermarket Redi"),
    ("k-supermarket-tripla", "K-Supermarket Tripla"),
    ("k-supermarket-kamppi", "K-Supermarket Kamppi"),
    ("k-citymarket-ruoholahti", "K-Citymarket Ruoholahti"),
    ("k-supermarket-leppavaara", "K-Supermarket Leppävaara"),
    ("k-citymarket-sello", "K-Citymarket Sello"),
    ("k-citymarket-iso-omena", "K-Citymarket Iso Omena"),
    ("k-supermarket-lippulaiva", "K-Supermarket Lippulaiva"),
    ("k-citymarket-hyvinkaa", "K-Citymarket Hyvinkää"),
    ("k-citymarket-klaukkala", "K-Citymarket Klaukkala"),
    ("k-supermarket-nurmijarvi", "K-Supermarket Nurmijärvi"),
    ("k-citymarket-mantsala", "K-Citymarket Mäntsälä"),
    ("k-citymarket-riihimaki", "K-Citymarket Riihimäki"),
    ("k-citymarket-hameensaari", "K-Citymarket Hämeensaari"),
    ("k-supermarket-honkatori", "K-Supermarket Honkatori"),
    ("k-supermarket-konala", "K-Supermarket Konala"),
    ("k-supermarket-arabia", "K-Supermarket Arabia"),
    ("k-supermarket-haaga", "K-Supermarket Haaga"),
    ("k-supermarket-munkki", "K-Supermarket Munkki"),
    ("k-supermarket-viikki", "K-Supermarket Viikki"),
    ("k-supermarket-myllypuro", "K-Supermarket Myllypuro"),
    ("k-supermarket-oregano", "K-Supermarket Oregano"),
    ("k-supermarket-lahde", "K-Supermarket Lähde"),
    ("k-supermarket-lahderanta", "K-Supermarket Lähderanta"),
    ("k-supermarket-aurora", "K-Supermarket Aurora"),
    ("k-supermarket-kasarmi", "K-Supermarket Kasarmi"),
]


def parse_cli_flags():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("store_count", nargs="?")
    parser.add_argument("drink_store_count", nargs="?")
    parser.add_argument("--max-km", type=float, default=MAX_DISTANCE_KM)
    parser.add_argument("--include-kmarket", action="store_true")
    parser.add_argument("--refresh-misses", action="store_true")
    args, _ = parser.parse_known_args()
    return args


def canonical_store_id(name_or_slug: str) -> str:
    """Yhdistää kaupan nimen ja slug-muodot samaan vertailuavaimeen."""
    s = (
        (name_or_slug or "")
        .lower()
        .replace("\u2011", "-")
        .replace("\u2013", "-")
        .replace("\u00a0", " ")
    )
    return re.sub(r"[^a-z0-9äöå]+", "-", s).strip("-")


def get_store_chain(name_or_slug: str) -> str:
    s = canonical_store_id(name_or_slug)
    if s.startswith("k-citymarket") or "citymarket" in s:
        return "k-citymarket"
    if s.startswith("k-supermarket") or "supermarket" in s:
        return "k-supermarket"
    if s.startswith("k-market") or "market" in s:
        return "k-market"
    return "other"


def slug_to_store_name(slug: str) -> str:
    if not slug:
        return ""
    s = canonical_store_id(slug)
    s = re.sub(r"^k-citymarket-", "K-Citymarket ", s)
    s = re.sub(r"^k-supermarket-", "K-Supermarket ", s)
    s = re.sub(r"^k-market-", "K-Market ", s)
    s = re.sub(r"^k-", "K-", s)
    return " ".join(
        p.capitalize() if p not in ["ja", "oy", "ab"] else p for p in s.split("-")
    ).strip()


def load_json_dict(filepath: str) -> dict:
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"⚠️ Virhe luettaessa {filepath}: {e}")
        return {}


def save_json_dict(filepath: str, data: dict):
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"⚠️ Virhe tallennettaessa {filepath}: {e}")


def load_discovered_stores(filepath: str = DISCOVERED_STORES_FILE) -> dict:
    data = load_json_dict(filepath)
    return {
        str(slug): str(name or slug_to_store_name(slug))
        for slug, name in data.items()
        if slug
    }


def save_discovered_stores(discovered_registry: dict, filepath: str = DISCOVERED_STORES_FILE):
    if not discovered_registry:
        return
    existing = load_discovered_stores(filepath)
    merged = dict(existing)
    for slug, name in discovered_registry.items():
        if slug:
            merged[str(slug)] = str(name or slug_to_store_name(slug))
    save_json_dict(filepath, merged)
    print(
        f"💾 Tallennettu {len(merged)} kauppaa tiedostoon {filepath} (uusia tässä ajossa: {len(discovered_registry)})."
    )


def should_skip_by_cache(cache: dict, store_key: str, category: str, now: float, refresh_misses: bool) -> bool:
    if refresh_misses:
        return False
    entry = cache.get(category, {}).get(store_key)
    if not entry:
        return False
    return entry.get("misses", 0) >= MISS_THRESHOLD and now < entry.get("skip_until", 0)


def record_cache_result(cache: dict, store_key: str, category: str, found: bool, now: float):
    cat_map = cache.setdefault(category, {})
    if found:
        cat_map.pop(store_key, None)
        return
    entry = cat_map.get(store_key, {"misses": 0, "skip_until": 0})
    entry["misses"] = int(entry.get("misses", 0)) + 1
    if entry["misses"] >= MISS_THRESHOLD:
        entry["skip_until"] = now + COOLDOWN_SECONDS
    cat_map[store_key] = entry


def build_store_target_url(base_url: str, store_slug: str = "") -> str:
    if not store_slug:
        return base_url
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query)
    qs["kauppa"] = [store_slug]
    return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))


def get_distance(store_name: str, city_hint: str = "") -> float:
    combined = (
        f"{canonical_store_id(store_name)} {canonical_store_id(city_hint)}".replace("-", " ")
    )
    if any(x in combined for x in ["hyrra", "hyrylä"]):
        return 1.0

    for key, dist in TUUSULA_DISTANCES.items():
        if key.lower() in combined:
            return float(dist)

    if any(x in combined for x in ["tuusula"]):
        return 1.0
    if any(x in combined for x in ["järvenpää"]):
        return 10.0
    if any(x in combined for x in ["kerava"]):
        return 12.0
    if any(x in combined for x in ["vantaa", "korso", "tikkurila", "koivukylä"]):
        return 18.0
    if any(x in combined for x in ["sipoo"]):
        return 25.0
    if any(x in combined for x in ["helsinki", "espoo", "kauniainen"]):
        return 28.0
    if any(x in combined for x in ["nurmijärvi", "rajamäki", "klaukkala"]):
        return 22.0
    if any(x in combined for x in ["hyvinkää"]):
        return 20.0
    if any(x in combined for x in ["mäntsälä", "porvoo"]):
        return 35.0
    if any(
        x in combined
        for x in ["riihimäki", "lohja", "vihti", "nummela", "kirkkonummi"]
    ):
        return 48.0
    if any(x in combined for x in ["lahti", "orimattila"]):
        return 65.0
    if any(x in combined for x in ["hämeenlinna", "turenki", "hämeensaari"]):
        return 75.0

    return 120.0


def accept_cookies(page):
    try:
        btn = page.locator(
            '#onetrust-accept-btn-handler, button:has-text("Hyväksy kaikki")'
        )
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click(force=True, timeout=1000)
            page.wait_for_timeout(120)
    except Exception:
        pass


def is_blocked(page) -> bool:
    try:
        txt = (page.inner_text("body") or "").lower()
        return any(
            w in txt
            for w in [
                "pyyntö estetty",
                "pyyntö evätty",
                "access denied",
                "request blocked",
            ]
        )
    except Exception:
        return False


def goto_with_retry(page, url: str, attempts: int = 2, wait_after_ms: int = 200) -> bool:
    for attempt in range(1, attempts + 1):
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if wait_after_ms > 0:
            page.wait_for_timeout(wait_after_ms)
        accept_cookies(page)
        if not is_blocked(page):
            return True
        if attempt < attempts:
            print(
                f"\n   ⚠️ Estetty yrityksellä {attempt}/{attempts} ({url}), odotetaan ja yritetään uudelleen...",
                end=" ",
                flush=True,
            )
            page.wait_for_timeout(900)
    return not is_blocked(page)


def reset_to_hyrra(page):
    goto_with_retry(page, HOME_STORE_URL, attempts=2, wait_after_ms=300)


def wait_for_product_dom(page, timeout_ms: int = 5500) -> bool:
    try:
        page.wait_for_selector(
            '[data-testid="product-name"], [data-testid="product-price"]',
            state="attached",
            timeout=timeout_ms,
        )
        page.wait_for_timeout(120)
        return True
    except Exception:
        return False


def is_availability_limited(page) -> bool:
    try:
        txt = (page.inner_text("body") or "").lower()
        return (
            "emme voi näyttää saatavuutta" in txt
            or "yritä myöhemmin uudelleen" in txt
        )
    except Exception:
        return False


def get_other_stores(page, base_url: str, availability_blocked_flag: list):
    if availability_blocked_flag and availability_blocked_flag[0]:
        return []

    raw = []
    try:
        avail = page.locator(
            'button:has-text("Saatavuus"), a:has-text("Saatavuus"), [role="button"]:has-text("Saatavuus"), summary:has-text("Saatavuus")'
        )
        if avail.count() > 0:
            btn = avail.first
            if btn.get_attribute("aria-expanded") != "true":
                btn.scroll_into_view_if_needed(timeout=900)
                btn.click(force=True, timeout=1100)
                try:
                    page.wait_for_selector('a[href*="?kauppa="]', timeout=1200)
                except Exception:
                    pass
    except Exception:
        pass

    if is_availability_limited(page):
        if availability_blocked_flag:
            availability_blocked_flag[0] = True
        return []

    try:
        raw = page.evaluate("""
            () => {
                const links = Array.from(document.querySelectorAll('a[href*="?kauppa="]'));
                return links.map(a => ({
                    name: (a.innerText || '').trim().replace(/\\s+/g, ' '),
                    href: a.getAttribute('href') || ''
                })).filter(x => x.name.length > 0 && x.href.length > 0);
            }
        """)
    except Exception:
        raw = []

    stores = []
    seen = set()
    for item in raw:
        href = item["href"]
        full_href = href if href.startswith("http") else "https://www.k-ruoka.fi" + href
        parsed = urlparse(full_href)
        qs = parse_qs(parsed.query)
        slug = qs.get("kauppa", [None])[0] or ""
        if not slug:
            continue

        name = item["name"] or slug_to_store_name(slug)
        key = canonical_store_id(slug or name)
        if key and key not in seen:
            seen.add(key)
            stores.append({
                "key": key,
                "name": name,
                "slug": slug,
                "url": build_store_target_url(base_url, slug),
            })
    return stores


def build_seed_stores(base_url: str, discovered_registry: dict, persisted_stores: dict, max_km: float):
    combined = []
    for slug, name in discovered_registry.items():
        combined.append((slug, name))
    for slug, name in persisted_stores.items():
        combined.append((slug, name))
    for slug, name in SEED_STORE_SLUGS:
        combined.append((slug, name))

    out = []
    seen = set()
    for slug, name in combined:
        key = canonical_store_id(slug or name)
        if not key or key in seen:
            continue
        seen.add(key)
        store_label = name or slug_to_store_name(slug)
        dist = get_distance(store_label, slug)
        if dist > max_km:
            continue
        out.append({
            "key": key,
            "name": store_label,
            "slug": slug,
            "url": build_store_target_url(base_url, slug),
        })

    out.sort(key=lambda s: get_distance(s.get("name", ""), s.get("slug", "")))
    return out


def extract_product_data(page, fallback_store_name: str = ""):
    data = page.evaluate("""
        () => {
            const scope = document.querySelector('[role="dialog"]') || document;
            const infoLink = document.querySelector('a[href^="/kauppa/k-"]');
            const storeHref = infoLink ? (infoLink.getAttribute('href') || '') : '';

            const nameEl = scope.querySelector('[data-testid="product-name"]')
                || document.querySelector('[data-testid="product-name"]');
            const product = nameEl ? nameEl.innerText.trim().replace(/\\s+/g, ' ') : '';

            const pc = scope.querySelector('[class*="ProductPrice__Container"]')
                || document.querySelector('[class*="ProductPrice__Container"]');
            let price = '';
            if (pc) {
                const ip = pc.querySelector('[class*="IntegerPart"]');
                const dp = pc.querySelector('[class*="DecimalPart"]');
                const extra = pc.querySelector('[class*="ProductPrice__Extra"]');
                const sr = pc.querySelector('[data-testid="product-price"]');

                if (ip && dp) {
                    const extraTxt = extra ? extra.innerText.trim().replace(/\\s+/g, ' ') : '';
                    price = `${ip.innerText.trim()},${dp.innerText.trim()} €` + (extraTxt ? ` ${extraTxt}` : '');
                } else if (sr) {
                    price = sr.innerText.trim().replace(/\\s+/g, ' ');
                } else {
                    price = pc.innerText.trim().replace(/\\s+/g, ' ');
                }
            } else {
                const fp = document.querySelector('[data-testid="product-price"]');
                if (fp) price = fp.innerText.trim().replace(/\\s+/g, ' ');
            }
            return { storeHref, product, price };
        }
    """)

    qs = parse_qs(urlparse(page.url).query)
    slug = qs.get("kauppa", [None])[0] or ""
    if not slug and data.get("storeHref"):
        m = re.search(r"/kauppa/(k-[^/?#]+)", data["storeHref"])
        if m:
            slug = m.group(1)

    store = slug_to_store_name(slug) if slug else fallback_store_name
    return {
        "store": store,
        "product": data.get("product", ""),
        "price": data.get("price", ""),
    }


def parse_price_and_qty(price_text: str):
    if not price_text:
        return None

    match = re.search(r"(\d+[\.,]\d+|\d+)\s*€(?!\s*/\s*kg)", price_text)
    if not match:
        match = re.search(r"(\d+[\.,]\d+|\d+)\s*€", price_text)
    if not match:
        return None

    total_val = float(match.group(1).replace(",", "."))

    qty = 1
    qty_match = re.search(r"/\s*(\d{1,2})\s*kpl\b", price_text, re.IGNORECASE)
    if qty_match:
        parsed_qty = int(qty_match.group(1))
        if 2 <= parsed_qty <= 24:
            qty = parsed_qty

    return total_val / qty


def check_product_group(
    page,
    search_url: str,
    group_label: str,
    target_store_count: int = DEFAULT_STORE_COUNT,
    required_keywords: list = None,
    exclude_keywords: list = None,
    liters: float = 7.92,
    total_deposit: float = 0.0,
    discovered_registry: dict = None,
    persisted_stores: dict = None,
    miss_cache: dict = None,
    max_km: float = MAX_DISTANCE_KM,
    include_kmarket: bool = False,
    refresh_misses: bool = False,
):
    cfg = CATEGORY_CONFIG.get(group_label, {})
    cat_max_stores = cfg.get("max_stores", target_store_count)
    effective_target = min(target_store_count, cat_max_stores) if CLI_DEFAULT_STORE_COUNT is None else target_store_count

    if effective_target <= 0:
        print(f"\n⏭️ OHITETAAN KATEGORIA: {group_label.upper()} (target_store_count={effective_target})")
        return []

    allowed_chains = set(cfg.get("chains", {"k-citymarket", "k-supermarket", "k-market"}))
    if include_kmarket:
        allowed_chains.add("k-market")

    print(
        f"\n🥤 HAETAAN KATEGORIA: {group_label.upper()} "
        f"(kauppoja: {effective_target}, max {max_km:.0f} km, ketjut: {sorted(allowed_chains)})"
    )

    required_keywords = required_keywords or []
    exclude_keywords = exclude_keywords or []
    discovered_registry = discovered_registry if discovered_registry is not None else {}
    persisted_stores = persisted_stores if persisted_stores is not None else {}
    miss_cache = miss_cache if miss_cache is not None else {}
    now = time.time()

    results = []
    checked_keys = set()
    queued_keys = set()
    queue = []
    availability_blocked = [False]
    skipped_by_cache = 0

    def is_allowed_store(s: dict) -> bool:
        label = s.get("name") or s.get("slug", "")
        chain = get_store_chain(s.get("slug") or label)
        dist = get_distance(label, s.get("slug", ""))
        return dist <= max_km and (chain in allowed_chains or chain == "other")

    def enqueue_stores(new_list):
        added = 0
        for s in new_list:
            k = s.get("key") or canonical_store_id(s.get("slug") or s.get("name", ""))
            if not k or k in checked_keys or k in queued_keys:
                continue
            if not is_allowed_store(s):
                continue
            queued_keys.add(k)
            s["key"] = k
            if s.get("slug"):
                discovered_registry[s["slug"]] = s.get("name") or slug_to_store_name(s["slug"])
            queue.append(s)
            added += 1
        if added > 0:
            queue.sort(key=lambda s: get_distance(s.get("name", ""), s.get("slug", "")))
        return added

    try:
        reset_to_hyrra(page)

        start_url = build_store_target_url(search_url, HOME_STORE_SLUG)
        ok = goto_with_retry(page, start_url, attempts=2, wait_after_ms=300)
        if not ok:
            print("⚠️ Sivu estettiin myös uusintayrityksellä.")
        wait_for_product_dom(page, timeout_ms=6000)

        active_base = page.url
        initial_info = extract_product_data(page, fallback_store_name="K-Supermarket Hyrrä")
        prod_init = initial_info.get("product", "")
        price_init = initial_info.get("price", "")
        store_init = initial_info.get("store", "") or "K-Supermarket Hyrrä"

        if prod_init:
            p_low = prod_init.lower()
            unit_val = parse_price_and_qty(price_init)
            if (
                unit_val is not None
                and (not required_keywords or all(req in p_low for req in required_keywords))
                and not any(ex in p_low for ex in exclude_keywords)
            ):
                s_key = canonical_store_id(HOME_STORE_SLUG)
                s_dist = get_distance(store_init, HOME_STORE_SLUG)
                checked_keys.add(s_key)
                discovered_registry[HOME_STORE_SLUG] = store_init
                record_cache_result(miss_cache, s_key, group_label, True, now)
                results.append({
                    "store": store_init,
                    "distance": s_dist,
                    "product": prod_init,
                    "basePrice": unit_val,
                    "liters": liters,
                    "deposit": total_deposit,
                })
                print(f"[0/{effective_target}] {store_init} ({s_dist:.0f} km): {unit_val:.2f} €")

        initial_stores = get_other_stores(page, active_base, availability_blocked)
        enqueue_stores(initial_stores)

        if len(queue) == 0 and len(results) < effective_target:
            added_seed = enqueue_stores(
                build_seed_stores(active_base, discovered_registry, persisted_stores, max_km)
            )
            if availability_blocked[0]:
                print(
                    f"Saatavuus muissa kaupoissa rajoitettu -> lisättiin {added_seed} varakauppaa suoraan hakuun."
                )
            else:
                print(f"Löytyi 0 uutta linkkiä -> lisättiin {added_seed} kauppaa kiertoon.")
        else:
            print(f"Löytyi {len(queue)} kauppaa kiertoon.")

        checked_count = len(results)

        while queue and checked_count < effective_target:
            cur = queue.pop(0)
            s_key = cur["key"]
            if s_key in checked_keys:
                continue

            if should_skip_by_cache(miss_cache, s_key, group_label, now, refresh_misses):
                checked_keys.add(s_key)
                skipped_by_cache += 1
                continue

            checked_keys.add(s_key)
            store_name = cur["name"]
            dist = get_distance(store_name, cur.get("slug", ""))

            print(
                f"[{checked_count+1}/{effective_target}] {store_name}"
                f" ({dist:.0f} km)",
                end=" -> ",
                flush=True,
            )

            try:
                ok = goto_with_retry(page, cur["url"], attempts=2, wait_after_ms=180)
                if not ok:
                    print("estetty.")
                    continue

                wait_for_product_dom(page, timeout_ms=4500)
                info = extract_product_data(page, fallback_store_name=store_name)
                actual_store = info.get("store") or store_name
                actual_key = canonical_store_id(actual_store)
                if actual_key:
                    checked_keys.add(actual_key)

                prod_name = info.get("product", "")
                price_txt = info.get("price", "")
                unit_val = parse_price_and_qty(price_txt)
                p_low = prod_name.lower()

                valid_product = (
                    bool(prod_name)
                    and (not required_keywords or all(req in p_low for req in required_keywords))
                    and not any(ex in p_low for ex in exclude_keywords)
                )

                if valid_product and unit_val is not None:
                    checked_count += 1
                    record_cache_result(miss_cache, s_key, group_label, True, now)
                    print(f"{unit_val:.2f} €", end="")
                    results.append({
                        "store": actual_store,
                        "distance": dist,
                        "product": prod_name,
                        "basePrice": unit_val,
                        "liters": liters,
                        "deposit": total_deposit,
                    })
                else:
                    record_cache_result(miss_cache, s_key, group_label, False, now)
                    print("ei hintaa / ei osumaa.", end="")

                if checked_count < effective_target:
                    added = 0
                    if not availability_blocked[0] and len(queue) < 15:
                        more = get_other_stores(page, active_base, availability_blocked)
                        added = enqueue_stores(more)
                    if len(queue) == 0:
                        added += enqueue_stores(
                            build_seed_stores(active_base, discovered_registry, persisted_stores, max_km)
                        )
                    print(f" (+{added} uutta kauppaa, jonossa {len(queue)})")
                else:
                    print()

            except Exception as e:
                print(f"Virhe: {e}")

        if skipped_by_cache:
            print(f"ℹ️ Ohitettiin {skipped_by_cache} kauppaa välimuistin perusteella ({group_label}).")

    except Exception as e:
        print(f"\n⚠️ Kategoria {group_label} epäonnistui: {e}")

    return results


def git_push_updates():
    print("\n🔄 Päivitetään data.json GitHub-repositorioosi...")
    try:
        files_to_add = ["data.json"]
        for extra in (DISCOVERED_STORES_FILE, MISS_CACHE_FILE):
            if os.path.exists(extra):
                files_to_add.append(extra)

        subprocess.run(["git", "pull", "--rebase", "--autostash"], check=True)
        subprocess.run(["git", "add"] + files_to_add, check=True)
        subprocess.run(
            [
                "git",
                "commit",
                "-m",
                "Automated price update from local scraper [skip ci]",
            ],
            check=True,
        )
        subprocess.run(["git", "push"], check=True)
        print("🚀 Päivitys työnnetty GitHubiin!")
    except subprocess.CalledProcessError:
        print("ℹ️ Ei uusia muutoksia pushattavaksi tai git-komento epäonnistui.")


if __name__ == "__main__":
    cli = parse_cli_flags()
    persisted_stores = load_discovered_stores()
    miss_cache = load_json_dict(MISS_CACHE_FILE)
    discovered_registry = {}

    if persisted_stores:
        print(f"📂 Ladattiin {len(persisted_stores)} aiemmin tallennettua kauppaa tiedostosta {DISCOVERED_STORES_FILE}.")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=is_ci,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
                "--start-maximized",
            ],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="fi-FI",
            viewport={"width": 1280, "height": 900},
            extra_http_headers={"Accept-Language": "fi-FI,fi;q=0.9"},
        )
        page = context.new_page()
        page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        print(f"1a) Avataan aloitussivu (1/2): {HOME_STORE_URL}")
        goto_with_retry(page, HOME_STORE_URL, attempts=2, wait_after_ms=600)
        print(f"1b) Avataan aloitussivu (2/2): {HOME_STORE_URL}")
        goto_with_retry(page, HOME_STORE_URL, attempts=2, wait_after_ms=600)

        common_kwargs = {
            "discovered_registry": discovered_registry,
            "persisted_stores": persisted_stores,
            "miss_cache": miss_cache,
            "max_km": cli.max_km,
            "include_kmarket": cli.include_kmarket,
            "refresh_misses": cli.refresh_misses,
        }

        res_6pack = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku?haku=Pepsi%20max&tuote=pepsi-max-033l-tlk-6-pack-6413605015555",
            group_label="6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["6"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            **common_kwargs,
        )

        res_limut = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=24%20pack&tuote=coca-cola-zero-033l-kmp-24-pack-6415600550413",
            group_label="24-packit (Limut)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["24"],
            exclude_keywords=["novelle", "kivennäisvesi", "vichy"],
            liters=7.92,
            total_deposit=2.40,
            **common_kwargs,
        )

        res_novelle = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku?haku=novelle&tuote=novelle-kivennaisve-033l-kmp-24-pack-6413601003846",
            group_label="24-packit (Novelle)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["novelle"],
            exclude_keywords=[],
            liters=7.92,
            total_deposit=2.40,
            **common_kwargs,
        )

        res_18pack = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat/cola-juomat?tuote=pepsi-max-033l-kmp-18-pack-6413605291584",
            group_label="18-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["18"],
            exclude_keywords=["novelle", "kivennäisvesi"],
            liters=5.94,
            total_deposit=1.80,
            **common_kwargs,
        )

        res_18pack_tulkki = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=24%20pack%20pepsi&tuote=pepsi-max-033l-tlk-18-pack-6413605203440",
            group_label="18-packit (Tölkki)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["18"],
            exclude_keywords=["novelle", "kivennäisvesi"],
            liters=5.94,
            total_deposit=2.70,
            **common_kwargs,
        )

        res_7up = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=7up-zero-sugar-033l-tlk-6-pack-6413605254411",
            group_label="7up 6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["7up"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            **common_kwargs,
        )

        res_mountaindew = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=mountain-dew-no-sugar-033l-tlk-6-pack-6413605191600",
            group_label="Mountain Dew 6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["mountain", "dew"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            **common_kwargs,
        )

        res_muumilimu = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku?haku=Muumi&tuote=muumi-metsamansikka-sokeriton-05l-kmp-6415600566667",
            group_label="Muumilimu (0.5L)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["0,5l"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.5,
            total_deposit=0.20,
            **common_kwargs,
        )

        res_muumilimu_6pack = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=muumi-metsamansikka-033l-tlk-6-pack-6415600591737",
            group_label="Muumilimu 6-pack (Tölkki)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["muumi"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            **common_kwargs,
        )

        res_drpepper = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=dr-pepper-original-033l-tlk-6-pack-6415600596589",
            group_label="Dr. Pepper",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["dr", "pepper"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            **common_kwargs,
        )

        res_julmust = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku?haku=julmust&tuote=nocco-julmust-033l-tlk-7340131605853",
            group_label="Nocco Julmust",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["julmust"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.33,
            total_deposit=0.15,
            **common_kwargs,
        )

        res_voltcola = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku?haku=volt%20cola&tuote=volt-cola-energy-05l-tlk-4027752000795",
            group_label="Volt Cola",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["volt", "cola"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.5,
            total_deposit=0.15,
            **common_kwargs,
        )

        res_hard_seltzer_cherry = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=Seltzer&tuote=olvi-hard-seltzer-che-pop-45-033l-tlk-6419800082392",
            group_label="Olvi Hard Seltzer Cherry Pop",
            target_store_count=DRINK_STORE_COUNT,
            required_keywords=["cherry", "pop"],
            exclude_keywords=[],
            liters=0.33,
            total_deposit=0.15,
            **common_kwargs,
        )

        res_koff_ld_cherry = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=Long%20drink%20Cherry&tuote=koff-ld-vibe-55-033l-tlk-6415600595254",
            group_label="Koff Long Drink Vibe Cherry",
            target_store_count=DRINK_STORE_COUNT,
            required_keywords=["koff", "vibe"],
            exclude_keywords=[],
            liters=0.33,
            total_deposit=0.15,
            **common_kwargs,
        )

        res_pirkka_lohifile = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/kauppa/tuotehaku/kala-ja-merenelavat/tuorekala/lohi?tuote=pirkka-lohifile-c-n850g-ruodoton-asc-vak-2371635400007",
            group_label="Pirkka Lohifilee (n. 850 g)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["pirkka", "lohifile"],
            exclude_keywords=[],
            liters=0.85,
            total_deposit=0.0,
            **common_kwargs,
        )

        res_nocco_joulukalenteri_2026 = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=Nocco&tuote=nocco-joulukalenteri-2026-033l-23-tlk-7340131606195",
            group_label="NOCCO Joulukalenteri 2026",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["nocco", "joulukalenteri"],
            exclude_keywords=[],
            liters=7.59,
            total_deposit=3.45,
            **common_kwargs,
        )

        res_redbull_joulukalenteri = check_product_group(
            page=page,
            search_url="https://www.k-ruoka.fi/haku?q=Joulukalenteri&tuote=red-bull-joulukalenteri-26-025l-24-tlk-9002490299842",
            group_label="Red Bull Joulukalenteri",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["red bull", "joulukalenteri"],
            exclude_keywords=[],
            liters=6.0,
            total_deposit=3.60,
            **common_kwargs,
        )

        browser.close()

    save_discovered_stores(discovered_registry)
    save_json_dict(MISS_CACHE_FILE, miss_cache)

    res_kokonais = (
        res_6pack
        + res_limut
        + res_18pack
        + res_18pack_tulkki
        + res_7up
        + res_mountaindew
        + res_muumilimu
        + res_muumilimu_6pack
        + res_drpepper
        + res_julmust
        + res_voltcola
        + res_hard_seltzer_cherry
        + res_koff_ld_cherry
    )

    output_data = {
        "kokonaisvertailu": {
            "name": "🏆 Kaikki (Paras litrahinta)",
            "buyQuantity": 1,
            "items": res_kokonais,
        },
        "6-pack": {"name": "6-packit", "buyQuantity": 4, "items": res_6pack},
        "24-pack-limut": {"name": "24-packit (Limut)", "buyQuantity": 2, "items": res_limut},
        "novelle": {"name": "24-packit (Novelle)", "buyQuantity": 2, "items": res_novelle},
        "18-pack": {"name": "18-packit", "buyQuantity": 2, "items": res_18pack},
        "18-pack-tulkki": {"name": "18-packit (Tölkki)", "buyQuantity": 2, "items": res_18pack_tulkki},
        "7up": {"name": "7up 6-packit", "buyQuantity": 4, "items": res_7up},
        "mountaindew": {"name": "Mountain Dew 6-packit", "buyQuantity": 4, "items": res_mountaindew},
        "muumilimu": {"name": "Muumilimu (0.5L)", "buyQuantity": 4, "items": res_muumilimu},
        "muumilimu-6pack": {"name": "Muumilimu 6-pack (Tölkki)", "buyQuantity": 4, "items": res_muumilimu_6pack},
        "dr-pepper": {"name": "Dr. Pepper", "buyQuantity": 4, "items": res_drpepper},
        "julmust": {"name": "Nocco Julmust", "buyQuantity": 4, "items": res_julmust},
        "volt-cola": {"name": "Volt Cola (0.5L)", "buyQuantity": 4, "items": res_voltcola},
        "olvi-hard-seltzer-cherry-pop": {"name": "Olvi Hard Seltzer Cherry Pop", "buyQuantity": 1, "items": res_hard_seltzer_cherry},
        "koff-ld-vibe-cherry": {"name": "Koff Long Drink Vibe Cherry", "buyQuantity": 1, "items": res_koff_ld_cherry},
        "pirkka-lohifile": {"name": "Pirkka Lohifilee (n. 850 g)", "buyQuantity": 1, "items": res_pirkka_lohifile},
        "nocco-joulukalenteri-2026": {"name": "NOCCO Joulukalenteri 2026", "buyQuantity": 1, "items": res_nocco_joulukalenteri_2026},
        "redbull-joulukalenteri": {"name": "Red Bull Joulukalenteri", "buyQuantity": 1, "items": res_redbull_joulukalenteri},
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=4)

    print("\n✅ Kaikki tiedot tallennettu onnistuneesti tiedostoon data.json!")
    git_push_updates()

