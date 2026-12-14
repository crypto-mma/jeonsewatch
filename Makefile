.PHONY: demo replay-recorded test bench lint-hygiene

PORT ?= 8765
HOST ?= 127.0.0.1

demo:
	@uv run python -m core.bench
	@uv run python -m scripts.export_traces
	@echo "Starting JeonseWatch 2-screen UI at http://$(HOST):$(PORT) (Ctrl+C to stop)"
	@uv run python -m web.server --mode demo --host $(HOST) --port $(PORT)

replay-recorded:
	@uv run python -m core.bench
	@uv run python -m scripts.export_traces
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
		echo "Starting JeonseWatch recorded replay UI at http://$(HOST):$(PORT) (Ctrl+C to stop)"; \
		uv run python -m web.server --mode recorded --host $(HOST) --port $(PORT); \
	fi

test:
	@uv run pytest -v

bench:
	@uv run python -m core.bench

lint-hygiene:
	@uv run python -m scripts.lint_hygiene
