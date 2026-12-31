# Telegram Skills for AI Agents

[![en](https://img.shields.io/badge/lang-en-blue.svg)](README.md)
[![ru](https://img.shields.io/badge/lang-ru-green.svg)](README.ru.md)

**Telegram skills** are [Agent Skills](https://agentskills.io) (folders with a `SKILL.md` file) that teach an AI coding agent such as Claude Code, Codex CLI or Cursor to build and run Telegram bots on the Telegram Bot API. There is one skill per job: Rich Messages (tables, collages, maps, details blocks), streaming AI replies, interactive HTML widgets, polls and quizzes, sticker packs, round video messages (video notes), Stories, channel digests, Mini App launch, auth and UI, Telegram Stars payments, bot operations, and a map of what a bot can't do. Each skill carries limits and payloads checked against the official docs on a stated date, plus dependency-free helpers with tests. Bot API examples use raw HTTP, so no bot framework is required; the poll, sticker, video note and stories skills also cover a user account over MTProto.

Guide (in Russian): [Telegram skills for Claude Code and Codex](https://sereja.tech/blog/telegram-skills-claude-code/) · Русская версия: [README.ru.md](README.ru.md).

## Skills

| Skill | What it does |
|---|---|
| [`tg-rich-messages`](skills/tg-rich-messages/SKILL.md) | Core reference: markup, outgoing block JSON, media bindings and uploads, preflight, limits, raw HTTP sending |
| [`tg-markdown-to-rich`](skills/tg-markdown-to-rich/SKILL.md) | Convert Markdown into a rich message and bind `file_id`, URL, or uploaded media |
| [`tg-rich-streaming`](skills/tg-rich-streaming/SKILL.md) | Stream LLM output into a chat: plain and rich drafts, thinking block, stop button, mandatory finalization |
| [`tg-polls`](skills/tg-polls/SKILL.md) | Polls and quizzes from a bot or a user account: text + poll in one message via description, media, 12 options, all poll settings and limits, reading results |
| [`tg-rich-digest`](skills/tg-rich-digest/SKILL.md) | Digest and channel-article patterns: flat layout, preview + collapsed full version, media as evidence, preflight gate |
| [`tg-reply-rewrite`](skills/tg-reply-rewrite/SKILL.md) | Rewrite a raw agent reply for a non-engineer on a phone: what happened and how urgent, what it means, a ready sentence to send back, every fact unchanged |
| [`tg-operator-cards`](skills/tg-operator-cards/SKILL.md) | Cards a bot sends to its own operator about one event (payment, order, enrollment): outcome and person on the first line, one fact per line, warning in place of the normal line, decision footer, escaped dynamic text |
| [`tg-widgets`](skills/tg-widgets/SKILL.md) | Interactive HTML message widgets (HTML bubbles, `sendWidget`): how to write them by Telegram's docs, limits, input, state, which chats accept a widget in production |
| [`tg-sticker-pack`](skills/tg-sticker-pack/SKILL.md) | Static stickers from a meme frame or video: cutout, caption on top (WordArt, Impact, tags), offline format check, publishing through @Stickers from a user account or `createNewStickerSet` from a bot |
| [`tg-video-notes`](skills/tg-video-notes/SKILL.md) | Round video messages (video notes, "кружки"): a talking 3D character rendered from code or a clip cut to a square, lip sync from TTS timestamps, offline MP4 check, sending from a bot with `sendVideoNote` or from a user account as a reply |
| [`tg-stories`](skills/tg-stories/SKILL.md) | Telegram Stories (`stories.sendStory` over MTProto or `postStory` for managed business bots): 720x1280 H.265 (`hvc1`) encoding, 1 s keyframes, the 10 MiB Telethon `InputFileBig` cap vs 30 MB server limit, <= 60 s splitting, link areas, offline MP4 check, and live read-back |
| [`tg-miniapp-launch-auth`](skills/tg-miniapp-launch-auth/SKILL.md) | Open a Mini App and trust its user: launch paths, `startapp`, `initData` by HMAC and Ed25519, version gating, origin protection, test environment |
| [`tg-miniapp-ui`](skills/tg-miniapp-ui/SKILL.md) | Build a Mini App interface: theme, safe areas, fullscreen, bottom buttons, haptics, performance, client bugs by platform |
| [`tg-stars-payments`](skills/tg-stars-payments/SKILL.md) | Sell digital goods for Stars from a bot or Mini App: invoices, pre-checkout, crediting by `telegram_payment_charge_id` with an atomic delivery claim, refunds, subscriptions, paid media, dated payout figures |
| [`tg-classic-messages`](skills/tg-classic-messages/SKILL.md) | Ordinary bot messages: limits, HTML and MarkdownV2 escaping, quotes, live dates in the reader's timezone, one `primary` button, link previews, captions, albums, upload sizes, editing and deleting; when to choose rich instead |
| [`tg-capability-map`](skills/tg-capability-map/SKILL.md) | What a bot can do, what lives only in the client or MTProto, and what not to promise; every row dated with an address |
| [`tg-bot-ops`](skills/tg-bot-ops/SKILL.md) | Running a bot: webhook or polling, `allowed_updates`, secret token, bot settings from code (`setMySettings`, `getMe`, callback mode, `botinvite` links), 429 and `retry_after`, file retries, lost and poison updates, `t.me` outages, local server |
| [`tg-mtproto-ops`](skills/tg-mtproto-ops/SKILL.md) | Running a user or client MTProto session safely: `420 FLOOD_WAIT_X` vs non-retryable `FROZEN_METHOD_INVALID` and `PEER_FLOOD`, `406 AUTH_KEY_DUPLICATED` `.session` locking, `InputPeer` caching vs `contacts.resolveUsername` daily cliff, batch RPCs (100 IDs, 10 album items, `unpinAllMessages`, Takeout), Telethon v1 `_call` traps, positive jitter and batch breathing pauses, offline AST safety linter |

## Install

**Universal (recommended)**

```bash
npx skills add serejaris/telegram-skills

# Install a single skill
npx skills add serejaris/telegram-skills --skill tg-rich-messages
```

**Claude Code (native marketplace)**

```bash
/plugin marketplace add serejaris/telegram-skills
/plugin install telegram-skills@telegram-skills
```

**Codex CLI**

```bash
npx skills add serejaris/telegram-skills
# or manually: cp -r skills/* ~/.agents/skills/
# Inside a clone of this repo, skills are auto-discovered via .agents/skills/
```

**Manual copy**

```bash
# Claude Code
cp -r skills/* ~/.claude/skills/ && cp -r reference ~/.claude/

# Codex CLI / other agents
cp -r skills/* ~/.agents/skills/ && cp -r reference ~/.agents/

# or per-project
cp -r skills/* your-project/.claude/skills/ && cp -r reference your-project/.claude/
cp -r skills/* your-project/.agents/skills/ && cp -r reference your-project/.agents/
```

The rich-message skills link to `../../reference/rich-messages-spec.md`, so copy `reference/` next to the `skills/` folder.

Then ask your agent — e.g. *"send this report to my Telegram channel as a rich message"*.

## Bot API versions

Bot API 10.1 (June 11, 2026) introduced [Rich Messages](https://core.telegram.org/bots/api#rich-message-formatting-options): bots can send document-grade structured messages and stream AI-generated replies with a native "thinking" block. Bot API 10.2 (July 14, 2026) added outgoing block JSON plus explicit media bindings, including Telegram `file_id`, HTTP URLs, and multipart uploads.

Bot API 10.3 (August 24, 2026) adds native rich-message button rows and compact tables. Styled inline keyboard buttons use `primary`, `success`, and `danger`. The dependency-free [Python UI helper](skills/tg-rich-messages/scripts/rich_ui.py) builds validated literal block payloads and native inline buttons; it performs no network calls. See [consumer integration](skills/tg-rich-messages/consumer-integration.md).

Bot API 10.4 (November 9, 2026) made HTML message widgets official, see [`tg-widgets`](skills/tg-widgets/SKILL.md). Bot API 10.5 (November 22, 2026) lets a bot change its own settings with `setMySettings`, returns `BotFullInfo` from `getMe`, adds `botinvite` links, and replaces `text` with `blocks` in expandable quotations, a breaking change for rich messages.

Polls (Bot API 9.1–10.1): up to 12 options, a 1024-char description with media, so a post and its poll fit in one message. See [`tg-polls`](skills/tg-polls/SKILL.md).

## Reference

- [`reference/rich-messages-spec.md`](reference/rich-messages-spec.md) — Rich Message API reference: limits, block types, changes up to Bot API 10.5
- Official: [Bot API docs](https://core.telegram.org/bots/api) · [changelog](https://core.telegram.org/bots/api-changelog) · demo bot [@RichTextDemoBot](https://t.me/RichTextDemoBot)

## По-русски

18 открытых скиллов для Claude Code, Codex CLI и Cursor под **Telegram Bot API 10.5** и MTProto: rich-сообщения (`sendRichMessage`), стриминг ответов LLM, HTML-виджеты (`sendWidget`), опросы, стикерпаки, кружки (`sendVideoNote`), сторис (`stories.sendStory` / `postStory`), запуск и интерфейс Telegram Mini Apps, оплата через Telegram Stars, работа бота и защита пользовательских MTProto-сессий в проде.

Полное описание на русском лежит в [README.ru.md](README.ru.md). Разборы и живые примеры на [sereja.tech](https://sereja.tech/): [библиотека скиллов Telegram](https://sereja.tech/blog/telegram-skills-claude-code/) и [виджеты в сообщениях Telegram](https://sereja.tech/blog/vidzhety-v-soobshcheniyah-telegram/).

## License

MIT
