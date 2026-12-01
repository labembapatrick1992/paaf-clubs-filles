# -*- coding: utf-8 -*-
"""
Rapport trimestriel de suivi des clubs des filles (PAAF Kasaï) en Word (.docx), pour le PAAF, le MINEDU-NC/DEVC et la Banque mondiale.

Entrée  : export_tableau/tableau_de_bord.json, produit par scto_vers_tableau.py.
Sortie  : rapports/Rapport_trimestriel_<année>-T<n>[_<province>].docx, à relire et à compléter avant envoi.

Trimestres civils : T1 = janvier à mars, T2 = avril à juin, T3 = juillet à septembre, T4 = octobre à décembre.
Indicateurs du trimestre :
  - flux (séances, participation, exécution, rapports, gratuité, qualité, supervision…) : cumul des trois mois ;
  - stocks (clubs, filles, assiduité, rétention, curriculum) : situation à la fin du trimestre.
Un trimestre d'un seul mois donne exactement les chiffres du rapport mensuel et du tableau de bord.

Python 3.8+ ; aucune bibliothèque à installer ; à placer dans le même dossier que rapport_mensuel.py.
Utilisation :
  - bouton ▶ de VS Code : dernier trimestre complet des données, toutes provinces ;
  - en ligne de commande : python rapport_trimestriel.py --trimestre 2027-T1 --province 1
"""
import argparse, json, math, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rapport_mensuel as RM  # noqa: E402
from rapport_mensuel import (Donnees, Document, para, puce, tableau, barre, encadre, nombre, pc, evolution, case_etat, texte_cible,  # noqa: E402
                             etat, diff, valeur, pct, moy, n, somme, objets, lib, COULEURS_ETAT, INDICATEURS, CIBLES, LARGEUR, VIOLET,
                             TEXTE_DOUX, MOIS)

NOMS_T = {1: "1er trimestre", 2: "2e trimestre", 3: "3e trimestre", 4: "4e trimestre"}


def trimestre_de(m):
    a, mm = m.split("-")
    return f"{a}-T{(int(mm) - 1) // 3 + 1}"


def mois_du_trimestre(t):
    a, q = t.split("-T")
    q = int(q)
    return [f"{a}-{mm:02d}" for mm in range(3 * q - 2, 3 * q + 1)]


def trimestre_precedent(t):
    a, q = t.split("-T")
    a, q = int(a), int(q)
    return f"{a - 1}-T4" if q == 1 else f"{a}-T{q - 1}"


def trimestre_label(t, court=False):
    a, q = t.split("-T")
    q = int(q)
    if court:
        return f"T{q} {a}"
    return f"{NOMS_T[q]} {a} ({MOIS[3 * q - 3]} – {MOIS[3 * q - 1]} {a})"


# ----------------------------------------------------------------------------------------------------------------------
# Indicateurs d'une période de plusieurs mois
# ----------------------------------------------------------------------------------------------------------------------
FLUX = ["exec_pct", "seances", "part_pct", "part_h_pct", "sup_pct", "qual_moy", "complet_pct", "ponct_pct", "concord_pct", "duree_moy",
        "gratuite_pct", "collation_pct", "protocole_pct", "protocole_cas", "consent_pct", "registre_pct", "actions_nouvelles",
        "actions_cloture_pct", "sorties_mois"]


def indicateurs_periode(D, cs, mois):
    """Stocks : fin de période (dernier mois) ; flux : cumul de tous les mois de la période."""
    k = dict(D.indicateurs(cs, mois[-1]))
    ids = {c["club"] for c in cs}
    rs = [r for m in mois for r in D.lignes(ids, m)]
    # supervision : une visite due par école (ayant un club opérationnel) et par mois ; clubs observés : situation en fin de période
    sup_vis, sup_ops, sup_con = 0, 0, 0
    for m in mois:
        sv = D.supervision(D.ops_au(cs, m), m)
        sup_ops += sv["ecoles"]
        sup_vis += sv["visitees"]
        sup_con += sv["contactees"]
    ecarts = [r for r in rs if r.get("ecart_presence") is not None]
    cons = [r for r in rs if r.get("consent_complets") is not None]
    reg = [r for r in rs if r.get("registre_secu") is not None]
    proto = somme(rs, "protocole_oui") + somme(rs, "protocole_non")
    avec_sorties = len(D.sorties_l) > 0 and any(r.get("actives") is not None for r in rs)
    k.update({
        "exec_pct": pct(sum(min(n(r.get("seances_realisees")), n(r.get("seances_prevues"))) for r in rs), somme(rs, "seances_prevues")),
        "seances": somme(rs, "seances_realisees"),
        "part_pct": pct(somme(rs, "presences"), somme(rs, "presences_possibles")),
        "part_h_pct": pct(somme(rs, "presences_handicap"), somme(rs, "presences_possibles_handicap")),
        "sup_pct": pct(sup_vis, sup_ops), "sup_visites": sup_vis, "sup_ops_mois": sup_ops, "contact_pct": pct(sup_con, sup_ops),
        "qual_moy": moy([None if r.get("score_qualite_pct") is None else n(r["score_qualite_pct"]) for r in rs]),
        "complet_pct": pct(somme(rs, "rapports_recus"), somme(rs, "rapports_attendus")),
        "ponct_pct": pct(somme(rs, "rapports_a_temps"), somme(rs, "rapports_recus")),
        "concord_pct": pct(len([r for r in ecarts if n(r["ecart_presence"]) <= 1]), len(ecarts)),
        "duree_moy": pct(somme(rs, "duree_totale"), somme(rs, "seances_realisees") * 100),
        "gratuite_pct": pct(somme(rs, "seances_gratuites"), somme(rs, "seances_realisees")),
        "collation_pct": pct(somme(rs, "seances_collation"), somme(rs, "seances_realisees")),
        "protocole_pct": pct(somme(rs, "protocole_oui"), proto), "protocole_cas": proto,
        "consent_pct": pct(len([r for r in cons if n(r["consent_complets"]) == 1]), len(cons)),
        "registre_pct": pct(len([r for r in reg if n(r["registre_secu"]) == 1]), len(reg)),
        "actions_nouvelles": somme(rs, "actions_nouvelles"),
        "actions_cloture_pct": pct(somme(rs, "actions_closes"), somme(rs, "actions_precedentes")),
        "sorties_mois": somme(rs, "sorties_mois") if avec_sorties else None,
        "obs": somme(rs, "obs"),
    })
    return k


def superviseures_periode(D, mois):
    """Par superviseure : visites dues (une par école et par mois), écoles visitées, clubs observés en fin de période."""
    cs, g = D.clubs(), {}
    for m in mois:
        par = {r["club"]: r for r in D.lignes({c["club"] for c in cs}, m)}
        groupes = {}
        for c in D.ops_au(cs, m):
            groupes.setdefault(c.get("superviseure") or "Non attribuée", []).append(c)
        for nom, cl in groupes.items():
            s = g.setdefault(nom, {"dues": 0, "vis": 0, "con": 0, "qual": [], "act": 0, "clos": 0, "prec": 0, "ecoles": set(), "obs": None})
            sv = D.supervision(cl, m)
            s["dues"] += sv["ecoles"]
            s["vis"] += sv["visitees"]
            s["con"] += sv["contactees"]
            s["ecoles"].update(c["ecole"] for c in cl)
            if m == mois[-1]:
                s["obs"] = pct(sv["observes"], sv["clubs"])
            for c in cl:
                r = par.get(c["club"])
                if r:
                    if r.get("score_qualite_pct") is not None:
                        s["qual"].append(n(r["score_qualite_pct"]))
                    s["act"] += n(r.get("actions_nouvelles"))
                    s["clos"] += n(r.get("actions_closes"))
                    s["prec"] += n(r.get("actions_precedentes"))
    return [{"superviseure": k, "ecoles": len(v["ecoles"]), "dues": v["dues"], "visites": v["vis"], "sup_pct": pct(v["vis"], v["dues"]),
             "contact_pct": pct(v["con"], v["dues"]), "obs_pct": v["obs"], "qual_moy": moy(v["qual"]), "actions": v["act"],
             "cloture_pct": pct(v["clos"], v["prec"])} for k, v in sorted(g.items())]


def criteres_periode(D, mois):
    ids = {c["club"] for c in D.clubs()}
    rs = [r for m in mois for r in D.lignes(ids, m)]
    obs = somme(rs, "obs")
    return [{"label": lib("critere", k), "score_pct": pct(somme(rs, k), obs * 2)} for k in RM.LIB["critere"]]


def difficultes_periode(D, mois):
    ids = {c["club"] for c in D.clubs()}
    rs = [r for m in mois for r in D.lignes(ids, m)]
    base = somme(rs, "seances_realisees")
    out = [{"label": lib("difficulte", k), "n": somme(rs, "diff_" + k), "pct": pct(somme(rs, "diff_" + k), base)}
           for k in RM.LIB["difficulte"] if k != "aucune"]
    return sorted([o for o in out if o["n"] > 0], key=lambda o: -o["n"])


def sorties_periode(D, mois):
    """Sorties enregistrées pendant la période (F7)."""
    ids, tot, total, hors, cas, inf = {c["club"] for c in D.clubs()}, {}, 0, 0, 0, 0
    for r in D.sorties_l:
        if r["club"] not in ids or r.get("mois") not in mois:
            continue
        k = n(r.get("n"))
        total += k
        tot[r["motif"]] = tot.get(r["motif"], 0) + k
        if str(r.get("scolarisee")) == "0":
            hors += k
        if r["motif"] in ("mariage", "grossesse"):
            cas += k
            inf += k if str(r.get("pf_informe")) == "1" else 0
    motifs = sorted([{"label": lib("motif_sortie", c), "n": v, "pct": pct(v, total)} for c, v in tot.items()], key=lambda o: -o["n"])
    return {"total": total, "hors_ecole": hors, "hors_ecole_pct": pct(hors, total), "cas": cas, "pf_informe": inf, "pf_informe_pct": pct(inf, cas), "motifs": motifs}


def alertes_persistantes(D, mois):
    """Alertes rouges ou orange revenues au moins deux mois dans la période."""
    vu = {}
    for m in mois:
        for g, typ, cible, detail, _ in D.alertes(m):
            if g <= 2:
                v = vu.setdefault((typ, cible), {"g": g, "mois": [], "detail": detail})
                v["mois"].append(m)
                v["g"] = min(v["g"], g)
    return sorted([(v["g"], typ, cible, v["detail"], v["mois"]) for (typ, cible), v in vu.items() if len(v["mois"]) >= 2],
                  key=lambda a: (a[0], -len(a[4]), str(a[2])))


# ----------------------------------------------------------------------------------------------------------------------
# Enquête auprès des filles (F5) et maintien scolaire (F8) : portage de moteur.js (enquete, scolarite)
# ----------------------------------------------------------------------------------------------------------------------
def r10(x):
    return math.floor(x * 10 + 0.5) / 10


def enquete(D, groupe="club"):
    g = {}
    for r in objets(D.tdb.get("enquete")):
        if (r.get("groupe") or "club") != groupe or (D.province and r.get("province") != D.province):
            continue
        o = g.setdefault(r["vague"], {k: 0 for k in ("n", "conn", "M1", "M2", "M3", "M4", "M5", "autoeff", "services", "allo", "membres", "espace", "regles", "absences")})
        o["n"] += n(r.get("n")); o["conn"] += n(r.get("conn_total")); o["autoeff"] += n(r.get("autoeff_total"))
        o["services"] += n(r.get("services_n")); o["allo"] += n(r.get("allo_n")); o["membres"] += n(r.get("membres_n"))
        o["espace"] += n(r.get("espace_ok_n")); o["regles"] += n(r.get("regles_n")); o["absences"] += n(r.get("absence_regles_n"))
        for mm in ("M1", "M2", "M3", "M4", "M5"):
            o[mm] += n(r.get("conn_" + mm))
    noms = {"Baseline": "Situation de référence", "Mi-parcours": "Mi-parcours", "Final": "Évaluation finale"}
    out = []
    for v in ("Baseline", "Mi-parcours", "Final"):
        if v not in g:
            continue
        o = g[v]
        d = (lambda x: r10(x / o["n"]) if o["n"] else None)
        out.append({"vague": v, "label": noms[v], "n": o["n"], "conn_pct": d(o["conn"]), "M1": d(o["M1"]), "M2": d(o["M2"]), "M3": d(o["M3"]),
                    "M4": d(o["M4"]), "M5": d(o["M5"]), "autoeff": d(o["autoeff"]), "services_pct": pct(o["services"], o["n"]),
                    "allo_pct": pct(o["allo"], o["n"]), "espace_pct": pct(o["espace"], o["membres"]), "absence_regles_pct": pct(o["absences"], o["regles"])})
    return out


def scolarite(D):
    cs = D.clubs()
    ids, ecoles, g = {c["club"] for c in cs}, {c["ecole"] for c in cs}, {}

    def annee(a):
        return g.setdefault(a, {"n": 0, "meme_ecole": 0, "autre_ecole": 0, "non_reinscrite": 0, "diplomee": 0, "inconnu": 0, "motifs": {},
                                "memeParEcole": {}, "an_dernier": 0, "reinscrites": 0, "membres_an_dernier": 0, "mmf": 0, "ecoles_fiche": 0})
    for r in objets(D.tdb.get("scolarite")):
        if r["club"] not in ids:
            continue
        o, k = annee(r["annee"]), n(r.get("n"))
        o["n"] += k
        o[r["statut"]] = o.get(r["statut"], 0) + k
        if r["statut"] == "non_reinscrite":
            o["motifs"][r.get("motif") or "inconnu"] = o["motifs"].get(r.get("motif") or "inconnu", 0) + k
        if r["statut"] == "meme_ecole":
            o["memeParEcole"][r["ecole"]] = o["memeParEcole"].get(r["ecole"], 0) + k
    for r in objets(D.tdb.get("scolarite_ecole")):
        if r["ecole"] not in ecoles or r.get("filles_an_dernier") is None:
            continue
        o = annee(r["annee"])
        o["ecoles_fiche"] += 1; o["an_dernier"] += n(r["filles_an_dernier"]); o["reinscrites"] += n(r.get("filles_reinscrites"))
        o["membres_an_dernier"] += n(r.get("membres_an_dernier")); o["mmf"] += o["memeParEcole"].get(r["ecole"], 0)
    out = []
    for a in sorted(g):
        o = g[a]
        connues = o["n"] - o["inconnu"]
        out.append({"annee": a, "suivies": o["n"], "maintien_pct": pct(o["meme_ecole"] + o["autre_ecole"] + o["diplomee"], connues),
                    "meme_ecole_pct": pct(o["meme_ecole"], connues - o["diplomee"]),
                    "non_membres_pct": pct(o["reinscrites"] - o["mmf"], o["an_dernier"] - o["membres_an_dernier"]) if o["ecoles_fiche"] else None,
                    "non_reinscrite": o["non_reinscrite"]})
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Le rapport
# ----------------------------------------------------------------------------------------------------------------------
def a_completer(titre, consigne, lignes=2):
    return encadre(f"{titre} [À compléter]", [consigne] + [" "] * lignes, fond="FBF7E9", bord="8A5A00")


def messages(D, k, kp, tp, mois, persist):
    P = D.param
    out = [f"**{nombre(k['clubs_ops'])} clubs opérationnels** dans {nombre(k['ecoles_actives'])} écoles à la fin du trimestre "
           f"({pc(pct(k['clubs_ops'], P['cible_clubs']))} de la cible de {nombre(P['cible_clubs'])} clubs) ; **{nombre(k['filles'])} filles inscrites** "
           f"({pc(pct(k['filles'], P['cible_filles']))} de la cible de {nombre(P['cible_filles'])}) ; {nombre(k['seances'])} séances tenues pendant le trimestre."]
    for nom, cle in (("Participation", "part_pct"), ("Exécution des séances", "exec_pct"), ("Assiduité", "assid_pct"), ("Rétention", "retention_pct"),
                     ("Écoles visitées par les superviseurs", "sup_pct"), ("Qualité pédagogique", "qual_moy")):
        v = k.get(cle)
        if v is None:
            continue
        e = {"ok": "cible atteinte", "attention": "sous la cible", "alerte": "sous le seuil d'alerte"}.get(etat(cle, v), "")
        d = diff(v, (kp or {}).get(cle))
        sens = "" if d is None else (f", stable par rapport au {trimestre_label(tp, True)}" if d == 0 else
                                     f", {'en hausse' if d > 0 else 'en baisse'} de {pc(abs(d), ' point' + ('s' if abs(d) >= 2 else ''))} par rapport au {trimestre_label(tp, True)}")
        out.append(f"{nom} : **{pc(v)}** ({e}, cible {texte_cible(cle)}){sens}.")
    prot = [(nom, k[c]) for nom, c, _ in INDICATEURS[4][1] if k.get(c) is not None and k[c] < 100]
    out.append("Protection : " + (", ".join(f"{nom.lower()} {pc(v)}" for nom, v in prot) + " (cible 100 %)." if prot
                                  else "tous les indicateurs renseignés sont à 100 % sur le trimestre."))
    if persist:
        out.append(f"**{len(persist)} situation(s) d'alerte persistante(s)** (au moins deux mois du trimestre) : voir la section 8.")
    return out


def generer(tdb, trimestre=None, province=None, dossier_logos=None):
    D = Donnees(tdb, province)
    if not D.mois:
        raise SystemExit("Aucune donnée club × mois dans le fichier : rien à rapporter.")
    if not trimestre:  # par défaut : le dernier trimestre complet, sinon le plus récent
        complets = [q for q in sorted({trimestre_de(m) for m in D.mois}) if all(m in D.mois for m in mois_du_trimestre(q))]
        trimestre = complets[-1] if complets else trimestre_de(D.mois[-1])
    t = trimestre
    if not re.match(r"^\d{4}-T[1-4]$", t):
        raise SystemExit(f"Trimestre « {t} » non reconnu : écrivez par exemple 2027-T1.")
    mois = [m for m in mois_du_trimestre(t) if m in D.mois]
    if not mois:
        dispo = sorted({trimestre_de(m) for m in D.mois})
        raise SystemExit(f"Aucune donnée pour {t}. Trimestres disponibles : {', '.join(dispo)}")
    cs = D.clubs()
    if not cs:
        raise SystemExit(f"Aucun club pour la province « {province} ». Provinces : {', '.join(D.provinces)}")
    tp = trimestre_precedent(t)
    mois_p = [m for m in mois_du_trimestre(tp) if m in D.mois]
    k = indicateurs_periode(D, cs, mois)
    kp = indicateurs_periode(D, cs, mois_p) if mois_p else None
    persist = alertes_persistantes(D, mois)
    champ = province or "Kasaï 1 et Kasaï 2"
    titre = f"Rapport trimestriel de suivi – {trimestre_label(t, True)}"
    doc = Document(titre, f"Clubs des filles PAAF · {titre} · {champ}")
    RM.entete(doc, tdb, titre, f"Période : **{trimestre_label(t)}** · Champ : **{champ}** · Destinataires : PAAF, MINEDU-NC/DEVC, Banque mondiale", dossier_logos)
    if len(mois) < 3:
        doc.ajouter(encadre("Trimestre incomplet", [f"Données disponibles pour {len(mois)} mois sur 3 : {', '.join(RM.mois_label(m) for m in mois)}. "
                                                    "Les chiffres du trimestre seront complétés à la prochaine mise à jour."], fond="FBF0DC", bord="8A5A00"))
    entete_mois = [RM.mois_label(m) for m in mois]

    # 1. résumé
    doc.ajouter(para("1. Résumé", style="Heading1"))
    for x in messages(D, k, kp, tp, mois, persist):
        doc.ajouter(puce(x))
    doc.ajouter(para(apres=40), a_completer("Appréciation générale de l'équipe S&E",
                                            "Avancement global, faits marquants du trimestre, principaux résultats et principales préoccupations.", 3))

    # 2. avancement vers les cibles du projet
    doc.ajouter(para("2. Avancement vers les cibles du projet", style="Heading1"))
    P = D.param
    fo = {f["label"]: f for f in D.formation()}
    lignes = [
        ("Écoles avec au moins un club opérationnel", k["ecoles_actives"], P["cible_ecoles"]),
        ("Clubs opérationnels", k["clubs_ops"], P["cible_clubs"]),
        ("Filles inscrites dans les clubs", k["filles"], P["cible_filles"]),
    ]
    for lab in ("Formateurs provinciaux", "Animatrices"):
        f = fo.get(lab)
        if f and f["cible"]:
            lignes.append((f"{lab} certifié(e)s", f["certifies"], f["cible"]))
    doc.ajouter(tableau(["Indicateur de couverture", "Réalisé", "Cible", "Avancement", ""],
                        [[lab, {"t": nombre(v), "align": "right"}, {"t": nombre(c), "align": "right"}, barre(pct(v, c), 2400), {"t": pc(pct(v, c)), "align": "right"}]
                         for lab, v, c in lignes], [3600, 1200, 1200, 2638, 1000]))
    doc.ajouter(para(f"Couverture moyenne du curriculum à la fin du trimestre : **{pc(k['ua_pct'])}** des séances prévues "
                     "(37 séances pour les 12-14 ans, 38 pour les 15-18 ans). Filles en situation de handicap : "
                     f"{pc(k['handicap_pct'])} des inscrites.", taille=18))

    # 3. indicateurs du trimestre
    doc.ajouter(para("3. Indicateurs du trimestre", style="Heading1"))
    doc.ajouter(para("Flux (séances, participation, rapports, supervision, protection) : cumul des mois du trimestre. "
                     "Stocks (clubs, assiduité, rétention, curriculum) : situation à la fin du trimestre.", taille=16, couleur=TEXTE_DOUX, italique=True))
    lignes = []
    for groupe, inds in INDICATEURS:
        lignes.append([{"t": groupe, "gras": True, "fond": "F7F3F8"}] + [{"t": "", "fond": "F7F3F8"}] * 5)
        for nom, cle, unite in inds:
            v, vp = k.get(cle), (kp or {}).get(cle)
            lignes.append([nom, {"t": valeur(vp, unite), "align": "right"}, {"t": valeur(v, unite), "align": "right", "gras": True},
                           evolution(diff(v, vp)) if unite != "min" else {"t": "—", "align": "center"},
                           {"t": texte_cible(cle), "align": "center"}, case_etat(cle, v)])
    doc.ajouter(tableau(["Indicateur", trimestre_label(tp, True), trimestre_label(t, True), "Évolution", "Cible", "État"],
                        lignes, [3900, 1250, 1250, 1050, 950, 1238]))

    # 4. mois par mois et par province
    doc.ajouter(para("4. Évolution dans le trimestre et par province", style="Heading1"), para("4.1 Mois par mois", style="Heading2"))
    cles = [("Participation", "part_pct"), ("Exécution", "exec_pct"), ("Assiduité", "assid_pct"), ("Rétention", "retention_pct"),
            ("Écoles visitées", "sup_pct"), ("Clubs observés (2 mois)", "obs_pct"), ("Qualité pédagogique", "qual_moy"), ("Complétude des rapports", "complet_pct")]
    km = [D.indicateurs(cs, m) for m in mois]

    def coloree(cle, v):
        e = etat(cle, v)
        return {"t": pc(v), "align": "center", "fond": COULEURS_ETAT[e][0] if e else None, "couleur": COULEURS_ETAT[e][1] if e else None}
    larg_m = round((LARGEUR - 2700 - 1500) / len(mois))
    doc.ajouter(tableau(["Indicateur"] + entete_mois + ["Trimestre"],
                        [[nom] + [coloree(cle, kk.get(cle)) for kk in km] + [dict(coloree(cle, k.get(cle)), gras=True)] for nom, cle in cles],
                        [2700] + [larg_m] * len(mois) + [LARGEUR - 2700 - larg_m * len(mois)]))
    if not province and len(D.provinces) > 1:
        doc.ajouter(para("4.2 Par province éducationnelle", style="Heading2"))
        kprov = [(p, indicateurs_periode(D, D.clubs(p), mois)) for p in D.provinces]
        lignes = []
        for nom, cle, unite in [("Clubs opérationnels (fin de trimestre)", "clubs_ops", "n"), ("Filles inscrites", "filles", "n"),
                                ("Séances tenues", "seances", "n"), ("Exécution", "exec_pct", "%"), ("Participation", "part_pct", "%"),
                                ("Assiduité", "assid_pct", "%"), ("Rétention", "retention_pct", "%"), ("Écoles visitées", "sup_pct", "%"), ("Clubs observés (2 mois)", "obs_pct", "%"),
                                ("Qualité pédagogique", "qual_moy", "%"), ("Complétude des rapports", "complet_pct", "%"), ("Curriculum couvert", "ua_pct", "%")]:
            lignes.append([nom] + [dict(case_etat(cle, kk.get(cle)), t=valeur(kk.get(cle), unite)) if cle in CIBLES
                                   else {"t": valeur(kk.get(cle), unite), "align": "center"} for _, kk in kprov])
        w = round((LARGEUR - 3600) / len(kprov))
        doc.ajouter(tableau(["Indicateur"] + [p for p, _ in kprov], lignes, [3600] + [w] * len(kprov)))

    # 5. rétention et sorties
    doc.ajouter(para("5. Rétention et sorties du club", style="Heading1"))
    so, so_tot = sorties_periode(D, mois), D.sorties(mois[-1])
    if so_tot["total"]:
        doc.ajouter(para(f"Pendant le trimestre, **{nombre(so['total'])} filles** ont quitté leur club ({nombre(so_tot['total'])} depuis le début). "
                         f"Rétention à la fin du trimestre : **{pc(k['retention_pct'])}** (cible ≥ 80 %). Parmi les sorties du trimestre, "
                         f"{nombre(so['hors_ecole'])} ({pc(so['hors_ecole_pct'])}) concernent des filles qui ne sont plus scolarisées."))
        if so["motifs"]:
            doc.ajouter(tableau(["Motif de sortie (trimestre)", "Filles", "Part"],
                                [[x["label"], {"t": nombre(x["n"]), "align": "right"}, {"t": pc(x["pct"]), "align": "right"}] for x in so["motifs"]],
                                [5638, 2000, 2000]))
        doc.ajouter(para(f"Sorties pour mariage ou grossesse : {nombre(so['cas'])} pendant le trimestre, dont {nombre(so['pf_informe'])} avec le point focal "
                         f"EAS/HS informé ({pc(so['pf_informe_pct'])}; cible 100 %). Depuis le début : {nombre(so_tot['cas'])}, dont {nombre(so_tot['pf_informe'])} informés."))
    else:
        doc.ajouter(para("Aucune sortie de club enregistrée (formulaire F7)."))

    # 6. supervision et qualité
    doc.ajouter(para("6. Supervision et qualité pédagogique", style="Heading1"), para("6.1 Par superviseure (cumul du trimestre)", style="Heading2"))
    doc.ajouter(tableau(["Superviseure", "Écoles suivies", "Visites dues", "Visites faites", "Couverture", "Clubs observés (fin)", "Qualité", "Actions ouvertes", "Clôture"],
                        [[s["superviseure"], {"t": nombre(s["ecoles"]), "align": "right"}, {"t": nombre(s["dues"]), "align": "right"},
                          {"t": nombre(s["visites"]), "align": "right"}, dict(case_etat("sup_pct", s["sup_pct"]), t=pc(s["sup_pct"])),
                          dict(case_etat("obs_pct", s["obs_pct"]), t=pc(s["obs_pct"])),
                          dict(case_etat("qual_moy", s["qual_moy"]), t=pc(s["qual_moy"])), {"t": nombre(s["actions"]), "align": "right"},
                          dict(case_etat("actions_cloture_pct", s["cloture_pct"]), t=pc(s["cloture_pct"]))] for s in superviseures_periode(D, mois)],
                        [1438, 950, 900, 950, 1050, 1100, 1000, 1150, 1100]))
    doc.ajouter(para("Visites dues : une visite par école ayant un club opérationnel et par mois. Clubs observés : situation à la fin du trimestre "
                     "(observation ce mois-ci ou le précédent).", taille=16, couleur=TEXTE_DOUX, italique=True))
    crit = [c for c in criteres_periode(D, mois) if c["score_pct"] is not None]
    if crit:
        doc.ajouter(para("6.2 Grille d'observation : critères du plus faible au plus fort", style="Heading2"))
        doc.ajouter(tableau(None, [[c["label"], barre(c["score_pct"], 3200, couleur="2F6F9F"), {"t": pc(c["score_pct"]), "align": "right"}]
                                   for c in sorted(crit, key=lambda c: c["score_pct"])], [3400, 3400, 2838], bordures=False))
    dif = difficultes_periode(D, mois)
    if dif:
        doc.ajouter(para("6.3 Difficultés signalées par les animatrices", style="Heading2"))
        doc.ajouter(tableau(None, [[x["label"], barre(x["pct"], 3200, couleur="B0893A"), {"t": f"{pc(x['pct'])} des séances ({nombre(x['n'])})", "align": "right"}]
                                   for x in dif[:6]], [3400, 3400, 2838], bordures=False))

    # 7. protection
    doc.ajouter(para("7. Protection et sauvegarde", style="Heading1"))
    doc.ajouter(tableau(["Indicateur", "Trimestre", "Cible", "État"],
                        [[nom, {"t": pc(k.get(c)), "align": "right", "gras": True}, {"t": "100 %", "align": "center"}, case_etat(c, k.get(c))]
                         for nom, c, _ in INDICATEURS[4][1]], [4838, 1600, 1600, 1600]))
    doc.ajouter(para(f"Situations où le protocole d'orientation devait s'appliquer : {nombre(k['protocole_cas'])} pendant le trimestre. "
                     "Le détail des cas reste confidentiel et suivi par le point focal EAS/HS.", taille=18))

    # 8. alertes persistantes
    doc.ajouter(para("8. Alertes persistantes", style="Heading1"))
    if len(mois) < 2:
        doc.ajouter(para("Un seul mois de données : la persistance des alertes sera analysée au prochain rapport."))
    elif persist:
        doc.ajouter(para("Alertes rouges ou orange revenues au moins deux mois du trimestre : elles demandent une décision au niveau provincial.", taille=18, garder=True))
        noms_g = {1: ("Rouge", "FBE3E1", "A3261E"), 2: ("Orange", "FBF0DC", "8A5A00")}
        doc.ajouter(tableau(["Gravité", "Alerte", "Club", "Superviseure", "Mois concernés", "Mesure proposée"],
                            [[{"t": noms_g[g][0], "fond": noms_g[g][1], "couleur": noms_g[g][2], "gras": True, "align": "center"}, typ, cible, det,
                              ", ".join(MOIS[int(m[5:]) - 1] for m in mm), ""] for g, typ, cible, det, mm in persist],
                            [900, 2300, 1100, 1500, 1900, 1938]))
    else:
        doc.ajouter(para("Aucune alerte n'est revenue deux mois de suite dans le trimestre."))

    num = 9
    # 9. résultats auprès des filles (F5)
    enq_c, enq_k = enquete(D, "club"), enquete(D, "comparaison")
    if enq_c or enq_k:
        doc.ajouter(para(f"{num}. Résultats auprès des filles (questionnaire F5)", style="Heading1"))
        doc.ajouter(para("Résultats cumulés des vagues d'enquête déjà réalisées. Les écoles de comparaison sont des écoles de la cohorte 2 enquêtées avant le démarrage "
                         "de leurs clubs.", taille=18, garder=True))
        lignes = []
        for grp, liste in (("Écoles avec club", enq_c), ("Écoles de comparaison", enq_k)):
            for e in liste:
                lignes.append([e["label"], grp, {"t": nombre(e["n"]), "align": "right"}, {"t": pc(e["conn_pct"]), "align": "right"},
                               {"t": pc(e["autoeff"], ""), "align": "right"}, {"t": pc(e["services_pct"]), "align": "right"},
                               {"t": pc(e["allo_pct"]), "align": "right"}, {"t": pc(e["espace_pct"]), "align": "right"},
                               {"t": pc(e["absence_regles_pct"]), "align": "right"}])
        doc.ajouter(tableau(["Vague", "Groupe", "Filles", "Connais\u00adsances (%)", "Auto\u00adefficacité (score)", "Connaît 2 sources d'aide",
                             "Connaît la ligne d'écoute", "En sécurité au club", "Absence liée aux règles"], lignes,
                            [1400, 1350, 700, 1050, 1150, 1000, 1000, 1000, 988]))
        num += 1
    # maintien scolaire (F8)
    sco = scolarite(D)
    if sco:
        doc.ajouter(para(f"{num}. Maintien scolaire à la rentrée (F8)", style="Heading1"))
        doc.ajouter(tableau(["Année scolaire", "Membres suivies", "Maintien scolaire", "Réinscrites dans la même école", "Non-membres réinscrites", "Non réinscrites"],
                            [[s["annee"].replace("a", "").replace("_", "-"), {"t": nombre(s["suivies"]), "align": "right"}, {"t": pc(s["maintien_pct"]), "align": "right"},
                              {"t": pc(s["meme_ecole_pct"]), "align": "right"}, {"t": pc(s["non_membres_pct"]), "align": "right"},
                              {"t": nombre(s["non_reinscrite"]), "align": "right"}] for s in sco], [1700, 1500, 1500, 1800, 1700, 1438]))
        num += 1

    # parties rédigées
    doc.ajouter(para(f"{num}. Difficultés, mesures prises et leçons apprises [À compléter]", style="Heading1"))
    doc.ajouter(tableau(["Difficulté rencontrée", "Mesure prise ou proposée", "Responsable", "Statut"], [["", "", "", ""] for _ in range(4)],
                        [3200, 3200, 1700, 1538]))
    doc.ajouter(a_completer("Leçons apprises", "Ce qui marche et pourrait être étendu ; ce qui doit être adapté dans l'approche des clubs.", 2))
    num += 1
    doc.ajouter(para(f"{num}. Priorités du trimestre suivant [À compléter]", style="Heading1"))
    doc.ajouter(tableau(["N°", "Priorité", "Résultat attendu", "Responsable", "Échéance"], [[str(i), "", "", "", ""] for i in range(1, 6)],
                        [500, 3200, 2800, 1700, 1438]))

    doc.ajouter(para("Annexe – Définitions et sources", style="Heading1"))
    RM.annexe_definitions(doc, [
        ["Indicateurs du trimestre", "Flux : cumul des trois mois (par exemple participation = présences du trimestre ÷ présences possibles du trimestre). "
                                     "Stocks : situation à la fin du trimestre.", "—"],
        ["Écoles visitées (trimestre)", "Visites faites ÷ visites dues (une visite par école ayant un club opérationnel et par mois)", "F4"],
    ])
    return doc, t


def main():
    ici = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Rapport trimestriel de suivi (Word) à partir de tableau_de_bord.json")
    ap.add_argument("--trimestre", help="AAAA-Tn, par exemple 2027-T1 (par défaut : le dernier trimestre complet des données)")
    ap.add_argument("--province", help="« Kasaï 1 » ou « Kasaï 2 » (par défaut : les deux)")
    ap.add_argument("--entree", default=os.path.join(ici, "export_tableau", "tableau_de_bord.json"))
    ap.add_argument("--sortie", default=os.path.join(ici, "rapports"))
    a = ap.parse_args()
    if not os.path.exists(a.entree):
        sys.exit(f"Fichier introuvable : {a.entree}\nLancez d'abord scto_vers_tableau.py.")
    tdb = json.load(open(a.entree, encoding="utf-8"))
    province = RM.trouver_province(tdb, a.province) if a.province else None
    doc, t = generer(tdb, a.trimestre.upper() if a.trimestre else None, province, os.path.join(ici, "logos"))
    os.makedirs(a.sortie, exist_ok=True)
    suffixe = "" if not province else "_" + re.sub(r"[^A-Za-z0-9]+", "_", province.replace("ï", "i")).strip("_")
    chemin = os.path.join(a.sortie, f"Rapport_trimestriel_{t}{suffixe}.docx")
    doc.enregistrer(chemin)
    print(f"Rapport prêt : {chemin}")
    print("Relisez-le, complétez les passages [À compléter], puis enregistrez-le en PDF pour l'envoi.")


if __name__ == "__main__":
    main()
