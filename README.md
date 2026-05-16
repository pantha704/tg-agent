# tg-agent

Telegram bot agent powered by **opencode** (deepseek-v4-flash-free model).

Pipes Telegram messages through `opencode run` for LLM reasoning, with an approval flow for shell commands.

## Architecture

```
Telegram → tg-agent.py → opencode run → LLM response → Telegram
                              ↓ (if cmd requested)
                        user approves "y" → bash executes → output back
```

## Features

- Approval-based bash execution (user must reply `y` to run)
- tmux session management for persistent opencode access
- systemd user service for auto-start + crash recovery
- Tailscale SSH remote access

## Files

| File | Purpose |
|------|---------|
| `tg-agent.py` | Main daemon script |
| `tg-agent.service` | systemd user unit for auto-start |
| `requirements.txt` | Python dependencies |

## Setup

1. Install deps: `pip install -r requirements.txt`
2. Set tokens in `~/.config/opencode/tokens.json`
3. Copy service: `cp tg-agent.service ~/.config/systemd/user/`
4. Enable: `systemctl --user enable --now tg-agent.service`
