"""
Rôles applicatifs (authentification native Django, conception §2.1 « Sécurité »).

- Administrateur : tous les droits sur les 5 tables + configuration des seuils
  + accès à l'interface /admin (is_staff à cocher sur l'utilisateur).
- Agriculteur    : consultation, pilotage des pompes (AUTO/MANUAL, ON/OFF)
  et résolution des alertes ; pas de modification des seuils.
"""

ADMIN_GROUP = "Administrateur"
FARMER_GROUP = "Agriculteur"

MODELS = ["zone", "sensorreading", "irrigationevent", "alert", "device"]

FARMER_PERMS = [f"view_{m}" for m in MODELS] + ["control_zone", "change_alert"]


def ensure_roles(sender=None, **kwargs):
    """Crée/met à jour les groupes (appelé après chaque migrate)."""
    from django.contrib.auth.models import Group, Permission

    perms = Permission.objects.filter(content_type__app_label="irrigation")
    if not perms.exists():          # permissions pas encore créées
        return

    admin, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
    admin.permissions.set(perms)

    farmer, _ = Group.objects.get_or_create(name=FARMER_GROUP)
    farmer.permissions.set(perms.filter(codename__in=FARMER_PERMS))
