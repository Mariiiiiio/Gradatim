from functools import lru_cache

from django.conf import settings

from core import domain as domain_module


@lru_cache(maxsize=1)
def get_domain() -> domain_module.Domain:
    return domain_module.load(settings.GRADATIM_DOMAIN)


def category_label(key: str, lang: str = "en") -> str:
    cat = get_domain().by_key.get(key)
    if cat is None:
        return key
    return cat.label.get(lang) or cat.label.get("en") or next(iter(cat.label.values()), key)
