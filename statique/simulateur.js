// Étape C : la simulation de l'ouverture des plis, dans le navigateur.
// Copie À L'IDENTIQUE de copilote/simulateur.py (même générateur mulberry32, mêmes tirages dans le même ordre).
// Même graine = même résultat : tests/cas_simulation.json, tests/lancer_simulateur.js, tests/test_simulateur.py.
// Lire l'en-tête de simulateur.py pour la description d'un scénario et de la règle du gagnant.
(function (racine) {
  'use strict';
  var TAUX_MIN = 0.3, TAUX_MAX = 3.0;
  var GRILLE = { debut: 1600, denominateur: 2000, n: 801 };
  var SCENARIOS = 4000, LISSAGE = 10, PART_ZONE = 0.9;
  var CLASSES_P = { debut: 0.70, pas: 0.005, n: 120 };
  var PLANCHER = 0.82, ALERTE = 0.85, EPS_CHANCE = 1e-4;
  // esperance et recaler (nombre de concurrents, étape C2) : statique/analyse_calcul.js, chargé avant.
  var AC = (typeof module !== 'undefined' && module.exports) ? require('./analyse_calcul.js') : racine.AnalyseCalcul;

  function Generateur(graine) { this.a = graine >>> 0; }
  Generateur.prototype.uniforme = function () {
    this.a = (this.a + 0x6D2B79F5) >>> 0;
    var t = this.a;
    t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
    t = (t ^ ((t + (Math.imul(t ^ (t >>> 7), t | 61) >>> 0)) >>> 0)) >>> 0;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  Generateur.prototype.normale = function () {
    var u1 = 1.0 - this.uniforme();
    var u2 = this.uniforme();
    return Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
  };
  Generateur.prototype.poisson = function (moyenne) {
    if (moyenne <= 0) return 0;
    var limite = Math.exp(-moyenne), k = 0, p = this.uniforme();
    while (p > limite && k < 1000) { k += 1; p *= this.uniforme(); }
    return k;
  };

  function logistique(z) { if (z < -700.0) return 0.0; return 1.0 / (1.0 + Math.exp(-z)); }
  function logit(p) { p = Math.min(1 - 1e-9, Math.max(1e-9, p)); return Math.log(p / (1 - p)); }
  function quantileInterpole(q, u) {
    var x = u * (q.length - 1), a = Math.floor(x);
    if (a >= q.length - 1) return q[q.length - 1];
    return q[a] + (q[a + 1] - q[a]) * (x - a);
  }
  function quantile(tries, p) {
    if (!tries.length) return null;
    var x = p * (tries.length - 1), a = Math.floor(x), b = Math.min(a + 1, tries.length - 1);
    return tries[a] + (tries[b] - tries[a]) * (x - a);
  }
  function borner(t) { return t < TAUX_MIN ? TAUX_MIN : (t > TAUX_MAX ? TAUX_MAX : t); }
  function sigmaPropre(sigma, sm) { return Math.sqrt(Math.max(sigma * sigma - sm * sm, 0.0001)); }
  // Étape D2 : la foule (offres posées sur l'estimation). Copie de tauxFoule / tirerTaux de simulateur.py.
  function tauxFoule(g, fo) {
    var u = g.uniforme(), cumul = fo.cumul, n = cumul.length, k = 0;
    while (k < n - 1 && u >= cumul[k]) k++;
    return fo.bas + (k + 0.5) * (fo.haut - fo.bas) / n;
  }
  // Étape E : une offre extrême (haute à ~1,19, basse à ~0,805), ou null si la société n'en dépose pas,
  // et alors AUCUN tirage n'est consommé (voir tirer_extreme de simulateur.py : même rang, même hasard).
  var PLANCHER_EXTREME = 0.80;   // décret 2-22-431 : sous 0,80 l'offre est écartée d'office
  function tirerExtreme(g, ac) {
    if (!ac) return null;
    var ph = ac.p_haut || 0.0, pb = ac.p_bas || 0.0;
    if (ph + pb <= 0.0) return null;
    var v = g.uniforme(), s = ac.sigma || 0.0;
    if (v < ph) return ac.niveau_haut + s * g.normale();
    if (v < ph + pb) return Math.max(PLANCHER_EXTREME, ac.niveau_bas + s * g.normale());
    return null;
  }
  // Hors foule, la forme est celle du segment, recentrée sur le taux de la société (voir tirerTaux de
  // simulateur.py) ; sans forme (modèle d'avant D2), la gaussienne de l'étape C.
  function tirerTaux(g, fo, pz, mu, sp, md, forme, fs, uf) {
    if (fo !== null && fo !== undefined) { if (g.uniforme() < logistique(pz + uf)) return tauxFoule(g, fo); }
    if (forme !== null && forme !== undefined) {
      var q = quantileInterpole(forme.quantiles, g.uniforme());
      return mu + md + (q - forme.moyenne) * fs;
    }
    return mu + md + sp * g.normale();
  }
  var parNombre = function (a, b) { return a - b; };

  // Deux temps : qui vient, puis les taux, décalés de d(N) = constante + pente × log(N) (voir simulateur.py).
  function scenario(g, mo, detail) {
    var nb = mo.nombre, su = nb.dispersion;
    var u = nb.decalage + su * g.normale() - su * su / 2;
    var ma = mo.marche, m = ma.sigma * g.normale();
    var soc = mo.societes, offres = [], qui = [], evincees = [], chefs = [], fo = mo.foule, fm = mo.forme;
    var uf = (fo !== null && fo !== undefined && fo.dispersion) ? fo.dispersion * g.normale() : 0.0;
    var venusG = [], nVenus = 0;
    mo.groupes.forEach(function (gr) {
      var c = soc[gr.chef];
      var present = g.uniforme() < logistique(c.z + u);
      var gagner = g.uniforme() < gr.w;
      var membres = gr.membres.map(function (j) {
        var s = soc[j], seuil = present && gagner ? s.q : logistique(s.z + u);
        return g.uniforme() < seuil;
      });
      venusG.push([present, gagner, membres]);
      nVenus += (present ? 1 : 0) + membres.filter(Boolean).length;
    });
    var venusS = mo.seules.map(function (i) { var v = g.uniforme() < logistique(soc[i].z + u); if (v) nVenus += 1; return v; });
    var k = g.poisson(nb.lambda * Math.exp(u));
    nVenus += k;
    var d = (ma.constante || 0.0) + (ma.pente || 0.0) * Math.log(Math.max(nVenus, 1));
    function poser(i, taux) {
      if (g.uniforme() < soc[i].eviction) { if (detail) evincees.push([i, borner(taux)]); return; }
      offres.push(borner(taux)); qui.push(i);
    }
    mo.groupes.forEach(function (gr, ig) {
      var v = venusG[ig], present = v[0], gagner = v[1], c = soc[gr.chef], tChef = null;
      if (present) {
        tChef = tirerExtreme(g, c.extreme);
        if (tChef === null) tChef = tirerTaux(g, fo, c.foule_z, c.mu, c.sp, m + d, fm, c.fs, uf);
        var avant = offres.length;
        poser(gr.chef, tChef);
        chefs.push(offres.length > avant ? offres[offres.length - 1] : null);
      } else chefs.push(null);
      gr.membres.forEach(function (j, jm) {
        if (!v[2][jm]) return;
        var s = soc[j], te = tirerExtreme(g, s.extreme);
        if (te !== null) poser(j, te);
        else if (present && gagner) poser(j, tChef + s.ev_mu + s.ev_sigma * g.normale());
        else { var pr = present ? s.avec : s.sans; poser(j, tirerTaux(g, fo, pr.foule_z, pr.mu, pr.sp, m + d, fm, pr.fs, uf)); }
      });
    });
    mo.seules.forEach(function (i, is) {
      if (venusS[is]) {
        var s = soc[i], te = tirerExtreme(g, s.extreme);
        poser(i, te !== null ? te : tirerTaux(g, fo, s.foule_z, s.mu, s.sp, m + d, fm, s.fs, uf));
      }
    });
    var inc = mo.inconnues;
    for (var r = 0; r < k; r++) {
      var t, tex = tirerExtreme(g, inc.extreme);
      if (tex !== null) {
        if (g.uniforme() < inc.eviction) { if (detail) evincees.push([-1 - r, borner(tex)]); continue; }
        offres.push(borner(tex)); qui.push(-1 - r);
        continue;
      }
      if (fo !== null && fo !== undefined && g.uniforme() < logistique(inc.foule_z + uf)) t = tauxFoule(g, fo);
      else {
        var q = quantileInterpole(inc.quantiles, g.uniforme());
        t = inc.moyenne + m + d + (q - inc.moyenne) * inc.f;
      }
      if (g.uniforme() < inc.eviction) { if (detail) evincees.push([-1 - r, borner(t)]); continue; }
      offres.push(borner(t)); qui.push(-1 - r);
    }
    return { offres: offres, qui: qui, chefs: chefs, evincees: evincees, u: u, m: m + d };
  }

  function referenceSans(offres) {
    if (!offres.length) return null;
    var s = 0.0;
    for (var i = 0; i < offres.length; i++) s += offres[i];
    return (s / offres.length + 1.0) / 2.0;
  }
  function gagnantSans(offres, p) {
    var meilleur = -1, sous = false;
    for (var i = 0; i < offres.length; i++) {
      var t = offres[i];
      if (t <= p) { if (!sous || t > offres[meilleur]) { meilleur = i; sous = true; } }
      else if (!sous && (meilleur < 0 || t < offres[meilleur])) meilleur = i;
    }
    return meilleur;
  }
  function grille(mo) {
    var gr = (mo && mo.grille) || GRILLE, xs = new Array(gr.n);
    for (var j = 0; j < gr.n; j++) xs[j] = (gr.debut + j) / gr.denominateur;
    return xs;
  }
  // Ajoute 1 à gains[j] pour chaque x de la grille où notre offre gagne (xs croissants).
  function compterVictoires(offres, xs, gains) {
    var k = offres.length, j;
    if (k === 0) { for (j = 0; j < xs.length; j++) gains[j] += 1; return; }
    var s = 0.0;
    for (j = 0; j < k; j++) s += offres[j];
    var r = offres.slice().sort(parNombre), idx = 0;
    for (j = 0; j < xs.length; j++) {
      var x = xs[j], p = ((s + x) / (k + 1) + 1.0) / 2.0;
      while (idx < k && r[idx] < x) idx++;
      var suivant = idx < k ? r[idx] : Infinity;
      if (x <= p ? suivant > p : r[0] > x) gains[j] += 1;
    }
  }

  function preparer(mo) {
    var sm = mo.marche.sigma;
    // L'échelle de la forme du segment (étape D2, voir preparer dans simulateur.py).
    var fos = mo.forme || {}, sf = +(fos.sigma || 0.0);
    var w = fos.echelle === undefined || fos.echelle === null ? 1.0 : +fos.echelle;
    var baseF = sf > 0 ? Math.sqrt(Math.max(0.1, 1.0 - sm * sm / (sf * sf))) : 1.0;
    var echelle = function (sp) { return sf ? (1.0 - w) * baseF + w * sp / sf : 0.0; };
    var soc = mo.societes.map(function (s) {
      var x = Object.assign({}, s);
      x.z = s.p > 0 ? logit(s.p) : -1e9;
      x.sp = sigmaPropre(s.sigma, sm);
      x.foule_p = +(s.foule_p || 0.0);
      x.foule_z = x.foule_p > 0 ? logit(x.foule_p) : -1e9;
      x.fs = echelle(x.sp);
      ['avec', 'sans'].forEach(function (cle) {
        if (s[cle]) {
          var sp = sigmaPropre(s[cle].sigma, sm);
          var pfm = +(s[cle].foule_p || 0.0);
          x[cle] = { mu: s[cle].mu, sp: sp, fs: echelle(sp), foule_p: pfm, foule_z: pfm > 0 ? logit(pfm) : -1e9 };
        }
      });
      return x;
    });
    var inc = Object.assign({}, mo.inconnues), si = inc.sigma;
    inc.f = si > 0 ? Math.sqrt(Math.max(0.1, 1.0 - sm * sm / (si * si))) : 1.0;
    inc.foule_p = +(inc.foule_p || 0.0);
    inc.foule_z = inc.foule_p > 0 ? logit(inc.foule_p) : -1e9;
    var dans = {};
    mo.groupes.forEach(function (gr) { dans[gr.chef] = 1; gr.membres.forEach(function (i) { dans[i] = 1; }); });
    var seules = [];
    for (var i = 0; i < soc.length; i++) if (!dans[i]) seules.push(i);
    // Étape C2 : le nombre recalé selon le nombre prévu, refait sur la liste modifiée (voir simulateur.py).
    var nb = Object.assign({}, mo.nombre), ps = mo.societes.map(function (s) { return s.p; }), base = nb.base;
    if (nb.recalage && base) {
      var rc = AC.recaler(ps, nb.lambda, base.dispersion, base.decalage, nb.recalage);
      nb.decalage = rc.decalage;
      nb.dispersion = rc.dispersion;
    }
    nb.prevu = AC.esperance(ps, nb.lambda, nb.dispersion, nb.decalage);
    return Object.assign({}, mo, { societes: soc, inconnues: inc, nombre: nb, seules: seules });
  }

  function zoneRecommandee(xs, chance, scenarios, plancher) {
    scenarios = scenarios || SCENARIOS;
    var n = chance.length, lisse = [], j, k, j0 = 0;
    if (!n) return null;
    if (plancher !== undefined && plancher !== null) while (j0 < n - 1 && xs[j0] < plancher - 1e-12) j0++;
    for (j = 0; j < n; j++) {
      var a = Math.max(0, j - LISSAGE), b = Math.min(n - 1, j + LISSAGE), s = 0.0;
      for (k = a; k <= b; k++) s += chance[k];
      lisse.push(s / (b - a + 1));
    }
    var jm = j0;
    for (j = j0 + 1; j < n; j++) if (lisse[j] > lisse[jm]) jm = j;
    if (lisse[jm] <= 0) return null;
    var seuil = PART_ZONE * lisse[jm], de = jm, a2 = jm;
    while (de > j0 && lisse[de - 1] >= seuil) de--;
    while (a2 < n - 1 && lisse[a2 + 1] >= seuil) a2++;
    return { x: xs[jm], indice: jm, chance: chance[jm], chance_lissee: lisse[jm], de: xs[de], a: xs[a2], seuil: seuil };
  }

  function trancheCalibration(table, prevu) {
    var k = 0;
    (table.bornes || []).forEach(function (b) { if (prevu >= b) k++; });
    return k;
  }

  function tailleMarche(estimation) {
    if (!estimation || estimation <= 0) return 0.0;
    return Math.log10(estimation / 1e6);
  }
  // La chance simulée corrigée par la calibration apprise sur 2025 (voir calibrer dans simulateur.py) :
  // logistique par tranche de nombre prévu (prix, prix², taille du marché), ou ancienne table (étape C).
  function calibrer(chance, table, prevu, xs, estimation) {
    if (!table) return chance.slice();
    if (table.a) {
      var kc = trancheCalibration(table, prevu || 0), ca = table.a[kc], cb = table.b[kc];
      var cg = table.g ? table.g[kc] : 0.0;
      var ch = table.h ? table.h[kc] : 0.0;
      var ce = table.e ? table.e[kc] : 0.0;
      var cf = table.f ? table.f[kc] : 0.0;
      var cT = tailleMarche(estimation);
      return chance.map(function (c, j) {
        c = Math.min(1.0 - EPS_CHANCE, Math.max(EPS_CHANCE, c));
        var z = ca + cb * Math.log(c / (1.0 - c));
        if (cg || ch || cf) {
          var dx = xs[j] - 1.0;
          z += cg * dx + ch * dx * dx + cf * dx * cT;
        }
        z += ce * cT;
        return logistique(z);
      });
    }
    var tx = table.x, ty = table.y;
    return chance.map(function (c) {
      if (c <= tx[0]) return ty[0];
      if (c >= tx[tx.length - 1]) return ty[ty.length - 1];
      var k = 1;
      while (tx[k] < c) k++;
      return ty[k - 1] + (ty[k] - ty[k - 1]) * (c - tx[k - 1]) / (tx[k] - tx[k - 1]);
    });
  }

  function histogramme(tries) {
    var h = new Array(CLASSES_P.n).fill(0);
    tries.forEach(function (v) {
      var k = Math.floor((v - CLASSES_P.debut) / CLASSES_P.pas);
      if (k >= 0 && k < CLASSES_P.n) h[k] += 1;
    });
    return h;
  }

  function simuler(modele, avecCentral) {
    var mo = preparer(modele), S = mo.scenarios || SCENARIOS, g = new Generateur(mo.graine), xs = grille(mo);
    var gains = new Array(xs.length).fill(0), refs = [], refsS = [], nombres = [], etats = [];
    var ng = mo.groupes.length, chefPresent = new Array(ng).fill(0), chefGagne = new Array(ng).fill(0), chefEcarts = [];
    for (var k = 0; k < ng; k++) chefEcarts.push([]);
    for (var s = 0; s < S; s++) {
      etats.push(g.a);
      var sc = scenario(g, mo, false);
      compterVictoires(sc.offres, xs, gains);
      var p0 = referenceSans(sc.offres);
      nombres.push(sc.offres.length);
      refsS.push(p0);
      if (p0 === null) continue;
      refs.push(p0);
      var gi = gagnantSans(sc.offres, p0);
      for (k = 0; k < ng; k++) {
        var t = sc.chefs[k];
        if (t === null) continue;
        chefPresent[k] += 1;
        chefEcarts[k].push(t - p0);
        if (sc.qui[gi] === mo.groupes[k].chef) chefGagne[k] += 1;
      }
    }
    var brute = gains.map(function (v) { return v / S; });
    var prevu = mo.nombre.prevu, cal = mo.calibration, est = mo.estimation;
    var chance = calibrer(brute, cal, prevu, xs, est), zone;
    if (cal && cal.a) {
      // Étape C2 : calibration qui dépend aussi de notre taux, zone lue sur la chance calibrée (voir simulateur.py).
      zone = zoneRecommandee(xs, chance, S, mo.plancher);
    } else {
      // Ancienne table croissante : zone lue sur la courbe simulée, chance affichée calibrée.
      zone = zoneRecommandee(xs, brute, S, mo.plancher);
      if (zone) {
        zone.chance = chance[zone.indice];
        var cz = calibrer([zone.chance_lissee, zone.seuil], cal, prevu, null, est);
        zone.chance_lissee = cz[0];
        zone.seuil = cz[1];
      }
    }
    var tries = refs.slice().sort(parNombre), med = quantile(tries, 0.5);
    var sortie = {
      scenarios: S, graine: mo.graine, grille: xs, chance: chance, chance_brute: brute, zone: zone,
      prix_reference: { n: tries.length, mediane: med, q10: quantile(tries, 0.1), q90: quantile(tries, 0.9),
        q25: quantile(tries, 0.25), q75: quantile(tries, 0.75), histogramme: histogramme(tries) },
      offres_moyennes: nombres.reduce(function (a, b) { return a + b; }, 0) / S, nombre_prevu: prevu,
      chefs: mo.groupes.map(function (gr, k) {
        var e = chefEcarts[k].slice().sort(parNombre);
        return { chef: mo.societes[gr.chef].cle, present: chefPresent[k] / S, gagne: chefGagne[k] / S,
          ecart_mediane: quantile(e, 0.5), ecart_q10: quantile(e, 0.1), ecart_q90: quantile(e, 0.9) };
      })
    };
    if (avecCentral !== false && med !== null)
      sortie.central = scenarioCentral(mo, etats, refsS, nombres, med, zone ? zone.x : 1.0);
    return sortie;
  }

  function scenarioCentral(mo, etats, refs, nombres, med, x) {
    var nm = nombres.slice().sort(parNombre)[Math.floor(nombres.length / 2)], meilleur = 0, score = null;
    for (var s = 0; s < refs.length; s++) {
      if (refs[s] === null) continue;
      var sc = Math.abs(refs[s] - med) * 100.0 + Math.abs(nombres[s] - nm);
      if (score === null || sc < score) { meilleur = s; score = sc; }
    }
    var g = new Generateur(0);
    g.a = etats[meilleur];
    var r = scenario(g, mo, true);
    return detailler(mo, meilleur, r.offres, r.qui, r.evincees, x, r.u, r.m);
  }

  function detailler(mo, s, offres, qui, evincees, x, u, m) {
    var soc = mo.societes;
    function nom(i) { return i >= 0 ? { cle: soc[i].cle, nom: soc[i].nom || soc[i].cle } : { cle: null, nom: 'Société non identifiée ' + (-i) }; }
    var toutes = offres.concat([x]), somme = 0;
    for (var i = 0; i < toutes.length; i++) somme += toutes[i];
    var moyenne = somme / toutes.length, p = (moyenne + 1.0) / 2.0, gi = gagnantSans(toutes, p);
    var lignes = offres.map(function (t, k) { return Object.assign(nom(qui[k]), { taux: t, admise: true }); })
      .concat(evincees.map(function (e) { return Object.assign(nom(e[0]), { taux: e[1], admise: false }); }));
    return { scenario: s, x: x, offres: lignes, moyenne: moyenne, prix_reference: p,
      gagnant: gi === offres.length ? 'nous' : nom(qui[gi]).nom, nous_gagnons: gi === offres.length,
      effet_nombre: u, effet_marche: m };
  }

  // Les modifications de la page : {cle: {retiree, p, mu}} → un nouveau modèle (l'original n'est pas touché).
  function appliquer(modele, modifs) {
    modifs = modifs || {};
    var societes = modele.societes.map(function (s) {
      var md = modifs[s.cle];
      if (!md) return s;
      var x = Object.assign({}, s);
      if (md.retiree) { x.p = 0; x.q = 0; }
      else if (md.p != null) x.p = md.p;
      if (md.mu != null) {
        // Le champ de la page montre le taux de la société (toutes ses offres) : le modèle, lui, porte son taux
        // hors foule. On déplace les deux du même écart (voir appliquer dans simulateur.py).
        var d = md.mu - (s.mu_affiche === undefined || s.mu_affiche === null ? s.mu : s.mu_affiche);
        x.mu = s.mu + d;
        x.mu_affiche = md.mu;
        if (s.avec) x.avec = Object.assign({}, s.avec, { mu: s.avec.mu + d });
        if (s.sans) x.sans = Object.assign({}, s.sans, { mu: s.sans.mu + d });
      }
      return x;
    });
    return Object.assign({}, modele, { societes: societes });
  }

  // Notre offre x gagne-t-elle face à ces offres admises (taux) ? La même règle que la courbe.
  function gagne(offres, x) { var g = [0]; compterVictoires(offres, [x], g); return g[0] === 1; }

  var api = { Generateur: Generateur, gagne: gagne, simuler: simuler, appliquer: appliquer, preparer: preparer,
    zoneRecommandee: zoneRecommandee, grille: grille, calibrer: calibrer, CLASSES_P: CLASSES_P, GRILLE: GRILLE,
    PLANCHER: PLANCHER, ALERTE: ALERTE };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else racine.Simulateur = api;
})(this);
