from app.rag import split_into_chunks, cosine_similarity


def test_split_into_chunks_returns_content():
    text = "This is a sample sentence. " * 150
    chunks = split_into_chunks(text, chunk_size=300, overlap=40)
    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)
    assert "sample sentence" in " ".join(chunks)


def test_cosine_similarity_identical_vectors():
    assert abs(cosine_similarity([1.0, 0.0], [1.0, 0.0]) - 1.0) < 1e-9


def test_cosine_similarity_orthogonal_vectors():
    assert abs(cosine_similarity([1.0, 0.0], [0.0, 1.0])) < 1e-9


def test_cosine_similarity_zero_vector():
    assert cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
