#!/usr/bin/env bash
# Render - étape de build : dépendances + fichiers statiques.
set -o errexit
pip install --upgrade pip
pip install -r requirements.txt
python django_app/manage.py collectstatic --noinput
