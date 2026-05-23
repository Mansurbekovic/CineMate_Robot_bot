#!/usr/bin/env python3
import logging
import asyncio
import os
import json
import hashlib
import time
import re
import urllib.request
import urllib.parse
import urllib.error
import functools
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from typing import Optional
from pathlib import Path

# Logging sozlamalari (Tepaga tartib bilan ko'chirildi)
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
    handlers=[logging.StreamHandler()],
)
log = logging.getLogger("CineMate")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InlineQueryResultPhoto,
    InputTextMessageContent,
    BotCommand,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    InlineQueryHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode, ChatAction
from telegram.error import TelegramError, BadRequest, RetryAfter
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from dotenv import load_dotenv

# .env faylini yuklash (lokal uchun, Render'da environment variables ishlatiladi)
env_path = Path(__file__).parent / ".env"
if not env_path.exists():
    env_path = Path(__file__).parent.parent / "config" / ".env"
load_dotenv(env_path)

# O'zgaruvchilarni sozlash va ko'rinmas xato simvollarni tozalash
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")
PORT = int(os.getenv("PORT", 10000))
DATABASE_URL = os.getenv("DATABASE_URL", "")
ADMIN_IDS_RAW = os.getenv("ADMIN_IDS", "")
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", 30))
RATE_LIMIT_WIN = int(os.getenv("RATE_LIMIT_WINDOW", 60))
CACHE_TTL = int(os.getenv("CACHE_TTL", 300))
MAX_SEARCH_LEN = 100
MAX_PAGE = 10
TMDB_TIMEOUT = 12
INLINE_CACHE = 300
BOT_VERSION = "2.0.0"

ADMIN_IDS: set[int] = set()
for _aid in ADMIN_IDS_RAW.split(","):
    _aid = _aid.strip()
    if _aid.isdigit():
        ADMIN_IDS.add(int(_aid))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi")
if not TMDB_API_KEY:
    raise RuntimeError("TMDB_API_KEY topilmadi")

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/w500"
TMDB_ORIG = "https://image.tmdb.org/t/p/original"
TMDB_W342 = "https://image.tmdb.org/t/p/w342"
TEXTS = {
    "uz": {
        "welcome": (
            "🎬 *CineMate Robot*'ga xush kelibsiz, {name}!\n\n"
            "Men sizga istalgan kino, serial yoki animeni topib beraman.\n"
            "AI yordamida tavsiya ham olishingiz mumkin!\n\n"
            "🌐 *Tilni tanlang:*"
        ),
        "lang_set":         "✅ Til o'rnatildi: 🇺🇿 O'zbek",
        "main_menu":        "🎬 *Asosiy menyu*\n\nKino nomini yozing yoki quyidagi tugmalar:",
        "trending":         "🔥 *Haftalik Trendlar*\n\n",
        "top_rated":        "⭐ *Eng baholangan kinolar*\n\n",
        "now_playing":      "🎬 *Hozir kinoteatrlarda*\n\n",
        "popular_tv":       "📺 *Mashhur seriallar*\n\n",
        "top10":            "📊 *Top 10 — {date}*\n\n",
        "upcoming":         "🗓 *Tez orada chiqqanlar*\n\n",
        "anime":            "🎌 *Mashhur Anime*\n\n",
        "searching":        "🔍 *{q}* qidirilmoqda...",
        "no_results":       "😔 *{q}* bo'yicha hech narsa topilmadi.\nBoshqa nom bilan urinib ko'ring.",
        "results_title":    "🔍 *'{q}'* — {count:,} ta natija:\n\n",
        "help": (
            "📖 *CineMate — Yordam*\n\n"
            "🔍 Kino nomini to'g'ridan-to'g'ri yozing\n"
            "⚡ Inline: `@CineMate_Robot nom`\n\n"
            "📌 *Buyruqlar:*\n"
            "/start — Bosh menyu\n"
            "/trending — Haftalik trendlar\n"
            "/top — Eng baholangan\n"
            "/new — Kinolarda hozir\n"
            "/series — Seriallar\n"
            "/anime — Animeler\n"
            "/upcoming — Tez orada\n"
            "/top10 — Top 10\n"
            "/watchlist — Ko'rish ro'yxati\n"
            "/favorites — Sevimlilar\n"
            "/history — Qidiruv tarixi\n"
            "/stats — Statistika\n"
            "/lang — Tilni o'zgartirish\n"
            "/help — Yordam\n\n"
            "💡 *Maslahat:* Filmning inglizcha nomini yozsangiz, aniqroq natija chiqadi."
        ),
        "unknown":          "🤔 Tushunmadim. Kino nomini yozing yoki /help",
        "loading":          "⏳ Yuklanmoqda...",
        "not_found":        "😔 Ma'lumot topilmadi.",
        "genres_title":     "🎭 *Janr tanlang:*",
        "search_hint":      "🔍 *Qidirish*\n\nKino nomini yozing:\n\n`Inception`, `Breaking Bad`, `Naruto`",
        "btn_trends":       "🔥 Trendlar",
        "btn_top":          "⭐ Top Rated",
        "btn_cinemas":      "🎬 Kinolarda",
        "btn_series":       "📺 Seriallar",
        "btn_genres":       "🎭 Janrlar",
        "btn_search":       "🔍 Qidirish",
        "btn_top10":        "📊 Top 10",
        "btn_help":         "ℹ️ Yordam",
        "btn_back":         "🔙 Orqaga",
        "btn_home":         "🏠 Asosiy",
        "btn_lang":         "🌐 Til",
        "btn_prev":         "◀️ Oldingi",
        "btn_next":         "Keyingi ▶️",
        "btn_similar":      "🎞 O'xshashlar",
        "btn_watchlist":    "📋 Ko'rish ro'yxati",
        "btn_favorites":    "❤️ Sevimlilar",
        "btn_upcoming":     "🗓 Tez orada",
        "btn_anime":        "🎌 Anime",
        "btn_add_wl":       "➕ Ko'rish ro'yxatiga",
        "btn_add_fav":      "❤️ Sevimlilariga",
        "btn_remove_wl":    "➖ Ro'yxatdan chiqarish",
        "btn_remove_fav":   "💔 Sevimlilardan chiqarish",
        "btn_ai_rec":       "🤖 AI Tavsiya",
        "btn_person":       "👤 Rejissyor/Aktyor",
        "btn_cast":         "🎭 To'liq kast",
        "btn_reviews":      "💬 Sharhlar",
        "btn_collection":   "📁 Kolleksiya",
        "btn_admin":        "⚙️ Admin panel",
        "trailer":          "🎬 *Trailer:*",
        "region":           "uz",
        "tmdb_lang":        "uz-UZ",
        "ai_system": (
            "Siz CineMate botining kino ekspertisiz. "
            "Foydalanuvchiga har doim o'zbek tilida, samimiy va professional javob bering. "
            "Kino tavsiya qilganda nomni qavsda ko'rsating: (Inception). "
            "Har bir tavsiyani qisqacha tushuntirib bering. "
            "Maksimal 5 ta kino tavsiya qiling."
        ),
        "ai_off":           "🤖 AI hozirda o'chirilgan.",
        "ai_thinking":      "🤔 AI o'ylayapman...",
        "ai_error":         "Kechirasiz, AI javob berishda muammo bo'ldi.",
        "ai_prompt":        "🤖 *AI Tavsiya*\n\nNima ko'rmoqchisiz? (janr, kayfiyat, aktyor):",
        "page":             "{page}-sahifa",
        "seasons":          "\n📅 *Fasllar:* {s} | Epizodlar: {e}",
        "runtime":          "⏱ *Davomiyligi:* {r} daqiqa",
        "budget":           "\n💰 *Byudjet:* ${b:,}",
        "revenue":          "\n💵 *Daromad:* ${r:,}",
        "director":         "🎥 *Rejissyor:*",
        "actors":           "🌟 *Aktyorlar:*",
        "genre_label":      "🎭 *Janr:*",
        "year_label":       "📅 *Yil:*",
        "country_label":    "🌍 *Mamlakat:*",
        "status_label":     "📌 *Status:*",
        "unknown_title":    "Noma'lum",
        "no_overview":      "Tavsif mavjud emas.",
        "votes":            "{v:,} ovoz",
        "added_wl":         "✅ Ko'rish ro'yxatiga qo'shildi!",
        "removed_wl":       "✅ Ro'yxatdan chiqarildi!",
        "added_fav":        "❤️ Sevimlilariga qo'shildi!",
        "removed_fav":      "💔 Sevimlilardan chiqarildi!",
        "watchlist_empty":  "📋 Ko'rish ro'yxatingiz bo'sh.\n\nFilm sahifasida ➕ tugmasini bosing.",
        "favorites_empty":  "❤️ Sevimlilar ro'yxatingiz bo'sh.\n\nFilm sahifasida ❤️ tugmasini bosing.",
        "history_empty":    "🔍 Qidiruv tarixi bo'sh.",
        "history_title":    "🕐 *So'nggi qidiruvlar:*\n\n",
        "stats_title":      "📊 *Sizning statistikangiz:*\n\n",
        "stats_searches":   "🔍 Qidiruvlar: *{n}*",
        "stats_watchlist":  "📋 Ko'rish ro'yxati: *{n}* ta",
        "stats_favorites":  "❤️ Sevimlilar: *{n}* ta",
        "stats_joined":     "📅 Qo'shilgan: *{d}*",
        "admin_title":      "⚙️ *Admin Panel*\n\n",
        "admin_users":      "👥 Foydalanuvchilar: *{n}*",
        "admin_searches":   "🔍 Bugungi qidiruvlar: *{n}*",
        "admin_broadcast":  "📢 Xabar yuborish",
        "no_permission":    "❌ Ruxsat yo'q.",
        "rate_limited":     "⏳ Iltimos, biroz kuting. Juda ko'p so'rov yubordingiz.",
        "person_movies":    "🎬 *{name}* filmlari:\n\n",
        "person_tv":        "📺 *{name}* seriallari:\n\n",
        "collection_title": "📁 *{name}*\n\n",
        "similar_title":    "🎞 *O'xshash filmlar:*\n\n",
        "cast_title":       "🎭 *To'liq kast:*\n\n",
        "review_title":     "💬 *Sharhlar:*\n\n",
        "no_reviews":       "😔 Sharhlar topilmadi.",
        "no_collection":    "😔 Kolleksiya topilmadi.",
        "broadcast_sent":   "✅ Xabar {n} ta foydalanuvchiga yuborildi.",
        "broadcast_prompt": "📢 Yubormoqchi bo'lgan xabarni yozing:",
        "cancelled":        "❌ Bekor qilindi.",
        "confirm_broadcast":"⚠️ {n} ta foydalanuvchiga xabar yuborasizmi?",
        "btn_confirm":      "✅ Ha, yuborish",
        "btn_cancel":       "❌ Bekor",
        "discover_title":   "🎲 *Tasodifiy kino:*\n\n",
        "btn_discover":     "🎲 Tasodifiy",
        "popularity_label": "📈 *Mashhurlik:*",
        "original_lang":    "🗣 *Asl til:*",
        "tagline_label":    "💬 *Tagline:*",
        "networks_label":   "📡 *Tarmoqlar:*",
        "next_episode":     "📺 *Keyingi epizod:*",
        "last_episode":     "🎬 *Oxirgi epizod:*",
    },
    "ru": {
        "welcome": (
            "🎬 Добро пожаловать в *CineMate Robot*, {name}!\n\n"
            "Я найду любой фильм, сериал или аниме.\n"
            "AI поможет с рекомендациями!\n\n"
            "🌐 *Выберите язык:*"
        ),
        "lang_set":         "✅ Язык установлен: 🇷🇺 Русский",
        "main_menu":        "🎬 *Главное меню*\n\nНапишите название или используйте кнопки:",
        "trending":         "🔥 *Еженедельные тренды*\n\n",
        "top_rated":        "⭐ *Топ рейтинга*\n\n",
        "now_playing":      "🎬 *Сейчас в кино*\n\n",
        "popular_tv":       "📺 *Популярные сериалы*\n\n",
        "top10":            "📊 *Топ 10 — {date}*\n\n",
        "upcoming":         "🗓 *Скоро в кино*\n\n",
        "anime":            "🎌 *Популярное аниме*\n\n",
        "searching":        "🔍 Ищем *{q}*...",
        "no_results":       "😔 По запросу *{q}* ничего не найдено.\nПопробуйте другое название.",
        "results_title":    "🔍 *'{q}'* — {count:,} результатов:\n\n",
        "help": (
            "📖 *CineMate — Справка*\n\n"
            "🔍 Напишите название фильма прямо\n"
            "⚡ Инлайн: `@CineMate_Robot название`\n\n"
            "📌 *Команды:*\n"
            "/start — Главное меню\n"
            "/trending — Тренды недели\n"
            "/top — Топ рейтинга\n"
            "/new — Сейчас в кино\n"
            "/series — Сериалы\n"
            "/anime — Аниме\n"
            "/upcoming — Скоро в кино\n"
            "/top10 — Топ 10\n"
            "/watchlist — Список просмотра\n"
            "/favorites — Избранное\n"
            "/history — История поиска\n"
            "/stats — Статистика\n"
            "/lang — Сменить язык\n"
            "/help — Справка\n\n"
            "💡 *Совет:* Название на английском даёт более точные результаты."
        ),
        "unknown":          "🤔 Не понял. Напишите название или /help",
        "loading":          "⏳ Загружаю...",
        "not_found":        "😔 Информация не найдена.",
        "genres_title":     "🎭 *Выберите жанр:*",
        "search_hint":      "🔍 *Поиск*\n\nНапишите название:\n\n`Inception`, `Breaking Bad`, `Naruto`",
        "btn_trends":       "🔥 Тренды",
        "btn_top":          "⭐ Топ рейтинга",
        "btn_cinemas":      "🎬 В кино",
        "btn_series":       "📺 Сериалы",
        "btn_genres":       "🎭 Жанры",
        "btn_search":       "🔍 Поиск",
        "btn_top10":        "📊 Топ 10",
        "btn_help":         "ℹ️ Справка",
        "btn_back":         "🔙 Назад",
        "btn_home":         "🏠 Главная",
        "btn_lang":         "🌐 Язык",
        "btn_prev":         "◀️ Назад",
        "btn_next":         "Вперёд ▶️",
        "btn_similar":      "🎞 Похожие",
        "btn_watchlist":    "📋 Список просмотра",
        "btn_favorites":    "❤️ Избранное",
        "btn_upcoming":     "🗓 Скоро",
        "btn_anime":        "🎌 Аниме",
        "btn_add_wl":       "➕ В список просмотра",
        "btn_add_fav":      "❤️ В избранное",
        "btn_remove_wl":    "➖ Убрать из списка",
        "btn_remove_fav":   "💔 Убрать из избранного",
        "btn_ai_rec":       "🤖 AI Рекомендации",
        "btn_person":       "👤 Режиссёр/Актёр",
        "btn_cast":         "🎭 Полный каст",
        "btn_reviews":      "💬 Рецензии",
        "btn_collection":   "📁 Коллекция",
        "btn_admin":        "⚙️ Админ панель",
        "trailer":          "🎬 *Трейлер:*",
        "region":           "RU",
        "tmdb_lang":        "ru-RU",
        "ai_system": (
            "Ты эксперт по кино в боте CineMate. "
            "Отвечай всегда на русском языке, дружелюбно и профессионально. "
            "При рекомендации фильма указывай название в скобках: (Inception). "
            "Кратко объясняй каждую рекомендацию. "
            "Рекомендуй максимум 5 фильмов."
        ),
        "ai_off":           "🤖 AI временно отключён.",
        "ai_thinking":      "🤔 AI думает...",
        "ai_error":         "Извините, возникла проблема с AI ответом.",
        "ai_prompt":        "🤖 *AI Рекомендации*\n\nЧто хотите посмотреть? (жанр, настроение, актёр):",
        "page":             "Страница {page}",
        "seasons":          "\n📅 *Сезонов:* {s} | Эпизодов: {e}",
        "runtime":          "⏱ *Продолжительность:* {r} мин",
        "budget":           "\n💰 *Бюджет:* ${b:,}",
        "revenue":          "\n💵 *Сборы:* ${r:,}",
        "director":         "🎥 *Режиссёр:*",
        "actors":           "🌟 *Актёры:*",
        "genre_label":      "🎭 *Жанр:*",
        "year_label":       "📅 *Год:*",
        "country_label":    "🌍 *Страна:*",
        "status_label":     "📌 *Статус:*",
        "unknown_title":    "Неизвестно",
        "no_overview":      "Описание отсутствует.",
        "votes":            "{v:,} голосов",
        "added_wl":         "✅ Добавлено в список просмотра!",
        "removed_wl":       "✅ Удалено из списка!",
        "added_fav":        "❤️ Добавлено в избранное!",
        "removed_fav":      "💔 Удалено из избранного!",
        "watchlist_empty":  "📋 Список просмотра пуст.\n\nНажмите ➕ на странице фильма.",
        "favorites_empty":  "❤️ Избранное пусто.\n\nНажмите ❤️ на странице фильма.",
        "history_empty":    "🔍 История поиска пуста.",
        "history_title":    "🕐 *Последние запросы:*\n\n",
        "stats_title":      "📊 *Ваша статистика:*\n\n",
        "stats_searches":   "🔍 Поиски: *{n}*",
        "stats_watchlist":  "📋 Список просмотра: *{n}* шт.",
        "stats_favorites":  "❤️ Избранное: *{n}* шт.",
        "stats_joined":     "📅 Присоединился: *{d}*",
        "admin_title":      "⚙️ *Админ панель*\n\n",
        "admin_users":      "👥 Пользователей: *{n}*",
        "admin_searches":   "🔍 Поисков сегодня: *{n}*",
        "admin_broadcast":  "📢 Рассылка",
        "no_permission":    "❌ Нет доступа.",
        "rate_limited":     "⏳ Пожалуйста, подождите. Слишком много запросов.",
        "person_movies":    "🎬 Фильмы *{name}*:\n\n",
        "person_tv":        "📺 Сериалы *{name}*:\n\n",
        "collection_title": "📁 *{name}*\n\n",
        "similar_title":    "🎞 *Похожие фильмы:*\n\n",
        "cast_title":       "🎭 *Полный каст:*\n\n",
        "review_title":     "💬 *Рецензии:*\n\n",
        "no_reviews":       "😔 Рецензии не найдены.",
        "no_collection":    "😔 Коллекция не найдена.",
        "broadcast_sent":   "✅ Сообщение отправлено {n} пользователям.",
        "broadcast_prompt": "📢 Напишите сообщение для рассылки:",
        "cancelled":        "❌ Отменено.",
        "confirm_broadcast":"⚠️ Отправить сообщение {n} пользователям?",
        "btn_confirm":      "✅ Да, отправить",
        "btn_cancel":       "❌ Отмена",
        "discover_title":   "🎲 *Случайный фильм:*\n\n",
        "btn_discover":     "🎲 Случайный",
        "popularity_label": "📈 *Популярность:*",
        "original_lang":    "🗣 *Язык оригинала:*",
        "tagline_label":    "💬 *Слоган:*",
        "networks_label":   "📡 *Сети:*",
        "next_episode":     "📺 *Следующий эпизод:*",
        "last_episode":     "🎬 *Последний эпизод:*",
    },
    "en": {
        "welcome": (
            "🎬 Welcome to *CineMate Robot*, {name}!\n\n"
            "I'll find any movie, series or anime for you.\n"
            "AI-powered recommendations included!\n\n"
            "🌐 *Choose language:*"
        ),
        "lang_set":         "✅ Language set: 🇬🇧 English",
        "main_menu":        "🎬 *Main Menu*\n\nType a movie name or use buttons:",
        "trending":         "🔥 *Weekly Trends*\n\n",
        "top_rated":        "⭐ *Top Rated Movies*\n\n",
        "now_playing":      "🎬 *Now Playing*\n\n",
        "popular_tv":       "📺 *Popular Series*\n\n",
        "top10":            "📊 *Top 10 — {date}*\n\n",
        "upcoming":         "🗓 *Upcoming Movies*\n\n",
        "anime":            "🎌 *Popular Anime*\n\n",
        "searching":        "🔍 Searching for *{q}*...",
        "no_results":       "😔 No results for *{q}*.\nTry a different name.",
        "results_title":    "🔍 *'{q}'* — {count:,} results:\n\n",
        "help": (
            "📖 *CineMate — Help*\n\n"
            "🔍 Type a movie name directly\n"
            "⚡ Inline: `@CineMate_Robot name`\n\n"
            "📌 *Commands:*\n"
            "/start — Main menu\n"
            "/trending — Weekly trends\n"
            "/top — Top rated\n"
            "/new — Now playing\n"
            "/series — Series\n"
            "/anime — Anime\n"
            "/upcoming — Upcoming\n"
            "/top10 — Top 10\n"
            "/watchlist — Watch list\n"
            "/favorites — Favorites\n"
            "/history — Search history\n"
            "/stats — Statistics\n"
            "/lang — Change language\n"
            "/help — Help\n\n"
            "💡 *Tip:* English title gives more accurate results."
        ),
        "unknown":          "🤔 Didn't understand. Type a movie name or /help",
        "loading":          "⏳ Loading...",
        "not_found":        "😔 Not found.",
        "genres_title":     "🎭 *Choose a genre:*",
        "search_hint":      "🔍 *Search*\n\nType a movie name:\n\n`Inception`, `Breaking Bad`, `Naruto`",
        "btn_trends":       "🔥 Trends",
        "btn_top":          "⭐ Top Rated",
        "btn_cinemas":      "🎬 Now Playing",
        "btn_series":       "📺 Series",
        "btn_genres":       "🎭 Genres",
        "btn_search":       "🔍 Search",
        "btn_top10":        "📊 Top 10",
        "btn_help":         "ℹ️ Help",
        "btn_back":         "🔙 Back",
        "btn_home":         "🏠 Home",
        "btn_lang":         "🌐 Language",
        "btn_prev":         "◀️ Prev",
        "btn_next":         "Next ▶️",
        "btn_similar":      "🎞 Similar",
        "btn_watchlist":    "📋 Watch List",
        "btn_favorites":    "❤️ Favorites",
        "btn_upcoming":     "🗓 Upcoming",
        "btn_anime":        "🎌 Anime",
        "btn_add_wl":       "➕ Add to Watch List",
        "btn_add_fav":      "❤️ Add to Favorites",
        "btn_remove_wl":    "➖ Remove from List",
        "btn_remove_fav":   "💔 Remove from Favorites",
        "btn_ai_rec":       "🤖 AI Recommend",
        "btn_person":       "👤 Director/Actor",
        "btn_cast":         "🎭 Full Cast",
        "btn_reviews":      "💬 Reviews",
        "btn_collection":   "📁 Collection",
        "btn_admin":        "⚙️ Admin Panel",
        "trailer":          "🎬 *Trailer:*",
        "region":           "US",
        "tmdb_lang":        "en-US",
        "ai_system": (
            "You are a movie expert in the CineMate bot. "
            "Always respond in English, friendly and professionally. "
            "When recommending a movie, put its name in brackets: (Inception). "
            "Briefly explain each recommendation. "
            "Recommend maximum 5 movies."
        ),
        "ai_off":           "🤖 AI is temporarily disabled.",
        "ai_thinking":      "🤔 AI is thinking...",
        "ai_error":         "Sorry, there was an issue with the AI response.",
        "ai_prompt":        "🤖 *AI Recommend*\n\nWhat do you want to watch? (genre, mood, actor):",
        "page":             "Page {page}",
        "seasons":          "\n📅 *Seasons:* {s} | Episodes: {e}",
        "runtime":          "⏱ *Runtime:* {r} min",
        "budget":           "\n💰 *Budget:* ${b:,}",
        "revenue":          "\n💵 *Revenue:* ${r:,}",
        "director":         "🎥 *Director:*",
        "actors":           "🌟 *Cast:*",
        "genre_label":      "🎭 *Genre:*",
        "year_label":       "📅 *Year:*",
        "country_label":    "🌍 *Country:*",
        "status_label":     "📌 *Status:*",
        "unknown_title":    "Unknown",
        "no_overview":      "No description available.",
        "votes":            "{v:,} votes",
        "added_wl":         "✅ Added to watch list!",
        "removed_wl":       "✅ Removed from list!",
        "added_fav":        "❤️ Added to favorites!",
        "removed_fav":      "💔 Removed from favorites!",
        "watchlist_empty":  "📋 Watch list is empty.\n\nPress ➕ on a movie page.",
        "favorites_empty":  "❤️ Favorites is empty.\n\nPress ❤️ on a movie page.",
        "history_empty":    "🔍 Search history is empty.",
        "history_title":    "🕐 *Recent searches:*\n\n",
        "stats_title":      "📊 *Your stats:*\n\n",
        "stats_searches":   "🔍 Searches: *{n}*",
        "stats_watchlist":  "📋 Watch list: *{n}* items",
        "stats_favorites":  "❤️ Favorites: *{n}* items",
        "stats_joined":     "📅 Joined: *{d}*",
        "admin_title":      "⚙️ *Admin Panel*\n\n",
        "admin_users":      "👥 Users: *{n}*",
        "admin_searches":   "🔍 Searches today: *{n}*",
        "admin_broadcast":  "📢 Broadcast",
        "no_permission":    "❌ No permission.",
        "rate_limited":     "⏳ Please wait. Too many requests.",
        "person_movies":    "🎬 Movies by *{name}*:\n\n",
        "person_tv":        "📺 TV shows by *{name}*:\n\n",
        "collection_title": "📁 *{name}*\n\n",
        "similar_title":    "🎞 *Similar movies:*\n\n",
        "cast_title":       "🎭 *Full cast:*\n\n",
        "review_title":     "💬 *Reviews:*\n\n",
        "no_reviews":       "😔 No reviews found.",
        "no_collection":    "😔 Collection not found.",
        "broadcast_sent":   "✅ Message sent to {n} users.",
        "broadcast_prompt": "📢 Write the broadcast message:",
        "cancelled":        "❌ Cancelled.",
        "confirm_broadcast":"⚠️ Send message to {n} users?",
        "btn_confirm":      "✅ Yes, send",
        "btn_cancel":       "❌ Cancel",
        "discover_title":   "🎲 *Random movie:*\n\n",
        "btn_discover":     "🎲 Random",
        "popularity_label": "📈 *Popularity:*",
        "original_lang":    "🗣 *Original language:*",
        "tagline_label":    "💬 *Tagline:*",
        "networks_label":   "📡 *Networks:*",
        "next_episode":     "📺 *Next episode:*",
        "last_episode":     "🎬 *Last episode:*",
    },
}

MOVIE_GENRES = {
    "uz": {
        28: "🥊 Jangari", 12: "🗺 Sarguzasht", 16: "🎨 Multfilm",
        35: "😂 Komediya", 80: "🔫 Kriminal", 99: "📽 Hujjatli",
        18: "🎭 Drama", 10751: "👨‍👩‍👧 Oilaviy", 14: "🧙 Fantastika",
        36: "🏛 Tarixiy", 27: "👻 Qo'rqinchli", 10402: "🎵 Musiqiy",
        9648: "🕵️ Detektiv", 10749: "💕 Melodrama", 878: "🚀 Ilmiy fantastika",
        53: "😱 Triller", 10752: "⚔️ Harbiy", 37: "🤠 Vestern",
    },
    "ru": {
        28: "🥊 Боевик", 12: "🗺 Приключения", 16: "🎨 Мультфильм",
        35: "😂 Комедия", 80: "🔫 Криминал", 99: "📽 Документальный",
        18: "🎭 Драма", 10751: "👨‍👩‍👧 Семейный", 14: "🧙 Фэнтези",
        36: "🏛 Исторический", 27: "👻 Ужасы", 10402: "🎵 Музыкальный",
        9648: "🕵️ Детектив", 10749: "💕 Мелодрама", 878: "🚀 Фантастика",
        53: "😱 Триллер", 10752: "⚔️ Военный", 37: "🤠 Вестерн",
    },
    "en": {
        28: "🥊 Action", 12: "🗺 Adventure", 16: "🎨 Animation",
        35: "😂 Comedy", 80: "🔫 Crime", 99: "📽 Documentary",
        18: "🎭 Drama", 10751: "👨‍👩‍👧 Family", 14: "🧙 Fantasy",
        36: "🏛 History", 27: "👻 Horror", 10402: "🎵 Music",
        9648: "🕵️ Mystery", 10749: "💕 Romance", 878: "🚀 Sci-Fi",
        53: "😱 Thriller", 10752: "⚔️ War", 37: "🤠 Western",
    },
}

TV_GENRES = {
    "uz": {
        10759: "🥊 Jangari", 16: "🎨 Multfilm", 35: "😂 Komediya",
        99: "📽 Hujjatli", 18: "🎭 Drama", 10751: "👨‍👩‍👧 Oilaviy",
        10762: "👶 Bolalar", 9648: "🕵️ Detektiv", 10765: "🚀 Ilmiy fantastika",
        10766: "🌹 Serial", 10768: "⚔️ Harbiy",
    },
    "ru": {
        10759: "🥊 Боевик", 16: "🎨 Мультфильм", 35: "😂 Комедия",
        99: "📽 Документальный", 18: "🎭 Драма", 10751: "👨‍👩‍👧 Семейный",
        10762: "👶 Детский", 9648: "🕵️ Детектив", 10765: "🚀 Фантастика/Фэнтези",
        10766: "🌹 Сериал", 10768: "⚔️ Война",
    },
    "en": {
        10759: "🥊 Action & Adventure", 16: "🎨 Animation", 35: "😂 Comedy",
        99: "📽 Documentary", 18: "🎭 Drama", 10751: "👨‍👩‍👧 Family",
        10762: "👶 Kids", 9648: "🕵️ Mystery", 10765: "🚀 Sci-Fi & Fantasy",
        10766: "🌹 Soap", 10768: "⚔️ War & Politics",
    },
}

LANG_NAMES = {
    "ab": "Abkhaz", "aa": "Afar", "af": "Afrikaans", "ak": "Akan",
    "sq": "Albanian", "am": "Amharic", "ar": "Arabic", "an": "Aragonese",
    "hy": "Armenian", "av": "Avaric", "ae": "Avestan", "ay": "Aymara",
    "az": "Azerbaijani", "bm": "Bambara", "ba": "Bashkir", "eu": "Basque",
    "be": "Belarusian", "bn": "Bengali", "bh": "Bihari", "bi": "Bislama",
    "bs": "Bosnian", "br": "Breton", "bg": "Bulgarian", "my": "Burmese",
    "ca": "Catalan", "ch": "Chamorro", "ce": "Chechen", "ny": "Chichewa",
    "zh": "Chinese", "cv": "Chuvash", "kw": "Cornish", "co": "Corsican",
    "cr": "Cree", "hr": "Croatian", "cs": "Czech", "da": "Danish",
    "dv": "Divehi", "nl": "Dutch", "dz": "Dzongkha", "en": "English",
    "eo": "Esperanto", "et": "Estonian", "ee": "Ewe", "fo": "Faroese",
    "fj": "Fijian", "fi": "Finnish", "fr": "French", "ff": "Fula",
    "gl": "Galician", "ka": "Georgian", "de": "German", "el": "Greek",
    "gn": "Guarani", "gu": "Gujarati", "ht": "Haitian", "ha": "Hausa",
    "he": "Hebrew", "hi": "Hindi", "hu": "Hungarian", "ia": "Interlingua",
    "id": "Indonesian", "ga": "Irish", "it": "Italian", "ja": "Japanese",
    "jv": "Javanese", "kn": "Kannada", "kk": "Kazakh", "km": "Khmer",
    "ko": "Korean", "ku": "Kurdish", "ky": "Kyrgyz", "lo": "Lao",
    "la": "Latin", "lv": "Latvian", "lt": "Lithuanian", "ms": "Malay",
    "ml": "Malayalam", "mt": "Maltese", "mn": "Mongolian", "ne": "Nepali",
    "nb": "Norwegian", "fa": "Persian", "pl": "Polish", "pt": "Portuguese",
    "pa": "Punjabi", "ro": "Romanian", "ru": "Russian", "sm": "Samoan",
    "sr": "Serbian", "sk": "Slovak", "sl": "Slovenian", "so": "Somali",
    "es": "Spanish", "su": "Sundanese", "sw": "Swahili", "sv": "Swedish",
    "tl": "Tagalog", "tg": "Tajik", "ta": "Tamil", "te": "Telugu",
    "th": "Thai", "tr": "Turkish", "tk": "Turkmen", "uk": "Ukrainian",
    "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese", "cy": "Welsh",
    "fy": "Western Frisian", "xh": "Xhosa", "yo": "Yoruba", "zu": "Zulu",
    "cn": "Cantonese", "xx": "No Language",
}

_tmdb_cache: dict[str, tuple[dict, float]] = {}
_user_lang_cache: dict[int, str] = {}
_user_data_cache: dict[int, dict] = {}
_rate_limit_data: dict[int, deque] = defaultdict(lambda: deque())
_broadcast_pending: dict[int, str] = {}
_stats: dict[str, int] = defaultdict(int)
_today_searches: dict[str, int] = defaultdict(int)


def _cache_key(endpoint: str, params: dict, lang: str) -> str:
    raw = f"{endpoint}:{sorted(params.items())}:{lang}"
    return hashlib.md5(raw.encode()).hexdigest()


def _get_cache(key: str) -> Optional[dict]:
    if key in _tmdb_cache:
        data, ts = _tmdb_cache[key]
        if time.time() - ts < CACHE_TTL:
            return data
        del _tmdb_cache[key]
    return None


def _set_cache(key: str, data: dict) -> None:
    if len(_tmdb_cache) > 1000:
        oldest = sorted(_tmdb_cache.items(), key=lambda x: x[1][1])[:200]
        for k, _ in oldest:
            del _tmdb_cache[k]
    _tmdb_cache[key] = (data, time.time())


def check_rate_limit(user_id: int) -> bool:
    now = time.time()
    dq = _rate_limit_data[user_id]
    while dq and now - dq[0] > RATE_LIMIT_WIN:
        dq.popleft()
    if len(dq) >= RATE_LIMIT_MAX:
        return False
    dq.append(now)
    return True


def get_user_data(user_id: int) -> dict:
    if user_id not in _user_data_cache:
        _user_data_cache[user_id] = {
            "lang": "en",
            "watchlist": [],
            "favorites": [],
            "history": [],
            "search_count": 0,
            "joined": datetime.now().strftime("%d.%m.%Y"),
            "ai_mode": False,
        }
    return _user_data_cache[user_id]


def get_user_lang(user_id: int) -> str:
    return get_user_data(user_id).get("lang", "en")


def set_user_lang(user_id: int, lang: str) -> None:
    get_user_data(user_id)["lang"] = lang
    _user_lang_cache[user_id] = lang


def add_to_watchlist(user_id: int, item_id: int, media: str, title: str) -> bool:
    ud = get_user_data(user_id)
    wl = ud["watchlist"]
    entry = {"id": item_id, "media": media, "title": title, "added": datetime.now().strftime("%d.%m.%Y")}
    for existing in wl:
        if existing["id"] == item_id and existing["media"] == media:
            return False
    wl.insert(0, entry)
    ud["watchlist"] = wl[:100]
    return True


def remove_from_watchlist(user_id: int, item_id: int, media: str) -> bool:
    ud = get_user_data(user_id)
    before = len(ud["watchlist"])
    ud["watchlist"] = [x for x in ud["watchlist"] if not (x["id"] == item_id and x["media"] == media)]
    return len(ud["watchlist"]) < before


def in_watchlist(user_id: int, item_id: int, media: str) -> bool:
    return any(x["id"] == item_id and x["media"] == media for x in get_user_data(user_id)["watchlist"])


def add_to_favorites(user_id: int, item_id: int, media: str, title: str) -> bool:
    ud = get_user_data(user_id)
    fv = ud["favorites"]
    entry = {"id": item_id, "media": media, "title": title, "added": datetime.now().strftime("%d.%m.%Y")}
    for existing in fv:
        if existing["id"] == item_id and existing["media"] == media:
            return False
    fv.insert(0, entry)
    ud["favorites"] = fv[:100]
    return True


def remove_from_favorites(user_id: int, item_id: int, media: str) -> bool:
    ud = get_user_data(user_id)
    before = len(ud["favorites"])
    ud["favorites"] = [x for x in ud["favorites"] if not (x["id"] == item_id and x["media"] == media)]
    return len(ud["favorites"]) < before


def in_favorites(user_id: int, item_id: int, media: str) -> bool:
    return any(x["id"] == item_id and x["media"] == media for x in get_user_data(user_id)["favorites"])


def add_to_history(user_id: int, query: str) -> None:
    ud = get_user_data(user_id)
    h = ud["history"]
    if query in h:
        h.remove(query)
    h.insert(0, query)
    ud["history"] = h[:20]
    ud["search_count"] = ud.get("search_count", 0) + 1
    today = datetime.now().strftime("%Y-%m-%d")
    _today_searches[today] += 1
    _stats["total_searches"] += 1


def get_all_users() -> list[int]:
    return list(_user_data_cache.keys())


def t(lang: str, key: str, **kwargs) -> str:
    text = TEXTS.get(lang, TEXTS["en"]).get(key, key)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError):
            pass
    return text


def tmdb_get(endpoint: str, params: dict, lang: str = "en") -> dict:
    safe_params = {k: v for k, v in params.items()}
    safe_params["api_key"] = TMDB_API_KEY
    safe_params["language"] = TEXTS.get(lang, TEXTS["en"])["tmdb_lang"]
    safe_params["region"] = TEXTS.get(lang, TEXTS["en"])["region"]

    cache_params = {k: v for k, v in safe_params.items() if k != "api_key"}
    ck = _cache_key(endpoint, cache_params, lang)
    cached = _get_cache(ck)
    if cached is not None:
        return cached

    url = f"{TMDB_BASE}{endpoint}?" + urllib.parse.urlencode(safe_params)
    try:
        with urllib.request.urlopen(url, timeout=TMDB_TIMEOUT) as r:
            data = json.loads(r.read().decode())
            _set_cache(ck, data)
            return data
    except urllib.error.HTTPError as e:
        log.warning(f"TMDB HTTP {e.code}: {endpoint}")
        return {}
    except urllib.error.URLError as e:
        log.error(f"TMDB URL error: {type(e).__name__}")
        return {}
    except Exception as e:
        log.error(f"TMDB error: {type(e).__name__}")
        return {}


def tmdb_get_en(endpoint: str, params: dict) -> dict:
    safe_params = {k: v for k, v in params.items()}
    safe_params["api_key"] = TMDB_API_KEY
    safe_params["language"] = "en-US"
    ck = _cache_key(endpoint, {k: v for k, v in safe_params.items() if k != "api_key"}, "en_raw")
    cached = _get_cache(ck)
    if cached is not None:
        return cached
    url = f"{TMDB_BASE}{endpoint}?" + urllib.parse.urlencode(safe_params)
    try:
        with urllib.request.urlopen(url, timeout=TMDB_TIMEOUT) as r:
            data = json.loads(r.read().decode())
            _set_cache(ck, data)
            return data
    except Exception:
        return {}


def search_movies(query: str, page: int = 1, lang: str = "en") -> dict:
    safe_q = query[:MAX_SEARCH_LEN]
    return tmdb_get("/search/multi", {"query": safe_q, "page": page, "include_adult": "false"}, lang)


def get_movie_details(movie_id: int, media_type: str = "movie", lang: str = "en") -> dict:
    if media_type not in ("movie", "tv"):
        return {}
    return tmdb_get(
        f"/{media_type}/{movie_id}",
        {"append_to_response": "credits,videos,similar,reviews,external_ids,keywords,belongs_to_collection"},
        lang,
    )


def get_trending(lang: str = "en", period: str = "week") -> dict:
    return tmdb_get(f"/trending/all/{period}", {}, lang)


def get_top_rated(media_type: str = "movie", lang: str = "en", page: int = 1) -> dict:
    return tmdb_get(f"/{media_type}/top_rated", {"page": page}, lang)


def get_now_playing(lang: str = "en", page: int = 1) -> dict:
    return tmdb_get("/movie/now_playing", {"page": page}, lang)


def get_popular_tv(lang: str = "en", page: int = 1) -> dict:
    return tmdb_get("/tv/popular", {"page": page}, lang)


def get_upcoming(lang: str = "en", page: int = 1) -> dict:
    return tmdb_get("/movie/upcoming", {"page": page}, lang)


def get_anime(lang: str = "en", page: int = 1) -> dict:
    return tmdb_get(
        "/discover/tv",
        {
            "with_genres": "16",
            "with_original_language": "ja",
            "sort_by": "popularity.desc",
            "page": page,
        },
        lang,
    )


def get_by_genre(genre_id: int, media_type: str = "movie", lang: str = "en", page: int = 1) -> dict:
    return tmdb_get(
        f"/discover/{media_type}",
        {"with_genres": genre_id, "sort_by": "popularity.desc", "page": page},
        lang,
    )


def get_person(person_id: int, lang: str = "en") -> dict:
    return tmdb_get(f"/person/{person_id}", {"append_to_response": "movie_credits,tv_credits,images"}, lang)


def get_collection(collection_id: int, lang: str = "en") -> dict:
    return tmdb_get(f"/collection/{collection_id}", {}, lang)


def get_reviews(movie_id: int, media_type: str = "movie", lang: str = "en") -> dict:
    return tmdb_get(f"/{media_type}/{movie_id}/reviews", {"page": 1}, lang)


def get_random_movie(lang: str = "en") -> dict:
    import random
    page = random.randint(1, 20)
    data = tmdb_get("/discover/movie", {"sort_by": "popularity.desc", "page": page, "vote_count.gte": "100"}, lang)
    results = data.get("results", [])
    if results:
        return random.choice(results)
    return {}


def get_trailer(movie_id: int, media_type: str = "movie", lang: str = "en") -> Optional[str]:
    try:
        detail = get_movie_details(movie_id, media_type, lang)
        vids = detail.get("videos", {}).get("results", [])
        for v in vids:
            if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("key"):
                return f"https://www.youtube.com/watch?v={v['key']}"
        for v in vids:
            if v.get("site") == "YouTube" and v.get("key"):
                return f"https://www.youtube.com/watch?v={v['key']}"
        en_detail = tmdb_get_en(f"/{media_type}/{movie_id}", {"append_to_response": "videos"})
        en_vids = en_detail.get("videos", {}).get("results", [])
        for v in en_vids:
            if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("key"):
                return f"https://www.youtube.com/watch?v={v['key']}"
    except Exception:
        pass
    return None


def stars(rating: float) -> str:
    rating = max(0.0, min(10.0, float(rating)))
    full = int(rating / 2)
    half = 1 if (rating / 2 - full) >= 0.5 else 0
    empty = 5 - full - half
    return "⭐" * full + ("✨" if half else "") + "☆" * empty + f"  {rating:.1f}/10"


def rating_bar(rating: float) -> str:
    rating = max(0.0, min(10.0, float(rating)))
    filled = int(rating / 10 * 10)
    bar = "█" * filled + "░" * (10 - filled)
    return f"`{bar}` {rating:.1f}"


def format_number(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)


def clean_text(text: str, max_len: int = 4000) -> str:
    if not text:
        return ""
    text = re.sub(r"[^\w\s\u0400-\u04ff\u0100-\u017f\u0080-\u00ff\.,!?;:()\-\'\"\n🎬📺⭐🔥💰🎭🎵🕵️🌟🎥📅⏱💵🗓🎌🌍📌🗣💬📡🚀🤠⚔️👻🏛🔫😂🗺🎨🥊👨‍👩‍👧🧙💕📽👶🌹😱\+\*\_\[\]\(\)\~\`\>\#\=\|]+", " ", text)
    return text[:max_len]


def escape_md(text: str) -> str:
    if not text:
        return ""
    special = r"\_*[]()~`>#+-=|{}.!"
    for ch in special:
        text = text.replace(ch, f"\\{ch}")
    return text


def format_movie_card(item: dict, lang: str = "en") -> str:
    media = item.get("media_type", "movie")
    title = item.get("title") or item.get("name") or t(lang, "unknown_title")
    orig = item.get("original_title") or item.get("original_name") or ""
    year = (item.get("release_date") or item.get("first_air_date") or "????")[:4]
    rating = float(item.get("vote_average") or 0)
    votes = int(item.get("vote_count") or 0)
    overview = (item.get("overview") or t(lang, "no_overview"))[:300]
    icon = "🎬" if media == "movie" else "📺"
    genre_ids = item.get("genre_ids", [])
    genres_map = MOVIE_GENRES[lang] if media == "movie" else TV_GENRES[lang]
    genre_names = ", ".join(genres_map.get(gid, "") for gid in genre_ids[:3] if gid in genres_map)

    lines = [
        f"{icon} *{title}*",
        f"📌 _{orig}_ ({year})" if orig and orig != title else f"📌 ({year})",
        f"{stars(rating)}",
        f"👥 {format_number(votes)} {t(lang, 'votes', v=votes).split(' ')[-1]}",
    ]
    if genre_names:
        lines.append(f"🎭 {genre_names}")
    lines.append(f"\n📖 {overview}{'...' if len(item.get('overview', '')) > 300 else ''}")
    return "\n".join(lines)


def format_detail_card(d: dict, media: str, lang: str = "en") -> str:
    title = d.get("title") or d.get("name") or t(lang, "unknown_title")
    orig = d.get("original_title") or d.get("original_name") or ""
    year = (d.get("release_date") or d.get("first_air_date") or "????")[:4]
    rating = float(d.get("vote_average") or 0)
    votes = int(d.get("vote_count") or 0)
    popularity = round(float(d.get("popularity") or 0), 1)
    ep_rt = d.get("episode_run_time")
    runtime = d.get("runtime") or (ep_rt[0] if ep_rt else 0)
    genres = ", ".join(g["name"] for g in d.get("genres", [])[:4]) or "—"
    overview = (d.get("overview") or t(lang, "no_overview"))[:600]
    cast_data = d.get("credits", {})
    actors_list = cast_data.get("cast", [])[:6]
    crew_list = cast_data.get("crew", [])
    actors = ", ".join(p["name"] for p in actors_list) or "—"
    director = next((p["name"] for p in crew_list if p.get("job") == "Director"), "—")
    writers = ", ".join(p["name"] for p in crew_list if p.get("job") in ("Writer", "Screenplay"))[:2] or ""
    icon = "🎬" if media == "movie" else "📺"
    budget = d.get("budget", 0) or 0
    revenue = d.get("revenue", 0) or 0
    tagline = d.get("tagline", "") or ""
    status = d.get("status", "") or ""
    orig_lang = LANG_NAMES.get(d.get("original_language", ""), d.get("original_language", ""))
    countries = ", ".join(c["name"] for c in d.get("production_countries", [])[:3]) or "—"
    keywords_data = d.get("keywords", {})
    kw_list = keywords_data.get("keywords") or keywords_data.get("results") or []
    keywords = " ".join(f"#{kw['name'].replace(' ', '_')}" for kw in kw_list[:5])

    seasons_str = ""
    if media == "tv":
        seasons_str = t(lang, "seasons", s=d.get("number_of_seasons", "?"), e=d.get("number_of_episodes", "?"))

    budget_str = t(lang, "budget", b=budget) if budget and budget > 0 else ""
    revenue_str = t(lang, "revenue", r=revenue) if revenue and revenue > 0 else ""

    next_ep = d.get("next_episode_to_air")
    last_ep = d.get("last_episode_to_air")
    next_ep_str = ""
    last_ep_str = ""
    if next_ep:
        next_ep_str = f"\n{t(lang, 'next_episode')} {next_ep.get('name', '')} ({next_ep.get('air_date', '')[:10]})"
    if last_ep and media == "tv":
        last_ep_str = f"\n{t(lang, 'last_episode')} {last_ep.get('name', '')} ({last_ep.get('air_date', '')[:10]})"

    networks = ", ".join(n["name"] for n in d.get("networks", [])[:3])
    networks_str = f"\n{t(lang, 'networks_label')} {networks}" if networks else ""

    lines = [
        f"{icon} *{title}*",
        f"🌐 _{orig}_" if orig and orig != title else "",
        f"{t(lang, 'year_label')} {year}{seasons_str}",
        f"{t(lang, 'genre_label')} {genres}",
        f"{t(lang, 'runtime', r=runtime)}" if runtime else "",
        f"{stars(rating)}  ({format_number(votes)} {t(lang, 'votes', v=votes).split(' ')[-1]})",
        f"📈 {popularity}",
        budget_str,
        revenue_str,
        f"{t(lang, 'director')} {director}",
        f"{t(lang, 'actors')} {actors}",
        f"{t(lang, 'country_label')} {countries}",
        f"{t(lang, 'original_lang')} {orig_lang}" if orig_lang else "",
        f"{t(lang, 'status_label')} {status}" if status else "",
        networks_str,
        next_ep_str,
        last_ep_str,
        f"\n{t(lang, 'tagline_label')} _{tagline}_" if tagline else "",
        f"\n📖 {overview}",
        f"\n{keywords}" if keywords else "",
    ]
    return "\n".join(line for line in lines if line)


def format_person_card(p: dict, lang: str = "en") -> str:
    name = p.get("name", "")
    dept = p.get("known_for_department", "")
    bio = (p.get("biography") or "")[:400]
    birthday = p.get("birthday", "") or ""
    birthplace = p.get("place_of_birth", "") or ""
    popularity = round(float(p.get("popularity") or 0), 1)

    lines = [
        f"👤 *{name}*",
        f"🎭 {dept}" if dept else "",
        f"📅 {birthday}" if birthday else "",
        f"🌍 {birthplace}" if birthplace else "",
        f"📈 {popularity}",
        f"\n📖 {bio}{'...' if len(p.get('biography', '')) > 400 else ''}" if bio else "",
    ]
    return "\n".join(line for line in lines if line)


def format_review(review: dict, lang: str = "en") -> str:
    author = review.get("author", "Anonymous")
    content = (review.get("content") or "")[:300]
    rating_data = review.get("author_details", {})
    review_rating = rating_data.get("rating")
    rating_str = f" ⭐{review_rating}/10" if review_rating else ""
    return f"👤 *{author}*{rating_str}\n_{content}{'...' if len(review.get('content', '')) > 300 else ''}_"


def lang_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🇺🇿 O'zbek", callback_data="setlang_uz"),
        InlineKeyboardButton("🇷🇺 Русский", callback_data="setlang_ru"),
        InlineKeyboardButton("🇬🇧 English", callback_data="setlang_en"),
    ]])


def main_keyboard(lang: str = "en", is_admin: bool = False) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton(t(lang, "btn_trends"), callback_data="trending"),
            InlineKeyboardButton(t(lang, "btn_top"), callback_data="top_rated"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_cinemas"), callback_data="now_playing"),
            InlineKeyboardButton(t(lang, "btn_series"), callback_data="popular_tv"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_anime"), callback_data="anime"),
            InlineKeyboardButton(t(lang, "btn_upcoming"), callback_data="upcoming"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_genres"), callback_data="genres_menu"),
            InlineKeyboardButton(t(lang, "btn_top10"), callback_data="top10"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_discover"), callback_data="discover"),
            InlineKeyboardButton(t(lang, "btn_ai_rec"), callback_data="ai_rec"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_watchlist"), callback_data="watchlist"),
            InlineKeyboardButton(t(lang, "btn_favorites"), callback_data="favorites"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_search"), callback_data="search_help"),
            InlineKeyboardButton(t(lang, "btn_help"), callback_data="help"),
        ],
        [
            InlineKeyboardButton(t(lang, "btn_lang"), callback_data="change_lang"),
        ],
    ]
    if is_admin:
        buttons.append([InlineKeyboardButton(t(lang, "btn_admin"), callback_data="admin_panel")])
    return InlineKeyboardMarkup(buttons)


def back_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu"),
    ]])


def back_and_home(lang: str = "en", back: str = "main_menu") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(t(lang, "btn_back"), callback_data=back),
        InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu"),
    ]])


def genre_keyboard(media_type: str, lang: str = "en") -> InlineKeyboardMarkup:
    genres = MOVIE_GENRES[lang] if media_type == "movie" else TV_GENRES[lang]
    buttons = []
    items = list(genres.items())
    for i in range(0, len(items), 2):
        row = []
        for gid, gname in items[i:i + 2]:
            row.append(InlineKeyboardButton(gname, callback_data=f"genre_{media_type}_{gid}"))
        buttons.append(row)
    buttons.append([
        InlineKeyboardButton("🎬 " + ("Kinolar" if lang == "uz" else "Фильмы" if lang == "ru" else "Movies"),
                             callback_data="genre_type_movie"),
        InlineKeyboardButton("📺 " + ("Seriallar" if lang == "uz" else "Сериалы" if lang == "ru" else "Series"),
                             callback_data="genre_type_tv"),
    ])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def results_keyboard(
    results: list, page: int, total: int, query: str, lang: str = "en"
) -> InlineKeyboardMarkup:
    buttons = []
    for item in results[:5]:
        title = item.get("title") or item.get("name") or "?"
        media = item.get("media_type", "movie")
        mid = item.get("id")
        year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        icon = "🎬" if media == "movie" else "📺" if media == "tv" else "👤"
        label = f"{icon} {title[:28]} ({year}) ⭐{rating:.1f}"
        buttons.append([InlineKeyboardButton(label, callback_data=f"detail_{media}_{mid}")])
    nav = []
    encoded_query = urllib.parse.quote(query[:80])
    if page > 1:
        nav.append(InlineKeyboardButton(
            t(lang, "btn_prev"),
            callback_data=f"search_{encoded_query}_{page - 1}",
        ))
    if page < total and page < MAX_PAGE:
        nav.append(InlineKeyboardButton(
            t(lang, "btn_next"),
            callback_data=f"search_{encoded_query}_{page + 1}",
        ))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def detail_keyboard(
    movie_id: int,
    media: str,
    similar: list,
    lang: str = "en",
    user_id: int = 0,
    collection_id: int = 0,
    director_id: int = 0,
    has_reviews: bool = False,
) -> InlineKeyboardMarkup:
    buttons = []
    if similar:
        sim_row = []
        for s in similar[:2]:
            tt = (s.get("title") or s.get("name") or "?")[:22]
            sim_row.append(InlineKeyboardButton(f"🎞 {tt}", callback_data=f"detail_{media}_{s['id']}"))
        buttons.append(sim_row)

    wl_in = in_watchlist(user_id, movie_id, media) if user_id else False
    fv_in = in_favorites(user_id, movie_id, media) if user_id else False

    buttons.append([
        InlineKeyboardButton(
            t(lang, "btn_remove_wl") if wl_in else t(lang, "btn_add_wl"),
            callback_data=f"wl_{'remove' if wl_in else 'add'}_{media}_{movie_id}",
        ),
        InlineKeyboardButton(
            t(lang, "btn_remove_fav") if fv_in else t(lang, "btn_add_fav"),
            callback_data=f"fv_{'remove' if fv_in else 'add'}_{media}_{movie_id}",
        ),
    ])

    extra_row = []
    if director_id:
        extra_row.append(InlineKeyboardButton(t(lang, "btn_cast"), callback_data=f"cast_{media}_{movie_id}"))
    if has_reviews:
        extra_row.append(InlineKeyboardButton(t(lang, "btn_reviews"), callback_data=f"reviews_{media}_{movie_id}"))
    if extra_row:
        buttons.append(extra_row)

    if collection_id:
        buttons.append([InlineKeyboardButton(
            t(lang, "btn_collection"), callback_data=f"collection_{collection_id}"
        )])

    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def watchlist_keyboard(items: list, lang: str = "en", offset: int = 0) -> InlineKeyboardMarkup:
    buttons = []
    page_items = items[offset:offset + 5]
    for item in page_items:
        title = item.get("title", "?")
        media = item.get("media", "movie")
        iid = item.get("id", 0)
        icon = "🎬" if media == "movie" else "📺"
        buttons.append([
            InlineKeyboardButton(f"{icon} {title[:32]}", callback_data=f"detail_{media}_{iid}"),
            InlineKeyboardButton("🗑", callback_data=f"wl_remove_{media}_{iid}"),
        ])
    nav = []
    if offset > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"wl_page_{offset - 5}"))
    if offset + 5 < len(items):
        nav.append(InlineKeyboardButton("▶️", callback_data=f"wl_page_{offset + 5}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def favorites_keyboard(items: list, lang: str = "en", offset: int = 0) -> InlineKeyboardMarkup:
    buttons = []
    page_items = items[offset:offset + 5]
    for item in page_items:
        title = item.get("title", "?")
        media = item.get("media", "movie")
        iid = item.get("id", 0)
        icon = "🎬" if media == "movie" else "📺"
        buttons.append([
            InlineKeyboardButton(f"{icon} {title[:32]}", callback_data=f"detail_{media}_{iid}"),
            InlineKeyboardButton("💔", callback_data=f"fv_remove_{media}_{iid}"),
        ])
    nav = []
    if offset > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"fv_page_{offset - 5}"))
    if offset + 5 < len(items):
        nav.append(InlineKeyboardButton("▶️", callback_data=f"fv_page_{offset + 5}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def cast_keyboard(cast: list, lang: str = "en", offset: int = 0) -> InlineKeyboardMarkup:
    buttons = []
    page_items = cast[offset:offset + 5]
    for person in page_items:
        name = person.get("name", "?")
        character = person.get("character", "")
        pid = person.get("id", 0)
        label = f"👤 {name[:28]}" + (f" ({character[:18]})" if character else "")
        buttons.append([InlineKeyboardButton(label, callback_data=f"person_{pid}")])
    nav = []
    if offset > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"cast_page_{offset - 5}"))
    if offset + 5 < len(cast):
        nav.append(InlineKeyboardButton("▶️", callback_data=f"cast_page_{offset + 5}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)


def admin_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t(lang, "admin_broadcast"), callback_data="admin_broadcast")],
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats")],
        [InlineKeyboardButton("🗑 Cache", callback_data="admin_clear_cache")],
        [InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")],
    ])


async def get_lang(user_id: int) -> str:
    return get_user_lang(user_id)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


async def safe_edit(q, text: str, reply_markup=None, parse_mode=ParseMode.MARKDOWN) -> None:
    try:
        await q.edit_message_text(text[:4096], parse_mode=parse_mode, reply_markup=reply_markup)
    except BadRequest as e:
        if "message is not modified" not in str(e).lower():
            log.warning(f"edit error: {e}")
    except TelegramError as e:
        log.warning(f"telegram error on edit: {e}")


async def safe_reply(update: Update, text: str, reply_markup=None, parse_mode=ParseMode.MARKDOWN) -> None:
    try:
        await update.message.reply_text(text[:4096], parse_mode=parse_mode, reply_markup=reply_markup)
    except RetryAfter as e:
        await asyncio.sleep(e.retry_after)
        await update.message.reply_text(text[:4096], parse_mode=parse_mode, reply_markup=reply_markup)
    except TelegramError as e:
        log.warning(f"telegram error on reply: {e}")


async def call_gemini(prompt: str, system: str) -> str:
    if not GEMINI_API_KEY:
        return ""
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            system_instruction=system,
        )
        response = await asyncio.to_thread(model.generate_content, prompt)
        return response.text or ""
    except Exception as e:
        log.error(f"Gemini error: {type(e).__name__}: {e}")
        return ""


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    ud = get_user_data(user.id)
    welcome = t(lang, "welcome", name=user.first_name or "")
    await safe_reply(update, welcome, reply_markup=lang_keyboard())
    _stats["total_users"] = len(_user_data_cache)


async def lang_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    await safe_reply(
        update,
        t(lang, "welcome", name=user.first_name or ""),
        reply_markup=lang_keyboard(),
    )


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    text = t(lang, "help")
    admin = is_admin(user.id)
    if update.message:
        await safe_reply(update, text, reply_markup=main_keyboard(lang, is_admin=admin))
    else:
        await safe_edit(update.callback_query, text, reply_markup=main_keyboard(lang, is_admin=admin))


async def trending_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_trending(lang)
    results = data.get("results", [])[:10]
    text = t(lang, "trending")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("title") or item.get("name") or "?"
        year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        media = item.get("media_type", "movie")
        icon = "🎬" if media == "movie" else "📺"
        text += f"{i}. {icon} *{title}* ({year}) — {rating:.1f}⭐\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"{icon} {title[:32]}", callback_data=f"detail_{media}_{item['id']}"
            )])
    buttons.append([
        InlineKeyboardButton("📅 " + ("Kunlik" if lang == "uz" else "Дневной" if lang == "ru" else "Daily"),
                             callback_data="trending_day"),
        InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu"),
    ])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def top_rated_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_top_rated(lang=lang)
    results = data.get("results", [])[:10]
    text = t(lang, "top_rated")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("title") or "?"
        year = (item.get("release_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        votes = int(item.get("vote_count") or 0)
        text += f"{i}. 🎬 *{title}* ({year}) — {rating:.1f}⭐ ({format_number(votes)})\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"🎬 {title[:32]}", callback_data=f"detail_movie_{item['id']}"
            )])
    buttons.append([
        InlineKeyboardButton("📺 " + ("Seriallar" if lang == "uz" else "Сериалы" if lang == "ru" else "TV"),
                             callback_data="top_rated_tv"),
        InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu"),
    ])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def now_playing_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_now_playing(lang)
    results = data.get("results", [])[:10]
    text = t(lang, "now_playing")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("title") or "?"
        year = (item.get("release_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        text += f"{i}. 🎬 *{title}* ({year}) — {rating:.1f}⭐\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"🎬 {title[:32]}", callback_data=f"detail_movie_{item['id']}"
            )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def popular_tv_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_popular_tv(lang)
    results = data.get("results", [])[:10]
    text = t(lang, "popular_tv")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("name") or "?"
        year = (item.get("first_air_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        text += f"{i}. 📺 *{title}* ({year}) — {rating:.1f}⭐\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"📺 {title[:32]}", callback_data=f"detail_tv_{item['id']}"
            )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def top10_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_trending(lang)
    results = data.get("results", [])[:10]
    now = datetime.now().strftime("%d.%m.%Y")
    text = t(lang, "top10", date=now)
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("title") or item.get("name") or "?"
        rating = float(item.get("vote_average") or 0)
        media = item.get("media_type", "movie")
        icon = "🎬" if media == "movie" else "📺"
        medal = medals[i - 1]
        year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
        votes = int(item.get("vote_count") or 0)
        text += f"{medal} {icon} *{title}* ({year}) — {rating:.1f}⭐ ({format_number(votes)})\n"
        buttons.append([InlineKeyboardButton(
            f"{medal} {title[:30]}", callback_data=f"detail_{media}_{item['id']}"
        )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def upcoming_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_upcoming(lang)
    results = data.get("results", [])[:10]
    text = t(lang, "upcoming")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("title") or "?"
        date = item.get("release_date") or "?"
        rating = float(item.get("vote_average") or 0)
        text += f"{i}. 🗓 *{title}* — {date} — {rating:.1f}⭐\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"🗓 {title[:32]}", callback_data=f"detail_movie_{item['id']}"
            )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def anime_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    data = get_anime(lang)
    results = data.get("results", [])[:10]
    text = t(lang, "anime")
    buttons = []
    for i, item in enumerate(results, 1):
        title = item.get("name") or "?"
        year = (item.get("first_air_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        text += f"{i}. 🎌 *{title}* ({year}) — {rating:.1f}⭐\n"
        if i <= 8:
            buttons.append([InlineKeyboardButton(
                f"🎌 {title[:32]}", callback_data=f"detail_tv_{item['id']}"
            )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def watchlist_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    ud = get_user_data(user.id)
    wl = ud.get("watchlist", [])
    if not wl:
        text = t(lang, "watchlist_empty")
        kb = back_keyboard(lang)
    else:
        count = len(wl)
        header = "📋 *" + ("Ko'rish ro'yxati" if lang == "uz" else "Список просмотра" if lang == "ru" else "Watch List") + f"* — {count}\n\n"
        text = header
        for item in wl[:5]:
            icon = "🎬" if item.get("media") == "movie" else "📺"
            text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
        kb = watchlist_keyboard(wl, lang)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def favorites_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    ud = get_user_data(user.id)
    fv = ud.get("favorites", [])
    if not fv:
        text = t(lang, "favorites_empty")
        kb = back_keyboard(lang)
    else:
        count = len(fv)
        header = "❤️ *" + ("Sevimlilar" if lang == "uz" else "Избранное" if lang == "ru" else "Favorites") + f"* — {count}\n\n"
        text = header
        for item in fv[:5]:
            icon = "🎬" if item.get("media") == "movie" else "📺"
            text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
        kb = favorites_keyboard(fv, lang)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def history_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    ud = get_user_data(user.id)
    history = ud.get("history", [])
    if not history:
        text = t(lang, "history_empty")
        kb = back_keyboard(lang)
    else:
        text = t(lang, "history_title")
        buttons = []
        for i, q in enumerate(history[:15], 1):
            text += f"{i}. 🔍 `{q}`\n"
            buttons.append([InlineKeyboardButton(
                f"🔍 {q[:40]}", callback_data=f"hist_search_{urllib.parse.quote(q[:80])}"
            )])
        buttons.append([InlineKeyboardButton(
            "🗑 " + ("Tarixni tozalash" if lang == "uz" else "Очистить историю" if lang == "ru" else "Clear history"),
            callback_data="clear_history",
        )])
        buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
        kb = InlineKeyboardMarkup(buttons)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def stats_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    ud = get_user_data(user.id)
    text = t(lang, "stats_title")
    text += t(lang, "stats_searches", n=ud.get("search_count", 0)) + "\n"
    text += t(lang, "stats_watchlist", n=len(ud.get("watchlist", []))) + "\n"
    text += t(lang, "stats_favorites", n=len(ud.get("favorites", []))) + "\n"
    text += t(lang, "stats_joined", d=ud.get("joined", "—")) + "\n"
    text += f"\n🏷 Version: {BOT_VERSION}"
    if update.message:
        await safe_reply(update, text, reply_markup=back_keyboard(lang))
    else:
        await safe_edit(update.callback_query, text, reply_markup=back_keyboard(lang))


async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    if not is_admin(user.id):
        await safe_reply(update, t(lang, "no_permission"))
        return
    today = datetime.now().strftime("%Y-%m-%d")
    searches_today = _today_searches.get(today, 0)
    text = t(lang, "admin_title")
    text += t(lang, "admin_users", n=len(_user_data_cache)) + "\n"
    text += t(lang, "admin_searches", n=searches_today) + "\n"
    text += f"📦 Cache: {len(_tmdb_cache)} items\n"
    text += f"🏷 Version: {BOT_VERSION}\n"
    text += f"⏱ Uptime: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    kb = admin_keyboard(lang)
    if update.message:
        await safe_reply(update, text, reply_markup=kb)
    else:
        await safe_edit(update.callback_query, text, reply_markup=kb)


async def search_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)

    if not check_rate_limit(user.id):
        await safe_reply(update, t(lang, "rate_limited"))
        return

    ud = get_user_data(user.id)
    if ud.get("ai_mode"):
        ud["ai_mode"] = False
        await handle_ai_recommendation(update, user.id, lang, update.message.text.strip())
        return

    if user.id in _broadcast_pending:
        msg = update.message.text.strip()
        pending_msg = _broadcast_pending[user.id]
        if pending_msg == "__awaiting__":
            _broadcast_pending[user.id] = msg
            all_users = get_all_users()
            confirm_text = t(lang, "confirm_broadcast", n=len(all_users))
            confirm_text += f"\n\n_Xabar preview:_\n{msg[:200]}"
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton(t(lang, "btn_confirm"), callback_data="admin_broadcast_confirm"),
                InlineKeyboardButton(t(lang, "btn_cancel"), callback_data="admin_broadcast_cancel"),
            ]])
            await safe_reply(update, confirm_text, reply_markup=kb)
            return

    query = update.message.text.strip()

    if len(query) < 2:
        msg = ("Kamida 2 ta belgi kiriting!" if lang == "uz"
               else "Введите минимум 2 символа!" if lang == "ru"
               else "Type at least 2 characters!")
        await safe_reply(update, "🔍 " + msg)
        return

    query = query[:MAX_SEARCH_LEN]
    loading = await update.message.reply_text(
        t(lang, "searching", q=query), parse_mode=ParseMode.MARKDOWN
    )

    try:
        await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
        data = search_movies(query, lang=lang)
        results = [r for r in data.get("results", []) if r.get("media_type") in ("movie", "tv")]
        add_to_history(user.id, query)

        if not results:
            await loading.edit_text(
                t(lang, "no_results", q=query),
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=back_keyboard(lang),
            )
            return

        total = data.get("total_pages", 1)
        count = data.get("total_results", 0)
        text = t(lang, "results_title", q=query, count=count)
        text += t(lang, "page", page=1) + "\n\n"

        for i, item in enumerate(results[:5], 1):
            title = item.get("title") or item.get("name") or "?"
            year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
            rating = float(item.get("vote_average") or 0)
            votes = int(item.get("vote_count") or 0)
            media = item.get("media_type", "movie")
            icon = "🎬" if media == "movie" else "📺"
            text += f"{i}. {icon} *{title}* ({year}) — {rating:.1f}⭐ ({format_number(votes)})\n"

        await loading.delete()
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=results_keyboard(results, 1, total, query, lang),
        )

    except Exception as e:
        log.error(f"Search error: {type(e).__name__}: {e}")
        try:
            await loading.edit_text(t(lang, "not_found"), reply_markup=back_keyboard(lang))
        except Exception:
            pass


async def handle_ai_recommendation(
    update: Update, user_id: int, lang: str, prompt: str
) -> None:
    if not GEMINI_API_KEY:
        if update.message:
            await safe_reply(update, t(lang, "ai_off"), reply_markup=back_keyboard(lang))
        return

    system = t(lang, "ai_system")
    thinking_msg = None
    if update.message:
        thinking_msg = await update.message.reply_text(t(lang, "ai_thinking"), parse_mode=ParseMode.MARKDOWN)

    response = await call_gemini(prompt, system)

    if not response:
        if thinking_msg:
            await thinking_msg.edit_text(t(lang, "ai_error"), reply_markup=back_keyboard(lang))
        return

    text = f"🤖 *AI:*\n\n{response[:3500]}"
    movies_found = re.findall(r"\(([^)]+)\)", response)
    buttons = []
    for movie_name in movies_found[:5]:
        if len(movie_name) > 2:
            encoded = urllib.parse.quote(movie_name[:80])
            buttons.append([InlineKeyboardButton(
                f"🔍 {movie_name[:40]}", callback_data=f"hist_search_{encoded}"
            )])
    buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
    kb = InlineKeyboardMarkup(buttons)

    if thinking_msg:
        try:
            await thinking_msg.edit_text(text[:4096], parse_mode=ParseMode.MARKDOWN, reply_markup=kb)
        except Exception:
            try:
                await thinking_msg.edit_text(text[:4096], reply_markup=kb)
            except Exception:
                log.error("Failed to send AI recommendation message completely.")


async def callback_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    data = q.data or ""
    user = update.effective_user
    lang = await get_lang(user.id)

    if not check_rate_limit(user.id):
        await q.answer(t(lang, "rate_limited"), show_alert=True)
        return

    if data.startswith("setlang_"):
        new_lang = data.split("_", 1)[1]
        if new_lang not in TEXTS:
            return
        set_user_lang(user.id, new_lang)
        lang = new_lang
        await safe_edit(
            q,
            t(lang, "lang_set") + "\n\n" + t(lang, "main_menu"),
            reply_markup=main_keyboard(lang, is_admin=is_admin(user.id)),
        )
        return

    if data == "change_lang":
        await safe_edit(q, t(lang, "welcome", name=user.first_name or ""), reply_markup=lang_keyboard())
        return

    if data == "main_menu":
        await safe_edit(
            q,
            t(lang, "main_menu"),
            reply_markup=main_keyboard(lang, is_admin=is_admin(user.id)),
        )
        return

    if data == "trending":
        await trending_cmd(update, ctx)
        return

    if data == "trending_day":
        day_data = get_trending(lang, period="day")
        results = day_data.get("results", [])[:10]
        label = "📅 " + ("Kunlik trendlar" if lang == "uz" else "Дневные тренды" if lang == "ru" else "Daily trends")
        text = f"*{label}*\n\n"
        buttons = []
        for i, item in enumerate(results, 1):
            title = item.get("title") or item.get("name") or "?"
            rating = float(item.get("vote_average") or 0)
            media = item.get("media_type", "movie")
            icon = "🎬" if media == "movie" else "📺"
            text += f"{i}. {icon} *{title}* — {rating:.1f}⭐\n"
            buttons.append([InlineKeyboardButton(
                f"{icon} {title[:32]}", callback_data=f"detail_{media}_{item['id']}"
            )])
        buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
        await safe_edit(q, text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data == "top_rated":
        await top_rated_cmd(update, ctx)
        return

    if data == "top_rated_tv":
        tv_data = get_top_rated(media_type="tv", lang=lang)
        results = tv_data.get("results", [])[:10]
        text = t(lang, "top_rated").replace("*", "", 1)
        text = "⭐ *" + ("Eng baholangan seriallar" if lang == "uz" else "Топ сериалов" if lang == "ru" else "Top Rated TV") + "*\n\n"
        buttons = []
        for i, item in enumerate(results, 1):
            title = item.get("name") or "?"
            year = (item.get("first_air_date") or "")[:4]
            rating = float(item.get("vote_average") or 0)
            text += f"{i}. 📺 *{title}* ({year}) — {rating:.1f}⭐\n"
            if i <= 8:
                buttons.append([InlineKeyboardButton(f"📺 {title[:32]}", callback_data=f"detail_tv_{item['id']}")])
        buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
        await safe_edit(q, text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data == "now_playing":
        await now_playing_cmd(update, ctx)
        return

    if data == "popular_tv":
        await popular_tv_cmd(update, ctx)
        return

    if data == "top10":
        await top10_cmd(update, ctx)
        return

    if data == "upcoming":
        await upcoming_cmd(update, ctx)
        return

    if data == "anime":
        await anime_cmd(update, ctx)
        return

    if data == "help":
        await help_cmd(update, ctx)
        return

    if data == "search_help":
        await safe_edit(q, t(lang, "search_hint"), reply_markup=back_keyboard(lang))
        return

    if data == "watchlist":
        await watchlist_cmd(update, ctx)
        return

    if data == "favorites":
        await favorites_cmd(update, ctx)
        return

    if data == "ai_rec":
        ud = get_user_data(user.id)
        ud["ai_mode"] = True
        await safe_edit(q, t(lang, "ai_prompt"), reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(t(lang, "btn_cancel"), callback_data="cancel_ai")
        ]]))
        return

    if data == "cancel_ai":
        ud = get_user_data(user.id)
        ud["ai_mode"] = False
        await safe_edit(q, t(lang, "main_menu"), reply_markup=main_keyboard(lang, is_admin=is_admin(user.id)))
        return

    if data == "discover":
        item = get_random_movie(lang)
        if not item:
            await safe_edit(q, t(lang, "not_found"), reply_markup=back_keyboard(lang))
            return
        media = item.get("media_type", "movie")
        detail = get_movie_details(item["id"], media, lang)
        if not detail:
            await safe_edit(q, t(lang, "not_found"), reply_markup=back_keyboard(lang))
            return
        similar = detail.get("similar", {}).get("results", [])[:3]
        coll = detail.get("belongs_to_collection") or {}
        coll_id = coll.get("id", 0)
        cast = detail.get("credits", {}).get("cast", [])
        director_id = 0
        for crew in detail.get("credits", {}).get("crew", []):
            if crew.get("job") == "Director":
                director_id = crew.get("id", 0)
                break
        reviews = detail.get("reviews", {}).get("results", [])
        text = t(lang, "discover_title") + format_detail_card(detail, media, lang)
        trailer = get_trailer(item["id"], media, lang)
        if trailer:
            text = f"{t(lang, 'trailer')} {trailer}\n\n{text[:3800]}"
        kb = detail_keyboard(
            item["id"], media, similar, lang, user.id, coll_id, director_id, bool(reviews)
        )
        await safe_edit(q, text, reply_markup=kb)
        return

    if data == "clear_history":
        ud = get_user_data(user.id)
        ud["history"] = []
        await safe_edit(q, t(lang, "history_empty"), reply_markup=back_keyboard(lang))
        return

    if data == "genres_menu":
        await safe_edit(q, t(lang, "genres_title"), reply_markup=genre_keyboard("movie", lang))
        return

    if data == "genre_type_movie":
        await safe_edit(q, t(lang, "genres_title"), reply_markup=genre_keyboard("movie", lang))
        return

    if data == "genre_type_tv":
        label = ("Seriallar janri" if lang == "uz" else "Жанр сериала" if lang == "ru" else "TV Genre")
        await safe_edit(q, f"🎭 *{label}:*", reply_markup=genre_keyboard("tv", lang))
        return

    if data.startswith("genre_"):
        parts = data.split("_", 2)
        if len(parts) != 3:
            return
        _, media_type, gid_str = parts
        if media_type not in ("movie", "tv"):
            return
        try:
            gid = int(gid_str)
        except ValueError:
            return
        result = get_by_genre(gid, media_type, lang)
        items = result.get("results", [])[:8]
        genres_dict = MOVIE_GENRES[lang] if media_type == "movie" else TV_GENRES[lang]
        genre_name = genres_dict.get(gid, "")
        icon_media = "🎬" if media_type == "movie" else "📺"
        text = f"*{genre_name}*\n\n"
        buttons = []
        for item in items:
            title = item.get("title") or item.get("name") or "?"
            year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
            rating = float(item.get("vote_average") or 0)
            votes = int(item.get("vote_count") or 0)
            text += f"{icon_media} *{title}* ({year}) — {rating:.1f}⭐ ({format_number(votes)})\n"
            buttons.append([InlineKeyboardButton(
                f"{icon_media} {title[:32]}", callback_data=f"detail_{media_type}_{item['id']}"
            )])
        buttons.append([
            InlineKeyboardButton(t(lang, "btn_back"), callback_data="genres_menu"),
            InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu"),
        ])
        await safe_edit(q, text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data.startswith("detail_"):
        parts = data.split("_", 2)
        if len(parts) != 3:
            return
        _, media, mid_str = parts
        if media not in ("movie", "tv"):
            return
        try:
            mid = int(mid_str)
        except ValueError:
            return
        await q.edit_message_text(t(lang, "loading"), parse_mode=ParseMode.MARKDOWN)
        detail = get_movie_details(mid, media, lang)
        if not detail:
            await safe_edit(q, t(lang, "not_found"), reply_markup=back_keyboard(lang))
            return
        similar = detail.get("similar", {}).get("results", [])[:3]
        coll = detail.get("belongs_to_collection") or {}
        coll_id = coll.get("id", 0)
        director_id = 0
        for crew in detail.get("credits", {}).get("crew", []):
            if crew.get("job") == "Director":
                director_id = crew.get("id", 0)
                break
        reviews = detail.get("reviews", {}).get("results", [])
        text = format_detail_card(detail, media, lang)
        trailer = get_trailer(mid, media, lang)
        if trailer:
            text_with_trailer = f"{t(lang, 'trailer')} {trailer}\n\n{text[:3800]}"
            kb = detail_keyboard(mid, media, similar, lang, user.id, coll_id, director_id, bool(reviews))
            try:
                await q.edit_message_text(
                    text_with_trailer[:4096], parse_mode=ParseMode.MARKDOWN, reply_markup=kb
                )
                return
            except Exception:
                pass
        kb = detail_keyboard(mid, media, similar, lang, user.id, coll_id, director_id, bool(reviews))
        await safe_edit(q, text, reply_markup=kb)
        return

    if data.startswith("wl_"):
        parts = data.split("_")
        if len(parts) < 4:
            return
        action = parts[1]
        if action == "page":
            try:
                offset = int(parts[2])
            except ValueError:
                return
            ud = get_user_data(user.id)
            wl = ud.get("watchlist", [])
            if not wl:
                await safe_edit(q, t(lang, "watchlist_empty"), reply_markup=back_keyboard(lang))
                return
            count = len(wl)
            header = "📋 *" + ("Ko'rish ro'yxati" if lang == "uz" else "Список просмотра" if lang == "ru" else "Watch List") + f"* — {count}\n\n"
            text = header
            for item in wl[offset:offset + 5]:
                icon = "🎬" if item.get("media") == "movie" else "📺"
                text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
            await safe_edit(q, text, reply_markup=watchlist_keyboard(wl, lang, offset))
            return
        if len(parts) < 5:
            return
        media_t = parts[2]
        try:
            iid = int(parts[3])
        except ValueError:
            return
        if action == "add":
            detail = get_movie_details(iid, media_t, lang)
            title = detail.get("title") or detail.get("name") or "?"
            result = add_to_watchlist(user.id, iid, media_t, title)
            await q.answer(t(lang, "added_wl") if result else "Already in list", show_alert=True)
            detail2 = detail
            similar = detail2.get("similar", {}).get("results", [])[:3]
            coll = detail2.get("belongs_to_collection") or {}
            coll_id = coll.get("id", 0)
            director_id = 0
            for crew in detail2.get("credits", {}).get("crew", []):
                if crew.get("job") == "Director":
                    director_id = crew.get("id", 0)
                    break
            reviews = detail2.get("reviews", {}).get("results", [])
            kb = detail_keyboard(iid, media_t, similar, lang, user.id, coll_id, director_id, bool(reviews))
            try:
                await q.edit_message_reply_markup(reply_markup=kb)
            except Exception:
                pass
        elif action == "remove":
            remove_from_watchlist(user.id, iid, media_t)
            await q.answer(t(lang, "removed_wl"), show_alert=True)
            ud = get_user_data(user.id)
            wl = ud.get("watchlist", [])
            if not wl:
                await safe_edit(q, t(lang, "watchlist_empty"), reply_markup=back_keyboard(lang))
            else:
                count = len(wl)
                header = "📋 *" + ("Ko'rish ro'yxati" if lang == "uz" else "Список просмотра" if lang == "ru" else "Watch List") + f"* — {count}\n\n"
                text = header
                for item in wl[:5]:
                    icon = "🎬" if item.get("media") == "movie" else "📺"
                    text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
                await safe_edit(q, text, reply_markup=watchlist_keyboard(wl, lang))
        return

    if data.startswith("fv_"):
        parts = data.split("_")
        if len(parts) < 4:
            return
        action = parts[1]
        if action == "page":
            try:
                offset = int(parts[2])
            except ValueError:
                return
            ud = get_user_data(user.id)
            fv = ud.get("favorites", [])
            if not fv:
                await safe_edit(q, t(lang, "favorites_empty"), reply_markup=back_keyboard(lang))
                return
            count = len(fv)
            header = "❤️ *" + ("Sevimlilar" if lang == "uz" else "Избранное" if lang == "ru" else "Favorites") + f"* — {count}\n\n"
            text = header
            for item in fv[offset:offset + 5]:
                icon = "🎬" if item.get("media") == "movie" else "📺"
                text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
            await safe_edit(q, text, reply_markup=favorites_keyboard(fv, lang, offset))
            return
        if len(parts) < 5:
            return
        media_t = parts[2]
        try:
            iid = int(parts[3])
        except ValueError:
            return
        if action == "add":
            detail = get_movie_details(iid, media_t, lang)
            title = detail.get("title") or detail.get("name") or "?"
            result = add_to_favorites(user.id, iid, media_t, title)
            await q.answer(t(lang, "added_fav") if result else "Already in favorites", show_alert=True)
            similar = detail.get("similar", {}).get("results", [])[:3]
            coll = detail.get("belongs_to_collection") or {}
            coll_id = coll.get("id", 0)
            director_id = 0
            for crew in detail.get("credits", {}).get("crew", []):
                if crew.get("job") == "Director":
                    director_id = crew.get("id", 0)
                    break
            reviews = detail.get("reviews", {}).get("results", [])
            kb = detail_keyboard(iid, media_t, similar, lang, user.id, coll_id, director_id, bool(reviews))
            try:
                await q.edit_message_reply_markup(reply_markup=kb)
            except Exception:
                pass
        elif action == "remove":
            remove_from_favorites(user.id, iid, media_t)
            await q.answer(t(lang, "removed_fav"), show_alert=True)
            ud = get_user_data(user.id)
            fv = ud.get("favorites", [])
            if not fv:
                await safe_edit(q, t(lang, "favorites_empty"), reply_markup=back_keyboard(lang))
            else:
                count = len(fv)
                header = "❤️ *" + ("Sevimlilar" if lang == "uz" else "Избранное" if lang == "ru" else "Favorites") + f"* — {count}\n\n"
                text = header
                for item in fv[:5]:
                    icon = "🎬" if item.get("media") == "movie" else "📺"
                    text += f"{icon} {item.get('title', '?')} ({item.get('added', '')})\n"
                await safe_edit(q, text, reply_markup=favorites_keyboard(fv, lang))
        return

    if data.startswith("cast_page_"):
        try:
            offset = int(data.split("_")[-1])
        except ValueError:
            return
        if not hasattr(ctx, "_cast_cache"):
            ctx._cast_cache = {}
        return

    if data.startswith("cast_"):
        parts = data.split("_", 2)
        if len(parts) != 3:
            return
        _, media_t, mid_str = parts
        try:
            mid = int(mid_str)
        except ValueError:
            return
        detail = get_movie_details(mid, media_t, lang)
        cast = detail.get("credits", {}).get("cast", [])[:20]
        if not cast:
            await safe_edit(q, t(lang, "not_found"), reply_markup=back_keyboard(lang))
            return
        text = t(lang, "cast_title")
        for person in cast[:15]:
            name = person.get("name", "")
            char = person.get("character", "")
            text += f"👤 *{name}*" + (f" — _{char}_" if char else "") + "\n"
        kb = cast_keyboard(cast, lang)
        await safe_edit(q, text, reply_markup=kb)
        return

    if data.startswith("reviews_"):
        parts = data.split("_", 2)
        if len(parts) != 3:
            return
        _, media_t, mid_str = parts
        try:
            mid = int(mid_str)
        except ValueError:
            return
        rev_data = get_reviews(mid, media_t, lang)
        reviews = rev_data.get("results", [])[:5]
        if not reviews:
            await safe_edit(q, t(lang, "no_reviews"), reply_markup=back_keyboard(lang))
            return
        text = t(lang, "review_title")
        for rev in reviews:
            text += format_review(rev, lang) + "\n\n"
        await safe_edit(q, text[:4096], reply_markup=back_keyboard(lang))
        return

    if data.startswith("collection_"):
        try:
            coll_id = int(data.split("_", 1)[1])
        except ValueError:
            return
        coll = get_collection(coll_id, lang)
        if not coll:
            await safe_edit(q, t(lang, "no_collection"), reply_markup=back_keyboard(lang))
            return
        name = coll.get("name", "")
        overview = (coll.get("overview") or "")[:300]
        parts_list = coll.get("parts", [])
        text = t(lang, "collection_title", name=name)
        if overview:
            text += f"📖 {overview}\n\n"
        buttons = []
        for item in parts_list[:10]:
            title = item.get("title") or item.get("name") or "?"
            year = (item.get("release_date") or "")[:4]
            rating = float(item.get("vote_average") or 0)
            text += f"🎬 *{title}* ({year}) — {rating:.1f}⭐\n"
            buttons.append([InlineKeyboardButton(
                f"🎬 {title[:32]}", callback_data=f"detail_movie_{item['id']}"
            )])
        buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
        await safe_edit(q, text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data.startswith("person_"):
        try:
            pid = int(data.split("_", 1)[1])
        except ValueError:
            return
        person = get_person(pid, lang)
        if not person:
            await safe_edit(q, t(lang, "not_found"), reply_markup=back_keyboard(lang))
            return
        text = format_person_card(person, lang)
        name = person.get("name", "")
        movie_credits = person.get("movie_credits", {}).get("cast", [])
        tv_credits = person.get("tv_credits", {}).get("cast", [])
        all_credits = sorted(
            movie_credits[:15] + tv_credits[:10],
            key=lambda x: float(x.get("popularity") or 0),
            reverse=True,
        )[:10]
        buttons = []
        for item in all_credits:
            title = item.get("title") or item.get("name") or "?"
            media_t = "movie" if "title" in item else "tv"
            icon = "🎬" if media_t == "movie" else "📺"
            year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
            buttons.append([InlineKeyboardButton(
                f"{icon} {title[:32]} ({year})", callback_data=f"detail_{media_t}_{item['id']}"
            )])
        buttons.append([InlineKeyboardButton(t(lang, "btn_home"), callback_data="main_menu")])
        await safe_edit(q, text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if data.startswith("hist_search_"):
        encoded = data[len("hist_search_"):]
        try:
            query = urllib.parse.unquote(encoded)[:MAX_SEARCH_LEN]
        except Exception:
            return
        if len(query) < 2:
            return
        await q.edit_message_text(t(lang, "searching", q=query), parse_mode=ParseMode.MARKDOWN)
        search_data = search_movies(query, lang=lang)
        results = [r for r in search_data.get("results", []) if r.get("media_type") in ("movie", "tv")]
        add_to_history(user.id, query)
        if not results:
            await safe_edit(q, t(lang, "no_results", q=query), reply_markup=back_keyboard(lang))
            return
        total = search_data.get("total_pages", 1)
        count = search_data.get("total_results", 0)
        text = t(lang, "results_title", q=query, count=count)
        for i, item in enumerate(results[:5], 1):
            title = item.get("title") or item.get("name") or "?"
            year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
            rating = float(item.get("vote_average") or 0)
            media = item.get("media_type", "movie")
            icon = "🎬" if media == "movie" else "📺"
            text += f"{i}. {icon} *{title}* ({year}) — {rating:.1f}⭐\n"
        await safe_edit(q, text, reply_markup=results_keyboard(results, 1, total, query, lang))
        return

    if data.startswith("search_"):
        parts = data.split("_", 2)
        if len(parts) == 3:
            _, encoded_query, page_str = parts
            try:
                page = int(page_str)
                if not (1 <= page <= MAX_PAGE):
                    return
            except ValueError:
                return
            try:
                query = urllib.parse.unquote(encoded_query)[:MAX_SEARCH_LEN]
            except Exception:
                return
            result = search_movies(query, page, lang)
            results = [r for r in result.get("results", []) if r.get("media_type") in ("movie", "tv")]
            total = result.get("total_pages", 1)
            count = result.get("total_results", 0)
            text = t(lang, "results_title", q=query, count=count)
            text += t(lang, "page", page=page) + "\n\n"
            for i, item in enumerate(results[:5], 1):
                title = item.get("title") or item.get("name") or "?"
                year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
                rating = float(item.get("vote_average") or 0)
                votes = int(item.get("vote_count") or 0)
                icon = "🎬" if item.get("media_type") == "movie" else "📺"
                text += f"{i}. {icon} *{title}* ({year}) — {rating:.1f}⭐ ({format_number(votes)})\n"
            await safe_edit(
                q, text,
                reply_markup=results_keyboard(results, page, total, query, lang),
            )
        return

    if data == "admin_panel":
        if not is_admin(user.id):
            await q.answer(t(lang, "no_permission"), show_alert=True)
            return
        await admin_cmd(update, ctx)
        return

    if data == "admin_broadcast":
        if not is_admin(user.id):
            await q.answer(t(lang, "no_permission"), show_alert=True)
            return
        _broadcast_pending[user.id] = "__awaiting__"
        await safe_edit(q, t(lang, "broadcast_prompt"), reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(t(lang, "btn_cancel"), callback_data="admin_broadcast_cancel")
        ]]))
        return

    if data == "admin_broadcast_confirm":
        if not is_admin(user.id):
            return
        msg = _broadcast_pending.pop(user.id, None)
        if not msg or msg == "__awaiting__":
            return
        all_users = get_all_users()
        sent = 0
        failed = 0
        for uid in all_users:
            try:
                await ctx.bot.send_message(uid, msg, parse_mode=ParseMode.MARKDOWN)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
        text = t(lang, "broadcast_sent", n=sent)
        if failed:
            text += f"\n❌ Yuborilmadi: {failed}"
        await safe_edit(q, text, reply_markup=admin_keyboard(lang))
        return

    if data == "admin_broadcast_cancel":
        _broadcast_pending.pop(user.id, None)
        await safe_edit(q, t(lang, "cancelled"), reply_markup=admin_keyboard(lang))
        return

    if data == "admin_stats":
        if not is_admin(user.id):
            return
        today = datetime.now().strftime("%Y-%m-%d")
        text = "📊 *Global Stats*\n\n"
        text += f"👥 Total users: {len(_user_data_cache)}\n"
        text += f"🔍 Total searches: {_stats.get('total_searches', 0)}\n"
        text += f"📅 Today searches: {_today_searches.get(today, 0)}\n"
        text += f"📦 Cache items: {len(_tmdb_cache)}\n"
        text += f"🔄 Rate limit entries: {len(_rate_limit_data)}\n"
        await safe_edit(q, text, reply_markup=admin_keyboard(lang))
        return

    if data == "admin_clear_cache":
        if not is_admin(user.id):
            return
        cleared = len(_tmdb_cache)
        _tmdb_cache.clear()
        await q.answer(f"✅ {cleared} cache items cleared", show_alert=True)
        return


async def inline_query_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    query = (update.inline_query.query or "").strip()[:80]
    if len(query) < 2:
        return
    user = update.inline_query.from_user
    lang = await get_lang(user.id)
    data = search_movies(query, lang=lang)
    results = [r for r in data.get("results", []) if r.get("media_type") in ("movie", "tv")][:10]
    inline_results = []
    for item in results:
        title = item.get("title") or item.get("name") or "?"
        media = item.get("media_type", "movie")
        year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
        rating = float(item.get("vote_average") or 0)
        poster = item.get("poster_path", "")
        overview = (item.get("overview") or "")[:200]
        icon = "🎬" if media == "movie" else "📺"
        thumb = f"{TMDB_W342}{poster}" if poster else None
        msg_text = format_movie_card(item, lang)
        vote_count = int(item.get("vote_count") or 0)
        description = f"⭐{rating:.1f} ({format_number(vote_count)}) · {year} · {overview}"

        result = InlineQueryResultArticle(
            id=f"{media}_{item['id']}",
            title=f"{icon} {title} ({year})",
            description=description[:256],
            thumbnail_url=thumb,
            input_message_content=InputTextMessageContent(
                message_text=msg_text[:4096], parse_mode=ParseMode.MARKDOWN
            ),
        )
        inline_results.append(result)

    try:
        await update.inline_query.answer(inline_results, cache_time=INLINE_CACHE)
    except Exception as e:
        log.warning(f"inline answer error: {e}")


async def unknown(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    lang = await get_lang(user.id)
    await safe_reply(update, t(lang, "unknown"), reply_markup=main_keyboard(lang, is_admin=is_admin(user.id)))


async def error_handler(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    log.error(f"Exception: {ctx.error}", exc_info=ctx.error)
    if isinstance(ctx.error, RetryAfter):
        await asyncio.sleep(ctx.error.retry_after)


async def set_bot_commands(app: Application) -> None:
    commands_uz = [
        BotCommand("start", "Bosh menyu"),
        BotCommand("trending", "Haftalik trendlar"),
        BotCommand("top", "Eng baholangan kinolar"),
        BotCommand("new", "Hozir kinoteatrlarda"),
        BotCommand("series", "Mashhur seriallar"),
        BotCommand("anime", "Mashhur animeler"),
        BotCommand("upcoming", "Tez orada chiqadigan filmlar"),
        BotCommand("top10", "Top 10 bugungi"),
        BotCommand("watchlist", "Ko'rish ro'yxati"),
        BotCommand("favorites", "Sevimlilar"),
        BotCommand("history", "Qidiruv tarixi"),
        BotCommand("stats", "Mening statistikam"),
        BotCommand("lang", "Tilni o'zgartirish"),
        BotCommand("help", "Yordam"),
    ]
    try:
        await app.bot.set_my_commands(commands_uz)
    except Exception as e:
        log.warning(f"set commands error: {e}")


application: Application = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global application

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("lang", lang_cmd))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CommandHandler("trending", trending_cmd))
    application.add_handler(CommandHandler("top", top_rated_cmd))
    application.add_handler(CommandHandler("new", now_playing_cmd))
    application.add_handler(CommandHandler("series", popular_tv_cmd))
    application.add_handler(CommandHandler("top10", top10_cmd))
    application.add_handler(CommandHandler("upcoming", upcoming_cmd))
    application.add_handler(CommandHandler("anime", anime_cmd))
    application.add_handler(CommandHandler("watchlist", watchlist_cmd))
    application.add_handler(CommandHandler("favorites", favorites_cmd))
    application.add_handler(CommandHandler("history", history_cmd))
    application.add_handler(CommandHandler("stats", stats_cmd))
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(CallbackQueryHandler(callback_handler))
    application.add_handler(InlineQueryHandler(inline_query_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, search_message))
    application.add_handler(MessageHandler(filters.COMMAND, unknown))
    application.add_error_handler(error_handler)

    await application.initialize()
    await application.start()
    await set_bot_commands(application)

    if WEBHOOK_URL:
        webhook_endpoint = f"{WEBHOOK_URL}/webhook/{WEBHOOK_SECRET}"
        await application.bot.set_webhook(
            url=webhook_endpoint,
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
            secret_token=WEBHOOK_SECRET,
            max_connections=100,
        )
        log.info(f"Webhook set: {webhook_endpoint[:60]}...")
    else:
        await application.updater.start_polling(
            drop_pending_updates=True,
            allowed_updates=Update.ALL_TYPES,
        )
        log.info("Polling mode active")

    log.info(f"CineMate Robot v{BOT_VERSION} started")
    yield

    if WEBHOOK_URL:
        await application.bot.delete_webhook()
    elif application.updater.running:
        await application.updater.stop()
    await application.stop()
    await application.shutdown()
    log.info("Bot stopped")


fastapi_app = FastAPI(
    title="CineMate Robot",
    version=BOT_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://telegram.org", "https://web.telegram.org"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)


@fastapi_app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@fastapi_app.get("/")
async def index():
    return {
        "status": "ok",
        "bot": "CineMate Robot",
        "version": BOT_VERSION,
        "time": datetime.utcnow().isoformat(),
    }


@fastapi_app.get("/health")
async def health():
    return {
        "status": "ok",
        "bot": "CineMate Robot",
        "users": len(_user_data_cache),
        "cache": len(_tmdb_cache),
        "uptime": datetime.utcnow().isoformat(),
    }


@fastapi_app.get("/metrics")
async def metrics(request: Request):
    auth = request.headers.get("Authorization", "")
    if not WEBHOOK_SECRET or auth != f"Bearer {WEBHOOK_SECRET}":
        raise HTTPException(status_code=401, detail="Unauthorized")
    today = datetime.now().strftime("%Y-%m-%d")
    return {
        "users_total": len(_user_data_cache),
        "searches_total": _stats.get("total_searches", 0),
        "searches_today": _today_searches.get(today, 0),
        "cache_items": len(_tmdb_cache),
        "rate_limit_entries": len(_rate_limit_data),
        "version": BOT_VERSION,
    }


@fastapi_app.post("/webhook/{secret}")
async def webhook(secret: str, request: Request):
    if not WEBHOOK_SECRET or secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")

    tg_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if tg_secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid secret")

    content_type = request.headers.get("content-type", "")
    if "application/json" not in content_type:
        raise HTTPException(status_code=400, detail="Bad content type")

    try:
        body = await request.body()
        if len(body) > 1_000_000:
            raise HTTPException(status_code=413, detail="Payload too large")
        update = Update.de_json(json.loads(body), application.bot)
        await application.process_update(update)
        return Response(status_code=200)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    except Exception as e:
        log.error(f"Webhook processing error: {type(e).__name__}")
        return Response(status_code=200)


if __name__ == "__main__":
    import sys
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    uvicorn.run(
        "bot:fastapi_app",
        host="0.0.0.0",
        port=PORT,
        log_level="info",
        access_log=False,
        workers=1,
    )