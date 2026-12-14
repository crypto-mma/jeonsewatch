.PHONY: demo replay-recorded test bench lint-hygiene

PORT ?= 8765
HOST ?= 127.0.0.1

demo:
	@uv run python -m core.bench
	@if [ -n "$$GOOGLE_API_KEY" ] || [ -n "$$GEMINI_API_KEY" ] || [ -n "$$OPENAI_API_KEY" ] || [ -n "$$ANTHROPIC_API_KEY" ] || [ -n "$$OLLAMA_MODEL" ]; then \
		echo "Live LLM key detected -> starting JeonseWatch 2-screen UI (live LLM) at http://$(HOST):$(PORT)"; \
		uv run python -m web.server --mode demo --live-llm --host $(HOST) --port $(PORT); \
	else \
		uv run python -m scripts.export_traces --out-dir .runtime/traces; \
		echo "No API key detected -> starting JeonseWatch 2-screen UI (deterministic mode, .runtime/) at http://$(HOST):$(PORT)"; \
		uv run python -m web.server --mode demo --host $(HOST) --port $(PORT); \
	fi

replay-recorded:
	@test -f traces/live_gemini_summary.json || (echo "Missing committed traces/live_gemini_summary.json" && exit 1)
	@if [ "$(HEADLESS)" = "1" ]; then \
		uv run python -c "import time, subprocess, urllib.request; \
		p = subprocess.Popen(['uv', 'run', 'python', '-m', 'web.server', '--mode', 'recorded', '--host', '$(HOST)', '--port', '$(PORT)']); \
		time.sleep(2); \
		urls = ['http://$(HOST):$(PORT)/', 'http://$(HOST):$(PORT)/api/health', 'http://$(HOST):$(PORT)/api/state', 'http://$(HOST):$(PORT)/api/traces']; \
		codes = [urllib.request.urlopen(u, timeout=5).status for u in urls]; \
		p.terminate(); p.wait(timeout=5); \
		assert all(c == 200 for c in codes), codes; \
		print('REPLAY_RECORDED_OK:', dict(zip(urls, codes)))"; \
	else \
		echo "Starting JeonseWatch recorded replay UI (serving committed live Gemini traces/) at http://$(HOST):$(PORT) (Ctrl+C to stop)"; \
		uv run python -m web.server --mode recorded --host $(HOST) --port $(PORT); \
	fi

test:
	@uv run pytest -v

bench:
	@uv run python -m core.bench

lint-hygiene:
	@uv run python -m scripts.lint_hygiene
