# Photo HD Editor Bot — সেটআপ নির্দেশনা

Telegram bot: **Photo HD Editor Bot** — https://t.me/PhotoHDEditorBot

ছবি পাঠালে bot জিজ্ঞেস করবে কী করতে চাও: HD, Background Blur, না দুটোই। তারপর এডিট করা ছবি ফেরত দেবে।

## চালাতে যা লাগবে

1. Python 3.10+ আর pip আছে এমন একটা সার্ভার/কম্পিউটার।
2. BotFather থেকে bot-এর token (তোমার BotFather চ্যাটেই আছে — কাউকে দিও না)।
3. এই ফোল্ডারের ফাইলগুলো সার্ভারে নাও।

## সেটআপ

## ফোনে চালানো (Termux, polling bot)

```bash
pip install -r requirements.txt
export BOT_TOKEN="তোমার-টোকেন-এখানে"
python bot.py
```

## ফ্রি সার্ভারে চালানো (Render + UptimeRobot, webhook bot)

1. Render-এ (render.com) ফ্রি অ্যাকাউন্ট খুলে এই ফোল্ডারের কোড দিয়ে একটা **Web Service** বানাও (Blueprint হিসেবে `render.yaml` ব্যবহার করতে পারো)।
2. Render-এ এই দুটো Environment Variable দাও:
   - `BOT_TOKEN` = তোমার bot-এর token (BotFather থেকে)
   - `WEBHOOK_URL` = `https://তোমার-app.onrender.com/webhook`
3. UptimeRobot-এ (uptimerobot.com) ফ্রি অ্যাকাউন্ট খুলে একটা **HTTP(s) monitor** বানাও, URL: `https://তোমার-app.onrender.com/` — প্রতি ৫ মিনিটে ping দেবে, তাতে Render ঘুমাবে না আর bot চালু থাকবে।

প্রথমবার চালালে `rembg` ব্যাকগ্রাউন্ড blur-এর মডেল (~170MB) ডাউনলোড করবে, তাই প্রথম ছবিতে একটু সময় লাগবে।

## নোট

- Token কখনো কোডে লিখবে না, শুধু `BOT_TOKEN` environment variable-এ দেবে।
- Bot চালু রাখতে সার্ভারটা ২৪ ঘণ্টা চালু থাকতে হবে (screen / systemd / PM2 দিয়ে চালাতে পারো)।
- Background blur না পারলে bot শুধু HD করে ছবি ফেরত দেবে।
