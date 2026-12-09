"""Odam — ortak kitaplık yarışmaları.

Tek sayfalık uygulama + küçük bir API:
- Sayfa ve PWA dosyaları statik olarak servis edilir.
- Yarışma puanları sunucuda (SQLite) tutulur; davet kodu paylaşılınca
  aile ve arkadaşlar aynı tabloya kendi sayaçlarını yazar.
- DATABASE_PATH ortam değişkeni kalıcı disk verilirse oraya yazılır.

Veri modelinde kişisel bilgi yok: yarışma adı, kod, üye adı ve kitap sayısı.
"""

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

SITE_URL = os.environ.get("SITE_URL", "https://odam.onrender.com")
DATABASE_PATH = os.environ.get("DATABASE_PATH", str(BASE_DIR / "odam.db"))

app = FastAPI(title="Odam", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- veritabanı ---------------------------------------------------------

def init_db():
    with connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS races (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                target INTEGER NOT NULL,
                month TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                books INTEGER NOT NULL DEFAULT 0,
                token TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                FOREIGN KEY (code) REFERENCES races(code) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_members_code ON members(code);
            """
        )


@contextmanager
def connection():
    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    finally:
        db.close()


init_db()


def current_month() -> str:
    # Sunucu saati UTC; ay adı istemcide gösterilir.
    return time.strftime("%Y-%m")


def new_code() -> str:
    # 8 karakter, karışmayan harfler: telefonda okunması kolay.
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        with connection() as db:
            taken = db.execute("SELECT 1 FROM races WHERE code = ?", (code,)).fetchone()
        if not taken:
            return code


def race_payload(db, code: str) -> dict:
    race = db.execute("SELECT * FROM races WHERE code = ?", (code,)).fetchone()
    if race is None:
        raise HTTPException(status_code=404, detail="Yarışma bulunamadı.")
    members = db.execute(
        "SELECT id, name, books FROM members WHERE code = ? ORDER BY books DESC, name",
        (code,),
    ).fetchall()
    return {
        "code": race["code"],
        "name": race["name"],
        "target": race["target"],
        "month": race["month"],
        "members": [
            {"id": m["id"], "name": m["name"], "books": m["books"]} for m in members
        ],
    }


# --- API ----------------------------------------------------------------

class RaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    target: int = Field(default=10, ge=1, le=1000)
    member: str = Field(default="Sen", min_length=1, max_length=40)


class MemberJoin(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class BooksUpdate(BaseModel):
    token: str = Field(min_length=8, max_length=64)
    books: int = Field(ge=0, le=10000)


@app.post("/api/races", include_in_schema=False)
async def create_race(payload: RaceCreate):
    code = new_code()
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    with connection() as db:
        db.execute(
            "INSERT INTO races (code, name, target, month, created_at) VALUES (?, ?, ?, ?, ?)",
            (code, payload.name.strip(), payload.target, current_month(), now),
        )
        db.execute(
            "INSERT INTO members (code, name, books, token, updated_at) VALUES (?, ?, 0, ?, ?)",
            (code, payload.member.strip(), token, now),
        )
        data = race_payload(db, code)
        own = db.execute(
            "SELECT id FROM members WHERE code = ? AND token = ?", (code, token)
        ).fetchone()
    data["token"] = token
    data["me_id"] = own["id"]
    return data


@app.get("/api/races/{code}", include_in_schema=False)
async def get_race(code: str):
    with connection() as db:
        return race_payload(db, code.upper())


@app.post("/api/races/{code}/members", include_in_schema=False)
async def join_race(code: str, payload: MemberJoin):
    code = code.upper()
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    with connection() as db:
        race_payload(db, code)  # yoksa 404
        db.execute(
            "INSERT INTO members (code, name, books, token, updated_at) VALUES (?, ?, 0, ?, ?)",
            (code, payload.name.strip(), token, now),
        )
        data = race_payload(db, code)
        own = db.execute(
            "SELECT id FROM members WHERE code = ? AND token = ?", (code, token)
        ).fetchone()
    data["token"] = token
    data["me_id"] = own["id"]
    return data


@app.get("/api/export", include_in_schema=False)
async def export_races():
    """Tüm yarışmaların yedeği (jetonlar dahil: geri yüklenince sayaçlar çalışsın)."""
    with connection() as db:
        races = db.execute("SELECT * FROM races ORDER BY created_at").fetchall()
        data = []
        for race in races:
            members = db.execute(
                "SELECT name, books, token FROM members WHERE code = ? ORDER BY id",
                (race["code"],),
            ).fetchall()
            data.append({
                "code": race["code"],
                "name": race["name"],
                "target": race["target"],
                "month": race["month"],
                "created_at": race["created_at"],
                "members": [
                    {"name": m["name"], "books": m["books"], "token": m["token"]}
                    for m in members
                ],
            })
    return {
        "app": "odam",
        "version": 1,
        "exported_at": int(time.time()),
        "races": data,
    }


class ImportPayload(BaseModel):
    races: list = Field(default_factory=list)


@app.post("/api/import", include_in_schema=False)
async def import_races(payload: ImportPayload):
    """Yedeği geri yükler.

    Mevcut yarışma ezilmez, üyeler ada göre birleştirilir; sayaç yalnızca
    yedekteki değer daha yüksekse güncellenir (kimse geriye düşmesin).
    """
    restored = {"races": 0, "members": 0, "updated": 0}
    now = int(time.time())
    with connection() as db:
        for race in payload.races:
            if not isinstance(race, dict):
                continue
            code = str(race.get("code") or "").strip().upper()
            if not code or len(code) > 16:
                continue
            name = str(race.get("name") or "Yarışma")[:60]
            try:
                target = max(1, min(1000, int(race.get("target") or 10)))
            except (TypeError, ValueError):
                target = 10
            month = str(race.get("month") or current_month())[:7]
            existing = db.execute("SELECT code FROM races WHERE code = ?", (code,)).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO races (code, name, target, month, created_at) VALUES (?, ?, ?, ?, ?)",
                    (code, name, target, month, now),
                )
                restored["races"] += 1
            for member in race.get("members") or []:
                if not isinstance(member, dict):
                    continue
                member_name = str(member.get("name") or "").strip()[:40]
                if not member_name:
                    continue
                try:
                    books = max(0, min(10000, int(member.get("books") or 0)))
                except (TypeError, ValueError):
                    books = 0
                row = db.execute(
                    "SELECT id, books FROM members WHERE code = ? AND name = ?",
                    (code, member_name),
                ).fetchone()
                if row is None:
                    db.execute(
                        "INSERT INTO members (code, name, books, token, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (code, member_name, books, str(member.get("token") or secrets.token_urlsafe(24)), now),
                    )
                    restored["members"] += 1
                elif books > row["books"]:
                    db.execute(
                        "UPDATE members SET books = ?, updated_at = ? WHERE id = ?",
                        (books, now, row["id"]),
                    )
                    restored["updated"] += 1
    return restored


@app.post("/api/races/{code}/books", include_in_schema=False)
async def update_books(code: str, payload: BooksUpdate):
    code = code.upper()
    with connection() as db:
        member = db.execute(
            "SELECT id, name FROM members WHERE code = ? AND token = ?",
            (code, payload.token),
        ).fetchone()
        if member is None:
            raise HTTPException(status_code=403, detail="Bu üyenin anahtarı geçersiz.")
        db.execute(
            "UPDATE members SET books = ?, updated_at = ? WHERE id = ?",
            (payload.books, int(time.time()), member["id"]),
        )
        return race_payload(db, code)


# --- sayfa, PWA ve arama motoru ----------------------------------------

@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(
        STATIC_DIR / "index.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/static/{filename}", include_in_schema=False)
async def static_file(filename: str):
    """Yalnızca static/ içindeki bilinen dosyalar: dizin dolaşması yok."""
    allowed = {
        "icon-192.png": "image/png",
        "icon-512.png": "image/png",
        "apple-touch-icon.png": "image/png",
    }
    media = allowed.get(filename)
    if media is None:
        raise HTTPException(status_code=404, detail="Dosya bulunamadı.")
    return FileResponse(
        STATIC_DIR / filename,
        media_type=media,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health", include_in_schema=False)
async def health():
    with connection() as db:
        db.execute("SELECT 1").fetchone()
    return {"status": "ok"}


@app.get("/manifest.json", include_in_schema=False)
async def manifest():
    body = {
        "name": "Odam",
        "short_name": "Odam",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#fdf3f6",
        "theme_color": "#f7dbe6",
        "lang": "tr",
        "description": "Odam, kitaplıklarım, rozetler ve okuma yarışları.",
        "icons": [
            {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return Response(
        content=json.dumps(body, ensure_ascii=False, indent=2),
        media_type="application/manifest+json",
    )


SW_JS = Path(__file__).with_name("service-worker.js")


@app.get("/service-worker.js", include_in_schema=False)
async def service_worker():
    return Response(
        content=SW_JS.read_text(encoding="utf-8"),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


SITEMAP_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{SITE_URL}/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
"""


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap():
    return Response(content=SITEMAP_XML, media_type="application/xml")


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return PlainTextResponse(
        "User-agent: *\nAllow: /\n\nSitemap: " + SITE_URL + "/sitemap.xml\n"
    )
