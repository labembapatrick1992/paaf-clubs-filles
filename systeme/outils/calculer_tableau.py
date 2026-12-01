# -*- coding: utf-8 -*-
"""
Calcule le tableau de bord à partir de la base PAAF S&E et l'enregistre dans la table tableau_de_bord.

Le calcul réutilise tel quel celui de scto_vers_tableau.py (fonction construire), déjà vérifié : les lignes de la base
sont remises dans la forme des soumissions F1 à F8, puis construire() produit exactement le même tableau_de_bord.json.
Le tableau de bord (moteur.js), la carte et les rapports Word fonctionnent donc sans changement.

Lancé automatiquement chaque heure (GitHub Actions, .github/workflows/tableau-de-bord.yml), ou à la main :
  PAAF_DB_URL=… python calculer_tableau.py            → enregistre un nouvel instantané dans la base
  PAAF_DB_URL=… python calculer_tableau.py --fichier tableau_de_bord.json   → écrit aussi le fichier (rapports Word)
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import connexion, lire  # noqa: E402
import scto_vers_tableau as S  # noqa: E402

CRITERES = ["c_prep", "c_obj", "c_methode", "c_particip", "c_inclusion", "c_langue", "c_temps", "c_climat", "c_messages", "c_eval"]


def b(v):
    """Booléen de la base -> '1' / '0' comme dans les exports SurveyCTO."""
    return None if v is None else ("1" if v else "0")


def d(v):
    return None if v is None else v.isoformat()[:10]


def liste(v):
    return " ".join(v or [])


def soumissions(conn):
    """Les lignes de la base, dans la forme des soumissions F1 à F8 attendue par construire()."""
    ecoles = {e["code"]: e for e in lire(conn, "ecoles", "code")}
    clubs = {c["code"]: dict(c, **{"province": ecoles[c["ecole"]]["province"]}) for c in lire(conn, "clubs", "code")}
    personnes = {p["id"]: p for p in lire(conn, "personnes", "code")}

    def club(code):
        c = clubs[code]
        return {"club_id": code, "ecole": c["ecole"], "province": c["province"], "tranche": c["tranche"]}

    f1 = []
    for r in lire(conn, "installations", "recu_le"):
        e = ecoles[clubs[r["club"]]["ecole"]]
        anim = personnes.get(e["animatrice_id"]) or {}
        f1.append(dict(club(r["club"]), milieu=e["milieu"], cohorte=e["cohorte"], animatrice_code=anim.get("code", ""),
                       club_operationnel=b(r["club_operationnel"]), sans_hommes=b(r["sans_hommes"]),
                       **{"gps-Latitude": r["lat"], "gps-Longitude": r["lon"]},
                       today=d(r["date_installation"]), _submissionDate=d(r["recu_le"])))
    f2 = [dict(club(r["club"]), code_fille=r["code_fille"], consent_parent=b(r["consent_parent"]), assent_fille=b(r["assent_fille"]),
               age=r["age"], classe=r["classe"], handicap=b(r["handicap"]), vulnerabilite=liste(r["vulnerabilite"]),
               deja_redouble=b(r["deja_redouble"]), leader=b(r["leader"]), _submissionDate=d(r["recu_le"]))
          for r in lire(conn, "inscriptions", "recu_le")]
    f3 = [dict(club(r["club"]), date_seance=d(r["date_seance"]), num_seance=r["num_seance"], module=r["module"], ua=r["ua"],
               duree=r["duree"], methodes=liste(r["methodes"]), difficultes=liste(r["difficultes"]), presence=liste(r["presence"]),
               nb_presentes=len(r["presence"] or []), nb_inscrites=r["nb_inscrites"], nb_handicap_presentes=r["nb_handicap_presentes"],
               nb_handicap_inscrites=r["nb_handicap_inscrites"], collation=b(r["collation_servie"]),
               contribution_demandee=b(r["contribution_demandee"]), protocole_applique=r["protocole_applique"],
               _submissionDate=d(r["recu_le"]))
          for r in lire(conn, "seances", "recu_le") if r["statut"] != "renvoye"]   # une séance renvoyée attend sa correction
    f4 = []
    for r in lire(conn, "visites", "recu_le"):
        v = dict(club(r["club"]), superviseur_code=r["superviseur_code"], date_visite=d(r["date_visite"]), type_visite=r["type_visite"],
                 seances_prevues_mois=r["seances_prevues_mois"], seances_registre_mois=r["seances_registre_mois"],
                 nb_presentes_compte=r["nb_presentes_compte"], nb_presentes_registre=r["nb_presentes_registre"],
                 consent_complets=b(r["consent_complets"]), registre_secu=b(r["registre_secu"]),
                 nb_actions_closes=r["nb_actions_closes"], nb_actions_precedentes=r["nb_actions_precedentes"], _submissionDate=d(r["recu_le"]))
        for c in CRITERES:
            v[c] = r[c]
        if r["nb_presentes_compte"] is not None and r["nb_presentes_registre"] is not None:
            v["ecart_presence"] = abs(r["nb_presentes_compte"] - r["nb_presentes_registre"])
        if all(r[c] is not None for c in CRITERES):
            v["score_qualite_pct"] = round(sum(r[c] for c in CRITERES) / 20 * 100)
        for i, a in enumerate(r["actions"] or [], 1):
            v[f"probleme_{i}"], v[f"categorie_{i}"], v[f"action_{i}"] = a.get("probleme"), a.get("categorie"), a.get("action")
        f4.append(v)
    f5 = [dict(r["reponses"], vague=r["vague"], groupe=r["groupe"], province=r["province"], ecole=r["ecole"], tranche=r["tranche"])
          for r in lire(conn, "enquete_f5", "recu_le")]
    f6 = [dict(niveau=r["niveau"], participant_code=r["participant_code"], sexe=r["sexe"], province=r["province"], type_test=r["type_test"],
               score=None if r["score"] is None else float(r["score"]), jours_presence=r["jours_presence"], jours_prevus=r["jours_prevus"],
               code_conduite=b(r["code_conduite"]), certifie=b(r["certifie"]))
          for r in lire(conn, "formations", "recu_le")]
    f7 = [dict(club(r["club"]), code_fille=r["code_fille"], date_sortie=d(r["date_sortie"]), motif=r["motif"],
               toujours_scolarisee=b(r["toujours_scolarisee"]), pf_informe=b(r["pf_informe"]), _submissionDate=d(r["recu_le"]))
          for r in lire(conn, "sorties", "recu_le")]
    f8 = [dict(annee=r["annee"], type_fiche=r["type_fiche"], ecole=r["ecole"], province=ecoles[r["ecole"]]["province"], club_id=r["club"],
               code_fille=r["code_fille"], statut=r["statut"], motif_non=r["motif_non"], nb_filles_an_dernier=r["nb_filles_an_dernier"],
               nb_filles_reinscrites=r["nb_filles_reinscrites"], nb_membres_an_dernier=r["nb_membres_an_dernier"],
               _submissionDate=d(r["recu_le"]))
          for r in lire(conn, "suivi_scolaire", "recu_le")]
    return {"f1": f1, "f2": f2, "f3": f3, "f4": f4, "f5": f5, "f6": f6, "f7": f7, "f8": f8}, ecoles, clubs, personnes


def calculer(conn):
    d_, ecoles, clubs, personnes = soumissions(conn)
    tdb = S.construire(d_)
    # le référentiel fait foi pour l'affectation des superviseurs et le type d'animatrice (nouvelle désagrégation)
    cols = tdb["clubs"]["columns"]
    i_club, i_sup = cols.index("club"), cols.index("superviseure")
    cols.append("type_animatrice")
    for row in tdb["clubs"]["rows"]:
        c = clubs.get(row[i_club])
        e = ecoles.get(c["ecole"]) if c else None
        sup = personnes.get(e["superviseur_id"]) if e else None
        anim = personnes.get(e["animatrice_id"]) if e else None
        if sup:
            row[i_sup] = sup["code"]
        row.append((anim or {}).get("type_animatrice"))
    tdb["source"] = "paaf-se"
    return tdb


def main():
    ap = argparse.ArgumentParser(description="Calcule le tableau de bord à partir de la base PAAF S&E")
    ap.add_argument("--fichier", help="écrit aussi le résultat dans ce fichier JSON")
    ap.add_argument("--sans-enregistrer", action="store_true", help="ne pas enregistrer l'instantané dans la base")
    a = ap.parse_args()
    with connexion() as conn:
        tdb = calculer(conn)
        if not a.sans_enregistrer:
            with conn.cursor() as cur:
                cur.execute("insert into tableau_de_bord (donnees) values (%s)", (json.dumps(tdb, ensure_ascii=False),))
                cur.execute("delete from tableau_de_bord where id not in (select id from tableau_de_bord order by id desc limit 48)")
            conn.commit()
    if a.fichier:
        with open(a.fichier, "w", encoding="utf-8") as fh:
            json.dump(tdb, fh, ensure_ascii=False)
    n = len(tdb["clubs"]["rows"])
    print(f"Tableau de bord calculé : {n} clubs, {len(tdb['club_mois']['rows'])} lignes club × mois"
          + ("" if a.sans_enregistrer else " ; instantané enregistré dans la base") + (f" ; fichier {a.fichier}" if a.fichier else ""))


if __name__ == "__main__":
    main()
