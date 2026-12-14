import json
import os
import re
import subprocess
import sys
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

# Tarkistetaan automaattisesti, ajetaanko skriptiä GitHub Actionsissa (CI) vai omalla koneella
is_ci = os.getenv("CI") is not None

HOME_STORE_URL = "https://www.k-ruoka.fi/kauppa/k-supermarket-hyrra"

# Oletuskauppamäärät (0 = ohita kategoria kokonaan)
DEFAULT_STORE_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 50
DRINK_STORE_COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 50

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

JUNK_STORE_WORDS = [
    "yhteystiedot",
    "aukioloajat",
    "työhakemus",
    "kaupan tiedot",
    "ruokalistat",
    "ruokalista",
    "lounas",
    "tilaus",
    "lomake",
    "kinkku",
    "kakku",
    "sushi",
    "kalat",
    "kalaherkut",
    "herkut",
    "herkkukorit",
    "kalkkuna",
    "maksapasteija",
    "rosolli",
    "sienisalaatti",
    "tarjouslehti",
    "wolt",
    "verkkokauppa",
]


def normalize_store_key(name: str) -> str:
    return (
        (name or "")
        .lower()
        .replace("\u2011", "-")
        .replace("\u2013", "-")
        .replace("\u00a0", " ")
        .strip()
    )


def is_valid_store_name(name: str) -> bool:
    if not name or len(name) < 3 or len(name) > 80:
        return False
    low = normalize_store_key(name)
    if any(w in low for w in JUNK_STORE_WORDS):
        return False
    return any(chain in low for chain in ["k-market", "k-supermarket", "k-citymarket", "k-ruoka"])


def slug_to_store_name(slug: str) -> str:
    if not slug:
        return ""
    s = normalize_store_key(slug)
    s = re.sub(r"^k-citymarket-", "K-Citymarket ", s)
    s = re.sub(r"^k-supermarket-", "K-Supermarket ", s)
    s = re.sub(r"^k-market-", "K-Market ", s)
    s = re.sub(r"^k-", "K-", s)
    parts = [p.capitalize() if p not in ["ja", "oy", "ab"] else p for p in s.split("-")]
    return " ".join(parts).strip()


def build_product_page_url(base_url: str, store_slug: str = "") -> str:
    """Muodostaa /kauppa/tuote/<slug>-URL:n jos tuote-slug löytyy, muuten päivittää kauppa-parametrin."""
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query)
    tuote_slug = qs.get("tuote", [None])[0]
    if tuote_slug:
        prod_url = f"https://www.k-ruoka.fi/kauppa/tuote/{tuote_slug}"
        if store_slug:
            return f"{prod_url}?{urlencode({'kauppa': store_slug})}"
        return prod_url

    if store_slug:
        qs["kauppa"] = [store_slug]
        return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
    return base_url


def get_distance(store_name: str, city_hint: str = "") -> float:
    combined = f"{normalize_store_key(store_name)} {normalize_store_key(city_hint)}"
    for key, dist in TUUSULA_DISTANCES.items():
        if key.lower() in combined:
            return float(dist)

    if any(x in combined for x in ["tuusula", "hyrylä"]):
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


def accept_cookies_if_present(page):
    try:
        onetrust_btn = page.locator(
            '#onetrust-accept-btn-handler, button:has-text("Hyväksy kaikki")'
        )
        if onetrust_btn.count() > 0 and onetrust_btn.first.is_visible():
            onetrust_btn.first.click(force=True, timeout=2500)
            page.wait_for_timeout(300)
    except Exception:
        pass


def init_home_store(page):
    print(f"🏠 Avataan aloitussivu: {HOME_STORE_URL}")
    try:
        page.goto(HOME_STORE_URL, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1500)
        accept_cookies_if_present(page)

        select_btn = page.locator(
            'button:has-text("Valitse kaupaksi"), button:has-text("Valitse tämä kauppa")'
        )
        if select_btn.count() > 0 and select_btn.first.is_visible():
            select_btn.first.click(force=True, timeout=3000)
            page.wait_for_timeout(800)
    except Exception as e:
        print(f"⚠️ Aloitussivun latauksessa huomio: {e}")


def is_access_denied(page) -> bool:
    try:
        body_text = page.inner_text("body")
        denied_phrases = [
            "pyyntö evätty",
            "pyyntö estetty",
            "access denied",
            "request blocked",
            "forbidden",
            "reference #",
        ]
        b_lower = body_text.lower()
        return any(phrase in b_lower for phrase in denied_phrases) and len(body_text) < 3000
    except Exception:
        return False


def open_other_stores_section(page):
    """Avaa 'Saatavuus muissa kaupoissa' -osion ja vierittää sen näkyviin."""
    try:
        avail_btn = page.locator(
            'button:has-text("Saatavuus muissa kaupoissa"), a:has-text("Saatavuus muissa kaupoissa")'
        )
        if avail_btn.count() > 0:
            btn = avail_btn.first
            btn.scroll_into_view_if_needed(timeout=2000)
            page.wait_for_timeout(250)
            expanded = btn.get_attribute("aria-expanded")
            if expanded != "true":
                btn.click(force=True, timeout=2500)
                page.wait_for_timeout(700)

        for _ in range(4):
            more_btn = page.locator(
                'button:has-text("Näytä lisää"), button:has-text("Lataa lisää")'
            )
            if more_btn.count() > 0 and more_btn.first.is_visible():
                try:
                    more_btn.first.click(force=True, timeout=700)
                    page.wait_for_timeout(300)
                except Exception:
                    pass
            page.evaluate("""
                () => {
                    const dlg = document.querySelector('[role="dialog"]');
                    if (dlg) dlg.scrollTop += 1500;
                    window.scrollBy(0, 1200);
                }
            """)
            page.wait_for_timeout(200)
    except Exception:
        pass


def get_other_store_rows(page, base_url: str):
    """Tarkistaa 'Saatavuus muissa kaupoissa' -osion nykyisellä sivulla ja palauttaa uudet kaupat."""
    open_other_stores_section(page)

    raw_stores = page.evaluate("""
        () => {
            const results = [];
            const tableRows = document.querySelectorAll('[data-testid="product-on-other-stores-table-row"]');
            tableRows.forEach(row => {
                const link = row.querySelector('a[href]');
                const name = link && link.innerText
                    ? link.innerText.trim().replace(/\\s+/g, ' ')
                    : (row.innerText ? row.innerText.trim().split('\\n')[0].trim() : '');
                const href = link ? (link.getAttribute('href') || '') : '';
                const lines = (row.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                const city = lines.length > 1 ? lines[lines.length - 1] : '';
                if (name) {
                    const fullUrl = href
                        ? (href.startsWith('http') ? href : 'https://www.k-ruoka.fi' + href)
                        : '';
                    results.push({ name, url: fullUrl, city });
                }
            });
            return results;
        }
    """)

    parsed_stores = []
    seen_in_call = set()

    for item in raw_stores:
        raw_name = item.get("name", "").strip()
        raw_url = item.get("url", "").strip()
        city = item.get("city", "").strip()

        slug = ""
        if raw_url:
            parsed_u = urlparse(raw_url)
            qs = parse_qs(parsed_u.query)
            slug = qs.get("kauppa", [None])[0] or ""
            if not slug:
                m = re.search(r"/kauppa/(k-[^/?#]+)", parsed_u.path)
                if m and not parsed_u.path.startswith("/kauppa/tuote/"):
                    slug = m.group(1)

        clean_name = raw_name if is_valid_store_name(raw_name) else slug_to_store_name(slug)
        if not is_valid_store_name(clean_name):
            continue

        key = normalize_store_key(slug or clean_name)
        if key in seen_in_call:
            continue
        seen_in_call.add(key)

        if slug:
            target_url = build_product_page_url(base_url, store_slug=slug)
        elif raw_url:
            target_url = raw_url
        else:
            continue

        parsed_stores.append({
            "name": clean_name,
            "url": target_url,
            "city": city,
            "slug": slug,
            "key": key,
        })

    return parsed_stores


def extract_product_data(page, fallback_store_name: str = ""):
    try:
        page.wait_for_function(
            """() => {
                const details = document.querySelector('[data-testid="product-details"]')
                    || document.querySelector('[data-testid="product-details-sidebar"]')
                    || document;
                const price = details.querySelector('[data-testid="product-price"]');
                const priceGrid = details.querySelector('[data-testid="product-main-price-grid"]');
                return Boolean(
                    (price && price.textContent.trim())
                    || (priceGrid && priceGrid.textContent.trim())
                );
            }""",
            timeout=1800,
        )
    except PlaywrightTimeoutError:
        print(f"Hinnan latausta ei havaittu: {page.url}")

    data = page.evaluate("""
        () => {
            const dialog = document.querySelector('[role="dialog"]');
            const scope = dialog || document;
            const productScope = document.querySelector('[data-testid="product-details"]')
                || document.querySelector('[data-testid="product-details-sidebar"]')
                || scope;

            const storeNameEl = document.querySelector('[data-testid="store-selector-store-name"]');
            const chainTitleEl = document.querySelector('button[aria-label*="Vaihda kauppaa"] svg title')
                || document.querySelector('a[href*="/kauppa/k-"] svg title');
            let storeName = '';
            if (storeNameEl) {
                const chain = chainTitleEl ? chainTitleEl.textContent.trim() : '';
                const sName = storeNameEl.innerText.trim();
                storeName = chain && !sName.toLowerCase().startsWith(chain.toLowerCase())
                    ? `${chain} ${sName}`
                    : sName;
            }

            const nameEl = productScope.querySelector('[data-testid="product-name"]')
                || productScope.querySelector('h1')
                || document.querySelector('[data-testid="product-name"]')
                || document.querySelector('h1');
            const productName = nameEl ? nameEl.innerText.trim().replace(/\\s+/g, ' ') : '';

            const productPrice = productScope.querySelector('[data-testid="product-price"]');
            let priceText = productPrice ? productPrice.innerText.trim().replace(/\\s+/g, ' ') : '';

            const priceContainer = productScope.querySelector('[class*="ProductPrice__Container"]')
                || document.querySelector('[class*="ProductPrice__Container"]');
            if (!priceText && priceContainer) {
                const intPart = priceContainer.querySelector('[class*="IntegerPart"]');
                const decPart = priceContainer.querySelector('[class*="DecimalPart"]');
                const srPrice = priceContainer.querySelector('[data-testid="product-price"]');
                if (intPart && decPart) {
                    priceText = `${intPart.innerText.trim()},${decPart.innerText.trim()} €`;
                } else if (srPrice) {
                    priceText = srPrice.innerText.trim().replace(/\\s+/g, ' ');
                } else {
                    priceText = priceContainer.innerText.trim().replace(/\\s+/g, ' ');
                }
            } else if (!priceText) {
                const fallbackPrice = productScope.querySelector('[data-testid="product-price"]')
                    || document.querySelector('[data-testid="product-price"]');
                if (fallbackPrice) {
                    priceText = fallbackPrice.innerText.trim().replace(/\\s+/g, ' ');
                }
            }

            return { storeName, productName, priceText };
        }
    """)

    qs = parse_qs(urlparse(page.url).query)
    url_slug = qs.get("kauppa", [None])[0] or ""
    url_store = slug_to_store_name(url_slug)

    detected_store = data.get("storeName") or ""
    if is_valid_store_name(url_store):
        final_store = url_store
    elif is_valid_store_name(detected_store):
        final_store = detected_store
    else:
        final_store = fallback_store_name

    return {
        "storeName": final_store,
        "productName": data.get("productName") or "",
        "priceText": data.get("priceText") or "",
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
    qty_match = re.search(r"(?:^|\s|/)(\d{1,2})\s*kpl\b", price_text, re.IGNORECASE)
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
    fallback_items: list = None,
):
    if target_store_count <= 0:
        print(f"\n⏭️ OHITETAAN KATEGORIA: {group_label.upper()} (target_store_count={target_store_count})")
        return fallback_items if fallback_items else []

    print(f"\n🥤 HAETAAN KATEGORIA: {group_label.upper()} (kauppoja: {target_store_count})")

    if required_keywords is None:
        required_keywords = []
    if exclude_keywords is None:
        exclude_keywords = []

    results = []
    checked_keys = set()
    queued_keys = set()
    stores_to_visit = []

    def enqueue_stores(new_list):
        added = 0
        for s in new_list:
            k = s.get("key") or normalize_store_key(s.get("slug") or s.get("name", ""))
            if not k or k in checked_keys or k in queued_keys:
                continue
            queued_keys.add(k)
            s["key"] = k
            stores_to_visit.append(s)
            added += 1
        return added

    try:
        primary_url = build_product_page_url(search_url)
        page.goto(primary_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1300)
        accept_cookies_if_present(page)

        if is_access_denied(page):
            print("\n⚠️ Havaittiin eston/pyynnön eväyksen sivu, palataan aloitussivulle ja yritetään uudelleen...", end=" ")
            init_home_store(page)
            page.goto(primary_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1300)
            accept_cookies_if_present(page)

        initial_info = extract_product_data(page)
        # Jos suora /kauppa/tuote/-sivu ei löytänyt tuotetta, kokeillaan alkuperäistä hakusivua ja tuotekortin klikkausta
        if not initial_info.get("productName") and primary_url != search_url:
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1300)
            accept_cookies_if_present(page)
            card = page.locator(
                'article a[href*="/kauppa/tuote/"], [class*="ProductCard"] a, a[href*="tuote="]'
            )
            if card.count() > 0 and card.first.is_visible():
                card.first.click(force=True, timeout=3000)
                page.wait_for_timeout(800)
            initial_info = extract_product_data(page)

        active_base_url = page.url if "/kauppa/tuote/" in page.url else search_url

        if initial_info.get("productName"):
            p_low = initial_info["productName"].lower()
            unit_val = parse_price_and_qty(initial_info.get("priceText", ""))
            s_name = initial_info.get("storeName") or ""
            s_key = normalize_store_key(s_name)
            if (
                is_valid_store_name(s_name)
                and unit_val is not None
                and (not required_keywords or all(req in p_low for req in required_keywords))
                and not any(ex in p_low for ex in exclude_keywords)
            ):
                s_dist = get_distance(s_name)
                checked_keys.add(s_key)
                results.append({
                    "store": s_name,
                    "distance": s_dist,
                    "product": initial_info["productName"],
                    "basePrice": unit_val,
                    "liters": liters,
                    "deposit": total_deposit,
                })
                print(f"[0/{target_store_count}] {s_name} ({s_dist:.0f} km): {unit_val:.2f} €")

        initial_stores = get_other_store_rows(page, active_base_url)
        enqueue_stores(initial_stores)
        print(f"Löytyi {len(stores_to_visit)} kauppaa kiertoon.")

        idx = 0
        checked_count = len(results)

        while idx < len(stores_to_visit) and checked_count < target_store_count:
            current_store = stores_to_visit[idx]
            idx += 1

            store_name = current_store["name"]
            store_url = current_store["url"]
            city_hint = current_store.get("city", "")
            s_key = current_store.get("key") or normalize_store_key(
                current_store.get("slug") or store_name
            )

            if not is_valid_store_name(store_name) or s_key in checked_keys:
                continue

            checked_keys.add(s_key)
            dist = get_distance(store_name, city_hint)
            print(
                f"[{checked_count+1}/{target_store_count}] {store_name}"
                f" ({dist:.0f} km)",
                end=" -> ",
                flush=True,
            )

            try:
                page.goto(store_url, wait_until="domcontentloaded", timeout=20000)
                page.wait_for_timeout(650)
                accept_cookies_if_present(page)

                if is_access_denied(page):
                    print("esto/pyyntö evätty.")
                    continue

                info = extract_product_data(page, fallback_store_name=store_name)
                actual_store = info.get("storeName") or store_name
                actual_key = normalize_store_key(actual_store)
                if actual_key:
                    checked_keys.add(actual_key)

                prod_name = info.get("productName") or ""
                price_txt = info.get("priceText") or ""

                unit_val = parse_price_and_qty(price_txt)
                p_low = prod_name.lower()

                valid_product = (
                    bool(prod_name)
                    and (not required_keywords or all(req in p_low for req in required_keywords))
                    and not any(ex in p_low for ex in exclude_keywords)
                )

                if valid_product and unit_val is not None and is_valid_store_name(actual_store):
                    checked_count += 1
                    print(f"{unit_val:.2f} €", end="")
                else:
                    print("ei hintaa / ei osumaa.", end="")

                # Tarkistetaan aina tämän kaupan "Saatavuus muissa kaupoissa" -lista ja lisätään uudet kaupat jonoon
                if checked_count < target_store_count:
                    more_stores = get_other_store_rows(page, active_base_url)
                    added = enqueue_stores(more_stores)
                    print(f" (+{added} uutta kauppaa, jonossa {len(stores_to_visit) - idx})")
                else:
                    print()

            except Exception as e:
                print(f"Virhe: {e}")

    except Exception as e:
        print(f"\n⚠️ Kategoria {group_label} epäonnistui: {e}")

    if not results and fallback_items:
        print(f"↩️ Ei uusia tuloksia kategoriassa {group_label}, säilytetään aiemmat {len(fallback_items)} riviä.")
        return fallback_items

    return results


def git_push_updates():
    print("\n🔄 Päivitetään data.json GitHub-repositorioosi...")
    try:
        subprocess.run(["git", "add", "data.json"], check=True)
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
    existing_data = {}
    if os.path.exists("data.json"):
        try:
            with open("data.json", "r", encoding="utf-8") as f:
                existing_data = json.load(f)
        except Exception:
            existing_data = {}

    def get_fallback(key: str):
        cat_obj = existing_data.get(key)
        if isinstance(cat_obj, dict) and isinstance(cat_obj.get("items"), list):
            return cat_obj["items"]
        return []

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

        init_home_store(page)

        res_limut = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=24%20pack&tuote=coca-cola-zero-033l-kmp-24-pack-6415600550413"
            ),
            group_label="24-packit (Limut)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["24"],
            exclude_keywords=["novelle", "kivennäisvesi", "vichy"],
            liters=7.92,
            total_deposit=2.40,
            fallback_items=get_fallback("24-pack-limut"),
        )

        res_novelle = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=novelle&tuote=novelle-kivennaisve-033l-kmp-24-pack-6413601003846"
            ),
            group_label="24-packit (Novelle)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["novelle"],
            exclude_keywords=[],
            liters=7.92,
            total_deposit=2.40,
            fallback_items=get_fallback("novelle"),
        )

        res_18pack = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat/cola-juomat?tuote=pepsi-max-033l-kmp-18-pack-6413605291584"
            ),
            group_label="18-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["18"],
            exclude_keywords=["novelle", "kivennäisvesi"],
            liters=5.94,
            total_deposit=1.80,
            fallback_items=get_fallback("18-pack"),
        )

        res_18pack_tulkki = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=24%20pack%20pepsi&tuote=pepsi-max-033l-tlk-18-pack-6413605203440"
            ),
            group_label="18-packit (Tölkki)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["18"],
            exclude_keywords=["novelle", "kivennäisvesi"],
            liters=5.94,
            total_deposit=2.70,
            fallback_items=get_fallback("18-pack-tulkki"),
        )

        res_6pack = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=Pepsi%20max&tuote=pepsi-max-033l-tlk-6-pack-6413605015555"
            ),
            group_label="6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["6"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            fallback_items=get_fallback("6-pack"),
        )

        res_7up = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=7up-zero-sugar-033l-tlk-6-pack-6413605254411"
            ),
            group_label="7up 6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["7up"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            fallback_items=get_fallback("7up"),
        )

        res_mountaindew = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=mountain-dew-no-sugar-033l-tlk-6-pack-6413605191600"
            ),
            group_label="Mountain Dew 6-packit",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["mountain", "dew"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            fallback_items=get_fallback("mountaindew"),
        )

        res_muumilimu = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=Muumi&tuote=muumi-metsamansikka-sokeriton-05l-kmp-6415600566667"
            ),
            group_label="Muumilimu (0.5L)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["0,5l"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.5,
            total_deposit=0.20,
            fallback_items=get_fallback("muumilimu"),
        )

        res_muumilimu_6pack = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=muumi-metsamansikka-033l-tlk-6-pack-6415600591737"
            ),
            group_label="Muumilimu 6-pack (Tölkki)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["muumi"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            fallback_items=get_fallback("muumilimu-6pack"),
        )

        res_drpepper = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/juomat/virvoitusjuomat?tuote=dr-pepper-original-033l-tlk-6-pack-6415600596589"
            ),
            group_label="Dr. Pepper",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["dr", "pepper"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=1.98,
            total_deposit=0.90,
            fallback_items=get_fallback("dr-pepper"),
        )

        res_julmust = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=julmust&tuote=nocco-julmust-033l-tlk-7340131605853"
            ),
            group_label="Nocco Julmust",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["julmust"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.33,
            total_deposit=0.15,
            fallback_items=get_fallback("julmust"),
        )

        res_voltcola = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=volt%20cola&tuote=volt-cola-energy-05l-tlk-4027752000795"
            ),
            group_label="Volt Cola",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["volt", "cola"],
            exclude_keywords=["dippi", "taffel", "mauste", "kastike", "chip"],
            liters=0.5,
            total_deposit=0.15,
            fallback_items=get_fallback("volt-cola"),
        )

        res_hard_seltzer_cherry = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=Seltzer&tuote=olvi-hard-seltzer-che-pop-45-033l-tlk-6419800082392"
            ),
            group_label="Olvi Hard Seltzer Cherry Pop",
            target_store_count=DRINK_STORE_COUNT,
            required_keywords=["cherry", "pop"],
            exclude_keywords=[],
            liters=0.33,
            total_deposit=0.15,
            fallback_items=get_fallback("olvi-hard-seltzer-cherry-pop"),
        )

        res_koff_ld_cherry = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=Long%20drink%20Cherry&tuote=koff-ld-vibe-55-033l-tlk-6415600595254"
            ),
            group_label="Koff Long Drink Vibe Cherry",
            target_store_count=DRINK_STORE_COUNT,
            required_keywords=["koff", "vibe"],
            exclude_keywords=[],
            liters=0.33,
            total_deposit=0.15,
            fallback_items=get_fallback("koff-ld-vibe-cherry"),
        )

        res_pirkka_lohifile = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/kauppa/tuotehaku/kala-ja-merenelavat/tuorekala/lohi?tuote=pirkka-lohifile-c-n850g-ruodoton-asc-vak-2371635400007"
            ),
            group_label="Pirkka Lohifilee (n. 850 g)",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["pirkka", "lohifile"],
            exclude_keywords=[],
            liters=0.85,
            total_deposit=0.0,
            fallback_items=get_fallback("pirkka-lohifile"),
        )

        res_nocco_joulukalenteri_2026 = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=Nocco&tuote=nocco-joulukalenteri-2026-033l-23-tlk-7340131606195"
            ),
            group_label="NOCCO Joulukalenteri 2026",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["nocco", "joulukalenteri"],
            exclude_keywords=[],
            liters=7.59,
            total_deposit=3.45,
            fallback_items=get_fallback("nocco-joulukalenteri-2026"),
        )

        res_redbull_joulukalenteri = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=Joulukalenteri&tuote=red-bull-joulukalenteri-26-025l-24-tlk-9002490299842"
            ),
            group_label="Red Bull Joulukalenteri",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["red bull", "joulukalenteri"],
            exclude_keywords=[],
            liters=6.0,
            total_deposit=3.60,
            fallback_items=get_fallback("redbull-joulukalenteri"),
        )

        res_pringles_joulukalenteri = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=Joulukalenteri%20pringles&tuote=pringles-joulukalenteri-990g-5053990195275"
            ),
            group_label="Pringles Joulukalenteri",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["pringles", "joulukalenteri"],
            exclude_keywords=[],
            liters=0.99,
            total_deposit=0.0,
            fallback_items=get_fallback("pringles-joulukalenteri"),
        )

        res_twinings_teejoulukalenteri = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=teejoulukalenteri&tuote=twinings-teejoulukalenteri-24pss-lajitel-0070177235734"
            ),
            group_label="Twinings Teejoulukalenteri",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["twinings", "teejoulukalenteri"],
            exclude_keywords=[],
            liters=4.8,
            total_deposit=0.0,
            fallback_items=get_fallback("twinings-teejoulukalenteri"),
        )

        res_ets_teejoulukalenteri = check_product_group(
            page=page,
            search_url=(
                "https://www.k-ruoka.fi/haku?q=teejoulukalenteri&tuote=ets-teejoulukalenteri-pyr-50g-pun-luomu-0680275064589"
            ),
            group_label="ETS Teejoulukalenteri",
            target_store_count=DEFAULT_STORE_COUNT,
            required_keywords=["teejoulukalenteri"],
            exclude_keywords=["twinings"],
            liters=4.8,
            total_deposit=0.0,
            fallback_items=get_fallback("ets-teejoulukalenteri"),
        )

        browser.close()

    res_kokonais = (
        res_limut
        + res_18pack
        + res_18pack_tulkki
        + res_6pack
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
        "24-pack-limut": {
            "name": "24-packit (Limut)",
            "buyQuantity": 2,
            "items": res_limut,
        },
        "novelle": {
            "name": "24-packit (Novelle)",
            "buyQuantity": 2,
            "items": res_novelle,
        },
        "18-pack": {"name": "18-packit", "buyQuantity": 2, "items": res_18pack},
        "18-pack-tulkki": {
            "name": "18-packit (Tölkki)",
            "buyQuantity": 2,
            "items": res_18pack_tulkki,
        },
        "6-pack": {"name": "6-packit", "buyQuantity": 4, "items": res_6pack},
        "7up": {"name": "7up 6-packit", "buyQuantity": 4, "items": res_7up},
        "mountaindew": {"name": "Mountain Dew 6-packit", "buyQuantity": 4, "items": res_mountaindew},
        "muumilimu": {
            "name": "Muumilimu (0.5L)",
            "buyQuantity": 4,
            "items": res_muumilimu,
        },
        "muumilimu-6pack": {
            "name": "Muumilimu 6-pack (Tölkki)",
            "buyQuantity": 4,
            "items": res_muumilimu_6pack,
        },
        "dr-pepper": {"name": "Dr. Pepper", "buyQuantity": 4, "items": res_drpepper},
        "julmust": {"name": "Nocco Julmust", "buyQuantity": 4, "items": res_julmust},
        "volt-cola": {"name": "Volt Cola (0.5L)", "buyQuantity": 4, "items": res_voltcola},
        "olvi-hard-seltzer-cherry-pop": {
            "name": "Olvi Hard Seltzer Cherry Pop",
            "buyQuantity": 1,
            "items": res_hard_seltzer_cherry,
        },
        "koff-ld-vibe-cherry": {
            "name": "Koff Long Drink Vibe Cherry",
            "buyQuantity": 1,
            "items": res_koff_ld_cherry,
        },
        "pirkka-lohifile": {
            "name": "Pirkka Lohifilee (n. 850 g)",
            "buyQuantity": 1,
            "items": res_pirkka_lohifile,
        },
        "nocco-joulukalenteri-2026": {
            "name": "NOCCO Joulukalenteri 2026",
            "buyQuantity": 1,
            "items": res_nocco_joulukalenteri_2026,
        },
        "redbull-joulukalenteri": {
            "name": "Red Bull Joulukalenteri",
            "buyQuantity": 1,
            "items": res_redbull_joulukalenteri,
        },
        "pringles-joulukalenteri": {
            "name": "Pringles Joulukalenteri",
            "buyQuantity": 1,
            "items": res_pringles_joulukalenteri,
        },
        "twinings-teejoulukalenteri": {
            "name": "Twinings Teejoulukalenteri",
            "buyQuantity": 1,
            "items": res_twinings_teejoulukalenteri,
        },
        "ets-teejoulukalenteri": {
            "name": "ETS Teejoulukalenteri",
            "buyQuantity": 1,
            "items": res_ets_teejoulukalenteri,
        },
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=4)

    print("\n✅ Kaikki tiedot tallennettu onnistuneesti tiedostoon data.json!")
    git_push_updates()
