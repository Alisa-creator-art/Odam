"""Odam — kişisel oda + kitaplık uygulaması.

Tek sayfalık uygulama. Veriler tarayıcıda (localStorage) tutulur; sunucu
yalnızca sayfayı servis eder. Bu yüzden uygulama Render'da tek bir web
servisi olarak çalışır, veritabanı gerekmez.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response, PlainTextResponse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Canlı adres: sitemap ve robots.txt bu adresi bildirir.
SITE_URL = "https://odam.onrender.com"

app = FastAPI(title="Odam", docs_url=None, redoc_url=None)

SITEMAP_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{SITE_URL}/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
"""


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(
        STATIC_DIR / "index.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


@app.get("/manifest.json", include_in_schema=False)
async def manifest():
    """Ana ekrana yüklenebilir olsun diye: tek dosya, kendi simgesi yok."""
    body = {
        "name": "Odam",
        "short_name": "Odam",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#fdf3f6",
        "theme_color": "#f7dbe6",
        "lang": "tr",
        "description": "Odam ve kitaplıklarım.",
    }
    import json

    return Response(
        content=json.dumps(body, ensure_ascii=False, indent=2),
        media_type="application/manifest+json",
    )


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap():
    return Response(
        content=SITEMAP_XML,
        media_type="application/xml",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return PlainTextResponse(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
