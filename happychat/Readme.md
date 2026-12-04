llama-server \
  -hf Lewdiculous/L3-8B-Stheno-v3.2-GGUF-IQ-Imatrix:Q4_K_M \
  -c 4096 \
  -ngl 99 \
  --port 8080

cd /Users/arijitdatta/Documents/Programming/Python/happychat
source venv/bin/activate
python story_vault_app.py

The app keeps the full chat in an encrypted pending journal and restores it
when the session is reopened. If the saved story summary does not fit the
configured context budget, startup shows a
"Wait condensing existing story so far" progress screen before enabling chat.
Ending a session first secures the transcript, then incrementally updates the
concise summary. The progress screen reports the current summary section;
if summarization fails, the pending transcript is retained for retry.

The chat request budget reserves space for the reply and a safety margin
within the server's `-c 4096` context. Older turns are omitted from the model
request as needed, but remain in the encrypted transcript until the summary
is committed.


