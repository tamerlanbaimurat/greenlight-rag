"""Vector store implementation using Qdrant."""

from typing import List, Dict, Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
)


class VectorStore:
    """Vector store for managing embeddings in Qdrant."""

    def __init__(self, host: str, port: int, collection_name: str):
        """Initialize the vector store.
        
        Args:
            host: Qdrant server host
            port: Qdrant server port
            collection_name: Name of the collection to use
        """
        self._host = host
        self._port = port
        self._collection_name = collection_name
        self._client = None

    def _get_client(self) -> QdrantClient:
        """Get or create Qdrant client."""
        if self._client is None:
            self._client = QdrantClient(host=self._host, port=self._port)
        return self._client

    def create_collection(self, dimension: int) -> None:
        """Create a collection if it doesn't exist.
        
        Args:
            dimension: Dimension of the embedding vectors
        """
        client = self._get_client()
        
        # Delete collection if it exists
        try:
            client.delete_collection(collection_name=self._collection_name)
        except Exception:
            pass  # Collection doesn't exist, that's fine
        
        # Create new collection
        client.create_collection(
            collection_name=self._collection_name,
            vectors_config=VectorParams(size=dimension, distance=Distance.COSINE),
        )

    def collection_exists(self) -> bool:
        """Check if the collection exists.
        
        Returns:
            True if collection exists, False otherwise
        """
        client = self._get_client()
        try:
            client.get_collection(self._collection_name)
            return True
        except Exception:
            return False

    def add_points(
        self,
        ids: List[int],
        vectors: List[List[float]],
        payloads: List[Dict[str, Any]],
    ) -> None:
        """Add points to the collection.
        
        Args:
            ids: List of unique IDs for the points
            vectors: List of embedding vectors
            payloads: List of metadata dictionaries
        """
        client = self._get_client()
        points = [
            PointStruct(id=id_, vector=vector, payload=payload)
            for id_, vector, payload in zip(ids, vectors, payloads)
        ]
        client.upsert(collection_name=self._collection_name, points=points, wait=True)

    def search(
        self,
        query_vector: List[float],
        limit: int = 10,
        score_threshold: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Search for similar vectors.
        
        Args:
            query_vector: Query embedding vector
            limit: Maximum number of results to return
            score_threshold: Minimum similarity score threshold
            
        Returns:
            List of search results with scores and payloads
        """
        client = self._get_client()
        
        # Try the newer API first
        try:
            results = client.query_points(
                collection_name=self._collection_name,
                query=query_vector,
                limit=limit,
                score_threshold=score_threshold,
            ).points
        except AttributeError:
            # Fall back to older API
            results = client.search(
                collection_name=self._collection_name,
                query_vector=query_vector,
                limit=limit,
                score_threshold=score_threshold,
            )
        
        return [
            {
                "id": result.id,
                "score": result.score,
                "payload": result.payload,
            }
            for result in results
        ]

    def search_with_filter(
        self,
        query_vector: List[float],
        filter_field: str,
        filter_value: str,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Search with metadata filtering.
        
        Args:
            query_vector: Query embedding vector
            filter_field: Field name to filter on
            filter_value: Value to match
            limit: Maximum number of results
            
        Returns:
            List of filtered search results
        """
        client = self._get_client()
        query_filter = Filter(
            must=[FieldCondition(key=filter_field, match=MatchValue(value=filter_value))]
        )
        
        # Try newer API first
        try:
            results = client.query_points(
                collection_name=self._collection_name,
                query=query_vector,
                query_filter=query_filter,
                limit=limit,
            ).points
        except AttributeError:
            # Fall back to older API
            results = client.search(
                collection_name=self._collection_name,
                query_vector=query_vector,
                query_filter=query_filter,
                limit=limit,
            )
        
        return [
            {
                "id": result.id,
                "score": result.score,
                "payload": result.payload,
            }
            for result in results
        ]

    def get_collection_info(self) -> Dict[str, Any]:
        """Get information about the collection.
        
        Returns:
            Collection information dictionary
        """
        client = self._get_client()
        info = client.get_collection(self._collection_name)
        return {
            "points_count": info.points_count,
            "vectors_count": info.vectors_count,
            "status": info.status,
        }

    def get_all_documents(self) -> List[Dict[str, Any]]:
        """Get all unique documents from the collection.
        
        Returns:
            List of unique documents with their metadata
        """
        client = self._get_client()
        
        # Scroll through all points
        offset = None
        all_points = []
        
        while True:
            try:
                result = client.scroll(
                    collection_name=self._collection_name,
                    limit=100,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                
                points, offset = result
                
                if not points:
                    break
                
                all_points.extend(points)
                
                if offset is None:
                    break
                    
            except Exception:
                break
        
        # Group by file_id and get unique documents
        documents_dict = {}
        for point in all_points:
            payload = point.payload
            metadata = payload.get("metadata", {})
            file_id = metadata.get("file_id")
            
            if file_id and file_id not in documents_dict:
                documents_dict[file_id] = {
                    "id": file_id,
                    "name": metadata.get("file_name", "Unknown"),
                    "indexed_at": payload.get("indexed_at", 0),
                }
        
        # Convert to list and sort by indexed_at
        documents = list(documents_dict.values())
        documents.sort(key=lambda x: x.get("indexed_at", 0), reverse=True)
        
        return documents


def create_vector_store(host: str, port: int, collection_name: str) -> VectorStore:
    """Factory function to create a vector store.
    
    Args:
        host: Qdrant server host
        port: Qdrant server port
        collection_name: Name of the collection
        
    Returns:
        Initialized VectorStore instance
    """
    return VectorStore(host, port, collection_name)