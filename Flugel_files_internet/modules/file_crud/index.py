import hashlib
import os
from pathlib import Path
from typing import Any

import numpy as np
from core.schemas import OperationResult
from modules.vector_db.module import VectorDB


class WorkspaceFileIndex:
    COLLECTION_NAME = "flugel_workspace_files"
    MAX_FILE_BYTES = 256_000
    MAX_INDEXED_FILES = 10_000
    RESULT_TEXT_CHARS = 4_000
    INDEXABLE_SUFFIXES = {
        ".bat", ".cfg", ".css", ".csv", ".html", ".ini", ".js", ".json",
        ".log", ".md", ".ps1", ".py", ".rst", ".sh", ".sql", ".toml",
        ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml",
    }
    EXCLUDED_DIRECTORIES = {
        ".git", ".pytest_cache", ".venv", "env", "node_modules", "venv",
        "__pycache__", "chroma_db",
    }
    EXCLUDED_NAMES = {"id_rsa", "id_ed25519"}
    EXCLUDED_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}

    def __init__(self, workspace_root: Path, vector_db: VectorDB):
        self.workspace_root = workspace_root.resolve()
        self._last_used_ids: set[str] = set()
        self._last_action_by_id: dict[str, str] = {}
        self.collection = vector_db.client.get_or_create_collection(
            name=self.COLLECTION_NAME,
        )
        self.model = vector_db.model

    def rebuild(self) -> int:
        existing = self.collection.get(
            where={"kind": "workspace_file"},
            include=["metadatas"],
        )
        existing_ids = set(existing.get("ids", []))
        existing_metadata = dict(zip(
            existing.get("ids", []),
            existing.get("metadatas", []),
        ))
        discovered_ids: set[str] = set()
        pending: list[tuple[str, Path, os.stat_result]] = []

        for path in self._walk_files():
            stat = path.stat()
            document_id = self._document_id(path)
            discovered_ids.add(document_id)
            previous = existing_metadata.get(document_id) or {}
            if (
                previous.get("mtime_ns") == stat.st_mtime_ns
                and previous.get("size") == stat.st_size
            ):
                continue
            pending.append((document_id, path, stat))
            if len(discovered_ids) >= self.MAX_INDEXED_FILES:
                break

        indexed_count = self._upsert_files(pending)
        stale_ids = existing_ids - discovered_ids
        if stale_ids:
            self.collection.delete(ids=list(stale_ids))
        return indexed_count

    def sync_file(self, raw_path: str | Path) -> bool:
        path = self._resolve_path(raw_path)
        if path is None or not self._is_indexable(path):
            self.remove_file(raw_path)
            return False

        try:
            stat = path.stat()
            content = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            self.remove_file(path)
            return False

        if "\x00" in content:
            self.remove_file(path)
            return False

        self._upsert_files([(self._document_id(path), path, stat, content)])
        return True

    def remove_file(self, raw_path: str | Path) -> None:
        path = self._resolve_path(raw_path)
        if path is not None:
            self.collection.delete(ids=[self._document_id(path)])

    def search(self, query: str, k: int = 5) -> OperationResult:
        query = query.strip() if isinstance(query, str) else ""
        if not query:
            return OperationResult(
                success=False,
                operation="file_search",
                error="Поисковый запрос не может быть пустым",
            )

        count = self.collection.count(where={"kind": "workspace_file"})
        if not count:
            return OperationResult(
                success=True,
                operation="file_search",
                data={"query": query, "results": []},
            )

        embedding = self.model.encode(query).tolist()
        matches = self.collection.query(
            query_embeddings=[embedding],
            n_results=min(max(int(k), 1), 10, count),
            where={"kind": "workspace_file"},
            include=["documents", "metadatas", "distances"],
        )

        results: list[dict[str, Any]] = []
        documents = matches.get("documents", [[]])[0]
        metadatas = matches.get("metadatas", [[]])[0]
        distances = matches.get("distances", [[]])[0]
        for document, metadata, distance in zip(documents, metadatas, distances):
            if not isinstance(metadata, dict) or not isinstance(document, str):
                continue
            results.append({
                "path": metadata.get("path"),
                "relative_path": metadata.get("relative_path"),
                "content": document[:self.RESULT_TEXT_CHARS],
                "truncated": len(document) > self.RESULT_TEXT_CHARS,
                "size": metadata.get("size"),
                "distance": distance,
            })

        return OperationResult(
            success=True,
            operation="file_search",
            data={"query": query, "results": results},
        )

    def mark_last_used_paths(
        self,
        paths: list[str],
        operations: dict[str, str] | None = None,
    ) -> int:
        used_ids = set()
        actions_by_path = {
            str(resolved).casefold(): action
            for raw_path, action in (operations or {}).items()
            if action in {"nothing", "read", "create", "update", "delete"}
            and (resolved := self._resolve_path(raw_path)) is not None
        }
        last_actions = {}
        for raw_path in paths:
            path = self._resolve_path(raw_path)
            if path is not None and self._is_indexable(path):
                document_id = self._document_id(path)
                used_ids.add(document_id)
                last_actions[document_id] = actions_by_path.get(
                    str(path).casefold(),
                    "read",
                )
        self._last_used_ids = used_ids
        self._last_action_by_id = last_actions
        return len(used_ids)

    def visualization(self) -> dict[str, Any]:
        records = self.collection.get(
            where={"kind": "workspace_file"},
            include=["documents", "metadatas", "embeddings"],
        )
        document_ids = records.get("ids", [])
        metadatas = records.get("metadatas", []) or []
        documents = records.get("documents", []) or []
        embeddings = records.get("embeddings")
        indexed_paths = {
            str(metadata.get("relative_path", "")).casefold(): metadata
            for metadata in metadatas
            if isinstance(metadata, dict)
        }
        if not document_ids:
            return {
                "workspace": str(self.workspace_root),
                "total": 0,
                "used_count": 0,
                "points": [],
                "files": self._workspace_entries(indexed_paths),
            }

        vectors = np.asarray(embeddings, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(document_ids):
            raise ValueError("Chroma returned an invalid embedding matrix")

        projection = np.random.default_rng(42).normal(
            size=(vectors.shape[1], 2),
        ).astype(np.float32)
        projected = vectors @ projection
        minimum = projected.min(axis=0)
        span = projected.max(axis=0) - minimum
        span[span == 0] = 1
        normalized = (projected - minimum) / span

        points = []
        for index, document_id in enumerate(document_ids):
            metadata = metadatas[index] if index < len(metadatas) else {}
            document = documents[index] if index < len(documents) else ""
            used = document_id in self._last_used_ids
            action = self._last_action_by_id.get(document_id, "nothing")
            points.append({
                "id": document_id,
                "x": float(normalized[index, 0]),
                "y": float(normalized[index, 1]),
                "used": used,
                "action": action,
                "metadata": metadata,
                "preview": document[:240] if isinstance(document, str) else "",
            })

        points.sort(key=lambda point: point["metadata"].get("relative_path", ""))
        return {
            "workspace": str(self.workspace_root),
            "total": len(points),
            "used_count": sum(point["used"] for point in points),
            "points": points,
            "files": self._workspace_entries(indexed_paths),
        }

    def _workspace_entries(
        self,
        indexed_paths: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        entries = []
        for current_root, directories, filenames in os.walk(self.workspace_root):
            directories[:] = sorted(
                name
                for name in directories
                if name.casefold() not in self.EXCLUDED_DIRECTORIES
                and not (Path(current_root) / name).is_symlink()
            )
            current_path = Path(current_root)
            for name in directories:
                path = current_path / name
                relative_path = path.relative_to(self.workspace_root).as_posix()
                entries.append({
                    "name": name,
                    "relative_path": relative_path,
                    "depth": len(Path(relative_path).parts) - 1,
                    "is_directory": True,
                    "action": "nothing",
                    "indexed": False,
                })

            for name in sorted(filenames, key=str.casefold):
                path = current_path / name
                if (
                    path.is_symlink()
                    or name.casefold() in self.EXCLUDED_NAMES
                    or name.casefold() == ".env"
                    or name.casefold().startswith(".env.")
                    or path.suffix.casefold() in self.EXCLUDED_SUFFIXES
                ):
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                relative_path = path.relative_to(self.workspace_root).as_posix()
                indexed = indexed_paths.get(relative_path.casefold())
                document_id = self._document_id(path)
                entries.append({
                    "name": name,
                    "relative_path": relative_path,
                    "depth": len(Path(relative_path).parts) - 1,
                    "is_directory": False,
                    "size": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                    "action": (
                        self._last_action_by_id.get(document_id, "nothing")
                        if indexed is not None
                        else "nothing"
                    ),
                    "indexed": indexed is not None,
                })
        return entries

    def _walk_files(self):
        indexed = 0
        for current_root, directories, filenames in os.walk(self.workspace_root):
            directories[:] = [
                name for name in directories
                if name.casefold() not in self.EXCLUDED_DIRECTORIES
            ]
            for filename in filenames:
                path = Path(current_root) / filename
                if not self._is_indexable(path):
                    continue
                resolved_path = self._resolve_path(path)
                if resolved_path is None:
                    continue
                try:
                    if resolved_path.stat().st_size > self.MAX_FILE_BYTES:
                        continue
                except OSError:
                    continue
                yield resolved_path
                indexed += 1
                if indexed >= self.MAX_INDEXED_FILES:
                    return

    def _upsert_files(self, files: list[tuple]) -> int:
        indexed_count = 0
        for document_id, path, stat, *provided_content in files:
            try:
                content = (
                    provided_content[0]
                    if provided_content
                    else path.read_text(encoding="utf-8-sig")
                )
            except (OSError, UnicodeError):
                self.collection.delete(ids=[document_id])
                continue

            if "\x00" in content or len(content.encode("utf-8")) > self.MAX_FILE_BYTES:
                self.collection.delete(ids=[document_id])
                continue

            relative_path = path.relative_to(self.workspace_root).as_posix()
            metadata = {
                "kind": "workspace_file",
                "path": str(path),
                "relative_path": relative_path,
                "name": path.name,
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            }
            self.collection.upsert(
                ids=[document_id],
                documents=[content],
                embeddings=[self.model.encode(content).tolist()],
                metadatas=[metadata],
            )
            indexed_count += 1
        return indexed_count

    def _is_indexable(self, path: Path) -> bool:
        if any(part.casefold() in self.EXCLUDED_DIRECTORIES for part in path.parts):
            return False
        if path.name.casefold() in self.EXCLUDED_NAMES:
            return False
        if path.suffix.casefold() in self.EXCLUDED_SUFFIXES:
            return False
        if path.name.casefold() == ".env" or path.name.casefold().startswith(".env."):
            return False
        return path.suffix.casefold() in self.INDEXABLE_SUFFIXES

    def _resolve_path(self, raw_path: str | Path) -> Path | None:
        try:
            path = Path(raw_path).expanduser()
            if not path.is_absolute():
                path = self.workspace_root / path
            path = path.resolve()
            path.relative_to(self.workspace_root)
            return path
        except (OSError, RuntimeError, TypeError, ValueError):
            return None

    def _document_id(self, path: Path) -> str:
        relative_path = path.relative_to(self.workspace_root).as_posix().casefold()
        return hashlib.sha256(relative_path.encode("utf-8")).hexdigest()