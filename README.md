# Sell Bot (Python) — @DARK67HACK edition

Telegram shop bot (pyTelegramBotAPI). Token + channel already set inside
`sell_0_ldu3.py` (force-join channel @DARK67HACK, bot @ZENBIO_PRO_AI).

## Run on a VPS (Ubuntu)

```bash
apt update && apt install -y python3 python3-pip python3-venv tmux
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
tmux new -s sellbot
python3 sell_0_ldu3.py
```

Detach from tmux: `Ctrl+B` then `D`. Reattach: `tmux attach -t sellbot`.
The bot uses long polling — no port needed. Data is stored in `bot.db`
(SQLite) next to the script.

## WARNING

The bot token is written inside `sell_0_ldu3.py`. Keep the GitHub repo
PRIVATE — a public repo would expose the token and anyone could control
the bot. On the VPS, prefer setting the `BOT_TOKEN` environment variable
instead of the hardcoded value.
