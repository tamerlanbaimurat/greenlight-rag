.PHONY: help install setup start-db stop-db init search index status api clean test

help:
	@echo "RAG Embedding Search - Available Commands:"
	@echo ""
	@echo "  make install     - Install Python dependencies"
	@echo "  make setup       - Complete setup (install + start DB + init)"
	@echo "  make start-db    - Start Qdrant database"
	@echo "  make stop-db     - Stop Qdrant database"
	@echo "  make init        - Initialize vector collection"
	@echo "  make status      - Show collection status"
	@echo "  make api         - Start API server"
	@echo "  make test        - Run tests"
	@echo "  make clean       - Clean up generated files"
	@echo ""
	@echo "CLI Commands:"
	@echo "  make search QUERY='your query'  - Search documents"
	@echo "  make index FILE=/path/to/file   - Index a file"

install:
	python -m pip install --upgrade pip
	python -m pip install -r requirements-dev.txt

setup:
	@echo "🚀 Running complete setup..."
	@chmod +x scripts/setup.sh
	@./scripts/setup.sh

start-db:
	@echo "🐳 Starting Qdrant database..."
	docker compose up -d qdrant
	@echo "✓ Qdrant started on localhost:6333"

stop-db:
	@echo "🛑 Stopping Qdrant database..."
	docker compose stop qdrant

init:
	@echo "🗄️  Initializing collection..."
	python -m src.cli init

status:
	python -m src.cli status

api:
	@echo "🚀 Starting API server..."
	python main.py

search:
	@if [ -z "$(QUERY)" ]; then \
		echo "Usage: make search QUERY='your search query'"; \
		exit 1; \
	fi
	python -m src.cli search "$(QUERY)"

index:
	@if [ -z "$(FILE)" ]; then \
		echo "Usage: make index FILE=/path/to/file"; \
		exit 1; \
	fi
	python -m src.cli index "$(FILE)"

test:
	python -m pytest tests/ -v

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	find . -type d -name "*.egg-info" -exec rm -rf {} +
	rm -rf .pytest_cache
	rm -rf dist build
