"""Рейтинг волонтёров: у кого больше часов.

Считается на лету из отмеченных НКО часов. Период «месяц» — по дате начала задачи,
а не по дню, когда НКО поставила часы.
"""

from django.db.models import Avg, Count, Sum
from django.utils import timezone

from accounts.models import User

from .models import Review, TaskResponse, VolunteerHours

TOP = 50
PERIODS = ("month", "all")


def _totals(period):
    """[{volunteer, hours, tasks}] от большего к меньшему; без часов в рейтинг не попадают."""
    records = VolunteerHours.objects.filter(
        attended=True,
        hours__gt=0,
        response__status=TaskResponse.Status.CONFIRMED,
        response__volunteer__is_active=True,
    )
    if period == "month":
        start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        records = records.filter(response__task__starts_at__gte=start)
    return (
        records.values("response__volunteer")
        .annotate(total=Sum("hours"), tasks=Count("id"))
        .order_by("-total", "-tasks", "response__volunteer__username")
    )


def leaderboard(period="all", me=None):
    """Топ волонтёров и место me (даже если он ниже топа)."""
    rows = []
    for index, row in enumerate(_totals(period), start=1):
        previous = rows[-1] if rows else None
        # одинаковые часы и число задач — одно место на двоих: 1, 2, 2, 4
        tie = previous and (previous["hours"], previous["tasks_done"]) == (row["total"], row["tasks"])
        rows.append({
            "place": previous["place"] if tie else index,
            "volunteer_id": row["response__volunteer"],
            "hours": row["total"],
            "tasks_done": row["tasks"],
        })
    top = rows[:TOP]
    mine = next((r for r in rows if me is not None and r["volunteer_id"] == me.pk), None)

    ids = {r["volunteer_id"] for r in top + ([mine] if mine else [])}
    users = User.objects.in_bulk(ids)
    ratings = {
        r["target"]: {"avg": round(float(r["avg"]), 1), "count": r["count"]}
        for r in Review.objects.filter(target__in=ids).order_by().values("target").annotate(avg=Avg("rating"), count=Count("id"))
    }

    def full(row):
        pk = row["volunteer_id"]
        return {**row, "volunteer": users[pk], "rating": ratings.get(pk, {"avg": None, "count": 0})}

    return {"period": period, "total": len(rows), "results": [full(r) for r in top], "me": full(mine) if mine else None}
