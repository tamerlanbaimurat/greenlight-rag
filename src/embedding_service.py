"""Embedding service for generating text embeddings using local models."""

from typing import List
from sentence_transformers import SentenceTransformer


class EmbeddingService:
    """Service for generating embeddings using Sentence Transformers."""

    def __init__(self, model_name: str):
        """Initialize the embedding service with a specific model.
        
        Args:
            model_name: Name of the model to load from HuggingFace
        """
        self._model_name = model_name
        self._model = None

    def _load_model(self) -> SentenceTransformer:
        """Load the embedding model lazily."""
        if self._model is None:
            self._model = SentenceTransformer(self._model_name)
        return self._model

    def encode(self, texts: List[str], batch_size: int = 32, show_progress: bool = False) -> List[List[float]]:
        """Encode a list of texts into embeddings.
        
        Args:
            texts: List of text strings to encode
            batch_size: Batch size for encoding (default: 32)
            show_progress: Whether to show progress bar (default: False)
            
        Returns:
            List of embedding vectors
        """
        model = self._load_model()
        embeddings = model.encode(
            texts, 
            convert_to_numpy=True,
            batch_size=batch_size,
            show_progress_bar=show_progress
        )
        return embeddings.tolist()

    def encode_single(self, text: str) -> List[float]:
        """Encode a single text into an embedding.
        
        Args:
            text: Text string to encode
            
        Returns:
            Embedding vector
        """
        return self.encode([text])[0]

    def get_dimension(self) -> int:
        """Get the dimension of the embedding vectors.
        
        Returns:
            Dimension of the embedding vectors
        """
        model = self._load_model()
        return model.get_sentence_embedding_dimension()


def create_embedding_service(model_name: str) -> EmbeddingService:
    """Factory function to create an embedding service.
    
    Args:
        model_name: Name of the model to use
        
    Returns:
        Initialized EmbeddingService instance
    """
    return EmbeddingService(model_name)

