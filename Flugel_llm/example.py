import os

from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    if not os.getenv("OPENROUTER_API_KEY"):
        raise SystemExit(
            "Задайте OPENROUTER_API_KEY в окружении или в файле .env и запустите пример снова."
        )

    from llm_functions import llm_message

    manager, task_id = llm_message(
        system_prompt="Ответь кратко, одним предложением.",
        user_prompt="Что такое параллельное программирование?",
    )
    try:
        answer = manager.get_result(task_id, timeout=120)
        print(answer[0])
    finally:
        manager.cleanup()


if __name__ == "__main__":
    main()