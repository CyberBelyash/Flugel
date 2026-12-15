# generate_math_report.py
import math
import os
import random
import tempfile
import time
import re
import io
from dataclasses import dataclass
from typing import List, Sequence, Callable, Tuple, Optional, Dict, Any

import numpy as np

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    plt = None  # Расчёты и Markdown доступны без библиотеки для графиков


import shutil
import subprocess



# ===========================================================================
# КОНСТАНТЫ ОТСТУПОВ (применяются к PDF через pandoc + xelatex geometry)
# ===========================================================================
PAGE_LEFT_MARGIN_MM   = 30.0    # левое поле PDF
PAGE_RIGHT_MARGIN_MM  = 15.0    # правое поле PDF
PAGE_TOP_MARGIN_MM    = 16.0   # верхнее поле PDF
PAGE_BOTTOM_MARGIN_MM = 16.0   # нижнее поле PDF



# ===========================================================================
# 0. Структуры данных
# ===========================================================================

class Schedule:
    def __init__(self, processors: List[List[int]]):
        self.processors = processors

    @property
    def loads(self) -> List[int]:
        return [sum(tasks) for tasks in self.processors]

    @property
    def makespan(self) -> int:
        return max(self.loads) if self.loads else 0


@dataclass
class Problem:
    weights: np.ndarray
    n_processors: int
    x_init: Optional[np.ndarray] = None

    def __post_init__(self):
        self.weights = np.asarray(self.weights, dtype=float)
        if self.x_init is not None:
            self.x_init = np.asarray(self.x_init, dtype=float)
            assert self.x_init.shape == (len(self.weights), self.n_processors), (
                f"x_init.shape={self.x_init.shape}, ожидалось "
                f"({len(self.weights)}, {self.n_processors})"
            )


def fmt_vec(v, prec=6):
    return "(" + ", ".join(f"{x:.{prec}f}" for x in v) + ")"


def fmt_mat(rows, prec=6):
    lines = []
    for i, r in enumerate(rows):
        lines.append(f"| {i+1} | " + " | ".join(f"{x:.{prec}f}" for x in r) + " |")
    return "\n".join(lines)


# ===========================================================================
# 0.5. Проекция строки на вероятностный симплекс
# ===========================================================================

def project_row_to_simplex(r: np.ndarray) -> np.ndarray:
    n = len(r)
    if n == 0:
        return r.copy()
    u = np.sort(r)[::-1]
    css = np.cumsum(u)
    cond = u * np.arange(1, n + 1) > (css - 1.0)
    rho = int(np.nonzero(cond)[0][-1])
    theta = (css[rho] - 1.0) / (rho + 1.0)
    return np.maximum(r - theta, 0.0)


def project_to_simplex(X: np.ndarray) -> np.ndarray:
    return np.stack([project_row_to_simplex(row) for row in X])


# ===========================================================================
# 1. CPM (LPT)
# ===========================================================================

def cpm(tasks: Sequence[int], n_processors: int) -> Schedule:
    sorted_tasks = sorted(tasks, reverse=True)
    processors: List[List[int]] = [[] for _ in range(n_processors)]
    loads: List[int] = [0] * n_processors

    for t in sorted_tasks:
        idx = min(range(n_processors), key=lambda i: loads[i])
        processors[idx].append(t)
        loads[idx] += t

    return Schedule(processors=processors)


# ===========================================================================
# 1.5. Генетический алгоритм (GA)
# ===========================================================================

def genetic_schedule(
    tasks: Sequence[int],
    n_processors: int,
    population_size: int = 80,
    generations: int = 200,
    crossover_rate: float = 0.9,
    mutation_rate: float = 0.15,
    tournament_size: int = 3,
    elitism: int = 2,
    seed: int = 42,
) -> Tuple[Schedule, np.ndarray]:
    rng = np.random.default_rng(seed)
    m = len(tasks)
    n = n_processors
    if m == 0 or n == 0:
        return Schedule(processors=[[] for _ in range(n)]), np.zeros(generations)

    w = np.asarray(tasks, dtype=int)

    def makespan_of(assign: np.ndarray) -> int:
        loads = np.bincount(assign, weights=w, minlength=n).astype(int)
        return int(loads.max())

    def population_init() -> np.ndarray:
        pop = np.empty((population_size, m), dtype=int)
        for k in range(population_size // 2):
            pop[k] = rng.integers(0, n, size=m)

        order = np.argsort(-w)
        for k in range(population_size // 2, population_size):
            loads = np.zeros(n, dtype=int)
            assign = np.empty(m, dtype=int)
            noise = rng.uniform(-1e-3, 1e-3, size=n)
            for i in order:
                j = int(np.argmin(loads + noise))
                assign[i] = j
                loads[j] += w[i]
            pop[k] = assign
        return pop

    def tournament(pop: np.ndarray, fitness: np.ndarray) -> int:
        idx = rng.integers(0, population_size, size=tournament_size)
        best = idx[np.argmax(fitness[idx])]
        return int(best)

    def uniform_crossover(p1: np.ndarray, p2: np.ndarray) -> np.ndarray:
        mask = rng.random(m) < 0.5
        return np.where(mask, p1, p2)

    def mutate(assign: np.ndarray) -> np.ndarray:
        mask = rng.random(m) < mutation_rate
        if mask.any():
            assign = assign.copy()
            assign[mask] = rng.integers(0, n, size=int(mask.sum()))
        return assign

    pop = population_init()
    fitness = -np.array([makespan_of(ind) for ind in pop])

    history = np.zeros(generations)

    for gen in range(generations):
        elite_idx = np.argsort(-fitness)[:elitism]
        new_pop = [pop[i].copy() for i in elite_idx]

        while len(new_pop) < population_size:
            i1 = tournament(pop, fitness)
            i2 = tournament(pop, fitness)
            p1, p2 = pop[i1], pop[i2]
            if rng.random() < crossover_rate:
                child = uniform_crossover(p1, p2)
            else:
                child = p1.copy()
            child = mutate(child)
            new_pop.append(child)

        pop = np.stack(new_pop)
        fitness = -np.array([makespan_of(ind) for ind in pop])
        history[gen] = -fitness.max()

    best_idx = int(np.argmax(fitness))
    best_assign = pop[best_idx]

    processors: List[List[int]] = [[] for _ in range(n)]
    for i, j in enumerate(best_assign):
        processors[int(j)].append(int(tasks[i]))

    return Schedule(processors=processors), history


# ===========================================================================
# 2. Суррогатные функции ошибки
# ===========================================================================

def make_softmax_max_error(epsilon: float = 12.0, W: float = 1.0, n: int = 1):
    tau = epsilon * (W / n)

    def error_fn(x: np.ndarray, w: np.ndarray) -> np.ndarray:
        loads = x.T @ w
        m_l = loads.max()
        e = np.exp((loads - m_l) / tau)
        return e / e.sum()

    return error_fn


def make_softmax_squared_error(epsilon: float = 12.0, W: float = 1.0, n: int = 1):
    tau = epsilon * (W / n)

    def error_fn(x: np.ndarray, w: np.ndarray) -> np.ndarray:
        loads = x.T @ w
        q = loads * loads
        m_q = q.max()
        e = np.exp((q - m_q) / tau)
        return e / e.sum()

    return error_fn


# ===========================================================================
# 3. Универсальный решатель
# ===========================================================================

def _init_x(problem: Problem, seed: int) -> np.ndarray:
    m = len(problem.weights)
    n = problem.n_processors
    if problem.x_init is not None:
        return problem.x_init.copy()
    rng = np.random.default_rng(seed)
    x = 1.0 + rng.uniform(-0.05, 0.05, size=(m, n))
    x /= x.sum(axis=1, keepdims=True)
    return x


def _gradient_step(x, w, p, lr, W):
    grad = np.outer(w, p) / W
    x_new = x - lr * grad
    return project_to_simplex(x_new)


def solve(
    problem: Problem,
    error_fn: Callable[[np.ndarray, np.ndarray], np.ndarray],
    lr: float = 0.05,
    iterations: int = 400,
    seed: int = 42,
) -> Tuple[np.ndarray, np.ndarray]:
    w = problem.weights
    m = len(w)
    W = w.max() if m > 0 else 1.0

    x = _init_x(problem, seed)
    history = np.zeros(iterations)

    for it in range(iterations):
        p = error_fn(x, w)
        x = _gradient_step(x, w, p, lr, W)
        history[it] = (x.T @ w).max()

    return x, history


def solve_logged(
    problem: Problem,
    error_fn: Callable[[np.ndarray, np.ndarray], np.ndarray],
    lr: float = 0.05,
    iterations: int = 400,
    seed: int = 42,
    max_logged_iters: int = 6,
    on_step: Optional[Callable[[int, np.ndarray, np.ndarray, np.ndarray], None]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    w = problem.weights
    m = len(w)
    W = w.max() if m > 0 else 1.0

    x = _init_x(problem, seed)
    history = np.zeros(iterations)

    for it in range(iterations):
        p = error_fn(x, w)
        x = _gradient_step(x, w, p, lr, W)
        loads = x.T @ w
        history[it] = loads.max()

        if on_step is not None and ((it < max_logged_iters) or (it == iterations - 1)):
            on_step(it, x.copy(), p.copy(), loads.copy())

    return x, history


def compute(
    tasks: Sequence[int],
    n_processors: int,
    error_fn: Callable[[np.ndarray, np.ndarray], np.ndarray],
    lr: float = 0.05,
    iterations: int = 400,
    seed: int = 42,
    x_init: np.ndarray = None,
) -> Tuple[np.ndarray, np.ndarray]:
    problem = Problem(
        weights=np.asarray(tasks, dtype=float),
        n_processors=n_processors,
        x_init=x_init,
    )
    return solve(problem, error_fn, lr=lr, iterations=iterations, seed=seed)


# ===========================================================================
# 4. Дискретизация
# ===========================================================================

def discretize(x: np.ndarray, tasks: Sequence[int], n_processors: int) -> Schedule:
    w = np.asarray(tasks, dtype=float)
    m = len(w)
    u = x.max(axis=1)
    order = np.argsort(-u)

    processors: List[List[int]] = [[] for _ in range(n_processors)]
    real_loads = [0.0] * n_processors

    for i in order:
        scores = [real_loads[j] + w[i] * (1.0 - x[i, j]) for j in range(n_processors)]
        best = int(np.argmin(scores))
        processors[best].append(int(tasks[i]))
        real_loads[best] += tasks[i]

    return Schedule(processors=processors)


# ===========================================================================
# 5. Обёртка: суррогатный планировщик
# ===========================================================================

def surrogate_minimax_schedule(
    tasks: Sequence[int],
    n_processors: int,
    epsilon: float = 12.0,
    lr: float = 0.05,
    iterations: int = 400,
    seed: int = 42,
) -> Schedule:
    W = max(tasks) if tasks else 1.0
    err = make_softmax_max_error(epsilon=epsilon, W=W, n=n_processors)
    problem = Problem(weights=np.asarray(tasks, dtype=float), n_processors=n_processors)
    x, _ = solve(problem, err, lr=lr, iterations=iterations, seed=seed)
    return discretize(x, tasks, n_processors)


# ===========================================================================
# 6. Генератор Markdown-отчёта
# ===========================================================================

def _build_title_page_md(author: Optional[str] = "Dyadchenko Semyon") -> List[str]:
    """Генерирует заголовок отчёта в переносимом Markdown."""
    return [
        "# Применение суррогатных градиентов в задаче с недифференцируемой целевой функцией",
        "",
        "## Сравнение трёх алгоритмов для распределения задач на процессоры",
        "",
        *([f"Автор: {author}"] if author else []),
        "",
        "---",
        "",
    ]

def report_markdown(
    tasks: Sequence[int],
    n_processors: int,
    epsilon: float = 12.0,
    lr: float = 0.05,
    iterations: int = 400,
    max_logged_iters: int = 6,
    seed: int = 42,
    ga_population: int = 80,
    ga_generations: int = 200,
    ga_crossover: float = 0.9,
    ga_mutation: float = 0.15,
    ga_tournament: int = 3,
    ga_elitism: int = 2,
    author: Optional[str] = "Dyadchenko Semyon",
) -> Tuple[str, Dict[str, Any]]:
    md: List[str] = []
    times: Dict[str, float] = {}

    # ------------------------------------------------------------------
    # Титульная страница
    # ------------------------------------------------------------------
    md.extend(_build_title_page_md(author))

    m = len(tasks)
    W = max(tasks) if tasks else 1.0
    S = sum(tasks)
    LB = max(W, math.ceil(S / n_processors))
    tau = epsilon * (W / n_processors)

    # ------------------------------------------------------------------
    # 0. Постановка
    # ------------------------------------------------------------------
    md.append("# Пошаговое математическое решение задачи балансировки\n")
    md.append("## 0. Постановка\n")
    md.append(f"- Число задач: m = {m}")
    md.append(f"- Число ядер: n = {n_processors}")
    md.append(f"- Веса задач: w = ({', '.join(map(str, tasks))})")
    md.append(f"- Сумма: S = {S}")
    md.append(f"- Максимальный вес: W = {W}")
    md.append(f"- Нижняя граница: LB = max(W, ceil(S/n)) = {LB}")
    md.append(f"- Параметры: epsilon = {epsilon}, lr = {lr}, tau = {tau:.4f}")
    md.append(f"- Итераций (surrogate): {iterations}")
    md.append(f"- GA: population = {ga_population}, generations = {ga_generations}\n")

    # ------------------------------------------------------------------
    # 1. CPM (LPT)
    # ------------------------------------------------------------------
    md.append("## 1. CPM (LPT)\n")
    t0 = time.perf_counter()
    sched_cpm = cpm(tasks, n_processors)
    times["cpm"] = time.perf_counter() - t0

    md.append("Алгоритм: сортировка по убыванию, каждая задача — на самое свободное ядро.\n")
    md.append("| Ядро | Задачи | Нагрузка |")
    md.append("|---|---|---|")
    for j in range(n_processors):
        md.append(f"| {j+1} | {sched_cpm.processors[j]} | {sched_cpm.loads[j]} |")
    md.append("")
    md.append(f"- CPM makespan: {sched_cpm.makespan}")
    md.append(f"- Отношение к LB: {sched_cpm.makespan / LB:.4f}")
    md.append(f"- Время расчёта: {times['cpm'] * 1000:.4f} мс\n")

    # ------------------------------------------------------------------
    # 2. Генетический алгоритм
    # ------------------------------------------------------------------
    md.append("## 2. Генетический алгоритм (GA)\n")
    md.append("Хромосома — вектор назначений a_i из {0,...,n-1}: "
              "a_i — номер ядра для задачи i.\n")
    md.append(f"- Размер популяции: {ga_population}")
    md.append(f"- Поколений: {ga_generations}")
    md.append(f"- Вероятность кроссовера: {ga_crossover}")
    md.append(f"- Вероятность мутации: {ga_mutation}")
    md.append(f"- Турнирная селекция: k = {ga_tournament}")
    md.append(f"- Элитизм: {ga_elitism}\n")
    md.append("Фитнес: -makespan(a) = -max_j L_j(a).\n")
    md.append("Операторы:\n")
    md.append("- Турнирная селекция (k случайных, побеждает лучший по фитнесу).")
    md.append("- Однородный кроссовер: каждый ген независимо берётся у одного из родителей.")
    md.append("- Мутация: каждый ген с вероятностью p_mut заменяется на случайное ядро.")
    md.append(f"- Элитизм: {ga_elitism} лучших индивида переходят в следующее поколение.\n")

    t0 = time.perf_counter()
    sched_ga, history_ga = genetic_schedule(
        tasks=tasks,
        n_processors=n_processors,
        population_size=ga_population,
        generations=ga_generations,
        crossover_rate=ga_crossover,
        mutation_rate=ga_mutation,
        tournament_size=ga_tournament,
        elitism=ga_elitism,
        seed=seed,
    )
    times["ga"] = time.perf_counter() - t0

    md.append("| Ядро | Задачи | Нагрузка |")
    md.append("|---|---|---|")
    for j in range(n_processors):
        md.append(f"| {j+1} | {sched_ga.processors[j]} | {sched_ga.loads[j]} |")
    md.append("")
    md.append(f"- GA makespan: {sched_ga.makespan}")
    md.append(f"- Отношение к LB: {sched_ga.makespan / LB:.4f}")
    md.append(f"- Финальный best makespan по поколениям: "
              f"начальный = {int(history_ga[0])}, "
              f"финальный = {int(history_ga[-1])}")
    md.append(f"- Время расчёта: {times['ga'] * 1000:.4f} мс\n")

    # ------------------------------------------------------------------
    # 3. SURROGATE: инициализация
    # ------------------------------------------------------------------
    md.append("## 3. SURROGATE: инициализация с разрывом симметрии\n")
    md.append("Строки: x_ij = (1 + delta_ij) / sum_k (1 + delta_ik), "
              "delta_ij ~ U(-0.05, 0.05).\n")

    rng_np = np.random.default_rng(seed)
    x0 = 1.0 + rng_np.uniform(-0.05, 0.05, size=(m, n_processors))
    x0 /= x0.sum(axis=1, keepdims=True)

    md.append("### Матрица x^(0)\n")
    md.append("| задача i | " + " | ".join(f"x[i,{j+1}]" for j in range(n_processors)) + " |")
    md.append("|---|" + "|".join(["---"] * n_processors) + "|")
    md.append(fmt_mat(x0))
    md.append("")

    # ------------------------------------------------------------------
    # 4. Теория
    # ------------------------------------------------------------------
    md.append("## 4. Метод: проекционный градиентный спуск\n")

    md.append("### 4.1. Целевая функция и её гладкий суррогат\n")
    md.append("Исходная задача — минимизация максимума загрузок (minimax). "
              "Функция не дифференцируема, поэтому для применения "
              "градиентных методов её необходимо заменить гладким суррогатом.\n")
    
    md.append("$$")
    md.append("\\min_{x \\in \\Delta} \\; \\max_{j=1,\\dots,n} L_j(x), \\qquad L_j(x) = \\sum_{i=1}^{m} w_i\\, x_{ij}")
    md.append("$$")

    # ==================================================================
    # 4.1.1. Доказательство 1: принцип мажорирования (как было)
    # ==================================================================
    md.append("#### Доказательство 1: принцип мажорирования (Majorization)\n")
    
    md.append("**1. Связь через принцип мажорирования (Majorization).** "
              "Функция $f(z) = \\max_j z_j$ является выпуклой и 1-липшицевой "
              "по норме $\\|\\cdot\\|_\\infty$. Можно показать, что "
              "log-sum-exp (LSE) является её гладкой мажорантой:\n")
    
    md.append("$$")
    md.append("\\max_j z_j \\;\\le\\; \\tau \\log \\sum_{j=1}^n \\exp(z_j/\\tau) \\;\\le\\; \\max_j z_j + \\tau \\log n")
    md.append("$$")
    
    md.append("Левое неравенство доказывается выделением максимального слагаемого "
              "(остальные члены суммы неотрицательны). Правое следует из того, что "
              "сумма экспонент не превышает $n \\cdot \\exp(\\max_j z_j / \\tau)$. "
              "Таким образом, суррогат $\\Phi_\\tau(x)$ является равномерным приближением "
              "максимума с точностью до константы $\\tau \\log n$.\n")

    md.append("**2. Интерполяция через параметр $\\tau$ (температуру).** "
              "Поведение $\\Phi_\\tau$ управляется параметром $\\tau = \\varepsilon W/n$. "
              "Рассмотрим предельные случаи:\n")
    
    md.append("- При $\\tau \\to 0^+$: функция $\\Phi_\\tau(x) \\to \\max_j L_j(x)$ "
              "(сходимость к точной целевой функции).")
    md.append("- При $\\tau \\to \\infty$: функция $\\Phi_\\tau(x) \\to \\frac{1}{n}\\sum_j L_j(x) + \\tau \\log n$ "
              "(сходимость к среднему арифметическому — линейной функции, которая тривиально дифференцируема).\n")
    
    md.append("Параметр $\\tau$ действует как температура в статистической физике: "
              "он интерполирует функцию между строгим максимумом и средним. "
              "При достаточно малом конечном $\\tau$ мы получаем функцию, близкую к максимуму, "
              "но обладающую нужной гладкостью.\n")

    md.append("**3. Гладкость и градиент.** "
              "В отличие от $\\max$, функция $\\Phi_\\tau$ бесконечно дифференцируема "
              "по всем переменным. Её градиент по загрузкам вычисляется аналитически "
              "и в точности совпадает с softmax-распределением:\n")
    
    md.append("$$")
    md.append("\\frac{\\partial \\Phi_\\tau}{\\partial L_k} = \\frac{e^{L_k/\\tau}}{\\sum_{j=1}^n e^{L_j/\\tau}} = p_k")
    md.append("$$")
    
    md.append("Это позволяет применить метод проекционного градиентного спуска "
              "(Projected Gradient Descent) на симплексе $\\Delta$, не прибегая "
              "к субградиентам, которые дают плохую сходимость для задач minimax.\n")

    md.append("**4. Вывод.** "
              "Softmax-суррогат (LSE) — это канонический способ сглаживания максимума. "
              "Будучи мажорантой, он гарантирует, что минимизация $\\Phi_\\tau(x)$ "
              "приводит к уменьшению $\\max_j L_j(x)$ (с точностью до $\\tau \\log n$). "
              "Гладкость позволяет использовать быстрые градиентные методы вместо "
              "дорогостоящих методов линейного программирования.\n")

    # ==================================================================
    # 4.1.2. Доказательство 2: замена max на softmax через теорию информации
    # (введение + все подпункты, дословно; формулы по центру)
    # ==================================================================
    md.append("#### Доказательство 2: замена max на softmax-суррогат через теорию информации\n")

    # Введение (из файла)
    md.append("Оптимизация в обучаемой системе — это, по сути, канал связи: алгоритм получает от задачи сигнал обратной связи (градиент, фитнес, значение целевой функции) и по нему корректирует параметры. Всё, что происходит с информацией в этом канале, напрямую определяет, чему система сможет научиться. Поэтому имеет смысл рассмотреть три режима информативности обучающего сигнала — потерю, достаточность и избыток — и их последствия.\n")

    md.append("**Потеря информации.** Если сигнал $s = g(\\theta)$ теряет информацию о состоянии задачи $\\theta$, то есть $I(\\theta; s) < H(\\theta)$, то существуют классы состояний, неразличимых по $s$. Оптимизатор вынужден действовать в них одинаково — «в среднем», не оптимально ни в одном. В задаче балансировки жёсткий $\\max_j L_j$ сообщает только «какое ядро самое нагруженное»: если два ядра перегружены одинаково, субградиент выбирает одно произвольно, и информация о перегруженности второго теряется. Последствия: замедление сходимости (блуждание по классам эквивалентности), застревание в неоптимальных решениях (ложные плато, где градиент равен нулю, хотя минимум не достигнут), неустойчивость (произвольный выбор среди неразличимых вариантов даёт разброс от запуска к запуску — отсюда, в частности, необходимость «разрыва симметрии» $\\delta_{ij}$ при инициализации), невозможность обобщения (система не выучит закономерность, о которой ей не сообщили — прямое следствие «бесплатного обеда»). Важно: вредна потеря информации о **релевантных** степенях свободы; сжатие, отбрасывающее шум, полезно (это основа регуляризации).\n")

    md.append("**Достаточная информация.** Достаточный сигнал — это достаточная статистика для задачи: он содержит всю информацию, нужную для выбора оптимального действия, и ничего лишнего. В нашей задаче softmax-градиент $p_j w_i / W$ — именно такая статистика: $p_j$ кодирует, насколько каждое ядро перегружено относительно остальных (не только «кто максимум», но и «насколько он опережает»), $w_i$ — цену переноса задачи, нормировка на $W$ делает шаг масштабно-инвариантным. Ключевой момент: информация может быть «в наличии», но в форме, непригодной для оптимизатора (например, в виде недифференцируемого субградиента) — и тогда она фактически недоступна. Softmax переводит информацию в удобную (дифференцируемую) форму без потерь.\n")

    md.append("**Избыток информации.** У избытка есть свои цены. (а) *Переобучение*: если сигнал содержит больше информации, чем нужно, оптимизатор подгоняется под шум и нерелевантные детали — модель запоминает $I(\\text{данные}; \\text{шум})$ вместо $I(\\text{данные}; \\text{закономерность})$; в нашей задаче это аналог «переоптимизации» GA под конкретный набор весов. (б) *Проклятие размерности и стоимость*: чтобы надёжно использовать $H$ бит, нужно порядка $O(e^H)$ примеров/вычислений в худшем случае — отсюда разница в 800 мс у GA против 0.019 мс у CPM. (в) *Шум и перегрузка канала*: избыточная информация часто приходит как шум, и оптимизатор с фиксированным шагом не может его отфильтровать — отсюда нестабильность и ограничение на шаг. (г) *Принцип MDL*: лучшая модель — та, что сжимает данные сильнее всего, $L(\\text{model}) + L(\\text{data}\\mid\\text{model})$; избыточная информация увеличивает сложность без выигрыша. Вывод: оптимальный обучающий сигнал — не максимально информативный, а **минимально достаточный** (minimal sufficient statistic); softmax с калиброванным $\\tau$ — пример такого баланса.\n")

    md.append("**Сводка.**\n")
    md.append("| Режим | Информация в сигнале | Последствия для оптимизации |")
    md.append("|---|---|---|")
    md.append("| Потеря | $I < H_{\\text{нужн}}$ | Медленная сходимость, ложные плато, застревание, разброс результатов, невозможность обобщения |")
    md.append("| Достаточность | $I = H_{\\text{нужн}}$ (достаточная статистика) | Быстрая устойчивая сходимость, обобщение, минимальная стоимость |")
    md.append("| Избыток | $I > H_{\\text{нужн}}$ (шум, нерелевантные детали) | Переобучение, проклятие размерности, высокая стоимость, нестабильность из-за шума |")
    md.append("")

    md.append("Именно поэтому замена $\\max$ на softmax в нашей задаче — не «приближение с потерей», а **восстановление достаточной информации**: жёсткий max терял информацию о близости загрузок (режим потери), softmax возвращает её в гладкой форме (режим достаточности), а $\\tau$ регулирует, чтобы не уйти в избыток (при $\\tau \\to \\infty$ сигнал слишком размывается и теряет различающую способность — потеря в другую сторону). Баланс $\\tau = \\varepsilon W / n$ — это настройка канала на минимально достаточную информацию.\n")

    md.append("---\n")

    # --- Подпункт: Постановка ---
    md.append("**Постановка: max как «жёсткое» решение, softmax как «мягкое».**\n")
    md.append("Функция $f(L) = \\max_j L_j$ сообщает ровно один бит информации: «какое ядро самое нагруженное». Формально это отображение $f: \\mathbb{R}^n \\to \\mathbb{R}$, инвариантное относительно перестановок координат, кроме выделения одной. В терминах теории информации это **детерминированное решение** (hard decision): оно отбрасывает всю информацию о том, *насколько* одно ядро опережает другое.\n")
    md.append("Softmax-суррогат\n")
    md.append("$$")
    md.append("\\Phi_\\tau(L) = \\tau \\log \\sum_{j=1}^n e^{L_j/\\tau}")
    md.append("$$")
    md.append("порождает распределение\n")
    md.append("$$")
    md.append("p_j = \\frac{e^{L_j/\\tau}}{\\sum_k e^{L_k/\\tau}},")
    md.append("$$")
    md.append("которое является **мягким решением** (soft decision) о том, какое ядро перегружено. Это та же информация, но представленная не как «победитель получает всё», а как вероятностное распределение уверенности.\n")

    # --- Подпункт: Связь через энтропию Шеннона (вынесен как отдельный пункт 3) ---
    md.append("#### Доказательство 3: связь через энтропию Шеннона\n")
    md.append("Ключевое наблюдение: градиент суррогата по загрузкам **в точности равен** этому распределению:\n")
    md.append("$$")
    md.append("\\frac{\\partial \\Phi_\\tau}{\\partial L_k} = p_k.")
    md.append("$$")
    md.append("То есть вся информация, которую градиентный метод «видит» о состоянии системы, — это распределение $p$. Оно содержит:\n")
    md.append("- **ту же информацию о максимуме**, что и $f(L)$: при $\\tau \\to 0$ распределение $p$ вырождается в дельта-функцию на argmax, и $\\Phi_\\tau \\to \\max_j L_j$;")
    md.append("- **дополнительную информацию о близости загрузок**: энтропия $H(p) = -\\sum_j p_j \\log p_j$ растёт, когда загрузки выравниваются, и падает, когда одно ядро резко доминирует.\n")
    md.append("Более того, $\\Phi_\\tau$ связана с энтропией тождеством\n")
    md.append("$$")
    md.append("\\Phi_\\tau(L) = \\max_j L_j + \\tau \\log \\sum_j e^{(L_j - \\max_k L_k)/\\tau},")
    md.append("$$")
    md.append("где второе слагаемое — это $\\tau \\log Z$ со статистической суммой $Z = \\sum_j e^{(L_j-\\max)/\\tau}$. Величина $\\log Z$ — это **свободная энергия** в статистической механике, а $H(p) = \\log Z - \\langle L \\rangle/\\tau$ — её энтропийная часть. Таким образом, softmax-суррогат — не «искажение» максимума, а **термодинамически корректная замена**: он сохраняет информацию о максимуме и добавляет энтропийную поправку, исчезающую при $\\tau \\to 0$.\n")

    # --- Подпункт: DPI ---
    md.append("**Неравенство обработки данных (Data Processing Inequality).**\n")
    md.append("Формальный аргумент в терминах теории информации. Рассмотрим марковскую цепь\n")
    md.append("$$")
    md.append("L \\;\\longrightarrow\\; p \\;\\longrightarrow\\; \\hat{j} = \\arg\\max_j p_j,")
    md.append("$$")
    md.append("где $p = \\mathrm{softmax}(L/\\tau)$, а $\\hat{j}$ — «мягкий» argmax. По неравенству обработки данных\n")
    md.append("$$")
    md.append("I(L; \\hat{j}) \\le I(L; p).")
    md.append("$$")
    md.append("С другой стороны, при $\\tau \\to 0$ имеем $\\hat{j} \\to \\arg\\max_j L_j$ (детерминированно), поэтому $I(L; \\hat{j}) \\to I(L; \\arg\\max L)$ — информация о том, какое ядро перегружено. Значит,\n")
    md.append("$$")
    md.append("I(L; \\arg\\max L) \\;\\le\\; I(L; p),")
    md.append("$$")
    md.append("то есть **распределение $p$ содержит не меньше информации о состоянии загрузок, чем жёсткий максимум**. Замена max на softmax не теряет информацию — она её сохраняет и обогащает (добавляет сведения о близости загрузок), а параметр $\\tau$ регулирует, сколько именно энтропийной информации добавляется.\n")
    md.append("Это и есть информационное обоснование: **суррогат — не приближение «с потерей», а представление той же информации в более гладкой (вероятностной) форме**, из которой максимум восстанавливается как предел при $\\tau \\to 0$.\n")

    # --- Подпункт: Почему это важно для оптимизации ---
    md.append("**Почему это важно для оптимизации.**\n")
    md.append("Жёсткий max даёт субградиент, который в точке равенства загрузок не определён (или выбирает произвольное ядро), — это «зашумлённый» сигнал с точки зрения информации: он сообщает только направление к одному из максимумов, теряя информацию о том, что несколько ядер одинаково перегружены. Softmax-градиент $p_j w_i/W$ — это **достаточная статистика** для задачи минимизации максимума: он содержит всю информацию, нужную для выравнивания загрузок, и при этом бесконечно дифференцируем. Иными словами, замена max на $\\Phi_\\tau$ — это переход от решения с потерей информации (hard argmax) к решению с полной информацией (softmax-распределение), что и делает градиентный спуск корректным и устойчивым.\n")

    # --- Подпункт: Вывод ---
    md.append("**Вывод.**\n")
    md.append("> Softmax-суррогат $\\Phi_\\tau$ является информационно эквивалентной заменой максимума: его градиент $p = \\mathrm{softmax}(L/\\tau)$ содержит не меньше информации о состоянии загрузок, чем жёсткий argmax (по неравенству обработки данных), а при $\\tau \\to 0$ распределение $p$ вырождается в дельта-функцию на самом нагруженном ядре, восстанавливая точную целевую функцию. Параметр $\\tau$ управляет энтропией этого распределения, интерполируя между «жёстким» максимумом и «мягким» средним. Таким образом, замена не искажает задачу, а переводит её в гладкую форму без потери информации, что и обосновывает применимость проекционного градиентного спуска.\n")

    md.append("*Замечание про «зашумлённость»: softmax можно назвать «зашумлённым max», но шум здесь структурированный — это энтропийный шум с температурой $\\tau$, исчезающий при $\\tau \\to 0$. В отличие от случайного шума, он не уничтожает информацию, а перераспределяет её в вероятностную форму, из которой максимум восстанавливается в пределе. Это стандартная ситуация в статистической физике (переход от микроканонического к каноническому ансамблю) и в теории информации (soft decision vs hard decision в декодировании).*\n")

    md.append("---\n")

    # --- Подпункт: Доказательство 2 (через супремум производных) — оставлен дословно ---
    md.append("#### Доказательство 4: замена max на softmax через представление выпуклой функции супремумом производных\n")

    md.append("**Теорема о представлении (supporting hyperplane / subgradient representation).**\n")
    md.append("Пусть $F: \\mathbb{R}^n \\to \\mathbb{R}$ — собственная выпуклая функция. Тогда для любой точки $z_0$ в области определения и любого $g \\in \\partial F(z_0)$ (субградиента) выполнено\n")
    md.append("$$")
    md.append("F(z) \\;\\ge\\; F(z_0) + \\langle g,\\, z - z_0 \\rangle \\quad \\forall z,")
    md.append("$$")
    md.append("и, более того, имеет место **точное представление**\n")
    md.append("$$")
    md.append("\\boxed{\\;F(z) \\;=\\; \\sup_{z_0 \\in \\mathrm{dom}\\,F}\\ \\sup_{g \\in \\partial F(z_0)} \\bigl[\\, F(z_0) + \\langle g,\\, z - z_0 \\rangle \\,\\bigr]\\;}")
    md.append("\\tag{1}")
    md.append("$$")
    md.append("Это стандартная теорема выпуклого анализа (supporting hyperplane theorem в форме супремума опорных гиперплоскостей; Rockafellar, *Convex Analysis*, Thm 12.1 и следствия). Смысл: **выпуклая функция полностью определяется своими производными во всех точках** — она есть верхняя огибающая своих касательных (опорных) гиперплоскостей.\n")
    md.append("Для нашей задачи $F(z) = \\max_j z_j$ — выпуклая, 1-липшицева по $\\|\\cdot\\|_\\infty$. Её субдифференциал:\n")
    md.append("$$")
    md.append("\\partial \\max_j z_j = \\mathrm{conv}\\{\\, e_j : j \\in \\arg\\max_k z_k \\,\\},")
    md.append("$$")
    md.append("где $e_j$ — базисные векторы. То есть в точках, где максимум достигается на одном ядре, субградиент — это $e_j$; в точках равенства — выпуклая оболочка соответствующих $e_j$. Представление (1) для $F = \\max$ даёт: максимум есть супремум **линейных** функций $z \\mapsto \\langle g, z\\rangle$ по всем $g$ из «множества активных ядер». Это и есть «описание максимума максимумами его производных».\n")

    md.append("**Ключевой шаг: супремум → гладкий супремум (log-sum-exp).**\n")
    md.append("Проблема представления (1) — супремум недифференцируем. Но супремум можно **сгладить**, заменив его на log-sum-exp, и это стандартная конструкция:\n")
    md.append("$$")
    md.append("\\max_j z_j \\;=\\; \\lim_{\\tau \\to 0^+} \\tau \\log \\sum_{j=1}^n e^{z_j/\\tau} \\;=\\; \\lim_{\\tau \\to 0^+} \\Phi_\\tau(z).")
    md.append("\\tag{2}")
    md.append("$$")
    md.append("Более того, $\\Phi_\\tau$ **сама представима как супремум линейных функций с энтропийной регуляризацией** — это её вариационная (сопряжённая) форма:\n")
    md.append("$$")
    md.append("\\Phi_\\tau(z) \\;=\\; \\sup_{p \\in \\Delta_n} \\Bigl[\\, \\langle p, z \\rangle \\;-\\; \\tau H(p) \\,\\Bigr],")
    md.append("\\tag{3}")
    md.append("$$")
    md.append("где $\\Delta_n$ — симплекс вероятностных распределений, $H(p) = -\\sum_j p_j \\log p_j$ — энтропия Шеннона. Это классический результат: log-sum-exp является сопряжённой (convex conjugate) к отрицательной энтропии с ограничением на симплексе; супремум в (3) достигается в точности на $p^* = \\mathrm{softmax}(z/\\tau)$, а значение равно $\\Phi_\\tau(z)$.\n")
    md.append("Сравните (1) и (3):\n")
    md.append("| | Жёсткий max | Softmax-суррогат |")
    md.append("|---|---|---|")
    md.append("| Представление | $\\sup_{g \\in \\partial \\max} \\langle g, z\\rangle$ | $\\sup_{p \\in \\Delta_n} [\\langle p, z\\rangle - \\tau H(p)]$ |")
    md.append("| Множество «производных» | субградиенты (вершины/грани симплекса) | всё распределение $p$ на симплексе |")
    md.append("| Регуляризация | нет | энтропийная, вес $\\tau$ |")
    md.append("")
    md.append("То есть **softmax — это та же конструкция «функция = супремум производных», но с производными, пробегающими весь симплекс, и с энтропийным штрафом**. При $\\tau \\to 0$ штраф исчезает, супремум стягивается к вершинам симплекса (жёсткий argmax), и (3) переходит в (1). Это и есть строгий смысл «перехода от max к softmax через описание производными»: **мы не меняем принцип представления, мы лишь регуляризуем множество допустимых производных**.\n")

    md.append("**Почему это доказывает допустимость перехода.**\n")
    md.append("Формально допустимость замены $F \\to \\Phi_\\tau$ в задаче минимизации обосновывается тремя фактами, каждый из которых — прямое следствие представления (1)–(3):\n")
    md.append("**(а) Сходимость функции.** Из (2): $\\Phi_\\tau(z) \\to \\max_j z_j$ при $\\tau \\to 0^+$ поточечно, а в силу 1-липшицевости max — и равномерно на ограниченных множествах. Более того, есть двусторонняя оценка (мажорирование):\n")
    md.append("$$")
    md.append("\\max_j z_j \\;\\le\\; \\Phi_\\tau(z) \\;\\le\\; \\max_j z_j + \\tau \\log n.")
    md.append("$$")
    md.append("Значит, $\\Phi_\\tau$ — равномерное приближение max с точностью $O(\\tau)$.\n")
    md.append("**(б) Сходимость градиентов (в смысле субдифференциала).** Градиент $\\Phi_\\tau$ равен $p = \\mathrm{softmax}(z/\\tau)$, и при $\\tau \\to 0$ распределение $p$ сходится к проекции на argmax, то есть к элементу субдифференциала $\\partial \\max_j z_j$. Формально: $\\nabla \\Phi_\\tau(z) \\in \\partial \\max_j z_j + O(\\tau)$ — градиенты суррогата аппроксимируют субградиенты исходной функции. Это следует из (3): оптимальное $p^*$ при $\\tau \\to 0$ концентрируется на активных ядрах.\n")
    md.append("**(в) Сходимость минимизаторов.** Пусть $x_\\tau^* = \\arg\\min_x \\Phi_\\tau(x)$ на компактном симплексе $\\Delta$. Тогда (стандартный аргумент epi-convergence / Γ-сходимости) любая предельная точка $x_\\tau^*$ при $\\tau \\to 0$ является минимизатором $\\max_j L_j(x)$, а значения сходятся:\n")
    md.append("$$")
    md.append("\\min_x \\Phi_\\tau(x) \\;\\to\\; \\min_x \\max_j L_j(x), \\qquad \\tau \\to 0^+.")
    md.append("$$")
    md.append("Это даёт законность использования суррогата для **решения исходной задачи**: минимизируя гладкий $\\Phi_\\tau$ при малом $\\tau$, мы с точностью $O(\\tau)$ решаем исходную minimax-задачу.\n")

    md.append("**Связь с «описанием максимумами производных» — итог.**\n")
    md.append("Интуиция точна и формализуется так:\n")
    md.append("> Выпуклая функция $F$ **тождественно равна** супремуму своих опорных линейных функций (1) — то есть «описывается максимумами своих производных». Для $F = \\max_j z_j$ это описание использует субградиенты — вершины симплекса. Softmax-суррогат $\\Phi_\\tau$ — это **регуляризованная версия того же представления** (3): супремум берётся по всему симплексу распределений $p$, а не только по его вершинам, с энтропийным штрафом $\\tau H(p)$. При $\\tau \\to 0$ регуляризация исчезает, и представление (3) непрерывно переходит в (1). Поэтому переход max → softmax **не меняет принцип описания функции через производные**, а лишь сглаживает множество производных; допустимость перехода следует из непрерывности этого перехода и оценок (а)–(в).\n")

    md.append("**Связь с уже написанным в статье.**\n")
    md.append("В разделе 4.1 статьи уже есть мажорирование $\\max \\le \\Phi_\\tau \\le \\max + \\tau\\log n$. Новый аргумент его **усиливает**:\n")
    md.append("- Мажорирование даёт *оценку близости функций* (сверху/снизу).")
    md.append("- Представление (1)+(3) даёт *структурное объяснение*, **почему** эта близость имеет место: обе функции — супремумы линейных функций, различающиеся лишь множеством допустимых «производных» (субградиенты vs. распределения с энтропийной регуляризацией).")
    md.append("- Вместе они дают полное доказательство: структурное (почему замена естественна) + количественное (насколько близко) + сходимость минимизаторов (почему решение суррогата решает исходную задачу).\n")
    md.append("**Короткая формулировка:** выпуклая функция равна супремуму своих касательных (опорных гиперплоскостей); max — частный случай, где «касательные» — это субградиенты. Softmax — это тот же супремум, но по всему симплексу распределений с энтропийным штрафом; при $\\tau \\to 0$ штраф исчезает и конструкция непрерывно переходит в исходную. Значит, переход max → softmax — это не «подмена функции», а регуляризация её канонического представления через производные, и допустимость следует из непрерывности этого перехода и сходимости минимизаторов.\n")
    md.append("**Литература:** Rockafellar, *Convex Analysis* (Thm 12.1 — представление выпуклой функции супремумом опорных гиперплоскостей); Boyd & Vandenberghe, *Convex Optimization* (§5.2 — сопряжённые функции, log-sum-exp как conjugate к отрицательной энтропии); Beck & Teboulle (2012) — smoothing via conjugate duality, где эта конструкция используется для сглаживания недифференцируемых функций.\n")

    md.append("---\n")

    # ==================================================================
    # 4.2–4.5 (без изменений)
    # ==================================================================
    md.append("### 4.2. Аналитический градиент суррогата\n")
    md.append("Производная по загрузке даёт softmax:\n")
    md.append("$$")
    md.append("\\frac{\\partial \\Phi_\\tau}{\\partial L_k} = \\frac{e^{L_k/\\tau}}{\\sum_j e^{L_j/\\tau}} = p_k")
    md.append("$$")
    md.append("Отсюда градиент по $x$:\n")
    md.append("$$")
    md.append("\\frac{\\partial \\Phi_\\tau}{\\partial x_{ij}} = p_j \\, w_i")
    md.append("$$")
    md.append("В коде: `grad = np.outer(w, p) / W`. "
              "Деление на $W$ — нормировка шага, не часть градиента.\n")

    md.append("### 4.3. Шаг: аддитивный спуск с проекцией на симплекс\n")
    md.append("$$")
    md.append("\\tilde{x}_{ij} = x_{ij} - \\eta \\, \\frac{p_j w_i}{W}, \\qquad x \\leftarrow \\Pi_{\\Delta}(\\tilde{x})")
    md.append("$$")
    md.append("где $\\Pi_\\Delta$ — точная евклидова проекция строки на симплекс "
              "(Duchi et al., 2008, $O(n \\log n)$).\n")

    md.append("### 4.4. Интуиция\n")
    md.append("- $p_j$ велико: ядро $j$ перегружено.")
    md.append("- Тяжёлые задачи «убегают» с перегруженных ядер.")
    md.append("- Сходимость: загрузки выравниваются.\n")

    md.append("### 4.5. Код и математика\n")
    md.append("| Код | Математика |")
    md.append("|---|---|")
    md.append("| `loads = x.T @ w` | $L_j = \\sum_i w_i x_{ij}$ |")
    md.append("| `p = error_fn(x, w)` | $p_j = e^{L_j/\\tau} / \\sum_k e^{L_k/\\tau}$ |")
    md.append("| `grad = np.outer(w, p) / W` | $\\partial \\Phi / \\partial x_{ij} = p_j w_i / W$ |")
    md.append("| `x_new = x - lr * grad` | $\\tilde{x}_{ij} = x_{ij} - \\eta p_j w_i / W$ |")
    md.append("| `project_to_simplex(x_new)` | $x \\leftarrow \\Pi_\\Delta(\\tilde{x})$ |")
    md.append("")

    # ------------------------------------------------------------------
    # 5. Итерации
    # ------------------------------------------------------------------
    md.append("\n## 5. Итерации проекционного градиентного спуска\n")

    err_fn = make_softmax_max_error(epsilon=epsilon, W=W, n=n_processors)
    w_arr = np.asarray(tasks, dtype=float)

    history_surr_real = []

    def on_step(it: int, x: np.ndarray, p: np.ndarray, loads: np.ndarray) -> None:
        sched_now = discretize(x, tasks, n_processors)
        history_surr_real.append(sched_now.makespan)

        md.append(f"\n### Итерация {it+1}\n")
        md.append("Ожидаемые загрузки:\n")
        md.append("$$")
        md.append("L_j = " + fmt_vec(loads) + f",\\quad \\sum_j L_j = {loads.sum():.4f}")
        md.append("$$")
        md.append("")
        md.append("Softmax-суррогат:\n")
        md.append("$$")
        md.append(f"\\tau = {tau:.4f},\\quad L_{{\\max}} = {loads.max():.6f}")
        md.append("$$")
        md.append("$$")
        md.append("p = " + fmt_vec(p) + f",\\quad \\sum_j p_j = {p.sum():.6f}")
        md.append("$$")
        md.append("")
        if it < 3:
            e = np.exp((loads - loads.max()) / tau)
            md.append("Экспоненты: $\\exp((L_j - L_{\\max})/\\tau) = " + fmt_vec(e) + "$.\n")

        md.append("Градиенты $\\text{grad}_{ij} = p_j w_i / W$ (первые 5 строк):\n")
        md.append("| i | w_i | " + " | ".join(f"j={j+1}" for j in range(n_processors)) + " |")
        md.append("|---|---|" + "|".join(["---"] * n_processors) + "|")
        for i in range(min(5, m)):
            g = [p[j] * tasks[i] / W for j in range(n_processors)]
            md.append(f"| {i+1} | {tasks[i]} | "
                      + " | ".join(f"{g[j]:.6f}" for j in range(n_processors)) + " |")
        md.append("")

        md.append("Матрица $x$ после итерации (первые 5 строк):\n")
        md.append("| i | " + " | ".join(f"$x_{{i{j+1}}}$" for j in range(n_processors)) + " |")
        md.append("|---|" + "|".join(["---"] * n_processors) + "|")
        for i in range(min(5, m)):
            md.append(f"| {i+1} | "
                      + " | ".join(f"{x[i, j]:.6f}" for j in range(n_processors)) + " |")
        md.append("")

    problem = Problem(weights=w_arr, n_processors=n_processors, x_init=x0)
    t0 = time.perf_counter()
    x, history = solve_logged(
        problem=problem,
        error_fn=err_fn,
        lr=lr,
        iterations=iterations,
        seed=seed,
        max_logged_iters=max_logged_iters,
        on_step=on_step,
    )
    times["surrogate"] = time.perf_counter() - t0

    history_surr_real_full = []
    x_check = x0.copy()
    for it in range(iterations):
        p_check = err_fn(x_check, w_arr)
        x_check = _gradient_step(x_check, w_arr, p_check, lr, W)
        sched_check = discretize(x_check, tasks, n_processors)
        history_surr_real_full.append(sched_check.makespan)

    # ------------------------------------------------------------------
    # 6. Дискретизация
    # ------------------------------------------------------------------
    md.append("\n## 6. Дискретизация (упорядоченный балансирующий арбитраж)\n")
    md.append("Порядок: $u_i = \\max_j x_{ij}$ по убыванию. "
              "Назначение: $j^* = \\arg\\min_j [L^{\\text{real}}_j + w_i(1 - x_{ij})]$.\n")

    u = x.max(axis=1)
    order = np.argsort(-u)
    processors: List[List[int]] = [[] for _ in range(n_processors)]
    real_loads = [0.0] * n_processors

    md.append("| шаг | i | w_i | u_i | L_real до | score | выбрано | L_real после |")
    md.append("|---|---|---|---|---|---|---|---|")
    for step, i in enumerate(order):
        scores = [real_loads[j] + tasks[i] * (1.0 - x[i, j]) for j in range(n_processors)]
        best = int(np.argmin(scores))
        before = list(real_loads)
        real_loads[best] += tasks[i]
        processors[best].append(int(tasks[i]))
        md.append(
            f"| {step+1} | {i+1} | {tasks[i]} | {u[i]:.6f} | {fmt_vec(before, 2)} | "
            f"{fmt_vec(scores, 4)} | j={best+1} | {fmt_vec(real_loads, 2)} |"
        )

    sched_surr = Schedule(processors=processors)

    # ------------------------------------------------------------------
    # 7. Сравнение
    # ------------------------------------------------------------------
    md.append("\n## 7. Сравнение трёх алгоритмов\n")
    md.append("| Алгоритм | Makespan | Отношение к LB | Нагрузки по ядрам | Время, мс |")
    md.append("|---|---|---|---|---|")
    md.append(f"| CPM (LPT) | {sched_cpm.makespan} | {sched_cpm.makespan / LB:.4f} | "
              f"{sched_cpm.loads} | {times['cpm'] * 1000:.4f} |")
    md.append(f"| GA | {sched_ga.makespan} | {sched_ga.makespan / LB:.4f} | "
              f"{sched_ga.loads} | {times['ga'] * 1000:.4f} |")
    md.append(f"| SURROGATE | {sched_surr.makespan} | {sched_surr.makespan / LB:.4f} | "
              f"{sched_surr.loads} | {times['surrogate'] * 1000:.4f} |")
    md.append("")
    md.append(f"- LB: {LB}")
    md.append(f"- Средняя нагрузка S/n: {S / n_processors:.4f} (дробное — задачи неделимы)")
    md.append(f"- Разница makespan (GA - CPM): {sched_ga.makespan - sched_cpm.makespan}")
    md.append(f"- Разница makespan (SURROGATE - CPM): {sched_surr.makespan - sched_cpm.makespan}")
    md.append(f"- Разница makespan (GA - SURROGATE): {sched_ga.makespan - sched_surr.makespan}")
    md.append("")
    md.append("### Соотношение времени расчёта\n")
    fastest = min(times.values()) if times else 1.0
    for name, key in [("CPM", "cpm"), ("GA", "ga"), ("SURROGATE", "surrogate")]:
        ratio = times[key] / fastest if fastest > 0 else 0.0
        md.append(f"- {name}: ×{ratio:.2f} относительно самого быстрого")

    makespans = {
        "cpm": sched_cpm.makespan,
        "ga": sched_ga.makespan,
        "surrogate": sched_surr.makespan,
    }

    artifacts = {
        "tasks": list(tasks),
        "n_processors": n_processors,
        "LB": LB,
        "history": history,
        "history_ga": history_ga,
        "history_surr_real": history_surr_real_full,
        "loads_cpm": sched_cpm.loads,
        "loads_ga": sched_ga.loads,
        "loads_surr": sched_surr.loads,
        "sched_cpm": sched_cpm,
        "sched_ga": sched_ga,
        "sched_surr": sched_surr,
        "lr": lr,
        "iterations": iterations,
        "ga_population": ga_population,
        "ga_generations": ga_generations,
        "times": times,
        "makespans": makespans,
    }
    # Pandoc requires a blank line before ATX headings.
    normalized = []
    for line in "\n".join(md).splitlines():
        if re.match(r"^#{1,6}\s", line) and normalized and normalized[-1]:
            normalized.append("")
        normalized.append(line)
    return "\n".join(normalized), artifacts


# ===========================================================================
# 6.5. Генератор случайных задач
# ===========================================================================

def generate_random_tasks(
    m: int,
    min_weight: int = 1,
    max_weight: int = 100,
    distribution: str = "uniform",
    seed: Optional[int] = None,
) -> List[int]:
    if m <= 0:
        return []
    if min_weight < 1:
        raise ValueError("min_weight должен быть >= 1")
    if max_weight < min_weight:
        raise ValueError("max_weight должен быть >= min_weight")

    rng = np.random.default_rng(seed)
    lo, hi = float(min_weight), float(max_weight)

    if distribution == "uniform":
        raw = rng.uniform(lo, hi, size=m)
    elif distribution == "normal":
        mean = (lo + hi) / 2.0
        std = max((hi - lo) / 6.0, 1e-9)
        raw = rng.normal(mean, std, size=m)
        raw = np.clip(raw, lo, hi)
    elif distribution == "exponential":
        scale = max((hi - lo) / 4.0, 1e-9)
        raw = lo + rng.exponential(scale, size=m)
        raw = np.clip(raw, lo, hi)
    elif distribution == "zipf":
        a = 1.5
        z = rng.zipf(a, size=m).astype(float)
        z = np.clip(z, 1.0, None)
        z = (z - z.min()) / max(z.max() - z.min(), 1e-9)
        raw = lo + z * (hi - lo)
    else:
        raise ValueError(
            f"Неизвестное распределение: {distribution!r}. "
            f"Допустимо: 'uniform', 'normal', 'exponential', 'zipf'."
        )

    tasks = np.rint(raw).astype(int)
    tasks = np.clip(tasks, min_weight, max_weight)
    tasks.sort()
    tasks = tasks[::-1]
    return [int(t) for t in tasks]


# ===========================================================================
# 7. Построение графиков
# ===========================================================================

def _register_cyrillic_font() -> Optional[str]:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def build_plots(artifacts: Dict[str, Any], out_dir: str) -> List[str]:
    if plt is None:
        raise RuntimeError("Для построения графиков установите matplotlib")
    os.makedirs(out_dir, exist_ok=True)
    paths: List[str] = []

    font_path = _register_cyrillic_font()
    if font_path:
        try:
            from matplotlib import font_manager
            font_manager.fontManager.addfont(font_path)
            from matplotlib.font_manager import FontProperties
            fp = FontProperties(fname=font_path)
            plt.rcParams["font.family"] = fp.get_name()
        except Exception:
            pass

    tasks = artifacts["tasks"]
    n = artifacts["n_processors"]
    LB = artifacts["LB"]
    history = np.asarray(artifacts["history"])
    history_ga = np.asarray(artifacts["history_ga"])
    history_surr_real = np.asarray(artifacts.get("history_surr_real", history))  # fallback на непрерывный
    loads_cpm = artifacts["loads_cpm"]
    loads_ga = artifacts["loads_ga"]
    loads_surr = artifacts["loads_surr"]
    times = artifacts.get("times", {})
    makespans = artifacts.get("makespans", {})

    # --- График 1: сходимость (обновлённый) ---
    fig, ax = plt.subplots(figsize=(8, 4.5))
    
    # SURROGATE: непрерывная оценка (пунктиром)
    ax.plot(np.arange(1, len(history) + 1), history,
            label="SURROGATE: непрерывная max L_j",
            color="C0", linewidth=1.2, linestyle="--", alpha=0.6)
            
    # SURROGATE: реальный makespan после дискретизации
    ax.plot(np.arange(1, len(history_surr_real) + 1), history_surr_real,
            label="SURROGATE: реальный makespan (после дискретизации)",
            color="C0", linewidth=1.8)

    # GA: best makespan по поколениям
    ax.plot(np.linspace(1, len(history_surr_real), len(history_ga)), history_ga,
            label="GA: best makespan",
            color="C4", linewidth=1.8)

    # CPM: финальный makespan (горизонталь)
    if "cpm" in makespans:
        ax.axhline(makespans["cpm"], color="C1", linestyle="-.",
                   linewidth=1.5, label=f"CPM: makespan = {makespans['cpm']}")

    # LB
    ax.axhline(LB, color="red", linestyle="--", label=f"LB = {LB}")

    ax.set_xlabel("Итерация / поколение (нормировано)")
    ax.set_ylabel("Makespan")
    ax.set_title("Сходимость: CPM vs GA vs SURROGATE")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=7)
    p1 = os.path.join(out_dir, "plot_convergence_all.png")
    fig.tight_layout()
    fig.savefig(p1, dpi=130)
    plt.close(fig)
    paths.append(p1)

    # --- График 2: загрузки ядер ---
    fig, ax = plt.subplots(figsize=(8, 4.5))
    idx = np.arange(n)
    width = 0.26
    ax.bar(idx - width, loads_cpm, width, label="CPM (LPT)", color="C1")
    ax.bar(idx, loads_ga, width, label="GA", color="C4")
    ax.bar(idx + width, loads_surr, width, label="SURROGATE", color="C2")
    ax.axhline(LB, color="red", linestyle="--", label=f"LB = {LB}")
    ax.set_xticks(idx)
    ax.set_xticklabels([f"ядро {j+1}" for j in range(n)])
    ax.set_ylabel("Суммарный вес задач (кол-во операций)")
    ax.set_title("Загрузки ядер: CPM vs GA vs SURROGATE")
    ax.grid(True, axis="y", alpha=0.3)

    extra = []
    if makespans:
        extra.append(f"CPM ms = {makespans.get('cpm', '?')}")
        extra.append(f"GA ms = {makespans.get('ga', '?')}")
        extra.append(f"SURR ms = {makespans.get('surrogate', '?')}")
    if extra:
        ax.text(0.99, 1.02, "  |  ".join(extra),
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8)

    ax.legend(fontsize=8)
    p2 = os.path.join(out_dir, "plot_loads.png")
    fig.tight_layout()
    fig.savefig(p2, dpi=130)
    plt.close(fig)
    paths.append(p2)

    # --- График 3: время расчёта ---
    fig, ax = plt.subplots(figsize=(7, 4))
    names = ["CPM", "GA", "SURROGATE"]
    keys = ["cpm", "ga", "surrogate"]
    values = [times.get(k, 0.0) for k in keys]
    colors_ = ["C1", "C4", "C2"]
    bars = ax.bar(names, values, color=colors_)
    for b, v in zip(bars, values):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(),
                f"{v * 1000:.2f} ms" if v < 1 else f"{v:.3f} s",
                ha="center", va="bottom", fontsize=9)
    ax.set_ylabel("Время, с")
    ax.set_title("Реальное время расчёта алгоритмов")
    ax.grid(True, axis="y", alpha=0.3)
    p3 = os.path.join(out_dir, "plot_time.png")
    fig.tight_layout()
    fig.savefig(p3, dpi=130)
    plt.close(fig)
    paths.append(p3)

    # --- График 4: распределение весов ---
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(tasks, bins=min(30, max(5, len(set(tasks)))),
            color="C3", edgecolor="black", alpha=0.8)
    ax.set_xlabel("Вес задачи")
    ax.set_ylabel("Число задач")
    ax.set_title(f"Распределение весов задач (m = {len(tasks)})")
    ax.grid(True, axis="y", alpha=0.3)
    p4 = os.path.join(out_dir, "plot_weights.png")
    fig.tight_layout()
    fig.savefig(p4, dpi=130)
    plt.close(fig)
    paths.append(p4)

    return paths


# ===========================================================================
# 7.5. Иллюстрация сглаживания функции максимума
# ===========================================================================

def build_surrogate_illustration_plots(out_dir: str) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    tau = 2.0
    L1_slice = 5.0
    l_vals = np.linspace(0, 10, 400)
    L1, L2 = np.meshgrid(l_vals, l_vals)
    Z_max = np.maximum(L1, L2)
    Z_lse = tau * np.logaddexp(L1 / tau, L2 / tau)

    # --- 1D: срез ---
    fig, ax = plt.subplots(figsize=(7, 4))

    # Гладкий суррогат
    lse_slice = tau * np.logaddexp(L1_slice / tau, l_vals / tau)
    ax.plot(l_vals, lse_slice,
            label=r"$\Phi_\tau(L_1, L_2)$ (суррогат)", color="C0", linewidth=2, linestyle="--")

    ax.axhline(L1_slice, color="gray", linestyle=":", label=f"L_1 = {L1_slice}")

    # Красные точки на базовой линии y = L_1 = 5 для x = 0, 1, 2, 3, 4, 5
    x_dots = np.array([0, 1, 2, 3, 4, 5])
    ax.plot(x_dots, np.full_like(x_dots, L1_slice),
            marker="o", color="C3", linestyle="none", markersize=7,
            label="Цифровой max (точки на L_1)")

    # Вертикальные отрезки в точках 6, 7, 8, 9, 10, от y = 5 до y = k
    x_trans = np.array([6, 7, 8, 9, 10])
    y_from  = np.full_like(x_trans, L1_slice)
    y_to    = x_trans.copy()
    ax.vlines(x_trans, y_from, y_to, color="C3", linewidth=3.0)

    ax.set_xlabel("Значение L_2")
    ax.set_ylabel("Функция")
    ax.set_title("Сглаживание максимума (срез)")
    ax.set_ylim(4.5, 10.5)
    ax.set_xlim(-0.3, 10.3)
    ax.legend()
    ax.grid(True, alpha=0.3)

    p1 = os.path.join(out_dir, "plot_surrogate_1d.png")
    fig.tight_layout()
    fig.savefig(p1, dpi=130)
    plt.close(fig)
    paths.append(p1)

    # --- 2D: принцип мажорирования (без изменений) ---
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    cs1 = ax1.contourf(L1, L2, Z_max, levels=15, cmap="viridis")
    ax1.set_title(r"Максимум $\max(L_1, L_2)$")
    ax1.set_xlabel("L_1")
    ax1.set_ylabel("L_2")
    fig.colorbar(cs1, ax=ax1)

    cs2 = ax2.contourf(L1, L2, Z_lse, levels=150, cmap="viridis")
    ax2.set_title(r"Суррогат $\Phi_\tau(L_1, L_2)$")
    ax2.set_xlabel("L_1")
    ax2.set_ylabel("L_2")
    fig.colorbar(cs2, ax=ax2)

    fig.suptitle("Принцип мажорирования (LSE > max)", fontsize=14)
    p2 = os.path.join(out_dir, "plot_surrogate_2d.png")
    fig.tight_layout()
    fig.savefig(p2, dpi=130)
    plt.close(fig)
    paths.append(p2)

    return paths


# ===========================================================================
# 8. MD → PDF (с рендерингом формул)
# ===========================================================================

def _render_formula_to_image(latex: str, fontsize: int = 9.5):
    plt.rcParams['mathtext.fontset'] = 'cm'
    # Убираем неподдерживаемые команды
    latex = latex.replace("\\boxed{", "").replace("\\boxed", "")
    latex = latex.replace("\\text{real}", "\\mathrm{real}")
    latex = latex.replace("\\text{", "\\mathrm{")
    latex = latex.replace("\\arg\\min", "\\arg\\min")
    latex = latex.replace("\\dots", "...")

    fig = plt.figure(figsize=(0.01, 0.01))
    try:
        fig.text(0, 0, f"${latex}$", fontsize=fontsize)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", pad_inches=0.02, transparent=True)
    except Exception:
        plt.close(fig)
        return None
    plt.close(fig)
    buf.seek(0)

    img = Image(buf)
    
    px_to_pt = 72.0 / 200.0
    target_height_pt = fontsize * 1.15
    current_height_pt = img.imageHeight * px_to_pt
    
    scale = target_height_pt / current_height_pt
    img.drawWidth = img.imageWidth * px_to_pt * scale
    img.drawHeight = img.imageHeight * px_to_pt * scale

    max_w = A4[0] - 36 * mm
    if img.drawWidth > max_w:
        scale_w = max_w / img.drawWidth
        img.drawWidth *= scale_w
        img.drawHeight *= scale_w

    return img



def build_pdf(
    md_text: str,
    output_pdf: str,
    plot_paths: Optional[List[str]] = None,
    title: str = "Отчёт: балансировка задач",
) -> str:
    plot_paths = plot_paths or []


    if shutil.which("pandoc"):
        return _build_pdf_pandoc(md_text, output_pdf, plot_paths)

    raise RuntimeError(
        "Нет ни reportlab, ни pandoc. Установите reportlab: pip install reportlab"
    )


def _build_pdf_pandoc(md_text, output_pdf, plot_paths):
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", delete=False, encoding="utf-8"
    ) as f:
        f.write(md_text)
        if plot_paths:
            f.write("\n\n## Графики\n\n")
            for p in plot_paths:
                if os.path.exists(p):
                    f.write(f"![{os.path.basename(p)}]({p})\n\n")
        tmp_md = f.name

    # Поля через LaTeX-геометрию (pandoc -> xelatex -> geometry)
    geometry = (
        f"left={PAGE_LEFT_MARGIN_MM}mm,"
        f"right={PAGE_RIGHT_MARGIN_MM}mm,"
        f"top={PAGE_TOP_MARGIN_MM}mm,"
        f"bottom={PAGE_BOTTOM_MARGIN_MM}mm"
    )

    print(f"[PDF] pandoc geometry: {geometry}")

    cmd = [
        "pandoc", tmp_md, "-o", output_pdf,
        "--pdf-engine=xelatex",
        "-V", f"geometry:{geometry}",
        "-V", "mainfont=DejaVu Sans",
    ]
    try:
        subprocess.run(cmd, check=True)
    finally:
        try:
            os.unlink(tmp_md)
        except OSError:
            pass
    return output_pdf


# ===========================================================================
# 9. Точка входа
# ===========================================================================

if __name__ == "__main__":
    tasks = generate_random_tasks(11, 10, 20, "uniform", 42)
    n = 4
    W = max(tasks)

    out_dir = "report_out"
    os.makedirs(out_dir, exist_ok=True)

    md_text, artifacts = report_markdown(
        tasks=tasks,
        n_processors=n,
        epsilon=12.0,
        lr=0.05,
        iterations=400,
        max_logged_iters=6,
        seed=42,
        ga_population=80,
        ga_generations=200,
        ga_crossover=0.9,
        ga_mutation=0.15,
        ga_tournament=3,
        ga_elitism=2,
    )
    md_path = os.path.join(out_dir, "solution_20x4.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)
    print(f"[OK] Markdown сохранён: {md_path}")

    plot_paths = build_plots(artifacts, out_dir)
    plot_paths.extend(build_surrogate_illustration_plots(out_dir))
    
    print(f"[OK] Графики: {', '.join(os.path.basename(p) for p in plot_paths)}")

    pdf_path = os.path.join(out_dir, "solution_20x4.pdf")
    try:
        build_pdf(
            md_text=md_text,
            output_pdf=pdf_path,
            plot_paths=plot_paths,
            title="Балансировка задач: CPM vs GA vs SURROGATE",
        )
        print(f"[OK] PDF сохранён: {pdf_path}")
    except Exception as e:
        print(f"[WARN] Не удалось собрать PDF: {e}")

    t = artifacts["times"]
    ms = artifacts["makespans"]
    print("\n[Сводка]")
    print(f"  CPM:        makespan = {ms['cpm']},        time = {t['cpm'] * 1000:.3f} ms")
    print(f"  GA:         makespan = {ms['ga']},         time = {t['ga'] * 1000:.3f} ms")
    print(f"  SURROGATE:  makespan = {ms['surrogate']},  time = {t['surrogate'] * 1000:.3f} ms")
    print(f"  LB: {artifacts['LB']}")

    # --- Демонстрация разных делегатов ---
    problem = Problem(weights=np.asarray(tasks, dtype=float), n_processors=n)

    err1 = make_softmax_max_error(epsilon=4.0, W=W, n=n)
    x1, _ = solve(problem, err1, lr=0.05, iterations=400, seed=42)
    sched1 = discretize(x1, tasks, n)
    print(f"[OK] softmax(L):   makespan = {sched1.makespan}, loads = {sched1.loads}")

    err2 = make_softmax_squared_error(epsilon=4.0, W=W, n=n)
    x2, _ = solve(problem, err2, lr=0.05, iterations=400, seed=42)
    sched2 = discretize(x2, tasks, n)
    print(f"[OK] softmax(L^2): makespan = {sched2.makespan}, loads = {sched2.loads}")

    sched_ga_demo, hist_ga = genetic_schedule(
        tasks, n, population_size=80, generations=200, seed=42
    )
    print(f"[OK] GA:           makespan = {sched_ga_demo.makespan}, "
          f"loads = {sched_ga_demo.loads}, "
          f"history[0] = {int(hist_ga[0])}, history[-1] = {int(hist_ga[-1])}")

    def my_err(x: np.ndarray, w: np.ndarray) -> np.ndarray:
        loads = x.T @ w
        e = np.exp(-loads / 30.0)
        return e / e.sum()

    x3, _ = solve(problem, my_err, lr=0.05, iterations=400)
    sched3 = discretize(x3, tasks, n)
    print(f"[OK] custom:       makespan = {sched3.makespan}, loads = {sched3.loads}")
