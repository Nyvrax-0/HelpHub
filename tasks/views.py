from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import services
from .forms import HoursForm, TaskForm
from .models import Task, TaskResponse
from .services import ServiceError
from .translate import fill_translations


def task_list(request):
    """Список открытых задач.

    Фильтры: по городу (/tasks/?city=Бишкек) и по дате (/tasks/?date=2026-12-20).
    """
    tasks = Task.objects.filter(status=Task.Status.OPEN).select_related("ngo")

    city = request.GET.get("city", "").strip()
    if city:
        tasks = tasks.filter(city__icontains=city)

    # дата приходит строкой "ГГГГ-ММ-ДД"; кривую дату (например 2026-13-45) просто игнорируем
    try:
        date = parse_date(request.GET.get("date", "").strip())
    except ValueError:
        date = None
    if date:
        tasks = tasks.filter(starts_at__date=date)

    return render(request, "tasks/task_list.html", {"tasks": tasks, "city": city, "date": date})


def task_detail(request, pk):
    task = get_object_or_404(Task.objects.select_related("ngo"), pk=pk)
    context = {"task": task}
    user = request.user
    if user.is_authenticated:
        if user.is_volunteer:
            # отклик текущего волонтёра на эту задачу (или None)
            context["my_response"] = task.responses.filter(volunteer=user).first()
        elif user == task.ngo:
            # автор-НКО видит все отклики, кроме отменённых волонтёрами
            context["responses"] = (
                task.responses.exclude(status=TaskResponse.Status.CANCELLED).select_related("volunteer", "hours")
            )
            # часы можно отмечать, когда задача уже началась
            context["can_mark_hours"] = task.starts_at <= timezone.now()
    return render(request, "tasks/task_detail.html", context)


@login_required
def task_create(request):
    # создавать задачи могут только НКО
    if not request.user.is_ngo:
        messages.error(request, "Создавать задачи могут только НКО.")
        return redirect("task_list")

    if request.method == "POST":
        form = TaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.ngo = request.user  # автор задачи: текущий пользователь
            task.save()
            fill_translations(task)  # кыргызский и английский — автопереводом
            messages.success(request, "Задача опубликована!")
            return redirect(task)
    else:
        form = TaskForm(initial={"city": request.user.city})

    return render(request, "tasks/task_form.html", {"form": form})


@login_required
def my_tasks(request):
    """Задачи, которые создала текущая НКО (и открытые, и закрытые)."""
    if not request.user.is_ngo:
        return redirect("task_list")
    # сразу считаем, сколько откликов ждут ответа и сколько подтверждено
    tasks = request.user.tasks.annotate(
        pending_count=Count("responses", filter=Q(responses__status=TaskResponse.Status.PENDING)),
        confirmed=Count("responses", filter=Q(responses__status=TaskResponse.Status.CONFIRMED)),
    )
    return render(request, "tasks/my_tasks.html", {"tasks": tasks})


# ---------- Отклики (этап 4) ----------


@login_required
@require_POST
def respond(request, pk):
    """Волонтёр нажал «Откликнуться»."""
    task = get_object_or_404(Task, pk=pk)
    try:
        services.respond(task, request.user)
        messages.success(request, "Вы откликнулись! НКО скоро ответит.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect(task)


@login_required
@require_POST
def cancel_response(request, pk):
    """Волонтёр отменяет свой отклик. pk здесь — id отклика."""
    response = get_object_or_404(TaskResponse, pk=pk, volunteer=request.user)
    try:
        services.cancel(response)
        messages.success(request, "Отклик отменён.")
    except ServiceError as e:
        messages.error(request, str(e))
    # вернуться туда, откуда нажали (только на наш же сайт, чужие адреса игнорируем)
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(response.task)


@login_required
@require_POST
def confirm_response(request, pk):
    """НКО подтверждает волонтёра. Только автор задачи."""
    response = get_object_or_404(TaskResponse.objects.select_related("task"), pk=pk, task__ngo=request.user)
    try:
        services.confirm(response)
        messages.success(request, f"Волонтёр {response.volunteer} подтверждён.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect(response.task)


@login_required
@require_POST
def reject_response(request, pk):
    """НКО отклоняет волонтёра. Только автор задачи."""
    response = get_object_or_404(TaskResponse.objects.select_related("task"), pk=pk, task__ngo=request.user)
    try:
        services.reject(response)
        messages.success(request, f"Отклик волонтёра {response.volunteer} отклонён.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect(response.task)


@login_required
def my_responses(request):
    """Страница волонтёра: все его отклики."""
    if not request.user.is_volunteer:
        return redirect("task_list")
    responses = request.user.task_responses.select_related("task", "task__ngo").order_by("task__starts_at")
    return render(request, "tasks/my_responses.html", {"responses": responses})


# ---------- Часы (этап 5) ----------


@login_required
@require_POST
def set_hours(request, pk):
    """НКО отмечает часы подтверждённого волонтёра. pk — id отклика."""
    response = get_object_or_404(
        TaskResponse.objects.select_related("task", "volunteer"),
        pk=pk,
        task__ngo=request.user,  # только автор задачи
    )
    form = HoursForm(request.POST)
    if not form.is_valid():
        messages.error(request, "; ".join(e for errs in form.errors.values() for e in errs))
        return redirect(response.task)
    try:
        services.set_hours(response, form.cleaned_data["attended"], form.cleaned_data["hours"])
        messages.success(request, f"Часы волонтёра {response.volunteer} сохранены.")
    except ServiceError as e:
        messages.error(request, str(e))
    return redirect(response.task)


@login_required
def my_hours(request):
    """Страница волонтёра «Мои часы»: итого и список задач."""
    if not request.user.is_volunteer:
        return redirect("task_list")
    records = services.hours_of(request.user)
    return render(request, "tasks/my_hours.html", {"records": records, "total": services.total_hours(records)})
