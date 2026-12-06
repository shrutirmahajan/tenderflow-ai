/**
 * TenderFlow AI — 3-Act Scroll Choreography + Restored 3D Card-Wave Ribbon
 */
(function () {
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var clamp = function (v, a, b) { return Math.max(a, Math.min(b, v)); };
  var lerp = function (a, b, t) { return a + (b - a) * t; };
  var expAlpha = function (speed, dt) { return 1 - Math.exp(-speed * Math.min(dt, 0.05)); };
  var smooth = function (a, b, x) {
    var t = clamp((x - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
  };

  function setupHiDPI(canvas) {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var rect = canvas.getBoundingClientRect();
    var w = Math.max(1, Math.round(rect.width));
    var h = Math.max(1, Math.round(rect.height));
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    var ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, w: w, h: h };
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    var rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }

  /* ================================================================
     0. MULTI-FILE PACK -> COMBINED UNIFIED BRIEF + H-Q CURVE ENGINE
     ================================================================ */
  function initHeroGraph() {
    var cards = Array.from(document.querySelectorAll('#tf-hero-docs .tf-fcard'));
    var paths = [0, 1, 2, 3, 4].map(function (i) { return document.getElementById('fp' + i); });
    var orbs = [0, 1, 2, 3, 4].map(function (i) { return document.getElementById('fp-orb-' + i); });
    var mergeRing = document.getElementById('fp-merge-ring');
    var mergeNode = document.getElementById('fp-merge-node');
    var scanBeam = document.getElementById('tf-scan-beam');
    var phaseText = document.getElementById('tf-pack-phase');
    var dutyCard = document.getElementById('tf-duty-card');
    var partA = document.getElementById('tf-out-part-a');
    var partB = document.getElementById('tf-out-part-b');
    var hc1 = document.getElementById('hc1');
    var hc2 = document.getElementById('hc2');
    var hcArea = document.getElementById('hc-area');
    var gx = document.getElementById('h-gx');
    var gy = document.getElementById('h-gy');
    var dot = document.getElementById('h-dot');
    var ring = document.getElementById('h-ring');
    var subEl = document.getElementById('tf-dc-sub');
    var pillEl = document.getElementById('tf-dc-pill');
    var flowEl = document.getElementById('tf-dc-flow');
    var headEl = document.getElementById('tf-dc-head');
    var motorEl = document.getElementById('tf-dc-motor');
    if (!cards.length || !hc1 || !hc2) return;

    var FILE_META = [
      { k: 0.86, sub: 'Drawing HYD-05 · Sump elevation + head check', pill: 'JPG DRAWING', warn: false, flow: '450 m³/hr', head: '42.0 m', motor: '75 kW', color: '#2b8bc0' },
      { k: 0.88, sub: 'Annexure-B RWQ · River water SG 1.0 linked', pill: 'XLSX LAB DATA', warn: false, flow: '450 m³/hr', head: '42.8 m', motor: '75 kW', color: '#2f855a' },
      { k: 0.84, sub: 'Annex-A Site Data · 420 m MSL · 45 °C max', pill: 'SITE PDF', warn: false, flow: '450 m³/hr', head: '42.4 m', motor: '75 kW', color: '#7c6cf0' },
      { k: 1.14, sub: 'Corrigendum-01 · Due 28 Jan & motor → 75 kW', pill: 'CORRIGENDUM', warn: true, flow: '450 m³/hr', head: '42.8 m', motor: '75 kW', color: '#d9383a' },
      { k: 0.72, sub: 'NIT Vol-I + Data Sheet · 125 LPS + P-201 dosing', pill: 'BASE NIT + DS', warn: false, flow: '450 m³/hr', head: '41.0 m', motor: '55→75 kW', color: '#7c6cf0' }
    ];

    var FANNED = [
      { x: -12, y: 0, rot: -3.2 },
      { x: -6, y: 40, rot: -2.0 },
      { x: 0, y: 80, rot: -1.0 },
      { x: 5, y: 120, rot: 0.2 },
      { x: 10, y: 160, rot: 1.3 }
    ];

    var manualIdx = -1;
    var manualHoldUntil = 0;
    var curK = 0.88;
    var targetK = 0.88;
    var CYCLE_MS = 7400;
    var t0 = performance.now();

    function X(q) { return 28 + q * 245; }
    function Y(h) { return 100 - h * 0.84; }

    function selectCard(idx, userTriggered) {
      var st = FILE_META[idx] || FILE_META[4];
      targetK = st.k;
      cards.forEach(function (c, i) {
        c.classList.toggle('active', i === idx);
        c.setAttribute('aria-selected', i === idx ? 'true' : 'false');
      });
      if (subEl) subEl.textContent = st.sub;
      if (pillEl) { pillEl.textContent = st.pill; pillEl.classList.toggle('warn', st.warn); }
      if (flowEl) flowEl.textContent = st.flow;
      if (headEl) headEl.textContent = st.head;
      if (motorEl) motorEl.textContent = st.motor;
      if (userTriggered) {
        manualIdx = idx;
        manualHoldUntil = performance.now() + 4500;
      }
    }

    cards.forEach(function (c, idx) {
      c.addEventListener('click', function () { selectCard(idx, true); });
      c.addEventListener('mouseenter', function () { selectCard(idx, true); });
    });

    // Fixed pump curve + translucent fill area (kept below top label, crossing at BEP ZONE)
    var pStr = '', areaStr = '';
    for (var i = 0; i <= 40; i++) {
      var q = (i / 40) * 1.05;
      var hp = 82 - 44 * q * q;
      var px = X(q).toFixed(1);
      var py = Y(hp).toFixed(1);
      pStr += (i ? 'L' : 'M') + px + ' ' + py;
      areaStr += (i ? 'L' : 'M') + px + ' ' + py;
    }
    hc1.setAttribute('d', pStr);
    if (hcArea) hcArea.setAttribute('d', areaStr + 'L' + X(1.05).toFixed(1) + ' 100L28 100Z');

    function renderCurves(k) {
      var sStr = '';
      for (var i = 0; i <= 40; i++) {
        var q = (i / 40) * 1.05;
        var hs = 24 + 146 * k * q * q;
        if (hs <= 104) sStr += (sStr ? 'L' : 'M') + X(q).toFixed(1) + ' ' + Y(hs).toFixed(1);
      }
      hc2.setAttribute('d', sStr);
      var qi = Math.sqrt(58 / (44 + 146 * k));
      var hi = 82 - 44 * qi * qi;
      var ix = X(qi).toFixed(1);
      var iy = Y(hi).toFixed(1);
      if (dot) { dot.setAttribute('cx', ix); dot.setAttribute('cy', iy); }
      if (ring) { ring.setAttribute('cx', ix); ring.setAttribute('cy', iy); }
      if (gx) { gx.setAttribute('x1', ix); gx.setAttribute('x2', ix); gx.setAttribute('y1', iy); }
      if (gy) { gy.setAttribute('x2', ix); gy.setAttribute('y1', iy); gy.setAttribute('y2', iy); }
    }

    renderCurves(curK);
    var prev = performance.now();
    var lastAutoSub = '';

    function tick(now) {
      var dt = Math.max(0.001, (now - prev) * 0.001);
      prev = now;
      var isManual = now < manualHoldUntil && manualIdx >= 0;
      var phase = reduce ? 0.65 : (((now - t0) % CYCLE_MS) / CYCLE_MS);

      // Smooth C¹-continuous gather curve: 0 (fanned) -> 1 (merged deck) -> 0
      var combine = isManual ? 0.12 : smooth(0.28, 0.56, phase) * (1 - smooth(0.82, 1.0, phase));
      var mergePulse = smooth(0.46, 0.68, phase) * (1 - smooth(0.76, 0.94, phase));
      var scanProgress = smooth(0.02, 0.30, phase) * (1 - smooth(0.32, 0.38, phase));

      // Scan beam sweeps vertically down fanned documents in Phase 1
      if (scanBeam) {
        var showBeam = !isManual && phase < 0.35;
        scanBeam.style.opacity = showBeam ? (Math.sin(clamp(phase / 0.35, 0, 1) * Math.PI) * 0.95).toFixed(2) : '0';
        scanBeam.style.transform = 'translate3d(0,' + (lerp(4, 275, clamp(phase / 0.33, 0, 1))).toFixed(1) + 'px,0)';
      }

      var activeScanIdx = isManual ? manualIdx : (phase < 0.34 ? Math.min(4, Math.floor((phase / 0.34) * 5)) : -1);

      // Animate the 5 layered files smoothly gathering into one unified deck
      cards.forEach(function (card, idx) {
        var f = FANNED[idx];
        var breathe = reduce ? 0 : Math.sin(now * 0.0016 + idx * 0.9) * (1 - combine) * 2.5;
        var tgtX = 24 + (idx - 2) * 1.5;
        var tgtY = 82 + (idx - 2) * 5;
        var x = lerp(f.x, tgtX, combine);
        var y = lerp(f.y + breathe, tgtY, combine);
        var rot = lerp(f.rot, 0, combine);
        var sc = lerp(1, idx === 4 ? 0.96 : 0.91, combine);
        if (isManual && idx === manualIdx) {
          x -= 8;
          y -= 6;
          sc = 1.03;
        }
        card.classList.toggle('scanning', !isManual && idx === activeScanIdx);
        if (!isManual) card.classList.toggle('active', idx === 4 && phase >= 0.45);
        card.style.transform = 'translate3d(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px,0) rotate(' + rot.toFixed(2) + 'deg) scale(' + sc.toFixed(3) + ')';
        card.style.zIndex = (isManual && idx === manualIdx) ? '8' : String(idx + 1);
      });

      // Animate 5 converging conduit orbs flowing from files into ONE collector node
      var streamActive = !isManual && phase >= 0.24 && phase <= 0.66;
      paths.forEach(function (p, idx) {
        if (!p || !p.getTotalLength) return;
        var len = p.getTotalLength();
        var orb = orbs[idx];
        var lit = isManual ? (idx === manualIdx) : (streamActive || idx === activeScanIdx);
        p.classList.toggle('active', lit);

        if (orb) {
          if (streamActive) {
            var localT = clamp((phase - (0.24 + idx * 0.024)) / 0.30, 0, 1);
            var easedT = localT * localT * (3 - 2 * localT);
            var pt = p.getPointAtLength(easedT * len);
            orb.setAttribute('cx', pt.x.toFixed(1));
            orb.setAttribute('cy', pt.y.toFixed(1));
            orb.setAttribute('opacity', (localT > 0 && localT < 1 ? Math.sin(localT * Math.PI) : 0).toFixed(2));
          } else if (isManual && idx === manualIdx) {
            var mt = (now * 0.0011) % 1;
            var mpt = p.getPointAtLength(mt * len);
            orb.setAttribute('cx', mpt.x.toFixed(1));
            orb.setAttribute('cy', mpt.y.toFixed(1));
            orb.setAttribute('opacity', Math.sin(mt * Math.PI).toFixed(2));
          } else {
            orb.setAttribute('opacity', '0');
          }
        }
      });

      // Swell collector node as all 5 streams merge
      if (mergeRing) {
        mergeRing.setAttribute('r', lerp(6.5, 13.5, mergePulse).toFixed(1));
        mergeRing.setAttribute('opacity', lerp(0.25, 0.82, mergePulse).toFixed(2));
      }
      if (mergeNode) {
        mergeNode.setAttribute('r', lerp(3.4, 5.2, mergePulse).toFixed(1));
      }

      // Update unified output sheet status + glow + H-Q duty point
      if (!isManual) {
        var nextLabel, nextSub, nextPill, nextWarn = false;
        if (phase < 0.28) {
          nextLabel = '01 · SCANNING 5 FILES';
          nextSub = 'Extracting NIT, Corrigendum, RWQ, Site & Drawing';
          nextPill = 'INGESTING';
          targetK = 0.74;
        } else if (phase < 0.56) {
          nextLabel = '02 · COMBINING PACK → 1';
          nextSub = 'Resolving Annex-B links & applying Corrigendum-01';
          nextPill = 'MERGING 5→1';
          nextWarn = true;
          targetK = 1.06;
        } else {
          nextLabel = '03 · UNIFIED PART A + B';
          nextSub = '5 messy files → 1 structured SI requirement brief';
          nextPill = 'SI VERIFIED';
          targetK = 0.88;
        }
        if (nextLabel !== lastAutoSub) {
          lastAutoSub = nextLabel;
          if (phaseText) phaseText.textContent = nextLabel;
          if (subEl) subEl.textContent = nextSub;
          if (pillEl) { pillEl.textContent = nextPill; pillEl.classList.toggle('warn', nextWarn); }
          if (headEl) headEl.textContent = phase < 0.28 ? '41.0 m' : '42.8 m';
          if (motorEl) motorEl.textContent = phase < 0.28 ? '55→75 kW' : '75 kW';
        }
      }

      var synOn = mergePulse > 0.25 || isManual;
      if (dutyCard) dutyCard.classList.toggle('synthesizing', synOn);
      if (partA) partA.classList.toggle('pulse', mergePulse > 0.30);
      if (partB) partB.classList.toggle('pulse', mergePulse > 0.36);

      curK = reduce ? targetK : lerp(curK, targetK, expAlpha(7.5, dt));
      renderCurves(curK);

      if (!reduce) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  /* ================================================================
     1. 3-ACT PINNED HERO CHOREOGRAPHY (#tf-choreo)
     ================================================================ */
  function initChoreo() {
    var pin = document.getElementById('tf-choreo');
    var canvas = document.getElementById('tf-fluid-canvas');
    if (!pin || !canvas) return;

    var heroStageWrap = document.getElementById('tf-hero-stage-wrap');
    var heroStage = document.querySelector('.tf-stage');
    var board = document.getElementById('tf-board-3d');
    var prismWrap = document.querySelector('.prism-wrap');
    var prism = document.getElementById('tf-flip-prism');
    var stepLabel = document.getElementById('tf-step-num');
    var stepStatus = document.getElementById('tf-step-status');
    var scrollCue = document.getElementById('tf-scroll-cue');
    var playBtn = document.getElementById('tf-autoplay');
    var dots = Array.from(document.querySelectorAll('#tf-hud-dots button'));
    var beats = Array.from(document.querySelectorAll('.copy-beat'));
    var dropCards = Array.from(document.querySelectorAll('.glass-card'));

    var targetP = 0;
    var currentP = 0;
    var autoPlaying = false;
    var autoElapsed = 0;
    var AUTO_DURATION = 7.6;
    var mx = 0, my = 0;
    var smx = 0, smy = 0;
    var inView = true;

    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) {
        inView = entries[0].isIntersecting;
      }, { threshold: 0.01 }).observe(pin);
    }

    // Subtle 3D tilt on Hero Tender-to-Duty-Curve stage
    if (heroStage && !reduce && matchMedia('(hover: hover)').matches) {
      heroStage.addEventListener('pointermove', function (e) {
        var r = heroStage.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5;
        var y = (e.clientY - r.top) / r.height - 0.5;
        heroStage.style.transform = 'perspective(1200px) rotateX(' + (-y * 5).toFixed(2) + 'deg) rotateY(' + (x * 6).toFixed(2) + 'deg)';
      });
      heroStage.addEventListener('pointerleave', function () {
        heroStage.style.transform = '';
      });
    }

    pin.addEventListener('pointermove', function (e) {
      var r = pin.getBoundingClientRect();
      mx = ((e.clientX - r.left) / r.width) * 2 - 1;
      my = clamp(((e.clientY - r.top) / window.innerHeight) * 2 - 1, -1, 1);
    });
    pin.addEventListener('pointerleave', function () { mx = 0; my = 0; });

    function setBeatTarget(idx) {
      var stops = [0.0, 0.45, 0.96];
      var rect = pin.getBoundingClientRect();
      var pinTop = window.scrollY + rect.top - 64;
      var maxScroll = Math.max(1, pin.offsetHeight - (window.innerHeight - 64));
      autoPlaying = false;
      updatePlayBtn();
      window.scrollTo({ top: Math.max(0, pinTop + stops[idx] * maxScroll), behavior: 'smooth' });
    }

    dots.forEach(function (b, idx) {
      b.addEventListener('click', function () { setBeatTarget(idx); });
    });

    function updatePlayBtn() {
      if (!playBtn) return;
      playBtn.classList.toggle('active', autoPlaying);
      playBtn.textContent = autoPlaying ? 'PAUSE SEQUENCE' : 'AUTO-PLAY';
    }

    if (playBtn) {
      playBtn.addEventListener('click', function () {
        autoPlaying = !autoPlaying;
        if (autoPlaying) {
          if (currentP > 0.92) currentP = 0;
          autoElapsed = currentP * AUTO_DURATION;
        }
        updatePlayBtn();
      });
    }

    var watchBtn = document.getElementById('tf-watch-btn');
    if (watchBtn) {
      watchBtn.addEventListener('click', function (e) {
        e.preventDefault();
        autoPlaying = true;
        if (currentP > 0.92) currentP = 0;
        autoElapsed = currentP * AUTO_DURATION;
        updatePlayBtn();
      });
    }

    function readScrollProgress() {
      if (autoPlaying || reduce) return;
      var r = pin.getBoundingClientRect();
      var stickyTop = 64;
      var span = Math.max(1, pin.offsetHeight - (window.innerHeight - stickyTop));
      targetP = clamp((stickyTop - r.top) / span, 0, 1);
    }

    window.addEventListener('scroll', readScrollProgress, { passive: true });
    window.addEventListener('resize', readScrollProgress);

    var CONVERGE_CARDS = [
      { title: 'NIT_Vol-I.pdf', sub: '125 LPS → 450 m³/hr', c1: '#5685b0', c2: '#375f85', ox: -1.1, oy: -0.9 },
      { title: 'Corrigendum_02.pdf', sub: 'Bid Due: 28 Jan 2027', c1: '#c65a5a', c2: '#923638', ox: 0.95, oy: -0.85 },
      { title: 'P-101 A/B Duty', sub: '450 m³/hr · 42.8 m', c1: '#8662c8', c2: '#563f97', ox: -0.4, oy: -1.0 },
      { title: 'Annexure_scan.pdf', sub: '180° Repaired + OCR', c1: '#a95c95', c2: '#783868', ox: 0.5, oy: 0.85 },
      { title: 'BOQ_Rev2.xlsx', sub: 'Motor conflict flagged', c1: '#449bc2', c2: '#226586', ox: -1.0, oy: 0.75 },
      { title: 'Rev0_draft.xlsx', sub: 'Superseded · Excluded', c1: '#424858', c2: '#222630', ox: 1.05, oy: 0.45 }
    ];

    function drawConvergenceCards(time, p) {
      var d = setupHiDPI(canvas);
      var ctx = d.ctx, w = d.w, h = d.h;
      ctx.clearRect(0, 0, w, h);

      // Subtle hydraulic pressure waves along lower hero backdrop during Act 1
      var waveFade = 1 - smooth(0.12, 0.28, p);
      if (waveFade > 0.01) {
        ctx.save();
        ctx.globalAlpha = waveFade;
        for (var l = 0; l < 4; l++) {
          ctx.beginPath();
          var base = h * (0.76 + l * 0.055);
          for (var x = 0; x <= w; x += 18) {
            var y = base + Math.sin(x * 0.0055 + time * (0.9 + l * 0.15) + l * 1.1) * (12 - l * 1.5);
            x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
          }
          ctx.strokeStyle = l % 2 === 0 ? 'rgba(124,108,240,0.13)' : 'rgba(43,139,192,0.11)';
          ctx.lineWidth = 1.3;
          ctx.stroke();
        }
        ctx.restore();
      }

      var convVis = smooth(0.60, 0.70, p) * (1 - smooth(0.80, 0.89, p));
      if (convVis <= 0.01) return;

      var mobile = w < 900;
      var cx = mobile ? w * 0.50 : w * 0.72;
      var cy = mobile ? h * 0.27 : h * 0.50;
      var convT = smooth(0.62, 0.84, p);
      var scale = Math.min(w, h) * (mobile ? 0.22 : 0.24);

      CONVERGE_CARDS.forEach(function (cd, i) {
        var bob = Math.sin(time * 1.4 + i) * 6;
        var startX = cx + cd.ox * scale * 1.15;
        var startY = cy + cd.oy * scale * 0.82 + bob;
        var x = lerp(startX, cx, convT);
        var y = lerp(startY, cy, convT);
        var s = lerp(1.0, 0.72, convT);
        var cw = (mobile ? 112 : 144) * s;
        var ch = (mobile ? 64 : 80) * s;

        ctx.save();
        ctx.globalAlpha = convVis * 0.94;
        ctx.translate(x, y);
        ctx.rotate(lerp((i - 2.5) * 0.09, 0, convT));
        ctx.shadowColor = 'rgba(17,18,22,0.18)';
        ctx.shadowBlur = 20;
        ctx.shadowOffsetY = 10;

        var g = ctx.createLinearGradient(-cw / 2, -ch / 2, cw / 2, ch / 2);
        g.addColorStop(0, cd.c1);
        g.addColorStop(1, cd.c2);
        ctx.fillStyle = g;
        roundRectPath(ctx, -cw / 2, -ch / 2, cw, ch, 12);
        ctx.fill();

        ctx.shadowColor = 'transparent';
        ctx.strokeStyle = 'rgba(255,255,255,0.42)';
        ctx.lineWidth = 1;
        ctx.stroke();

        ctx.fillStyle = 'rgba(255,255,255,0.96)';
        ctx.font = '700 ' + Math.round(10.5 * s) + 'px "Plus Jakarta Sans", sans-serif';
        ctx.fillText(cd.title, -cw / 2 + 12, -ch / 2 + 22);
        ctx.fillStyle = 'rgba(255,255,255,0.85)';
        ctx.font = '500 ' + Math.round(9 * s) + 'px monospace';
        ctx.fillText(cd.sub, -cw / 2 + 12, -ch / 2 + 39);
        ctx.restore();
      });
    }

    function updateDOMChoreo(p) {
      var mobile = window.innerWidth < 900;
      var act = p < 0.28 ? 0 : p < 0.64 ? 1 : 2;
      if (stepLabel) stepLabel.textContent = ['000 → 001', '001 → 002', '002 → 003'][act];
      if (stepStatus) stepStatus.textContent = ['SI DUTY EXTRACTION · LIVE', 'EXTRACTION MATRIX · PART A/B', '7 FILES → VERIFIED BRIEF'][act];
      dots.forEach(function (d, idx) { d.classList.toggle('on', idx === act); });
      if (scrollCue) scrollCue.style.opacity = (1 - smooth(0.82, 0.96, p)).toFixed(2);

      beats.forEach(function (b, idx) { b.classList.toggle('on', idx === act); });

      // Act 1 clean Tender-to-Duty-Curve stage fades cleanly out into Act 2
      if (heroStageWrap) {
        var hOut = smooth(0.14, 0.30, p);
        var hOp = 1 - hOut;
        heroStageWrap.style.opacity = hOp.toFixed(3);
        heroStageWrap.style.pointerEvents = hOp > 0.2 ? 'auto' : 'none';
        heroStageWrap.style.transform = mobile
          ? 'translateX(-50%) scale(' + lerp(1, 0.9, hOut).toFixed(3) + ')'
          : 'translateY(-50%) scale(' + lerp(1, 0.9, hOut).toFixed(3) + ')';
      }

      // Act 2: Isometric 3D Extraction Matrix
      if (board) {
        var enter = smooth(0.20, 0.36, p);
        var exit = 1 - smooth(0.58, 0.70, p);
        var bOp = enter * exit;
        var shiftX = mobile ? 0 : Math.min(220, window.innerWidth * 0.155);
        var shiftY = mobile ? lerp(-80, -108, enter) : 0;
        var rx = lerp(26, 11, enter) + smy * -3.5;
        var ry = lerp(-18, -14, enter) + smx * 4.5;
        var rz = lerp(4, -1.2, enter);
        var sc = lerp(0.80, mobile ? 0.78 : 0.94, enter);

        board.style.opacity = bOp.toFixed(3);
        board.style.transform =
          'translate3d(' + shiftX.toFixed(1) + 'px,' + shiftY.toFixed(1) + 'px,0) ' +
          'scale(' + sc.toFixed(3) + ') ' +
          'rotateX(' + rx.toFixed(2) + 'deg) rotateY(' + ry.toFixed(2) + 'deg) rotateZ(' + rz.toFixed(2) + 'deg)';

        dropCards.forEach(function (card, i) {
          var cT = smooth(0.24 + i * 0.025, 0.39 + i * 0.025, p);
          card.style.opacity = cT.toFixed(3);
          card.style.transform = 'translate3d(0,' + lerp(-28, 0, cT).toFixed(1) + 'px,' + lerp(75, 0, cT).toFixed(1) + 'px)';
        });
      }

      // Act 3: 3D Brief Prism
      if (prism && prismWrap) {
        var pIn = smooth(0.62, 0.74, p);
        var pRot = smooth(0.68, 0.85, p);
        prismWrap.style.opacity = pIn.toFixed(3);
        prism.style.transform =
          'scale(' + lerp(0.86, 1.0, pIn).toFixed(3) + ') ' +
          'rotateY(' + (180 * pRot + smx * 7).toFixed(1) + 'deg) ' +
          'rotateX(' + (8 * (1 - pRot) - smy * 5).toFixed(1) + 'deg)';
      }
    }

    var t0 = performance.now();
    var prevNow = t0;
    readScrollProgress();

    function frame(now) {
      var dt = Math.max(0.001, (now - prevNow) * 0.001);
      prevNow = now;
      var time = Math.max(0, (now - t0) * 0.001);

      if (inView) {
        if (autoPlaying && !reduce) {
          autoElapsed += dt;
          var u = clamp(autoElapsed / AUTO_DURATION, 0, 1);
          targetP = u < 0.5
            ? 0.45 * (1 - Math.cos(Math.PI * (u * 2))) * 0.5
            : 0.45 + 0.53 * (1 - Math.cos(Math.PI * ((u - 0.5) * 2))) * 0.5;
          if (u >= 1) { targetP = 0.98; autoPlaying = false; updatePlayBtn(); }
        }
        currentP = reduce ? 0 : lerp(currentP, targetP, expAlpha(10.5, dt));
        smx = lerp(smx, mx, expAlpha(8.0, dt));
        smy = lerp(smy, my, expAlpha(8.0, dt));

        drawConvergenceCards(time, currentP);
        updateDOMChoreo(currentP);
      }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  /* ================================================================
     2. RESTORED 3D UNDULATING CARD-WAVE RIBBON (#tf-wave-canvas)
     ================================================================ */
  function initWaveCTA() {
    var canvas = document.getElementById('tf-wave-canvas');
    if (!canvas) return;

    var inView = false;
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) {
        inView = entries[0].isIntersecting;
      }, { threshold: 0.01 }).observe(canvas);
    } else {
      inView = true;
    }

    var mouseX = 0, smoothMouseX = 0, hoverTarget = 0, hoverAmt = 0;
    canvas.addEventListener('pointermove', function (e) {
      var r = canvas.getBoundingClientRect();
      mouseX = ((e.clientX - r.left) / r.width) * 2 - 1;
      hoverTarget = 1;
    });
    canvas.addEventListener('pointerleave', function () { hoverTarget = 0; });

    var PALETTE = [
      [84, 132, 174],
      [123, 95, 209],
      [156, 86, 152],
      [194, 84, 93]
    ];
    var SPEC_TAGS = ['P-101', '450 m³/h', '42.8 m', '75 kW', 'CORR-02', 'NIT-I', 'BOQ', 'SI UNIT', 'MOC', 'EMD', 'NPSH', 'XLSX'];
    var COUNT = 46;
    var prevNow = performance.now();

    function render(now) {
      var dt = Math.max(0.001, (now - prevNow) * 0.001);
      prevNow = now;

      if (inView) {
        smoothMouseX = lerp(smoothMouseX, mouseX, expAlpha(8.5, dt));
        hoverAmt = lerp(hoverAmt, hoverTarget, expAlpha(6.0, dt));

        var time = reduce ? 0.6 : Math.max(0, now * 0.001);
        var d = setupHiDPI(canvas);
        var ctx = d.ctx, w = d.w, h = d.h;
        ctx.clearRect(0, 0, w, h);

        var cy = h * 0.45;
        ctx.strokeStyle = 'rgba(17,18,22,0.16)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(0, cy);
        ctx.lineTo(w, cy);
        ctx.stroke();

        ctx.fillStyle = 'rgba(17,18,22,0.50)';
        ctx.font = '600 9.5px monospace';
        var tickTop = Math.round(h * 0.875);
        for (var k = 1; k <= 12; k++) {
          var tx = (k / 13) * w;
          ctx.beginPath(); ctx.moveTo(tx, tickTop); ctx.lineTo(tx, tickTop + 7); ctx.stroke();
          ctx.fillText(String(k).padStart(2, '0'), tx - 6, tickTop + 20);
        }

        var cards = [];
        for (var i = 0; i < COUNT; i++) {
          var u = (i / (COUNT - 1)) * 2 - 1;
          var phase = u * 3.4 - time * 0.82;
          var hoverBump = Math.exp(-Math.pow((u - smoothMouseX) * 3.8, 2)) * 0.55 * hoverAmt;
          var waveY = Math.sin(phase) * (h * 0.13) - hoverBump * 20;
          var waveZ = Math.cos(phase) * 0.9 + hoverBump * 0.35;
          var twist = Math.sin(u * 2.2 - time * 0.72) * 0.85;
          var roll = Math.cos(phase) * 0.15;

          var colIdx = i % PALETTE.length;
          var base = PALETTE[colIdx];
          var next = PALETTE[(colIdx + 1) % PALETTE.length];
          var blend = (Math.sin(u * 2 + time * 0.35) + 1) * 0.5;

          cards.push({
            u: u,
            tag: SPEC_TAGS[i % SPEC_TAGS.length],
            x: (w * 0.5) + u * (w * 0.52),
            y: cy + waveY,
            z: waveZ,
            twist: twist,
            roll: roll,
            rgb: [
              Math.round(lerp(base[0], next[0], blend * 0.35)),
              Math.round(lerp(base[1], next[1], blend * 0.35)),
              Math.round(lerp(base[2], next[2], blend * 0.35))
            ]
          });
        }

        cards.sort(function (a, b) { return a.z - b.z; });

        var baseW = clamp(w / 17, 42, 74);
        var baseH = clamp(h * 0.47, 108, 158);

        cards.forEach(function (c) {
          var persp = 1 + c.z * 0.15;
          var faceScale = Math.abs(Math.cos(c.twist));
          var cw = Math.max(12, baseW * faceScale * persp + 9);
          var ch = baseH * persp;
          var light = clamp(0.64 + Math.cos(c.twist) * 0.24 + c.z * 0.13, 0.35, 1.12);

          var r = clamp(Math.round(c.rgb[0] * light), 0, 255);
          var g = clamp(Math.round(c.rgb[1] * light), 0, 255);
          var b = clamp(Math.round(c.rgb[2] * light), 0, 255);

          ctx.save();
          ctx.translate(c.x, c.y);
          ctx.rotate(c.roll);

          ctx.shadowColor = 'rgba(17,18,22,0.18)';
          ctx.shadowBlur = 15;
          ctx.shadowOffsetY = 8;

          var grad = ctx.createLinearGradient(-cw / 2, -ch / 2, cw / 2, ch / 2);
          grad.addColorStop(0, 'rgb(' + clamp(r + 24, 0, 255) + ',' + clamp(g + 24, 0, 255) + ',' + clamp(b + 24, 0, 255) + ')');
          grad.addColorStop(1, 'rgb(' + clamp(r - 22, 0, 255) + ',' + clamp(g - 22, 0, 255) + ',' + clamp(b - 22, 0, 255) + ')');
          ctx.fillStyle = grad;
          roundRectPath(ctx, -cw / 2, -ch / 2, cw, ch, 8);
          ctx.fill();

          ctx.shadowColor = 'transparent';
          ctx.strokeStyle = 'rgba(255,255,255,0.36)';
          ctx.lineWidth = 0.85;
          ctx.stroke();

          ctx.fillStyle = 'rgba(255,255,255,0.16)';
          roundRectPath(ctx, -cw / 2 + 2, -ch / 2 + 2, cw * 0.28, ch - 4, 4);
          ctx.fill();

          if (cw > 40) {
            ctx.save();
            roundRectPath(ctx, -cw / 2 + 2, -ch / 2 + 2, cw - 4, ch - 4, 6);
            ctx.clip();
            var txtAlpha = clamp((cw - 40) / 24, 0, 0.92);
            ctx.fillStyle = 'rgba(255,255,255,' + (txtAlpha * 0.35).toFixed(2) + ')';
            roundRectPath(ctx, -cw / 2 + 6, -ch / 2 + 10, cw - 12, 3, 1.5);
            ctx.fill();
            ctx.fillStyle = 'rgba(255,255,255,' + txtAlpha.toFixed(2) + ')';
            ctx.font = '700 8.5px monospace';
            ctx.fillText(c.tag, -cw / 2 + 7, -ch / 2 + 28);
            ctx.fillStyle = 'rgba(255,255,255,' + (txtAlpha * 0.25).toFixed(2) + ')';
            roundRectPath(ctx, -cw / 2 + 7, -ch / 2 + 38, cw * 0.55, 4, 2);
            ctx.fill();
            roundRectPath(ctx, -cw / 2 + 7, -ch / 2 + 46, cw * 0.40, 4, 2);
            ctx.fill();
            ctx.restore();
          }

          ctx.restore();
        });
      }
      requestAnimationFrame(render);
    }
    requestAnimationFrame(render);
  }

  /* ================================================================
     3. AMBIENT BLUEPRINT WAVES (.phead-canvas & .auth-bg-canvas)
     ================================================================ */
  function initAmbientCanvases() {
    var heads = Array.from(document.querySelectorAll('.phead'));
    heads.forEach(function (hEl) {
      if (hEl.querySelector('.phead-canvas')) return;
      var cv = document.createElement('canvas');
      cv.className = 'phead-canvas';
      cv.setAttribute('aria-hidden', 'true');
      hEl.prepend(cv);
    });

    var canvases = Array.from(document.querySelectorAll('.phead-canvas, .auth-bg-canvas'));
    if (!canvases.length) return;

    function tick(now) {
      var t = reduce ? 0 : Math.max(0, now * 0.00075);
      canvases.forEach(function (cv) {
        var d = setupHiDPI(cv);
        var ctx = d.ctx, w = d.w, h = d.h;
        ctx.clearRect(0, 0, w, h);
        for (var line = 0; line < 5; line++) {
          ctx.beginPath();
          var yBase = h * (0.28 + line * 0.14);
          for (var x = 0; x <= w; x += 14) {
            var u = x / w;
            var y = yBase + Math.sin(u * 5.6 + t + line * 0.7) * 14 + Math.cos(u * 2.8 - t * 0.65) * 8;
            x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
          }
          ctx.strokeStyle = line % 2 === 0 ? 'rgba(124,108,240,0.16)' : 'rgba(43,139,192,0.14)';
          ctx.lineWidth = 1.25;
          ctx.stroke();
        }
        var rx = w * 0.88, ry = h * 0.50;
        ctx.strokeStyle = 'rgba(17,18,22,0.18)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(rx - 10, ry); ctx.lineTo(rx + 10, ry);
        ctx.moveTo(rx, ry - 10); ctx.lineTo(rx, ry + 10);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(rx, ry, 28 + Math.sin(t * 2) * 4, 0, Math.PI * 2);
        ctx.stroke();
      });
      if (!reduce) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  /* ================================================================
     4. KINETIC MARQUEE VELOCITY BOOST
     ================================================================ */
  function initMarqueeBoost() {
    var band = document.querySelector('.band');
    var track = document.querySelector('.band-track');
    if (!band || !track || reduce) return;
    var lastY = window.scrollY;
    var skew = 0;
    var prevNow = performance.now();
    window.addEventListener('scroll', function () {
      var dy = window.scrollY - lastY;
      lastY = window.scrollY;
      skew = clamp(dy * 0.12, -4.5, 4.5);
    }, { passive: true });
    function loop(now) {
      var dt = Math.max(0.001, (now - prevNow) * 0.001);
      prevNow = now;
      skew = lerp(skew, 0, expAlpha(10.0, dt));
      band.style.transform = Math.abs(skew) > 0.02 ? 'skewX(' + (-skew).toFixed(2) + 'deg)' : '';
      requestAnimationFrame(loop);
    }
    requestAnimationFrame(loop);
  }

  /* ================================================================
     5. DEMO VIDEO CHAPTER SYNC (#tf-demo-video)
     ================================================================ */
  function initDemoVideo() {
    var vid = document.getElementById('tf-demo-video');
    var chaps = Array.from(document.querySelectorAll('#tf-demo-chapters .demo-chap'));
    if (!vid || !chaps.length) return;

    function setActive(idx) {
      chaps.forEach(function (c, i) {
        c.classList.toggle('on', i === idx);
        c.setAttribute('aria-selected', i === idx ? 'true' : 'false');
      });
    }

    chaps.forEach(function (c, idx) {
      c.addEventListener('click', function () {
        var t = parseFloat(c.dataset.time || '0');
        vid.currentTime = t;
        setActive(idx);
        var p = vid.play();
        if (p && p.catch) p.catch(function () {});
      });
    });

    vid.addEventListener('timeupdate', function () {
      var cur = vid.currentTime || 0;
      var active = 0;
      chaps.forEach(function (c, idx) {
        if (cur >= parseFloat(c.dataset.time || '0') - 0.15) active = idx;
      });
      setActive(active);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initHeroGraph();
    initChoreo();
    initWaveCTA();
    initAmbientCanvases();
    initMarqueeBoost();
    initDemoVideo();
  });
})();
