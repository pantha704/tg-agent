import json, os, subprocess, time, sys, requests, re

CONFIG = json.load(open("/home/panther/.config/opencode/tokens.json"))
TG_TOKEN = CONFIG["telegram"]["bot_token"]
CHAT_ID = CONFIG["telegram"]["chat_id"]

last_offset = 0
PENDING_FILE = "/home/panther/.opencode/pending.json"
OPENCODE = "/home/panther/.opencode/bin/opencode"
TMUX_BIN = "/home/panther/.local/bin/tmux"

def strip_ansi(s):
    return re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', s).strip()

SYSTEM_PROMPT = """You are panther's AI terminal agent running on his Linux PC. You run inside opencode.

When he asks you to do something:
1. Answer directly in 1-3 sentences.
2. If he asks you to run a command, explain what you'll do and ask for approval.
3. For ambiguous requests, ask a clarifying question.

CRITICAL: Do NOT call run_bash directly. Instead, when you need to run something, tell the user:
"Run: `{command}` ? Reply y to execute."
The bot will handle the execution separately."""

def run_bash(cmd):
    try:
        r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=30)
        out = r.stdout[-2000:] if len(r.stdout) > 2000 else r.stdout
        err = r.stderr[-2000:] if len(r.stderr) > 2000 else r.stderr
        return out + ("\nSTDERR:\n" + err if err else "")
    except Exception as e:
        return f"Error: {e}"

tools = [{
    "type": "function",
    "function": {
        "name": "run_bash",
        "description": "Execute a bash command on the machine",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "bash command to run"}
            },
            "required": ["cmd"]
        }
    }
}]

def load_pending():
    if os.path.exists(PENDING_FILE):
        try:
            return json.load(open(PENDING_FILE))
        except: pass
    return None

def save_pending(cmd):
    json.dump({"cmd": cmd, "time": time.time()}, open(PENDING_FILE, "w"))

def clear_pending():
    if os.path.exists(PENDING_FILE):
        os.remove(PENDING_FILE)

clear_pending()

def send_msg(text):
    requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": text[:3500]})

def call_opencode(user_text):
    try:
        r = subprocess.run(
            [OPENCODE, "run", user_text],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "HOME": "/home/panther"}
        )
        out = strip_ansi(r.stdout) or strip_ansi(r.stderr)
        return out[:3000] or "(no response)"
    except subprocess.TimeoutExpired:
        return "Response timed out (120s)"
    except Exception as e:
        return f"Opencode error: {e}"

def process_message(text):
    pending = load_pending()
    if pending:
        if text.strip().lower() in ("y", "yes", "ye", "run", "do it"):
            cmd = pending["cmd"]
            send_msg(f"Executing: `{cmd}`...")
            result = run_bash(cmd)
            clear_pending()
            return f"Output:\n```\n{result[:2000]}\n```"
        else:
            clear_pending()
            return f"Cancelled: `{pending['cmd']}`"

    # Check if it's a bash execution request from opencode's output
    # Pattern: "Run: `command` ? Reply y to execute."
    approval_match = re.search(r"Run:\s*`([^`]+)`\s*\?\s*Reply\s+y", text, re.IGNORECASE)
    if approval_match:
        cmd = approval_match.group(1)
        save_pending(cmd)
        return f"Approve: `{cmd}` ?\nReply **y** to run, anything else to cancel."

    # Send to opencode
    reply = call_opencode(text)

    # Check if opencode wants to run a command
    approval_match = re.search(r"Run:\s*`([^`]+)`\s*\?\s*Reply\s+y", reply, re.IGNORECASE)
    if approval_match:
        cmd = approval_match.group(1)
        save_pending(cmd)
        return f"{reply}\n\nApprove: `{cmd}` ?\nReply **y** to run, anything else to cancel."

    return reply

def ensure_tmux_session():
    NODE_PATH = "/home/panther/.local/share/mise/installs/node/lts/bin"
    PATH_WITH_NODE = f"{NODE_PATH}:{os.environ.get('PATH', '/usr/bin:/bin')}"
    env = {**os.environ, "TMUX_TMPDIR": "/tmp", "PATH": PATH_WITH_NODE}
    socket_path = "/tmp/tmux-1000/default"
    try:
        r = subprocess.run([TMUX_BIN, "has-session", "-t", "opencode"],
            capture_output=True, env=env)
        if r.returncode == 0:
            print("tmux opencode session exists", flush=True)
            return
        # Stale socket cleanup
        if os.path.exists(socket_path):
            os.remove(socket_path)
            print("Removed stale tmux socket", flush=True)
        subprocess.run([TMUX_BIN, "new-session", "-d", "-s", "opencode",
            "-c", "/home/panther", OPENCODE], capture_output=True, env=env)
        print("Created tmux opencode session", flush=True)
    except Exception as e:
        print(f"tmux setup: {e}", flush=True)

ensure_tmux_session()
print("Bot daemon starting (opencode backend)...", flush=True)
while True:
    try:
        r = requests.get(f"https://api.telegram.org/bot{TG_TOKEN}/getUpdates",
            params={"offset": last_offset + 1, "timeout": 30})
        updates = r.json().get("result", [])
        if updates:
            print(f"Polled: {len(updates)} updates", flush=True)
        for u in updates:
            last_offset = u["update_id"]
            msg = u.get("message", {})
            if msg.get("chat", {}).get("id") != CHAT_ID:
                continue
            text = msg.get("text", "").strip()
            if not text:
                continue
            print(f"Got: {text[:80]}", flush=True)
            reply = process_message(text)
            send_msg(reply)
            print(f"Replied: {len(reply)} chars", flush=True)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr, flush=True)
        time.sleep(5)
