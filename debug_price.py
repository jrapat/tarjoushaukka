import json
from playwright.sync_api import sync_playwright

HOME_URL = "https://www.k-ruoka.fi/kauppa/k-supermarket-hyrra"

URLS = [
    (
        "NOCCO Julmust (Hyrrä - /tuote/ suora)",
        "https://www.k-ruoka.fi/tuote/nocco-julmust-033l-tlk-7340131605853?kauppa=k-supermarket-hyrra",
    ),
    (
        "NOCCO Julmust (Hyrrä - tuotehaku)",
        "https://www.k-ruoka.fi/kauppa/tuotehaku?haku=julmust&tuote=nocco-julmust-033l-tlk-7340131605853&kauppa=k-supermarket-hyrra",
    ),
    (
        "Coca-Cola Zero 24-pack (Hyrrä)",
        "https://www.k-ruoka.fi/haku?q=24%20pack&tuote=coca-cola-zero-033l-kmp-24-pack-6415600550413&kauppa=k-supermarket-hyrra",
    ),
]


def accept_cookies(page):
    try:
        btn = page.locator(
            '#onetrust-accept-btn-handler, button:has-text("Hyväksy kaikki")'
        )
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click(force=True, timeout=1200)
            page.wait_for_timeout(300)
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


def goto_safe(page, url: str, attempts: int = 3, wait_ms: int = 800) -> bool:
    for i in range(1, attempts + 1):
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(wait_ms)
        accept_cookies(page)
        if not is_blocked(page):
            return True
        print(f"   ⚠️ Estetty ({i}/{attempts}) -> {url}")
        page.wait_for_timeout(1200)
    return not is_blocked(page)


with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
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

    print("Avataan aloitussivu...")
    goto_safe(page, HOME_URL, attempts=3, wait_ms=1000)

    for label, url in URLS:
        print(f"\n{'='*70}\n{label}\nURL: {url}\n{'='*70}")
        ok = goto_safe(page, url, attempts=3, wait_ms=1000)
        if not ok:
            print("⚠️ Sivu estettiin edelleen.")
            continue

        try:
            page.wait_for_selector(
                '[data-testid="product-name"], [data-testid="product-price"]',
                timeout=8000,
            )
        except Exception:
            print("⚠️ Tuote-elementtejä ei löytynyt!")
            print("Body snippet:", (page.inner_text("body") or "")[:500])
            continue

        info = page.evaluate("""
            () => {
                const scope = document.querySelector('[role="dialog"]') || document;
                const nameEl = scope.querySelector('[data-testid="product-name"]');
                const pc = scope.querySelector('[class*="ProductPrice__Container"]')
                    || document.querySelector('[class*="ProductPrice__Container"]');

                const dumpEl = (el) => {
                    if (!el) return null;
                    return {
                        tag: el.tagName,
                        className: el.className,
                        innerText: (el.innerText || '').trim(),
                        outerHTML: (el.outerHTML || '').slice(0, 800),
                    };
                };

                const parent = pc ? pc.parentElement : null;
                const grandParent = parent ? parent.parentElement : null;

                const nearbyTestIds = grandParent
                    ? Array.from(grandParent.querySelectorAll('[data-testid]')).map(el => ({
                        testid: el.getAttribute('data-testid'),
                        text: (el.innerText || '').trim().replace(/\\s+/g, ' '),
                    }))
                    : [];

                return {
                    productName: nameEl ? nameEl.innerText.trim() : null,
                    productPriceContainer: dumpEl(pc),
                    parentText: parent ? (parent.innerText || '').trim() : null,
                    grandParentText: grandParent ? (grandParent.innerText || '').trim() : null,
                    nearbyTestIds,
                };
            }
        """)

        print(json.dumps(info, ensure_ascii=False, indent=2))

    browser.close()
