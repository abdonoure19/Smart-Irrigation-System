from django.apps import AppConfig
from django.db.models.signals import post_migrate


class IrrigationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "irrigation"
    verbose_name = "Smart Irrigation"

    def ready(self):
        from .roles import ensure_roles
        post_migrate.connect(ensure_roles, sender=self)
