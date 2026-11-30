# -*- coding: utf-8 -*-
"""
Rapport annuel (année scolaire) ou semestriel des clubs des filles (PAAF Kasaï) en Word (.docx), pour le comité de pilotage,
le PAAF, le MINEDU-NC/DEVC et la Banque mondiale. Il réunit le suivi (tableau de bord) et l'évaluation des effets (questionnaire F5).

Entrées (à côté du script) :
  - export_tableau/tableau_de_bord.json, produit par scto_vers_tableau.py (obligatoire) ;
  - exports_surveycto : l'export CSV de F5 et, si elle existe, ecoles_echantillon.csv (facultatifs ; sans eux, la partie F5
    reprend seulement les moyennes du tableau de bord, sans intervalles de confiance ni estimation de l'effet).
Sortie  : rapports/Rapport_annuel_<année>[_S<n>][_<province>].docx, et F5_par_ecole_<année>.csv (moyennes par école, à garder).

Année scolaire AAAA-AAAA : de septembre à août. Semestre 1 : septembre à février ; semestre 2 : mars à août.
Trimestres scolaires : septembre à décembre, janvier à mars, avril à août.
Indicateurs de la période : flux (séances, participation, rapports, supervision, protection) cumulés ; stocks (clubs, filles,
assiduité, rétention, curriculum) à la fin de la période.

Python 3.8+ ; aucune bibliothèque à installer ; à placer avec rapport_mensuel.py, rapport_trimestriel.py et evaluation_f5.py.
Utilisation :
  - bouton ▶ de VS Code : année scolaire du dernier mois des données, toutes provinces ;
  - en ligne de commande : python rapport_annuel.py --annee 2026-2027 [--semestre 2] [--province 1]
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rapport_mensuel as RM  # noqa: E402
import rapport_trimestriel as RT  # noqa: E402
import evaluation_f5 as F5  # noqa: E402
from rapport_mensuel import (Donnees, Document, para, puce, tableau, barre, encadre, nombre, pc, evolution, case_etat, texte_cible,  # noqa: E402
                             etat, diff, valeur, pct, objets, COULEURS_ETAT, INDICATEURS, CIBLES, LARGEUR, TEXTE_DOUX, MOIS)

TRIMESTRES_SCOLAIRES = [("1er trimestre (sept.–déc.)", [9, 10, 11, 12]), ("2e trimestre (janv.–mars)", [1, 2, 3]), ("3e trimestre (avr.–août)", [4, 5, 6, 7, 8])]


def annee_de(m):
    a, mm = int(m[:4]), int(m[5:7])
    return f"{a}-{a + 1}" if mm >= 9 else f"{a - 1}-{a}"


def mois_de_periode(annee, semestre=None):
    a = int(annee[:4])
    mois = [f"{a}-{m:02d}" for m in range(9, 13)] + [f"{a + 1}-{m:02d}" for m in range(1, 9)]
    return mois[:6] if semestre == 1 else mois[6:] if semestre == 2 else mois


def periode_precedente(annee, semestre=None):
    a = int(annee[:4])
    if semestre == 2:
        return annee, 1
    if semestre == 1:
        return f"{a - 1}-{a}", 2
    return f"{a - 1}-{a}", None


def libelle(annee, semestre=None):
    return f"année scolaire {annee}" if not semestre else f"{'1er' if semestre == 1 else '2e'} semestre de l'année scolaire {annee}"


def court(annee, semestre=None):
    return annee if not semestre else f"S{semestre} {annee}"


def clubs_cohorte(D, cohorte):
    return [c for c in D.clubs() if (c.get("cohorte") or "") == cohorte]


def f5_depuis_tableau(doc, D, num):
    """Sans l'export F5 : moyennes agrégées du tableau de bord (sans intervalles de confiance)."""
    doc.ajouter(para(f"{num}. Résultats auprès des filles (questionnaire F5)", style="Heading1"))
    lignes = []
    for groupe, nom in (("club", "Écoles avec club"), ("comparaison", "Écoles de comparaison")):
        for e in RT.enquete(D, groupe):
            lignes.append([e["label"], nom, {"t": nombre(e["n"]), "align": "right"}, {"t": pc(e["conn_pct"], ""), "align": "right"},
                           {"t": pc(e["autoeff"], ""), "align": "right"}, {"t": pc(e["services_pct"]), "align": "right"}, {"t": pc(e["allo_pct"]), "align": "right"},
                           {"t": pc(e["espace_pct"]), "align": "right"}, {"t": pc(e["absence_regles_pct"]), "align": "right"}])
    if lignes:
        doc.ajouter(tableau(["Vague", "Groupe", "Filles", "Connais­sances (points)", "Confiance en soi (/20)", "Sources d'aide", "Allô École", "En sécurité au club",
                             "Absence liée aux règles"], lignes, [1400, 1350, 700, 1050, 1150, 1000, 1000, 1000, 988]))
    else:
        doc.ajouter(para("Aucune donnée du questionnaire F5 pour la période."))
    doc.ajouter(encadre("Analyse complète non disponible", [
        "L'export du questionnaire F5 n'a pas été trouvé dans le dossier exports_surveycto : ces moyennes viennent du tableau de bord, sans intervalles de "
        "confiance, sans contrôle de l'équilibre des groupes ni estimation de l'effet des clubs. Placez l'export F5 (et ecoles_echantillon.csv) dans "
        "exports_surveycto, puis relancez le rapport."], fond="FBF0DC", bord="8A5A00"))


def generer(tdb, annee=None, semestre=None, province=None, dossier_logos=None, chemin_f5=None, chemin_ecoles=None):
    D = Donnees(tdb, province)
    if not D.mois:
        raise SystemExit("Aucune donnée club × mois dans le fichier : rien à rapporter.")
    annee = annee or annee_de(D.mois[-1])
    if not re.match(r"^\d{4}-\d{4}$", annee) or int(annee[5:]) != int(annee[:4]) + 1:
        raise SystemExit(f"Année scolaire « {annee} » non reconnue : écrivez par exemple 2026-2027.")
    periode = mois_de_periode(annee, semestre)
    mois = [m for m in periode if m in D.mois]
    if not mois:
        raise SystemExit(f"Aucune donnée de suivi pour l'{libelle(annee, semestre)}. Mois disponibles : {D.mois[0]} à {D.mois[-1]}.")
    cs = D.clubs()
    if not cs:
        raise SystemExit(f"Aucun club pour la province « {province} ».")
    ap, sp = periode_precedente(annee, semestre)
    mois_p = [m for m in mois_de_periode(ap, sp) if m in D.mois]
    k = RT.indicateurs_periode(D, cs, mois)
    kp = RT.indicateurs_periode(D, cs, mois_p) if mois_p else None
    champ = province or "Kasaï 1 et Kasaï 2"
    titre = f"Rapport {'annuel' if not semestre else 'semestriel'} – {court(annee, semestre)}"
    doc = Document(titre, f"Clubs des filles PAAF · {titre} · {champ}")
    RM.entete(doc, tdb, titre, f"Période : **{libelle(annee, semestre)}** · Champ : **{champ}** · Destinataires : comité de pilotage, PAAF, MINEDU-NC/DEVC, "
                               "Banque mondiale", dossier_logos)
    if len(mois) < len(periode):
        doc.ajouter(encadre("Période incomplète", [f"Données de suivi disponibles pour {len(mois)} mois sur {len(periode)} "
                                                   f"({RM.mois_label(mois[0])} à {RM.mois_label(mois[-1])}). Le rapport fait le point à cette date."],
                            fond="FBF0DC", bord="8A5A00"))

    # F5 : export individuel si disponible
    vagues, cadre = ({}, None)
    if chemin_f5:
        vagues, cadre = F5.charger(chemin_f5, chemin_ecoles, periode)
        if province:
            code = {v: c for c, v in F5.PROVINCES.items()}.get(province, province)
            vagues = {v: ([f for f in fs if f["province"] in (province, code)], qc) for v, (fs, qc) in vagues.items()}
            vagues = {v: x for v, x in vagues.items() if len({f["ecole"] for f in x[0]}) >= 2}
            if cadre:
                cadre = {e: c for e, c in cadre.items() if F5.PROVINCES.get(c.get("province"), c.get("province")) == province}

    # 1. résumé
    doc.ajouter(para("1. Résumé", style="Heading1"))
    msgs = []
    P = D.param
    msgs.append(f"**{nombre(k['clubs_ops'])} clubs opérationnels** dans {nombre(k['ecoles_actives'])} écoles à la fin de la période "
                f"({pc(pct(k['clubs_ops'], P['cible_clubs']))} de la cible de {nombre(P['cible_clubs'])}) ; **{nombre(k['filles'])} filles inscrites** "
                f"({pc(pct(k['filles'], P['cible_filles']))} de la cible de {nombre(P['cible_filles'])}) ; {nombre(k['seances'])} séances tenues.")
    for nom, cle in (("Participation", "part_pct"), ("Assiduité", "assid_pct"), ("Rétention", "retention_pct"), ("Supervision", "sup_pct"),
                     ("Qualité pédagogique", "qual_moy")):
        v = k.get(cle)
        if v is not None:
            e = {"ok": "cible atteinte", "attention": "sous la cible", "alerte": "sous le seuil d'alerte"}.get(etat(cle, v), "")
            d = diff(v, (kp or {}).get(cle))
            msgs.append(f"{nom} : **{pc(v)}** ({e}, cible {texte_cible(cle)})" + ("." if d is None else
                        f", {'+' if d >= 0 else '−'}{pc(abs(d), ' point' + ('s' if abs(d) >= 2 else ''))} par rapport à la période précédente."))
    if "baseline" in vagues and "final" in vagues:
        e = F5.effet(vagues["baseline"][0], vagues["final"][0], "conn")
        if e:
            msgs.append(f"**Effet des clubs sur les connaissances** : {F5.ecart(e['d'], 'pts')} par rapport aux écoles de comparaison "
                        f"(IC 95 % : {F5.dec(e['bas'])} à {F5.dec(e['haut'])} ; {'démontré' if e['p'] < 0.05 else 'non démontré'} au seuil de 5 %).")
    elif "baseline" in vagues:
        fb = vagues["baseline"][0]
        b = F5.estimer(F5.obs(fb, "conn"))
        msgs.append(f"Situation de référence (baseline) : score de connaissances de **{F5.fmt(b['m'], 'pts')} points** sur 100 ; l'effet des clubs sera estimé "
                    "après la vague finale.")
    for m_ in msgs:
        doc.ajouter(puce(m_))
    doc.ajouter(para(apres=40), RT.a_completer("Appréciation générale de l'équipe S&E", "Principaux résultats, faits marquants de la période, préoccupations.", 3))

    # 2. avancement
    doc.ajouter(para("2. Avancement vers les cibles du projet", style="Heading1"))
    fo = {f["label"]: f for f in D.formation()}
    lignes = [("Écoles avec au moins un club opérationnel", k["ecoles_actives"], P["cible_ecoles"]), ("Clubs opérationnels", k["clubs_ops"], P["cible_clubs"]),
              ("Filles inscrites dans les clubs", k["filles"], P["cible_filles"])]
    for lab in ("Formateurs provinciaux", "Animatrices"):
        f = fo.get(lab)
        if f and f["cible"]:
            lignes.append((f"{lab} certifié(e)s", f["certifies"], f["cible"]))
    doc.ajouter(tableau(["Indicateur de couverture", "Réalisé", "Cible", "Avancement", ""],
                        [[lab, {"t": nombre(v), "align": "right"}, {"t": nombre(c), "align": "right"}, barre(pct(v, c), 2400), {"t": pc(pct(v, c)), "align": "right"}]
                         for lab, v, c in lignes], [3600, 1200, 1200, 2638, 1000]))
    cohortes = sorted({c.get("cohorte") for c in cs if c.get("cohorte")})
    if len(cohortes) > 1:
        doc.ajouter(para("Par cohorte de déploiement", gras=True, couleur="4A4352", avant=160, apres=60, garder=True))
        kc = [(c, RT.indicateurs_periode(D, clubs_cohorte(D, c), mois)) for c in cohortes]
        doc.ajouter(tableau(["Cohorte", "Clubs opérationnels", "Filles inscrites", "Séances tenues", "Participation", "Rétention", "Curriculum couvert"],
                            [[c, {"t": nombre(x["clubs_ops"]), "align": "right"}, {"t": nombre(x["filles"]), "align": "right"}, {"t": nombre(x["seances"]), "align": "right"},
                              dict(case_etat("part_pct", x["part_pct"]), t=pc(x["part_pct"])), dict(case_etat("retention_pct", x["retention_pct"]), t=pc(x["retention_pct"])),
                              {"t": pc(x["ua_pct"]), "align": "right"}] for c, x in kc], [1638, 1300, 1300, 1300, 1400, 1300, 1400]))

    # 3. indicateurs de la période
    doc.ajouter(para("3. Indicateurs de la période", style="Heading1"))
    doc.ajouter(para("Flux (séances, participation, rapports, supervision, protection) : cumul de la période. Stocks (clubs, assiduité, rétention, curriculum) : "
                     "situation à la fin de la période.", taille=16, couleur=TEXTE_DOUX, italique=True))
    lignes = []
    for groupe, inds in INDICATEURS:
        lignes.append([{"t": groupe, "gras": True, "fond": "F7F3F8"}] + [{"t": "", "fond": "F7F3F8"}] * 5)
        for nom, cle, unite in inds:
            v, vp = k.get(cle), (kp or {}).get(cle)
            lignes.append([nom, {"t": valeur(vp, unite), "align": "right"}, {"t": valeur(v, unite), "align": "right", "gras": True},
                           evolution(diff(v, vp)) if unite != "min" else {"t": "—", "align": "center"}, {"t": texte_cible(cle), "align": "center"}, case_etat(cle, v)])
    doc.ajouter(tableau(["Indicateur", court(ap, sp), court(annee, semestre), "Évolution", "Cible", "État"], lignes, [3900, 1250, 1250, 1050, 950, 1238]))

    # 4. évolution
    doc.ajouter(para("4. Évolution dans la période", style="Heading1"), para("4.1 Par trimestre scolaire", style="Heading2"))
    tri = []
    for nom, mm in TRIMESTRES_SCOLAIRES:
        ms = [m for m in mois if int(m[5:7]) in mm]
        if ms:
            tri.append((nom, RT.indicateurs_periode(D, cs, ms)))
    cles = [("Clubs opérationnels (fin)", "clubs_ops", "n"), ("Séances tenues", "seances", "n"), ("Participation", "part_pct", "%"), ("Exécution", "exec_pct", "%"),
            ("Assiduité (fin)", "assid_pct", "%"), ("Rétention (fin)", "retention_pct", "%"), ("Supervision", "sup_pct", "%"), ("Qualité pédagogique", "qual_moy", "%"),
            ("Complétude des rapports", "complet_pct", "%")]

    def cel(cle, v, unite, gras=False):
        e = etat(cle, v) if unite == "%" else None
        return {"t": valeur(v, unite), "align": "center", "gras": gras, "fond": COULEURS_ETAT[e][0] if e else None, "couleur": COULEURS_ETAT[e][1] if e else None}
    lt = round((LARGEUR - 2700 - 1500) / max(1, len(tri)))
    doc.ajouter(tableau(["Indicateur"] + [n_ for n_, _ in tri] + ["Période"], [[nom] + [cel(c, x.get(c), u) for _, x in tri] + [cel(c, k.get(c), u, True)]
                                                                            for nom, c, u in cles], [2700] + [lt] * len(tri) + [LARGEUR - 2700 - lt * len(tri)]))
    if not province and len(D.provinces) > 1:
        doc.ajouter(para("4.2 Par province éducationnelle", style="Heading2"))
        kprov = [(p, RT.indicateurs_periode(D, D.clubs(p), mois)) for p in D.provinces]
        w = round((LARGEUR - 3600) / len(kprov))
        doc.ajouter(tableau(["Indicateur"] + [p for p, _ in kprov],
                            [[nom] + [dict(case_etat(c, x.get(c)), t=valeur(x.get(c), u)) if c in CIBLES else {"t": valeur(x.get(c), u), "align": "center"} for _, x in kprov]
                             for nom, c, u in cles + [("Filles inscrites", "filles", "n"), ("Curriculum couvert", "ua_pct", "%")]], [3600] + [w] * len(kprov)))

    # 5. rétention, sorties, maintien scolaire
    doc.ajouter(para("5. Rétention, sorties et maintien scolaire", style="Heading1"))
    so, so_tot = RT.sorties_periode(D, mois), D.sorties(mois[-1])
    if so_tot["total"]:
        doc.ajouter(para(f"Pendant la période, **{nombre(so['total'])} filles** ont quitté leur club ; rétention à la fin de la période : **{pc(k['retention_pct'])}** "
                         f"(cible ≥ 80 %). {nombre(so['hors_ecole'])} de ces filles ({pc(so['hors_ecole_pct'])}) ne sont plus scolarisées. Sorties pour mariage ou "
                         f"grossesse : {nombre(so['cas'])}, dont {nombre(so['pf_informe'])} avec le point focal EAS/HS informé ({pc(so['pf_informe_pct'])} ; cible 100 %)."))
        if so["motifs"]:
            doc.ajouter(tableau(["Motif de sortie", "Filles", "Part"], [[x["label"], {"t": nombre(x["n"]), "align": "right"}, {"t": pc(x["pct"]), "align": "right"}]
                                                                        for x in so["motifs"]], [5638, 2000, 2000]))
    else:
        doc.ajouter(para("Aucune sortie de club enregistrée (formulaire F7)."))
    sco = RT.scolarite(D)
    if sco:
        doc.ajouter(para("Maintien scolaire à la rentrée (F8)", gras=True, couleur="4A4352", avant=160, apres=60, garder=True))
        doc.ajouter(tableau(["Année scolaire", "Membres suivies", "Maintien scolaire", "Réinscrites dans la même école", "Non-membres réinscrites", "Non réinscrites"],
                            [[s["annee"].replace("a", "").replace("_", "-"), {"t": nombre(s["suivies"]), "align": "right"}, {"t": pc(s["maintien_pct"]), "align": "right"},
                              {"t": pc(s["meme_ecole_pct"]), "align": "right"}, {"t": pc(s["non_membres_pct"]), "align": "right"},
                              {"t": nombre(s["non_reinscrite"]), "align": "right"}] for s in sco], [1700, 1500, 1500, 1800, 1700, 1438]))
    else:
        doc.ajouter(para("Le maintien scolaire sera mesuré à la rentrée suivante avec le formulaire F8.", taille=18))

    # 6. supervision et qualité
    doc.ajouter(para("6. Supervision et qualité pédagogique", style="Heading1"))
    doc.ajouter(tableau(["Superviseure", "Clubs suivis", "Visites dues", "Visites faites", "Couverture", "Qualité", "Actions ouvertes", "Clôture"],
                        [[s["superviseure"], {"t": nombre(s["clubs"]), "align": "right"}, {"t": nombre(s["ops_mois"]), "align": "right"},
                          {"t": nombre(s["visites"]), "align": "right"}, dict(case_etat("sup_pct", s["sup_pct"]), t=pc(s["sup_pct"])),
                          dict(case_etat("qual_moy", s["qual_moy"]), t=pc(s["qual_moy"])), {"t": nombre(s["actions"]), "align": "right"},
                          dict(case_etat("actions_cloture_pct", s["cloture_pct"]), t=pc(s["cloture_pct"]))] for s in RT.superviseures_periode(D, mois)],
                        [1938, 1050, 1050, 1100, 1200, 1100, 1100, 1100]))
    crit = [c for c in RT.criteres_periode(D, mois) if c["score_pct"] is not None]
    if crit:
        doc.ajouter(para("Grille d'observation : critères du plus faible au plus fort", gras=True, couleur="4A4352", avant=160, apres=60, garder=True))
        doc.ajouter(tableau(None, [[c["label"], barre(c["score_pct"], 3200, couleur="2F6F9F"), {"t": pc(c["score_pct"]), "align": "right"}]
                                   for c in sorted(crit, key=lambda c: c["score_pct"])], [3400, 3400, 2838], bordures=False))
    durables = [a for a in RT.alertes_persistantes(D, mois) if len(a[4]) >= 3]
    if durables:
        doc.ajouter(para("Clubs en difficulté durable (alerte au moins trois mois de la période)", gras=True, couleur="4A4352", avant=160, apres=60, garder=True))
        doc.ajouter(tableau(["Alerte", "Club", "Superviseure", "Mois", "Mesure prise ou proposée"],
                            [[typ, cible, det, nombre(len(mm)), ""] for _, typ, cible, det, mm in durables], [2600, 1300, 1500, 900, 3338]))

    # 7. protection
    doc.ajouter(para("7. Protection et sauvegarde", style="Heading1"))
    doc.ajouter(tableau(["Indicateur", court(annee, semestre), "Cible", "État"],
                        [[nom, {"t": pc(k.get(c)), "align": "right", "gras": True}, {"t": "100 %", "align": "center"}, case_etat(c, k.get(c))]
                         for nom, c, _ in INDICATEURS[4][1]], [4838, 1600, 1600, 1600]))
    doc.ajouter(para(f"Situations où le protocole d'orientation devait s'appliquer : {nombre(k['protocole_cas'])} pendant la période. Le détail des cas reste "
                     "confidentiel et suivi par le point focal EAS/HS.", taille=18))

    # 8. formation
    fo_l = D.formation()
    num = 8
    if fo_l:
        doc.ajouter(para("8. Formation des formateurs et des animatrices (cumul)", style="Heading1"))
        doc.ajouter(tableau(["Niveau", "Formés", "dont femmes", "Score pré", "Score post", "Gain", "Certifiés", "Cible", "Présence"],
                            [[f["label"], {"t": nombre(f["formes"]), "align": "right"}, {"t": nombre(f["femmes"]), "align": "right"},
                              {"t": pc(f["moy_pre"], ""), "align": "right"}, {"t": pc(f["moy_post"], ""), "align": "right"},
                              {"t": "—" if f["gain"] is None else "+" + pc(f["gain"], ""), "align": "right"}, {"t": nombre(f["certifies"]), "align": "right"},
                              {"t": nombre(f["cible"]), "align": "right"}, {"t": pc(f["presence_pct"]), "align": "right"}] for f in fo_l],
                            [2238, 850, 950, 900, 900, 750, 950, 1000, 1150]))
        num += 1

    # 9. F5
    res = None
    if vagues:
        res = F5.sections(doc, vagues, cadre, num)
    else:
        f5_depuis_tableau(doc, D, num)
    num += 1

    # parties rédigées
    doc.ajouter(para(f"{num}. Leçons apprises et durabilité [À compléter]", style="Heading1"))
    doc.ajouter(RT.a_completer("Ce qui a marché", "Approches, outils ou pratiques à garder et à étendre à la cohorte 2.", 2),
                RT.a_completer("Ce qui doit changer", "Difficultés récurrentes et adaptations nécessaires (curriculum, animation, supervision, données).", 2),
                RT.a_completer("Durabilité", "Appropriation par les écoles et les PROVED ; ce qui continuera après le projet.", 2))
    num += 1
    doc.ajouter(para(f"{num}. Recommandations et priorités de la période suivante [À compléter]", style="Heading1"))
    doc.ajouter(tableau(["N°", "Recommandation ou priorité", "Destinataire", "Responsable", "Échéance"], [[str(i), "", "", "", ""] for i in range(1, 7)],
                        [500, 3700, 1800, 1800, 1838]))

    doc.ajouter(para("Annexe A – Définitions des indicateurs de suivi", style="Heading1"))
    RM.annexe_definitions(doc, [["Indicateurs de la période", "Flux : cumul des mois de la période ; stocks : situation à la fin de la période.", "—"],
                                ["Supervision de la période", "Visites faites ÷ visites dues (un passage par club opérationnel et par mois)", "F4"]])
    if res:
        F5.annexe(doc, res, "B")
    return doc, court(annee, semestre).replace(" ", "_"), res


def main():
    ici = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Rapport annuel (année scolaire) ou semestriel, avec l'évaluation des effets (F5)")
    ap.add_argument("--annee", help="année scolaire AAAA-AAAA, par exemple 2026-2027 (par défaut : celle du dernier mois des données)")
    ap.add_argument("--semestre", type=int, choices=[1, 2], help="1 (septembre à février) ou 2 (mars à août) ; sans cette option : toute l'année")
    ap.add_argument("--province", help="« Kasaï 1 » ou « Kasaï 2 » (par défaut : les deux)")
    ap.add_argument("--entree", default=os.path.join(ici, "export_tableau", "tableau_de_bord.json"))
    ap.add_argument("--f5", help="export CSV de F5 (par défaut : trouvé dans exports_surveycto)")
    ap.add_argument("--ecoles", help="liste des écoles de l'échantillon (par défaut : exports_surveycto/ecoles_echantillon.csv)")
    ap.add_argument("--sortie", default=os.path.join(ici, "rapports"))
    a = ap.parse_args()
    if not os.path.exists(a.entree):
        sys.exit(f"Fichier introuvable : {a.entree}\nLancez d'abord scto_vers_tableau.py.")
    tdb = json.load(open(a.entree, encoding="utf-8"))
    province = RM.trouver_province(tdb, a.province) if a.province else None
    dossier_exports = os.path.join(ici, "exports_surveycto")
    if a.f5 and not os.path.exists(a.f5):
        sys.exit(f"Export F5 introuvable : {a.f5}")
    f5 = a.f5 or F5.trouver_f5(dossier_exports)
    ecoles = a.ecoles or (os.path.join(dossier_exports, "ecoles_echantillon.csv") if os.path.exists(os.path.join(dossier_exports, "ecoles_echantillon.csv")) else None)
    doc, nom, res = generer(tdb, a.annee, a.semestre, province, os.path.join(ici, "logos"), f5, ecoles)
    os.makedirs(a.sortie, exist_ok=True)
    suffixe = "" if not province else "_" + re.sub(r"[^A-Za-z0-9]+", "_", province.replace("ï", "i")).strip("_")
    chemin = os.path.join(a.sortie, f"Rapport_{'semestriel' if a.semestre else 'annuel'}_{nom}{suffixe}.docx")
    doc.enregistrer(chemin)
    print(f"Questionnaire F5 : {f5 or 'export introuvable (moyennes du tableau de bord seulement)'} ; liste des écoles : {ecoles or 'absente'}")
    print(f"Rapport prêt : {chemin}")
    if res:
        par_ecole = os.path.join(a.sortie, f"F5_par_ecole_{nom}{suffixe}.csv")
        F5.ecrire_par_ecole(res, par_ecole)
        print(f"Résultats F5 par école : {par_ecole} (à garder)")
    print("Relisez-le, complétez les passages [À compléter], puis enregistrez-le en PDF pour l'envoi.")


if __name__ == "__main__":
    main()
