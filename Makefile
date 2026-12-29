PY ?= .venv/bin/python
PORTA ?= 8765

.PHONY: setup dados fetch load build export teste serve

setup:            ## cria o ambiente Python
	uv venv .venv
	uv pip install --python .venv/bin/python -e ".[dev]"

dados:            ## baixa as fontes e regrava app/data
	$(PY) -m pipeline all

fetch load build export:
	$(PY) -m pipeline $@

teste:
	$(PY) -m pytest -q

serve:            ## abre o terminal em http://127.0.0.1:$(PORTA)
	python3 -m http.server $(PORTA) --bind 127.0.0.1 --directory app
