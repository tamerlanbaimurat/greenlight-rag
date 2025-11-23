"""Command-line interface for semantic search operations."""

import signal
import sys
import click
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn
from pathlib import Path

from src.config import get_settings
from src.embedding_service import create_embedding_service
from src.vector_store import create_vector_store
from src.document_processor import process_file, validate_file_size


console = Console()


def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully."""
    console.print("\n[yellow]⚠️  Operation cancelled by user[/yellow]")
    sys.exit(0)


# Register signal handler
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def get_services():
    """Get initialized services."""
    settings = get_settings()
    embedding_service = create_embedding_service(settings.embedding_model_name)
    vector_store = create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
    )
    return settings, embedding_service, vector_store


@click.group()
def cli():
    """RAG Embedding Search CLI - Semantic search for your file server."""
    pass


@cli.command()
@click.argument("query")
@click.option("--limit", "-l", default=10, help="Maximum number of results")
@click.option("--threshold", "-t", type=float, help="Minimum similarity score")
def search(query: str, limit: int, threshold: float):
    """Search for documents using semantic similarity."""
    try:
        _, embedding_service, vector_store = get_services()
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task(description="Searching...", total=None)
            
            # Generate query embedding
            query_vector = embedding_service.encode_single(query)
            
            # Search
            results = vector_store.search(
                query_vector=query_vector,
                limit=limit,
                score_threshold=threshold,
            )
        
        if not results:
            console.print("[yellow]No results found.[/yellow]")
            return
        
        # Display results in a table
        table = Table(title=f"Search Results for: '{query}'")
        table.add_column("Score", style="cyan", width=8)
        table.add_column("File", style="green")
        table.add_column("Preview", style="white")
        
        for result in results:
            score = f"{result['score']:.4f}"
            filename = result["payload"]["metadata"]["filename"]
            text_preview = result["payload"]["text"][:100] + "..."
            table.add_row(score, filename, text_preview)
        
        console.print(table)
        console.print(f"\n[bold]Found {len(results)} results[/bold]")
        
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise click.Abort()


@cli.command()
@click.argument("file_path", type=click.Path(exists=True))
def index(file_path: str):
    """Index a file for semantic search."""
    try:
        settings, embedding_service, vector_store = get_services()
        
        # Validate file
        if not validate_file_size(file_path, settings.max_file_size_mb):
            console.print(
                f"[bold red]Error:[/bold red] File size exceeds {settings.max_file_size_mb}MB limit"
            )
            raise click.Abort()
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            # Process file
            task = progress.add_task(description="Processing file...", total=None)
            chunks = process_file(
                file_path,
                settings.chunk_size,
                settings.chunk_overlap,
            )
            
            if not chunks:
                console.print("[bold red]Error:[/bold red] No content extracted from file")
                raise click.Abort()
            
            progress.update(task, description=f"Generating embeddings for {len(chunks)} chunks...")
            
            # Generate embeddings
            texts = [chunk["text"] for chunk in chunks]
            embeddings = embedding_service.encode(texts)
            
            progress.update(task, description="Indexing to vector store...")
            
            # Prepare and add to vector store
            import hashlib
            import time
            
            base_id = int(hashlib.md5(file_path.encode()).hexdigest()[:8], 16)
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
        
        console.print(f"[bold green]✓[/bold green] Successfully indexed {len(chunks)} chunks from {Path(file_path).name}")
        
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise click.Abort()


@cli.command()
@click.option("--force", "-f", is_flag=True, help="Force recreation without confirmation")
def init(force: bool):
    """Initialize the vector database collection."""
    try:
        settings, embedding_service, vector_store = get_services()
        
        if vector_store.collection_exists():
            console.print("[yellow]Collection already exists.[/yellow]")
            if not force and not click.confirm("Do you want to recreate it?", default=False):
                console.print("[blue]ℹ️  Keeping existing collection[/blue]")
                return
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task(description="Initializing collection...", total=None)
            dimension = embedding_service.get_dimension()
            vector_store.create_collection(dimension)
        
        console.print("[bold green]✓[/bold green] Collection initialized successfully")
        console.print(f"  Model: {settings.embedding_model_name}")
        console.print(f"  Dimension: {dimension}")
        console.print(f"  Collection: {settings.qdrant_collection_name}")
        
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise click.Abort()


@cli.command()
def status():
    """Show the status of the vector database."""
    try:
        settings, _, vector_store = get_services()
        
        if not vector_store.collection_exists():
            console.print("[yellow]Collection does not exist. Run 'init' first.[/yellow]")
            return
        
        info = vector_store.get_collection_info()
        
        table = Table(title="Vector Store Status")
        table.add_column("Property", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("Collection Name", settings.qdrant_collection_name)
        table.add_row("Status", info["status"])
        table.add_row("Points Count", str(info["points_count"]))
        table.add_row("Vectors Count", str(info["vectors_count"]))
        table.add_row("Host", f"{settings.qdrant_host}:{settings.qdrant_port}")
        
        console.print(table)
        
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise click.Abort()


if __name__ == "__main__":
    cli()

