"""Website Tech Stack Detector: EU payments, shop platforms, trackers and cookie consent."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from apify import Actor

from .detect import (detect_techs, is_eu, legal_links, parse, pick_extra_pages, privacy_signals, social_links,
                     tld_country)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA,
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "Accept-Language": "en-US,en;q=0.9,it;q=0.8,de;q=0.7,fr;q=0.6,es;q=0.5,nl;q=0.4"}
MAX_BYTES = 4_000_000
SUMMARY_FIELDS = {
    "Ecommerce": "ecommercePlatform", "Ecommerce/CMS builder": "ecommercePlatform", "CMS": "cms",
    "Payments": "paymentProviders", "Analytics": "analytics", "Advertising": "advertising",
    "Tag manager": "tagManagers", "Consent management": "consentPlatforms", "Live chat": "liveChat",
    "Email marketing": "emailMarketing", "Marketing automation": "emailMarketing", "Reviews": "reviews",
    "Search": "siteSearch", "CDN": "cdn", "Hosting": "hosting", "Web server": "webServer",
    "JavaScript framework": "frameworks", "Web framework": "frameworks", "Programming language": "languages",
}
SINGLE = {"ecommercePlatform", "cms", "webServer"}


class FetchError(Exception):
    pass


def normalize(entry: str) -> str | None:
    s = (entry or "").strip()
    if not s or s.startswith("#"):
        return None
    if not re.match(r"^https?://", s, re.I):
        s = "https://" + s.lstrip("/")
    u = urlparse(s)
    if not u.hostname or "." not in u.hostname:
        return None
    return s


async def fetch(client: httpx.AsyncClient, url: str) -> tuple[str, int, str, dict, list]:
    """GET a page; return (final_url, status, html, headers, cookie_names)."""
    async with client.stream("GET", url) as r:
        cookies = []
        for resp in [*r.history, r]:
            for sc in resp.headers.get_list("set-cookie"):
                name = sc.split("=", 1)[0].strip()
                if name and name not in cookies:
                    cookies.append(name)
        ctype = r.headers.get("content-type", "")
        body = b""
        if "html" in ctype or "xml" in ctype or not ctype:
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
        enc = r.encoding or "utf-8"
        try:
            html = body.decode(enc, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        return str(r.url), r.status_code, html, dict(r.headers), cookies


def blocked_reason(status: int, headers: dict, html: str) -> str | None:
    h = {k.lower(): v for k, v in headers.items()}
    if h.get("cf-mitigated") == "challenge" or (status in (403, 503) and re.search(
            r"challenge-platform|Just a moment\.\.\.|cf-chl-|captcha-delivery|_Incapsula_Resource|px-captcha",
            html[:20000])):
        return "Blocked by bot protection (try enabling a proxy)"
    return None


async def fetch_site(url: str, client: httpx.AsyncClient):
    try:
        return await fetch(client, url)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        if url.startswith("https://"):
            try:
                return await fetch(client, "http://" + url[len("https://"):])
            except httpx.HTTPError:
                pass
        raise FetchError(f"Could not connect: {exc.__class__.__name__}") from exc
    except httpx.TooManyRedirects as exc:
        raise FetchError("Too many redirects") from exc
    except httpx.TimeoutException as exc:
        raise FetchError("Timed out") from exc
    except httpx.HTTPError as exc:
        raise FetchError(f"HTTP error: {exc.__class__.__name__}") from exc


def merge(into: dict, more: dict, page_url: str):
    for name, info in more.items():
        cur = into.get(name)
        if cur is None:
            info = dict(info, foundOn=[page_url])
            into[name] = info
        else:
            if info["confidence"] == "high":
                cur["confidence"] = "high"
            cur["version"] = cur["version"] or info["version"]
            if page_url not in cur["foundOn"]:
                cur["foundOn"].append(page_url)


def build_item(input_url: str, pages: list, include_evidence: bool) -> dict:
    home = pages[0]
    techs: dict = {}
    for p in pages:
        merge(techs, detect_techs(p), p.url)
    home_techs = detect_techs(home)
    host = urlparse(home.url).hostname or ""
    item = dict(inputUrl=input_url, url=home.url, domain=host.removeprefix("www."), ok=True, error=None,
                statusCode=home.status, title=home.title, metaDescription=(home.metas.get("description") or
                                                                           home.metas.get("og:description")),
                language=home.lang, tldCountry=tld_country(host))
    for f in dict.fromkeys(SUMMARY_FIELDS.values()):
        item[f] = None if f in SINGLE else []
    ordered = sorted(techs.values(), key=lambda t: (t["confidence"] != "high", t["name"].lower()))
    for t in ordered:
        f = SUMMARY_FIELDS.get(t["category"])
        if not f:
            continue
        if f in SINGLE:
            item[f] = item[f] or t["name"]
        elif t["name"] not in item[f]:
            item[f].append(t["name"])
    pay = [t for t in ordered if t["category"] == "Payments"]
    item["euPaymentProviders"] = [t["name"] for t in pay if is_eu(t["hq"])]
    item["privacy"] = privacy_signals(home, home_techs)
    legal = legal_links(home)
    social = social_links(home)
    for p in pages[1:]:
        for k, v in legal_links(p).items():
            legal[k] = legal[k] or v
        for k, v in social_links(p).items():
            social.setdefault(k, v)
    item["legal"] = legal
    item["socialProfiles"] = social
    item["security"] = dict(https=home.url.startswith("https://"),
                            hsts="strict-transport-security" in home.headers)
    techs_out = []
    for t in ordered:
        o = dict(name=t["name"], category=t["category"], version=t["version"], confidence=t["confidence"])
        if t["hq"]:
            o["vendorCountry"] = t["hq"]
        if include_evidence:
            o["evidence"] = t["evidence"]
            o["foundOn"] = t["foundOn"]
        techs_out.append(o)
    item["technologies"] = techs_out
    item["technologyCount"] = len(techs_out)
    item["pagesScanned"] = [p.url for p in pages]
    item["scannedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return item


def error_item(input_url: str, error: str, status: int | None = None, final_url: str | None = None) -> dict:
    return dict(inputUrl=input_url, url=final_url, domain=(urlparse(final_url or input_url).hostname or "")
                .removeprefix("www."), ok=False, error=error, statusCode=status,
                scannedAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


async def scan(input_url: str, url: str, client: httpx.AsyncClient, extra_pages: int, include_evidence: bool):
    try:
        final, status, html, headers, cookies = await fetch_site(url, client)
    except FetchError as exc:
        return error_item(input_url, str(exc))
    reason = blocked_reason(status, headers, html)
    if reason:
        return error_item(input_url, reason, status, final)
    if status >= 400:
        return error_item(input_url, f"HTTP {status}", status, final)
    if not html.strip():
        return error_item(input_url, "Empty or non-HTML response", status, final)
    home = parse(final, html, headers, cookies)
    home.status = status
    pages = [home]
    for extra in pick_extra_pages(home, extra_pages):
        try:
            f2, s2, h2, hd2, c2 = await fetch(client, extra)
        except httpx.HTTPError:
            continue
        if s2 < 400 and h2.strip() and not blocked_reason(s2, hd2, h2):
            p = parse(f2, h2, hd2, c2)
            p.status = s2
            pages.append(p)
    return build_item(input_url, pages, include_evidence)


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        raw = inp.get("websites") or []
        if isinstance(raw, str):
            raw = raw.splitlines()
        urls, seen = [], set()
        for entry in raw:
            if isinstance(entry, dict):
                entry = entry.get("url", "")
            u = normalize(str(entry))
            if u and u.lower().rstrip("/") not in seen:
                seen.add(u.lower().rstrip("/"))
                urls.append((str(entry).strip(), u))
        if not urls:
            await Actor.fail(status_message="Add at least one website in the 'websites' input (e.g. example.com).")
            return
        extra_pages = max(0, min(int(inp.get("maxExtraPages", 2)), 5))
        include_evidence = bool(inp.get("includeEvidence", True))
        concurrency = max(1, min(int(inp.get("maxConcurrency", 10)), 50))
        proxy_cfg = None
        if inp.get("proxyConfiguration"):
            proxy_cfg = await Actor.create_proxy_configuration(actor_proxy_input=inp["proxyConfiguration"])

        sem = asyncio.Semaphore(concurrency)
        stop = asyncio.Event()
        stats = dict(scanned=0, failed=0)
        lock = asyncio.Lock()
        timeout = httpx.Timeout(20.0, connect=10.0)

        async def client_for():
            proxy = await proxy_cfg.new_url() if proxy_cfg else None
            return httpx.AsyncClient(headers=HEADERS, follow_redirects=True, max_redirects=8, timeout=timeout,
                                     proxy=proxy, http2=False)

        shared = None if proxy_cfg else await client_for()

        async def worker(input_url, url):
            async with sem:
                if stop.is_set():
                    return
                client = shared or await client_for()
                try:
                    item = await asyncio.wait_for(scan(input_url, url, client, extra_pages, include_evidence), 90)
                except asyncio.TimeoutError:
                    item = error_item(input_url, "Timed out")
                finally:
                    if client is not shared:
                        await client.aclose()
                async with lock:
                    if stop.is_set():
                        return
                    if item["ok"]:
                        result = await Actor.push_data(item, charged_event_name="site")
                        stats["scanned"] += 1
                        if result is not None and result.event_charge_limit_reached:
                            stop.set()
                    else:
                        await Actor.push_data(item)  # failed sites are free
                        stats["failed"] += 1
                    done = stats["scanned"] + stats["failed"]
                    if done % 25 == 0:
                        await Actor.set_status_message(f"{done}/{len(urls)} websites processed")

        try:
            await asyncio.gather(*(worker(i, u) for i, u in urls))
        finally:
            if shared:
                await shared.aclose()
        await Actor.set_value("OUTPUT", dict(websitesRequested=len(urls), websitesScanned=stats["scanned"],
                                             websitesFailed=stats["failed"], spendingLimitReached=stop.is_set()))
        msg = f"Scanned {stats['scanned']} websites ({stats['failed']} could not be reached, not charged)."
        if stop.is_set():
            msg += " Stopped early: the run's spending limit was reached."
        await Actor.set_status_message(msg, is_terminal=True)
