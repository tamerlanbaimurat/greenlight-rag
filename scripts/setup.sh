#!/bin/bash
# Quick setup script for RAG Embedding Search

set -e

echo "🚀 Setting up RAG Embedding Search System..."

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed. Please install Python 3.11 or higher."
    exit 1
fi

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo "❌ Docker is not installed. Please install Docker to run Qdrant."
    exit 1
fi

# Create virtual environment
echo "📦 Creating virtual environment..."
python3 -m venv .venv

# Activate virtual environment
echo "🔧 Activating virtual environment..."
source .venv/bin/activate

# Install dependencies
echo "📥 Installing dependencies..."
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

# Copy environment file
if [ ! -f .env ]; then
    echo "📝 Creating .env file..."
    cp env.example .env
fi

# Start Qdrant
echo "🐳 Starting Qdrant vector database..."
docker compose up -d qdrant

# Wait for Qdrant to be ready
echo "⏳ Waiting for Qdrant to be ready..."
sleep 5

# Initialize collection
echo "🗄️  Initializing vector collection..."
python -m src.cli init

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Set OPENAI_API_KEY (or OPENROUTER_API_KEY) in .env"
echo "  2. Activate the virtual environment: source .venv/bin/activate"
echo "  3. Index a file: python -m src.cli index /path/to/file.pdf"
echo "  4. Search: python -m src.cli search 'your query'"
echo "  5. Start API server: python main.py"
echo ""
echo "API will be available at: http://localhost:8000"
echo "API docs: http://localhost:8000/docs"
