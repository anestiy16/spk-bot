import os
import hashlib
import secrets
import asyncio
from typing import Optional, Dict, List

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "spk.db")
# Salt used for vote_hash. Set it in env for stronger isolation, but any value
# still keeps the hash one-way. Never store the salt together with user_id.
HASH_SALT = os.getenv("HASH_SALT", "spk-static-salt-change-me")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN env variable is required")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)


# ---------------------------------------------------------------------------
# Questions data (strictly as provided)
# ---------------------------------------------------------------------------
SCHOOL_QUESTIONS: List[Dict] = [
    {
        "text": "Как часто у вас в классе бывают ссоры, обиды или споры на повышенных тонах?",
        "options": ["Почти никогда", "Редко", "Часто", "Почти каждый день"],
    },
    {
        "text": "Бывает ли, что кого-то из ребят высмеивают, обсуждают за спиной или травят?",
        "options": ["Нет, у нас так не принято", "Очень редко", "Иногда бывает", "Да, регулярно"],
    },
    {
        "text": "Если ты пропустил школу или не понял тему, легко ли попросить помощи у одноклассников?",
        "options": ["Вообще не у кого спросить", "Спрошу только у 1–2 друзей", "Многие помогут", "Поможет почти любой"],
    },
    {
        "text": "Когда классу нужно сделать общее дело (выступление, субботник, конкурс), как вы работаете?",
        "options": ["Все ссорятся и скидывают друг на друга", "Делают 2–3 человека", "Половина участвует", "Дружно включаемся все"],
    },
    {
        "text": "Насколько легко вам договориться всем классом, например, куда пойти или что подарить?",
        "options": ["Всегда ругаемся и не можем решить", "Долго спорим, решают самые громкие", "Спорим, но находим компромисс", "Договариваемся быстро и спокойно"],
    },
    {
        "text": "Можешь ли ты свободно высказать свое мнение в классе, не боясь, что тебя засмеют?",
        "options": ["Точно нет", "Скорее нет", "Скорее да", "Да, совершенно спокойно"],
    },
    {
        "text": "Как бы ты описал атмосферу в вашем классе?",
        "options": ["Каждый сам по себе или враждуем", "Разбиты на кучки, которые не общаются", "Нормальная, рабочая", "Мы реально дружный класс"],
    },
    {
        "text": "Хочется ли тебе проводить время с классом вне уроков (поездки, прогулки)?",
        "options": ["Совсем нет", "Только со своей компанией", "Иногда можно", "Да, с удовольствием"],
    },
]

ADULT_QUESTIONS: List[Dict] = [
    {
        "text": "Как часто в коллективе возникают напряженные ситуации, скрытый саботаж или открытые конфликты?",
        "options": ["Практически никогда", "Редко", "Довольно часто", "Постоянно"],
    },
    {
        "text": "Как в команде обычно реагируют на чью-то ошибку в работе?",
        "options": ["Помогают исправить без негатива", "Спокойно указывают на ошибку", "Раздражаются, но молчат", "Ищут виноватого, критикуют"],
    },
    {
        "text": "Если у вас «горит» задача или сложный участок работы, насколько охотно коллеги подключатся помочь?",
        "options": ["Каждый занят только своим", "Помогут, только если попросит руководитель", "Помогут близкие коллеги", "Взаимовыручка — норма для нас"],
    },
    {
        "text": "Насколько легко и открыто проходит обмен информацией между сотрудниками/отделами?",
        "options": ["Информацию утаивают или искажают", "Много недопонимания и «испорченного телефона»", "В целом нормально, но бывают сбои", "Открыто, быстро и по делу"],
    },
    {
        "text": "Насколько безопасно на планерках/совещаниях высказывать идеи или несогласие?",
        "options": ["Небезопасно, лучше промолчать", "Высказываются только единицы", "Можно, если аккуратно", "Приветствуется любое конструктивное мнение"],
    },
    {
        "text": "Насколько легко коллегам договориться при возникновении спорных рабочих моментов?",
        "options": ["Каждый настаивает на своем до конфликта", "Решаем только через руководителя", "Находим компромисс с трудом", "Быстро и конструктивно находим решение"],
    },
    {
        "text": "Как бы вы охарактеризовали отношения в коллективе?",
        "options": ["Холодные, есть «группировки»", "Формальные, только по работе", "Доброжелательные", "Командные, высокая степень доверия"],
    },
    {
        "text": "С каким настроением вы обычно идете на работу в этот коллектив?",
        "options": ["С тяжелым", "Без особого энтузиазма", "Спокойно, нейтрально", "С хорошим, комфортным"],
    },
]

GREETING_TEXT = (
    "Здравствуйте! Этот опрос полностью анонимный: бот не сохраняет ваше имя, "
    "телефон или аккаунт Telegram. Все данные используются только в обобщенном "
    "виде для подготовки тренинга. Продолжая опрос, вы (или ваши законные "
    "представители) подтверждаете добровольное участие"
)

NO_LINK_TEXT = (
    "Для прохождения диагностики перейдите по специальной ссылке от ведущего тренинга."
)
ALREADY_VOTED_TEXT = "Вы уже прошли этот опрос. Спасибо за участие!"
THANKS_TEXT = "Спасибо! Ваши анонимные ответы учтены"
ACCESS_DENIED_TEXT = "Доступ запрещен"


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------
async def db_init() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """CREATE TABLE IF NOT EXISTS groups (
                group_code TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                audience TEXT NOT NULL,          -- 'school' | 'adult'
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        await db.execute(
            """CREATE TABLE IF NOT EXISTS answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_code TEXT NOT NULL,
                q1 INTEGER NOT NULL, q2 INTEGER NOT NULL,
                q3 INTEGER NOT NULL, q4 INTEGER NOT NULL,
                q5 INTEGER NOT NULL, q6 INTEGER NOT NULL,
                q7 INTEGER NOT NULL, q8 INTEGER NOT NULL
            )"""
        )
        await db.execute(
            """CREATE TABLE IF NOT EXISTS voters (
                vote_hash TEXT PRIMARY KEY
            )"""
        )
        await db.commit()


def make_vote_hash(user_id: int, group_code: str) -> str:
    raw = f"{user_id}_{group_code}_{HASH_SALT}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def gen_group_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


async def get_group(group_code: str) -> Optional[Dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT group_code, title, audience FROM groups WHERE group_code = ?",
            (group_code,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_groups() -> List[Dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT group_code, title, audience FROM groups ORDER BY created_at DESC"
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def create_group(title: str, audience: str) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        for _ in range(20):
            code = gen_group_code()
            try:
                await db.execute(
                    "INSERT INTO groups (group_code, title, audience) VALUES (?, ?, ?)",
                    (code, title, audience),
                )
                await db.commit()
                return code
            except aiosqlite.IntegrityError:
                continue
        raise RuntimeError("Could not generate unique group code")


async def delete_group(group_code: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM answers WHERE group_code = ?", (group_code,))
        await db.execute("DELETE FROM groups WHERE group_code = ?", (group_code,))
        await db.commit()


async def already_voted(vote_hash: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT 1 FROM voters WHERE vote_hash = ?", (vote_hash,))
        return await cur.fetchone() is not None


async def save_response(group_code: str, answers: List[int], vote_hash: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO answers
               (group_code, q1, q2, q3, q4, q5, q6, q7, q8)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (group_code, *answers),
        )
        await db.execute(
            "INSERT OR IGNORE INTO voters (vote_hash) VALUES (?)", (vote_hash,)
        )
        await db.commit()


async def get_group_stats(group_code: str) -> Optional[Dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT group_code, title, audience FROM groups WHERE group_code = ?",
            (group_code,),
        )
        grp = await cur.fetchone()
        if not grp:
            return None
        cur = await db.execute(
            """SELECT COUNT(*) AS n,
                      AVG(q1) a1, AVG(q2) a2, AVG(q3) a3, AVG(q4) a4,
                      AVG(q5) a5, AVG(q6) a6, AVG(q7) a7, AVG(q8) a8
               FROM answers WHERE group_code = ?""",
            (group_code,),
        )
        row = await cur.fetchone()
        return {"group": dict(grp), "stats": dict(row)}


def avg_to_pct(avg: Optional[float]) -> Optional[int]:
    if avg is None:
        return None
    return max(0, min(100, round(((avg - 1) / 3) * 100)))


# ---------------------------------------------------------------------------
# FSM states
# ---------------------------------------------------------------------------
class AdminSG(StatesGroup):
    choosing_audience = State()
    entering_title = State()
    deleting = State()


class SurveySG(StatesGroup):
    answering = State()


# ---------------------------------------------------------------------------
# Keyboards
# ---------------------------------------------------------------------------
def admin_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Создать опрос", callback_data="admin:create")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton(text="🗑 Удалить группу", callback_data="admin:delete")],
    ])


def audience_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Школьники", callback_data="aud:school")],
        [InlineKeyboardButton(text="Взрослые", callback_data="aud:adult")],
    ])


def start_survey_kb(group_code: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Начать опрос", callback_data=f"survey:start:{group_code}")]
    ])


def question_kb(group_code: str, q_idx: int, options: List[str]) -> InlineKeyboardMarkup:
    rows = []
    for i, opt in enumerate(options, start=1):
        rows.append([
            InlineKeyboardButton(
                text=f"{i}) {opt}",
                callback_data=f"ans:{group_code}:{q_idx}:{i}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def stats_groups_kb(groups: List[Dict]) -> InlineKeyboardMarkup:
    rows = []
    for g in groups:
        rows.append([
            InlineKeyboardButton(
                text=f"{g['title']} ({g['group_code']})",
                callback_data=f"admin:stats:{g['group_code']}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def delete_groups_kb(groups: List[Dict]) -> InlineKeyboardMarkup:
    rows = []
    for g in groups:
        rows.append([
            InlineKeyboardButton(
                text=f"🗑 {g['title']} ({g['group_code']})",
                callback_data=f"admin:delete_confirm:{g['group_code']}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------------------
# Entry commands
# ---------------------------------------------------------------------------
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""

    if not payload:
        await message.answer(NO_LINK_TEXT)
        return

    group = await get_group(payload)
    if not group:
        await message.answer(NO_LINK_TEXT)
        return

    user_id = message.from_user.id
    vh = make_vote_hash(user_id, payload)
    if await already_voted(vh):
        await message.answer(ALREADY_VOTED_TEXT)
        return

    await state.set_state(SurveySG.answering)
    await state.update_data(group_code=payload)
    await message.answer(
        GREETING_TEXT,
        reply_markup=start_survey_kb(payload),
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    if message.from_user.id != ADMIN_ID:
        await message.answer(ACCESS_DENIED_TEXT)
        return
    await state.clear()
    await message.answer("Админ-панель:", reply_markup=admin_main_kb())


# ---------------------------------------------------------------------------
# Admin callbacks
# ---------------------------------------------------------------------------
@router.callback_query(F.data == "admin:create")
async def admin_create(cb: CallbackQuery, state: FSMContext) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    await state.set_state(AdminSG.choosing_audience)
    await cb.message.edit_text("Выберите тип аудитории:", reply_markup=audience_kb())
    await cb.answer()


@router.callback_query(F.data.startswith("aud:"))
async def admin_choose_audience(cb: CallbackQuery, state: FSMContext) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    audience = cb.data.split(":", 1)[1]
    if audience not in ("school", "adult"):
        await cb.answer()
        return
    await state.update_data(audience=audience)
    await state.set_state(AdminSG.entering_title)
    await cb.message.edit_text(
        "Введите название группы (например, «7Б класс» или «Отдел продаж»):"
    )
    await cb.answer()


@router.message(AdminSG.entering_title)
async def admin_enter_title(message: Message, state: FSMContext) -> None:
    if message.from_user.id != ADMIN_ID:
        return
    title = (message.text or "").strip()
    if not title:
        await message.answer("Название не может быть пустым. Введите название:")
        return
    data = await state.get_data()
    audience = data.get("audience", "school")
    code = await create_group(title, audience)
    await state.clear()

    bot_info = await bot.get_me()
    link = f"https://t.me/{bot_info.username}?start={code}"
    audience_label = "Школьники" if audience == "school" else "Взрослые"
    invite = (
        f"Приглашаем вас пройти анонимную диагностику социально-психологического климата.\n"
        f"Группа: {title} ({audience_label})\n"
        f"Ссылка: {link}\n\n"
        f"Опрос полностью анонимный. Спасибо!"
    )
    await message.answer(
        f"Группа создана.\nКод: <code>{code}</code>\nСсылка: {link}\n\n"
        f"Текст-приглашение:\n{invite}"
    )


@router.callback_query(F.data == "admin:stats")
async def admin_stats(cb: CallbackQuery) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    groups = await list_groups()
    if not groups:
        await cb.message.edit_text("Пока нет ни одной группы.", reply_markup=admin_main_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        "Выберите группу для просмотра статистики:",
        reply_markup=stats_groups_kb(groups),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("admin:stats:"))
async def admin_stats_group(cb: CallbackQuery) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    code = cb.data.split(":", 2)[2]
    data = await get_group_stats(code)
    if not data:
        await cb.answer("Группа не найдена", show_alert=True)
        return
    g = data["group"]
    s = data["stats"]
    n = s["n"] or 0
    if n == 0:
        await cb.message.edit_text(
            f"Группа: {g['title']} ({'Школьники' if g['audience']=='school' else 'Взрослые'})\n"
            f"Код: {code}\nПрошедших: 0",
            reply_markup=admin_main_kb(),
        )
        await cb.answer()
        return

    pct_conflict = avg_to_pct(((s["a1"] or 0) + (s["a2"] or 0)) / 2)
    pct_help = avg_to_pct(((s["a3"] or 0) + (s["a4"] or 0)) / 2)
    pct_comm = avg_to_pct(((s["a5"] or 0) + (s["a6"] or 0)) / 2)
    pct_cohesion = avg_to_pct(((s["a7"] or 0) + (s["a8"] or 0)) / 2)

    pain: List[str] = []
    if pct_conflict is not None and pct_conflict >= 50:
        pain.append(f"Конфликтность и напряжение: {pct_conflict}% (высокий уровень)")
    if pct_help is not None and pct_help <= 60:
        pain.append(f"Взаимопомощь и поддержка: {pct_help}% (низкий уровень)")
    if pct_comm is not None and pct_comm <= 60:
        pain.append(f"Коммуникация и открытость: {pct_comm}% (низкий уровень)")
    if pct_cohesion is not None and pct_cohesion <= 60:
        pain.append(f"Сплоченность и доверие: {pct_cohesion}% (низкий уровень)")

    text = (
        f"Группа: {g['title']}\n"
        f"Тип анкеты: {'Школьники' if g['audience']=='school' else 'Взрослые'}\n"
        f"Прошедших: {n}\n\n"
        f"1. Конфликтность и напряжение: {pct_conflict}%\n"
        f"2. Взаимопомощь и поддержка: {pct_help}%\n"
        f"3. Коммуникация и открытость: {pct_comm}%\n"
        f"4. Сплоченность и доверие: {pct_cohesion}%\n"
    )
    if pain:
        text += "\n⚠️ Выявленные болевые точки:\n" + "\n".join(f"• {p}" for p in pain)
    await cb.message.edit_text(text, reply_markup=admin_main_kb())
    await cb.answer()


@router.callback_query(F.data == "admin:delete")
async def admin_delete(cb: CallbackQuery) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    groups = await list_groups()
    if not groups:
        await cb.message.edit_text("Пока нет ни одной группы.", reply_markup=admin_main_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        "Выберите группу для удаления:",
        reply_markup=delete_groups_kb(groups),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("admin:delete_confirm:"))
async def admin_delete_confirm(cb: CallbackQuery) -> None:
    if cb.from_user.id != ADMIN_ID:
        await cb.answer(ACCESS_DENIED_TEXT, show_alert=True)
        return
    code = cb.data.split(":", 2)[2]
    await delete_group(code)
    await cb.message.edit_text(
        f"Группа {code} удалена вместе со всеми ответами.",
        reply_markup=admin_main_kb(),
    )
    await cb.answer()


# ---------------------------------------------------------------------------
# Survey flow
# ---------------------------------------------------------------------------
def get_questions(audience: str) -> List[Dict]:
    return SCHOOL_QUESTIONS if audience == "school" else ADULT_QUESTIONS


@router.callback_query(F.data.startswith("survey:start:"))
async def survey_start(cb: CallbackQuery, state: FSMContext) -> None:
    code = cb.data.split(":", 2)[2]
    group = await get_group(code)
    if not group:
        await cb.answer(NO_LINK_TEXT, show_alert=True)
        return
    vh = make_vote_hash(cb.from_user.id, code)
    if await already_voted(vh):
        await cb.message.edit_text(ALREADY_VOTED_TEXT)
        await cb.answer()
        return
    await state.set_state(SurveySG.answering)
    await state.update_data(group_code=code, answers=[])
    await send_question(cb.message, code, 0, group["audience"])
    await cb.answer()


async def send_question(message: Message, code: str, q_idx: int, audience: str) -> None:
    qs = get_questions(audience)
    q = qs[q_idx]
    await message.edit_text(
        f"Вопрос {q_idx + 1}/{len(qs)}\n\n{q['text']}",
        reply_markup=question_kb(code, q_idx, q["options"]),
    )


@router.callback_query(F.data.startswith("ans:"))
async def answer_question(cb: CallbackQuery, state: FSMContext) -> None:
    _, code, q_idx_s, score_s = cb.data.split(":")
    q_idx = int(q_idx_s)
    score = int(score_s)

    data = await state.get_data()
    if data.get("group_code") != code:
        await cb.answer("Сессия устарела. Начните заново по ссылке.", show_alert=True)
        return

    answers: List[int] = list(data.get("answers", []))
    if len(answers) != q_idx:
        # out-of-order click, ignore
        await cb.answer()
        return
    answers.append(score)
    await state.update_data(answers=answers)

    group = await get_group(code)
    if not group:
        await cb.message.edit_text(NO_LINK_TEXT)
        await state.clear()
        await cb.answer()
        return

    if q_idx + 1 < 8:
        await send_question(cb.message, code, q_idx + 1, group["audience"])
        await cb.answer()
        return

    # finished
    vh = make_vote_hash(cb.from_user.id, code)
    if await already_voted(vh):
        await cb.message.edit_text(ALREADY_VOTED_TEXT)
        await state.clear()
        await cb.answer()
        return
    await save_response(code, answers, vh)
    await state.clear()
    await cb.message.edit_text(THANKS_TEXT)
    await cb.answer()


# ---------------------------------------------------------------------------
# Launch
# ---------------------------------------------------------------------------
async def main() -> None:
    await db_init()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())