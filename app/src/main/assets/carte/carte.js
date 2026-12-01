/* Carte des écoles « PAAF Clubs Filles » (Leaflet), avec trois couches :
   A. Couleur des points (état, participation, supervision, cohorte, milieu) : hors ligne.
   B. Fond de carte (sans fond, plan, satellite) : plan et satellite seulement avec une connexion.
   C. Limites de la province du Kasaï et de ses territoires : hors ligne (carte/limites_kasai.js).
   Sans connexion, la carte reste utilisable avec les couches A et C. */
(function (global) {
  "use strict";

  var FONDS = {
    plan: {
      url: "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
      urlSombre: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
      options: { subdomains: "abcd", maxZoom: 18,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · © <a href="https://carto.com/attributions">CARTO</a>' },
    },
    satellite: {
      url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      options: { maxZoom: 17, attribution: "Imagerie © Esri, Maxar, Earthstar Geographics" },
    },
  };
  var ATTR_LIMITES = 'Limites : OCHA RDC (Référentiel Géographique Commun) via <a href="https://www.geoboundaries.org">geoBoundaries</a>, CC BY 3.0 IGO';
  var VILLES = [{ nom: "Tshikapa", lat: -6.42, lon: 20.80 }, { nom: "Ilebo", lat: -4.33, lon: 20.58 }, { nom: "Luebo", lat: -5.35, lon: 21.42 },
    { nom: "Mweka", lat: -4.85, lon: 21.57 }, { nom: "Dekese", lat: -3.46, lon: 21.40 }, { nom: "Kananga", lat: -5.90, lon: 22.42 }];
  var COUCHES = {
    etat: "État des clubs", participation: "Participation du mois", supervision: "Supervision du mois", cohorte: "Cohorte", milieu: "Milieu",
  };

  var S = { carte: null, fond: null, fondChoisi: "aucun", couche: "etat", limites: true, erreurs: 0, chargees: 0,
    gPoints: null, gLimites: null, gVilles: null, signature: "", ecoles: [], o: {} };

  function sombre() { return !!(global.matchMedia && global.matchMedia("(prefers-color-scheme: dark)").matches); }
  function enLigne() { return global.navigator.onLine !== false; }

  function couleur(r, c) {
    switch (S.couche) {
      case "participation":
        return r.part_pct == null ? c.c3 : r.part_pct >= 75 ? c.ok : r.part_pct >= 60 ? c.warn : c.bad;
      case "supervision":
        return !r.clubs_ops ? c.c3 : r.suivi === "visitee" ? c.ok : r.suivi === "appelee" ? c.warn : c.bad;
      case "cohorte":
        return r.cohorte === "C1" ? c.c0 : r.cohorte === "C2" ? c.c1 : c.c3;
      case "milieu":
        return /rural/i.test(r.milieu || "") ? c.c2 : /urbain/i.test(r.milieu || "") ? c.c0 : c.c3;
      default:
        return { deux: c.ok, un: c.warn, aucun: c.c3, alerte: c.bad }[r.etat] || c.c3;
    }
  }
  function legende(c) {
    switch (S.couche) {
      case "participation": return [["≥ 75 %", c.ok], ["60 à 75 %", c.warn], ["< 60 %", c.bad], ["Pas de donnée", c.c3]];
      case "supervision": return [["École visitée", c.ok], ["Animatrice appelée seulement", c.warn], ["Ni visite ni appel", c.bad], ["Aucun club actif", c.c3]];
      case "cohorte": return [["Cohorte 1", c.c0], ["Cohorte 2", c.c1], ["Non renseignée", c.c3]];
      case "milieu": return [["Urbain", c.c0], ["Rural", c.c2], ["Non renseigné", c.c3]];
      default: return [["2 clubs actifs", c.ok], ["1 club actif", c.warn], ["Aucun club actif", c.c3], ["En alerte", c.bad]];
    }
  }
  function message(texte) { if (S.o.message) S.o.message(texte); }

  function creer(el) {
    var carte = global.L.map(el, { minZoom: 5, maxZoom: 18, zoomSnap: 0.5, attributionControl: true, worldCopyJump: false });
    carte.attributionControl.setPrefix(false);
    S.gLimites = global.L.layerGroup().addTo(carte);
    S.gVilles = global.L.layerGroup().addTo(carte);
    S.gPoints = global.L.layerGroup().addTo(carte);
    return carte;
  }

  // ---------- couche C : limites administratives
  function dessinerLimites(c) {
    S.gLimites.clearLayers();
    S.carte.attributionControl.removeAttribution(ATTR_LIMITES);
    if (!S.limites || !global.PAAF_LIMITES) return;
    global.L.geoJSON(global.PAAF_LIMITES, {
      interactive: false,
      style: function (f) {
        return f.properties.niveau === "province"
          ? { color: c.c0, weight: 2.5, fill: false, opacity: 0.9 }
          : { color: c.c3, weight: 1.2, dashArray: "5 4", fill: true, fillColor: c.c3, fillOpacity: 0.04 };
      },
      onEachFeature: function (f, couche) {
        if (f.properties.niveau !== "territoire" || f.properties.nom === "Tshikapa") return;
        global.L.tooltip({ permanent: true, direction: "center", className: "etiquette-territoire", interactive: false })
          .setLatLng(couche.getBounds().getCenter()).setContent(f.properties.nom.toUpperCase()).addTo(S.gLimites);
      },
    }).addTo(S.gLimites);
    S.carte.attributionControl.addAttribution(ATTR_LIMITES);
  }

  // ---------- couche B : fond de carte
  function appliquerFond() {
    if (S.fond) { S.carte.removeLayer(S.fond); S.fond = null; }
    message("");
    var def = FONDS[S.fondChoisi];
    if (!def) return;
    if (!enLigne()) {
      message("Pas de connexion : le fond « " + (S.fondChoisi === "plan" ? "Plan" : "Satellite") + " » ne peut pas s'afficher. Les points et les limites des territoires restent visibles.");
      return;
    }
    S.erreurs = 0; S.chargees = 0;
    S.fond = global.L.tileLayer(sombre() && def.urlSombre ? def.urlSombre : def.url, def.options)
      .on("tileload", function () { S.chargees += 1; })
      .on("tileerror", function () {
        S.erreurs += 1;
        if (S.erreurs >= 4 && S.chargees === 0 && S.fond) {
          S.carte.removeLayer(S.fond); S.fond = null;
          message("Le fond de carte ne se charge pas (connexion trop faible ou coupée). Les points et les limites des territoires restent visibles.");
        }
      });
    S.fond.addTo(S.carte);
    S.fond.bringToBack();
  }

  // ---------- couche A : points des écoles
  function dessinerPoints(c) {
    S.gPoints.clearLayers();
    S.gVilles.clearLayers();
    VILLES.forEach(function (v) {
      global.L.circleMarker([v.lat, v.lon], { radius: 3, color: c.c3, weight: 1, fillColor: c.c3, fillOpacity: 1, interactive: false })
        .bindTooltip(v.nom, { permanent: true, direction: "right", offset: [4, 0], className: "etiquette-ville", interactive: false }).addTo(S.gVilles);
    });
    var ordre = { aucun: 0, un: 1, deux: 2, alerte: 3 };
    S.ecoles.filter(function (r) { return r.lat != null && r.lon != null; })
      .sort(function (a, b) { return (ordre[a.etat] || 0) - (ordre[b.etat] || 0); })
      .forEach(function (r) {
        var info = document.createElement("div");
        [["École " + r.ecole, true], [r.clubs_ops + " club(s) actif(s) sur " + r.clubs], [(r.filles || 0) + " filles inscrites"],
          ["Participation : " + (r.part_pct == null ? "—" : String(r.part_pct).replace(".", ",") + " %")]].forEach(function (l) {
          var d = document.createElement("div"); d.textContent = l[0]; if (l[1]) d.style.fontWeight = "700"; info.appendChild(d);
        });
        global.L.circleMarker([r.lat, r.lon], { radius: 7, color: c.fond, weight: 1.5, fillColor: couleur(r, c), fillOpacity: 0.95 })
          .bindTooltip(info, { direction: "top", offset: [0, -6] })
          .on("click", function () { if (S.o.choisir) S.o.choisir(r); })
          .addTo(S.gPoints);
      });
    if (S.o.legende) S.o.legende(legende(c));
  }

  function cadrer() {
    var pts = S.ecoles.filter(function (r) { return r.lat != null && r.lon != null; });
    if (pts.length) {
      S.carte.fitBounds(global.L.latLngBounds(pts.map(function (r) { return [r.lat, r.lon]; })).pad(0.4), { maxZoom: 9 });
    } else if (global.PAAF_LIMITES) {
      S.carte.fitBounds(global.L.geoJSON(global.PAAF_LIMITES).getBounds());
    }
  }

  var API = {
    COUCHES: COUCHES,
    // el : conteneur ; ecoles : P.ecoles(...) ; o : { couleurs, choisir, legende, message }
    dessiner: function (el, ecoles, o) {
      S.o = o || {}; S.ecoles = ecoles || [];
      var c = S.o.couleurs;
      if (!S.carte || S.carte.getContainer() !== el) { S.carte = creer(el); S.signature = ""; appliquerFond(); }
      S.carte.invalidateSize();
      dessinerLimites(c);
      dessinerPoints(c);
      var sig = S.ecoles.map(function (r) { return r.ecole; }).join("|");
      if (sig !== S.signature) { S.signature = sig; cadrer(); }
      var sans = S.ecoles.length - S.ecoles.filter(function (r) { return r.lat != null && r.lon != null; }).length;
      if (S.o.sansGps) S.o.sansGps(sans);
    },
    couche: function (nom) { S.couche = COUCHES[nom] ? nom : "etat"; if (S.carte) dessinerPoints(S.o.couleurs); },
    fond: function (nom) { S.fondChoisi = FONDS[nom] ? nom : "aucun"; if (S.carte) appliquerFond(); },
    limites: function (oui) { S.limites = !!oui; if (S.carte) dessinerLimites(S.o.couleurs); },
    etat: function () { return { couche: S.couche, fond: S.fondChoisi, limites: S.limites }; },
  };
  global.addEventListener("online", function () { if (S.carte) appliquerFond(); });
  global.addEventListener("offline", function () { if (S.carte && S.fondChoisi !== "aucun") appliquerFond(); });
  global.PAAF_CARTE = API;
})(window);
