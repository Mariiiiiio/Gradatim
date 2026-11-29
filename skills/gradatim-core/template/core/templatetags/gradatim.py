from django import template

from core.registry import category_label

register = template.Library()


@register.filter
def cat(key):
    return category_label(key)
