"""Загрузка фото объекта: проверка, сжатие и сохранение."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Task, TaskPhoto
from .services import ServiceError

MAX_PHOTOS = 6  # не больше фото на одну задачу
MAX_UPLOAD_MB = 10  # размер исходного файла
MAX_SIDE = 1600  # длинная сторона после сжатия, px
JPEG_QUALITY = 82


def compress(file):
    """Открывает картинку, поворачивает по EXIF, уменьшает и возвращает (байты JPEG, ширина, высота)."""
    if file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ServiceError(f"Файл больше {MAX_UPLOAD_MB} МБ.")
    try:
        img = Image.open(file)
        img = ImageOps.exif_transpose(img)  # фото с телефона иначе бывают «на боку»
    except (UnidentifiedImageError, OSError):
        raise ServiceError("Это не картинка. Подойдут JPG, PNG или WEBP.")
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = BytesIO()
    img.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue(), img.width, img.height


def add_photo(task: Task, file) -> TaskPhoto:
    if task.photos.count() >= MAX_PHOTOS:
        raise ServiceError(f"У задачи уже {MAX_PHOTOS} фото — удалите лишнее.")
    data, width, height = compress(file)
    return TaskPhoto.objects.create(task=task, data=data, width=width, height=height)
