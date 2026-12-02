-- PAAF S&E : structure de la base (PostgreSQL 15+, compatible Supabase).
-- Les noms de colonnes reprennent ceux des formulaires F1 à F8 : le calcul du tableau de bord réutilise la logique existante.
-- Aucune donnée nominative de fille : seulement un code (club + numéro). Les noms restent sur le registre papier de l'école.
-- Chaque saisie porte un identifiant créé sur le téléphone (id) : un envoi répété après une coupure ne crée pas de doublon.

create extension if not exists pgcrypto;

-- ------------------------------------------------------------------ référentiel
create table if not exists personnes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid unique,                                   -- compte de connexion (auth.users de Supabase)
  code text unique not null,                             -- ANI-0104, SUP-001, FP-01, FN-01, ENQ-01…
  role text not null check (role in ('admin', 'coordination', 'formateur_national', 'formateur_provincial',
                                     'superviseur', 'animatrice', 'point_focal', 'enqueteur')),
  sexe text check (sexe in ('F', 'M')),
  province text check (province in ('KAS1', 'KAS2')),
  type_animatrice text check (type_animatrice in ('afriyan', 'enseignante')),
  actif boolean not null default true,
  cree_le timestamptz not null default now()
);

create table if not exists ecoles (
  code text primary key,                                 -- E104
  nom text,
  province text not null check (province in ('KAS1', 'KAS2')),
  ville text,
  milieu text check (milieu in ('urbain', 'rural')),
  cohorte text check (cohorte in ('C1', 'C2')),
  lat double precision,
  lon double precision,
  animatrice_id uuid references personnes(id),
  superviseur_id uuid references personnes(id),
  point_focal_id uuid references personnes(id)
);

create table if not exists clubs (
  code text primary key,                                 -- E104-A (12-14 ans), E104-B (15-18 ans)
  ecole text not null references ecoles(code),
  tranche text not null check (tranche in ('A', 'B')),
  unique (ecole, tranche)
);

-- ------------------------------------------------------------------ saisies (une table par formulaire)
-- Colonnes communes : id (créé sur le téléphone), saisi_par, recu_le (arrivée sur le serveur, sert à la ponctualité).

create table if not exists installations (                -- F1
  id uuid primary key default gen_random_uuid(),
  club text not null references clubs(code),
  date_installation date not null,
  club_operationnel boolean not null,
  sans_hommes boolean,
  anim_formee boolean, anim_code_conduite boolean, reunion_parents boolean, services_referencement integer,
  jour_seance text,
  lat double precision, lon double precision,          -- position GPS relevée à l'installation
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists inscriptions (                 -- F2
  id uuid primary key default gen_random_uuid(),
  code_fille text unique not null,                       -- E104-A-07
  club text not null references clubs(code),
  date_inscription date not null,
  consent_parent boolean not null,
  assent_fille boolean not null,
  age integer check (age between 10 and 20),
  classe text,
  handicap boolean not null default false,
  vulnerabilite text[] not null default '{}',
  deja_redouble boolean,
  leader boolean,
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists seances (                      -- F3
  id uuid primary key default gen_random_uuid(),
  club text not null references clubs(code),
  date_seance date not null,
  num_seance integer,
  module text,                                            -- M0 à M5
  ua text,                                                -- UA3_2A
  duree integer,
  methodes text[] not null default '{}',
  difficultes text[] not null default '{}',
  presence text[] not null default '{}',                 -- codes des filles présentes
  nb_inscrites integer,                                   -- filles actives au moment de la séance
  nb_handicap_presentes integer,
  nb_handicap_inscrites integer,
  collation_servie boolean,
  contribution_demandee boolean,
  protocole_applique text check (protocole_applique in ('1', '0', 'na')),
  statut text not null default 'soumis' check (statut in ('soumis', 'valide', 'renvoye')),
  commentaire_validation text,
  valide_par uuid references personnes(id),
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists visites (                      -- F4
  id uuid primary key default gen_random_uuid(),
  club text not null references clubs(code),
  superviseur_code text,
  date_visite date not null,
  type_visite text not null check (type_visite in ('presentiel', 'telephone')),
  seances_prevues_mois integer, seances_registre_mois integer,
  nb_presentes_compte integer, nb_presentes_registre integer,
  consent_complets boolean, registre_secu boolean,
  c_prep smallint, c_obj smallint, c_methode smallint, c_particip smallint, c_inclusion smallint,
  c_langue smallint, c_temps smallint, c_climat smallint, c_messages smallint, c_eval smallint,
  nb_actions_closes integer, nb_actions_precedentes integer,
  actions jsonb not null default '[]',                   -- [{probleme, categorie, action}]
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now(),
  check (coalesce(c_prep, 0) between 0 and 2 and coalesce(c_eval, 0) between 0 and 2)
);

create table if not exists formations (                   -- F6 (un test par participant et par type)
  id uuid primary key default gen_random_uuid(),
  niveau text not null check (niveau in ('central', 'provincial', 'animatrice')),
  participant_code text not null,
  sexe text check (sexe in ('F', 'M')),
  province text,
  type_test text not null check (type_test in ('pre', 'post')),
  score numeric,
  jours_presence integer, jours_prevus integer,
  code_conduite boolean, certifie boolean,
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now(),
  unique (niveau, participant_code, type_test)
);

create table if not exists sorties (                      -- F7
  id uuid primary key default gen_random_uuid(),
  code_fille text unique not null references inscriptions(code_fille),
  club text not null references clubs(code),
  date_sortie date not null,
  motif text not null,
  toujours_scolarisee boolean,
  pf_informe boolean,
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists suivi_scolaire (               -- F8
  id uuid primary key default gen_random_uuid(),
  annee text not null,                                    -- 2027-2028
  type_fiche text not null check (type_fiche in ('fille', 'ecole')),
  ecole text not null references ecoles(code),
  club text references clubs(code),
  code_fille text,
  statut text, motif_non text,
  nb_filles_an_dernier integer, nb_filles_reinscrites integer, nb_membres_an_dernier integer,
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists enquete_f5 (                   -- F5, anonyme : aucun lien avec le code des filles
  id uuid primary key default gen_random_uuid(),
  vague text not null check (vague in ('baseline', 'mi', 'final')),
  groupe text not null check (groupe in ('club', 'comparaison')),
  province text, ecole text, tranche text,
  enquetrice text,
  reponses jsonb not null,                               -- questions et scores calculés, noms des champs de F5
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

create table if not exists orientations_protection (     -- module cloisonné : point focal et administrateur seulement
  id uuid primary key default gen_random_uuid(),
  club text not null references clubs(code),
  date_signalement date not null,
  type_service text,                                      -- sante, psy, police, pf_ecole…
  statut text not null default 'ouverte' check (statut in ('ouverte', 'prise_en_charge', 'close')),
  saisi_par uuid references personnes(id) default null,
  recu_le timestamptz not null default now()
);

-- ------------------------------------------------------------------ résultats calculés
create table if not exists tableau_de_bord (             -- instantané au format du tableau de bord (moteur.js)
  id bigint generated always as identity primary key,
  calcule_le timestamptz not null default now(),
  donnees jsonb not null
);

create index if not exists seances_club_date on seances (club, date_seance);
create index if not exists visites_club_date on visites (club, date_visite);
create index if not exists inscriptions_club on inscriptions (club);
