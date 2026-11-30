llama-server \
  -hf Lewdiculous/L3-8B-Stheno-v3.2-GGUF-IQ-Imatrix:Q4_K_M \
  -c 4096 \
  -ngl 99 \
  --port 8080

cd /Users/arijitdatta/Documents/Programming/Python/happychat
source venv/bin/activate
python story_vault_app.py


