# Sell Bot (Python) — @DARK67HACK edition

Telegram shop bot (pyTelegramBotAPI). Force-join channel @DARK67HACK.

## Setup — set your bot token first

The bot reads the token from the `BOT_TOKEN` environment variable, falling back to line 29 of `sell_0_ldu3.py`. After cloning, set it one of
these two ways:

```bash
export BOT_TOKEN="YOUR_BOT_TOKEN"
```

or edit `sell_0_ldu3.py` line 29 and put your token between the quotes.

(Admin can also set the Pandora API key from inside the bot; the code
ships with an empty default.)

## Run on a VPS (Ubuntu)

```bash
apt update && apt install -y git python3 python3-pip python3-venv tmux
git clone https://github.com/poke999craft-del/sell-bot.git
cd sell-bot
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN="YOUR_BOT_TOKEN"
tmux new -s sellbot
python3 sell_0_ldu3.py
```

Detach from tmux: `Ctrl+B` then `D`. Reattach: `tmux attach -t sellbot`.
The bot uses long polling — no port needed. Data is stored in `bot.db`
(SQLite) next to the script.
