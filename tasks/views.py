from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import TaskForm
from .models import Task


def task_list(request):
    """Список открытых задач. Можно отфильтровать по городу: /tasks/?city=Бишкек"""
    tasks = Task.objects.filter(status=Task.Status.OPEN).select_related("ngo")
    city = request.GET.get("city", "").strip()
    if city:
        tasks = tasks.filter(city__icontains=city)
    return render(request, "tasks/task_list.html", {"tasks": tasks, "city": city})


def task_detail(request, pk):
    task = get_object_or_404(Task.objects.select_related("ngo"), pk=pk)
    return render(request, "tasks/task_detail.html", {"task": task})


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
    tasks = request.user.tasks.all()
    return render(request, "tasks/my_tasks.html", {"tasks": tasks})
