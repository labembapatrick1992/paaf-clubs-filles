/* PAAF S&E : saisie hors connexion de l'animatrice.
   Les saisies sont gardées sur le téléphone (IndexedDB) dans une file d'envoi, puis envoyées à la base (Supabase) dès qu'il y a
   du réseau. Chaque saisie porte un identifiant créé ici : un envoi répété après une coupure ne crée pas de doublon.
   La base applique les droits : une animatrice ne peut lire et écrire que ses deux clubs. */
(function () {
  "use strict";
  var CFG = window.PAAF_SE || {}, LIB = (window.PAAF && window.PAAF.LIB) || {};
  var UA = { A: { M1: 6, M2: 6, M3: 6, M4: 8, M5: 11 }, B: { M1: 6, M2: 8, M3: 6, M4: 10, M5: 8 } };
  var NOMS_TRANCHE = { A: "12-14 ans", B: "15-18 ans" };
  var app = document.getElementById("app");
  var S = { session: null, cache: null, file: [], ecran: "connexion", param: null, sync: { enCours: false, dernier: null, erreur: null } };

  // ------------------------------------------------------------------ outils
  function h(tag, attrs) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k.slice(0, 2) === "on" && typeof v === "function") e.addEventListener(k.slice(2), v);
      else if (k === "class") e.className = v;
      else if (k === "value") e.value = v;
      else if (v === true) e.setAttribute(k, "");
      else if (v !== false && v != null) e.setAttribute(k, v);
    });
    Array.prototype.slice.call(arguments, 2).forEach(function ajouter(c) {
      if (Array.isArray(c)) return c.forEach(ajouter);
      if (c == null || c === false) return;
      e.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return e;
  }
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    var b = crypto.getRandomValues(new Uint8Array(16)); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    var x = Array.prototype.map.call(b, function (v) { return (v + 256).toString(16).slice(1); }).join("");
    return x.slice(0, 8) + "-" + x.slice(8, 12) + "-" + x.slice(12, 16) + "-" + x.slice(16, 20) + "-" + x.slice(20);
  }
  function aujourdhui() { var d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); }
  function mois(d) { return String(d || "").slice(0, 7); }
  function dateCourte(d) { var p = String(d || "").split("-"); return p.length === 3 ? p[2] + "/" + p[1] + "/" + p[0] : ""; }
  function lib(dict, k) { return (LIB[dict] && LIB[dict][k]) || k; }

  // ------------------------------------------------------------------ stockage sur le téléphone
  var base = new Promise(function (ok, ko) {
    var r = indexedDB.open("paaf-saisie", 1);
    r.onupgradeneeded = function () { r.result.createObjectStore("kv"); };
    r.onsuccess = function () { ok(r.result); };
    r.onerror = function () { ko(r.error); };
  });
  function lireKV(k) {
    return base.then(function (db) { return new Promise(function (ok, ko) {
      var t = db.transaction("kv").objectStore("kv").get(k); t.onsuccess = function () { ok(t.result); }; t.onerror = function () { ko(t.error); };
    }); });
  }
  function ecrireKV(k, v) {
    return base.then(function (db) { return new Promise(function (ok, ko) {
      var t = db.transaction("kv", "readwrite"); t.objectStore("kv").put(v, k); t.oncomplete = function () { ok(); }; t.onerror = function () { ko(t.error); };
    }); });
  }
  function sauver() { return Promise.all([ecrireKV("session", S.session), ecrireKV("cache", S.cache), ecrireKV("file", S.file)]); }

  async function empreinte(code, sel) {
    var cle = await crypto.subtle.importKey("raw", new TextEncoder().encode(code), "PBKDF2", false, ["deriveBits"]);
    var bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt: new TextEncoder().encode(sel), iterations: 100000, hash: "SHA-256" }, cle, 256);
    return btoa(String.fromCharCode.apply(null, new Uint8Array(bits)));
  }

  // ------------------------------------------------------------------ échanges avec la base
  function adresse(chemin) { return String(CFG.url || "").replace(/\/$/, "") + chemin; }
  function erreurReseau() { var e = new Error("Pas de réseau"); e.reseau = true; return e; }
  async function appel(methode, chemin, corps, prefer, deja) {
    var entetes = { apikey: CFG.cleAnon || "", "Content-Type": "application/json" };
    if (S.session && S.session.access_token) entetes.Authorization = "Bearer " + S.session.access_token;
    if (prefer) entetes.Prefer = prefer;
    var r;
    try { r = await fetch(adresse(chemin), { method: methode, headers: entetes, body: corps == null ? undefined : JSON.stringify(corps) }); }
    catch (e) { throw erreurReseau(); }
    if (r.status === 401 && !deja && S.session && S.session.refresh_token) { await rafraichir(); return appel(methode, chemin, corps, prefer, true); }
    if (!r.ok) {
      var m = ""; try { var j = await r.json(); m = j.message || j.error_description || ""; } catch (e) { /* corps vide */ }
      var err = new Error(m || ("Erreur " + r.status)); err.statut = r.status; throw err;
    }
    return r.status === 200 ? r.json() : null;
  }
  async function rafraichir() {
    var r;
    try {
      r = await fetch(adresse("/auth/v1/token?grant_type=refresh_token"), { method: "POST", headers: { apikey: CFG.cleAnon || "", "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: S.session.refresh_token }) });
    } catch (e) { throw erreurReseau(); }
    if (!r.ok) { var e = new Error("Session expirée : reconnectez-vous avec du réseau."); e.statut = 401; throw e; }
    var j = await r.json();
    S.session.access_token = j.access_token; S.session.refresh_token = j.refresh_token; S.session.expire = Date.now() + j.expires_in * 1000;
  }
  async function recharger() {
    var res = await Promise.all([
      appel("GET", "/rest/v1/personnes?select=*"), appel("GET", "/rest/v1/ecoles?select=*"), appel("GET", "/rest/v1/clubs?select=*&order=code.asc"),
      appel("GET", "/rest/v1/inscriptions?select=*&order=code_fille.asc"), appel("GET", "/rest/v1/sorties?select=*"),
      appel("GET", "/rest/v1/seances?select=*&order=date_seance.desc&limit=3000"), appel("GET", "/rest/v1/visites?select=*&order=date_visite.desc&limit=600")]);
    var moi = res[0].find(function (p) { return p.user_id === S.session.user_id; }) || res[0][0] || null;
    S.cache = { moi: moi, equipe: res[0], ecoles: res[1], clubs: res[2], inscriptions: res[3], sorties: res[4], seances: res[5], visites: res[6],
      maj: new Date().toISOString() };
  }

  async function connecter(identifiant, code) {
    identifiant = identifiant.trim();
    var email = identifiant.indexOf("@") > 0 ? identifiant.toLowerCase() : identifiant.toLowerCase() + "@paaf.local";
    if (navigator.onLine) {
      var r = null;
      try {
        r = await fetch(adresse("/auth/v1/token?grant_type=password"), { method: "POST", headers: { apikey: CFG.cleAnon || "", "Content-Type": "application/json" },
          body: JSON.stringify({ email: email, password: code }) });
      } catch (e) { r = null; }
      if (r) {
        if (r.status === 400) throw new Error("Identifiant ou code incorrect.");
        if (!r.ok) throw new Error("Connexion impossible (erreur " + r.status + ").");
        var j = await r.json(), sel = uuid(), ancien = await lireKV("session");
        S.session = { email: email, identifiant: identifiant.toUpperCase(), user_id: j.user.id, access_token: j.access_token, refresh_token: j.refresh_token,
          expire: Date.now() + j.expires_in * 1000, sel: sel, empreinte: await empreinte(code, sel) };
        S.file = (ancien && ancien.email === email && (await lireKV("file"))) || [];
        await recharger(); await sauver();
        return;
      }
    }
    var s = await lireKV("session");
    if (!s) throw new Error("Pas de réseau. La première connexion se fait avec du réseau ; ensuite l'application s'ouvre sans réseau.");
    if (s.email !== email || s.empreinte !== await empreinte(code, s.sel)) throw new Error("Identifiant ou code incorrect.");
    S.session = s; S.cache = await lireKV("cache"); S.file = (await lireKV("file")) || [];
  }

  // ------------------------------------------------------------------ file d'envoi
  async function enfiler(table, donnees) {
    S.file.push({ id: uuid(), table: table, op: "ajout", donnees: donnees, cree: new Date().toISOString() });
    await sauver(); synchroniser();
  }
  async function enfilerModif(table, id, modif) {
    S.file.push({ id: uuid(), table: table, op: "modif", cible: id, donnees: modif, cree: new Date().toISOString() });
    await sauver(); synchroniser();
  }
  async function synchroniser() {
    if (S.sync.enCours || !S.session) return;
    if (!navigator.onLine) { S.sync.erreur = "Pas de réseau"; rafraichirVue(); return; }
    S.sync.enCours = true; rafraichirVue();
    try {
      for (var i = 0; i < S.file.length; i++) {
        var el = S.file[i];
        if (el.erreur) continue;
        try {
          if (el.op === "ajout") await appel("POST", "/rest/v1/" + el.table + "?on_conflict=id", el.donnees, "resolution=ignore-duplicates,return=minimal");
          else await appel("PATCH", "/rest/v1/" + el.table + "?id=eq." + el.cible, el.donnees, "return=minimal");
          S.file.splice(i, 1); i--;
        } catch (e) {
          if (e.reseau || e.statut === 401) throw e;
          el.erreur = e.message;                     // refusée par la base : reste visible dans « Mes saisies »
        }
        await sauver();
      }
      await recharger();
      S.sync.dernier = new Date(); S.sync.erreur = null;
    } catch (e) {
      S.sync.erreur = e.reseau ? "Pas de réseau" : e.message;
    }
    S.sync.enCours = false;
    await sauver();
    rafraichirVue();
  }
  window.addEventListener("online", synchroniser);
  window.addEventListener("offline", function () { S.sync.erreur = "Pas de réseau"; rafraichirVue(); });

  // ------------------------------------------------------------------ données vues par l'animatrice (base + saisies en attente)
  function enAttente(table) { return S.file.filter(function (x) { return x.table === table && x.op === "ajout"; }).map(function (x) { return x.donnees; }); }
  function mesClubs() { return (S.cache && S.cache.clubs) || []; }
  function inscriptions(club) {
    return ((S.cache && S.cache.inscriptions) || []).concat(enAttente("inscriptions"))
      .filter(function (i) { return !club || i.club === club; }).sort(function (a, b) { return a.code_fille < b.code_fille ? -1 : 1; });
  }
  function sortiesCodes() {
    var o = {}; ((S.cache && S.cache.sorties) || []).concat(enAttente("sorties")).forEach(function (s) { o[s.code_fille] = s; }); return o;
  }
  function actives(club) { var so = sortiesCodes(); return inscriptions(club).filter(function (i) { return !so[i.code_fille]; }); }
  function seances(club) {
    var modifs = {};
    S.file.forEach(function (x) { if (x.table === "seances" && x.op === "modif") modifs[x.cible] = x.donnees; });
    return ((S.cache && S.cache.seances) || []).map(function (s) { return modifs[s.id] ? Object.assign({}, s, { statut: "soumis" }, modifs[s.id], { _local: true }) : s; })
      .concat(enAttente("seances").map(function (s) { return Object.assign({ statut: "soumis", _local: true }, s); }))
      .filter(function (s) { return !club || s.club === club; });
  }
  function optionsUA(tranche) {
    var out = [{ code: "UA0", module: "M0", label: "Séance hors curriculum (accueil, bilan, activité)" }];
    Object.keys(UA[tranche] || {}).forEach(function (m) {
      for (var n = 1; n <= UA[tranche][m]; n++) out.push({ code: "UA" + m.slice(1) + "_" + n + tranche, module: m, label: lib("module", m) + " · séance " + n });
    });
    return out;
  }
  function totalUA(tranche) { var t = 0; Object.keys(UA[tranche] || {}).forEach(function (m) { t += UA[tranche][m]; }); return t; }
  function indicateurs(club) {
    var c = mesClubs().find(function (x) { return x.code === club; }) || {}, m = mois(aujourdhui());
    var ss = seances(club).filter(function (s) { return s.statut !== "renvoye"; });
    var duMois = ss.filter(function (s) { return mois(s.date_seance) === m; });
    var pres = 0, poss = 0; duMois.forEach(function (s) { pres += (s.presence || []).length; poss += s.nb_inscrites || 0; });
    var uas = {}; ss.forEach(function (s) { if (s.ua && s.ua !== "UA0") uas[s.ua] = true; });
    return { actives: actives(club).length, seancesMois: duMois.length, participation: poss ? Math.round(pres / poss * 1000) / 10 : null,
      curriculum: Object.keys(uas).length, totalUA: totalUA(c.tranche) };
  }

  // ------------------------------------------------------------------ éléments d'écran
  function entete(titre, sousTitre) {
    var moi = (S.cache && S.cache.moi) || {};
    var ec = ((S.cache && S.cache.ecoles) || [])[0];
    return h("header", { class: "barre" },
      h("div", { class: "ligne" }, h("p", null, (moi.code || S.session.identifiant) + (moi.type_animatrice ? " · " + (moi.type_animatrice === "afriyan" ? "AfriYAN" : "enseignante") : "")),
        h("button", { type: "button", onclick: deconnecter }, "Quitter")),
      h("h1", null, titre), h("p", null, sousTitre || (moi.role === "superviseur" ? mesEcoles().length + " écoles · " + mesClubs().length + " clubs" : ec ? "École " + ec.code + (ec.ville ? " · " + ec.ville : "") + (ec.cohorte ? " · cohorte " + ec.cohorte.slice(1) : "") : "")));
  }
  function barreRetour(titre, vers, param) {
    return h("div", { class: "retour" }, h("button", { type: "button", "aria-label": "Retour", onclick: function () { aller(vers || "accueil", param); } }, "‹"), h("h1", null, titre));
  }
  function bandeauSync() {
    var n = S.file.filter(function (x) { return !x.erreur; }).length, err = S.file.filter(function (x) { return x.erreur; }).length;
    if (err) return h("div", { class: "bandeau erreur" }, h("strong", null, err + " saisie(s) refusée(s) par le serveur"),
      h("button", { type: "button", class: "bouton secondaire", onclick: function () { aller("saisies"); } }, "Voir mes saisies"));
    if (S.sync.enCours) return h("div", { class: "bandeau attente" }, h("strong", null, "Envoi en cours…"));
    if (n) return h("div", { class: "bandeau attente" }, h("strong", null, navigator.onLine ? n + " saisie(s) à envoyer" : "Pas de réseau"),
      h("span", null, n + " saisie(s) gardée(s) sur le téléphone. Elles partiront au retour du réseau."),
      h("button", { type: "button", class: "bouton secondaire", onclick: synchroniser }, "Essayer d'envoyer maintenant"));
    return h("div", { class: "bandeau ok" }, h("strong", null, "Tout est envoyé" + (S.cache && S.cache.maj ? " · à jour du " + dateCourte(S.cache.maj.slice(0, 10)) + " " + S.cache.maj.slice(11, 16) : "")));
  }
  function choixUnique(options, actuel, surChoix, colonnes) {
    var boite = h("div", { class: colonnes ? "grille" + colonnes : "choix", role: "group" });
    function dessiner() {
      boite.replaceChildren.apply(boite, options.map(function (o) {
        return h("button", { type: "button", class: "puce", "aria-pressed": String(o[0] === actuel), onclick: function () { actuel = o[0]; surChoix(o[0]); dessiner(); } }, o[1]);
      }));
    }
    dessiner(); return boite;
  }
  function choixMultiple(options, ensemble) {
    var boite = h("div", { class: "choix", role: "group" });
    function dessiner() {
      boite.replaceChildren.apply(boite, options.map(function (o) {
        return h("button", { type: "button", class: "puce", "aria-pressed": String(!!ensemble[o[0]]),
          onclick: function () { if (ensemble[o[0]]) delete ensemble[o[0]]; else ensemble[o[0]] = true; dessiner(); } }, o[1]);
      }));
    }
    dessiner(); return boite;
  }
  function ouiNon(question, valeur, surChoix) {
    return h("div", { class: "ouinon" }, h("span", null, question), choixUnique([[true, "Oui"], [false, "Non"]], valeur, surChoix));
  }
  function options(dict, sauf) { return Object.keys(LIB[dict] || {}).filter(function (k) { return !sauf || sauf.indexOf(k) < 0; }).map(function (k) { return [k, LIB[dict][k]]; }); }

  // ------------------------------------------------------------------ écrans
  function ecranConnexion() {
    var msg = h("p", { class: "message", role: "alert" });
    var ident = h("input", { id: "ident", type: "text", autocomplete: "username", autocapitalize: "characters", value: (S.session && S.session.identifiant) || "" });
    var code = h("input", { id: "code", type: "password", autocomplete: "current-password", inputmode: "numeric" });
    var bouton = h("button", { type: "submit", class: "bouton" }, "Se connecter");
    var form = h("form", { class: "carte", onsubmit: async function (ev) {
      ev.preventDefault(); msg.textContent = ""; bouton.disabled = true; bouton.textContent = "Connexion…";
      try { await connecter(ident.value, code.value); aller("accueil"); synchroniser(); }
      catch (e) { msg.textContent = e.message; bouton.disabled = false; bouton.textContent = "Se connecter"; }
    } },
      h("label", { for: "ident" }, "Identifiant", ident), h("label", { for: "code" }, "Code d'accès", code), msg, bouton,
      h("p", { class: "discret" }, "Première connexion avec du réseau. Ensuite, l'application s'ouvre sans réseau avec le même code."));
    return [h("header", { class: "barre" }, h("h1", null, "PAAF S&E · Saisie"), h("p", null, "Clubs des filles du Kasaï")),
      h("div", { class: "zone" }, CFG.url ? form : h("div", { class: "bandeau erreur" }, "Application non configurée : adresse du serveur absente."),
        h("a", { href: "../index.html", class: "discret" }, "Ouvrir le tableau de bord"))];
  }

  function ecranAccueil() {
    var moi = (S.cache && S.cache.moi) || {};
    if (moi.role === "superviseur") return ecranAccueilSup();
    if (moi.role && moi.role !== "animatrice") {
      return [entete("Bonjour"), h("div", { class: "zone" }, h("div", { class: "carte" },
        h("p", null, "Votre profil (" + moi.role + ") n'a pas d'écrans de saisie : consultez le tableau de bord."),
        h("a", { href: "../index.html" }, "Ouvrir le tableau de bord")))];
    }
    var renvoyees = seances().filter(function (s) { return s.statut === "renvoye"; });
    var visite = ((S.cache && S.cache.visites) || [])[0];
    return [entete("Mes clubs"), h("div", { class: "zone" },
      bandeauSync(),
      renvoyees.map(function (s) {
        return h("div", { class: "bandeau erreur" }, h("strong", null, "Séance du " + dateCourte(s.date_seance) + " renvoyée par votre superviseur"),
          s.commentaire_validation ? h("span", null, "« " + s.commentaire_validation + " »") : null,
          h("button", { type: "button", class: "bouton secondaire", onclick: function () { aller("seance", { corriger: s.id }); } }, "Corriger la séance"));
      }),
      visite ? h("div", { class: "carte" }, h("p", { class: "discret" }, "Dernière visite de votre superviseur"),
        h("p", null, dateCourte(visite.date_visite) + " · club " + NOMS_TRANCHE[(visite.club || "").slice(-1)] + (visite.type_visite === "telephone" ? " · par téléphone" : ""))) : null,
      h("div", { class: "grille2" },
        h("button", { type: "button", class: "action principale", onclick: function () { aller("seance"); } }, "Nouvelle séance"),
        h("button", { type: "button", class: "action", onclick: function () { aller("inscription"); } }, "Inscrire une fille"),
        h("button", { type: "button", class: "action", onclick: function () { aller("sortie"); } }, "Sortie du club"),
        h("button", { type: "button", class: "action", onclick: function () { aller("saisies"); } }, "Mes saisies")),
      h("h2", null, "Mes deux clubs · ce mois-ci"),
      mesClubs().length ? mesClubs().map(function (c) {
        var k = indicateurs(c.code);
        return h("div", { class: "carte" }, h("strong", null, "Club " + NOMS_TRANCHE[c.tranche] + " · " + c.code),
          h("div", { class: "grille3" },
            h("div", { class: "chiffre" }, h("b", null, k.actives), h("span", null, "filles actives")),
            h("div", { class: "chiffre" }, h("b", null, k.participation == null ? "—" : String(k.participation).replace(".", ",") + " %"), h("span", null, "participation")),
            h("div", { class: "chiffre" }, h("b", null, k.curriculum + "/" + k.totalUA), h("span", null, "séances du curriculum"))),
          h("p", { class: "discret" }, k.seancesMois + " séance(s) saisie(s) ce mois"));
      }) : h("div", { class: "carte" }, "Aucun club n'est encore affecté à votre compte. Prévenez l'équipe S&E."))];
  }

  function ecranInscription() {
    var clubs = mesClubs(), F = { club: (clubs[0] || {}).code, date: aujourdhui(), handicap: false, vuln: {}, consent: null, accord: null };
    var msg = h("p", { class: "message", role: "alert" }), codeAff = h("strong");
    function prochainCode() {
      var max = 0; inscriptions(F.club).forEach(function (i) { var n = parseInt(i.code_fille.split("-").pop(), 10); if (n > max) max = n; });
      return F.club + "-" + String(max + 1).padStart(2, "0");
    }
    function majCode() { codeAff.textContent = F.club ? prochainCode() : "—"; }
    majCode();
    var age = h("input", { id: "age", type: "number", inputmode: "numeric", min: "10", max: "20" });
    var classe = h("select", { id: "classe" }, h("option", { value: "" }, "Choisir"), options("classe").map(function (o) { return h("option", { value: o[0] }, o[1]); }));
    var date = h("input", { id: "date", type: "date", value: F.date });
    return [barreRetour("Inscrire une fille"), h("form", { class: "zone", onsubmit: async function (ev) {
      ev.preventDefault();
      var a = parseInt(age.value, 10);
      if (!F.club) return (msg.textContent = "Choisissez le club.");
      if (!(a >= 10 && a <= 20)) return (msg.textContent = "Indiquez l'âge (10 à 20 ans).");
      if (F.consent !== true || F.accord !== true) return (msg.textContent = "Inscription impossible sans le consentement écrit du parent et l'accord de la fille.");
      var v = Object.keys(F.vuln);
      await enfiler("inscriptions", { id: uuid(), code_fille: prochainCode(), club: F.club, date_inscription: date.value || aujourdhui(), consent_parent: true,
        assent_fille: true, age: a, classe: classe.value || null, handicap: F.handicap, vulnerabilite: v.length ? v : [] });
      aller("accueil", null, "Fille inscrite : " + codeAff.textContent + ". Notez ce code sur le registre papier, à côté de son nom.");
    } },
      h("div", { class: "carte" }, h("label", null, "Club", choixUnique(clubs.map(function (c) { return [c.code, NOMS_TRANCHE[c.tranche]]; }), F.club,
        function (v) { F.club = v; majCode(); }, 2)),
        h("p", null, "Code attribué : ", codeAff), h("p", { class: "discret" }, "Le nom de la fille ne va pas dans le téléphone : il reste sur le registre papier, à côté de ce code.")),
      h("div", { class: "carte" }, h("div", { class: "grille2" }, h("label", { for: "age" }, "Âge", age), h("label", { for: "classe" }, "Classe", classe)),
        h("label", { for: "date" }, "Date d'inscription", date),
        ouiNon("Situation de handicap", F.handicap, function (v) { F.handicap = v; }),
        h("label", null, "Situations de vulnérabilité (facultatif)", choixMultiple(options("vulnerabilite", ["aucune"]), F.vuln))),
      h("div", { class: "carte" }, ouiNon("Consentement écrit du parent ou tuteur reçu", F.consent, function (v) { F.consent = v; }),
        ouiNon("La fille est d'accord pour participer", F.accord, function (v) { F.accord = v; })),
      msg, h("button", { type: "submit", class: "bouton" }, "Enregistrer l'inscription"))];
  }

  function ecranSeance(param) {
    var clubs = mesClubs(), orig = param && param.corriger ? seances().find(function (s) { return s.id === param.corriger; }) : null;
    var F = orig ? { club: orig.club, date: orig.date_seance, ua: orig.ua, duree: orig.duree, meth: {}, diff: {}, pres: {}, collation: orig.collation_servie,
      gratuite: orig.contribution_demandee === false, revelation: orig.protocole_applique ? orig.protocole_applique !== "na" : false,
      protocole: orig.protocole_applique === "1" } : { club: (clubs[0] || {}).code, date: aujourdhui(), duree: 90, meth: {}, diff: {}, pres: {}, collation: true,
      gratuite: true, revelation: false, protocole: null };
    if (orig) { (orig.methodes || []).forEach(function (m) { F.meth[m] = true; }); (orig.difficultes || []).forEach(function (d) { F.diff[d] = true; }); (orig.presence || []).forEach(function (c) { F.pres[c] = true; }); }
    var msg = h("p", { class: "message", role: "alert" }), zoneClub = h("div"), compteur = h("span", { class: "discret" });
    function tranche() { var c = clubs.find(function (x) { return x.code === F.club; }); return c ? c.tranche : "A"; }
    function proposee() {
      var vues = {}; seances(F.club).forEach(function (s) { if (s.ua) vues[s.ua] = true; });
      var o = optionsUA(tranche()).find(function (x) { return x.code !== "UA0" && !vues[x.code]; }); return o ? o.code : "UA0";
    }
    function dessinerClub() {
      if (!orig) F.ua = proposee();
      var sel = h("select", { id: "ua", onchange: function () { F.ua = sel.value; } }, optionsUA(tranche()).map(function (o) { return h("option", { value: o.code }, o.label); }));
      sel.value = F.ua;
      var liste = actives(F.club);
      if (orig) (orig.presence || []).forEach(function (c) { if (!liste.some(function (i) { return i.code_fille === c; })) liste.push({ code_fille: c }); });
      Object.keys(F.pres).forEach(function (c) { if (!liste.some(function (i) { return i.code_fille === c; })) delete F.pres[c]; });
      var grille = h("div", { class: "grille4", role: "group", "aria-label": "Présence" });
      function dessinerPresence() {
        grille.replaceChildren.apply(grille, liste.map(function (i) {
          var code = i.code_fille, court = code.split("-").pop();
          return h("button", { type: "button", class: "puce", "aria-pressed": String(!!F.pres[code]), "aria-label": code,
            onclick: function () { if (F.pres[code]) delete F.pres[code]; else F.pres[code] = true; dessinerPresence(); } }, court);
        }));
        compteur.textContent = Object.keys(F.pres).length + " présente(s) sur " + liste.length;
      }
      dessinerPresence();
      zoneClub.replaceChildren(h("div", { class: "carte" }, h("label", { for: "ua" }, "Séance du curriculum", sel),
        h("p", { class: "discret" }, "Proposée : la première séance pas encore faite.")),
        h("div", { class: "carte" }, h("div", { class: "ouinon" }, h("strong", null, "Présence"), compteur),
          h("p", { class: "discret" }, "Touchez le numéro de chaque fille présente. Le nom est sur le registre papier du club."),
          liste.length ? grille : h("p", null, "Aucune fille inscrite dans ce club pour l'instant.")));
    }
    dessinerClub();
    var date = h("input", { id: "date", type: "date", value: F.date }), duree = h("input", { id: "duree", type: "number", inputmode: "numeric", value: F.duree });
    var zoneProto = h("div");
    function dessinerProto() {
      zoneProto.replaceChildren(F.revelation ? ouiNon("Le protocole d'orientation a été appliqué", F.protocole, function (v) { F.protocole = v; dessinerAlerte(); }) : h("span"));
    }
    var alerte = h("p", { class: "message" });
    function dessinerAlerte() {
      alerte.textContent = !F.gratuite ? "Une contribution demandée aux filles crée une alerte chez votre superviseur." :
        (F.revelation && F.protocole === false ? "Prévenez le point focal EAS/HS de l'école dès aujourd'hui." : "");
    }
    dessinerProto(); dessinerAlerte();
    return [barreRetour(orig ? "Corriger la séance" : "Nouvelle séance"), h("form", { class: "zone", onsubmit: async function (ev) {
      ev.preventDefault();
      if (!F.club || !date.value) return (msg.textContent = "Choisissez le club et la date.");
      var d = parseInt(duree.value, 10);
      if (!(d > 0 && d <= 240)) return (msg.textContent = "Indiquez la durée en minutes.");
      if (F.revelation && F.protocole == null) return (msg.textContent = "Indiquez si le protocole d'orientation a été appliqué.");
      var liste = actives(F.club), pres = Object.keys(F.pres).sort();
      var handi = {}; inscriptions(F.club).forEach(function (i) { if (i.handicap) handi[i.code_fille] = true; });
      var mod = (optionsUA(tranche()).find(function (o) { return o.code === F.ua; }) || {}).module || null;
      var donnees = { date_seance: date.value, module: mod, ua: F.ua, duree: d, methodes: Object.keys(F.meth), difficultes: Object.keys(F.diff), presence: pres,
        nb_inscrites: orig ? orig.nb_inscrites : liste.length, nb_handicap_presentes: pres.filter(function (c) { return handi[c]; }).length,
        nb_handicap_inscrites: orig ? orig.nb_handicap_inscrites : liste.filter(function (i) { return i.handicap; }).length,
        collation_servie: F.collation, contribution_demandee: !F.gratuite,
        protocole_applique: F.revelation ? (F.protocole ? "1" : "0") : "na" };
      if (orig) await enfilerModif("seances", orig.id, donnees);
      else await enfiler("seances", Object.assign({ id: uuid(), club: F.club, num_seance: seances(F.club).length + 1 }, donnees));
      aller("accueil", null, "Séance enregistrée sur le téléphone. Elle partira au retour du réseau, puis votre superviseur la validera.");
    } },
      orig && orig.commentaire_validation ? h("div", { class: "bandeau erreur" }, "Commentaire du superviseur : « " + orig.commentaire_validation + " »") : null,
      h("div", { class: "carte" }, orig ? h("p", null, "Club " + NOMS_TRANCHE[tranche()]) : h("label", null, "Club",
        choixUnique(clubs.map(function (c) { return [c.code, NOMS_TRANCHE[c.tranche]]; }), F.club, function (v) { F.club = v; F.pres = {}; dessinerClub(); }, 2)),
        h("div", { class: "grille2" }, h("label", { for: "date" }, "Date", date), h("label", { for: "duree" }, "Durée (minutes)", duree))),
      zoneClub,
      h("div", { class: "carte" }, h("label", null, "Méthodes utilisées", choixMultiple(options("methode"), F.meth)),
        h("label", null, "Difficultés rencontrées", choixMultiple(options("difficulte", ["aucune"]), F.diff))),
      h("div", { class: "carte" },
        ouiNon("La séance était gratuite pour les filles", F.gratuite, function (v) { F.gratuite = v; dessinerAlerte(); }),
        ouiNon("Une collation a été servie", F.collation, function (v) { F.collation = v; }),
        ouiNon("Une fille a confié une situation qui demande une orientation", F.revelation, function (v) { F.revelation = v; if (!v) F.protocole = null; dessinerProto(); dessinerAlerte(); }),
        zoneProto, alerte),
      msg, h("button", { type: "submit", class: "bouton" }, orig ? "Renvoyer la séance corrigée" : "Enregistrer la séance"))];
  }

  function ecranSortie() {
    var clubs = mesClubs(), F = { club: (clubs[0] || {}).code, motif: null, scol: null, pf: null };
    var msg = h("p", { class: "message", role: "alert" }), zoneFille = h("div"), zonePf = h("div");
    var date = h("input", { id: "date", type: "date", value: aujourdhui() });
    var fille;
    function dessinerFilles() {
      fille = h("select", { id: "fille" }, h("option", { value: "" }, "Choisir le code"), actives(F.club).map(function (i) { return h("option", { value: i.code_fille }, i.code_fille); }));
      zoneFille.replaceChildren(h("label", { for: "fille" }, "Fille (code du registre)", fille));
    }
    function dessinerPf() {
      zonePf.replaceChildren(F.motif === "mariage" || F.motif === "grossesse" ?
        ouiNon("Le point focal EAS/HS a été informé", F.pf, function (v) { F.pf = v; }) : h("span"));
    }
    dessinerFilles(); dessinerPf();
    var motif = h("select", { id: "motif", onchange: function () { F.motif = motif.value || null; dessinerPf(); } },
      h("option", { value: "" }, "Choisir"), options("motif_sortie").map(function (o) { return h("option", { value: o[0] }, o[1]); }));
    return [barreRetour("Sortie du club"), h("form", { class: "zone", onsubmit: async function (ev) {
      ev.preventDefault();
      if (!fille.value) return (msg.textContent = "Choisissez la fille.");
      if (!F.motif) return (msg.textContent = "Choisissez le motif.");
      if (F.scol == null) return (msg.textContent = "Indiquez si la fille va toujours à l'école.");
      if ((F.motif === "mariage" || F.motif === "grossesse") && F.pf == null) return (msg.textContent = "Indiquez si le point focal a été informé.");
      await enfiler("sorties", { id: uuid(), code_fille: fille.value, club: F.club, date_sortie: date.value || aujourdhui(), motif: F.motif,
        toujours_scolarisee: F.scol, pf_informe: (F.motif === "mariage" || F.motif === "grossesse") ? F.pf : null });
      aller("accueil", null, "Sortie enregistrée. La fille n'apparaîtra plus dans les listes de présence.");
    } },
      h("div", { class: "carte" }, h("label", null, "Club", choixUnique(clubs.map(function (c) { return [c.code, NOMS_TRANCHE[c.tranche]]; }), F.club,
        function (v) { F.club = v; dessinerFilles(); }, 2)), zoneFille, h("label", { for: "date" }, "Date de sortie", date)),
      h("div", { class: "carte" }, h("label", { for: "motif" }, "Motif", motif), zonePf,
        ouiNon("Elle va toujours à l'école", F.scol, function (v) { F.scol = v; })),
      msg, h("button", { type: "submit", class: "bouton" }, "Enregistrer la sortie"))];
  }

  function ecranSaisies() {
    var NOMS = { seances: "Séance", inscriptions: "Inscription", sorties: "Sortie du club", visites: "Visite" };
    function detail(x) {
      var d = x.donnees;
      if (x.table === "seances" && d.statut) return d.statut === "valide" ? "Validation" : "Renvoi à l'animatrice";
      if (x.table === "seances") return (d.date_seance ? dateCourte(d.date_seance) + " · " : "") + (d.presence || []).length + " présente(s)" + (x.op === "modif" ? " · correction" : "");
      if (x.table === "visites") return d.club + " · " + dateCourte(d.date_visite) + (d.type_visite === "telephone" ? " · appel" : "");
      if (x.table === "inscriptions") return d.code_fille;
      return d.code_fille + " · " + lib("motif_sortie", d.motif);
    }
    var recentes = seances().filter(function (s) { return !s._local; }).slice(0, 12);
    var ETATS = { soumis: ["attente", "À valider"], valide: ["ok", "Validée"], renvoye: ["erreur", "Renvoyée"] };
    return [barreRetour("Mes saisies"), h("div", { class: "zone" }, bandeauSync(),
      h("div", { class: "carte" }, h("h2", null, "Sur le téléphone"),
        S.file.length ? S.file.map(function (x) {
          return h("div", { class: "ligne-liste" }, h("div", null, h("strong", null, NOMS[x.table] || x.table), h("p", { class: "discret" }, detail(x)),
              x.erreur ? h("p", { class: "message" }, "Refusée : " + x.erreur) : null),
            x.erreur ? h("button", { type: "button", class: "puce", onclick: async function () {
              if (!window.confirm("Supprimer cette saisie refusée du téléphone ?")) return;
              S.file = S.file.filter(function (y) { return y.id !== x.id; }); await sauver(); aller("saisies");
            } }, "Supprimer") : h("span", { class: "etat attente" }, "À envoyer"));
        }) : h("p", { class: "discret" }, "Aucune saisie en attente.")),
      h("div", { class: "carte" }, h("h2", null, "Dernières séances envoyées"),
        recentes.length ? recentes.map(function (s) {
          var e = ETATS[s.statut] || ETATS.soumis;
          return h("div", { class: "ligne-liste" }, h("div", null, h("strong", null, dateCourte(s.date_seance) + " · club " + NOMS_TRANCHE[(s.club || "").slice(-1)]),
            h("p", { class: "discret" }, (s.presence || []).length + " présente(s) sur " + (s.nb_inscrites || "—"))), h("span", { class: "etat " + e[0] }, e[1]));
        }) : h("p", { class: "discret" }, "Aucune séance envoyée pour l'instant.")))];
  }


  // ------------------------------------------------------------------ superviseur
  var CRITERES = [["c_prep", "Préparation avec la fiche"], ["c_obj", "Objectifs annoncés"], ["c_methode", "Méthodes participatives"],
    ["c_particip", "Toutes les filles participent"], ["c_inclusion", "Inclusion du handicap"], ["c_langue", "Langage adapté"], ["c_temps", "Gestion du temps"],
    ["c_climat", "Climat sûr et confidentiel"], ["c_messages", "Messages d'orientation"], ["c_eval", "Vérification des acquis"]];
  function mesEcoles() { return ((S.cache && S.cache.ecoles) || []).slice().sort(function (a, b) { return a.code < b.code ? -1 : 1; }); }
  function clubsEcole(e) { return mesClubs().filter(function (c) { return c.ecole === e; }); }
  function visites(club) {
    return ((S.cache && S.cache.visites) || []).concat(enAttente("visites")).filter(function (v) { return !club || v.club === club; })
      .sort(function (a, b) { return a.date_visite < b.date_visite ? 1 : -1; });
  }
  function moisPrecedent(m) { var a = +m.slice(0, 4), n = +m.slice(5, 7) - 1; if (n === 0) { a--; n = 12; } return a + "-" + String(n).padStart(2, "0"); }
  function observee(v) { return v.type_visite === "presentiel" && CRITERES.every(function (c) { return v[c[0]] != null; }); }
  function score(v) { var t = 0; CRITERES.forEach(function (c) { t += v[c[0]] || 0; }); return Math.round(t / 20 * 100); }
  function suiviEcole(e, m) {
    var vs = []; clubsEcole(e).forEach(function (c) { vs = vs.concat(visites(c.code).filter(function (v) { return mois(v.date_visite) === m; })); });
    return vs.some(function (v) { return v.type_visite === "presentiel"; }) ? "visitee" : vs.length ? "appelee" : "aucun";
  }
  function clubObserve(club, m) {
    var mp = moisPrecedent(m);
    return visites(club).some(function (v) { return observee(v) && (mois(v.date_visite) === m || mois(v.date_visite) === mp); });
  }
  function aValider() { return seances().filter(function (s) { return s.statut === "soumis" && !s._local; }); }
  function alertesSup() {
    var m = mois(aujourdhui()), out = [];
    mesEcoles().forEach(function (e) {
      clubsEcole(e.code).forEach(function (c) {
        var ss = seances(c.code).filter(function (s) { return mois(s.date_seance) === m && s.statut !== "renvoye"; });
        var nom = e.code + " · club " + NOMS_TRANCHE[c.tranche];
        if (!ss.length) out.push([1, "Aucune séance ce mois", nom, e.code]);
        if (ss.some(function (s) { return s.contribution_demandee; })) out.push([1, "Contribution demandée aux filles", nom, e.code]);
        var k = indicateurs(c.code);
        if (k.participation != null && k.participation < 60) out.push([2, "Participation faible (" + String(k.participation).replace(".", ",") + " %)", nom, e.code]);
        var v = visites(c.code)[0];
        if (v && mois(v.date_visite) === m && v.consent_complets === false) out.push([2, "Consentements incomplets", nom, e.code]);
      });
      if (suiviEcole(e.code, m) !== "visitee") out.push([3, "École pas encore visitée ce mois", e.code, e.code]);
    });
    return out.sort(function (a, b) { return a[0] - b[0]; });
  }
  var GRAVITE = { 1: ["erreur", "Rouge"], 2: ["attente", "Orange"], 3: ["", "À faire"] };

  function ecranAccueilSup() {
    var m = mois(aujourdhui()), ecoles = mesEcoles(), clubs = mesClubs();
    var visitees = ecoles.filter(function (e) { return suiviEcole(e.code, m) === "visitee"; }).length;
    var observes = clubs.filter(function (c) { return clubObserve(c.code, m); }).length;
    var av = aValider(), al = alertesSup();
    return [entete("Mes écoles"), h("div", { class: "zone" }, bandeauSync(),
      h("div", { class: "grille2" },
        h("div", { class: "carte chiffre" }, h("span", null, "Écoles visitées ce mois"), h("b", null, visitees + " / " + ecoles.length)),
        h("div", { class: "carte chiffre" }, h("span", null, "Clubs observés (2 mois)"), h("b", null, observes + " / " + clubs.length))),
      h("button", { type: "button", class: "action principale", onclick: function () { aller("validation"); } },
        "Séances à valider : " + av.length),
      h("h2", null, "Alertes de mes clubs"),
      h("div", { class: "carte" }, al.length ? al.slice(0, 25).map(function (a) {
        return h("button", { type: "button", class: "ligne-liste", style: "width:100%;background:none;border-left:0;border-right:0;border-bottom:0;font:inherit;color:inherit;text-align:left;cursor:pointer",
          onclick: function () { aller("ecole", { ecole: a[3] }); } },
          h("span", null, h("strong", null, a[1]), h("br"), h("span", { class: "discret" }, a[2])),
          h("span", { class: "etat " + GRAVITE[a[0]][0] }, GRAVITE[a[0]][1]));
      }) : h("p", { class: "discret" }, "Aucune alerte ce mois.")),
      h("h2", null, "Mes écoles"),
      h("div", { class: "carte" }, ecoles.map(function (e) {
        var sv = suiviEcole(e.code, m);
        return h("button", { type: "button", class: "ligne-liste", style: "width:100%;background:none;border-left:0;border-right:0;border-bottom:0;font:inherit;color:inherit;text-align:left;cursor:pointer",
          onclick: function () { aller("ecole", { ecole: e.code }); } },
          h("span", null, h("strong", null, "École " + e.code), h("br"), h("span", { class: "discret" }, [e.ville, e.milieu].filter(Boolean).join(" · "))),
          h("span", { class: "etat " + (sv === "visitee" ? "ok" : sv === "appelee" ? "attente" : "erreur") },
            sv === "visitee" ? "Visitée" : sv === "appelee" ? "Appel seulement" : "À visiter"));
      })))];
  }

  function ecranEcole(param) {
    var e = mesEcoles().find(function (x) { return x.code === param.ecole; }) || {}, m = mois(aujourdhui());
    var anim = ((S.cache && S.cache.equipe) || []).find(function (p) { return p.id === e.animatrice_id; });
    return [barreRetour("École " + e.code), h("div", { class: "zone" }, bandeauSync(),
      h("div", { class: "carte" }, h("p", { class: "discret" }, [e.ville, e.milieu, e.cohorte ? "cohorte " + e.cohorte.slice(1) : null].filter(Boolean).join(" · ")),
        h("p", null, "Animatrice : ", h("strong", null, anim ? anim.code : "non affectée"),
          anim && anim.type_animatrice ? " · " + (anim.type_animatrice === "afriyan" ? "recrutée par AfriYAN" : "enseignante de l'école") : "")),
      clubsEcole(e.code).map(function (c) {
        var k = indicateurs(c.code), vs = visites(c.code), obs = vs.filter(observee)[0], derniere = vs[0];
        var ouvertes = derniere ? (derniere.actions || []) : [];
        return h("div", { class: "carte" }, h("strong", null, "Club " + NOMS_TRANCHE[c.tranche] + " · " + c.code),
          h("div", { class: "grille3" },
            h("div", { class: "chiffre" }, h("b", null, k.participation == null ? "—" : String(k.participation).replace(".", ",") + " %"), h("span", null, "participation du mois")),
            h("div", { class: "chiffre" }, h("b", null, k.seancesMois), h("span", null, "séances ce mois")),
            h("div", { class: "chiffre" }, h("b", null, k.curriculum + "/" + k.totalUA), h("span", null, "curriculum"))),
          h("p", { class: "discret" }, obs ? "Dernière observation : " + dateCourte(obs.date_visite) + " · qualité " + score(obs) + " %" : "Jamais observé avec la grille",
            clubObserve(c.code, m) ? "" : " · à observer"),
          ouvertes.length ? h("div", null, h("p", { class: "discret" }, "Actions décidées à la dernière visite :"),
            ouvertes.map(function (a) { return h("p", { style: "margin:4px 0" }, "• " + (a.action || a.probleme || "")); })) : null);
      }),
      h("button", { type: "button", class: "bouton", onclick: function () { aller("visite", { ecole: e.code }); } }, "Commencer la visite"))];
  }

  function ecranVisite(param) {
    var moi = (S.cache && S.cache.moi) || {}, clubs = clubsEcole(param.ecole);
    var F = { club: (clubs[0] || {}).code, type: "presentiel", notes: {}, consent: null, registre: null, actions: [] };
    var msg = h("p", { class: "message", role: "alert" }), zoneType = h("div"), zoneClotures = h("div"), zoneActions = h("div");
    var date = h("input", { id: "date", type: "date", value: aujourdhui() });
    var compte = h("input", { id: "compte", type: "number", inputmode: "numeric", min: "0" }), registre = h("input", { id: "registre", type: "number", inputmode: "numeric", min: "0" });
    var prevues = h("input", { id: "prevues", type: "number", inputmode: "numeric", value: 4 }), auRegistre = h("input", { id: "auregistre", type: "number", inputmode: "numeric" });
    var closes = h("input", { id: "closes", type: "number", inputmode: "numeric", min: "0", value: 0 });
    var scoreAff = h("strong");
    function precedentes() { var v = visites(F.club)[0]; return v ? (v.actions || []).length : 0; }
    function majScore() {
      var n = Object.keys(F.notes).length;
      if (n < CRITERES.length) { scoreAff.textContent = n + " critère(s) noté(s) sur 10"; return; }
      var sc = score(F.notes); scoreAff.textContent = "Score de qualité : " + sc + " % · " + (sc >= 75 ? "atteint" : sc >= 60 ? "à surveiller" : "alerte");
    }
    function dessinerType() {
      if (F.type !== "presentiel") { zoneType.replaceChildren(h("p", { class: "discret" }, "Appel téléphonique : pas de grille ni de comptage.")); return; }
      zoneType.replaceChildren(
        h("div", { class: "carte" }, h("div", { class: "grille2" }, h("label", { for: "compte" }, "Présentes comptées", compte), h("label", { for: "registre" }, "Selon le registre", registre)),
          h("div", { class: "grille2" }, h("label", { for: "prevues" }, "Séances prévues ce mois", prevues), h("label", { for: "auregistre" }, "Séances au registre ce mois", auRegistre))),
        h("div", { class: "carte" }, h("h2", null, "Grille d'observation"), h("p", { class: "discret" }, "0 : non observé · 1 : en partie · 2 : bien fait"),
          CRITERES.map(function (c) {
            return h("div", { class: "ouinon" }, h("span", null, c[1]),
              choixUnique([[0, "0"], [1, "1"], [2, "2"]], F.notes[c[0]], function (v) { F.notes[c[0]] = v; majScore(); }));
          }), scoreAff),
        h("div", { class: "carte" }, ouiNon("Consentements complets et rangés", F.consent, function (v) { F.consent = v; }),
          ouiNon("Registre de protection sécurisé", F.registre, function (v) { F.registre = v; })));
      majScore();
    }
    function dessinerClotures() {
      var n = precedentes();
      zoneClotures.replaceChildren(n ? h("label", { for: "closes" }, "Actions de la dernière visite réglées (sur " + n + ")", closes) :
        h("p", { class: "discret" }, "Aucune action ouverte à la dernière visite de ce club."));
    }
    function dessinerActions() {
      zoneActions.replaceChildren.apply(zoneActions, F.actions.map(function (a, i) {
        var pb = h("input", { type: "text", value: a.probleme || "", "aria-label": "Problème constaté", oninput: function () { a.probleme = pb.value; } });
        var ac = h("input", { type: "text", value: a.action || "", "aria-label": "Action décidée", oninput: function () { a.action = ac.value; } });
        var cat = h("select", { "aria-label": "Catégorie", onchange: function () { a.categorie = cat.value; } }, h("option", { value: "" }, "Catégorie"),
          options("action").map(function (o) { return h("option", { value: o[0] }, o[1]); }));
        cat.value = a.categorie || "";
        return h("div", { class: "carte" }, h("strong", null, "Action " + (i + 1)), h("label", null, "Problème constaté", pb), h("label", null, "Catégorie", cat),
          h("label", null, "Action décidée avec l'animatrice", ac));
      }).concat(F.actions.length < 3 ? [h("button", { type: "button", class: "bouton secondaire", onclick: function () { F.actions.push({}); dessinerActions(); } }, "Ajouter une action corrective")] : []));
    }
    dessinerType(); dessinerClotures(); dessinerActions();
    return [barreRetour("Visite · école " + param.ecole, "ecole", { ecole: param.ecole }), h("form", { class: "zone", onsubmit: async function (ev) {
      ev.preventDefault();
      var pres = F.type === "presentiel";
      if (!F.club || !date.value) return (msg.textContent = "Choisissez le club et la date.");
      if (pres && Object.keys(F.notes).length < CRITERES.length) return (msg.textContent = "Notez les 10 critères de la grille.");
      if (pres && (F.consent == null || F.registre == null)) return (msg.textContent = "Répondez aux questions sur les consentements et le registre.");
      var n = precedentes(), c = parseInt(closes.value, 10) || 0;
      if (c > n) return (msg.textContent = "Le nombre d'actions réglées dépasse le nombre d'actions ouvertes (" + n + ").");
      var actions = F.actions.filter(function (a) { return (a.probleme || a.action || "").trim(); })
        .map(function (a) { return { probleme: (a.probleme || "").trim() || null, categorie: a.categorie || null, action: (a.action || "").trim() || null }; });
      var v = { id: uuid(), club: F.club, superviseur_code: moi.code, date_visite: date.value, type_visite: F.type,
        nb_actions_closes: n ? c : 0, nb_actions_precedentes: n, actions: actions };
      if (pres) {
        var num = function (x) { var y = parseInt(x.value, 10); return isNaN(y) ? null : y; };
        Object.assign(v, { nb_presentes_compte: num(compte), nb_presentes_registre: num(registre), seances_prevues_mois: num(prevues),
          seances_registre_mois: num(auRegistre), consent_complets: F.consent, registre_secu: F.registre });
        CRITERES.forEach(function (k) { v[k[0]] = F.notes[k[0]]; });
      }
      await enfiler("visites", v);
      aller("ecole", { ecole: param.ecole }, "Visite enregistrée" + (pres ? " · qualité " + score(F.notes) + " %" : "") + ". Elle partira au retour du réseau.");
    } },
      h("div", { class: "carte" }, h("label", null, "Club observé", choixUnique(clubs.map(function (c) { return [c.code, NOMS_TRANCHE[c.tranche]]; }), F.club,
        function (v) { F.club = v; dessinerClotures(); }, 2)),
        h("label", null, "Type de visite", choixUnique([["presentiel", "Sur place"], ["telephone", "Par téléphone"]], F.type, function (v) { F.type = v; dessinerType(); }, 2)),
        h("label", { for: "date" }, "Date", date)),
      zoneType,
      h("div", { class: "carte" }, h("h2", null, "Actions correctives"), zoneClotures), zoneActions,
      msg, h("button", { type: "submit", class: "bouton" }, "Enregistrer la visite"))];
  }

  function ecranValidation() {
    var liste = aValider().sort(function (a, b) { return a.date_seance < b.date_seance ? -1 : 1; }), deja = {};
    S.file.forEach(function (x) { if (x.table === "seances" && x.op === "modif" && x.donnees.statut) deja[x.cible] = x.donnees.statut; });
    var traitees = seances().filter(function (s) { return deja[s.id]; });
    function carte(s) {
      var tr = (s.club || "").slice(-1), ua = (optionsUA(tr).find(function (o) { return o.code === s.ua; }) || {}).label || s.ua || "";
      var part = s.nb_inscrites ? Math.round((s.presence || []).length / s.nb_inscrites * 100) : null;
      var signaux = [];
      if (part != null && part < 60) signaux.push("participation " + part + " %");
      if (s.duree != null && s.duree < 60) signaux.push("séance courte (" + s.duree + " min)");
      if (s.contribution_demandee) signaux.push("contribution demandée aux filles");
      if (s.protocole_applique === "0") signaux.push("protocole d'orientation non appliqué");
      var zone = h("div");
      function boutons() {
        zone.replaceChildren(h("div", { class: "grille2" },
          h("button", { type: "button", class: "bouton secondaire", onclick: function () {
            var t = h("textarea", { "aria-label": "Motif du renvoi", placeholder: "Ce que l'animatrice doit corriger" });
            zone.replaceChildren(t, h("div", { class: "grille2" },
              h("button", { type: "button", class: "bouton secondaire", onclick: boutons }, "Annuler"),
              h("button", { type: "button", class: "bouton", onclick: async function () {
                if (!t.value.trim()) { t.focus(); return; }
                await enfilerModif("seances", s.id, { statut: "renvoye", commentaire_validation: t.value.trim() }); aller("validation");
              } }, "Renvoyer")));
            t.focus();
          } }, "Renvoyer"),
          h("button", { type: "button", class: "bouton", onclick: async function () { await enfilerModif("seances", s.id, { statut: "valide" }); aller("validation"); } }, "Valider")));
      }
      boutons();
      return h("div", { class: "carte" }, h("div", { class: "ouinon" }, h("strong", null, s.club + " · " + dateCourte(s.date_seance)), h("span", { class: "discret" }, s.duree ? s.duree + " min" : "")),
        h("p", { class: "discret" }, ua + " · " + (s.presence || []).length + " présente(s) sur " + (s.nb_inscrites || "—")),
        signaux.length ? h("p", { class: "message" }, "À vérifier : " + signaux.join(", ")) : null, zone);
    }
    return [barreRetour("Séances à valider"), h("div", { class: "zone" }, bandeauSync(),
      h("p", { class: "discret" }, "Vérifiez que chaque séance correspond à ce que vous savez du club. Une séance renvoyée revient chez l'animatrice avec votre commentaire."),
      liste.filter(function (s) { return !deja[s.id]; }).length ? liste.filter(function (s) { return !deja[s.id]; }).map(carte) : h("div", { class: "carte" }, "Aucune séance en attente de validation."),
      traitees.length ? h("div", { class: "carte" }, h("h2", null, "Décisions en attente d'envoi"), traitees.map(function (s) {
        return h("div", { class: "ligne-liste" }, h("span", null, s.club + " · " + dateCourte(s.date_seance)),
          h("span", { class: "etat " + (deja[s.id] === "valide" ? "ok" : "erreur") }, deja[s.id] === "valide" ? "Validée" : "Renvoyée"));
      })) : null)];
  }

  // ------------------------------------------------------------------ navigation
  var ECRANS = { connexion: ecranConnexion, accueil: ecranAccueil, inscription: ecranInscription, seance: ecranSeance, sortie: ecranSortie, saisies: ecranSaisies,
    ecole: ecranEcole, visite: ecranVisite, validation: ecranValidation };
  var annonce = "";
  function aller(ecran, param, message) {
    S.ecran = S.session ? ecran : "connexion"; S.param = param || null; annonce = message || "";
    rendre(); window.scrollTo(0, 0);
  }
  function rendre() {
    var vue = ECRANS[S.ecran](S.param);
    app.replaceChildren.apply(app, [].concat(vue));
    if (annonce) { var z = app.querySelector(".zone"); if (z) z.insertBefore(h("div", { class: "bandeau ok", role: "status" }, annonce), z.firstChild); }
  }
  // les formulaires ne sont jamais redessinés par la synchronisation (la saisie en cours serait perdue)
  function rafraichirVue() { if (["accueil", "saisies", "ecole", "validation"].indexOf(S.ecran) >= 0) { var a = annonce; rendre(); annonce = a; } }
  async function deconnecter() {
    if (S.file.length && !window.confirm("Des saisies attendent l'envoi. Elles restent sur le téléphone et partiront à votre prochaine connexion. Quitter ?")) return;
    S.ecran = "connexion"; S.session = Object.assign({}, S.session, { access_token: null }); rendre();
  }

  (async function demarrer() {
    try { var s = await lireKV("session"); if (s) S.session = { identifiant: s.identifiant }; } catch (e) { /* stockage indisponible */ }
    rendre();
    S.session = null;
  })();
  window.PAAF_SAISIE = { etat: function () { return S; }, synchroniser: synchroniser };
})();
