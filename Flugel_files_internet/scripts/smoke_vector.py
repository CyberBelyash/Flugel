from modules.vector_db.module import VectorDB, VectorDBConfig

db = VectorDB(VectorDBConfig(persist_directory="./test_chroma"))

# 1. Добавляем знания
db.execute({
    "operation": "add",
    "text": "Джарвис — это голосовой помощник для ПК.",
    "metadata": {"source": "docs"}
})
db.execute({
    "operation": "add",
    "text": "Кот Барсик любит есть рыбу.",
    "metadata": {"source": "notes"}
})

# 2. Ищем
res = db.execute({
    "operation": "search",
    "query": "Какая еда нравится коту?",
    "k": 1
})

print(res.model_dump_json(indent=2))