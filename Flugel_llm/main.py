from llm_functions import llm_message
import time


if __name__ == "__main__":
    
    thems = [
        "Проблемы экологии в современном мире",
        "Влияние социальных сетей на психическое здоровье",
        "Будущее искусственного интеллекта и его влияние на общество",
        "Роль образования в формировании личности",
        "Эволюция технологий и их влияние на повседневную жизнь",
        "Проблемы урбанизации и их решение",
        "Влияние глобализации на культуру и традиции",
        "Этические аспекты использования биотехнологий",
        "Психологические аспекты лидерства и управления",]
    
    """example usage:"""
    
    t0 = time.time()
    
    tasks = [llm_message(
            system_prompt="Напиши текст длинной в 100 слов",
            user_prompt=f"Тема: {thems[i]}"
        ) for i in range(len(thems))]
    
    task_ids = [t[1] for t in tasks]
    
    while not DEFAULT_MANAGER.is_done(task_ids):
        print("Некоторые задачи еще выполняются...")
        time.sleep(0.5)
    
    for t in tasks:
        try:
            value = DEFAULT_MANAGER.get_result(task_id=t[1], timeout=70)
            print(f"[main] {t[1]} -> {value} ", flush=True)
        except Exception as e:
            print(f"[main] {t[1]} FAILED: {e}", flush=True)
    
    # print(DEFAULT_MANAGER.get_results(task_ids))
    
    print(DEFAULT_MANAGER.cleanup())

    total = time.time() - t0
    print(f"[main] all done in {total:.2f}s", flush=True)
    