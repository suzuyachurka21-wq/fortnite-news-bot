
import os
import logging
import asyncio
import json
import re
import hashlib
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)
from telegram.constants import ParseMode

import feedparser
import httpx

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

TOKEN = os.getenv("BOT_TOKEN")
SUBSCRIBERS_FILE = Path("subscribers.json")
SEEN_FILE = Path("seen.json")

KEYWORDS = [
    "pirate shop access token",
    "pirate shop token",
    "pirate token",
    "pirate shop",
    "pirate access",
    "pirate item shop",
    "pirate store token",
    "pirate shop leak",
    "pirate shop rumor",
    "pirate shop rumors",
    "fortnite pirate shop",
    "fortnite pirate token",
    "fortnite pirate store",
    "pirate shop datamine",
    "pirate shop unreleased",
    "pirate shop coming soon",
    "pirate shop speculation",
    "пиратский токен",
    "пиратский магазин",
    "пиратский магазин fortnite",
    "утечка пиратского магазина",
    "слухи о пиратском магазине",
]


RSS_FEEDS = [
    # Reddit — утечки и обсуждения
    "https://www.reddit.com/r/FortniteLeaks/.rss",
    "https://www.reddit.com/r/FortniteBR/.rss",
    "https://www.reddit.com/r/FortniteCompetitive/.rss",
    "https://www.reddit.com/r/FortniteCreative/.rss",

    # Google News — разные варианты поиска
    "https://news.google.com/rss/search?q=Fortnite+pirate+shop&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=Fortnite+pirate+token&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=Fortnite+pirate+shop+leak&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=Fortnite+pirate+shop+rumor&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=Fortnite+pirate+shop+datamine&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=%22Pirate+Shop+Access+Token%22&hl=en-US&gl=US&ceid=US:en",
]

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default

subscribers = set(load_json(SUBSCRIBERS_FILE, []))
seen = set(load_json(SEEN_FILE, []))

def save_data():
    SUBSCRIBERS_FILE.write_text(
        json.dumps(sorted(subscribers)),
        encoding="utf-8"
    )
    SEEN_FILE.write_text(
        json.dumps(sorted(seen)),
        encoding="utf-8"
    )

def relevant(text):
    text = text.lower()
    return any(keyword in text for keyword in KEYWORDS)

def classify(text):
    text = text.lower()

    if any(word in text for word in [
        "official", "confirmed", "epic games confirmed",
        "официально", "подтверждено"
    ]):
        return "🟢 ОФИЦИАЛЬНО / ПОДТВЕРЖДЕНО"

    if any(word in text for word in [
        "leak", "leaked", "datamine", "datamined",
        "утечка", "слив", "датамайн"
    ]):
        return "🔴 УТЕЧКА"

    if any(word in text for word in [
        "rumor", "rumour", "speculation", "rumored",
        "слух", "предположение", "возможно"
    ]):
        return "🟠 СЛУХ / ПРЕДПОЛОЖЕНИЕ"

    return "🟡 НЕПРОВЕРЕННАЯ ИНФОРМАЦИЯ"

async def translate_to_russian(text):
    if not text:
        return ""

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                "https://api.mymemory.translated.net/get",
                params={
                    "q": text[:450],
                    "langpair": "en|ru",
                },
            )
            response.raise_for_status()
            data = response.json()

            if data.get("responseStatus") == 200:
                return data["responseData"]["translatedText"]

    except Exception:
        logging.exception("Ошибка перевода")

    return text



async def fetch_news():
    articles = []
    checked_feeds = 0
    failed_feeds = 0
    total_entries = 0
    matched_entries = 0

    async with httpx.AsyncClient(
        timeout=20,
        headers={"User-Agent": "FortniteTokenNewsBot/1.0"}
    ) as client:

        for feed_url in RSS_FEEDS:
            checked_feeds += 1
            try:
                response = await client.get(feed_url)
                response.raise_for_status()

                feed = feedparser.parse(response.text)

                for entry in feed.entries:
                    total_entries += 1

                    title = entry.get("title", "")
                    summary = entry.get("summary", "")
                    link = entry.get("link", "")

                    content = title + " " + summary

                    if not relevant(content):
                        continue

                    article_id = hashlib.sha256(
                        (link or content).encode("utf-8")
                    ).hexdigest()

                    if article_id in seen:
                        continue

                    matched_entries += 1

                    articles.append({
                        "id": article_id,
                        "title": title,
                        "summary": summary,
                        "link": link,
                    })

            except Exception:
                failed_feeds += 1
                logging.exception("Ошибка чтения RSS: %s", feed_url)

    logging.info(
        "ПОИСК: источников=%s, ошибок=%s, публикаций=%s, "
        "подходящих новых=%s",
        checked_feeds,
        failed_feeds,
        total_entries,
        matched_entries,
    )

    return articles


async def send_news(app):
    articles = await fetch_news()

    for article in articles:
        title = await translate_to_russian(article["title"])
        summary = await translate_to_russian(article["summary"])

        message = (
            f"🏴‍☠️ <b>Новости Pirate Shop Access Token</b>\n\n"
            f"{classify(article['title'] + ' ' + article['summary'])}\n\n"
            f"<b>{title}</b>\n\n"
            f"{summary[:2500]}\n\n"
            f"🔗 <a href=\"{article['link']}\">Источник</a>"
        )

        for chat_id in list(subscribers):
            try:
                await app.bot.send_message(
                    chat_id=chat_id,
                    text=message,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
            except Exception:
                logging.exception("Не удалось отправить сообщение")

        seen.add(article["id"])
        save_data()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    subscribers.add(update.effective_chat.id)
    save_data()

    await update.message.reply_text(
        "🏴‍☠️ Привет!\n\n"
        "Ты подписался на отслеживание Pirate Shop Access Token!\n\n"
        "Я буду искать публикации о токене и отправлять их сюда.\n\n"
        "Команды:\n"
        "/news — проверить новости\n"
        "/stop — отписаться"
    )

async def stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    subscribers.discard(update.effective_chat.id)
    save_data()
    await update.message.reply_text("Ты отписался от новостей. 👋")

async def news(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔎 Ищу публикации о пиратском токене...")
    await send_news(context.application)
    await update.message.reply_text("✅ Проверкахуй завершена.")

async def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stop", stop))
    app.add_handler(CommandHandler("news", news))

    await app.initialize()
    await app.start()
    await app.updater.start_polling()

    while True:
        await send_news(app)
        await asyncio.sleep(900)

if __name__ == "__main__":
    asyncio.run(main())
