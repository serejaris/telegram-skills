# Скиллы Telegram для AI-агентов (Claude Code, Codex, Cursor)

[![en](https://img.shields.io/badge/lang-en-blue.svg)](README.md)
[![ru](https://img.shields.io/badge/lang-ru-green.svg)](README.ru.md)

Открытые [Agent Skills](https://agentskills.io) (папки с файлом `SKILL.md`), которые учат Claude Code, Codex CLI и Cursor собирать и поддерживать ботов на **Telegram Bot API 10.5** и безопасно вести гибридные MTProto-сессии. Внутри 18 узких скиллов: один скилл закрывает одну задачу.

Примеры работают через прямой HTTP без привязки к фреймворку. Лимиты и форматы запросов сверены с документацией Telegram с датой проверки, хелперы без внешних зависимостей покрыты тестами. Скиллы для опросов, стикеров, кружков и сторис работают и от пользовательского аккаунта через MTProto.

## Все 18 скиллов

| Скилл | Что делает |
|---|---|
| [`tg-rich-messages`](skills/tg-rich-messages/SKILL.md) | Базовый справочник по rich-сообщениям (`sendRichMessage`): разметка, JSON блоков, привязка и загрузка медиа, preflight, лимиты, отправка по HTTP |
| [`tg-markdown-to-rich`](skills/tg-markdown-to-rich/SKILL.md) | Переводит Markdown в rich-сообщение с привязкой `file_id`, URL или multipart-загрузкой файлов |
| [`tg-rich-streaming`](skills/tg-rich-streaming/SKILL.md) | Стримит ответ LLM в чат по мере генерации: обычные и rich-черновики, блок рассуждений, кнопка остановки, обязательная финализация |
| [`tg-polls`](skills/tg-polls/SKILL.md) | Опросы и квизы от бота или пользовательского аккаунта: текст и опрос в одном сообщении, медиа, до 12 вариантов, настройки и чтение результатов |
| [`tg-rich-digest`](skills/tg-rich-digest/SKILL.md) | Дайджесты и статьи для Telegram-канала: плоская вёрстка, превью со свёрнутой полной версией, медиа как доказательство, preflight перед публикацией |
| [`tg-reply-rewrite`](skills/tg-reply-rewrite/SKILL.md) | Переписывает сырой ответ агента или алерт для человека на телефоне: что случилось, насколько срочно и что делать дальше, с сохранением всех фактов |
| [`tg-operator-cards`](skills/tg-operator-cards/SKILL.md) | Карточки событий для администратора бота (оплата, заказ, запись, модерация): итог и человек в первой строке, один факт на строку, экранирование динамического текста |
| [`tg-widgets`](skills/tg-widgets/SKILL.md) | Интерактивные HTML-виджеты в пузыре сообщения (`sendWidget`, HTML Bubbles): лимиты песочницы, ввод, состояние и в каких чатах виджет работает в проде |
| [`tg-sticker-pack`](skills/tg-sticker-pack/SKILL.md) | Статичные стикеры и стикерпаки из мема или кадра видео: вырез, подпись сверху, проверка формата до загрузки, публикация через `@Stickers` или `createNewStickerSet` |
| [`tg-video-notes`](skills/tg-video-notes/SKILL.md) | Кружки (круглые видеосообщения): говорящий 3D-персонаж из кода или готовый клип, липсинк по таймкодам TTS, проверка MP4 до отправки, отправка ботом через `sendVideoNote` или ответом с пользовательского аккаунта |
| [`tg-stories`](skills/tg-stories/SKILL.md) | Сторис Telegram (`stories.sendStory` через MTProto или `postStory` для бизнес-ботов): кодирование `720x1280` H.265 (`hvc1`), ключевой кадр раз в секунду, лимит `< 10 MiB` для Telethon (`InputFileBig`) и `<= 60 с`, нарезка по паузам, кликабельные ссылки, офлайн-проверка MP4 и сверка после публикации |
| [`tg-miniapp-launch-auth`](skills/tg-miniapp-launch-auth/SKILL.md) | Запуск Telegram Mini App и проверка пользователя: точки входа, `startapp`, проверка `initData` (HMAC и Ed25519), гейтинг по версии клиента и защита origin |
| [`tg-miniapp-ui`](skills/tg-miniapp-ui/SKILL.md) | Интерфейс Mini App: тема, safe areas, fullscreen, нижние кнопки, хаптик, скорость работы и известные баги клиентов по платформам |
| [`tg-stars-payments`](skills/tg-stars-payments/SKILL.md) | Продажа цифровых товаров за Telegram Stars из бота или Mini App: инвойсы, pre-checkout, начисление по `telegram_payment_charge_id` без дублей, возвраты, подписки, платное медиа |
| [`tg-classic-messages`](skills/tg-classic-messages/SKILL.md) | Обычные сообщения бота: лимиты, экранирование HTML и MarkdownV2, цитаты, даты в часовом поясе читателя, кнопки, превью ссылок, альбомы и когда переходить на rich |
| [`tg-capability-map`](skills/tg-capability-map/SKILL.md) | Карта возможностей Telegram: что умеет Bot API, что доступно только через клиент или MTProto, и чего боту обещать нельзя |
| [`tg-bot-ops`](skills/tg-bot-ops/SKILL.md) | Работа бота в проде: webhook или polling, `allowed_updates`, secret token, настройки через `setMySettings` и `getMe`, `botinvite`-ссылки, 429 и `retry_after`, сбои `t.me`, локальный сервер Bot API |
| [`tg-mtproto-ops`](skills/tg-mtproto-ops/SKILL.md) | Защита пользовательских MTProto-сессий (Telethon, TDLib): коды `420 FLOOD_WAIT_X`, заморозка `FROZEN_METHOD_INVALID` и `400 PEER_FLOOD`, защита `.session` от `406 AUTH_KEY_DUPLICATED`, кэш `InputPeer` против суточного лимита `contacts.resolveUsername`, пачечные RPC (`100` ID, `10` медиа, `unpinAllMessages`, `Takeout`), обход багов Telethon v1, положительный джиттер с передышками и офлайн AST-линтер |

## Установка

**Один способ для Claude Code, Codex CLI и Cursor**

```bash
npx skills add serejaris/telegram-skills

# Установить один скилл
npx skills add serejaris/telegram-skills --skill tg-rich-messages
```

**Claude Code (маркетплейс плагинов)**

```bash
/plugin marketplace add serejaris/telegram-skills
/plugin install telegram-skills@telegram-skills
```

**Codex CLI**

```bash
npx skills add serejaris/telegram-skills
# или вручную: cp -r skills/* ~/.agents/skills/
# Внутри клона этого репозитория скиллы подхватываются автоматически из .agents/skills/
```

**Ручное копирование**

```bash
# Claude Code
cp -r skills/* ~/.claude/skills/ && cp -r reference ~/.claude/

# Codex CLI и другие агенты
cp -r skills/* ~/.agents/skills/ && cp -r reference ~/.agents/

# или внутрь конкретного проекта
cp -r skills/* your-project/.claude/skills/ && cp -r reference your-project/.claude/
cp -r skills/* your-project/.agents/skills/ && cp -r reference your-project/.agents/
```

Скиллы rich-сообщений ссылаются на `../../reference/rich-messages-spec.md`, поэтому папку `reference/` нужно копировать рядом с `skills/`.

## Версии Telegram Bot API

- **Bot API 10.1-10.2:** [rich-сообщения](https://core.telegram.org/bots/api#rich-message-formatting-options) (`sendRichMessage`), стриминг ответа LLM с нативным блоком рассуждений, исходящие JSON-блоки и привязка медиа (`file_id`, URL, multipart).
- **Bot API 10.3:** строки кнопок внутри rich-сообщений (`InputRichBlockButtons`) и компактные таблицы (`is_compact`). Стили inline-кнопок (`primary`, `success`, `danger`) доступны с Bot API 9.4. Для сборки валидных блоков и кнопок без сетевых вызовов есть [Python-хелпер](skills/tg-rich-messages/scripts/rich_ui.py) и гайд по [интеграции](skills/tg-rich-messages/consumer-integration.md).
- **Bot API 10.4:** официальные HTML-виджеты в сообщениях (`sendWidget`, см. [`tg-widgets`](skills/tg-widgets/SKILL.md)).
- **Bot API 10.5:** настройки бота из кода (`setMySettings`), `BotFullInfo` в `getMe`, ссылки `botinvite` и **ломающее изменение (breaking change)** для rich-сообщений: в раскрываемых цитатах `text` заменён на `blocks`.
- **Опросы (Bot API 9.1-10.1):** до 12 вариантов и описание до 1024 символов с медиа в одном сообщении ([`tg-polls`](skills/tg-polls/SKILL.md)).

## Разборы и документация

- [Telegram skills для Claude Code и Codex: библиотека для бота](https://sereja.tech/blog/telegram-skills-claude-code/) (как собиралась библиотека и разбор первых семи скиллов на sereja.tech)
- [Виджет в Telegram: что это и чем отличается от мини-аппа](https://sereja.tech/blog/vidzhety-v-soobshcheniyah-telegram/) (четыре живых примера виджетов на странице)
- Спецификация rich-сообщений: [`reference/rich-messages-spec.md`](reference/rich-messages-spec.md)
- Английская версия: [`README.md`](README.md)
- Официальная документация: [Telegram Bot API](https://core.telegram.org/bots/api) · [changelog](https://core.telegram.org/bots/api-changelog) · демо-бот [@RichTextDemoBot](https://t.me/RichTextDemoBot)
- Канал [@ris_ai](https://t.me/ris_ai) и другие мои открытые скиллы: [personal-corp-os](https://github.com/serejaris/personal-corp-os) · [cyber](https://github.com/serejaris/cyber)

## Лицензия

MIT
