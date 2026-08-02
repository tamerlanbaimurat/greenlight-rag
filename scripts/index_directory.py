#!/usr/bin/env python3
"""Index every supported document below a directory."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn

from src.config import get_settings
from src.document_processor import get_file_extension, validate_file_size
from src.embedding_service import create_embedding_service
from src.ingestion_service import IngestionService
from src.vector_store import create_vector_store


console = Console()
SUPPORTED_EXTENSIONS = {"txt", "md", "pdf", "docx"}


def discover_files(directory: Path) -> list[Path]:
    """Return supported files in deterministic order."""
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and get_file_extension(str(path)) in SUPPORTED_EXTENSIONS
    )


def index_directory(directory_path: str) -> int:
    """Index files with bounded document and embedding-batch concurrency."""
    directory = Path(directory_path).expanduser().resolve()
    if not directory.is_dir():
        console.print(f"[bold red]Not a directory:[/bold red] {directory}")
        return 2

    files = discover_files(directory)
    if not files:
        console.print("[yellow]No supported files found.[/yellow]")
        return 0

    settings = get_settings()
    embedding_service = create_embedding_service(settings=settings)
    vector_store = create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
        settings.qdrant_vectors_on_disk,
    )
    ingestion_service = IngestionService(
        embedding_service,
        vector_store,
        settings.chunk_size,
        settings.chunk_overlap,
        settings.embedding_batch_size,
    )

    successful = 0
    unchanged = 0
    failed = 0
    total_chunks = 0
    console.print(f"Found [bold]{len(files)}[/bold] supported files")

    try:
        vector_store.ensure_collection(
            settings.embedding_dimension,
            settings.collection_schema,
        )
        with Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Indexing", total=len(files))
            window_size = settings.max_concurrent_ingestions * 2
            with ThreadPoolExecutor(
                max_workers=settings.max_concurrent_ingestions
            ) as executor:
                for start in range(0, len(files), window_size):
                    window = files[start : start + window_size]
                    futures = {}
                    for file_path in window:
                        relative_name = str(file_path.relative_to(directory))
                        if not validate_file_size(
                            str(file_path), settings.max_file_size_mb
                        ):
                            failed += 1
                            console.print(
                                f"[red]{relative_name}: exceeds "
                                f"{settings.max_file_size_mb} MB file limit[/red]"
                            )
                            progress.advance(task)
                            continue
                        future = executor.submit(
                            ingestion_service.index_file,
                            str(file_path),
                            relative_name,
                        )
                        futures[future] = relative_name

                    for future in as_completed(futures):
                        relative_name = futures[future]
                        try:
                            result = future.result()
                            successful += 1
                            if result.unchanged:
                                unchanged += 1
                            else:
                                total_chunks += result.chunks_indexed
                        except Exception as error:
                            failed += 1
                            console.print(f"[red]{relative_name}: {error}[/red]")
                        finally:
                            progress.advance(task)
    finally:
        embedding_service.close()
        vector_store.close()

    console.print(
        f"[bold green]Processed {successful} files; embedded {total_chunks} chunks.[/bold green] "
        f"Unchanged: {unchanged}. Failed: {failed}."
    )
    return 1 if failed else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="Directory to scan recursively")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    raise SystemExit(index_directory(arguments.directory))
