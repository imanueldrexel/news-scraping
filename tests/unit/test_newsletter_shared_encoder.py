"""DBT-02 (#21): a newsletter run embeds with the MiniLM the pipeline already holds, not with a second
SentenceTransformer of the same model. SYS-304: the one model is the reconciler's lazy embedder, shared with the
newsletter (the FAISS datasource that used to hold it is gone)."""
from unittest.mock import MagicMock, patch

import numpy as np

from newscrawler.core.newsletter_generator import NewsletterGenerator


def test_an_injected_embedder_is_used_and_no_model_is_loaded():
    embed = MagicMock(return_value=[[1.0, 0.0], [0.0, 1.0]])
    gen = NewsletterGenerator(MagicMock(), summarizer=None, embed_documents=embed)
    with patch("sentence_transformers.SentenceTransformer", side_effect=AssertionError("second model load")):
        vectors = gen._encode(["a", "b"])
    embed.assert_called_once_with(["a", "b"])
    assert isinstance(vectors, np.ndarray) and vectors.shape == (2, 2)


def test_the_pipeline_shares_one_lazy_embedder_between_the_reconciler_and_the_newsletter():
    from types import SimpleNamespace

    from newscrawler.infrastructure.repositories.dataflow import data_flow_repository_impl as impl
    from newscrawler.tools import index_reconciler
    seen = {}

    def build_reconciler(client, **kw):
        seen.update(kw)
        return SimpleNamespace(chunk_search=MagicMock(), embed_documents=kw["embed_documents"])

    with patch.object(index_reconciler, "build_reconciler", build_reconciler), \
         patch.object(impl, "NewsDataSource"), patch.object(impl, "SQLAlchemyChunkDataSource"), \
         patch.object(impl, "SQLAlchemyKnowledgeDataSource"), patch.object(impl, "KnowledgeExtractor"), \
         patch.object(impl, "SQLAlchemyNewsletterDataSource"), \
         patch("langchain_community.embeddings.HuggingFaceEmbeddings",
               side_effect=AssertionError("the model loads at the first embed, not at construction")):
        repo = impl.DataFlowRepositoryImpl(MagicMock())
    assert isinstance(seen["embed_documents"], index_reconciler._LazyEmbedder)
    assert repo.newsletter_generator._embed_documents is seen["embed_documents"]
