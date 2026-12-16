/* Shared by the PC window and the client page: golden globe, language menu, static texts. */
(function () {
  'use strict';
  var n = 0;
  function globe(size) {
    var id = 'rsg' + (++n);
    size = size || 28;
    return '<svg width="' + size + '" height="' + size + '" viewBox="0 0 28 28" aria-hidden="true"><defs>' +
      '<radialGradient id="' + id + '" cx="38%" cy="32%" r="72%"><stop offset="0" stop-color="#fff3c0"/>' +
      '<stop offset=".45" stop-color="#e8b84a"/><stop offset="1" stop-color="#6e420e"/></radialGradient></defs>' +
      '<circle cx="14" cy="12" r="8.5" fill="url(#' + id + ')" stroke="#4a2a08" stroke-width="1"/>' +
      '<g fill="none" stroke="#6b3c0c" stroke-width=".9"><ellipse cx="14" cy="12" rx="3.8" ry="8.5"/>' +
      '<path d="M14 3.5v17M5.9 9h16.2M5.9 15h16.2"/></g>' +
      '<path d="M4.6 13.5a9.6 9.6 0 0 0 16.6 5.2" fill="none" stroke="#f0cc62" stroke-width="1.7" stroke-linecap="round"/>' +
      '<path d="M14 21.4v3M9.6 25.6h8.8" stroke="#f0cc62" stroke-width="1.8" stroke-linecap="round"/></svg>';
  }
  var CHEV = '<svg width="10" height="10" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 5l5 5 5-5" fill="none" stroke="#f0cc62" stroke-width="2.4"/></svg>';

  /* Builds the globe button + language list inside wrap. onPick(code) is called on a choice. */
  function langMenu(wrap, onPick) {
    wrap.classList.add('langwrap');
    wrap.innerHTML = '<button type="button" class="globe" aria-haspopup="menu" aria-expanded="false">' +
      globe(28) + '<span class="code">EN</span>' + CHEV + '</button>' +
      '<div class="menu" role="menu" hidden><div class="menu-head">' + globe(22) + '<span class="mh"></span></div></div>';
    var btn = wrap.querySelector('.globe'), menu = wrap.querySelector('.menu');
    var current = 'en';
    RS_I18N.langs.forEach(function (l) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'li'; b.setAttribute('role', 'menuitemradio'); b.dataset.code = l.code;
      b.innerHTML = '<span class="mring"></span><span class="native" lang="' + l.code + '"></span><span class="eng"></span>';
      b.querySelector('.native').textContent = l.native;
      b.querySelector('.eng').textContent = l.en;
      b.addEventListener('click', function () { close(); if (l.code !== current) onPick(l.code); });
      menu.appendChild(b);
    });
    function open() {
      menu.hidden = false; btn.setAttribute('aria-expanded', 'true');
      var sel = menu.querySelector('[aria-checked="true"]') || menu.querySelector('.li');
      if (sel) sel.focus();
    }
    function close() { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
    btn.addEventListener('click', function (e) { e.stopPropagation(); if (menu.hidden) open(); else close(); });
    document.addEventListener('pointerdown', function (e) { if (!wrap.contains(e.target)) close(); });
    wrap.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { close(); btn.focus(); }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        var items = Array.prototype.slice.call(menu.querySelectorAll('.li'));
        var i = items.indexOf(document.activeElement);
        if (i >= 0) { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length].focus(); }
      }
    });
    return {
      set: function (code) {
        current = code;
        wrap.querySelector('.code').textContent = code.toUpperCase();
        var label = rsT(code, 'lang');
        btn.setAttribute('aria-label', label); btn.title = label;
        menu.setAttribute('aria-label', label);
        wrap.querySelector('.mh').textContent = label;
        menu.querySelectorAll('.li').forEach(function (b) { b.setAttribute('aria-checked', String(b.dataset.code === code)); });
      },
      close: close,
    };
  }

  /* data-t="key" -> text, data-t-title / data-t-aria / data-t-ph -> attributes */
  function applyStatic(root, lang) {
    document.documentElement.lang = lang;
    root.querySelectorAll('[data-t]').forEach(function (el) { el.textContent = rsT(lang, el.dataset.t); });
    root.querySelectorAll('[data-t-title]').forEach(function (el) { el.title = rsT(lang, el.dataset.tTitle); });
    root.querySelectorAll('[data-t-aria]').forEach(function (el) { el.setAttribute('aria-label', rsT(lang, el.dataset.tAria)); });
    root.querySelectorAll('[data-t-ph]').forEach(function (el) { el.placeholder = rsT(lang, el.dataset.tPh); });
  }

  /* Pick a supported language from the browser, for a page that has not heard from the server yet. */
  function browserLang() {
    var codes = RS_I18N.langs.map(function (l) { return l.code; });
    var list = navigator.languages || [navigator.language || 'en'];
    for (var i = 0; i < list.length; i++) {
      var c = String(list[i]).slice(0, 2).toLowerCase();
      if (codes.indexOf(c) >= 0) return c;
    }
    return 'en';
  }

  window.RS = { globe: globe, langMenu: langMenu, applyStatic: applyStatic, browserLang: browserLang };
})();
