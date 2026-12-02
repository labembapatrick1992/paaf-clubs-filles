-- Tests des droits d'accès (à lancer sur une base de test remplie par import_surveycto.py).
-- Chaque test affiche OK ou arrête le script avec le message ÉCHEC.
\set ON_ERROR_STOP 1
set client_min_messages = notice;

-- comptes de test : une animatrice (école E101), son superviseur, un autre superviseur, la coordination, un point focal
update personnes set user_id = '00000000-0000-0000-0000-00000000a101'
  where id = (select animatrice_id from ecoles where code = 'E101');
update personnes set user_id = '00000000-0000-0000-0000-00000000c001'
  where id = (select superviseur_id from ecoles where code = 'E101');
insert into personnes (code, role, user_id) values ('COORD-01', 'coordination', '00000000-0000-0000-0000-0000000c0000'),
  ('PF-E101', 'point_focal', '00000000-0000-0000-0000-0000000f0101'), ('FP-01', 'formateur_provincial', '00000000-0000-0000-0000-0000000fb001');
update ecoles set point_focal_id = (select id from personnes where code = 'PF-E101') where code = 'E101';
insert into orientations_protection (club, date_signalement, type_service) values ('E101-A', '2027-03-02', 'sante'), ('E201-A', '2027-03-05', 'psy');
grant all on all tables in schema public to authenticated;  -- comme Supabase ; les règles filtrent

create or replace function pg_temp.verifier(condition boolean, message text) returns void language plpgsql as $$
begin
  if not condition then raise exception 'ÉCHEC : %', message; end if;
  raise notice 'OK : %', message;
end $$;

-- ---------------------------------------------------------------- animatrice
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
select pg_temp.verifier((select count(*) from clubs) = 2 and (select bool_and(code like 'E101-%') from clubs), 'animatrice : ne voit que ses 2 clubs');
select pg_temp.verifier((select count(*) from inscriptions) > 0 and (select bool_and(club like 'E101-%') from inscriptions), 'animatrice : ne voit que les filles de ses clubs');
select pg_temp.verifier((select count(*) from seances where club not like 'E101-%') = 0, 'animatrice : ne voit que les séances de ses clubs');
select pg_temp.verifier((select count(*) from visites) > 0 and (select bool_and(club like 'E101-%') from visites), 'animatrice : lit les visites de ses clubs (retour du superviseur)');
select pg_temp.verifier((select count(*) from tableau_de_bord) = 0, 'animatrice : pas d''accès au tableau de bord complet');
select pg_temp.verifier((select count(*) from orientations_protection) = 0, 'animatrice : ne lit pas le module protection');
select pg_temp.verifier((select count(*) from personnes) = 1, 'animatrice : ne voit que sa propre fiche');
insert into seances (id, club, date_seance, num_seance, presence, nb_inscrites, saisi_par, recu_le)
  values ('11111111-1111-1111-1111-111111111111', 'E101-A', '2027-04-28', 99, '{E101-A-01,E101-A-02}', 24, null, '2000-01-01');
select pg_temp.verifier((select saisi_par = mon_id() and recu_le > now() - interval '1 minute' and statut = 'soumis'
                         from seances where id = '11111111-1111-1111-1111-111111111111'), 'animatrice : l''auteur et l''heure sont fixés par le serveur');
insert into orientations_protection (club, date_signalement, type_service) values ('E101-B', '2027-04-28', 'pf_ecole');
select pg_temp.verifier(true, 'animatrice : peut signaler une orientation de protection pour son club');
do $$ begin
  insert into seances (club, date_seance) values ('E102-A', '2027-04-28');
  raise exception 'ÉCHEC : animatrice a écrit dans le club d''une autre école';
exception when insufficient_privilege then raise notice 'OK : animatrice : refus d''écrire dans le club d''une autre école';
end $$;
do $$ begin
  insert into inscriptions (code_fille, club, date_inscription, consent_parent, assent_fille) values ('E101-B-99', 'E101-A', '2027-04-28', true, true);
  raise exception 'ÉCHEC : code de fille incohérent accepté';
exception when raise_exception then raise notice 'OK : inscription refusée si le code ne correspond pas au club';
end $$;
do $$ begin
  insert into inscriptions (code_fille, club, date_inscription, consent_parent, assent_fille) values ('E101-A-99', 'E101-A', '2027-04-28', true, false);
  raise exception 'ÉCHEC : inscription sans accord de la fille acceptée';
exception when raise_exception then raise notice 'OK : inscription refusée sans consentement et accord';
end $$;
commit;

-- ---------------------------------------------------------------- anonyme (sans connexion)
begin;
set local role anon;
do $$ begin
  perform count(*) from inscriptions;
  raise exception 'ÉCHEC : accès anonyme possible';
exception when insufficient_privilege then raise notice 'OK : sans connexion, aucun accès aux données';
end $$;
commit;

-- ---------------------------------------------------------------- superviseur : validation
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000c001"}';
select pg_temp.verifier((select count(distinct c.ecole) from seances s join clubs c on c.code = s.club)
                        = (select count(*) from ecoles), 'superviseur : voit les séances de toutes ses écoles et seulement elles');
select pg_temp.verifier((select bool_and(e.superviseur_id = mon_id()) from ecoles e), 'superviseur : ne voit que ses écoles');
select pg_temp.verifier((select count(*) from personnes where role = 'animatrice') = (select count(distinct animatrice_id) from ecoles)
                        and (select count(*) from personnes where role not in ('animatrice') and user_id <> auth.uid()) = 0,
                        'superviseur : voit les animatrices de ses écoles, et aucune autre fiche');
update seances set statut = 'renvoye', commentaire_validation = 'Préciser la durée' where id = '11111111-1111-1111-1111-111111111111';
select pg_temp.verifier((select statut = 'renvoye' and valide_par = mon_id() from seances where id = '11111111-1111-1111-1111-111111111111'),
                        'superviseur : renvoie une séance avec un commentaire');
do $$ begin
  update seances set duree = 30 where id = '11111111-1111-1111-1111-111111111111';
  raise exception 'ÉCHEC : le superviseur a modifié le contenu d''une séance';
exception when raise_exception then raise notice 'OK : superviseur : ne peut pas modifier le contenu d''une séance';
end $$;
select pg_temp.verifier((select count(*) from inscriptions where club not in (select mes_clubs())) = 0, 'superviseur : pas d''accès aux autres écoles');
commit;

-- ---------------------------------------------------------------- animatrice : correction d'une séance renvoyée, séance validée figée
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-00000000a101"}';
update seances set duree = 90, statut = 'valide' where id = '11111111-1111-1111-1111-111111111111';
select pg_temp.verifier((select statut = 'soumis' and duree = 90 from seances where id = '11111111-1111-1111-1111-111111111111'),
                        'animatrice : corrige une séance renvoyée, qui repart en validation (elle ne peut pas se valider)');
do $$ begin
  update seances set duree = 10 where club = 'E101-A' and statut = 'valide';
  raise exception 'ÉCHEC : séance validée modifiée';
exception when raise_exception then raise notice 'OK : animatrice : une séance validée ne se modifie plus';
end $$;
commit;

-- ---------------------------------------------------------------- coordination : agrégats seulement
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000c0000"}';
select pg_temp.verifier((select count(*) from inscriptions) = 0 and (select count(*) from seances) = 0 and (select count(*) from visites) = 0,
                        'coordination : aucune donnée individuelle');
select pg_temp.verifier((select count(*) from tableau_de_bord) >= 1, 'coordination : lit le tableau de bord (agrégats)');
select pg_temp.verifier((select count(*) from ecoles) = 16, 'coordination : voit la liste des 16 écoles');
commit;

-- ---------------------------------------------------------------- point focal : module protection cloisonné
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000f0101"}';
select pg_temp.verifier((select count(*) from orientations_protection) = 2 and (select bool_and(club like 'E101-%') from orientations_protection),
                        'point focal : ne voit que les orientations de son école');
select pg_temp.verifier((select count(*) from inscriptions) = 0, 'point focal : pas d''accès aux inscriptions');
commit;

-- ---------------------------------------------------------------- formateur : ses propres tests
begin;
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000fb001"}';
insert into formations (niveau, participant_code, sexe, province, type_test, score) values ('animatrice', 'ANI-TEST', 'F', 'KAS1', 'pre', 11);
select pg_temp.verifier((select count(*) from formations) = 1, 'formateur : ne voit que les tests qu''il a saisis');
select pg_temp.verifier((select count(*) from seances) = 0, 'formateur : pas d''accès aux séances des clubs');
commit;
\echo Tous les tests de droits sont passés.
