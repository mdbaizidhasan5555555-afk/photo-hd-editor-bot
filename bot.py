# Photo HD Editor Bot — Telegram bot that enhances photos (HD) and blurs background.
# Receives a photo, lets the user choose HD / Background Blur / Both, and sends back the edited photo.
# Token is read from the BOT_TOKEN environment variable (never hardcode it).

import asyncio
import io
import logging
import os

from PIL import Image, ImageEnhance, ImageFilter
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TOKEN = os.environ.get("BOT_TOKEN", "")

# Keep the last photo per user (file_id -> bytes) while they choose an edit.
USER_PHOTOS: dict[int, bytes] = {}


def hd_enhance(img: Image.Image) -> Image.Image:
    """Make a photo 4K: upscale so the long side reaches 3840px (4K UHD), then sharpen and lift contrast/colour."""
    img = img.convert("RGB")
    w, h = img.size
    # Upscale to 4K (long side 3840px) if smaller; never go beyond 4K.
    long_side = max(w, h)
    if long_side < 3840:
        scale = 3840 / long_side
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=2))
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = ImageEnhance.Sharpness(img).enhance(1.25)
    return img


def deblur_image(img: Image.Image) -> Image.Image:
    """Make a blurry photo clearer: upscale to 4K, strong sharpening and contrast lift."""
    img = img.convert("RGB")
    w, h = img.size
    long_side = max(w, h)
    if long_side < 3840:
        scale = 3840 / long_side
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=200, threshold=2))
    img = ImageEnhance.Sharpness(img).enhance(2.0)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.05)
    return img


def blur_background(img: Image.Image, blur_radius: int = 25) -> Image.Image:
    """Blur only the background, keep the person/subject sharp (uses rembg)."""
    from rembg import remove  # downloads the u2net model (~170MB) on first run

    img = img.convert("RGBA")
    # rembg returns the image with background removed (transparent).
    fg = remove(img)
    # Build a mask from the foreground alpha channel.
    mask = fg.split()[3].point(lambda p: 255 if p > 10 else 0)
    mask = mask.filter(ImageFilter.GaussianBlur(3))
    # Blur the whole image, then paste the sharp foreground over it using the mask.
    bg = img.convert("RGB").filter(ImageFilter.GaussianBlur(blur_radius)).convert("RGBA")
    out = Image.composite(fg, bg, mask)
    return out.convert("RGB")


async def delete_after_delay(bot, chat_id: int, message_id: int, delay: int = 300) -> None:
    """Delete a bot message after `delay` seconds (5 minutes by default)."""
    try:
        await asyncio.sleep(delay)
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
        logger.info("Deleted message %s in chat %s after %s seconds", message_id, chat_id, delay)
    except Exception as e:
        logger.warning("Could not delete message %s: %s", message_id, e)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👋 Photo HD Editor Bot-এ স্বাগতম!\n\n"
        "একটা ছবি পাঠাও — আমি সেটা 4K HD করবো, ঝাপসা ছবি পরিষ্কার করবো, ব্যাকগ্রাউন্ড blur করবো, বা দুটোই করবো।"
    )


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    photo = update.message.photo[-1]  # highest resolution
    f = await photo.get_file()
    bio = io.BytesIO()
    await f.download_to_memory(bio)
    USER_PHOTOS[user_id] = bio.getvalue()

    keyboard = [
        [InlineKeyboardButton("✨ 4K HD করো", callback_data="hd")],
        [InlineKeyboardButton("🔍 ঝাপসা ছবি পরিষ্কার করো", callback_data="deblur")],
        [InlineKeyboardButton("🌀 Background Blur", callback_data="blur")],
        [InlineKeyboardButton("✨ 4K HD + Blur (দুটোই)", callback_data="both")],
    ]
    await update.message.reply_text(
        "ছবি পেয়েছি! কী করতে চাও?",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = USER_PHOTOS.get(user_id)
    if not data:
        await query.edit_message_text("আগে একটা ছবি পাঠাও।")
        return

    choice = query.data
    await query.edit_message_text("এডিট হচ্ছে... একটু অপেক্ষা করো ⏳")
    try:
        img = Image.open(io.BytesIO(data))
        if choice == "deblur":
            img = deblur_image(img)
        if choice in ("hd", "both"):
            img = hd_enhance(img)
        if choice in ("blur", "both"):
            try:
                img = blur_background(img)
            except Exception as e:
                logger.exception("Background blur failed: %s", e)
                await query.message.reply_text(
                    "Background blur করা যায়নি, শুধু HD করে দিচ্ছি।"
                )
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=95)
        out.seek(0)
        out.name = "edited.jpg"
        # Send as a document so Telegram does not recompress the HD result.
        sent = await query.message.reply_document(
            document=out, caption="✅ 4K এডিট করা ছবি!\n\n⏰ এই ছবিটা ৫ মিনিট পর ডিলিট হয়ে যাবে."
        )
        # Auto-delete the edited photo after 10 minutes.
        asyncio.create_task(
            delete_after_delay(context.bot, sent.chat_id, sent.message_id)
        )
    except Exception as e:
        logger.exception("Edit failed: %s", e)
        await query.message.reply_text("দুঃখিত, এডিট করা যায়নি। আবার চেষ্টা করো।")
    finally:
        USER_PHOTOS.pop(user_id, None)


def main() -> None:
    if not TOKEN:
        raise SystemExit("BOT_TOKEN environment variable is not set.")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(CallbackQueryHandler(handle_choice))
    app.run_polling()


if __name__ == "__main__":
    main()
