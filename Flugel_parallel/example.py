from process_runner import isolated_process


@isolated_process
def add_numbers(left: int, right: int) -> int:
    return left + right


def main() -> None:
    manager, task_id = add_numbers(20, 22)
    try:
        print("Результат:", manager.get_result(task_id, timeout=10))
    finally:
        manager.cleanup()


if __name__ == "__main__":
    main()