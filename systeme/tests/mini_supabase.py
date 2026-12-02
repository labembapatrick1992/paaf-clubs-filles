# -*- coding: utf-8 -*-
"""
POUR LES TESTS SEULEMENT : petit serveur qui imite les échanges de Supabase utilisés par l'application de saisie
(connexion par mot de passe, lecture, ajout et modification de lignes), au-dessus d'une vraie base PostgreSQL.
Chaque requête s'exécute avec le rôle « authenticated » et l'identité du compte, comme chez Supabase : les règles
d'accès de systeme/db/02_securite.sql s'appliquent donc pour de vrai. Jetons NON signés : jamais en production.

  PAAF_DB_URL=… python mini_supabase.py 54400 comptes.json
comptes.json : {"ani-0104@paaf.local": {"mot_de_passe": "…", "user_id": "uuid"}, …}
"""
import base64, json, re, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DB, COMPTES = None, {}
TYPES = {}  # table -> {colonne: type sql}


def types(conn, table):
    if table not in TYPES:
        with conn.cursor() as cur:
            cur.execute("""select column_name, case when data_type = 'ARRAY' then udt_name::regtype::text else data_type end t
                           from information_schema.columns where table_schema = 'public' and table_name = %s""", (table,))
            TYPES[table] = {r["column_name"]: r["t"] for r in cur.fetchall()}
    return TYPES[table]


def jeton(user_id):
    return base64.urlsafe_b64encode(json.dumps({"sub": user_id}).encode()).decode()


class Gestion(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def envoyer(self, code, corps=None):
        brut = b"" if corps is None else json.dumps(corps, default=str).encode()
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "apikey, authorization, content-type, prefer")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(brut)

    def do_OPTIONS(self):
        self.envoyer(204)

    def corps(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"null")

    def identite(self):
        a = self.headers.get("Authorization", "")
        try:
            return json.loads(base64.urlsafe_b64decode(a.split(" ", 1)[1]))["sub"]
        except Exception:
            return None

    def executer(self, sql, params, table=None):
        sub = self.identite()
        with psycopg.connect(DB, row_factory=dict_row, autocommit=False) as conn:
            with conn.cursor() as cur:
                cur.execute("set local role authenticated" if sub else "set local role anon")
                cur.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": sub}),))
                cur.execute(sql, params)
                lignes = cur.fetchall() if cur.description else []
            conn.commit()
        return lignes

    def erreur(self, e):
        code = getattr(e, "sqlstate", None) or ""
        statut = 403 if code in ("42501",) else 409 if code == "23505" else 400
        self.envoyer(statut, {"code": code, "message": str(e).split("\n")[0]})

    def filtres(self, q, cols):
        clauses, params = [], []
        for k, v in q.items():
            if k in ("select", "order", "limit", "on_conflict") or k not in cols:
                continue
            op, _, val = v[0].partition(".")
            if op == "eq":
                clauses.append(f"{k} = %s::{cols[k]}"); params.append(val)
            elif op == "in":
                vals = val.strip("()").split(",")
                clauses.append(f"{k} = any(%s::{cols[k]}[])"); params.append(vals)
            elif op == "gte":
                clauses.append(f"{k} >= %s::{cols[k]}"); params.append(val)
        return (" where " + " and ".join(clauses)) if clauses else "", params

    def route(self):
        u = urllib.parse.urlparse(self.path)
        return u.path, urllib.parse.parse_qs(u.query)

    def do_POST(self):
        chemin, q = self.route()
        if chemin == "/auth/v1/token":
            b = self.corps() or {}
            if q.get("grant_type") == ["refresh_token"]:
                uid = (b.get("refresh_token") or "").replace("r-", "")
                return self.envoyer(200, {"access_token": jeton(uid), "refresh_token": "r-" + uid, "expires_in": 3600, "user": {"id": uid}})
            c = COMPTES.get((b.get("email") or "").lower())
            if not c or c["mot_de_passe"] != b.get("password"):
                return self.envoyer(400, {"error": "invalid_grant", "error_description": "Invalid login credentials"})
            return self.envoyer(200, {"access_token": jeton(c["user_id"]), "refresh_token": "r-" + c["user_id"], "expires_in": 3600,
                                      "user": {"id": c["user_id"]}})
        m = re.match(r"^/rest/v1/(\w+)$", chemin)
        if not m:
            return self.envoyer(404, {"message": "inconnu"})
        table = m.group(1)
        with psycopg.connect(DB, row_factory=dict_row) as c0:
            cols = types(c0, table)
        lignes = self.corps()
        lignes = lignes if isinstance(lignes, list) else [lignes]
        ignorer = "ignore-duplicates" in (self.headers.get("Prefer") or "")
        cible = (q.get("on_conflict") or ["id"])[0]
        try:
            for l in lignes:
                ks = [k for k in l if k in cols]
                vals = [Jsonb(l[k]) if cols[k] == "jsonb" else l[k] for k in ks]
                sql = (f"insert into {table} ({', '.join(ks)}) values ({', '.join(f'%s::{cols[k]}' for k in ks)})"
                       + (f" on conflict ({cible}) do nothing" if ignorer else ""))
                self.executer(sql, vals)
        except psycopg.Error as e:
            return self.erreur(e)
        self.envoyer(201, None)

    def do_PATCH(self):
        chemin, q = self.route()
        table = re.match(r"^/rest/v1/(\w+)$", chemin).group(1)
        with psycopg.connect(DB, row_factory=dict_row) as c0:
            cols = types(c0, table)
        b = self.corps()
        ks = [k for k in b if k in cols]
        where, params = self.filtres(q, cols)
        try:
            self.executer(f"update {table} set {', '.join(f'{k} = %s::{cols[k]}' for k in ks)}{where}",
                          [Jsonb(b[k]) if cols[k] == "jsonb" else b[k] for k in ks] + params)
        except psycopg.Error as e:
            return self.erreur(e)
        self.envoyer(204)

    def do_GET(self):
        chemin, q = self.route()
        table = re.match(r"^/rest/v1/(\w+)$", chemin).group(1)
        with psycopg.connect(DB, row_factory=dict_row) as c0:
            cols = types(c0, table)
        where, params = self.filtres(q, cols)
        ordre = ""
        if q.get("order"):
            col, _, sens = q["order"][0].partition(".")
            ordre = f" order by {col} {'desc' if sens == 'desc' else 'asc'}"
        lim = f" limit {int(q['limit'][0])}" if q.get("limit") else ""
        try:
            lignes = self.executer(f"select * from {table}{where}{ordre}{lim}", params)
        except psycopg.Error as e:
            return self.erreur(e)
        self.envoyer(200, lignes)


if __name__ == "__main__":
    import os
    DB = os.environ["PAAF_DB_URL"]
    COMPTES = {k.lower(): v for k, v in json.load(open(sys.argv[2])).items()}
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Gestion).serve_forever()
