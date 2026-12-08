"""Runs the Actor with every HTTP request answered from tests/fixtures (used by test_e2e)."""

import asyncio
from pathlib import Path

import httpx

FIX = Path(__file__).parent / "fixtures"


def handler(request: httpx.Request) -> httpx.Response:
    host, path = request.url.host, request.url.path
    html = "text/html; charset=utf-8"
    if host == "www.bottegarossi.it":
        if path.startswith("/spedizioni"):
            return httpx.Response(200, text=(FIX / "woo_it_payments.html").read_text(), headers={"content-type": html})
        if path == "/":
            return httpx.Response(200, text=(FIX / "woo_it.html").read_text(),
                                  headers=[("content-type", html), ("server", "nginx"),
                                           ("set-cookie", "PHPSESSID=1; path=/")])
        return httpx.Response(404, text="nf", headers={"content-type": html})
    if host == "bottegarossi.it":
        return httpx.Response(301, headers={"location": "https://www.bottegarossi.it/"})
    if host == "nordicsocks.com":
        return httpx.Response(200, text=(FIX / "shopify_nocmp.html").read_text(),
                              headers=[("content-type", html), ("x-shopid", "1"), ("set-cookie", "_fbp=fb.1; path=/")])
    if host == "blocked.example.com":
        return httpx.Response(403, text="<title>Just a moment...</title>", headers={"content-type": html})
    raise httpx.ConnectError("no route", request=request)


real_client = httpx.AsyncClient


def fake_client(*args, **kwargs):
    kwargs["transport"] = httpx.MockTransport(handler)
    return real_client(*args, **kwargs)


if __name__ == "__main__":
    from src import main as m

    m.httpx.AsyncClient = fake_client
    asyncio.run(m.main())
