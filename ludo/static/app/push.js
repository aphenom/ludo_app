/* Notifications BetLudo côté page (repris de MaxQuiz).
   - enregistre le service worker (application installable, page hors connexion) ;
   - window.betludoActiverPush() : demande l'autorisation puis abonne l'appareil ;
   - window.betludoJetonFcm(jeton) : point d'entrée pour un APK WebView/natif ;
   - met à jour la pastille de la cloche toutes les 45 s quand la page est visible. */
(function () {
  function csrf() { var m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }
  function post(url, body) {
    return fetch(url, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() }, body: JSON.stringify(body) });
  }
  function octets(b64) {
    var s = (b64 + '='.repeat((4 - b64.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/');
    var raw = atob(s), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function ssGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
  function ssSet(k, v) { try { sessionStorage.setItem(k, v); } catch (e) {} }
  var JOUR = 24 * 3600 * 1000;

  var swPret = ('serviceWorker' in navigator)
    ? navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () { return null; })
    : Promise.resolve(null);

  window.betludoPushSupporte = function () {
    return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  };
  window.betludoActiverPush = function () {
    if (!window.betludoPushSupporte()) return Promise.resolve('unsupported');
    return fetch('/api/push/config/').then(function (r) { return r.json(); }).then(function (cfg) {
      if (!cfg.webpush) return 'unconfigured';
      return Notification.requestPermission().then(function (perm) {
        if (perm !== 'granted') return perm;
        return swPret.then(function (reg) { return reg || navigator.serviceWorker.ready; }).then(function (reg) {
          return reg.pushManager.getSubscription().then(function (sub) {
            return sub || reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: octets(cfg.vapidPublicKey) });
          });
        }).then(function (sub) { return post('/api/push/abonner/', sub.toJSON()); }).then(function () { return 'granted'; });
      });
    }).catch(function () { return 'error'; });
  };
  window.betludoJetonFcm = function (jeton) { if (jeton) post('/api/push/fcm/', { token: jeton }); };

  function pastille() {
    var el = document.querySelector('[data-pastille]');
    if (!el || document.hidden) return;
    fetch('/api/notifications/', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        el.textContent = d.nombre;
        el.hidden = !d.nombre;
      }).catch(function () {});
  }

  document.addEventListener('DOMContentLoaded', function () {
    if (!document.body || document.body.getAttribute('data-auth') !== '1') return;
    setInterval(pastille, 45000);
    document.addEventListener('visibilitychange', pastille);
    if (!window.betludoPushSupporte()) return;

    // 1. Autorisation déjà donnée : on (ré)abonne l'appareil sans rien demander, une fois par visite.
    if (Notification.permission === 'granted') {
      if (!ssGet('bl-push-sync')) { ssSet('bl-push-sync', '1'); window.betludoActiverPush(); }
      return;
    }
    if (Notification.permission !== 'default') return;          // refusé : on n'insiste pas

    // 2. Application installée : demande au premier toucher, au plus une fois par jour.
    var appli = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone
      || document.referrer.indexOf('android-app://') === 0;
    if (appli && Date.now() - (parseInt(lsGet('bl-push-demande') || '0', 10) || 0) > JOUR) {
      var demander = function () {
        document.removeEventListener('click', demander, true);
        lsSet('bl-push-demande', String(Date.now()));
        window.betludoActiverPush();
      };
      document.addEventListener('click', demander, true);
      return;
    }

    // 3. Navigateur : carte « Activer », reproposée 3 jours après « Plus tard ».
    var carte = document.querySelector('[data-push-card]');
    if (!carte || Date.now() < (parseInt(lsGet('bl-push-plus-tard') || '0', 10) || 0)) return;
    carte.hidden = false;
    carte.querySelector('[data-push-yes]').addEventListener('click', function (e) {
      e.currentTarget.disabled = true;
      window.betludoActiverPush().then(function (res) {
        carte.classList.add(res === 'granted' ? 'ok' : 'non');
        carte.querySelector('[data-push-msg]').textContent = res === 'granted'
          ? 'C’est activé : on te prévient au départ de tes parties.'
          : 'Notifications non activées. Tu peux changer d’avis dans les réglages.';
        setTimeout(function () { carte.hidden = true; }, 3500);
      });
    });
    carte.querySelector('[data-push-no]').addEventListener('click', function () {
      lsSet('bl-push-plus-tard', String(Date.now() + 3 * JOUR));
      carte.hidden = true;
    });
  });
})();
