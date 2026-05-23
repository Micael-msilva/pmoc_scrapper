install:
	pip install -r requirements.txt && playwright install

test:
	PYTHONPATH=. pytest tests/ -v --asyncio-mode=auto

test-unit:
	PYTHONPATH=. pytest tests/unit/ -v --asyncio-mode=auto

test-integration:
	PYTHONPATH=. pytest tests/integration/ -v --asyncio-mode=auto

fix-outputs-permissions:
	mkdir -p outputs && sudo chown -R $$(id -u):$$(id -g) outputs

run:
	docker compose up

migrate:
	alembic upgrade head

lint:
	ruff check app/ tests/