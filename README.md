# RAG Embedding Search System

> Status: The project is still under active development. Expect breaking changes and missing features while the embedding service, API, and Vue UI are stabilized.

## What This Repository Contains

- Document indexing pipeline that chunks PDF/DOCX/TXT/MD files and stores embeddings in Qdrant.
- FastAPI backend with REST + CLI entry points for indexing and semantic search.
- Vue 3 frontend for drag-and-drop uploads and querying the vector store.
- Docker Compose setup for Qdrant, API, and UI services.

## Current Components

- `src/embedding_service.py` – local Qwen embedding generation.
- `src/vector_store.py` – Qdrant client for insert/search operations.
- `src/document_processor.py` – text extraction + chunking helpers.
- `src/api.py` and `src/cli.py` – REST endpoints and CLI workflows.
- `vue.js/` – experimental UI (Vite dev server, not yet production ready).

## Development Quick Start

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# run Qdrant
docker compose up -d qdrant

# initialize + serve API
python -m src.cli init
python main.py
```

Run the frontend separately:

```bash
cd vue.js
npm install
npm run dev
```

## Roadmap

- Harden document ingestion and error handling.
- Improve search relevance scoring + evaluation.
- Add auth/rate limiting to the API.
- Finalize production deployment instructions.

## Contributing

Issues and PRs are welcome while the project is in flux. Please open an issue before large changes and avoid committing secrets or proprietary data.
