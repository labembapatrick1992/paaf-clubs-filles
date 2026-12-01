# -*- coding: utf-8 -*-
"""
Reprise des données SurveyCTO dans la base PAAF S&E (bascule des écoles, ou essai du système avec des données réelles).

Lit les exports CSV « wide » F1 à F8 (dossier exports_surveycto, comme scto_vers_tableau.py) et remplit :
le référentiel (écoles, clubs, animatrices et superviseurs repérés par leur code) puis les saisies.
Relancer l'import ne crée pas de doublon : chaque soumission garde son identifiant (KEY SurveyCTO).

Utilisation (compte de service ou administrateur de la base) :
  PAAF_DB_URL=… python import_surveycto.py chemin/vers/exports_surveycto
"""
import json, os, sys, uuid
from collections import defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import connexion  # noqa: E402
import scto_vers_tableau as S  # noqa: E402

CRITERES = ["c_prep", "c_obj", "c_methode", "c_particip", "c_inclusion", "c_langue", "c_temps", "c_climat", "c_messages", "c_eval"]
ESPACE = uuid.UUID("6f1c2b1e-4a51-4c4b-9a7e-2d1c0a9b8e77")   # identifiants stables tirés de la clé SurveyCTO


def oui(v):
    return {"1": True, "0": False}.get(str(v)) if v not in (None, "") else None


def ent(v):
    return S.entier(v)


def ident(forme, s, i):
    return uuid.uuid5(ESPACE, f"{forme}:{s.get('KEY') or i}:{s.get('club_id') or ''}:{s.get('code_fille') or ''}")


def horodatage(s, i):
    """Date de réception SurveyCTO ; l'ordre du fichier départage les soumissions d'un même jour."""
    j = s.get("_submissionDate") or s.get("today")
    base = datetime.fromisoformat(j) if j else datetime(2000, 1, 1)
    return base + timedelta(microseconds=i)


def importer(conn, d):
    f1, f2, f3, f4, f5, f6, f7, f8 = (d.get(k, []) for k in ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"))
    cur = conn.cursor()
    # ---------------- référentiel
    ecoles = {}
    for s in f1 + f2 + f3 + f4:
        e = s.get("ecole") or (s.get("club_id") or "").rsplit("-", 1)[0]
        if e:
            x = ecoles.setdefault(e, {"province": s.get("province"), "milieu": None, "cohorte": None, "lat": None, "lon": None})
            x["province"] = x["province"] or s.get("province")
    for s in sorted(f1, key=lambda x: x.get("_submissionDate") or ""):
        x = ecoles[s.get("ecole") or s["club_id"].rsplit("-", 1)[0]]
        x.update(milieu=s.get("milieu") or x["milieu"], cohorte=s.get("cohorte") or x["cohorte"])
        lat, lon = S.num(s.get("gps-Latitude")), S.num(s.get("gps-Longitude"))
        if lat is not None and x["lat"] is None:
            x["lat"], x["lon"] = lat, lon
    personnes = {}

    def personne(code, role):
        if code and code not in personnes:
            cur.execute("insert into personnes (code, role) values (%s, %s) on conflict (code) do update set code = excluded.code returning id",
                        (code, role))
            personnes[code] = cur.fetchone()["id"]
        return personnes.get(code)
    anim, sup = {}, {}
    for s in sorted(f1, key=lambda x: x.get("_submissionDate") or ""):
        if s.get("animatrice_code"):
            anim[s.get("ecole")] = s["animatrice_code"]
    for s in sorted(f4, key=lambda x: x.get("date_visite") or ""):
        if s.get("superviseur_code"):
            sup[s.get("ecole") or s["club_id"].rsplit("-", 1)[0]] = s["superviseur_code"]
    for e, x in sorted(ecoles.items()):
        cur.execute("""insert into ecoles (code, province, milieu, cohorte, lat, lon, animatrice_id, superviseur_id)
                       values (%s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (code) do update set province = excluded.province, milieu = excluded.milieu, cohorte = excluded.cohorte,
                         lat = excluded.lat, lon = excluded.lon, animatrice_id = excluded.animatrice_id, superviseur_id = excluded.superviseur_id""",
                    (e, x["province"], x["milieu"], x["cohorte"], x["lat"], x["lon"],
                     personne(anim.get(e), "animatrice"), personne(sup.get(e), "superviseur")))
    clubs = {}
    for s in f1 + f2 + f3 + f4 + f7:
        c = s.get("club_id")
        if c:
            clubs[c] = (s.get("ecole") or c.rsplit("-", 1)[0], s.get("tranche") or c.rsplit("-", 1)[-1])
    for c, (e, t) in sorted(clubs.items()):
        cur.execute("insert into clubs (code, ecole, tranche) values (%s, %s, %s) on conflict (code) do nothing", (c, e, t))

    # ---------------- saisies
    n = defaultdict(int)
    for i, s in enumerate(f1):
        cur.execute("""insert into installations (id, club, date_installation, club_operationnel, sans_hommes, jour_seance, lat, lon, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) do nothing""",
                    (ident("f1", s, i), s["club_id"], s.get("today") or s.get("_submissionDate"), oui(s.get("club_operationnel")) or False,
                     oui(s.get("sans_hommes")), s.get("jour_seance"), S.num(s.get("gps-Latitude")), S.num(s.get("gps-Longitude")), horodatage(s, i)))
        n["installations"] += 1
    valides = {}
    for i, s in sorted(enumerate(f2), key=lambda x: (x[1].get("_submissionDate") or "", x[0])):
        if oui(s.get("consent_parent")) and oui(s.get("assent_fille")) and s.get("code_fille"):
            valides[s["code_fille"]] = (i, s)          # la dernière inscription valide l'emporte, comme dans le tableau de bord
    for code, (i, s) in sorted(valides.items(), key=lambda x: (x[1][1].get("_submissionDate") or "", x[1][0])):
        cur.execute("""insert into inscriptions (id, code_fille, club, date_inscription, consent_parent, assent_fille, age, classe, handicap,
                                                 vulnerabilite, deja_redouble, leader, recu_le)
                       values (%s, %s, %s, %s, true, true, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (code_fille) do update set club = excluded.club, age = excluded.age, classe = excluded.classe,
                         handicap = excluded.handicap, vulnerabilite = excluded.vulnerabilite, recu_le = excluded.recu_le""",
                    (ident("f2", s, i), code, s["club_id"], s.get("_submissionDate") or datetime.now().date().isoformat(), ent(s.get("age")), s.get("classe"),
                     oui(s.get("handicap")) or False, S.selection(s.get("vulnerabilite")), oui(s.get("deja_redouble")), oui(s.get("leader")),
                     horodatage(s, i)))
        n["inscriptions"] += 1
    for i, s in enumerate(f3):
        if not (s.get("club_id") and s.get("date_seance")):
            continue
        proto = str(s.get("protocole_applique")) if s.get("protocole_applique") not in (None, "") else None
        cur.execute("""insert into seances (id, club, date_seance, num_seance, module, ua, duree, methodes, difficultes, presence, nb_inscrites,
                                            nb_handicap_presentes, nb_handicap_inscrites, collation_servie, contribution_demandee,
                                            protocole_applique, statut, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'valide', %s) on conflict (id) do nothing""",
                    (ident("f3", s, i), s["club_id"], s["date_seance"], ent(s.get("num_seance")), s.get("module"), s.get("ua"), ent(s.get("duree")),
                     S.selection(s.get("methodes")), S.selection(s.get("difficultes")), S.selection(s.get("presence")), ent(s.get("nb_inscrites")),
                     ent(s.get("nb_handicap_presentes")), ent(s.get("nb_handicap_inscrites")), oui(s.get("collation")),
                     oui(s.get("contribution_demandee")), proto if proto in ("1", "0", "na") else None, horodatage(s, i)))
        n["seances"] += 1
    for i, s in enumerate(f4):
        if not (s.get("club_id") and s.get("date_visite")):
            continue
        actions, k = [], 1
        while s.get(f"probleme_{k}") or s.get(f"categorie_{k}") or s.get(f"action_{k}"):
            actions.append({"probleme": s.get(f"probleme_{k}"), "categorie": s.get(f"categorie_{k}"), "action": s.get(f"action_{k}")})
            k += 1
        cur.execute(f"""insert into visites (id, club, superviseur_code, date_visite, type_visite, seances_prevues_mois, seances_registre_mois,
                                             nb_presentes_compte, nb_presentes_registre, consent_complets, registre_secu,
                                             {", ".join(CRITERES)}, nb_actions_closes, nb_actions_precedentes, actions, recu_le)
                        values ({", ".join(["%s"] * (15 + len(CRITERES)))}) on conflict (id) do nothing""",
                    (ident("f4", s, i), s["club_id"], s.get("superviseur_code"), s["date_visite"],
                     "telephone" if s.get("type_visite") == "telephone" else "presentiel",
                     ent(s.get("seances_prevues_mois")), ent(s.get("seances_registre_mois")), ent(s.get("nb_presentes_compte")),
                     ent(s.get("nb_presentes_registre")), oui(s.get("consent_complets")), oui(s.get("registre_secu")),
                     *[ent(s.get(c)) for c in CRITERES], ent(s.get("nb_actions_closes")), ent(s.get("nb_actions_precedentes")),
                     json.dumps(actions, ensure_ascii=False), horodatage(s, i)))
        n["visites"] += 1
    meta = {"vague", "groupe", "province", "ecole", "tranche", "KEY", "SubmissionDate", "_submissionDate", "_reviewState"}
    for i, s in enumerate(f5):
        if not s.get("vague"):
            continue
        cur.execute("""insert into enquete_f5 (id, vague, groupe, province, ecole, tranche, enquetrice, reponses, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) do nothing""",
                    (ident("f5", s, i), s["vague"], s.get("groupe") or "club", s.get("province"), s.get("ecole"), s.get("tranche"),
                     s.get("enquetrice"), json.dumps({k: v for k, v in s.items() if k not in meta}, ensure_ascii=False), horodatage(s, i)))
        n["enquete_f5"] += 1
    for i, s in enumerate(f6):
        if not (s.get("niveau") and s.get("participant_code") and s.get("type_test")):
            continue
        cur.execute("""insert into formations (id, niveau, participant_code, sexe, province, type_test, score, jours_presence, jours_prevus,
                                               code_conduite, certifie, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (niveau, participant_code, type_test) do update set score = excluded.score, certifie = excluded.certifie,
                         jours_presence = excluded.jours_presence, jours_prevus = excluded.jours_prevus, recu_le = excluded.recu_le""",
                    (ident("f6", s, i), s["niveau"], s["participant_code"], s.get("sexe") or None, s.get("province"), s["type_test"],
                     S.num(s.get("score")), ent(s.get("jours_presence")), ent(s.get("jours_prevus")), oui(s.get("code_conduite")),
                     oui(s.get("certifie")), horodatage(s, i)))
        n["formations"] += 1
    ignorees = 0
    for i, s in enumerate(sorted(f7, key=lambda x: x.get("_submissionDate") or "")):
        if s.get("code_fille") not in valides:
            ignorees += 1
            continue
        cur.execute("""insert into sorties (id, code_fille, club, date_sortie, motif, toujours_scolarisee, pf_informe, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (code_fille) do update set date_sortie = excluded.date_sortie, motif = excluded.motif,
                         toujours_scolarisee = excluded.toujours_scolarisee, pf_informe = excluded.pf_informe, recu_le = excluded.recu_le""",
                    (ident("f7", s, i), s["code_fille"], s.get("club_id") or valides[s["code_fille"]][1]["club_id"], s.get("date_sortie"),
                     s.get("motif") or "inconnu", oui(s.get("toujours_scolarisee")), oui(s.get("pf_informe")), horodatage(s, i)))
        n["sorties"] += 1
    for i, s in enumerate(f8):
        if not (s.get("type_fiche") and s.get("ecole")):
            continue
        cur.execute("""insert into suivi_scolaire (id, annee, type_fiche, ecole, club, code_fille, statut, motif_non, nb_filles_an_dernier,
                                                   nb_filles_reinscrites, nb_membres_an_dernier, recu_le)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) do nothing""",
                    (ident("f8", s, i), str(s.get("annee") or "").lstrip("a").replace("_", "-"), s["type_fiche"], s["ecole"], s.get("club_id"),
                     s.get("code_fille"), s.get("statut"), s.get("motif_non"), ent(s.get("nb_filles_an_dernier")),
                     ent(s.get("nb_filles_reinscrites")), ent(s.get("nb_membres_an_dernier")), horodatage(s, i)))
        n["suivi_scolaire"] += 1
    conn.commit()
    return dict(n, ecoles=len(ecoles), clubs=len(clubs), personnes=len(personnes), sorties_sans_inscription=ignorees)


def main():
    if len(sys.argv) < 2:
        sys.exit("Utilisation : python import_surveycto.py chemin/vers/exports_surveycto")
    d = S.lire_exports(sys.argv[1])
    with connexion() as conn:
        bilan = importer(conn, d)
    print("Import terminé :", ", ".join(f"{k} {v}" for k, v in bilan.items()))


if __name__ == "__main__":
    main()
