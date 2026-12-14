"""Бейджи волонтёра. Считаются на лету из часов и отзывов — отдельной таблицы не нужно.

Названия на фронтенде берутся по коду (code), чтобы их можно было перевести.
"""

from decimal import Decimal

from . import services

# (код, что считаем, сколько нужно)
BADGES = [
    ("first_task", "tasks", 1),
    ("tasks_5", "tasks", 5),
    ("tasks_10", "tasks", 10),
    ("hours_10", "hours", 10),
    ("hours_25", "hours", 25),
    ("hours_50", "hours", 50),
    ("hours_100", "hours", 100),
    ("top_rated", "rating", 3),  # средняя оценка от 4.5 и минимум 3 отзыва
]


def badges_for(volunteer):
    stats = services.volunteer_stats(volunteer)
    rating = services.rating_of(volunteer)
    current = {
        "tasks": stats["tasks_done"],
        "hours": stats["hours"],
        "rating": rating["count"] if (rating["avg"] or 0) >= 4.5 else 0,
    }
    result = []
    for code, kind, goal in BADGES:
        value = current[kind]
        result.append({
            "code": code,
            "kind": kind,
            "goal": goal,
            "progress": float(min(Decimal(value), Decimal(goal))),
            "earned": value >= goal,
        })
    return result
