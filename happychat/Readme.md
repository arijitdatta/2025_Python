llama-server \
  -hf Lewdiculous/L3-8B-Stheno-v3.2-GGUF-IQ-Imatrix:Q4_K_M \
  -c 4096 \
  -ngl 99 \
  --port 8080

./run_project.sh happychat story_vault_app.py

The app keeps the active chat in an encrypted pending journal and restores it
when the session is reopened. At session end, the local model updates both a
readable recap and a structured continuity state (current scene, characters,
established facts, and open threads). The transcript is preserved separately
in encrypted files under `story_vault.enc.archive`; the encrypted vault stores
a lightweight keyword index. Chat requests retrieve a few matching archived
turns and combine them with the current continuity state and recent dialogue.
No embedding model or remote retrieval service is used.

The archive is retained across successful session saves. Back up
`story_vault.enc`, `vault.salt`, and the `story_vault.enc.archive` directory
together. End Session immediately covers the workspace with an opaque black
progress curtain. If a continuity update fails, the app clears the visible
chat, closes the curtain, and returns to the password screen; the encrypted
pending transcript is retained and restored only after the master password is
entered. If the saved recap does not fit the configured context budget, startup
first offers a condensation step before enabling chat.

The chat request budget reserves space for the reply and a safety margin
within the server's `-c 4096` context. Older turns are omitted from the model
request as needed, and lower-ranked archived memories are dropped before
recent dialogue. All model requests target the local llama-server at
`127.0.0.1`.

Use **Generate Scene** to create a fresh, in-world opening from the character,
storyline, and current recap. The scene is saved as an assistant turn without
revealing a synopsis; clues are revealed during play. The Storyline Card panel
keeps a separate `E1`, `E2`, etc. episode log, updated when a session with new
turns is saved; the Story So Far recap remains separate.
The episode log is included when generating a new scene, not in every chat
turn, to keep routine prompts lean.
Enter `[bored]` to end and save the session without sending that command to the
character.


