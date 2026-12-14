"""Автоперевод задач на кыргызский и английский.

НКО пишет задачу по-русски, а пустые поля title_ky/description_ky/title_en/description_en
заполняются сами через бесплатный переводчик MyMemory (без ключа). Если НКО вписала свой перевод —
его не трогаем. Если переводчик недоступен — задача сохраняется как есть, на сайте покажется русский текст.
"""

import json
import logging
import re
import sys
import urllib.parse
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)

LANGS = ("ky", "en")
FIELDS = ("title", "description")
API_URL = "https://api.mymemory.translated.net/get"
CHUNK = 450  # MyMemory принимает до 500 символов за запрос


def enabled():
    # в тестах в сеть не ходим
    return getattr(settings, "AUTO_TRANSLATE", True) and "test" not in sys.argv


def _chunks(text):
    """Режем длинный текст по абзацам и предложениям, чтобы куски были не длиннее CHUNK."""
    parts = []
    for paragraph in text.split("\n"):
        current = ""
        for sentence in re.split(r"(?<=[.!?…])\s+", paragraph):
            while len(sentence) > CHUNK:  # очень длинное предложение режем как есть
                parts.append((current + " " + sentence[:CHUNK]).strip() if current else sentence[:CHUNK])
                current, sentence = "", sentence[CHUNK:]
            if len(current) + len(sentence) + 1 > CHUNK:
                parts.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}".strip()
        parts.append(current)
        parts.append("\n")
    return parts[:-1]


def _call(text, lang):
    query = urllib.parse.urlencode({"q": text, "langpair": f"ru|{lang}"})
    request = urllib.request.Request(f"{API_URL}?{query}", headers={"User-Agent": "HelpHub/1.0"})
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.load(response)
    result = (data.get("responseData") or {}).get("translatedText") or ""
    if data.get("responseStatus") != 200 or "MYMEMORY WARNING" in result:
        raise RuntimeError(result or "translation failed")
    return result


def translate_text(text, lang):
    """Перевод с русского на lang. Пустая строка — если перевести не вышло."""
    text = (text or "").strip()
    if not text or not enabled():
        return ""
    try:
        out = []
        for part in _chunks(text):
            out.append(part if part in ("", "\n") else _call(part, lang))
        return re.sub(r" *\n *", "\n", " ".join(out)).strip()
    except Exception as error:  # сеть, лимит, неожиданный ответ — просто без перевода
        log.warning("auto-translate to %s failed: %s", lang, error)
        return ""


def fill_translations(task, retranslate=(), keep=()):
    """Заполнить пустые переводы задачи.

    retranslate — русские поля, которые изменились: их переводы делаем заново.
    keep — поля переводов, которые человек прислал сам: их не трогаем.
    """
    changed = []
    for field in FIELDS:
        for lang in LANGS:
            target = f"{field}_{lang}"
            if target in keep or (getattr(task, target) and field not in retranslate):
                continue
            translated = translate_text(getattr(task, field), lang)
            if translated:
                setattr(task, target, translated[: task._meta.get_field(target).max_length or None])
                changed.append(target)
    if changed:
        task.save(update_fields=changed)
    return changed
