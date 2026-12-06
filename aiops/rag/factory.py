from aiops.config import AIOpsSettings
from aiops.rag.embeddings import get_embedder
from aiops.rag.pinecone_store import PineconeHybridKnowledgeStore
from aiops.rag.store import BaseKnowledgeStore, HybridKnowledgeStore


def get_knowledge_store(settings: AIOpsSettings) -> BaseKnowledgeStore:
    """Instantiate the configured Hybrid RAG backend ('postgres' or 'pinecone')."""
    embedder = get_embedder(
        backend=settings.embedding_backend,
        model_name=settings.embedding_model,
    )
    backend = settings.rag_backend.strip().lower()

    if backend == "postgres":
        return HybridKnowledgeStore(embedder=embedder)

    if backend == "pinecone":
        if not settings.pinecone_api_key:
            raise ValueError(
                "PINECONE_API_KEY must be configured in .env or environment when "
                "RAG_BACKEND='pinecone'."
            )
        return PineconeHybridKnowledgeStore(
            embedder=embedder,
            api_key=settings.pinecone_api_key,
            index_name=settings.pinecone_index_name,
            namespace=settings.pinecone_namespace,
            cloud=settings.pinecone_cloud,
            region=settings.pinecone_region,
            dimension=settings.pinecone_dimension,
        )

    raise ValueError(
        f"Unsupported RAG_BACKEND '{settings.rag_backend}'. Expected 'postgres' or 'pinecone'."
    )
