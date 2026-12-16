from django.apps import AppConfig
from iommi.style import (
    Style,
    register_style,
)
from iommi.style_base import base


class ForumConfig(AppConfig):
    name = 'forum'

    def ready(self):
        from iommi import register_search_fields

        from forum.models import Room

        register_search_fields(model=Room, search_fields=['name'], allow_non_unique=True)

        register_style(
            'forum',
            Style(
                base,
                base_template='iommi/base_forum.html',
                Form__attrs__class__form=True,
                Field__attrs__class__field=True,
            )
        )
