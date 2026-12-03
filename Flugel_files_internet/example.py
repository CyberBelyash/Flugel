import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from modules.file_crud.module import FileCRUD, SandboxConfig


def demonstrate_file_crud() -> None:
    with TemporaryDirectory() as temporary_directory:
        sandbox = Path(temporary_directory)
        files = FileCRUD(SandboxConfig(allowed_roots=[sandbox]))

        written = files.execute({
            "operation": "write",
            "path": "note.txt",
            "content": "Файл находится внутри sandbox.",
        })
        read = files.execute({"operation": "read", "path": "note.txt"})

        if not written.success or not read.success:
            raise RuntimeError(written.error or read.error)
        print(read.data["content"])


async def demonstrate_web_search(query: str) -> None:
    from modules.web.module import WebModule, WebModuleConfig

    web = WebModule(WebModuleConfig(search_provider="ddgs", max_results=3))
    results = await web.search(query)
    for result in results:
        print(f"{result.title}: {result.url}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Примеры FileCRUD и веб-поиска")
    parser.add_argument("--web", metavar="QUERY", help="выполнить поиск в интернете")
    args = parser.parse_args()

    demonstrate_file_crud()
    if args.web:
        asyncio.run(demonstrate_web_search(args.web))


if __name__ == "__main__":
    main()