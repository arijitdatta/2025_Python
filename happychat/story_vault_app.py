import base64
import copy
import hashlib
import html
import json
import os
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import gradio as gr
import requests
from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

LLAMA_SERVER_URL = "http://127.0.0.1:8080/v1/chat/completions"
LLAMA_HEALTH_URL = "http://127.0.0.1:8080/health"
LLAMA_TOKENIZE_URL = "http://127.0.0.1:8080/tokenize"
DB_FILE = "story_vault.enc"
SALT_FILE = "vault.salt"
PENDING_FILE = f"{DB_FILE}.pending"

CHAR_CARD_WORD_LIMIT = 350
STORYLINE_WORD_LIMIT = 450
SUMMARY_MAX_TOKENS = 512
CHAT_MAX_TOKENS = 180
CONTEXT_SIZE = 4096
CONTEXT_SAFETY_TOKENS = 256
SUMMARY_INPUT_TOKEN_LIMIT = (
    CONTEXT_SIZE - SUMMARY_MAX_TOKENS - CONTEXT_SAFETY_TOKENS
)
CHAT_INPUT_TOKEN_LIMIT = CONTEXT_SIZE - CHAT_MAX_TOKENS - CONTEXT_SAFETY_TOKENS
SUMMARY_CHUNK_WORDS = 700

_VAULT_LOCK = threading.RLock()
_JOURNAL_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vault-save")


@lru_cache(maxsize=1)
def get_cipher(password: str) -> Fernet:
    if not os.path.exists(SALT_FILE):
        with open(SALT_FILE, "wb") as f:
            f.write(os.urandom(16))
    with open(SALT_FILE, "rb") as f:
        salt = f.read()

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))
    return Fernet(key)


def _write_encrypted_file(password: str, path: str, data: dict):
    cipher = get_cipher(password)
    raw_bytes = json.dumps(data).encode("utf-8")
    encrypted = cipher.encrypt(raw_bytes)
    directory = os.path.dirname(os.path.abspath(path))
    temporary_path = None
    with _VAULT_LOCK:
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=directory, prefix=".story-vault-", delete=False
            ) as f:
                temporary_path = f.name
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary_path, path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)


def save_encrypted_db(password: str, data: dict):
    _write_encrypted_file(password, DB_FILE, data)


def load_encrypted_db(password: str) -> dict:
    if not os.path.exists(DB_FILE):
        return {
            "character_card": "",
            "storyline_card": "",
            "story_so_far": "",
            "history": [],
        }
    cipher = get_cipher(password)
    with open(DB_FILE, "rb") as f:
        encrypted = f.read()
    decrypted = cipher.decrypt(encrypted)
    return json.loads(decrypted.decode("utf-8"))


def load_pending_journal(password: str) -> dict | None:
    if not os.path.exists(PENDING_FILE):
        return None
    with open(PENDING_FILE, "rb") as f:
        encrypted = f.read()
    decrypted = get_cipher(password).decrypt(encrypted)
    journal = json.loads(decrypted.decode("utf-8"))
    if not isinstance(journal, dict) or not isinstance(journal.get("history"), list):
        raise ValueError("The encrypted pending transcript has an invalid format.")
    return journal


def save_pending_journal(password: str, journal: dict):
    _write_encrypted_file(password, PENDING_FILE, journal)


def remove_pending_journal():
    with _VAULT_LOCK:
        if os.path.exists(PENDING_FILE):
            os.unlink(PENDING_FILE)


def submit_journal_save(password: str, journal: dict):
    snapshot = copy.deepcopy(journal)
    return _JOURNAL_EXECUTOR.submit(save_pending_journal, password, snapshot)


def enforce_word_limit(text: str, limit: int):
    words = text.split()
    count = len(words)
    if count > limit:
        trimmed = " ".join(words[:limit])
        return trimmed, f"⚠️ {limit}/{limit} words (M1 RAM limit reached - trimmed)"
    return text, f"{count} / {limit} words"


def progress_overlay(title: str, percent: int | None, detail: str) -> str:
    safe_title = html.escape(title)
    safe_detail = html.escape(detail)
    bar_style = (
        f"width:{max(0, min(percent, 100))}%"
        if percent is not None
        else "width:35%;animation:progress-slide 1.4s ease-in-out infinite"
    )
    return (
        "<div style='position:fixed;inset:0;z-index:2147483647;"
        "display:flex;align-items:center;justify-content:center;"
        "background:rgba(5,10,20,.96);color:white;font-family:system-ui'>"
        "<style>@keyframes progress-slide{0%{transform:translateX(-120%)}"
        "100%{transform:translateX(310%)}}</style>"
        "<div style='width:min(520px,85vw);padding:28px;border-radius:16px;"
        "background:#111827;box-shadow:0 12px 48px #0008'>"
        f"<div style='font-size:20px;font-weight:650;margin-bottom:16px'>{safe_title}</div>"
        "<div style='height:10px;background:#374151;border-radius:8px;overflow:hidden'>"
        f"<div style='height:100%;background:#38bdf8;border-radius:8px;{bar_style}'></div>"
        f"</div><div style='margin-top:12px;color:#cbd5e1'>{safe_detail}</div>"
        "</div></div>"
    )


def tokenize_text(text: str) -> int:
    try:
        response = requests.post(
            LLAMA_TOKENIZE_URL,
            json={"content": text},
            timeout=(2, 10),
        )
        response.raise_for_status()
        tokens = response.json().get("tokens")
        if not isinstance(tokens, list):
            raise ValueError("llama-server returned an invalid tokenization result.")
        return len(tokens)
    except (requests.RequestException, ValueError, json.JSONDecodeError):
        # A conservative byte estimate keeps the app usable with older servers
        # that do not expose /tokenize; the extra context margin covers templates.
        return max(1, len(text.encode("utf-8")))


def count_messages_tokens(messages: list[dict]) -> int:
    rendered = "\n".join(
        f"{message['role']}: {message['content']}" for message in messages
    )
    return tokenize_text(rendered) + 16 * len(messages)


def build_system_prompt(char_card: str, storyline_card: str, story_so_far: str) -> str:
    return (
        "You are an immersive roleplay character. Stay strictly in character"
        " and follow the established story. Treat facts stated by the user or"
        " in the story so far as canon; never contradict or casually change"
        " the time of day, weather, location, sequence of events, or who is"
        " present. Never invent a time or other detail that has not been"
        " established; leave it unspecified when unknown. Speak directly to"
        " the player as 'you' and never refer to the player in third person."
        " Do not decide the player's actions, words, feelings, or intentions."
        " Keep every response punchy, natural, and exactly 3 sentences long."
        " Never lecture or break character.\n\n[CHARACTER CARD]\n"
        f"{char_card}\n\n[STORYLINE RULES]\n{storyline_card}\n\n[STORY SO FAR]\n"
        f"{story_so_far}"
    )


def summary_prompt(previous_summary: str, events: str) -> str:
    return (
        "Update a compact continuity summary using the prior summary and new"
        " events. Make it substantially shorter than the material provided."
        " This must be a true summary, not a retelling: do not quote or"
        " reproduce dialogue, omit scene-by-scene narration, remove repetition,"
        " and preserve only durable facts needed to continue the story. There"
        " is no fixed word-count target or maximum; prioritize concise, useful"
        " continuity over length."
        " Preserve explicit time of day, weather, current location, who is"
        " present, important character or relationship changes, key decisions,"
        " and unresolved plot threads. Never guess a time or overwrite an"
        " established fact; say it is unstated if necessary. Use concise prose."
        "\n\nPRIOR SUMMARY:\n"
        f"{previous_summary or '(none)'}\n\nNEW EVENTS:\n{events}"
    )


def transcript_chunks(messages: list[dict], chunk_words: int = SUMMARY_CHUNK_WORDS):
    chunk = []
    word_count = 0
    for message in messages:
        content = str(message.get("content", "")).strip()
        if not content or content.startswith("⚠️"):
            continue
        role = "User" if message.get("role") == "user" else "Character"
        words = content.split()
        for offset in range(0, len(words), chunk_words):
            piece = f"{role}: {' '.join(words[offset:offset + chunk_words])}"
            piece_words = len(piece.split())
            if chunk and word_count + piece_words > chunk_words:
                yield "\n".join(chunk)
                chunk, word_count = [], 0
            chunk.append(piece)
            word_count += piece_words
    if chunk:
        yield "\n".join(chunk)


def stream_completion(prompt: str, max_tokens: int):
    response = requests.post(
        LLAMA_SERVER_URL,
        json={
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "temperature": 0.3,
            "max_tokens": max_tokens,
        },
        stream=True,
        timeout=(5, 60),
    )
    response.raise_for_status()
    generated = ""
    for line in response.iter_lines():
        if not line:
            continue
        decoded = line.decode("utf-8")
        if not decoded.startswith("data: "):
            continue
        payload = decoded[6:]
        if payload.strip() == "[DONE]":
            break
        chunk = json.loads(payload)
        choices = chunk.get("choices") or []
        if choices:
            generated += choices[0].get("delta", {}).get("content") or ""
            yield generated
    if not generated.strip():
        raise RuntimeError("The language model returned an empty summary.")


def iter_summary_updates(initial_summary: str, event_chunks: list[str]):
    current_summary = initial_summary
    for index, events in enumerate(event_chunks):
        source_word_count = len(f"{current_summary} {events}".split())
        first_draft = ""
        for attempt in range(2):
            if attempt == 0:
                prompt = summary_prompt(current_summary, events)
            else:
                prompt = (
                    "Compress the draft below into a substantially shorter"
                    " story continuity summary. Keep only durable plot facts,"
                    " current character states, important decisions, and"
                    " unresolved threads. Do not copy dialogue or narrate each"
                    " scene. There is no fixed word-count cap; the result must"
                    " be shorter than the source material.\n\nDRAFT TO COMPRESS:\n"
                    f"{first_draft}"
                )
                yield first_draft, index, len(event_chunks), len(first_draft), False, True

            token_count = count_messages_tokens([{"role": "user", "content": prompt}])
            if token_count > SUMMARY_INPUT_TOKEN_LIMIT:
                raise ValueError("The summary chunk is too large to safely condense.")

            generated = ""
            last_progress_chars = 0
            for partial in stream_completion(prompt, SUMMARY_MAX_TOKENS):
                generated = partial.strip()
                if len(generated) - last_progress_chars >= 80:
                    last_progress_chars = len(generated)
                    yield (
                        generated,
                        index,
                        len(event_chunks),
                        len(generated),
                        False,
                        bool(attempt),
                    )

            if len(generated.split()) < source_word_count:
                current_summary = generated
                yield (
                    current_summary,
                    index,
                    len(event_chunks),
                    len(generated),
                    True,
                    False,
                )
                break

            first_draft = generated
            if attempt == 1:
                raise ValueError(
                    "The model did not produce a shorter summary after retry; "
                    "the previous summary and transcript were retained."
                )

    if not event_chunks:
        yield current_summary, 0, 0, 0, True, False


def check_llm_led() -> str:
    try:
        res = requests.get(LLAMA_HEALTH_URL, timeout=1.5)
        connected = res.status_code == 200
    except Exception:
        connected = False

    color = "#22c55e" if connected else "#ef4444"
    glow = f"0 0 10px {color}"
    return (
        f'<div style="display:flex;align-items:center;justify-content:center;height:32px;">'
        f'<span style="width:14px;height:14px;border-radius:50%;background:{color};box-shadow:{glow};display:inline-block;"></span>'
        f"</div>"
    )


def _start_failure(message: str):
    return (
        gr.update(value=message, visible=True),
        gr.update(visible=True),
        gr.update(visible=True),
        gr.update(visible=False),
        "",
        "",
        "",
        [],
        f"0 / {CHAR_CARD_WORD_LIMIT} words",
        f"0 / {STORYLINE_WORD_LIMIT} words",
        "",
        gr.update(value="", visible=False),
    )


def start_session(password: str):
    if not password or not password.strip():
        yield _start_failure("⚠️ Master password is required to start.")
        return

    try:
        data = load_encrypted_db(password)
        pending = load_pending_journal(password)
        if pending and data.get("last_committed_journal_id") == pending.get("id"):
            remove_pending_journal()
            pending = None

        char_text, char_lbl = enforce_word_limit(
            (pending or {}).get("character_card", data.get("character_card", "")),
            CHAR_CARD_WORD_LIMIT,
        )
        story_text, story_lbl = enforce_word_limit(
            (pending or {}).get("storyline_card", data.get("storyline_card", "")),
            STORYLINE_WORD_LIMIT,
        )
        summary_text = (pending or {}).get(
            "base_summary", data.get("story_so_far", "")
        )
        history = list((pending or {}).get("history", data.get("history", [])))

        system_prompt = build_system_prompt(char_text, story_text, summary_text)
        system_tokens = count_messages_tokens(
            [{"role": "system", "content": system_prompt}]
        )
        needs_condensing = system_tokens > CHAT_INPUT_TOKEN_LIMIT - 1000
        if needs_condensing:
            yield (
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(
                    value=progress_overlay(
                        "Wait condensing existing story so far",
                        3,
                        "Checking the saved summary before opening the chat.",
                    ),
                    visible=True,
                ),
            )
            chunks = list(
                transcript_chunks([{"role": "user", "content": summary_text}])
            )
            if not chunks:
                raise ValueError(
                    "The character or storyline cards exceed the safe prompt budget."
                )
            compacted_summary = ""
            for candidate, index, total, _, complete, retrying in iter_summary_updates(
                "", chunks
            ):
                if complete:
                    compacted_summary = candidate
                percent = 10 + int(78 * (index + (1 if complete else 0.5)) / total)
                detail = (
                    f"{'Retrying compression of' if retrying else 'Summary section'} "
                    f"{index + 1} of {total}; {len(candidate.split())} words so far."
                )
                yield (
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(),
                    gr.update(
                        value=progress_overlay(
                            "Wait condensing existing story so far",
                            percent,
                            detail,
                        ),
                        visible=True,
                    ),
                )
            if not compacted_summary:
                compacted_summary = summary_text
            summary_text = compacted_summary

        system_tokens = count_messages_tokens(
            [
                {
                    "role": "system",
                    "content": build_system_prompt(char_text, story_text, summary_text),
                }
            ]
        )
        if system_tokens > CHAT_INPUT_TOKEN_LIMIT - 1000:
            raise ValueError(
                "The character and storyline cards leave too little context "
                "for a safe chat. Shorten one of those cards and start again."
            )

        journal = dict(pending or {})
        journal.update(
            {
                "id": journal.get("id") or str(uuid.uuid4()),
                "base_summary": summary_text,
                "character_card": char_text,
                "storyline_card": story_text,
                "history": history,
            }
        )
        if not pending or needs_condensing:
            journal.update(
                {
                    "summary_working": "",
                    "summary_chunks": [],
                    "processed_chunks": 0,
                    "summary_job_id": "",
                }
            )
        submit_journal_save(password, journal).result()

        if needs_condensing or data.get("history"):
            updated_data = dict(data)
            updated_data.update(
                {
                    "character_card": char_text,
                    "storyline_card": story_text,
                    "story_so_far": summary_text,
                    "history": [],
                }
            )
            save_encrypted_db(password, updated_data)

        yield (
            gr.update(value="Session Active — encrypted vault ready.", visible=True),
            gr.update(visible=False),
            gr.update(visible=False),
            gr.update(visible=True),
            char_text,
            story_text,
            summary_text,
            history,
            char_lbl,
            story_lbl,
            check_llm_led(),
            gr.update(value="", visible=False),
        )
    except InvalidToken:
        yield _start_failure(
            "❌ Could not decrypt the vault or pending transcript. "
            "The saved files have not been changed."
        )
    except Exception as exc:
        yield _start_failure(
            f"❌ Could not prepare the session: {exc}. "
            "The saved summary and transcript were retained."
        )


def chat_step(
    user_msg, history, password, char_card, storyline_card, story_so_far
):
    if not user_msg.strip():
        yield "", history, gr.update()
        return

    history = list(history or [])
    journal = load_pending_journal(password)
    if journal and len(journal.get("history", [])) > len(history):
        history = list(journal["history"])
    history.extend(
        [
            {"role": "user", "content": user_msg},
            {"role": "assistant", "content": ""},
        ]
    )
    journal = journal or {
        "id": str(uuid.uuid4()),
        "base_summary": story_so_far,
        "history": [],
    }
    journal.update(
        {
            "base_summary": story_so_far,
            "character_card": char_card,
            "storyline_card": storyline_card,
            "history": history,
            "summary_working": "",
            "summary_chunks": [],
            "processed_chunks": 0,
        }
    )
    try:
        submit_journal_save(password, journal).result()
    except Exception as exc:
        history[-1]["content"] = f"⚠️ Could not securely save this turn: {exc}"
        yield user_msg, history, gr.update()
        return

    system_prompt = build_system_prompt(char_card, storyline_card, story_so_far)
    recent_history = history[-12:-2]
    messages = [{"role": "system", "content": system_prompt}]
    for msg in recent_history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_msg})

    try:
        while (
            count_messages_tokens(messages) + CHAT_MAX_TOKENS
            > CONTEXT_SIZE - CONTEXT_SAFETY_TOKENS
            and len(messages) > 2
        ):
            del messages[1:min(3, len(messages) - 1)]
        if (
            count_messages_tokens(messages) + CHAT_MAX_TOKENS
            > CONTEXT_SIZE - CONTEXT_SAFETY_TOKENS
        ):
            history[-1]["content"] = (
                "⚠️ This turn is too large to fit the model's context. "
                "Your message is saved; shorten it or reduce the character/story cards."
            )
            yield "", history, gr.update()
            return

        bot_reply = ""
        last_checkpoint = 0
        pending_checkpoint = None
        response = requests.post(
            LLAMA_SERVER_URL,
            json={
                "messages": messages,
                "stream": True,
                "temperature": 0.7,
                "repeat_penalty": 1.12,
                "max_tokens": CHAT_MAX_TOKENS,
            },
            stream=True,
            timeout=(5, 60),
        )
        response.raise_for_status()

        bot_reply = ""
        for line in response.iter_lines():
            if line:
                decoded = line.decode("utf-8")
                if decoded.startswith("data: "):
                    payload = decoded[6:]
                    if payload.strip() == "[DONE]":
                        break
                    chunk = json.loads(payload)
                    first_choice = next(iter(chunk["choices"]), {})
                    delta = first_choice.get("delta", {}).get("content") or ""
                    bot_reply += delta
                    history[-1]["content"] = bot_reply
                    if len(bot_reply) - last_checkpoint >= 512:
                        journal["history"] = history
                        if pending_checkpoint:
                            pending_checkpoint.result()
                        pending_checkpoint = submit_journal_save(password, journal)
                        last_checkpoint = len(bot_reply)
                    if len(bot_reply) % 40 < len(delta):
                        yield "", history, gr.update()

        if not bot_reply.strip():
            raise RuntimeError("The language model returned an empty reply.")

        if pending_checkpoint:
            pending_checkpoint.result()
        journal["history"] = history
        try:
            submit_journal_save(password, journal).result()
        except Exception as exc:
            yield (
                "",
                history,
                gr.update(
                    value=f"⚠️ Reply generated, but the transcript save failed: {exc}",
                    visible=True,
                ),
            )
            return
        yield "", history, gr.update()
    except Exception as e:
        history[-1]["content"] = f"⚠️ Error connecting to llama-server (port 8080): {e}"
        journal_history = list(history)
        if bot_reply:
            journal_history[-1]["content"] = bot_reply
        else:
            journal_history.pop()
        journal["history"] = journal_history
        try:
            submit_journal_save(password, journal).result()
        except Exception as save_error:
            yield (
                user_msg,
                history,
                gr.update(
                    value=f"⚠️ Chat request failed ({e}); transcript save also failed "
                    f"({save_error}). Keep this page open and retry.",
                    visible=True,
                ),
            )
            return
        yield (
            "",
            history,
            gr.update(value=f"⚠️ Chat request failed: {e}", visible=True),
        )


def end_session(password, char_card, storyline_card, old_summary, history):
    overlay = progress_overlay("Saving your session", 5, "Securing the transcript.")
    transcript_saved = False
    cleanup_warning = ""
    yield (
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(),
        gr.update(value=overlay, visible=True),
    )

    try:
        journal = load_pending_journal(password) or {
            "id": str(uuid.uuid4()),
            "history": list(history or []),
        }
        journal.update(
            {
                "base_summary": old_summary,
                "character_card": char_card,
                "storyline_card": storyline_card,
                "history": list(history or journal.get("history", [])),
            }
        )
        submit_journal_save(password, journal).result()
        transcript_saved = True
        yield (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(
                value=progress_overlay(
                    "Saving your session",
                    18,
                    "Encrypted transcript is safely stored. Preparing a concise summary.",
                ),
                visible=True,
            ),
        )

        chunks = list(transcript_chunks(journal["history"]))
        digest = hashlib.sha256(
            (old_summary + json.dumps(chunks, ensure_ascii=False)).encode("utf-8")
        ).hexdigest()
        if journal.get("summary_job_id") != digest:
            journal.update(
                {
                    "summary_job_id": digest,
                    "summary_working": old_summary,
                    "summary_chunks": chunks,
                    "processed_chunks": 0,
                }
            )
            submit_journal_save(password, journal).result()
        else:
            chunks = list(journal.get("summary_chunks", chunks))

        working_summary = journal.get("summary_working", old_summary)
        processed = int(journal.get("processed_chunks", 0))
        remaining_chunks = chunks[processed:]
        for candidate, index, total, _, complete, retrying in iter_summary_updates(
            working_summary, remaining_chunks
        ):
            if complete:
                working_summary = candidate
                if total:
                    journal["summary_working"] = working_summary
                    journal["processed_chunks"] = processed + index + 1
                    submit_journal_save(password, journal).result()
            overall = processed + index + (1 if complete else 0)
            percent = 20 + int(68 * overall / max(len(chunks), 1))
            if len(chunks):
                detail = (
                    f"{'Retrying compression' if retrying else 'Summarizing transcript'} "
                    f"section {overall} of {len(chunks)}; "
                    f"{len(candidate.split())} summary words so far."
                )
            else:
                detail = "No new chat turns; saving the current summary."
            yield (
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(),
                gr.update(
                    value=progress_overlay("Saving your session", percent, detail),
                    visible=True,
                ),
            )

        yield (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(
                value=progress_overlay(
                    "Saving your session", 94, "Committing the concise summary."
                ),
                visible=True,
            ),
        )
        save_encrypted_db(
            password,
            {
                "character_card": char_card,
                "storyline_card": storyline_card,
                "story_so_far": working_summary,
                "history": [],
                "last_committed_journal_id": journal["id"],
            },
        )
        yield (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(
                value=progress_overlay(
                    "Saving your session", 99, "Finalizing encrypted vault files."
                ),
                visible=True,
            ),
        )
        try:
            remove_pending_journal()
        except OSError as exc:
            cleanup_warning = (
                f" Temporary journal cleanup will retry next start ({exc})."
            )
    except Exception as exc:
        message = (
            "⚠️ Encrypted transcript is retained, but the summary/save did not "
            f"finish: {exc}. Retry End Session."
            if transcript_saved
            else "❌ Could not confirm the encrypted transcript save: "
            f"{exc}. Keep this page open and retry End Session."
        )
        yield (
            gr.update(value=message, visible=True),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(value="", visible=False),
        )
        return

    yield (
        gr.update(
            value=(
                "🔒 Session ended. Concise summary and encrypted transcript saved."
                f"{cleanup_warning}"
            ),
            visible=True,
        ),
        gr.update(value="", visible=True),
        gr.update(visible=True),
        gr.update(visible=False),
        "",
        "",
        "",
        [],
        "",
        gr.update(value="", visible=False),
    )


theme = gr.themes.Soft(primary_hue="slate", neutral_hue="gray")

with gr.Blocks(title="Encrypted Studio") as app:
    gr.Markdown("## Encrypted Local Studio")

    status_banner = gr.Markdown("🔒 Enter your master password to begin.")
    progress_panel = gr.HTML(value="", visible=False)

    with gr.Row():
        pwd_box = gr.Textbox(
            label="Master Password",
            type="password",
            placeholder="Enter master password to decrypt or create vault...",
            scale=3,
        )
        start_btn = gr.Button("Start Session", variant="primary", scale=1)

    with gr.Column(visible=False) as workspace:
        with gr.Row():
            llm_led = gr.HTML(value="", scale=0)
            char_toggle_btn = gr.Button("Character Card", size="sm")
            story_toggle_btn = gr.Button("Storyline Card", size="sm")
            summary_toggle_btn = gr.Button("Story So Far", size="sm")
            end_btn = gr.Button("End Session & Save", variant="stop", size="sm")

        with gr.Group(visible=False) as char_panel:
            char_limit_info = gr.Markdown(f"0 / {CHAR_CARD_WORD_LIMIT} words")
            char_input = gr.Textbox(
                label=f"Character Card (Max {CHAR_CARD_WORD_LIMIT} words for M1 8GB)",
                lines=6,
                placeholder="Name, appearance, personality, speaking style...",
            )

        with gr.Group(visible=False) as story_panel:
            story_limit_info = gr.Markdown(f"0 / {STORYLINE_WORD_LIMIT} words")
            story_input = gr.Textbox(
                label=f"Storyline Card (Max {STORYLINE_WORD_LIMIT} words for M1 8GB)",
                lines=6,
                placeholder="World setting, core conflict, rules of the scenario...",
            )

        with gr.Group(visible=False) as summary_panel:
            summary_input = gr.Textbox(
                label="Story So Far (Auto-updated when you click End Session, or edit manually)",
                lines=6,
                placeholder="Your ongoing story summary will appear here...",
            )

        chatbot = gr.Chatbot(height=480, show_label=False)
        msg_input = gr.Textbox(
            placeholder="Write your next action or dialogue and press Enter...",
            show_label=False,
        )

    char_state = gr.State(False)
    story_state = gr.State(False)
    summary_state = gr.State(False)

    def toggle(state):
        new_state = not state
        return new_state, gr.update(visible=new_state)

    char_toggle_btn.click(toggle, inputs=[char_state], outputs=[char_state, char_panel])
    story_toggle_btn.click(
        toggle, inputs=[story_state], outputs=[story_state, story_panel]
    )
    summary_toggle_btn.click(
        toggle, inputs=[summary_state], outputs=[summary_state, summary_panel]
    )

    char_input.change(
        lambda t: enforce_word_limit(t, CHAR_CARD_WORD_LIMIT),
        inputs=[char_input],
        outputs=[char_input, char_limit_info],
    )
    story_input.change(
        lambda t: enforce_word_limit(t, STORYLINE_WORD_LIMIT),
        inputs=[story_input],
        outputs=[story_input, story_limit_info],
    )

    start_btn.click(
        start_session,
        inputs=[pwd_box],
        outputs=[
            status_banner,
            pwd_box,
            start_btn,
            workspace,
            char_input,
            story_input,
            summary_input,
            chatbot,
            char_limit_info,
            story_limit_info,
            llm_led,
            progress_panel,
        ],
    )

    msg_input.submit(
        chat_step,
        inputs=[msg_input, chatbot, pwd_box, char_input, story_input, summary_input],
        outputs=[msg_input, chatbot, status_banner],
    )

    end_btn.click(
        end_session,
        inputs=[pwd_box, char_input, story_input, summary_input, chatbot],
        outputs=[
            status_banner,
            pwd_box,
            start_btn,
            workspace,
            char_input,
            story_input,
            summary_input,
            chatbot,
            llm_led,
            progress_panel,
        ],
    )


def check_llm_led() -> str:
    try:
        connected = requests.get(LLAMA_HEALTH_URL, timeout=1.5).status_code == 200
    except Exception:
        connected = False
    color = "#22c55e" if connected else "#ef4444"
    return f'<div style="display:flex;align-items:center;justify-content:center;height:32px;"><span style="width:14px;height:14px;border-radius:50%;background:{color};box-shadow:0 0 10px {color};display:inline-block;"></span></div>'


if __name__ == "__main__":
    app.queue(default_concurrency_limit=1)
    app.launch(inbrowser=True, theme=theme)
