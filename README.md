# HelpHub: платформа для поиска волонтёров и помощи НКО

Сейчас готово (этапы 1–6 плана + REST API): проект, подключение к PostgreSQL, регистрация с выбором роли (волонтёр / НКО), вход, выход, админ-панель, задачи (НКО создаёт, все видят список с фильтром по городу и дате), отклики (волонтёр откликается и может отменить, НКО подтверждает или отклоняет), часы (после задачи НКО отмечает, кто пришёл и сколько часов отработал; у волонтёра страница «Мои часы» с итогом), напоминания на почту за 24 часа до задачи, REST API со Swagger для отдельного фронтенда.

## Что нужно установить заранее
1. Python 3.12 или новее
2. PostgreSQL (на Windows: установщик с postgresql.org, запомни пароль для пользователя `postgres`)
3. Git

## Запуск по шагам

### 1. Создай базу данных
Открой терминал и зайди в PostgreSQL:

    psql -U postgres

Внутри выполни (пароль придумай свой и потом впиши его в `.env`):

    CREATE USER helphub WITH PASSWORD 'твой_пароль';
    CREATE DATABASE helphub OWNER helphub;
    \q

### 2. Подготовь проект

    cd helphub
    python -m venv venv

Включи виртуальное окружение:
- Windows: `venv\Scripts\activate`
- Mac / Linux: `source venv/bin/activate`

Дальше:

    pip install -r requirements.txt

### 3. Настрой .env
Скопируй `.env.example` в `.env` (Windows: `copy .env.example .env`, Mac/Linux: `cp .env.example .env`) и открой его:
- `DB_PASSWORD` впиши тот же пароль, что создал в шаге 1
- `SECRET_KEY` сгенерируй командой:

      python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"

- `TIME_ZONE` поставь свой, например `Europe/Moscow` (нужно для напоминаний)

### 4. Создай таблицы в базе
Миграции уже лежат в репозитории, поэтому достаточно одной команды:

    python manage.py migrate

### 5. Создай админа и запусти сайт

    python manage.py createsuperuser
    python manage.py runserver

Открой http://127.0.0.1:8000 — должна быть главная страница.

## Как проверить, что всё работает
1. Нажми «Регистрация», создай аккаунт волонтёра. Тебя должно сразу залогинить.
2. Нажми «Выйти», потом «Войти» с теми же данными.
3. Зайди на http://127.0.0.1:8000/admin (логин суперпользователя) → «Пользователи»: там твой аккаунт с ролью.
4. Зарегистрируй второй аккаунт с ролью «НКО» → «Создать задачу» → заполни форму. Задача появится в «Задачи» и «Мои задачи».
5. Выйди и открой «Задачи»: список виден и без входа, а кнопки «Создать задачу» нет. Волонтёр тоже не может создать задачу.
6. Войди волонтёром → открой задачу → «Откликнуться». Отклик появится в «Мои отклики» со статусом «Ждёт ответа». Повторно откликнуться нельзя.
7. Войди как НКО → открой задачу → внизу блок «Отклики» → «Подтвердить» или «Отклонить». В «Мои задачи» видно, сколько новых откликов.
8. Когда время задачи наступило, НКО в карточке задачи у подтверждённого волонтёра ставит «пришёл» и число часов → «Сохранить». (Для проверки можно в админке поменять задаче дату на вчерашнюю.)
9. Войди волонтёром → «Мои часы»: там итог и список задач.
10. Проверь в базе: `psql -U helphub -d helphub` → `\dt` покажет таблицы, `SELECT username, role FROM accounts_user;` покажет пользователей.

## Что за файл что делает
| Файл / папка | Зачем |
|---|---|
| `manage.py` | команды проекта (запуск сервера, миграции) |
| `config/settings.py` | настройки: база PostgreSQL, язык, наша модель пользователя |
| `config/urls.py` | какие адреса есть на сайте |
| `accounts/models.py` | модель пользователя (роль, город, телефон) |
| `accounts/forms.py` | форма регистрации и входа |
| `accounts/views.py` | логика регистрации |
| `accounts/admin.py` | как пользователи выглядят в админ-панели |
| `tasks/models.py` | модели задачи (Task), отклика (TaskResponse: ждёт / подтверждён / отклонён / отменён) и часов (VolunteerHours: пришёл или нет, сколько часов) |
| `tasks/forms.py` | форма задачи (дата не в прошлом) и форма часов (пришёл → от 0 до 24 ч, не пришёл → 0) |
| `tasks/views.py` | список задач с фильтрами, карточка задачи, создание (только НКО), «Мои задачи», отклики, часы |
| `tasks/services.py` | правила откликов, часов и напоминаний (общие для сайта и API) |
| `tasks/management/commands/send_reminders.py` | команда `send_reminders` |
| `templates/emails/reminder.txt` | текст письма-напоминания |
| `tasks/tests.py` | автотесты для задач |
| `api/` | REST API: `serializers.py` (JSON ↔ модели), `views.py` (эндпоинты), `permissions.py` (кто что может), `urls.py`, `tests.py` |
| `templates/` | HTML-страницы (base.html это общий каркас) |
| `.env` | секреты (пароль БД). В GitHub НЕ попадает |

## Сохрани в GitHub

    git init
    git add .
    git commit -m "Начало проекта: Django + PostgreSQL, регистрация"

(Создай пустой репозиторий на github.com и выполни команды, которые он покажет.)

## Адреса задач
| Адрес | Что там |
|---|---|
| `/tasks/` | список открытых задач, фильтры `?city=Бишкек&date=2026-12-20` |
| `/tasks/new/` | создать задачу (только НКО) |
| `/tasks/my/` | мои задачи (только НКО) |
| `/tasks/<id>/` | карточка задачи: волонтёр откликается, НКО-автор видит отклики |
| `/tasks/responses/` | мои отклики (только волонтёр) |
| `/tasks/hours/` | мои часы: итого и список задач (только волонтёр) |

## REST API (для отдельного фронтенда)

Бэкенд отдаёт REST API на Django REST Framework. Документация и «песочница» для запросов:

- **Swagger:** http://127.0.0.1:8000/api/docs/
- ReDoc: http://127.0.0.1:8000/api/redoc/
- схема OpenAPI (для генерации клиента на фронте): http://127.0.0.1:8000/api/schema/

**Как войти в Swagger:** `POST /api/auth/login/` с username и password → скопируй `access` → кнопка **Authorize** сверху → вставь токен (без слова Bearer).

Фронтенд шлёт токен в заголовке `Authorization: Bearer <access>`. Access живёт 1 час, refresh 7 дней (`POST /api/auth/refresh/`).

| Метод и адрес | Кто | Что делает |
|---|---|---|
| `POST /api/auth/register/` | все | регистрация (role: `volunteer` или `ngo`) |
| `POST /api/auth/login/` | все | вход, выдаёт `access` и `refresh` |
| `POST /api/auth/refresh/` | все | новый `access` по `refresh` |
| `GET / PATCH /api/auth/me/` | вошедший | мой профиль (роль менять нельзя) |
| `GET /api/tasks/?city=&date=` | все | открытые задачи, фильтры по городу и дате |
| `GET /api/tasks/{id}/` | все | одна задача |
| `POST /api/tasks/` | НКО | создать задачу |
| `PATCH / DELETE /api/tasks/{id}/` | НКО-автор | изменить (например `status: closed`) / удалить |
| `GET /api/tasks/my/` | НКО | мои задачи + число новых откликов |
| `POST /api/tasks/{id}/respond/` | волонтёр | откликнуться |
| `GET /api/tasks/{id}/responses/` | НКО-автор | отклики на задачу |
| `POST /api/tasks/{id}/photos/` | НКО-автор | фото объекта (multipart, поле `image`; до 6 фото, до 10 МБ) |
| `GET /api/photos/{id}.jpg` | все | сама картинка (сжатый JPEG) |
| `DELETE /api/photos/{id}/` | НКО-автор | удалить фото |
| `GET /api/responses/` | вошедший | волонтёр — свои отклики, НКО — отклики на свои задачи |
| `POST /api/responses/{id}/cancel/` | волонтёр | отменить свой отклик |
| `POST /api/responses/{id}/confirm/` | НКО-автор | подтвердить |
| `POST /api/responses/{id}/reject/` | НКО-автор | отклонить |
| `POST /api/responses/{id}/hours/` | НКО-автор | часы: `{"attended": true, "hours": 3.5}` |
| `GET /api/hours/` | волонтёр | мои часы: `total` и список |

У каждой задачи в ответе есть `photos: [{id, url, width, height}]`. Фото сжимаются до 1600 px и хранятся прямо в базе: на бесплатном Render файлы на диске стираются при перезапуске.

Если правило не разрешает действие (второй отклик, лимит волонтёров, часы до начала задачи), API отвечает `400` с текстом в поле `detail`.

Разрешённые адреса фронтенда (CORS) задаются в `.env`: `CORS_ALLOWED_ORIGINS=http://localhost:5173`.

## Напоминания на почту (этап 6)

Команда находит подтверждённых волонтёров, чья задача начнётся в ближайшие 24 часа, и шлёт им письмо (один раз на отклик; если НКО перенесла задачу — придёт новое):

    python manage.py send_reminders            # отправить
    python manage.py send_reminders --dry-run  # только показать, кому уйдут письма

Пока в `.env` нет настроек почты, письма печатаются прямо в терминал — так удобно проверять.

**Подключить Gmail:**
1. В Google-аккаунте включи двухэтапную проверку.
2. Google-аккаунт → «Безопасность» → «Пароли приложений» → создай пароль для HelpHub.
3. В `.env` раскомментируй и заполни строки из раздела «Почта» файла `.env.example` (в `EMAIL_HOST_PASSWORD` — этот пароль приложения, не обычный пароль от почты).

**Запуск раз в час.** На PythonAnywhere: вкладка Tasks → Hourly → команда
`cd ~/HelpHub && venv/bin/python manage.py send_reminders`.
На своём Маке/Linux можно через cron (`crontab -e`):

    0 * * * * cd ~/Desktop/HelpHub && venv/bin/python manage.py send_reminders >> reminders.log 2>&1

## Деплой на Render

В репозитории лежат `render.yaml` (сайт + база PostgreSQL), `build.sh` (зависимости и статика), `start.sh` (миграции, админ, запуск gunicorn) и `.python-version`.

1. render.com → **New → Blueprint** → выбрать этот репозиторий → Apply.
2. Render попросит значения переменных: `CORS_ALLOWED_ORIGINS` (адрес фронтенда на Vercel, без `/` в конце), `DJANGO_SUPERUSER_*` (логин, почта и пароль админа), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.
3. После сборки API доступно на `https://<имя>.onrender.com/api/`, Swagger — `/api/docs/`, админка — `/admin/`.

На бесплатном тарифе сайт засыпает через 15 минут без запросов: первый запрос после сна идёт около минуты. Бесплатная база Render живёт 30 дней.

**Напоминания по расписанию.** Cron у Render платный, поэтому `send_reminders` раз в час запускает GitHub Actions (`.github/workflows/reminders.yml`). В репозитории на GitHub: Settings → Secrets and variables → Actions → добавить `DATABASE_URL` (External Database URL с Render), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`. Проверить вручную: вкладка Actions → «Напоминания волонтёрам» → Run workflow.

## Тесты

    python manage.py test

(Нужен запущенный PostgreSQL: Django создаст временную базу `test_helphub`, поэтому пользователю `helphub` нужно право на создание баз: `ALTER USER helphub CREATEDB;`.)
