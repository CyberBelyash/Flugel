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
    
    thems_handle = [llm_message(
            system_prompt="Напиши текст длинной в 100 слов",
            user_prompt=f"Тема: {thems[i]}"
        ) for i in range(len(thems))]
    
    for h in thems_handle:
        try:
            value = h.result(timeout=50)
            print(f"[main] {h.task_id} -> {value[0]} "
                  f"(took {h.duration:.2f}s)", flush=True)
        except Exception as e:
            print(f"[main] {h.task_id} FAILED: {e}", flush=True)

    total = time.time() - t0
    print(f"[main] all done in {total:.2f}s", flush=True)
    