# Photo HD Editor Bot — webhook version (for Render free tier + UptimeRobot).
# Flask receives Telegram updates; image work runs in a background thread so the
# webhook answers fast. UptimeRobot pings / every 5 minutes to keep Render awake.
# Env vars: BOT_TOKEN (required), WEBHOOK_URL (e.g. https://your-app.onrender.com/webhook)

import io
import logging
import os
import threading

import requests
from flask import Flask, jsonify, request
from PIL import Image, ImageEnhance, ImageFilter

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TOKEN = os.environ.get("BOT_TOKEN", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")
API = f"https://api.telegram.org/bot{TOKEN}"

app = Flask(__name__)
USER_PHOTOS: dict[int, bytes] = {}


def api(method: str, **kwargs):
    try:
        r = requests.post(f"{API}/{method}", json=kwargs, timeout=30)
        return r.json()
    except Exception as e:
        logger.exception("Telegram API %s failed: %s", method, e)
        return {}


def hd_enhance(img: Image.Image) -> Image.Image:
    """Make a photo HD: upscale 2x, sharpen, and lift contrast/colour slightly."""
    w, h = img.size
    img = img.convert("RGB")
    img = img.resize((w * 2, h * 2), Image.LANCZOS)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=2))
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = ImageEnhance.Sharpness(img).enhance(1.25)
    return img


def blur_background(img: Image.Image, blur_radius: int = 25) -> Image.Image:
    """Blur only the background, keep the person/subject sharp (uses rembg)."""
    from rembg import remove  # downloads the u2net model (~170MB) on first run

    img = img.convert("RGBA")
    fg = remove(img)
    mask = fg.split()[3].point(lambda p: 255 if p > 10 else 0)
    mask = mask.filter(ImageFilter.GaussianBlur(3))
    bg = img.convert("RGB").filter(ImageFilter.GaussianBlur(blur_radius)).convert("RGBA")
    out = Image.composite(fg, bg, mask)
    return out.convert("RGB")


def download_photo(file_id: str) -> bytes | None:
    info = api("getFile", file_id=file_id)
    path = (info.get("result") or {}).get("file_path")
    if not path:
        return None
    r = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{path}", timeout=60)
    return r.content if r.ok else None


def process_choice(user_id: int, chat_id: int, message_id: int, choice: str) -> None:
    data = USER_PHOTOS.get(user_id)
    if not data:
        api("editMessageText", chat_id=chat_id, message_id=message_id,
            text="আগে একটা ছবি পাঠাও।")
        return
    api("editMessageText", chat_id=chat_id, message_id=message_id,
        text="এডিট হচ্ছে... একটু অপেক্ষা করো ⏳")
    try:
        img = Image.open(io.BytesIO(data))
        if choice in ("hd", "both"):
            img = hd_enhance(img)
        if choice in ("blur", "both"):
            try:
                img = blur_background(img)
            except Exception as e:
                logger.exception("Background blur failed: %s", e)
                api("sendMessage", chat_id=chat_id,
                    text="Background blur করা যায়নি, শুধু HD করে দিচ্ছি।")
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=95)
        out.seek(0)
        files = {"document": ("edited.jpg", out, "image/jpeg")}
        requests.post(
            f"{API}/sendDocument",
            data={"chat_id": chat_id, "caption": "✅ এডিট করা ছবি!"},
            files=files,
            timeout=120,
        )
    except Exception as e:
        logger.exception("Edit failed: %s", e)
        api("sendMessage", chat_id=chat_id, text="দুঃখিত, এডিট করা যায়নি। আবার চেষ্টা করো।")
    finally:
        USER_PHOTOS.pop(user_id, None)


def handle_update(update: dict) -> None:
    msg = update.get("message")
    if msg and msg.get("photo"):
        user_id = msg["from"]["id"]
        chat_id = msg["chat"]["id"]
        photo = msg["photo"][-1]  # highest resolution
        data = download_photo(photo["file_id"])
        if not data:
            api("sendMessage", chat_id=chat_id, text="ছবিটা ডাউনলোড করা যায়নি। আবার পাঠাও।")
            return
        USER_PHOTOS[user_id] = data
        keyboard = {
            "inline_keyboard": [
                [{"text": "✨ HD করো", "callback_data": "hd"}],
                [{"text": "🌀 Background Blur", "callback_data": "blur"}],
                [{"text": "✨ HD + Blur (দুটোই)", "callback_data": "both"}],
            ]
        }
        api("sendMessage", chat_id=chat_id, text="ছবি পেয়েছি! কী করতে চাও?",
            reply_markup=keyboard)
        return

    cq = update.get("callback_query")
    if cq:
        user_id = cq["from"]["id"]
        chat_id = cq["message"]["chat"]["id"]
        message_id = cq["message"]["message_id"]
        api("answerCallbackQuery", callback_query_id=cq["id"])
        process_choice(user_id, chat_id, message_id, cq["data"])
        return

    if msg and msg.get("text", "").startswith("/start"):
        api("sendMessage", chat_id=msg["chat"]["id"],
            text="👋 Photo HD Editor Bot-এ স্বাগতম!\n\nএকটা ছবি পাঠাও — আমি সেটা HD করবো, ব্যাকগ্রাউন্ড blur করবো, বা দুটোই করবো।")


@app.route("/", methods=["GET"])
def health():
    # UptimeRobot pings this to keep Render awake.
    return jsonify({"status": "ok"})


@app.route("/webhook", methods=["POST"])
def webhook():
    update = request.get_json(force=True, silent=True) or {}
    # Process in a thread so Telegram gets a fast 200 OK.
    threading.Thread(target=handle_update, args=(update,), daemon=True).start()
    return jsonify({"ok": True})


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("BOT_TOKEN environment variable is not set.")
    if WEBHOOK_URL:
        # Point Telegram at this server's /webhook endpoint.
        api("setWebhook", url=WEBHOOK_URL)
        logger.info("Webhook set to %s", WEBHOOK_URL)
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
