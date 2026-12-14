"""Загрузка фото объекта: проверка, сжатие и сохранение."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Task, TaskPhoto
from .services import ServiceError

MAX_PHOTOS = 6  # не больше фото на одну задачу
MAX_UPLOAD_MB = 10  # размер исходного файла
MAX_SIDE = 1600  # длинная сторона после сжатия, px
JPEG_QUALITY = 82


def compress(file, max_side=MAX_SIDE, square=False):
    """Открывает картинку, поворачивает по EXIF, уменьшает и возвращает (байты JPEG, ширина, высота).

    square=True — обрезает по центру в квадрат (для аватара/логотипа).
    """
    if file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ServiceError(f"Файл больше {MAX_UPLOAD_MB} МБ.")
    try:
        img = Image.open(file)
        img = ImageOps.exif_transpose(img)  # фото с телефона иначе бывают «на боку»
    except (UnidentifiedImageError, OSError):
        raise ServiceError("Это не картинка. Подойдут JPG, PNG или WEBP.")
    img = img.convert("RGB")
    if square:
        img = ImageOps.fit(img, (max_side, max_side))
    img.thumbnail((max_side, max_side))
    out = BytesIO()
    img.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue(), img.width, img.height


def add_photo(task: Task, file) -> TaskPhoto:
    if task.photos.count() >= MAX_PHOTOS:
        raise ServiceError(f"У задачи уже {MAX_PHOTOS} фото — удалите лишнее.")
    data, width, height = compress(file)
    return TaskPhoto.objects.create(task=task, data=data, width=width, height=height)


AVATAR_SIDE = 400


def set_avatar(user, file):
    data, _, _ = compress(file, max_side=AVATAR_SIDE, square=True)
    user.avatar = data
    user.avatar_version += 1
    user.save(update_fields=["avatar", "avatar_version"])
    return user


def remove_avatar(user):
    user.avatar = None
    user.avatar_version += 1
    user.save(update_fields=["avatar", "avatar_version"])
    return user
