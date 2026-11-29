# -*- coding: utf-8 -*-
"""
Pont SurveyCTO -> tableau de bord S&E des clubs des filles (PAAF Kasaï), version 2.

Lit les formulaires F1 à F8 (exports CSV « wide » de SurveyCTO, ou API si votre abonnement l'inclut)
et écrit UN fichier : export_tableau/tableau_de_bord.json, qui alimente :
  - le tableau de bord en ligne (Sources -> remplacer le fichier) ;
  - l'application « PAAF Clubs Filles » (après chiffrement par chiffrer_donnees.py).

F7 (sortie du club) et F8 (suivi scolaire à la rentrée) sont facultatifs : sans eux, le script fonctionne comme avant.
Les anciens exports de F5 (sans le champ « groupe » ni les items k14 à k21) restent lisibles.

Python 3.8+ ; aucune bibliothèque à installer.
Utilisation : exporter F1 à F8 en CSV (onglet Export) dans le dossier exports_surveycto, à côté de ce script,
puis bouton ▶ de VS Code.
Aucun nom de fille n'existe dans les formulaires ; le fichier ne contient que des agrégats
(par club, par mois, par école) et les coordonnées GPS des écoles.
"""
import configparser, csv, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from collections import defaultdict, Counter
from datetime import date, datetime, timezone

PROVINCES = {"KAS1": "Kasaï 1", "KAS2": "Kasaï 2"}
VAGUES = {"baseline": "Baseline", "mi": "Mi-parcours", "final": "Final"}
MILIEUX = {"urbain": "Urbain", "rural": "Rural"}
SEANCES_PREVUES_DEFAUT = 4
DELAI_PONCTUALITE_JOURS = 3
SEUIL_ASSIDUITE = 0.75
# Séances du curriculum par tranche d'âge (curricula validés ; F3 version 2611291800 : codes UA<module>_<n><tranche>)
UA_PAR_TRANCHE = {"A": {"M1": 6, "M2": 6, "M3": 6, "M4": 8, "M5": 11},
                  "B": {"M1": 6, "M2": 8, "M3": 6, "M4": 10, "M5": 8}}
# Pour les anciennes versions de l'application, qui n'ont qu'un total : le plus grand des deux par module
UA_PAR_MODULE = {m: max(t[m] for t in UA_PAR_TRANCHE.values()) for m in ("M1", "M2", "M3", "M4", "M5")}
# Items de connaissances de F5 par module (version 2611291200). Un item absent d'une soumission
# (ancienne version du formulaire) n'est pas compté ; k13 ne concerne que la tranche B.
ITEMS_MODULE = {"M1": ["k1", "k2", "k14", "k15"], "M2": ["k3", "k16", "k17", "k18"], "M3": ["k4", "k5", "k19", "k20"],
                "M4": ["k6", "k7", "k8", "k21", "k13"], "M5": ["k9", "k10", "k11", "k12"]}
SEUIL_ESPACE_SUR_ANCIEN = 16   # anciennes soumissions sans « espace_sur_ok » : score s1..s5 sur 20
FORMULAIRES_DEFAUT = {"f6": "paaf_f6_formation", "f7": "paaf_f7_sortie_fille", "f8": "paaf_f8_suivi_scolaire"}
FACULTATIFS = ("f7", "f8")
CRITERES = ["c_prep", "c_obj", "c_methode", "c_particip", "c_inclusion", "c_langue", "c_temps", "c_climat", "c_messages", "c_eval"]

def num(v, defaut=None):
    try:
        return float(v) if v not in (None, "") else defaut
    except (TypeError, ValueError):
        return defaut

MOIS_FR = {"janv": 1, "jan": 1, "févr": 2, "fevr": 2, "fév": 2, "fev": 2, "feb": 2, "mars": 3, "mar": 3, "avr": 4, "apr": 4,
           "mai": 5, "may": 5, "juin": 6, "jun": 6, "juil": 7, "jul": 7, "août": 8, "aout": 8, "aoû": 8, "aug": 8,
           "sept": 9, "sep": 9, "oct": 10, "nov": 11, "déc": 12, "dec": 12}

def date_iso(v):
    """SurveyCTO renvoie « Jan 10, 2027 » ou « Jan 10, 2027 10:00:00 AM » ; on convertit en AAAA-MM-JJ."""
    if not v:
        return None
    v = str(v).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", v):
        return v[:10]
    # format français des exports SurveyCTO : « 21 nov. 2026 » ou « 21 nov. 2026 21:48:20 »
    m = re.match(r"^(\d{1,2})\s+([A-Za-zÀ-ÿ]+)\.?\s+(\d{4})", v)
    if m:
        mois = MOIS_FR.get(m.group(2).lower().rstrip(".")[:4]) or MOIS_FR.get(m.group(2).lower()[:3])
        if mois:
            return f"{int(m.group(3)):04d}-{mois:02d}-{int(m.group(1)):02d}"
    for fmt in ("%b %d, %Y %I:%M:%S %p", "%b %d, %Y %H:%M:%S", "%b %d, %Y", "%B %d, %Y %I:%M:%S %p", "%B %d, %Y",
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y"):
        try:
            return datetime.strptime(v, fmt).date().isoformat()
        except ValueError:
            pass
    return None

def jour(v):
    v = date_iso(v)
    return datetime.fromisoformat(v).date() if v else None

def mois_de(v):
    v = date_iso(v)
    return v[:7] if v else None

def r1(x):
    return "" if x is None else round(x, 1)

# ------------------------------------------------------------------ accès SurveyCTO
CHAMPS_DATE = ("date_seance", "date_visite", "date_sortie", "today")

class SurveyCTO:
    def __init__(self, serveur, utilisateur, mdp):
        serveur = serveur.strip().replace("https://", "").replace("http://", "").split(".surveycto.com")[0].strip("/")
        self.base = os.environ.get("SCTO_URL_BASE") or f"https://{serveur}.surveycto.com"
        gest = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        gest.add_password(None, self.base, utilisateur, mdp)
        self.ouvreur = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(gest),
                                                   urllib.request.HTTPDigestAuthHandler(gest))
        import base64
        self.entete = "Basic " + base64.b64encode(f"{utilisateur}:{mdp}".encode()).decode()

    def soumissions(self, form_id):
        url = f"{self.base}/api/v2/forms/data/wide/json/{urllib.parse.quote(form_id)}?date=0"
        req = urllib.request.Request(url, headers={"Authorization": self.entete})
        try:
            with self.ouvreur.open(req, timeout=300) as r:
                donnees = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                # anciens serveurs : authentification « digest »
                with self.ouvreur.open(urllib.request.Request(url), timeout=300) as r:
                    donnees = json.load(r)
            else:
                corps = e.read().decode("utf-8", "replace")[:300]
                raise RuntimeError(f"Formulaire {form_id} : erreur {e.code} du serveur SurveyCTO. {corps}")
        if isinstance(donnees, dict):
            raise RuntimeError(f"Formulaire {form_id} : réponse inattendue du serveur : {str(donnees)[:300]}")
        return normaliser(donnees)


def normaliser(donnees):
    lignes = []
    for s in donnees:
        s = {k: v for k, v in dict(s).items() if v not in (None, "")}
        s["_submissionDate"] = date_iso(s.get("SubmissionDate"))
        s["_reviewState"] = "rejected" if str(s.get("review_status", "")).lower() == "rejected" else None
        for k in CHAMPS_DATE:
            if s.get(k):
                s[k] = date_iso(s[k])
        lignes.append(s)
    return [x for x in lignes if x["_reviewState"] != "rejected"]



def selection(v):
    return [x for x in str(v or "").split() if x]


# ------------------------------------------------------------------ lecture des exports manuels
# L'ordre compte : F7 et F8 contiennent aussi « code_fille », ils passent donc avant F2.
SIGNATURES = [("f7", "date_sortie"), ("f8", "type_fiche"), ("f2", "code_fille"), ("f6", "participant_code"),
              ("f3", "date_seance"), ("f4", "date_visite"), ("f5", "vague"), ("f1", "club_operationnel")]

def lire_exports(dossier):
    trouves = {k: [] for k, _ in SIGNATURES}
    fichiers = [f for f in sorted(os.listdir(dossier)) if f.lower().endswith(".csv")] if os.path.isdir(dossier) else []
    for nom in fichiers:
        with open(os.path.join(dossier, nom), encoding="utf-8-sig", newline="") as fh:
            lecteur = csv.DictReader(fh)
            entetes = set(lecteur.fieldnames or [])
            for k, champ in SIGNATURES:
                if champ in entetes:
                    trouves[k] += normaliser(lecteur)
                    print(f"  {nom} -> {k.upper()}")
                    break
            else:
                print(f"  {nom} : ignoré (pas un export des formulaires F1 à F8)")
    return trouves


# ------------------------------------------------------------------ construction du tableau de bord
def table(colonnes, lignes):
    return {"columns": colonnes, "rows": [[l.get(c) for c in colonnes] for l in lignes]}

def dernier_par(cle, soumissions):
    res = {}
    for s in sorted(soumissions, key=lambda x: x.get("_submissionDate") or ""):
        if s.get(cle):
            res[s[cle]] = s
    return res

def entier(v):
    n = num(v)
    return int(n) if n is not None else None


METHODES = ["groupe", "expose", "jeu_role", "debat", "cartographie", "etude_cas", "brainstorm", "art", "sport", "boite"]
DIFFICULTES = ["materiel", "espace", "temps", "absences", "parents", "comprehension", "meteo", "autre", "aucune"]
CATEGORIES_ACTION = ["pedagogie", "participation", "protection", "logistique", "donnees", "communaute"]
COMPTEURS = (["mod_" + m for m in ("M0", "M1", "M2", "M3", "M4", "M5")] + ["meth_" + x for x in METHODES]
             + ["diff_" + x for x in DIFFICULTES] + ["obs"] + CRITERES + ["act_" + x for x in CATEGORIES_ACTION])


def construire(d):
    f1, f2, f3, f4, f5, f6, f7, f8 = (d.get(k, []) for k in ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"))

    # --- sorties du club (F7) : dernier envoi par fille ; mois de la dernière présence
    sorties = dernier_par("code_fille", f7)
    mois_sortie = {code: mois_de(s.get("date_sortie")) for code, s in sorties.items() if mois_de(s.get("date_sortie"))}

    # --- filles inscrites (dernier envoi par code, consentement + assentiment)
    filles = {}
    for s in sorted(f2, key=lambda x: x.get("_submissionDate") or ""):
        if str(s.get("consent_parent")) == "1" and str(s.get("assent_fille")) == "1" and s.get("code_fille"):
            filles[s["code_fille"]] = s
    par_club_filles = defaultdict(list)
    for code, s in filles.items():
        par_club_filles[s.get("club_id")].append(s)

    # --- séances : une par club, numéro et date (le dernier envoi l'emporte)
    seances = {}
    for s in sorted(f3, key=lambda x: x.get("_submissionDate") or ""):
        if s.get("club_id") and s.get("date_seance"):
            seances[(s["club_id"], s.get("num_seance"), s["date_seance"])] = s
    seances = sorted(seances.values(), key=lambda s: s["date_seance"])
    par_cm = defaultdict(list)
    for s in seances:
        par_cm[(s["club_id"], mois_de(s["date_seance"]))].append(s)

    visites = defaultdict(list)
    for s in f4:
        if s.get("club_id") and s.get("date_visite"):
            visites[(s["club_id"], mois_de(s["date_visite"]))].append(s)
    derniere_sup = {}
    for s in sorted(f4, key=lambda x: x.get("date_visite") or ""):
        if s.get("club_id") and s.get("superviseur_code"):
            derniere_sup[s["club_id"]] = s["superviseur_code"]

    # --- clubs (dernière fiche F1 par club)
    installations = dernier_par("club_id", f1)
    ids_clubs = set(installations) | set(par_club_filles) | {c for c, _ in par_cm}
    clubs = []
    for c in sorted(i for i in ids_clubs if i):
        f = installations.get(c, {})
        ex = f or next(iter(par_club_filles.get(c, [])), {}) or next((s for s in seances if s["club_id"] == c), {})
        clubs.append({
            "club": c, "ecole": ex.get("ecole") or c.rsplit("-", 1)[0],
            "province": PROVINCES.get(ex.get("province"), ex.get("province") or ""),
            "milieu": MILIEUX.get(f.get("milieu"), f.get("milieu") or ""),
            "cohorte": f.get("cohorte", ""), "tranche": ex.get("tranche") or c.rsplit("-", 1)[-1],
            "animatrice": f.get("animatrice_code", ""), "superviseure": derniere_sup.get(c, ""),
            "lat": num(f.get("gps-Latitude") or f.get("gps_latitude") or f.get("gps-latitude")),
            "lon": num(f.get("gps-Longitude") or f.get("gps_longitude") or f.get("gps-longitude")),
            "installe": 1 if f else 0, "operationnel": 1 if str(f.get("club_operationnel")) == "1" else 0,
            "sans_hommes": 1 if str(f.get("sans_hommes")) == "1" else (0 if f else None),
            "debut": mois_de(f.get("today") or f.get("_submissionDate")) if f else None,
        })
    debut = {c["club"]: c["debut"] for c in clubs}

    mois_tous = sorted({m for _, m in par_cm} | {m for _, m in visites} | {m for m in debut.values() if m})

    # --- club x mois
    club_mois = []
    for c in clubs:
        cid = c["club"]
        inscrites = par_club_filles.get(cid, [])
        handi_codes = {s["code_fille"] for s in inscrites if str(s.get("handicap")) == "1"}
        presences_fille = Counter()
        nb_seances_cumul = 0
        ua_vues = set()
        for m in mois_tous:
            rs, vs = par_cm.get((cid, m), []), visites.get((cid, m), [])
            if c["debut"] and m < c["debut"] and not rs:
                continue
            if not c["debut"] and not rs and not vs:
                continue
            compte = Counter()
            for s in rs:
                nb_seances_cumul += 1
                for code in selection(s.get("presence")):
                    presences_fille[code] += 1
                if s.get("ua") and not str(s["ua"]).startswith("UA0"):
                    ua_vues.add(s["ua"])
                for meth in selection(s.get("methodes")):
                    compte["meth_" + meth] += 1
                for dif in selection(s.get("difficultes")):
                    compte["diff_" + dif] += 1
                if s.get("module"):
                    compte["mod_" + s["module"]] += 1
            vis = [v for v in vs if v.get("type_visite") == "presentiel"]
            prev = max([entier(v.get("seances_prevues_mois")) or 0 for v in vs] or [SEANCES_PREVUES_DEFAUT if c["operationnel"] else 0])
            registre = max([entier(v.get("seances_registre_mois")) or 0 for v in vs] or [len(rs)])
            a_temps = sum(1 for s in rs if jour(s.get("_submissionDate")) and jour(s.get("date_seance"))
                          and (jour(s["_submissionDate"]) - jour(s["date_seance"])).days <= DELAI_PONCTUALITE_JOURS)
            scores = [num(v.get("score_qualite_pct")) for v in vis if num(v.get("score_qualite_pct")) is not None]
            ecarts = [num(v.get("ecart_presence")) for v in vis if num(v.get("ecart_presence")) is not None]
            for v in vis:
                if all(num(v.get(cr)) is not None for cr in CRITERES):
                    compte["obs"] += 1
                    for cr in CRITERES:
                        compte[cr] += num(v.get(cr))
            actions_nouvelles = 0
            for v in vs:
                i = 1
                while v.get(f"probleme_{i}") or v.get(f"categorie_{i}") or v.get(f"action_{i}"):
                    actions_nouvelles += 1
                    if v.get(f"categorie_{i}"):
                        compte["act_" + v[f"categorie_{i}"]] += 1
                    i += 1
            # filles sorties du club (F7) au plus tard ce mois : retirées du calcul de l'assiduité
            sorties_cumul = sum(1 for s in inscrites if mois_sortie.get(s["code_fille"]) and mois_sortie[s["code_fille"]] <= m)
            sorties_mois = sum(1 for s in inscrites if mois_sortie.get(s["code_fille"]) == m)
            actives = [s for s in inscrites if not (mois_sortie.get(s["code_fille"]) and mois_sortie[s["code_fille"]] <= m)]
            assidues = sum(1 for s in actives if nb_seances_cumul and presences_fille[s["code_fille"]] / nb_seances_cumul >= SEUIL_ASSIDUITE)
            assidues_h = sum(1 for s in actives if s["code_fille"] in handi_codes and nb_seances_cumul
                             and presences_fille[s["code_fille"]] / nb_seances_cumul >= SEUIL_ASSIDUITE)
            proto = Counter(str(s.get("protocole_applique")) for s in rs)
            ligne = {
                "mois": m, "club": cid,
                "seances_prevues": prev, "seances_realisees": len(rs),
                "rapports_recus": len(rs), "rapports_attendus": max(registre, len(rs)), "rapports_a_temps": a_temps,
                "duree_totale": int(sum(num(s.get("duree"), 0) for s in rs)),
                "presences": int(sum(num(s.get("nb_presentes"), 0) for s in rs)),
                "presences_possibles": int(sum(num(s.get("nb_inscrites"), 0) for s in rs)),
                "presences_handicap": int(sum(num(s.get("nb_handicap_presentes"), 0) for s in rs)),
                "presences_possibles_handicap": int(sum(num(s.get("nb_handicap_inscrites"), 0) for s in rs)),
                "inscrites": len(inscrites), "inscrites_handicap": len(handi_codes),
                "actives": len(actives), "actives_handicap": sum(1 for s in actives if s["code_fille"] in handi_codes),
                "sorties_mois": sorties_mois, "sorties_cumul": sorties_cumul,
                "assidues": assidues, "assidues_handicap": assidues_h, "seances_cumul": nb_seances_cumul,
                "ua_couvertes": len(ua_vues),
                "seances_collation": sum(1 for s in rs if str(s.get("collation")) == "1"),
                "seances_gratuites": sum(1 for s in rs if str(s.get("contribution_demandee")) == "0"),
                "protocole_oui": proto.get("1", 0), "protocole_non": proto.get("0", 0),
                "supervise": 1 if vs else 0, "visite_presentielle": 1 if vis else 0,
                "score_qualite_pct": round(sum(scores) / len(scores)) if scores else None,
                "ecart_presence": int(max(ecarts)) if ecarts else None,
                "consent_complets": (1 if any(str(v.get("consent_complets")) == "1" for v in vs) else 0) if vs else None,
                "registre_secu": (1 if any(str(v.get("registre_secu")) == "1" for v in vs) else 0) if vs else None,
                "actions_nouvelles": actions_nouvelles,
                "actions_closes": int(sum(num(v.get("nb_actions_closes"), 0) for v in vs)),
                "actions_precedentes": int(sum(num(v.get("nb_actions_precedentes"), 0) for v in vs)),
            }
            for mod in UA_PAR_MODULE:
                ligne["ua_" + mod] = sum(1 for u in ua_vues if u.startswith("UA" + mod[1:] + "_"))
            for k in COMPTEURS:
                ligne[k] = compte.get(k, 0)
            club_mois.append(ligne)

    # --- profil des filles (par club, sans mois)
    profil = Counter()
    for s in filles.values():
        cid = s.get("club_id")
        age = entier(s.get("age"))
        if age is not None:
            profil[(cid, "age", str(age))] += 1
        if s.get("classe"):
            profil[(cid, "classe", s["classe"])] += 1
        profil[(cid, "handicap", "oui" if str(s.get("handicap")) == "1" else "non")] += 1
        for v in selection(s.get("vulnerabilite")) or ["aucune"]:
            profil[(cid, "vulnerabilite", v)] += 1
        if str(s.get("deja_redouble")) == "1":
            profil[(cid, "redoublement", "oui")] += 1
        if str(s.get("leader")) == "1":
            profil[(cid, "leader", "oui")] += 1
    profil = [{"club": k[0], "dimension": k[1], "valeur": k[2], "n": n} for k, n in sorted(profil.items())]

    # --- formation (F6), agrégée
    form = {}
    for s in f6:
        cle = (s.get("niveau", ""), s.get("sexe", ""), PROVINCES.get(s.get("province"), s.get("province") or ""), s.get("type_test", ""))
        f = form.setdefault(cle, {"niveau": cle[0], "sexe": cle[1], "province": cle[2], "type_test": cle[3],
                                  "n": 0, "score_total": 0.0, "certifies": 0, "jours_presence": 0, "jours_prevus": 0})
        f["n"] += 1
        f["score_total"] += num(s.get("score"), 0)
        f["certifies"] += 1 if str(s.get("certifie")) == "1" else 0
        f["jours_presence"] += int(num(s.get("jours_presence"), 0))
        f["jours_prevus"] += int(num(s.get("jours_prevus"), 0))
    formation = list(form.values())

    # --- enquête des filles (F5), sommes pour pouvoir agréger après filtrage
    # groupe : « club » (école avec club) ou « comparaison » ; les anciennes soumissions sans ce champ sont « club ».
    enq = {}
    for s in f5:
        if str(s.get("assentiment")) != "1" or not s.get("vague"):
            continue
        groupe = s.get("groupe") or "club"
        cle = (groupe, VAGUES.get(s["vague"], s["vague"]), PROVINCES.get(s.get("province"), s.get("province") or ""), s.get("tranche", ""))
        e = enq.setdefault(cle, {"groupe": cle[0], "vague": cle[1], "province": cle[2], "tranche": cle[3], "n": 0, "conn_total": 0.0,
                                 "autoeff_total": 0.0, "services_n": 0, "allo_n": 0, "membres_n": 0, "espace_ok_n": 0,
                                 "regles_n": 0, "absence_regles_n": 0,
                                 **{f"conn_{m}": 0.0 for m in ITEMS_MODULE}})
        e["n"] += 1
        e["conn_total"] += num(s.get("score_conn_pct"), 0)
        e["autoeff_total"] += num(s.get("score_autoeff"), 0)
        e["services_n"] += 1 if str(s.get("connait_services")) == "1" else 0
        e["allo_n"] += 1 if str(s.get("connait_allo")) == "1" else 0
        for m, items in ITEMS_MODULE.items():
            if num(s.get(f"conn_{m}_pct")) is not None:          # calculé par le formulaire (nouvelle version)
                e[f"conn_{m}"] += num(s.get(f"conn_{m}_pct"))
                continue
            valides = [k for k in items if s.get(k + "_ok") is not None and not (k == "k13" and s.get("tranche") != "B")]
            ok = sum(1 for k in valides if str(s.get(k + "_ok")) == "1")
            e[f"conn_{m}"] += 100.0 * ok / len(valides) if valides else 0
        if str(s.get("membre_club")) == "1":
            if s.get("espace_sur_ok") is not None:              # au moins 4 énoncés sur 5 « d'accord »
                e["membres_n"] += 1
                e["espace_ok_n"] += 1 if str(s.get("espace_sur_ok")) == "1" else 0
            elif num(s.get("score_espace_sur")) is not None:
                e["membres_n"] += 1
                e["espace_ok_n"] += 1 if num(s.get("score_espace_sur")) >= SEUIL_ESPACE_SUR_ANCIEN else 0
        if str(s.get("regles_deja")) == "1" and str(s.get("absence_regles")) in ("1", "0"):
            e["regles_n"] += 1
            e["absence_regles_n"] += 1 if str(s.get("absence_regles")) == "1" else 0
    enquete = list(enq.values())

    # --- sorties (F7), agrégées par club, mois et motif
    sor = Counter()
    for code, s in sorties.items():
        cid = s.get("club_id") or (filles.get(code) or {}).get("club_id")
        motif = s.get("motif") or "inconnu"
        pf = str(s.get("pf_informe")) if motif in ("mariage", "grossesse") else ""
        sor[(cid, mois_de(s.get("date_sortie")) or "", motif, str(s.get("toujours_scolarisee") or ""), pf)] += 1
    sorties_t = [{"club": k[0], "mois": k[1], "motif": k[2], "scolarisee": k[3], "pf_informe": k[4], "n": n}
                 for k, n in sorted(sor.items(), key=lambda x: tuple(str(v) for v in x[0]))]

    # --- suivi scolaire à la rentrée (F8)
    def annee(v):
        return str(v or "").lstrip("a").replace("_", "-")
    sco = Counter()
    for _, s in dernier_par("_cle", [dict(x, _cle=(x.get("annee"), x.get("code_fille"))) for x in f8
                                     if x.get("type_fiche") == "fille" and x.get("code_fille")]).items():
        sco[(annee(s.get("annee")), s.get("ecole") or "", s.get("club_id") or "", s.get("statut") or "inconnu",
             s.get("motif_non") or "")] += 1
    scolarite = [{"annee": k[0], "ecole": k[1], "club": k[2], "statut": k[3], "motif": k[4], "n": n} for k, n in sorted(sco.items())]
    scolarite_ecole = []
    for _, s in sorted(dernier_par("_cle", [dict(x, _cle=(x.get("annee"), x.get("ecole"))) for x in f8
                                            if x.get("type_fiche") == "ecole" and x.get("ecole")]).items(), key=lambda x: str(x[0])):
        scolarite_ecole.append({"annee": annee(s.get("annee")), "ecole": s["ecole"],
                                "province": PROVINCES.get(s.get("province"), s.get("province") or ""),
                                "filles_an_dernier": entier(s.get("nb_filles_an_dernier")),
                                "filles_reinscrites": entier(s.get("nb_filles_reinscrites")),
                                "membres_an_dernier": entier(s.get("nb_membres_an_dernier"))})

    cols_cm = ["mois", "club", "seances_prevues", "seances_realisees", "rapports_recus", "rapports_attendus", "rapports_a_temps",
               "duree_totale", "presences", "presences_possibles", "presences_handicap", "presences_possibles_handicap",
               "inscrites", "inscrites_handicap", "actives", "actives_handicap", "sorties_mois", "sorties_cumul",
               "assidues", "assidues_handicap", "seances_cumul", "ua_couvertes"] + \
              ["ua_" + m for m in UA_PAR_MODULE] + \
              ["seances_collation", "seances_gratuites", "protocole_oui", "protocole_non", "supervise", "visite_presentielle",
               "score_qualite_pct", "ecart_presence", "consent_complets", "registre_secu", "actions_nouvelles", "actions_closes",
               "actions_precedentes"] + COMPTEURS
    return {
        "version": 2,
        "maj": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "parametres": {"cible_ecoles": 400, "cible_clubs": 800, "cible_filles": 20000,
                       "ua_total": sum(UA_PAR_MODULE.values()), "ua_par_module": UA_PAR_MODULE, "ua_par_tranche": UA_PAR_TRANCHE},
        "clubs": table(["club", "ecole", "province", "milieu", "cohorte", "tranche", "animatrice", "superviseure", "lat", "lon",
                        "installe", "operationnel", "sans_hommes", "debut"], clubs),
        "club_mois": table(cols_cm, club_mois),
        "profil": table(["club", "dimension", "valeur", "n"], profil),
        "formation": table(["niveau", "sexe", "province", "type_test", "n", "score_total", "certifies", "jours_presence", "jours_prevus"], formation),
        "enquete": table(["vague", "province", "tranche", "n", "conn_total"] + [f"conn_{m}" for m in ITEMS_MODULE] +
                         ["autoeff_total", "services_n", "allo_n", "membres_n", "espace_ok_n",
                          "groupe", "regles_n", "absence_regles_n"], enquete),
        "sorties": table(["club", "mois", "motif", "scolarisee", "pf_informe", "n"], sorties_t),
        "scolarite": table(["annee", "ecole", "club", "statut", "motif", "n"], scolarite),
        "scolarite_ecole": table(["annee", "ecole", "province", "filles_an_dernier", "filles_reinscrites", "membres_an_dernier"],
                                 scolarite_ecole),
    }


def agreger_detail(lignes):
    c = Counter()
    for l in lignes:
        c[(l["mois"], l["club"], l["type"], l["valeur"])] += l["n"]
    return [{"mois": k[0], "club": k[1], "type": k[2], "valeur": k[3], "n": n} for k, n in sorted(c.items())]


# ------------------------------------------------------------------ programme
def main():
    dossier_script = os.path.dirname(os.path.abspath(__file__))
    dossier_exports = os.path.join(dossier_script, "exports_surveycto")
    sortie = os.path.join(dossier_script, "export_tableau")
    if os.path.isdir(dossier_exports) and any(f.lower().endswith(".csv") for f in os.listdir(dossier_exports)):
        print("Lecture des fichiers exportés dans :", dossier_exports)
        donnees = lire_exports(dossier_exports)
    else:
        chemin_cfg = sys.argv[1] if len(sys.argv) > 1 else os.path.join(dossier_script, "config_surveycto.ini")
        if not os.path.exists(chemin_cfg):
            sys.exit(f"Aucun export trouvé dans {dossier_exports} et pas de config_surveycto.ini.\n"
                     "Exportez F1 à F8 en CSV depuis SurveyCTO (onglet Export) dans ce dossier, puis relancez.")
        cfg = configparser.ConfigParser(); cfg.read(chemin_cfg, encoding="utf-8")
        s, f = cfg["surveycto"], cfg["formulaires"]
        mdp = os.environ.get("SCTO_MOT_DE_PASSE") or s.get("mot_de_passe")
        if not mdp:
            import getpass
            mdp = getpass.getpass("Mot de passe SurveyCTO (il ne s'affiche pas) : ")
        scto = SurveyCTO(s["serveur"], s["utilisateur"], mdp)
        print("Connexion à", scto.base, "...")
        donnees = {}
        try:
            for k in ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"):
                try:
                    donnees[k] = scto.soumissions(f.get(k, FORMULAIRES_DEFAUT.get(k, k)))
                except RuntimeError as e:
                    if k in FACULTATIFS and "API access is not enabled" not in str(e):
                        print(f"  {k.upper()} non lu (formulaire pas encore publié ?) : {str(e)[:120]}")
                        donnees[k] = []
                    else:
                        raise
        except RuntimeError as e:
            if "API access is not enabled" in str(e):
                sys.exit("Votre abonnement SurveyCTO n'inclut pas l'API.\n"
                         f"Exportez F1 à F8 en CSV (onglet Export) dans : {dossier_exports}\npuis relancez ce script.")
            sys.exit(str(e))
        except urllib.error.URLError as e:
            sys.exit(f"Serveur injoignable : {e}")

    print("Bilan des soumissions lues :")
    for k, nom in (("f1", "F1 installation"), ("f2", "F2 inscriptions"), ("f3", "F3 séances"), ("f4", "F4 supervision"),
                   ("f5", "F5 questionnaire"), ("f6", "F6 formation"), ("f7", "F7 sorties"), ("f8", "F8 suivi scolaire")):
        print(f"  {nom} : {len(donnees.get(k, []))}")
    tdb = construire(donnees)
    os.makedirs(sortie, exist_ok=True)
    chemin = os.path.join(sortie, "tableau_de_bord.json")
    with open(chemin, "w", encoding="utf-8") as fh:
        json.dump(tdb, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"OK : {len(tdb['clubs']['rows'])} clubs, {len(tdb['club_mois']['rows'])} lignes club×mois, "
          f"{sum(r[3] for r in tdb['enquete']['rows'])} questionnaires, {sum(r[4] for r in tdb['formation']['rows'])} tests de formation.")
    print("Fichier prêt :", chemin)
    print("Étape suivante : remplacez-le dans Sources du tableau de bord, et/ou lancez chiffrer_donnees.py pour l'application.")


if __name__ == "__main__":
    main()
