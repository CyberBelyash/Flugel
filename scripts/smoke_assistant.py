import asyncio
from core.bootstrap import build_jarvis_core


async def main():
    registry = await build_jarvis_core()

    print("--- Тест 1: Поиск в интернете ---")
    # Имитируем ответ LLM: она решила вызвать web_search
    res = await registry.execute("web_search", {"query": "новости технологий"})
    print(f"Успех: {res.success}")
    if res.success:
        print(f"Найдено страниц: {len(res.data['fetched'])}")

    print("\n--- Тест 2: Работа с файлами ---")
    # Имитируем запись файла
    res = await registry.execute("file_crud", {
        "operation": "write",
        "path": "jarvis_test.txt",
        "content": "Hello from Jarvis"
    })
    print(f"Успех: {res.success}, Ошибка: {res.error}")


if __name__ == "__main__":
    asyncio.run(main())