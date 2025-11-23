#!/bin/bash

# Development script for RAG Embedding Search System
# This script helps you quickly start the development environment

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}==================================================${NC}"
echo -e "${GREEN}  RAG Embedding Search - Development Launcher${NC}"
echo -e "${GREEN}==================================================${NC}"
echo ""

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    echo -e "${YELLOW}⚠️  Docker is not running. Please start Docker and try again.${NC}"
    exit 1
fi

echo -e "${BLUE}📦 Starting Qdrant vector database...${NC}"
docker-compose up -d qdrant

# Wait for Qdrant to be ready
echo -e "${BLUE}⏳ Waiting for Qdrant to be ready...${NC}"
sleep 3

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo -e "${BLUE}🐍 Creating Python virtual environment...${NC}"
    python3 -m venv venv
fi

# Activate virtual environment
echo -e "${BLUE}🔌 Activating virtual environment...${NC}"
source venv/bin/activate

# Install Python dependencies if needed
if [ ! -f "venv/installed" ]; then
    echo -e "${BLUE}📥 Installing Python dependencies...${NC}"
    pip install -r requirements.txt
    touch venv/installed
fi

# Initialize collection if needed
echo -e "${BLUE}🔧 Checking collection...${NC}"
python -m src.cli init 2>/dev/null || echo "Collection already initialized"

# Start API server in background
echo -e "${BLUE}🚀 Starting FastAPI backend...${NC}"
python main.py &
API_PID=$!

# Wait for API to be ready
echo -e "${BLUE}⏳ Waiting for API to be ready...${NC}"
sleep 3

# Check if node_modules exists in vue.js
if [ ! -d "vue.js/node_modules" ]; then
    echo -e "${BLUE}📦 Installing frontend dependencies...${NC}"
    cd vue.js
    npm install
    cd ..
fi

# Start frontend dev server
echo -e "${BLUE}🎨 Starting Vue.js frontend...${NC}"
cd vue.js
npm run dev &
FRONTEND_PID=$!
cd ..

echo ""
echo -e "${GREEN}==================================================${NC}"
echo -e "${GREEN}  ✅ Development environment is ready!${NC}"
echo -e "${GREEN}==================================================${NC}"
echo ""
echo -e "${BLUE}📱 Frontend:${NC}  http://localhost:3000"
echo -e "${BLUE}🔌 API:${NC}       http://localhost:8000"
echo -e "${BLUE}📚 API Docs:${NC}  http://localhost:8000/docs"
echo -e "${BLUE}🗄️  Qdrant:${NC}    http://localhost:6333/dashboard"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop all services${NC}"
echo ""

# Wait for user interrupt
trap "echo -e '\n${BLUE}🛑 Stopping services...${NC}'; kill $API_PID $FRONTEND_PID 2>/dev/null; docker-compose stop qdrant; echo -e '${GREEN}✅ All services stopped${NC}'; exit 0" INT

# Keep script running
wait

