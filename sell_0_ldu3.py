# ============================================================
#  Nexora / Gemini Shop Bot — Multi-Language & Supabase Edition
#  Languages: Bangla, English, Hindi, Malay, Arabic, Urdu (PK)
#  Native Full Green (In Stock) & Full Red (Out of Stock) Buttons
#  Run: python bot.py
# ============================================================
import os
import re
import random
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException
from apscheduler.schedulers.background import BackgroundScheduler

# ---------------- CONFIG ----------------
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or ""
ADMIN_ID = int(os.getenv("ADMIN_ID", "7930734250"))

# ---- Local config file (2026-12-06): all cloud keys live in
# config.json next to this script (never hardcoded in code).
# config.json is created on the server at deploy time from the
# credentials file; env vars take precedence over the file.
# TODO: fetch the Supabase service_role key + the Firebase DB secret /
# service-account JSON from the dashboards and put them in config.json.
# Until then the anon key + locked RLS mean cloud writes are denied
# (logged as warnings) — local bot behaviour is unaffected.
_CONFIG = {}
try:
    _cfg_path = Path(__file__).with_name("config.json")
    if _cfg_path.exists():
        _CONFIG = json.loads(_cfg_path.read_text(encoding="utf-8"))
except Exception as e:
    print("config.json not loaded:", e)

def _cfg(key, default=""):
    v = os.getenv(key)
    if v:
        return v.strip()
    v = _CONFIG.get(key)
    return str(v).strip() if v is not None else default

# Supabase Cloud Config (Persistent Database & Auto-Recovery)
SUPABASE_URL = _cfg("SUPABASE_URL").rstrip("/")
SUPABASE_KEY = _cfg("SUPABASE_KEY")
SUPABASE_SERVICE_KEY = _cfg("SUPABASE_SERVICE_KEY")
# Firebase Realtime Database (project "zenbio-pro-sellbot", locked rules)
FIREBASE_URL = _cfg("FIREBASE_URL").rstrip("/")
FIREBASE_SECRET = _cfg("FIREBASE_SECRET")
# Surokkha Pay auto-deposit (2026-12-06): bKash/Nagad auto-verify via
# surokkhait.com. The key lives ONLY in config.json on the VPS (from
# the Surokkha dashboard Overview page) - never hardcoded, never in git.
SUROKKHA_API_KEY = _cfg("SUROKKHA_API_KEY")
SUROKKHA_BASE_URL = _cfg("SUROKKHA_BASE_URL", "https://surokkhait.com").rstrip("/")
SUROKKHA_WEBHOOK_URL = _cfg("SUROKKHA_WEBHOOK_URL")
# Merchant personal numbers on the Surokkha account (owner's elder
# brother's account, confirmed 2026-12-06): buyers pay to these.
SUROKKHA_BKASH_NUMBER = "01335645479"
SUROKKHA_NAGAD_NUMBER = "01876685711"
SUROKKHA_POLL_INTERVAL_S = 60      # verify-payment check cadence
SUROKKHA_POLL_TIMEOUT_S = 30 * 60  # stop polling after 30 minutes
# Binance auto-pay (2026-12-07): USDT deposit detection via the Binance
# Spot Wallet API. The key is Reading-only (deposit history only - the
# bot NEVER trades or withdraws) and lives ONLY in config.json on the
# VPS (Binance dashboard -> API Management) or env vars - never
# hardcoded, never in git. The SECRET is still missing - the owner
# pastes key+secret into ~/sell-bot/config.json himself.
BINANCE_API_KEY = _cfg("BINANCE_API_KEY")
BINANCE_API_SECRET = _cfg("BINANCE_API_SECRET")
BINANCE_BASE_URL = _cfg("BINANCE_BASE_URL", "https://api.binance.com").rstrip("/")
BINANCE_POLL_INTERVAL_S = 60      # deposit-history check cadence
BINANCE_POLL_TIMEOUT_S = 30 * 60  # stop polling after 30 minutes
# Public inbox link shown above the delivered Gmail on Muse accounts
YOPMAIL_URL = "https://yopmail.com/"

# Referral rewards (2026-12-07 — replaces the old $0.60 first-purchase reward):
# - $0.005 to the referrer when a referred user joins the group and verifies
#   (10 completed refers = $0.05).
# - 5% of every approved deposit by a referred user (bKash / Nagad / Binance
#   all count — deposits are stored in USDT at the market rate, so BDT
#   deposits count too).
# - $10 bonus once when a referred user's total deposits reach $100.
REFERRAL_JOIN_REWARD = 0.005
REFERRAL_DEPOSIT_RATE = 0.05
REFERRAL_MILESTONE_TOTAL = 100.0
REFERRAL_MILESTONE_BONUS = 10.0

# Mandatory Force-Join Channels (Both Strictly Enforced!)
CHANNEL_1_URL = "https://t.me/DARK67HACK"
CHANNEL_1_ID = "@DARK67HACK"

CHANNEL_2_URL = "https://t.me/DARK67HACK"
CHANNEL_2_ID = "@DARK67HACK"

# Announcement / support group "K" — first force-join gate (2026-12-07).
GROUP_URL = "https://t.me/+nX_3ZO2JDYk2MzY1"

# Stock Alert & Purchase Update Channels
STOCK_CHANNEL_ID = "@DARK67HACK"
PURCHASE_CHANNEL_ID = "@DARK67HACK"

SUPPORT = "@COBRA_VC_LIVE"
DB_PATH = Path("bot.db")

# Welcome photo shown on /start: picture on top, description below it
# (photo message with caption). Telegram file_id or a direct image URL.
# Empty = text-only welcome (current behaviour). The user will send the
# photo later — paste its file_id / URL here.
WELCOME_PHOTO = ""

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
# Only Bangla + English (redesign spec): /start asks one of these two.
SUPPORTED_LANGS = {
    "bn": "বাংলা",
    "en": "English",
}


# ---------------------------------------------------------------------------
# REDESIGN HELPERS (spec 2026-12-04): language, fancy text, working icon.
# ---------------------------------------------------------------------------
_BOLD_SERIF_UPPER = {
    "A": "𝐀", "B": "𝐁", "C": "𝐂", "D": "𝐃", "E": "𝐄", "F": "𝐅", "G": "𝐆",
    "H": "𝐇", "I": "𝐈", "J": "𝐉", "K": "𝐊", "L": "𝐋", "M": "𝐌", "N": "𝐍",
    "O": "𝐎", "P": "𝐏", "Q": "𝐐", "R": "𝐑", "S": "𝐒", "T": "𝐓", "U": "𝐔",
    "V": "𝐕", "W": "𝐖", "X": "𝐗", "Y": "𝐘", "Z": "𝐙",
}
_BOLD_SERIF_LOWER = {
    "a": "𝐚", "b": "𝐛", "c": "𝐜", "d": "𝐝", "e": "𝐞", "f": "𝐟", "g": "𝐠",
    "h": "𝐡", "i": "𝐢", "j": "𝐣", "k": "𝐤", "l": "𝐥", "m": "𝐦", "n": "𝐧",
    "o": "𝐨", "p": "𝐩", "q": "𝐪", "r": "𝐫", "s": "𝐬", "t": "𝐭", "u": "𝐮",
    "v": "𝐯", "w": "𝐰", "x": "𝐱", "y": "𝐲", "z": "𝐳",
}
_BOLD_SERIF_DIGIT = {
    "0": "𝟎", "1": "𝟏", "2": "𝟐", "3": "𝟑", "4": "𝟒",
    "5": "𝟓", "6": "𝟔", "7": "𝟕", "8": "𝟖", "9": "𝟗",
}


def fancy(text: str) -> str:
    """English text in the bold serif display font of the redesign spec."""
    out = []
    for ch in str(text or ""):
        if ch in _BOLD_SERIF_UPPER:
            out.append(_BOLD_SERIF_UPPER[ch])
        elif ch in _BOLD_SERIF_LOWER:
            out.append(_BOLD_SERIF_LOWER[ch])
        elif ch in _BOLD_SERIF_DIGIT:
            out.append(_BOLD_SERIF_DIGIT[ch])
        else:
            out.append(ch)
    return "".join(out)


def _with_work_icon(text: str, plain: bool = False) -> str:
    """Append the working icon (spec) to a button label, keeping it short.
    Button labels use the bold-serif display font (fancy) for Latin letters
    and digits; icons, Bangla text and the working icon pass through
    unchanged. The byte cap below applies to the converted text.
    Set plain=True for labels that must stay fully readable in plain text
    (product labels with title/price/stock, Back buttons) — fancy() is
    skipped so the 60-byte cap cannot truncate them."""
    txt = str(text or "").strip()
    if not plain:
        txt = fancy(txt)
    if txt.endswith("⬩➤"):
        return txt
    if len((txt + " ⬩➤").encode("utf-8")) > 60:
        cut = txt.encode("utf-8")[:57]
        txt = cut.decode("utf-8", errors="ignore").rstrip()
    return txt + " ⬩➤"


def ibtn(text, plain=False, **kwargs):
    """Inline button with the working icon (used in place of InlineKeyboardButton)."""
    return types.InlineKeyboardButton(text=_with_work_icon(text, plain=plain), **kwargs)


def sbtn(text, plain=False, **kwargs):
    """Styled inline button with the working icon (used in place of StyledInlineButton)."""
    return StyledInlineButton(text=_with_work_icon(text, plain=plain), **kwargs)


# KeyboardButton.style needs pyTelegramBotAPI >= 4.31.0 (Bot API 9.4).
# Probe once at import so an older telebot falls back to unstyled buttons
# instead of crashing the bot with TypeError at /start.
try:
    types.KeyboardButton(text="x", style="success")
    _KB_STYLE_OK = True
except TypeError:
    _KB_STYLE_OK = False


def kbtn(text, plain=False, **kwargs):
    """Reply-keyboard button with the working icon (used in place of KeyboardButton).
    Green (style="success") like the inline buttons — Bot API 9.4 KeyboardButton.style."""
    if _KB_STYLE_OK:
        kwargs.setdefault("style", "success")
    return types.KeyboardButton(text=_with_work_icon(text, plain=plain), **kwargs)


def is_bn(user_id: int) -> bool:
    return (get_user_lang(user_id) or "en") == "bn"


def product_in_stock(p) -> bool:
    """Manual products are always buyable (no stock); auto ones need stock."""
    dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
    if dtype == "manual":
        return True
    if is_shared_product(p):
        return shared_remaining(p["id"], p) > 0
    if p["api_product_id"]:
        stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
        return stk > 0
    return count_unsold_stock(p["id"]) > 0


def deposit_menu_kb(uid, rate):
    """Deposit menu: bKash / Nagad manual (Send Money + TrxID) + Binance Auto."""
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn("✪ bKash", callback_data="dep_method:bkash", style="success"),
        sbtn("✪ Nagad", callback_data="dep_method:nagad", style="success"),
        sbtn("✪ Binance (Auto)", callback_data="dep_method:binance_auto", style="success"),
        sbtn("✪ Binance Pay", callback_data="dep_method:binance", style="success"),
        sbtn(t(uid, "btn_back_wallet"), callback_data="my_balance", style="success"),
    )
    return kb

TR = {
    "bn": {
        "btn_shop": "✿ Shop",
        "btn_orders": "⚝ My Orders",
        "btn_wallet": "🃜 Wallet",
        "btn_chat": "✮𓏲ּ𝄢 Live Chat",
        "btn_refer": "✿ Refer",
        "btn_support": "❆ Support",
        "btn_about": "ⓘ About",
        "btn_lang": "Language",
        "btn_add_bal": "✙ Add Balance",
        "btn_back_main": "Back to Main Menu",
        "btn_back_wallet": "Back to Wallet",
        "btn_back_shop": "Back to Shop",
        "btn_back_cats": "Back to Categories",
        "btn_cancel": "𓏴 Cancel",
        "btn_back": "Back",
        "error_buy": "✪ কেনা যায়নি — আবার চেষ্টা করুন।",
        "processing": "𖣘 প্রসেস হচ্ছে...",
        "btn_verify": "✪ Verify Membership",
        "btn_join_ch1": "✪ Join @DARK67HACK",
        "btn_join_group": "✪ Join Group",
        "force_join": "✪ <b>অ্যাক্সেস সীমাবদ্ধ — প্রথমে গ্রুপে জয়েন করুন</b>\n━━━━━━━━━━━━━━━━━━━━\n\nবটটি ব্যবহার করতে অবশ্যই নিচের <b>গ্রুপে</b> জয়েন করুন:\n\n<b>Group</b> (আপডেট ও সাপোর্ট)\n\nজয়েন করার পর নিচে <b>Verify Membership</b> বাটনে ক্লিক করুন — সাথে সাথে ভেরিফাই হয়ে যাবে",
        "verify_fail": "আপনি এখনো গ্রুপে জয়েন করেননি!",
        "verified_ok": "✪ <b>ভেরিফিকেশন সম্পন্ন হয়েছে!</b>",
        "main_menu": "স্বাগতম, {name} ⬩➤ 𝐃𝐑𝐗-𝐓𝐌\n━━━━━━━━━━━━━━━━━━━━\n\n<b>NEXORA AI ও ডিজিটাল স্টোর</b> — ইনস্ট্যান্ট অটো ডেলিভারি\n\n<b>আপনার আইডি:</b> <code>{uid}</code>\n<b>মোট ব্যবহারকারী:</b> <code>{total_u:,}</code>\n<b>ওয়ালেট ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n<b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n<i>সবুজ বাটন = স্টকে আছে | লাল বাটন = স্টক শেষ</i>\nনিচ থেকে একটি অপশন বেছে নিন:",
        "shop_header": "✿ <b>সকল ক্যাটাগরি ও লাইভ স্টক</b>\n━━━━━━━━━━━━━━━━━━━━\n<i>সবুজ বাটন = স্টকে আছে | লাল বাটন = স্টক শেষ</i>\n\nযেকোনো ক্যাটাগরিতে ক্লিক করে অর্ডার করুন",
        "cat_header": "✿ <b>ক্যাটাগরি: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n<i>মোট প্রোডাক্ট: {count}</i>\n\nযেকোনো প্রোডাক্টে ক্লিক করে কিনুন",
        "stock_in": "স্টকে আছে ({stk})",
        "stock_out": "স্টক শেষ (0)",
        "stock_manual": "ম্যানুয়াল — অর্ডারের পর অ্যাডমিন ডেলিভারি দিবে",
        "unit_price": "প্রতিটির দাম",
        "qty_lbl": "পরিমাণ",
        "total_price": "মোট দাম",
        "your_bal": "আপনার ব্যালেন্স",
        "buy_tip": "<i>ওয়ালেট ব্যালেন্স দিয়ে কিনতে নিচের Buy Now বাটনে ক্লিক করুন:</i>",
        "buy_btn": "✮ Buy Now (Wallet • x{qty})",
        "oos_btn": "স্টক শেষ",
        "oos_alert": "এই প্রোডাক্টটির স্টক বর্তমানে শেষ! নতুন স্টক আসলে @DARK67HACK চ্যানেলে জানানো হবে।",
        "ask_admin": "✮𓏲ּ𝄢 Ask Admin (Live Chat)",
        "wallet_view": "🃜 <b>আপনার শপ ওয়ালেট ও ব্যালেন্স</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>নাম:</b> {name}\n<b>আইডি:</b> <code>{uid}</code>\n<b>ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n<b>মোট অর্ডার:</b> <code>{orders_cnt}</code>\n<b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n<i>bKash / Nagad / Binance-এর মাধ্যমে ব্যালেন্স যোগ করুন!</i>",
        "dep_menu": f"🃜 <b>ওয়ালেটে ব্যালেন্স ডিপোজিট করুন</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>আজকের মার্কেট USDT দাম:</b> <code>1 USDT = ৳{{rate:.2f}} BDT</code>\n<i>সোর্স: {{src}}</i>\n\n<b>bKash:</b> Send Money করে TrxID পাঠান — অ্যাডমিন ভেরিফাই করে ব্যালেন্স যোগ করবে।\n<b>Nagad:</b> Send Money করে TrxID পাঠান — অ্যাডমিন ভেরিফাই করে ব্যালেন্স যোগ করবে।\n<b>Binance (Auto):</b> ঠিক পরিমাণ USDT পাঠালেই অটো ভেরিফাই হবে।\n<b>Binance Pay:</b> UID-তে USDT পাঠিয়ে Order ID দিলেই অটো ভেরিফাই হবে।\nডিপোজিট সংক্রান্ত কোনো সমস্যা হলে তাৎক্ষণিক {SUPPORT} এর সাথে যোগাযোগ করুন।\n\nনিচে পেমেন্ট মেথড সিলেক্ট করুন:",
        "insuff_bal": "<b>পর্যাপ্ত ব্যালেন্স নেই</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>মোট প্রয়োজন:</b> <code>${total:.2f} USDT</code>\n<b>আপনার ব্যালেন্স:</b> <code>${bal:.2f} USDT</code>\n\nপ্রথমে আপনার ওয়ালেটে ব্যালেন্স ডিপোজিট করুন:",
        "no_orders": "⚝ <b>আমার অর্ডারসমূহ</b>\n━━━━━━━━━━━━━━━━━━━━\n\nআপনি এখনো কোনো অর্ডার করেননি।",
        "orders_history": "⚝ <b>অর্ডার হিস্ট্রি</b>\n━━━━━━━━━━━━━━━━━━━━\nবিস্তারিত দেখতে নিচের অর্ডারে ক্লিক করুন",
        "live_chat_on": "✮𓏲ּ𝄢 <b>এডমিনের সাথে লাইভ চ্যাট চালু হয়েছে!</b>\n<b>বিষয়:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n\nআপনার মেসেজ বা স্ক্রিনশট এখানে পাঠান, সরাসরি এডমিনের কাছে যাবে।",
        "live_chat_end_btn": "𓏴 End Live Chat",
        "live_chat_ended": "𓏴 <b>লাইভ চ্যাট শেষ হয়েছে।</b>",
        "live_chat_sent": "<i>এডমিনের কাছে পাঠানো হয়েছে! (আরো লিখতে পারেন বা শেষ করতে /cancel দিন)</i>",
        "lang_saved": "✪ <b>ভাষা বাংলায় সেট করা হয়েছে!</b>",
        "support_msg": f"❆ <b>সাপোর্ট সেন্টার</b>\n━━━━━━━━━━━━━━━━━━━━\n\nযেকোনো সমস্যায় লাইভ চ্যাট করুন অথবা {SUPPORT} এর সাথে যোগাযোগ করুন:",
        "about_msg": f"ⓘ <b>NEXORA AI স্টোর সম্পর্কে</b>\n━━━━━━━━━━━━━━━━━━━━\n\nইনস্ট্যান্ট অটোমেটেড ডেলিভারি\nলাইভ স্টক এলার্ট: @DARK67HACK\nলাইভ পার্চেস: @DARK67HACK\nসাপোর্ট: {SUPPORT}",
        "manual_wait": "𖣘 <b>অর্ডারটি পেন্ডিং আছে</b>\n━━━━━━━━━━━━━━━━━━━━\n\nএকটু অপেক্ষা করুন, আমাদের অ্যাডমিন দেখে অ্যাক্টিভ করে দিবে।\n\n<b>অর্ডার আইডি:</b> <code>{code}</code>",
        "order_delivered": "✮ <b>অর্ডার ডেলিভারি সম্পন্ন!</b>\n<b>অর্ডার আইডি:</b> <code>{code}</code>\n<b>প্রোডাক্ট:</b> {title} (x{qty})\n━━━━━━━━━━━━━━━━━━━━\n<b>ডেলিভারি:</b>\n{deliv}",
        "deposit_submitted": f"🃜 <b>ডিপোজিট জমা দেওয়া হয়েছে! (#{{dep_id}})</b>\n<b>USDT:</b> <code>${{amt:.2f}}</code> | <code>৳{{bdt:.2f}}</code>\nঅ্যাডমিন শীঘ্রই অনুমোদন করবেন। কোনো সমস্যা হলে: {SUPPORT}",
        "deposit_approved": f"🃜 <b>ডিপোজিট অনুমোদিত হয়েছে! (#{{dep_id}})</b>\n<b>যোগ হয়েছে:</b> <code>+${{amt:.2f}} USDT</code>\n<b>ব্যালেন্স:</b> <code>${{bal:.2f}} USDT</code>",
        "deposit_rejected": f"𓏴 ডিপোজিট #{{dep_id}} প্রত্যাখ্যান করা হয়েছে। যোগাযোগ করুন: {SUPPORT}",
        "lang_pick": "ⓘ <b>ভাষা নির্বাচন করুন / Select Your Language</b>\n━━━━━━━━━━━━━━━━━━━━\n\nবাংলা — বাংলা ভাষায় বটটি ব্যবহার করুন\nEnglish — Use the bot in English",
    },
    "en": {
        "btn_shop": "✿ Shop",
        "btn_orders": "⚝ My Orders",
        "btn_wallet": "🃜 Wallet",
        "btn_chat": "✮𓏲ּ𝄢 Live Chat",
        "btn_refer": "✿ Refer",
        "btn_support": "❆ Support",
        "btn_about": "ⓘ About",
        "btn_lang": "Language",
        "btn_add_bal": "✙ Add Balance",
        "btn_back_main": "Back to Main Menu",
        "btn_back_wallet": "Back to Wallet",
        "btn_back_shop": "Back to Shop",
        "btn_back_cats": "Back to Categories",
        "btn_cancel": "𓏴 Cancel",
        "btn_back": "Back",
        "error_buy": "✪ Purchase failed — please try again.",
        "processing": "𖣘 Processing...",
        "btn_verify": "✪ Verify Membership",
        "btn_join_ch1": "✪ Join @DARK67HACK",
        "btn_join_group": "✪ Join Group",
        "force_join": "✪ <b>𝐀𝐂𝐂𝐄𝐒𝐒 𝐑𝐄𝐒𝐓𝐑𝐈𝐂𝐓𝐄𝐃 — 𝐉𝐎𝐈𝐍 𝐓𝐇𝐄 𝐆𝐑𝐎𝐔𝐏 𝐅𝐈𝐑𝐒𝐓</b>\n━━━━━━━━━━━━━━━━━━━━\n\nTo use this bot you MUST join the <b>group</b> below:\n\n<b>Group</b> (updates & support)\n\nAfter joining, tap <b>Verify Membership</b> below — you will be verified instantly",
        "verify_fail": "You have not joined the group yet!",
        "verified_ok": "✪ <b>𝐕𝐄𝐑𝐈𝐅𝐈𝐂𝐀𝐓𝐈𝐎𝐍 𝐂𝐎𝐌𝐏𝐋𝐄𝐓𝐄!</b>",
        "main_menu": "𝐖𝐄𝐋𝐂𝐎𝐌𝐄, {name} ⬩➤ 𝐃𝐑𝐗-𝐓𝐌\n━━━━━━━━━━━━━━━━━━━━\n\n<b>𝐍𝐄𝐗𝐎𝐑𝐀 𝐀𝐈 & 𝐃𝐈𝐆𝐈𝐓𝐀𝐋 𝐒𝐓𝐎𝐑𝐄</b> — 𝐈𝐍𝐒𝐓𝐀𝐍𝐓 𝐀𝐔𝐓𝐎 𝐃𝐄𝐋𝐈𝐕𝐄𝐑𝐘\n\n<b>𝐘𝐎𝐔𝐑 𝐈𝐃:</b> <code>{uid}</code>\n<b>𝐓𝐎𝐓𝐀𝐋 𝐔𝐒𝐄𝐑𝐒:</b> <code>{total_u:,}</code>\n<b>𝐖𝐀𝐋𝐋𝐄𝐓 𝐁𝐀𝐋𝐀𝐍𝐂𝐄:</b> <code>${bal:.2f} USDT</code>\n<b>𝐃𝐀𝐈𝐋𝐘 𝐌𝐀𝐑𝐊𝐄𝐓 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n<i>𝐆𝐑𝐄𝐄𝐍 𝐁𝐔𝐓𝐓𝐎𝐍 = 𝐈𝐍 𝐒𝐓𝐎𝐂𝐊 | 𝐑𝐄𝐃 𝐁𝐔𝐓𝐓𝐎𝐍 = 𝐎𝐔𝐓 𝐎𝐅 𝐒𝐓𝐎𝐂𝐊</i>\n𝐂𝐇𝐎𝐎𝐒𝐄 𝐀𝐍 𝐎𝐏𝐓𝐈𝐎𝐍 𝐁𝐄𝐋𝐎𝐖:",
        "shop_header": "✿ <b>𝐀𝐕𝐀𝐈𝐋𝐀𝐁𝐋𝐄 𝐂𝐀𝐓𝐄𝐆𝐎𝐑𝐈𝐄𝐒 & 𝐋𝐈𝐕𝐄 𝐒𝐓𝐎𝐂𝐊</b>\n━━━━━━━━━━━━━━━━━━━━\n<i>𝐆𝐑𝐄𝐄𝐍 = 𝐈𝐍 𝐒𝐓𝐎𝐂𝐊 | 𝐑𝐄𝐃 = 𝐎𝐔𝐓 𝐎𝐅 𝐒𝐓𝐎𝐂𝐊</i>\n\n𝐓𝐀𝐏 𝐀𝐍𝐘 𝐂𝐀𝐓𝐄𝐆𝐎𝐑𝐘 𝐓𝐎 𝐎𝐑𝐃𝐄𝐑",
        "cat_header": "✿ <b>𝐂𝐀𝐓𝐄𝐆𝐎𝐑𝐘: {cat}</b>\n━━━━━━━━━━━━━━━━━━━━\n<i>𝐏𝐑𝐎𝐃𝐔𝐂𝐓𝐒: {count}</i>\n\n𝐓𝐀𝐏 𝐀𝐍𝐘 𝐏𝐑𝐎𝐃𝐔𝐂𝐓 𝐓𝐎 𝐁𝐔𝐘",
        "stock_in": "𝐈𝐍 𝐒𝐓𝐎𝐂𝐊 ({stk})",
        "stock_out": "𝐎𝐔𝐓 𝐎𝐅 𝐒𝐓𝐎𝐂𝐊 (0)",
        "stock_manual": "𝐌𝐀𝐍𝐔𝐀𝐋 — 𝐀𝐃𝐌𝐈𝐍 𝐃𝐄𝐋𝐈𝐕𝐄𝐑𝐒 𝐀𝐅𝐓𝐄𝐑 𝐎𝐑𝐃𝐄𝐑",
        "unit_price": "𝐔𝐍𝐈𝐓 𝐏𝐑𝐈𝐂𝐄",
        "qty_lbl": "𝐐𝐔𝐀𝐍𝐓𝐈𝐓𝐘",
        "total_price": "𝐓𝐎𝐓𝐀𝐋 𝐏𝐑𝐈𝐂𝐄",
        "your_bal": "𝐘𝐎𝐔𝐑 𝐁𝐀𝐋𝐀𝐍𝐂𝐄",
        "buy_tip": "<i>𝐂𝐋𝐈𝐂𝐊 𝐓𝐇𝐄 𝐁𝐔𝐘 𝐍𝐎𝐖 𝐁𝐔𝐓𝐓𝐎𝐍 𝐁𝐄𝐋𝐎𝐖 𝐓𝐎 𝐏𝐀𝐘 𝐖𝐈𝐓𝐇 𝐘𝐎𝐔𝐑 𝐖𝐀𝐋𝐋𝐄𝐓 𝐁𝐀𝐋𝐀𝐍𝐂𝐄:</i>",
        "buy_btn": "✮ Buy Now (Wallet • x{qty})",
        "oos_btn": "𝐎𝐔𝐓 𝐎𝐅 𝐒𝐓𝐎𝐂𝐊",
        "oos_alert": "𝐓𝐇𝐈𝐒 𝐏𝐑𝐎𝐃𝐔𝐂𝐓 𝐈𝐒 𝐂𝐔𝐑𝐑𝐄𝐍𝐓𝐋𝐘 𝐎𝐔𝐓 𝐎𝐅 𝐒𝐓𝐎𝐂𝐊! 𝐑𝐄𝐒𝐓𝐎𝐂𝐊𝐒 𝐀𝐑𝐄 𝐀𝐍𝐍𝐎𝐔𝐍𝐂𝐄𝐃 𝐈𝐍 @DARK67HACK.",
        "ask_admin": "✮𓏲ּ𝄢 Ask Admin (Live Chat)",
        "wallet_view": "🃜 <b>𝐘𝐎𝐔𝐑 𝐒𝐇𝐎𝐏 𝐖𝐀𝐋𝐋𝐄𝐓 & 𝐁𝐀𝐋𝐀𝐍𝐂𝐄</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>𝐍𝐀𝐌𝐄:</b> {name}\n<b>𝐈𝐃:</b> <code>{uid}</code>\n<b>𝐁𝐀𝐋𝐀𝐍𝐂𝐄:</b> <code>${bal:.2f} USDT</code>\n<b>𝐓𝐎𝐓𝐀𝐋 𝐎𝐑𝐃𝐄𝐑𝐒:</b> <code>{orders_cnt}</code>\n<b>𝐃𝐀𝐈𝐋𝐘 𝐌𝐀𝐑𝐊𝐄𝐓 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n<i>𝐓𝐎𝐏 𝐔𝐏 𝐕𝐈𝐀 𝐁𝐊𝐀𝐒𝐇 / 𝐍𝐀𝐆𝐀𝐃 𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘!</i>",
        "dep_menu": f"🃜 <b>𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐅𝐔𝐍𝐃𝐒 𝐓𝐎 𝐖𝐀𝐋𝐋𝐄𝐓</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>𝐓𝐎𝐃𝐀𝐘'𝐒 𝐌𝐀𝐑𝐊𝐄𝐓 𝐔𝐒𝐃𝐓 𝐏𝐑𝐈𝐂𝐄:</b> <code>1 USDT = ৳{{rate:.2f}} BDT</code>\n<i>𝐒𝐎𝐔𝐑𝐂𝐄: {{src}}</i>\n\n<b>𝐁𝐊𝐀𝐒𝐇 / 𝐍𝐀𝐆𝐀𝐃:</b> 𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘 𝐀𝐍𝐃 𝐒𝐔𝐁𝐌𝐈𝐓 𝐓𝐇𝐄 𝐓𝐑𝐗𝐈𝐃 — 𝐀𝐃𝐌𝐈𝐍 𝐖𝐈𝐋𝐋 𝐕𝐄𝐑𝐈𝐅𝐘 𝐀𝐍𝐃 𝐂𝐑𝐄𝐃𝐈𝐓 𝐘𝐎𝐔𝐑 𝐁𝐀𝐋𝐀𝐍𝐂𝐄.\n\n<b>𝐁𝐈𝐍𝐀𝐍𝐂𝐄 (𝐀𝐔𝐓𝐎):</b> 𝐒𝐄𝐍𝐃 𝐓𝐇𝐄 𝐄𝐗𝐀𝐂𝐓 𝐔𝐒𝐃𝐓 𝐀𝐌𝐎𝐔𝐍𝐓 — 𝐀𝐔𝐓𝐎-𝐕𝐄𝐑𝐈𝐅𝐈𝐄𝐃.\n<b>𝐁𝐈𝐍𝐀𝐍𝐂𝐄 𝐏𝐀𝐘:</b> 𝐒𝐄𝐍𝐃 𝐔𝐒𝐃𝐓 𝐓𝐎 𝐓𝐇𝐄 𝐔𝐈𝐃 𝐀𝐍𝐃 𝐏𝐀𝐒𝐓𝐄 𝐓𝐇𝐄 𝐎𝐑𝐃𝐄𝐑 𝐈𝐃 — 𝐀𝐔𝐓𝐎-𝐕𝐄𝐑𝐈𝐅𝐈𝐄𝐃.\n𝐅𝐎𝐑 𝐀𝐍𝐘 𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐈𝐒𝐒𝐔𝐄, 𝐂𝐎𝐍𝐓𝐀𝐂𝐓 {SUPPORT} 𝐈𝐌𝐌𝐄𝐃𝐈𝐀𝐓𝐄𝐋𝐘.\n\n𝐒𝐄𝐋𝐄𝐂𝐓 𝐀 𝐏𝐀𝐘𝐌𝐄𝐍𝐓 𝐌𝐄𝐓𝐇𝐎𝐃 𝐁𝐄𝐋𝐎𝐖:",
        "insuff_bal": "<b>𝐈𝐍𝐒𝐔𝐅𝐅𝐈𝐂𝐈𝐄𝐍𝐓 𝐖𝐀𝐋𝐋𝐄𝐓 𝐁𝐀𝐋𝐀𝐍𝐂𝐄</b>\n━━━━━━━━━━━━━━━━━━━━\n\n<b>𝐎𝐑𝐃𝐄𝐑 𝐓𝐎𝐓𝐀𝐋:</b> <code>${total:.2f} USDT</code>\n<b>𝐘𝐎𝐔𝐑 𝐁𝐀𝐋𝐀𝐍𝐂𝐄:</b> <code>${bal:.2f} USDT</code>\n\n𝐏𝐋𝐄𝐀𝐒𝐄 𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐅𝐔𝐍𝐃𝐒 𝐈𝐍𝐓𝐎 𝐘𝐎𝐔𝐑 𝐖𝐀𝐋𝐋𝐄𝐓 𝐅𝐈𝐑𝐒𝐓:",
        "no_orders": "⚝ <b>𝐌𝐘 𝐎𝐑𝐃𝐄𝐑𝐒</b>\n━━━━━━━━━━━━━━━━━━━━\n\n𝐘𝐎𝐔 𝐇𝐀𝐕𝐄𝐍'𝐓 𝐏𝐋𝐀𝐂𝐄𝐃 𝐀𝐍𝐘 𝐎𝐑𝐃𝐄𝐑𝐒 𝐘𝐄𝐓.",
        "orders_history": "⚝ <b>𝐌𝐘 𝐎𝐑𝐃𝐄𝐑𝐒 𝐇𝐈𝐒𝐓𝐎𝐑𝐘</b>\n━━━━━━━━━━━━━━━━━━━━\n𝐓𝐀𝐏 𝐀𝐍 𝐎𝐑𝐃𝐄𝐑 𝐁𝐄𝐋𝐎𝐖 𝐓𝐎 𝐕𝐈𝐄𝐖 𝐃𝐄𝐓𝐀𝐈𝐋𝐒",
        "live_chat_on": "✮𓏲ּ𝄢 <b>𝐋𝐈𝐕𝐄 𝐂𝐇𝐀𝐓 𝐂𝐎𝐍𝐍𝐄𝐂𝐓𝐄𝐃 𝐖𝐈𝐓𝐇 𝐀𝐃𝐌𝐈𝐍!</b>\n<b>𝐓𝐎𝐏𝐈𝐂:</b> <i>{ctx}</i>\n━━━━━━━━━━━━━━━━━━━━\n\n𝐒𝐄𝐍𝐃 𝐘𝐎𝐔𝐑 𝐌𝐄𝐒𝐒𝐀𝐆𝐄 𝐎𝐑 𝐒𝐂𝐑𝐄𝐄𝐍𝐒𝐇𝐎𝐓 𝐇𝐄𝐑𝐄, 𝐈𝐓 𝐆𝐎𝐄𝐒 𝐒𝐓𝐑𝐀𝐈𝐆𝐇𝐓 𝐓𝐎 𝐓𝐇𝐄 𝐀𝐃𝐌𝐈𝐍.",
        "live_chat_end_btn": "𓏴 End Live Chat",
        "live_chat_ended": "𓏴 <b>𝐋𝐈𝐕𝐄 𝐂𝐇𝐀𝐓 𝐄𝐍𝐃𝐄𝐃.</b>",
        "live_chat_sent": "<i>𝐒𝐄𝐍𝐓 𝐓𝐎 𝐀𝐃𝐌𝐈𝐍! (𝐊𝐄𝐄𝐏 𝐓𝐘𝐏𝐈𝐍𝐆 𝐎𝐑 𝐒𝐄𝐍𝐃 /𝐂𝐀𝐍𝐂𝐄𝐋 𝐓𝐎 𝐄𝐍𝐃)</i>",
        "lang_saved": "✪ <b>𝐋𝐀𝐍𝐆𝐔𝐀𝐆𝐄 𝐒𝐄𝐓 𝐓𝐎 𝐄𝐍𝐆𝐋𝐈𝐒𝐇!</b>",
        "support_msg": f"❆ <b>𝐒𝐔𝐏𝐏𝐎𝐑𝐓 𝐂𝐄𝐍𝐓𝐄𝐑</b>\n━━━━━━━━━━━━━━━━━━━━\n\n𝐒𝐓𝐀𝐑𝐓 𝐋𝐈𝐕𝐄 𝐂𝐇𝐀𝐓 𝐎𝐑 𝐂𝐎𝐍𝐓𝐀𝐂𝐓 {SUPPORT}:",
        "about_msg": f"ⓘ <b>𝐀𝐁𝐎𝐔𝐓 𝐍𝐄𝐗𝐎𝐑𝐀 𝐀𝐈 𝐒𝐓𝐎𝐑𝐄</b>\n━━━━━━━━━━━━━━━━━━━━\n\n𝐈𝐍𝐒𝐓𝐀𝐍𝐓 𝐀𝐔𝐓𝐎𝐌𝐀𝐓𝐄𝐃 𝐃𝐄𝐋𝐈𝐕𝐄𝐑𝐘\n𝐋𝐈𝐕𝐄 𝐒𝐓𝐎𝐂𝐊 𝐀𝐋𝐄𝐑𝐓𝐒: @DARK67HACK\n𝐋𝐈𝐕𝐄 𝐏𝐔𝐑𝐂𝐇𝐀𝐒𝐄𝐒: @DARK67HACK\n𝐒𝐔𝐏𝐏𝐎𝐑𝐓: {SUPPORT}",
        "manual_wait": "𖣘 <b>𝐘𝐎𝐔𝐑 𝐎𝐑𝐃𝐄𝐑 𝐈𝐒 𝐏𝐄𝐍𝐃𝐈𝐍𝐆</b>\n━━━━━━━━━━━━━━━━━━━━\n\n𝐏𝐋𝐄𝐀𝐒𝐄 𝐖𝐀𝐈𝐓 𝐀 𝐌𝐎𝐌𝐄𝐍𝐓, 𝐎𝐔𝐑 𝐀𝐃𝐌𝐈𝐍 𝐖𝐈𝐋𝐋 𝐂𝐇𝐄𝐂𝐊 𝐀𝐍𝐃 𝐀𝐂𝐓𝐈𝐕𝐀𝐓𝐄 𝐈𝐓.\n\n<b>𝐎𝐑𝐃𝐄𝐑 𝐈𝐃:</b> <code>{code}</code>",
        "order_delivered": "✮ <b>𝐎𝐑𝐃𝐄𝐑 𝐃𝐄𝐋𝐈𝐕𝐄𝐑𝐄𝐃!</b>\n<b>𝐎𝐑𝐃𝐄𝐑 𝐈𝐃:</b> <code>{code}</code>\n<b>𝐏𝐑𝐎𝐃𝐔𝐂𝐓:</b> {title} (x{qty})\n━━━━━━━━━━━━━━━━━━━━\n<b>𝐃𝐄𝐋𝐈𝐕𝐄𝐑𝐘:</b>\n{deliv}",
        "deposit_submitted": f"🃜 <b>𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐒𝐔𝐁𝐌𝐈𝐓𝐓𝐄𝐃! (#{{dep_id}})</b>\n<b>𝐔𝐒𝐃𝐓:</b> <code>${{amt:.2f}}</code> | <code>৳{{bdt:.2f}}</code>\n𝐀𝐃𝐌𝐈𝐍 𝐖𝐈𝐋𝐋 𝐀𝐏𝐏𝐑𝐎𝐕𝐄 𝐒𝐇𝐎𝐑𝐓𝐋𝐘. 𝐀𝐍𝐘 𝐈𝐒𝐒𝐔𝐄: {SUPPORT}",
        "deposit_approved": f"🃜 <b>𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐀𝐏𝐏𝐑𝐎𝐕𝐄𝐃! (#{{dep_id}})</b>\n<b>𝐂𝐑𝐄𝐃𝐈𝐓𝐄𝐃:</b> <code>+${{amt:.2f}} USDT</code>\n<b>𝐁𝐀𝐋𝐀𝐍𝐂𝐄:</b> <code>${{bal:.2f}} USDT</code>",
        "deposit_rejected": f"𓏴 𝐃𝐄𝐏𝐎𝐒𝐈𝐓 #{{dep_id}} 𝐑𝐄𝐉𝐄𝐂𝐓𝐄𝐃. 𝐂𝐎𝐍𝐓𝐀𝐂𝐓 {SUPPORT}.",
        "lang_pick": "ⓘ <b>ভাষা নির্বাচন করুন / Select Your Language</b>\n━━━━━━━━━━━━━━━━━━━━\n\nবাংলা — বাংলা ভাষায় বটটি ব্যবহার করুন\nEnglish — Use the bot in English",
    },
}


# Reply-keyboard texts carry the working icon (kbtn appends it), so the
# map must use the same with-icon texts, otherwise button taps never match.
BTN_ACTION_MAP = {}
for _lcode, _dict in TR.items():
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_shop"])] = "shop"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_orders"])] = "orders"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_wallet"])] = "wallet"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_chat"])] = "chat"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_support"])] = "support"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_about"])] = "about"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_lang"])] = "lang"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_add_bal"])] = "deposit"
    BTN_ACTION_MAP[_with_work_icon(_dict["btn_refer"])] = "refer"

MENU_BUTTON_TEXTS = set(BTN_ACTION_MAP.keys()) | {"/start", "/admin", "/cancel"}

def t(user_id: int, key: str, **kwargs) -> str:
    # Redesign: only bn/en are supported; any other stored language falls back to English.
    lang = get_user_lang(user_id) or "en"
    if lang not in ("bn", "en"):
        lang = "en"
    # Button names are ALWAYS English (spec), whatever the body language is.
    if key.startswith("btn_"):
        lang = "en"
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
    # Product labels stay plain text (title | price | stock) — fancy() would
    # blow up the 60-byte cap and truncate the price/stock info.
    return StyledInlineButton(text=_with_work_icon(text, plain=True), style="success" if in_stock else "danger", **kwargs)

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
        if "🃜" in line and "Price:" in line:
            continue
        lines.append(line)
    return "\n".join(lines).strip()

def mask_buyer_name(first_name: str, username: str = None) -> str:
    base = (first_name or username or "User").strip()
    if not base:
        return "U*"
    return f"{base[0].upper()}*"

def get_buy_deeplink(pid: int) -> str:
    uname = BOT_USERNAME or "ZENBIO_PRO_AI"
    return f"https://t.me/{uname}?start=buy_{pid}"

def get_product_category(title: str, custom_folder: str = None, api_category: str = None) -> str:
    if custom_folder and str(custom_folder).strip():
        return str(custom_folder).strip()
    if api_category and str(api_category).strip():
        return str(api_category).strip()
    t_up = (title or "").upper()
    if "AUTODESK" in t_up or "AUTOCAD" in t_up or "MAYA" in t_up or "3DS" in t_up:
        return "AUTODESK"
    if "CANVA" in t_up:
        return "CANVA"
    if "CAPCUT" in t_up:
        return "CAPCUT"
    if "CHATGPT" in t_up or "OPENAI" in t_up or "GPT" in t_up:
        return "CHATGPT"
    if "EMAIL" in t_up or "GMAIL" in t_up or "OUTLOOK" in t_up or "HOTMAIL" in t_up or "EDU MAIL" in t_up:
        return "EMAILS"
    if "GROK" in t_up or "XAI" in t_up:
        return "GROK"
    if "MICROSOFT" in t_up or "OFFICE" in t_up or "WINDOWS" in t_up or "COPILOT" in t_up:
        return "MICROSOFT"
    if "CLAUDE" in t_up or "ANTHROPIC" in t_up:
        return "CLAUDE"
    if "COUPON" in t_up or "VOUCHER" in t_up or "PROMO" in t_up:
        return "COUPONS"
    if any(k in t_up for k in ("GEMINI", "PERPLEXITY", "MUSE", "AI")):
        return "GEMINI / AI"
    if any(k in t_up for k in ("ADOBE", "EDITOR", "PDF", "ILOVEPDF")):
        return "ADOBE"
    if any(k in t_up for k in ("TELEGRAM", "NUMBER", "US NUMBER")):
        return "TELEGRAM"
    if any(k in t_up for k in ("NOTION", "JETBRAINS", "MIRO", "WISPR")):
        return "TOOLS & PANELS"
    if any(k in t_up for k in ("VPN", "NORD", "PROXY")):
        return "VPN & PROXY"
    if any(k in t_up for k in ("YOUTUBE", "STREAM", "PREMIUM", "NETFLIX", "SPOTIFY")):
        return "STREAMING"
    return "OTHERS"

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
        CREATE TABLE IF NOT EXISTS binance_used_orders (
            order_id        TEXT PRIMARY KEY,
            user_id         INTEGER,
            amount          REAL,
            currency        TEXT,
            used_at         TEXT DEFAULT (datetime('now'))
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
        -- Per-piece stock (redesign): one row = one sellable piece
        -- (a text block that may contain a link + a Gmail + a password).
        CREATE TABLE IF NOT EXISTS stock_items (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id      INTEGER NOT NULL,
            content         TEXT NOT NULL,
            sold            INTEGER DEFAULT 0,
            sold_order_id   INTEGER DEFAULT NULL,
            created_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_stock_items_product ON stock_items(product_id, sold);
        -- Sales/stock events (2026-12-06): purchases, stock-outs, restocks.
        CREATE TABLE IF NOT EXISTS stock_events (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id      INTEGER,
            product_title   TEXT,
            event           TEXT NOT NULL,
            qty             INTEGER DEFAULT 1,
            order_code      TEXT DEFAULT NULL,
            remaining_stock INTEGER DEFAULT NULL,
            created_at      TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_stock_events_product ON stock_events(product_id);
        -- Referrals (2026-12-07 scheme): $0.005 to the referrer when a
        -- referred user joins the group and verifies; 5% of every approved
        -- deposit; $10 bonus once at $100 total deposits. One row per
        -- referred user (UNIQUE referred_id); join reward + milestone paid
        -- once, ever; deposit commission accrues per deposit.
        CREATE TABLE IF NOT EXISTS referrals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id     INTEGER NOT NULL,
            referred_id     INTEGER NOT NULL,
            code            TEXT,
            status          TEXT DEFAULT 'joined',
            reward_paid     INTEGER DEFAULT 0,
            reward_amount   REAL DEFAULT 0.0,
            order_code      TEXT DEFAULT NULL,
            created_at      TEXT DEFAULT (datetime('now')),
            purchased_at    TEXT DEFAULT NULL,
            UNIQUE(referred_id)
        );
        CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_id);
        """)
        user_cols = [r["name"] for r in con.execute("PRAGMA table_info(users)").fetchall()]
        if "balance" not in user_cols:
            con.execute("ALTER TABLE users ADD COLUMN balance REAL DEFAULT 0.0")
        if "lang" not in user_cols:
            con.execute("ALTER TABLE users ADD COLUMN lang TEXT DEFAULT ''")
        if "ref_code" not in user_cols:
            con.execute("ALTER TABLE users ADD COLUMN ref_code TEXT DEFAULT NULL")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_ref_code ON users(ref_code)")
        # Referral scheme columns (2026-12-07): join reward / deposit
        # totals / milestone flags live on the referrals row.
        ref_cols = [r["name"] for r in con.execute("PRAGMA table_info(referrals)").fetchall()]
        if "join_reward_paid" not in ref_cols:
            con.execute("ALTER TABLE referrals ADD COLUMN join_reward_paid INTEGER DEFAULT 0")
        if "deposit_total" not in ref_cols:
            con.execute("ALTER TABLE referrals ADD COLUMN deposit_total REAL DEFAULT 0.0")
        if "milestone_paid" not in ref_cols:
            con.execute("ALTER TABLE referrals ADD COLUMN milestone_paid INTEGER DEFAULT 0")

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
        if "delivery_type" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN delivery_type TEXT")
        if "cost_price" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN cost_price REAL DEFAULT NULL")
        if "extra_text" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN extra_text TEXT DEFAULT NULL")
        # SHARED FILE (2026-12-06): one file sells to many buyers. New
        # columns only — a product is either per-piece (shared_flag=0,
        # the default) or shared; no existing row is touched.
        if "shared_flag" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN shared_flag INTEGER DEFAULT 0")
        if "shared_total" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN shared_total INTEGER DEFAULT NULL")
        if "shared_left" not in prod_cols:
            con.execute("ALTER TABLE products ADD COLUMN shared_left INTEGER DEFAULT NULL")
        # Existing products: no API link = manual (old behaviour), API link = auto.
        # Only NULL rows are touched, so an admin-changed type is never reverted.
        con.execute("UPDATE products SET delivery_type='manual' WHERE delivery_type IS NULL AND api_product_id IS NULL")
        con.execute("UPDATE products SET delivery_type='auto' WHERE delivery_type IS NULL AND api_product_id IS NOT NULL")

        ord_cols = [r["name"] for r in con.execute("PRAGMA table_info(orders)").fetchall()]
        if "cost_price" not in ord_cols:
            con.execute("ALTER TABLE orders ADD COLUMN cost_price REAL DEFAULT NULL")
        if "buyer_username" not in ord_cols:
            con.execute("ALTER TABLE orders ADD COLUMN buyer_username TEXT DEFAULT NULL")

        folder_cols = [r["name"] for r in con.execute("PRAGMA table_info(custom_folders)").fetchall()]
        if "parent_id" not in folder_cols:
            con.execute("ALTER TABLE custom_folders ADD COLUMN parent_id INTEGER DEFAULT NULL")

        # FILE STOCK (2026-12-04): a stock piece may be a file (APK, ZIP,
        # PDF, photo, video) instead of text. New columns only — existing
        # text rows keep kind='text' via the DEFAULT; no row is touched,
        # no data is ever deleted by this migration.
        stock_cols = [r["name"] for r in con.execute("PRAGMA table_info(stock_items)").fetchall()]
        if "kind" not in stock_cols:
            con.execute("ALTER TABLE stock_items ADD COLUMN kind TEXT DEFAULT 'text'")
        if "file_id" not in stock_cols:
            con.execute("ALTER TABLE stock_items ADD COLUMN file_id TEXT DEFAULT NULL")
        if "file_name" not in stock_cols:
            con.execute("ALTER TABLE stock_items ADD COLUMN file_name TEXT DEFAULT NULL")
        if "file_size" not in stock_cols:
            con.execute("ALTER TABLE stock_items ADD COLUMN file_size INTEGER DEFAULT NULL")
        if "mime_type" not in stock_cols:
            con.execute("ALTER TABLE stock_items ADD COLUMN mime_type TEXT DEFAULT NULL")

        dep_cols = [r["name"] for r in con.execute("PRAGMA table_info(deposit_requests)").fetchall()]
        if "bdt_amount" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN bdt_amount REAL DEFAULT 0.0")
        if "usdt_rate" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN usdt_rate REAL DEFAULT 0.0")
        if "tx_id" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN tx_id TEXT DEFAULT NULL")
        if "surokkha_invoice_id" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN surokkha_invoice_id TEXT DEFAULT NULL")
        if "surokkha_status" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN surokkha_status TEXT DEFAULT NULL")
        if "surokkha_last_checked" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN surokkha_last_checked TEXT DEFAULT NULL")
        if "surokkha_poll_until" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN surokkha_poll_until TEXT DEFAULT NULL")
        if "binance_tx_id" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN binance_tx_id TEXT DEFAULT NULL")
        if "binance_status" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN binance_status TEXT DEFAULT NULL")
        if "binance_last_checked" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN binance_last_checked TEXT DEFAULT NULL")
        if "binance_poll_until" not in dep_cols:
            con.execute("ALTER TABLE deposit_requests ADD COLUMN binance_poll_until TEXT DEFAULT NULL")

        defaults = {
            "pandora_api_key": DEFAULT_PANDORA_API_KEY,
            "global_markup": "0.30",
            "out_of_stock_mode": "red",
            "direct_buy_deposit": "0",
            "trc20_wallet": "",
            # Binance Pay UID (owner, 2026-12-08) + auto-verify switch.
            # Keys are already saved in the DB, so auto-verify defaults ON;
            # turn it off any time in Admin Panel -> Deposit Settings.
            "binance_uid": "1300641969",
            "binance_api_key": "",
            "binance_api_secret": "",
            "binance_pay_auto_verify": "1",
            "bkash_number": "017XXXXXXXX",
            "nagad_number": "017XXXXXXXX",
            "manual_usdt_bdt_rate": "0",
            "initial_seed_done": "0",
        }
        for k, v in defaults.items():
            row = con.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
            if not row:
                con.execute("INSERT INTO settings(key, value) VALUES(?,?)", (k, v))
        # Existing DBs may already hold an empty binance_uid — fill it.
        _uid_row = con.execute("SELECT value FROM settings WHERE key='binance_uid'").fetchone()
        if _uid_row and not (_uid_row["value"] or "").strip():
            con.execute("UPDATE settings SET value=? WHERE key='binance_uid'", ("1300641969",))
        con.commit()

# ---------------- SUPABASE CLOUD SYNC & RECOVERY ----------------
SUPABASE_TABLES = [
    ("users", "user_id"),
    ("custom_folders", "id"),
    ("products", "id"),
    ("stock_items", "id"),
    ("orders", "id"),
    ("deposit_requests", "id"),
    ("used_transactions", "tx_id"),
    ("binance_used_orders", "order_id"),
    ("settings", "key"),
    ("live_chat_messages", "id"),
    ("stock_events", "id"),
    ("referrals", "id"),
]

def get_supabase_creds():
    url = SUPABASE_URL or get_setting("supabase_url", "").strip().rstrip("/")
    # Prefer the service_role key (bypasses locked RLS); fall back to the
    # anon key / in-bot setting for backwards compatibility.
    key = SUPABASE_SERVICE_KEY or SUPABASE_KEY or get_setting("supabase_key", "").strip()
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

def firebase_put(path: str, payload: dict) -> bool:
    """PUT one JSON document to Firebase Realtime Database.
    Uses FIREBASE_SECRET (DB secret) when set; the locked rules deny
    unauthenticated writes, so without a secret this logs a warning
    and skips. TODO: fetch the DB secret / service-account JSON from
    the Firebase console at build time and put it in config.json."""
    if not FIREBASE_URL:
        return False
    try:
        parts = [urllib.parse.quote(str(seg), safe="") for seg in str(path).strip("/").split("/") if seg]
        url = FIREBASE_URL + "/" + "/".join(parts) + ".json"
        if FIREBASE_SECRET:
            url += "?auth=" + urllib.parse.quote(FIREBASE_SECRET)
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="PUT")
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return True
    except Exception as e:
        log.warning(f"Firebase push failed ({path}): {e}")
        return False

def log_stock_event(pid: int, event: str, qty: int = 1, order_code=None, remaining=None):
    """Record a stock event locally + mirror it to Supabase and Firebase.
    Events: 'purchase', 'manual_pending', 'stock_out', 'restock'."""
    try:
        p = get_product(pid)
        title = clean_product_title(p["title"]) if p else ""
        with db() as con:
            cur = con.execute(
                "INSERT INTO stock_events(product_id, product_title, event, qty, order_code, remaining_stock) VALUES(?,?,?,?,?,?)",
                (pid, title, event, qty, order_code, remaining),
            )
            eid = cur.lastrowid
            con.commit()
        supabase_sync_row_by_pk("stock_events", "id", eid)
    except Exception as e:
        log.warning(f"log_stock_event failed: {e}")

def supabase_sync_row_by_pk(table: str, pk_col: str, pk_val):
    """Mirror one local row to Supabase AND Firebase (same row, same key).
    Supabase uses the service_role key when set in config (TODO: fetch it
    — the anon key cannot write through the locked RLS rules).
    Firebase uses FIREBASE_SECRET (TODO: fetch it at build time).
    Either backend missing just logs a warning; the bot never crashes
    on a sync failure."""
    row = None
    try:
        with db() as con:
            row = con.execute(f"SELECT * FROM {table} WHERE {pk_col}=?", (pk_val,)).fetchone()
    except Exception as e:
        log.warning(f"Cloud row sync read error ({table}): {e}")
        return
    if not row:
        return
    d = dict(row)
    if supabase_is_configured():
        try:
            supabase_upsert_rows(table, pk_col, [d])
        except Exception as e:
            log.warning(f"Supabase row sync error ({table}): {e}")
    firebase_put(f"{table}/{pk_val}", d)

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

# ---- Admin multi-step flow guard (Cancel safety) ----
# A text step is registered with register_next_step_handler_by_chat_id.
# Tapping Cancel clears that handler (cb_admin does it on entry) AND clears
# the flow session below, so a message that was already in flight cannot
# resume a cancelled flow: every admin step verifies its flow token first.
def _flow_begin(kind, payload=None):
    token = uuid.uuid4().hex[:8]
    set_user_session(ADMIN_ID, kind, {**(payload or {}), "flow_token": token})
    return token

def _flow_ok(kind, token):
    st, sess = get_user_session(ADMIN_ID)
    return bool(token) and st == kind and isinstance(sess, dict) and sess.get("flow_token") == token

def _flow_end():
    clear_user_session(ADMIN_ID)

def _cancel_kb():
    """Red Cancel button for admin multi-step prompts (admin panel only)."""
    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
    return kb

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
    # Legacy top-level helper (Pandora sync, Shop safety net): returns the
    # folder id for the name, creating a top-level folder if missing.
    # Names stay globally unique, so an existing sub-folder with this name
    # is returned as-is.
    fid, _err = create_folder(folder_name, None)
    if fid:
        return fid
    row = get_folder_by_name(folder_name)
    return row["id"] if row else 0

def get_folder_by_id(fid: int):
    with db() as con:
        return con.execute("SELECT * FROM custom_folders WHERE id=?", (fid,)).fetchone()


def get_child_folders(parent_id):
    """Active sub-categories of parent_id (None = top level), in order."""
    with db() as con:
        if parent_id is None:
            return con.execute(
                "SELECT * FROM custom_folders WHERE active=1 AND parent_id IS NULL ORDER BY sort_order, id"
            ).fetchall()
        return con.execute(
            "SELECT * FROM custom_folders WHERE active=1 AND parent_id=? ORDER BY sort_order, id",
            (parent_id,),
        ).fetchall()


def get_folder_by_name(name):
    with db() as con:
        return con.execute(
            "SELECT * FROM custom_folders WHERE name=?", ((name or "").strip(),)
        ).fetchone()


def create_folder(name, parent_id=None):
    """Create a category under parent_id (None = top level).
    Category names stay globally unique (existing table constraint).
    Returns (fid, None) on success; (None, 'taken') when the name already
    exists under a DIFFERENT parent; reuses the folder when it already
    exists under the SAME parent."""
    name = (name or "").strip()
    if not name:
        return None, "empty"
    existing = get_folder_by_name(name)
    if existing:
        ex_parent = existing["parent_id"] if "parent_id" in existing.keys() else None
        if (ex_parent or None) == (parent_id or None):
            with db() as con:
                con.execute("UPDATE custom_folders SET active=1 WHERE id=?", (existing["id"],))
                con.commit()
            supabase_sync_row_by_pk("custom_folders", "id", existing["id"])
            return existing["id"], None
        return None, "taken"
    with db() as con:
        cur = con.execute(
            "INSERT INTO custom_folders(name, sort_order, active, parent_id) VALUES(?, 50, 1, ?)",
            (name, parent_id),
        )
        fid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("custom_folders", "id", fid)
    # NEW CATEGORY ANNOUNCE (2026-12-10): a truly new category is
    # announced to the group + ALL users, same as a stock refill.
    # This is the single choke point, so every creation path is covered:
    # admin Add Category, wizard New Category, and the product wizard's
    # auto-create. Re-using an existing folder never announces. Guarded
    # so a failed announce can never break category creation.
    try:
        announce_new_category(fid)
    except Exception as e:
        log.warning(f"New-category announce failed for folder {fid}: {e}")
    return fid, None


def get_folder_path(fid):
    """Folder rows from the top-level ancestor down to fid."""
    path, seen = [], set()
    cur = get_folder_by_id(fid) if fid else None
    while cur and cur["id"] not in seen:
        seen.add(cur["id"])
        path.append(cur)
        pid = cur["parent_id"] if "parent_id" in cur.keys() else None
        cur = get_folder_by_id(pid) if pid else None
    path.reverse()
    return path


def folder_path_str(fid):
    rows = get_folder_path(fid)
    return " › ".join(r["name"] for r in rows) if rows else ""


def get_product_folder_id(p):
    """Folder id for a product (linked by folder_name; names are unique)."""
    fname = (p["folder_name"] or "").strip() if "folder_name" in p.keys() else ""
    if not fname:
        return None
    row = get_folder_by_name(fname)
    return row["id"] if row else None


def product_path_str(p):
    """Full category path for a product, or 'Direct' for top-level products."""
    fid = get_product_folder_id(p)
    return folder_path_str(fid) if fid else "Direct"


def _descendant_ids(fid):
    """fid plus all active descendant folder ids."""
    ids, stack, seen = [], [fid], set()
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        ids.append(cur)
        for child in get_child_folders(cur):
            stack.append(child["id"])
    return ids


def folder_visible(fid, product_folder_names):
    """True if fid holds products directly or in any sub-category.
    product_folder_names: set of folder names holding active products
    (precomputed by the caller so Shop rendering stays cheap)."""
    for did in _descendant_ids(fid):
        row = get_folder_by_id(did)
        if row and row["name"] in product_folder_names:
            return True
    return False


def folder_has_products(fid):
    """True if fid or any descendant holds an active (non-Home) product."""
    names = set()
    for p in all_products(include_inactive=False):
        fname = (p["folder_name"] or "").strip() if "folder_name" in p.keys() else ""
        if fname and not (p["is_home"] == 1 if "is_home" in p.keys() else False):
            names.add(fname)
    return folder_visible(fid, names)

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

# ---------------------------------------------------------------------------
# PER-PIECE STOCK (redesign): one stock_items row = one sellable piece
# (a text block that may contain a link + a Gmail + a password together).
# Each piece sells ONCE, never resold.
# ---------------------------------------------------------------------------
def count_unsold_stock(pid: int) -> int:
    with db() as con:
        row = con.execute(
            "SELECT COUNT(*) AS c FROM stock_items WHERE product_id=? AND sold=0", (pid,)
        ).fetchone()
    return int(row["c"]) if row else 0


def add_stock_pieces(pid: int, pieces) -> int:
    """Add one stock row per piece. A piece is either a text string or a
    file-piece dict {kind, file_id, file_name, file_size, mime_type}.
    Text pieces behave exactly as before; a file piece stores the
    Telegram file_id so the file can be re-sent at delivery time.
    Returns how many rows were inserted."""
    rows = []
    for p in pieces or []:
        if _piece_is_file(p):
            rows.append((pid, _file_piece_label(p), p.get("kind"), p.get("file_id"),
                         p.get("file_name"), p.get("file_size"), p.get("mime_type")))
        elif isinstance(p, str) and p.strip():
            rows.append((pid, p.strip(), "text", None, None, None, None))
        elif isinstance(p, dict) and (p.get("content") or "").strip():
            rows.append((pid, str(p["content"]).strip(), "text", None, None, None, None))
    if not rows:
        return 0
    with db() as con:
        con.executemany(
            "INSERT INTO stock_items(product_id, content, kind, file_id, file_name, file_size, mime_type, sold) VALUES(?,?,?,?,?,?,?,0)",
            rows,
        )
        con.commit()
    refresh_stock_count(pid)
    return len(rows)


def pop_stock_pieces(pid: int, qty: int):
    """Take the qty oldest unsold pieces and mark them sold. None if not
    enough. Returns a list of piece dicts {id, kind, content, file_id,
    file_name, file_size, mime_type} — text pieces carry kind='text'."""
    with db() as con:
        rows = con.execute(
            "SELECT id, kind, content, file_id, file_name, file_size, mime_type FROM stock_items WHERE product_id=? AND sold=0 ORDER BY id ASC LIMIT ?",
            (pid, qty),
        ).fetchall()
        if len(rows) < qty:
            return None
        ids = [r["id"] for r in rows]
        con.executemany("UPDATE stock_items SET sold=1 WHERE id=?", [(i,) for i in ids])
        con.commit()
    refresh_stock_count(pid)
    return [dict(r) for r in rows]


def refresh_stock_count(pid: int):
    """Keep products.stock_int in sync with the unsold-piece count.
    Shared products keep stock_int == shared_left instead (their one
    stored file row is never popped, so the piece count would lie)."""
    _p = get_product(pid)
    if _p and is_shared_product(_p):
        n = shared_remaining(pid, _p)
    else:
        n = count_unsold_stock(pid)
    with db() as con:
        con.execute("UPDATE products SET stock_int=?, stock_display=? WHERE id=?", (n, str(n), pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    if n > 0:
        clear_stock_out_alert(pid)
    else:
        notify_stock_out(pid)

# ---------------- SHARED-FILE PRODUCTS (2026-12-06) ----------------
# One file sells to MANY buyers: the file itself is the product (even a
# .txt — in shared mode it is never unpacked into text pieces). The file
# is stored once as a single stock_items row that is NEVER marked sold;
# products.shared_left drops by 1 per completed sale and the product is
# sold out at 0. A product is either per-piece or shared, never both.
def is_shared_product(p) -> bool:
    """True when the product sells one shared file to many buyers."""
    try:
        return bool(p and "shared_flag" in p.keys() and int(p["shared_flag"] or 0) == 1)
    except Exception:
        return False


def shared_remaining(pid, p=None) -> int:
    """How many shared sales are left (0 when not a shared product)."""
    p = p or get_product(pid)
    if not p:
        return 0
    try:
        return max(0, int(p["shared_left"] or 0))
    except Exception:
        return 0


def get_shared_piece(pid):
    """The single stored file piece of a shared product (never popped)."""
    with db() as con:
        row = con.execute(
            "SELECT id, kind, content, file_id, file_name, file_size, mime_type FROM stock_items "
            "WHERE product_id=? AND sold=0 ORDER BY id ASC LIMIT 1", (pid,)
        ).fetchone()
    return dict(row) if row else None


def set_shared_file(pid: int, piece: dict, total: int) -> bool:
    """Attach ONE file as the shared product file and set the buyer
    count. Refused when the product already is shared or already has
    unsold per-piece stock (a product is either per-piece or shared).
    The file row is stored like any file piece but is NEVER marked sold;
    it is re-sent on every shared sale. Returns True on success."""
    total = max(1, int(total))
    p = get_product(pid)
    if not p or is_shared_product(p):
        return False
    if count_unsold_stock(pid) > 0:
        return False
    with db() as con:
        con.execute(
            "INSERT INTO stock_items(product_id, content, kind, file_id, file_name, file_size, mime_type, sold) VALUES(?,?,?,?,?,?,?,0)",
            (pid, _file_piece_label(piece), piece.get("kind"), piece.get("file_id"),
             piece.get("file_name"), piece.get("file_size"), piece.get("mime_type")),
        )
        con.execute(
            "UPDATE products SET shared_flag=1, shared_total=?, shared_left=?, stock_int=?, stock_display=? WHERE id=?",
            (total, total, total, str(total), pid),
        )
        con.commit()
    clear_stock_out_alert(pid)
    supabase_sync_row_by_pk("products", "id", pid)
    log_stock_event(pid, "shared_set", total, None, total)
    return True


def shared_decrement(pid: int, qty: int) -> bool:
    """Atomically sell `qty` shared copies. False when not enough left
    (the caller refunds in full — the buyer is never charged). The
    UPDATE itself is the guard, so two simultaneous buys cannot
    oversell past 0."""
    qty = max(1, int(qty))
    with db() as con:
        cur = con.execute(
            "UPDATE products SET shared_left = shared_left - ? WHERE id=? AND shared_flag=1 AND shared_left >= ?",
            (qty, pid, qty),
        )
        if cur.rowcount != 1:
            con.rollback()
            return False
        con.execute(
            "UPDATE products SET stock_int=shared_left, stock_display=CAST(shared_left AS TEXT) WHERE id=?",
            (pid,),
        )
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    if shared_remaining(pid) > 0:
        clear_stock_out_alert(pid)
    else:
        notify_stock_out(pid)
    return True


def shared_add_back(pid: int, qty: int):
    """Give back `qty` shared sales (only when a shared delivery fails
    after the decrement — the buyer is refunded and the count restored)."""
    qty = max(1, int(qty))
    left = shared_remaining(pid) + qty
    with db() as con:
        con.execute("UPDATE products SET shared_left=?, stock_int=?, stock_display=? WHERE id=?", (left, left, str(left), pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)

def _download_txt_document(message):
    """Download a .txt document sent by the admin.
    Returns (text, None) on success, (None, 'only_txt') for a non-.txt
    file, (None, 'download') when the file cannot be read. A message
    caption (if any) is the caller's job to append as well."""
    doc = message.document
    fname = (doc.file_name or "").lower()
    if not fname.endswith(".txt"):
        return None, "only_txt"
    try:
        file_info = bot.get_file(doc.file_id)
        data = bot.download_file(file_info.file_path)
        return data.decode("utf-8", errors="replace"), None
    except Exception as e:
        log.warning(f"txt download failed: {e}")
        return None, "download"


def _fmt_file_size(n):
    """Human size, e.g. 1.2 MB ('' when unknown)."""
    try:
        n = int(n or 0)
    except Exception:
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _piece_is_file(piece):
    """True for a file-piece dict (file / photo / video)."""
    return isinstance(piece, dict) and (piece.get("kind") in ("file", "photo", "video"))


def _file_piece_label(piece):
    """Short display label for a file piece (DB content + admin lists):
    'FILE: vpn.apk (12.3 MB)'."""
    name = ((piece or {}).get("file_name") or "file")
    size = _fmt_file_size((piece or {}).get("file_size"))
    return f"FILE: {name}" + (f" ({size})" if size else "")


def _piece_label(piece):
    """Display string for any piece: text content, or the FILE label."""
    if _piece_is_file(piece):
        return _file_piece_label(piece)
    if isinstance(piece, dict):
        return piece.get("content") or ""
    return str(piece or "")


def _file_piece_from_message(message, as_file=False):
    """Build a file-piece dict from a document / photo / video message.
    Returns ('txt', None) for a .txt document (caller keeps the text
    path), (dict, None) for any other file, (None, 'empty') when the
    message carries no file at all. Any extension is accepted.
    as_file=True (shared mode): even a .txt document is kept as a FILE
    piece — the file ITSELF is the product, its text is never unpacked."""
    doc = getattr(message, "document", None)
    if doc is not None:
        fname = (doc.file_name or "").lower()
        if fname.endswith(".txt") and not as_file:
            return "txt", None
        return {
            "kind": "file",
            "file_id": doc.file_id,
            "file_name": doc.file_name or "file",
            "file_size": getattr(doc, "file_size", None),
            "mime_type": getattr(doc, "mime_type", "") or "",
        }, None
    photo = getattr(message, "photo", None)
    if photo:
        biggest = photo[-1]
        return {
            "kind": "photo",
            "file_id": biggest.file_id,
            "file_name": "photo.jpg",
            "file_size": getattr(biggest, "file_size", None),
            "mime_type": "image/jpeg",
        }, None
    video = getattr(message, "video", None)
    if video is not None:
        return {
            "kind": "video",
            "file_id": video.file_id,
            "file_name": getattr(video, "file_name", None) or "video.mp4",
            "file_size": getattr(video, "file_size", None),
            "mime_type": getattr(video, "mime_type", "") or "video/mp4",
        }, None
    return None, "empty"


def _file_size_note(piece):
    """Warning when a file is over Telegram's 50 MB bot send limit — the
    bot cannot deliver it later, the buyer gets the support contact."""
    size = (piece or {}).get("file_size")
    if size and int(size) > 50 * 1024 * 1024:
        return " ⚠ This file is over Telegram's 50 MB send limit — buyers will get the support contact instead of the file."
    return ""


def _stock_preview(row):
    """One-line preview for a stock row in admin lists: file pieces show
    their file name (+ size); text pieces show the first 32 chars."""
    kind = row["kind"] if "kind" in row.keys() else "text"
    if kind in ("file", "photo", "video"):
        return _file_piece_label({
            "file_name": row["file_name"] if "file_name" in row.keys() else None,
            "file_size": row["file_size"] if "file_size" in row.keys() else None,
        })
    return (row["content"] or "")[:32].replace("\n", " ")


def _draft_append(pid, text):
    if (text or "").strip():
        _STOCK_DRAFTS.setdefault(pid, []).append(text.strip())


def _draft_text(pid):
    return "\n".join(_STOCK_DRAFTS.get(pid, [])).strip()


def _draft_clear(pid):
    _STOCK_DRAFTS.pop(pid, None)
    # File pieces queued in the same one-by-one session go with the draft.
    _FILE_DRAFTS.pop(pid, None)


def _file_draft_append(pid, piece):
    _FILE_DRAFTS.setdefault(pid, []).append(piece)


def _file_draft_count(pid):
    return len(_FILE_DRAFTS.get(pid, []))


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
        return False, 0.0, "𓏴 This Transaction ID has already been used!"

    url = f"https://apilist.tronscanapi.com/api/transaction-info?hash={urllib.parse.quote(txid)}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return False, 0.0, f"Blockchain network error: {e}"

    if not isinstance(data, dict) or not data.get("hash"):
        return False, 0.0, "𓏴 Transaction not found on TRON network. Wait 1 minute and try again."
    if not data.get("confirmed", False):
        return False, 0.0, "𖣘 Transaction is still confirming on TRON blockchain. Try again in 30s."
    if data.get("contractRet", "") != "SUCCESS":
        return False, 0.0, f"𓏴 Transaction failed ({data.get('contractRet')})."

    tx_ts = int(data.get("timestamp") or 0)
    if min_timestamp_ms > 0 and tx_ts > 0 and tx_ts < (min_timestamp_ms - 600_000):
        return False, 0.0, "𓏴 This transaction is older than your current deposit request."

    matched_amount = 0.0
    for tr in (data.get("trc20TransferInfo") or []):
        if (tr.get("contract_address") or "").strip() == TRC20_USDT_CONTRACT and (tr.get("to_address") or "").strip().lower() == expected_wallet.lower():
            decimals = int(tr.get("decimals", 6))
            matched_amount += float(tr.get("amount_str") or 0) / (10 ** decimals)

    if matched_amount <= 0:
        return False, 0.0, f"𓏴 No USDT (TRC20) transfer found to <code>{safe_html(expected_wallet)}</code>."
    return True, round(matched_amount, 4), "Verified on TRON Blockchain"

# ============================================================
#  BINANCE PAY AUTO-VERIFY (spec 2026-12-08, Pay UID 1300641969)
#  Deposit + checkout share this verifier. Rules (Section 4):
#  keys + auto-verify switch -> already-used -> 24h window fetch
#  -> orderId match -> status (missing = completed) -> incoming
#  -> currency whitelist BEFORE amount -> amount >= expected - 0.01.
#  The claim (PRIMARY KEY insert) happens in the SAME transaction
#  as the credit (credit_binance_pay_deposit) — never check-then-credit.
# ============================================================
BINANCE_PAY_UID = "1300641969"
BINANCE_PAY_CURRENCIES = {"USDT", "USD", "BUSD", "FUSD", "FDUSD"}
BINANCE_PAY_SUCCESS_STATUSES = {"SUCCESS", "COMPLETED", "PAID"}
BINANCE_PAY_LOOKBACK_MS = 24 * 3600 * 1000
BINANCE_PAY_AMOUNT_TOLERANCE = 0.01


def binance_pay_auto_verify_enabled() -> bool:
    return get_setting("binance_pay_auto_verify", "0").strip() == "1"


def is_binance_pay_order_used(order_id: str) -> bool:
    with db() as con:
        row = con.execute("SELECT 1 FROM binance_used_orders WHERE order_id=?", ((order_id or "").strip(),)).fetchone()
    return bool(row)


def _binance_pay_server_time_ms():
    """Binance server time (for -1021 clock-drift retry). ms or None."""
    try:
        with urllib.request.urlopen("https://api.binance.com/api/v3/time", timeout=10) as resp:
            return int(json.loads(resp.read().decode("utf-8")).get("serverTime") or 0) or None
    except Exception:
        return None


def _binance_pay_fetch(start_ms, end_ms, time_offset_ms=0):
    """GET /sapi/v1/pay/transactions (signed, HMAC-SHA256).
    Returns (records, error) — error is None on success."""
    api_key = get_setting("binance_api_key", "").strip()
    api_secret = get_setting("binance_api_secret", "").strip()
    if not api_key or not api_secret:
        return None, "Binance API Key not configured."
    ts_ms = int(time.time() * 1000) + int(time_offset_ms)
    query = f"startTime={int(start_ms)}&endTime={int(end_ms)}&limit=1000&timestamp={ts_ms}&recvWindow=5000"
    sig = hmac.new(api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
    url = f"https://api.binance.com/sapi/v1/pay/transactions?{query}&signature={sig}"
    try:
        req = urllib.request.Request(url, headers={"X-MBX-APIKEY": api_key, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode("utf-8", errors="ignore") or "{}")
        except Exception:
            payload = {}
        code = payload.get("code")
        msg = payload.get("msg") or f"HTTP {e.code}"
        return None, f"API {code}: {msg}" if code is not None else f"HTTP {e.code}: {msg}"
    except Exception as e:
        return None, f"Binance API error: {e}"
    if isinstance(payload, dict) and payload.get("code") not in (None, 0):
        return None, f"API {payload.get('code')}: {payload.get('msg') or 'error'}"
    records = (payload.get("data") or []) if isinstance(payload, dict) else []
    return records, None


def verify_binance_pay(order_id, expected_amount, request_created_ms):
    """Spec Section 4 verifier.
    Returns (outcome, amount, currency, message).
    outcome: VERIFIED | NOT_CONFIGURED | ALREADY_USED | NOT_FOUND |
             BAD_STATUS | NOT_INCOMING | AMOUNT_MISMATCH | API_ERROR"""
    oid = (order_id or "").strip()
    if not oid:
        return "NOT_FOUND", 0.0, "", "Empty Order ID."
    if not binance_pay_auto_verify_enabled():
        return "NOT_CONFIGURED", 0.0, "", "Binance Pay auto-verify is OFF (Admin Panel)."
    if not get_setting("binance_api_key", "").strip() or not get_setting("binance_api_secret", "").strip():
        return "NOT_CONFIGURED", 0.0, "", "Binance API Key not configured."
    if is_binance_pay_order_used(oid) or is_tx_used(oid):
        return "ALREADY_USED", 0.0, "", "This Binance Order ID has already been used!"
    now_ms = int(time.time() * 1000)
    start_ms = max(0, int(request_created_ms or 0) - BINANCE_PAY_LOOKBACK_MS)
    records, err = _binance_pay_fetch(start_ms, now_ms)
    if err and "-1021" in err:
        # Clock drift (Gotcha #5): retry ONCE with Binance server time.
        srv = _binance_pay_server_time_ms()
        if srv:
            offset = srv - int(time.time() * 1000)
            records, err = _binance_pay_fetch(start_ms, now_ms, time_offset_ms=offset)
    if err:
        return "API_ERROR", 0.0, "", err
    row = None
    for rec in records or []:
        if str(rec.get("orderId") or "") == oid:
            row = rec
            break
    if row is None:
        return "NOT_FOUND", 0.0, "", "Matching Binance Pay Order ID not found yet."
    # STATUS (Gotcha #1): missing status = COMPLETED; present must be success.
    status = row.get("status")
    if status is not None and str(status).upper() not in BINANCE_PAY_SUCCESS_STATUSES:
        return "BAD_STATUS", 0.0, (row.get("currency") or "").upper(), f"Payment status is {status} (not completed)."
    try:
        amt = float(row.get("amount") or 0)
    except (TypeError, ValueError):
        amt = 0.0
    currency = (row.get("currency") or "").upper()
    if amt <= 0:
        return "NOT_INCOMING", 0.0, currency, "Payment is not incoming (amount is not positive)."
    # CURRENCY BEFORE AMOUNT (Gotcha #2): cheap-token trap.
    if currency not in BINANCE_PAY_CURRENCIES:
        return "AMOUNT_MISMATCH", 0.0, currency, f"Currency {currency or '?'} is not accepted (USDT/USD/BUSD/FUSD/FDUSD only)."
    try:
        expected = float(expected_amount or 0)
    except (TypeError, ValueError):
        expected = 0.0
    if amt + BINANCE_PAY_AMOUNT_TOLERANCE < expected:
        return "AMOUNT_MISMATCH", amt, currency, f"Paid ${amt:.2f} {currency} but ${expected:.2f} was expected."
    return "VERIFIED", round(amt, 4), currency, "Verified via Binance Pay API"


def credit_binance_pay_deposit(user_id, order_id, amount, currency, note="Auto-Verified via Binance Pay API"):
    """Claim the Order ID + record the approved deposit + credit the
    balance in ONE sqlite transaction (Gotcha #3 — the PRIMARY KEY
    claim makes double-credit impossible). Returns (ok, new_balance, dep_id).
    ok=False means the Order ID was already claimed — credit nothing."""
    try:
        with db() as con:
            con.execute(
                "INSERT INTO binance_used_orders(order_id, user_id, amount, currency) VALUES(?,?,?,?)",
                ((order_id or "").strip(), int(user_id), float(amount), currency),
            )
            cur = con.execute(
                "INSERT INTO deposit_requests(user_id, amount, method_name, tx_id, note, status) VALUES(?,?,'Binance Pay Auto',?,?,'approved')",
                (int(user_id), float(amount), (order_id or "").strip(), note),
            )
            dep_id = cur.lastrowid
            row = con.execute("SELECT balance FROM users WHERE user_id=?", (int(user_id),)).fetchone()
            new_bal = round(float(row["balance"] if row else 0) + float(amount), 4)
            con.execute("UPDATE users SET balance=? WHERE user_id=?", (new_bal, int(user_id)))
            con.commit()
    except sqlite3.IntegrityError:
        return False, 0.0, 0
    try:
        mark_tx_used(order_id, "BinancePay", int(user_id), float(amount))
    except Exception:
        pass
    try:
        supabase_sync_row_by_pk("binance_used_orders", "order_id", (order_id or "").strip())
        supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
        supabase_sync_row_by_pk("users", "user_id", int(user_id))
    except Exception:
        pass
    return True, new_bal, dep_id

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
        f"✿ <b>{safe_html(clean_product_title(title))}</b>\n"
        f"✙ <b>Added:</b> <code>{added_qty}</code>\n"
        f"✿ <b>Current stock:</b> <code>{current_stock}</code>\n"
        f"🃜 <b>Price:</b> <code>${sell_price:.2f}</code>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(make_stock_button("✿ BUY NOW", current_stock > 0, url=get_buy_deeplink(pid)))
    try:
        bot.send_message(STOCK_CHANNEL_ID, text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.warning(f"Stock alert failed: {e}")

def send_purchase_alert_to_channel(pid: int, buyer_name: str, buyer_username: str, qty: int, product_title: str, remaining_stock: int = 1):
    masked = mask_buyer_name(buyer_name, buyer_username)
    c_title = clean_product_title(product_title)
    text = (
        "✮ <b>New Purchase!</b>\n\n"
        f"User <b>{safe_html(masked)}</b> just bought <b>{qty}× {safe_html(c_title)}।</b>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(make_stock_button("✿ BUY NOW", remaining_stock > 0, url=get_buy_deeplink(pid)))
    try:
        bot.send_message(PURCHASE_CHANNEL_ID, text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.warning(f"Purchase alert failed: {e}")

def build_api_description(item: dict) -> str:
    parts = [f"✿ <b>{safe_html(clean_product_title(item.get('name') or item.get('title') or 'Product'))}</b>\n━━━━━━━━━━━━━━━━━━━━"]
    desc = item.get("description") or item.get("short_description") or item.get("details") or ""
    if desc:
        parts.append(f"\n✄ {safe_html(str(desc).strip())}")
    for extra_key, label in (("warranty", "ⓘ Warranty"), ("delivery_type", "𖣘 Delivery"), ("instructions", "✪ Instructions"), ("region", " Region")):
        val = item.get(extra_key)
        if val:
            parts.append(f"\n{label}: {safe_html(str(val).strip())}")
    if not desc:
        parts.append("\n𖣘 <b>Delivery:</b> Instant Automatic API Delivery")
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
                info_txt = existing["info_text"] if (existing["info_text"] and "✄" in existing["info_text"]) else build_api_description(item)

                con.execute(
                    "UPDATE products SET price=?, cost_price=?, api_base_price=?, api_variant_id=?, stock_display=?, stock_int=?, category_raw=?, info_text=?, active=1 WHERE id=?",
                    (new_sell_price, float(new_api_base), str(new_api_base), variant_id, new_stock_str, new_stock, str(api_cat or ""), info_txt, existing["id"])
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
                        title, info_text, price, cost_price, api_product_id, api_variant_id, api_base_price,
                        custom_markup, is_home, folder_name, stock_display, stock_int, category_raw, active
                    ) VALUES(?,?,?,?,?,NULL,0,?,?,?,?,1)""",
                    (name, info_txt, sell_price, float(new_api_base), api_pid, variant_id, str(new_api_base), folder_cat, new_stock_str, new_stock, str(api_cat or ""))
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
    # Only two languages (redesign spec): Bangla or English.
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        sbtn("বাংলা", callback_data="setlang:bn", style="success"),
        sbtn("English", callback_data="setlang:en", style="success"),
    )
    # Prompt only, NOT a gate: join the announcement group "K".
    # The Bangla/English buttons above stay tappable, and the force-join
    # check for @DARK67HACK after language selection is unchanged.
    kb.add(sbtn("Join Group", url=GROUP_URL, style="success"))
    return kb

def send_language_picker(chat_id, edit_msg_id=None):
    # /start always asks this first (redesign spec).
    text = t(0, "lang_pick")
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=language_select_kb(), parse_mode="HTML")
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=language_select_kb(), parse_mode="HTML")

def check_join(user_id: int) -> bool:
    # Group first (2026-12-07): the announcement group "K" is the first
    # gate, @DARK67HACK channel second. The group id is auto-learned when
    # the bot is added to the group (my_chat_member handler).
    # 2026-12-10: the group gate is NEVER silently skipped. When the
    # group id is unknown, or the bot cannot read the group (not added /
    # not admin), the user counts as NOT joined, so /start shows the
    # force-join prompt (Join Group + @DARK67HACK + Verify) instead of
    # letting them straight into the menu. Order is unchanged: group
    # first, channel second. NOTE: if the bot is really not in group K,
    # nobody can verify until the admin adds it there as admin.
    gid = get_announce_group_id()
    if not gid:
        log.warning("Group join check: no announcement group registered — treating as not joined")
        return False
    try:
        m = bot.get_chat_member(gid, user_id)
        if m.status in ("left", "kicked"):
            return False
    except ApiTelegramException as e:
        log.warning(f"Group join check failed (bot not in group / not admin?): {e}")
        return False
    return True

def force_join_kb(user_id: int):
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn(t(user_id, "btn_join_group"), url=GROUP_URL, style="success"),
        sbtn(t(user_id, "btn_verify"), style="success", callback_data="verify"),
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
    # Same buttons as the inline home menu (spec): 2x2 grid, then Refer
    # as the 5th button and Live Chat full-width below (2026-12-07).
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        kbtn(t(user_id, "btn_shop")),
        kbtn(t(user_id, "btn_wallet")),
        kbtn(t(user_id, "btn_add_bal")),
        kbtn(t(user_id, "btn_orders")),
    )
    kb.add(kbtn(t(user_id, "btn_refer")))
    kb.add(kbtn(t(user_id, "btn_chat")))
    return kb

def main_menu_kb(user_id: int):
    # 2x2 grid: Shop / Wallet / Add Balance / My Orders, Refer 5th and
    # Live Chat full-width below (2026-12-07).
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        sbtn(t(user_id, "btn_shop"), style="success", callback_data="shop_folders"),
        sbtn(t(user_id, "btn_wallet"), callback_data="my_balance", style="success"),
        sbtn(t(user_id, "btn_add_bal"), callback_data="deposit_menu", style="success"),
        sbtn(t(user_id, "btn_orders"), callback_data="orders", style="success"),
    )
    kb.add(sbtn(t(user_id, "btn_refer"), callback_data="refer", style="success"))
    kb.add(sbtn(t(user_id, "btn_chat"), callback_data="live_chat", style="success"))
    return kb

def main_menu_text(user):
    bal = get_user_balance(user.id)
    rate, _ = get_live_usdt_bdt_rate()
    raw_name = user.first_name or "Friend"
    disp_name = safe_html(fancy(raw_name)) if (get_user_lang(user.id) or "en") == "en" else safe_html(raw_name)
    return t(
        user.id, "main_menu",
        name=disp_name,
        total_u=user_count(),
        uid=user.id,
        bal=bal,
        rate=rate,
    )


def send_welcome(chat_id, user):
    """Welcome after /start: picture centred on top with the description
    below it (photo message with caption) when WELCOME_PHOTO is set;
    otherwise the current text-only welcome. A failed photo send falls
    back to the text welcome."""
    text = main_menu_text(user)
    kb = main_menu_kb(user.id)
    if WELCOME_PHOTO:
        try:
            bot.send_photo(chat_id, WELCOME_PHOTO, caption=text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception as e:
            log.warning(f"Welcome photo send failed, falling back to text: {e}")
    bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

def make_product_list_button(p) -> StyledInlineButton:
    """Full Green button when in stock, Full Red button when out of stock — NO color emojis."""
    c_title = clean_product_title(p["title"])
    price_val = float(p["price"]) if p["price"] is not None else 0.0
    dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
    if dtype == "manual":
        # Manual products need no stock — always buyable.
        label = f"{c_title} | ${price_val:.2f} | Manual"
        return make_stock_button(label, in_stock=True, callback_data=f"prod:{p['id']}:1")
    stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
    in_stock = stk > 0
    if in_stock:
        label = f"{c_title} | ${price_val:.2f} | Stock: {stk}"
    else:
        label = f"{c_title} | ${price_val:.2f} | Out of Stock"
    return make_stock_button(label, in_stock=in_stock, callback_data=f"prod:{p['id']}:1")

def folders_kb(user_id: int):
    products = all_products(include_inactive=False)
    oos_mode = get_setting("out_of_stock_mode", "red")

    home_products = []
    product_folder_names = set()
    for p in products:
        if oos_mode == "hide" and not product_in_stock(p):
            continue
        _folder = (p["folder_name"] or "").strip() if "folder_name" in p.keys() else ""
        if (not _folder) or ("is_home" in p.keys() and p["is_home"] == 1):
            # Direct product: no category (folder_name NULL) or put on Home.
            home_products.append(p)
        else:
            product_folder_names.add(_folder)

    # Legacy safety: a product whose folder row is missing gets a top-level folder.
    for fname in sorted(product_folder_names):
        ensure_folder_exists(fname)

    # Top-level categories that hold products directly or in any sub-category.
    ordered_folders = [f for f in get_child_folders(None) if folder_visible(f["id"], product_folder_names)]

    kb = types.InlineKeyboardMarkup(row_width=2)
    pair = []
    for idx, f_row in enumerate(ordered_folders):
        btn = sbtn(f"{f_row['name']}", callback_data=f"cat:{f_row['id']}", style="success")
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
        sbtn(t(user_id, "btn_wallet"), callback_data="my_balance", style="success"),
        sbtn(t(user_id, "btn_add_bal"), callback_data="deposit_menu", style="success"),
    )
    kb.row(sbtn(t(user_id, "btn_back_main"), plain=True, callback_data="main", style="success"))
    return kb

def products_in_cat_kb(user_id: int, folder_id: int):
    f_row = get_folder_by_id(folder_id)
    cat_name = folder_path_str(folder_id) if f_row else "OTHERS"
    products = all_products(include_inactive=False)
    oos_mode = get_setting("out_of_stock_mode", "red")

    product_folder_names = set()
    for p in products:
        _folder = (p["folder_name"] or "").strip() if "folder_name" in p.keys() else ""
        if _folder and not (p["is_home"] == 1 if "is_home" in p.keys() else False):
            product_folder_names.add(_folder)

    kb = types.InlineKeyboardMarkup(row_width=1)
    # Sub-categories first (only ones holding products, directly or deeper).
    for child in get_child_folders(folder_id):
        if folder_visible(child["id"], product_folder_names):
            kb.add(sbtn(f"{child['name']}", callback_data=f"cat:{child['id']}", style="success"))
    count = 0
    for p in products:
        if "is_home" in p.keys() and p["is_home"] == 1:
            continue
        if "folder_name" in p.keys() and not (p["folder_name"] or "").strip():
            continue  # direct product — shown on the Shop top level, not in a folder
        p_cat = get_product_category(p["title"], p["folder_name"], p["category_raw"] if "category_raw" in p.keys() else None)
        if p_cat == (f_row["name"] if f_row else "OTHERS"):
            if oos_mode == "hide" and not product_in_stock(p):
                continue
            kb.add(make_product_list_button(p))
            count += 1
    # Back goes up one level (parent category) or to the Shop top level.
    parent_id = f_row["parent_id"] if f_row and "parent_id" in f_row.keys() else None
    if parent_id:
        kb.add(sbtn(t(user_id, "btn_back_cats"), plain=True, callback_data=f"cat:{parent_id}", style="success"))
    else:
        kb.add(sbtn(t(user_id, "btn_back_cats"), plain=True, callback_data="shop_folders", style="success"))
    kb.add(sbtn(t(user_id, "btn_back_main"), plain=True, callback_data="main", style="success"))
    return kb, cat_name, count

def product_detail_kb(user_id: int, pid, qty=1, stk=1):
    qty = max(1, int(qty))
    kb = types.InlineKeyboardMarkup(row_width=5)
    kb.row(
        sbtn("-", callback_data=f"qty:{pid}:{max(1, qty - 1)}", style="success"),
        sbtn(f"Qty: {qty}", callback_data=f"qty:{pid}:{qty}", style="success"),
        sbtn("+", callback_data=f"qty:{pid}:{qty + 1}", style="success"),
    )
    kb.row(
        sbtn("1x", callback_data=f"qty:{pid}:1", style="success"),
        sbtn("2x", callback_data=f"qty:{pid}:2", style="success"),
        sbtn("3x", callback_data=f"qty:{pid}:3", style="success"),
        sbtn("5x", callback_data=f"qty:{pid}:5", style="success"),
        sbtn("10x", callback_data=f"qty:{pid}:10", style="success"),
    )
    if stk > 0:
        kb.row(make_stock_button(t(user_id, "buy_btn", qty=qty), True, callback_data=f"buy_bal:{pid}:{qty}"))
    else:
        kb.row(make_stock_button(t(user_id, "oos_btn"), False, callback_data=f"oos_alert:{pid}"))

    kb.row(sbtn(t(user_id, "ask_admin"), callback_data=f"req_prod:{pid}", style="success"))
    kb.row(sbtn(t(user_id, "btn_back_shop"), callback_data="shop_folders", style="success"))
    return kb

def render_product_page(chat_id, user_id, pid, qty=1, edit_msg_id=None):
    p = get_product(pid)
    if not p or not p["active"]:
        return bot.send_message(chat_id, "𓏴 Product not found or unavailable!")

    qty = max(1, min(999, int(qty)))
    unit_price = float(p["price"]) if p["price"] is not None else 0.0
    total_price = round(unit_price * qty, 2)
    bal = get_user_balance(user_id)
    dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
    if dtype == "manual":
        # Manual products are always buyable — no stock to check.
        stk = 1
        stock_badge = t(user_id, "stock_manual")
    else:
        if p["api_product_id"]:
            stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
        else:
            stk = _remaining_stock(pid, p)
        stock_badge = t(user_id, "stock_in", stk=stk) if stk > 0 else t(user_id, "stock_out")
        if is_shared_product(p):
            stock_badge += " • Shared"

    cleaned_info = clean_product_info(p["info_text"])
    footer = (
        f"\n\n━━━━━━━━━━━━━━━━━━━━\n"
        f"✿ <b>Status:</b> {stock_badge}\n"
        f"🃜 <b>{t(user_id, 'unit_price')}:</b> <code>${unit_price:.2f} USDT</code>\n"
        f"⚝ <b>{t(user_id, 'qty_lbl')}:</b> <code>{qty}x</code>\n"
        f"🃜 <b>{t(user_id, 'total_price')}:</b> <code>${total_price:.2f} USDT</code>\n"
        f"🃜 <b>{t(user_id, 'your_bal')}:</b> <code>${bal:.2f} USDT</code>\n\n"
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
    # New-user check BEFORE save_user: only a first-ever join via a
    # referral link counts (an existing user re-tapping a link earns nothing).
    is_new_user = False
    try:
        with db() as con:
            is_new_user = con.execute("SELECT 1 FROM users WHERE user_id=?", (message.from_user.id,)).fetchone() is None
    except Exception:
        is_new_user = False
    save_user(message.from_user)

    args = message.text.split(maxsplit=1)
    buy_pid = None
    ref_uid = None
    if len(args) > 1:
        if args[1].startswith("buy_"):
            try:
                buy_pid = int(args[1].split("_", 1)[1])
            except Exception:
                buy_pid = None
        elif args[1].startswith("ref_"):
            ref_uid = resolve_referral_code(args[1][4:])
    if ref_uid and is_new_user:
        record_referral_join(ref_uid, message.from_user.id)

    # /start ALWAYS asks the language first (redesign spec).
    # cb_set_lang does the join check + menu after the user picks.
    if buy_pid:
        set_user_session(message.from_user.id, "pending_deeplink_buy", {"pid": buy_pid})
    return send_language_picker(message.chat.id)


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
    maybe_pay_referral_join(call.from_user.id)
    try:
        bot.send_message(call.message.chat.id, t(call.from_user.id, "lang_saved"), reply_markup=reply_menu_kb(call.from_user.id))
    except Exception:
        pass

    state_type, payload = get_user_session(call.from_user.id)
    if state_type == "pending_deeplink_buy" and payload and payload.get("pid"):
        clear_user_session(call.from_user.id)
        return render_product_page(call.message.chat.id, call.from_user.id, int(payload["pid"]), qty=1)

    send_welcome(call.message.chat.id, call.from_user)

@bot.message_handler(commands=["admin"])
def cmd_admin(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    if message.from_user.id != ADMIN_ID:
        return bot.reply_to(message, "𓏴 You are not authorized.")
    show_admin_panel(message.chat.id)

@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))

@bot.message_handler(commands=["shop"])
def cmd_shop(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    if not ensure_user_ready_msg(message):
        return
    uid = message.from_user.id
    bot.send_message(message.chat.id, t(uid, "shop_header"), reply_markup=folders_kb(uid), parse_mode="HTML")

@bot.message_handler(commands=["wallet"])
def cmd_wallet(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    if not ensure_user_ready_msg(message):
        return
    show_wallet_view(message.chat.id, message.from_user)

@bot.message_handler(commands=["orders"])
def cmd_orders(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    clear_user_session(message.from_user.id)
    if not ensure_user_ready_msg(message):
        return
    show_user_orders_view(message.chat.id, message.from_user.id)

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
    elif act == "deposit":
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        bot.send_message(message.chat.id, t(uid, "dep_menu", rate=rate, src=safe_html(src)), reply_markup=deposit_menu_kb(uid, rate), parse_mode="HTML")
    elif act == "orders":
        show_user_orders_view(message.chat.id, uid)
    elif act == "chat":
        start_user_live_chat(message.chat.id, uid)
    elif act == "refer":
        bot.send_message(message.chat.id, refer_view_text(uid), reply_markup=refer_view_kb(uid), parse_mode="HTML")
    elif act == "support":
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn(t(uid, "btn_chat"), callback_data="live_chat", style="success"),
            sbtn(f"✮ {SUPPORT}", url=f"https://t.me/{SUPPORT.lstrip('@')}", style="success"),
            sbtn(t(uid, "btn_back_main"), plain=True, callback_data="main", style="success"),
        )
        bot.send_message(message.chat.id, t(uid, "support_msg"), reply_markup=kb)
    elif act == "about":
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn(t(uid, "btn_back_main"), plain=True, callback_data="main", style="success"))
        bot.send_message(message.chat.id, t(uid, "about_msg"), reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "verify")
def cb_verify(call):
    save_user(call.from_user)
    uid = call.from_user.id
    bot.answer_callback_query(call.id, "Checking...")
    if check_join(uid):
        set_verified(uid, 1)
        maybe_pay_referral_join(uid)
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

def refer_view_text(uid: int) -> str:
    """Refer & Earn screen: link, stats and the 2026-12-07 reward rules."""
    joined, bought, earned = referral_stats(uid)
    link = referral_link_for(uid)
    return (
        f"✿ <b>Refer &amp; Earn</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"✮ Your referral link:\n<code>{safe_html(link)}</code>\n\n"
        f"✙ Friends joined: <code>{joined}</code>\n"
        f"✪ Friends who bought: <code>{bought}</code>\n"
        f"🃜 Total earned: <code>${earned:.2f}</code>\n\n"
        f"<b>How you earn:</b>\n"
        f"• <code>${REFERRAL_JOIN_REWARD:.3f}</code> when a friend joins the group and verifies (10 friends = <code>$0.05</code>)\n"
        f"• <code>5%</code> of every deposit your friend makes — bKash, Nagad and Binance all count\n"
        f"• <code>${REFERRAL_MILESTONE_BONUS:.2f}</code> bonus when a friend's total deposits reach <code>${REFERRAL_MILESTONE_TOTAL:.0f}</code>\n\n"
        f"<i>Rewards go straight to your wallet balance.</i>"
    )


def refer_view_kb(uid: int):
    link = referral_link_for(uid)
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(sbtn("Share My Referral Link", url=f"https://t.me/share/url?url={urllib.parse.quote(link)}&text={urllib.parse.quote('Join ZENBIO PRO - premium AI accounts, VPN & more at the cheapest prices!')}", style="success"))
    kb.add(sbtn(t(uid, "btn_back_main"), plain=True, callback_data="main", style="success"))
    return kb


@bot.callback_query_handler(func=lambda c: c.data == "refer")
def cb_refer(call):
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    try:
        bot.edit_message_text(refer_view_text(uid), call.message.chat.id, call.message.message_id, reply_markup=refer_view_kb(uid), parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, refer_view_text(uid), reply_markup=refer_view_kb(uid), parse_mode="HTML")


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
        sbtn(t(uid, "btn_add_bal"), style="success", callback_data="deposit_menu"),
        sbtn(t(uid, "btn_shop"), callback_data="shop_folders", style="success"),
        sbtn(t(uid, "btn_orders"), callback_data="orders", style="success"),
        sbtn(t(uid, "btn_back_main"), plain=True, callback_data="main", style="success"),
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

    # Deposit menu: manual bKash/Nagad + Surokkha auto-pay. TRC20/Binance
    # flows stay in the code as dead branches but are no longer offered.
    kb = deposit_menu_kb(uid, rate)
    text = t(uid, "dep_menu", rate=rate, src=safe_html(src))
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")

# ============================================================
#  SUROKKHA PAY — AUTO DEPOSIT (2026-12-06)
#  bKash/Nagad auto-verify via https://surokkhait.com.
#  NOT a direct gateway: the buyer Send-Moneys to the merchant's
#  personal number and submits the TrxID on Surokkha's payment page;
#  Surokkha auto-verifies it via the SMS App on the merchant's phone.
#  Merchant numbers below are the Surokkha account's (owner's elder
#  brother's account, confirmed 2026-12-06). The API key lives ONLY in
#  config.json on the VPS (Surokkha dashboard -> Overview page).
#  Flow: user picks bKash/Nagad + a USD amount -> bot converts to BDT
#  with the live USDT/BDT rate -> create-payment -> buyer gets the
#  payment_url button -> the 60 s poller calls verify-payment until the
#  invoice is paid (max 30 min) -> credit exactly once (atomic
#  UPDATE ... WHERE status='pending'). Success/return URLs are NEVER
#  trusted - every credit follows a verify-payment "paid".
#  The manual bKash/Nagad TrxID flow is untouched (fallback).
# ============================================================
def surokkha_is_configured() -> bool:
    return bool(SUROKKHA_API_KEY and SUROKKHA_BASE_URL)


def _surokkha_request(method, path, payload=None):
    """Low-level Surokkha API call (stdlib urllib, like the rest of the bot).
    Returns (http_code, data_dict_or_None, error_str_or_None).
    429 comes back as code 429 so the caller can back off; a network
    failure comes back as code 0."""
    if not SUROKKHA_API_KEY:
        return 0, None, "Surokkha API key not configured"
    url = f"{SUROKKHA_BASE_URL}{path}"
    headers = {"X-API-Key": SUROKKHA_API_KEY, "Content-Type": "application/json", "User-Agent": "ZENBIO-PRO-SellBot/1.0"}
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, (json.loads(raw) if raw else {}), None
            except Exception:
                return resp.status, {"raw": raw}, None
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8")
            data = json.loads(raw) if raw else None
        except Exception:
            data = None
        return e.code, data, f"HTTP {e.code}"
    except Exception as e:
        return 0, None, str(e)


def surokkha_create_payment(user_id, user_name, method, usdt_amt, bdt_amt, order_id):
    """POST /api/v1/surokkha-pay/create-payment.
    Returns (ok, data_or_None, error_str_or_None). error 'rate_limited'
    means HTTP 429 - caller should back off and retry later."""
    payload = {
        "customer_name": (user_name or f"User {user_id}")[:100],
        "customer_email": f"user{user_id}@zenbio.local",
        "amount": bdt_amt,
        "currency": "BDT",
        "payment_method": method,
        "order_id": order_id,
    }
    if SUROKKHA_WEBHOOK_URL:
        payload["webhook_url"] = SUROKKHA_WEBHOOK_URL
    code, data, err = _surokkha_request("POST", "/api/v1/surokkha-pay/create-payment", payload)
    if code == 429:
        return False, data, "rate_limited"
    if code in (200, 201) and data and data.get("payment_url") and data.get("invoice_id"):
        return True, data, None
    return False, data, (err or f"HTTP {code}")


def surokkha_verify_payment(invoice_id):
    """GET /api/v1/surokkha-pay/verify-payment/{invoice_id}.
    Returns (status_or_None, data, rate_limited). status None = transient
    error (network / 5xx / unexpected body) - retry on the next cycle.
    Statuses: pending / paid / failed / cancelled."""
    code, data, err = _surokkha_request(
        "GET", f"/api/v1/surokkha-pay/verify-payment/{urllib.parse.quote(str(invoice_id), safe='')}"
    )
    if code == 429:
        return None, data, True
    if code == 200 and data and data.get("status"):
        return str(data["status"]).lower(), data, False
    log.warning(f"Surokkha verify failed invoice {invoice_id}: {err}")
    return None, data, False


def surokkha_credit_once(dep_id, verify_data=None):
    """Credit a Surokkha deposit EXACTLY ONCE. The status flip is atomic
    (UPDATE ... WHERE status='pending'); if another path already
    processed this deposit (manual approve / webhook), rowcount is 0 and
    nothing is credited twice. Returns True only when THIS call credited."""
    with db() as con:
        dep = con.execute("SELECT * FROM deposit_requests WHERE id=?", (dep_id,)).fetchone()
        if not dep or dep["status"] != "pending":
            return False
        # Sanity: the verified BDT amount must match what we asked for.
        # A mismatch means the buyer paid a different amount - leave it
        # pending for manual review instead of crediting the wrong value.
        if verify_data:
            try:
                paid_bdt = float(verify_data.get("amount") or 0)
                if paid_bdt > 0 and abs(paid_bdt - float(dep["bdt_amount"] or 0)) > 1.0:
                    log.warning(f"Surokkha amount mismatch #DEP{dep_id}: verified ৳{paid_bdt:.2f} vs expected ৳{float(dep['bdt_amount'] or 0):.2f} - manual review")
                    return False
            except Exception:
                pass
        cur = con.execute(
            "UPDATE deposit_requests SET status='approved', surokkha_status='paid' WHERE id=? AND status='pending'",
            (dep_id,),
        )
        con.commit()
        if cur.rowcount != 1:
            return False
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
    new_bal = add_user_balance(dep["user_id"], float(dep["amount"]))
    maybe_pay_referral_deposit(dep["user_id"], float(dep["amount"]))
    try:
        bot.send_message(
            dep["user_id"],
            t(dep["user_id"], "deposit_approved", dep_id=dep_id, amt=float(dep["amount"]), bal=new_bal),
            reply_markup=main_menu_kb(dep["user_id"]),
            parse_mode="HTML",
        )
    except Exception:
        pass
    try:
        bot.send_message(
            ADMIN_ID,
            f"✪ <b>Surokkha Auto Deposit Approved! (#DEP{dep_id})</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"✮ User: <code>{dep['user_id']}</code>\n"
            f"🃜 <b>Method:</b> {safe_html(dep['method_name'] or 'Surokkha')}\n"
            f"🃜 <b>Credited:</b> <code>+${float(dep['amount']):.2f} USDT</code> (৳{float(dep['bdt_amount'] or 0):.2f})\n"
            f"🃜 <b>Invoice:</b> <code>{safe_html(dep['surokkha_invoice_id'] or '')}</code>\n"
            f"🃜 <b>New balance:</b> <code>${new_bal:.2f} USDT</code>",
        )
    except Exception:
        pass
    return True


def start_surokkha_payment(chat_id, user_id, user_name, method, usdt_amt, rate, edit_msg_id=None):
    """Create the Surokkha invoice for one deposit and send the buyer the
    payment link. The deposit_requests row is created FIRST (status
    pending) so order_id = DEP<id> exists before the API call."""
    m_title = "bKash" if method == "bkash" else "Nagad"
    number = SUROKKHA_BKASH_NUMBER if method == "bkash" else SUROKKHA_NAGAD_NUMBER
    bdt_total = round(usdt_amt * rate, 2)
    kb_back = types.InlineKeyboardMarkup()
    kb_back.add(sbtn(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))
    if not surokkha_is_configured():
        if is_bn(user_id):
            text = (
                "✪ <b>Surokkha Auto-Pay এখনো চালু হয়নি।</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "অটো পেমেন্ট এখনো সেটআপ হয়নি — আপাতত ম্যানুয়াল bKash / Nagad Send Money দিয়ে ডিপোজিট করুন।"
            )
        else:
            text = (
                "✪ <b>Surokkha Auto-Pay is not set up yet.</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "Auto-pay is not enabled yet — please use manual bKash / Nagad Send Money for now."
            )
        if edit_msg_id:
            try:
                bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb_back, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        return None

    now = datetime.now(timezone.utc)
    poll_until = (now + timedelta(seconds=SUROKKHA_POLL_TIMEOUT_S)).isoformat()
    with db() as con:
        cur = con.execute(
            """INSERT INTO deposit_requests(user_id, amount, bdt_amount, usdt_rate, method_name, note, status, surokkha_status, surokkha_poll_until)
               VALUES(?,?,?,?,?,?, 'pending', 'pending', ?)""",
            (user_id, usdt_amt, bdt_total, rate, f"Surokkha {m_title} Auto",
             "Surokkha auto-pay - awaiting payment verification", poll_until),
        )
        dep_id = cur.lastrowid
        con.commit()

    ok, data, err = surokkha_create_payment(user_id, user_name, method, usdt_amt, bdt_total, f"DEP{dep_id}")
    if not ok:
        with db() as con:
            con.execute(
                "UPDATE deposit_requests SET status='failed', surokkha_status='create_failed', note=? WHERE id=?",
                (f"Surokkha create-payment failed: {err}", dep_id),
            )
            con.commit()
        supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
        if is_bn(user_id):
            text = (
                f"✪ <b>Surokkha পেমেন্ট তৈরি হয়নি (#DEP{dep_id})</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"একটু পরে আবার চেষ্টা করুন, অথবা ম্যানুয়াল bKash / Nagad Send Money দিয়ে ডিপোজিট করুন। সমস্যা থাকলে {SUPPORT} কে জানান।"
            )
        else:
            text = (
                f"✪ <b>Surokkha payment could not be created (#DEP{dep_id})</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"Please try again in a minute, or use manual bKash / Nagad Send Money instead. Contact {SUPPORT} if it keeps failing."
            )
        if edit_msg_id:
            try:
                bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb_back, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        return None

    invoice_id = data.get("invoice_id")
    with db() as con:
        con.execute(
            "UPDATE deposit_requests SET surokkha_invoice_id=?, tx_id=? WHERE id=?",
            (invoice_id, data.get("transaction_id"), dep_id),
        )
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn(f"✪ Pay ৳{bdt_total:.2f} - Open Payment Page", url=data["payment_url"], style="success"))
    kb.add(sbtn(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))
    if is_bn(user_id):
        text = (
            f"🃜 <b>Surokkha {m_title} Auto-Pay — পেমেন্ট করুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আপনার ডিপোজিট:</b> <code>${usdt_amt:.2f} USDT</code>\n"
            f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"🃜 <b>মোট সেন্ড মানি করতে হবে:</b> <code>৳{bdt_total:.2f} টাকা</code>\n\n"
            f"🃜 <b>{m_title} Personal Number:</b> <code>{number}</code>\n"
            "✪ <b>পেমেন্টের ধরন:</b> অবশ্যই <b>Send Money</b> করতে হবে!\n\n"
            "✮ নিচের বাটনে ক্লিক করে পেমেন্ট পেজে যান, টাকা Send Money করে TrxID জমা দিন — ভেরিফাই অটো হবে আর ব্যালেন্স নিজে নিজে যোগ হবে (সাধারণত কয়েক মিনিটের মধ্যে)।\n\n"
            f"✮ ডিপোজিট আইডি: <code>#DEP{dep_id}</code> | ইনভয়েস: <code>{safe_html(str(invoice_id))}</code>"
        )
    else:
        text = (
            f"🃜 <b>Surokkha {m_title} Auto-Pay - Pay Now</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐘𝐎𝐔𝐑 𝐃𝐄𝐏𝐎𝐒𝐈𝐓:</b> <code>${usdt_amt:.2f} USDT</code>\n"
            f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐌𝐀𝐑𝐊𝐄𝐓 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"🃜 <b>𝐓𝐎𝐓𝐀𝐋 𝐓𝐎 𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘:</b> <code>৳{bdt_total:.2f} BDT</code>\n\n"
            f"🃜 <b>{m_title} Personal Number:</b> <code>{number}</code>\n"
            "✪ <b>𝐏𝐀𝐘𝐌𝐄𝐍𝐓 𝐓𝐘𝐏𝐄:</b> <b>𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘</b> only!\n\n"
            "✮ Tap the button below to open the payment page, Send Money and submit the TrxID there — verification is automatic and your balance credits by itself (usually within a few minutes).\n\n"
            f"✮ Deposit ID: <code>#DEP{dep_id}</code> | Invoice: <code>{safe_html(str(invoice_id))}</code>"
        )
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    return dep_id


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_surokkha_method:"))
def cb_dep_surokkha_method(call):
    if not require_verified_call(call):
        return
    _, method = call.data.split(":")
    uid = call.from_user.id
    bot.answer_callback_query(call.id)
    rate, src = get_live_usdt_bdt_rate(force_refresh=True)
    m_title = "bKash" if method == "bkash" else "Nagad"
    kb = types.InlineKeyboardMarkup(row_width=4)
    kb.row(
        sbtn("$1", callback_data=f"dep_surokkha_qamt:{method}:1", style="success"),
        sbtn("$2", callback_data=f"dep_surokkha_qamt:{method}:2", style="success"),
        sbtn("$5", callback_data=f"dep_surokkha_qamt:{method}:5", style="success"),
        sbtn("$10", callback_data=f"dep_surokkha_qamt:{method}:10", style="success"),
    )
    # (2026-12-07: the $0.10 / $0.20 / $0.50 quick buttons were removed
    # at the owner's order - typing any amount, including cents, still
    # works via Custom Amount / surokkha_amount_step.)
    kb.row(
        sbtn("Custom Amount", callback_data=f"dep_surokkha_custom:{method}", style="success"),
    )
    kb.row(sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
    if is_bn(uid):
        text = (
            f"✪ <b>Surokkha {m_title} Auto-Pay</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "🃜 <b>আপনি কত ডলার ($) ডিপোজিট করতে চান?</b>\n"
            "নিচের বাটন সিলেক্ট করুন অথবা সরাসরি সংখ্যা লিখে পাঠান (যেমন: <code>0.60</code>):\n"
            "সেন্টও চলবে — <code>0.10</code>, <code>0.20</code>, <code>0.60</code>, <code>1.80</code> যেকোনো পরিমাণ লিখতে পারবেন, কোনো মিনিমাম নাই।"
        )
    else:
        text = (
            f"✪ <b>Surokkha {m_title} Auto-Pay</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
            "𝐇𝐎𝐖 𝐌𝐀𝐍𝐘 𝐃𝐎𝐋𝐋𝐀𝐑𝐒 ($) 𝐃𝐎 𝐘𝐎𝐔 𝐖𝐀𝐍𝐓 𝐓𝐎 𝐃𝐄𝐏𝐎𝐒𝐈𝐓?\n"
            "𝐒𝐄𝐋𝐄𝐂𝐓 𝐀 𝐁𝐔𝐓𝐓𝐎𝐍 𝐁𝐄𝐋𝐎𝐖 𝐎𝐑 𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐍𝐔𝐌𝐁𝐄𝐑 𝐃𝐈𝐑𝐄𝐂𝐓𝐋𝐘 (𝐄.𝐆. 𝟎.𝟔𝟎):\n"
            "𝐂𝐄𝐍𝐓𝐒 𝐖𝐎𝐑𝐊 𝐓𝐎𝐎 — 𝟎.𝟏𝟎, 𝟎.𝟐𝟎, 𝟎.𝟔𝟎, 𝟏.𝟖𝟎, 𝐀𝐍𝐘 𝐀𝐌𝐎𝐔𝐍𝐓, 𝐍𝐎 𝐌𝐈𝐍𝐈𝐌𝐔𝐌."
        )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, surokkha_amount_step, method, rate)


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_surokkha_qamt:"))
def cb_dep_surokkha_qamt(call):
    _, method, amt_s = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    start_surokkha_payment(call.message.chat.id, call.from_user.id, call.from_user.first_name, method, float(amt_s), rate, edit_msg_id=call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_surokkha_custom:"))
def cb_dep_surokkha_custom(call):
    _, method = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    m_title = "bKash" if method == "bkash" else "Nagad"
    uid = call.from_user.id
    if is_bn(uid):
        text = (
            f"🃜 <b>Surokkha {m_title} — নিজের পরিমাণ লিখুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"যেমন: <code>0.60</code> লিখলে <code>৳{0.60 * rate:.2f}</code> সেন্ড মানি করতে হবে।\n\n"
            "ডলারের পরিমাণ লিখে পাঠান (যেমন: <code>0.60</code> বা <code>1.80</code>):"
        )
    else:
        text = (
            f"🃜 <b>Surokkha {m_title} — 𝐄𝐍𝐓𝐄𝐑 𝐘𝐎𝐔𝐑 𝐎𝐖𝐍 𝐀𝐌𝐎𝐔𝐍𝐓</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"𝐄.𝐆. <code>0.60</code> = <code>৳{0.60 * rate:.2f}</code> 𝐓𝐎 𝐒𝐄𝐍𝐃.\n\n"
            "𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐃𝐎𝐋𝐋𝐀𝐑 𝐀𝐌𝐎𝐔𝐍𝐓 (𝐄.𝐆. <code>0.60</code> 𝐎𝐑 <code>1.80</code>):"
        )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, surokkha_amount_step, method, rate)


def surokkha_amount_step(message, method, rate):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)
    try:
        usdt_amt = round(float((message.text or "").strip()), 2)
        if usdt_amt <= 0:
            raise ValueError()
    except Exception:
        bot.reply_to(message, "𓏴 Invalid number (e.g. <code>0.60</code>) or /cancel:")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, surokkha_amount_step, method, rate)
    start_surokkha_payment(message.chat.id, message.from_user.id, message.from_user.first_name, method, usdt_amt, rate)


def periodic_surokkha_poll():
    """60 s poller (runs from the APScheduler loop): verify every pending
    Surokkha invoice. Paid -> credit exactly once; failed/cancelled ->
    reject + tell the user; 30 min timeout -> leave the deposit pending
    for MANUAL review and tell the user + admin (with Approve/Reject
    buttons). A 429 stops this cycle (backoff - next cycle retries)."""
    if not surokkha_is_configured():
        return
    try:
        with db() as con:
            rows = con.execute(
                "SELECT * FROM deposit_requests WHERE method_name LIKE 'Surokkha%' AND status='pending' AND surokkha_invoice_id IS NOT NULL ORDER BY id"
            ).fetchall()
    except Exception as e:
        log.warning(f"Surokkha poll read error: {e}")
        return
    now = datetime.now(timezone.utc)
    for dep in rows:
        dep_id = dep["id"]
        invoice_id = dep["surokkha_invoice_id"]
        try:
            until = datetime.fromisoformat(dep["surokkha_poll_until"]) if dep["surokkha_poll_until"] else None
        except Exception:
            until = None
        if until and now > until:
            # Timeout: stop polling, keep the deposit pending for manual
            # review (admin can still Approve/Reject from the DM below).
            with db() as con:
                cur = con.execute(
                    "UPDATE deposit_requests SET surokkha_status='timeout' WHERE id=? AND surokkha_status='pending'",
                    (dep_id,),
                )
                con.commit()
                if cur.rowcount != 1:
                    continue
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            try:
                if is_bn(dep["user_id"]):
                    u_text = (
                        f"𖣘 <b>Surokkha পেমেন্ট এখনো কনফার্ম হয়নি (#DEP{dep_id})</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"আপনার <code>${float(dep['amount']):.2f}</code> পেমেন্টটি ৩০ মিনিটে অটো ভেরিফাই হয়নি। "
                        f"অ্যাডমিন ম্যানুয়ালি চেক করবেন — কোনো সমস্যা হলে {SUPPORT} কে জানান।"
                    )
                else:
                    u_text = (
                        f"𖣘 <b>Surokkha payment not confirmed yet (#DEP{dep_id})</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"Your <code>${float(dep['amount']):.2f}</code> payment was not auto-verified within 30 minutes. "
                        f"An admin will check it manually — contact {SUPPORT} if needed."
                    )
                bot.send_message(dep["user_id"], u_text, reply_markup=main_menu_kb(dep["user_id"]), parse_mode="HTML")
            except Exception:
                pass
            adm_kb = types.InlineKeyboardMarkup(row_width=2)
            adm_kb.add(
                sbtn(f"✪ Approve (${float(dep['amount']):.2f} USDT)", style="success", callback_data=f"adm_dep_ok:{dep_id}"),
                sbtn("𓏴 Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
            )
            try:
                bot.send_message(
                    ADMIN_ID,
                    f"𖣘 <b>Surokkha payment timed out - manual review (#DEP{dep_id})</b>\n"
                    f"✮ User: <code>{dep['user_id']}</code> | <code>${float(dep['amount']):.2f}</code> (৳{float(dep['bdt_amount'] or 0):.2f})\n"
                    f"🃜 Invoice: <code>{safe_html(str(invoice_id))}</code>\n"
                    "Check the TrxID / Surokkha dashboard, then Approve or Reject:",
                    reply_markup=adm_kb,
                )
            except Exception:
                pass
            continue
        status, data, rate_limited = surokkha_verify_payment(invoice_id)
        if rate_limited:
            log.warning("Surokkha verify hit 429 - backing off this poll cycle")
            return
        if status is None:
            continue
        if status == "paid":
            surokkha_credit_once(dep_id, data)
        elif status in ("failed", "cancelled"):
            with db() as con:
                con.execute("UPDATE deposit_requests SET status='rejected', surokkha_status=? WHERE id=? AND status='pending'", (status, dep_id))
                con.commit()
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            try:
                if is_bn(dep["user_id"]):
                    u_text = (
                        f"𓏴 <b>Surokkha পেমেন্ট {status} হয়েছে (#DEP{dep_id})</b>\n"
                        f"আপনার পেমেন্টটি {status} হয়েছে — কোনো ব্যালেন্স যোগ হয়নি। আবার চেষ্টা করুন বা {SUPPORT} কে জানান।"
                    )
                else:
                    u_text = (
                        f"𓏴 <b>Surokkha payment {status} (#DEP{dep_id})</b>\n"
                        f"Your payment was {status} — no balance was credited. Please try again or contact {SUPPORT}."
                    )
                bot.send_message(dep["user_id"], u_text, reply_markup=main_menu_kb(dep["user_id"]), parse_mode="HTML")
            except Exception:
                pass
        else:
            # Still pending - remember the last check and wait for the
            # next cycle.
            try:
                with db() as con:
                    con.execute("UPDATE deposit_requests SET surokkha_last_checked=? WHERE id=?", (now.isoformat(), dep_id))
                    con.commit()
            except Exception:
                pass


# ============================================================
#  BINANCE AUTO-PAY — USDT DEPOSIT DETECTION (2026-12-07)
#  Spot Wallet deposit history via https://api.binance.com.
#  Reading-only API key: the bot only READS deposit history to
#  detect an incoming USDT payment - it never trades, never
#  withdraws. Key + secret live ONLY in config.json on the VPS
#  (Binance dashboard -> API Management) or env vars - never
#  hardcoded, never in git. The SECRET is still missing - the
#  owner pastes key+secret into ~/sell-bot/config.json himself.
#  Flow: user picks "Pay via Binance (Auto)" + a USD amount -> the
#  bot fetches the owner's USDT deposit address, creates a pending
#  deposit_requests row ("Binance USDT Auto") and tells the buyer
#  to send EXACTLY that USDT amount to the address -> the 60 s
#  poller calls GET /sapi/v1/capital/deposit/hisrec (signed,
#  HMAC-SHA256) and matches a successful (status=1) USDT deposit
#  of the exact amount, received after the row was created ->
#  credit exactly once (atomic UPDATE ... WHERE status='pending'
#  + txId-claim check). Matching is by EXACT amount (within 1
#  cent): if two pending deposits ask for the same amount in the
#  same 30 min window, the first row claims the on-chain txId and
#  the second stays pending for manual review. 30 min timeout ->
#  pending for manual review (admin Approve/Reject DM), same as
#  Surokkha. A 429 stops the cycle (backoff - next cycle retries).
#  The secret is NEVER logged; only the HMAC signature leaves the
#  server. The Binance Pay / UID flow (dep_method:binance,
#  binance_tx_step, verify_binance_pay) is the spec-compliant
#  auto-verify gateway (2026-12-08) — separate from this one.
# ============================================================
def binance_is_configured() -> bool:
    return bool(BINANCE_API_KEY and BINANCE_API_SECRET and BINANCE_BASE_URL)


def _binance_signed_request(path, params=None):
    """Low-level signed Binance SAPI call (stdlib urllib).
    Returns (http_code, data_or_None, error_str_or_None).
    429 comes back as code 429 so the caller can back off; a network
    failure comes back as code 0. The secret is used only to compute
    the HMAC-SHA256 signature - it is never sent, logged or stored."""
    if not BINANCE_API_KEY or not BINANCE_API_SECRET:
        return 0, None, "Binance API key/secret not configured"
    q = dict(params or {})
    q["timestamp"] = int(time.time() * 1000)
    q["recvWindow"] = 5000
    query = urllib.parse.urlencode(q)
    sig = hmac.new(BINANCE_API_SECRET.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
    url = f"{BINANCE_BASE_URL}{path}?{query}&signature={sig}"
    req = urllib.request.Request(url, headers={"X-MBX-APIKEY": BINANCE_API_KEY, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, (json.loads(raw) if raw else {}), None
            except Exception:
                return resp.status, {"raw": raw}, None
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8")
            data = json.loads(raw) if raw else None
        except Exception:
            data = None
        return e.code, data, f"HTTP {e.code}"
    except Exception as e:
        return 0, None, str(e)


def binance_fetch_deposit_history(start_ms, end_ms=None):
    """GET /sapi/v1/capital/deposit/hisrec (coin=USDT, status=1 success).
    Returns (rows_or_None, rate_limited). Each row is a deposit dict
    (amount str, coin, network, status, txId, insertTime ms).
    None + False = transient error - retry on the next cycle."""
    params = {"coin": "USDT", "status": 1, "startTime": int(start_ms), "limit": 100}
    if end_ms:
        params["endTime"] = int(end_ms)
    code, data, err = _binance_signed_request("/sapi/v1/capital/deposit/hisrec", params)
    if code == 429:
        return None, True
    if code == 200 and isinstance(data, list):
        return data, False
    log.warning(f"Binance deposit history failed: {err}")
    return None, False


def binance_get_deposit_address(coin="USDT"):
    """GET /sapi/v1/capital/deposit/address - the owner's USDT deposit
    address (default network). Returns (ok, address, network, err)."""
    code, data, err = _binance_signed_request("/sapi/v1/capital/deposit/address", {"coin": coin})
    if code == 200 and isinstance(data, dict) and data.get("address"):
        return True, str(data["address"]), str(data.get("network") or ""), None
    return False, "", "", (err or f"HTTP {code}")


def binance_credit_once(dep_id, tx_entry):
    """Credit a Binance deposit EXACTLY ONCE. tx_entry is one hisrec
    row (amount, txId, network, insertTime). The status flip is atomic
    (UPDATE ... WHERE status='pending'); the txId is claimed only if
    no other deposit row already holds it and it is not in
    used_transactions - so one on-chain deposit can never credit two
    rows. Returns True only when THIS call credited."""
    tx_id = str(tx_entry.get("txId") or "").strip()
    if not tx_id:
        return False
    try:
        paid = float(tx_entry.get("amount") or 0)
    except Exception:
        return False
    network = str(tx_entry.get("network") or "")
    with db() as con:
        dep = con.execute("SELECT * FROM deposit_requests WHERE id=?", (dep_id,)).fetchone()
        if not dep or dep["status"] != "pending":
            return False
        # Sanity: the on-chain amount must match the declared amount.
        if abs(paid - float(dep["amount"] or 0)) >= 0.01:
            log.warning(f"Binance amount mismatch #DEP{dep_id}: on-chain ${paid:.2f} vs expected ${float(dep['amount'] or 0):.2f} - manual review")
            return False
        # One on-chain deposit credits at most one row, ever.
        clash = con.execute(
            "SELECT 1 FROM deposit_requests WHERE binance_tx_id=? AND id<>? LIMIT 1", (tx_id, dep_id)
        ).fetchone()
        if clash or is_tx_used(tx_id):
            log.warning(f"Binance txId {tx_id} already used - not crediting #DEP{dep_id}")
            return False
        cur = con.execute(
            "UPDATE deposit_requests SET status='approved', binance_status='success', binance_tx_id=?, tx_id=? WHERE id=? AND status='pending'",
            (tx_id, tx_id, dep_id),
        )
        con.commit()
        if cur.rowcount != 1:
            return False
    mark_tx_used(tx_id, "Binance", dep["user_id"], paid)
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
    new_bal = add_user_balance(dep["user_id"], float(dep["amount"]))
    maybe_pay_referral_deposit(dep["user_id"], float(dep["amount"]))
    try:
        bot.send_message(
            dep["user_id"],
            t(dep["user_id"], "deposit_approved", dep_id=dep_id, amt=float(dep["amount"]), bal=new_bal),
            reply_markup=main_menu_kb(dep["user_id"]),
            parse_mode="HTML",
        )
    except Exception:
        pass
    try:
        bot.send_message(
            ADMIN_ID,
            f"✪ <b>Binance Auto Deposit Approved! (#DEP{dep_id})</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"✮ User: <code>{dep['user_id']}</code>\n"
            "🃜 <b>Method:</b> Binance USDT Auto\n"
            f"🃜 <b>Credited:</b> <code>+${float(dep['amount']):.2f} USDT</code>\n"
            f"🃜 <b>TxID:</b> <code>{safe_html(tx_id)}</code>\n"
            f"🃜 <b>Network:</b> <code>{safe_html(network)}</code>\n"
            f"🃜 <b>New balance:</b> <code>${new_bal:.2f} USDT</code>",
        )
    except Exception:
        pass
    return True


def start_binance_payment(chat_id, user_id, user_name, usdt_amt, edit_msg_id=None):
    """Create the Binance deposit: fetch the owner's USDT deposit
    address, then a pending deposit_requests row, then send the buyer
    the exact amount + address. The 60 s poller matches the on-chain
    deposit and credits it. Returns the dep_id or None."""
    kb_back = types.InlineKeyboardMarkup()
    kb_back.add(sbtn(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))
    if not binance_is_configured():
        if is_bn(user_id):
            text = (
                "✪ <b>Binance Auto-Pay এখনো চালু হয়নি।</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "অটো পেমেন্ট এখনো সেটআপ হয়নি — আপাতত ম্যানুয়াল bKash / Nagad Send Money দিয়ে ডিপোজিট করুন।"
            )
        else:
            text = (
                "✪ <b>Binance Auto-Pay is not set up yet.</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "Auto-pay is not enabled yet — please use manual bKash / Nagad Send Money for now."
            )
        if edit_msg_id:
            try:
                bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb_back, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        return None

    ok, address, network, err = binance_get_deposit_address("USDT")
    if not ok:
        if is_bn(user_id):
            text = (
                "✪ <b>Binance অ্যাড্রেস আনা যায়নি।</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "একটু পরে আবার চেষ্টা করুন, অথবা ম্যানুয়াল bKash / Nagad Send Money দিয়ে ডিপোজিট করুন।"
            )
        else:
            text = (
                "✪ <b>Binance address could not be fetched.</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "Please try again in a minute, or use manual bKash / Nagad Send Money instead."
            )
        if edit_msg_id:
            try:
                bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb_back, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=kb_back, parse_mode="HTML")
        return None

    now = datetime.now(timezone.utc)
    poll_until = (now + timedelta(seconds=BINANCE_POLL_TIMEOUT_S)).isoformat()
    with db() as con:
        cur = con.execute(
            """INSERT INTO deposit_requests(user_id, amount, method_name, note, status, binance_status, binance_poll_until)
               VALUES(?,?, 'Binance USDT Auto', 'Binance auto-pay - awaiting on-chain USDT deposit', 'pending', 'pending', ?)""",
            (user_id, usdt_amt, poll_until),
        )
        dep_id = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))
    net_line = f"🃜 <b>Network:</b> <code>{safe_html(network)}</code>\n" if network else ""
    if is_bn(user_id):
        net_warn = f"✪ অবশ্যই <b>{safe_html(network)}</b> নেটওয়ার্ক দিয়ে পাঠাবেন — অন্য নেটওয়ার্কে পাঠালে টাকা পৌঁছাবে না!\n\n" if network else ""
        text = (
            "🃚 <b>Binance Auto-Pay — পেমেন্ট করুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আপনার ডিপোজিট:</b> <code>${usdt_amt:.2f} USDT</code>\n\n"
            "🃜 <b>Binance USDT Deposit Address:</b>\n"
            f"<code>{safe_html(address)}</code>\n"
            f"{net_line}\n"
            f"{net_warn}"
            "✪ <b>ঠিক এই পরিমাণই পাঠাতে হবে — এক পয়সাও কম-বেশি না!</b>\n"
            "অন্য অ্যামাউন্ট পাঠালে অটো মিলবে না, অ্যাডমিন ম্যানুয়ালি চেক করবেন।\n\n"
            "✮ এই অ্যাড্রেসে USDT পাঠান — পেমেন্ট পৌঁছালে ব্যালেন্স নিজে নিজে যোগ হবে (সাধারণত কয়েক মিনিটের মধ্যে)।\n\n"
            f"✮ ডিপোজিট আইডি: <code>#DEP{dep_id}</code>"
        )
    else:
        net_warn = f"✪ You MUST send on the <b>{safe_html(network)}</b> network — another network will not arrive!\n\n" if network else ""
        text = (
            "🃚 <b>Binance Auto-Pay - Pay Now</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐘𝐎𝐔𝐑 𝐃𝐄𝐏𝐎𝐒𝐈𝐓:</b> <code>${usdt_amt:.2f} USDT</code>\n\n"
            "🃜 <b>Binance USDT Deposit Address:</b>\n"
            f"<code>{safe_html(address)}</code>\n"
            f"{net_line}\n"
            f"{net_warn}"
            "✪ <b>Send EXACTLY this amount — not a cent more or less!</b>\n"
            "A different amount will not auto-match; an admin will have to check it manually.\n\n"
            "✮ Send USDT to this address — your balance credits by itself once the payment arrives (usually within a few minutes).\n\n"
            f"✮ Deposit ID: <code>#DEP{dep_id}</code>"
        )
    if edit_msg_id:
        try:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    return dep_id


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_binance_qamt:"))
def cb_dep_binance_qamt(call):
    _, amt_s = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    start_binance_payment(call.message.chat.id, call.from_user.id, call.from_user.first_name, float(amt_s), edit_msg_id=call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_binance_custom"))
def cb_dep_binance_custom(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    if is_bn(uid):
        text = (
            "🃚 <b>Binance Auto-Pay — নিজের পরিমাণ লিখুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "ডলারের পরিমাণ লিখে পাঠান (যেমন: <code>0.60</code> বা <code>1.80</code>):"
        )
    else:
        text = (
            "🃚 <b>Binance Auto-Pay — 𝐄𝐍𝐓𝐄𝐑 𝐘𝐎𝐔𝐑 𝐎𝐖𝐍 𝐀𝐌𝐎𝐔𝐍𝐓</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐃𝐎𝐋𝐋𝐀𝐑 𝐀𝐌𝐎𝐔𝐍𝐓 (𝐄.𝐆. <code>0.60</code> 𝐎𝐑 <code>1.80</code>):"
        )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, binance_amount_step)


def binance_amount_step(message):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)
    try:
        usdt_amt = round(float((message.text or "").strip()), 2)
        if usdt_amt <= 0:
            raise ValueError()
    except Exception:
        bot.reply_to(message, "𓏴 Invalid number (e.g. <code>0.60</code>) or /cancel:")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, binance_amount_step)
    start_binance_payment(message.chat.id, message.from_user.id, message.from_user.first_name, usdt_amt)


def periodic_binance_poll():
    """60 s poller (runs from the APScheduler loop): match pending
    Binance USDT deposits against the account's on-chain deposit
    history. Exact-amount match -> credit exactly once; 30 min
    timeout -> leave the deposit pending for MANUAL review and tell
    the user + admin (with Approve/Reject buttons). A 429 stops this
    cycle (backoff - next cycle retries). One hisrec call per cycle
    covers all pending rows."""
    if not binance_is_configured():
        return
    try:
        with db() as con:
            rows = con.execute(
                "SELECT * FROM deposit_requests WHERE method_name='Binance USDT Auto' AND status='pending' ORDER BY id"
            ).fetchall()
    except Exception as e:
        log.warning(f"Binance poll read error: {e}")
        return
    if not rows:
        return
    now = datetime.now(timezone.utc)
    active = []
    for dep in rows:
        dep_id = dep["id"]
        try:
            until = datetime.fromisoformat(dep["binance_poll_until"]) if dep["binance_poll_until"] else None
        except Exception:
            until = None
        if until and now > until:
            # Timeout: stop polling, keep the deposit pending for manual
            # review (admin can still Approve/Reject from the DM below).
            with db() as con:
                cur = con.execute(
                    "UPDATE deposit_requests SET binance_status='timeout' WHERE id=? AND binance_status='pending'",
                    (dep_id,),
                )
                con.commit()
                if cur.rowcount != 1:
                    continue
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            try:
                if is_bn(dep["user_id"]):
                    u_text = (
                        f"𖣘 <b>Binance পেমেন্ট এখনো কনফার্ম হয়নি (#DEP{dep_id})</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"আপনার <code>${float(dep['amount']):.2f}</code> পেমেন্টটি ৩০ মিনিটে অটো ভেরিফাই হয়নি। "
                        f"অ্যাডমিন ম্যানুয়ালি চেক করবেন — কোনো সমস্যা হলে {SUPPORT} কে জানান।"
                    )
                else:
                    u_text = (
                        f"𖣘 <b>Binance payment not confirmed yet (#DEP{dep_id})</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"Your <code>${float(dep['amount']):.2f}</code> payment was not auto-verified within 30 minutes. "
                        f"An admin will check it manually — contact {SUPPORT} if needed."
                    )
                bot.send_message(dep["user_id"], u_text, reply_markup=main_menu_kb(dep["user_id"]), parse_mode="HTML")
            except Exception:
                pass
            adm_kb = types.InlineKeyboardMarkup(row_width=2)
            adm_kb.add(
                sbtn(f"✪ Approve (${float(dep['amount']):.2f} USDT)", style="success", callback_data=f"adm_dep_ok:{dep_id}"),
                sbtn("𓏴 Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
            )
            try:
                bot.send_message(
                    ADMIN_ID,
                    f"𖣘 <b>Binance payment timed out - manual review (#DEP{dep_id})</b>\n"
                    f"✮ User: <code>{dep['user_id']}</code> | <code>${float(dep['amount']):.2f} USDT</code>\n"
                    "Check the Binance deposit history for the exact amount, then Approve or Reject:",
                    reply_markup=adm_kb,
                )
            except Exception:
                pass
            continue
        active.append(dep)
    if not active:
        return
    # One deposit-history call for the whole cycle (last 40 min).
    start_ms = int((now - timedelta(minutes=40)).timestamp() * 1000)
    end_ms = int(now.timestamp() * 1000) + 5000
    history, rate_limited = binance_fetch_deposit_history(start_ms, end_ms)
    if rate_limited:
        log.warning("Binance deposit history hit 429 - backing off this poll cycle")
        return
    if history is None:
        return
    # Index successful deposits by txId (dedupe: same txId twice).
    seen = {}
    for entry in history:
        if not isinstance(entry, dict):
            continue
        tx_id = str(entry.get("txId") or "").strip()
        if tx_id and tx_id not in seen:
            seen[tx_id] = entry
    for dep in active:
        dep_id = dep["id"]
        try:
            expected = float(dep["amount"] or 0)
        except Exception:
            continue
        # Only deposits received after this row was created can match
        # (10 min grace for clock skew).
        try:
            created = datetime.strptime(dep["created_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            created = None
        match = None
        for tx_id, entry in seen.items():
            try:
                amt = float(entry.get("amount") or 0)
                ins = int(entry.get("insertTime") or 0)
            except Exception:
                continue
            if abs(amt - expected) >= 0.01:
                continue
            if created and ins and ins < int(created.timestamp() * 1000) - 600_000:
                continue
            if is_tx_used(tx_id):
                continue
            match = entry
            break
        if match:
            binance_credit_once(dep_id, match)
        else:
            try:
                with db() as con:
                    con.execute("UPDATE deposit_requests SET binance_last_checked=? WHERE id=?", (now.isoformat(), dep_id))
                    con.commit()
            except Exception:
                pass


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
            kb.add(sbtn(" Back", callback_data="deposit_menu", style="success"))
            return bot.edit_message_text(f"✪ TRC20 Wallet not set yet. Contact {SUPPORT}.", call.message.chat.id, call.message.message_id, reply_markup=kb)
        start_ms = int(time.time() * 1000)
        set_user_session(uid, "dep_trc20_tx", {"wallet": wallet, "start_ms": start_ms})
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        text = (
            "🃜 <b>USDT (TRC20) — Auto Verified Deposit</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"✪ <b>TRC20 Wallet Address:</b>\n<code>{safe_html(wallet)}</code>\n"
            "✮ <b>Network:</b> <code>TRON (TRC20)</code>\n\n"
            "1 Send your desired <b>USDT (TRC20)</b> to the address above.\n"
            "2 Paste the <b>Transaction Hash (TxID)</b> here right now.\n\n"
            "𖣘 <i>Auto-verified on TRON blockchain in seconds!</i>"
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, trc20_txid_step, wallet, start_ms)

    elif method == "binance":
        # Binance Pay — AMOUNT FIRST (spec Section 1): the expected amount
        # is known before payment, so API matching is reliable.
        b_uid = get_setting("binance_uid", "").strip()
        if not b_uid:
            kb = types.InlineKeyboardMarkup()
            kb.add(sbtn(" Back", callback_data="deposit_menu", style="success"))
            return bot.edit_message_text(f"✪ Binance UID not set yet. Contact {SUPPORT}.", call.message.chat.id, call.message.message_id, reply_markup=kb)
        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            sbtn("$1", callback_data="dep_pay_qamt:1", style="success"),
            sbtn("$2", callback_data="dep_pay_qamt:2", style="success"),
            sbtn("$5", callback_data="dep_pay_qamt:5", style="success"),
            sbtn("$10", callback_data="dep_pay_qamt:10", style="success"),
        )
        kb.add(
            sbtn("✪ Custom Amount", callback_data="dep_pay_custom", style="success"),
            sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"),
        )
        text = (
            "🃚 <b>Binance Pay Deposit</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "🃜 <b>How much do you want to deposit?</b>\n"
            "Pick an amount — you will pay exactly this much to the Binance Pay UID."
        )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")

    elif method == "surokkha":
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn(f"🃜 Surokkha bKash (Auto • 1$ = ৳{rate:.2f})", callback_data="dep_surokkha_method:bkash", style="success"),
            sbtn(f"🃚 Surokkha Nagad (Auto • 1$ = ৳{rate:.2f})", callback_data="dep_surokkha_method:nagad", style="success"),
            sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"),
        )
        if is_bn(uid):
            text = (
                "✪ <b>Surokkha Auto-Pay — bKash / Nagad</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
                "পেমেন্ট পেজে গিয়ে Send Money করুন আর TrxID জমা দিন — ভেরিফাই অটো হবে, ব্যালেন্স নিজে নিজে যোগ হবে। ম্যানুয়াল অ্যাডমিন অ্যাপ্রুভালের দরকার নাই।\n\n"
                "কোনটা দিয়ে পে করবেন?"
            )
        else:
            text = (
                "✪ <b>Surokkha Auto-Pay — bKash / Nagad</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n\n"
                "Pay on the payment page and submit the TrxID there — verification is automatic and your balance credits by itself. No manual admin approval needed.\n\n"
                "Which one will you pay with?"
            )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
    elif method == "binance_auto":
        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            sbtn("$1", callback_data="dep_binance_qamt:1", style="success"),
            sbtn("$2", callback_data="dep_binance_qamt:2", style="success"),
            sbtn("$5", callback_data="dep_binance_qamt:5", style="success"),
            sbtn("$10", callback_data="dep_binance_qamt:10", style="success"),
        )
        kb.row(
            sbtn("Custom Amount", callback_data="dep_binance_custom", style="success"),
        )
        kb.row(sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        if is_bn(uid):
            text = (
                "🃚 <b>Binance Auto-Pay — USDT Deposit</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "🃜 <b>আপনি কত USDT ডিপোজিট করতে চান?</b>\n"
                "নিচের বাটন সিলেক্ট করুন অথবা সরাসরি সংখ্যা লিখে পাঠান (যেমন: <code>2</code> বা <code>0.60</code>):\n"
                "সেন্টও চলবে — যেকোনো পরিমাণ লিখতে পারবেন, কোনো মিনিমাম নাই।"
            )
        else:
            text = (
                "🃚 <b>Binance Auto-Pay — USDT Deposit</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "𝐇𝐎𝐖 𝐌𝐔𝐂𝐇 𝐔𝐒𝐃𝐓 𝐃𝐎 𝐘𝐎𝐔 𝐖𝐀𝐍𝐓 𝐓𝐎 𝐃𝐄𝐏𝐎𝐒𝐈𝐓?\n"
                "𝐒𝐄𝐋𝐄𝐂𝐓 𝐀 𝐁𝐔𝐓𝐓𝐎𝐍 𝐁𝐄𝐋𝐎𝐖 𝐎𝐑 𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐍𝐔𝐌𝐁𝐄𝐑 𝐃𝐈𝐑𝐄𝐂𝐓𝐋𝐘 (𝐄.𝐆. 𝟐 𝐎𝐑 𝟎.𝟔𝟎):\n"
                "𝐂𝐄𝐍𝐓𝐒 𝐖𝐎𝐑𝐊 𝐓𝐎𝐎 — 𝐀𝐍𝐘 𝐀𝐌𝐎𝐔𝐍𝐓, 𝐍𝐎 𝐌𝐈𝐍𝐈𝐌𝐔𝐌."
            )
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            bot.send_message(call.message.chat.id, text, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, binance_amount_step)
    elif method in ("bkash", "nagad"):
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        m_title = "bKash" if method == "bkash" else "Nagad"
        number = get_setting("bkash_number" if method == "bkash" else "nagad_number", "017XXXXXXXX")
        set_user_session(uid, "dep_bd_usdt_amt", {"method": method, "rate": rate, "number": number})

        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            sbtn("$1", callback_data=f"dep_qamt:{method}:1", style="success"),
            sbtn("$2", callback_data=f"dep_qamt:{method}:2", style="success"),
            sbtn("$5", callback_data=f"dep_qamt:{method}:5", style="success"),
            sbtn("$10", callback_data=f"dep_qamt:{method}:10", style="success"),
        )
        # Custom amount only (2026-12-07: the $0.10 / $0.20 / $0.50 quick
        # buttons were removed at the owner's order - typing any amount,
        # including cents, still works via Custom Amount / dep_custom).
        kb.row(
            sbtn("Custom Amount", callback_data=f"dep_custom:{method}", style="success"),
        )
        kb.row(sbtn(t(uid, "btn_cancel"), style="danger", callback_data="deposit_menu"))
        if is_bn(uid):
            text = (
                f"🃜 <b>{m_title} Send Money Deposit</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🃜 <b>আজকের মার্কেট USDT রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
                f"ⓘ <i>({safe_html(src)})</i>\n\n"
                "🃜 <b>আপনি কত ডলার ($) ডিপোজিট করতে চান?</b>\n"
                "নিচের বাটন সিলেক্ট করুন অথবা সরাসরি সংখ্যা লিখে পাঠান (যেমন: <code>2</code>):\n"
                "সেন্টও চলবে — <code>0.10</code>, <code>0.20</code>, <code>0.60</code>, <code>1.80</code> যেকোনো পরিমাণ লিখতে পারবেন, কোনো মিনিমাম নাই।"
            )
        else:
            text = (
                f"🃜 <b>{m_title} Send Money Deposit</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐌𝐀𝐑𝐊𝐄𝐓 𝐔𝐒𝐃𝐓 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
                f"ⓘ <i>({safe_html(src)})</i>\n\n"
                "𝐇𝐎𝐖 𝐌𝐀𝐍𝐘 𝐃𝐎𝐋𝐋𝐀𝐑𝐒 ($) 𝐃𝐎 𝐘𝐎𝐔 𝐖𝐀𝐍𝐓 𝐓𝐎 𝐃𝐄𝐏𝐎𝐒𝐈𝐓?\n"
                "𝐒𝐄𝐋𝐄𝐂𝐓 𝐀 𝐁𝐔𝐓𝐓𝐎𝐍 𝐁𝐄𝐋𝐎𝐖 𝐎𝐑 𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐍𝐔𝐌𝐁𝐄𝐑 𝐃𝐈𝐑𝐄𝐂𝐓𝐋𝐘 (𝐄.𝐆. 𝟐):\n"
                "𝐂𝐄𝐍𝐓𝐒 𝐖𝐎𝐑𝐊 𝐓𝐎𝐎 — 𝟎.𝟏𝟎, 𝟎.𝟐𝟎, 𝟎.𝟔𝟎, 𝟏.𝟖𝟎, 𝐀𝐍𝐘 𝐀𝐌𝐎𝐔𝐍𝐓, 𝐍𝐎 𝐌𝐈𝐍𝐈𝐌𝐔𝐌."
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
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    txid = (message.text or "").strip()
    wait_m = bot.reply_to(message, "𖣘 <i>Checking TRON Blockchain for your TRC20 TxID...</i>")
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
        maybe_pay_referral_deposit(message.from_user.id, amt_usdt)
        bot.edit_message_text(
            f"✪ <b>TRC20 Deposit Auto-Verified!</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"🃜 <b>Credited:</b> <code>+${amt_usdt:.2f} USDT</code>\n"
            f"🃜 <b>New Balance:</b> <code>${new_bal:.2f} USDT</code>",
            wait_m.chat.id, wait_m.message_id, reply_markup=main_menu_kb(message.from_user.id), parse_mode="HTML"
        )
        try:
            bot.send_message(ADMIN_ID, f"𖣘 <b>TRC20 Auto-Verified!</b>\n✮ {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>) | +${amt_usdt:.2f} USDT")
        except Exception:
            pass
    else:
        bot.edit_message_text(f"{info_msg}\n\n Send a valid <b>TRC20 TxID</b> or /cancel:", wait_m.chat.id, wait_m.message_id, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(message.chat.id, trc20_txid_step, wallet, start_ms)

@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_pay_qamt:"))
def cb_dep_pay_qamt(call):
    _, amt_s = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    show_binance_pay_uid(call.message.chat.id, call.from_user.id, float(amt_s), edit_msg_id=call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_pay_custom"))
def cb_dep_pay_custom(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    text = (
        "🃚 <b>Binance Pay — ENTER YOUR OWN AMOUNT</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "TYPE THE DOLLAR AMOUNT (E.G. <code>0.30</code> OR <code>1.80</code>):"
    )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, binance_pay_amount_step)


def binance_pay_amount_step(message):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)
    try:
        usdt_amt = round(float((message.text or "").strip()), 2)
        if usdt_amt <= 0:
            raise ValueError()
    except Exception:
        bot.reply_to(message, "𓏴 Invalid number (e.g. <code>0.30</code>) or /cancel:")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, binance_pay_amount_step)
    show_binance_pay_uid(message.chat.id, message.from_user.id, usdt_amt)


def show_binance_pay_uid(chat_id, user_id, amount, edit_msg_id=None):
    """Amount chosen — show the Pay UID + exact amount, then wait for the
    Order ID. The expected amount + request time are stored so the
    verifier can match them (spec Section 1: amount-first)."""
    b_uid = get_setting("binance_uid", "").strip()
    if not b_uid:
        return bot.send_message(chat_id, f"✪ Binance UID not set yet. Contact {SUPPORT}.")
    start_ms = int(time.time() * 1000)
    set_user_session(user_id, "dep_binance_tx", {"uid": b_uid, "start_ms": start_ms, "expected_amt": float(amount)})
    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="deposit_menu"))
    text = (
        "🃚 <b>Binance Pay Deposit</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"ⓘ <b>Binance Pay UID:</b> <code>{safe_html(b_uid)}</code>\n"
        f"🃜 <b>Amount to pay:</b> <code>${float(amount):.2f} USDT</code>\n"
        "🃜 <b>Currency:</b> <code>USDT</code>\n\n"
        f"1 Send exactly <b>${float(amount):.2f} USDT</b> to the Binance Pay UID above (Binance Pay / Send).\n"
        "2 Copy the <b>Order ID</b> from the payment receipt and paste it here.\n\n"
        "𖣘 <i>Auto-verified by Binance API in seconds — no screenshot needed.</i>"
    )
    try:
        if edit_msg_id:
            bot.edit_message_text(text, chat_id, edit_msg_id, reply_markup=kb, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(chat_id, binance_tx_step, b_uid, start_ms, float(amount))


def binance_tx_step(message, b_uid, start_ms, expected_amt=0.0):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    tx_ref = (message.text or message.caption or "").strip()
    file_id = message.photo[-1].file_id if message.photo else (message.document.file_id if message.document else None)

    def _manual_pending(reason):
        """Spec Section 4/5: any non-verified outcome -> NO credit, the
        deposit goes to the admin for manual approval, and the admin is
        notified with the outcome (Gotcha #4 — never silent)."""
        clear_user_session(message.from_user.id)
        with db() as con:
            cur = con.execute(
                "INSERT INTO deposit_requests(user_id, amount, method_name, tx_id, screenshot_file, note, status) VALUES(?,?,'Binance Pay',?,?,?,'pending')",
                (message.from_user.id, float(expected_amt or 0), tx_ref, file_id,
                 f"Binance Pay {reason}")
            )
            dep_id = cur.lastrowid
            con.commit()
        supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
        bot.reply_to(
            message,
            f"✪ <b>Binance Pay Deposit Submitted (#DEP{dep_id})</b>\n"
            f"𖣘 {safe_html(reason)}\nAdmin will verify shortly.",
            reply_markup=main_menu_kb(message.from_user.id),
        )
        adm_kb = types.InlineKeyboardMarkup(row_width=2)
        adm_kb.add(
            sbtn("✄ Enter USDT & Approve", style="success", callback_data=f"adm_dep_edit:{dep_id}"),
            sbtn("𓏴 Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
            sbtn("✮𓏲ּ𝄢 Message User", callback_data=f"adm_msg_u:{message.from_user.id}", style="success"),
        )
        cap = (
            f"🃚 <b>Binance Pay Deposit — Manual Check (#DEP{dep_id})</b>\n"
            f"✮ {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)\n"
            f"🃜 Expected: <code>${float(expected_amt or 0):.2f} USDT</code>\n"
            f"ⓘ Order ID: <code>{safe_html(tx_ref or 'Screenshot')}</code>\n"
            f"𓏴 <b>Auto-verify: {safe_html(reason)}</b>"
        )
        try:
            if file_id and message.photo:
                bot.send_photo(ADMIN_ID, file_id, caption=cap, reply_markup=adm_kb)
            else:
                bot.send_message(ADMIN_ID, cap, reply_markup=adm_kb)
        except Exception:
            pass
        return dep_id

    if tx_ref and not file_id:
        outcome, amt_usdt, currency, msg_info = verify_binance_pay(tx_ref, expected_amt, start_ms)
        if outcome == "VERIFIED":
            ok, new_bal, dep_id = credit_binance_pay_deposit(message.from_user.id, tx_ref, amt_usdt, currency)
            if ok:
                clear_user_session(message.from_user.id)
                maybe_pay_referral_deposit(message.from_user.id, amt_usdt)
                bot.reply_to(
                    message,
                    f"✪ <b>Binance Pay Auto-Verified!</b>\n🃜 +${amt_usdt:.2f} {currency} | 🃜 Balance: ${new_bal:.2f} USDT",
                    reply_markup=main_menu_kb(message.from_user.id)
                )
                # Admin notified on success too (Gotcha #4).
                try:
                    bot.send_message(
                        ADMIN_ID,
                        f"✪ <b>Binance Pay Auto-Verified (#DEP{dep_id})</b>\n"
                        f"✮ {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)\n"
                        f"🃜 +${amt_usdt:.2f} {currency} | Order ID: <code>{safe_html(tx_ref)}</code>",
                    )
                except Exception:
                    pass
                return
            # Lost the claim race between verify and credit — manual check.
            return _manual_pending("ALREADY_USED — this Order ID was just used by another request.")
        # Every other outcome: no credit, manual admin approval (spec).
        return _manual_pending(f"{outcome} — {msg_info}")

    # Screenshot/file sent (never asked for, but accepted) -> manual check.
    return _manual_pending("Screenshot received — manual check.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_qamt:"))
def cb_dep_qamt(call):
    _, method, amt_s = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    number = get_setting("bkash_number" if method == "bkash" else "nagad_number", "017XXXXXXXX")
    show_bd_send_money_instruction(call.message.chat.id, call.from_user.id, method, float(amt_s), rate, number, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("dep_custom:"))
def cb_dep_custom(call):
    # "Custom Amount" button (2026-12-05): prompts for any typed amount,
    # e.g. 0.60 / 1.80 — the typed-amount step already accepts any > 0.
    _, method = call.data.split(":")
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    bot.answer_callback_query(call.id)
    rate, _ = get_live_usdt_bdt_rate(force_refresh=True)
    number = get_setting("bkash_number" if method == "bkash" else "nagad_number", "017XXXXXXXX")
    m_title = "bKash" if method == "bkash" else "Nagad"
    uid = call.from_user.id
    if is_bn(uid):
        text = (
            f"🃜 <b>{m_title} — নিজের পরিমাণ লিখুন</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"যেমন: <code>0.60</code> লিখলে <code>৳{0.60 * rate:.2f}</code> সেন্ড মানি করতে হবে।\n\n"
            "ডলারের পরিমাণ লিখে পাঠান (যেমন: <code>0.60</code> বা <code>1.80</code>):"
        )
    else:
        text = (
            f"🃜 <b>{m_title} — 𝐄𝐍𝐓𝐄𝐑 𝐘𝐎𝐔𝐑 𝐎𝐖𝐍 𝐀𝐌𝐎𝐔𝐍𝐓</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"𝐄.𝐆. <code>0.60</code> = <code>৳{0.60 * rate:.2f}</code> 𝐓𝐎 𝐒𝐄𝐍𝐃.\n\n"
            "𝐓𝐘𝐏𝐄 𝐓𝐇𝐄 𝐃𝐎𝐋𝐋𝐀𝐑 𝐀𝐌𝐎𝐔𝐍𝐓 (𝐄.𝐆. <code>0.60</code> 𝐎𝐑 <code>1.80</code>):"
        )
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception:
        bot.send_message(call.message.chat.id, text, parse_mode="HTML")
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, bd_deposit_usdt_step, method, rate, number)

def bd_deposit_usdt_step(message, method, rate, number):
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        clear_user_session(message.from_user.id)
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)
    try:
        usdt_amt = round(float((message.text or "").strip()), 2)
        if usdt_amt <= 0:
            raise ValueError()
    except Exception:
        bot.reply_to(message, "𓏴 Invalid number (e.g. <code>2</code>) or /cancel:")
        return bot.register_next_step_handler_by_chat_id(message.chat.id, bd_deposit_usdt_step, method, rate, number)

    show_bd_send_money_instruction(message.chat.id, message.from_user.id, method, usdt_amt, rate, number)

def show_bd_send_money_instruction(chat_id, user_id, method, usdt_amt: float, rate: float, number: str, edit_msg_id=None):
    m_title = "bKash" if method == "bkash" else "Nagad"
    bdt_total = round(usdt_amt * rate, 2)
    set_user_session(user_id, "dep_bd_proof", {"method": m_title, "usdt_amt": usdt_amt, "bdt_total": bdt_total, "rate": rate})

    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn(t(user_id, "btn_cancel"), style="danger", callback_data="deposit_menu"))

    if is_bn(user_id):
        text = (
            f"🃜 <b>{m_title} Send Money — পেমেন্ট নির্দেশনা</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>আপনার ডিপোজিট:</b> <code>${usdt_amt:.2f} USDT</code>\n"
            f"🃜 <b>আজকের মার্কেট রেট:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"🃜 <b>মোট সেন্ড মানি করতে হবে:</b> <code>৳{bdt_total:.2f} টাকা</code>\n\n"
            f"🃜 <b>{m_title} Personal Number:</b> <code>{safe_html(number)}</code>\n"
            "✪ <b>পেমেন্টের ধরন:</b> অবশ্যই <b>Send Money</b> করতে হবে!\n\n"
            f"✪ <b>বিকাশ/নগদে ডিপোজিট সংক্রান্ত কোনো সমস্যা হলে তাৎক্ষণিক {SUPPORT} এর সাথে যোগাযোগ করুন।</b>\n\n"
            "✮ টাকা Send Money করে পেমেন্টের <b>Screenshot (Photo)</b> অথবা <b>TrxID</b> এখানে পাঠান:"
        )
    else:
        text = (
            f"🃜 <b>{m_title} Send Money — Payment Instructions</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🃜 <b>𝐘𝐎𝐔𝐑 𝐃𝐄𝐏𝐎𝐒𝐈𝐓:</b> <code>${usdt_amt:.2f} USDT</code>\n"
            f"🃜 <b>𝐃𝐀𝐈𝐋𝐘 𝐌𝐀𝐑𝐊𝐄𝐓 𝐑𝐀𝐓𝐄:</b> <code>1 USDT = ৳{rate:.2f} BDT</code>\n"
            f"🃜 <b>𝐓𝐎𝐓𝐀𝐋 𝐓𝐎 𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘:</b> <code>৳{bdt_total:.2f} BDT</code>\n\n"
            f"🃜 <b>{m_title} Personal Number:</b> <code>{safe_html(number)}</code>\n"
            "✪ <b>𝐏𝐀𝐘𝐌𝐄𝐍𝐓 𝐓𝐘𝐏𝐄:</b> <b>𝐒𝐄𝐍𝐃 𝐌𝐎𝐍𝐄𝐘</b> only!\n\n"
            f"✪ <b>𝐅𝐎𝐑 𝐀𝐍𝐘 𝐃𝐄𝐏𝐎𝐒𝐈𝐓 𝐈𝐒𝐒𝐔𝐄, 𝐂𝐎𝐍𝐓𝐀𝐂𝐓 {SUPPORT} 𝐈𝐌𝐌𝐄𝐃𝐈𝐀𝐓𝐄𝐋𝐘.</b>\n\n"
            "✮ After sending the money, send your payment <b>Screenshot (Photo)</b> or <b>TrxID</b> here:"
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
        t(message.from_user.id, "deposit_submitted", dep_id=dep_id, amt=usdt_amt, bdt=bdt_total),
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )

    adm_kb = types.InlineKeyboardMarkup(row_width=2)
    adm_kb.add(
        sbtn(f"✪ Approve (${usdt_amt:.2f} USDT)", style="success", callback_data=f"adm_dep_ok:{dep_id}"),
        sbtn("✄ Edit USDT & Approve", callback_data=f"adm_dep_edit:{dep_id}", style="success"),
        sbtn("𓏴 Reject", style="danger", callback_data=f"adm_dep_no:{dep_id}"),
        sbtn("✮𓏲ּ𝄢 Message User", callback_data=f"adm_msg_u:{message.from_user.id}", style="success"),
    )
    cap = (
        f"🃜 <b>New {m_title} Send Money (#DEP{dep_id})</b>\n"
        f"✮ {safe_html(message.from_user.first_name)} (<code>{message.from_user.id}</code>)\n"
        f"🃜 <b>USDT:</b> <code>${usdt_amt:.2f}</code> | <b>Expected BDT:</b> <code>৳{bdt_total:.2f}</code>\n"
        f"✄ <b>Note/TrxID:</b> <code>{safe_html(note[:250])}</code>"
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
            return bot.reply_to(message, "𓏴 Deposit cancelled.", reply_markup=main_menu_kb(message.from_user.id))
        return handle_bottom_reply_buttons(message)

    if not message.photo and not message.document and not (message.text and len(message.text.strip()) >= 4):
        bot.reply_to(message, "✪ Send payment <b>Screenshot</b> or <b>TrxID</b> (or /cancel):")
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
        return binance_tx_step(message, payload.get("uid", ""), payload.get("start_ms", 0), float(payload.get("expected_amt") or 0))
    elif state_type == "live_chat":
        return live_chat_user_step(message)


@bot.message_handler(func=lambda m: m.chat.type == "private" and m.content_type == "text" and m.text and not m.text.startswith("/") and m.text.strip() not in MENU_BUTTON_TEXTS and m.from_user.id != ADMIN_ID, content_types=["text"])
def handle_free_text_live_chat(message):
    # Plain text with no active session (e.g. a user just typing "hi"):
    # auto-start live chat and forward it to the admin instantly, so the
    # admin sees it without the user having to tap Live Chat first.
    # Registered AFTER every other text handler, and skipped whenever a
    # flow session is active (amount steps, deposit proofs, ...).
    state_type, _ = get_user_session(message.from_user.id)
    if state_type:
        return
    if not ensure_user_ready_msg(message):
        return
    set_user_session(message.from_user.id, "live_chat", {"context": "Live Chat"})
    bot.register_next_step_handler_by_chat_id(message.chat.id, live_chat_user_step)
    live_chat_user_step(message)


# ============================================================
#  PRODUCT VIEW & WALLET PURCHASE
# ============================================================
def _split_long_text(text, limit=4000):
    """Split text into chunks of at most `limit` chars, breaking at line
    boundaries (a single over-long line is hard-split)."""
    chunks, cur = [], ""
    for line in (text or "").split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            chunks.append(cur)
            cur = ""
        while len(line) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return chunks or [""]


def _send_file_piece(chat_id, piece, caption):
    """Re-send one file piece to the buyer using its stored file_id.
    Returns True on success, False when Telegram refuses it (e.g. the
    file is over the 50 MB bot send limit)."""
    kind = (piece or {}).get("kind")
    try:
        if kind == "photo":
            bot.send_photo(chat_id, piece["file_id"], caption=caption)
        elif kind == "video":
            bot.send_video(chat_id, piece["file_id"], caption=caption)
        else:
            bot.send_document(chat_id, piece["file_id"], caption=caption)
        return True
    except Exception as e:
        log.warning(f"file delivery failed: {e}")
        return False


def _send_delivery_message(chat_id, user_id, code, title, qty, pieces, edit_msg_id=None, reply_markup=None, pid=None):
    """Send the order-delivered confirmation. `pieces` are stock pieces:
    text strings (legacy) or piece dicts {kind, content, file_id, ...}.
    Text pieces render inline (split >4096 chars, as before); file
    pieces are re-sent with send_document / send_photo / send_video
    using the stored file_id. A file Telegram refuses (e.g. over the
    50 MB bot send limit) is reported to the buyer with the support
    handle instead of failing silently."""
    norm = []
    for p in pieces or []:
        norm.append(p if isinstance(p, dict) else {"kind": "text", "content": str(p)})
    text_pieces = [p for p in norm if not _piece_is_file(p)]
    file_pieces = [p for p in norm if _piece_is_file(p)]
    deliv_lines = []
    for p in text_pieces:
        deliv_lines.append(f"<code>{safe_html(p.get('content') or '')}</code>")
    for p in file_pieces:
        deliv_lines.append(f"<code>{safe_html(_file_piece_label(p))}</code>")
    deliv_text = "\n".join(deliv_lines)
    yop, extra = _delivery_extras(pid)
    if yop:
        deliv_text = yop + "\n" + deliv_text
    if extra:
        deliv_text = deliv_text + "\n\n" + safe_html(extra)
    full = t(user_id, "order_delivered", code=code, title=title, qty=qty, deliv=deliv_text)
    if len(full) <= 4000:
        if edit_msg_id:
            try:
                bot.edit_message_text(full, chat_id, edit_msg_id, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, full, reply_markup=reply_markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, full, reply_markup=reply_markup, parse_mode="HTML")
    else:
        note = "✙ Delivery sent below in parts:" if not is_bn(user_id) else "✙ ডেলিভারি নিচে ভাগ করে পাঠানো হলো:"
        head_deliv = (yop + "\n" if yop else "") + note + (("\n\n" + safe_html(extra)) if extra else "")
        head = t(user_id, "order_delivered", code=code, title=title, qty=qty, deliv=head_deliv)
        if edit_msg_id:
            try:
                bot.edit_message_text(head, chat_id, edit_msg_id, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                bot.send_message(chat_id, head, reply_markup=reply_markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, head, reply_markup=reply_markup, parse_mode="HTML")
        for p in text_pieces:
            for chunk in _split_long_text(p.get("content") or "", 4000):
                bot.send_message(chat_id, f"<code>{safe_html(chunk)}</code>", parse_mode="HTML")
    for p in file_pieces:
        if not _send_file_piece(chat_id, p, caption=title):
            bot.send_message(
                chat_id,
                f"✄ Could not send <code>{safe_html(p.get('file_name') or 'file')}</code> here (Telegram file limit) — contact support {SUPPORT} for the file.",
                parse_mode="HTML",
            )


@bot.callback_query_handler(func=lambda c: c.data.startswith("prod:") or c.data.startswith("qty:"))
def cb_product(call):
    if not require_verified_call(call):
        return
    parts = call.data.split(":")
    pid = int(parts[1])
    qty = max(1, min(999, int(parts[2]) if len(parts) >= 3 else 1))
    bot.answer_callback_query(call.id, f"⚝ Qty: {qty}x" if call.data.startswith("qty:") else "")
    render_product_page(call.message.chat.id, call.from_user.id, pid, qty, edit_msg_id=call.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("oos_alert:"))
def cb_oos_alert(call):
    bot.answer_callback_query(call.id, t(call.from_user.id, "oos_alert"), show_alert=True)


# ---- ADMIN PURCHASE REPORTS + STOCK-OUT ALERTS (2026-12-06) ----
# Every completed purchase and every stock-out is reported to the admin
# DM instantly. Muse-category deliveries also get the yopmail inbox link.
_STOCK_OUT_ALERTED = set()

def _is_muse_product(p) -> bool:
    """True when the product lives in the Muse category (folder name or
    full category path contains 'Muse'). Only these deliveries show the
    yopmail inbox link."""
    if not p:
        return False
    try:
        folder = (p["folder_name"] or "") if "folder_name" in p.keys() else ""
    except Exception:
        folder = ""
    path = ""
    try:
        path = product_path_str(p) or ""
    except Exception:
        path = ""
    return ("muse" in folder.lower()) or ("muse" in path.lower())

def _delivery_extras(pid):
    """(yopmail_line, extra_text) for a delivery message. The yopmail
    inbox link shows only for Muse-category products, ABOVE the
    delivered Gmail/account; extra_text is the admin-set custom text
    for this product (empty when not set)."""
    p = get_product(pid) if pid else None
    yop, extra = "", ""
    if p:
        if _is_muse_product(p):
            yop = f"✉ <b>Inbox:</b> {YOPMAIL_URL}"
        try:
            extra = (p["extra_text"] or "") if "extra_text" in p.keys() else ""
        except Exception:
            extra = ""
    return yop, (extra or "").strip()

def _remaining_stock(pid, p=None):
    p = p or get_product(pid)
    if not p:
        return 0
    if is_shared_product(p):
        return shared_remaining(pid, p)
    api_pid = p["api_product_id"] if "api_product_id" in p.keys() else None
    if api_pid:
        try:
            return int(p["stock_int"] or 0)
        except Exception:
            return 0
    return count_unsold_stock(pid)

def _admin_order_report(order_code, order_row_id, product_title, qty, total_price, buyer_id, buyer_name, buyer_username, remaining_stock, status_label, cost_per_unit=None, delivery_kind="Auto", header=None):
    """Screenshot-style purchase report (Gemini AI Shop format, confirmed
    by the owner 2026-12-06 from his screenshot: Order ID / Buyer /
    User ID / Product / Quantity / Total Paid / Cost / Real profit /
    Delivery Outcome). NO 'API balance after' line — this bot has no live
    API balance (Pandora key empty). Profit = paid - cost; cost '—' when
    the product has no cost set."""
    name = safe_html(buyer_name or "—")
    uname = f"@{safe_html(buyer_username)}" if buyer_username else "—"
    num = f" (#{order_row_id})" if order_row_id else ""
    head = header or f"⚡ <b>Wallet Balance Order — {safe_html(delivery_kind)} Delivery!</b>"
    lines = [
        head,
        "",
        f"✪ Order ID: <code>{safe_html(order_code)}{num}</code>",
        f"✮ Buyer: {name} ({uname})",
        f"✮ User ID: <code>{buyer_id}</code>",
        f"✿ Product: {safe_html(clean_product_title(product_title))}",
        f"✙ Quantity: {qty}x",
        f"🃜 Total Paid: <code>${float(total_price or 0):.2f}</code> USDT (Wallet)",
    ]
    if cost_per_unit is not None:
        total_cost = float(cost_per_unit) * int(qty or 1)
        profit = float(total_price or 0) - total_cost
        lines.append(f"⛃ Cost Charged: <code>${total_cost:.2f}</code>")
        lines.append(f"✮ Real profit: <code>{'+' if profit >= 0 else '-'}${abs(profit):.2f}</code>")
    else:
        lines.append("⛃ Cost Charged: —")
        lines.append("✮ Real profit: — (cost not set)")
    lines.append(f"✪ Delivery Outcome: <b>{safe_html(status_label)}</b>")
    lines.append(f"✙ Remaining stock: <code>{remaining_stock}</code>")
    return "\n".join(lines)


def notify_admin_purchase(order_code, product_title, qty, total_price, buyer_id, buyer_name, buyer_username, remaining_stock, status_label, order_row_id=None, cost_per_unit=None, delivery_kind="Auto"):
    """Instant purchase report to the admin DM (every AUTO + API + MANUAL delivery)."""
    try:
        bot.send_message(
            ADMIN_ID,
            _admin_order_report(order_code, order_row_id, product_title, qty, total_price, buyer_id, buyer_name, buyer_username, remaining_stock, status_label, cost_per_unit, delivery_kind),
            parse_mode="HTML",
        )
    except Exception as e:
        log.warning(f"admin purchase report failed: {e}")

def notify_stock_out(pid):
    """One-shot stock-out alert to the admin DM (fires once per sell-out;
    resets when stock is added again)."""
    try:
        if pid in _STOCK_OUT_ALERTED:
            return
        p = get_product(pid)
        if not p or _remaining_stock(pid, p) > 0:
            return
        _STOCK_OUT_ALERTED.add(pid)
        bot.send_message(
            ADMIN_ID,
            f"⚠ <b>STOCK OUT:</b> {safe_html(clean_product_title(p['title']))}\n"
            f"✙ Remaining stock: <code>0</code>\n"
            f"✿ Add stock from /admin → Products → Stock Manager.",
            parse_mode="HTML",
        )
    except Exception as e:
        log.warning(f"stock-out alert failed: {e}")

def clear_stock_out_alert(pid):
    _STOCK_OUT_ALERTED.discard(pid)


# ---------------- Referral ($0.60 on first purchase) ----------------
_REF_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def get_or_create_ref_code(user_id: int) -> str:
    """Alphanumeric referral code for a user (letters + digits mix).
    Stable per user — the same user always shares the same link."""
    try:
        with db() as con:
            row = con.execute("SELECT ref_code FROM users WHERE user_id=?", (user_id,)).fetchone()
            if row and row["ref_code"]:
                return row["ref_code"]
            for _ in range(10):
                code = "".join(random.choice(_REF_CODE_ALPHABET) for _ in range(8))
                try:
                    con.execute("UPDATE users SET ref_code=? WHERE user_id=?", (code, user_id))
                    con.commit()
                    return code
                except Exception:
                    continue
    except Exception as e:
        log.warning(f"get_or_create_ref_code failed: {e}")
    return f"U{user_id}"


def resolve_referral_code(code: str):
    """Map a referral code back to the referrer's user id. Numeric codes
    are legacy links (ref_<user_id>); anything else is a ref_code lookup."""
    code = (code or "").strip()
    if not code:
        return None
    if code.isdigit():
        return int(code)
    try:
        with db() as con:
            row = con.execute("SELECT user_id FROM users WHERE ref_code=?", (code,)).fetchone()
            return int(row["user_id"]) if row else None
    except Exception:
        return None


def referral_link_for(user_id: int) -> str:
    """Invite link for a user: t.me/<bot>?start=ref_<alphanumeric code>.
    Falls back to ZENBIO_PRO_AI before /start resolves it."""
    uname = BOT_USERNAME or "ZENBIO_PRO_AI"
    return f"https://t.me/{uname}?start=ref_{get_or_create_ref_code(user_id)}"


def record_referral_join(referrer_id: int, referred_id: int):
    """Record a join via a referral link (once per referred user).
    Returns True when a new referral row was created."""
    if not referrer_id or not referred_id or referrer_id == referred_id:
        return False
    try:
        with db() as con:
            row = con.execute("SELECT 1 FROM users WHERE user_id=?", (referrer_id,)).fetchone()
            if not row:
                return False  # referrer must be a real bot user
            cur = con.execute(
                "INSERT OR IGNORE INTO referrals(referrer_id, referred_id, code, status) VALUES(?,?,?, 'joined')",
                (referrer_id, referred_id, get_or_create_ref_code(referrer_id)),
            )
            con.commit()
            if cur.rowcount:
                supabase_sync_row_by_pk("referrals", "referred_id", referred_id)
                return True
    except Exception as e:
        log.warning(f"record_referral_join failed: {e}")
    return False


def referral_stats(user_id: int):
    """(joined, bought, earned_usd) for one referrer."""
    try:
        with db() as con:
            joined = con.execute("SELECT COUNT(*) c FROM referrals WHERE referrer_id=?", (user_id,)).fetchone()["c"]
            bought = con.execute("SELECT COUNT(*) c FROM referrals WHERE referrer_id=? AND status='purchased'", (user_id,)).fetchone()["c"]
            earned = con.execute("SELECT COALESCE(SUM(reward_amount),0) e FROM referrals WHERE referrer_id=? AND reward_paid=1", (user_id,)).fetchone()["e"]
        return int(joined or 0), int(bought or 0), float(earned or 0)
    except Exception:
        return 0, 0, 0.0


def mark_referral_purchased(buyer_id: int, order_code: str):
    """Mark a referred user's first completed purchase (stats only — the
    2026-12-07 referral scheme pays on join + deposits, not on purchase).
    Called at every delivery completion (AUTO / API / MANUAL-verify)."""
    try:
        with db() as con:
            ref = con.execute(
                "SELECT * FROM referrals WHERE referred_id=?", (buyer_id,)
            ).fetchone()
            if not ref or ref["status"] == "purchased":
                return
            done = con.execute(
                "SELECT COUNT(*) c FROM orders WHERE user_id=? AND status='approved_ready'", (buyer_id,)
            ).fetchone()["c"]
            if int(done or 0) < 1:
                return
            con.execute(
                "UPDATE referrals SET status='purchased', order_code=?, purchased_at=datetime('now') WHERE referred_id=?",
                (order_code, buyer_id),
            )
            con.commit()
        supabase_sync_row_by_pk("referrals", "referred_id", buyer_id)
    except Exception as e:
        log.warning(f"mark_referral_purchased failed: {e}")


def maybe_pay_referral_join(referred_id: int):
    """$0.005 to the referrer when a referred user joins the group and
    verifies (10 completed refers = $0.05). Paid once per referred user.
    Called when a user first becomes verified (Verify tap / language pick)."""
    try:
        with db() as con:
            ref = con.execute(
                "SELECT * FROM referrals WHERE referred_id=? AND join_reward_paid=0",
                (referred_id,)).fetchone()
            if not ref:
                return
            referrer_id = int(ref["referrer_id"])
            con.execute(
                "UPDATE referrals SET join_reward_paid=1, reward_paid=1, "
                "reward_amount=COALESCE(reward_amount,0)+? WHERE referred_id=?",
                (REFERRAL_JOIN_REWARD, referred_id))
            con.commit()
        new_bal = add_user_balance(referrer_id, REFERRAL_JOIN_REWARD)
        supabase_sync_row_by_pk("referrals", "referred_id", referred_id)
        try:
            bot.send_message(
                referrer_id,
                f"✿ <b>You earned ${REFERRAL_JOIN_REWARD:.3f} from a referral!</b>\n"
                f"✮ Referred user <code>{referred_id}</code> joined the group and verified.\n"
                f"🃜 Your balance is now <code>${new_bal:.2f}</code>.",
                parse_mode="HTML",
            )
        except Exception as e:
            log.warning(f"referral join DM failed: {e}")
    except Exception as e:
        log.warning(f"maybe_pay_referral_join failed: {e}")


def maybe_pay_referral_deposit(user_id: int, usdt_amount: float):
    """5% of every approved deposit by a referred user goes to the
    referrer, plus a $10 bonus once when that user's total deposits reach
    $100. BDT deposits count too — deposits are stored in USDT at the
    market rate. Called right after every deposit credit."""
    try:
        amt = float(usdt_amount or 0)
        if amt <= 0:
            return
        with db() as con:
            ref = con.execute(
                "SELECT * FROM referrals WHERE referred_id=?", (user_id,)).fetchone()
            if not ref:
                return
            referrer_id = int(ref["referrer_id"])
            new_total = float(ref["deposit_total"] or 0) + amt
            commission = round(amt * REFERRAL_DEPOSIT_RATE, 4)
            bonus = 0.0
            if new_total >= REFERRAL_MILESTONE_TOTAL and not int(ref["milestone_paid"] or 0):
                bonus = REFERRAL_MILESTONE_BONUS
            con.execute(
                "UPDATE referrals SET deposit_total=?, milestone_paid=?, "
                "reward_paid=1, reward_amount=COALESCE(reward_amount,0)+? WHERE referred_id=?",
                (new_total, 1 if bonus else int(ref["milestone_paid"] or 0),
                 commission + bonus, user_id))
            con.commit()
        total_credit = commission + bonus
        if total_credit <= 0:
            return
        new_bal = add_user_balance(referrer_id, total_credit)
        supabase_sync_row_by_pk("referrals", "referred_id", user_id)
        try:
            note = f" (includes ${REFERRAL_MILESTONE_BONUS:.2f} milestone bonus!)" if bonus else ""
            bot.send_message(
                referrer_id,
                f"✿ <b>You earned ${total_credit:.2f} from a referral!</b>\n"
                f"✮ Referred user <code>{user_id}</code> deposited <code>${amt:.2f}</code> USDT{note}\n"
                f"🃜 Your balance is now <code>${new_bal:.2f}</code>.",
                parse_mode="HTML")
        except Exception as e:
            log.warning(f"referral deposit DM failed: {e}")
    except Exception as e:
        log.warning(f"maybe_pay_referral_deposit failed: {e}")


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("buy_bal:"))
def cb_buy_bal(call):
    if not require_verified_call(call):
        return
    uid = call.from_user.id
    lang = get_user_lang(uid)
    parts = call.data.split(":")
    pid = int(parts[1])
    qty = int(parts[2]) if len(parts) > 2 else 1
    p = get_product(pid)
    if not p:
        bot.answer_callback_query(call.id, "✄ Product not found.")
        return
    dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
    price_val = float(p["price"]) if p["price"] is not None else 0.0
    total_price = price_val * qty
    api_pid = p["api_product_id"] if "api_product_id" in p.keys() else None

    # --- Stock check: manual products need no stock; auto local products
    #     need that many unsold pieces; API products keep the old stock_int check.
    if dtype == "manual":
        pass
    elif api_pid:
        stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
        if stk < qty:
            bot.answer_callback_query(call.id, t(uid, "oos_alert"))
            return render_product_page(call.message.chat.id, uid, pid, qty=qty, edit_msg_id=call.message.message_id)
    elif is_shared_product(p):
        if shared_remaining(pid, p) < qty:
            bot.answer_callback_query(call.id, t(uid, "oos_alert"))
            return render_product_page(call.message.chat.id, uid, pid, qty=qty, edit_msg_id=call.message.message_id)
    else:
        if count_unsold_stock(pid) < qty:
            bot.answer_callback_query(call.id, t(uid, "oos_alert"))
            return render_product_page(call.message.chat.id, uid, pid, qty=qty, edit_msg_id=call.message.message_id)

    bal = get_user_balance(uid)
    if bal < total_price:
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn(t(uid, "btn_add_bal"), callback_data="deposit_menu", style="success"),
            sbtn(t(uid, "btn_back"), callback_data=f"prod:{pid}:{qty}", style="success"),
        )
        return bot.edit_message_text(t(uid, "insuff_bal", bal=bal, total=total_price), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    bot.edit_message_text("𖣘 " + t(uid, "processing"), call.message.chat.id, call.message.message_id, parse_mode="HTML")
    try:
        new_bal = add_user_balance(uid, -total_price)
    except Exception as e:
        print("balance debit failed:", e)
        return bot.edit_message_text(t(uid, "error_buy"), call.message.chat.id, call.message.message_id, parse_mode="HTML")

    # Payment method: manual products go Pending for admin delivery.
    status = "manual_pending" if dtype == "manual" else "pending_approval"
    # Cost snapshot (per-unit cost at purchase time) + buyer username,
    # so the admin panel can compute profit without a live product lookup.
    cost_snapshot = None
    try:
        cost_snapshot = float(p["cost_price"]) if ("cost_price" in p.keys() and p["cost_price"] is not None) else None
    except Exception:
        cost_snapshot = None
    buyer_username = call.from_user.username or ""
    order_code = f"ORD-{uuid.uuid4().hex[:6].upper()}"
    with db() as con:
        cur = con.execute(
            """INSERT INTO orders(
                order_code, user_id, product_id, api_product_id, api_variant_id,
                product_title, quantity, price, api_unit_price, payment_method,
                screenshot_file, payment_note, status, cost_price, buyer_username
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                order_code, uid, pid, api_pid, None,
                p["title"], qty, total_price, None, "Wallet Balance",
                None, "Instant Wallet Purchase", status, cost_snapshot, buyer_username,
            ),
        )
        oid = cur.lastrowid
        con.commit()
    order_row = get_order(oid)

    # --- MANUAL product: order goes Pending; admin attaches delivery + Verify.
    if dtype == "manual":
        adm_kb = types.InlineKeyboardMarkup(row_width=1)
        adm_kb.add(
            sbtn("✪ Deliver / Verify", callback_data=f"adm_ord_man:{oid}", style="success"),
            sbtn("𓏴 Reject & Refund", style="danger", callback_data=f"adm_ord_no:{oid}"),
            sbtn("✮𓏲ּ𝄢 Message User", callback_data=f"adm_msg_u:{uid}", style="success"),
        )
        try:
            bot.send_message(
                ADMIN_ID,
                _admin_order_report(order_code, oid, p["title"], qty, total_price, uid, call.from_user.first_name, call.from_user.username, "—", "pending", cost_snapshot, "Manual", header="⚡ <b>New Manual Order — Pending Delivery!</b>"),
                reply_markup=adm_kb, parse_mode="HTML",
            )
        except Exception:
            pass
        supabase_sync_row_by_pk("orders", "id", oid)
        log_stock_event(pid, "manual_pending", qty, order_code)
        return bot.edit_message_text(
            t(uid, "manual_wait", code=order_code),
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )

    # --- API product: existing API fulfilment flow.
    if api_pid:
        ok, deliv_text, api_oid = fulfill_order_via_api(order_row)
        if ok:
            try:
                if api_oid:
                    with db() as con:
                        con.execute("UPDATE orders SET api_order_id=?, status='approved_ready', delivery_data=?, updated_at=datetime('now') WHERE id=?", (api_oid, deliv_text, oid))
                        con.execute("UPDATE products SET stock_int = CASE WHEN stock_int > 0 THEN stock_int - ? ELSE 0 END WHERE id=?", (qty, pid))
                        con.commit()
                else:
                    with db() as con:
                        con.execute("UPDATE orders SET status='approved_ready', delivery_data=?, updated_at=datetime('now') WHERE id=?", (deliv_text, oid))
                        con.commit()
            except Exception:
                pass
            supabase_sync_row_by_pk("orders", "id", oid)
            log_stock_event(pid, "purchase", qty, order_code, _remaining_stock(pid))
            notify_stock_out(pid)
            notify_admin_purchase(order_code, p["title"], qty, total_price, uid, call.from_user.first_name, call.from_user.username, _remaining_stock(pid), "delivered", order_row_id=oid, cost_per_unit=cost_snapshot, delivery_kind="API")
            mark_referral_purchased(uid, order_code)
            yop, extra = _delivery_extras(pid)
            show_deliv = (yop + "\n" if yop else "") + deliv_text + (("\n\n" + safe_html(extra)) if extra else "")
            u_kb = types.InlineKeyboardMarkup(row_width=1)
            u_kb.add(
                sbtn(t(uid, "btn_orders"), callback_data="orders", style="success"),
                sbtn(t(uid, "btn_shop"), callback_data="shop_folders", style="success"),
            )
            return bot.edit_message_text(
                t(uid, "order_delivered", code=order_code, title=safe_html(clean_product_title(p["title"])), qty=qty, deliv=show_deliv),
                call.message.chat.id, call.message.message_id, reply_markup=u_kb, parse_mode="HTML",
            )
        # API failed -> full refund
        try:
            add_user_balance(uid, total_price)
        except Exception:
            pass
        with db() as con:
            con.execute("UPDATE orders SET status='rejected', delivery_data=NULL, updated_at=datetime('now') WHERE id=?", (oid,))
            con.commit()
        return bot.edit_message_text(t(uid, "error_buy"), call.message.chat.id, call.message.message_id, parse_mode="HTML")

    # --- AUTO local product: deliver unsold pieces instantly.
    #     SHARED products deliver the SAME stored file — the file row is
    #     never marked sold; shared_left drops by qty instead. A failed
    #     decrement (sold out after the check) refunds in full, like a
    #     failed pop, and the buyer is never charged.
    if is_shared_product(p):
        if not shared_decrement(pid, qty):
            try:
                add_user_balance(uid, total_price)
            except Exception:
                pass
            with db() as con:
                con.execute("UPDATE orders SET status='rejected', delivery_data=NULL, updated_at=datetime('now') WHERE id=?", (oid,))
                con.commit()
            return bot.edit_message_text(t(uid, "error_buy"), call.message.chat.id, call.message.message_id, parse_mode="HTML")
        _piece = get_shared_piece(pid)
        if not _piece:
            # Shared file row missing (should not happen): give the
            # decrement back and refund in full.
            shared_add_back(pid, qty)
            try:
                add_user_balance(uid, total_price)
            except Exception:
                pass
            with db() as con:
                con.execute("UPDATE orders SET status='rejected', delivery_data=NULL, updated_at=datetime('now') WHERE id=?", (oid,))
                con.commit()
            return bot.edit_message_text(t(uid, "error_buy"), call.message.chat.id, call.message.message_id, parse_mode="HTML")
        pieces = [_piece] * qty
        remaining = shared_remaining(pid)
        kind = "Shared"
    else:
        pieces = pop_stock_pieces(pid, qty)
        if pieces is None:
            # Stock ran out after the check: full refund.
            try:
                add_user_balance(uid, total_price)
            except Exception:
                pass
            with db() as con:
                con.execute("UPDATE orders SET status='rejected', delivery_data=NULL, updated_at=datetime('now') WHERE id=?", (oid,))
                con.commit()
            return bot.edit_message_text(t(uid, "error_buy"), call.message.chat.id, call.message.message_id, parse_mode="HTML")
        remaining = count_unsold_stock(pid)
        kind = "Auto"

    deliv_text = "\n".join(f"<code>{safe_html(_piece_label(piece))}</code>" for piece in pieces)
    with db() as con:
        con.execute("UPDATE orders SET status='approved_ready', delivery_data=?, updated_at=datetime('now') WHERE id=?", (deliv_text, oid))
        con.commit()
    supabase_sync_row_by_pk("orders", "id", oid)
    log_stock_event(pid, "purchase", qty, order_code, remaining)
    notify_admin_purchase(order_code, p["title"], qty, total_price, uid, call.from_user.first_name, call.from_user.username, remaining, "delivered", order_row_id=oid, cost_per_unit=cost_snapshot, delivery_kind=kind)
    mark_referral_purchased(uid, order_code)
    u_kb = types.InlineKeyboardMarkup(row_width=1)
    u_kb.add(
        sbtn(t(uid, "btn_orders"), callback_data="orders", style="success"),
        sbtn(t(uid, "btn_shop"), callback_data="shop_folders", style="success"),
    )
    # Long pieces (>4096 chars) are split into consecutive messages.
    return _send_delivery_message(
        call.message.chat.id, uid, order_code,
        safe_html(clean_product_title(p["title"])), qty, pieces,
        edit_msg_id=call.message.message_id, reply_markup=u_kb, pid=pid,
    )


def show_user_orders_view(chat_id, user_id, edit_msg_id=None):
    user_orders = get_user_orders(user_id, limit=15)
    if not user_orders:
        kb = types.InlineKeyboardMarkup()
        kb.add(
            sbtn(t(user_id, "btn_shop"), style="success", callback_data="shop_folders"),
            sbtn(t(user_id, "btn_back_main"), plain=True, callback_data="main", style="success"),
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
        kb.add(sbtn(
            f"{o['order_code']} | {clean_product_title(o['product_title'])[:16]} x{o['quantity'] or 1} ({o['status']})",
            callback_data=f"my_ord:{o['id']}"
        , style="success"))
    kb.add(sbtn(t(user_id, "btn_back_main"), plain=True, callback_data="main", style="success"))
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
        sbtn(t(uid, "ask_admin"), callback_data=f"msg_ord:{o['id']}", style="success"),
        sbtn(t(uid, "btn_orders"), callback_data="orders", style="success"),
    )
    yop, extra = _delivery_extras(o["product_id"])
    if o["delivery_data"]:
        deliv_section = "\n\n✮ <b>Credentials:</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        if yop:
            deliv_section += yop + "\n"
        deliv_section += o["delivery_data"]
        if extra:
            deliv_section += "\n\n" + safe_html(extra)
    else:
        deliv_section = "" ""
    text = (
        f"⚝ <b>Order — {o['order_code']}</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"✿ <b>Product:</b> {safe_html(clean_product_title(o['product_title']))} (x{o['quantity'] or 1})\n"
        f"🃜 <b>Paid:</b> <code>${float(o['price'] or 0):.2f} USDT</code>\n"
        f"✪ <b>Status:</b> <b>{safe_html(o['status'].upper())}</b>\n"
        f"ⓘ <b>Date:</b> <code>{o['created_at']}</code>"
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
    kb.add(sbtn(t(user_id, "live_chat_end_btn"), style="danger", callback_data="end_live_chat"))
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
            ctx = f"Order Support: {o['order_code']} ({clean_product_title(o['product_title'])})"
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
    adm_kb.add(sbtn(f"✮𓏲ּ𝄢 Reply to {message.from_user.first_name or 'User'}", style="success", callback_data=f"adm_msg_u:{message.from_user.id}"))
    uname = f"@{safe_html(message.from_user.username)}" if message.from_user.username else "—"
    header = (
        f"✉ <b>New Message from User!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"✮ Name: {safe_html(message.from_user.first_name)} ({uname})\n"
        f"✮ User ID: <code>{message.from_user.id}</code>\n"
        f"✿ Context: {safe_html(ctx)}\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )
    try:
        bot.send_message(ADMIN_ID, header, reply_markup=adm_kb)
        bot.copy_message(ADMIN_ID, message.chat.id, message.message_id)
        bot.reply_to(message, t(message.from_user.id, "live_chat_sent"))
    except Exception as e:
        bot.reply_to(message, f"𓏴 Failed: {e}")

    bot.register_next_step_handler_by_chat_id(message.chat.id, live_chat_user_step)

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_msg_u:"))
def cb_admin_msg_user(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
    target_uid = int(call.data.split(":")[1])
    bot.answer_callback_query(call.id)
    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:back_edit"))
    bot.send_message(call.message.chat.id, f"✮𓏲ּ𝄢 Reply to <code>{target_uid}</code>:", reply_markup=kb)
    bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_to_user_step, target_uid)

def admin_to_user_step(message, target_uid):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        if message.text.strip() == "/cancel":
            return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
        return handle_bottom_reply_buttons(message)

    with db() as con:
        cur = con.execute("INSERT INTO live_chat_messages(user_id, sender, message_text) VALUES(?,?,?)", (target_uid, "admin", (message.text or message.caption or "[Media]")[:500]))
        mid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("live_chat_messages", "id", mid)

    user_reply_kb = types.InlineKeyboardMarkup()
    user_reply_kb.add(sbtn(t(target_uid, "btn_chat"), callback_data="live_chat", style="success"))
    try:
        bot.send_message(target_uid, "✮𓏲ּ𝄢 <b>Admin Reply:</b>\n━━━━━━━━━━━━━━━━━━━━")
        bot.copy_message(target_uid, message.chat.id, message.message_id, reply_markup=user_reply_kb)
        bot.reply_to(message, f"✪ Delivered to <code>{target_uid}</code>!", reply_markup=admin_kb())
    except Exception as e:
        bot.reply_to(message, f"𓏴 Failed: {e}", reply_markup=admin_kb())

@bot.callback_query_handler(func=lambda c: c.data == "about")
def cb_about(call):
    if not require_verified_call(call):
        return
    bot.answer_callback_query(call.id)
    uid = call.from_user.id
    kb = types.InlineKeyboardMarkup()
    kb.add(sbtn(t(uid, "btn_back_main"), plain=True, callback_data="main", style="success"))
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
            kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:back_edit"))
            bot.send_message(call.message.chat.id, f"✄ Enter USDT for #DEP{dep_id} (User {dep['user_id']}):", reply_markup=kb)
            return bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_edit_deposit_step, dep_id)

        if act == "adm_dep_ok":
            con.execute("UPDATE deposit_requests SET status='approved' WHERE id=?", (dep_id,))
            con.commit()
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            new_bal = add_user_balance(dep["user_id"], dep["amount"])
            maybe_pay_referral_deposit(dep["user_id"], float(dep["amount"]))
            bot.answer_callback_query(call.id, "✪ Approved!")
            try:
                bot.send_message(
                    dep["user_id"],
                    t(dep["user_id"], "deposit_approved", dep_id=dep_id, amt=float(dep["amount"]), bal=new_bal),
                    reply_markup=main_menu_kb(dep["user_id"]),
                    parse_mode="HTML",
                )
            except Exception:
                pass
            bot.send_message(call.message.chat.id, f"✪ #DEP{dep_id} approved. New balance: ${new_bal:.2f}")
        else:
            con.execute("UPDATE deposit_requests SET status='rejected' WHERE id=?", (dep_id,))
            con.commit()
            supabase_sync_row_by_pk("deposit_requests", "id", dep_id)
            bot.answer_callback_query(call.id, "𓏴 Rejected!")
            try:
                bot.send_message(dep["user_id"], t(dep["user_id"], "deposit_rejected", dep_id=dep_id), reply_markup=main_menu_kb(dep["user_id"]), parse_mode="HTML")
            except Exception:
                pass
            bot.send_message(call.message.chat.id, f"𓏴 #DEP{dep_id} rejected.")

def admin_edit_deposit_step(message, dep_id):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        custom_usdt = float(message.text.strip())
        if custom_usdt <= 0:
            raise ValueError()
    except Exception:
        return bot.reply_to(message, "𓏴 Invalid number.", reply_markup=admin_kb())

    with db() as con:
        dep = con.execute("SELECT * FROM deposit_requests WHERE id=?", (dep_id,)).fetchone()
        if not dep or dep["status"] != "pending":
            return bot.reply_to(message, "✪ Already processed.", reply_markup=admin_kb())
        con.execute("UPDATE deposit_requests SET amount=?, status='approved' WHERE id=?", (custom_usdt, dep_id))
        con.commit()
    supabase_sync_row_by_pk("deposit_requests", "id", dep_id)

    new_bal = add_user_balance(dep["user_id"], custom_usdt)
    maybe_pay_referral_deposit(dep["user_id"], custom_usdt)
    try:
        bot.send_message(
            dep["user_id"],
            t(dep["user_id"], "deposit_approved", dep_id=dep_id, amt=custom_usdt, bal=new_bal),
            reply_markup=main_menu_kb(dep["user_id"]),
            parse_mode="HTML",
        )
    except Exception:
        pass
    bot.reply_to(message, f"✪ #DEP{dep_id} approved (+${custom_usdt:.2f} USDT)!", reply_markup=admin_kb())

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_ord_man:") or c.data.startswith("adm_ord_no:"))
def cb_admin_order_decision(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    act, oid_s = call.data.split(":")
    oid = int(oid_s)
    o = get_order(oid)
    if not o:
        return bot.answer_callback_query(call.id, "Order not found!", show_alert=True)

    if act == "adm_ord_man":
        bot.answer_callback_query(call.id)
        bot.clear_step_handler_by_chat_id(call.message.chat.id)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(sbtn("✙𓏴 Pick from Stock", callback_data=f"adm_ord_pick:{oid}", style="success"))
        kb.add(sbtn("𓏴 Cancel", style="danger", callback_data=f"adm_ord_cancel:{oid}"))
        bot.send_message(call.message.chat.id, f"✪ Send delivery for <code>{o['order_code']}</code> (Gmail / password / link — or attach a file) — or pick a piece from stock:", reply_markup=kb, parse_mode="HTML")
        _tok = _flow_begin("manual_flow", {"oid": oid})
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, manual_deliver_draft_step, oid, _tok)
    else:
        with db() as con:
            con.execute("UPDATE orders SET status='rejected', updated_at=datetime('now') WHERE id=?", (oid,))
            con.commit()
        supabase_sync_row_by_pk("orders", "id", oid)
        if o["payment_method"] == "Wallet Balance":
            add_user_balance(o["user_id"], float(o["price"] or 0))
        bot.answer_callback_query(call.id, "𓏴 Rejected & Refunded")
        try:
            bot.send_message(o["user_id"], f"𓏴 Order <code>{o['order_code']}</code> rejected &amp; refunded.", reply_markup=main_menu_kb(o["user_id"]))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# ADMIN STOCK MANAGER + ADD-PRODUCT TYPE + MANUAL VERIFY FLOW (redesign).
# Registered BEFORE cb_admin so these `adm:` callbacks win over its catch-all.
# ---------------------------------------------------------------------------

def show_stock_mgr(chat_id, pid, msg_id=None):
    p = get_product(pid)
    if not p:
        bot.send_message(chat_id, "✄ Product not found.")
        return
    unsold = count_unsold_stock(pid)
    dtype = p["delivery_type"] or "auto"
    shared_line = ""
    if is_shared_product(p):
        _sp = get_shared_piece(pid)
        shared_line = (
            f"Shared file: <code>{safe_html((_sp or {}).get('file_name') or '—')}</code> | "
            f"Shared × <code>{int(p['shared_total'] or 0)}</code>, <code>{shared_remaining(pid, p)}</code> left\n"
        )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn("✙ Add One Piece", style="success", callback_data=f"adm:stock_add1:{pid}"),
        sbtn("✙ Bulk Add (one line = one piece)", callback_data=f"adm:stock_bulk:{pid}", style="success"),
        sbtn("✙ Shared File — one file, many buyers", callback_data=f"adm:stock_shared:{pid}", style="success"),
        sbtn("✿ View Pieces", callback_data=f"adm:stock_list:{pid}", style="success"),
        sbtn("⚝ Set Stock Count (API products)", callback_data=f"adm:estock:{pid}", style="success"),
        sbtn("Back to Product", callback_data=f"adm:edit:{pid}", style="success"),
    )
    txt = (
        f"✙𓏴 <b>Stock Manager — {safe_html(clean_product_title(p['title']))}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Type: <code>{dtype.upper()}</code> | Unsold pieces: <code>{unsold}</code> | stock_int: <code>{p['stock_int']}</code>\n"
        f"{shared_line}\n"
        "One piece = one text block (link + Gmail + password together is ONE piece).\n"
        "Send several messages / .txt files for one piece — they join into one.\n"
        "Any file (APK, ZIP, PDF, photo, video) is one file piece.\n"
        "Each piece sells ONCE and is never resold."
    )
    if msg_id:
        bot.edit_message_text(txt, chat_id, msg_id, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, txt, reply_markup=kb, parse_mode="HTML")


def stock_add1_step(message, pid, token=None):
    """One-by-one stock: the admin sends text message(s), .txt
    document(s) and/or ANY file (APK, ZIP, PDF, photo, video). Text
    chunks are APPENDED to a draft piece; each file becomes its own
    queued piece. Done (/done or the Done button) saves the whole draft
    as ONE text piece (if any) plus one piece per file. Cancel discards
    it. This is what makes a long text + a long link sent as two messages
    become one buyable piece instead of two half pieces."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("stock_flow", token):
        return
    if message.text and message.text.strip() == "/done":
        _flow_end()
        draft = _draft_text(pid)
        files = _FILE_DRAFTS.pop(pid, [])
        _draft_clear(pid)
        if not draft and not files:
            _STOCK_ANNOUNCE_PENDING.pop(pid, None)
            return show_stock_mgr(message.chat.id, pid)
        pieces = ([draft] if draft else []) + files
        n = add_stock_pieces(pid, pieces)
        if n > 0:
            announce_stock_update(pid, added=n)
        bot.reply_to(message, f"✙ {n} piece(s) saved. Unsold now: <code>{count_unsold_stock(pid)}</code>.")
        return show_stock_mgr(message.chat.id, pid)
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        _draft_clear(pid)
        _STOCK_ANNOUNCE_PENDING.pop(pid, None)
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    added_file = None
    if message.document or message.photo or message.video:
        piece, _err = _file_piece_from_message(message)
        if piece == "txt":
            text, err = _download_txt_document(message)
            if err:
                bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
                return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_add1_step, pid, token)
            if message.caption:
                _draft_append(pid, message.caption)
            _draft_append(pid, text)
        elif piece is None:
            bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_add1_step, pid, token)
        else:
            _file_draft_append(pid, piece)
            added_file = piece
    else:
        txt = (message.text or "").strip()
        if not txt:
            bot.reply_to(message, "✄ Empty — send the stock text, a .txt file or any file, or /done to finish.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_add1_step, pid, token)
        _draft_append(pid, txt)
    n_chars = len(_draft_text(pid))
    n_files = _file_draft_count(pid)
    extra = f" + <code>{n_files}</code> file(s)" if n_files else ""
    note = _file_size_note(added_file) if added_file else ""
    bot.reply_to(message, f"✙ Draft piece: <code>{n_chars}</code> chars{extra} so far. Send more text / a .txt file / any file, or /done to save.{note}", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, stock_add1_step, pid, token)
def stock_bulk_step(message, pid, token=None):
    """Bulk stock: each non-empty line = one piece, and each file
    (any type: APK, ZIP, PDF, photo, video) = one piece. Accepts text
    pastes AND .txt files; several messages/files accumulate until Done."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("stock_flow", token):
        return
    if message.text and message.text.strip() == "/done":
        _flow_end()
        pieces = _STOCK_BULK_PENDING.pop(pid, [])
        n = add_stock_pieces(pid, pieces)
        if n > 0:
            announce_stock_update(pid, added=n)
        bot.reply_to(message, f"✙ {n} pieces added. Unsold now: <code>{count_unsold_stock(pid)}</code>.")
        return show_stock_mgr(message.chat.id, pid)
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        _STOCK_BULK_PENDING.pop(pid, None)
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    pieces = []
    if message.document or message.photo or message.video:
        piece, _err = _file_piece_from_message(message)
        if piece == "txt":
            text, err = _download_txt_document(message)
            if err:
                bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
                return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_bulk_step, pid, token)
            if message.caption:
                pieces += [ln.strip() for ln in message.caption.splitlines() if ln.strip()]
            pieces += [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        elif piece is None:
            bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_bulk_step, pid, token)
        else:
            pieces.append(piece)
    else:
        txt = (message.text or "").strip()
        if not txt:
            bot.reply_to(message, "✄ Nothing to add. Send the pieces (one per line), a .txt file or any file, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_bulk_step, pid, token)
        pieces = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    if not pieces:
        bot.reply_to(message, "✄ No pieces in that — send the pieces (one per line), or /done.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_bulk_step, pid, token)
    _STOCK_BULK_PENDING.setdefault(pid, []).extend(pieces)
    total = len(_STOCK_BULK_PENDING[pid])
    note = "".join(_file_size_note(p) for p in pieces if _piece_is_file(p))
    bot.reply_to(message, f"✙ {len(pieces)} pieces queued (<code>{total}</code> total). Send more, or /done to save.{note}", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, stock_bulk_step, pid, token)
def stock_shared_step(message, pid, token=None):
    """Shared-file stock: the admin sends ONE file of ANY type — .txt,
    .apk, .html, .zip, tools, photo, video. The file ITSELF is the
    product: a .txt is kept as the file here, its text is NOT unpacked
    into pieces. After the file, the bot asks how many buyers it sells
    to (1 / 10 / 100 / 1000 / custom). Cancel discards it."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("stock_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        _SHARED_PENDING.pop(pid, None)
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if not (message.document or message.photo or message.video):
        bot.reply_to(message, "✄ Send ONE file — .txt, .apk, .html, .zip, tools, anything — or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_shared_step, pid, token)
    piece, _err = _file_piece_from_message(message, as_file=True)
    if piece is None:
        bot.reply_to(message, "✄ Could not read that file — try again, or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, stock_shared_step, pid, token)
    _SHARED_PENDING[pid] = piece
    # The quantity choice comes back as a callback, not a message — the
    # flow token is done here so a late message cannot resume this step.
    _flow_end()
    kb = types.InlineKeyboardMarkup(row_width=4)
    kb.row(
        sbtn("1", callback_data=f"adm:shared_qty:{pid}:1", style="success"),
        sbtn("10", callback_data=f"adm:shared_qty:{pid}:10", style="success"),
        sbtn("100", callback_data=f"adm:shared_qty:{pid}:100", style="success"),
        sbtn("1000", callback_data=f"adm:shared_qty:{pid}:1000", style="success"),
    )
    kb.add(sbtn("✙ Custom number…", callback_data=f"adm:shared_qty_custom:{pid}", style="success"))
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
    note = _file_size_note(piece)
    bot.reply_to(
        message,
        f"✙ Shared file: <code>{safe_html(piece.get('file_name') or 'file')}</code>"
        + (f" ({_fmt_file_size(piece.get('file_size'))})" if piece.get("file_size") else "")
        + "\n\nHow many buyers should this file sell to? The SAME file goes to each buyer; at 0 it is sold out."
        + (note or ""),
        reply_markup=kb, parse_mode="HTML",
    )


def shared_qty_custom_step(message, pid, token=None):
    """Custom buyer count for a pending shared file (Stock Manager flow)."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("stock_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        _SHARED_PENDING.pop(pid, None)
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    try:
        n = int((message.text or "").strip())
        if n < 1:
            raise ValueError
    except Exception:
        bot.reply_to(message, "✄ Send a whole number (1 or more), or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, shared_qty_custom_step, pid, token)
    _flow_end()
    piece = _SHARED_PENDING.pop(pid, None)
    if not piece:
        return bot.reply_to(message, "✄ Shared file session expired — start again from Stock Manager.")
    if not set_shared_file(pid, piece, n):
        return bot.reply_to(message, "✄ Could not set the shared file — this product has per-piece stock. Sell or delete it first.")
    announce_stock_update(pid, added=n)
    bot.reply_to(message, f"✙ Shared file set: <code>{safe_html(piece.get('file_name') or 'file')}</code> — sells to <code>{n}</code> buyers.")
    return show_stock_mgr(message.chat.id, pid)


def manual_deliver_draft_step(message, oid, token=None):
    """Manual delivery: admin types the delivery OR attaches a file
    (document / photo / video); it is held as a draft for Verify. A
    .txt document contributes its text, exactly like typed text. A file
    draft re-sends the stored file_id to the buyer on Verify."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("manual_flow", token):
        return
    o = get_order(oid)
    if not o:
        return bot.reply_to(message, "✄ Order not found.")
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled — order stays Pending.", reply_markup=admin_kb())
    content = None
    piece = None
    if message.document or message.photo or message.video:
        piece, _err = _file_piece_from_message(message)
        if piece == "txt":
            text, err = _download_txt_document(message)
            if err:
                _ord_cancel_kb = types.InlineKeyboardMarkup()
                _ord_cancel_kb.add(sbtn("𓏴 Cancel", style="danger", callback_data=f"adm_ord_cancel:{oid}"))
                bot.reply_to(message, "✄ Could not read that file — try again.", reply_markup=_ord_cancel_kb)
                return bot.register_next_step_handler_by_chat_id(message.chat.id, manual_deliver_draft_step, oid, token)
            content = (text or "").strip()
            if message.caption:
                content = ((message.caption.strip() + "\n" + content) if content else message.caption.strip())
            piece = None
        elif piece is None:
            _ord_cancel_kb = types.InlineKeyboardMarkup()
            _ord_cancel_kb.add(sbtn("𓏴 Cancel", style="danger", callback_data=f"adm_ord_cancel:{oid}"))
            bot.reply_to(message, "✄ Empty delivery — type the Gmail / password / link, attach a file, or Cancel below.", reply_markup=_ord_cancel_kb)
            return bot.register_next_step_handler_by_chat_id(message.chat.id, manual_deliver_draft_step, oid, token)
        else:
            content = _file_piece_label(piece)
    else:
        content = (message.text or "").strip()
    if not content:
        _ord_cancel_kb = types.InlineKeyboardMarkup()
        _ord_cancel_kb.add(sbtn("𓏴 Cancel", style="danger", callback_data=f"adm_ord_cancel:{oid}"))
        bot.reply_to(message, "✄ Empty delivery — type the Gmail / password / link, attach a file, or Cancel below.", reply_markup=_ord_cancel_kb)
        return bot.register_next_step_handler_by_chat_id(message.chat.id, manual_deliver_draft_step, oid, token)
    draft = {"oid": oid, "content": content, "stock_item_id": None}
    if piece is not None:
        draft["piece"] = piece
    set_user_session(ADMIN_ID, "manual_draft", draft)
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn("✪ Verify & Send to Buyer", style="success", callback_data=f"adm_ord_verify:{oid}"),
        sbtn("𓏴 Cancel (keep Pending)", style="danger", callback_data=f"adm_ord_cancel:{oid}"),
    )
    bot.reply_to(
        message,
        f"✪ <b>Delivery draft for <code>{o['order_code']}</code>:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n<code>{safe_html(content[:1000])}</code>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        "Tap <b>Verify &amp; Send</b> to deliver it to the buyer, or Cancel to keep the order Pending.",
        reply_markup=kb, parse_mode="HTML",
    )
def cb_manual_verify_flow(call):
    """adm_ord_pick / adm_ord_pickitem / adm_ord_verify / adm_ord_cancel."""
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    parts = call.data.split(":")
    act = parts[0]
    oid = int(parts[1]) if len(parts) > 1 else None
    o = get_order(oid) if oid else None
    if not o:
        bot.answer_callback_query(call.id, "Order not found.")
        return
    pid = o["product_id"]

    if act == "adm_ord_pick":
        with db() as con:
            rows = con.execute(
                "SELECT id, kind, content, file_id, file_name, file_size, mime_type FROM stock_items WHERE product_id=? AND sold=0 ORDER BY id ASC LIMIT 20",
                (pid,),
            ).fetchall()
        if not rows:
            bot.answer_callback_query(call.id, "No unsold stock pieces for this product.")
            return
        kb = types.InlineKeyboardMarkup(row_width=1)
        for r in rows:
            preview = _stock_preview(r)
            kb.add(sbtn(f"Piece #{r['id']} — {preview}", callback_data=f"adm_ord_pickitem:{oid}:{r['id']}", style="success"))
        kb.add(sbtn("Back", callback_data=f"adm_ord_man:{oid}", style="success"))
        bot.edit_message_text(
            f"✙𓏴 <b>Pick a stock piece for <code>{o['order_code']}</code>:</b>",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML",
        )
        return

    if act == "adm_ord_pickitem":
        sid = int(parts[2])
        with db() as con:
            r = con.execute("SELECT id, kind, content, file_id, file_name, file_size, mime_type FROM stock_items WHERE id=? AND product_id=? AND sold=0", (sid, pid)).fetchone()
        if not r:
            bot.answer_callback_query(call.id, "That piece is gone.")
            return
        content = r["content"]
        draft = {"oid": oid, "content": content, "stock_item_id": sid}
        if (r["kind"] or "text") in ("file", "photo", "video"):
            draft["piece"] = {"kind": r["kind"], "file_id": r["file_id"], "file_name": r["file_name"], "file_size": r["file_size"], "mime_type": r["mime_type"]}
        set_user_session(ADMIN_ID, "manual_draft", draft)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn("✪ Verify & Send to Buyer", style="success", callback_data=f"adm_ord_verify:{oid}"),
            sbtn("𓏴 Cancel (keep Pending)", style="danger", callback_data=f"adm_ord_cancel:{oid}"),
        )
        bot.edit_message_text(
            f"✪ <b>Delivery draft for <code>{o['order_code']}</code> (stock piece #{sid}):</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n<code>{safe_html(content[:1000])}</code>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "Tap <b>Verify &amp; Send</b> to deliver it to the buyer, or Cancel to keep the order Pending.",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML",
        )
        return

    if act == "adm_ord_verify":
        _stype, draft = get_user_session(ADMIN_ID)
        draft = draft if (_stype == "manual_draft" and isinstance(draft, dict)) else {}
        if draft.get("oid") != oid:
            bot.answer_callback_query(call.id, "Draft expired — open the order again.")
            return
        content = draft.get("content", "")
        piece = draft.get("piece")
        sid = draft.get("stock_item_id")
        with db() as con:
            con.execute("UPDATE orders SET delivery_data=?, status='approved_ready', updated_at=datetime('now') WHERE id=?", (content, oid))
            if sid:
                con.execute("UPDATE stock_items SET sold=1, sold_order_id=? WHERE id=?", (oid, sid))
            con.commit()
        refresh_stock_count(pid)
        clear_user_session(ADMIN_ID)
        try:
            _send_delivery_message(
                o["user_id"], o["user_id"], o["order_code"],
                safe_html(clean_product_title(o["product_title"])),
                int(o["quantity"] or 1), [piece] if piece else [content],
                reply_markup=main_menu_kb(o["user_id"]), pid=pid,
            )
        except Exception:
            pass
        supabase_sync_row_by_pk("orders", "id", oid)
        log_stock_event(pid, "purchase", int(o["quantity"] or 1), o["order_code"], count_unsold_stock(pid))
        _bun = o["buyer_username"] if "buyer_username" in o.keys() else None
        _mcost = float(o["cost_price"]) if ("cost_price" in o.keys() and o["cost_price"] is not None) else None
        notify_admin_purchase(o["order_code"], o["product_title"], int(o["quantity"] or 1), float(o["price"] or 0), o["user_id"], None, _bun, count_unsold_stock(pid), "delivered", order_row_id=oid, cost_per_unit=_mcost, delivery_kind="Manual")
        mark_referral_purchased(o["user_id"], o["order_code"])
        bot.edit_message_text(
            f"✪ Order <code>{o['order_code']}</code> delivered to the buyer.",
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )
        return

    if act == "adm_ord_cancel":
        clear_user_session(ADMIN_ID)
        call.data = f"adm:ord_view:{oid}"
        return cb_admin(call)


@bot.callback_query_handler(func=lambda c: c.data and (
    c.data.startswith("adm:stock_") or c.data.startswith("adm:addtype:")
    or c.data.startswith("adm:addstock:") or c.data.startswith("adm:shared_")
))
def cb_stock_mgr(call):
    """Stock manager + add-product type picker (admin only)."""
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "ⓘ Admin only.")
        return
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    data = call.data
    if data.startswith("adm:addtype:"):
        _stype, sess = get_user_session(ADMIN_ID)
        sess = sess if (_stype == "addprod" and isinstance(sess, dict) and sess.get("flow_token")) else {}
        if not sess:
            bot.answer_callback_query(call.id, "Session expired — start again.")
            return
        dtype = data.split(":")[2]
        sess["dtype"] = dtype
        set_user_session(ADMIN_ID, "addprod", sess)
        bot.answer_callback_query(call.id)
        bot.edit_message_text(
            f"✪ Type: <b>{dtype.upper()}</b> selected.",
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )
        if dtype == "auto":
            kb = types.InlineKeyboardMarkup(row_width=1)
            kb.add(
                sbtn("✙ One Piece — long text + link (multi-message)", style="success", callback_data="adm:addstock:one"),
                sbtn("✙ Bulk Pieces — one line = one piece", style="success", callback_data="adm:addstock:bulk"),
                sbtn("✙ Shared — one file, many buyers", style="success", callback_data="adm:addstock:shared"),
                sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"),
            )
            bot.edit_message_text(
                "✙ <b>ধাপ ৬/৬ (AUTO):</b> স্টক কিভাবে দিবেন?\n\n"
                "<b>ONE PIECE</b> — একটা লম্বা পিস (টেক্সট + লিঙ্ক), কয়েকটা মেসেজে বা .txt ফাইলে পাঠাতে পারবেন — সব মিলে ONE PIECE হবে\n"
                "<b>BULK</b> — অনেক পিস একবারে, প্রতি লাইনে একটা পিস\n"
                "<b>SHARED</b> — একটা ফাইল (APK/.txt/.html/.zip), অনেক জনের কাছে সেল হবে — ফাইলটাই প্রোডাক্ট",
                call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML",
            )
            return
        else:
            # Manual: no stock upfront, folder already chosen — create it now.
            sess["pieces"] = []
            sess["stock"] = 0
            _create_addprod_product(call.message.chat.id, sess)
        return

    if data.startswith("adm:addstock:"):
        _stype, sess = get_user_session(ADMIN_ID)
        sess = sess if (_stype == "addprod" and isinstance(sess, dict) and sess.get("flow_token")) else {}
        if not sess:
            bot.answer_callback_query(call.id, "Session expired — start again.")
            return
        if data == "adm:addstock:done":
            bot.answer_callback_query(call.id)
            if not _flow_ok("addprod", sess.get("flow_token")):
                return
            return _addprod_stock_finish(call.message.chat.id, sess)
        if data.startswith("adm:addstock:shared_qty:"):
            bot.answer_callback_query(call.id)
            sess["shared_total"] = max(1, int(data.split(":")[3]))
            set_user_session(ADMIN_ID, "addprod", sess)
            if not _flow_ok("addprod", sess.get("flow_token")):
                return
            return _addprod_stock_finish(call.message.chat.id, sess)
        if data == "adm:addstock:shared_qty_custom":
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, "✙ How many buyers? Send a number (e.g. 250), or /cancel:", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(call.message.chat.id, addprod_step_shared_qty, sess)
        mode = data.split(":")[2]
        sess["stock_mode"] = mode
        sess["pieces"] = []
        sess["chunks"] = []
        set_user_session(ADMIN_ID, "addprod", sess)
        bot.answer_callback_query(call.id)
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn("✙ Done", style="success", callback_data="adm:addstock:done"))
        kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
        if mode == "one":
            prompt = ("✙ <b>ধাপ ৬/৬ (AUTO — ONE PIECE):</b> পিসটা পাঠান — টেক্সট, লিঙ্ক, Gmail, পাসওয়ার্ড একসাথে। "
                      "লম্বা হলে কয়েকটা মেসেজে, .txt ফাইলে বা যেকোনো ফাইলে (APK, ZIP, ছবি, ভিডিও) পাঠাতে পারবেন, সব মিলে ONE PIECE হবে। শেষ হলে Done চাপুন বা <code>/done</code> লিখুন:")
            handler = addprod_step_stock_one
        elif mode == "shared":
            # SHARED has no Done step — the file leads to a quantity
            # choice (1 / 10 / 100 / 1000 / custom) instead.
            kb = types.InlineKeyboardMarkup()
            kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
            prompt = ("✙ <b>ধাপ ৬/৬ (AUTO — SHARED):</b> ONE FILE পাঠান — .txt, .apk, .html, .zip, tools, যেকোনো ফাইল। FILE-টাই প্রোডাক্ট হবে (.txt-এর ভেতরের টেক্সট খোলা হবে না)। তারপর কতজনের কাছে সেল হবে সেটা জিজ্ঞেস করবো।")
            handler = addprod_step_stock_shared
        else:
            prompt = ("✙ <b>ধাপ ৬/৬ (AUTO — BULK):</b> স্টক পিসগুলো পাঠান — <b>প্রতি লাইনে একটা পিস</b>। .txt ফাইলও পাঠাতে পারবেন, কয়েকটা মেসেজ/ফাইল একসাথে হবে। "
                      "শেষ হলে Done চাপুন বা <code>/done</code> লিখুন (স্টক না থাকলে <code>skip</code> লিখুন)। যেকোনো ফাইল (APK, ZIP, ছবি, ভিডিও) পাঠালে একটা ফাইল = একটা পিস হবে:")
            handler = addprod_step_stock_bulk
        bot.send_message(call.message.chat.id, prompt, reply_markup=kb, parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, handler, sess)
        return

    pid = int(data.split(":")[2])
    if data.startswith("adm:stock_done:"):
        bot.answer_callback_query(call.id)
        _flow_end()
        pieces = _STOCK_BULK_PENDING.pop(pid, [])
        n = add_stock_pieces(pid, pieces)
        if n > 0:
            announce_stock_update(pid, added=n)
        bot.send_message(call.message.chat.id, f"✙ {n} pieces added. Unsold now: <code>{count_unsold_stock(pid)}</code>.")
        return show_stock_mgr(call.message.chat.id, pid, call.message.message_id)
    if data.startswith("adm:stock_mgr:"):
        bot.answer_callback_query(call.id)
        _flow_end()
        # Done for a one-by-one session: save the draft as ONE piece first.
        draft = _draft_text(pid)
        files = _FILE_DRAFTS.pop(pid, [])
        _draft_clear(pid)
        pieces = ([draft] if draft else []) + files
        if pieces:
            n = add_stock_pieces(pid, pieces)
            if n > 0:
                announce_stock_update(pid, added=n)
        _announce_pending_stock(pid)
        return show_stock_mgr(call.message.chat.id, pid, call.message.message_id)
    if data.startswith("adm:stock_add1:"):
        _p = get_product(pid)
        if _p and is_shared_product(_p):
            bot.answer_callback_query(call.id, "Shared product — per-piece stock does not apply here.")
            return
        bot.answer_callback_query(call.id)
        _draft_clear(pid)
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn("𓏴 Done", style="danger", callback_data=f"adm:stock_mgr:{pid}"))
        kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
        bot.send_message(call.message.chat.id, "✙ একটি স্টক পিস পাঠান (লিংক + Gmail + পাসওয়ার্ড একসাথে একটা পিস)। লম্বা পিস হলে কয়েকটা মেসেজে, .txt ফাইলে বা যেকোনো ফাইলে (APK, ZIP, ছবি, ভিডিও) পাঠাতে পারবেন — সব মিলে ONE PIECE হবে। শেষ হলে Done চাপুন বা <code>/done</code> লিখুন:", reply_markup=kb, parse_mode="HTML")
        _tok = _flow_begin("stock_flow", {"pid": pid})
        return bot.register_next_step_handler_by_chat_id(call.message.chat.id, stock_add1_step, pid, _tok)
    if data.startswith("adm:stock_bulk:"):
        _p = get_product(pid)
        if _p and is_shared_product(_p):
            bot.answer_callback_query(call.id, "Shared product — per-piece stock does not apply here.")
            return
        bot.answer_callback_query(call.id)
        _STOCK_BULK_PENDING[pid] = []
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn("✙ Done", style="success", callback_data=f"adm:stock_done:{pid}"))
        kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
        bot.send_message(call.message.chat.id, "✙ স্টক পিসগুলো পাঠান — <b>প্রতি লাইনে একটা পিস</b>। .txt ফাইলও পাঠাতে পারবেন, আর যেকোনো ফাইল (APK, ZIP, ছবি, ভিডিও) পাঠালে একটা ফাইল = একটা পিস হবে। কয়েকটা মেসেজ/ফাইল একসাথে হবে। শেষ হলে Done চাপুন বা <code>/done</code> লিখুন:", reply_markup=kb, parse_mode="HTML")
        _tok = _flow_begin("stock_flow", {"pid": pid})
        return bot.register_next_step_handler_by_chat_id(call.message.chat.id, stock_bulk_step, pid, _tok)
    if data.startswith("adm:stock_shared:"):
        _p = get_product(pid)
        if _p and is_shared_product(_p):
            bot.answer_callback_query(call.id, "Already a shared product.")
            return show_stock_mgr(call.message.chat.id, pid, call.message.message_id)
        if count_unsold_stock(pid) > 0:
            bot.answer_callback_query(call.id, "This product has per-piece stock — a product is either per-piece or shared.")
            return
        bot.answer_callback_query(call.id)
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
        bot.send_message(call.message.chat.id, "✙ ONE FILE পাঠান — .txt, .apk, .html, .zip, tools, ছবি, ভিডিও — যেকোনো ফাইল। FILE-টাই প্রোডাক্ট হবে (.txt-এর ভেতরের টেক্সট খোলা হবে না, ফাইলটাই যাবে)। তারপর কতজনের কাছে সেল হবে সেটা জিজ্ঞেস করবো:", reply_markup=kb, parse_mode="HTML")
        _tok = _flow_begin("stock_flow", {"pid": pid})
        return bot.register_next_step_handler_by_chat_id(call.message.chat.id, stock_shared_step, pid, _tok)
    if data.startswith("adm:shared_qty_custom:"):
        bot.answer_callback_query(call.id)
        if pid not in _SHARED_PENDING:
            return bot.send_message(call.message.chat.id, "✄ Shared file session expired — start again from Stock Manager.")
        bot.send_message(call.message.chat.id, "✙ How many buyers? Send a number (e.g. 250), or /cancel:", reply_markup=_cancel_kb())
        _tok = _flow_begin("stock_flow", {"pid": pid})
        return bot.register_next_step_handler_by_chat_id(call.message.chat.id, shared_qty_custom_step, pid, _tok)
    if data.startswith("adm:shared_qty:"):
        bot.answer_callback_query(call.id)
        n = max(1, int(data.split(":")[3]))
        piece = _SHARED_PENDING.pop(pid, None)
        if not piece:
            return bot.send_message(call.message.chat.id, "✄ Shared file session expired — start again from Stock Manager.")
        if not set_shared_file(pid, piece, n):
            return bot.send_message(call.message.chat.id, "✄ Could not set the shared file — this product has per-piece stock. Sell or delete it first.")
        announce_stock_update(pid, added=n)
        bot.send_message(call.message.chat.id, f"✙ Shared file set: <code>{safe_html(piece.get('file_name') or 'file')}</code> — sells to <code>{n}</code> buyers.")
        return show_stock_mgr(call.message.chat.id, pid, call.message.message_id)
    if data.startswith("adm:stock_list:"):
        with db() as con:
            rows = con.execute(
                "SELECT id, kind, content, file_id, file_name, file_size, mime_type, sold FROM stock_items WHERE product_id=? ORDER BY id DESC LIMIT 15",
                (pid,),
            ).fetchall()
        if not rows:
            bot.answer_callback_query(call.id, "No stock pieces yet.")
            return
        kb = types.InlineKeyboardMarkup(row_width=1)
        for r in rows:
            if r["sold"]:
                continue
            preview = _stock_preview(r)
            kb.add(sbtn(f"✄ Del #{r['id']} — {preview}", callback_data=f"adm:stock_del:{r['id']}:{pid}", style="danger"))
        kb.add(sbtn("Back to Stock Manager", callback_data=f"adm:stock_mgr:{pid}", style="success"))
        bot.edit_message_text(
            f"✿ <b>Unsold pieces</b> (latest 15, sold ones hidden):",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML",
        )
        return
    if data.startswith("adm:stock_del:"):
        sid = int(data.split(":")[2])
        with db() as con:
            con.execute("DELETE FROM stock_items WHERE id=? AND sold=0", (sid,))
            con.commit()
        refresh_stock_count(pid)
        bot.answer_callback_query(call.id, "Piece deleted.")
        return show_stock_mgr(call.message.chat.id, pid, call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data and (
    c.data.startswith("adm_ord_pick") or c.data.startswith("adm_ord_verify") or c.data.startswith("adm_ord_cancel")
))
def cb_manual_verify(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "ⓘ Admin only.")
        return
    bot.answer_callback_query(call.id)
    return cb_manual_verify_flow(call)

# ============================================================
#  COMPLETE ADMIN PANEL (ALL BOT FEATURES MANAGED HERE)
# ============================================================
def admin_kb():
    pend_ords = len(get_pending_orders())
    pend_deps = len(get_pending_deposits())
    g_mk = get_global_markup()
    oos_m = get_setting("out_of_stock_mode", "red")
    oos_lbl = "Red Button" if oos_m == "red" else "Hide Out-of-Stock"
    sb_lbl = "ⓘ Supabase Connected" if supabase_is_configured() else "ⓘ Supabase Not Set"

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        sbtn("✪ Dashboard", callback_data="adm:dash", style="success"),
        sbtn(f"⚝ Pending ({pend_ords} Ord / {pend_deps} Dep)", callback_data="adm:pend_queue", style="success"),
        sbtn("✙ Add New Product", style="success", callback_data="adm:addprod"),
        sbtn("✿ Products & Descriptions", callback_data="adm:products", style="success"),
        sbtn(f"🃜 Global Markup (+${g_mk:.2f})", callback_data="adm:markup_menu", style="success"),
        make_stock_button(f"Out-of-Stock: {oos_lbl}", oos_m != "red", callback_data="adm:toggle_oos"),
        sbtn("✮ API Sync Now (30s Auto)", callback_data="adm:api_menu", style="success"),
        sbtn("✿ Manage Categories", callback_data="adm:folders_mgr", style="success"),
        sbtn("🃜 Deposit, Crypto & Rate", callback_data="adm:dep_settings", style="success"),
        sbtn("🃜 User Balances & List", callback_data="adm:users:0", style="success"),
        sbtn("✮𓏲ּ𝄢 Live Chats / Msg User", callback_data="adm:live_chats", style="success"),
        sbtn(sb_lbl, callback_data="adm:supabase_menu", style="success"),
        sbtn("✮ Broadcast (All)", callback_data="adm:broadcast_all", style="success"),
        sbtn("✮ Broadcast Product", callback_data="adm:bcast_prod_menu", style="success"),
        sbtn(f"✮ Announcement: {'Linked' if get_announce_group_id() else 'Not Linked'}", plain=True, callback_data="adm:announce_menu", style="success"),
        sbtn("𓏴 Close", style="danger", callback_data="adm:close"),
    )
    return kb

def show_admin_panel(chat_id):
    rate, src = get_live_usdt_bdt_rate()
    text = (
        "✪ <b>𝐀𝐃𝐌𝐈𝐍 𝐂𝐎𝐍𝐓𝐑𝐎𝐋 𝐏𝐀𝐍𝐄𝐋</b>\n"
        f"✮ <b>Users:</b> <code>{user_count():,}</code> | ✿ <b>Products:</b> <code>{product_count()}</code>\n"
        f"🃜 <b>Global Markup:</b> <code>+${get_global_markup():.2f}</code> | 🃜 <b>Rate:</b> <code>৳{rate:.2f}</code>\n"
        f"ⓘ <b>Supabase:</b> <code>{'Connected' if supabase_is_configured() else 'Not Set'}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "বটের সকল ফিচার (প্রোডাক্ট অ্যাড ও বিবরণ, প্রাইস মার্কআপ, লাইভ রেট, ডিপোজিট, লাইভ চ্যাট, Supabase) এখান থেকে কন্ট্রোল করুন"
    )
    bot.send_message(chat_id, text, reply_markup=admin_kb(), parse_mode="HTML")

def _show_announce_menu(chat_id, msg_id=None, note=None):
    """Admin → Announcement Group: linked chat id + Clear/Relink option."""
    gid = get_announce_group_id()
    kb = types.InlineKeyboardMarkup(row_width=1)
    if gid:
        kb.add(sbtn("𓏴 Clear / Relink", style="danger", callback_data="adm:announce_clear"))
    kb.add(sbtn("Back to Admin", callback_data="adm:back_edit", style="success"))
    if gid:
        text = (
            "✮ <b>Announcement Group</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"✮ <b>Linked group chat id:</b> <code>{gid}</code>\n\n"
            "New products and stock refills are posted here automatically.\n"
            "To link a different group: tap Clear / Relink, then add the bot to the new group."
        )
    else:
        text = (
            "✮ <b>Announcement Group</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "ⓘ <b>Not linked yet.</b>\n\n"
            "Add the bot to a Telegram group and it links automatically (first group wins). "
            "New products and stock refills will then be posted there."
        )
    if note:
        text = f"{note}\n\n{text}"
    try:
        if msg_id:
            bot.edit_message_text(text, chat_id, msg_id, reply_markup=kb, parse_mode="HTML")
        else:
            raise Exception("no msg_id")
    except Exception:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")


def _dep_settings_text_kb():
    """Deposit / auto-verify settings page (shared by dep_settings +
    the Binance Pay auto-verify toggle)."""
    rate, src = get_live_usdt_bdt_rate(force_refresh=True)
    pay_on = binance_pay_auto_verify_enabled()
    text = (
        "🃜 <b>Deposit, Auto-Verify &amp; Daily Rate Settings</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"🃜 TRC20 Wallet: <code>{safe_html(get_setting('trc20_wallet', '') or 'Not Set')}</code>\n"
        f"🃚 Binance UID: <code>{safe_html(get_setting('binance_uid', '') or 'Not Set')}</code>\n"
        f"✪ Binance API: <code>{'Configured ✪' if get_setting('binance_api_key', '') else 'Not Set'}</code>\n"
        f"🃚 Binance Pay Auto-Verify: <code>{'ON ✪' if pay_on else 'OFF'}</code>\n"
        f"🃜 bKash: <code>{safe_html(get_setting('bkash_number', ''))}</code> | Nagad: <code>{safe_html(get_setting('nagad_number', ''))}</code>\n"
        f"🃜 Active Rate: <code>৳{rate:.2f}</code> ({safe_html(src)})"
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        sbtn("🃜 Set TRC20 Wallet", callback_data="adm:set_cfg:trc20_wallet", style="success"),
        sbtn("🃚 Set Binance UID", callback_data="adm:set_cfg:binance_uid", style="success"),
        sbtn("✪ Set Binance Key", callback_data="adm:set_cfg:binance_api_key", style="success"),
        sbtn("✪ Set Binance Secret", callback_data="adm:set_cfg:binance_api_secret", style="success"),
        sbtn(f"🃚 Binance Pay Auto-Verify: {'ON — Tap to turn OFF' if pay_on else 'OFF — Tap to turn ON'}", callback_data="adm:toggle_pay_verify", style="success"),
        sbtn("🃜 Set bKash Number", callback_data="adm:set_cfg:bkash_number", style="success"),
        sbtn("🃜 Set Nagad Number", callback_data="adm:set_cfg:nagad_number", style="success"),
        sbtn("🃜 BDT Rate (0=Daily Market)", callback_data="adm:set_cfg:manual_usdt_bdt_rate", style="success"),
        sbtn("✮ Refresh Market Rate", callback_data="adm:dep_settings", style="success"),
        sbtn(" Back to Admin", callback_data="adm:back_edit", style="success"),
    )
    return text, kb


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm:"))
def cb_admin(call):
    if call.from_user.id != ADMIN_ID:
        return bot.answer_callback_query(call.id, "𓏴 Unauthorized", show_alert=True)
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    action = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)

    if action == "cancel_flow":
        # Admin Cancel: discard the in-progress draft. Any pending text step
        # was already neutralised by the clear_step_handler above, and the
        # flow session is cleared so a late message cannot resume the flow.
        # A cancelled one-by-one stock session is not announced either.
        clear_user_session(ADMIN_ID)
        _STOCK_ANNOUNCE_PENDING.clear()
        _STOCK_DRAFTS.clear()
        _STOCK_BULK_PENDING.clear()
        _FILE_DRAFTS.clear()
        _SHARED_PENDING.clear()
        try:
            bot.edit_message_text("𓏴 Cancelled.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        except Exception:
            bot.send_message(call.message.chat.id, "𓏴 Cancelled.", reply_markup=admin_kb())

    elif action == "dash":
        st, bal_data = api_get_balance()
        api_bal = f"${bal_data.get('available_balance', 'N/A')}" if st == 200 and isinstance(bal_data, dict) else f"Err({st})"
        rate, src = get_live_usdt_bdt_rate(force_refresh=True)
        text = (
            "✪ <b>Live Bot Dashboard</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"✮ <b>Total Users:</b> <code>{user_count():,}</code> (Today: {today_user_count()})\n"
            f"✪ <b>Verified (Both Channels):</b> <code>{verified_count():,}</code>\n"
            f"✿ <b>Active Products:</b> <code>{product_count()}</code>\n"
            f"✮ <b>Pandora API Balance:</b> <code>{safe_html(api_bal)}</code>\n"
            f"🃜 <b>Global Markup:</b> <code>+${get_global_markup():.2f}</code>\n"
            f"🃜 <b>Daily USDT/BDT Rate:</b> <code>৳{rate:.2f}</code> ({safe_html(src)})\n"
            f"ⓘ <b>Supabase Cloud:</b> <code>{'Connected ✪' if supabase_is_configured() else 'Not Configured'}</code>"
        )
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn("✮ Refresh", callback_data="adm:dash", style="success"), sbtn(" Back", callback_data="adm:back_edit", style="success"))
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass

    elif action == "supabase_menu":
        url_b, _ = get_supabase_creds()
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn("ⓘ Push All Data to Supabase Now", style="success", callback_data="adm:sb_push"),
            sbtn("✮ Recover All Data from Supabase", callback_data="adm:sb_pull", style="success"),
            sbtn("ⓘ Set Supabase URL", callback_data="adm:set_cfg:supabase_url", style="success"),
            sbtn("✪ Set Supabase Key", callback_data="adm:set_cfg:supabase_key", style="success"),
            sbtn(" Back to Admin", callback_data="adm:back_edit", style="success"),
        )
        text = (
            "ⓘ <b>Supabase Cloud Persistence &amp; Recovery</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"ⓘ <b>Project URL:</b> <code>{safe_html(url_b or 'Not Set')}</code>\n"
            f"ⓘ <b>Status:</b> <code>{'Connected ✪' if supabase_is_configured() else 'Not Configured ✪'}</code>\n\n"
            "সকল ইউজার, ভাষা, ব্যালেন্স, ডিপোজিট হিস্ট্রি, অর্ডার এবং প্রোডাক্ট রিয়েল-টাইমে Supabase-এ সেভ হয়।"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "sb_push":
        ok, msg_txt = supabase_push_all()
        bot.send_message(call.message.chat.id, f"{'✪' if ok else '𓏴'} {safe_html(msg_txt)}", reply_markup=admin_kb())

    elif action == "sb_pull":
        ok, msg_txt = supabase_pull_all()
        bot.send_message(call.message.chat.id, f"{'✪' if ok else '𓏴'} {safe_html(msg_txt)}", reply_markup=admin_kb())

    elif action == "toggle_oos":
        cur = get_setting("out_of_stock_mode", "red")
        set_setting("out_of_stock_mode", "hide" if cur == "red" else "red")
        try:
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        except Exception:
            pass

    elif action == "announce_menu":
        _show_announce_menu(call.message.chat.id, call.message.message_id)

    elif action == "announce_clear":
        # Clear the link; the next group the bot is added to wins (relink).
        set_announce_group_id("")
        _STOCK_ANNOUNCE_PENDING.clear()
        _show_announce_menu(call.message.chat.id, call.message.message_id,
                            note="𓏴 Announcement link cleared. Add the bot to a group to link it again.")

    elif action == "markup_menu":
        g_mk = get_global_markup()
        kb = types.InlineKeyboardMarkup(row_width=4)
        kb.row(
            sbtn("-$0.10", callback_data="adm:mk_delta:-0.10", style="success"),
            sbtn("-$0.05", callback_data="adm:mk_delta:-0.05", style="success"),
            sbtn("+$0.05", callback_data="adm:mk_delta:0.05", style="success"),
            sbtn("+$0.10", callback_data="adm:mk_delta:0.10", style="success"),
        )
        kb.row(
            sbtn("Set $0.20", callback_data="adm:mk_set:0.20", style="success"),
            sbtn("Set $0.30", callback_data="adm:mk_set:0.30", style="success"),
            sbtn("Set $0.50", callback_data="adm:mk_set:0.50", style="success"),
        )
        kb.row(sbtn("✪ Enter Custom Markup ($)", callback_data="adm:mk_custom", style="success"))
        kb.row(sbtn(" Back to Admin", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text(f"🃜 <b>Global API Markup:</b> <code>+${g_mk:.2f} USDT</code>", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("mk_delta:") or action.startswith("mk_set:"):
        val = float(action.split(":")[1])
        new_mk = max(0.0, round((get_global_markup() + val) if action.startswith("mk_delta:") else val, 2))
        set_setting("global_markup", f"{new_mk:.2f}")
        cnt = recalculate_all_global_markup_prices(new_mk)
        call.data = "adm:markup_menu"
        cb_admin(call)
        bot.send_message(call.message.chat.id, f"✪ Global markup updated to +${new_mk:.2f} ({cnt} products updated)!")

    elif action == "mk_custom":
        bot.edit_message_text("✪ Send custom Global Markup (e.g. <code>0.25</code>):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, custom_global_markup_step)

    elif action == "api_menu":
        st, bal_data = api_get_balance()
        bal_str = f"${bal_data.get('available_balance', '0.00')} USD" if st == 200 and isinstance(bal_data, dict) else f"Status {st}"
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn("✮ Sync All Products & Stock Now", style="success", callback_data="adm:api_sync_now"),
            sbtn("✪ Change Pandora API Key", callback_data="adm:api_setkey", style="success"),
            sbtn(" Back to Admin", callback_data="adm:back_edit", style="success"),
        )
        bot.edit_message_text(
            f"✮ <b>Pandora Digital API</b>\n🃜 Balance: <code>{safe_html(bal_str)}</code>\n𖣘 Auto-Sync: Every 30s (Auto-adds new products)",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML"
        )

    elif action == "api_sync_now":
        ok, msg_txt, _ = sync_products_from_pandora_api(import_new=True, notify_stock_alerts=True)
        kb = types.InlineKeyboardMarkup()
        kb.add(sbtn(" Back", callback_data="adm:api_menu", style="success"))
        bot.edit_message_text(f"{'✪' if ok else '𓏴'} {safe_html(msg_txt)}", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "api_setkey":
        bot.edit_message_text("✪ Send new Pandora API Key:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m: (set_setting("pandora_api_key", m.text.strip()), bot.reply_to(m, "✪ Updated!", reply_markup=admin_kb())))

    elif action == "dep_settings":
        text, kb = _dep_settings_text_kb()
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "toggle_pay_verify":
        set_setting("binance_pay_auto_verify", "0" if binance_pay_auto_verify_enabled() else "1")
        text, kb = _dep_settings_text_kb()
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("set_cfg:"):
        key = action.split(":")[1]
        bot.edit_message_text(f"✪ Send new value for <code>{safe_html(key)}</code> (or /cancel):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, set_config_key_step, key)

    elif action == "pend_queue":
        p_deps = get_pending_deposits()
        p_ords = get_pending_orders()
        kb = types.InlineKeyboardMarkup(row_width=1)
        for d in p_deps[:10]:
            kb.add(sbtn(f"🃜 #DEP{d['id']} | {d['method_name']} | ${float(d['amount'] or 0):.2f}", callback_data=f"adm:dep_view:{d['id']}", style="success"))
        for o in p_ords[:10]:
            kb.add(sbtn(f"⚝ {o['order_code']} | {clean_product_title(o['product_title'])[:16]}", callback_data=f"adm:ord_view:{o['id']}", style="success"))
        kb.add(sbtn(" Back to Admin", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text(f"⚝ <b>Pending Queue</b>\n🃜 Deposits: {len(p_deps)} | ✿ Orders: {len(p_ords)}", call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("dep_view:"):
        did = int(action.split(":")[1])
        with db() as con:
            d = con.execute("SELECT * FROM deposit_requests WHERE id=?", (did,)).fetchone()
        if not d:
            return
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            sbtn(f"✪ Approve (${float(d['amount'] or 0):.2f})", style="success", callback_data=f"adm_dep_ok:{did}"),
            sbtn("✄ Edit USDT & Approve", callback_data=f"adm_dep_edit:{did}", style="success"),
            sbtn("𓏴 Reject", style="danger", callback_data=f"adm_dep_no:{did}"),
            sbtn(" Back", callback_data="adm:pend_queue", style="success"),
        )
        txt = f"🃜 <b>#DEP{did}</b> | User: <code>{d['user_id']}</code>\n🃜 ${float(d['amount'] or 0):.2f} (৳{float(d['bdt_amount'] or 0):.2f})\n✄ {safe_html(d['note'])}"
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
            sbtn("✪ Deliver / Verify", style="success", callback_data=f"adm_ord_man:{oid}"),
            sbtn("𓏴 Reject & Refund", style="danger", callback_data=f"adm_ord_no:{oid}"),
            sbtn("✮𓏲ּ𝄢 Message User", callback_data=f"adm_msg_u:{o['user_id']}", style="success"),
            sbtn(" Back", callback_data="adm:pend_queue", style="success"),
        )
        bot.edit_message_text(f"⚝ {o['order_code']} | User {o['user_id']}\n✿ {safe_html(o['product_title'])} x{o['quantity']}", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "products":
        prods = all_products(include_inactive=False)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(sbtn("✙ Add New Product (Step-by-Step)", style="success", callback_data="adm:addprod"))
        lines = ["✿ <b>Products &amp; Descriptions Manager</b>"]
        for p in prods[:45]:
            pr_val = float(p["price"]) if p["price"] is not None else 0.0
            dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
            stk = int(p["stock_int"]) if ("stock_int" in p.keys() and p["stock_int"] is not None) else 1
            tag = "Manual" if dtype == "manual" else f"Stock: {stk}"
            kb.add(make_stock_button(f"{clean_product_title(p['title'])[:24]} | ${pr_val:.2f} | {tag}", dtype == "manual" or stk > 0, callback_data=f"adm:edit:{p['id']}"))
            lines.append(f"• {safe_html(clean_product_title(p['title'])[:28])} → <code>{safe_html(product_path_str(p))}</code>")
        kb.add(sbtn("Back to Admin", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text("\n".join(lines), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    # Guided Step-by-Step New Product Wizard — first pick DIRECT or CATEGORY.
    elif action == "addprod":
        _flow_begin("addprod", {})
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            sbtn("✿ DIRECT PRODUCT — Shop Top Level", style="success", callback_data="adm:addprod_direct"),
            sbtn("✿ CATEGORY PRODUCT — Inside a Category", style="success", callback_data="adm:addprod_cat"),
            sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"),
        )
        bot.edit_message_text(
            "✙ <b>নতুন প্রোডাক্ট যোগ করুন</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
            "প্রোডাক্ট কোথায় থাকবে?\n\n"
            "<b>DIRECT PRODUCT</b> — Shop-এর উপরে সরাসরি দেখাবে\n"
            "<b>CATEGORY PRODUCT</b> — কোনো ক্যাটাগরির ভিতরে থাকবে",
            call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML",
        )

    elif action == "addprod_direct":
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        _tok = _sess["flow_token"]
        _sess["folder"] = None
        set_user_session(ADMIN_ID, "addprod", _sess)
        _send_addprod_title_prompt(call.message.chat.id, _tok)

    elif action == "addprod_cat":
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        bot.edit_message_text("✿ ক্যাটাগরি বেছে নিন:", call.message.chat.id, call.message.message_id, reply_markup=_addprod_cat_kb(0))

    elif action.startswith("addprod_catnav:"):
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        fid = int(action.split(":")[1])
        f_row = get_folder_by_id(fid)
        if not f_row:
            return bot.answer_callback_query(call.id, "Category not found.")
        bot.edit_message_text(f"✿ <b>{safe_html(folder_path_str(fid))}</b> — ভিতরের ক্যাটাগরি বেছে নিন, বা এখানেই প্রোডাক্ট যোগ করুন:", call.message.chat.id, call.message.message_id, reply_markup=_addprod_cat_kb(fid), parse_mode="HTML")

    elif action.startswith("addprod_catback:"):
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        parent_id = int(action.split(":")[1])
        if parent_id:
            bot.edit_message_text(f"✿ <b>{safe_html(folder_path_str(parent_id))}</b> — ভিতরের ক্যাটাগরি বেছে নিন, বা এখানেই প্রোডাক্ট যোগ করুন:", call.message.chat.id, call.message.message_id, reply_markup=_addprod_cat_kb(parent_id), parse_mode="HTML")
        else:
            bot.edit_message_text("✿ ক্যাটাগরি বেছে নিন:", call.message.chat.id, call.message.message_id, reply_markup=_addprod_cat_kb(0))

    elif action.startswith("addprod_cat:"):
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        f_row = get_folder_by_id(int(action.split(":")[1]))
        if not f_row:
            return bot.answer_callback_query(call.id, "Category not found.")
        _tok = _sess["flow_token"]
        _sess["folder"] = f_row["name"]
        set_user_session(ADMIN_ID, "addprod", _sess)
        _send_addprod_title_prompt(call.message.chat.id, _tok)

    elif action.startswith("addprod_catnew:"):
        _stype, _sess = get_user_session(ADMIN_ID)
        if _stype != "addprod" or not isinstance(_sess, dict) or not _sess.get("flow_token"):
            return bot.edit_message_text("𓏴 Session expired — start again.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())
        _tok = _sess["flow_token"]
        parent_id = int(action.split(":")[1])
        _sess["newcat_parent"] = parent_id if parent_id else None
        set_user_session(ADMIN_ID, "addprod", _sess)
        bot.edit_message_text("✿ নতুন ক্যাটাগরির নাম লিখে পাঠান:", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, addprod_newcat_step, _tok)

    elif action.startswith("edit:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if not p:
            return
        pr_val = float(p["price"]) if p["price"] is not None else 0.0
        cost_v = float(p["cost_price"]) if ("cost_price" in p.keys() and p["cost_price"] is not None) else None
        cost_s = f'${cost_v:.2f}' if cost_v is not None else 'N/A'
        stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
        is_home = bool(p["is_home"] == 1)
        dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
        shared_s = f" | Shared × <code>{int(p['shared_total'] or 0)}</code>" if is_shared_product(p) else ""
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(sbtn("✿ Move Inside Folder" if is_home else "✿ Put on Home", callback_data=f"adm:toggle_home:{pid}", style="success"))
        kb.row(make_stock_button("✮ Broadcast Product + [BUY NOW]", stk > 0, callback_data=f"adm:bcast_prod:{pid}"))
        kb.add(
            sbtn("🃜 Edit Price", callback_data=f"adm:eprice:{pid}", style="success"),
            sbtn("🃜 Edit Cost", callback_data=f"adm:ecost:{pid}", style="success"),
            sbtn("✄ Edit Extra Text", callback_data=f"adm:etext:{pid}", style="success"),
            sbtn("✮ Reset Global Markup", callback_data=f"adm:reset_mk:{pid}", style="success"),
            sbtn("✄ Edit Title", callback_data=f"adm:etitle:{pid}", style="success"),
            sbtn("✄ Edit বিবরণ (Desc)", callback_data=f"adm:einfo:{pid}", style="success"),
            sbtn("✿ Change Folder", callback_data=f"adm:efolder:{pid}", style="success"),
            sbtn("✙𓏴 Stock Manager", callback_data=f"adm:stock_mgr:{pid}", style="success"),
            sbtn("ⓘ Edit API ID", callback_data=f"adm:eapi:{pid}", style="success"),
            sbtn("- $0.10", callback_data=f"adm:qprice:{pid}:-0.10", style="success"),
            sbtn("+ $0.10", callback_data=f"adm:qprice:{pid}:0.10", style="success"),
            sbtn("✄ Delete", style="danger", callback_data=f"adm:del:{pid}"),
            sbtn("Back", callback_data="adm:products", style="success"),
        )
        kb.add(sbtn(f"Type: {dtype.upper()} — Tap to Switch", callback_data=f"adm:toggle_type:{pid}", style="success"))
        bot.edit_message_text(
            f"✿ <b>{safe_html(clean_product_title(p['title']))}</b>\n"
            f"🃜 Price: <code>${pr_val:.2f}</code> | Cost: <code>{cost_s}</code> | ✙ Stock: <code>{stk}</code>{shared_s} | Type: <code>{dtype.upper()}</code> | API ID: <code>{safe_html(p['api_product_id'] or 'Manual')}</code>\n"
            f"✿ Path: <code>{safe_html(product_path_str(p))}</code>\n"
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

    elif action.startswith("toggle_type:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if p:
            cur = (p["delivery_type"] or "auto")
            new = "manual" if cur == "auto" else "auto"
            with db() as con:
                con.execute("UPDATE products SET delivery_type=? WHERE id=?", (new, pid))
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
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "price"})
        bot.edit_message_text("🃜 Send new Price (USDT):", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_price_step(m, pid, _t))

    elif action.startswith("ecost:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "cost"})
        bot.edit_message_text("🃜 Send new Cost price (USDT, 0 = none):", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_cost_step(m, pid, _t))

    elif action.startswith("etext:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "extra_text"})
        bot.edit_message_text("✄ Send the extra text for this product (shown in its delivery message). Send /clear to remove it:", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_extra_text_step(m, pid, _t))

    elif action.startswith("etitle:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "title"})
        bot.edit_message_text("✄ Send new Title:", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_field(m, pid, "title", _t))

    elif action.startswith("einfo:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "info_text"})
        bot.edit_message_text("✄ প্রোডাক্টের নতুন <b>বিবরণ (Description)</b> লিখে পাঠান:", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_field(m, pid, "info_text", _t))

    elif action.startswith("estock:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "stock"})
        bot.edit_message_text("✿ Send stock integer:", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_stock_step(m, pid, _t))

    elif action.startswith("eapi:"):
        pid = int(action.split(":")[1])
        _tok = _flow_begin("edit_flow", {"pid": pid, "field": "api"})
        bot.edit_message_text("ⓘ Send API Product ID (or <code>none</code>):", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb())
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, lambda m, _t=_tok: edit_api_id_step(m, pid, _t))

    elif action.startswith("efolder:"):
        pid = int(action.split(":")[1])
        kb = types.InlineKeyboardMarkup(row_width=2)
        for f in get_active_folders()[:24]:
            kb.add(sbtn(folder_path_str(f["id"]), plain=True, callback_data=f"adm:setfolder:{pid}:{f['id']}", style="success"))
        kb.row(sbtn(" Back", callback_data=f"adm:edit:{pid}", style="success"))
        bot.edit_message_text("✿ Select folder:", call.message.chat.id, call.message.message_id, reply_markup=kb)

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
        bot.edit_message_text("✄ Product deleted.", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())

    elif action == "folders_mgr":
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(sbtn("✙ Add New Folder", callback_data="adm:folder_add", style="success"))
        for f in get_active_folders()[:24]:
            kb.add(sbtn(f"✄ {folder_path_str(f['id'])}", plain=True, callback_data=f"adm:folder_del:{f['id']}", style="danger"))
        kb.row(sbtn(" Back", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text("✿ <b>Manage Categories</b>", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "folder_add":
        bot.edit_message_text("✿ নতুন ক্যাটাগরি কোথায় যোগ করবেন?", call.message.chat.id, call.message.message_id, reply_markup=_folder_where_kb(0))

    elif action.startswith("folder_add_nav:"):
        fid = int(action.split(":")[1])
        f_row = get_folder_by_id(fid)
        if not f_row:
            return bot.answer_callback_query(call.id, "Category not found.")
        bot.edit_message_text(f"✿ <b>{safe_html(folder_path_str(fid))}</b> — কোথায় যোগ করবেন?", call.message.chat.id, call.message.message_id, reply_markup=_folder_where_kb(fid), parse_mode="HTML")

    elif action.startswith("folder_add_back:"):
        parent_id = int(action.split(":")[1])
        if parent_id:
            bot.edit_message_text(f"✿ <b>{safe_html(folder_path_str(parent_id))}</b> — কোথায় যোগ করবেন?", call.message.chat.id, call.message.message_id, reply_markup=_folder_where_kb(parent_id), parse_mode="HTML")
        else:
            bot.edit_message_text("✿ নতুন ক্যাটাগরি কোথায় যোগ করবেন?", call.message.chat.id, call.message.message_id, reply_markup=_folder_where_kb(0))

    elif action.startswith("folder_add_here:"):
        parent_id = int(action.split(":")[1])
        _tok = _flow_begin("folder_flow", {"parent_id": parent_id if parent_id else None})
        where = folder_path_str(parent_id) if parent_id else "Top level"
        bot.edit_message_text(f"✿ Send new Category name (inside <b>{safe_html(where)}</b>):", call.message.chat.id, call.message.message_id, reply_markup=_cancel_kb(), parse_mode="HTML")
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, folder_add_step, _tok)

    elif action.startswith("folder_del:"):
        fid = int(action.split(":")[1])
        if get_child_folders(fid):
            bot.answer_callback_query(call.id, "✄ Cannot delete — it has sub-categories. Delete them first.", show_alert=True)
            call.data = "adm:folders_mgr"
            return cb_admin(call)
        if folder_has_products(fid):
            bot.answer_callback_query(call.id, "✄ Cannot delete — it has products. Move or delete them first.", show_alert=True)
            call.data = "adm:folders_mgr"
            return cb_admin(call)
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
        lines = [f"✮ <b>Bot Users ({user_count()})</b>\n━━━━━━━━━━━━━━━━━━━━\n"]
        for idx, u in enumerate(users_list, offset + 1):
            lines.append(f"<b>{idx}.</b> {safe_html(u['first_name'])} (<code>{u['user_id']}</code>) | ✮ {u['lang'] or 'N/A'} | 🃜 ${float(u['balance'] or 0):.2f}")
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(sbtn("🃜 Edit User Balance", callback_data="adm:user_bal", style="success"))
        for u in users_list:
            kb.add(sbtn(f"{(u['first_name'] or 'User')[:18]} | ${float(u['balance'] or 0):.2f}", callback_data=f"adm:user:{u['user_id']}:{page}", style="success"))
        nav = []
        if page > 0:
            nav.append(sbtn(" Prev", callback_data=f"adm:users:{page-1}", style="success"))
        if offset + per_page < user_count():
            nav.append(sbtn("Next ", callback_data=f"adm:users:{page+1}", style="success"))
        if nav:
            kb.add(*nav)
        kb.add(sbtn(" Back", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text("\n".join(lines), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action.startswith("user:"):
        # Per-user purchase history (2026-12-07): admin taps a user in
        # /admin -> User Balances & List to see what they bought, how
        # much they spent, and their balance — the one admin view that
        # was missing (purchase DM report, balance add/remove and
        # Broadcast (All) already existed).
        try:
            _parts = action.split(":")
            target_uid = int(_parts[1])
            back_page = int(_parts[2]) if len(_parts) > 2 else 0
        except Exception:
            return bot.answer_callback_query(call.id, "Invalid user.", show_alert=True)
        u = get_user_info(target_uid)
        if not u:
            return bot.answer_callback_query(call.id, "User not found.", show_alert=True)
        with db() as con:
            totals = con.execute(
                "SELECT COUNT(*) c, COALESCE(SUM(price), 0) s, "
                "SUM(CASE WHEN status='approved_ready' THEN 1 ELSE 0 END) d, "
                "SUM(CASE WHEN status='pending_approval' THEN 1 ELSE 0 END) p "
                "FROM orders WHERE user_id=?", (target_uid,)).fetchone()
            dep_totals = con.execute(
                "SELECT COUNT(*) c, COALESCE(SUM(amount), 0) s "
                "FROM deposit_requests WHERE user_id=? AND status='approved'",
                (target_uid,)).fetchone()
            dep_rows = con.execute(
                "SELECT id, amount, method_name, created_at FROM deposit_requests "
                "WHERE user_id=? AND status='approved' ORDER BY id DESC LIMIT 5",
                (target_uid,)).fetchall()
        orders = get_user_orders(target_uid, limit=10)
        uname = f"@{u['username']}" if u['username'] else "—"
        lines = [
            f"✮ <b>{safe_html(u['first_name'] or 'User')}</b> {safe_html(uname)}",
            "━━━━━━━━━━━━━━━━━━━━",
            f"<b>ID:</b> <code>{target_uid}</code>",
            f"<b>Balance:</b> <code>${get_user_balance(target_uid):.2f} USDT</code>",
            f"<b>Joined:</b> <code>{u['joined_at'] or '—'}</code>",
            f"<b>Total orders:</b> <code>{totals['c']}</code> | <b>Delivered:</b> <code>{totals['d'] or 0}</code> | <b>Pending:</b> <code>{totals['p'] or 0}</code>",
            f"<b>Total spent:</b> <code>${float(totals['s'] or 0):.2f} USDT</code>",
            f"<b>Total deposited:</b> <code>${float(dep_totals['s'] or 0):.2f} USDT</code> (<code>{dep_totals['c']}</code> বার)",
            "",
            "<b>Last 10 orders:</b>",
        ]
        if not orders:
            lines.append("— No orders yet.")
        for o in orders:
            dt = (o['created_at'] or '')[:10]
            lines.append(
                f"• <code>{safe_html(o['order_code'] or '')}</code> | {safe_html(clean_product_title(o['product_title'] or ''))[:24]} x{o['quantity'] or 1} — <code>${float(o['price'] or 0):.2f}</code> | {safe_html((o['status'] or '').upper())} | {dt}"
            )
        lines.append("")
        lines.append("<b>Last 5 deposits:</b>")
        if not dep_rows:
            lines.append("— No deposits yet.")
        for d in dep_rows:
            dt = (d['created_at'] or '')[:10]
            lines.append(
                f"• <code>#DEP{d['id']}</code> | {safe_html(d['method_name'] or '')[:20]} — <code>${float(d['amount'] or 0):.2f}</code> | {dt}"
            )
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(sbtn("🃜 Edit User Balance", callback_data="adm:user_bal", style="success"))
        kb.add(sbtn("✮𓏲ּ𝄢 Message User", callback_data=f"adm_msg_u:{target_uid}", style="success"))
        kb.add(sbtn(" Back to Users", callback_data=f"adm:users:{back_page}", style="success"))
        bot.edit_message_text("\n".join(lines), call.message.chat.id, call.message.message_id, reply_markup=kb, parse_mode="HTML")

    elif action == "live_chats":
        with db() as con:
            recent = con.execute("SELECT user_id, message_text FROM live_chat_messages GROUP BY user_id ORDER BY id DESC LIMIT 12").fetchall()
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(sbtn("✮𓏲ּ𝄢 Message User by ID", callback_data="adm:msg_prompt", style="success"))
        for r in recent:
            u = get_user_info(r["user_id"])
            kb.add(sbtn(f"✮𓏲ּ𝄢 {u['first_name'] if u else r['user_id']}: {str(r['message_text'])[:18]}", callback_data=f"adm_msg_u:{r['user_id']}", style="success"))
        kb.add(sbtn(" Back", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text("✮𓏲ּ𝄢 <b>Live Chat Conversations</b>", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action == "msg_prompt":
        bot.edit_message_text("✪ Send target <b>User ID</b>:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_msg_uid_step)

    elif action == "user_bal":
        bot.edit_message_text("🃜 Format: <code>UserID | +5</code> or <code>UserID | 10</code>:", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, admin_balance_step)

    elif action == "bcast_prod_menu":
        kb = types.InlineKeyboardMarkup(row_width=1)
        for p in all_products(include_inactive=False)[:30]:
            stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
            kb.add(make_stock_button(f"✮ {clean_product_title(p['title'])} (${float(p['price'] or 0):.2f})", stk > 0, callback_data=f"adm:bcast_prod:{p['id']}"))
        kb.add(sbtn(" Back", callback_data="adm:back_edit", style="success"))
        bot.edit_message_text("✮ Select Product to Broadcast:", call.message.chat.id, call.message.message_id, reply_markup=kb)

    elif action.startswith("bcast_prod:"):
        pid = int(action.split(":")[1])
        p = get_product(pid)
        if not p:
            return
        pr_val = float(p["price"] or 0)
        stk = int(p["stock_int"]) if p["stock_int"] is not None else 1
        promo_text = f"✮ <b>{safe_html(clean_product_title(p['title']))}</b>\n━━━━━━━━━━━━━━━━━━━━\n{clean_product_info(p['info_text'])}\n\n🃜 <b>Price:</b> <code>${pr_val:.2f} USDT</code>"
        buy_kb = types.InlineKeyboardMarkup()
        buy_kb.add(make_stock_button(f"✿ BUY NOW — ${pr_val:.2f}", stk > 0, callback_data=f"prod:{pid}:1"))
        ok = fail = 0
        for uid in all_user_ids():
            try:
                bot.send_message(uid, promo_text, reply_markup=buy_kb)
                ok += 1
            except Exception:
                fail += 1
        bot.edit_message_text(f"✪ Product Broadcast Done! Sent: {ok} | Failed: {fail}", call.message.chat.id, call.message.message_id, reply_markup=admin_kb())

    elif action == "broadcast_all":
        bot.edit_message_text("✮ Send message to broadcast to ALL users (or /cancel):", call.message.chat.id, call.message.message_id)
        bot.register_next_step_handler_by_chat_id(call.message.chat.id, broadcast_all_step)

    elif action == "close":
        bot.delete_message(call.message.chat.id, call.message.message_id)

    elif action == "back_edit":
        show_admin_panel(call.message.chat.id)

# ---------------- STEP-BY-STEP NEW PRODUCT WIZARD ----------------
def _addprod_cat_kb(parent_id):
    """Category picker for the add-product wizard at parent_id (0 = top).
    A folder with children drills in; a leaf folder is picked directly.
    'Add Product Here' picks the current level."""
    kb = types.InlineKeyboardMarkup(row_width=2)
    for f in get_child_folders(parent_id if parent_id else None):
        if get_child_folders(f["id"]):
            kb.add(sbtn(f"{f['name']}", callback_data=f"adm:addprod_catnav:{f['id']}", style="success"))
        else:
            kb.add(sbtn(f"{f['name']}", callback_data=f"adm:addprod_cat:{f['id']}", style="success"))
    if parent_id:
        kb.add(sbtn("✿ Add Product Here", style="success", callback_data=f"adm:addprod_cat:{parent_id}"))
        kb.add(sbtn("✙ New Category Here", style="success", callback_data=f"adm:addprod_catnew:{parent_id}"))
        parent_row = get_folder_by_id(parent_id)
        back_to = parent_row["parent_id"] if parent_row and "parent_id" in parent_row.keys() and parent_row["parent_id"] else 0
        kb.add(sbtn(" Back", callback_data=f"adm:addprod_catback:{back_to}", style="success"))
    else:
        kb.add(sbtn("✙ New Category", style="success", callback_data="adm:addprod_catnew:0"))
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
    return kb


def _folder_where_kb(parent_id):
    """Where-picker for Add Category: drill into a category or pick this level."""
    kb = types.InlineKeyboardMarkup(row_width=2)
    for f in get_child_folders(parent_id if parent_id else None):
        kb.add(sbtn(f"{f['name']}", callback_data=f"adm:folder_add_nav:{f['id']}", style="success"))
    if parent_id:
        kb.add(sbtn("✙ Add Here", style="success", callback_data=f"adm:folder_add_here:{parent_id}"))
        parent_row = get_folder_by_id(parent_id)
        back_to = parent_row["parent_id"] if parent_row and "parent_id" in parent_row.keys() and parent_row["parent_id"] else 0
        kb.add(sbtn(" Back", callback_data=f"adm:folder_add_back:{back_to}", style="success"))
    else:
        kb.add(sbtn("✿ Top Level", style="success", callback_data="adm:folder_add_here:0"))
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
    return kb


def folder_add_step(message, token):
    if message.from_user.id != ADMIN_ID or not _flow_ok("folder_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    name = (message.text or "").strip()
    if not name:
        bot.reply_to(message, "𓏴 Empty name — send the category name, or tap Cancel below.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, folder_add_step, token)
    _stype, _sess = get_user_session(ADMIN_ID)
    parent_id = _sess.get("parent_id") if (_stype == "folder_flow" and isinstance(_sess, dict)) else None
    _fid, err = create_folder(name, parent_id)
    if err == "taken":
        bot.reply_to(message, "✄ A category with this name already exists elsewhere — send another name, or tap Cancel below.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, folder_add_step, token)
    _flow_end()
    bot.reply_to(message, "✪ Added!", reply_markup=admin_kb())

def _send_addprod_title_prompt(chat_id, token):
    _stype, _sess = get_user_session(ADMIN_ID)
    _folder = _sess.get("folder") if (_stype == "addprod" and isinstance(_sess, dict)) else None
    bot.send_message(
        chat_id,
        "✙ <b>নতুন প্রোডাক্ট যোগ করুন (ধাপ ১/৬)</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        "✿ প্রোডাক্টের <b>নাম (Title)</b> লিখে পাঠান (বা /cancel):",
        reply_markup=_cancel_kb(), parse_mode="HTML",
    )
    bot.register_next_step_handler_by_chat_id(chat_id, addprod_step_title, {"folder": _folder, "flow_token": token})

def addprod_newcat_step(message, token):
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    name = (message.text or "").strip()
    if not name:
        bot.reply_to(message, "𓏴 Empty name — send the category name, or tap Cancel below.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_newcat_step, token)
    _stype, _sess = get_user_session(ADMIN_ID)
    parent_id = _sess.get("newcat_parent") if (_stype == "addprod" and isinstance(_sess, dict)) else None
    _fid, err = create_folder(name, parent_id)
    if err == "taken":
        bot.reply_to(message, "✄ A category with this name already exists elsewhere — send another name, or tap Cancel below.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_newcat_step, token)
    if _stype == "addprod" and isinstance(_sess, dict):
        _sess["folder"] = name
        set_user_session(ADMIN_ID, "addprod", _sess)
    _send_addprod_title_prompt(message.chat.id, token)

def addprod_step_title(message, data):
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() in MENU_BUTTON_TEXTS:
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    title = clean_product_title(message.text or "")
    if not title:
        _flow_end()
        return bot.reply_to(message, "𓏴 Invalid title. Cancelled.", reply_markup=admin_kb())
    data = dict(data or {})
    data["title"] = title
    bot.reply_to(message, f"🃜 <b>ধাপ ২/৬:</b> <code>{safe_html(title)}</code> এর দাম (Price USDT) লিখুন (যেমন: <code>1.50</code>):", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_price, data)

def addprod_step_price(message, data):
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    try:
        data["price"] = round(float(message.text.strip()), 2)
    except Exception:
        bot.reply_to(message, "𓏴 সঠিক দাম লিখুন (যেমন: <code>1.50</code>):", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_price, data)
    bot.reply_to(message, "🃜 <b>ধাপ ৩/৬:</b> প্রোডাক্টের কেনা দাম (Cost USDT) লিখুন — প্রফিট হিসাবের জন্য (যেমন: <code>1.20</code>, না থাকলে <code>0</code>):", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_cost, data)

def addprod_step_cost(message, data):
    """Wizard step 3/6 (2026-12-06): per-unit cost price for profit
    tracking. 0 / skip = no cost stored (panel profit then equals the
    full sell price for that product)."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    txt = (message.text or "").strip().lower()
    if txt in ("skip", "none", "-"):
        data["cost_price"] = None
    else:
        try:
            c = round(float(txt), 2)
            data["cost_price"] = c if c > 0 else None
        except Exception:
            bot.reply_to(message, "𓏴 সঠিক কেনা দাম লিখুন (যেমন: <code>1.20</code>) অথবা <code>0</code>:", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_cost, data)
    bot.reply_to(message, "✄ <b>ধাপ ৪/৬:</b> প্রোডাক্টের বিস্তারিত <b>বিবরণ (Description)</b> লিখে পাঠান:", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_desc, data)

def addprod_step_desc(message, data):
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    desc = (message.text or "").strip()
    data["info_text"] = f"✿ <b>{safe_html(data['title'])}</b>\n━━━━━━━━━━━━━━━━━━━━\n\n✄ {safe_html(desc)}"
    # Step 4: product TYPE — AUTO (instant delivery from stock) or MANUAL
    # (admin attaches delivery after the order). Buttons, not typed text.
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn("✮ AUTO — Instant Delivery From Stock", style="success", callback_data="adm:addtype:auto"),
        sbtn("✮𓏲ּ𝄢 MANUAL — Admin Delivers After Order", style="success", callback_data="adm:addtype:manual"),
        sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"),
    )
    set_user_session(ADMIN_ID, "addprod", data)
    bot.reply_to(
        message,
        "✪ <b>ধাপ ৫/৬:</b> প্রোডাক্টের ধরন বেছে নিন:\n\n<b>AUTO</b> — কেনার সাথে সাথে স্টক থেকে ডেলিভারি\n<b>MANUAL</b> — অর্ডারের পর অ্যাডমিন ডেলিভারি দিবে",
        reply_markup=kb,
        parse_mode="HTML",
    )

def addprod_step_stock_one(message, data):
    """AUTO wizard, ONE PIECE mode: text / .txt chunks accumulate into ONE
    piece; each attached file (any type) becomes an extra piece."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if message.text and message.text.strip() == "/done":
        return _addprod_stock_finish(message.chat.id, data)
    if message.document or message.photo or message.video:
        piece, _err = _file_piece_from_message(message)
        if piece == "txt":
            text, err = _download_txt_document(message)
            if err:
                bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
                return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_one, data)
            if message.caption:
                data.setdefault("chunks", []).append(message.caption.strip())
            data.setdefault("chunks", []).append((text or "").strip())
        elif piece is None:
            bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_one, data)
        else:
            data.setdefault("files", []).append(piece)
    else:
        txt = (message.text or "").strip()
        if not txt:
            bot.reply_to(message, "✄ Empty — send the piece text, a .txt file or any file, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_one, data)
        data.setdefault("chunks", []).append(txt)
    set_user_session(ADMIN_ID, "addprod", data)
    n_chars = len("\n".join(data.get("chunks", [])))
    n_files = len(data.get("files", []))
    extra = f" + <code>{n_files}</code> file(s)" if n_files else ""
    bot.reply_to(message, f"✙ Draft piece: <code>{n_chars}</code> chars{extra}. Send more, or /done to finish.", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_one, data)
def addprod_step_stock_bulk(message, data):
    """AUTO wizard, BULK mode: each non-empty line = one piece; each file
    (any type) = one piece; several messages / files accumulate until Done."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if message.text and message.text.strip() == "/done":
        return _addprod_stock_finish(message.chat.id, data)
    if message.document or message.photo or message.video:
        piece, _err = _file_piece_from_message(message)
        if piece == "txt":
            text, err = _download_txt_document(message)
            if err:
                bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
                return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_bulk, data)
            pieces = []
            if message.caption:
                pieces += [ln.strip() for ln in message.caption.splitlines() if ln.strip()]
            pieces += [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
            data.setdefault("pieces", []).extend(pieces)
        elif piece is None:
            bot.reply_to(message, "✄ Could not read that file — try again, or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_bulk, data)
        else:
            data.setdefault("pieces", []).append(piece)
    else:
        txt = (message.text or "").strip()
        if txt.lower() == "skip":
            return _addprod_stock_finish(message.chat.id, data)
        if not txt:
            bot.reply_to(message, "✄ Nothing to add. Send the pieces (one per line), or /done.", reply_markup=_cancel_kb())
            return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_bulk, data)
        data.setdefault("pieces", []).extend([ln.strip() for ln in txt.splitlines() if ln.strip()])
    set_user_session(ADMIN_ID, "addprod", data)
    total = len(data.get("pieces", []))
    bot.reply_to(message, f"✙ {total} pieces queued. Send more, or /done to finish.", reply_markup=_cancel_kb())
    bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_bulk, data)
def addprod_step_stock_shared(message, data):
    """AUTO wizard, SHARED mode: ONE file of ANY type — the file ITSELF
    is the product (a .txt is kept as the file, never unpacked). Then
    the bot asks how many buyers it sells to."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if not (message.document or message.photo or message.video):
        bot.reply_to(message, "✄ Send ONE file — .txt, .apk, .html, .zip, tools, anything — or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_shared, data)
    piece, _err = _file_piece_from_message(message, as_file=True)
    if piece is None:
        bot.reply_to(message, "✄ Could not read that file — try again, or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_stock_shared, data)
    data["shared_piece"] = piece
    set_user_session(ADMIN_ID, "addprod", data)
    kb = types.InlineKeyboardMarkup(row_width=4)
    kb.row(
        sbtn("1", callback_data="adm:addstock:shared_qty:1", style="success"),
        sbtn("10", callback_data="adm:addstock:shared_qty:10", style="success"),
        sbtn("100", callback_data="adm:addstock:shared_qty:100", style="success"),
        sbtn("1000", callback_data="adm:addstock:shared_qty:1000", style="success"),
    )
    kb.add(sbtn("✙ Custom number…", callback_data="adm:addstock:shared_qty_custom", style="success"))
    kb.add(sbtn("𓏴 Cancel", style="danger", callback_data="adm:cancel_flow"))
    note = _file_size_note(piece)
    bot.reply_to(
        message,
        f"✙ Shared file: <code>{safe_html(piece.get('file_name') or 'file')}</code>"
        + (f" ({_fmt_file_size(piece.get('file_size'))})" if piece.get("file_size") else "")
        + "\n\nHow many buyers should this file sell to? The SAME file goes to each buyer; at 0 it is sold out."
        + (note or ""),
        reply_markup=kb, parse_mode="HTML",
    )


def addprod_step_shared_qty(message, data):
    """Custom buyer count for the wizard SHARED mode."""
    if message.from_user.id != ADMIN_ID or not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    try:
        n = int((message.text or "").strip())
        if n < 1:
            raise ValueError
    except Exception:
        bot.reply_to(message, "✄ Send a whole number (1 or more), or /cancel.", reply_markup=_cancel_kb())
        return bot.register_next_step_handler_by_chat_id(message.chat.id, addprod_step_shared_qty, data)
    data["shared_total"] = n
    set_user_session(ADMIN_ID, "addprod", data)
    return _addprod_stock_finish(message.chat.id, data)


def _addprod_stock_finish(chat_id, data):
    """Create the wizard product from the accumulated stock draft.
    ONE PIECE mode: all chunks joined into one piece, plus one piece per
    attached file. BULK mode: the accumulated lines / files are the
    pieces. Folder was chosen up front."""
    if not _flow_ok("addprod", (data or {}).get("flow_token")):
        return
    mode = (data or {}).get("stock_mode", "bulk")
    if mode == "shared":
        # SHARED: the file is attached AFTER the product is created
        # (the announce inside _create_addprod_product is skipped for
        # shared, and posted here so the stock line shows the count).
        total = max(1, int(data.get("shared_total") or 1))
        data["pieces"] = []
        data["stock"] = total
        pid = _create_addprod_product(chat_id, data)
        piece = data.get("shared_piece")
        if pid and piece:
            set_shared_file(pid, piece, total)
            announce_product(pid, added=total)
        return
    if mode == "one":
        draft = "\n".join(c for c in (data.get("chunks") or []) if (c or "").strip()).strip()
        data["pieces"] = ([draft] if draft else []) + list(data.get("files") or [])
    else:
        data["pieces"] = [p for p in (data.get("pieces") or []) if (isinstance(p, dict) or (p or "").strip())]
    data["stock"] = len(data["pieces"])
    _create_addprod_product(chat_id, data)
# ============================================================
#  ANNOUNCEMENT GROUP — auto-post new products + stock refills
# ============================================================
# The bot auto-registers the FIRST group/supergroup it is added to as the
# announcement group (see on_bot_chat_member below). The chat id is stored
# in settings, so it survives restarts. First group added wins; later adds
# are ignored. Announcements go to that group AND are DM'd to ALL bot
# users, for three events: a new category is created, a new product is
# created, and stock is added (bulk / one-by-one session end). No posts
# for edits, deletes, deposits, orders or delivery.
ANNOUNCE_GROUP_KEY = "announce_group_id"

# Pieces added during an in-progress one-by-one stock session, per product.
# Announced once when the session ends (/done or the Done button); a Cancel
# discards the pending count. In-memory only — a restart mid-session just
# loses the pending announce, never the stock itself.
_STOCK_ANNOUNCE_PENDING = {}
# One-by-one stock drafts: pid -> list of text chunks (messages + .txt
# files) that become ONE piece when the admin taps Done / sends /done.
_STOCK_DRAFTS = {}
# One-by-one stock drafts: pid -> list of file pieces (any file type:
# APK, ZIP, PDF, photo, video) queued in the session; each becomes ONE
# stock piece when the admin taps Done / sends /done. Cancel discards.
_FILE_DRAFTS = {}
# Bulk stock sessions: pid -> list of queued pieces (one line each),
# saved when the admin taps Done / sends /done.
_STOCK_BULK_PENDING = {}
# Shared-file setup: pid -> file piece dict waiting for the buyer count.
# Set when the admin sends the file; consumed by the quantity choice.
_SHARED_PENDING = {}


def get_announce_group_id():
    """Registered announcement group chat id, or None."""
    try:
        v = get_setting(ANNOUNCE_GROUP_KEY, "")
        return int(v) if str(v).strip() else None
    except Exception:
        return None


def set_announce_group_id(chat_id):
    set_setting(ANNOUNCE_GROUP_KEY, str(chat_id))


def _announce_price_str(price) -> str:
    try:
        return f"${float(price):.2f}"
    except Exception:
        return f"${price}"


def announce_product(pid, added=None):
    """Post a new-product / restock announcement to the registered group
    AND DM the SAME message to ALL bot users (2026-12-10: a new product
    must reach every user, not just the group).
    pid: product id. added: pieces added in this event (None = not a
    stock-add event). Silent no-op when the product is gone. Format
    (B&W icons only): ⬩➤ title / divider / ⬩ lines for Category /
    Added / Current stock / Price / Type, then a full-width blue Buy
    Now button deep-linking to the bot. Returns (group_posted, sent,
    failed). Never raises: every send is guarded."""
    gid = get_announce_group_id()
    p = get_product(pid)
    if not p:
        return (False, 0, 0)
    title = clean_product_title(p["title"])
    price = _announce_price_str(p["price"])
    dtype = (p["delivery_type"] or "auto") if "delivery_type" in p.keys() else "auto"
    lines = [f"⬩➤ <b>{safe_html(fancy(title))}</b>", "━━━━━━━━━━━━━━━━━━━━"]
    lines.append(f"⬩ <b>Category:</b> <code>{safe_html(product_path_str(p))}</code>")
    if dtype == "manual":
        lines.append(f"⬩ <b>Price:</b> <code>{price}</code>")
        lines.append("⬩ <b>Type:</b> Manual")
    else:
        total = _remaining_stock(pid, p)
        if added is not None and added > 0:
            lines.append(f"⬩ <b>Added:</b> <code>{added}</code>")
        lines.append(f"⬩ <b>Current stock:</b> <code>{total}</code>")
        lines.append(f"⬩ <b>Price:</b> <code>{price}</code>")
    text = "\n".join(lines)
    kb = types.InlineKeyboardMarkup()
    # Plain "Buy Now" (no working icon — this button copies the reference
    # post design), blue primary style, URL deep-link into the bot.
    kb.add(StyledInlineButton(text="Buy Now", style="primary", url=get_buy_deeplink(pid)))
    group_posted = False
    if gid:
        try:
            bot.send_message(gid, text, reply_markup=kb, parse_mode="HTML")
            group_posted = True
        except Exception as e:
            log.warning(f"Announcement post failed for group {gid}: {e}")
    # DM the SAME message to ALL users (new-product broadcast).
    sent = failed = 0
    for uid in all_user_ids():
        try:
            bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    if failed:
        log.warning(f"New-product broadcast for product {pid}: sent {sent}, failed {failed}")
    else:
        log.info(f"New-product broadcast for product {pid}: sent {sent} (group={'yes' if group_posted else 'no'})")
    return (group_posted, sent, failed)


def _announce_pending_stock(pid):
    """Announce the pieces added in a finished one-by-one stock session."""
    n = _STOCK_ANNOUNCE_PENDING.pop(pid, 0)
    if n > 0:
        announce_product(pid, added=n)


def _stock_update_message(pid, added):
    """B&W stock-update message (HTML) + Buy Now keyboard.

    Clean premium shape in the bot's black-and-white style: ⬩➤ title,
    divider, then ⬩ lines for Added / Current stock / Price, then a
    full-width Buy Now button deep-linking into the bot. Returns
    (text, kb) or (None, None) when the product is gone."""
    p = get_product(pid)
    if not p:
        return None, None
    title = clean_product_title(p["title"])
    price = _announce_price_str(p["price"])
    total = _remaining_stock(pid, p)
    text = (
        f"⬩➤ <b>{safe_html(title)}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"⬩ <b>Added:</b> <code>{added}</code>\n"
        f"⬩ <b>Current stock:</b> <code>{total}</code>\n"
        f"⬩ <b>Price:</b> <code>{price}</code>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(StyledInlineButton(text="Buy Now", style="primary", url=get_buy_deeplink(pid)))
    return text, kb


def announce_stock_update(pid, added):
    """Automatic stock-update announcement (Add Stock flow).

    After stock is added to an AUTO product, do BOTH automatically:
      1. Post the B&W stock-update message to the registered
         announcement group (silent no-op when no group is linked).
      2. Send the SAME message to ALL bot users.
    Returns (group_posted, sent, failed). Never raises: every send is
    guarded, so a failed post/broadcast can never break the stock add
    itself or the admin's confirmation reply."""
    if not added or added <= 0:
        return (False, 0, 0)
    text, kb = _stock_update_message(pid, added)
    if text is None:
        return (False, 0, 0)
    group_posted = False
    gid = get_announce_group_id()
    if gid:
        try:
            bot.send_message(gid, text, reply_markup=kb, parse_mode="HTML")
            group_posted = True
        except Exception as e:
            log.warning(f"Stock-update group post failed for group {gid}: {e}")
    sent = failed = 0
    for uid in all_user_ids():
        try:
            bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    if failed:
        log.warning(f"Stock-update broadcast for product {pid}: sent {sent}, failed {failed}")
    else:
        log.info(f"Stock-update broadcast for product {pid}: sent {sent} (group={'yes' if group_posted else 'no'})")
    return (group_posted, sent, failed)


def _category_update_message(fid):
    """B&W new-category message (HTML) + Browse Shop keyboard.

    Same clean shape as the stock-update message: ⬩➤ category name,
    divider, then ⬩ lines. For a sub-category the full path
    (Top › Sub) is shown; for a top-level category the name alone is
    enough. Returns (text, kb) or (None, None) when the folder is
    gone."""
    row = get_folder_by_id(fid)
    if not row:
        return None, None
    name = (row["name"] or "").strip()
    path = folder_path_str(fid)
    lines = [
        f"⬩➤ <b>{safe_html(name)}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "⬩ <b>New Category Added</b>",
    ]
    if path and path != name:
        lines.append(f"⬩ <b>Path:</b> <code>{safe_html(path)}</code>")
    text = "\n".join(lines)
    uname = BOT_USERNAME or "ZENBIO_PRO_AI"
    kb = types.InlineKeyboardMarkup()
    kb.add(StyledInlineButton(text="Browse Shop", style="primary", url=f"https://t.me/{uname}"))
    return text, kb


def announce_new_category(fid):
    """Automatic new-category announcement.

    When a new category (top-level or sub-category) is created, do BOTH
    automatically:
      1. Post the new-category message to the registered announcement
         group (silent no-op when no group is linked).
      2. Send the SAME message to ALL bot users.
    Returns (group_posted, sent, failed). Never raises: every send is
    guarded, so a failed post/broadcast can never break category
    creation."""
    text, kb = _category_update_message(fid)
    if text is None:
        return (False, 0, 0)
    group_posted = False
    gid = get_announce_group_id()
    if gid:
        try:
            bot.send_message(gid, text, reply_markup=kb, parse_mode="HTML")
            group_posted = True
        except Exception as e:
            log.warning(f"New-category group post failed for group {gid}: {e}")
    sent = failed = 0
    for uid in all_user_ids():
        try:
            bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    if failed:
        log.warning(f"New-category broadcast for folder {fid}: sent {sent}, failed {failed}")
    else:
        log.info(f"New-category broadcast for folder {fid}: sent {sent} (group={'yes' if group_posted else 'no'})")
    return (group_posted, sent, failed)


@bot.my_chat_member_handler()
def on_bot_chat_member(update):
    """Auto-register the announcement group: my_chat_member fires only for
    the bot's own membership changes. First group added wins; if the bot is
    removed/kicked from the registered group, the registration is cleared.
    (Polling uses no allowed_updates filter, so these updates arrive.)"""
    try:
        chat = update.chat
        if chat.type not in ("group", "supergroup"):
            return
        new_status = update.new_chat_member.status
        if new_status in ("member", "administrator"):
            if get_announce_group_id() is None:
                set_announce_group_id(chat.id)
                log.info(f"Announcement group registered: {chat.id} ({chat.title})")
        elif new_status in ("left", "kicked"):
            if get_announce_group_id() == chat.id:
                set_announce_group_id("")
                log.info(f"Announcement group cleared (bot removed): {chat.id}")
    except Exception as e:
        log.warning(f"my_chat_member handler error: {e}")


@bot.message_handler(commands=["linkgroup"])
def on_link_group(message):
    """Admin-only: register THIS group as the announcement / force-join
    group. Needed after a fresh deploy (empty DB) when the bot was
    already in the group, so my_chat_member never fires and the
    force-join check cannot approve anyone."""
    try:
        if message.from_user.id != ADMIN_ID:
            return
        if message.chat.type not in ("group", "supergroup"):
            bot.reply_to(message, "Send /linkgroup inside the group.")
            return
        set_announce_group_id(message.chat.id)
        log.info(f"Announcement group linked by admin: {message.chat.id} ({message.chat.title})")
        bot.reply_to(message, "Group linked. Force-join check is active for this group.")
    except Exception as e:
        log.warning(f"linkgroup handler error: {e}")


def _create_addprod_product(chat_id, data, reply_to=None):
    """Insert the wizard product and announce it. Called from the wizard
    finish step (real user message) and from the MANUAL type-picker callback
    (no user message — call.message.from_user is the bot there)."""
    # No API-ID step any more (spec): new products are local, AUTO or MANUAL.
    dtype = data.get("dtype", "auto")
    _folder = data.get("folder")
    if _folder:
        ensure_folder_exists(_folder)
    with db() as con:
        cur = con.execute(
            """INSERT INTO products(
                title, info_text, price, cost_price, api_product_id, api_base_price, custom_markup,
                is_home, folder_name, stock_display, stock_int, delivery_type, active
            ) VALUES(?,?,?,?,NULL,NULL,0.0,0,?,?,?, ?,1)""",
            (data["title"], data["info_text"], data["price"], data.get("cost_price"), _folder, str(data.get("stock", 0)), data.get("stock", 0), dtype)
        )
        pid = cur.lastrowid
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    _flow_end()
    pieces = data.get("pieces") or []
    if pieces:
        add_stock_pieces(pid, pieces)
    # Announce the new product to the group (AUTO: Added = initial pieces;
    # MANUAL: price + type only, no stock lines). Silent if no group linked.
    # SHARED products announce later, after the file is attached, so the
    # stock line shows the buyer count instead of 0.
    if (data.get("stock_mode") != "shared"):
        announce_product(pid, added=data.get("stock", 0) if dtype == "auto" else None)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        sbtn("✙ Add Stock", style="success", callback_data=f"adm:stock_mgr:{pid}"),
        sbtn("✿ Put Directly on Shop Home", callback_data=f"adm:toggle_home:{pid}", style="success"),
        sbtn("✄ Edit Product", callback_data=f"adm:edit:{pid}", style="success"),
        sbtn("Back to Admin Panel", callback_data="adm:back_edit", style="success"),
    )
    if (data.get("stock_mode") == "shared"):
        _stock_line = f"✙ <b>স্টক:</b> Shared × <code>{data.get('stock', 0)}</code> buyers\n"
    else:
        _stock_line = f"✙ <b>স্টক:</b> <code>{data.get('stock', 0)}</code> পিস\n"
    _text = (
        f"✪ <b>নতুন প্রোডাক্ট যুক্ত হয়েছে!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"✿ <b>নাম:</b> {safe_html(data['title'])}\n"
        f"🃜 <b>দাম:</b> <code>${data['price']:.2f} USDT</code>\n"
        f"✙ <b>ধরন:</b> <code>{dtype.upper()}</code>\n"
        f"{_stock_line}"
        f"✿ <b>ক্যাটাগরি:</b> {safe_html(product_path_str(get_product(pid)))}"
    )
    if reply_to is not None:
        bot.reply_to(reply_to, _text, reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, _text, reply_markup=kb, parse_mode="HTML")
    return pid

# ---------------- OTHER ADMIN STEP HANDLERS ----------------
def custom_global_markup_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        new_mk = max(0.0, round(float(message.text.strip()), 2))
        set_setting("global_markup", f"{new_mk:.2f}")
        cnt = recalculate_all_global_markup_prices(new_mk)
        bot.reply_to(message, f"✪ Global Markup set to +${new_mk:.2f} ({cnt} products updated)!", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "𓏴 Invalid amount.", reply_markup=admin_kb())

def set_config_key_step(message, key):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    set_setting(key, (message.text or "").strip())
    bot.reply_to(message, f"✪ <code>{safe_html(key)}</code> updated &amp; synced!", reply_markup=admin_kb())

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
        bot.reply_to(message, f"✪ User <code>{target_uid}</code> balance: <code>${new_b:.2f} USDT</code>", reply_markup=admin_kb())
    except Exception:
        bot.reply_to(message, "𓏴 Format: <code>UserID | +5</code>", reply_markup=admin_kb())

def admin_msg_uid_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    try:
        target_uid = int(message.text.strip())
        bot.reply_to(message, f"✪ Send message for User <code>{target_uid}</code>:")
        bot.register_next_step_handler_by_chat_id(message.chat.id, admin_to_user_step, target_uid)
    except Exception:
        bot.reply_to(message, "𓏴 Invalid ID.", reply_markup=admin_kb())

def edit_price_step(message, pid, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    try:
        new_p = round(float(message.text.strip()), 2)
        p = get_product(pid)
        api_b = float(p["api_base_price"]) if p and p["api_base_price"] is not None else new_p
        with db() as con:
            con.execute("UPDATE products SET price=?, custom_markup=? WHERE id=?", (new_p, round(new_p - api_b, 4), pid))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        _flow_end()
        bot.reply_to(message, f"✪ Price updated to <code>${new_p:.2f}</code>!", reply_markup=admin_kb())
    except Exception:
        _flow_end()
        bot.reply_to(message, "𓏴 Invalid price.", reply_markup=admin_kb())

def edit_cost_step(message, pid, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    try:
        c = round(float(message.text.strip()), 2)
        with db() as con:
            con.execute("UPDATE products SET cost_price=? WHERE id=?", (c if c > 0 else None, pid))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        _flow_end()
        bot.reply_to(message, f"✪ Cost updated to <code>${c:.2f}</code>!" if c > 0 else "✪ Cost cleared!", reply_markup=admin_kb())
    except Exception:
        _flow_end()
        bot.reply_to(message, "𓏴 Invalid cost.", reply_markup=admin_kb())

def edit_extra_text_step(message, pid, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    txt = (message.text or "").strip()
    if txt == "/clear":
        txt = ""
    with db() as con:
        con.execute("UPDATE products SET extra_text=? WHERE id=?", (txt or None, pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    _flow_end()
    bot.reply_to(message, "✪ Extra text updated!" if txt else "✪ Extra text cleared!", reply_markup=admin_kb())

def edit_stock_step(message, pid, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    _p = get_product(pid)
    if _p and is_shared_product(_p):
        _flow_end()
        return bot.reply_to(message, "✄ Shared product — the buyer count is set from the Shared File option, not here.", reply_markup=admin_kb())
    try:
        stk = max(0, int(message.text.strip()))
        with db() as con:
            con.execute("UPDATE products SET stock_int=?, stock_display=? WHERE id=?", (stk, str(stk), pid))
            con.commit()
        supabase_sync_row_by_pk("products", "id", pid)
        if stk > 0:
            clear_stock_out_alert(pid)
        _flow_end()
        bot.reply_to(message, f"✪ Stock set to <code>{stk}</code>!", reply_markup=admin_kb())
    except Exception:
        _flow_end()
        bot.reply_to(message, "𓏴 Invalid integer.", reply_markup=admin_kb())

def edit_api_id_step(message, pid, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    val = (message.text or "").strip()
    if val.lower() == "none":
        val = None
    with db() as con:
        con.execute("UPDATE products SET api_product_id=? WHERE id=?", (val, pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    _flow_end()
    bot.reply_to(message, "✪ API Product ID updated!", reply_markup=admin_kb())

def edit_field(message, pid, field, token=None):
    if message.from_user.id != ADMIN_ID or not _flow_ok("edit_flow", token):
        return
    if message.text and message.text.strip() == "/cancel":
        _flow_end()
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    if field == "title":
        val = clean_product_title(message.text)
    else:
        p = get_product(pid)
        p_title = clean_product_title(p["title"]) if p else "Product"
        val = f"✿ <b>{safe_html(p_title)}</b>\n━━━━━━━━━━━━━━━━━━━━\n\n✄ {safe_html((message.text or '').strip())}"
    with db() as con:
        con.execute(f"UPDATE products SET {field}=? WHERE id=?", (val, pid))
        con.commit()
    supabase_sync_row_by_pk("products", "id", pid)
    _flow_end()
    bot.reply_to(message, "✪ Updated &amp; synced!", reply_markup=admin_kb())

def broadcast_all_step(message):
    if message.from_user.id != ADMIN_ID:
        return
    if message.text and message.text.strip() == "/cancel":
        return bot.reply_to(message, "𓏴 Cancelled.", reply_markup=admin_kb())
    ok = fail = 0
    for uid in all_user_ids():
        try:
            bot.copy_message(uid, message.chat.id, message.message_id)
            ok += 1
        except Exception:
            fail += 1
    bot.reply_to(message, f"✪ Broadcast Done! Sent: {ok} | Failed: {fail}", reply_markup=admin_kb())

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

def supabase_pull_new_products():
    """Pull products created in Supabase (e.g. added from the HTML admin
    panel) that are missing locally. INSERT-ONLY: a cloud row never
    overwrites a local product. Runs every 60s, so an HTML-added product
    appears in /shop within a minute, no bot restart needed.
    Returns the number of products added."""
    if not supabase_is_configured():
        return 0
    try:
        rows = supabase_fetch_all_rows("products")
    except Exception as e:
        log.warning(f"Supabase product pull failed: {e}")
        return 0
    if not rows:
        return 0
    added = 0
    try:
        with db() as con:
            local_cols = {r["name"] for r in con.execute("PRAGMA table_info(products)").fetchall()}
            local_ids = {r[0] for r in con.execute("SELECT id FROM products").fetchall()}
            for row in rows:
                pid = row.get("id")
                if pid is None or pid in local_ids:
                    continue
                filtered = {k: v for k, v in row.items() if k in local_cols and k != "id"}
                if not filtered or not (filtered.get("title") or "").strip():
                    continue
                cols = ", ".join(["id"] + list(filtered.keys()))
                placeholders = ", ".join(["?"] * (1 + len(filtered)))
                con.execute(f"INSERT OR IGNORE INTO products ({cols}) VALUES ({placeholders})", [pid] + list(filtered.values()))
                local_ids.add(pid)
                added += 1
            if added:
                con.commit()
    except Exception as e:
        log.warning(f"Supabase product pull insert failed: {e}")
        return 0
    if added:
        log.info(f"Supabase product pull: {added} new product(s) added from the HTML panel")
    return added


def periodic_supabase_sync_60s():
    try:
        if supabase_is_configured():
            supabase_push_all()
            # Pull products added from the HTML admin panel (insert-only).
            supabase_pull_new_products()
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
    scheduler.add_job(periodic_surokkha_poll, "interval", seconds=SUROKKHA_POLL_INTERVAL_S, max_instances=1, coalesce=True)
    scheduler.add_job(periodic_binance_poll, "interval", seconds=BINANCE_POLL_INTERVAL_S, max_instances=1, coalesce=True)
    scheduler.start()

    log.info("Bot started. Polling...")
    bot.infinity_polling(skip_pending=True, timeout=30)

if __name__ == "__main__":
    main()
