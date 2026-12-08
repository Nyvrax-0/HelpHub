from django.core.management.base import BaseCommand

from tasks import services


class Command(BaseCommand):
    help = "Отправляет письма-напоминания волонтёрам, чья задача начнётся в ближайшие 24 часа. Запускать раз в час."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Только показать, кому уйдут письма, не отправляя")

    def handle(self, *args, **options):
        if options["dry_run"]:
            due = list(services.responses_to_remind())
            for r in due:
                self.stdout.write(f"  {r.volunteer.email} — {r.task.title} ({r.task.starts_at:%d.%m.%Y %H:%M})")
            self.stdout.write(f"Будет отправлено писем: {len(due)}")
            return

        sent, failed = services.send_due_reminders()
        self.stdout.write(self.style.SUCCESS(f"Отправлено напоминаний: {sent}"))
        if failed:
            self.stderr.write(self.style.ERROR(f"Не удалось отправить: {failed} (подробности в логе)"))
