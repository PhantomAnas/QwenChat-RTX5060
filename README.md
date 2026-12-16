# QwenChat-RTX5060

A **private, offline-capable ChatGPT-style chatbot** for Windows. It runs **Qwen4-35B-A3B** on your own GPU with [llama.cpp](https://github.com/ggml-org/llama.cpp) and has **free web search** with no API keys. It's tuned for an **8 GB GPU + 32 GB RAM** PC.

- **Chat window:** llama.cpp's built-in *Llama Chat*, opened as its own app window. It has markdown, code highlighting, saved chats with search, branching and editing, file/PDF attachments, and a collapsible thinking view.
- **Launcher:** pick a speed profile and thinking level, then Start, Open chat, or **Stop & unload**, which frees all RAM/VRAM. It shows live RAM/VRAM and has a RAM guard.
- **Web search:** the model gets `web_search` (a local [SearXNG](https://github.com/searxng/searxng) metasearch over Google, Bing, DuckDuckGo, Brave and more) and `read_page` tools. It searches, reads the pages and cites sources.
- **Long chats:** 128k-token context. Very long chats are compacted automatically.
- **Desktop shortcuts:** **Qwen Chat** starts it, **Stop Qwen Chat** unloads it.

Tested on Ryzen 5 5600, 32 GB DDR4, RTX 5060 8 GB, Windows 11.

## Speed on the test PC

| Profile | Writing speed | Reading (prompt) | RAM needed | VRAM | Use when |
|---|---|---|---|---|---|
| **ULTRA** (default) | ~46 tok/s | ~630 tok/s | ~19 GB | 7.5 GB | Fastest replies; close other heavy apps |
| MAX | ~33 tok/s | ~1000 tok/s | ~17.5 GB | 6.9 GB | Pasting long documents |
| APPS | ~25-38 tok/s | ~600 tok/s | ~12 GB | 5-6 GB | Browser and other apps open |

Tests run through the real chat window:
- **Web question:** "newest llama.cpp release?" → 5 tool calls (search + read GitHub) → correct answer with sources.
- **Long chat:** ~87k tokens, then recall a detail from the first message → correct (146 s on APPS).
- **Follow-up memory:** correct.

How these settings were found: [docs/TUNING.md](docs/TUNING.md).

## Install

1. **Python 3.10+** with "Add to PATH" ([python.org](https://www.python.org/downloads/windows/)), and an NVIDIA driver with CUDA 13 support.
2. **Download the model** (~33 GB, plus 1.1 GB for ULTRA) from [ggml-org/Qwen4-35B-A3B-GGUF](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF) into `D:\AIModels\Qwen4`. An NVMe drive is strongly recommended.
   - `Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf`, `-00002-`, `-00003-`
   - `mtp-Qwen4-35B-A3B-Q4_0.gguf` (only for the ULTRA profile)
3. **Run setup** in this folder:
   ```powershell
   git clone https://github.com/PhantomAnas/QwenChat-RTX5060.git
   cd QwenChat-RTX5060
   powershell -ExecutionPolicy Bypass -File setup.ps1
   ```
   Setup:
   - downloads llama.cpp b13171 (CUDA) into `engine\`
   - creates the Python environments
   - installs SearXNG: pinned version, Windows fixes included, no Docker or WSL
   - creates the desktop shortcuts

   Options:
   - `-ModelDir E:\models\Qwen4` if your model is somewhere else
   - `-EngineDir <folder>` to copy an existing llama.cpp CUDA build instead of downloading one
   - `-NoWebSearch`, `-NoShortcuts`

## Use

- Double-click **Qwen Chat**. The launcher starts the last-used profile and opens the chat window when the model is ready.
- **The first time the model searches**, Llama Chat asks for permission. Click **▾ next to "Allow once" → Always allow**, once for `web_search` and once for `read_page`.
- **Thinking** can be changed per chat with the 💡 button next to the model name: Off / Low / High / Extra High. The launcher sets the default.
- **To free RAM/VRAM** (games, video editing): **Stop & unload** in the launcher, or the **Stop Qwen Chat** shortcut. By default, closing the launcher also unloads the model.
- **Where chats are stored:** in `browser\`, a separate browser profile just for this app. To back them up or move them, use Llama Chat's Settings → Import/Export.

## How it works

```
Qwen Chat launcher (qwenchat.py, PyQt6)
 ├─ engine\qwenchat-server.exe   llama.cpp server, port 8090: model + Llama Chat UI
 │     --ui-config-file ui-config.json  (turns MCP on, adds the web tools server)
 ├─ search_server.py             MCP tools server, port 8899: web_search, read_page (stdlib only)
 │     └─ SearXNG                port 8889, started on demand, ~90 MB RAM
 └─ Brave / Edge / Chrome --app  chat window with its own profile (browser\)
```

- All profiles and settings are in **`profiles.json`**:
  - all experts on CPU (`--n-cpu-moe 40`), with the VRAM used for a big batch instead (`-ub`)
  - q8_0 KV cache
  - `ngram-mod` speculative decoding
  - in ULTRA, an MTP draft head (+36-41% writing speed)
- The engine is a renamed copy (`qwenchat-server.exe`) on its own ports, so it never conflicts with other llama.cpp setups. If another `llama-server` is running, the launcher offers to stop it first, since two copies of this model don't fit in 32 GB.
- **RAM guard:**
  - the status turns orange below 1.5 GB free
  - the model is stopped if free RAM stays under 0.5 GB for 5 s, before Windows freezes

## Troubleshooting

| Problem | Fix |
|---|---|
| Model fails to start | **Show log** in the launcher. "out of memory" → use APPS, or close apps that use VRAM |
| Search says "no results" | SearXNG engines can be rate-limited for a while; try again or rephrase. Log: `logs\searxng.log` |
| Chat window shows "MCP server error" | Web search was turned off in the launcher; turn it on and restart, or disable the server in Llama Chat settings |
| Slow replies while other apps are open | Use APPS; MAX and ULTRA need most of the 32 GB |

## License

MIT: see [LICENSE](LICENSE). llama.cpp (MIT), SearXNG (AGPL-3.0) and the Qwen4 weights are downloaded by setup or by you, under their own licenses, and are not included in this repo.
