# Pump Exhaustion Bot

Telegram-бот, который ищет сильные пампы на **Binance + Bybit** и ловит момент, когда покупатели выдыхаются (падает Open Interest).

## Возможности

- Кнопки управления (не нужно запоминать команды)
- Скан сильных пампов за 24h
- Ручное и автоматическое добавление в мониторинг
- Алерты при падении OI («топливо кончилось»)
- Поддержка Binance Futures и Bybit Linear

## Быстрый старт

1. Создай бота у [@BotFather](https://t.me/BotFather), скопируй токен
2. Узнай свой `chat_id` (например через @userinfobot)

```bash
git clone https://github.com/skyflexe/pump-exhaustion-bot.git
cd pump-exhaustion-bot
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# заполни TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID
python bot.py
```

## Кнопки

| Кнопка | Действие |
|--------|----------|
| 🔍 Скан пампов | Показать топ растущих монет + кнопки «добавить» |
| ➕ Добавить | Ввести символ вручную |
| 📋 Watchlist | Список + кнопки удаления |
| ➖ Убрать | Удаление из списка |
| 📊 Статус | Параметры бота |

## Настройки (.env)

```env
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
ALLOWED_USER_IDS=          # опционально, через запятую
PUMP_THRESHOLD_24H=80
OI_DROP_THRESHOLD_PCT=8
MIN_VOLUME_USDT=5000000
SCAN_INTERVAL_MINUTES=10
MONITOR_INTERVAL_SECONDS=60
```

## Важно

Это эвристика, не финансовый совет. Ложные сигналы будут. Используй на свой страх и риск.

MIT License.
