import time
from datetime import datetime

import requests
from supabase import create_client, Client
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# ========== КОНФИГ ==========
BOT_TOKEN = "YOUR_BOT_TOKEN"  # ВСТАВЬ ТОКЕН ОТ @BOTFATHER
CRYPTO_BOT_TOKEN = "570547:AAZxikdnS16Ym0z0Rueg0YoR0R5AMjKv1YL"
ADMIN_ID = 8393664950

# Supabase (твой проект)
SUPABASE_URL = "https://YOUR_PROJECT.supabase.co"  # ВСТАВЬ СВОЙ URL (без https:// в начале? добавь)
SUPABASE_KEY = "sb_publishable_6UNAx3HGSbrn2KTZ5Qb5uA_iTqKQq4p"
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

PRICES = {
    "1day": {"label": "1 день", "usd": 1, "days": 1},
    "7days": {"label": "7 дней", "usd": 5, "days": 7},
    "1month": {"label": "1 месяц", "usd": 10, "days": 30},
    "1year": {"label": "1 год", "usd": 15, "days": 365},
    "forever": {"label": "Навсегда", "usd": 40, "days": 36500}
}

# ========== РАБОТА С БАЗОЙ ==========
def get_user(user_id):
    try:
        result = supabase.table("users").select("*").eq("user_id", str(user_id)).execute()
        return result.data[0] if result.data else None
    except Exception as e:
        print("DB error:", e)
        return None

def get_subscription(user_id):
    user = get_user(user_id)
    if not user:
        return None
    if user.get("banned"):
        return "banned"
    exp = user.get("expires", 0)
    if exp == 0:
        return None
    if exp == float('inf') or exp > 10**12:
        return "forever"
    if time.time() < exp:
        days_left = int((exp - time.time()) // 86400)
        return f"активна до {datetime.fromtimestamp(exp).strftime('%d.%m.%Y')} ({days_left} дн.)"
    return None

def activate_subscription(user_id, days):
    uid = str(user_id)
    existing = get_user(uid)
    current_exp = existing.get("expires", 0) if existing else 0
    
    if days == 36500:
        new_exp = float('inf')
    else:
        new_exp = max(time.time(), current_exp) + days * 86400
    
    data = {"user_id": uid, "expires": new_exp, "banned": False}
    
    if existing:
        supabase.table("users").update(data).eq("user_id", uid).execute()
    else:
        supabase.table("users").insert(data).execute()

def ban_user(user_id):
    supabase.table("users").update({"banned": True}).eq("user_id", str(user_id)).execute()

def unban_user(user_id):
    supabase.table("users").update({"banned": False}).eq("user_id", str(user_id)).execute()

def add_report(from_user, username, target):
    result = supabase.table("reports").insert({
        "from_user": str(from_user),
        "username": username or "none",
        "target": target
    }).execute()
    # получаем ID новой жалобы
    res = supabase.table("reports").select("id").order("id", desc=True).limit(1).execute()
    return res.data[0]["id"] if res.data else 0

def get_reports(limit=20):
    result = supabase.table("reports").select("*").order("report_time", desc=True).limit(limit).execute()
    return result.data

def get_stats():
    total = supabase.table("users").select("count", count="exact").execute()
    banned = supabase.table("users").select("count", count="exact").eq("banned", True).execute()
    now = time.time()
    active = supabase.table("users").select("count", count="exact").gt("expires", now).execute()
    return total.count, banned.count, active.count

# ========== CRYPTOBOT ==========
def create_crypto_check(amount_usd, user_id, days):
    url = "https://pay.crypt.bot/api/createInvoice"
    headers = {"Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN}
    payload = {
        "asset": "USDT",
        "amount": str(amount_usd),
        "description": f"Подписка {days} дней"
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        if resp.status_code == 200 and resp.json().get("ok"):
            return resp.json()["result"]["pay_url"]
    except:
        pass
    return None

# ========== КЛАВИАТУРЫ ==========
def main_menu():
    kb = [
        [InlineKeyboardButton("👤 Профиль", callback_data="profile")],
        [InlineKeyboardButton("💎 Купить", callback_data="buy")],
        [InlineKeyboardButton("❄️ Freezer", callback_data="freezer")]
    ]
    return InlineKeyboardMarkup(kb)

def buy_menu():
    kb = []
    for k, v in PRICES.items():
        kb.append([InlineKeyboardButton(f"{v['label']} — {v['usd']}$", callback_data=f"buy_{k}")])
    kb.append([InlineKeyboardButton("🔙 Назад", callback_data="menu")])
    return InlineKeyboardMarkup(kb)

def pay_menu(plan_key, days, usd):
    kb = [
        [InlineKeyboardButton("⭐ Stars", callback_data=f"stars_{plan_key}")],
        [InlineKeyboardButton("💸 CryptoBot", callback_data=f"crypto_{plan_key}")],
        [InlineKeyboardButton("🔙 Назад", callback_data="buy")]
    ]
    return InlineKeyboardMarkup(kb)

# ========== ХЕНДЛЕРЫ ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if get_subscription(user_id) == "banned":
        await update.message.reply_text("🚫 Доступ закрыт.")
        return
    await update.message.reply_text("Добро пожаловать.", reply_markup=main_menu())

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id

    if get_subscription(user_id) == "banned":
        await query.edit_message_text("🚫 Доступ закрыт.")
        return

    if data == "profile":
        sub = get_subscription(user_id)
        if not sub:
            text = "❌ Нет подписки"
        elif sub == "forever":
            text = "👑 Подписка: НАВСЕГДА"
        else:
            text = f"✅ {sub}"
        await query.edit_message_text(text, reply_markup=main_menu())

    elif data == "buy":
        await query.edit_message_text("Выбери тариф:", reply_markup=buy_menu())

    elif data == "menu":
        await query.edit_message_text("Главное меню:", reply_markup=main_menu())

    elif data.startswith("buy_"):
        plan_key = data[4:]
        plan = PRICES[plan_key]
        context.user_data["plan"] = plan_key
        await query.edit_message_text(
            f"{plan['label']} — {plan['usd']}$\nСпособ оплаты:",
            reply_markup=pay_menu(plan_key, plan['days'], plan['usd'])
        )

    elif data.startswith("stars_"):
        plan_key = data[6:]
        plan = PRICES[plan_key]
        activate_subscription(user_id, plan['days'])
        await query.edit_message_text(f"✅ Активировано: {plan['label']}", reply_markup=main_menu())

    elif data.startswith("crypto_"):
        plan_key = data[7:]
        plan = PRICES[plan_key]
        url = create_crypto_check(plan['usd'], user_id, plan['days'])
        if url:
            await query.edit_message_text(f"💸 Оплати {plan['usd']}$ USDT:\n{url}\n\nПосле оплаты подписка активируется вручную (напиши админу).", reply_markup=main_menu())
        else:
            await query.edit_message_text("❌ Ошибка создания чека", reply_markup=main_menu())

    elif data == "freezer":
        await query.edit_message_text("Введи @username бота:")
        context.user_data["waiting_freezer"] = True

async def freezer_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("waiting_freezer"):
        return
    target = update.message.text.strip()
    user_id = update.effective_user.id
    username = update.effective_user.username
    
    report_id = add_report(user_id, username, target)
    
    await context.bot.send_message(
        ADMIN_ID,
        f"❄️ FREEZER #{report_id}\nОт: {user_id} (@{username or 'нет'})\nЦель: {target}"
    )
    await update.message.reply_text("Лог отправлен на отработку.")
    context.user_data["waiting_freezer"] = False

# ========== АДМИН ПАНЕЛЬ ==========
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    
    args = context.args
    if not args:
        await update.message.reply_text(
            "🔐 Админ панель:\n"
            "/admin67pr ban <id>\n"
            "/admin67pr unban <id>\n"
            "/admin67pr reports\n"
            "/admin67pr stats"
        )
        return

    cmd = args[0].lower()
    
    if cmd == "ban" and len(args) > 1:
        ban_user(args[1])
        await update.message.reply_text(f"✅ Забанен {args[1]}")
    
    elif cmd == "unban" and len(args) > 1:
        unban_user(args[1])
        await update.message.reply_text(f"✅ Разбанен {args[1]}")
    
    elif cmd == "reports":
        reports = get_reports(20)
        if not reports:
            await update.message.reply_text("Жалоб нет")
        else:
            text = "📋 Последние жалобы:\n\n"
            for r in reports[:10]:
                text += f"#{r['id']} | {r['report_time'][:16]}\nОт: {r['from_user']}\nЦель: {r['target']}\n\n"
            await update.message.reply_text(text[:4000])
    
    elif cmd == "stats":
        total, banned, active = get_stats()
        await update.message.reply_text(
            f"📊 Статистика:\n"
            f"👥 Всего: {total}\n"
            f"✅ Активных: {active}\n"
            f"🚫 Забанено: {banned}"
        )

# ========== ЗАПУСК ==========
def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, freezer_text))
    app.add_handler(CommandHandler("admin67pr", admin_panel))
    
    print("✅ Бот запущен")
    app.run_polling()

if __name__ == "__main__":
    main()