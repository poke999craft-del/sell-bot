# ============================================================
#  Nexora / Gemini Shop Bot — Multi-Language & Supabase Edition
#  Languages: Bangla, English, Hindi, Malay, Arabic, Urdu (PK)
#  Native Full Green (In Stock) & Full Red (Out of Stock) Buttons
#  Run: python bot.py
# ============================================================
import os
import re
import hmac
import hashlib
import time
import html
import sqlite3
import logging
import uuid
import json
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException
from apscheduler.schedulers.background import BackgroundScheduler

# ---------------- CONFIG ----------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "")  # set your bot token here or via BOT_TOKEN env var
ADMIN_ID = int(os.getenv("ADMIN_ID", "7930734250"))

# Supabase Cloud Config (Persistent Database & Auto-Recovery)
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()

# Mandatory Force-Join Channels (Both Strictly Enforced!)
CHANNEL_1_URL = "https://t.me/DARK67HACK"
CHANNEL_1_ID = "@DARK67HACK"

CHANNEL_2_URL = "https://t.me/DARK67HACK"
CHANNEL_2_ID = "@DARK67HACK"

# Stock Alert & Purchase Update Channels
STOCK_CHANNEL_ID = "@DARK67HACK"
PURCHASE_CHANNEL_ID = "@DARK67HACK"

SUPPORT = "@OWNER_MMT"
DB_PATH = Path("bot.db")

# Pandora Digital Reseller API Config
PANDORA_API_BASE = "https://api.pandoradigital.shop"
DEFAULT_PANDORA_API_KEY = ""  # set your own Pandora API key here (admin can also set it in-bot)

# USDT TRC20 Official Contract Address
TRC20_USDT_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("shopbot")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
BOT_USERNAME = ""

_RATE_CACHE = {"rate": 122.0, "ts": 0.0, "source": "Market Default", "updated_at": ""}

# ============================================================
#  6-LANGUAGE TRANSLATION SYSTEM (BN, EN, HI, MS, AR, UR)
# ============================================================
SUPPORTED_LANGS = {
    "bn": "🇧🇩 বাংলা",
    "en": "🇬🇧 English",
    "hi": "🇮🇳 हिन्दी",
    "ms": "🇲🇾 Bahasa Melayu",
    "ar": "🇸🇦 العربية",
    "ur": "🇵🇰 اردو (Pakistan)",
}

TR = {
    "bn": {
        "btn_shop": "🛒 শপ",
        "btn_orders": "📦 আমার অর্ডার",
        "btn_wallet": "💰 ওয়ালেট",
        "btn_chat": "💬 লাইভ চ্যাট",
        "btn_support": "🎫 সাপোর্ট",
        "btn_about": "ℹ️ সম্পর্কে",
        "btn_lang": "🌐 ভাষা",
        "btn_add_bal": "💳 ব্যালেন্স যোগ করুন",
        "btn_back_main": "⬅️ মেইন মেনু",
        "btn_back_wallet": "⬅️ ওয়ালেটে ফিরুন",
        "btn_back_shop": "⬅️ শপে ফিরুন",
        "btn_back_cats": "📁 ক্যাটাগরিতে ফিরুন",
        "btn_cancel": "❌ বাতিল",
        "btn_verify": "✅ মেম্বারশিপ ভেরিফাই করুন",
        "btn_join_ch1": "📢 জয়েন করুন (@DARK67HACK)",
        "btn_join_ch2": "🔔 জয়েন করুন (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>অ্যাক্সেস সীমাবদ্ধ — দুইটি চ্যানেলে জয়েন করুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "বটটি ব্যবহার করতে অবশ্যই নিচের <b>দুইটি চ্যানেলেই</b> জয়েন থাকতে হবে:\n\n"
            "1️⃣ <b>@DARK67HACK</b> (স্টক ও অফার)\n"
            "2️⃣ <b>@DARK67HACK</b> (লাইভ পার্চেস আপডেট)\n\n"
            "দুইটি চ্যানেলে জয়েন করার পর নিচে <b>✅ মেম্বারশিপ ভেরিফাই করুন</b> বাটনে ক্লিক করুন 👇"
        ),
        "verify_fail": "❌ আপনি এখনো @DARK67HACK এবং @DARK67HACK দুইটি চ্যানেলে জয়েন করেননি!",
        "verified_ok": "✅ <b>ভেরিফিকেশন সম্পন্ন হয়েছে!</b>",
        "main_menu": (
            "👋 <b>স্বাগতম, {name}!</b>\n"
            "🌐 <b>{total_u:,} মোট ব্যবহারকারী</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>NEXORA AI ও ডিজিটাল স্টোর</b> — ইনস্ট্যান্ট অটো ডেলিভারি\n\n"
            "🆔 <b>আপনার আইডি:</b> <code>{uid}</code>\n"
            "💰 <b>ওয়ালেট ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>সবুজ বাটন = স্টকে আছে | লাল বাটন = স্টক শেষ</i>\n"
            "👇 <b>নিচ থেকে একটি অপশন বেছে নিন:</b>"
        ),
        "shop_header": (
            "🛒 <b>সকল ক্যাটাগরি ও লাইভ স্টক</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>সবুজ বাটন = স্টকে আছে | লাল বাটন = স্টক শেষ</i>\n\n"
            "যেকোনো ক্যাটাগরিতে ক্লিক করে অর্ডার করুন 👇"
        ),
        "cat_header": (
            "📁 <b>ক্যাটাগরি: {cat}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 <i>মোট প্রোডাক্ট: {count}</i>\n\n"
            "যেকোনো প্রোডাক্টে ক্লিক করে কিনুন 👇"
        ),
        "stock_in": "স্টকে আছে ({stk})",
        "stock_out": "স্টক শেষ (0)",
        "unit_price": "প্রতিটির দাম",
        "qty_lbl": "পরিমাণ",
        "total_price": "মোট দাম",
        "your_bal": "আপনার ব্যালেন্স",
        "buy_tip": "💡 <i>ওয়ালেট ব্যালেন্স দিয়ে কিনতে নিচের সবুজ Buy Now বাটনে ক্লিক করুন:</i>",
        "buy_btn": "🛒 এখনই কিনুন (ওয়ালেট • x{qty})",
        "oos_btn": "স্টক শেষ (@DARK67HACK দেখুন)",
        "oos_alert": "এই প্রোডাক্টটির স্টক বর্তমানে শেষ! নতুন স্টক আসলে @DARK67HACK চ্যানেলে জানানো হবে।",
        "ask_admin": "💬 এডমিনকে জিজ্ঞাসা করুন (লাইভ চ্যাট)",
        "wallet_view": (
            "💰 <b>আপনার শপ ওয়ালেট ও ব্যালেন্স</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>নাম:</b> {name}\n"
            "🆔 <b>আইডি:</b> <code>{uid}</code>\n"
            "💵 <b>ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>মোট অর্ডার:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>TRC20 / Binance অটো-ভেরিফাই অথবা বিকাশ/নগদ সেন্ড মানির মাধ্যমে ব্যালেন্স যোগ করুন!</i>"
        ),
        "dep_menu": (
            "💳 <b>ওয়ালেটে ব্যালেন্স ডিপোজিট করুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>আজকের মার্কেট USDT দাম:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            "📊 <i>সোর্স: {src}</i>\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> অটোমেটিক ভেরিফাই সিস্টেম\n"
            "🔹 <b>bKash / Nagad:</b> অবশ্যই <b>Send Money</b> করতে হবে\n"
            f"⚠️ ডিপোজিট সংক্রান্ত কোনো সমস্যা হলে তাৎক্ষণিক {SUPPORT} এর সাথে যোগাযোগ করুন।\n\n"
            "👇 <b>পেমেন্ট মেথড সিলেক্ট করুন:</b>"
        ),
        "insuff_bal": (
            "❌ <b>পর্যাপ্ত ব্যালেন্স নেই</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "💵 <b>মোট প্রয়োজন:</b> <code>${total:.2f} USDT</code>\n"
            "💰 <b>আপনার ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n\n"
            "👉 প্রথমে আপনার ওয়ালেটে ব্যালেন্স ডিপোজিট করুন:"
        ),
        "no_orders": "📦 <b>আমার অর্ডারসমূহ</b>\n━━━━━━━━━━━━━━━━━━━━\n\nআপনি এখনো কোনো অর্ডার করেননি।",
        "orders_history": "📦 <b>অর্ডার হিস্ট্রি</b>\n━━━━━━━━━━━━━━━━━━━━\nবিস্তারিত দেখতে নিচের অর্ডারে ক্লিক করুন 👇",
        "live_chat_on": (
            "💬 <b>এডমিনের সাথে লাইভ চ্যাট চালু হয়েছে!</b>\n"
            "📌 <b>বিষয়:</b> <i>{ctx}</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "✍️ আপনার মেসেজ বা স্ক্রিনশট এখানে পাঠান, সরাসরি এডমিনের কাছে যাবে।"
        ),
        "live_chat_end_btn": "🔚 লাইভ চ্যাট শেষ করুন",
        "live_chat_ended": "🔚 <b>লাইভ চ্যাট শেষ হয়েছে।</b>",
        "live_chat_sent": "✅ <i>এডমিনের কাছে পাঠানো হয়েছে! (আরো লিখতে পারেন বা শেষ করতে /cancel দিন)</i>",
        "lang_saved": "✅ <b>ভাষা বাংলায় সেট করা হয়েছে!</b>",
        "support_msg": f"🎫 <b>সাপোর্ট সেন্টার</b>\n━━━━━━━━━━━━━━━━━━━━\n\nযেকোনো সমস্যায় লাইভ চ্যাট করুন অথবা {SUPPORT} এর সাথে যোগাযোগ করুন:",
        "about_msg": (
            "ℹ️ <b>NEXORA AI স্টোর সম্পর্কে</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "⚡ ইনস্ট্যান্ট অটোমেটেড API ডেলিভারি\n"
            "📢 লাইভ স্টক এলার্ট: @DARK67HACK\n"
            "🎉 লাইভ পার্চেস: @DARK67HACK\n"
            f"🎫 সাপোর্ট: {SUPPORT}"
        ),
    },
    "en": {
        "btn_shop": "🛒 Shop",
        "btn_orders": "📦 My Orders",
        "btn_wallet": "💰 Wallet",
        "btn_chat": "💬 Live Chat",
        "btn_support": "🎫 Support",
        "btn_about": "ℹ️ About",
        "btn_lang": "🌐 Language",
        "btn_add_bal": "💳 Add Balance / Deposit",
        "btn_back_main": "⬅️ Main Menu",
        "btn_back_wallet": "⬅️ Back to Wallet",
        "btn_back_shop": "⬅️ Back to Shop",
        "btn_back_cats": "📁 Back to Categories",
        "btn_cancel": "❌ Cancel",
        "btn_verify": "✅ Verify Membership",
        "btn_join_ch1": "📢 Join Stock & AI (@DARK67HACK)",
        "btn_join_ch2": "🔔 Join Updates (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>Access Restricted — Join Both Channels</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "To use this bot, you MUST join <b>both channels</b> below:\n\n"
            "1️⃣ <b>@DARK67HACK</b> (Stock &amp; Offers)\n"
            "2️⃣ <b>@DARK67HACK</b> (Live Purchase Updates)\n\n"
            "After joining both, click <b>✅ Verify Membership</b> below 👇"
        ),
        "verify_fail": "❌ You haven't joined both @DARK67HACK and @DARK67HACK yet!",
        "verified_ok": "✅ <b>Verified Successfully!</b>",
        "main_menu": (
            "👋 <b>Welcome, {name}!</b>\n"
            "🌐 <b>{total_u:,} total users</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>NEXORA AI &amp; Digital Store</b> — Instant Auto Delivery\n\n"
            "🆔 <b>Your ID:</b> <code>{uid}</code>\n"
            "💰 <b>Wallet Balance:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>Daily Market Rate:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>Green Button = In Stock | Red Button = Out of Stock</i>\n"
            "👇 <b>Choose an option below:</b>"
        ),
        "shop_header": (
            "🛒 <b>Available Categories &amp; Live Stock</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Green Button = In Stock | Red Button = Out of Stock</i>\n\n"
            "Tap any category to order 👇"
        ),
        "cat_header": (
            "📁 <b>Category: {cat}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "📦 <i>Offers: {count}</i>\n\n"
            "Tap any product to buy 👇"
        ),
        "stock_in": "In Stock ({stk})",
        "stock_out": "Out of Stock (0)",
        "unit_price": "Unit Price",
        "qty_lbl": "Quantity",
        "total_price": "Total Price",
        "your_bal": "Your Balance",
        "buy_tip": "💡 <i>Click the green Buy Now button below to purchase with your Wallet Balance:</i>",
        "buy_btn": "🛒 Buy Now (Wallet • x{qty})",
        "oos_btn": "Out of Stock (Check @DARK67HACK)",
        "oos_alert": "This product is currently out of stock! Restocks are announced in @DARK67HACK.",
        "ask_admin": "💬 Ask Admin (Live Chat)",
        "wallet_view": (
            "💰 <b>Your Shop Wallet &amp; Balance</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>Name:</b> {name}\n"
            "🆔 <b>User ID:</b> <code>{uid}</code>\n"
            "💵 <b>Available Balance:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>Total Orders:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>Daily Market Rate:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>Top up via TRC20 / Binance Auto-Verify or bKash/Nagad Send Money!</i>"
        ),
        "dep_menu": (
            "💳 <b>Deposit Funds to Wallet</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>Today's Market USDT Price:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            "📊 <i>Source: {src}</i>\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> Auto-Verified System\n"
            "🔹 <b>bKash / Nagad:</b> Must use <b>Send Money</b>\n"
            f"⚠️ For any bKash/Nagad deposit issue, contact {SUPPORT} immediately.\n\n"
            "👇 <b>Select a payment method:</b>"
        ),
        "insuff_bal": (
            "❌ <b>Insufficient Wallet Balance</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "💵 <b>Order Total:</b> <code>${total:.2f} USDT</code>\n"
            "💰 <b>Your Balance:</b> <code>${bal:.2f} USDT</code>\n\n"
            "👉 Please deposit funds into your wallet first:"
        ),
        "no_orders": "📦 <b>My Orders</b>\n━━━━━━━━━━━━━━━━━━━━\n\nYou haven't placed any orders yet.",
        "orders_history": "📦 <b>My Orders History</b>\n━━━━━━━━━━━━━━━━━━━━\nTap an order below to view credentials 👇",
        "live_chat_on": (
            "💬 <b>Live Chat Connected with Admin!</b>\n"
            "📌 <b>Topic:</b> <i>{ctx}</i>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "✍️ Send your message or screenshot here, it goes straight to the Admin."
        ),
        "live_chat_end_btn": "🔚 End Live Chat",
        "live_chat_ended": "🔚 <b>Live Chat Ended.</b>",
        "live_chat_sent": "✅ <i>Sent to Admin! (Keep typing or send /cancel to end)</i>",
        "lang_saved": "✅ <b>Language set to English!</b>",
        "support_msg": f"🎫 <b>Support Center</b>\n━━━━━━━━━━━━━━━━━━━━\n\nStart Live Chat or contact {SUPPORT}:",
        "about_msg": (
            "ℹ️ <b>About NEXORA AI Store</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "⚡ Instant Automated API Delivery\n"
            "📢 Live Stock Alerts: @DARK67HACK\n"
            "🎉 Live Purchases: @DARK67HACK\n"
            f"🎫 Support: {SUPPORT}"
        ),
    },
    "hi": {
        "btn_shop": "🛒 शॉप",
        "btn_orders": "📦 मेरे ऑर्डर",
        "btn_wallet": "💰 वॉलेट",
        "btn_chat": "💬 लाइव चैट",
        "btn_support": "🎫 सहायता",
        "btn_about": "ℹ️ जानकारी",
        "btn_lang": "🌐 भाषा",
        "btn_add_bal": "💳 बैलेंस जोड़ें",
        "btn_back_main": "⬅️ मुख्य मेनू",
        "btn_back_wallet": "⬅️ वॉलेट पर जाएं",
        "btn_back_shop": "⬅️ शॉप पर जाएं",
        "btn_back_cats": "📁 कैटेगरी पर जाएं",
        "btn_cancel": "❌ रद्द करें",
        "btn_verify": "✅ मेंबरशिप वेरिफाई करें",
        "btn_join_ch1": "📢 जॉइन करें (@DARK67HACK)",
        "btn_join_ch2": "🔔 जॉइन करें (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>एक्सेस प्रतिबंधित — दोनों चैनल जॉइन करें</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "इस बॉट का उपयोग करने के लिए आपको नीचे दिए गए <b>दोनों चैनलों</b> को जॉइन करना होगा:\n\n"
            "1️⃣ <b>@DARK67HACK</b>\n"
            "2️⃣ <b>@DARK67HACK</b>\n\n"
            "जॉइन करने के बाद <b>✅ मेंबरशिप वेरिफाई करें</b> दबाएं 👇"
        ),
        "verify_fail": "❌ आपने अभी तक @DARK67HACK और @DARK67HACK दोनों जॉइन नहीं किए हैं!",
        "verified_ok": "✅ <b>वेरिफिकेशन सफल!</b>",
        "main_menu": (
            "👋 <b>स्वागत है, {name}!</b>\n"
            "🌐 <b>{total_u:,} कुल उपयोगकर्ता</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>NEXORA AI &amp; डिजिटल स्टोर</b> — इंस्टेंट ऑटो डिलीवरी\n\n"
            "🆔 <b>आपकी आईडी:</b> <code>{uid}</code>\n"
            "💰 <b>वॉलेट बैलेंस:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>आज का मार्केट रेट:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>हरा बटन = स्टॉक उपलब्ध | लाल बटन = स्टॉक समाप्त</i>\n"
            "👇 <b>नीचे एक विकल्प चुनें:</b>"
        ),
        "shop_header": "🛒 <b>सभी कैटेगरी और लाइव स्टॉक</b>\n━━━━━━━━━━━━━━━━━━━━\nखरीदने के लिए कैटेगरी चुनें 👇",
        "cat_header": "📁 <b>कैटेगरी: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <i>उत्पाद: {count}</i>\n\nखरीदने के लिए क्लिक करें 👇",
        "stock_in": "स्टॉक में ({stk})",
        "stock_out": "स्टॉक समाप्त (0)",
        "unit_price": "कीमत",
        "qty_lbl": "मात्रा",
        "total_price": "कुल कीमत",
        "your_bal": "आपका बैलेंस",
        "buy_tip": "💡 <i>वॉलेट से खरीदने के लिए नीचे हरे Buy Now बटन पर क्लिक करें:</i>",
        "buy_btn": "🛒 अभी खरीदें (वॉलेट • x{qty})",
        "oos_btn": "स्टॉक समाप्त (@DARK67HACK देखें)",
        "oos_alert": "यह उत्पाद अभी स्टॉक में नहीं है! नया स्टॉक आने पर @DARK67HACK पर बताया जाएगा।",
        "ask_admin": "💬 एडमिन से पूछें (लाइव चैट)",
        "wallet_view": (
            "💰 <b>आपका वॉलेट और बैलेंस</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>नाम:</b> {name}\n"
            "🆔 <b>आईडी:</b> <code>{uid}</code>\n"
            "💵 <b>बैलेंस:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>कुल ऑर्डर:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>आज का मार्केट रेट:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>"
        ),
        "dep_menu": (
            "💳 <b>वॉलेट में बैलेंस डिपॉजिट करें</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>वर्तमान USDT रेट:</b> <code>1 USDT = ৳{rate:.2f} BDT</code> ({src})\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> ऑटो-वेरिफाई\n"
            f"⚠️ किसी भी समस्या के लिए {SUPPORT} से संपर्क करें।\n\n"
            "👇 <b>पेमेंट मेथड चुनें:</b>"
        ),
        "insuff_bal": "❌ <b>अपर्याप्त बैलेंस</b>\n━━━━━━━━━━━━━━━━━━━━\n💵 आवश्यक: <code>${total:.2f}</code> | आपका बैलेंस: <code>${bal:.2f}</code>\n\nपहले वॉलेट में बैलेंस जोड़ें:",
        "no_orders": "📦 <b>मेरे ऑर्डर</b>\n━━━━━━━━━━━━━━━━━━━━\nआपने अभी तक कोई ऑर्डर नहीं किया है।",
        "orders_history": "📦 <b>ऑर्डर हिस्ट्री</b>\n━━━━━━━━━━━━━━━━━━━━\nविवरण देखने के लिए क्लिक करें 👇",
        "live_chat_on": "💬 <b>एडमिन के साथ लाइव चैट शुरू!</b>\n📌 <b>विषय:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n✍️ अपना संदेश या स्क्रीनशॉट भेजें:",
        "live_chat_end_btn": "🔚 चैट समाप्त करें",
        "live_chat_ended": "🔚 <b>लाइव चैट समाप्त।</b>",
        "live_chat_sent": "✅ <i>एडमिन को भेज दिया गया!</i>",
        "lang_saved": "✅ <b>भाषा हिन्दी सेट हो गई है!</b>",
        "support_msg": f"🎫 <b>सहायता केंद्र</b>\n━━━━━━━━━━━━━━━━━━━━\nलाइव चैट करें या {SUPPORT} से संपर्क करें:",
        "about_msg": f"ℹ️ <b>NEXORA AI स्टोर</b>\n⚡ इंस्टेंट API डिलीवरी\n📢 @DARK67HACK | 🎉 @DARK67HACK\n🎫 {SUPPORT}",
    },
    "ms": {
        "btn_shop": "🛒 Kedai",
        "btn_orders": "📦 Pesanan Saya",
        "btn_wallet": "💰 Dompet",
        "btn_chat": "💬 Sembang Langsung",
        "btn_support": "🎫 Bantuan",
        "btn_about": "ℹ️ Info",
        "btn_lang": "🌐 Bahasa",
        "btn_add_bal": "💳 Tambah Baki",
        "btn_back_main": "⬅️ Menu Utama",
        "btn_back_wallet": "⬅️ Kembali ke Dompet",
        "btn_back_shop": "⬅️ Kembali ke Kedai",
        "btn_back_cats": "📁 Kembali ke Kategori",
        "btn_cancel": "❌ Batal",
        "btn_verify": "✅ Sahkan Keahlian",
        "btn_join_ch1": "📢 Sertai (@DARK67HACK)",
        "btn_join_ch2": "🔔 Sertai (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>Akses Terhad — Sertai Kedua-dua Saluran</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Untuk menggunakan bot ini, anda mesti menyertai <b>kedua-dua saluran</b>:\n\n"
            "1️⃣ <b>@DARK67HACK</b>\n"
            "2️⃣ <b>@DARK67HACK</b>\n\n"
            "Selepas menyertai, tekan <b>✅ Sahkan Keahlian</b> 👇"
        ),
        "verify_fail": "❌ Anda belum menyertai @DARK67HACK dan @DARK67HACK!",
        "verified_ok": "✅ <b>Berjaya Disahkan!</b>",
        "main_menu": (
            "👋 <b>Selamat datang, {name}!</b>\n"
            "🌐 <b>{total_u:,} jumlah pengguna</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>NEXORA AI &amp; Kedai Digital</b> — Penghantaran Automatik\n\n"
            "🆔 <b>ID Anda:</b> <code>{uid}</code>\n"
            "💰 <b>Baki Dompet:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>Kadar Pasaran Harian:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>Hijau = Ada Stok | Merah = Habis Stok</i>\n"
            "👇 <b>Pilih menu di bawah:</b>"
        ),
        "shop_header": "🛒 <b>Kategori &amp; Stok Langsung</b>\n━━━━━━━━━━━━━━━━━━━━\nPilih kategori di bawah 👇",
        "cat_header": "📁 <b>Kategori: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <i>Produk: {count}</i>\n\nTekan produk untuk beli 👇",
        "stock_in": "Ada Stok ({stk})",
        "stock_out": "Habis Stok (0)",
        "unit_price": "Harga Seunit",
        "qty_lbl": "Kuantiti",
        "total_price": "Jumlah Harga",
        "your_bal": "Baki Anda",
        "buy_tip": "💡 <i>Tekan butang hijau di bawah untuk membeli menggunakan Baki Dompet:</i>",
        "buy_btn": "🛒 Beli Sekarang (Dompet • x{qty})",
        "oos_btn": "Habis Stok (Semak @DARK67HACK)",
        "oos_alert": "Stok produk ini telah habis! Stok baharu akan diumumkan di @DARK67HACK.",
        "ask_admin": "💬 Tanya Admin (Live Chat)",
        "wallet_view": (
            "💰 <b>Dompet &amp; Baki Anda</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>Nama:</b> {name}\n"
            "🆔 <b>ID:</b> <code>{uid}</code>\n"
            "💵 <b>Baki:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>Jumlah Pesanan:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>Kadar Semasa:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>"
        ),
        "dep_menu": (
            "💳 <b>Deposit Baki ke Dompet</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>Harga Pasaran USDT:</b> <code>1 USDT = ৳{rate:.2f} BDT</code> ({src})\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> Pengesahan Automatik\n"
            f"⚠️ Jika ada masalah deposit, hubungi {SUPPORT} segera.\n\n"
            "👇 <b>Pilih kaedah pembayaran:</b>"
        ),
        "insuff_bal": "❌ <b>Baki Tidak Mencukupi</b>\n━━━━━━━━━━━━━━━━━━━━\n💵 Diperlukan: <code>${total:.2f}</code> | Baki Anda: <code>${bal:.2f}</code>\n\nSila tambah baki dahulu:",
        "no_orders": "📦 <b>Pesanan Saya</b>\n━━━━━━━━━━━━━━━━━━━━\nAnda belum membuat sebarang pesanan.",
        "orders_history": "📦 <b>Sejarah Pesanan</b>\n━━━━━━━━━━━━━━━━━━━━\nTekan pesanan untuk butiran 👇",
        "live_chat_on": "💬 <b>Sembang Langsung dengan Admin!</b>\n📌 <b>Topik:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n✍️ Hantar mesej atau tangkap layar anda di sini:",
        "live_chat_end_btn": "🔚 Tamat Sembang",
        "live_chat_ended": "🔚 <b>Sembang Langsung Tamat.</b>",
        "live_chat_sent": "✅ <i>Dihantar kepada Admin!</i>",
        "lang_saved": "✅ <b>Bahasa ditetapkan ke Bahasa Melayu!</b>",
        "support_msg": f"🎫 <b>Pusat Bantuan</b>\n━━━━━━━━━━━━━━━━━━━━\nMulakan Sembang Langsung atau hubungi {SUPPORT}:",
        "about_msg": f"ℹ️ <b>Tentang NEXORA AI Store</b>\n⚡ Penghantaran API Automatik\n📢 @DARK67HACK | 🎉 @DARK67HACK\n🎫 {SUPPORT}",
    },
    "ar": {
        "btn_shop": "🛒 المتجر",
        "btn_orders": "📦 طلباتي",
        "btn_wallet": "💰 المحفظة",
        "btn_chat": "💬 محادثة مباشرة",
        "btn_support": "🎫 الدعم",
        "btn_about": "ℹ️ حول",
        "btn_lang": "🌐 اللغة",
        "btn_add_bal": "💳 شحن الرصيد",
        "btn_back_main": "⬅️ القائمة الرئيسية",
        "btn_back_wallet": "⬅️ العودة للمحفظة",
        "btn_back_shop": "⬅️ العودة للمتجر",
        "btn_back_cats": "📁 العودة للأقسام",
        "btn_cancel": "❌ إلغاء",
        "btn_verify": "✅ تحقق من الاشتراك",
        "btn_join_ch1": "📢 اشترك (@DARK67HACK)",
        "btn_join_ch2": "🔔 اشترك (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>الوصول مقيد — اشترك في القناتين</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "لاستخدام البوت يجب الاشتراك في <b>كلتا القناتين</b>:\n\n"
            "1️⃣ <b>@DARK67HACK</b>\n"
            "2️⃣ <b>@DARK67HACK</b>\n\n"
            "بعد الاشتراك اضغط <b>✅ تحقق من الاشتراك</b> 👇"
        ),
        "verify_fail": "❌ لم تشترك في @DARK67HACK و @DARK67HACK بعد!",
        "verified_ok": "✅ <b>تم التحقق بنجاح!</b>",
        "main_menu": (
            "👋 <b>أهلاً بك، {name}!</b>\n"
            "🌐 <b>{total_u:,} مستخدم</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>متجر NEXORA AI</b> — تسليم فوري تلقائي\n\n"
            "🆔 <b>معرفك:</b> <code>{uid}</code>\n"
            "💰 <b>رصيد المحفظة:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>السعر اليومي المباشر:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>الأخضر = متوفر | الأحمر = نفذت الكمية</i>\n"
            "👇 <b>اختر من القائمة:</b>"
        ),
        "shop_header": "🛒 <b>الأقسام والمخزون المباشر</b>\n━━━━━━━━━━━━━━━━━━━━\nاختر قسماً للطلب 👇",
        "cat_header": "📁 <b>القسم: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <i>المنتجات: {count}</i>\n\nاضغط على المنتج للشراء 👇",
        "stock_in": "متوفر ({stk})",
        "stock_out": "نفذ المخزون (0)",
        "unit_price": "سعر الوحدة",
        "qty_lbl": "الكمية",
        "total_price": "الإجمالي",
        "your_bal": "رصيدك",
        "buy_tip": "💡 <i>اضغط على الزر الأخضر للشراء من رصيد المحفظة:</i>",
        "buy_btn": "🛒 شراء الآن (المحفظة • x{qty})",
        "oos_btn": "نفذ المخزون (@DARK67HACK)",
        "oos_alert": "نفذت كمية هذا المنتج حالياً! تابع @DARK67HACK عند التوفر.",
        "ask_admin": "💬 اسأل الإدارة (محادثة مباشرة)",
        "wallet_view": (
            "💰 <b>محفظتك ورصيدك</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>الاسم:</b> {name}\n"
            "🆔 <b>المعرف:</b> <code>{uid}</code>\n"
            "💵 <b>الرصيد:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>الطلبات:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>سعر السوق:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>"
        ),
        "dep_menu": (
            "💳 <b>إيداع رصيد في المحفظة</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>سعر USDT الحالي:</b> <code>1 USDT = ৳{rate:.2f} BDT</code> ({src})\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> تحقق تلقائي\n"
            f"⚠️ لأي مشكلة تواصل مع {SUPPORT} فوراً.\n\n"
            "👇 <b>اختر طريقة الدفع:</b>"
        ),
        "insuff_bal": "❌ <b>الرصيد غير كافٍ</b>\n━━━━━━━━━━━━━━━━━━━━\n💵 المطلوب: <code>${total:.2f}</code> | رصيدك: <code>${bal:.2f}</code>\n\nيرجى شحن الرصيد أولاً:",
        "no_orders": "📦 <b>طلباتي</b>\n━━━━━━━━━━━━━━━━━━━━\nلم تقم بأي طلب بعد.",
        "orders_history": "📦 <b>سجل الطلبات</b>\n━━━━━━━━━━━━━━━━━━━━\nاضغط لعرض التفاصيل 👇",
        "live_chat_on": "💬 <b>تم الاتصال بالمحادثة المباشرة مع الإدارة!</b>\n📌 <b>الموضوع:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n✍️ أرسل رسالتك أو الصورة هنا:",
        "live_chat_end_btn": "🔚 إنهاء المحادثة",
        "live_chat_ended": "🔚 <b>تم إنهاء المحادثة.</b>",
        "live_chat_sent": "✅ <i>تم الإرسال للإدارة!</i>",
        "lang_saved": "✅ <b>تم تعيين اللغة إلى العربية!</b>",
        "support_msg": f"🎫 <b>مركز الدعم</b>\n━━━━━━━━━━━━━━━━━━━━\nابدأ محادثة مباشرة أو تواصل مع {SUPPORT}:",
        "about_msg": f"ℹ️ <b>حول متجر NEXORA AI</b>\n⚡ تسليم تلقائي فوري\n📢 @DARK67HACK | 🎉 @DARK67HACK\n🎫 {SUPPORT}",
    },
    "ur": {
        "btn_shop": "🛒 شاپ",
        "btn_orders": "📦 میرے آرڈرز",
        "btn_wallet": "💰 والٹ",
        "btn_chat": "💬 لائیو چیٹ",
        "btn_support": "🎫 سپورٹ",
        "btn_about": "ℹ️ معلومات",
        "btn_lang": "🌐 زبان",
        "btn_add_bal": "💳 بیلنس شامل کریں",
        "btn_back_main": "⬅️ مین مینو",
        "btn_back_wallet": "⬅️ والٹ پر جائیں",
        "btn_back_shop": "⬅️ شاپ پر جائیں",
        "btn_back_cats": "📁 کیٹیگریز پر جائیں",
        "btn_cancel": "❌ منسوخ کریں",
        "btn_verify": "✅ ممبرشپ ویریفائی کریں",
        "btn_join_ch1": "📢 جوائن کریں (@DARK67HACK)",
        "btn_join_ch2": "🔔 جوائن کریں (@DARK67HACK)",
        "force_join": (
            "🛡️ <b>رسائی محدود ہے — دونوں چینلز جوائن کریں</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "بوٹ استعمال کرنے کے لیے نیچے دیے گئے <b>دونوں چینلز</b> جوائن کرنا ضروری ہے:\n\n"
            "1️⃣ <b>@DARK67HACK</b>\n"
            "2️⃣ <b>@DARK67HACK</b>\n\n"
            "جوائن کرنے کے بعد <b>✅ ممبرشپ ویریفائی کریں</b> پر کلک کریں 👇"
        ),
        "verify_fail": "❌ آپ نے ابھی تک @DARK67HACK اور @DARK67HACK دونوں جوائن نہیں کیے!",
        "verified_ok": "✅ <b>تصدیق مکمل ہو گئی!</b>",
        "main_menu": (
            "👋 <b>خوش آمدید، {name}!</b>\n"
            "🌐 <b>{total_u:,} کل صارفین</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🤖 <b>NEXORA AI اور ڈیجیٹل اسٹور</b> — فوری آٹو ڈیلیوری\n\n"
            "🆔 <b>آپ کی آئی ڈی:</b> <code>{uid}</code>\n"
            "💰 <b>والٹ بیلنس:</b> <code>${bal:.2f} USDT</code>\n"
            "💱 <b>آج کا مارکیٹ ریٹ:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "💡 <i>سبز بٹن = اسٹاک موجود | لال بٹن = اسٹاک ختم</i>\n"
            "👇 <b>نیچے سے آپشن منتخب کریں:</b>"
        ),
        "shop_header": "🛒 <b>تمام کیٹیگریز اور لائیو اسٹاک</b>\n━━━━━━━━━━━━━━━━━━━━\nخریدنے کے لیے کیٹیگری منتخب کریں 👇",
        "cat_header": "📁 <b>کیٹیگری: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <i>پروڈکٹس: {count}</i>\n\nخریدنے کے لیے کلک کریں 👇",
        "stock_in": "اسٹاک موجود ({stk})",
        "stock_out": "اسٹاک ختم (0)",
        "unit_price": "قیمت",
        "qty_lbl": "تعداد",
        "total_price": "کل قیمت",
        "your_bal": "آپ کا بیلنس",
        "buy_tip": "💡 <i>والٹ سے خریدنے کے لیے نیچے سبز Buy Now بٹن پر کلک کریں:</i>",
        "buy_btn": "🛒 ابھی خریدیں (والٹ • x{qty})",
        "oos_btn": "اسٹاک ختم (@DARK67HACK دیکھیں)",
        "oos_alert": "یہ پروڈکٹ فی الحال اسٹاک میں نہیں ہے! نیا اسٹاک آنے پر @DARK67HACK پر اطلاع دی جائے گی۔",
        "ask_admin": "💬 ایڈمن سے پوچھیں (لائیو چیٹ)",
        "wallet_view": (
            "💰 <b>آپ کا والٹ اور بیلنس</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "👤 <b>نام:</b> {name}\n"
            "🆔 <b>آئی ڈی:</b> <code>{uid}</code>\n"
            "💵 <b>بیلنس:</b> <code>${bal:.2f} USDT</code>\n"
            "📦 <b>کل آرڈرز:</b> <code>{orders_cnt}</code>\n"
            "💱 <b>لائیو ریٹ:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>"
        ),
        "dep_menu": (
            "💳 <b>والٹ میں بیلنس جمع کروائیں</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "💱 <b>موجودہ USDT ریٹ:</b> <code>1 USDT = ৳{rate:.2f} BDT</code> ({src})\n\n"
            "🔹 <b>TRC20 / Binance UID:</b> آٹو ویریفائی سسٹم\n"
            f"⚠️ کسی بھی مسئلے کے لیے فوری {SUPPORT} سے رابطہ کریں۔\n\n"
            "👇 <b>ادائیگی کا طریقہ منتخب کریں:</b>"
        ),
        "insuff_bal": "❌ <b>ناکافی بیلنس</b>\n━━━━━━━━━━━━━━━━━━━━\n💵 درکار رقم: <code>${total:.2f}</code> | آپ کا بیلنس: <code>${bal:.2f}</code>\n\nپہلے والٹ میں بیلنس جمع کروائیں:",
        "no_orders": "📦 <b>میرے آرڈرز</b>\n━━━━━━━━━━━━━━━━━━━━\nآپ نے ابھی تک کوئی آرڈر نہیں دیا۔",
        "orders_history": "📦 <b>آرڈر ہسٹری</b>\n━━━━━━━━━━━━━━━━━━━━\nتفصیل دیکھنے کے لیے کلک کریں 👇",
        "live_chat_on": "💬 <b>ایڈمن کے ساتھ لائیو چیٹ شروع!</b>\n📌 <b>موضوع:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n✍️ اپنا پیغام یا اسکرین شاٹ یہاں بھیجیں:",
        "live_chat_end_btn": "🔚 چیٹ ختم کریں",
        "live_chat_ended": "🔚 <b>لائیو چیٹ ختم ہو گئی۔</b>",
        "live_chat_sent": "✅ <i>ایڈمن کو بھیج دیا گیا!</i>",
        "lang_saved": "✅ <b>زبان اردو پر سیٹ کر دی گئی ہے!</b>",
        "support_msg": f"🎫 <b>سپورٹ سینٹر</b>\n━━━━━━━━━━━━━━━━━━━━\nلائیو چیٹ کریں یا {SUPPORT} سے رابطہ کریں:",
        "about_msg": f"ℹ️ <b>NEXORA AI اسٹور</b>\n⚡ فوری API ڈیلیوری\n📢 @DARK67HACK | 🎉 @DARK67HACK\n🎫 {SUPPORT}",
    },
}

BTN_ACTION_MAP = {}
for _lcode, _dict in TR.items():
    BTN_ACTION_MAP[_dict["btn_shop"]] = "shop"
    BTN_ACTION_MAP[_dict["btn_orders"]] = "orders"
    BTN_ACTION_MAP[_dict["btn_wallet"]] = "wallet"
    BTN_ACTION_MAP[_dict["btn_chat"]] = "chat"
    BTN_ACTION_MAP[_dict["btn_support"]] = "support"
    BTN_ACTION_MAP[_dict["btn_about"]] = "about"
    BTN_ACTION_MAP[_dict["btn_lang"]] = "lang"

MENU_BUTTON_TEXTS = set(BTN_ACTION_MAP.keys()) | {"/start", "/admin", "/cancel"}

def t(user_id: int, key: str, **kwargs) -> str:
    lang = get_user_lang(user_id) or "en"
    d = TR.get(lang, TR["en"])
    val = d.get(key, TR["en"].get(key, key))
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            return val
    return val

# ============================================================
#  NATIVE COLORED TELEGRAM BUTTONS (FULL GREEN / FULL RED)
# ============================================================
class StyledInlineButton(types.InlineKeyboardButton):
    def __init__(self, text, style=None, **kwargs):
        super().__init__(text=text, **kwargs)
        self.style = style

    def to_dict(self):
        d = super().to_dict()
        if self.style:
            d["style"] = self.style
        return d

    def to_json(self):
        return json.dumps(self.to_dict())

def make_stock_button(text: str, in_stock: bool, **kwargs) -> StyledInlineButton:
    return StyledInlineButton(text=text, style="success" if in_stock else "danger", **kwargs)

def safe_html(text) -> str:
    if text is None:
        return ""
    return html.escape(str(text))

def clean_product_title(title: str) -> str:
    if not title:
        return "Product"
    cleaned = re.sub(r"\s*/\s*\d+(\.\d+)?\s*USDT.*$", "", str(title), flags=re.IGNORECASE).strip()
    return cleaned or str(title).strip()

def clean_product_info(info_text: str) -> str:
    if not info_text:
        return ""
    lines = []
    for line in str(info_text).splitlines():
        if "💵" in line and "Price:" in line:
            continue
        lines.append(line)
    return "\n".join(lines).strip()

def mask_buyer_name(first_name: str, username: str = None) -> str:
    base = (first_name or username or "User").strip()
    if not base:
        return "U*"
    return f"{base[0].upper()}*"

def get_buy_deeplink(pid: int) -> str:
    uname = BOT_USERNAME or "bot"
    return f"https://t.me/{uname}?start=buy_{pid}"

def get_product_category(title: str, custom_folder: str = None, api_category: str = None) -> str:
    if custom_folder and str(custom_folder).strip():
        return str(custom_folder).strip()
    if api_category and str(api_category).strip():
        return str(api_category).strip()
    t_up = (title or "").upper()
    if "AUTODESK" in t_up or "AUTOCAD" in t_up or "MAYA" in t_up or "3DS" in t_up:
        return "🅰️ AUTODESK"
    if "CANVA" in t_up:
        return "🎨 CANVA"
    if "CAPCUT" in t_up:
        return "🎬 CAPCUT"
    if "CHATGPT" in t_up or "OPENAI" in t_up or "GPT" in t_up:
        return "🧠 CHATGPT"
    if "EMAIL" in t_up or "GMAIL" in t_up or "OUTLOOK" in t_up or "HOTMAIL" in t_up or "EDU MAIL" in t_up:
        return "✉️ EMAILS"
    if "GROK" in t_up or "XAI" in t_up:
        return "⚡ GROK"
    if "MICROSOFT" in t_up or "OFFICE" in t_up or "WINDOWS" in t_up or "COPILOT" in t_up:
        return "💻 MICROSOFT"
    if "CLAUDE" in t_up or "ANTHROPIC" in t_up:
        return "✳️ CLAUDE"
    if "COUPON" in t_up or "VOUCHER" in t_up or "PROMO" in t_up:
        return "🛍️ COUPONS"
    if any(k in t_up for k in ("GEMINI", "PERPLEXITY", "MUSE", "AI")):
        return "🤖 GEMINI / AI"
    if any(k in t_up for k in ("ADOBE", "EDITOR", "PDF", "ILOVEPDF")):
        return "🎨 ADOBE"
    if any(k in t_up for k in ("TELEGRAM", "NUMBER", "US NUMBER")):
        return "📱 TELEGRAM"
    if any(k in t_up for k in ("NOTION", "JETBRAINS", "MIRO", "WISPR")):
        return "⚙️ TOOLS & PANELS"
    if any(k in t_up for k in ("VPN", "NORD", "PROXY")):
        return "🔒 VPN & PROXY"
    if any(k in t_up for k in ("YOUTUBE", "STREAM", "PREMIUM", "NETFLIX", "SPOTIFY")):
        return "📺 STREAMING"
    return "📦 OTHERS"

# ============================================================
#  DATABASE CORE & SUPABASE CLOUD SYNC / RECOVERY
# ============================================================
def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30.0)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL;")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            username    TEXT,
            first_name  TEXT,
            joined_at   TEXT DEFAULT (datetime('now')),
            is_verified INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS products (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT NOT NULL,
            info_text   TEXT NOT NULL,
            active      INTEGER DEFAULT 1,
            created_at  TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS broadcast_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            sent_at    TEXT DEFAULT (datetime('now')),
            total      INTEGER,
            success    INTEGER,
            failed     INTEGER
        );
        """)
        con.commit()

def ensure_extended_schema():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS orders (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code      TEXT UNIQUE,
            user_id         INTEGER,
            product_id      INTEGER,
            api_product_id  TEXT,
            api_variant_id  TEXT,
            product_title   TEXT,
            quantity        INTEGER DEFAULT 1,
            price           REAL DEFAULT 0.0,
            api_unit_price  TEXT,
            payment_method  TEXT,
            screenshot_file TEXT,
            payment_note    TEXT,
            status          TEXT DEFAULT 'pending_approval',
            api_order_id    TEXT,
            delivery_data   TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            updated_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS settings (
            key             TEXT PRIMARY KEY,
            value           TEXT
        );
        CREATE TABLE IF NOT EXISTS payment_methods (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            details         TEXT NOT NULL,
            active          INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS deposit_requests (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER,
            amount          REAL,
            bdt_amount      REAL DEFAULT 0.0,
            usdt_rate       REAL DEFAULT 0.0,
            method_name     TEXT,
            tx_id           TEXT,
            screenshot_file TEXT,
            note            TEXT,
            status          TEXT DEFAULT 'pending',
            created_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS used_transactions (
            tx_id           TEXT PRIMARY KEY,
            method          TEXT,
            user_id         INTEGER,
            amount          REAL,
            created_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS user_sessions (
            user_id         INTEGER PRIMARY KEY,
            state_type      TEXT,
            payload_json    TEXT,
            updated_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS custom_folders (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT UNIQUE NOT NULL,
            sort_order      INTEGER DEFAULT 100,
            active          INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS live_chat_messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER,
            sender          TEXT,
            message_text    TEXT,
            created_at      TEXT DEFAULT (datetime('now'))
        );
        """)
        user_cols = [r["name"] for r in con.execute("PRAGMA table_info(users)").fetchall()]
        if "balance" not in user_cols:
            con.execute("ALTER TABLE users ADD COLUMN balance REAL DEFAULT 0.0")
        if "lang" not in user_cols:
            con.execute("ALTER TABLE users ADD COLUMN lang TEXT DEFAULT ''")

        prod_cols = [r["name"] for r in con.execute("PRAGMA table_info(products)").fetchall()]
        if "price" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN price REAL DEFAULT 1.0")
        if "api_product_id" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN api_product_id TEXT DEFAULT NULL")
        if "api_variant_id" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN api_variant_id TEXT DEFAULT NULL")
        if "api_base_price" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN api_base_price TEXT DEFAULT NULL")
        if "custom_markup" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN custom_markup REAL DEFAULT NULL")
        if "is_home" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN is_home INTEGER DEFAULT 0")
        if "folder_name" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN folder_name TEXT DEFAULT NULL")
        if "stock_display" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN stock_display TEXT DEFAULT NULL")
        if "stock_int" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN stock_int INTEGER DEFAULT 1")
        if "category_raw" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN category_raw TEXT DEFAULT NULL")

        dep_cols = [r["name"] for r in con.execute("PRAGMA table_info(deposit_requests)").fetchall()]
        if "bdt_amount" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN bdt_amount REAL DEFAULT 0.0")
        if "usdt_rate" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN usdt_rate REAL DEFAULT 0.0")
        if "tx_id" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN tx_id TEXT DEFAULT NULL")

        defaults = {
            "pandora_api_key": DEFAULT_PANDORA_API_KEY,
            "global_markup": "0.30",
            "out_of_stock_mode": "red",
            "direct_buy_deposit": "0",
            "trc20_wallet": "",
            "binance_uid": "",
            "binance_api_key": "",
            "binance_api_secret": "",
            "bkash_number": "017XXXXXXXX",
            "nagad_number": "017XXXXXXXX",
            "manual_usdt_bdt_rate": "0",
            "initial_seed_done": "0",
        }
        for k, v in defaults.items():
            row = con.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
            if not row:
                con.execute("INSERT INTO settings(key, value) VALUES(?,?)", (k, v))
        con.commit()

# ---------------- SUPABASE CLOUD SYNC & RECOVERY ----------------
SUPABASE_TABLES = [
    ("users", "user_id"),
    ("custom_folders", "id"),
    ("products", "id"),
    ("orders", "id"),
    ("deposit_requests", "id"),
    ("used_transactions", "tx_id"),
    ("settings", "key"),
    ("live_chat_messages", "id"),
]

def get_supabase_creds():
    url = SUPABASE_URL or get_setting("supabase_url", "").strip().rstrip("/")
    key = SUPABASE_KEY or get_setting("supabase_key", "").strip()
    return url, key

def supabase_is_configured() -> bool:
    u, k = get_supabase_creds()
    return bool(u and k)

def supabase_upsert_rows(table: str, conflict_col: str, rows: list):
    url_base, api_key = get_supabase_creds()
    if not url_base or not api_key or not rows:
        return True
    endpoint = f"{url_base}/rest/v1/{table}?on_conflict={conflict_col}"
    headers = {
        "apikey": api_key,
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    try:
        for i in range(0, len(rows), 200):
            chunk = rows[i:i + 200]
            req = urllib.request.Request(endpoint, data=json.dumps(chunk).encode("utf-8"), headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=20) as resp:
                resp.read()
        return True
    except Exception as e:
        log.warning(f"Supabase upsert failed ({table}): {e}")
        return False

def supabase_sync_row_by_pk(table: str, pk_col: str, pk_val):
    if not supabase_is_configured():
        return
    try:
        with db() as con:
            row = con.execute(f"SELECT * FROM {table} WHERE {pk_col}=?", (pk_val,)).fetchone()
        if row:
            supabase_upsert_rows(table, pk_col, [dict(row)])
    except Exception as e:
        log.warning(f"Supabase row sync error ({table}): {e}")

def supabase_fetch_all_rows(table: str) -> list:
    url_base, api_key = get_supabase_creds()
    if not url_base or not api_key:
        return []
    all_rows = []
    offset = 0
    page_size = 1000
    headers = {"apikey": api_key, "Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    while True:
        req_headers = dict(headers)
        req_headers["Range"] = f"{offset}-{offset + page_size - 1}"
        endpoint = f"{url_base}/rest/v1/{table}?select=*"
        req = urllib.request.Request(endpoint, headers=req_headers, method="GET")
        with urllib.request.urlopen(req, timeout=20) as resp:
            chunk = json.loads(resp.read().decode("utf-8") or "[]")
        if not chunk:
            break
        all_rows.extend(chunk)
        if len(chunk) < page_size:
            break
        offset += page_size
    return all_rows

def supabase_push_all():
    if not supabase_is_configured():
        return False, "Supabase URL/Key not configured."
    total_pushed = 0
    with db() as con:
        for table, pk_col in SUPABASE_TABLES:
            rows = [dict(r) for r in con.execute(f"SELECT * FROM {table}").fetchall()]
            if rows and supabase_upsert_rows(table, pk_col, rows):
                total_pushed += len(rows)
    return True, f"Pushed {total_pushed} records to Supabase Cloud."

def supabase_pull_all():
    if not supabase_is_configured():
        return False, "Supabase URL/Key not configured."
    recovered = 0
    with db() as con:
        for table, _ in SUPABASE_TABLES:
            try:
                rows = supabase_fetch_all_rows(table)
            except Exception as e:
                log.warning(f"Supabase pull failed ({table}): {e}")
                continue
            if not rows:
                continue
            local_cols = {r["name"] for r in con.execute(f"PRAGMA table_info({table})").fetchall()}
            for row in rows:
                filtered = {k: v for k, v in row.items() if k in local_cols}
                if not filtered:
                    continue
                cols = ", ".join(filtered.keys())
                placeholders = ", ".join(["?"] * len(filtered))
                con.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({placeholders})", list(filtered.values()))
                recovered += 1
        con.commit()
    return True, f"Recovered {recovered} records from Supabase Cloud."

# Session & Query helpers
def set_user_session(user_id: int, state_type: str, payload: dict):
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO user_sessions(user_id, state_type, payload_json, updated_at) VALUES(?,?,?,datetime('now'))",
            (user_id, state_type, json.dumps(payload))
        )
        con.commit()

def get_user_session(user_id: int):
    with db() as con:
        row = con.execute("SELECT * FROM user_sessions WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return None, None
    try:
        return row["state_type"], json.loads(row["payload_json"] or "{}")
    except Exception:
        return None, None

def clear_user_session(user_id: int):
    with db() as con:
        con.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))
        con.commit()

def save_user(user):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO users(user_id, username, first_name) VALUES(?,?,?)", (user.id, user.username, user.first_name))
        con.execute("UPDATE users SET username=?, first_name=? WHERE user_id=?", (user.username, user.first_name, user.id))
        con.commit()
    supabase_sync_row_by_pk("users", "user_id", user.id)

def get_user_lang(user_id: int) -> str:
    with db() as con:
        row = con.execute("SELECT lang FROM users WHERE user_id=?", (user_id,)).fetchone()
    return (row["lang"] or "").strip() if row else ""

def set_user_lang(user_id: int, lang_code: str):
    with db() as con:
        con.execute("UPDATE users SET lang=? WHERE user_id=?", (lang_code, user_id))
        con.commit()
    supabase_sync_row_by_pk("users", "user_id", user_id)

def set_verified(user_id, val=1):
    with db() as con:
        con.execute("UPDATE users SET is_verified=? WHERE user_id=?", (val, user_id))
        con.commit()
    supabase_sync_row_by_pk("users", "user_id", user_id)

def all_products(include_inactive=False):
    with db() as con:
        if include_inactive:
            return con.execute("SELECT * FROM products ORDER BY id").fetchall()
        return con.execute("SELECT * FROM products WHERE active=1 ORDER BY id").fetchall()

def get_product(pid):
    with db() as con:
        return con.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()

def product_count():
    with db() as con:
        return con.execute("SELECT COUNT(*) FROM products WHERE active=1").fetchone()[0]

def user_count():
    with db() as con:
        return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]

def today_user_count():
    with db() as con:
        row = con.execute("SELECT COUNT(*) FROM users WHERE joined_at >= datetime('now', 'start of day')").fetchone()
    return row[0] if row else 0

def verified_count():
    with db() as con:
        return con.execute("SELECT COUNT(*) FROM users WHERE is_verified=1").fetchone()[0]

def all_user_ids():
    with db() as con:
        rows = con.execute("SELECT user_id FROM users").fetchall()
    return [r["user_id"] for r in rows]

def get_user_info(user_id):
    with db() as con:
        return con.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

def get_setting(key, default=""):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default

def set_setting(key, value):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (key, str(value)))
        con.commit()
    supabase_sync_row_by_pk("settings", "key", key)

def get_global_markup() -> float:
    try:
        return float(get_setting("global_markup", "0.30"))
    except Exception:
        return 0.30

def get_user_balance(user_id) -> float:
    with db() as con:
        row = con.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
    try:
        return float(row["balance"]) if row and row["balance"] is not None else 0.0
    except Exception:
        return 0.0

def add_user_balance(user_id, amount: float):
    cur = get_user_balance(user_id)
    new_bal = round(cur + float(amount), 4)
    with db() as con:
        con.execute("UPDATE users SET balance=? WHERE user_id=?", (new_bal, user_id))
        con.commit()
    supabase_sync_row_by_pk("users", "user_id", user_id)
    return new_bal

def set_user_balance(user_id, amount: float):
    with db() as con:
        con.execute("UPDATE users SET balance=? WHERE user_id=?", (round(float(amount), 4), user_id))
        con.commit()
    supabase_sync_row_by_pk("users", "user_id", user_id)

def get_user_orders(user_id, limit=15):
    with db() as con:
        return con.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()

def get_order(oid):
    with db() as con:
        return con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()

def get_pending_orders():
    with db() as con:
        return con.execute("SELECT * FROM orders WHERE status IN ('pending_approval', 'approved_ready', 'manual_pending') ORDER BY id DESC").fetchall()

def get_pending_deposits():
    with db() as con:
        return con.execute("SELECT * FROM deposit_requests WHERE status='pending' ORDER BY id DESC").fetchall()

def get_active_folders():
    with db() as con:
        return con.execute("SELECT * FROM custom_folders WHERE active=1 ORDER BY sort_order, id").fetchall()

def ensure_folder_exists(folder_name: str) -> int:
    fname = (folder_name or "📦 OTHERS").strip()
    with db() as con:
        con.execute("INSERT OR IGNORE INTO custom_folders(name, sort_order, active) VALUES(?, 50, 1)", (fname,))
        con.execute("UPDATE custom_folders SET active=1 WHERE name=?", (fname,))
        row = con.execute("SELECT id FROM custom_folders WHERE name=?", (fname,)).fetchone()
        con.commit()
    if row:
        supabase_sync_row_by_pk("custom_folders", "id", row["id"])
        return row["id"]
    return 0

def get_folder_by_id(fid: int):
    with db() as con:
        return con.execute("SELECT * FROM custom_folders WHERE id=?", (fid,)).fetchone()

def is_tx_used(tx_id: str) -> bool:
    with db() as con:
        row = con.execute("SELECT 1 FROM used_transactions WHERE tx_id=?", (tx_id.strip(),)).fetchone()
    return bool(row)

def mark_tx_used(tx_id: str, method: str, user_id: int, amount: float):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO used_transactions(tx_id, method, user_id, amount) VALUES(?,?,?,?)", (tx_id.strip(), method, user_id, amount))
        con.commit()
    supabase_sync_row_by_pk("used_transactions", "tx_id", tx_id.strip())

# ============================================================
#  DAILY LIVE MARKET USDT -> BDT RATE FETCHER
# ============================================================
def get_live_usdt_bdt_rate(force_refresh=False):
    manual_str = get_setting("manual_usdt_bdt_rate", "0").strip()
    try:
        manual_val = float(manual_str)
        if manual_val > 0:
            return round(manual_val, 2), "Admin Custom Rate"
    except Exception:
        pass

    now = time.time()
    if not force_refresh and (now - _RATE_CACHE["ts"]) < 300 and _RATE_CACHE["rate"] > 0:
        return _RATE_CACHE["rate"], _RATE_CACHE["source"]

    ts_label = datetime.now(timezone.utc).strftime("%H:%M UTC")
    try:
        req = urllib.request.Request(
            "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search",
            data=json.dumps({
                "asset": "USDT", "fiat": "BDT", "tradeType": "BUY",
                "page": 1, "rows": 5, "payTypes": ["bKash", "Nagad"]
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            advs = json.loads(resp.read().decode("utf-8")).get("data") or []
            prices = [float(a["adv"]["price"]) for a in advs if a.get("adv", {}).get("price")]
            if prices:
                avg_price = round(sum(prices[:3]) / len(prices[:3]), 2)
                src = f"Binance P2P Daily Market ({ts_label})"
                _RATE_CACHE.update({"rate": avg_price, "ts": now, "source": src, "updated_at": ts_label})
                return avg_price, src
    except Exception:
        pass

    try:
        req = urllib.request.Request("https://api.coingecko.com/api/v3/simple/price?ids=tether&vs_currencies=bdt", headers={"User-Agent": "NexoraShopBot/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            bdt = float(json.loads(resp.read().decode("utf-8"))["tether"]["bdt"])
            if bdt > 50:
                rate = round(bdt, 2)
                src = f"CoinGecko Daily Market ({ts_label})"
                _RATE_CACHE.update({"rate": rate, "ts": now, "source": src, "updated_at": ts_label})
                return rate, src
    except Exception:
        pass

    try:
        req = urllib.request.Request("https://open.er-api.com/v6/latest/USD", headers={"User-Agent": "NexoraShopBot/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            bdt = float(json.loads(resp.read().decode("utf-8"))["rates"]["BDT"])
            if bdt > 50:
                rate = round(bdt, 2)
                src = f"Global FX Daily Market ({ts_label})"
                _RATE_CACHE.update({"rate": rate, "ts": now, "source": src, "updated_at": ts_label})
                return rate, src
    except Exception:
        pass

    return _RATE_CACHE["rate"], _RATE_CACHE["source"]

# ============================================================
#  CRYPTO AUTO-VERIFICATION (TRC20 + BINANCE PAY)
# ============================================================
def verify_trc20_transaction(txid: str, expected_wallet: str, min_timestamp_ms: int = 0):
    txid = (txid or "").strip()
    expected_wallet = (expected_wallet or "").strip()
    if not expected_wallet:
        return False, 0.0, "TRC20 Wallet Address is not configured by Admin yet."
    if len(txid) < 20:
        return False, 0.0, "Invalid TRC20 Transaction Hash (TxID)."
    if is_tx_used(txid):
        return False, 0.0, "❌ This Transaction ID has already been used!"

    url = f"https://apilist.tronscanapi.com/api/transaction-info?hash={urllib.parse.quote(txid)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return False, 0.0, f"Blockchain network error: {e}"

    if not isinstance(data, dict) or not data.get("hash"):
        return False, 0.0, "❌ Transaction not found on TRON network. Wait 1 minute and try again."
    if not data.get("confirmed", False):
        return False, 0.0, "⏳ Transaction is still confirming on TRON blockchain. Try again in 30s."
    if data.get("contractRet", "") != "SUCCESS":
        return False, 0.0, f"❌ Transaction failed ({data.get('contractRet')})."

    tx_ts = int(data.get("timestamp") or 0)
    if min_timestamp_ms > 0 and tx_ts > 0 and tx_ts < (min_timestamp_ms - 600_000):
        return False, 0.0, "❌ This transaction is older than your current deposit request."

    matched_amount = 0.0
    for tr in (data.get("trc20TransferInfo") or []):
        if (tr.get("contract_address") or "").strip() == TRC20_USDT_CONTRACT and (tr.get("to_address") or "").strip().lower() == expected_wallet.lower():
            decimals = int(tr.get("decimals", 6))
            matched_amount += float(tr.get("amount_str") or 0) / (10 ** decimals)

    if matched_amount <= 0:
        return False, 0.0, f"❌ No USDT (TRC20) transfer found to <code>{safe_html(expected_wallet)}</code>."
    return True, round(matched_amount, 4), "Verified on TRON Blockchain"

def verify_binance_pay_transaction(order_or_tx_id: str, min_timestamp_ms: int = 0):
    api_key = get_setting("binance_api_key", "").strip()
    api_secret = get_setting("binance_api_secret", "").strip()
    tx_ref = (order_or_tx_id or "").strip()

    if not api_key or not api_secret:
        return False, False, 0.0, "Binance API Key not configured."
    if is_tx_used(tx_ref):
        return True, False, 0.0, "❌ This Binance Order/Transaction ID has already been used!"

    try:
        ts_ms = int(time.time() * 1000)
        start_ms = max(0, ts_ms - 7 * 24 * 3600 * 1000)
        query = f"startTime={start_ms}&endTime={ts_ms}&limit=100&timestamp={ts_ms}"
        sig = hmac.new(api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
        url = f"https://api.binance.com/sapi/v1/pay/transactions?{query}&signature={sig}"
        req = urllib.request.Request(url, headers={"X-MBX-APIKEY": api_key, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            records = json.loads(resp.read().decode("utf-8")).get("data") or []
        for rec in records:
            oid = str(rec.get("orderId") or "")
            tid = str(rec.get("transactionId") or "")
            currency = (rec.get("currency") or "").upper()
            amt = float(rec.get("amount") or 0)
            rec_ts = int(rec.get("transactionTime") or 0)
            if (tx_ref == oid or tx_ref == tid) and currency == "USDT" and amt > 0:
                if min_timestamp_ms > 0 and rec_ts > 0 and rec_ts < (min_timestamp_ms - 600_000):
                    return True, False, 0.0, "❌ This Binance payment is older than your deposit session."
                return True, True, round(amt, 4), "Verified via Binance Pay API"
        return True, False, 0.0, "❌ Matching incoming USDT payment not found on Binance Pay yet."
    except Exception as e:
        return True, False, 0.0, f"Binance API error: {e}"

# ============================================================
#  PANDORA DIGITAL API & 30s AUTO STOCK/PRODUCT SYNC
# ============================================================
def get_api_key():
    return get_setting("pandora_api_key", DEFAULT_PANDORA_API_KEY).strip()

def pandora_request(method: str, path: str, body: dict = None, extra_headers: dict = None):
    url = f"{PANDORA_API_BASE}{path}"
    headers = {"Authorization": f"Bearer {get_api_key()}", "Accept": "application/json", "User-Agent": "NexoraShopBot/5.0"}
    if extra_headers:
        headers.update(extra_headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(raw)
        except Exception:
            err_json = {"error": {"code": f"HTTP_{e.code}", "message": raw or str(e)}}
        return e.code, err_json
    except Exception as e:
        return 0, {"error": {"code": "CONNECTION_ERROR", "message": str(e)}}

def api_get_balance():
    return pandora_request("GET", "/api/v1/balance")

def api_list_products(limit=100, cursor=None):
    q = f"?limit={limit}"
    if cursor:
        q += f"&cursor={urllib.parse.quote(str(cursor))}"
    return pandora_request("GET", f"/api/v1/products{q}")

def extract_api_products_list(resp_data):
    if isinstance(resp_data, list):
        return resp_data
    if isinstance(resp_data, dict):
        for key in ("items", "products", "data", "results"):
            if key in resp_data and isinstance(resp_data[key], list):
                return resp_data[key]
    return []

def api_list_all_products_paginated():
    all_items = []
    cursor = None
    seen_cursors = set()
    for _ in range(25):
        status, data = api_list_products(limit=100, cursor=cursor)
        if status != 200:
            return status, data, all_items
        items = extract_api_products_list(data)
        all_items.extend(items)
        next_c = data.get("next_cursor") or data.get("cursor") if isinstance(data, dict) else None
        if not next_c and isinstance(data, dict) and isinstance(data.get("pagination"), dict):
            next_c = data["pagination"].get("next_cursor")
        if not next_c or next_c in seen_cursors or not items:
            break
        seen_cursors.add(next_c)
        cursor = next_c
    return 200, {}, all_items

def api_get_product(product_id: str):
    return pandora_request("GET", f"/api/v1/products/{product_id}")

def api_create_quote(product_id: str, quantity: int = 1, variant_id: str = None):
    payload = {"product_id": str(product_id), "quantity": int(quantity)}
    if variant_id:
        payload["variant_id"] = str(variant_id)
    return pandora_request("POST", "/api/v1/quotes", body=payload)

def api_create_order(product_id: str, quantity: int, expected_unit_price, variant_id: str = None, client_ref: str = None):
    payload = {"product_id": str(product_id), "quantity": int(quantity), "expected_unit_price": str(expected_unit_price)}
    if variant_id:
        payload["variant_id"] = str(variant_id)
    if client_ref:
        payload["client_order_reference"] = str(client_ref)
    return pandora_request("POST", "/api/v1/orders", body=payload, extra_headers={"Idempotency-Key": str(uuid.uuid4())})

def api_get_order(api_order_id: str):
    return pandora_request("GET", f"/api/v1/orders/{api_order_id}")

def parse_stock_int(val) -> int:
    if val is None:
        return 0
    try:
        return max(0, int(float(val)))
    except Exception:
        return 0

def send_stock_alert_to_channel(pid: int, title: str, added_qty: int, current_stock: int, sell_price: float):
    text = (
        f"🛒 <b>{safe_html(clean_product_title(title))}</b>\n"
        f"➕ <b>Added:</b> <code>{added_qty}</code>\n"
        f"📦 <b>Current stock:</b> <code>{current_stock}</code>\n"
        f"💵 <b>Price:</b> <code>${sell_price:.2f}</code>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(make_stock_button("🛒 BUY NOW", current_stock > 0, url=get_buy_deeplink(pid)))
    try:
        bot.send_message(STOCK_CHANNEL_ID, text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.warning(f"Stock alert failed: {e}")

def send_purchase_alert_to_channel(pid: int, buyer_name: str, buyer_username: str, qty: int, product_title: str, remaining_stock: int = 1):
    masked = mask_buyer_name(buyer_name, buyer_username)
    c_title = clean_product_title(product_title)
    text = (
        "🎉 <b>New Purchase!</b>\n\n"
        f"User <b>{safe_html(masked)}</b> just bought <b>{qty}× {safe_html(c_title)}।</b>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(make_stock_button("🛒 BUY NOW", remaining_stock > 0, url=get_buy_deeplink(pid)))
    try:
        bot.send_message(PURCHASE_CHANNEL_ID, text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.warning(f"Purchase alert failed: {e}")

def build_api_description(item: dict) -> str:
    parts = [f"📦 <b>{safe_html(clean_product_title(item.get('name') or item.get('title') or 'Product'))}</b>\n━━━━━━━━━━━━━━━━━━━━"]
    desc = item.get("description") or item.get("short_description") or item.get("details") or ""
    if desc:
        parts.append(f"\n📝 {safe_html(str(desc).strip())}")
    for extra_key, label in (("warranty", "🛡️ Warranty"), ("delivery_type", "⚡ Delivery"), ("instructions", "📌 Instructions"), ("region", "🌍 Region")):
        val = item.get(extra_key)
        if val:
            parts.append(f"\n{label}: {safe_html(str(val).strip())}")
    if not desc:
        parts.append("\n⚡ <b>Delivery:</b> Instant Automatic API Delivery")
    return "\n".join(parts)

def sync_products_from_pandora_api(import_new=True, notify_stock_alerts=True):
    ensure_extended_schema()
    status, err_data, items = api_list_all_products_paginated()
    if status != 200:
        err_msg = err_data.get("error", {}).get("message", str(err_data)) if isinstance(err_data, dict) else str(err_data)
        return False, f"API Error ({status}): {err_msg}", 0
    if not items:
        return True, "No products returned from API.", 0

    global_markup = get_global_markup()
    initial_seed_done = get_setting("initial_seed_done", "0") == "1"
    processed = 0
    stock_alerts = []
    seen_api_pids = set()

    with db() as con:
        for item in items:
            if not isinstance(item, dict):
                continue
            api_pid = str(item.get("id") or item.get("product_id") or "")
            if not api_pid:
                continue
            seen_api_pids.add(api_pid)

            raw_name = item.get("name") or item.get("title") or f"Product {api_pid}"
            name = clean_product_title(raw_name)
            api_cat = item.get("category_name") or item.get("category") or item.get("group")
            if isinstance(api_cat, dict):
                api_cat = api_cat.get("name") or api_cat.get("title")

            raw_price = item.get("unit_price") or item.get("price") or item.get("reseller_price") or item.get("amount") or "1.00"
            stock_val = item.get("stock") if "stock" in item else (item.get("available_stock") if "available_stock" in item else item.get("stock_count"))

            variant_id = None
            variants = item.get("variants")
            if isinstance(variants, list) and len(variants) > 0 and isinstance(variants[0], dict):
                variant_id = str(variants[0].get("id") or variants[0].get("variant_id") or "")
                if variants[0].get("unit_price") or variants[0].get("price"):
                    raw_price = variants[0].get("unit_price") or variants[0].get("price")
                if stock_val is None:
                    stock_val = variants[0].get("stock") if "stock" in variants[0] else variants[0].get("available_stock")

            try:
                new_api_base = round(float(raw_price), 4)
            except Exception:
                new_api_base = 1.0

            new_stock = parse_stock_int(stock_val) if stock_val is not None else 1
            new_stock_str = str(new_stock)

            existing = con.execute("SELECT * FROM products WHERE api_product_id=?", (api_pid,)).fetchone()
            if existing:
                old_stock = int(existing["stock_int"]) if existing["stock_int"] is not None else 0
                markup_to_use = float(existing["custom_markup"]) if existing["custom_markup"] is not None else global_markup
                new_sell_price = max(0.01, round(new_api_base + markup_to_use, 2))
                folder_to_keep = existing["folder_name"]
                if not folder_to_keep:
                    folder_to_keep = get_product_category(name, None, str(api_cat) if api_cat else None)
                    con.execute("INSERT OR IGNORE INTO custom_folders(name, sort_order, active) VALUES(?, 50, 1)", (folder_to_keep,))

                # Keep admin-edited description if existing already has custom text; otherwise pull from API
                info_txt = existing["info_text"] if (existing["info_text"] and "📝" in existing["info_text"]) else build_api_description(item)

                con.execute(
                    "UPDATE products SET price=?, api_base_price=?, api_variant_id=?, stock_display=?, stock_int=?, category_raw=?, info_text=?, active=1 WHERE id=?",
                    (new_sell_price, str(new_api_base), variant_id, new_stock_str, new_stock, str(api_cat or ""), info_txt, existing["id"])
                )
                processed += 1
                if notify_stock_alerts and initial_seed_done and new_stock > old_stock:
                    stock_alerts.append((existing["id"], existing["title"], new_stock - old_stock, new_stock, new_sell_price))
            elif import_new:
                # Pull full details if description wasn't included in list item
                if not item.get("description") and not item.get("short_description"):
                    st_d, d_data = api_get_product(api_pid)
                    if st_d == 200 and isinstance(d_data, dict):
                        item.update({k: v for k, v in d_data.items() if v is not None})

                info_txt = build_api_description(item)
                folder_cat = get_product_category(name, None, str(api_cat) if api_cat else None)
                con.execute("INSERT OR IGNORE INTO custom_folders(name, sort_order, active) VALUES(?, 50, 1)", (folder_cat,))
                con.execute("UPDATE custom_folders SET active=1 WHERE name=?", (folder_cat,))
                sell_price = max(0.01, round(new_api_base + global_markup, 2))
                cur = con.execute(
                    """INSERT INTO products(
                        title, info_text, price, api_product_id, api_variant_id, api_base_price,
                        custom_markup, is_home, folder_name, stock_display, stock_int, category_raw, active
                    ) VALUES(?,?,?,?,?,?,NULL,0,?,?,?,?,1)""",
                    (name, info_txt, sell_price, api_pid, variant_id, str(new_api_base), folder_cat, new_stock_str, new_stock, str(api_cat or ""))
                )
                new_pid = cur.lastrowid
                processed += 1
                if notify_stock_alerts and initial_seed_done and new_stock > 0:
                    stock_alerts.append((new_pid, name, new_stock, new_stock, sell_price))

        if seen_api_pids:
            for r in con.execute("SELECT id, api_product_id FROM products WHERE api_product_id IS NOT NULL AND active=1").fetchall():
                if r["api_product_id"] not in seen_api_pids:
                    con.execute("UPDATE products SET stock_int=0, stock_display='0' WHERE id=?", (r["id"],))
        con.commit()

    if not initial_seed_done:
        set_setting("initial_seed_done", "1")

    for pid, title, added_amt, cur_stock, s_price in stock_alerts:
        send_stock_alert_to_channel(pid, title, added_amt, cur_stock, s_price)

    return True, f"Synced {processed} products ({len(stock_alerts)} new stock alerts sent).", processed

def recalculate_all_global_markup_prices(new_markup: float):
    with db() as con:
        rows = con.execute("SELECT id, api_base_price, custom_markup FROM products WHERE api_product_id IS NOT NULL AND active=1").fetchall()
        updated = 0
        for r in rows:
            if r["custom_markup"] is None and r["api_base_price"] is not None:
                try:
                    new_p = max(0.01, round(float(r["api_base_price"]) + new_markup, 2))
                    con.execute("UPDATE products SET price=? WHERE id=?", (new_p, r["id"]))
                    updated += 1
                except Exception:
                    pass
        con.commit()
    supabase_push_all()
    return updated

def fulfill_order_via_api(order_row):
    api_pid = order_row["api_product_id"]
    if not api_pid:
        return False, "No API Product ID linked (Manual delivery required).", None

    qty = max(1, int(order_row["quantity"] or 1))
    variant_id = order_row["api_variant_id"]
    expected_price = order_row["api_unit_price"]
    q_status, q_data = api_create_quote(api_pid, qty, variant_id)
    if q_status == 200 and isinstance(q_data, dict):
        expected_price = q_data.get("unit_price") or q_data.get("expected_unit_price") or expected_price
    if not expected_price:
        p = get_product(order_row["product_id"])
        expected_price = str(p["api_base_price"] or p["price"] or "1.0") if p else "1.0"

    status, resp = api_create_order(api_pid, qty, expected_price, variant_id, order_row["order_code"])
    if status == 409 and isinstance(resp, dict):
        p_st, p_info = api_get_product(api_pid)
        if p_st == 200 and isinstance(p_info, dict):
            new_u_price = p_info.get("unit_price") or p_info.get("price")
            if new_u_price:
                try:
                    sync_products_from_pandora_api(import_new=True, notify_stock_alerts=False)
                except Exception:
                    pass
                status, resp = api_create_order(api_pid, qty, new_u_price, variant_id, order_row["order_code"])

    if status not in (200, 201):
        err_obj = resp.get("error", {}) if isinstance(resp, dict) else {}
        return False, f"{err_obj.get('code', f'HTTP_{status}')}: {err_obj.get('message', str(resp))}", None

    api_oid = resp.get("id") or resp.get("order_id")
    delivery = resp.get("delivery")
    items = delivery.get("items") if isinstance(delivery, dict) and isinstance(delivery.get("items"), list) else []
    if not items and api_oid:
        st2, r2 = api_get_order(api_oid)
        if st2 == 200 and isinstance(r2, dict) and isinstance(r2.get("delivery"), dict):
            items = r2["delivery"].get("items") or []

    if items:
        return True, "\n".join([f"<code>{safe_html(x)}</code>" for x in items]), api_oid
    return True, f"Order Placed (Status: {safe_html(resp.get('status', 'processing'))}, ID: <code>{safe_html(api_oid)}</code>)", api_oid

# ============================================================
#  LANGUAGE SELECTION & MANDATORY 2-CHANNEL FORCE JOIN
# ============================================================
def language_select_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🇧🇩 বাংলা (Bangla)", callback_data="setlang:bn"),
        types.InlineKeyboardButton("🇬🇧 English", callback_data="setlang:en"),
        types.InlineKeyboardButton("🇮🇳 हिन्दी (Hindi)", callback_data="setlang:hi"),
        types.InlineKeyboardButton("🇲🇾 Bahasa Melayu", callback_data="setlang:ms"),
        types.InlineKeyboardButton("🇸🇦 العربية (Arabic)", callback_data="setlang:ar"),
        types.InlineKeyboardButton("🇵🇰 اردو (Pakistan)", callback_data="setlang:ur"),
    )
    return kb

def send_language_picker(chat_id, edit_msg_id=None):
    text = (
        "🌐 <b>Select Your Language / আপনার ভাষা নির্বাচন করুন</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "🇧🇩 অনুগ্রহ করে আপনার ভাষা সিলেক্ট করুন\n"
        "🇬🇧 Please select your preferred language\n"
        "🇮🇳 कृपया अपनी भाषा चुनें\n"
        "🇲🇾 Sila pilih bahasa anda\n"
        "🇸🇦 يرجى اختيار لغتك\n"
        "🇵🇰 براہ کرم اپنی زبان منتخب کریں"
    )
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=language_select_kb(), parse_mode="HTML")
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=language_select_kb(), parse_mode="HTML")

def check_join(user_id: int) -> bool:
    for chat_id in (CHANNEL_1_ID, CHANNEL_2_ID):
        try:
            m = bot.get_chat_member(chat_id, user_id)
            if m.status in ("left", "kicked"):
                return False
        except ApiTelegramException as e:
            log.warning(f"Join check failed for {chat_id}: {e}")
            return False
    return True

def force_join_kb(user_id: int):
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton(t(user_id, "btn_join_ch1"), url=CHANNEL_1_URL),
        types.InlineKeyboardButton(t(user_id, "btn_join_ch2"), url=CHANNEL_2_URL),
        StyledInlineButton(t(user_id, "btn_verify"), style="success", callback_data="verify"),
    )
    return kb

def send_force_join(chat_id, user_id: int):
    try:
        bot.send_message(chat_id, t(user_id, "force_join"), reply_markup=force_join_kb(user_id))
    except Exception:
        pass

def require_verified_call(call) -> bool:
    uid = call.from_user.id
    save_user(call.from_user)
    if not get_user_lang(uid):
        bot.answer_callback_query(call.id)
        send_language_picker(call.message.chat.id)
        return False
    if not check_join(uid):
        set_verified(uid, 0)
        bot.answer_callback_query(call.id, t(uid, "verify_fail"), show_alert=True)
        send_force_join(call.message.chat.id, uid)
        return False
    return True

# ============================================================
#  LOCALIZED MENUS & FULL GREEN / FULL RED PRODUCT BUTTONS
# ============================================================
def reply_menu_kb(user_id: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton(t(user_id, "btn_shop")),
        types.KeyboardButton(t(user_id, "btn_orders")),
        types.KeyboardButton(t(user_id, "btn_wallet")),
        types.KeyboardButton(t(user_id, "btn_chat")),
        types.KeyboardButton(t(user_id, "btn_support")),
        types.KeyboardButton(t(user_id, "btn_lang")),
        types.KeyboardButton(t(user_id, "btn_about")),
    )
    return kb

def main_menu_kb(user_id: int):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        StyledInlineButton(t(user_id, "btn_shop"), style="success", callback_data="shop_folders"),
        types.InlineKeyboardButton(t(user_id, "btn_wallet"), callback_data="my_balance"),
        types.InlineKeyboardButton(t(user_id, "btn_add_bal"), callback_data="deposit_menu"),
        types.InlineKeyboardButton(t(user_id, "btn_orders"), callback_data="orders"),
        types.InlineKeyboardButton(t(user_id, "btn_chat"), callback_data="live_chat"),
        types.InlineKeyboardButton(t(user_id, "btn_lang"), callback_data="choose_lang"),
        types.InlineKeyboardButton(t(user_id, "btn_support"), url=f"https://t.me/{SUPPORT.lstrip('@')}"),
        types.InlineKeyboardButton(t(user_id, "btn_about"), callback_data="about"),
    )
    return kb

def main_menu_text(user):
    bal = get_user_balance(user.id)
    rate, _ = get_live_usdt_bdt_rate()
    return t(
        user.id, "main_menu",
        name=safe_html(user.first_name or "Friend"),
        total_u=user_count(),
        uid=user.id,
        bal=bal,
        rate=rate,
    )

def make_product_list_button(p) -> StyledInlineButton:
    """Full Green button when in stock, Full Red button when out of stock — NO color emojis."""
    c_title = clean_product_title(p["title"])
    price_val = float(p["price"]) if p["price"] is not None else 0.0
    stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
    in_stock = stk > 0
    if in_stock:
        label = f"{c_title} | ${price_val:.2f} | Stock: {stk}"
    else:
        label = f"{c_title} | ${price_val:.2f} | Out of Stock"
    return make_stock_button(label, in_stock=in_stock, callback_data=f"prod:{p['id']}:1")

def folders_kb(user_id: int):
    products = all_products(include_inactive=False)
    active_folder_rows = get_active_folders()
    oos_mode = get_setting("out_of_stock_mode", "red")

    folder_names_with_prods = set()
    home_products = []
    for p in products:
        stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
        if oos_mode == "hide" and stk <= 0:
            continue
        if "is_home" in p.keys() and p["is_home"] == 1:
            home_products.append(p)
        else:
            f_cat = get_product_category(p["title"], p["folder_name"], p["category_raw"] if "category_raw" in p.keys() else None)
            folder_names_with_prods.add(f_cat)

    ordered_folders = [f_row for f_row in active_folder_rows if f_row["name"] in folder_names_with_prods]
    existing_names = {r["name"] for r in ordered_folders}
    for fname in sorted(folder_names_with_prods):
        if fname not in existing_names:
            ensure_folder_exists(fname)
    if len(existing_names) < len(folder_names_with_prods):
        ordered_folders = [r for r in get_active_folders() if r["name"] in folder_names_with_prods]

    kb = types.InlineKeyboardMarkup(row_width=2)
    pair = []
    for idx, f_row in enumerate(ordered_folders):
        btn = types.InlineKeyboardButton(f"{f_row['name']}", callback_data=f"cat:{f_row['id']}")
        if idx == len(ordered_folders) - 1 and len(pair) == 0:
            kb.row(btn)
        else:
            pair.append(btn)
            if len(pair) == 2:
                kb.row(pair[0], pair[1])
                pair = []
    if pair:
        kb.row(*pair)

    for hp in home_products:
        kb.row(make_product_list_button(hp))

    kb.row(
        types.InlineKeyboardButton(t(user_id, "btn_wallet"), callback_data="my_balance"),
        types.InlineKeyboardButton(t(user_id, "btn_add_bal"), callback_data="deposit_menu"),
    )
    kb.row(types.InlineKeyboardButton(t(user_id, "btn_back_main"), callback_data="main"))
    return kb

def products_in_cat_kb(user_id: int, folder_id: int):
    f_row = get_folder_by_id(folder_id)
    cat_name = f_row["name"] if f_row else "📦 OTHERS"
    products = all_products(include_inactive=False)
    oos_mode = get_setting("out_of_stock_mode", "red")

    kb = types.InlineKeyboardMarkup(row_width=1)
    count = 0
    for p in products:
        if "is_home" in p.keys() and p["is_home"] == 1:
            continue
        p_cat = get_product_category(p["title"], p["folder_name"], p["category_raw"] if "category_raw" in p.keys() else None)
        if p_cat == cat_name:
            stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
            if oos_mode == "hide" and stk <= 0:
                continue
            kb.add(make_product_list_button(p))
            count += 1
    kb.add(types.InlineKeyboardButton(t(user_id, "btn_back_cats"), callback_data="shop_folders"))
    kb.add(types.InlineKeyboardButton(t(user_id, "btn_back_main"), callback_data="main"))
    return kb, cat_name, count

def product_detail_kb(user_id: int, pid, qty=1, stk=1):
    qty = max(1, int(qty))
    kb = types.InlineKeyboardMarkup(row_width=5)
    kb.row(
        types.InlineKeyboardButton("➖", callback_data=f"qty:{pid}:{max(1, qty - 1)}"),
        types.InlineKeyboardButton(f"Qty: {qty}", callback_data=f"qty:{pid}:{qty}"),
        types.InlineKeyboardButton("➕", callback_data=f"qty:{pid}:{qty + 1}"),
    )
    kb.row(
        types.InlineKeyboardButton("1x", callback_data=f"qty:{pid}:1"),
        types.InlineKeyboardButton("2x", callback_data=f"qty:{pid}:2"),
        types.InlineKeyboardButton("3x", callback_data=f"qty:{pid}:3"),
        types.InlineKeyboardButton("5x", callback_data=f"qty:{pid}:5"),
        types.InlineKeyboardButton("10x", callback_data=f"qty:{pid}:10"),
    )
    if stk > 0:
        kb.row(make_stock_button(t(user_id, "buy_btn", qty=qty), True, callback_data=f"buy_bal:{pid}:{qty}"))
    else:
        kb.row(make_stock_button(t(user_id, "oos_btn"), False, callback_data=f"oos_alert:{pid}"))

    kb.row(types.InlineKeyboardButton(t(user_id, "ask_admin"), callback_data=f"req_prod:{pid}"))
    kb.row(types.InlineKeyboardButton(t(user_id, "btn_back_shop"), callback_data="shop_folders"))
    return kb

def render_product_page(chat_id, user_id, pid, qty=1, edit_msg_id=None):
    p = get_product(pid)
    if not p or not p["active"]:
        return bot.send_message(chat_id, "❌ Product not found or unavailable!")

    qty = max(1, min(999, int(qty)))
    unit_price = float(p["price"]) if p["price"] is not None else 0.0
    total_price = round(unit_price * qty, 2)
    bal = get_user_balance(user_id)
    stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
    stock_badge = t(user_id, "stock_in", stk=stk) if stk > 0 else t(user_id, "stock_out")

    cleaned_info = clean_product_info(p["info_text"])
    footer = (
        f"\n\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Status:</b> {stock_badge}\n"
        f"🏷️ <b>{t(user_id, 'unit_price')}:</b> <code>${unit_price:.2f} USDT</code>\n"
        f"🔢 <b>{t(user_id, 'qty_lbl')}:</b> <code>{qty}x</code>\n"
        f"💵 <b>{t(user_id, 'total_price')}:</b> <code>${total_price:.2f} USDT</code>\n"
        f"💰 <b>{t(user_id, 'your_bal')}:</b> <code>${bal:.2f} USDT</code>\n\n"
        f"{t(user_id, 'buy_tip')}"
    )
    full_text = cleaned_info + footer
    kb = product_detail_kb(user_id, pid, qty, stk)
    if edit_msg_id:
        try:
            bot.edit_message_text(full_text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    bot.send_message(chat_id, full_text, reply_markup=kb, parse_mode="HTML")

# ============================================================
#  USER HANDLERS (START -> LANGUAGE -> 2-CHANNEL FORCE JOIN)
# ============================================================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    save_user(message.from_user)

    args = message.text.split(maxsplit=1)
    buy_pid = None
    if len(args) > 1 and args[1].startswith("buy_"):
        try:
            buy_pid = int(args[1].split("_", 1)[1])
        except Exception:
            buy_pid = None

    if not get_user_lang(message.from_user.id):
        if buy_pid:
            set_user_session(message.from_user.id, "pending_deeplink_buy", {"pid": buy_pid})
        return send_language_picker(message.chat.id)

    if not check_join(message.from_user.id):
        set_verified(message.from_user.id, 0)
        if buy_pid:
            set_user_session(message.from_user.id, "pending_deeplink_buy", {"pid": buy_pid})
        return send_force_join(message.chat.id, message.from_user.id)

    set_verified(message.from_user.id, 1)
    try:
        bot.send_message(message.chat.id, "✨ <b>NEXORA AI Store</b>", reply_markup=reply_menu_kb(message.from_user.id))
    except Exception:
        pass

    if buy_pid:
        return render_product_page(message.chat.id, message.from_user.id, buy_pid, qty=1)

    bot.send_message(message.chat.id, main_menu_text(message.from_user), reply_markup=main_menu_kb(message.from_user.id))

@bot.callback_query_handler(func=lambda c: c.data == "choose_lang")
def cb_choose_lang(call):
    bot.answer_callback_query(call.id)
    send_language_picker(call.message.chat.id, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("setlang:"))
def cb_set_lang(call):
    lang_code = call.data.split(":")[1]
    if lang_code not in SUPPORTED_LANGS:
        lang_code = "en"
    save_user(call.from_user)
    set_user_lang(call.from_user.id, lang_code)
    bot.answer_callback_query(call.id, SUPPORTED_LANGS[lang_code])

    try:
        bot.edit_message_text(t(call.from_user.id, "lang_saved"), call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception:
        pass

    if not check_join(call.from_user.id):
        set_verified(call.from_user.id, 0)
        return send_force_join(call.message.chat.id, call.from_user.id)

    set_verified(call.from_user.id, 1)
    try:
        bot.send_message(call.message.chat.id, t(call.from_user.id, "lang_saved"), reply_markup=reply_menu_kb(call.from_user.id))
    except Exception:
        pass

    state_type, payload = get_user_session(call.from_user.id)
    if state_type == "pending_deeplink_buy" and payload and payload.get("pid"):
        clear_user_session(call.from_user.id)
        return render_product_page(call.message.chat.id, call.from_user.id, int(payload["pid"]), qty=1)

    bot.send_message(call.message.chat.id, main_menu_text(call.from_user), reply_markup=main_menu_kb(call.from_user.id))

@bot.message_handler(commands=["admin"])
def cmd_admin(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    if message.from_user.id != ADMIN_ID:
        return bot.reply_to(message, "❌ You are not authorized.")
    show_admin_panel(message.chat.id)

@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    bot.reply_to(message, "❌ Cancelled.", reply_markup=main_menu_kb(message.from_user.id))

def ensure_user_ready_msg(message) -> bool:
    save_user(message.from_user)
    if not get_user_lang(message.from_user.id):
        send_language_picker(message.chat.id)
        return False
    if not check_join(message.from_user.id):
        set_verified(message.from_user.id, 0)
        send_force_join(message.chat.id, message.from_user.id)
        return False
    set_verified(message.from_user.id, 1)
    return True

@bot.message_handler(func=lambda m: m.text and m.text.strip() in BTN_ACTION_MAP)
def handle_bottom_reply_buttons(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    act = BTN_ACTION_MAP.get(message.text.strip())
    if act == "lang":
        save_user(message.from_user)
        return send_language_picker(message.chat.id)

    if not ensure_user_ready_msg(message):
        return

    uid = message.from_user.id
    if act == "shop":
        bot.send_message(message.chat.id, t(uid, "shop_header"), reply_markup=folders_kb(uid))
    elif act == "wallet":
        show_wallet_view(message.chat.id, message.from_user)
    elif act == "orders":
        show_user_orders_view(message.chat.id, uid)
    elif act == "chat":
        start_user_live_chat(message.chat.id, uid)
    elif act == "support":
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            types.InlineKeyboardButton(t(uid, "btn_chat"), callback_data="live_chat"),
            types.InlineKeyboardButton(f"👤 {SUPPORT}", url=f"https://t.me/{SUPPORT.lstrip('@')}"),
            types.InlineKeyboardButton(t(uid, "btn_back_main"), callback_data="main"),
        )
        bot.send_message(message.chat.id, t(uid, "support_msg"), reply_markup=kb)
    elif act == "about":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(t(uid, "btn_back_main"), callback_data="main"))
        bot.send_message(message.chat.id, t(uid, "about_msg"), reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "verify")
def cb_verify(call):
    save_user(call.from_user)
    uid = call.from_user.id
    bot.answer_callback_query(call.id, "Checking...")
    if check_join(uid):
        set_verified(uid, 1)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        if not get_user_lang(uid):
            return send_language_picker(call.message.chat.id)
        state_type, payload = get_user_session(uid)
        clear_user_session(uid)
        try:
            bot.send_message(call.message.chat.id, t(uid, "verified_ok"), reply_markup=reply_menu_kb(uid))
        except Exception:
            pass
        if state_type == "pending_deeplink_buy" and payload and payload.get("pid"):
            return render_product_page(call.message.chat.id, uid, int(payload["pid"]), qty=1)
        bot.send_message(call.message.chat.id, main_menu_text(call.from_user), reply_markup=main_menu_kb(uid))
    else:
        bot.answer_callback_query(call.id, t(uid, "verify_fail"), show_alert=True)

@bot.callback_query_handler(func=lambda c: c.data == "main")
def cb_main(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    clear_user_session(call.from_user.id)
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    try:
        bot.edit_message_text(main_menu_text(call.from_user), call.message.chat.id, call.message.message_id, reply_markup=main_menu_kb(uid), parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, main_menu_text(call.from_user), reply_markup=main_menu_kb(uid), parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data == "shop_folders")
def cb_shop_folders(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    clear_user_session(call.from_user.id)
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    try:
        bot.edit_message_text(t(uid, "shop_header"), call.message.chat.id, call.message.message_id, reply_markup=folders_kb(uid), parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, t(uid, "shop_header"), reply_markup=folders_kb(uid), parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data.startswith("cat:"))
def cb_category(call):
    if not require_verified_call(call):
        return
    folder_id = int(call.data.split(":")[1])
    uid = call.from_user.id
    bot.answer_callback_query(call.id)
    kb, cat_name, count = products_in_cat_kb(uid, folder_id)
    text = t(uid, "cat_header", cat=safe_html(cat_name), count=count)
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")

# ============================================================
#  WALLET & DEPOSIT SYSTEM (DAILY LIVE RATE + TRC20 + BINANCE)
# ============================================================
def show_wallet_view(chat_id, user, edit_msg_id=None):
    uid = user.id
    bal = get_user_balance(uid)
    orders_cnt = len(get_user_orders(uid, limit=100))
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    text = t(uid, "wallet_view", name=safe_html(user.first_name), uid=uid, bal=bal, orders_cnt=orders_cnt, rate=rate)
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        StyledInlineButton(t(uid, "btn_add_bal"), style="success", callback_data="deposit_menu"),
        types.InlineKeyboardButton(t(uid, "btn_shop"), callback_data="shop_folders"),
        types.InlineKeyboardButton(t(uid, "btn_orders"), callback_data="orders"),
        types.InlineKeyboardButton(t(uid, "btn_back_main"), callback_data="main"),
    )
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data == "my_balance")
def cb_my_balance(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    clear_user_session(call.from_user.id)
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    show_wallet_view(call.message.chat.id, call.from_user, call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "deposit_menu")
def cb_deposit_menu(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    clear_user_session(call.from_user.id)
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    rate, src = get_live_usdt_bdt_rate(force_refresh=True)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        StyledInlineButton("💎 USDT (TRC20) — Auto Verified", style="success", callback_data="dep_method:trc20"),
        types.InlineKeyboardButton("🟡 Binance Pay / UID — Auto/Fast Verify", callback_data="dep_method:binance"),
        types.InlineKeyboardButton(f"📱 bKash (Send Money • 1$ = ৳{rate:.2f})", callback_data="dep_method:bkash"),
        types.InlineKeyboardButton(f"📱 Nagad (Send Money • 1$ = ৳{rate:.2f})", callback_data="dep_method:nagad"),
        types.InlineKeyboardButton(t(uid, "btn_back_wallet"), callback_data="my_balance"),
    )
    text = t(uid, "dep_menu", rate=rate, src=safe_html(src))
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_method:"))
def cb_dep_method(call):
    if not require_verified_call(call):
        return
    method = call.data.split(":")[1]
    uid = call.from_user.id
    bot.answer_callback_query(call.id)

    if method == "trc20":
        wallet = get_setting("trc20_wallet", "").strip()
        if not wallet:
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="deposit_menu"))
            return bot.edit_message_text(f"⚠️ TRC20 Wallet not set yet. Contact {SUPPORT}.", call.message.chat.id, call.message.message_id, reply_markup=kb)
        start_ms = int(time.time() * 1000)
        set_user_session(uid, "dep_trc20_tx", {"wallet": wallet, "start_ms": start_ms})
        kb = types.InlineKeyboardMarkup()
        kb.add(StyledInlineButton(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        text = (
            "💎 <b>USDT (TRC20) — Auto Verified Deposit</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📌 <b>TRC20 Wallet Address:</b>\n<code>{safe_html(wallet)}</code>\n"
            "🌐 <b>Network:</b> <code>TRON (TRC20)</code>\n\n"
            "1️⃣ Send your desired <b>USDT (TRC20)</b> to the address above.\n"
            "2️⃣ Paste the <b>Transaction Hash (TxID)</b> here right now.\n\n"
            "⚡ <i>Auto-verified on TRON blockchain in seconds!</i>"
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, trc20_txid_step, wallet, start_ms)

    elif method == "binance":
        b_uid = get_setting("binance_uid", "").strip()
        if not b_uid:
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="deposit_menu"))
            return bot.edit_message_text(f"⚠️ Binance UID not set yet. Contact {SUPPORT}.", call.message.chat.id, call.message.message_id, reply_markup=kb)
        start_ms = int(time.time() * 1000)
        set_user_session(uid, "dep_binance_tx", {"uid": b_uid, "start_ms": start_ms})
        kb = types.InlineKeyboardMarkup()
        kb.add(StyledInlineButton(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        text = (
            "🟡 <b>Binance Pay / UID Deposit</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🆔 <b>Binance Pay UID:</b> <code>{safe_html(b_uid)}</code>\n"
            "💵 <b>Currency:</b> <code>USDT</code>\n\n"
            "1️⃣ Send <b>USDT</b> to the Binance UID above.\n"
            "2️⃣ Send your <b>Order ID / Transaction ID</b> or screenshot here."
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, binance_tx_step, b_uid, start_ms)

    elif method in ("bkash", "nagad"):
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        m_title = "bKash" if method == "bkash" else "Nagad"
        number = get_setting("bkash_number" if method == "bkash" else "nagad_number", "017XXXXXXXX")
        set_user_session(uid, "dep_bd_usdt_amt", {"method": method, "rate": rate, "number": number})

        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            types.InlineKeyboardButton("$1", callback_data=f"dep_qamt:{method}:1"),
            types.InlineKeyboardButton("$2", callback_data=f"dep_qamt:{method}:2"),
            types.InlineKeyboardButton("$5", callback_data=f"dep_qamt:{method}:5"),
            types.InlineKeyboardButton("$10", callback_data=f"dep_qamt:{method}:10"),
        )
        kb.row(StyledInlineButton(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        text = (
            f"📱 <b>{m_title} Send Money Deposit</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"💱 <b>Daily Market USDT Rate:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"📊 <i>({safe_html(src)})</i>\n\n"
            "💵 <b>আপনি কত ডলার ($) ডিপোজিট করতে চান?</b>\n"
            "নিচের বাটন সিলেক্ট করুন অথবা সরাসরি সংখ্যা লিখে পাঠান (যেমন: <code>2</code>):"
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, bd_deposit_usdt_step, method, rate, number)

def trc20_txid_step(message, wallet, start_ms):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "❌ Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    txid = (message.text or "").strip()
    wait_m = bot.reply_to(message, "⏳ <i>Checking TRON Blockchain for your TRC20 TxID...</i>")
    ok, amt_usdt, info_msg = verify_trc20_transaction(txid, wallet, min_timestamp_ms=start_ms)
    if ok and amt_usdt > 0:
        clear_user_session(message.from_user.id)
        mark_tx_used(txid, "TRC20", message.from_user.id, amt_usdt)
        with db() as con:
            cur = con.execute(
                "INSERT INTO deposit_requests(user_id, amount, method_name, tx_id, note, status) VALUES(?,?,'USDT (TRC20) Auto',?,?,'approved')",
                (message.from_user.id, amt_usdt, txid, "Auto-Verified via TronScan")
            )
            dep_id = cur.lastrowid
            con.commit()
        supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
        new_bal = add_user_balance(message.from_user.id, amt_usdt)
        bot.edit_message_text(
            f"✅ <b>TRC20 Deposit Auto-Verified!</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"💵 <b>Credited:</b> <code>+${amt_usdt:.2f} USDT</code>\n"
            f"💰 <b>New Balance:</b> <code>${new_bal:.2f} USDT</code>",
            wait_m.chat.id, wait_m.message_id, reply_markup=main_menu_kb(message.from_user.id), parse_mode="HTML"
        )
        try:
            bot.send_message(ADMIN_ID, f"⚡ <b>TRC20 Auto-Verified!</b>\n👤 {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>) | +${amt_usdt:.2f} USDT")
        except Exception:
            pass
    else:
        bot.edit_message_text(f"{info_msg}\n\n👉 Send a valid <b>TRC20 TxID</b> or /cancel:", wait_m.chat.id, wait_m.message_id, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(message.chat.id, trc20_txid_step, wallet, start_ms)

def binance_tx_step(message, b_uid, start_ms):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "❌ Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    tx_ref = (message.text or message.caption or "").strip()
    file_id = message.photo[-1].file_id if message.photo else (message.document.file_id if message.document else None)

    if tx_ref and not file_id:
        api_cfg, ok, amt_usdt, msg_info = verify_binance_pay_transaction(tx_ref, min_timestamp_ms=start_ms)
        if api_cfg:
            if ok and amt_usdt > 0:
                clear_user_session(message.from_user.id)
                mark_tx_used(tx_ref, "BinancePay", message.from_user.id, amt_usdt)
                with db() as con:
                    cur = con.execute(
                        "INSERT INTO deposit_requests(user_id, amount, method_name, tx_id, note, status) VALUES(?,?,'Binance Pay Auto',?,?,'approved')",
                        (message.from_user.id, amt_usdt, tx_ref, "Auto-Verified via Binance API")
                    )
                    dep_id = cur.lastrowid
                    con.commit()
                supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
                new_bal = add_user_balance(message.from_user.id, amt_usdt)
                bot.reply_to(
                    message,
                    f"✅ <b>Binance Pay Auto-Verified!</b>\n💵 +${amt_usdt:.2f} USDT | 💰 Balance: ${new_bal:.2f} USDT",
                    reply_markup=main_menu_kb(message.from_user.id)
                )
                return
            else:
                bot.reply_to(message, f"{msg_info}\n\nSend valid Binance Order/Tx ID or screenshot (or /cancel):")
                return bot.register_next_step_handler_by_chat_id(message.chat.id, binance_tx_step, b_uid, start_ms)

    clear_user_session(message.from_user.id)
    with db() as con:
        cur = con.execute(
            "INSERT INTO deposit_requests(user_id, amount, method_name, tx_id, screenshot_file, note, status) VALUES(?,0,'Binance UID',?,?,?,'pending')",
            (message.from_user.id, tx_ref, file_id, tx_ref or "Screenshot")
        )
        dep_id = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    bot.reply_to(message, f"✅ <b>Binance Deposit Submitted (#DEP{dep_id})</b>\n⏳ Admin will verify shortly.", reply_markup=main_menu_kb(message.from_user.id))
    adm_kb = types.InlineKeyboardMarkup(row_width=2)
    adm_kb.add(
        StyledInlineButton("✏️ Enter USDT & Approve", style="success", callback_data=f"adm_dep_edit:{dep_id}"),
        StyledInlineButton("❌ Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
        types.InlineKeyboardButton("💬 Message User", callback_data=f"adm_msg_u:{message.from_user.id}"),
    )
    cap = f"🟡 <b>New Binance UID Deposit (#DEP{dep_id})</b>\n👤 {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)\n🆔 Ref: <code>{safe_html(tx_ref or 'Screenshot')}</code>"
    try:
        if file_id and message.photo:
            bot.send_photo(ADMIN_ID, file_id, caption=cap, reply_markup=adm_kb)
        else:
            bot.send_message(ADMIN_ID, cap, reply_markup=adm_kb)
    except Exception:
        pass

@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_qamt:"))
def cb_dep_qamt(call):
    _, method, amt_s = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    number = get_setting("bkash_number" if method == "bkash" else "nagad_number", "017XXXXXXXX")
    show_bd_send_money_instruction(call.message.chat.id, call.from_user.id, method, float(amt_s), rate, number, edit_msg_id=call.message.message_id)

def bd_deposit_usdt_step(message, method, rate, number):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "❌ Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)
    try:
        usdt_amt = round(float((message.text or "").strip()), 2)
        if usdt_amt <= 0:
            raise ValueError()
    except Exception:
        bot.reply_to(message, "❌ Invalid number (e.g. <code>2</code>) or /cancel:")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, bd_deposit_usdt_step, method, rate, number)

    show_bd_send_money_instruction(message.chat.id, message.from_user.id, method, usdt_amt, rate, number)

def show_bd_send_money_instruction(chat_id, user_id, method, usdt_amt: float, rate: float, number: str, edit_msg_id=None):
    m_title = "bKash" if method == "bkash" else "Nagad"
    bdt_total = round(usdt_amt * rate, 2)
    set_user_session(user_id, "dep_bd_proof", {"method": m_title, "usdt_amt": usdt_amt, "bdt_total": bdt_total, "rate": rate})

    kb = types.InlineKeyboardMarkup()
    kb.add(StyledInlineButton(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))

    text = (
        f"📱 <b>{m_title} Send Money — পেমেন্ট নির্দেশনা</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💵 <b>আপনার ডিপোজিট:</b> <code>${usdt_amt:.2f} USDT</code>\n"
        f"💱 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
        f"🇧🇩 <b>মোট সেন্ড মানি করতে হবে:</b> <code>৳{bdt_total:.2f} টাকা</code>\n\n"
        f"📲 <b>{m_title} Personal Number:</b> <code>{safe_html(number)}</code>\n"
        "📌 <b>পেমেন্টের ধরন:</b> অবশ্যই <b>Send Money</b> করতে হবে!\n\n"
        f"⚠️ <b>বিকাশ/নগদে ডিপোজিট সংক্রান্ত কোনো সমস্যা হলে তাৎক্ষণিক {SUPPORT} এর সাথে যোগাযোগ করুন।</b>\n\n"
        "📸 টাকা Send Money করে পেমেন্টের <b>Screenshot (Photo)</b> অথবা <b>TrxID</b> এখানে পাঠান:"
    )
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

    bot.register_next_step_handler_by_chat_id(chat_id, bd_deposit_proof_step, m_title, usdt_amt, bdt_total, rate)

def process_bd_deposit_proof(message, m_title, usdt_amt, bdt_total, rate):
    clear_user_session(message.from_user.id)
    bot.clear_step_handler_by_chat_id(message.chat.id)

    file_id = message.photo[-1].file_id if message.photo else (message.document.file_id if message.document else None)
    is_photo = bool(message.photo)
    note = message.caption or message.text or "No TrxID"

    with db() as con:
        cur = con.execute(
            """INSERT INTO deposit_requests(user_id, amount, bdt_amount, usdt_rate, method_name, screenshot_file, note, status)
               VALUES(?,?,?,?,?,?,?,'pending')""",
            (message.from_user.id, usdt_amt, bdt_total, rate, f"{m_title} Send Money", file_id, note)
        )
        dep_id = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    bot.reply_to(
        message,
        f"✅ <b>{m_title} Deposit Submitted! (#DEP{dep_id})</b>\n"
        f"💵 <b>USDT:</b> <code>${usdt_amt:.2f}</code> | 🇧🇩 <code>৳{bdt_total:.2f}</code>\n"
        f"⏳ Admin will approve shortly. Any issue: {SUPPORT}",
        reply_markup=main_menu_kb(message.from_user.id)
    )

    adm_kb = types.InlineKeyboardMarkup(row_width=2)
    adm_kb.add(
        StyledInlineButton(f"✅ Approve (${usdt_amt:.2f} USDT)", style="success", callback_data=f"adm_dep_ok:{dep_id}"),
        types.InlineKeyboardButton("✏️ Edit USDT & Approve", callback_data=f"adm_dep_edit:{dep_id}"),
        StyledInlineButton("❌ Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
        types.InlineKeyboardButton("💬 Message User", callback_data=f"adm_msg_u:{message.from_user.id}"),
    )
    cap = (
        f"🔔 <b>New {m_title} Send Money (#DEP{dep_id})</b>\n"
        f"👤 {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)\n"
        f"💵 <b>USDT:</b> <code>${usdt_amt:.2f}</code> | 🇧🇩 <b>Expected BDT:</b> <code>৳{bdt_total:.2f}</code>\n"
        f"📝 <b>Note/TrxID:</b> <code>{safe_html(note[:250])}</code>"
    )
    try:
        if is_photo and file_id:
            bot.send_photo(ADMIN_ID, file_id, caption=cap, reply_markup=adm_kb)
        elif file_id:
            bot.send_document(ADMIN_ID, file_id, caption=cap, reply_markup=adm_kb)
        else:
            bot.send_message(ADMIN_ID, cap, reply_markup=adm_kb)
    except Exception:
        pass

def bd_deposit_proof_step(message, m_title, usdt_amt, bdt_total, rate):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "❌ Deposit cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    if not message.photo and not message.document and not (message.text and len(message.text.strip()) >= 4):
        bot.reply_to(message, "⚠️ Send payment <b>Screenshot</b> or <b>TrxID</b> (or /cancel):")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, bd_deposit_proof_step, m_title, usdt_amt, bdt_total, rate)

    process_bd_deposit_proof(message, m_title, usdt_amt, bdt_total, rate)

@bot.message_handler(content_types=["photo", "document"])
def handle_unexpected_media(message):
    state_type, payload = get_user_session(message.from_user.id)
    if state_type == "dep_bd_proof" and payload:
        return process_bd_deposit_proof(
            message, payload.get("method", "bKash"),
            float(payload.get("usdt_amt", 1.0)),
            float(payload.get("bdt_total", 122.0)),
            float(payload.get("rate", 122.0))
        )
    elif state_type == "dep_binance_tx" and payload:
        return binance_tx_step(message, payload.get("uid", ""), payload.get("start_ms", 0))
    elif state_type == "live_chat":
        return live_chat_user_step(message)

# ============================================================
#  PRODUCT VIEW & WALLET PURCHASE
# ============================================================
@bot.callback_query_handler(func=lambda c: c.data.startswith("prod:") or c.data.startswith("qty:"))
def cb_product(call):
    if not require_verified_call(call):
        return
    parts = call.data.split(":")
    pid = int(parts[1])
    qty = max(1, min(999, int(parts[2]) if len(parts) >= 3 else 1))
    bot.answer_callback_query(call.id, f"🔢 Qty: {qty}x" if call.data.startswith("qty:") else "")
    render_product_page(call.message.chat.id, call.from_user.id, pid, qty, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("oos_alert:"))
def cb_oos_alert(call):
    bot.answer_callback_query(call.id, t(call.from_user.id, "oos_alert"), show_alert=True)

@bot.callback_query_handler(func=lambda c: c.data.startswith("buy_bal:"))
def cb_buy_bal(call):
    if not require_verified_call(call):
        return
    parts = call.data.split(":")
    pid = int(parts[1])
    qty = max(1, int(parts[2])) if len(parts) >= 3 else 1
    uid = call.from_user.id

    p = get_product(pid)
    if not p or not p["active"]:
        return bot.answer_callback_query(call.id, "Product not found!", show_alert=True)

    stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
    if stk <= 0 or stk < qty:
        return bot.answer_callback_query(call.id, f"Out of Stock! Available: {stk}", show_alert=True)

    unit_price = float(p["price"]) if p["price"] is not None else 0.0
    total_price = round(unit_price * qty, 2)
    bal = get_user_balance(uid)
    if bal < total_price:
        bot.answer_callback_query(call.id, f"❌ Need ${total_price:.2f}, Balance: ${bal:.2f}", show_alert=True)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            StyledInlineButton(t(uid, "btn_add_bal"), style="success", callback_data="deposit_menu"),
            types.InlineKeyboardButton("⬅️ Back", callback_data=f"prod:{pid}:{qty}"),
        )
        try:
            return bot.edit_message_text(t(uid, "insuff_bal", total=total_price, bal=bal), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            return

    bot.answer_callback_query(call.id, "⚡ Processing...")
    new_bal = add_user_balance(uid, -total_price)
    order_code = f"ORD-{uuid.uuid4().hex[:6].upper()}"
    api_pid = p["api_product_id"]
    api_vid = p["api_variant_id"]
    api_base = p["api_base_price"] or str(unit_price)
    c_title = clean_product_title(p["title"])

    with db() as con:
        cur = con.execute(
            """INSERT INTO orders(
                order_code, user_id, product_id, api_product_id, api_variant_id,
                product_title, quantity, price, api_unit_price, payment_method,
                screenshot_file, payment_note, status
            ) VALUES (?,?,?,?,?,?,?,?,?,'Wallet Balance',NULL,'Instant Wallet Purchase','pending_approval')""",
            (order_code, uid, p["id"], api_pid, api_vid, c_title, qty, total_price, api_base)
        )
        oid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("orders", "id", oid)

    order_row = get_order(oid)
    if api_pid:
        ok, deliv_text, api_oid = fulfill_order_via_api(order_row)
        if ok:
            new_stk = max(0, stk - qty)
            with db() as con:
                con.execute("UPDATE orders SET status='delivered', delivery_data=?, api_order_id=?, updated_at=datetime('now') WHERE id=?", (deliv_text, api_oid, oid))
                con.execute("UPDATE products SET stock_int=?, stock_display=? WHERE id=?", (new_stk, str(new_stk), pid))
                con.commit()
            supabase_sync_row_by_pk("orders", "id", oid)
            supabase_sync_row_by_pk("products", "id", pid)

            u_kb = types.InlineKeyboardMarkup(row_width=1)
            u_kb.add(
                types.InlineKeyboardButton(t(uid, "btn_orders"), callback_data=f"my_ord:{oid}"),
                StyledInlineButton(t(uid, "btn_shop"), style="success", callback_data="shop_folders"),
            )
            try:
                bot.edit_message_text(
                    f"🎉 <b>Order Delivered!</b>\n━━━━━━━━━━━━━━━━━━━━\n"
                    f"🆔 <b>Order ID:</b> <code>{order_code}</code>\n"
                    f"📦 <b>Product:</b> {safe_html(c_title)} (x{qty})\n"
                    f"💵 <b>Paid:</b> <code>${total_price:.2f} USDT</code>\n"
                    f"💰 <b>Remaining Balance:</b> <code>${new_bal:.2f} USDT</code>\n━━━━━━━━━━━━━━━━━━━━\n"
                    f"🎁 <b>Credentials:</b>\n{deliv_text}",
                    call.message.chat.id, call.message.message_id, reply_markup=u_kb, parse_mode="HTML"
                )
            except Exception:
                bot.send_message(call.message.chat.id, f"🎁 {order_code}:\n{deliv_text}", reply_markup=u_kb)

            send_purchase_alert_to_channel(pid, call.from_user.first_name, call.from_user.username, qty, c_title, remaining_stock=new_stk)
            return
        else:
            add_user_balance(uid, total_price)
            with db() as con:
                con.execute("UPDATE orders SET status='rejected', delivery_data=?, updated_at=datetime('now') WHERE id=?", (deliv_text, oid))
                con.commit()
            supabase_sync_row_by_pk("orders", "id", oid)
            return bot.send_message(
                call.message.chat.id,
                f"⚠️ <b>Error:</b> <code>{safe_html(deliv_text)}</code>\n💰 <b>${total_price:.2f} USDT</b> refunded to your wallet.",
                reply_markup=main_menu_kb(uid)
            )

    # Manual product delivery
    adm_kb = types.InlineKeyboardMarkup(row_width=2)
    adm_kb.add(
        StyledInlineButton("✍️ Deliver Manually", style="success", callback_data=f"adm_ord_man:{oid}"),
        StyledInlineButton("❌ Reject & Refund", style="danger", callback_data=f"adm_ord_no:{oid}"),
        types.InlineKeyboardButton("💬 Message User", callback_data=f"adm_msg_u:{uid}"),
    )
    try:
        bot.send_message(ADMIN_ID, f"🔔 <b>New Manual Order {order_code}</b>\n👤 {uid} | 📦 {safe_html(c_title)} x{qty} | ${total_price:.2f}", reply_markup=adm_kb)
    except Exception:
        pass
    bot.edit_message_text(f"✅ Order <code>{order_code}</code> placed! Admin will deliver shortly.", call.message.chat.id, call.message.message_id, reply_markup=main_menu_kb(uid))

# ============================================================
#  USER ORDERS HISTORY
# ============================================================
def show_user_orders_view(chat_id, user_id, edit_msg_id=None):
    user_orders = get_user_orders(user_id, limit=15)
    if not user_orders:
        kb = types.InlineKeyboardMarkup()
        kb.add(
            StyledInlineButton(t(user_id, "btn_shop"), style="success", callback_data="shop_folders"),
            types.InlineKeyboardButton(t(user_id, "btn_back_main"), callback_data="main"),
        )
        msg_txt = t(user_id, "no_orders")
        if edit_msg_id:
            try:
                return bot.edit_message_text(msg_txt, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
            except Exception:
                pass
        return bot.send_message(chat_id, msg_txt, reply_markup=kb, parse_mode="HTML")

    kb = types.InlineKeyboardMarkup(row_width=1)
    for o in user_orders:
        kb.add(types.InlineKeyboardButton(
            f"{o['order_code']} | {clean_product_title(o['product_title'])[:16]} x{o['quantity'] or 1} ({o['status']})",
            callback_data=f"my_ord:{o['id']}"
        ))
    kb.add(types.InlineKeyboardButton(t(user_id, "btn_back_main"), callback_data="main"))
    text = t(user_id, "orders_history")
    if edit_msg_id:
        try:
            return bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data == "orders")
def cb_orders(call):
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    show_user_orders_view(call.message.chat.id, call.from_user.id, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("my_ord:"))
def cb_my_ord_detail(call):
    if not require_verified_call(call):
        return
    oid = int(call.data.split(":")[1])
    uid = call.from_user.id
    o = get_order(oid)
    if not o or o["user_id"] != uid:
        return bot.answer_callback_query(call.id, "Order not found!", show_alert=True)
    bot.answer_callback_query(call.id)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton(t(uid, "ask_admin"), callback_data=f"msg_ord:{o['id']}"),
        types.InlineKeyboardButton(t(uid, "btn_orders"), callback_data="orders"),
    )
    deliv_section = f"\n\n🎁 <b>Credentials:</b>\n━━━━━━━━━━━━━━━━━━━━\n{o['delivery_data']}" if o["delivery_data"] else ""
    text = (
        f"🧾 <b>Order — {o['order_code']}</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Product:</b> {safe_html(clean_product_title(o['product_title']))} (x{o['quantity'] or 1})\n"
        f"💵 <b>Paid:</b> <code>${float(o['price'] or 0):.2f} USDT</code>\n"
        f"📌 <b>Status:</b> <b>{safe_html(o['status'].upper())}</b>\n"
        f"🕒 <b>Date:</b> <code>{o['created_at']}</code>"
        f"{deliv_section}"
    )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass

# ============================================================
#  LIVE CHAT SYSTEM
# ============================================================
def start_user_live_chat(chat_id, user_id, context_label="Live Chat Support", edit_msg_id=None):
    set_user_session(user_id, "live_chat", {"context": context_label})
    kb = types.InlineKeyboardMarkup()
    kb.add(StyledInlineButton(t(user_id, "live_chat_end_btn"), style="danger", callback_data="end_live_chat"))
    text = t(user_id, "live_chat_on", ctx=safe_html(context_label))
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(chat_id, live_chat_user_step)

@bot.callback_query_handler(func=lambda c: c.data == "live_chat" or c.data.startswith("req_prod:") or c.data.startswith("msg_ord:"))
def cb_live_chat(call):
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    ctx = "General Support"
    if call.data.startswith("req_prod:"):
        p = get_product(int(call.data.split(":")[1]))
        if p:
            ctx = f"Product: {clean_product_title(p['title'])}"
    elif call.data.startswith("msg_ord:"):
        o = get_order(int(call.data.split(":")[1]))
        if o:
            ctx = f"Order {o['order_code']}"
    start_user_live_chat(call.message.chat.id, call.from_user.id, ctx, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "end_live_chat")
def cb_end_live_chat(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    clear_user_session(call.from_user.id)
    bot.answer_callback_query(call.id, "Ended")
    uid = call.from_user.id
    try:
        bot.edit_message_text(t(uid, "live_chat_ended"), call.message.chat.id, call.message.message_id, reply_markup=main_menu_kb(uid), parse_mode="HTML")
    except Exception:
        pass

def live_chat_user_step(message):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, t(message.from_user.id, "live_chat_ended"), reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    state_type, payload = get_user_session(message.from_user.id)
    if state_type != "live_chat":
        return

    ctx = (payload or {}).get("context", "Live Chat")
    msg_preview = message.text or message.caption or "[Media]"
    with db() as con:
        cur = con.execute("INSERT INTO live_chat_messages(user_id, sender, message_text) VALUES(?,?,?)", (message.from_user.id, "user", msg_preview[:500]))
        mid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("live_chat_messages", "id", mid)

    adm_kb = types.InlineKeyboardMarkup(row_width=1)
    adm_kb.add(StyledInlineButton(f"💬 Reply to {message.from_user.first_name or 'User'}", style="success", callback_data=f"adm_msg_u:{message.from_user.id}"))
    header = f"💬 <b>Live Chat</b> ({safe_html(ctx)})\n👤 {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)"
    try:
        bot.send_message(ADMIN_ID, header)
        bot.copy_message(ADMIN_ID, message.chat.id, message.message_id, reply_markup=adm_kb)
        bot.reply_to(message, t(message.from_user.id, "live_chat_sent"))
    except Exception as e:
        bot.reply_to(message, f"❌ Failed: {e}")

    bot.register_next_step_handler_by_chat_id(message.chat.id, live_chat_user_step)

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_msg_u:"))
def cb_admin_msg_user(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
    target_uid = int(call.data.split(":")[1])
    bot.answer_callback_query(call.id)
    kb = types.InlineKeyboardMarkup()
    kb.add(StyledInlineButton("❌ Cancel", style="danger", callback_data="adm:back_edit"))
    bot.send_message(call.message.chat.id, f"💬 Reply to <code>{target_uid}</code>:", reply_markup=kb)
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_to_user_step, target_uid)

def admin_to_user_step(message, target_uid):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
        return handle_bottom_reply_buttons(message)

    with db() as con:
        cur = con.execute("INSERT INTO live_chat_messages(user_id, sender, message_text) VALUES(?,?,?)", (target_uid, "admin", (message.text or message.caption or "[Media]")[:500]))
        mid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("live_chat_messages", "id", mid)

    user_reply_kb = types.InlineKeyboardMarkup()
    user_reply_kb.add(types.InlineKeyboardButton(t(target_uid, "btn_chat"), callback_data="live_chat"))
    try:
        bot.send_message(target_uid, "📩 <b>Admin Reply:</b>\n━━━━━━━━━━━━━━━━━━━━")
        bot.copy_message(target_uid, message.chat.id, message.message_id, reply_markup=user_reply_kb)
        bot.reply_to(message, f"✅ Delivered to <code>{target_uid}</code>!", reply_markup=admin_kb())
    except Exception as e:
        bot.reply_to(message, f"❌ Failed: {e}", reply_markup=admin_kb())

@bot.callback_query_handler(func=lambda c: c.data == "about")
def cb_about(call):
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(t(uid, "btn_back_main"), callback_data="main"))
    try:
        bot.edit_message_text(t(uid, "about_msg"), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass

# ============================================================
#  ADMIN DEPOSIT & ORDER APPROVAL HANDLERS
# ============================================================
@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_dep_ok:") or c.data.startswith("adm_dep_no:") or c.data.startswith("adm_dep_edit:"))
def cb_admin_deposit_decision(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
    act, dep_id_s = call.data.split(":")
    dep_id = int(dep_id_s)

    with db() as con:
        dep = con.execute("SELECT * FROM deposit_requests WHERE id=?", (dep_id,)).fetchone()
        if not dep:
            return bot.answer_callback_query(call.id, "Deposit not found!", show_alert=True)
        if dep["status"] != "pending":
            return bot.answer_callback_query(call.id, f"Already {dep['status']}!", show_alert=True)

        if act == "adm_dep_edit":
            bot.answer_callback_query(call.id)
            kb = types.InlineKeyboardMarkup()
            kb.add(StyledInlineButton("❌ Cancel", style="danger", callback_data="adm:back_edit"))
            bot.send_message(call.message.chat.id, f"✏️ Enter USDT for #DEP{dep_id} (User {dep['user_id']}):", reply_markup=kb)
            return bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_edit_deposit_step, dep_id)

        if act == "adm_dep_ok":
            con.execute("UPDATE deposit_requests SET status='approved' WHERE id=?", (dep_id,))
            con.commit()
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            new_bal = add_user_balance(dep["user_id"], dep["amount"])
            bot.answer_callback_query(call.id, "✅ Approved!")
            try:
                bot.send_message(
                    dep["user_id"],
                    f"🎉 <b>Deposit Approved! (#DEP{dep_id})</b>\n💵 +${float(dep['amount']):.2f} USDT\n💰 Balance: ${new_bal:.2f} USDT",
                    reply_markup=main_menu_kb(dep["user_id"])
                )
            except Exception:
                pass
            bot.send_message(call.message.chat.id, f"✅ #DEP{dep_id} approved. New balance: ${new_bal:.2f}")
        else:
            con.execute("UPDATE deposit_requests SET status='rejected' WHERE id=?", (dep_id,))
            con.commit()
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            bot.answer_callback_query(call.id, "❌ Rejected!")
            try:
                bot.send_message(dep["user_id"], f"❌ Deposit #DEP{dep_id} rejected. Contact {SUPPORT}.", reply_markup=main_menu_kb(dep["user_id"]))
            except Exception:
                pass
            bot.send_message(call.message.chat.id, f"❌ #DEP{dep_id} rejected.")

def admin_edit_deposit_step(message, dep_id):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        custom_usdt = float(message.text.strip())
        if custom_usdt <= 0:
            raise ValueError()
    except Exception:
        return bot.reply_to(message, "❌ Invalid number.", reply_markup=admin_kb())

    with db() as con:
        dep = con.execute("SELECT * FROM deposit_requests WHERE id=?", (dep_id,)).fetchone()
        if not dep or dep["status"] != "pending":
            return bot.reply_to(message, "⚠️ Already processed.", reply_markup=admin_kb())
        con.execute("UPDATE deposit_requests SET amount=?, status='approved' WHERE id=?", (custom_usdt, dep_id))
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    new_bal = add_user_balance(dep["user_id"], custom_usdt)
    try:
        bot.send_message(
            dep["user_id"],
            f"🎉 <b>Deposit Approved!</b>\n💵 +${custom_usdt:.2f} USDT\n💰 Balance: ${new_bal:.2f} USDT",
            reply_markup=main_menu_kb(dep["user_id"])
        )
    except Exception:
        pass
    bot.reply_to(message, f"✅ #DEP{dep_id} approved (+${custom_usdt:.2f} USDT)!", reply_markup=admin_kb())

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_ord_man:") or c.data.startswith("adm_ord_no:"))
def cb_admin_order_decision(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
    act, oid_s = call.data.split(":")
    oid = int(oid_s)
    o = get_order(oid)
    if not o:
        return bot.answer_callback_query(call.id, "Order not found!", show_alert=True)

    if act == "adm_ord_man":
        bot.answer_callback_query(call.id)
        kb = types.InlineKeyboardMarkup()
        kb.add(StyledInlineButton("❌ Cancel", style="danger", callback_data="adm:back_edit"))
        bot.send_message(call.message.chat.id, f"✍️ Send credentials for <code>{o['order_code']}</code>:", reply_markup=kb)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, manual_deliver_step, oid)
    else:
        with db() as con:
            con.execute("UPDATE orders SET status='rejected', updated_at=datetime('now') WHERE id=?", (oid,))
            con.commit()
        supabase_sync_row_by_pk("orders", "id", oid)
        if o["payment_method"] == "Wallet Balance":
            add_user_balance(o["user_id"], float(o["price"] or 0))
        bot.answer_callback_query(call.id, "❌ Rejected & Refunded")
        try:
            bot.send_message(o["user_id"], f"❌ Order <code>{o['order_code']}</code> rejected &amp; refunded.", reply_markup=main_menu_kb(o["user_id"]))
        except Exception:
            pass

def manual_deliver_step(message, oid):
    if message.from_user.id != ADMIN_ID:
        return
    o = get_order(oid)
    if not o:
        return bot.reply_to(message, "❌ Order not found.")

    deliv_content = safe_html(message.text or message.caption or "Delivered")
    with db() as con:
        con.execute("UPDATE orders SET status='delivered', delivery_data=?, updated_at=datetime('now') WHERE id=?", (deliv_content, oid))
        con.commit()
    supabase_sync_row_by_pk("orders", "id", oid)

    u_info = get_user_info(o["user_id"])
    p_info = get_product(o["product_id"]) if o["product_id"] else None
    rem_stk = int(p_info["stock_int"]) if (p_info and p_info["stock_int"] is not None) else 1
    try:
        bot.send_message(
            o["user_id"],
            f"🎉 <b>Order Delivered!</b>\n🆔 <code>{o['order_code']}</code>\n📦 {safe_html(clean_product_title(o['product_title']))} (x{o['quantity'] or 1})\n━━━━━━━━━━━━━━━━━━━━\n🎁 {deliv_content}",
            reply_markup=main_menu_kb(o["user_id"])
        )
        bot.reply_to(message, f"✅ Order {o['order_code']} delivered!", reply_markup=admin_kb())
        if u_info and o["product_id"]:
            send_purchase_alert_to_channel(o["product_id"], u_info["first_name"], u_info["username"], int(o["quantity"] or 1), o["product_title"], remaining_stock=rem_stk)
    except Exception as e:
        bot.reply_to(message, f"❌ Failed: {e}", reply_markup=admin_kb())

# ============================================================
#  COMPLETE ADMIN PANEL (ALL BOT FEATURES MANAGED HERE)
# ============================================================
def admin_kb():
    pend_ords = len(get_pending_orders())
    pend_deps = len(get_pending_deposits())
    g_mk = get_global_markup()
    oos_m = get_setting("out_of_stock_mode", "red")
    oos_lbl = "Red Button" if oos_m == "red" else "Hide Out-of-Stock"
    sb_lbl = "☁️ Supabase ✅" if supabase_is_configured() else "☁️ Supabase ⚠️"

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📊 Dashboard", callback_data="adm:dash"),
        types.InlineKeyboardButton(f"🧾 Pending ({pend_ords} Ord / {pend_deps} Dep)", callback_data="adm:pend_queue"),
        StyledInlineButton("➕ Add New Product", style="success", callback_data="adm:addprod"),
        types.InlineKeyboardButton("📦 Products & Descriptions", callback_data="adm:products"),
        types.InlineKeyboardButton(f"💲 Global Markup (+${g_mk:.2f})", callback_data="adm:markup_menu"),
        make_stock_button(f"Out-of-Stock: {oos_lbl}", oos_m != "red", callback_data="adm:toggle_oos"),
        types.InlineKeyboardButton("🌐 API Sync Now (30s Auto)", callback_data="adm:api_menu"),
        types.InlineKeyboardButton("📁 Manage Categories", callback_data="adm:folders_mgr"),
        types.InlineKeyboardButton("💳 Deposit, Crypto & Rate", callback_data="adm:dep_settings"),
        types.InlineKeyboardButton("💰 User Balances & List", callback_data="adm:users:0"),
        types.InlineKeyboardButton("💬 Live Chats / Msg User", callback_data="adm:live_chats"),
        types.InlineKeyboardButton(sb_lbl, callback_data="adm:supabase_menu"),
        types.InlineKeyboardButton("📢 Broadcast (All)", callback_data="adm:broadcast_all"),
        types.InlineKeyboardButton("🛍️ Broadcast Product", callback_data="adm:bcast_prod_menu"),
        StyledInlineButton("❌ Close", style="danger", callback_data="adm:close"),
    )
    return kb

def show_admin_panel(chat_id):
    rate, src = get_live_usdt_bdt_rate()
    text = (
        "⚙️ <b>NEXORA Admin Control Panel</b>\n"
        f"👥 <b>Users:</b> <code>{user_count():,}</code> | 📦 <b>Products:</b> <code>{product_count()}</code>\n"
        f"💲 <b>Global Markup:</b> <code>+${get_global_markup():.2f}</code> | 💱 <b>Rate:</b> <code>৳{rate:.2f}</code>\n"
        f"☁️ <b>Supabase:</b> <code>{'Connected ✅' if supabase_is_configured() else 'Not Set ⚠️'}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "বটের সকল ফিচার (প্রোডাক্ট অ্যাড ও বিবরণ, প্রাইস মার্কআপ, লাইভ রেট, ডিপোজিট, লাইভ চ্যাট, Supabase) এখান থেকে কন্ট্রোল করুন 👇"
    )
    bot.send_message(chat_id, text, reply_markup=admin_kb())

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm:"))
def cb_admin(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "❌ Unauthorized", show_alert=True)
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    action = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)

    if action == "dash":
        st, bal_data = api_get_balance()
        api_bal = f"${bal_data.get('available_balance', 'N/A')}" if st == 200 and isinstance(bal_data, dict) else f"Err({st})"
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        text = (
            "📊 <b>Live Bot Dashboard</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👥 <b>Total Users:</b> <code>{user_count():,}</code> (Today: {today_user_count()})\n"
            f"✅ <b>Verified (Both Channels):</b> <code>{verified_count():,}</code>\n"
            f"📦 <b>Active Products:</b> <code>{product_count()}</code>\n"
            f"🌐 <b>Pandora API Balance:</b> <code>{safe_html(api_bal)}</code>\n"
            f"💲 <b>Global Markup:</b> <code>+${get_global_markup():.2f}</code>\n"
            f"💱 <b>Daily USDT/BDT Rate:</b> <code>৳{rate:.2f}</code> ({safe_html(src)})\n"
            f"☁️ <b>Supabase Cloud:</b> <code>{'Connected ✅' if supabase_is_configured() else 'Not Configured'}</code>"
        )
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🔄 Refresh", callback_data="adm:dash"), types.InlineKeyboardButton("⬅️ Back", callback_data="adm:back_edit"))
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass

    elif action == "supabase_menu":
        url_b, _ = get_supabase_creds()
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            StyledInlineButton("☁️ Push All Data to Supabase Now", style="success", callback_data="adm:sb_push"),
            types.InlineKeyboardButton("♻️ Recover All Data from Supabase", callback_data="adm:sb_pull"),
            types.InlineKeyboardButton("🔗 Set Supabase URL", callback_data="adm:set_cfg:supabase_url"),
            types.InlineKeyboardButton("🔑 Set Supabase Key", callback_data="adm:set_cfg:supabase_key"),
            types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"),
        )
        text = (
            "☁️ <b>Supabase Cloud Persistence &amp; Recovery</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🔗 <b>Project URL:</b> <code>{safe_html(url_b or 'Not Set')}</code>\n"
            f"🛡️ <b>Status:</b> <code>{'Connected ✅' if supabase_is_configured() else 'Not Configured ⚠️'}</code>\n\n"
            "সকল ইউজার, ভাষা, ব্যালেন্স, ডিপোজিট হিস্ট্রি, অর্ডার এবং প্রোডাক্ট রিয়েল-টাইমে Supabase-এ সেভ হয়।"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "sb_push":
        ok, msg_txt = supabase_push_all()
        bot.send_message(call.message.chat.id, f"{'✅' if ok else '❌'} {safe_html(msg_txt)}", reply_markup=admin_kb())

    elif action == "sb_pull":
        ok, msg_txt = supabase_pull_all()
        bot.send_message(call.message.chat.id, f"{'✅' if ok else '❌'} {safe_html(msg_txt)}", reply_markup=admin_kb())

    elif action == "toggle_oos":
        cur = get_setting("out_of_stock_mode", "red")
        set_setting("out_of_stock_mode", "hide" if cur == "red" else "red")
        try:
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        except Exception:
            pass

    elif action == "markup_menu":
        g_mk = get_global_markup()
        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            types.InlineKeyboardButton("-$0.10", callback_data="adm:mk_delta:-0.10"),
            types.InlineKeyboardButton("-$0.05", callback_data="adm:mk_delta:-0.05"),
            types.InlineKeyboardButton("+$0.05", callback_data="adm:mk_delta:0.05"),
            types.InlineKeyboardButton("+$0.10", callback_data="adm:mk_delta:0.10"),
        )
        kb.row(
            types.InlineKeyboardButton("Set $0.20", callback_data="adm:mk_set:0.20"),
            types.InlineKeyboardButton("Set $0.30", callback_data="adm:mk_set:0.30"),
            types.InlineKeyboardButton("Set $0.50", callback_data="adm:mk_set:0.50"),
        )
        kb.row(types.InlineKeyboardButton("✍️ Enter Custom Markup ($)", callback_data="adm:mk_custom"))
        kb.row(types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"))
        bot.edit_message_text(f"💲 <b>Global API Markup:</b> <code>+${g_mk:.2f} USDT</code>", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("mk_delta:") or action.startswith("mk_set:"):
        val = float(action.split(":")[1])
        new_mk = max(0.0, round((get_global_markup() + val) if action.startswith("mk_delta:") else val, 2))
        set_setting("global_markup", f"{new_mk:.2f}")
        cnt = recalculate_all_global_markup_prices(new_mk)
        call.data = "adm:markup_menu"
        cb_admin(call)
        bot.send_message(call.message.chat.id, f"✅ Global markup updated to +${new_mk:.2f} ({cnt} products updated)!")

    elif action == "mk_custom":
        bot.edit_message_text("✍️ Send custom Global Markup (e.g. <code>0.25</code>):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, custom_global_markup_step)

    elif action == "api_menu":
        st, bal_data = api_get_balance()
        bal_str = f"${bal_data.get('available_balance', '0.00')} USD" if st == 200 and isinstance(bal_data, dict) else f"Status {st}"
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            StyledInlineButton("🔄 Sync All Products & Stock Now", style="success", callback_data="adm:api_sync_now"),
            types.InlineKeyboardButton("🔑 Change Pandora API Key", callback_data="adm:api_setkey"),
            types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"),
        )
        bot.edit_message_text(
            f"🌐 <b>Pandora Digital API</b>\n💰 Balance: <code>{safe_html(bal_str)}</code>\n⏱️ Auto-Sync: Every 30s (Auto-adds new products)",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML"
        )

    elif action == "api_sync_now":
        ok, msg_txt, _ = sync_products_from_pandora_api(import_new=True, notify_stock_alerts=True)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:api_menu"))
        bot.edit_message_text(f"{'✅' if ok else '❌'} {safe_html(msg_txt)}", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "api_setkey":
        bot.edit_message_text("🔑 Send new Pandora API Key:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: (set_setting("pandora_api_key", m.text.strip()), bot.reply_to(m, "✅ Updated!", reply_markup=admin_kb())))

    elif action == "dep_settings":
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        text = (
            "💳 <b>Deposit, Auto-Verify &amp; Daily Rate Settings</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"💎 TRC20 Wallet: <code>{safe_html(get_setting('trc20_wallet', '') or 'Not Set')}</code>\n"
            f"🟡 Binance UID: <code>{safe_html(get_setting('binance_uid', '') or 'Not Set')}</code>\n"
            f"🔐 Binance API: <code>{'Configured ✅' if get_setting('binance_api_key', '') else 'Not Set'}</code>\n"
            f"📱 bKash: <code>{safe_html(get_setting('bkash_number', ''))}</code> | Nagad: <code>{safe_html(get_setting('nagad_number', ''))}</code>\n"
            f"💱 Active Rate: <code>৳{rate:.2f}</code> ({safe_html(src)})"
        )
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("💎 Set TRC20 Wallet", callback_data="adm:set_cfg:trc20_wallet"),
            types.InlineKeyboardButton("🟡 Set Binance UID", callback_data="adm:set_cfg:binance_uid"),
            types.InlineKeyboardButton("🔑 Set Binance Key", callback_data="adm:set_cfg:binance_api_key"),
            types.InlineKeyboardButton("🔒 Set Binance Secret", callback_data="adm:set_cfg:binance_api_secret"),
            types.InlineKeyboardButton("📱 Set bKash Number", callback_data="adm:set_cfg:bkash_number"),
            types.InlineKeyboardButton("📱 Set Nagad Number", callback_data="adm:set_cfg:nagad_number"),
            types.InlineKeyboardButton("💱 BDT Rate (0=Daily Market)", callback_data="adm:set_cfg:manual_usdt_bdt_rate"),
            types.InlineKeyboardButton("🔄 Refresh Market Rate", callback_data="adm:dep_settings"),
            types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"),
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("set_cfg:"):
        key = action.split(":")[1]
        bot.edit_message_text(f"✍️ Send new value for <code>{safe_html(key)}</code> (or /cancel):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, set_config_key_step, key)

    elif action == "pend_queue":
        p_deps = get_pending_deposits()
        p_ords = get_pending_orders()
        kb = types.InlineKeyboardMarkup(row_width=1)
        for d in p_deps[:10]:
            kb.add(types.InlineKeyboardButton(f"💳 #DEP{d['id']} | {d['method_name']} | ${float(d['amount'] or 0):.2f}", callback_data=f"adm:dep_view:{d['id']}"))
        for o in p_ords[:10]:
            kb.add(types.InlineKeyboardButton(f"🧾 {o['order_code']} | {clean_product_title(o['product_title'])[:16]}", callback_data=f"adm:ord_view:{o['id']}"))
        kb.add(types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"))
        bot.edit_message_text(f"🧾 <b>Pending Queue</b>\n💳 Deposits: {len(p_deps)} | 📦 Orders: {len(p_ords)}", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("dep_view:"):
        did = int(action.split(":")[1])
        with db() as con:
            d = con.execute("SELECT * FROM deposit_requests WHERE id=?", (did,)).fetchone()
        if not d:
            return
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            StyledInlineButton(f"✅ Approve (${float(d['amount'] or 0):.2f})", style="success", callback_data=f"adm_dep_ok:{did}"),
            types.InlineKeyboardButton("✏️ Edit USDT & Approve", callback_data=f"adm_dep_edit:{did}"),
            StyledInlineButton("❌ Reject", style="danger", callback_data=f"adm_dep_no:{did}"),
            types.InlineKeyboardButton("⬅️ Back", callback_data="adm:pend_queue"),
        )
        txt = f"💳 <b>#DEP{did}</b> | User: <code>{d['user_id']}</code>\n💵 ${float(d['amount'] or 0):.2f} (৳{float(d['bdt_amount'] or 0):.2f})\n📝 {safe_html(d['note'])}"
        if d["screenshot_file"]:
            try:
                bot.send_photo(call.message.chat.id, d["screenshot_file"], caption=txt, reply_markup=kb)
                return
            except Exception:
                pass
        bot.send_message(call.message.chat.id, txt, reply_markup=kb)

    elif action.startswith("ord_view:"):
        oid = int(action.split(":")[1])
        o = get_order(oid)
        if not o:
            return
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            StyledInlineButton("✍️ Deliver Manually", style="success", callback_data=f"adm_ord_man:{oid}"),
            StyledInlineButton("❌ Reject & Refund", style="danger", callback_data=f"adm_ord_no:{oid}"),
            types.InlineKeyboardButton("💬 Message User", callback_data=f"adm_msg_u:{o['user_id']}"),
            types.InlineKeyboardButton("⬅️ Back", callback_data="adm:pend_queue"),
        )
        bot.edit_message_text(f"🧾 {o['order_code']} | User {o['user_id']}\n📦 {safe_html(o['product_title'])} x{o['quantity']}", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "products":
        prods = all_products(include_inactive=False)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(StyledInlineButton("➕ Add New Product (Step-by-Step)", style="success", callback_data="adm:addprod"))
        for p in prods[:45]:
            pr_val = float(p["price"]) if p["price"] is not None else 0.0
            stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
            kb.add(make_stock_button(f"{clean_product_title(p['title'])[:24]} | ${pr_val:.2f} | Stock: {stk}", stk > 0, callback_data=f"adm:edit:{p['id']}"))
        kb.add(types.InlineKeyboardButton("⬅️ Back to Admin", callback_data="adm:back_edit"))
        bot.edit_message_text("📦 <b>Products &amp; Descriptions Manager</b>", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    # Guided Step-by-Step New Product Wizard
    elif action == "addprod":
        bot.edit_message_text(
            "➕ <b>নতুন প্রোডাক্ট যোগ করুন (ধাপ ১/৬)</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "📦 প্রোডাক্টের <b>নাম (Title)</b> লিখে পাঠান (বা /cancel):",
            call.message.chat.id, call.message.message_id
        )
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, addprod_step_title)

    elif action.startswith("edit:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if not p:
            return
        pr_val = float(p["price"]) if p["price"] is not None else 0.0
        stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
        is_home = bool(p["is_home"] == 1)
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(types.InlineKeyboardButton("📁 Move Inside Folder" if is_home else "🏠 Put on Home", callback_data=f"adm:toggle_home:{pid}"))
        kb.row(make_stock_button("📢 Broadcast Product + [BUY NOW]", stk > 0, callback_data=f"adm:bcast_prod:{pid}"))
        kb.add(
            types.InlineKeyboardButton("💵 Edit Price", callback_data=f"adm:eprice:{pid}"),
            types.InlineKeyboardButton("🔄 Reset Global Markup", callback_data=f"adm:reset_mk:{pid}"),
            types.InlineKeyboardButton("✏️ Edit Title", callback_data=f"adm:etitle:{pid}"),
            types.InlineKeyboardButton("📝 Edit বিবরণ (Desc)", callback_data=f"adm:einfo:{pid}"),
            types.InlineKeyboardButton("📁 Change Folder", callback_data=f"adm:efolder:{pid}"),
            types.InlineKeyboardButton("📦 Edit Stock", callback_data=f"adm:estock:{pid}"),
            types.InlineKeyboardButton("🔗 Edit API ID", callback_data=f"adm:eapi:{pid}"),
            types.InlineKeyboardButton("➖ -$0.10", callback_data=f"adm:qprice:{pid}:-0.10"),
            types.InlineKeyboardButton("➕ +$0.10", callback_data=f"adm:qprice:{pid}:0.10"),
            StyledInlineButton("🗑 Delete", style="danger", callback_data=f"adm:del:{pid}"),
            types.InlineKeyboardButton("⬅️ Back", callback_data="adm:products"),
        )
        bot.edit_message_text(
            f"📦 <b>{safe_html(clean_product_title(p['title']))}</b>\n"
            f"💵 Price: <code>${pr_val:.2f}</code> | Stock: <code>{stk}</code> | API ID: <code>{safe_html(p['api_product_id'] or 'Manual')}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n{clean_product_info(p['info_text'])[:600]}",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML"
        )

    elif action.startswith("reset_mk:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if p and p["api_base_price"] is not None:
            new_p = max(0.01, round(float(p["api_base_price"]) + get_global_markup(), 2))
            with db() as con:
                con.execute("UPDATE products SET custom_markup=NULL, price=? WHERE id=?", (new_p, pid))
                con.commit()
            supabase_sync_row_by_pk("products", "id", pid)
        call.data = f"adm:edit:{pid}"
        return cb_admin(call)

    elif action.startswith("toggle_home:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if p:
            with db() as con:
                con.execute("UPDATE products SET is_home=? WHERE id=?", (0 if p["is_home"] == 1 else 1, pid))
                con.commit()
            supabase_sync_row_by_pk("products", "id", pid)
        call.data = f"adm:edit:{pid}"
        return cb_admin(call)

    elif action.startswith("qprice:"):
        _, pid_s, delta_s = action.split(":")
        pid, delta = int(pid_s), float(delta_s)
        p = get_product(pid)
        if p:
            new_p = max(0.01, round(float(p["price"] or 0) + delta, 2))
            api_b = float(p["api_base_price"]) if p["api_base_price"] is not None else new_p
            with db() as con:
                con.execute("UPDATE products SET price=?, custom_markup=? WHERE id=?", (new_p, round(new_p - api_b, 4), pid))
                con.commit()
            supabase_sync_row_by_pk("products", "id", pid)
        call.data = f"adm:edit:{pid}"
        return cb_admin(call)

    elif action.startswith("eprice:"):
        pid = int(action.split(":")[1])
        bot.edit_message_text("💵 Send new Price (USDT):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: edit_price_step(m, pid))

    elif action.startswith("etitle:"):
        pid = int(action.split(":")[1])
        bot.edit_message_text("✏️ Send new Title:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: edit_field(m, pid, "title"))

    elif action.startswith("einfo:"):
        pid = int(action.split(":")[1])
        bot.edit_message_text("📝 প্রোডাক্টের নতুন <b>বিবরণ (Description)</b> লিখে পাঠান:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: edit_field(m, pid, "info_text"))

    elif action.startswith("estock:"):
        pid = int(action.split(":")[1])
        bot.edit_message_text("📦 Send stock integer:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: edit_stock_step(m, pid))

    elif action.startswith("eapi:"):
        pid = int(action.split(":")[1])
        bot.edit_message_text("🔗 Send API Product ID (or <code>none</code>):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: edit_api_id_step(m, pid))

    elif action.startswith("efolder:"):
        pid = int(action.split(":")[1])
        kb = types.InlineKeyboardMarkup(row_width=2)
        for f in get_active_folders()[:24]:
            kb.add(types.InlineKeyboardButton(f["name"], callback_data=f"adm:setfolder:{pid}:{f['id']}"))
        kb.row(types.InlineKeyboardButton("⬅️ Back", callback_data=f"adm:edit:{pid}"))
        bot.edit_message_text("📁 Select folder:", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action.startswith("setfolder:"):
        _, pid_s, fid_s = action.split(":")
        f_row = get_folder_by_id(int(fid_s))
        if f_row:
            with db() as con:
                con.execute("UPDATE products SET folder_name=?, is_home=0 WHERE id=?", (f_row["name"], int(pid_s)))
                con.commit()
            supabase_sync_row_by_pk("products", "id", int(pid_s))
        call.data = f"adm:edit:{pid_s}"
        return cb_admin(call)

    elif action.startswith("del:"):
        pid = int(action.split(":")[1])
        with db() as con:
            con.execute("UPDATE products SET active=0 WHERE id=?", (pid,))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        bot.edit_message_text("🗑 Product deleted.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())

    elif action == "folders_mgr":
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(types.InlineKeyboardButton("➕ Add New Folder", callback_data="adm:folder_add"))
        for f in get_active_folders()[:24]:
            kb.add(types.InlineKeyboardButton(f"🗑 {f['name']}", callback_data=f"adm:folder_del:{f['id']}"))
        kb.row(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:back_edit"))
        bot.edit_message_text("📁 <b>Manage Categories</b>", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "folder_add":
        bot.edit_message_text("📁 Send new Category name:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: (ensure_folder_exists(m.text), bot.reply_to(m, "✅ Added!", reply_markup=admin_kb())))

    elif action.startswith("folder_del:"):
        fid = int(action.split(":")[1])
        with db() as con:
            con.execute("UPDATE custom_folders SET active=0 WHERE id=?", (fid,))
            con.commit()
        supabase_sync_row_by_pk("custom_folders", "id", fid)
        call.data = "adm:folders_mgr"
        return cb_admin(call)

    elif action.startswith("users:"):
        page = int(action.split(":")[1])
        per_page = 10
        offset = page * per_page
        with db() as con:
            users_list = con.execute("SELECT * FROM users ORDER BY joined_at DESC LIMIT ? OFFSET ?", (per_page, offset)).fetchall()
        lines = [f"👥 <b>Bot Users ({user_count()})</b>\n━━━━━━━━━━━━━━━━━━━━\n"]
        for idx, u in enumerate(users_list, offset + 1):
            lines.append(f"<b>{idx}.</b> {safe_html(u['first_name'])} (<code>{u['user_id']}</code>) | 🌐 {u['lang'] or 'N/A'} | 💰 ${float(u['balance'] or 0):.2f}")
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(types.InlineKeyboardButton("💰 Edit User Balance", callback_data="adm:user_bal"))
        nav = []
        if page > 0:
            nav.append(types.InlineKeyboardButton("⬅️ Prev", callback_data=f"adm:users:{page-1}"))
        if offset + per_page < user_count():
            nav.append(types.InlineKeyboardButton("Next ➡️", callback_data=f"adm:users:{page+1}"))
        if nav:
            kb.add(*nav)
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:back_edit"))
        bot.edit_message_text("\n".join(lines), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "live_chats":
        with db() as con:
            recent = con.execute("SELECT user_id, message_text FROM live_chat_messages GROUP BY user_id ORDER BY id DESC LIMIT 12").fetchall()
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("✉️ Message User by ID", callback_data="adm:msg_prompt"))
        for r in recent:
            u = get_user_info(r["user_id"])
            kb.add(types.InlineKeyboardButton(f"💬 {u['first_name'] if u else r['user_id']}: {str(r['message_text'])[:18]}", callback_data=f"adm_msg_u:{r['user_id']}"))
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:back_edit"))
        bot.edit_message_text("💬 <b>Live Chat Conversations</b>", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "msg_prompt":
        bot.edit_message_text("✍️ Send target <b>User ID</b>:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_msg_uid_step)

    elif action == "user_bal":
        bot.edit_message_text("💰 Format: <code>UserID | +5</code> or <code>UserID | 10</code>:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_balance_step)

    elif action == "bcast_prod_menu":
        kb = types.InlineKeyboardMarkup(row_width=1)
        for p in all_products(include_inactive=False)[:30]:
            stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
            kb.add(make_stock_button(f"📢 {clean_product_title(p['title'])} (${float(p['price'] or 0):.2f})", stk > 0, callback_data=f"adm:bcast_prod:{p['id']}"))
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:back_edit"))
        bot.edit_message_text("🛍️ Select Product to Broadcast:", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action.startswith("bcast_prod:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if not p:
            return
        pr_val = float(p["price"] or 0)
        stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
        promo_text = f"🔥 <b>{safe_html(clean_product_title(p['title']))}</b>\n━━━━━━━━━━━━━━━━━━━━\n{clean_product_info(p['info_text'])}\n\n💵 <b>Price:</b> <code>${pr_val:.2f} USDT</code>"
        buy_kb = types.InlineKeyboardMarkup()
        buy_kb.add(make_stock_button(f"🛒 BUY NOW — ${pr_val:.2f}", stk > 0, callback_data=f"prod:{pid}:1"))
        ok = fail = 0
        for uid in all_user_ids():
            try:
                bot.send_message(uid, promo_text, reply_markup=buy_kb)
                ok += 1
            except Exception:
                fail += 1
        bot.edit_message_text(f"✅ Product Broadcast Done! Sent: {ok} | Failed: {fail}", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())

    elif action == "broadcast_all":
        bot.edit_message_text("📢 Send message to broadcast to ALL users (or /cancel):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, broadcast_all_step)

    elif action == "close":
        bot.delete_message(call.message.chat.id, call.message.message_id)

    elif action == "back_edit":
        show_admin_panel(call.message.chat.id)

# ---------------- STEP-BY-STEP NEW PRODUCT WIZARD ----------------
def addprod_step_title(message):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    title = clean_product_title(message.text or "")
    if not title:
        return bot.reply_to(message, "❌ Invalid title. Cancelled.", reply_markup=admin_kb())
    bot.reply_to(message, f"💵 <b>ধাপ ২/৬:</b> <code>{safe_html(title)}</code> এর দাম (Price USDT) লিখুন (যেমন: <code>1.50</code>):")
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_price, {"title": title})

def addprod_step_price(message, data):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    try:
        data["price"] = round(float(message.text.strip()), 2)
    except Exception:
        bot.reply_to(message, "❌ সঠিক দাম লিখুন (যেমন: <code>1.50</code>):")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_price, data)
    bot.reply_to(message, "📝 <b>ধাপ ৩/৬:</b> প্রোডাক্টের বিস্তারিত <b>বিবরণ (Description)</b> লিখে পাঠান:")
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_desc, data)

def addprod_step_desc(message, data):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    desc = (message.text or "").strip()
    data["info_text"] = f"📦 <b>{safe_html(data['title'])}</b>\n━━━━━━━━━━━━━━━━━━━━\n\n📝 {safe_html(desc)}"
    bot.reply_to(message, "📦 <b>ধাপ ৪/৬:</b> কতগুলো <b>স্টক (Stock)</b> থাকবে সংখ্যায় লিখুন (যেমন: <code>50</code>):")
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock, data)

def addprod_step_stock(message, data):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    try:
        data["stock"] = max(0, int(message.text.strip()))
    except Exception:
        bot.reply_to(message, "❌ সঠিক সংখ্যা লিখুন (যেমন: <code>50</code>):")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock, data)
    bot.reply_to(message, "📁 <b>ধাপ ৫/৬:</b> ক্যাটাগরি/ফোল্ডারের নাম লিখুন (যেমন: <code>🤖 GEMINI / AI</code>) অথবা <code>skip</code> লিখুন:")
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_folder, data)

def addprod_step_folder(message, data):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    txt = (message.text or "").strip()
    data["folder"] = get_product_category(data["title"]) if txt.lower() == "skip" or not txt else txt
    bot.reply_to(message, "🔗 <b>ধাপ ৬/৬:</b> API Product ID থাকলে লিখুন, অথবা ম্যানুয়াল প্রোডাক্ট হলে <code>skip</code> লিখুন:")
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_finish, data)

def addprod_step_finish(message, data):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    txt = (message.text or "").strip()
    api_pid = None if (not txt or txt.lower() in ("skip", "none")) else txt

    ensure_folder_exists(data["folder"])
    with db() as con:
        cur = con.execute(
            """INSERT INTO products(
                title, info_text, price, api_product_id, api_base_price, custom_markup,
                is_home, folder_name, stock_display, stock_int, active
            ) VALUES(?,?,?,?,?,0.0,0,?,?,?,1)""",
            (data["title"], data["info_text"], data["price"], api_pid, str(data["price"]), data["folder"], str(data["stock"]), data["stock"])
        )
        pid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("🏠 Put Directly on Shop Home", callback_data=f"adm:toggle_home:{pid}"),
        types.InlineKeyboardButton("✏️ Edit Product", callback_data=f"adm:edit:{pid}"),
        types.InlineKeyboardButton("⬅️ Admin Panel", callback_data="adm:back_edit"),
    )
    bot.reply_to(
        message,
        f"✅ <b>নতুন প্রোডাক্ট যুক্ত হয়েছে!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>নাম:</b> {safe_html(data['title'])}\n"
        f"💵 <b>দাম:</b> <code>${data['price']:.2f} USDT</code>\n"
        f"📦 <b>স্টক:</b> <code>{data['stock']}</code>\n"
        f"📁 <b>ক্যাটাগরি:</b> {safe_html(data['folder'])}",
        reply_markup=kb
    )

# ---------------- OTHER ADMIN STEP HANDLERS ----------------
def custom_global_markup_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        new_mk = max(0.0, round(float(message.text.strip()), 2))
        set_setting("global_markup", f"{new_mk:.2f}")
        cnt = recalculate_all_global_markup_prices(new_mk)
        bot.reply_to(message, f"✅ Global Markup set to +${new_mk:.2f} ({cnt} products updated)!", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "❌ Invalid amount.", reply_markup=admin_kb())

def set_config_key_step(message, key):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    set_setting(key, (message.text or "").strip())
    bot.reply_to(message, f"✅ <code>{safe_html(key)}</code> updated &amp; synced!", reply_markup=admin_kb())

def admin_balance_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        uid_s, amt_s = [x.strip() for x in message.text.split("|", 1)]
        target_uid = int(uid_s)
        if amt_s.startswith("+") or amt_s.startswith("-"):
            new_b = add_user_balance(target_uid, float(amt_s))
        else:
            set_user_balance(target_uid, float(amt_s))
            new_b = get_user_balance(target_uid)
        bot.reply_to(message, f"✅ User <code>{target_uid}</code> balance: <code>${new_b:.2f} USDT</code>", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "❌ Format: <code>UserID | +5</code>", reply_markup=admin_kb())

def admin_msg_uid_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        target_uid = int(message.text.strip())
        bot.reply_to(message, f"✍️ Send message for User <code>{target_uid}</code>:")
        bot.register_next_step_handler_by_chat_id(message.chat.id, admin_to_user_step, target_uid)
    except Exception:
        bot.reply_to(message, "❌ Invalid ID.", reply_markup=admin_kb())

def edit_price_step(message, pid):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        new_p = round(float(message.text.strip()), 2)
        p = get_product(pid)
        api_b = float(p["api_base_price"]) if p and p["api_base_price"] is not None else new_p
        with db() as con:
            con.execute("UPDATE products SET price=?, custom_markup=? WHERE id=?", (new_p, round(new_p - api_b, 4), pid))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        bot.reply_to(message, f"✅ Price updated to <code>${new_p:.2f}</code>!", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "❌ Invalid price.", reply_markup=admin_kb())

def edit_stock_step(message, pid):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        stk = max(0, int(message.text.strip()))
        with db() as con:
            con.execute("UPDATE products SET stock_int=?, stock_display=? WHERE id=?", (stk, str(stk), pid))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        bot.reply_to(message, f"✅ Stock set to <code>{stk}</code>!", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "❌ Invalid integer.", reply_markup=admin_kb())

def edit_api_id_step(message, pid):
    if message.from_user.id != ADMIN_ID:
        return
    val = (message.text or "").strip()
    if val.lower() == "none":
        val = None
    with db() as con:
        con.execute("UPDATE products SET api_product_id=? WHERE id=?", (val, pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    bot.reply_to(message, "✅ API Product ID updated!", reply_markup=admin_kb())

def edit_field(message, pid, field):
    if message.from_user.id != ADMIN_ID:
        return
    if field == "title":
        val = clean_product_title(message.text)
    else:
        p = get_product(pid)
        p_title = clean_product_title(p["title"]) if p else "Product"
        val = f"📦 <b>{safe_html(p_title)}</b>\n━━━━━━━━━━━━━━━━━━━━\n\n📝 {safe_html((message.text or '').strip())}"
    with db() as con:
        con.execute(f"UPDATE products SET {field}=? WHERE id=?", (val, pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    bot.reply_to(message, "✅ Updated &amp; synced!", reply_markup=admin_kb())

def broadcast_all_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "❌ Cancelled.", reply_markup=admin_kb())
    ok = fail = 0
    for uid in all_user_ids():
        try:
            bot.copy_message(uid, message.chat.id, message.message_id)
            ok += 1
        except Exception:
            fail += 1
    bot.reply_to(message, f"✅ Broadcast Done! Sent: {ok} | Failed: {fail}", reply_markup=admin_kb())

# ============================================================
#  BACKGROUND SCHEDULERS (30s API, 10m DAILY RATE, 60s SUPABASE)
# ============================================================
def periodic_api_sync_30s():
    try:
        sync_products_from_pandora_api(import_new=True, notify_stock_alerts=True)
    except Exception as e:
        log.warning(f"30s API sync error: {e}")

def periodic_usdt_rate_refresh():
    try:
        get_live_usdt_bdt_rate(force_refresh=True)
    except Exception as e:
        log.warning(f"Daily USDT rate refresh error: {e}")

def periodic_supabase_sync_60s():
    try:
        if supabase_is_configured():
            supabase_push_all()
    except Exception as e:
        log.warning(f"60s Supabase sync error: {e}")

def main():
    global BOT_USERNAME
    init_db()
    ensure_extended_schema()

    if supabase_is_configured():
        try:
            _, msg = supabase_pull_all()
            log.info(f"Supabase Startup Recovery: {msg}")
        except Exception as e:
            log.warning(f"Supabase startup pull skipped: {e}")

    try:
        get_live_usdt_bdt_rate(force_refresh=True)
    except Exception:
        pass

    try:
        me = bot.get_me()
        BOT_USERNAME = me.username or ""
        log.info(f"Bot Username: @{BOT_USERNAME}")
    except Exception as e:
        log.warning(f"Could not resolve bot username: {e}")

    try:
        sync_products_from_pandora_api(import_new=True, notify_stock_alerts=False)
    except Exception as e:
        log.warning(f"Startup API sync skipped: {e}")

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(periodic_api_sync_30s, "interval", seconds=30, max_instances=1, coalesce=True)
    scheduler.add_job(periodic_usdt_rate_refresh, "interval", minutes=10, max_instances=1, coalesce=True)
    scheduler.add_job(periodic_supabase_sync_60s, "interval", seconds=60, max_instances=1, coalesce=True)
    scheduler.start()

    log.info("Bot started. Polling...")
    bot.infinity_polling(skip_pending=True, timeout=30)

if __name__ == "__main__":
    main()
