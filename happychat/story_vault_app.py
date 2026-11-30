import base64
import json
import os
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import gradio as gr
import requests

LLAMA_SERVER_URL = "http://127.0.0.1:8080/v1/chat/completions"
LLAMA_HEALTH_URL = "http://127.0.0.1:8080/health"
DB_FILE = "story_vault.enc"
SALT_FILE = "vault.salt"

CHAR_CARD_WORD_LIMIT = 350
STORYLINE_WORD_LIMIT = 450
SUMMARY_WORD_LIMIT = 600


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


def save_encrypted_db(password: str, data: dict):
  cipher = get_cipher(password)
  raw_bytes = json.dumps(data).encode("utf-8")
  encrypted = cipher.encrypt(raw_bytes)
  with open(DB_FILE, "wb") as f:
    f.write(encrypted)


def load_encrypted_db(password: str) -> dict:
  if not os.path.exists(DB_FILE):
    return {
        "character_card": "",
        "storyline_card": "",
        "story_so_far": "",
    }
  cipher = get_cipher(password)
  with open(DB_FILE, "rb") as f:
    encrypted = f.read()
  decrypted = cipher.decrypt(encrypted)
  return json.loads(decrypted.decode("utf-8"))


def enforce_word_limit(text: str, limit: int):
  words = text.split()
  count = len(words)
  if count > limit:
    trimmed = " ".join(words[:limit])
    return trimmed, f"⚠️ {limit}/{limit} words (M1 RAM limit reached - trimmed)"
  return text, f"{count} / {limit} words"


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
      f'</div>'
  )


def start_session(password: str):
  if not password or not password.strip():
    return (
        gr.update(value="⚠️ Master password is required to start.", visible=True),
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
    )

  try:
    data = load_encrypted_db(password)
    char_text, char_lbl = enforce_word_limit(
        data.get("character_card", ""), CHAR_CARD_WORD_LIMIT
    )
    story_text, story_lbl = enforce_word_limit(
        data.get("storyline_card", ""), STORYLINE_WORD_LIMIT
    )
    summary_text = data.get("story_so_far", "")
    led_html = check_llm_led()

    return (
        gr.update(value="Session Active — Vault decrypted in memory.", visible=True),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=True),
        char_text,
        story_text,
        summary_text,
        [],
        char_lbl,
        story_lbl,
        led_html,
    )
  except Exception:
    return (
        gr.update(value="❌ Invalid master password or corrupted vault.", visible=True),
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
    )


def chat_step(user_msg, history, char_card, storyline_card, story_so_far):
  if not user_msg.strip():
    yield "", history
    return

  system_prompt = (
      "You are an unfiltered, immersive roleplay engine. Stay strictly in"
      " character, follow the storyline, and never lecture or break"
      f" character.Keep every response punchy, natural, and strictly 3 sentences long—never write long monologues or walls of text.\n\n[CHARACTER CARD]\n{char_card}\n\n[STORYLINE"
      f" RULES]\n{storyline_card}\n\n[STORY SO FAR]\n{story_so_far}"
  )

  messages = [{"role": "system", "content": system_prompt}]
  for msg in history:
    messages.append({"role": msg["role"], "content": msg["content"]})
  messages.append({"role": "user", "content": user_msg})

  history.append({"role": "user", "content": user_msg})
  history.append({"role": "assistant", "content": ""})

  try:
    response = requests.post(
        LLAMA_SERVER_URL,
        json={
            "messages": messages,
            "stream": True,
            "temperature": 0.85,
            "repeat_penalty": 1.12,
            "max_tokens": 180,
        },
        stream=True,
    )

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
          yield "", history
  except Exception as e:
    history[-1]["content"] = f"⚠️ Error connecting to llama-server (port 8080): {e}"
    yield "", history


def end_session(password, char_card, storyline_card, old_summary, history):
  updated_summary = old_summary

  if history:
    convo_lines = []
    for msg in history:
      speaker = "User" if msg["role"] == "user" else "Character"
      convo_lines.append(f"{speaker}: {msg['content']}")
    convo_text = "\n".join(convo_lines)

    prompt = (
        "Write a concise, factual summary of the story so far by merging the"
        " previous summary with the new events below. Keep it strictly under"
        f" {SUMMARY_WORD_LIMIT} words. Include current location, character"
        " states, key decisions, and unresolved plot points.\n\nPREVIOUS"
        f" SUMMARY:\n{old_summary}\n\nNEW EVENTS:\n{convo_text}"
    )
    try:
      res = requests.post(
          LLAMA_SERVER_URL,
          json={
              "messages": [{"role": "user", "content": prompt}],
              "stream": False,
              "temperature": 0.4,
          },
      ).json()
      first_choice = next(iter(res["choices"]), {})
      raw_summary = first_choice.get("message", {}).get("content") or ""
      updated_summary, _ = enforce_word_limit(raw_summary, SUMMARY_WORD_LIMIT)
    except Exception:
      pass

  save_encrypted_db(
      password,
      {
          "character_card": char_card,
          "storyline_card": storyline_card,
          "story_so_far": updated_summary,
      },
  )

  return (
      gr.update(
          value="🔒 Session Ended. Story summarized, encrypted, and saved. All controls locked.",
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
  )


theme = gr.themes.Soft(primary_hue="slate", neutral_hue="gray")

with gr.Blocks(title="Encrypted Studio") as app:
  gr.Markdown("## Encrypted Local Studio")

  status_banner = gr.Markdown("🔒 Enter your master password to begin.")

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
  story_toggle_btn.click(toggle, inputs=[story_state], outputs=[story_state, story_panel])
  summary_toggle_btn.click(toggle, inputs=[summary_state], outputs=[summary_state, summary_panel])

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
      ],
  )

  msg_input.submit(
      chat_step,
      inputs=[msg_input, chatbot, char_input, story_input, summary_input],
      outputs=[msg_input, chatbot],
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
      ],
      js="""(...args) => {
        const screen = document.createElement("div");
        screen.id = "session-closing-screen";
        screen.textContent = "Processing session close...";
        Object.assign(screen.style, {
          position: "fixed",
          inset: "0",
          width: "100vw",
          height: "100vh",
          boxSizing: "border-box",
          background: "#000",
          color: "#fff",
          zIndex: "2147483647",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: "1.5rem"
        });
        document.body.appendChild(screen);
        return args;
      }""",
  ).then(
      fn=None,
      js="""() => {
        document.getElementById("session-closing-screen")?.remove();
      }""",
  )

def check_llm_led() -> str:
  try:
    connected = requests.get(LLAMA_HEALTH_URL, timeout=1.5).status_code == 200
  except Exception:
    connected = False
  color = "#22c55e" if connected else "#ef4444"
  return f'<div style="display:flex;align-items:center;justify-content:center;height:32px;"><span style="width:14px;height:14px;border-radius:50%;background:{color};box-shadow:0 0 10px {color};display:inline-block;"></span></div>'


app.launch(inbrowser=True, theme=theme)

