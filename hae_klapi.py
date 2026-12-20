import json
import os
import re
import sys
import unicodedata
from urllib.parse import parse_qs, urlparse
from playwright.sync_api import sync_playwright

# Estetään juomienselaus.py:n sys.argv-parsintaa kaatumasta --push / --discover -lippuihin
_orig_argv = list(sys.argv)
sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a.isdigit()]
import juomienselaus as js
sys.argv = _orig_argv

KLAPI_PRODUCT_URL = (
    "https://www.k-ruoka.fi/kauppa/tuote/koivu-klapilaatikko-24l-4745010629013"
)
KLAPI_KEY = "koivu-klapilaatikko-24l"
KLAPI_NAME = "Koivu klapilaatikko 24L"
DATA_FILE = "data.json"
KLAPI_CACHE_FILE = "klapi_stores.json"

PROBE_STORE_SLUGS = [
    "k-citymarket-vantaa-jumbo",
    "k-citymarket-jarvenpaa",
    "k-citymarket-kerava",
    "k-supermarket-hyrra",
]

# Arvioidut yhdensuuntaiset ajomatkat (km) lähtöpisteestä: Sysimiilunkuja 6, Tuusula
SYSIMIILUNKUJA_DISTANCES = {
    # Lähipiiri & Uusimaa
    "hyrra": 2.0,
    "hyryla": 2.0,
    "kerava": 9.0,
    "ilola": 12.0,
    "korso": 14.0,
    "rekola": 14.0,
    "hakunila": 15.0,
    "jarvenpaa": 16.0,
    "kivisto": 16.0,
    "karppala": 18.0,
    "lahde": 21.0,
    "tapuli": 22.0,
    "mellunmaki": 25.0,
    "toolontori": 28.0,
    "katajanokka": 30.0,
    "pietari": 30.0,
    "grani": 31.0,
    "laaksolahti": 31.0,
    "iso omena": 37.0,
    "nummela": 46.0,
    "lohja": 52.0,
    "ekenas": 88.0,
    "tammisaari": 88.0,
    # Muut lokin kaupat (arvioidut maantiematkat)
    "mikkola": 92.0,
    "heinola": 118.0,
    "karhula": 125.0,
    "itavayla": 128.0,
    "aitolahti": 165.0,
    "fori": 165.0,
    "piikkio": 165.0,
    "ravattula": 168.0,
    "skanssi": 172.0,
    "lansikeskus": 172.0,
    "kupittaa": 172.0,
    "kuusisto": 176.0,
    "eurajoen portti": 215.0,
    "tikkari": 245.0,
    "keljo": 255.0,
    "laukaa": 270.0,
    # Tuntemattomat / harvemmin ajeltavat lokin kohteet (tarkista tarvittaessa)
    "marski": 120.0,
    "kuninkaanherkku": 120.0,
    "kankaro": 120.0,
    "karpalo": 120.0,
    "sara": 120.0,
    "niiva": 120.0,
    "taika": 120.0,
    "deli": 120.0,
    "arena": 120.0,
    "kompis": 120.0,
    "puumala": 120.0,
    "perala": 120.0,
}


def _norm_ascii(text: str) -> str:
    s = (text or "").lower().replace("\u2011", "-").replace("\u2013", "-")
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def get_klapi_distance(store_name: str, city_hint: str = "") -> float:
    combined = _norm_ascii(f"{store_name} {city_hint}")
    for key, dist in SYSIMIILUNKUJA_DISTANCES.items():
        if key in combined:
            return float(dist)
    return js.get_distance(store_name, city_hint)


def load_klapi_cache(filepath: str = KLAPI_CACHE_FILE) -> list:
    if not os.path.exists(filepath):
        return []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [str(s) for s in data if s]
    except Exception as e:
        print(f"⚠️ Virhe luettaessa {filepath}: {e}")
    return []


def save_klapi_cache(slugs: list, filepath: str = KLAPI_CACHE_FILE):
    seen = set()
    ordered = []
    for s in slugs:
        if s and s not in seen:
            seen.add(s)
            ordered.append(s)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(ordered, f, ensure_ascii=False, indent=2)
        print(f"💾 Tallennettu {len(ordered)} klapikauppaa tiedostoon {filepath}.")
    except Exception as e:
        print(f"⚠️ Virhe tallennettaessa {filepath}: {e}")


def parse_price_info(text: str):
    """
    Palauttaa (hinta_eur, pack_qty), jossa pack_qty on 1 yksittäiselle tuotteelle.
    Tukee monipakkauksia (esim. 2 kpl, 3 kpl, pkt, laatikkoa) välillä 2-24.
    """
    if not text:
        return None, 1
    norm = text.replace("\u2011", "-").replace("\u2013", "-").replace("\u00a0", " ")

    promo = re.search(r"Etuhinta\s+(\d+[\.,]\d+)\s*€", norm, re.IGNORECASE)
    raw = promo.group(1) if promo else None
    if not raw:
        m = re.search(r"(\d+[\.,]\d+|\d+)\s*€(?!\s*/\s*kg)", norm)
        if not m:
            m = re.search(r"(\d+[\.,]\d+|\d+)\s*€", norm)
        if not m:
            return None, 1
        raw = m.group(1)

    val = float(raw.replace(",", "."))
    qty_match = re.search(
        r"(?:/\s*(\d{1,2})\s*(?:kpl|pkt|laatikkoa)|\b(\d{1,2})\s*(?:kpl|pkt|laatikkoa)\b)",
        norm,
        re.IGNORECASE,
    )
    pack_qty = 1
    if qty_match:
        parsed_qty = int(qty_match.group(1) or qty_match.group(2))
        if 2 <= parsed_qty <= 24:
            pack_qty = parsed_qty

    return val, pack_qty


def extract_page_stores_and_prices(page, fallback_slug: str = ""):
    data = page.evaluate("""
        () => {
            const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
            const bodyTxt = norm(document.body?.innerText || '');
            const unavailable = bodyTxt.includes('Tuote ei ole saatavilla valitsemassasi kaupassa')
                || bodyTxt.includes('puuttuu kaupan valikoimasta');

            let ownPrice = '';
            const pc = document.querySelector('[class*="ProductPrice__Container"]');
            if (pc) {
                const ip = pc.querySelector('[class*="IntegerPart"]');
                const dp = pc.querySelector('[class*="DecimalPart"]');
                const extra = pc.querySelector('[class*="ProductPrice__Extra"]');
                if (ip && dp) {
                    const ex = extra ? norm(extra.innerText) : '';
                    ownPrice = `${ip.innerText.trim()},${dp.innerText.trim()} € ${ex}`.trim();
                } else {
                    ownPrice = norm(pc.innerText);
                }
            }
            if (!ownPrice) {
                const fp = document.querySelector('[data-testid="product-price"]');
                if (fp) ownPrice = norm(fp.innerText);
            }

            const links = Array.from(document.querySelectorAll('a[href*="/kauppa/tuote/"][href*="?kauppa="]'));
            const seen = new Set();
            const availRows = [];
            for (const a of links) {
                const href = a.getAttribute('href') || '';
                if (seen.has(href)) continue;
                seen.add(href);
                const container = a.closest('li, tr, [role="listitem"], article') || a.parentElement;
                availRows.push({
                    href,
                    linkText: norm(a.innerText),
                    rowText: norm(container ? container.innerText : a.innerText)
                });
            }

            return { unavailable, ownPrice, availRows };
        }
    """)

    found = []
    qs = parse_qs(urlparse(page.url).query)
    cur_slug = qs.get("kauppa", [None])[0] or fallback_slug

    if cur_slug and not data.get("unavailable"):
        own_val, pack_qty = parse_price_info(data.get("ownPrice", ""))
        if own_val is not None:
            s_name = js.slug_to_store_name(cur_slug)
            found.append({
                "slug": cur_slug,
                "store": s_name,
                "distance": get_klapi_distance(s_name, cur_slug),
                "price": own_val,
                "pack_qty": pack_qty,
            })

    for row in data.get("availRows", []):
        href = row.get("href", "")
        slug = parse_qs(urlparse(href).query).get("kauppa", [""])[0]
        if not slug:
            continue
        row_text = (row.get("rowText") or "").replace("\u2011", "-")
        price, pack_qty = parse_price_info(row_text)
        if price is None:
            continue

        s_name = (row.get("linkText") or js.slug_to_store_name(slug)).replace("\u2011", "-")
        city_match = re.search(
            r"\b(Tuusula|Helsinki|Vantaa|Espoo|Kerava|Järvenpää|Hyvinkää|Nurmijärvi|Sipoo|Porvoo|Riihimäki|Hämeenlinna)\b",
            row_text,
            re.IGNORECASE,
        )
        city_hint = city_match.group(1) if city_match else ""
        found.append({
            "slug": slug,
            "store": s_name,
            "distance": get_klapi_distance(s_name, f"{slug} {city_hint}"),
            "price": price,
            "pack_qty": pack_qty,
        })

    return found


def update_data_json_with_klapi(items: list, filepath: str = DATA_FILE):
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                data = {}
        except Exception as e:
            print(f"⚠️ Virhe luettaessa {filepath}, luodaan uusi rakenne: {e}")
            data = {}
    else:
        data = {}

    data[KLAPI_KEY] = {
        "name": KLAPI_NAME,
        "buyQuantity": 1,
        "items": items,
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    print(
        f"✅ Päivitetty '{KLAPI_KEY}' ({len(items)} kauppaa) tiedostoon {filepath} (muut listat säilytetty)."
    )


def main():
    args = _orig_argv[1:]
    discover_mode = "--discover" in args
    push_after = "--push" in args
    numeric_args = [int(a) for a in args if a.isdigit()]
    limit = numeric_args[0] if numeric_args else 100

    cached_slugs = load_klapi_cache()
    persisted_stores = js.load_discovered_stores()
    discovered_registry = {}

    if cached_slugs and not discover_mode:
        candidate_slugs = list(dict.fromkeys(cached_slugs + PROBE_STORE_SLUGS))
        print(
            f"⚡ Välimuistitila: tarkistetaan {len(candidate_slugs)} tunnettua klapikauppaa (--discover hakee uusia)."
        )
    else:
        candidate_slugs = list(
            dict.fromkeys(
                PROBE_STORE_SLUGS
                + cached_slugs
                + list(persisted_stores.keys())
                + [s for s, _ in js.SEED_STORE_SLUGS]
            )
        )
        print(f"🔎 Etsintätila: käydään läpi enintään {limit} kauppaa.")

    items = []
    collected_keys = set()
    visited_slugs = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=js.is_ci,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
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

        print(f"1) Avataan aloitussivu: {js.HOME_STORE_URL}")
        js.goto_with_retry(page, js.HOME_STORE_URL, attempts=2, wait_after_ms=600)

        for slug in candidate_slugs:
            if not discover_mode and len(items) >= len(cached_slugs) and cached_slugs:
                break
            if len(items) >= limit:
                break
            if slug in visited_slugs:
                continue
            visited_slugs.add(slug)

            if js.canonical_store_id(slug) in collected_keys:
                continue

            target_url = js.build_store_target_url(KLAPI_PRODUCT_URL, slug)
            ok = js.goto_with_retry(page, target_url, attempts=2, wait_after_ms=700)
            if not ok:
                continue

            batch = extract_page_stores_and_prices(page, fallback_slug=slug)
            for entry in batch:
                e_slug = entry["slug"]
                e_store = entry["store"]
                e_key = js.canonical_store_id(e_slug or e_store)
                if not e_key or e_key in collected_keys:
                    continue

                collected_keys.add(e_key)
                discovered_registry[e_slug] = e_store

                pack_qty = int(entry.get("pack_qty") or 1)
                is_multi = pack_qty > 1
                unit_price = (entry["price"] / pack_qty) if is_multi else entry["price"]
                note = f" ({pack_qty} kpl kampanja)" if is_multi else ""

                items.append({
                    "store": e_store,
                    "distance": entry["distance"],
                    "product": f"{KLAPI_NAME}{note}",
                    "basePrice": round(unit_price, 2),
                    "packPrice": entry["price"],
                    "packQty": pack_qty,
                    "liters": 24.0,
                    "deposit": 0.0,
                })
                print(
                    f"  [{len(items)}] {e_store} ({entry['distance']:.0f} km): {unit_price:.2f} €{note}"
                )
                if len(items) >= limit:
                    break

        browser.close()

    found_slugs = [s for s in discovered_registry.keys() if s]
    save_klapi_cache(cached_slugs + found_slugs)

    js.save_discovered_stores(discovered_registry)
    update_data_json_with_klapi(items)

    if push_after:
        js.git_push_updates()


if __name__ == "__main__":
    main()
