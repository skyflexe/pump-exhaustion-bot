"""
Telegram bot with buttons + background monitoring (Binance + Bybit).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from binance_client import BinanceClient
from bybit_client import BybitClient
from config import settings
from monitor import (
    auto_add_pumps,
    check_all_watched,
    format_signal,
    scan_pumps,
)
from storage import (
    add_to_watchlist,
    list_watchlist,
    remove_from_watchlist,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

bot = Bot(token=settings.telegram_bot_token)
dp = Dispatcher(storage=MemoryStorage())
binance = BinanceClient()
bybit = BybitClient()
scheduler = AsyncIOScheduler()

_last_alert: dict[str, float] = {}


class AddState(StatesGroup):
    waiting_symbol = State()


def main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📋 Watchlist"), KeyboardButton(text="🔍 Скан пампов")],
            [KeyboardButton(text="➕ Добавить"), KeyboardButton(text="➖ Убрать")],
            [KeyboardButton(text="📊 Статус"), KeyboardButton(text="ℹ️ Помощь")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def watchlist_inline(wl: dict) -> InlineKeyboardMarkup:
    rows = []
    for sym in sorted(wl.keys())[:20]:
        rows.append([
            InlineKeyboardButton(text=f"❌ {sym}", callback_data=f"rm:{sym}")
        ])
    if not rows:
        rows = [[InlineKeyboardButton(text="Список пуст", callback_data="noop")]]
    rows.append([InlineKeyboardButton(text="🔄 Обновить", callback_data="list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pumps_inline(pumps: list) -> InlineKeyboardMarkup:
    rows = []
    for sym, chg, vol, _ex in pumps[:12]:
        rows.append([
            InlineKeyboardButton(
                text=f"➕ {sym}  +{chg:.0f}%",
                callback_data=f"add:{sym}",
            )
        ])
    rows.append([InlineKeyboardButton(text="🔄 Ещё раз", callback_data="scan")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _is_allowed(user_id: int) -> bool:
    allowed = settings.allowed_ids
    if not allowed:
        return True
    return user_id in allowed


@dp.message(Command("start"))
async def cmd_start(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    await message.answer(
        "🚀 <b>Pump Exhaustion Bot</b>\n\n"
        "Слежу за сильными пампами на Binance + Bybit.\n"
        "Когда OI начинает падать — присылаю алерт «топливо кончилось».\n\n"
        "Управление кнопками ниже 👇",
        parse_mode="HTML",
        reply_markup=main_kb(),
    )


@dp.message(F.text == "ℹ️ Помощь")
@dp.message(Command("help"))
async def cmd_help(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    await message.answer(
        "<b>Как пользоваться</b>\n\n"
        "• <b>Скан пампов</b> — показать монеты с сильным ростом за 24h\n"
        "• <b>Добавить</b> — вручную поставить монету на мониторинг\n"
        "• <b>Watchlist</b> — что сейчас мониторится (можно удалять кнопками)\n"
        "• Алерты приходят сами, когда OI заметно падает\n\n"
        "Пороги настраиваются в .env на сервере.",
        parse_mode="HTML",
        reply_markup=main_kb(),
    )


@dp.message(F.text == "📊 Статус")
@dp.message(Command("status"))
async def cmd_status(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    wl = list_watchlist()
    await message.answer(
        f"🟢 Бот работает\n"
        f"В мониторинге: <b>{len(wl)}</b> монет\n"
        f"Биржи: Binance + Bybit\n"
        f"Скан каждые {settings.scan_interval_minutes} мин\n"
        f"Проверка сигналов каждые {settings.monitor_interval_seconds} сек\n"
        f"Порог пампа: +{settings.pump_threshold_24h}%\n"
        f"Порог падения OI: {settings.oi_drop_threshold_pct}%",
        parse_mode="HTML",
        reply_markup=main_kb(),
    )


@dp.message(F.text == "📋 Watchlist")
@dp.message(Command("list"))
async def cmd_list(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    wl = list_watchlist()
    if not wl:
        await message.answer(
            "Watchlist пуст.\nНажми «🔍 Скан пампов» или «➕ Добавить».",
            reply_markup=main_kb(),
        )
        return
    lines = ["📋 <b>Watchlist</b>:\n"]
    for sym, meta in sorted(wl.items()):
        src = meta.get("source", "?")
        pump = meta.get("pump_pct_24h", 0)
        extra = f", +{pump:.0f}%" if pump else ""
        lines.append(f"• <code>{sym}</code> ({src}{extra})")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=watchlist_inline(wl),
    )


@dp.message(F.text == "🔍 Скан пампов")
@dp.message(Command("scan"))
async def cmd_scan(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    await message.answer("🔍 Сканирую Binance + Bybit...")
    try:
        pumps = await scan_pumps(binance, bybit)
        if not pumps:
            await message.answer(
                "Сильных пампов по текущим фильтрам не найдено.",
                reply_markup=main_kb(),
            )
            return
        lines = ["🔥 <b>Топ пампы (24h)</b>\nНажми кнопку, чтобы добавить в мониторинг:\n"]
        for sym, chg, vol, ex in pumps[:12]:
            lines.append(f"• <code>{sym}</code>  <b>+{chg:.1f}%</b>  ({ex})  {vol/1e6:.1f}M")
        await message.answer(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=pumps_inline(pumps),
        )
    except Exception as e:
        logger.exception("scan failed")
        await message.answer(f"Ошибка скана: {e}", reply_markup=main_kb())


@dp.message(F.text == "➕ Добавить")
async def btn_add(message: Message, state: FSMContext):
    if not _is_allowed(message.from_user.id):
        return
    await state.set_state(AddState.waiting_symbol)
    await message.answer(
        "Введи символ монеты (например <code>EVAA</code> или <code>EVAAUSDT</code>):",
        parse_mode="HTML",
    )


@dp.message(AddState.waiting_symbol)
async def process_add_symbol(message: Message, state: FSMContext):
    if not _is_allowed(message.from_user.id):
        return
    text = (message.text or "").strip().upper()
    if not text or text.startswith(("📋", "🔍", "➕", "➖", "📊", "ℹ️")):
        await state.clear()
        await message.answer("Отменено.", reply_markup=main_kb())
        return
    symbol = text if text.endswith("USDT") else text + "USDT"
    add_to_watchlist(symbol, source="manual")
    await state.clear()
    await message.answer(
        f"✅ Добавил <b>{symbol}</b> в мониторинг.",
        parse_mode="HTML",
        reply_markup=main_kb(),
    )


@dp.message(F.text == "➖ Убрать")
async def btn_remove(message: Message):
    if not _is_allowed(message.from_user.id):
        return
    wl = list_watchlist()
    if not wl:
        await message.answer("Watchlist пуст.", reply_markup=main_kb())
        return
    await message.answer(
        "Нажми на монету, чтобы убрать из мониторинга:",
        reply_markup=watchlist_inline(wl),
    )


@dp.message(Command("add"))
async def cmd_add(message: Message, command: CommandObject):
    if not _is_allowed(message.from_user.id):
        return
    if not command.args:
        await message.answer("Использование: /add EVAAUSDT")
        return
    symbol = command.args.strip().upper()
    if not symbol.endswith("USDT"):
        symbol += "USDT"
    add_to_watchlist(symbol, source="manual")
    await message.answer(f"✅ Добавил <b>{symbol}</b>.", parse_mode="HTML", reply_markup=main_kb())


@dp.message(Command("remove"))
async def cmd_remove(message: Message, command: CommandObject):
    if not _is_allowed(message.from_user.id):
        return
    if not command.args:
        await message.answer("Использование: /remove EVAAUSDT")
        return
    symbol = command.args.strip().upper()
    ok = remove_from_watchlist(symbol)
    if ok:
        await message.answer(f"🗑 Убрал <b>{symbol}</b>.", parse_mode="HTML", reply_markup=main_kb())
    else:
        await message.answer(f"Не нашёл {symbol}.", reply_markup=main_kb())


@dp.callback_query(F.data.startswith("add:"))
async def cb_add(callback: CallbackQuery):
    if not _is_allowed(callback.from_user.id):
        await callback.answer()
        return
    symbol = callback.data.split(":", 1)[1]
    add_to_watchlist(symbol, source="manual")
    await callback.answer(f"Добавил {symbol}")
    await callback.message.answer(
        f"✅ <b>{symbol}</b> теперь в мониторинге.",
        parse_mode="HTML",
        reply_markup=main_kb(),
    )


@dp.callback_query(F.data.startswith("rm:"))
async def cb_remove(callback: CallbackQuery):
    if not _is_allowed(callback.from_user.id):
        await callback.answer()
        return
    symbol = callback.data.split(":", 1)[1]
    remove_from_watchlist(symbol)
    await callback.answer(f"Убрал {symbol}")
    wl = list_watchlist()
    try:
        await callback.message.edit_reply_markup(reply_markup=watchlist_inline(wl))
    except Exception:
        pass
    await callback.message.answer(f"🗑 Убрал <b>{symbol}</b>.", parse_mode="HTML")


@dp.callback_query(F.data == "list")
async def cb_list(callback: CallbackQuery):
    if not _is_allowed(callback.from_user.id):
        await callback.answer()
        return
    wl = list_watchlist()
    await callback.answer()
    if not wl:
        await callback.message.answer("Watchlist пуст.", reply_markup=main_kb())
        return
    lines = ["📋 <b>Watchlist</b>:\n"] + [f"• <code>{s}</code>" for s in sorted(wl.keys())]
    await callback.message.answer("\n".join(lines), parse_mode="HTML", reply_markup=watchlist_inline(wl))


@dp.callback_query(F.data == "scan")
async def cb_scan(callback: CallbackQuery):
    await callback.answer("Сканирую...")
    await cmd_scan(callback.message)


@dp.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()


async def job_scan_and_add():
    try:
        added = await auto_add_pumps(binance, bybit)
        if added:
            text = "🆕 Автодобавление пампов:\n" + "\n".join(f"• {s}" for s in added)
            await bot.send_message(settings.telegram_chat_id, text)
    except Exception as e:
        logger.exception(f"job_scan_and_add: {e}")


async def job_check_signals():
    try:
        signals = await check_all_watched(binance, bybit)
        now = datetime.now(timezone.utc).timestamp()
        for sig in signals:
            last = _last_alert.get(sig.symbol, 0)
            if now - last < 45 * 60:
                continue
            await bot.send_message(settings.telegram_chat_id, format_signal(sig), parse_mode="HTML")
            _last_alert[sig.symbol] = now
            logger.info(f"Alert: {sig.symbol}")
    except Exception as e:
        logger.exception(f"job_check_signals: {e}")


async def on_startup():
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.error("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env")
        return
    logger.info("Starting scheduler...")
    scheduler.add_job(job_scan_and_add, "interval", minutes=settings.scan_interval_minutes, id="scan")
    scheduler.add_job(job_check_signals, "interval", seconds=settings.monitor_interval_seconds, id="monitor")
    scheduler.start()
    asyncio.create_task(job_scan_and_add())
    try:
        await bot.send_message(
            settings.telegram_chat_id,
            "🟢 Pump Exhaustion Bot запущен (Binance + Bybit).",
            reply_markup=main_kb(),
        )
    except Exception as e:
        logger.warning(f"Could not send startup message: {e}")


async def on_shutdown():
    scheduler.shutdown(wait=False)
    await binance.close()
    await bybit.close()
    await bot.session.close()


async def main():
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    logger.info("Bot starting...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
