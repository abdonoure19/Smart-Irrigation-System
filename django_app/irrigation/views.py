"""
Vues MVT (pages HTML).

- Dashboard et Gestion des zones : données chargées/actualisées en AJAX
  depuis le web service JSON (/api/...), sans rechargement de page.
- Historique : graphiques Chart.js alimentés par /api/readings/series,
  /api/statistics et /api/irrigations.
- Configuration : formulaires Django classiques (POST + CSRF + validation).
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import ZoneConfigFormSet
from .models import Alert, Zone
from .services import analysis

POLL_SECONDS = 3


def _context(**extra):
    return {"poll_seconds": POLL_SECONDS,
            "command_timeout": settings.IRRIGATION["COMMAND_TIMEOUT_S"], **extra}


@login_required
def dashboard(request):
    """Dashboard principal : KPIs, état des 5 zones, dernières alertes."""
    return render(request, "irrigation/dashboard.html", _context())


@login_required
def zones(request):
    """Gestion des zones : cartes Z01-Z05, AUTO/MANUAL, ON/OFF, arrêt d'urgence."""
    return render(request, "irrigation/zones.html", _context())


@login_required
def history(request):
    """Historique et statistiques (Chart.js)."""
    zone_list = list(Zone.objects.values("code", "crop_name", "min_threshold", "target_threshold"))
    return render(request, "irrigation/history.html", {"zones": zone_list, "zones_data": zone_list})


# =============================================================================
#  Configuration
# =============================================================================
ALERT_FILTERS = {"open": {"is_resolved": False}, "resolved": {"is_resolved": True}, "all": {}}


@login_required
def configuration(request):
    """Seuils, débits, durée max (Administrateur) + résolution des alertes."""
    can_configure = request.user.has_perm("irrigation.configure_zone")
    queryset = Zone.objects.order_by("code")

    if request.method == "POST":
        if not can_configure:
            messages.error(request, "Votre compte ne peut pas modifier la configuration des zones.")
            return redirect("configuration")
        formset = ZoneConfigFormSet(request.POST, queryset=queryset)
        if formset.is_valid():
            changed = [f.instance.code for f in formset.forms if f.has_changed()]
            formset.save()
            if changed:
                messages.success(request, "Configuration enregistrée pour : %s." % ", ".join(changed))
            else:
                messages.info(request, "Aucune modification.")
            return redirect("configuration")
        messages.error(request, "Configuration refusée : corrigez les champs en rouge.")
    else:
        formset = ZoneConfigFormSet(queryset=queryset)

    status = request.GET.get("alerts", "open")
    if status not in ALERT_FILTERS:
        status = "open"
    alerts = (Alert.objects.filter(**ALERT_FILTERS[status])
              .select_related("zone", "device", "resolved_by").order_by("-created_at"))
    page = Paginator(alerts, 20).get_page(request.GET.get("page"))

    return render(request, "irrigation/configuration.html", {
        "formset": formset,
        "can_configure": can_configure,
        "alerts_page": page,
        "alert_status": status,
        "open_count": Alert.objects.filter(is_resolved=False).count(),
        "device": analysis.get_device(),
        "rules": settings.IRRIGATION,
    })


@require_POST
@login_required
@permission_required("irrigation.change_alert", raise_exception=True)
def alert_resolve(request, pk):
    alert = get_object_or_404(Alert, pk=pk)
    if not alert.is_resolved:
        alert.resolve(request.user)
        messages.success(request, "Alerte n°%d résolue." % alert.pk)
    return redirect(request.POST.get("next") or "configuration")


@require_POST
@login_required
@permission_required("irrigation.change_alert", raise_exception=True)
def alerts_resolve_all(request):
    n = Alert.objects.filter(is_resolved=False).update(
        is_resolved=True, resolved_at=timezone.now(), resolved_by=request.user)
    messages.success(request, "%d alerte(s) résolue(s)." % n)
    return redirect("configuration")
