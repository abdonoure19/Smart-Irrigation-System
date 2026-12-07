"""
Gestion des utilisateurs (écran réservé à l'Administrateur).

Création des comptes avec choix du rôle (Administrateur / Agriculteur),
modification du rôle, activation / désactivation et réinitialisation du
mot de passe. Un compte n'est jamais supprimé : il est désactivé, ce qui
conserve l'auteur des commandes et des résolutions d'alertes.
"""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .roles import ADMIN_GROUP, FARMER_GROUP

ROLE_CHOICES = [
    (FARMER_GROUP, "Agriculteur"),
    (ADMIN_GROUP, "Administrateur"),
]


def can_manage_users(user):
    return user.is_superuser or user.has_perm("irrigation.configure_zone")


def role_of(user):
    if user.is_superuser:
        return "Superutilisateur"
    names = {g.name for g in user.groups.all()}
    if ADMIN_GROUP in names:
        return ADMIN_GROUP
    if FARMER_GROUP in names:
        return FARMER_GROUP
    return ""


def set_role(user, role):
    user.groups.set([Group.objects.get(name=role)])


class _PasswordMixin:
    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 or p2:
            if p1 != p2:
                self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
            else:
                try:
                    validate_password(p1, user=self.user_for_validation())
                except forms.ValidationError as exc:
                    self.add_error("password1", exc)
        return data


class UserCreateForm(_PasswordMixin, forms.Form):
    username = forms.CharField(label="Identifiant", max_length=150)
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)
    role = forms.ChoiceField(label="Rôle", choices=ROLE_CHOICES, initial=FARMER_GROUP,
                             widget=forms.RadioSelect)
    password1 = forms.CharField(label="Mot de passe", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirmation", widget=forms.PasswordInput)

    def clean_username(self):
        name = self.cleaned_data["username"].strip()
        if not User.username_validator.regex.match(name):
            raise forms.ValidationError("Lettres, chiffres et @ . + - _ uniquement.")
        if User.objects.filter(username__iexact=name).exists():
            raise forms.ValidationError("Cet identifiant est déjà utilisé.")
        return name

    def user_for_validation(self):
        d = self.cleaned_data
        return User(username=d.get("username", ""), first_name=d.get("first_name", ""),
                    last_name=d.get("last_name", ""), email=d.get("email", ""))

    def save(self):
        d = self.cleaned_data
        user = User.objects.create_user(d["username"], email=d["email"], password=d["password1"],
                                        first_name=d["first_name"], last_name=d["last_name"])
        set_role(user, d["role"])
        return user


class UserEditForm(_PasswordMixin, forms.Form):
    first_name = forms.CharField(label="Prénom", max_length=150, required=False)
    last_name = forms.CharField(label="Nom", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)
    role = forms.ChoiceField(label="Rôle", choices=ROLE_CHOICES, widget=forms.RadioSelect)
    is_active = forms.BooleanField(label="Compte actif", required=False)
    password1 = forms.CharField(label="Nouveau mot de passe", widget=forms.PasswordInput, required=False)
    password2 = forms.CharField(label="Confirmation", widget=forms.PasswordInput, required=False)

    def __init__(self, *args, target, actor, **kwargs):
        self.target, self.actor = target, actor
        super().__init__(*args, **kwargs)

    def user_for_validation(self):
        return self.target

    def clean(self):
        data = super().clean()
        if self.target == self.actor:                 # pas d'auto-blocage
            if not data.get("is_active"):
                self.add_error("is_active", "Vous ne pouvez pas désactiver votre propre compte.")
            if data.get("role") != ADMIN_GROUP and not self.actor.is_superuser:
                self.add_error("role", "Vous ne pouvez pas retirer votre propre rôle Administrateur.")
        return data

    def save(self):
        d, u = self.cleaned_data, self.target
        u.first_name, u.last_name, u.email, u.is_active = d["first_name"], d["last_name"], d["email"], d["is_active"]
        if d.get("password1"):
            u.set_password(d["password1"])
        u.save()
        if not u.is_superuser:
            set_role(u, d["role"])
        return u


def _guard(request):
    if not can_manage_users(request.user):
        raise PermissionDenied


def _page(request, create_form=None, edit_form=None, edit_user=None, status=200):
    users = User.objects.prefetch_related("groups").order_by("-is_active", "username")
    rows = [{"u": u, "role": role_of(u)} for u in users]
    return render(request, "irrigation/users.html", {
        "rows": rows,
        "create_form": create_form or UserCreateForm(),
        "edit_form": edit_form or UserEditForm(target=request.user, actor=request.user),
        "edit_user": edit_user,
        "counts": {
            "total": len(rows),
            "admins": sum(r["role"] in (ADMIN_GROUP, "Superutilisateur") for r in rows),
            "farmers": sum(r["role"] == FARMER_GROUP for r in rows),
            "inactive": sum(not r["u"].is_active for r in rows),
        },
    }, status=status)


@login_required
def user_list(request):
    _guard(request)
    return _page(request)


@require_POST
@login_required
def user_create(request):
    _guard(request)
    form = UserCreateForm(request.POST)
    if form.is_valid():
        user = form.save()
        messages.success(request, "Utilisateur « %s » créé avec le rôle %s." % (user.username, form.cleaned_data["role"]))
        return redirect("users")
    messages.error(request, "Création refusée : corrigez les champs indiqués.")
    return _page(request, create_form=form, status=400)


@require_POST
@login_required
def user_edit(request, pk):
    _guard(request)
    target = get_object_or_404(User, pk=pk)
    form = UserEditForm(request.POST, target=target, actor=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Utilisateur « %s » mis à jour." % target.username)
        return redirect("users")
    messages.error(request, "Modification refusée pour « %s »." % target.username)
    return _page(request, edit_form=form, edit_user=target, status=400)
