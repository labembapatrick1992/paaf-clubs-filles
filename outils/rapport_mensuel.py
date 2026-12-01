# -*- coding: utf-8 -*-
"""
Rapport mensuel de suivi des clubs des filles (PAAF Kasaï) en Word (.docx).

Entrée  : export_tableau/tableau_de_bord.json, produit par scto_vers_tableau.py (les mêmes données que le tableau de bord).
Sortie  : rapports/Rapport_mensuel_<mois>[_<province>].docx, à relire et à compléter (commentaires, décisions) avant envoi.

Les chiffres sont calculés exactement comme dans le tableau de bord (moteur.js) : mêmes définitions, mêmes cibles.
Le rapport ne contient que des agrégats (aucun nom ni code de fille).

Python 3.8+ ; aucune bibliothèque à installer.
Utilisation :
  - bouton ▶ de VS Code : rapport du dernier mois, toutes provinces ;
  - en ligne de commande : python rapport_mensuel.py --mois 2027-04 --province "Kasaï 1"
Les logos (dossier logos, à côté du script) sont facultatifs.
"""
import argparse, json, math, os, re, struct, sys, zipfile
from datetime import datetime
from xml.sax.saxutils import escape

# ----------------------------------------------------------------------------------------------------------------------
# 1. Calculs (portage de moteur.js : toute modification d'une définition doit être faite aux deux endroits)
# ----------------------------------------------------------------------------------------------------------------------
LIB = {
    "difficulte": {"materiel": "Manque de matériel", "espace": "Espace indisponible", "temps": "Temps insuffisant", "absences": "Absences",
                   "parents": "Réticences de parents", "comprehension": "Contenu difficile", "meteo": "Pluie / météo", "autre": "Autre",
                   "aucune": "Aucune difficulté"},
    "critere": {"c_prep": "Préparation avec la fiche", "c_obj": "Objectifs annoncés", "c_methode": "Méthodes participatives",
                "c_particip": "Toutes participent", "c_inclusion": "Inclusion du handicap", "c_langue": "Langage adapté",
                "c_temps": "Gestion du temps", "c_climat": "Climat sûr et confidentiel", "c_messages": "Messages d'orientation",
                "c_eval": "Vérification des acquis"},
    "module": {"M1": "M1 Socio-émotionnel", "M2": "M2 Leadership", "M3": "M3 Économie", "M4": "M4 Santé, bien-être", "M5": "M5 Genre et VBG"},
    "niveau": {"central": "Maîtres formateurs (central)", "provincial": "Formateurs provinciaux", "animatrice": "Animatrices"},
    "tranche": {"A": "12-14 ans", "B": "15-18 ans"},
    "motif_sortie": {"demenagement": "Déménagement", "abandon_ecole": "A quitté l'école", "mariage": "Mariage ou union",
                     "grossesse": "Grossesse", "travail": "Travail, tâches domestiques", "horaire": "Conflit d'horaire",
                     "interet": "N'est plus intéressée", "parents": "Refus des parents", "sante": "Santé", "inconnu": "Motif inconnu",
                     "autre": "Autre"},
}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
CIBLES = {
    "exec_pct": (90, 75), "part_pct": (75, 60), "part_h_pct": (75, 60), "assid_pct": (70, 50), "retention_pct": (80, 70),
    "sup_pct": (90, 80), "obs_pct": (90, 80), "contact_pct": (100, 90), "qual_moy": (75, 60), "actions_cloture_pct": (80, 50), "complet_pct": (95, 90), "ponct_pct": (90, 80),
    "concord_pct": (90, 80), "gratuite_pct": (100, 100), "consent_pct": (100, 100), "sans_hommes_pct": (100, 100),
    "protocole_pct": (100, 100), "registre_pct": (100, 100),
}
CIBLES_FORMATION = {"central": 12, "provincial": 25, "animatrice": 400}  # effectifs validés en décembre 2026


def arrondi(x, d=1):
    """Arrondi comme Math.round de JavaScript (la moitié vers le haut)."""
    f = 10 ** d
    return math.floor(x * f + 0.5) / f


def n(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def somme(rs, k):
    return sum(n(r.get(k)) for r in rs)


def pct(a, b):
    return math.floor(a / b * 1000 + 0.5) / 10 if b > 0 else None  # même ordre de calcul que moteur.js


def moy(xs):
    xs = [x for x in xs if x is not None and math.isfinite(x)]
    return arrondi(sum(xs) / len(xs)) if xs else None


def lib(d, k):
    return LIB.get(d, {}).get(k, k)


def etat(ind, v):
    c = CIBLES.get(ind)
    if not c or v is None:
        return None
    return "ok" if v >= c[0] else ("attention" if v >= c[1] and c[1] < c[0] else "alerte")


def objets(t):
    if not t or "columns" not in t:
        return []
    return [dict(zip(t["columns"], r)) for r in t["rows"]]


class Donnees:
    def __init__(self, tdb, province=None):
        self.tdb = tdb
        self.clubs_tous = objets(tdb.get("clubs"))
        self.par_club = {c["club"]: c for c in self.clubs_tous}
        self.cm = objets(tdb.get("club_mois"))
        self.mois = sorted({r["mois"] for r in self.cm})
        self.profil = objets(tdb.get("profil"))
        self.inscrites_club, self.handi_club = {}, {}
        for p in self.profil:
            if p["dimension"] == "handicap":
                self.inscrites_club[p["club"]] = self.inscrites_club.get(p["club"], 0) + n(p["n"])
                if p["valeur"] == "oui":
                    self.handi_club[p["club"]] = self.handi_club.get(p["club"], 0) + n(p["n"])
        self.formation_l = objets(tdb.get("formation"))
        self.sorties_l = objets(tdb.get("sorties"))
        self.param = tdb.get("parametres") or {"cible_ecoles": 400, "cible_clubs": 800, "cible_filles": 20000, "ua_total": 41,
                                                "ua_par_module": {"M1": 6, "M2": 8, "M3": 6, "M4": 10, "M5": 11}}
        self.province = province
        self.provinces = sorted({c["province"] for c in self.clubs_tous if c.get("province")})

    # --- sélection
    def clubs(self, province="__defaut__"):
        p = self.province if province == "__defaut__" else province
        return [c for c in self.clubs_tous if not p or c.get("province") == p]

    def lignes(self, ids, m):
        return [r for r in self.cm if r["mois"] == m and r["club"] in ids]

    @staticmethod
    def ops_au(cs, m):
        return [c for c in cs if n(c.get("operationnel")) == 1 and (not c.get("debut") or c["debut"] <= m)]

    def precedent(self, m):
        i = self.mois.index(m)
        return self.mois[i - 1] if i > 0 else None

    def ua_total(self, club):
        t, c = self.param.get("ua_par_tranche"), self.par_club.get(club)
        if not (t and c and t.get(c.get("tranche"))):
            return self.param.get("ua_total") or 30
        return sum(t[c["tranche"]].values())

    def ua_modules(self, club):
        t, c = self.param.get("ua_par_tranche"), self.par_club.get(club)
        return (t and c and t.get(c.get("tranche"))) or self.param["ua_par_module"]

    # --- supervision (moteur.js : supervision ; définitions validées en décembre 2026)
    def supervision(self, ops, m):
        mp = self.precedent(m) if m in self.mois else None
        ids = {c["club"] for c in ops}
        avec_pres = any(r.get("visite_presentielle") is not None for r in self.cm)
        par = {r["club"]: r for r in self.cm if r["club"] in ids and r["mois"] == m}
        prec = {r["club"]: r for r in self.cm if r["club"] in ids and mp and r["mois"] == mp}
        ecoles, vis, contact, obs = set(), set(), set(), 0
        for c in ops:
            r, rp = par.get(c["club"], {}), prec.get(c["club"], {})
            ecoles.add(c["ecole"])
            if n(r.get("visite_presentielle") if avec_pres else r.get("supervise")) == 1:
                vis.add(c["ecole"])
            if n(r.get("supervise")) == 1:
                contact.add(c["ecole"])
            if r.get("score_qualite_pct") is not None or rp.get("score_qualite_pct") is not None:
                obs += 1
        return {"ecoles": len(ecoles), "visitees": len(vis), "contactees": len(contact), "clubs": len(ops), "observes": obs,
                "non_visitees": len(ecoles - vis)}

    # --- indicateurs (moteur.js : indicateurs)
    def indicateurs(self, cs, m):
        ids = {c["club"] for c in cs}
        rs = self.lignes(ids, m)
        ops = self.ops_au(cs, m)
        ids_ops = {c["club"] for c in ops}
        rs_ops = [r for r in rs if r["club"] in ids_ops]
        real_plaf = sum(min(n(r.get("seances_realisees")), n(r.get("seances_prevues"))) for r in rs)
        ecarts = [r for r in rs if r.get("ecart_presence") is not None]
        cons = [r for r in rs if r.get("consent_complets") is not None]
        reg = [r for r in rs if r.get("registre_secu") is not None]
        inst = [c for c in cs if n(c.get("installe")) == 1]
        filles = sum(self.inscrites_club.get(c["club"], 0) for c in cs)
        handi = sum(self.handi_club.get(c["club"], 0) for c in cs)
        avec_sorties = len(self.sorties_l) > 0 and any(r.get("actives") is not None for r in rs)
        b_as, b_ash = ("actives", "actives_handicap") if avec_sorties else ("inscrites", "inscrites_handicap")
        proto = somme(rs, "protocole_oui") + somme(rs, "protocole_non")
        sv = self.supervision(ops, m)
        return {
            "mois": m, "clubs_installes": len(inst), "clubs_ops": len(ops), "ecoles_actives": len({c["ecole"] for c in ops}),
            "filles": filles, "handicap_pct": pct(handi, filles),
            "exec_pct": pct(real_plaf, somme(rs, "seances_prevues")), "seances": somme(rs, "seances_realisees"),
            "part_pct": pct(somme(rs, "presences"), somme(rs, "presences_possibles")),
            "part_h_pct": pct(somme(rs, "presences_handicap"), somme(rs, "presences_possibles_handicap")),
            "assid_pct": pct(somme(rs, "assidues"), somme(rs, b_as)),
            "assid_h_pct": pct(somme(rs, "assidues_handicap"), somme(rs, b_ash)),
            "retention_pct": pct(somme(rs, "actives"), somme(rs, "inscrites")) if avec_sorties else None,
            "sorties_mois": somme(rs, "sorties_mois") if avec_sorties else None,
            "sup_pct": pct(sv["visitees"], sv["ecoles"]), "ecoles_visitees": sv["visitees"],
            "obs_pct": pct(sv["observes"], sv["clubs"]), "contact_pct": pct(sv["contactees"], sv["ecoles"]),
            "qual_moy": moy([None if r.get("score_qualite_pct") is None else n(r["score_qualite_pct"]) for r in rs]),
            "complet_pct": pct(somme(rs, "rapports_recus"), somme(rs, "rapports_attendus")),
            "ponct_pct": pct(somme(rs, "rapports_a_temps"), somme(rs, "rapports_recus")),
            "concord_pct": pct(len([r for r in ecarts if n(r["ecart_presence"]) <= 1]), len(ecarts)),
            "ua_pct": moy([n(r.get("ua_couvertes")) / self.ua_total(r["club"]) * 100 for r in rs_ops]),
            "duree_moy": pct(somme(rs, "duree_totale"), somme(rs, "seances_realisees") * 100),
            "gratuite_pct": pct(somme(rs, "seances_gratuites"), somme(rs, "seances_realisees")),
            "collation_pct": pct(somme(rs, "seances_collation"), somme(rs, "seances_realisees")),
            "protocole_pct": pct(somme(rs, "protocole_oui"), proto), "protocole_cas": proto,
            "consent_pct": pct(len([r for r in cons if n(r["consent_complets"]) == 1]), len(cons)),
            "registre_pct": pct(len([r for r in reg if n(r["registre_secu"]) == 1]), len(reg)),
            "sans_hommes_pct": pct(len([c for c in inst if n(c.get("sans_hommes")) == 1]), len(inst)),
            "actions_nouvelles": somme(rs, "actions_nouvelles"),
            "actions_cloture_pct": pct(somme(rs, "actions_closes"), somme(rs, "actions_precedentes")),
            "obs": somme(rs, "obs"),
        }

    # --- alertes (moteur.js : alertes, sans limite de nombre)
    def alertes(self, m):
        cs = self.clubs()
        ops = {c["club"] for c in self.ops_au(cs, m)}
        rs = self.lignes({c["club"] for c in cs}, m)
        par = {r["club"]: r for r in rs}
        out = []
        for cid in ops:
            r = par.get(cid)
            if not r or n(r.get("seances_realisees")) == 0:
                out.append((1, "Aucune séance ce mois", cid, self.par_club[cid].get("superviseure") or "superviseure non renseignée", None))
        for r in rs:
            c, part = self.par_club[r["club"]], pct(n(r.get("presences")), n(r.get("presences_possibles")))
            if part is not None and part < 60:
                out.append((2, "Participation faible", r["club"], c.get("superviseure") or "—", part))
            if n(r.get("seances_realisees")) > n(r.get("seances_gratuites")):
                out.append((1, "Contribution demandée aux filles", r["club"], c.get("superviseure") or "—",
                            n(r.get("seances_realisees")) - n(r.get("seances_gratuites"))))
            if r.get("consent_complets") is not None and n(r["consent_complets"]) == 0:
                out.append((2, "Consentements incomplets", r["club"], c.get("superviseure") or "—", None))
        par_sup = {}
        for c in self.ops_au(cs, m):
            par_sup.setdefault(c.get("superviseure") or "Non attribuée", []).append(c)
        for s, cl in par_sup.items():
            nv = self.supervision(cl, m)["non_visitees"]
            if nv > 0:
                out.append((3, "Écoles non visitées ce mois", s, "superviseure", nv))
        ids, sans_pf = {c["club"] for c in cs}, {}
        for r in self.sorties_l:
            if r["club"] not in ids or r.get("motif") not in ("mariage", "grossesse") or str(r.get("pf_informe")) == "1":
                continue
            sans_pf[r["club"]] = sans_pf.get(r["club"], 0) + n(r.get("n"))
        for cid, k in sans_pf.items():
            out.append((1, "Mariage ou grossesse : point focal non informé", cid, self.par_club.get(cid, {}).get("superviseure") or "—", k))
        return sorted(out, key=lambda a: (a[0], str(a[2])))

    def superviseures(self, m):
        cs = self.clubs()
        par = {r["club"]: r for r in self.lignes({c["club"] for c in cs}, m)}
        g = {}
        for c in self.ops_au(cs, m):
            g.setdefault(c.get("superviseure") or "Non attribuée", []).append(c)
        out = []
        for s in sorted(g):
            rg = [par[c["club"]] for c in g[s] if c["club"] in par]
            sv = self.supervision(g[s], m)
            out.append({"superviseure": s, "ecoles": sv["ecoles"], "clubs": len(g[s]), "visites": sv["visitees"], "sup_pct": pct(sv["visitees"], sv["ecoles"]),
                        "obs_pct": pct(sv["observes"], sv["clubs"]), "contact_pct": pct(sv["contactees"], sv["ecoles"]),
                        "qual_moy": moy([None if r.get("score_qualite_pct") is None else n(r["score_qualite_pct"]) for r in rg]),
                        "actions": somme(rg, "actions_nouvelles"), "cloture_pct": pct(somme(rg, "actions_closes"), somme(rg, "actions_precedentes"))})
        return out

    def clubs_detail(self, m):
        cs = self.clubs()
        par = {r["club"]: r for r in self.lignes({c["club"] for c in cs}, m)}
        out = []
        for c in cs:
            r = par.get(c["club"], {})
            out.append({"club": c["club"], "ecole": c.get("ecole"), "tranche": lib("tranche", c.get("tranche")),
                        "superviseure": c.get("superviseure") or "—",
                        "etat": "Opérationnel" if n(c.get("operationnel")) == 1 else ("Non opérationnel" if n(c.get("installe")) == 1 else "Non installé"),
                        "inscrites": self.inscrites_club.get(c["club"], 0),
                        "seances": None if r.get("seances_realisees") is None else n(r["seances_realisees"]),
                        "prevues": None if r.get("seances_prevues") is None else n(r["seances_prevues"]),
                        "part_pct": pct(n(r.get("presences")), n(r.get("presences_possibles"))),
                        "assid_pct": pct(n(r.get("assidues")), n(r.get("inscrites"))),
                        "ua": None if r.get("ua_couvertes") is None else n(r["ua_couvertes"]), "ua_total": self.ua_total(c["club"]),
                        "qualite": None if r.get("score_qualite_pct") is None else n(r["score_qualite_pct"]),
                        "supervise": n(r.get("supervise")) == 1})
        return sorted(out, key=lambda x: 999 if x["part_pct"] is None else x["part_pct"])

    def modules(self, m):
        cs = self.clubs()
        rs = self.lignes({c["club"] for c in self.ops_au(cs, m)}, m)
        return [{"module": k, "label": lib("module", k),
                 "couverture_pct": moy([n(r.get("ua_" + k)) / self.ua_modules(r["club"])[k] * 100 for r in rs]),
                 "seances": somme(rs, "mod_" + k)} for k in self.param["ua_par_module"]]

    def difficultes(self, m):
        rs = self.lignes({c["club"] for c in self.clubs()}, m)
        base = somme(rs, "seances_realisees")
        out = [{"label": lib("difficulte", k), "n": somme(rs, "diff_" + k), "pct": pct(somme(rs, "diff_" + k), base)}
               for k in LIB["difficulte"] if k != "aucune"]
        return sorted([o for o in out if o["n"] > 0], key=lambda o: -o["n"])

    def criteres(self, m):
        rs = self.lignes({c["club"] for c in self.clubs()}, m)
        obs = somme(rs, "obs")
        return [{"label": lib("critere", k), "score_pct": pct(somme(rs, k), obs * 2)} for k in LIB["critere"]]

    def sorties(self, m):
        ids, tot, total, hors, cas, inf = {c["club"] for c in self.clubs()}, {}, 0, 0, 0, 0
        for r in self.sorties_l:
            if r["club"] not in ids or (r.get("mois") and r["mois"] > m):
                continue
            k = n(r.get("n"))
            total += k
            tot[r["motif"]] = tot.get(r["motif"], 0) + k
            if str(r.get("scolarisee")) == "0":
                hors += k
            if r["motif"] in ("mariage", "grossesse"):
                cas += k
                if str(r.get("pf_informe")) == "1":
                    inf += k
        motifs = sorted([{"label": lib("motif_sortie", c), "n": v, "pct": pct(v, total)} for c, v in tot.items()], key=lambda o: -o["n"])
        return {"total": total, "hors_ecole": hors, "hors_ecole_pct": pct(hors, total), "cas": cas, "pf_informe": inf,
                "pf_informe_pct": pct(inf, cas), "motifs": motifs}

    def formation(self):
        g = {}
        for r in self.formation_l:
            if self.province and r.get("province") and r["province"] != self.province:
                continue
            o = g.setdefault(r["niveau"], {"n_pre": 0, "s_pre": 0, "n_post": 0, "s_post": 0, "cert": 0, "f": 0, "h": 0, "jp": 0, "jprev": 0})
            if r.get("type_test") == "pre":
                o["n_pre"] += n(r.get("n")); o["s_pre"] += n(r.get("score_total"))
            if r.get("type_test") == "post":
                o["n_post"] += n(r.get("n")); o["s_post"] += n(r.get("score_total")); o["cert"] += n(r.get("certifies"))
                o["jp"] += n(r.get("jours_presence")); o["jprev"] += n(r.get("jours_prevus"))
                if r.get("sexe") == "F":
                    o["f"] += n(r.get("n"))
                elif r.get("sexe") == "M":
                    o["h"] += n(r.get("n"))
        out = []
        for k in ("central", "provincial", "animatrice"):
            if k not in g:
                continue
            o = g[k]
            pre = arrondi(o["s_pre"] / o["n_pre"]) if o["n_pre"] else None
            post = arrondi(o["s_post"] / o["n_post"]) if o["n_post"] else None
            out.append({"label": lib("niveau", k), "formes": o["n_post"], "femmes": o["f"], "moy_pre": pre, "moy_post": post,
                        "gain": arrondi(post - pre) if pre is not None and post is not None else None, "certifies": o["cert"],
                        "cible": CIBLES_FORMATION[k], "presence_pct": pct(o["jp"], o["jprev"])})
        return out

    def ecoles_etat(self, m):
        cs = self.clubs()
        par = {r["club"]: r for r in self.lignes({c["club"] for c in cs}, m)}
        g, comptes = {}, {"deux": 0, "un": 0, "aucun": 0, "alerte": 0}
        for c in cs:
            g.setdefault(c["ecole"], []).append(c)
        for e, cl in g.items():
            ops = [c for c in cl if n(c.get("operationnel")) == 1 and (not c.get("debut") or c["debut"] <= m)]
            rg = [par[c["club"]] for c in cl if c["club"] in par]
            part = pct(somme(rg, "presences"), somme(rg, "presences_possibles"))
            alerte = any(c["club"] not in par or n(par[c["club"]].get("seances_realisees")) == 0 for c in ops) or (part is not None and part < 60)
            comptes["alerte" if alerte else "deux" if len(ops) >= 2 else "un" if len(ops) == 1 else "aucun"] += 1
        return comptes


# ----------------------------------------------------------------------------------------------------------------------
# 2. Petit générateur de fichiers Word (WordprocessingML), sans bibliothèque externe
# ----------------------------------------------------------------------------------------------------------------------
VIOLET, GRIS, TEXTE_DOUX = "6B2D5C", "D9D2DE", "6B6372"
COULEURS_ETAT = {"ok": ("E3F1E7", "1E6B3A", "Atteint"), "attention": ("FBF0DC", "8A5A00", "À surveiller"), "alerte": ("FBE3E1", "A3261E", "Alerte")}
LARGEUR = 9638  # largeur utile A4 (marges de 2 cm), en vingtièmes de point


def grille(largeurs):
    return "".join('<w:gridCol w:w="%d"/>' % w for w in largeurs)


def runs(texte, gras=False, couleur=None, taille=None, italique=False):
    """Texte avec **gras** en ligne."""
    out = []
    for i, morceau in enumerate(re.split(r"\*\*", str(texte))):
        if not morceau:
            continue
        pr = ""
        if gras or i % 2 == 1:
            pr += "<w:b/>"
        if italique:
            pr += "<w:i/>"
        if couleur:
            pr += f'<w:color w:val="{couleur}"/>'
        if taille:
            pr += f'<w:sz w:val="{taille}"/><w:szCs w:val="{taille}"/>'
        out.append(f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{escape(morceau)}</w:t></w:r>')
    return "".join(out)


def para(texte="", style=None, align=None, avant=None, apres=None, garder=False, retrait=None, **kw):
    pr = ""
    if style:
        pr += f'<w:pStyle w:val="{style}"/>'
    if garder:
        pr += "<w:keepNext/>"
    if avant is not None or apres is not None:
        attrs = ("" if avant is None else ' w:before="%d"' % avant) + ("" if apres is None else ' w:after="%d"' % apres)
        pr += "<w:spacing" + attrs + "/>"
    if retrait:
        pr += f'<w:ind w:left="{retrait[0]}" w:hanging="{retrait[1]}"/>'
    if align:
        pr += f'<w:jc w:val="{align}"/>'
    contenu = texte if texte.startswith("<w:") else runs(texte, **kw)
    return f"<w:p><w:pPr>{pr}</w:pPr>{contenu}</w:p>"


def puce(texte):
    return para(runs("•\t", couleur=VIOLET, gras=True) + runs(texte), retrait=(360, 360), apres=60)


def cellule(contenu, largeur, fond=None, couleur=None, gras=False, align=None, bordures=True, vcentre=True):
    pr = f'<w:tcW w:w="{largeur}" w:type="dxa"/>'
    if not bordures:  # ordre imposé par Word : tcW, tcBorders, shd, vAlign
        pr += '<w:tcBorders><w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/></w:tcBorders>'
    if fond:
        pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{fond}"/>'
    if vcentre:
        pr += '<w:vAlign w:val="center"/>'
    if isinstance(contenu, str) and contenu.startswith("<w:"):
        corps = contenu
    else:
        corps = para("" if contenu is None else str(contenu), align=align, avant=0, apres=0, gras=gras, couleur=couleur, taille=18)
    return f"<w:tc><w:tcPr>{pr}</w:tcPr>{corps}</w:tc>"


def tableau(entetes, lignes, largeurs, aligns=None, fonds=None, bordures=True):
    """lignes : liste de listes de valeurs ; une valeur peut être un dict {t, fond, couleur, gras}."""
    aligns = aligns or [None] * len(largeurs)
    b = "<w:tblBorders>" + "".join('<w:%s w:val="single" w:sz="4" w:color="%s"/>' % (c, GRIS) for c in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders>" if bordures else \
        '<w:tblBorders><w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders>'
    xml = (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(largeurs)}" w:type="dxa"/>{b}<w:tblLayout w:type="fixed"/>'
           f'<w:tblCellMar><w:top w:w="45" w:type="dxa"/><w:left w:w="85" w:type="dxa"/><w:bottom w:w="45" w:type="dxa"/><w:right w:w="85" w:type="dxa"/></w:tblCellMar></w:tblPr>'
           "<w:tblGrid>" + grille(largeurs) + "</w:tblGrid>")
    if entetes:
        xml += '<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>' + "".join(
            cellule(e, w, fond="EFE7EE", gras=True, align=a, bordures=bordures) for e, w, a in zip(entetes, largeurs, aligns)) + "</w:tr>"
    for i, l in enumerate(lignes):
        xml += "<w:tr><w:trPr><w:cantSplit/></w:trPr>"
        for v, w, a in zip(l, largeurs, aligns):
            if isinstance(v, dict):
                xml += cellule(v.get("t"), w, fond=v.get("fond"), couleur=v.get("couleur"), gras=v.get("gras", False), align=v.get("align", a), bordures=bordures)
            else:
                xml += cellule(v, w, fond=(fonds[i] if fonds else None), align=a, bordures=bordures)
        xml += "</w:tr>"
    return xml + "</w:tbl>" + para(apres=60, avant=0)


def barre(valeur, largeur, couleur=VIOLET, maximum=100):
    """Barre horizontale dessinée par un petit tableau (lisible à l'écran et à l'impression)."""
    if valeur is None:
        return para("—", avant=0, apres=0, taille=18, couleur=TEXTE_DOUX)
    plein = max(0, min(largeur, round(largeur * valeur / maximum)))
    cols = [w for w in (plein, largeur - plein) if w > 0]
    cel = []
    for w in cols:
        fond = couleur if (w == plein and plein > 0) else "F1EDF3"
        cel.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{fond}"/></w:tcPr>'
                   f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="160" w:lineRule="exact"/></w:pPr><w:r><w:rPr><w:sz w:val="12"/></w:rPr><w:t xml:space="preserve"> </w:t></w:r></w:p></w:tc>')
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{largeur}" w:type="dxa"/><w:tblBorders><w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/>'
            f'<w:right w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="0" w:type="dxa"/>'
            f'<w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{grille(cols)}</w:tblGrid>'
            f'<w:tr><w:trPr><w:trHeight w:val="170" w:hRule="exact"/></w:trPr>{"".join(cel)}</w:tr></w:tbl><w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr></w:p>')


def encadre(titre, lignes, fond="F3EEF2", bord=VIOLET):
    contenu = para(titre, avant=0, apres=60, gras=True, couleur=bord) + "".join(para(l, avant=0, apres=40) for l in lignes)
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{LARGEUR}" w:type="dxa"/><w:tblBorders><w:top w:val="nil"/><w:left w:val="single" w:sz="24" w:color="{bord}"/>'
            f'<w:bottom w:val="nil"/><w:right w:val="nil"/></w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="100" w:type="dxa"/>'
            f'<w:left w:w="160" w:type="dxa"/><w:bottom w:w="100" w:type="dxa"/><w:right w:w="160" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            f'<w:tblGrid><w:gridCol w:w="{LARGEUR}"/></w:tblGrid><w:tr><w:trPr><w:cantSplit/></w:trPr><w:tc><w:tcPr><w:tcW w:w="{LARGEUR}" w:type="dxa"/>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{fond}"/></w:tcPr>{contenu}</w:tc></w:tr></w:tbl>' + para(apres=60, avant=0))


class Document:
    def __init__(self, titre, pied):
        self.corps, self.images, self.titre, self.pied = [], [], titre, pied

    def ajouter(self, *xml):
        self.corps.extend(xml)

    def image(self, chemin, hauteur_cm):
        """Renvoie (xml de l'image, largeur en cm)."""
        data = open(chemin, "rb").read()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            return "", 0
        w, h = struct.unpack(">II", data[16:24])
        i = len(self.images) + 1
        self.images.append((f"image{i}.png", data))
        cy = int(hauteur_cm * 360000)
        cx = int(cy * w / h)
        return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{i}" name="Logo {i}" descr="Logo"/>'
                f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="{i}" name="image{i}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="rIdImg{i}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
                f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'), cx / 360000

    def enregistrer(self, chemin):
        NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
              'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
        sect = ('<w:sectPr><w:footerReference w:type="default" r:id="rIdPied"/><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
        document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{"".join(self.corps)}{sect}</w:body></w:document>'
        pied = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {NS}><w:p><w:pPr><w:pBdr><w:top w:val="single" w:sz="4" w:space="4" w:color="{GRIS}"/></w:pBdr>'
                f'<w:tabs><w:tab w:val="right" w:pos="{LARGEUR}"/></w:tabs></w:pPr>{runs(self.pied, couleur=TEXTE_DOUX, taille=16)}'
                f'<w:r><w:rPr><w:color w:val="{TEXTE_DOUX}"/><w:sz w:val="16"/></w:rPr><w:tab/><w:t xml:space="preserve">Page </w:t></w:r>'
                f'<w:fldSimple w:instr="PAGE"><w:r><w:rPr><w:color w:val="{TEXTE_DOUX}"/><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r></w:fldSimple>'
                f'<w:r><w:rPr><w:color w:val="{TEXTE_DOUX}"/><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve"> sur </w:t></w:r>'
                f'<w:fldSimple w:instr="NUMPAGES"><w:r><w:rPr><w:color w:val="{TEXTE_DOUX}"/><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>')
        styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/><w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="fr-FR"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:before="120" w:after="80"/></w:pPr><w:rPr><w:b/><w:color w:val="{VIOLET}"/><w:sz w:val="40"/><w:szCs w:val="40"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="{VIOLET}"/></w:pBdr><w:spacing w:before="320" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="{VIOLET}"/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:color w:val="4A4352"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>'''
        rels_doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                    '<Relationship Id="rIdPied" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
                    + "".join(f'<Relationship Id="rIdImg{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{nom}"/>'
                              for i, (nom, _) in enumerate(self.images)) + "</Relationships>")
        types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                 '<Default Extension="png" ContentType="image/png"/>'
                 '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                 '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                 '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
                 '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
        maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                f'<dc:title>{escape(self.titre)}</dc:title><dc:creator>Équipe S&amp;E – PAAF Clubs des filles</dc:creator>'
                f'<dcterms:created xsi:type="dcterms:W3CDTF">{maintenant}</dcterms:created></cp:coreProperties>')
        with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", types)
            z.writestr("_rels/.rels", rels)
            z.writestr("docProps/core.xml", core)
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/footer1.xml", pied)
            z.writestr("word/_rels/document.xml.rels", rels_doc)
            for nom, data in self.images:
                z.writestr("word/media/" + nom, data)


# ----------------------------------------------------------------------------------------------------------------------
# 3. Mise en forme des valeurs
# ----------------------------------------------------------------------------------------------------------------------
def nombre(v):
    if v is None:
        return "—"
    return f"{int(round(v)):,}".replace(",", " ")


def pc(v, unite=" %"):
    if v is None:
        return "—"
    return (f"{v:.1f}".replace(".", ",").replace(",0", "") if v != int(v) else str(int(v))) + unite


def evolution(d, mieux_si_hausse=True):
    if d is None:
        return {"t": "—", "align": "center"}
    if d == 0:
        return {"t": "=", "align": "center", "couleur": TEXTE_DOUX}
    bon = (d > 0) == mieux_si_hausse
    return {"t": ("+" if d > 0 else "−") + pc(abs(d), " pt"), "align": "center", "couleur": "1E6B3A" if bon else "A3261E"}


def case_etat(ind, v):
    e = etat(ind, v)
    if not e:
        return {"t": "—", "align": "center"}
    fond, coul, texte = COULEURS_ETAT[e]
    return {"t": texte, "fond": fond, "couleur": coul, "gras": True, "align": "center"}


def texte_cible(ind):
    c = CIBLES.get(ind)
    if not c:
        return "—"
    return "100 %" if c[0] >= 100 else f"≥ {c[0]} %"


def mois_label(m):
    a, mm = m.split("-")
    return f"{MOIS[int(mm) - 1]} {a}"


def diff(a, b):
    return arrondi(a - b) if a is not None and b is not None else None


# ----------------------------------------------------------------------------------------------------------------------
# 4. Le rapport
# ----------------------------------------------------------------------------------------------------------------------
INDICATEURS = [
    ("Mise en œuvre", [("Clubs opérationnels", "clubs_ops", "n"), ("Exécution des séances prévues", "exec_pct", "%"),
                       ("Couverture moyenne du curriculum", "ua_pct", "%"), ("Durée moyenne d'une séance", "duree_moy", "min")]),
    ("Participation et rétention", [("Participation", "part_pct", "%"), ("Participation des filles en situation de handicap", "part_h_pct", "%"),
                                    ("Assiduité (≥ 75 % des séances)", "assid_pct", "%"), ("Rétention dans le club", "retention_pct", "%")]),
    ("Supervision et qualité", [("Écoles visitées dans le mois", "sup_pct", "%"), ("Clubs observés en séance (deux mois)", "obs_pct", "%"),
                                ("Animatrices suivies (visite ou appel)", "contact_pct", "%"), ("Qualité pédagogique (score moyen)", "qual_moy", "%"),
                                ("Actions correctives clôturées", "actions_cloture_pct", "%")]),
    ("Qualité des données", [("Complétude des rapports de séance", "complet_pct", "%"), ("Ponctualité (envoi sous 3 jours)", "ponct_pct", "%"),
                             ("Concordance présence comptée / registre", "concord_pct", "%")]),
    ("Protection et sauvegarde", [("Séances gratuites", "gratuite_pct", "%"), ("Consentements complets", "consent_pct", "%"),
                                  ("Clubs sans hommes ni garçons", "sans_hommes_pct", "%"), ("Protocole d'orientation appliqué", "protocole_pct", "%"),
                                  ("Registre de protection sécurisé", "registre_pct", "%")]),
]


def valeur(v, unite):
    return nombre(v) if unite == "n" else (pc(v, " min") if unite == "min" else pc(v))


def messages_cles(D, k, kp, m, mp, al):
    out = []
    P = D.param
    out.append(f"**{nombre(k['clubs_ops'])} clubs opérationnels** sur {nombre(k['clubs_installes'])} installés, dans {nombre(k['ecoles_actives'])} écoles "
               f"({pc(pct(k['clubs_ops'], P['cible_clubs']))} de la cible de {nombre(P['cible_clubs'])} clubs) ; "
               f"**{nombre(k['filles'])} filles inscrites** ({pc(pct(k['filles'], P['cible_filles']))} de la cible de {nombre(P['cible_filles'])}).")

    def phrase(nom, cle):
        v = k.get(cle)
        if v is None:
            return None
        e = {"ok": "cible atteinte", "attention": "sous la cible", "alerte": "sous le seuil d'alerte"}.get(etat(cle, v), "")
        d = diff(v, kp.get(cle)) if kp else None
        sens = "" if d is None else (f", stable par rapport à {MOIS[int(mp[5:]) - 1]}" if d == 0 else
                                     f", {'en hausse' if d > 0 else 'en baisse'} de {pc(abs(d), ' point' + ('s' if abs(d) >= 2 else ''))} par rapport à {MOIS[int(mp[5:]) - 1]}")
        return f"{nom} : **{pc(v)}** ({e}, cible {texte_cible(cle)}){sens}."
    for nom, cle in (("Participation", "part_pct"), ("Exécution des séances", "exec_pct"), ("Assiduité", "assid_pct"), ("Écoles visitées par les superviseurs", "sup_pct")):
        t = phrase(nom, cle)
        if t:
            out.append(t)
    rouges, oranges = [a for a in al if a[0] == 1], [a for a in al if a[0] == 2]
    if al:
        types = {}
        for a in al:
            if a[0] < 3:
                types[a[1]] = types.get(a[1], 0) + 1
        detail = " ; ".join(f"{t.lower()} ({v})" for t, v in sorted(types.items(), key=lambda x: -x[1]))
        out.append(f"**{len(rouges)} alerte(s) rouge(s)** et {len(oranges)} orange(s) ce mois" + (f" : {detail}." if detail else "."))
    prot = [(nom, k[c]) for nom, c, _ in INDICATEURS[4][1] if k.get(c) is not None and k[c] < 100]
    if prot:
        out.append("Protection : " + ", ".join(f"{nom.lower()} {pc(v)}" for nom, v in prot) + " — cible 100 %, action immédiate demandée.")
    else:
        out.append("Protection : tous les indicateurs renseignés sont à 100 %.")
    return out


def entete(doc, tdb, titre, champ_txt, dossier_logos):
    """Logos, titre, champ et dates, puis l'encadré « Comment lire ce rapport »."""
    logos = []
    if dossier_logos and os.path.isdir(dossier_logos):
        for nom, h in (("logo_ministere.png", 1.1), ("logo_banque_mondiale.png", 0.6), ("logo_paaf.png", 1.1), ("logo_afriyan.png", 1.1)):
            ch = os.path.join(dossier_logos, nom)
            if os.path.exists(ch):
                logos.append(doc.image(ch, h))
    logos = [l for l in logos if l[1] > 0]
    if logos:
        # cases proportionnelles à la largeur des logos, l'espace restant réparti également
        tot = sum(l[1] for l in logos)
        reste = max(0, LARGEUR - int(tot * 567))
        larg = [int(l[1] * 567) + reste // len(logos) for l in logos]
        doc.ajouter(tableau(None, [[{"t": para(l[0], align="center", avant=0, apres=0)} for l in logos]], larg, bordures=False))
    maj = (tdb.get("maj") or "")[:10]
    maj_txt = "{}/{}/{}".format(maj[8:10], maj[5:7], maj[:4]) if len(maj) == 10 else "non précisée"
    doc.ajouter(
        para("PAAF – Clubs des filles du Kasaï", avant=200, apres=0, gras=True, couleur=VIOLET, taille=22),
        para(titre, style="Title"),
        para(f"{champ_txt} · Données arrêtées au {maj_txt} · Rapport produit le {datetime.now().strftime('%d/%m/%Y')}",
             couleur=TEXTE_DOUX, taille=18, apres=160),
        encadre("Comment lire ce rapport", [
            "Les chiffres viennent des formulaires SurveyCTO F1 à F8 et sont calculés comme dans le tableau de bord. "
            "**Atteint** (vert) : la cible est atteinte ; **À surveiller** (orange) : sous la cible ; **Alerte** (rouge) : sous le seuil d'alerte. "
            "Les cibles du cadre de mesure sont provisoires jusqu'à leur validation par le PAAF.",
            "Les passages **[À compléter]** sont rédigés par l'équipe S&E avant l'envoi."]),
    )


def annexe_definitions(doc, lignes_en_plus=()):
    doc.ajouter(tableau(["Indicateur", "Définition", "Source"], [*lignes_en_plus,
    ["Club opérationnel", "Animatrice formée et signataire du code de conduite, espace sûr, parents informés, au moins un service de référencement", "F1"],
    ["Exécution", "Séances tenues (au plus les séances prévues) ÷ séances prévues", "F3"],
    ["Participation", "Présences ÷ (filles inscrites × séances tenues)", "F3"],
    ["Assiduité", "Filles présentes à au moins 75 % des séances depuis le début ÷ filles encore actives", "F2, F3, F7"],
    ["Rétention", "Filles encore actives ÷ filles inscrites depuis le début", "F2, F7"],
    ["Couverture du curriculum", "Séances du curriculum traitées ÷ 37 (12-14 ans) ou 38 (15-18 ans), moyenne des clubs opérationnels", "F3"],
    ["Écoles visitées", "Écoles ayant au moins un club opérationnel visitées en présentiel dans le mois ÷ ces écoles", "F4"],
    ["Clubs observés", "Clubs opérationnels observés avec la grille ce mois-ci ou le mois précédent ÷ clubs opérationnels", "F4"],
    ["Animatrices suivies", "Écoles dont l'animatrice a été visitée ou appelée dans le mois ÷ écoles ayant au moins un club opérationnel", "F4"],
    ["Qualité pédagogique", "Grille de 10 critères notés de 0 à 2, ramenée sur 100", "F4"],
    ["Complétude, ponctualité, concordance", "Rapports reçus ÷ séances du registre ; rapports envoyés sous 3 jours ÷ reçus ; visites où l'écart compté/registre est d'au plus 1", "F3, F4"],
    ["Protection", "Séances gratuites, consentements complets, clubs sans hommes ni garçons, protocole d'orientation appliqué, registre sécurisé : cible 100 %", "F1, F3, F4"],
    ], [2400, 6038, 1200]))
    doc.ajouter(para("Le rapport ne contient que des chiffres agrégés : aucun nom ni code de fille. Les cas individuels de protection sont suivis par le point focal EAS/HS, "
                 "hors de ce rapport.", taille=16, couleur=TEXTE_DOUX, italique=True))


def generer(tdb, mois=None, province=None, dossier_logos=None):
    D = Donnees(tdb, province)
    if not D.mois:
        raise SystemExit("Aucune donnée club × mois dans le fichier : rien à rapporter.")
    m = mois or D.mois[-1]
    if m not in D.mois:
        raise SystemExit(f"Mois {m} absent des données. Mois disponibles : {', '.join(D.mois)}")
    mp = D.precedent(m)
    cs = D.clubs()
    if not cs:
        raise SystemExit(f"Aucun club pour la province « {province} ». Provinces : {', '.join(D.provinces)}")
    k = D.indicateurs(cs, m)
    kp = D.indicateurs(cs, mp) if mp else None
    al = D.alertes(m)
    champ = province or "Kasaï 1 et Kasaï 2"
    titre = f"Rapport mensuel de suivi – {mois_label(m)}"
    doc = Document(titre, f"Clubs des filles PAAF · {titre} · {champ}")

    entete(doc, tdb, titre, f"Champ : **{champ}** · Mois rapporté : **{mois_label(m)}**", dossier_logos)

    # --- 1. messages clés
    doc.ajouter(para("1. Messages clés du mois", style="Heading1"))
    for t in messages_cles(D, k, kp, m, mp, al):
        doc.ajouter(puce(t))
    doc.ajouter(para(apres=40), encadre("Analyse de l'équipe S&E [À compléter]", [
        "Ce qui explique les résultats du mois (contexte, événements, difficultés de terrain), ce qui a bien marché, ce qui doit changer.", " ", " "],
        fond="FBF7E9", bord="8A5A00"))

    # --- 2. tableau des indicateurs
    doc.ajouter(para("2. Indicateurs clés", style="Heading1"))
    lignes, fonds = [], []
    for groupe, inds in INDICATEURS:
        lignes.append([{"t": groupe, "gras": True, "fond": "F7F3F8"}] + [{"t": "", "fond": "F7F3F8"}] * 5)
        for nom, cle, unite in inds:
            v, vp = k.get(cle), (kp or {}).get(cle)
            lignes.append([nom, {"t": valeur(vp, unite), "align": "right"}, {"t": valeur(v, unite), "align": "right", "gras": True},
                           evolution(diff(v, vp)) if unite != "min" else {"t": "—", "align": "center"},
                           {"t": texte_cible(cle), "align": "center"}, case_etat(cle, v)])
    doc.ajouter(tableau(["Indicateur", mois_label(mp) if mp else "Mois précédent", mois_label(m), "Évolution", "Cible", "État"],
                        lignes, [3900, 1250, 1250, 1050, 950, 1238]))

    # --- 3. couverture et mise en œuvre
    doc.ajouter(para("3. Couverture et mise en œuvre", style="Heading1"), para("3.1 Couverture du programme", style="Heading2"))
    P = D.param
    ee = D.ecoles_etat(m)
    doc.ajouter(tableau(["", "Réalisé", "Cible du projet", "Taux"], [
        ["Écoles avec au moins un club opérationnel", {"t": nombre(k["ecoles_actives"]), "align": "right"}, {"t": nombre(P["cible_ecoles"]), "align": "right"},
         {"t": pc(pct(k["ecoles_actives"], P["cible_ecoles"])), "align": "right"}],
        ["Clubs installés", {"t": nombre(k["clubs_installes"]), "align": "right"}, {"t": nombre(P["cible_clubs"]), "align": "right"},
         {"t": pc(pct(k["clubs_installes"], P["cible_clubs"])), "align": "right"}],
        ["Clubs opérationnels", {"t": nombre(k["clubs_ops"]), "align": "right"}, {"t": nombre(P["cible_clubs"]), "align": "right"},
         {"t": pc(pct(k["clubs_ops"], P["cible_clubs"])), "align": "right"}],
        ["Filles inscrites", {"t": nombre(k["filles"]), "align": "right"}, {"t": nombre(P["cible_filles"]), "align": "right"},
         {"t": pc(pct(k["filles"], P["cible_filles"])), "align": "right"}],
        ["dont filles en situation de handicap", {"t": pc(k["handicap_pct"]), "align": "right"}, {"t": "—", "align": "right"}, {"t": "—", "align": "right"}],
    ], [4638, 1600, 1800, 1600]))
    doc.ajouter(para(f"État des écoles ce mois : {ee['deux']} avec deux clubs actifs, {ee['un']} avec un club actif, {ee['aucun']} sans club actif, "
                     f"{ee['alerte']} en alerte (aucune séance dans un club, ou participation sous 60 %).", taille=18))
    doc.ajouter(para("3.2 Séances et curriculum", style="Heading2"))
    doc.ajouter(para(f"{nombre(k['seances'])} séances tenues ce mois ; exécution {pc(k['exec_pct'])} des séances prévues ; durée moyenne {pc(k['duree_moy'], ' min')} ; "
                     f"collation servie à {pc(k['collation_pct'])} des séances. Couverture moyenne du curriculum : **{pc(k['ua_pct'])}** "
                     "(37 séances pour les 12-14 ans, 38 pour les 15-18 ans)."))
    doc.ajouter(tableau(["Module", "Couverture moyenne", "", "Séances ce mois"],
                        [[x["label"], barre(x["couverture_pct"], 3000), {"t": pc(x["couverture_pct"]), "align": "right"}, {"t": nombre(x["seances"]), "align": "right"}]
                         for x in D.modules(m)], [3000, 3200, 1500, 1938]))
    dif = D.difficultes(m)
    if dif:
        doc.ajouter(para("Difficultés signalées par les animatrices (part des séances)", style="Heading2"))
        doc.ajouter(tableau(None, [[x["label"], barre(x["pct"], 3000, couleur="B0893A"), {"t": f"{pc(x['pct'])} ({nombre(x['n'])})", "align": "right"}]
                                   for x in dif[:6]], [3000, 3200, 3438], bordures=False))

    # --- 4. participation et rétention
    doc.ajouter(para("4. Participation et rétention", style="Heading1"), para("4.1 Évolution mois par mois", style="Heading2"))
    serie = [(mm, D.indicateurs(cs, mm)) for mm in D.mois if mm <= m][-6:]
    cles = [("Participation", "part_pct"), ("Exécution", "exec_pct"), ("Assiduité", "assid_pct"), ("Rétention", "retention_pct"), ("Écoles visitées", "sup_pct")]
    larg = [2400] + [round((LARGEUR - 2400) / len(serie))] * len(serie)
    lignes = []
    for nom, cle in cles:
        l = [nom]
        for _, kk in serie:
            e = etat(cle, kk.get(cle))
            l.append({"t": pc(kk.get(cle)), "align": "center", "fond": COULEURS_ETAT[e][0] if e else None, "couleur": COULEURS_ETAT[e][1] if e else None})
        lignes.append(l)
    doc.ajouter(tableau(["Indicateur"] + [mois_label(mm) for mm, _ in serie], lignes, larg))
    so = D.sorties(m)
    doc.ajouter(para("4.2 Sorties du club depuis le début", style="Heading2"))
    if so["total"]:
        doc.ajouter(para(f"**{nombre(so['total'])} filles** ont quitté leur club depuis le début ; {nombre(so['hors_ecole'])} d'entre elles "
                         f"({pc(so['hors_ecole_pct'])}) ne sont plus scolarisées. Sorties pour mariage ou grossesse : **{nombre(so['cas'])}**, "
                         f"dont {nombre(so['pf_informe'])} avec le point focal EAS/HS informé ({pc(so['pf_informe_pct'])}; cible 100 %)."))
        doc.ajouter(tableau(["Motif de sortie", "Filles", "Part"], [[x["label"], {"t": nombre(x["n"]), "align": "right"}, {"t": pc(x["pct"]), "align": "right"}]
                                                                    for x in so["motifs"]], [5638, 2000, 2000]))
    else:
        doc.ajouter(para("Aucune sortie de club enregistrée (formulaire F7)."))

    # --- 5. supervision et qualité
    doc.ajouter(para("5. Supervision et qualité pédagogique", style="Heading1"), para("5.1 Par superviseure", style="Heading2"))
    sup = D.superviseures(m)
    doc.ajouter(tableau(["Superviseure", "Écoles suivies", "Écoles visitées", "Couverture", "Clubs observés (2 mois)", "Animatrices suivies", "Qualité",
                         "Actions ouvertes", "Clôture"],
                        [[s["superviseure"], {"t": nombre(s["ecoles"]), "align": "right"}, {"t": nombre(s["visites"]), "align": "right"},
                          dict(case_etat("sup_pct", s["sup_pct"]), t=pc(s["sup_pct"])), dict(case_etat("obs_pct", s["obs_pct"]), t=pc(s["obs_pct"])),
                          dict(case_etat("contact_pct", s["contact_pct"]), t=pc(s["contact_pct"])), dict(case_etat("qual_moy", s["qual_moy"]), t=pc(s["qual_moy"])),
                          {"t": nombre(s["actions"]), "align": "right"}, dict(case_etat("actions_cloture_pct", s["cloture_pct"]), t=pc(s["cloture_pct"]))]
                         for s in sup], [1438, 950, 950, 1050, 1100, 1100, 1000, 1000, 1050]))
    crit = [c for c in D.criteres(m) if c["score_pct"] is not None]
    if crit:
        doc.ajouter(para("5.2 Grille d'observation : critères du plus faible au plus fort", style="Heading2"))
        doc.ajouter(tableau(None, [[c["label"], barre(c["score_pct"], 3200, couleur="2F6F9F"), {"t": pc(c["score_pct"]), "align": "right"}]
                                   for c in sorted(crit, key=lambda c: c["score_pct"])], [3400, 3400, 2838], bordures=False))
        doc.ajouter(para(f"{nombre(k['actions_nouvelles'])} nouvelle(s) action(s) corrective(s) ouverte(s) ce mois.", taille=18))

    # --- 6. comparaison des provinces
    if not province and len(D.provinces) > 1:
        doc.ajouter(para("6. Comparaison des provinces éducationnelles", style="Heading1"))
        kprov = [(p, D.indicateurs(D.clubs(p), m)) for p in D.provinces]
        lignes = []
        for nom, cle, unite in [("Clubs opérationnels", "clubs_ops", "n"), ("Filles inscrites", "filles", "n"), ("Exécution", "exec_pct", "%"),
                                ("Participation", "part_pct", "%"), ("Assiduité", "assid_pct", "%"), ("Rétention", "retention_pct", "%"),
                                ("Écoles visitées", "sup_pct", "%"), ("Clubs observés (2 mois)", "obs_pct", "%"), ("Qualité pédagogique", "qual_moy", "%"),
                                ("Complétude des rapports", "complet_pct", "%"),
                                ("Curriculum couvert", "ua_pct", "%")]:
            l = [nom]
            for _, kk in kprov:
                l.append(dict(case_etat(cle, kk.get(cle)), t=valeur(kk.get(cle), unite)) if cle in CIBLES else {"t": valeur(kk.get(cle), unite), "align": "center"})
            lignes.append(l)
        w = round((LARGEUR - 3400) / len(kprov))
        doc.ajouter(tableau(["Indicateur"] + [p for p, _ in kprov], lignes, [3400] + [w] * len(kprov)))
    num = 7 if (not province and len(D.provinces) > 1) else 6

    # --- alertes
    doc.ajouter(para(f"{num}. Alertes et suivi", style="Heading1"))
    noms_grav = {1: ("Rouge", "FBE3E1", "A3261E"), 2: ("Orange", "FBF0DC", "8A5A00"), 3: ("Gris", "EEEEEE", "4A4352")}
    if al:
        doc.ajouter(para("Chaque alerte rouge reçoit un responsable et une échéance à la réunion de pilotage. Les colonnes vides se remplissent pendant la réunion.", taille=18, garder=True))
        lignes = []
        for g, typ, cible, detail, val in al:
            nomg, fond, coul = noms_grav[g]
            vtxt = pc(val) if typ == "Participation faible" else ("" if val is None else nombre(val))
            lignes.append([{"t": nomg, "fond": fond, "couleur": coul, "gras": True, "align": "center"}, typ, cible, detail, {"t": vtxt, "align": "right"}, "", ""])
        doc.ajouter(tableau(["Gravité", "Alerte", "Club / superviseure", "Détail", "Valeur", "Responsable", "Échéance"], lignes,
                            [900, 2500, 1350, 1500, 800, 1400, 1188]))
    else:
        doc.ajouter(para("Aucune alerte ce mois."))

    # --- clubs à suivre
    doc.ajouter(para(f"{num + 1}. Clubs à suivre de près", style="Heading1"))
    detail = [c for c in D.clubs_detail(m) if c["etat"] == "Opérationnel"][:10]
    doc.ajouter(para("Les dix clubs opérationnels dont la participation du mois est la plus faible.", taille=18, garder=True))
    doc.ajouter(tableau(["Club", "Tranche", "Superviseure", "Inscrites", "Séances", "Participation", "Curriculum", "Visité"],
                        [[c["club"], c["tranche"], c["superviseure"], {"t": nombre(c["inscrites"]), "align": "right"},
                          {"t": "—" if c["seances"] is None else f"{nombre(c['seances'])} / {nombre(c['prevues'])}", "align": "center"},
                          dict(case_etat("part_pct", c["part_pct"]), t=pc(c["part_pct"])),
                          {"t": "—" if c["ua"] is None else f"{nombre(c['ua'])} / {c['ua_total']}", "align": "center"},
                          {"t": "Oui" if c["supervise"] else "Non", "align": "center", "couleur": None if c["supervise"] else "A3261E"}]
                         for c in detail], [1300, 1050, 1400, 1000, 1100, 1350, 1250, 1188]))

    # --- formation
    fo = D.formation()
    suite = num + 2
    if fo:
        doc.ajouter(para(f"{suite}. Formation (cumul)", style="Heading1"))
        doc.ajouter(tableau(["Niveau", "Formés", "dont femmes", "Score pré", "Score post", "Gain", "Certifiés", "Cible", "Présence"],
                            [[f["label"], {"t": nombre(f["formes"]), "align": "right"}, {"t": nombre(f["femmes"]), "align": "right"},
                              {"t": pc(f["moy_pre"], ""), "align": "right"}, {"t": pc(f["moy_post"], ""), "align": "right"},
                              {"t": "—" if f["gain"] is None else "+" + pc(f["gain"], ""), "align": "right"}, {"t": nombre(f["certifies"]), "align": "right"},
                              {"t": nombre(f["cible"]), "align": "right"}, {"t": pc(f["presence_pct"]), "align": "right"}] for f in fo],
                            [2238, 850, 950, 900, 900, 750, 950, 1000, 1150]))
        suite += 1

    # --- décisions
    doc.ajouter(para(f"{suite}. Décisions de la réunion de pilotage [À compléter]", style="Heading1"))
    doc.ajouter(para("Date de la réunion : ……………………  Participants : ……………………………………………………………………", taille=18))
    doc.ajouter(tableau(["N°", "Décision ou action", "Responsable", "Échéance", "Suivi au mois prochain"],
                        [[str(i), "", "", "", ""] for i in range(1, 7)], [500, 4138, 1700, 1300, 2000]))

    # --- annexe
    doc.ajouter(para("Annexe – Définitions et sources", style="Heading1"))
    annexe_definitions(doc)
    return doc, m


def trouver_province(tdb, texte):
    """« Kasaï 1 », « kasaï 1 », « 1 » ou « KAS1 » -> « Kasaï 1 »."""
    provinces = sorted({c["province"] for c in objets(tdb.get("clubs")) if c.get("province")})
    t = texte.strip()
    correspond = [p for p in provinces if p.lower() == t.lower() or (t[-1:].isdigit() and p.endswith(" " + t[-1:]))]
    if not correspond:
        sys.exit(f"Province inconnue : {texte}. Provinces présentes : {', '.join(provinces)}")
    return correspond[0]


def main():
    ici = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Rapport mensuel de suivi (Word) à partir de tableau_de_bord.json")
    ap.add_argument("--mois", help="mois au format AAAA-MM (par défaut : le dernier mois des données)")
    ap.add_argument("--province", help="« Kasaï 1 » ou « Kasaï 2 » (par défaut : les deux)")
    ap.add_argument("--entree", default=os.path.join(ici, "export_tableau", "tableau_de_bord.json"))
    ap.add_argument("--sortie", default=os.path.join(ici, "rapports"))
    a = ap.parse_args()
    if not os.path.exists(a.entree):
        sys.exit(f"Fichier introuvable : {a.entree}\nLancez d'abord scto_vers_tableau.py.")
    tdb = json.load(open(a.entree, encoding="utf-8"))
    province = trouver_province(tdb, a.province) if a.province else None
    doc, m = generer(tdb, a.mois, province, os.path.join(ici, "logos"))
    os.makedirs(a.sortie, exist_ok=True)
    suffixe = "" if not province else "_" + re.sub(r"[^A-Za-z0-9]+", "_", province.replace("ï", "i")).strip("_")
    chemin = os.path.join(a.sortie, f"Rapport_mensuel_{m}{suffixe}.docx")
    doc.enregistrer(chemin)
    print(f"Rapport prêt : {chemin}")
    print("Relisez-le, complétez les passages [À compléter], puis enregistrez-le en PDF pour l'envoi.")


if __name__ == "__main__":
    main()
