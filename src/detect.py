"""Parse a page and detect technologies, privacy signals, legal pages and social profiles."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from .fingerprints import CONSENT_GATE_ATTRS, EU, GATE_CLASS_RE, TECHS, TRACKING_COOKIES

JS_TYPES = {"", "text/javascript", "application/javascript", "module", "text/ecmascript",
            "application/ecmascript", "text/jsx"}


@dataclass
class Script:
    src: str | None
    attrs: dict
    content: str = ""

    @property
    def executable(self) -> bool:
        """False when a consent tool keeps it from running (non-JS type or a consent attribute)."""
        t = (self.attrs.get("type") or "").strip().lower()
        if t not in JS_TYPES:
            return False
        if any(a in self.attrs for a in CONSENT_GATE_ATTRS):
            return False
        if re.search(GATE_CLASS_RE, self.attrs.get("class") or "", re.I):
            return False
        return True


@dataclass
class Page:
    url: str
    html: str
    headers: dict  # lower-case name -> value
    cookies: list  # cookie names set by the server
    scripts: list = field(default_factory=list)
    resources: list = field(default_factory=list)  # absolute URLs of scripts/links/iframes/imgs
    links: list = field(default_factory=list)  # (absolute href, anchor text)
    metas: dict = field(default_factory=dict)
    lang: str | None = None
    title: str | None = None
    status: int = 200
    visible: str = ""  # text a visitor can see plus image/icon labels (no scripts, styles or JSON)


class _Parser(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.scripts: list[Script] = []
        self.resources: list[str] = []
        self.links: list[list] = []
        self.metas: dict[str, str] = {}
        self.lang = None
        self.title = None
        self._in_title = False
        self._script: Script | None = None
        self._anchor: list | None = None
        self._skip = 0  # inside <style>, <noscript>, <template>
        self.visible: list[str] = []

    def _abs(self, u):
        try:
            return urljoin(self.base, u.strip())
        except ValueError:
            return u

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("style", "noscript", "template"):
            self._skip += 1
        for k in ("alt", "title", "aria-label"):
            if a.get(k):
                self.visible.append(a[k])
        if tag in ("img", "source", "use", "image") or (tag == "svg" and a.get("aria-labelledby")):
            for k in ("src", "srcset", "data-src", "href", "xlink:href", "aria-labelledby"):
                if a.get(k) and not a[k].startswith("data:"):
                    self.visible.append(a[k][:300])
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"].strip()
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key == "generator" and key in self.metas:
                self.metas[key] += " | " + a.get("content", "")
            elif key and "content" in a and key not in self.metas:
                self.metas[key] = a["content"]
        elif tag == "script":
            src = a.get("src") or a.get("data-src") or a.get("data-cmplz-src") or None
            self._script = Script(src=self._abs(src) if src else None, attrs=a)
            if src:
                self.resources.append(self._script.src)
        elif tag in ("link", "iframe", "img", "source", "embed"):
            for k in ("href", "src", "data-src"):
                if a.get(k) and not a[k].startswith("data:"):
                    self.resources.append(self._abs(a[k]))
        elif tag == "a" and a.get("href"):
            self._anchor = [self._abs(a["href"]), ""]
            self.links.append(self._anchor)

    def handle_endtag(self, tag):
        if tag in ("style", "noscript", "template") and self._skip:
            self._skip -= 1
        if tag == "script" and self._script is not None:
            self.scripts.append(self._script)
            self._script = None
        elif tag == "title":
            self._in_title = False
        elif tag == "a":
            self._anchor = None

    def handle_data(self, data):
        if self._script is not None:
            self._script.content += data
            return
        if not self._skip and data.strip():
            self.visible.append(data.strip())
        if self._in_title and self.title is None:
            self.title = data.strip() or None
        if self._anchor is not None:
            self._anchor[1] += data


def parse(url: str, html: str, headers: dict, cookies: list) -> Page:
    p = _Parser(url)
    try:
        p.feed(html)
        p.close()
    except Exception:  # malformed HTML: keep whatever was parsed
        pass
    if p._script is not None:
        p.scripts.append(p._script)
    return Page(url=url, html=html, headers={k.lower(): v for k, v in headers.items()}, cookies=cookies,
                scripts=p.scripts, resources=p.resources,
                links=[(h, " ".join(t.split())) for h, t in p.links], metas=p.metas, lang=p.lang, title=p.title,
                visible="\n".join(p.visible))


# ---------------------------------------------------------------- technologies
_COMPILED = []
for t in TECHS:
    _COMPILED.append(dict(
        t,
        _res=[re.compile(r, re.I) for r in t.get("res", [])],
        _html=[re.compile(r, re.I) for r in t.get("html", [])],
        _html_cs=[re.compile(r) for r in t.get("html_cs", [])],
        _inline=[re.compile(r, re.I) for r in t.get("inline", [])],
        _cookies=[re.compile(r, re.I) for r in t.get("cookies", [])],
        _meta=re.compile(t["meta"], re.I) if t.get("meta") else None,
        _headers={k: (re.compile(v, re.I) if v else None) for k, v in t.get("headers", {}).items()},
    ))


def _short(s: str, n: int = 90) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def detect_techs(page: Page) -> dict:
    """Return {name: {name, category, version, confidence, evidence[], tracker, hq}}."""
    found: dict[str, dict] = {}
    generator = page.metas.get("generator", "")
    inline = [s for s in page.scripts if not s.src and s.content]

    def add(t, conf, ev, version=None):
        cur = found.get(t["name"])
        if cur is None:
            cur = found[t["name"]] = dict(name=t["name"], category=t["cat"], version=None, confidence=conf,
                                          evidence=[], tracker=bool(t.get("tracker")), hq=t.get("hq"))
        if conf == "high":
            cur["confidence"] = "high"
        if version and not cur["version"]:
            cur["version"] = version
        if ev not in cur["evidence"] and len(cur["evidence"]) < 3:
            cur["evidence"].append(ev)

    for t in _COMPILED:
        for name, rx in t["_headers"].items():
            if name.endswith("-"):  # header-name prefix
                hit = next((h for h in page.headers if h.startswith(name)), None)
                if hit:
                    add(t, "high", f"header:{hit}")
                continue
            if name in page.headers and (rx is None or rx.search(page.headers[name])):
                add(t, "high", f"header:{name}" + (f"={_short(page.headers[name], 40)}" if rx else ""))
        for rx in t["_cookies"]:
            c = next((c for c in page.cookies if rx.search(c)), None)
            if c:
                add(t, "high", f"cookie:{c}")
        if t["_meta"] and generator:
            m = t["_meta"].search(generator)
            if m:
                add(t, "high", f"meta-generator:{_short(generator, 40)}", m.group(1) if m.groups() else None)
        for rx in t["_res"]:
            r = next((r for r in page.resources if rx.search(r)), None)
            if r:
                add(t, "high", f"resource:{_short(r)}")
                break
        for rx in t["_inline"]:
            if any(rx.search(s.content) for s in inline):
                add(t, "high", f"inline-script:{rx.pattern}")
                break
        if t["name"] not in found:
            # Payment names are matched only where a visitor sees them (text, logos, icon labels):
            # shop platforms embed JSON listing every method they could support.
            hay = page.visible if t["cat"] == "Payments" else page.html
            for rx in t["_html"] + t["_html_cs"]:
                m = rx.search(hay)
                if m:
                    ctx = " ".join(hay[max(0, m.start() - 45): m.end() + 45].split())
                    add(t, "medium", f"{'text' if hay is page.visible else 'html'}:…{ctx}…")
                    break

    # versions from resource URLs
    if "jQuery" in found and not found["jQuery"]["version"]:
        for r in page.resources:
            m = re.search(r"jquery[.-](\d+\.\d+(?:\.\d+)?)", r, re.I) or (
                re.search(r"jquery(?:\.min)?\.js\?ver=(\d+\.\d+(?:\.\d+)?)", r, re.I))
            if m:
                found["jQuery"]["version"] = m.group(1)
                break
    if "WooCommerce" in found:
        found.setdefault("WordPress", dict(name="WordPress", category="CMS", version=None, confidence="high",
                                           evidence=["implied-by:WooCommerce"], tracker=False, hq=None))
    return found


# ---------------------------------------------------------------- privacy & links
_TRACK_COOKIE_RX = [re.compile(r, re.I) for r in TRACKING_COOKIES]


def tracker_script_names(page: Page, techs: dict) -> list[str]:
    """Trackers whose <script> tag (external or inline) is present and would run before any consent."""
    ungated = []
    by_name = {t["name"]: t for t in _COMPILED}
    for name, info in techs.items():
        if not info["tracker"]:
            continue
        t = by_name[name]
        tags = [s for s in page.scripts
                if (s.src and any(rx.search(s.src) for rx in t["_res"]))
                or (s.content and any(rx.search(s.content) for rx in t["_inline"]))]
        if tags and any(s.executable for s in tags):
            ungated.append(name)
    return sorted(ungated)


LEGAL_PATTERNS = {
    "privacyPolicyUrl": r"privacy|datenschutz|riservatezza|informativa|confidentialit|privacidad|privacidade|"
                        r"privacybeleid|prywatno|ochrana osobn|adatv[eé]delem|integritet|personvern|tietosuoja",
    "cookiePolicyUrl": r"cookie",
    "legalNoticeUrl": r"impressum|imprint|mentions[\s-]l[eé]gales|note[\s-]legali|aviso[\s-]legal|colofon|"
                      r"legal[\s-]notice|aviso-legal|nota-legal|wettelijke",
    "termsUrl": r"terms|conditions|agb\b|condizioni|cgv\b|condiciones|algemene[\s-]voorwaarden|regulamin|"
                r"termini",
}
SOCIAL = {
    "facebook": r"facebook\.com/(?!sharer|share|dialog|plugins|tr\b|tr\?)[\w.\-]+",
    "instagram": r"instagram\.com/(?!p/|reel/)[\w.]+",
    "linkedin": r"linkedin\.com/(?:company|school|showcase)/[\w\-%.]+",
    "x": r"(?:twitter|x)\.com/(?!intent|share|home)\w{1,15}\b",
    "youtube": r"youtube\.com/(?:@[\w.\-]+|c/[\w.\-]+|channel/[\w\-]+|user/[\w.\-]+)",
    "tiktok": r"tiktok\.com/@[\w.]+",
    "pinterest": r"pinterest\.[a-z.]+/(?!pin/)[\w]+",
}


def legal_links(page: Page) -> dict:
    out = {k: None for k in LEGAL_PATTERNS}
    for href, text in page.links:
        if not href.startswith(("http://", "https://")):
            continue
        hay = (text + " " + urlparse(href).path).lower()
        for key, pat in LEGAL_PATTERNS.items():
            if out[key] is None and re.search(pat, hay, re.I):
                if key == "cookiePolicyUrl" and re.search(LEGAL_PATTERNS["privacyPolicyUrl"], text, re.I):
                    continue
                out[key] = href
    return out


def social_links(page: Page) -> dict:
    out = {}
    for href, _text in page.links:
        for key, pat in SOCIAL.items():
            if key in out:
                continue
            m = re.search(r"https?://(?:www\.|[a-z]{2}\.|m\.)?" + pat, href, re.I)
            if m:
                out[key] = m.group(0).rstrip("/.")
    return out


def privacy_signals(page: Page, techs: dict) -> dict:
    cmps = sorted(n for n, i in techs.items() if i["category"] == "Consent management")
    html = page.html
    tracking_cookies = sorted({c for c in page.cookies if any(rx.search(c) for rx in _TRACK_COOKIE_RX)})
    ungated = tracker_script_names(page, techs)
    yt = [r for r in page.resources if re.search(r"youtube(?:-nocookie)?\.com/embed/", r, re.I)]
    return dict(
        consentPlatforms=cmps,
        hasConsentPlatform=bool(cmps),
        iabTcfApi=bool(re.search(r"__tcfapi", html)),
        googleConsentMode=bool(re.search(r"gtag\(\s*['\"]consent['\"]\s*,\s*['\"](?:default|update)['\"]", html)),
        trackers=sorted(n for n, i in techs.items() if i["tracker"]),
        trackerTagsWithoutConsentBlocking=ungated,
        possibleTrackingBeforeConsent=bool(ungated or tracking_cookies) and not cmps,
        trackingCookiesSetByServer=tracking_cookies,
        googleFontsLoadedFromGoogle=any(re.search(r"fonts\.(?:googleapis|gstatic)\.com", r, re.I)
                                        for r in page.resources),
        youtubeEmbeds=len(yt),
        youtubeEmbedsWithoutPrivacyMode=sum(1 for r in yt if "youtube-nocookie" not in r.lower()),
    )


# ---------------------------------------------------------------- extra pages to scan
EXTRA_PAGE_RX = re.compile(
    r"pagament|payment|zahlung|zahlungsart|paiement|pago|pagos|betaal|betaling|platno|płatno|"
    r"spedizion|shipping|versand|livraison|envio|envío|verzending|wysyłk|"
    r"faq|aiuto|help|hilfe|aide|ayuda|checkout|cart|carrello|warenkorb|panier|carrito|winkelwagen", re.I)


def pick_extra_pages(page: Page, limit: int) -> list[str]:
    if limit <= 0:
        return []
    host = (urlparse(page.url).hostname or "").removeprefix("www.")
    seen, out = {page.url.rstrip("/")}, []
    for href, text in page.links:
        u = urlparse(href)
        if u.scheme not in ("http", "https") or (u.hostname or "").removeprefix("www.") != host:
            continue
        clean = href.split("#")[0].rstrip("/")
        if clean in seen:
            continue
        if EXTRA_PAGE_RX.search(u.path) or EXTRA_PAGE_RX.search(text):
            seen.add(clean)
            out.append(clean)
            if len(out) >= limit:
                break
    return out


TLD_COUNTRY = {"it": "IT", "de": "DE", "fr": "FR", "es": "ES", "nl": "NL", "be": "BE", "at": "AT", "pt": "PT",
               "pl": "PL", "se": "SE", "dk": "DK", "fi": "FI", "ie": "IE", "cz": "CZ", "sk": "SK", "hu": "HU",
               "ro": "RO", "bg": "BG", "gr": "GR", "hr": "HR", "si": "SI", "lt": "LT", "lv": "LV", "ee": "EE",
               "lu": "LU", "mt": "MT", "cy": "CY", "ch": "CH", "no": "NO", "uk": "GB", "is": "IS", "li": "LI"}


def tld_country(host: str) -> str | None:
    return TLD_COUNTRY.get(host.rsplit(".", 1)[-1].lower()) if host else None


def is_eu(hq: str | None) -> bool:
    return hq in EU
