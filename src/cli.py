"""Command-line interface for indexing and semantic search."""

from pathlib import Path
import signal
import sys

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from src.config import Settings, get_settings
from src.document_processor import get_file_extension, validate_file_size
from src.embedding_service import EmbeddingService, create_embedding_service
from src.ingestion_service import IngestionService
from src.vector_store import VectorStore, create_vector_store


console = Console()
SUPPORTED_EXTENSIONS = {"txt", "md", "pdf", "docx"}


def signal_handler(_signal, _frame):
    console.print("\n[yellow]Operation cancelled[/yellow]")
    raise SystemExit(130)


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def get_vector_store(settings: Settings) -> VectorStore:
    return create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
        settings.qdrant_vectors_on_disk,
    )


def get_search_services() -> tuple[Settings, EmbeddingService, VectorStore]:
    settings = get_settings()
    embedding_service = create_embedding_service(settings=settings)
    vector_store = get_vector_store(settings)
    vector_store.ensure_collection(
        settings.embedding_dimension,
        settings.collection_schema,
    )
    return settings, embedding_service, vector_store


def get_ingestion_services() -> tuple[Settings, IngestionService, VectorStore]:
    settings, embedding_service, vector_store = get_search_services()
    ingestion_service = IngestionService(
        embedding_service,
        vector_store,
        settings.chunk_size,
        settings.chunk_overlap,
        settings.embedding_batch_size,
    )
    return settings, ingestion_service, vector_store


@click.group()
def cli():
    """Fast semantic search for PDF, DOCX, text, and Markdown files."""


@cli.command()
@click.argument("query")
@click.option("--limit", "-l", default=10, type=click.IntRange(1, 100))
@click.option("--threshold", "-t", type=click.FloatRange(0.0, 1.0))
def search(query: str, limit: int, threshold: float | None):
    """Search indexed chunks by semantic similarity."""
    embedding_service: EmbeddingService | None = None
    vector_store: VectorStore | None = None
    try:
        _, embedding_service, vector_store = get_search_services()
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task(description="Searching...", total=None)
            query_vector = embedding_service.encode_single(query.strip())
            results = vector_store.search(query_vector, limit, threshold)

        if not results:
            console.print("[yellow]No results found.[/yellow]")
            return

        table = Table(title=f"Search results for: {query!r}")
        table.add_column("Score", style="cyan", width=8)
        table.add_column("File", style="green")
        table.add_column("Page", width=6)
        table.add_column("Preview")
        for result in results:
            payload = result["payload"]
            metadata = payload.get("metadata", {})
            preview = payload.get("text", "")[:140].replace("\n", " ")
            table.add_row(
                f"{result['score']:.4f}",
                metadata.get("filename", "Unknown"),
                str(metadata.get("page_number", "-")),
                preview,
            )
        console.print(table)
    except Exception as error:
        console.print(f"[bold red]Error:[/bold red] {error}")
        raise click.Abort() from error
    finally:
        if embedding_service:
            embedding_service.close()
        if vector_store:
            vector_store.close()


@cli.command()
@click.argument("file_path", type=click.Path(exists=True, dir_okay=False))
def index(file_path: str):
    """Index one file using bounded remote-embedding batches."""
    vector_store: VectorStore | None = None
    ingestion_service: IngestionService | None = None
    try:
        settings, ingestion_service, vector_store = get_ingestion_services()
        extension = get_file_extension(file_path)
        if extension not in SUPPORTED_EXTENSIONS:
            raise click.ClickException(f"Unsupported file type: {extension}")
        if not validate_file_size(file_path, settings.max_file_size_mb):
            raise click.ClickException(
                f"File exceeds the {settings.max_file_size_mb} MB limit"
            )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task(description="Extracting, embedding, and indexing...", total=None)
            result = ingestion_service.index_file(file_path)

        if result.unchanged:
            console.print(
                f"[bold green]Unchanged:[/bold green] reused "
                f"{result.chunks_indexed} existing chunks for {result.source_name}"
            )
        else:
            console.print(
                f"[bold green]Indexed {result.chunks_indexed} chunks[/bold green] "
                f"from {result.source_name}"
            )
        console.print(f"Document ID: {result.document_id}")
    except click.ClickException:
        raise
    except Exception as error:
        console.print(f"[bold red]Error:[/bold red] {error}")
        raise click.Abort() from error
    finally:
        if ingestion_service:
            ingestion_service.embedding_service.close()
        if vector_store:
            vector_store.close()


@cli.command(name="init")
@click.option("--force", "-f", is_flag=True, help="Recreate this v2 collection")
def initialize(force: bool):
    """Create or validate the versioned vector collection."""
    settings = get_settings()
    vector_store = get_vector_store(settings)
    try:
        recreate = force
        if vector_store.collection_exists() and not force:
            try:
                vector_store.validate_schema(
                    settings.embedding_dimension,
                    settings.collection_schema,
                )
                console.print("[green]Collection already exists and is compatible.[/green]")
                return
            except Exception as error:
                console.print(f"[yellow]{error}[/yellow]")
                recreate = click.confirm(
                    "Recreate this collection and discard its indexed vectors?",
                    default=False,
                )
                if not recreate:
                    return

        vector_store.create_collection(
            settings.embedding_dimension,
            schema_metadata=settings.collection_schema,
            recreate=recreate,
        )
        console.print("[bold green]Collection initialized.[/bold green]")
        console.print(f"Collection: {settings.qdrant_collection_name}")
        console.print(f"Provider/model: {settings.embedding_provider}/{settings.embedding_model_name}")
        console.print(f"Dimension: {settings.embedding_dimension}")
    except Exception as error:
        console.print(f"[bold red]Error:[/bold red] {error}")
        raise click.Abort() from error
    finally:
        vector_store.close()


@cli.command()
def status():
    """Show vector collection status without calling the embedding provider."""
    settings = get_settings()
    vector_store = get_vector_store(settings)
    try:
        if not vector_store.collection_exists():
            console.print("[yellow]Collection does not exist. Run 'init' first.[/yellow]")
            return
        info = vector_store.get_collection_info()
        table = Table(title="Vector store status")
        table.add_column("Property", style="cyan")
        table.add_column("Value", style="green")
        table.add_row("Collection", info["collection_name"])
        table.add_row("Status", info["status"])
        table.add_row("Chunks", str(info["points_count"]))
        table.add_row("Indexed vectors", str(info["indexed_vectors_count"]))
        table.add_row("Segments", str(info["segments_count"]))
        table.add_row("Host", f"{settings.qdrant_host}:{settings.qdrant_port}")
        console.print(table)
    except Exception as error:
        console.print(f"[bold red]Error:[/bold red] {error}")
        raise click.Abort() from error
    finally:
        vector_store.close()


if __name__ == "__main__":
    cli()
