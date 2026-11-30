# -*- coding: utf-8 -*-
"""
Analyse de la situation de référence (baseline) du questionnaire des filles F5 et rapport en Word (.docx).

Entrées :
  - l'export CSV « wide » du formulaire F5 (SurveyCTO), placé dans exports_surveycto (trouvé automatiquement) ;
  - facultatif mais recommandé : exports_surveycto/ecoles_echantillon.csv, la liste des 80 écoles tirées, avec les colonnes
      ecole, province, ville, milieu, groupe (club ou comparaison), filles_A, filles_B
    (filles inscrites ou pré-inscrites par tranche). Elle sert à repérer les écoles non enquêtées, à décrire les résultats par
    milieu et à pondérer les réponses (chaque fille représente les inscrites de sa tranche dans son école).
Sorties (dossier rapports) :
  - Rapport_baseline.docx (ou Rapport_F5_<vague>.docx pour une autre vague) : rapport à relire et à compléter ;
  - F5_par_ecole_<vague>.csv : moyennes par école et par tranche, à garder pour l'analyse de l'effet (vague finale).
Le rapport suit le plan d'analyse de la note méthodologique de la baseline : indicateurs par groupe avec intervalles de confiance
tenant compte du regroupement par école, équilibre entre les groupes, corrélation intra-école et effet détectable, qualité des
questions, contrôle de la qualité des données, valeurs de référence pour le cadre de mesure.

Python 3.8+ ; aucune bibliothèque à installer ; à placer à côté de rapport_mensuel.py (mise en page commune).
Utilisation : bouton ▶ de VS Code, ou : python analyse_baseline.py --f5 exports_surveycto/F5.csv --ecoles ecoles_echantillon.csv
Les données individuelles restent sur l'ordinateur de l'équipe S&E : le rapport et le fichier par école ne contiennent que des agrégats.
"""
import argparse, csv, json, math, os, re, statistics, sys
from collections import Counter, defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rapport_mensuel as RM  # noqa: E402
from rapport_mensuel import Document, para, puce, tableau, barre, encadre, nombre, pc, LARGEUR, TEXTE_DOUX, VIOLET  # noqa: E402

ITEMS = [f"k{i}" for i in range(1, 22)]
MODULES = {"M1": ["k1", "k2", "k14", "k15"], "M2": ["k3", "k16", "k17", "k18"], "M3": ["k4", "k5", "k19", "k20"],
           "M4": ["k6", "k7", "k8", "k21", "k13"], "M5": ["k9", "k10", "k11", "k12"]}
NOMS_MODULES = {"M1": "M1 Socio-émotionnel", "M2": "M2 Leadership", "M3": "M3 Économie", "M4": "M4 Santé, bien-être", "M5": "M5 Genre et VBG"}
ENONCES_ITEMS = {
    "k1": "La colère est normale ; ce qui compte, c'est la façon de l'exprimer (V)", "k2": "Partager son mot de passe avec une amie est sans risque (F)",
    "k3": "Une fille peut être élue cheffe de classe ou présidente d'un club (V)", "k4": "Épargner chaque semaine aide à réaliser un projet (V)",
    "k5": "Une fille qui gagne son argent est plus libre de ses choix (V)", "k6": "Les règles sont un phénomène naturel et normal (V)",
    "k7": "Une fille peut tomber enceinte dès ses premières règles (V)", "k8": "Légumes verts, haricots et poisson préviennent l'anémie (V)",
    "k9": "En RDC, l'âge légal du mariage est 18 ans (V)", "k10": "Un enseignant qui demande des faveurs contre des points commet une faute (V)",
    "k11": "Une fille enceinte n'a pas le droit de continuer l'école (F)", "k12": "Les travaux ménagers sont l'affaire des filles (F)",
    "k13": "Le préservatif protège des IST/VIH et de la grossesse (V, 15-18 ans)", "k14": "Écouter une amie triste sans l'interrompre la soutient (V)",
    "k15": "Dire non à une amie, c'est forcément la trahir (F)", "k16": "Un bon leader écoute avant de décider (V)",
    "k17": "Pour réussir, le mieux est de tout réviser la veille (F)", "k18": "On peut défendre son idée en respectant celle des autres (V)",
    "k19": "Un budget distingue besoins et envies (V)", "k20": "Dans un budget, on paie d'abord les envies (F)",
    "k21": "Le sport aide à gérer le stress (V)"}
ENONCES_E = {"e1": "Je peux dire non à quelque chose qui ne me convient pas", "e2": "Je peux prendre la parole devant un groupe",
             "e3": "Je peux demander de l'aide quand j'ai un problème", "e4": "Je sais me fixer un objectif et le poursuivre",
             "e5": "Je sais quoi faire pour me calmer quand je suis stressée"}
SOURCES = {"parents": "Parents / famille", "amie": "Une amie", "direction": "Direction de l'école", "enseignante": "Enseignante référente",
           "pf_ecole": "Point focal EAS/HS de l'école", "sante": "Centre de santé", "allo": "Allô École", "police": "Police / justice",
           "animatrice": "Animatrice du club", "psy": "Service psychosocial / ONG", "nsp": "Ne sait pas"}
FORMELLES = ("pf_ecole", "allo", "sante", "psy")
GROUPES = {"club": "Cohorte 1 (écoles avec club)", "comparaison": "Cohorte 2 (comparaison)"}
PROVINCES = {"KAS1": "Kasaï 1", "KAS2": "Kasaï 2"}
TRANCHES = {"A": "12-14 ans", "B": "15-18 ans"}
VAGUES = {"baseline": "Situation de référence (baseline)", "mi": "Mi-parcours", "final": "Évaluation finale"}
FILLES_PAR_TRANCHE = 12

# Hypothèses de la note méthodologique (taille d'échantillon)
HYP = {"ecoles": 40, "filles": 24, "icc": 0.15, "sd_conn": 18.0, "absents": 0.10, "services": 40.0, "mde_conn": 4.9, "mde_services": 13.0,
       "mde_autoeff": 0.8, "alpha": 0.05, "puissance": 0.80}
SEUIL_ICC_RENFORT = 0.20
DUREE_MIN = 10  # minutes

# Indicateurs analysés : clé, nom, unité (« % » pour une proportion 0/1 affichée en %, « pts » pour un score en %, « /20 »)
INDICATEURS = [("conn", "Score de connaissances (21)", "pts"), ("autoeff", "Confiance en soi et compétences de vie, sur 20 (22)", "/20"),
               ("services", "Cite au moins 2 sources d'aide, dont une formelle (23)", "%"), ("allo", "A entendu parler d'Allô École", "%"),
               ("absence", "Absente au moins un jour le mois dernier à cause des règles (26)", "%")]


# ----------------------------------------------------------------------------------------------------------------------
# 1. Outils statistiques (sans bibliothèque)
# ----------------------------------------------------------------------------------------------------------------------
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > 1e-30 else 1e-30)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
        de = d * c
        h *= de
        if abs(de - 1) < 3e-14:
            break
    return h


def betai(a, b, x):
    """Fonction bêta incomplète régularisée."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return bt * _betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * _betacf(b, a, 1 - x) / b


def t_cdf(t, df):
    p = 0.5 * betai(df / 2, 0.5, df / (df + t * t))
    return 1 - p if t > 0 else p


def t_quantile(p, df):
    lo, hi = -50.0, 50.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def estimer(obs):
    """obs : liste de (école, valeur, poids). Moyenne pondérée et erreur type par linéarisation, écoles comme grappes."""
    obs = [o for o in obs if o[1] is not None]
    if not obs:
        return None
    sw = sum(w for _, _, w in obs)
    moyenne = sum(y * w for _, y, w in obs) / sw
    z = defaultdict(float)
    for g, y, w in obs:
        z[g] += w * (y - moyenne) / sw
    G = len(z)
    var = G / (G - 1) * sum(v * v for v in z.values()) if G > 1 else float("nan")
    se = math.sqrt(var) if G > 1 else float("nan")
    tq = t_quantile(0.975, G - 1) if G > 1 else float("nan")
    return {"m": moyenne, "se": se, "bas": moyenne - tq * se, "haut": moyenne + tq * se, "n": len(obs), "G": G, "var": var}


def comparer(a, b):
    """Différence entre deux groupes d'écoles indépendants (a − b), test t avec G_a + G_b − 2 degrés de liberté."""
    if not a or not b:
        return None
    d, se = a["m"] - b["m"], math.sqrt(a["var"] + b["var"])
    df = a["G"] + b["G"] - 2
    t = d / se if se > 0 else 0.0
    return {"d": d, "se": se, "t": t, "p": 2 * (1 - t_cdf(abs(t), df)), "df": df}


def icc_anova(obs):
    """Corrélation intra-école (estimateur ANOVA à un facteur, grappes de tailles inégales), écart type individuel."""
    g = defaultdict(list)
    for e, y, _ in obs:
        if y is not None:
            g[e].append(y)
    g = {k: v for k, v in g.items() if v}
    N, G = sum(len(v) for v in g.values()), len(g)
    if G < 2 or N <= G:
        return None
    m = sum(sum(v) for v in g.values()) / N
    ssb = sum(len(v) * (sum(v) / len(v) - m) ** 2 for v in g.values())
    ssw = sum(sum((y - sum(v) / len(v)) ** 2 for y in v) for v in g.values())
    msb, msw = ssb / (G - 1), ssw / (N - G)
    n0 = (N - sum(len(v) ** 2 for v in g.values()) / N) / (G - 1)
    rho = (msb - msw) / (msb + (n0 - 1) * msw) if (msb + (n0 - 1) * msw) > 0 else 0.0
    toutes = [y for v in g.values() for y in v]
    return {"icc": max(0.0, rho), "icc_brut": rho, "sd": statistics.pstdev(toutes) if len(toutes) > 1 else 0.0, "m_bar": N / G, "G": G, "N": N}


def mde(sd, icc, ecoles_par_groupe, filles_par_ecole):
    """Effet minimal détectable (5 %, bilatéral ; puissance 80 %) entre deux groupes de même taille, une mesure par vague."""
    df = 2 * ecoles_par_groupe - 2
    M = t_quantile(1 - HYP["alpha"] / 2, df) + t_quantile(HYP["puissance"], df)
    return M * math.sqrt(2 * sd ** 2 * (1 + (filles_par_ecole - 1) * icc) / (ecoles_par_groupe * filles_par_ecole))


def correlation(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x in xs)), math.sqrt(sum((y - my) ** 2 for y in ys))
    return sxy / (sx * sy) if sx > 0 and sy > 0 else None


def alpha_cronbach(lignes):
    """lignes : réponses individuelles (liste de listes de même longueur). KR-20 si les réponses sont 0/1."""
    lignes = [l for l in lignes if all(v is not None for v in l)]
    if len(lignes) < 3:
        return None
    k = len(lignes[0])
    var_items = sum(statistics.pvariance([l[i] for l in lignes]) for i in range(k))
    var_tot = statistics.pvariance([sum(l) for l in lignes])
    return k / (k - 1) * (1 - var_items / var_tot) if var_tot > 0 else None


# ----------------------------------------------------------------------------------------------------------------------
# 2. Lecture et préparation des données
# ----------------------------------------------------------------------------------------------------------------------
MOIS_FR = {"janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "août": 8, "aout": 8, "sept": 9,
           "oct": 10, "nov": 11, "déc": 12, "dec": 12}


def date_heure(v):
    """Dates SurveyCTO (« Jan 4, 2027 8:09:00 AM », « 4 janv. 2027 08:09:00 », ISO) -> datetime, ou None."""
    if not v:
        return None
    v = str(v).strip()
    try:
        return datetime.fromisoformat(v.replace("Z", "")[:19])
    except ValueError:
        pass
    for fmt in ("%b %d, %Y %I:%M:%S %p", "%b %d, %Y %H:%M:%S", "%b %d, %Y", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})\s+([A-Za-zÀ-ÿ]+)\.?\s+(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", v)
    if m:
        mois = MOIS_FR.get(m.group(2).lower().rstrip(".")[:4]) or MOIS_FR.get(m.group(2).lower()[:3])
        if mois:
            return datetime(int(m.group(3)), mois, int(m.group(1)), int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0))
    return None


def nombre_ou_rien(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def trouver_f5(dossier):
    if not os.path.isdir(dossier):
        return None
    for nom in sorted(os.listdir(dossier)):
        if nom.lower().endswith(".csv"):
            with open(os.path.join(dossier, nom), encoding="utf-8-sig", newline="") as fh:
                entetes = next(csv.reader(fh), [])
            if "vague" in entetes and "k1" in entetes:
                return os.path.join(dossier, nom)
    return None


def lire_csv(chemin):
    with open(chemin, encoding="utf-8-sig", newline="") as fh:
        return [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(fh)]


def colonne_enquetrice(lignes):
    for c in ("enquetrice", "enqueteur", "enquetrice_code", "username", "deviceid"):
        if lignes and c in lignes[0] and any(l.get(c) for l in lignes):
            return c
    return None


def preparer(brut, vague, cadre):
    """Renvoie (filles retenues, journal du contrôle de qualité)."""
    qc = {"recues": 0, "autre_vague": 0, "rejetees": 0, "refus": Counter(), "doublons": [], "age_tranche": 0, "durees": [], "courtes": 0,
          "groupe_incoherent": [], "hors_echantillon": set()}
    vus, filles = {}, []
    for s in brut:
        if s.get("review_status", "").lower() == "rejected":
            qc["rejetees"] += 1
            continue
        if s.get("vague") != vague:
            qc["autre_vague"] += 1
            continue
        qc["recues"] += 1
        if s.get("assentiment") != "1":
            qc["refus"][s.get("groupe") or "?"] += 1
            continue
        # doublon : mêmes réponses à toutes les questions dans la même école (fiche envoyée deux fois)
        signature = (s.get("ecole"), s.get("tranche"), s.get("age")) + tuple(s.get(k, "") for k in ITEMS) + \
                    tuple(s.get(f"e{i}", "") for i in range(1, 6)) + (s.get("services_connus"), s.get("connait_allo"), s.get("regles_deja"), s.get("absence_regles"))
        if signature in vus:
            qc["doublons"].append(s.get("ecole"))
            continue
        vus[signature] = True
        f = {"ecole": s.get("ecole"), "groupe": s.get("groupe") or "club", "tranche": s.get("tranche"), "province": PROVINCES.get(s.get("province"), s.get("province")),
             "age": nombre_ou_rien(s.get("age")), "enq": None}
        if cadre and f["ecole"] in cadre:
            c = cadre[f["ecole"]]
            if c.get("groupe") and c["groupe"] != f["groupe"]:
                qc["groupe_incoherent"].append(f["ecole"])
                f["groupe"] = c["groupe"]          # la liste de l'échantillon fait foi
            f["milieu"] = (c.get("milieu") or "").capitalize() or None
            f["ville"] = c.get("ville") or None
        elif cadre:
            qc["hors_echantillon"].add(f["ecole"])
            f["milieu"] = f["ville"] = None
        else:
            f["milieu"] = f["ville"] = None
        a = f["age"]
        if a is not None and ((f["tranche"] == "A" and not 11 <= a <= 15) or (f["tranche"] == "B" and not 14 <= a <= 19)):
            qc["age_tranche"] += 1
        # items de connaissances (k13 : 15-18 ans seulement)
        f["items"] = {}
        for k in ITEMS:
            if k == "k13" and f["tranche"] != "B":
                continue
            rep = s.get(k)
            if rep in ("V", "F", "nsp"):
                f["items"][k] = {"ok": 1 if s.get(k + "_ok") == "1" else 0, "nsp": 1 if rep == "nsp" else 0}
        nb = len(f["items"])
        f["conn"] = 100.0 * sum(v["ok"] for v in f["items"].values()) / nb if nb else nombre_ou_rien(s.get("score_conn_pct"))
        for m, ks in MODULES.items():
            vs = [k for k in ks if k in f["items"]]
            f[m] = 100.0 * sum(f["items"][k]["ok"] for k in vs) / len(vs) if vs else None
        f["e"] = [nombre_ou_rien(s.get(f"e{i}")) for i in range(1, 6)]
        f["autoeff"] = sum(f["e"]) if all(v is not None for v in f["e"]) else nombre_ou_rien(s.get("score_autoeff"))
        f["sources"] = [x for x in (s.get("services_connus") or "").split() if x]
        f["services"] = 1.0 if s.get("connait_services") == "1" else (0.0 if s.get("connait_services") == "0" else None)
        if f["services"] is None and f["sources"]:
            f["services"] = 1.0 if any(x in FORMELLES for x in f["sources"]) and len(f["sources"]) >= 2 else 0.0
        f["allo"] = {"1": 1.0, "0": 0.0}.get(s.get("connait_allo"))
        f["regles"] = {"1": 1.0, "0": 0.0}.get(s.get("regles_deja"))
        f["absence"] = {"1": 1.0, "0": 0.0}.get(s.get("absence_regles")) if s.get("regles_deja") == "1" else None
        f["absence_nr"] = s.get("regles_deja") == "1" and s.get("absence_regles") == "nr"
        f["regles_nr"] = s.get("regles_deja") == "nr"
        f["B"] = 1.0 if f["tranche"] == "B" else 0.0
        d0, d1 = date_heure(s.get("start") or s.get("starttime")), date_heure(s.get("end") or s.get("endtime"))
        f["duree"] = (d1 - d0).total_seconds() / 60 if d0 and d1 and d1 >= d0 else None
        f["jour"] = (d0 or date_heure(s.get("today")) or date_heure(s.get("SubmissionDate")))
        if f["duree"] is not None:
            qc["durees"].append(f["duree"])
            qc["courtes"] += 1 if f["duree"] < DUREE_MIN else 0
        filles.append((f, s))
    col = colonne_enquetrice([s for _, s in filles])
    for f, s in filles:
        f["enq"] = s.get(col) if col else None
    qc["col_enq"] = col
    filles = [f for f, _ in filles]
    # poids : chaque fille représente les inscrites de sa tranche dans son école (liste de l'échantillon)
    n_tr = Counter((f["ecole"], f["tranche"]) for f in filles)
    for f in filles:
        c = (cadre or {}).get(f["ecole"], {})
        inscrites = nombre_ou_rien(c.get("filles_" + str(f["tranche"])))
        f["w"] = inscrites / n_tr[(f["ecole"], f["tranche"])] if inscrites else 1.0
    qc["pondere"] = bool(cadre) and any(nombre_ou_rien(c.get("filles_A")) for c in cadre.values())
    return filles, qc


# ----------------------------------------------------------------------------------------------------------------------
# 3. Calculs du rapport
# ----------------------------------------------------------------------------------------------------------------------
def obs(filles, cle, pondere=True):
    return [(f["ecole"], f.get(cle), f["w"] if pondere else 1.0) for f in filles]


def dec(x, d=1):
    """Nombre décimal à la française : 0.15 -> « 0,15 »."""
    return f"{x:.{d}f}".replace(".", ",")


def fmt(v, unite, d=1):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if unite == "%":
        return pc(round(v * 100, d))
    if unite == "pts":
        return pc(round(v, d), "")
    return pc(round(v, d), "")


def fmt_ic(e, unite):
    if not e:
        return "—"
    return f"{fmt(e['m'], unite)} [{fmt(e['bas'], unite, 1).replace(' %', '')} – {fmt(e['haut'], unite)}]"


def ecart(v, unite):
    """Écart affiché : points de pourcentage pour une proportion, points pour un score."""
    if v is None:
        return "—"
    x = round(v * 100 if unite == "%" else v, 1)
    return ("+" if x > 0 else "−" if x < 0 else "") + pc(abs(x), " pt" if unite in ("%", "pts") else "")


def p_txt(p):
    return "—" if p is None else ("< 0,001" if p < 0.001 else f"{p:.3f}".replace(".", ","))


def calculer(filles, qc, cadre):
    R = {"filles": filles, "qc": qc}
    par_g = {g: [f for f in filles if f["groupe"] == g] for g in GROUPES}
    R["par_g"] = par_g
    R["est"] = {}
    for cle, _, _ in INDICATEURS + [("age", "", ""), ("B", "", ""), ("regles", "", "")] + [(m, "", "") for m in MODULES]:
        R["est"][cle] = {"tous": estimer(obs(filles, cle))}
        for g, fs in par_g.items():
            R["est"][cle][g] = estimer(obs(fs, cle))
    # équilibre (non pondéré : comparaison des échantillons tirés)
    R["equilibre"] = []
    vars_eq = [("age", "Âge moyen (ans)", "/20"), ("B", "Part des 15-18 ans", "%"), ("regles", "A déjà eu ses règles", "%")] + \
              [(c, n, u) for c, n, u in INDICATEURS] + [(m, f"Connaissances {NOMS_MODULES[m]}", "pts") for m in MODULES]
    for cle, nom, unite in vars_eq:
        a, b = estimer(obs(par_g["club"], cle, False)), estimer(obs(par_g["comparaison"], cle, False))
        c = comparer(a, b)
        vals = [f[cle] for f in filles if f.get(cle) is not None]
        sd = statistics.pstdev(vals) if len(vals) > 1 else 0
        R["equilibre"].append({"cle": cle, "nom": nom, "unite": unite, "a": a, "b": b, "c": c, "ds": (c["d"] / sd) if c and sd else None})
    # paramètres de l'échantillon
    R["params"] = {}
    for cle, nom, unite in INDICATEURS[:3]:
        i = icc_anova(obs(filles, cle, False))
        if not i:
            continue
        sd = i["sd"] * (100 if unite == "%" else 1)
        m_bar = HYP["filles"] * (1 - HYP["absents"])
        R["params"][cle] = dict(i, sd_aff=sd, mde=mde(sd, i["icc"], HYP["ecoles"], m_bar), mde_obs=mde(sd, i["icc"], max(2, min(len(set(f["ecole"] for f in par_g[g])) for g in GROUPES)), i["m_bar"]),
                                mde_50=mde(sd, i["icc"], 50, m_bar))
    # questions de connaissances
    R["items"] = []
    for k in ITEMS:
        rep = [(f, f["items"][k]) for f in filles if k in f["items"]]
        if not rep:
            continue
        ok = [r["ok"] for _, r in rep]
        reste = [sum(v["ok"] for kk, v in f["items"].items() if kk != k) / max(1, len(f["items"]) - 1) for f, _ in rep]
        par = {g: [r["ok"] for f, r in rep if f["groupe"] == g] for g in GROUPES}
        R["items"].append({"k": k, "n": len(rep), "ok": sum(ok) / len(ok), "nsp": sum(r["nsp"] for _, r in rep) / len(rep),
                           "club": (sum(par["club"]) / len(par["club"])) if par["club"] else None,
                           "comp": (sum(par["comparaison"]) / len(par["comparaison"])) if par["comparaison"] else None,
                           "r": correlation(ok, reste)})
    R["kr20"] = {tr: alpha_cronbach([[f["items"][k]["ok"] for k in ITEMS if k in f["items"]] for f in filles
                                     if f["tranche"] == tr and len(f["items"]) == (21 if tr == "B" else 20)]) for tr in TRANCHES}
    R["alpha_e"] = alpha_cronbach([f["e"] for f in filles])
    R["e_items"] = [(e, sum(1 for f in filles if (f["e"][i] or 0) >= 3) / max(1, sum(1 for f in filles if f["e"][i] is not None)))
                    for i, e in enumerate(ENONCES_E)]
    n = len(filles)
    R["sources"] = sorted([(SOURCES.get(x, x), x in FORMELLES, c / n) for x, c in Counter(x for f in filles for x in f["sources"]).items()],
                          key=lambda t: -t[2]) if n else []
    # par école et par tranche (contrôle et fichier pour la vague finale)
    eco = defaultdict(list)
    for f in filles:
        eco[f["ecole"]].append(f)
    R["ecoles"] = eco
    return R


# ----------------------------------------------------------------------------------------------------------------------
# 4. Le rapport
# ----------------------------------------------------------------------------------------------------------------------
def sous_groupes(doc, R, cle_groupe, libelles, titre):
    filles = R["filles"]
    valeurs = sorted({f.get(cle_groupe) for f in filles if f.get(cle_groupe)})
    if len(valeurs) < 2:
        return
    doc.ajouter(para(titre, style="Heading2"))
    lignes = []
    for v in valeurs:
        fs = [f for f in filles if f.get(cle_groupe) == v]
        lignes.append([libelles.get(v, v), {"t": nombre(len(fs)), "align": "right"}, {"t": nombre(len({f["ecole"] for f in fs})), "align": "right"}]
                      + [{"t": fmt_ic(estimer(obs(fs, c)), u), "align": "center"} for c, _, u in INDICATEURS])
    doc.ajouter(tableau(["", "Filles", "\u00c9coles", "Connaissances (points)", "Confiance en soi (/20)", "Sources d'aide", "Allô École", "Absence liée aux règles"],
                        lignes, [1150, 700, 760, 1450, 1400, 1400, 1350, 1428]))


def generer(filles, qc, cadre, vague, dossier_logos):
    R = calculer(filles, qc, cadre)
    E, par_g = R["est"], R["par_g"]
    n_ecoles = {g: len({f["ecole"] for f in fs}) for g, fs in par_g.items()}
    prevues = {g: sum(1 for c in (cadre or {}).values() if c.get("groupe") == g) for g in GROUPES} if cadre else {g: HYP["ecoles"] for g in GROUPES}
    jours = sorted(f["jour"] for f in filles if f["jour"])
    titre = f"Rapport de la situation de référence – {VAGUES.get(vague, vague)}" if vague != "baseline" else "Rapport de la situation de référence (baseline)"
    doc = Document(titre, f"Clubs des filles PAAF · {titre}")
    periode = f"du {jours[0].strftime('%d/%m/%Y')} au {jours[-1].strftime('%d/%m/%Y')}" if jours else "dates non disponibles"
    RM.entete(doc, {}, titre, f"Questionnaire des filles F5 · Collecte {periode} · {nombre(len(filles))} filles dans "
                              f"{nombre(len(R['ecoles']))} écoles", dossier_logos,
              lecture=["Les résultats portent sur les filles qui ont accepté l'entretien. Les valeurs entre crochets sont les **intervalles de confiance à 95 %**, "
                       "calculés en tenant compte du regroupement des filles par école"
                       + (" ; les réponses sont **pondérées** par le nombre d'inscrites de chaque tranche dans l'école." if qc["pondere"] else " ; les réponses ne sont pas pondérées (liste de l'échantillon absente)."),
                       "**Connaissances** : part de bonnes réponses, en points sur 100. **Confiance en soi** : score de 5 à 20. Les autres indicateurs sont des pourcentages de filles.",
                       "Les passages **[À compléter]** sont rédigés par l'équipe S&E avant l'envoi."],
              date_donnees=jours[-1].strftime("%Y-%m-%d") if jours else None)

    # ---- 1. résumé
    doc.ajouter(para("1. Résumé", style="Heading1"))
    attendues = sum(prevues.values()) * HYP["filles"]
    refus = sum(qc["refus"].values())
    msgs = [f"**{nombre(len(filles))} filles interrogées** dans {nombre(len(R['ecoles']))} écoles sur {nombre(sum(prevues.values()))} prévues "
            f"({pc(round(100 * len(filles) / attendues, 1))} des {nombre(attendues)} entretiens prévus) ; {nombre(refus)} refus "
            f"({pc(round(100 * refus / max(1, qc['recues']), 1))} des fiches)."]
    for cle, nom, unite in INDICATEURS:
        e = E[cle]
        if e["tous"]:
            msgs.append(f"{nom.split(' (')[0]} : **{fmt(e['tous']['m'], unite)}** {fmt_ic(e['tous'], unite)[len(fmt(e['tous']['m'], unite)):]} — "
                        f"cohorte 1 : {fmt(e['club']['m'] if e['club'] else None, unite)}, comparaison : {fmt(e['comparaison']['m'] if e['comparaison'] else None, unite)}.")
    desequ = [x for x in R["equilibre"] if x["c"] and (x["c"]["p"] < 0.05 or (x["ds"] is not None and abs(x["ds"]) > 0.25))]
    msgs.append("**Équilibre** : les deux groupes sont comparables sur toutes les caractéristiques mesurées." if not desequ else
                f"**Équilibre** : {len(desequ)} écart(s) notable(s) entre les groupes ({', '.join(x['nom'].lower() for x in desequ)}), à prendre en compte dans l'analyse finale.")
    pc_ = R["params"].get("conn")
    if pc_:
        msgs.append(f"**Échantillon** : corrélation intra-école de {dec(pc_['icc'], 2)} pour les connaissances (hypothèse {dec(HYP['icc'], 2)}), "
                    f"écart type de {dec(pc_['sd_aff'])} points (hypothèse {HYP['sd_conn']:.0f}) ; effet détectable recalculé : **{dec(pc_['mde'])} points** "
                    f"(prévu : {dec(HYP['mde_conn'])})" + (" : voir la recommandation de la section 6." if pc_["mde"] > HYP["mde_conn"] * 1.1 or pc_["icc"] > SEUIL_ICC_RENFORT else "."))
    faciles = [i["k"] for i in R["items"] if i["ok"] >= 0.9]
    faibles = [i["k"] for i in R["items"] if i["r"] is not None and i["r"] < 0.15]
    if faciles or faibles:
        msgs.append("**Questions à surveiller** : " + "; ".join(
            ([f"trop faciles dès la baseline : {', '.join(faciles)}"] if faciles else []) + ([f"peu liées au score : {', '.join(faibles)}"] if faibles else [])) + ".")
    for m in msgs:
        doc.ajouter(puce(m))
    doc.ajouter(para(apres=40), encadre("Interprétation de l'équipe S&E [À compléter]",
                                        ["Ce que ces résultats disent de la situation des filles avant les clubs ; points à porter à l'attention du PAAF.", " ", " "],
                                        fond="FBF7E9", bord="8A5A00"))

    # ---- 2. collecte
    doc.ajouter(para("2. Déroulement de la collecte", style="Heading1"))
    lignes = []
    for g, nom in GROUPES.items():
        recues = sum(1 for f in filles if f["groupe"] == g)
        lignes.append([nom, {"t": nombre(prevues[g]), "align": "right"}, {"t": nombre(n_ecoles[g]), "align": "right"},
                       {"t": nombre(prevues[g] * HYP["filles"]), "align": "right"}, {"t": nombre(recues), "align": "right"},
                       {"t": nombre(qc["refus"].get(g, 0)), "align": "right"}, {"t": pc(round(100 * recues / max(1, prevues[g] * HYP["filles"]), 1)), "align": "right"}])
    doc.ajouter(tableau(["Groupe", "Écoles prévues", "Écoles enquêtées", "Entretiens prévus", "Entretiens réalisés", "Refus", "Taux de réalisation"],
                        lignes, [2638, 1100, 1100, 1200, 1200, 1000, 1400]))
    durees = qc["durees"]
    if durees:
        doc.ajouter(para(f"Durée médiane d'un entretien : **{pc(round(statistics.median(durees)), ' minutes')}** ; {nombre(qc['courtes'])} entretiens de moins de "
                         f"{DUREE_MIN} minutes ({pc(round(100 * qc['courtes'] / len(durees), 1))}). Collecte {periode}, sur {len({j.date() for j in jours})} jours."))

    # ---- 3. profil
    doc.ajouter(para("3. Profil des filles interrogées", style="Heading1"))
    lignes = []
    for cle, nom, unite in [("age", "Âge moyen (ans)", "/20"), ("B", "Part des 15-18 ans", "%"), ("regles", "A déjà eu ses règles", "%")]:
        lignes.append([nom] + [{"t": fmt_ic(E[cle][g], unite), "align": "center"} for g in ("tous", "club", "comparaison")])
    doc.ajouter(tableau(["", "Ensemble", "Cohorte 1", "Comparaison"], lignes, [2938, 2200, 2250, 2250]))
    ages = Counter(int(f["age"]) for f in filles if f["age"] is not None)
    doc.ajouter(para("Répartition par âge : " + " ; ".join(f"{a} ans : {pc(round(100 * n / len(filles), 1))}" for a, n in sorted(ages.items())) + ".", taille=18))
    nr = sum(1 for f in filles if f["regles_nr"])
    doc.ajouter(para(f"{nombre(nr)} filles n'ont pas souhaité dire si elles avaient déjà eu leurs règles ; elles sont exclues de cette ligne.", taille=16, couleur=TEXTE_DOUX, italique=True))

    # ---- 4. indicateurs
    doc.ajouter(para("4. Valeurs de référence des indicateurs", style="Heading1"))
    doc.ajouter(tableau(["Indicateur (n° du cadre de mesure)", "Ensemble", "Cohorte 1 (avec club)", "Comparaison"],
                        [[nom] + [{"t": fmt_ic(E[c][g], u), "align": "center", "gras": g == "tous"} for g in ("tous", "club", "comparaison")]
                         for c, nom, u in INDICATEURS], [3238, 2100, 2150, 2150]))
    doc.ajouter(para("Absence liée aux règles : parmi les filles qui ont déjà eu leurs règles et qui ont répondu. L'indicateur 24 (sécurité dans le club) "
                     "ne se mesure qu'à partir de la mi-parcours.", taille=16, couleur=TEXTE_DOUX, italique=True))
    doc.ajouter(para("4.1 Connaissances par module du curriculum", style="Heading2"))
    doc.ajouter(tableau(["Module", "Ensemble", "", "Cohorte 1", "Comparaison"],
                        [[NOMS_MODULES[m], barre(E[m]["tous"]["m"] if E[m]["tous"] else None, 2400), {"t": fmt(E[m]["tous"]["m"] if E[m]["tous"] else None, "pts"), "align": "right"},
                          {"t": fmt(E[m]["club"]["m"] if E[m]["club"] else None, "pts"), "align": "right"},
                          {"t": fmt(E[m]["comparaison"]["m"] if E[m]["comparaison"] else None, "pts"), "align": "right"}] for m in MODULES],
                        [2638, 2600, 1300, 1550, 1550]))
    doc.ajouter(para("4.2 Confiance en soi : part des filles d'accord avec chaque énoncé", style="Heading2"))
    doc.ajouter(tableau(None, [[ENONCES_E[e], barre(v * 100, 2600, couleur="2F6F9F"), {"t": pc(round(v * 100, 1)), "align": "right"}] for e, v in R["e_items"]],
                        [4400, 3000, 2238], bordures=False))
    doc.ajouter(para("4.3 À qui s'adresser en cas de harcèlement ou de violence ? (sources citées spontanément)", style="Heading2"))
    doc.ajouter(tableau(None, [[nom + (" (formelle)" if formelle else ""), barre(v * 100, 2600, couleur="B0893A"), {"t": pc(round(v * 100, 1)), "align": "right"}]
                               for nom, formelle, v in R["sources"]], [4400, 3000, 2238], bordures=False))
    sous_groupes(doc, R, "tranche", TRANCHES, "4.4 Par tranche d'âge (deux groupes réunis)")
    sous_groupes(doc, R, "province", {}, "4.5 Par province éducationnelle (deux groupes réunis)")
    sous_groupes(doc, R, "milieu", {}, "4.6 Par milieu (deux groupes réunis)")

    # ---- 5. équilibre
    doc.ajouter(para("5. Équilibre entre les deux groupes", style="Heading1"))
    doc.ajouter(para("Le tirage au sort doit produire deux groupes semblables. Un écart standardisé supérieur à 0,25 (en valeur absolue) ou une différence "
                     "significative au seuil de 5 % est signalé ; il sera pris en compte dans l'analyse de l'effet.", taille=18, garder=True))
    lignes = []
    for x in R["equilibre"]:
        signale = x["c"] and (x["c"]["p"] < 0.05 or (x["ds"] is not None and abs(x["ds"]) > 0.25))
        lignes.append([x["nom"], {"t": fmt(x["a"]["m"] if x["a"] else None, x["unite"]), "align": "right"},
                       {"t": fmt(x["b"]["m"] if x["b"] else None, x["unite"]), "align": "right"},
                       {"t": ecart(x["c"]["d"], x["unite"]) if x["c"] else "—", "align": "right"},
                       {"t": "—" if x["ds"] is None else f"{x['ds']:+.2f}".replace(".", ",").replace("-", "−"), "align": "right"},
                       {"t": p_txt(x["c"]["p"] if x["c"] else None), "align": "right"},
                       {"t": "À suivre" if signale else "OK", "align": "center", "gras": True, "fond": "FBF0DC" if signale else "E3F1E7",
                        "couleur": "8A5A00" if signale else "1E6B3A"}])
    doc.ajouter(tableau(["Caractéristique", "Cohorte 1", "Comparaison", "Écart", "Écart standardisé", "p", ""], lignes, [2938, 1100, 1300, 1050, 1150, 900, 1200]))
    doc.ajouter(para("Comparaison non pondérée des filles interrogées ; test t avec erreurs types groupées par école.", taille=16, couleur=TEXTE_DOUX, italique=True))

    # ---- 6. paramètres
    doc.ajouter(para("6. Paramètres de l'échantillon et effet détectable", style="Heading1"))
    lignes = []
    noms_p = {"conn": ("Connaissances", "points", HYP["mde_conn"]), "autoeff": ("Confiance en soi", "points sur 20", HYP["mde_autoeff"]),
              "services": ("Sources d'aide", "points de %", HYP["mde_services"])}
    for cle, p in R["params"].items():
        nom, u, prevu = noms_p[cle]
        lignes.append([nom, {"t": f"{p['sd_aff']:.1f}".replace(".", ","), "align": "right"}, {"t": f"{p['icc']:.3f}".replace(".", ","), "align": "right"},
                       {"t": f"{1 + (HYP['filles'] * (1 - HYP['absents']) - 1) * p['icc']:.2f}".replace(".", ","), "align": "right"},
                       {"t": f"{prevu} {u}".replace(".", ","), "align": "right"}, {"t": f"{p['mde']:.1f} {u}".replace(".", ","), "align": "right", "gras": True},
                       {"t": f"{p['mde_50']:.1f}".replace(".", ","), "align": "right"}])
    doc.ajouter(tableau(["Indicateur", "Écart type", "Corrélation intra-école", "Effet de plan", "Effet détectable prévu", "Effet détectable recalculé", "Avec 50 écoles par groupe"],
                        lignes, [1838, 1100, 1300, 1100, 1500, 1500, 1300]))
    doc.ajouter(para(f"Calcul pour {HYP['ecoles']} écoles par groupe et {HYP['filles']} filles par école dont {int(HYP['absents'] * 100)} % d'absentes, "
                     "risque 5 % et puissance 80 %, une mesure par vague.", taille=16, couleur=TEXTE_DOUX, italique=True))
    if pc_:
        raisons = []
        if pc_["icc"] > SEUIL_ICC_RENFORT:
            raisons.append(f"la corrélation intra-école des connaissances ({dec(pc_['icc'], 2)}) dépasse le seuil de {dec(SEUIL_ICC_RENFORT, 2)} fixé dans la note méthodologique")
        if pc_["mde"] > HYP["mde_conn"] * 1.1:
            raisons.append(f"l'effet détectable recalculé ({dec(pc_['mde'], 1)} points) dépasse nettement les {dec(HYP['mde_conn'], 1)} points prévus"
                           + (f", surtout parce que l'écart type mesuré ({dec(pc_['sd_aff'], 1)}) est plus grand que prévu ({dec(HYP['sd_conn'], 0)})" if pc_["sd_aff"] > HYP["sd_conn"] * 1.1 else ""))
        if raisons:
            doc.ajouter(encadre("Recommandation", [("Attention : " + " ; ".join(raisons) + ". Ajouter 10 écoles par groupe pour la vague finale ramènerait l'effet détectable "
                                                    f"à {dec(pc_['mde_50'], 1)} points. À discuter avec le PAAF : renforcer l'échantillon, ou accepter de ne pouvoir démontrer "
                                                    "qu'un effet plus grand.")], fond="FBF0DC", bord="8A5A00"))
        else:
            doc.ajouter(encadre("Conclusion", [(f"Corrélation intra-école ({dec(pc_['icc'], 2)}) et effet détectable ({dec(pc_['mde'], 1)} points) conformes aux hypothèses : "
                                                "la taille d'échantillon prévue est maintenue.")]))

    # ---- 7. questions
    doc.ajouter(para("7. Qualité des questions de connaissances", style="Heading1"))
    doc.ajouter(para("Une question réussie par au moins 90 % des filles dès la baseline mesure peu de progrès possible ; une question peu liée au reste du score "
                     "(corrélation < 0,15) est peut-être ambiguë ou mal traduite. Ces questions sont signalées, mais pas retirées avant la vague finale.", taille=18, garder=True))
    lignes = []
    for i in R["items"]:
        flags = (["trop facile"] if i["ok"] >= 0.9 else []) + (["très difficile"] if i["ok"] <= 0.2 else []) + (["peu liée au score"] if i["r"] is not None and i["r"] < 0.15 else [])
        lignes.append([i["k"], ENONCES_ITEMS[i["k"]], {"t": pc(round(i["ok"] * 100)), "align": "right"}, {"t": pc(round(i["nsp"] * 100)), "align": "right"},
                       {"t": "—" if i["r"] is None else f"{i['r']:.2f}".replace(".", ","), "align": "right"},
                       {"t": ", ".join(flags), "couleur": "A3261E" if flags else None, "fond": "FBE3E1" if flags else None}])
    doc.ajouter(tableau(["N°", "Énoncé (bonne réponse)", "Bonnes réponses", "Je ne sais pas", "Corrélation avec le reste", "Signalement"], lignes, [500, 4438, 1000, 1000, 1100, 1600]))
    kr = " ; ".join(f"{TRANCHES[t]} : {v:.2f}".replace(".", ",") for t, v in R["kr20"].items() if v is not None)
    doc.ajouter(para(f"Cohérence interne (KR-20) du test de connaissances : {kr}. Confiance en soi (alpha de Cronbach, 5 énoncés) : "
                     + (f"{R['alpha_e']:.2f}".replace(".", ",") if R["alpha_e"] is not None else "—") + ". Une valeur d'au moins 0,70 est souhaitable.", taille=18))

    # ---- 8. qualité des données
    doc.ajouter(para("8. Contrôle de la qualité des données", style="Heading1"))
    pb = []
    for e, c in sorted((cadre or {}).items()):
        if e not in R["ecoles"]:
            pb.append([e, GROUPES.get(c.get("groupe"), "—"), "0", "0", "École non enquêtée"])
    for e, fs in sorted(R["ecoles"].items()):
        na, nb = sum(1 for f in fs if f["tranche"] == "A"), sum(1 for f in fs if f["tranche"] == "B")
        motifs = []
        if na + nb > HYP["filles"]:
            motifs.append(f"plus de {HYP['filles']} fiches")
        if na < FILLES_PAR_TRANCHE - 2 or nb < FILLES_PAR_TRANCHE - 2:
            motifs.append("moins de 10 entretiens dans une tranche (refus ou absences non remplacés ?)")
        if e in qc["hors_echantillon"]:
            motifs.append("école absente de la liste de l'échantillon")
        if e in qc["groupe_incoherent"]:
            motifs.append("groupe saisi différent de la liste")
        if motifs:
            pb.append([e, GROUPES.get(fs[0]["groupe"], "—"), str(na), str(nb), " ; ".join(motifs)])
    controles = [
        ["Fiches reçues pour cette vague", nombre(qc["recues"]), ""],
        ["Refus de la fille", nombre(sum(qc["refus"].values())), "Normal s'il reste faible ; un taux élevé dans une école est à expliquer"],
        ["Doublons écartés (mêmes réponses, même école)", nombre(len(qc["doublons"])), ", ".join(sorted(set(qc["doublons"]))) or ""],
        [f"Entretiens de moins de {DUREE_MIN} minutes", nombre(qc["courtes"]), "Observer l'enquêtrice concernée"],
        ["Âge incohérent avec la tranche", nombre(qc["age_tranche"]), "Vérifier la tranche choisie sur la tablette"],
        ["Fiches rejetées dans SurveyCTO", nombre(qc["rejetees"]), "Exclues de l'analyse"],
    ]
    doc.ajouter(tableau(["Contrôle", "Nombre", "Commentaire"], controles, [4200, 1100, 4338]))
    if pb:
        doc.ajouter(para("Écoles à vérifier", style="Heading2"))
        doc.ajouter(tableau(["École", "Groupe", "Fiches 12-14", "Fiches 15-18", "Problème"], pb, [1100, 2700, 1000, 1000, 3838]))
    if qc["col_enq"]:
        doc.ajouter(para("Par enquêtrice", style="Heading2"))
        par_e = defaultdict(list)
        for f in filles:
            par_e[f["enq"] or "?"].append(f)
        nsp_e = {e: sum(v["nsp"] for f in fs for v in f["items"].values()) / max(1, sum(len(f["items"]) for f in fs)) for e, fs in par_e.items()}
        med_nsp = statistics.median(nsp_e.values())
        lignes = []
        for e in sorted(par_e):
            fs = par_e[e]
            d = [f["duree"] for f in fs if f["duree"] is not None]
            courtes = sum(1 for x in d if x < DUREE_MIN)
            alerte = (d and statistics.median(d) < DUREE_MIN + 2) or nsp_e[e] > 1.5 * med_nsp or (d and courtes / len(d) > 0.2)
            lignes.append([e, {"t": nombre(len(fs)), "align": "right"}, {"t": pc(round(statistics.median(d)), " min") if d else "—", "align": "right"},
                           {"t": nombre(courtes), "align": "right"}, {"t": pc(round(nsp_e[e] * 100, 1)), "align": "right"},
                           {"t": "À observer" if alerte else "OK", "align": "center", "gras": True, "fond": "FBF0DC" if alerte else "E3F1E7", "couleur": "8A5A00" if alerte else "1E6B3A"}])
        doc.ajouter(tableau(["Enquêtrice", "Entretiens", "Durée médiane", f"Moins de {DUREE_MIN} min", "« Je ne sais pas »", ""], lignes, [2038, 1400, 1500, 1500, 1700, 1500]))
        doc.ajouter(para("« À observer » : durée médiane très courte, plus de 20 % d'entretiens courts, ou une fois et demie plus de « je ne sais pas » que la médiane des enquêtrices.",
                         taille=16, couleur=TEXTE_DOUX, italique=True))
    else:
        doc.ajouter(encadre("Contrôle par enquêtrice impossible", [
            "L'export F5 ne contient pas l'identifiant de l'enquêtrice. Il faut l'ajouter au formulaire avant la collecte (champ « enquetrice », liste des codes) "
            "pour suivre la durée des entretiens et les « je ne sais pas » par enquêtrice, comme prévu dans la note méthodologique."], fond="FBF0DC", bord="8A5A00"))

    # ---- 9. valeurs de référence
    doc.ajouter(para("9. Valeurs de référence pour le cadre de mesure et propositions de cibles", style="Heading1"))
    doc.ajouter(para("Valeurs à reporter dans le cadre de mesure et le tableau de bord. L'effet détectable indique le plus petit progrès que l'évaluation "
                     "pourra démontrer : une cible plus basse ne serait pas vérifiable.", taille=18, garder=True))
    mde_par = {"conn": R["params"].get("conn", {}).get("mde"), "autoeff": R["params"].get("autoeff", {}).get("mde"), "services": R["params"].get("services", {}).get("mde")}
    lignes = []
    for c, nom, u in INDICATEURS:
        m = mde_par.get(c)
        lignes.append([nom, {"t": fmt(E[c]["tous"]["m"] if E[c]["tous"] else None, u), "align": "right", "gras": True},
                       {"t": fmt(E[c]["club"]["m"] if E[c]["club"] else None, u), "align": "right"},
                       {"t": "—" if m is None else (f"{m:.1f}".replace(".", ",") + (" pt" if u != "/20" else "")), "align": "right"}, ""])
    doc.ajouter(tableau(["Indicateur", "Baseline (ensemble)", "Baseline cohorte 1", "Effet détectable", "Cible proposée [À compléter]"], lignes, [3638, 1400, 1400, 1300, 1900]))

    # ---- 10. limites
    doc.ajouter(para("10. Limites et suites [À compléter]", style="Heading1"))
    lim = ["Le questionnaire étant anonyme, les mêmes filles ne peuvent pas être suivies d'une vague à l'autre : l'effet sera estimé en comparant les groupes d'écoles.",
           "Les réponses sur les règles et les absences sont déclaratives ; une partie des filles a choisi de ne pas répondre."]
    if not qc["pondere"]:
        lim.append("La liste de l'échantillon (ecoles_echantillon.csv) n'a pas été fournie : pas de pondération, pas de contrôle des écoles non enquêtées, pas de résultats par milieu.")
    if not qc["col_enq"]:
        lim.append("Pas d'identifiant d'enquêtrice dans les données : contrôle par enquêtrice impossible.")
    for l in lim:
        doc.ajouter(puce(l))
    doc.ajouter(encadre("Autres limites et prochaines étapes [À compléter]", ["Difficultés de terrain, écoles remplacées, décisions à prendre avec le PAAF.", " "], fond="FBF7E9", bord="8A5A00"))

    # ---- annexe
    doc.ajouter(para("Annexe – Méthodes de calcul", style="Heading1"))
    doc.ajouter(tableau(["Élément", "Méthode"], [
        ["Connaissances (21)", "Part de bonnes réponses aux 20 questions (21 pour les 15-18 ans, question k13 en plus) ; « je ne sais pas » compte comme une erreur."],
        ["Confiance en soi (22)", "Somme des 5 énoncés notés de 1 (pas du tout d'accord) à 4 (tout à fait d'accord) : score de 5 à 20."],
        ["Sources d'aide (23)", "Au moins 2 sources citées, dont au moins une formelle : point focal EAS/HS, Allô École, centre de santé, service psychosocial."],
        ["Absences liées aux règles (26)", "Parmi les filles déjà réglées ayant répondu : au moins un jour d'école manqué le mois dernier à cause des règles."],
        ["Intervalle de confiance", "Moyenne pondérée ; erreur type par linéarisation avec les écoles comme grappes ; loi de Student à (nombre d'écoles − 1) degrés de liberté."],
        ["Pondération", "Chaque fille représente les inscrites (ou pré-inscrites) de sa tranche dans son école, divisées par le nombre de filles interrogées dans cette tranche."],
        ["Équilibre", "Différence non pondérée entre groupes ; test t avec erreurs types groupées par école ; écart standardisé = différence ÷ écart type individuel."],
        ["Corrélation intra-école", "Estimateur de l'analyse de variance à un facteur (écoles de tailles inégales)."],
        ["Effet détectable", "(t 0,975 + t 0,80) × √(2 σ² (1 + (m − 1) ρ) ÷ (G m)), G écoles par groupe, m filles par école, ρ corrélation intra-école."],
    ], [2600, 7038]))
    doc.ajouter(para("Le rapport ne contient que des résultats agrégés. Les réponses individuelles restent sur le serveur SurveyCTO et l'ordinateur de l'équipe S&E.",
                     taille=16, couleur=TEXTE_DOUX, italique=True))
    return doc, R


def ecrire_par_ecole(R, chemin):
    with open(chemin, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ecole", "groupe", "province", "milieu", "tranche", "filles", "conn_moy", "autoeff_moy", "services_pct", "allo_pct", "absence_pct", "absence_n"])
        for e, fs in sorted(R["ecoles"].items()):
            for tr in TRANCHES:
                g = [f for f in fs if f["tranche"] == tr]
                if not g:
                    continue
                moy = lambda k: round(sum(f[k] for f in g if f[k] is not None) / max(1, sum(1 for f in g if f[k] is not None)), 2)
                ab = [f["absence"] for f in g if f["absence"] is not None]
                w.writerow([e, g[0]["groupe"], g[0]["province"], g[0].get("milieu") or "", tr, len(g), moy("conn"), moy("autoeff"),
                            round(100 * moy("services"), 1), round(100 * moy("allo"), 1), round(100 * sum(ab) / len(ab), 1) if ab else "", len(ab)])


def main():
    ici = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Analyse de la baseline (questionnaire F5) et rapport Word")
    ap.add_argument("--f5", help="export CSV du formulaire F5 (par défaut : trouvé dans exports_surveycto)")
    ap.add_argument("--ecoles", help="liste des écoles de l'échantillon (par défaut : exports_surveycto/ecoles_echantillon.csv si elle existe)")
    ap.add_argument("--vague", default="baseline", choices=list(VAGUES), help="vague à analyser (par défaut : baseline)")
    ap.add_argument("--sortie", default=os.path.join(ici, "rapports"))
    a = ap.parse_args()
    f5 = a.f5 or trouver_f5(os.path.join(ici, "exports_surveycto"))
    if not f5 or not os.path.exists(f5):
        sys.exit("Export F5 introuvable : placez l'export CSV du questionnaire F5 dans exports_surveycto, ou indiquez-le avec --f5.")
    chemin_ecoles = a.ecoles or next((c for c in (os.path.join(ici, "exports_surveycto", "ecoles_echantillon.csv"), os.path.join(ici, "ecoles_echantillon.csv"))
                                      if os.path.exists(c)), None)
    cadre = {r["ecole"]: r for r in lire_csv(chemin_ecoles)} if chemin_ecoles else None
    brut = lire_csv(f5)
    filles, qc = preparer(brut, a.vague, cadre)
    if len({f["ecole"] for f in filles}) < 2:
        sys.exit(f"Pas assez de données pour la vague « {a.vague} » dans {f5} ({len(filles)} fiches retenues).")
    print(f"Export F5 : {f5} ({len(brut)} fiches) ; liste des écoles : {chemin_ecoles or 'absente (pas de pondération)'}")
    doc, R = generer(filles, qc, cadre, a.vague, os.path.join(ici, "logos"))
    os.makedirs(a.sortie, exist_ok=True)
    chemin = os.path.join(a.sortie, "Rapport_baseline.docx" if a.vague == "baseline" else f"Rapport_F5_{a.vague}.docx")
    doc.enregistrer(chemin)
    par_ecole = os.path.join(a.sortie, f"F5_par_ecole_{a.vague}.csv")
    ecrire_par_ecole(R, par_ecole)
    print(f"Rapport prêt : {chemin}")
    print(f"Résultats par école : {par_ecole} (à garder pour l'analyse de la vague finale)")


if __name__ == "__main__":
    main()
