# -*- coding: utf-8 -*-
"""山河行 · 中国热门城市旅游攻略全栈后端 (FastAPI + SQLite)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("TRAVEL_DB_PATH", str(DATA_DIR / "travel.db")))
SEED_JSON = DATA_DIR / "destinations.json"

app = FastAPI(
    title="山河行 · 中国热门城市旅游攻略 API",
    version="2.0.0",
    description="基于 FastAPI + SQLite 的全栈动态旅游攻略网站后端，支持用户登录、攻略点评、心愿单同步与后台 CMS 管理。",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, hex_hash = stored.split("$", 1)
    except ValueError:
        return False
    check = hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(check, hex_hash)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta_store (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS destinations (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                province TEXT NOT NULL,
                region TEXT NOT NULL,
                tagline TEXT NOT NULL DEFAULT '',
                best_season TEXT NOT NULL DEFAULT '',
                days TEXT NOT NULL DEFAULT '',
                budget TEXT NOT NULL DEFAULT '',
                transport TEXT NOT NULL DEFAULT '',
                hot_source TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dest_id TEXT NOT NULL,
                user_id INTEGER,
                author_name TEXT NOT NULL,
                rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
                visit_month INTEGER,
                content TEXT NOT NULL,
                likes INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (dest_id) REFERENCES destinations(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS wishlists (
                user_id INTEGER NOT NULL,
                dest_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, dest_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (dest_id) REFERENCES destinations(id) ON DELETE CASCADE
            );
            """
        )

        # Seed admin user if not exists.
        # Password comes from the ADMIN_PASSWORD environment variable. If it is
        # missing, generate a strong random one and print it once to the startup
        # log, so a weak default can never be deployed by accident.
        admin = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()
        if not admin:
            admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()
            if not admin_password:
                admin_password = secrets.token_urlsafe(18)
                print(
                    "[山河行] 未设置 ADMIN_PASSWORD，已生成随机管理员密码: " + admin_password,
                    flush=True,
                )
                print("[山河行] 请到 Render 日志复制该密码并妥善保存。", flush=True)
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                ("admin", "站长管理员", hash_password(admin_password), "admin", now_iso()),
            )

        # Seed destinations from destinations.json if empty
        count = conn.execute("SELECT COUNT(*) AS c FROM destinations").fetchone()["c"]
        if count == 0 and SEED_JSON.exists():
            raw = json.loads(SEED_JSON.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT OR REPLACE INTO meta_store (key, value) VALUES ('meta', ?)",
                (json.dumps(raw.get("meta", {}), ensure_ascii=False),),
            )
            for idx, d in enumerate(raw.get("destinations", [])):
                conn.execute(
                    """
                    INSERT INTO destinations
                    (id, name, province, region, tagline, best_season, days, budget, transport, hot_source, payload_json, sort_order, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        d["id"],
                        d["name"],
                        d.get("province", ""),
                        d.get("region", ""),
                        d.get("tagline", ""),
                        d.get("bestSeason", ""),
                        d.get("days", ""),
                        d.get("budget", ""),
                        d.get("transport", ""),
                        d.get("hotSource", ""),
                        json.dumps(d, ensure_ascii=False),
                        idx,
                        now_iso(),
                    ),
                )

        # Seed a few helpful initial reviews if table is empty
        rev_count = conn.execute("SELECT COUNT(*) AS c FROM reviews").fetchone()["c"]
        if rev_count == 0:
            seed_reviews = [
                ("beijing", "林小满", 5, 10, "十月去北京银杏刚黄，故宫提前七天蹲点抢到了上午场，慕田峪长城确实比八达岭清净很多。", 12),
                ("chengdu", "阿泽在路上", 5, 4, "熊猫基地一定七点半开门就冲，十点以后大熊猫基本都在睡觉。晚上去社区老火锅比景区里香太多。", 9),
                ("hangzhou", "西溪慢游", 5, 3, "三月底环西湖骑行太舒服了，灵隐寺建议早上七点前到，几乎不用排队。", 7),
                ("harbin", "北境观察员", 5, 1, "一月冰雪大世界亮灯那一刻真的很震撼，但暖宝宝和防风面罩一定要带够，手机在室外容易掉电。", 15),
                ("xian", "长安客", 4, 9, "陕历博确实难约，建议同时备选西安博物院；《长恨歌》夜场演出非常值回票价。", 6),
            ]
            for dest_id, author, rating, month, content, likes in seed_reviews:
                exists = conn.execute("SELECT 1 FROM destinations WHERE id = ?", (dest_id,)).fetchone()
                if exists:
                    conn.execute(
                        """
                        INSERT INTO reviews (dest_id, user_id, author_name, rating, visit_month, content, likes, created_at)
                        VALUES (?, NULL, ?, ?, ?, ?, ?, ?)
                        """,
                        (dest_id, author, rating, month, content, likes, now_iso()),
                    )


init_db()


# ---------- Auth Helpers ----------
def get_current_user(authorization: Optional[str] = Header(default=None)) -> Optional[Dict[str, Any]]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    if not token:
        return None
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role
            FROM sessions s JOIN users u ON s.user_id = u.id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    return dict(row) if row else None


def require_user(user: Optional[Dict[str, Any]] = Depends(get_current_user)) -> Dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="请先登录后再操作")
    return user


def require_admin(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


# ---------- Schemas ----------
class AuthRegister(BaseModel):
    username: str = Field(..., min_length=2, max_length=32)
    password: str = Field(..., min_length=4, max_length=64)
    display_name: Optional[str] = Field(default=None, max_length=32)


class AuthLogin(BaseModel):
    username: str
    password: str


class ReviewCreate(BaseModel):
    author_name: Optional[str] = Field(default=None, max_length=32)
    rating: int = Field(..., ge=1, le=5)
    visit_month: Optional[int] = Field(default=None, ge=1, le=12)
    content: str = Field(..., min_length=3, max_length=600)


class DestinationUpsert(BaseModel):
    id: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=1, max_length=48)
    province: str = Field(..., min_length=1, max_length=32)
    region: str = Field(..., min_length=1, max_length=16)
    tags: List[str] = Field(default_factory=list)
    tagline: str = Field(default="")
    bestSeason: str = Field(default="")
    days: str = Field(default="2-3天")
    budget: str = Field(default="1500-2500元")
    transport: str = Field(default="")
    hotSource: str = Field(default="站内后台新增")
    food: List[str] = Field(default_factory=list)
    tips: List[str] = Field(default_factory=list)
    spots: List[Dict[str, Any]] = Field(default_factory=list)
    coords: Optional[Dict[str, Any]] = None
    image: Optional[Dict[str, Any]] = None
    itineraries: Optional[Dict[str, Any]] = None
    seasonPrice: Optional[Dict[str, Any]] = None


# ---------- Routes ----------
@app.get("/api/health")
def health() -> Dict[str, Any]:
    with get_conn() as conn:
        c = conn.execute("SELECT COUNT(*) AS c FROM destinations").fetchone()["c"]
    img_dir = STATIC_DIR / "images"
    local_imgs = len(list(img_dir.glob("*.jpg"))) + len(list(img_dir.glob("*.png"))) if img_dir.exists() else 0
    return {"status": "ok", "destinations": c, "localImages": local_imgs, "mode": "server"}


@app.get("/api/destinations")
def list_destinations(
    region: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    with get_conn() as conn:
        meta_row = conn.execute("SELECT value FROM meta_store WHERE key = 'meta'").fetchone()
        meta = json.loads(meta_row["value"]) if meta_row else {}
        rows = conn.execute("SELECT payload_json FROM destinations ORDER BY sort_order ASC, id ASC").fetchall()
        stats_rows = conn.execute(
            "SELECT dest_id, COUNT(*) AS cnt, ROUND(AVG(rating), 1) AS avg_rating FROM reviews GROUP BY dest_id"
        ).fetchall()

    stats_map = {r["dest_id"]: {"reviewCount": r["cnt"], "avgRating": r["avg_rating"]} for r in stats_rows}
    destinations = []
    for r in rows:
        d = json.loads(r["payload_json"])
        st = stats_map.get(d["id"], {"reviewCount": 0, "avgRating": None})
        d["reviewCount"] = st["reviewCount"]
        d["avgRating"] = st["avgRating"]
        if region and region != "全部" and d.get("region") != region:
            continue
        if q:
            ql = q.strip().lower()
            hay = " ".join(
                [
                    d.get("name", ""),
                    d.get("province", ""),
                    d.get("region", ""),
                    d.get("tagline", ""),
                    " ".join(d.get("tags", [])),
                    " ".join(d.get("food", [])),
                    " ".join(s.get("name", "") for s in d.get("spots", [])),
                ]
            ).lower()
            if ql not in hay:
                continue
        destinations.append(d)

    meta["count"] = len(destinations)
    return {"meta": meta, "destinations": destinations}


@app.get("/api/destinations/{dest_id}")
def get_destination(dest_id: str) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT payload_json FROM destinations WHERE id = ?", (dest_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="目的地不存在")
        rev_rows = conn.execute(
            "SELECT id, dest_id, author_name, rating, visit_month, content, likes, created_at FROM reviews WHERE dest_id = ? ORDER BY likes DESC, id DESC",
            (dest_id,),
        ).fetchall()
    d = json.loads(row["payload_json"])
    reviews = [dict(r) for r in rev_rows]
    d["reviews"] = reviews
    d["reviewCount"] = len(reviews)
    d["avgRating"] = round(sum(r["rating"] for r in reviews) / len(reviews), 1) if reviews else None
    return d


@app.post("/api/destinations", status_code=201)
def create_or_update_destination(item: DestinationUpsert, admin: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    payload = item.model_dump() if hasattr(item, "model_dump") else item.dict()
    with get_conn() as conn:
        existing = conn.execute("SELECT payload_json, sort_order FROM destinations WHERE id = ?", (item.id,)).fetchone()
        if existing:
            old = json.loads(existing["payload_json"])
            for keep_key in ("coords", "image", "itineraries", "seasonPrice"):
                if payload.get(keep_key) is None and old.get(keep_key) is not None:
                    payload[keep_key] = old[keep_key]
            sort_order = existing["sort_order"]
        else:
            max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) AS m FROM destinations").fetchone()["m"]
            sort_order = max_order + 1
            if not payload.get("seasonPrice"):
                payload["seasonPrice"] = {
                    "currency": "CNY",
                    "basis": "人均，含交通+住宿+门票的粗略估算",
                    "peak": {"months": [4, 5, 7, 8, 10], "range": payload["budget"], "note": "节假日及暑期溢价"},
                    "shoulder": {"months": [6, 9], "range": payload["budget"], "note": "错峰性价比区间"},
                    "off": {"months": [1, 2, 3, 11, 12], "range": payload["budget"], "note": "淡季出行更省心"},
                }
            if not payload.get("itineraries"):
                payload["itineraries"] = {"threeDays": [], "fiveDays": []}

        conn.execute(
            """
            INSERT OR REPLACE INTO destinations
            (id, name, province, region, tagline, best_season, days, budget, transport, hot_source, payload_json, sort_order, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["id"],
                payload["name"],
                payload["province"],
                payload["region"],
                payload["tagline"],
                payload["bestSeason"],
                payload["days"],
                payload["budget"],
                payload["transport"],
                payload["hotSource"],
                json.dumps(payload, ensure_ascii=False),
                sort_order,
                now_iso(),
            ),
        )
    return {"status": "saved", "destination": payload}


@app.delete("/api/destinations/{dest_id}")
def delete_destination(dest_id: str, admin: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM destinations WHERE id = ?", (dest_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="目的地不存在")
    return {"status": "deleted", "id": dest_id}


# ---------- Reviews ----------
@app.get("/api/destinations/{dest_id}/reviews")
def list_reviews(dest_id: str) -> Dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, dest_id, author_name, rating, visit_month, content, likes, created_at FROM reviews WHERE dest_id = ? ORDER BY likes DESC, id DESC",
            (dest_id,),
        ).fetchall()
    reviews = [dict(r) for r in rows]
    avg = round(sum(r["rating"] for r in reviews) / len(reviews), 1) if reviews else None
    return {"reviews": reviews, "count": len(reviews), "avgRating": avg}


@app.post("/api/destinations/{dest_id}/reviews", status_code=201)
def add_review(
    dest_id: str,
    body: ReviewCreate,
    user: Optional[Dict[str, Any]] = Depends(get_current_user),
) -> Dict[str, Any]:
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM destinations WHERE id = ?", (dest_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="目的地不存在")
        author = (user["display_name"] if user else None) or (body.author_name or "").strip() or "热心旅友"
        uid = user["id"] if user else None
        cur = conn.execute(
            """
            INSERT INTO reviews (dest_id, user_id, author_name, rating, visit_month, content, likes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (dest_id, uid, author, body.rating, body.visit_month, body.content.strip(), now_iso()),
        )
        new_id = cur.lastrowid
        row = conn.execute(
            "SELECT id, dest_id, author_name, rating, visit_month, content, likes, created_at FROM reviews WHERE id = ?",
            (new_id,),
        ).fetchone()
    return {"review": dict(row)}


@app.post("/api/reviews/{review_id}/like")
def like_review(review_id: int) -> Dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("UPDATE reviews SET likes = likes + 1 WHERE id = ?", (review_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="点评不存在")
        row = conn.execute("SELECT id, likes FROM reviews WHERE id = ?", (review_id,)).fetchone()
    return dict(row)


# ---------- Auth ----------
@app.post("/api/auth/register", status_code=201)
def register(body: AuthRegister) -> Dict[str, Any]:
    uname = body.username.strip()
    dname = (body.display_name or uname).strip()
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (uname,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="用户名已被注册")
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, 'user', ?)",
            (uname, dname, hash_password(body.password), now_iso()),
        )
        uid = cur.lastrowid
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, uid, now_iso()))
    return {"token": token, "user": {"id": uid, "username": uname, "display_name": dname, "role": "user"}}


@app.post("/api/auth/login")
def login(body: AuthLogin) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (body.username.strip(),)).fetchone()
        if not row or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, row["id"], now_iso()))
    return {
        "token": token,
        "user": {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
        },
    }


@app.get("/api/auth/me")
def me(user: Optional[Dict[str, Any]] = Depends(get_current_user)) -> Dict[str, Any]:
    return {"user": user}


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        with get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"status": "ok"}


# ---------- Cloud Wishlist ----------
@app.get("/api/wishlist")
def get_wishlist(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT dest_id FROM wishlists WHERE user_id = ? ORDER BY created_at DESC",
            (user["id"],),
        ).fetchall()
    return {"ids": [r["dest_id"] for r in rows]}


@app.post("/api/wishlist/{dest_id}")
def add_wishlist(dest_id: str, user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM destinations WHERE id = ?", (dest_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="目的地不存在")
        conn.execute(
            "INSERT OR IGNORE INTO wishlists (user_id, dest_id, created_at) VALUES (?, ?, ?)",
            (user["id"], dest_id, now_iso()),
        )
    return {"status": "added", "dest_id": dest_id}


@app.delete("/api/wishlist/{dest_id}")
def remove_wishlist(dest_id: str, user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM wishlists WHERE user_id = ? AND dest_id = ?", (user["id"], dest_id))
    return {"status": "removed", "dest_id": dest_id}


# ---------- Static Frontend ----------
if STATIC_DIR.exists():
    images_dir = STATIC_DIR / "images"
    if images_dir.exists():
        app.mount("/images", StaticFiles(directory=str(images_dir)), name="images")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
@app.get("/travel/")
@app.get("/travel")
def serve_index() -> Any:
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse({"message": "山河行 API 运行中，请将前端放入 static/index.html"})
