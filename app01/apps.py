from django.apps import AppConfig


class App01Config(AppConfig):
    name = 'app01'

    def ready(self):
        from app01 import signals  # noqa: F401
