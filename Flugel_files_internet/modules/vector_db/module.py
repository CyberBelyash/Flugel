import logging
import uuid
from typing import Dict, Any, List, Optional
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from pydantic import BaseModel
from core.schemas import OperationResult  # предполагаем, что общая схема уже вынесена

logger = logging.getLogger("VectorDB")


class VectorDBConfig(BaseModel):
    persist_directory: str = "./chroma_db"  # папка, где будут храниться векторы
    collection_name: str = "jarvis_memory"
    model_name: str = "all-MiniLM-L6-v2"


class VectorDB:
    def __init__(self, config: VectorDBConfig):
        self.config = config

        # 1. Инициализация клиента Chroma (сохраняет данные на диск)
        self.client = chromadb.PersistentClient(path=self.config.persist_directory)
        self.collection = self.client.get_or_create_collection(name=self.config.collection_name)

        # 2. Загрузка модели эмбеддингов (может занять пару секунд при первом запуске)
        logger.info(f"Loading embedding model: {self.config.model_name}")
        self.model = SentenceTransformer(self.config.model_name)

    def execute(self, params: Dict[str, Any]) -> OperationResult:
        op = params.get("operation")
        try:
            if op == "add":
                return self._op_add(params)
            elif op == "search":
                return self._op_search(params)
            elif op == "delete":
                return self._op_delete(params)
            else:
                return OperationResult(success=False, operation=str(op), error=f"Неизвестная операция: {op}")
        except Exception as e:
            logger.exception("Unexpected error in VectorDB")
            return OperationResult(success=False, operation=str(op), error=str(e))

    def _op_add(self, params: Dict[str, Any]) -> OperationResult:
        text = params.get("text")
        metadata = params.get("metadata", {})
        doc_id = params.get("id", str(uuid.uuid4()))

        if not text:
            return OperationResult(success=False, operation="add", error="Текст не может быть пустым")

        # Создаем эмбеддинг для текста
        embedding = self.model.encode(text).tolist()

        # Сохраняем в Chroma
        self.collection.add(
            embeddings=[embedding],
            documents=[text],
            metadatas=[metadata],
            ids=[doc_id]
        )
        logger.info(f"Added document {doc_id} to vector DB")
        return OperationResult(success=True, operation="add", data={"id": doc_id})

    def _op_search(self, params: Dict[str, Any]) -> OperationResult:
        query = params.get("query")
        k = params.get("k", 3)  # сколько результатов вернуть

        if not query:
            return OperationResult(success=False, operation="search", error="Запрос не может быть пустым")

        # Создаем эмбеддинг для поискового запроса
        query_embedding = self.model.encode(query).tolist()

        # Ищем в Chroma
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=k
        )

        # Форматируем ответ для LLM
        formatted_results = []
        if results["documents"] and results["documents"][0]:
            for i in range(len(results["documents"][0])):
                formatted_results.append({
                    "id": results["ids"][0][i],
                    "text": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                    "distance": results["distances"][0][i] if results["distances"] else None
                })

        return OperationResult(
            success=True,
            operation="search",
            data={"query": query, "results": formatted_results}
        )

    def _op_delete(self, params: Dict[str, Any]) -> OperationResult:
        doc_id = params.get("id")
        if not doc_id:
            return OperationResult(success=False, operation="delete", error="Не указан id")

        self.collection.delete(ids=[doc_id])
        return OperationResult(success=True, operation="delete", data={"id": doc_id})