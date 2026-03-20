import json
import logging
import os
import random
from html import escape

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ConversationHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

ASK_CHILD_NAME = 1
DATA_FILE = "numbers_data.json"

logging.basicConfig(
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "")
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else None
MAX_NUMBER = 99
MIN_NUMBER = 1

if not TOKEN:
    raise RuntimeError("Environment variable BOT_TOKEN is required.")


def get_main_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        ["Получить номер", "Мой номер"],
        ["Список номеров", "Освободить мой номер"],
        ["Сбросить все номера"],
    ]
    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        one_time_keyboard=False,
        is_persistent=True,
        input_field_placeholder="Выбери действие",
    )


def normalize_name(name: str) -> str:
    return " ".join(name.strip().split()).casefold()


def initial_data() -> dict:
    numbers = list(range(MIN_NUMBER, MAX_NUMBER + 1))
    random.shuffle(numbers)
    return {
        "available_numbers": numbers,
        "assigned_by_user": {},
        "assigned_by_name": {},
    }


def load_data() -> dict:
    if not os.path.exists(DATA_FILE):
        return initial_data()

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            logger.warning("Некорректный формат файла данных. Создаю новый.")
            return initial_data()

        data.setdefault("available_numbers", [])
        data.setdefault("assigned_by_user", {})
        data.setdefault("assigned_by_name", {})
        return data
    except (OSError, json.JSONDecodeError):
        logger.warning("Не удалось прочитать файл данных. Создаю новый.")
        return initial_data()


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


data_store = load_data()


def is_private(update: Update) -> bool:
    return bool(update.effective_chat and update.effective_chat.type == ChatType.PRIVATE)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update):
        return

    text = (
        "Привет! Я личный бот для выдачи игровых номеров от 1 до 99.\n\n"
        "Нажми «Получить номер», затем введи имя и фамилию ребёнка.\n"
        "Номер выдаётся случайно и без повторов."
    )
    await update.message.reply_text(text, reply_markup=get_main_keyboard())


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update):
        return

    text = (
        "Как пользоваться:\n"
        "1. Нажми «Получить номер»\n"
        "2. Введи имя ребёнка\n"
        "3. Получи случайный свободный номер\n\n"
        "Кнопки:\n"
        "• «Мой номер»\n"
        "• «Список номеров»\n"
        "• «Освободить мой номер»\n"
        "• «Сбросить все номера» — только для администратора"
    )
    await update.message.reply_text(text, reply_markup=get_main_keyboard())


async def start_get_number(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not is_private(update) or not update.effective_user:
        return ConversationHandler.END

    user_id = str(update.effective_user.id)
    assigned_by_user = data_store["assigned_by_user"]

    if user_id in assigned_by_user:
        entry = assigned_by_user[user_id]
        await update.message.reply_text(
            f"У тебя уже есть номер:\n{entry['child_name']} — {entry['number']}",
            reply_markup=get_main_keyboard(),
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "Введи имя и фамилию ребёнка.\n\nНапример:\nИван Петров\n\nДля отмены: /cancel",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ASK_CHILD_NAME


async def receive_child_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not is_private(update) or not update.effective_user:
        return ConversationHandler.END

    child_name = " ".join(update.message.text.strip().split())
    normalized = normalize_name(child_name)
    user_id = str(update.effective_user.id)

    if len(child_name) < 2:
        await update.message.reply_text("Имя слишком короткое. Введи корректное имя.")
        return ASK_CHILD_NAME

    available_numbers = data_store["available_numbers"]
    assigned_by_user = data_store["assigned_by_user"]
    assigned_by_name = data_store["assigned_by_name"]

    if user_id in assigned_by_user:
        entry = assigned_by_user[user_id]
        await update.message.reply_text(
            f"У тебя уже есть номер:\n{entry['child_name']} — {entry['number']}",
            reply_markup=get_main_keyboard(),
        )
        return ConversationHandler.END

    if normalized in assigned_by_name:
        entry = assigned_by_name[normalized]
        await update.message.reply_text(
            f"Для ребёнка {entry['child_name']} номер уже выдан: {entry['number']}",
            reply_markup=get_main_keyboard(),
        )
        return ConversationHandler.END

    if not available_numbers:
        await update.message.reply_text(
            "Свободных номеров больше нет.",
            reply_markup=get_main_keyboard(),
        )
        return ConversationHandler.END

    number = available_numbers.pop()
    assigned_by_user[user_id] = {"child_name": child_name, "number": number}
    assigned_by_name[normalized] = {
        "child_name": child_name,
        "number": number,
        "user_id": user_id,
    }
    save_data(data_store)

    await update.message.reply_text(
        f"Готово 🎉\n{child_name} получает номер: {number}",
        reply_markup=get_main_keyboard(),
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message and is_private(update):
        await update.message.reply_text("Действие отменено.", reply_markup=get_main_keyboard())
    return ConversationHandler.END


async def my_number(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update) or not update.effective_user:
        return

    user_id = str(update.effective_user.id)
    assigned_by_user = data_store["assigned_by_user"]

    if user_id not in assigned_by_user:
        await update.message.reply_text("У тебя пока нет номера.", reply_markup=get_main_keyboard())
        return

    entry = assigned_by_user[user_id]
    await update.message.reply_text(
        f"Твой номер:\n{entry['child_name']} — {entry['number']}",
        reply_markup=get_main_keyboard(),
    )


async def list_numbers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update):
        return

    assigned_by_name = data_store["assigned_by_name"]
    if not assigned_by_name:
        await update.message.reply_text("Пока ни один номер не выдан.", reply_markup=get_main_keyboard())
        return

    players = sorted(assigned_by_name.values(), key=lambda x: x["number"])
    lines = ["<b>Выданные номера</b>", ""]
    for player in players:
        lines.append(f"<code>{str(player['number']).rjust(2)}</code> — {escape(player['child_name'])}")

    await update.message.reply_text(
        "\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_keyboard(),
    )


async def free_my_number(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update) or not update.effective_user:
        return

    user_id = str(update.effective_user.id)
    assigned_by_user = data_store["assigned_by_user"]
    assigned_by_name = data_store["assigned_by_name"]
    available_numbers = data_store["available_numbers"]

    if user_id not in assigned_by_user:
        await update.message.reply_text("У тебя нет номера для освобождения.", reply_markup=get_main_keyboard())
        return

    entry = assigned_by_user.pop(user_id)
    child_name = entry["child_name"]
    number = entry["number"]
    assigned_by_name.pop(normalize_name(child_name), None)
    available_numbers.append(number)
    available_numbers.sort()
    save_data(data_store)

    await update.message.reply_text(
        f"Номер освобождён:\n{child_name} — {number}",
        reply_markup=get_main_keyboard(),
    )


async def reset_all(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update) or not update.effective_user:
        return

    if ADMIN_ID is None or update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("У тебя нет прав для сброса.", reply_markup=get_main_keyboard())
        return

    data_store.clear()
    data_store.update(initial_data())
    save_data(data_store)

    await update.message.reply_text("Все номера сброшены.", reply_markup=get_main_keyboard())


async def export_numbers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update):
        return

    assigned_by_name = data_store["assigned_by_name"]
    if not assigned_by_name:
        await update.message.reply_text("Экспорт пуст: номера ещё не выданы.", reply_markup=get_main_keyboard())
        return

    players = sorted(assigned_by_name.values(), key=lambda x: x["number"])
    filename = "numbers_export.csv"
    with open(filename, "w", encoding="utf-8-sig") as f:
        f.write("Номер;Игрок\n")
        for player in players:
            f.write(f"{player['number']};{player['child_name']}\n")

    with open(filename, "rb") as f:
        await update.message.reply_document(
            document=f,
            filename=filename,
            caption="Экспорт номеров",
            reply_markup=get_main_keyboard(),
        )


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not is_private(update):
        return

    text = update.message.text
    if text == "Мой номер":
        await my_number(update, context)
    elif text == "Список номеров":
        await list_numbers(update, context)
    elif text == "Освободить мой номер":
        await free_my_number(update, context)
    elif text == "Сбросить все номера":
        await reset_all(update, context)
    else:
        await update.message.reply_text("Выбери действие кнопками ниже.", reply_markup=get_main_keyboard())


def main() -> None:
    app = ApplicationBuilder().token(TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^Получить номер$"), start_get_number)],
        states={
            ASK_CHILD_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_child_name)]
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("export", export_numbers))
    app.add_handler(conv_handler)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    logger.info("Бот запущен...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
