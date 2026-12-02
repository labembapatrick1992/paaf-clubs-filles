# -*- coding: utf-8 -*-
"""Connexion à la base PAAF S&E (PostgreSQL / Supabase) pour les outils de l'équipe S&E et le calcul automatique.

L'adresse de la base est lue dans la variable d'environnement PAAF_DB_URL, par exemple
  postgresql://postgres.<projet>:<mot de passe>@aws-0-eu-central-1.pooler.supabase.com:5432/postgres
(Supabase : Project Settings › Database › Connection string). Ne jamais écrire ce mot de passe dans un fichier du dépôt.
Bibliothèque requise : psycopg (pip install "psycopg[binary]").
"""
import os, sys

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover
    sys.exit("Bibliothèque manquante : installez-la avec  pip install \"psycopg[binary]\"")

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(RACINE, "outils"))  # scto_vers_tableau.py : logique de calcul du tableau de bord


def connexion(url=None):
    url = url or os.environ.get("PAAF_DB_URL")
    if not url:
        sys.exit("Adresse de la base absente : définissez la variable d'environnement PAAF_DB_URL.")
    return psycopg.connect(url, row_factory=dict_row)


def lire(conn, table, ordre="1"):
    with conn.cursor() as cur:
        cur.execute(f"select * from {table} order by {ordre}")
        return cur.fetchall()
