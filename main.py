"""
سامانه مدیریت و نمایش مکانی تخلفات – نسخه ۲.۴ (بهبودیافته)
"""
from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Paths & app
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "database" / "violations.db"
DATA_DIR = BASE_DIR / "data"
PROVINCES_FILE = DATA_DIR / "provinces.json"
COUNTIES_FILE = DATA_DIR / "counties.json"
MAP_FILE = BASE_DIR / "map" / "iran-shortbread.mbtiles"

SCHEMA_VERSION = "2.4.0"
MAX_IMPORT_BYTES = 50 * 1024 * 1024  # 50 MB
DEFAULT_PAGE_SIZE = 500
MAX_PAGE_SIZE = 2000

app = FastAPI(
    title="سامانه مدیریت و نمایش مکانی تخلفات",
    version=SCHEMA_VERSION,
    description=(
        "نسخه ۲.۴ — اعتبارسنجی کد ملی، آپلود فایل، pagination، "
        "فیلتر تاریخ، لایه heatmap، خروجی CSV/Excel، Docker"
    ),
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def ascii_digits(value: Any) -> str:
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return str(value or "").translate(table)


def normalize_national_id(value: Any) -> str:
    return "".join(ch for ch in ascii_digits(value) if ch.isdigit())


def is_valid_iranian_national_id(nid: str) -> bool:
    """الگوریتم استاندارد کنترل رقم آخر کد ملی ایران."""
    if not nid or len(nid) != 10 or not nid.isdigit():
        return False
    if len(set(nid)) == 1:  # همه ارقام یکسان
        return False
    check = int(nid[9])
    s = sum(int(nid[i]) * (10 - i) for i in range(9)) % 11
    return (s < 2 and check == s) or (s >= 2 and check == 11 - s)


def db() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    return con


def load_json(path: Path) -> list:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Database init + light migration
# ---------------------------------------------------------------------------
def init_db() -> None:
    with db() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS USER (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                national_id TEXT NOT NULL UNIQUE,
                province_id INTEGER NOT NULL,
                province_name TEXT NOT NULL,
                county_id INTEGER NOT NULL,
                county_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS VIOLATION (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL UNIQUE,
                kind TEXT,
                violation_type TEXT,
                plate TEXT,
                plate_text TEXT,
                national_id TEXT,
                inspector_nid TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                province_id INTEGER NOT NULL,
                province_name TEXT NOT NULL,
                county_id INTEGER NOT NULL,
                county_name TEXT NOT NULL,
                report TEXT,
                created_at TEXT,
                jalali_datetime TEXT,
                latitude REAL,
                longitude REAL,
                accuracy_m REAL,
                status TEXT,
                raw_json TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES USER(id)
            );
            CREATE INDEX IF NOT EXISTS idx_violation_location
                ON VIOLATION(province_id, county_id, kind);
            CREATE INDEX IF NOT EXISTS idx_violation_inspector
                ON VIOLATION(inspector_nid);
            CREATE INDEX IF NOT EXISTS idx_violation_coords
                ON VIOLATION(latitude, longitude);
            CREATE TABLE IF NOT EXISTS IMPORT_LOG (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                total_count INTEGER NOT NULL,
                imported_count INTEGER NOT NULL,
                duplicate_count INTEGER NOT NULL,
                unmatched_count INTEGER NOT NULL,
                error_count INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS APP_SETTING (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        # schema version
        con.execute(
            "INSERT INTO APP_SETTING(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("schema_version", SCHEMA_VERSION),
        )


@app.on_event("startup")
def startup() -> None:
    init_db()


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class UserCreate(BaseModel):
    id: Optional[int] = None
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=100)
    national_id: str
    province_id: int
    county_id: int

    @field_validator("first_name", "last_name")
    @classmethod
    def strip_names(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("نام نمی‌تواند خالی باشد")
        return v

    @field_validator("national_id")
    @classmethod
    def check_nid(cls, v: str) -> str:
        nid = normalize_national_id(v)
        if len(nid) != 10:
            raise ValueError("کد ملی باید ۱۰ رقم باشد")
        if not is_valid_iranian_national_id(nid):
            raise ValueError("کد ملی از نظر الگوریتم کنترل معتبر نیست")
        return nid


# ---------------------------------------------------------------------------
# Routes – static & health
# ---------------------------------------------------------------------------
@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health():
    with db() as con:
        users = con.execute("SELECT COUNT(*) FROM USER").fetchone()[0]
        violations = con.execute("SELECT COUNT(*) FROM VIOLATION").fetchone()[0]
        schema = con.execute(
            "SELECT value FROM APP_SETTING WHERE key='schema_version'"
        ).fetchone()
    counties = load_json(COUNTIES_FILE)
    return {
        "database": "ready",
        "users": users,
        "violations": violations,
        "county_data_ready": bool(counties),
        "county_count": len(counties),
        "schema_version": schema["value"] if schema else "unknown",
        "app_version": SCHEMA_VERSION,
    }


# ---------------------------------------------------------------------------
# Locations
# ---------------------------------------------------------------------------
@app.get("/api/locations/provinces")
def get_provinces():
    return load_json(PROVINCES_FILE)


@app.get("/api/locations/counties")
def get_counties(province_id: Optional[int] = None):
    rows = load_json(COUNTIES_FILE)
    if province_id is not None:
        rows = [r for r in rows if int(r.get("province_id", -1)) == province_id]
    return rows


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@app.get("/api/users")
def get_users():
    with db() as con:
        rows = con.execute(
            "SELECT id, first_name, last_name, national_id, province_id, "
            "province_name, county_id, county_name, created_at, updated_at "
            "FROM USER ORDER BY last_name, first_name"
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/users")
def save_user(body: UserCreate):
    provinces = {int(x["id"]): x["name"] for x in load_json(PROVINCES_FILE)}
    counties = {int(x["id"]): x for x in load_json(COUNTIES_FILE)}

    if body.province_id not in provinces:
        raise HTTPException(400, "استان انتخاب‌شده معتبر نیست.")
    county = counties.get(body.county_id)
    if not county or int(county.get("province_id", -1)) != body.province_id:
        raise HTTPException(400, "شهرستان انتخاب‌شده با استان مطابقت ندارد.")

    ts = now_iso()
    try:
        with db() as con:
            if body.id:
                cur = con.execute(
                    """UPDATE USER SET first_name=?, last_name=?, national_id=?,
                       province_id=?, province_name=?, county_id=?, county_name=?,
                       updated_at=? WHERE id=?""",
                    (
                        body.first_name,
                        body.last_name,
                        body.national_id,
                        body.province_id,
                        provinces[body.province_id],
                        body.county_id,
                        county["name"],
                        ts,
                        body.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise HTTPException(404, "کاربر پیدا نشد.")
                saved_id = body.id
            else:
                cur = con.execute(
                    """INSERT INTO USER(first_name, last_name, national_id,
                       province_id, province_name, county_id, county_name,
                       created_at, updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        body.first_name,
                        body.last_name,
                        body.national_id,
                        body.province_id,
                        provinces[body.province_id],
                        body.county_id,
                        county["name"],
                        ts,
                        ts,
                    ),
                )
                saved_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "این کد ملی قبلاً ثبت شده است.")
    return {"ok": True, "id": saved_id}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int):
    with db() as con:
        used = con.execute(
            "SELECT COUNT(*) FROM VIOLATION WHERE user_id=?", (user_id,)
        ).fetchone()[0]
        if used:
            raise HTTPException(
                409, f"این کاربر به {used} گزارش تخلف متصل است و قابل حذف نیست."
            )
        cur = con.execute("DELETE FROM USER WHERE id=?", (user_id,))
        if not cur.rowcount:
            raise HTTPException(404, "کاربر پیدا نشد.")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Import (file upload)
# ---------------------------------------------------------------------------
@app.post("/api/import")
async def import_file(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(400, "نام فایل مشخص نیست.")
    if not file.filename.lower().endswith(".json"):
        raise HTTPException(400, "فقط فایل JSON پذیرفته می‌شود.")

    content = await file.read()
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(
            400,
            f"حجم فایل نباید بیشتر از {MAX_IMPORT_BYTES // (1024*1024)} مگابایت باشد.",
        )

    try:
        data = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, f"فایل JSON معتبر نیست: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("violations"), list):
        raise HTTPException(400, "ساختار فایل معتبر نیست؛ آرایه violations پیدا نشد.")

    records = data["violations"]
    file_name = file.filename[:255]
    imported = duplicates = unmatched = errors = 0
    ts = now_iso()

    with db() as con:
        for item in records:
            try:
                if not isinstance(item, dict):
                    errors += 1
                    continue
                source_id = str(item.get("id") or "").strip()
                if not source_id:
                    errors += 1
                    continue
                if con.execute(
                    "SELECT 1 FROM VIOLATION WHERE source_id=?", (source_id,)
                ).fetchone():
                    duplicates += 1
                    continue

                inspector = normalize_national_id(item.get("inspector_nid"))
                user = con.execute(
                    "SELECT * FROM USER WHERE national_id=?", (inspector,)
                ).fetchone()
                if not user:
                    unmatched += 1
                    continue

                gps = item.get("gps") or {}
                try:
                    lat = (
                        float(gps["latitude"])
                        if gps.get("latitude") not in (None, "")
                        else None
                    )
                    lon = (
                        float(gps["longitude"])
                        if gps.get("longitude") not in (None, "")
                        else None
                    )
                    accuracy = (
                        float(gps["accuracy_m"])
                        if gps.get("accuracy_m") not in (None, "")
                        else None
                    )
                except (TypeError, ValueError):
                    lat = lon = accuracy = None

                con.execute(
                    """INSERT INTO VIOLATION(
                        source_id, kind, violation_type, plate, plate_text,
                        national_id, inspector_nid, user_id,
                        province_id, province_name, county_id, county_name,
                        report, created_at, jalali_datetime,
                        latitude, longitude, accuracy_m, status, raw_json, imported_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        source_id,
                        item.get("kind"),
                        item.get("violation_type"),
                        item.get("plate"),
                        item.get("plate_text"),
                        item.get("national_id"),
                        inspector,
                        user["id"],
                        user["province_id"],
                        user["province_name"],
                        user["county_id"],
                        user["county_name"],
                        item.get("report"),
                        item.get("created_at"),
                        item.get("jalali_datetime"),
                        lat,
                        lon,
                        accuracy,
                        item.get("status") or "pending",
                        json.dumps(item, ensure_ascii=False),
                        ts,
                    ),
                )
                imported += 1
            except (ValueError, TypeError, sqlite3.Error):
                errors += 1

        con.execute(
            """INSERT INTO IMPORT_LOG(
                file_name, total_count, imported_count, duplicate_count,
                unmatched_count, error_count, created_at, notes
            ) VALUES (?,?,?,?,?,?,?,?)""",
            (
                file_name,
                len(records),
                imported,
                duplicates,
                unmatched,
                errors,
                ts,
                "رکوردهای بدون کاربر متناظر وارد نشدند.",
            ),
        )

    return {
        "file_name": file_name,
        "total": len(records),
        "imported": imported,
        "duplicates": duplicates,
        "unmatched": unmatched,
        "errors": errors,
    }


@app.get("/api/import-logs")
def import_logs(limit: int = Query(30, ge=1, le=100)):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM IMPORT_LOG ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Violations (with pagination)
# ---------------------------------------------------------------------------
@app.get("/api/violations")
def get_violations(
    province_id: Optional[int] = None,
    county_id: Optional[int] = None,
    kind: Optional[str] = None,
    date_from: Optional[str] = Query(
        None, description="فیلتر از تاریخ (YYYY-MM-DD یا ISO)"
    ),
    date_to: Optional[str] = Query(
        None, description="فیلتر تا تاریخ (YYYY-MM-DD یا ISO)"
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    with_coords_only: bool = False,
):
    clauses: list[str] = []
    args: list[Any] = []

    if province_id is not None:
        clauses.append("province_id=?")
        args.append(province_id)
    if county_id is not None:
        clauses.append("county_id=?")
        args.append(county_id)
    if kind:
        clauses.append("kind=?")
        args.append(kind)
    if with_coords_only:
        clauses.append("latitude IS NOT NULL AND longitude IS NOT NULL")
    if date_from:
        clauses.append("created_at >= ?")
        args.append(date_from[:10] if len(date_from) >= 10 else date_from)
    if date_to:
        # include the whole day
        day = date_to[:10] if len(date_to) >= 10 else date_to
        clauses.append("created_at < date(?, '+1 day')")
        args.append(day)

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    with db() as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM VIOLATION{where}", args
        ).fetchone()[0]

        offset = (page - 1) * page_size
        rows = con.execute(
            f"""SELECT id, source_id, kind, violation_type, plate, plate_text,
                       inspector_nid, province_id, province_name, county_id,
                       county_name, report, created_at, jalali_datetime,
                       latitude, longitude, accuracy_m, status
                FROM VIOLATION{where}
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?""",
            args + [page_size, offset],
        ).fetchall()

    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "violations": [dict(r) for r in rows],
    }


@app.get("/api/violations/{violation_id}")
def get_violation(violation_id: int):
    with db() as con:
        row = con.execute(
            "SELECT * FROM VIOLATION WHERE id=?", (violation_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "گزارش پیدا نشد.")
    result = dict(row)
    result["gps"] = {
        "latitude": result.pop("latitude"),
        "longitude": result.pop("longitude"),
        "accuracy_m": result.pop("accuracy_m"),
    }
    try:
        result["media"] = json.loads(result["raw_json"]).get("media") or {}
    except (json.JSONDecodeError, TypeError):
        result["media"] = {}
    return result


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------
def _build_violation_filter(
    province_id: Optional[int] = None,
    county_id: Optional[int] = None,
    kind: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    args: list[Any] = []
    if province_id is not None:
        clauses.append("province_id=?")
        args.append(province_id)
    if county_id is not None:
        clauses.append("county_id=?")
        args.append(county_id)
    if kind:
        clauses.append("kind=?")
        args.append(kind)
    if date_from:
        clauses.append("created_at >= ?")
        args.append(date_from[:10] if len(date_from) >= 10 else date_from)
    if date_to:
        day = date_to[:10] if len(date_to) >= 10 else date_to
        clauses.append("created_at < date(?, '+1 day')")
        args.append(day)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, args


EXPORT_HEADERS = [
    "id", "source_id", "kind", "violation_type", "plate", "plate_text",
    "inspector_nid", "province_name", "county_name", "report",
    "created_at", "jalali_datetime", "latitude", "longitude",
    "accuracy_m", "status", "imported_at",
]


@app.get("/api/export/violations.csv")
def export_violations_csv(
    province_id: Optional[int] = None,
    county_id: Optional[int] = None,
    kind: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    where, args = _build_violation_filter(
        province_id, county_id, kind, date_from, date_to
    )
    with db() as con:
        rows = con.execute(
            f"""SELECT id, source_id, kind, violation_type, plate, plate_text,
                       inspector_nid, province_name, county_name, report,
                       created_at, jalali_datetime, latitude, longitude,
                       accuracy_m, status, imported_at
                FROM VIOLATION{where}
                ORDER BY created_at DESC""",
            args,
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(EXPORT_HEADERS)
    for r in rows:
        writer.writerow([r[h] for h in EXPORT_HEADERS])

    output.seek(0)
    bom = "\ufeff"
    return StreamingResponse(
        iter([bom + output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="violations_export.csv"'
        },
    )


@app.get("/api/export/violations.xlsx")
def export_violations_xlsx(
    province_id: Optional[int] = None,
    county_id: Optional[int] = None,
    kind: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    """خروجی Excel — در صورت نصب نبودن openpyxl خطای واضح برمی‌گرداند."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment
    except ImportError:
        raise HTTPException(
            501,
            "بسته openpyxl نصب نیست. دستور: pip install openpyxl",
        )

    where, args = _build_violation_filter(
        province_id, county_id, kind, date_from, date_to
    )
    with db() as con:
        rows = con.execute(
            f"""SELECT id, source_id, kind, violation_type, plate, plate_text,
                       inspector_nid, province_name, county_name, report,
                       created_at, jalali_datetime, latitude, longitude,
                       accuracy_m, status, imported_at
                FROM VIOLATION{where}
                ORDER BY created_at DESC""",
            args,
        ).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = "تخلفات"
    ws.append(EXPORT_HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    for r in rows:
        ws.append([r[h] for h in EXPORT_HEADERS])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": 'attachment; filename="violations_export.xlsx"'
        },
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@app.get("/api/settings")
def get_settings():
    with db() as con:
        rows = con.execute("SELECT key, value FROM APP_SETTING").fetchall()
    return {r["key"]: r["value"] for r in rows}


@app.put("/api/settings")
async def save_settings(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "بدنه درخواست باید شیء JSON باشد.")
    with db() as con:
        for key, value in body.items():
            if key == "schema_version":
                continue
            con.execute(
                "INSERT INTO APP_SETTING(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(key), str(value)),
            )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Map tiles & fonts
# ---------------------------------------------------------------------------
@app.get("/api/map-status")
def map_status():
    if not MAP_FILE.exists():
        return {"ready": False, "message": "بسته نقشه آفلاین نصب نشده است."}
    try:
        with sqlite3.connect(f"file:{MAP_FILE}?mode=ro", uri=True) as con:
            rows = dict(con.execute("SELECT name, value FROM metadata"))
        glyph_dir = BASE_DIR / "static" / "fonts" / "Noto Sans Regular"
        glyphs_ready = (glyph_dir / "0-255.pbf").is_file() and (
            glyph_dir / "1536-1791.pbf"
        ).is_file()
        return {
            "ready": True,
            "glyphs_ready": glyphs_ready,
            "minzoom": rows.get("minzoom", "4"),
            "maxzoom": rows.get("maxzoom", "14"),
            "name": rows.get("name", "نقشه ایران"),
        }
    except Exception:
        return {"ready": False, "message": "فایل نقشه قابل خواندن نیست."}


@app.get("/glyphs/{fontstack}/{glyph_range}.pbf")
def font_glyph(fontstack: str, glyph_range: str):
    if fontstack != "Noto Sans Regular" or not re.fullmatch(r"\d+-\d+", glyph_range):
        raise HTTPException(404, "فونت موجود نیست.")
    path = BASE_DIR / "static" / "fonts" / fontstack / f"{glyph_range}.pbf"
    if not path.is_file():
        raise HTTPException(404, "بخش فونت موجود نیست.")
    data = path.read_bytes()
    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    if data[:2] == b"\x1f\x8b":
        headers["Content-Encoding"] = "gzip"
    return Response(data, media_type="application/x-protobuf", headers=headers)


@app.get("/tiles/{z}/{x}/{y}.pbf")
def vector_tile(z: int, x: int, y: int):
    if not MAP_FILE.exists():
        raise HTTPException(404, "بسته نقشه آفلاین نصب نشده است.")
    if z < 0 or z > 22 or x < 0 or y < 0 or x >= 2**z or y >= 2**z:
        raise HTTPException(404, "مختصات کاشی نامعتبر است.")
    tms_y = (2**z - 1) - y
    try:
        with sqlite3.connect(f"file:{MAP_FILE}?mode=ro", uri=True) as con:
            row = con.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (z, x, tms_y),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "کاشی نقشه موجود نیست.")
        data = row[0]
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        if data[:2] == b"\x1f\x8b":
            headers["Content-Encoding"] = "gzip"
        return Response(data, media_type="application/x-protobuf", headers=headers)
    except sqlite3.Error as exc:
        raise HTTPException(500, "خطا در خواندن بسته نقشه.") from exc
