-- PAAF S&E : droits d'accès appliqués par la base (Row Level Security).
-- Chaque profil ne lit et n'écrit que son périmètre, même en cas d'erreur dans l'application.
-- auth.uid() est fourni par Supabase (identifiant du compte connecté) ; le compte de service (calcul du tableau
-- de bord, import) passe outre ces règles.

-- ------------------------------------------------------------------ qui suis-je ?
create or replace function mon_id() returns uuid language sql stable security definer set search_path = public as $$
  select id from personnes where user_id = auth.uid() and actif limit 1
$$;

create or replace function mon_role() returns text language sql stable security definer set search_path = public as $$
  select role from personnes where user_id = auth.uid() and actif limit 1
$$;

-- Écoles de mon périmètre : tout pour l'administrateur ; ses écoles pour le superviseur, l'animatrice et le point focal.
create or replace function mes_ecoles() returns setof text language sql stable security definer set search_path = public as $$
  select e.code from ecoles e join personnes p on p.user_id = auth.uid() and p.actif
  where p.role = 'admin'
     or (p.role = 'superviseur' and e.superviseur_id = p.id)
     or (p.role = 'animatrice' and e.animatrice_id = p.id)
     or (p.role = 'point_focal' and e.point_focal_id = p.id)
$$;

create or replace function mes_clubs() returns setof text language sql stable security definer set search_path = public as $$
  select c.code from clubs c where c.ecole in (select mes_ecoles())
$$;

grant execute on function mon_id(), mon_role(), mes_ecoles(), mes_clubs() to authenticated;

-- ------------------------------------------------------------------ marquage des saisies
-- Le serveur fixe l'auteur et l'heure de réception : un téléphone ne peut pas les falsifier.
create or replace function marquer_saisie() returns trigger language plpgsql security definer set search_path = public as $$
begin
  if mon_id() is not null then
    new.saisi_par := mon_id();
    new.recu_le := now();
  end if;
  return new;
end $$;

-- Séances : l'animatrice corrige une séance non validée (elle repasse « soumise ») ; le superviseur ne change que la validation.
create or replace function controler_seance() returns trigger language plpgsql security definer set search_path = public as $$
declare r text := mon_role();
begin
  if r = 'animatrice' then
    if old.statut = 'valide' then
      raise exception 'Séance déjà validée : demandez une correction à votre superviseur.';
    end if;
    new.statut := 'soumis'; new.valide_par := null; new.commentaire_validation := old.commentaire_validation;
    new.saisi_par := old.saisi_par;
  elsif r = 'superviseur' then
    if (to_jsonb(new) - array['statut', 'commentaire_validation', 'valide_par', 'recu_le'])
       is distinct from (to_jsonb(old) - array['statut', 'commentaire_validation', 'valide_par', 'recu_le']) then
      raise exception 'Le superviseur valide ou renvoie une séance ; il ne modifie pas son contenu.';
    end if;
    new.valide_par := mon_id();
    new.recu_le := old.recu_le;
  end if;
  return new;
end $$;

create or replace function controler_inscription() returns trigger language plpgsql as $$
begin
  if new.code_fille not like new.club || '-%' then
    raise exception 'Le code de la fille doit commencer par le code de son club (%).', new.club;
  end if;
  if not (new.consent_parent and new.assent_fille) then
    raise exception 'Inscription impossible sans le consentement du parent et l''accord de la fille.';
  end if;
  return new;
end $$;

do $$
declare t text;
begin
  foreach t in array array['installations', 'inscriptions', 'seances', 'visites', 'formations', 'sorties',
                           'suivi_scolaire', 'enquete_f5', 'orientations_protection'] loop
    execute format('drop trigger if exists marquer on %I', t);
    execute format('create trigger marquer before insert on %I for each row execute function marquer_saisie()', t);
  end loop;
end $$;
drop trigger if exists controler on seances;
create trigger controler before update on seances for each row execute function controler_seance();
drop trigger if exists controler on inscriptions;
create trigger controler before insert or update on inscriptions for each row execute function controler_inscription();

-- ------------------------------------------------------------------ règles par table
do $$
declare t text;
begin
  foreach t in array array['personnes', 'ecoles', 'clubs', 'installations', 'inscriptions', 'seances', 'visites', 'formations',
                           'sorties', 'suivi_scolaire', 'enquete_f5', 'orientations_protection', 'tableau_de_bord'] loop
    execute format('alter table %I enable row level security', t);
    execute format('alter table %I force row level security', t);
  end loop;
end $$;

grant usage on schema public to authenticated;
grant select, insert, update, delete on all tables in schema public to authenticated;
revoke all on all tables in schema public from anon;

-- Référentiel
drop policy if exists lire on personnes;
create policy lire on personnes for select to authenticated using (user_id = auth.uid() or mon_role() = 'admin');
-- le superviseur voit la fiche des animatrices de ses écoles (code, type), pas celle des autres
drop policy if exists equipe on personnes;
create policy equipe on personnes for select to authenticated
  using (mon_role() = 'superviseur' and id in (select animatrice_id from ecoles where code in (select mes_ecoles())));
drop policy if exists gerer on personnes;
create policy gerer on personnes for all to authenticated using (mon_role() = 'admin') with check (mon_role() = 'admin');

drop policy if exists lire on ecoles;
create policy lire on ecoles for select to authenticated using (code in (select mes_ecoles()) or mon_role() = 'coordination');
drop policy if exists gerer on ecoles;
create policy gerer on ecoles for all to authenticated using (mon_role() = 'admin') with check (mon_role() = 'admin');

drop policy if exists lire on clubs;
create policy lire on clubs for select to authenticated using (code in (select mes_clubs()) or mon_role() = 'coordination');
drop policy if exists gerer on clubs;
create policy gerer on clubs for all to authenticated using (mon_role() = 'admin') with check (mon_role() = 'admin');

-- Saisies de l'animatrice (installation, inscriptions, séances, sorties, suivi scolaire) : ses clubs ; le superviseur
-- lit les clubs de ses écoles et valide les séances ; l'administrateur voit tout.
do $$
declare t text;
begin
  foreach t in array array['installations', 'inscriptions', 'seances', 'sorties', 'suivi_scolaire'] loop
    execute format('drop policy if exists lire on %I', t);
    execute format($p$create policy lire on %I for select to authenticated
                     using (mon_role() in ('admin', 'superviseur', 'animatrice') and %s in (select %s))$p$,
                   t, case when t = 'suivi_scolaire' then 'ecole' else 'club' end,
                   case when t = 'suivi_scolaire' then 'mes_ecoles()' else 'mes_clubs()' end);
    execute format('drop policy if exists ajouter on %I', t);
    execute format($p$create policy ajouter on %I for insert to authenticated
                     with check (mon_role() in ('admin', 'animatrice') and %s in (select %s))$p$,
                   t, case when t = 'suivi_scolaire' then 'ecole' else 'club' end,
                   case when t = 'suivi_scolaire' then 'mes_ecoles()' else 'mes_clubs()' end);
    execute format('drop policy if exists modifier on %I', t);
    execute format($p$create policy modifier on %1$I for update to authenticated
                     using (mon_role() in ('admin', 'animatrice') and %2$s in (select %3$s))
                     with check (%2$s in (select %3$s))$p$,
                   t, case when t = 'suivi_scolaire' then 'ecole' else 'club' end,
                   case when t = 'suivi_scolaire' then 'mes_ecoles()' else 'mes_clubs()' end);
    execute format('drop policy if exists supprimer on %I', t);
    execute format($p$create policy supprimer on %I for delete to authenticated using (mon_role() = 'admin')$p$, t);
  end loop;
end $$;
-- le superviseur valide les séances de ses clubs (le déclencheur l'empêche d'en changer le contenu)
drop policy if exists valider on seances;
create policy valider on seances for update to authenticated
  using (mon_role() = 'superviseur' and club in (select mes_clubs())) with check (club in (select mes_clubs()));

-- Visites : écrites par le superviseur ; lues aussi par l'animatrice du club (retour de visite)
drop policy if exists lire on visites;
create policy lire on visites for select to authenticated
  using (mon_role() in ('admin', 'superviseur', 'animatrice') and club in (select mes_clubs()));
drop policy if exists ajouter on visites;
create policy ajouter on visites for insert to authenticated
  with check (mon_role() in ('admin', 'superviseur') and club in (select mes_clubs()));
drop policy if exists modifier on visites;
create policy modifier on visites for update to authenticated
  using ((mon_role() = 'admin') or (mon_role() = 'superviseur' and saisi_par = mon_id())) with check (club in (select mes_clubs()));

-- Formation : chaque formateur saisit et relit ses propres tests
drop policy if exists lire on formations;
create policy lire on formations for select to authenticated using (mon_role() = 'admin' or saisi_par = mon_id());
drop policy if exists ajouter on formations;
create policy ajouter on formations for insert to authenticated
  with check (mon_role() in ('admin', 'formateur_national', 'formateur_provincial'));
drop policy if exists modifier on formations;
create policy modifier on formations for update to authenticated using (mon_role() = 'admin' or saisi_par = mon_id());

-- Enquête F5 : l'enquêtrice envoie, ne relit rien
drop policy if exists lire on enquete_f5;
create policy lire on enquete_f5 for select to authenticated using (mon_role() = 'admin');
drop policy if exists ajouter on enquete_f5;
create policy ajouter on enquete_f5 for insert to authenticated with check (mon_role() in ('admin', 'enqueteur'));

-- Protection : l'animatrice ou le superviseur signale ; seuls le point focal de l'école et l'administrateur lisent et suivent
drop policy if exists lire on orientations_protection;
create policy lire on orientations_protection for select to authenticated
  using (mon_role() = 'admin' or (mon_role() = 'point_focal' and club in (select mes_clubs())));
drop policy if exists ajouter on orientations_protection;
create policy ajouter on orientations_protection for insert to authenticated
  with check (mon_role() in ('admin', 'animatrice', 'superviseur') and club in (select mes_clubs()));
drop policy if exists modifier on orientations_protection;
create policy modifier on orientations_protection for update to authenticated
  using (mon_role() = 'admin' or (mon_role() = 'point_focal' and club in (select mes_clubs())));

-- Tableau de bord : chiffres agrégés, lus par l'encadrement ; écrits seulement par le calcul (compte de service)
drop policy if exists lire on tableau_de_bord;
create policy lire on tableau_de_bord for select to authenticated
  using (mon_role() in ('admin', 'coordination', 'superviseur', 'formateur_national', 'formateur_provincial'));
