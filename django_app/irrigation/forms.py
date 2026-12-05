"""Formulaires MVT de l'écran Configuration."""

from django import forms
from django.forms import modelformset_factory

from .models import Zone


class ZoneConfigForm(forms.ModelForm):
    class Meta:
        model = Zone
        fields = ["crop_name", "min_threshold", "target_threshold", "flow_rate", "max_duration"]
        widgets = {
            "crop_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "min_threshold": forms.NumberInput(attrs={"class": "form-control form-control-sm",
                                                      "step": "0.5", "min": 0, "max": 100}),
            "target_threshold": forms.NumberInput(attrs={"class": "form-control form-control-sm",
                                                         "step": "0.5", "min": 0, "max": 100}),
            "flow_rate": forms.NumberInput(attrs={"class": "form-control form-control-sm",
                                                  "step": "0.1", "min": 0.1, "max": 100}),
            "max_duration": forms.NumberInput(attrs={"class": "form-control form-control-sm",
                                                     "step": "1", "min": 1, "max": 240}),
        }


ZoneConfigFormSet = modelformset_factory(Zone, form=ZoneConfigForm, extra=0,
                                         can_delete=False, edit_only=True)
