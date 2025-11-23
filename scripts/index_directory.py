#!/usr/bin/env python3
"""Utility script to index all files in a directory."""

import sys
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn

from src.config import get_settings
from src.embedding_service import create_embedding_service
from src.vector_store import create_vector_store
from src.document_processor import (
    process_file,
    validate_file_size,
    get_file_extension,
)

console = Console()

SUPPORTED_EXTENSIONS = {"txt", "md", "pdf", "docx"}


def index_directory(directory_path: str):
    """Index all supported files in a directory.
    
    Args:
        directory_path: Path to the directory to index
    """
    settings = get_settings()
    embedding_service = create_embedding_service(settings.embedding_model_name)
    vector_store = create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
    )
    
    # Find all supported files
    directory = Path(directory_path)
    if not directory.exists() or not directory.is_dir():
        console.print(f"[bold red]Error:[/bold red] {directory_path} is not a valid directory")
        sys.exit(1)
    
    files = [
        f for f in directory.rglob("*")
        if f.is_file() and get_file_extension(str(f)) in SUPPORTED_EXTENSIONS
    ]
    
    if not files:
        console.print(f"[yellow]No supported files found in {directory_path}[/yellow]")
        return
    
    console.print(f"[bold]Found {len(files)} files to index[/bold]")
    
    total_chunks = 0
    successful = 0
    failed = 0
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Indexing files...", total=len(files))
        
        for file_path in files:
            try:
                # Validate file size
                if not validate_file_size(str(file_path), settings.max_file_size_mb):
                    console.print(f"[yellow]Skipping {file_path.name} (too large)[/yellow]")
                    failed += 1
                    progress.advance(task)
                    continue
                
                # Process file
                chunks = process_file(
                    str(file_path),
                    settings.chunk_size,
                    settings.chunk_overlap,
                )
                
                if not chunks:
                    console.print(f"[yellow]Skipping {file_path.name} (no content)[/yellow]")
                    failed += 1
                    progress.advance(task)
                    continue
                
                # Generate embeddings
                texts = [chunk["text"] for chunk in chunks]
                embeddings = embedding_service.encode(texts)
                
                # Add to vector store
                import hashlib
                import time
                
                base_id = int(hashlib.md5(str(file_path).encode()).hexdigest()[:8], 16)
                ids = [base_id + idx for idx in range(len(chunks))]
                
                payloads = [
                    {
                        "text": chunk["text"],
                        "chunk_index": chunk["chunk_index"],
                        "metadata": chunk["metadata"],
                        "indexed_at": time.time(),
                    }
                    for chunk in chunks
                ]
                
                vector_store.add_points(ids, embeddings, payloads)
                
                total_chunks += len(chunks)
                successful += 1
                
            except Exception as e:
                console.print(f"[red]Error indexing {file_path.name}: {str(e)}[/red]")
                failed += 1
            
            progress.advance(task)
    
    console.print("\n[bold green]Indexing complete![/bold green]")
    console.print(f"  ✓ Successfully indexed: {successful} files")
    console.print(f"  ✓ Total chunks: {total_chunks}")
    if failed > 0:
        console.print(f"  ✗ Failed: {failed} files")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        console.print("[bold]Usage:[/bold] python scripts/index_directory.py <directory_path>")
        sys.exit(1)
    
    index_directory(sys.argv[1])

