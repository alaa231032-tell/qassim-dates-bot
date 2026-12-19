import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Telegram-Render")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

ORDERS_DB: Dict[str, str] = {
    "1001": "الطلب #1001 (عجوة) قيد التجهيز والتغليف (متوقع الشحن خلال 24 ساعة).",
    "1002": "الطلب #1002 (مجدول) خرج للتوصيل مع المندوب.",
    "1003": "الطلب #1003 (برحي) تم تسليمه بنجاح.",
}

MENU_TEXT = (
    "أهلاً بك في خدمة عملاء تمور القصيم.\n"
    "أستطيع مساعدتك في:\n"
    "- حالة الطلب: اكتب مثلاً طلب 1001\n"
    "- تقديم شكوى: اكتب شكوى\n"
    "- ساعات العمل: اكتب ساعات العمل\n"
    "اكتب «قائمة» في أي وقت لعرض هذه الخيارات."
)


def normalize_ar(text: str) -> str:
    text = (text or "").lower().strip()
    text = re.sub(r"[إأآا]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"\s+", " ", text)
    return text


def extract_order_id(text: str) -> Optional[str]:
    match = re.search(r"\b(\d{3,6})\b", text or "")
    return match.group(1) if match else None


def build_reply(text: str) -> str:
    raw_lower = (text or "").strip().lower()
    norm = normalize_ar(text)

    if (
        "شكوى" in raw_lower
        or "شكوي" in norm
        or any(k in norm for k in ["مشكله", "تالف", "متاخر", "complaint"])
    ):
        return (
            "نأسف لسماع ذلك\n"
            "اكتب تفاصيل شكواك (ويفضل ذكر رقم الطلب إن وجد) وسنسجلها فوراً."
        )

    if norm in {"قائمه", "menu", "start", "/start", "مرحبا", "اهلا"}:
        return MENU_TEXT

    order_id = extract_order_id(norm)
    if order_id:
        if order_id in ORDERS_DB:
            return ORDERS_DB[order_id]
        return (
            f"لم يتم العثور على الطلب #{order_id}. "
            "الأرقام التجريبية: 1001 (عجوة)، 1002 (مجدول)، 1003 (برحي)."
        )

    if any(k in norm for k in ["طلب", "حاله", "شحن", "توصيل", "order", "status"]):
        return (
            "لمعرفة حالة الطلب، اكتب رقم الطلب (مثال: طلب 1001).\n"
            "الأرقام التجريبية: 1001 (عجوة - قيد التجهيز)، "
            "1002 (مجدول - خرج للتوصيل)، 1003 (برحي - تم التسليم)."
        )

    if any(k in norm for k in ["ساعات", "دوام", "مواعيد", "مفتوح", "hours"]):
        return (
            "ساعات العمل:\n"
            "- السبت - الخميس: 09:00 صباحاً - 08:00 مساءً\n"
            "-الجمعة : 10:00 صباحا - 6:00 مساء"
        )

    return "لم أفهم طلبك. اكتب «قائمة» لعرض الخيارات المتاحة."


async def send_telegram_message(chat_id: int, text: str) -> None:
    if not BOT_TOKEN:
        return
    payload: Dict[str, Any] = {"chat_id": chat_id, "text": text}
    async with httpx.AsyncClient(timeout=15) as client:
        await client.post(f"{TELEGRAM_API}/sendMessage", json=payload)


@app.get("/")
async def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/chat")
async def web_chat(request: Request) -> JSONResponse:
    body = await request.json()
    message = (body or {}).get("message", "")
    return JSONResponse({"reply": build_reply(message)})


@app.post("/webhook")
async def telegram_webhook(request: Request) -> JSONResponse:
    if WEBHOOK_SECRET:
        secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if secret != WEBHOOK_SECRET:
            return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)

    update = await request.json()
    message = update.get("message") or update.get("edited_message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    text = message.get("text", "")

    if chat_id is not None and text:
        await send_telegram_message(chat_id, build_reply(text))

    return JSONResponse({"ok": True})
