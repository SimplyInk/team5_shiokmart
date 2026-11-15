# Restart Test Case: Session Survives Restart

**Requirement:** a restart (or crash) does not lose the session (HARNESS_CHECKLIST §5).

**Date:** 15 Nov 2026. **Code:** `feat/label-facts-chatbot`, commit `0cae9f6` (later commits are docs and config only).

**Checkpoint:** `SqliteSaver` writes to `outputs/chatbot.sqlite` (`CHECKPOINT_DB`), set in `shiokmart/backend.py` (lines 431–434 on `main`, 437–439 on `feat/label-facts-chatbot`). Persisted on disk, not in memory.

**Setup:** chatbot page on port 8601, `ENABLE_LLM_ROUTING=false` (no paid calls).

# Asking before the restart

**Query:**

Is SM-1001 halal?

**Response:**

Shiok Snacks Laksa Instant Noodles (4-pack) (SM-1001)\
Halal:\
- batch A3579: Halal certified (MUIS mark on the label)

Sources: Product label for SM-1001

![Restart - Before](./restart-session-before.png "Restart - Before")

# Stopping and starting the chatbot

The app was stopped by terminating its process tree (`taskkill /T /F`), then started again.

# Opening the app with no saved link

**Response:**

A new, empty chat with no earlier answer. The app creates a new thread id when the URL has no `?chat=` value, so the browser does not hold the earlier conversation.

![Restart - Fresh load, no link](./restart-session-fresh-load.png "Restart - Fresh load, no link")

# Reopening the same chat

**Response:**

The same question and answer were shown again, from the same private URL (`?chat=<thread id>`). The earlier answer came from the saved checkpoint, because the fresh load before it showed nothing.

![Restart - After](./restart-session-after.png "Restart - After")

# Design: how a chat is reopened

- Each chat has a thread id, a random UUID version 4 (`uuid.uuid4()`, `shiokmart/app.py`). Its text form looks like `82903725-6fea-450e-a00a-ca3aecd7fa99`.
- The page keeps the thread id in the URL (`?chat=<thread id>`). A valid id reopens that chat. A missing or invalid id starts a new, empty chat, and an invalid id also shows a warning.
- The sidebar lists only the chats created in the current browser session. It does not list saved chats after a restart, by design: `retrieve_all_threads` returns only permitted threads (`shiokmart/backend.py`, around line 443), so one visitor cannot see another visitor's chats.
- So a saved chat is reopened through its URL. The sidebar's "Conversation 1" after a fresh load is a new chat, not the saved one (checked in the browser).
- The URL is the only key to the chat. The app has no login, so anyone with the URL can open the chat, and losing the URL means losing access to it from the app.

# Saved chat URL (address bar)

The address bar shows the thread id that reopens the chat after a restart, and the earlier answer is shown on the page.

![Saved chat URL with thread id](./restart-session-url.png "Saved chat URL with thread id")

# Result

Pass for one exchange. The conversation returned after the restart.

# Limits

- The stop was a forced termination, not a graceful shutdown. It is close to a crash, but not a power loss.
- The two screenshots are byte-identical. That matches a restore that renders the same page.

# Note on the checklist reference

HARNESS_CHECKLIST previously cited "NB 03 pattern". NB 03 in the AI-Fundamentals course (`03_prompt_chaining.ipynb`) has no checkpointer. The notebook that uses a checkpointer (NB 10) uses `MemorySaver`, which is in-memory and does not survive a restart. This branch uses `SqliteSaver`.
