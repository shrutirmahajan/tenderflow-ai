window.HS = (function () {
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.from((r || document).querySelectorAll(s)); };
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };
  function toast(m) {
    var t = document.createElement('div');
    t.className = 'toast';
    t.textContent = m;
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 2600);
  }
  async function api(url, o) {
    o = o || {};
    var init = { credentials: 'same-origin' };
    if (o.json) {
      init.method = 'POST';
      init.headers = { 'Content-Type': 'application/json' };
      init.body = JSON.stringify(o.json);
    } else if (o.form) {
      init.method = 'POST';
      init.body = o.form;
    }
    var r = await fetch(url, init), d = {};
    try { d = await r.json(); } catch (e) {}
    if (!r.ok) throw new Error(d.detail || 'Request failed (' + r.status + ')');
    return d;
  }
  async function me() {
    try { return (await api('/api/auth/me')).user; } catch (e) { return null; }
  }
  function countTo(el, target, suffix) {
    if (!el) return;
    suffix = suffix || '';
    var num = Number(target);
    if (!isFinite(num) || matchMedia('(prefers-reduced-motion: reduce)').matches) {
      el.textContent = target + suffix;
      return;
    }
    var start = 0, t0 = performance.now(), dur = 520;
    function step(now) {
      var p = Math.min(1, (now - t0) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      var val = Math.round(start + (num - start) * eased);
      el.textContent = val + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  var logo =
    '<svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">' +
    '<rect width="32" height="32" rx="8" fill="#111216"/>' +
    '<path d="M8 11h16M8 16h11c2.5 0 4 1.5 4 3.5S21.5 23 19 23h-3" fill="none" stroke="#7c6cf0" stroke-width="2.2" stroke-linecap="round"/>' +
    '<circle cx="10" cy="23" r="2.2" fill="#fff"/></svg>';

  document.addEventListener('DOMContentLoaded', function () {
    var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    var page = location.pathname.split('/').pop() || 'index.html';

    // Top scroll progress hairline
    if (!document.getElementById('tf-scroll-bar')) {
      var bar = document.createElement('div');
      bar.id = 'tf-scroll-bar';
      document.body.prepend(bar);
      var updBar = function () {
        var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        bar.style.transform = 'scaleX(' + Math.min(1, Math.max(0, window.scrollY / max)).toFixed(4) + ')';
      };
      addEventListener('scroll', updBar, { passive: true });
      updBar();
    }

    // Simple, clean navigation (Home + Sign in / Workspace)
    var n = $('#nav');
    if (n) {
      n.className = 'nav';
      n.innerHTML =
        '<div class="wrap">' +
        '<div class="brand-group">' +
        '<a class="brand" href="index.html" aria-label="TenderFlow AI home">' + logo + 'TenderFlow<small>AI</small></a>' +
        '<span class="brand-sub">Simple pump tender reader</span>' +
        '</div>' +
        '<nav class="links" aria-label="Main">' +
        '<a href="index.html"' + (page === 'index.html' || page === '' ? ' class="on"' : '') + '>Home</a>' +
        '<span id="acct" style="display:inline-flex;gap:8px;align-items:center"></span>' +
        '</nav></div>';
      me().then(function (u) {
        if (u) {
          $('#acct').innerHTML =
            '<a class="btn plum" href="app.html">' + (page === 'app.html' ? 'Workspace' : 'Upload Tender →') + '</a> ' +
            '<button type="button" class="btn ghost" id="nav-out">Sign out</button>';
          var navOut = $('#nav-out');
          if (navOut) {
            navOut.onclick = async function () {
              navOut.disabled = true;
              try { await api('/api/auth/logout', { json: {} }); } catch (e) {}
              location.href = 'signin.html';
            };
          }
        } else {
          $('#acct').innerHTML = '<a class="btn ghost" href="signin.html">Sign in</a>';
        }
      });
      addEventListener('scroll', function () { n.classList.toggle('scrolled', scrollY > 12); }, { passive: true });
    }

    // Flowing SVG wave line inside .phead
    $$('.phead').forEach(function (h) {
      if (!h.querySelector('.flow')) {
        h.insertAdjacentHTML('beforeend',
          '<svg class="flow" viewBox="0 0 600 14" preserveAspectRatio="none" aria-hidden="true">' +
          '<path d="M0 7Q37 0 75 7T150 7T225 7T300 7T375 7T450 7T525 7T600 7"/></svg>');
      }
    });

    var f = $('#footer');
    if (f) {
      f.innerHTML =
        '<div class="wrap">' +
        '<span><b>TenderFlow AI</b> · Simple Pump Tender Reader</span>' +
        '<span class="mono-tag">Your files are deleted automatically after reading</span>' +
        '</div>';
    }

    // Staggered scroll reveal
    var els = $$('.card,.three>div,.two>div,.step-item,.motive-box,h2');
    if (!reduce && 'IntersectionObserver' in window && els.length) {
      els.forEach(function (el, i) {
        if (!el.closest('.choreo-pin')) {
          el.classList.add('reveal');
          el.style.transitionDelay = ((i % 4) * 70) + 'ms';
        }
      });
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (e.isIntersecting) {
            e.target.classList.add('in');
            io.unobserve(e.target);
          }
        });
      }, { threshold: 0.01, rootMargin: '0px 0px 80px 0px' });
      els.forEach(function (el) {
        if (el.classList.contains('reveal')) io.observe(el);
      });
    }

    // 3D magnetic tilt + spotlight sheen on cards
    var canHover = matchMedia('(hover: hover)').matches && !reduce;
    $$('.card,.motive-box,.step-item').forEach(function (c) {
      c.addEventListener('mousemove', function (e) {
        var r = c.getBoundingClientRect();
        var x = e.clientX - r.left, y = e.clientY - r.top;
        c.style.setProperty('--mx', x + 'px');
        c.style.setProperty('--my', y + 'px');
        if (canHover && (c.classList.contains('card') && (c.closest('.two') || c.closest('.three')))) {
          var rx = ((y / r.height) - 0.5) * -6;
          var ry = ((x / r.width) - 0.5) * 6;
          c.style.transform = 'perspective(900px) translateY(-6px) rotateX(' + rx.toFixed(2) + 'deg) rotateY(' + ry.toFixed(2) + 'deg)';
        }
      });
      c.addEventListener('mouseleave', function () {
        if (c.style.transform) c.style.transform = '';
      });
    });

    // Subtle magnetic button pull
    if (canHover) {
      $$('.btn').forEach(function (b) {
        b.addEventListener('mousemove', function (e) {
          var r = b.getBoundingClientRect();
          var dx = (e.clientX - (r.left + r.width / 2)) * 0.14;
          var dy = (e.clientY - (r.top + r.height / 2)) * 0.14;
          b.style.transform = 'translate(' + dx.toFixed(1) + 'px,' + (dy - 2).toFixed(1) + 'px)';
        });
        b.addEventListener('mouseleave', function () { b.style.transform = ''; });
      });
    }

    // Index numbers (/01, /02, ...)
    $$('.two .card,.three .card').forEach(function (c, i) {
      if (!c.hasAttribute('data-idx')) {
        c.setAttribute('data-idx', '/' + String(i + 1).padStart(2, '0'));
      }
    });
  });

  return { $: $, $$: $$, esc: esc, toast: toast, api: api, me: me, countTo: countTo };
})();
