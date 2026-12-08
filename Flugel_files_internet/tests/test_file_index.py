from pathlib import Path

from modules.file_crud.index import WorkspaceFileIndex


class FakeEmbedding:
    def tolist(self):
        return [0.1, 0.2, 0.3]


class FakeModel:
    def encode(self, text):
        return FakeEmbedding()


class FakeCollection:
    def __init__(self):
        self.records = {}

    def get(self, where, include):
        selected = {
            document_id: record
            for document_id, record in self.records.items()
            if record["metadatas"]["kind"] == where["kind"]
        }
        return {
            "ids": list(selected),
            "metadatas": [record["metadatas"] for record in selected.values()],
            "documents": [record["documents"] for record in selected.values()],
            "embeddings": [record["embeddings"] for record in selected.values()],
        }

    def upsert(self, ids, documents, embeddings, metadatas):
        self.records[ids[0]] = {
            "documents": documents[0],
            "embeddings": embeddings[0],
            "metadatas": metadatas[0],
        }

    def delete(self, ids):
        for document_id in ids:
            self.records.pop(document_id, None)

    def count(self, where):
        return sum(
            record["metadatas"]["kind"] == where["kind"]
            for record in self.records.values()
        )

    def query(self, query_embeddings, n_results, where, include):
        selected = [
            record for record in self.records.values()
            if record["metadatas"]["kind"] == where["kind"]
        ][:n_results]
        return {
            "documents": [[record["documents"] for record in selected]],
            "metadatas": [[record["metadatas"] for record in selected]],
            "distances": [[0.1 for _ in selected]],
        }


class FakeVectorDB:
    def __init__(self):
        self.collection = FakeCollection()
        self.client = self
        self.model = FakeModel()

    def get_or_create_collection(self, name):
        assert name == WorkspaceFileIndex.COLLECTION_NAME
        return self.collection


def test_rebuild_indexes_text_file_and_returns_content_and_path(tmp_path):
    source = tmp_path / "notes" / "plan.md"
    source.parent.mkdir()
    source.write_text("Important project plan", encoding="utf-8")
    secret = tmp_path / ".env"
    secret.write_text("SECRET=value", encoding="utf-8")
    vector_db = FakeVectorDB()
    index = WorkspaceFileIndex(tmp_path, vector_db)

    assert index.rebuild() == 1
    result = index.search("project plan")

    assert result.success
    match = result.data["results"][0]
    assert match["path"] == str(source.resolve())
    assert match["relative_path"] == "notes/plan.md"
    assert match["content"] == "Important project plan"
    assert vector_db.collection.count(where={"kind": "workspace_file"}) == 1


def test_sync_file_updates_and_removes_index_entry(tmp_path):
    source = tmp_path / "note.txt"
    source.write_text("old content", encoding="utf-8")
    vector_db = FakeVectorDB()
    index = WorkspaceFileIndex(tmp_path, vector_db)
    index.rebuild()

    source.write_text("updated content", encoding="utf-8")
    assert index.sync_file(source)
    assert index.search("updated").data["results"][0]["content"] == "updated content"

    source.unlink()
    index.remove_file(source)
    assert index.search("updated").data["results"] == []


def test_visualization_returns_metadata_and_last_used_state(tmp_path):
    source = tmp_path / "notes.md"
    source.write_text("A searchable project note", encoding="utf-8")
    vector_db = FakeVectorDB()
    index = WorkspaceFileIndex(tmp_path, vector_db)
    index.rebuild()
    index.mark_last_used_paths([str(source)])

    result = index.visualization()

    assert result["total"] == 1
    assert result["used_count"] == 1
    point = result["points"][0]
    assert point["used"] is True
    assert point["metadata"]["relative_path"] == "notes.md"
    assert point["preview"] == "A searchable project note"
    assert 0 <= point["x"] <= 1
    assert 0 <= point["y"] <= 1