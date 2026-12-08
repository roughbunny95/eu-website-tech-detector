from pathlib import Path

from src.detect import Script, parse, pick_extra_pages
from src.main import blocked_reason, build_item, normalize

F = Path(__file__).parent / "fixtures"


def page(name, url, headers=None, cookies=None):
    return parse(url, (F / name).read_text(), headers or {}, cookies or [])


def names(item):
    return {t["name"] for t in item["technologies"]}


def test_woocommerce_italy():
    home = page("woo_it.html", "https://www.bottegarossi.it/", {"Server": "nginx", "CF-RAY": "1"}, ["PHPSESSID"])
    pay = page("woo_it_payments.html", "https://www.bottegarossi.it/spedizioni-e-pagamenti")
    item = build_item("bottegarossi.it", [home, pay], True)
    assert item["ecommercePlatform"] == "WooCommerce" and item["cms"] == "WordPress"
    v = {t["name"]: t["version"] for t in item["technologies"]}
    assert v["WordPress"] == "6.7.1" and v["WooCommerce"] == "9.4.2" and v["jQuery"] == "3.7.1"
    assert {"Satispay", "Scalapay", "Nexi XPay", "PayPal", "Stripe", "Klarna"} <= set(item["paymentProviders"])
    assert "Stripe" not in item["euPaymentProviders"] and "Satispay" in item["euPaymentProviders"]
    stripe = next(t for t in item["technologies"] if t["name"] == "Stripe")
    assert stripe["foundOn"] == ["https://www.bottegarossi.it/spedizioni-e-pagamenti"]
    assert item["cdn"] == ["Cloudflare"] and item["webServer"] == "Nginx"
    p = item["privacy"]
    assert p["consentPlatforms"] == ["iubenda"] and p["googleConsentMode"]
    assert p["trackers"] == ["Google Analytics"] and p["trackerTagsWithoutConsentBlocking"] == []
    assert not p["possibleTrackingBeforeConsent"]
    assert p["googleFontsLoadedFromGoogle"] and p["youtubeEmbedsWithoutPrivacyMode"] == 1
    assert item["legal"]["cookiePolicyUrl"].endswith("/cookie-policy")
    assert item["legal"]["privacyPolicyUrl"].endswith("/456")
    assert item["socialProfiles"] == {"facebook": "https://www.facebook.com/bottegarossi",
                                      "instagram": "https://www.instagram.com/bottega.rossi"}
    assert item["tldCountry"] == "IT" and item["language"] == "it-IT"


def test_shopware_germany():
    item = build_item("x", [page("shopware_de.html", "https://www.bergsport-huber.de/", {"sw-version-id": "a"})], False)
    assert item["ecommercePlatform"] == "Shopware"
    assert "Bootstrap" not in names(item)  # tp.widget.bootstrap.min.js is Trustpilot, not Bootstrap
    assert {"Klarna", "Unzer", "iDEAL", "PayPal"} <= set(item["paymentProviders"])
    assert item["consentPlatforms"] == ["Usercentrics"] and item["reviews"] == ["Trustpilot"]
    assert item["privacy"]["trackerTagsWithoutConsentBlocking"] == []
    assert item["privacy"]["youtubeEmbedsWithoutPrivacyMode"] == 0
    assert item["legal"]["legalNoticeUrl"].endswith("/impressum/")
    assert item["legal"]["privacyPolicyUrl"].endswith("/datenschutz/")
    assert item["legal"]["termsUrl"].endswith("/agb/")
    assert "evidence" not in item["technologies"][0]


def test_shopify_without_consent_banner():
    item = build_item("x", [page("shopify_nocmp.html", "https://nordicsocks.com/", {"x-shopid": "1"},
                                 ["_shopify_y", "_fbp"])], True)
    assert item["ecommercePlatform"] == "Shopify" and item["emailMarketing"] == ["Klaviyo"]
    p = item["privacy"]
    assert p["consentPlatforms"] == [] and p["possibleTrackingBeforeConsent"]
    assert p["trackerTagsWithoutConsentBlocking"] == ["Google Analytics", "Meta Pixel"]
    assert p["trackingCookiesSetByServer"] == ["_fbp"]
    assert item["socialProfiles"] == {"x": "https://x.com/nordicsocks"}


def test_script_gating():
    assert Script("a", {}).executable
    assert Script("a", {"type": "module"}).executable
    assert not Script("a", {"type": "text/plain"}).executable
    assert not Script("a", {"data-cookieconsent": "statistics"}).executable
    assert not Script("a", {"class": "optanon-category-C0002"}).executable


def test_extra_pages_same_site_only():
    p = parse("https://shop.example.it/", '<a href="/pagamenti">Pagamenti</a><a href="https://other.com/faq">x</a>'
              '<a href="/chi-siamo">Chi siamo</a><a href="/aiuto#top">Aiuto</a><a href="/pagamenti/">dup</a>', {}, [])
    assert pick_extra_pages(p, 5) == ["https://shop.example.it/pagamenti", "https://shop.example.it/aiuto"]
    assert pick_extra_pages(p, 0) == []


def test_normalize_and_blocked():
    assert normalize("example.com") == "https://example.com"
    assert normalize("http://a.de/x") == "http://a.de/x"
    assert normalize("localhost") is None and normalize("  ") is None
    assert blocked_reason(403, {}, "<title>Just a moment...</title>")
    assert blocked_reason(200, {"cf-mitigated": "challenge"}, "")
    assert blocked_reason(403, {}, "Forbidden") is None


def test_payment_names_in_scripts_are_ignored():
    html = ('<script>window.ShopifyPay={"methods":["satispay","bancontact","mbway"]}</script>'
            '<script type="application/ld+json">{"paymentAccepted":"Klarna"}</script>'
            '<footer><svg aria-labelledby="pi-twint"><title id="pi-twint">TWINT</title></svg>'
            '<img src="/icons/ideal.svg" alt="iDEAL"> Pay with Satispay</footer>')
    item = build_item("x", [parse("https://a.example/", html, {}, [])], True)
    assert item["paymentProviders"] == ["iDEAL", "Satispay", "TWINT"]
    sat = next(t for t in item["technologies"] if t["name"] == "Satispay")
    assert sat["evidence"][0].startswith("text:") and "Pay with Satispay" in sat["evidence"][0]
