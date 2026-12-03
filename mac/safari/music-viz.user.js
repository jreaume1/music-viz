// ==UserScript==
// @name         music-viz (Safari)
// @namespace    music-viz.local
// @version      2.1
// @description  For Safari with the Userscripts extension. Connects the music-viz panel to YouTube, YouTube Music and SoundCloud: its volume bar becomes the page's own volume, SoundCloud pages it links to open in the playing tab without stopping the music, and it shows how far a YouTube video or SoundCloud song is, the playlist you play from and when a SoundCloud ad plays. Idle until something plays; only talks to this computer.
// @match        https://www.youtube.com/*
// @match        https://music.youtube.com/*
// @match        https://soundcloud.com/*
// @grant        GM.xmlHttpRequest
// @grant        GM_xmlhttpRequest
// @inject-into  content
// @run-at       document-start
// ==/UserScript==
// The same as ../../music-viz.user.js, for Safari, where the script can't reach into the page (no unsafeWindow):
// YouTube's player is asked through a little script put into the page, and without it, its slider and video are read.
// One script for what were two (1.x): "page volume (Safari)" and "SoundCloud in-tab navigation (Safari)". Remove those.
(function () {
  'use strict';
  const here = location.hostname, $ = (s) => document.querySelector(s);
  if (!here) return;
  const YT = /(^|\.)youtube\.com$/.test(here), SC = /(^|\.)soundcloud\.com$/.test(here);

  // GET from the relay: resolves to the reply, rejects with 'timeout' or 'error'
  function get(url, timeout, headers) {
    return new Promise((ok, no) => {
      let done = false;
      const end = (f, v) => { if (!done) { done = true; clearTimeout(t); f(v); } };
      const t = setTimeout(() => end(no, 'timeout'), timeout + 1000);
      const d = { method: 'GET', url, timeout, headers: headers || {},
        onload: (r) => end(ok, (r && r.responseText) || ''), onerror: () => end(no, 'error'), ontimeout: () => end(no, 'timeout') };
      try {
        const x = typeof GM !== 'undefined' && GM.xmlHttpRequest ? GM.xmlHttpRequest(d) : GM_xmlhttpRequest(d);
        if (x && typeof x.then === 'function') x.then((r) => end(ok, (r && r.responseText) || ''), () => end(no, 'error'));
      } catch (e) { end(no, 'error'); }
    });
  }

  const media = [];                                  // players seen in this page, latest started last
  let started = false;
  function saw(el) {
    const i = media.indexOf(el);
    if (i >= 0) media.splice(i, 1);
    media.push(el);
    if (media.length > 8) media.shift();
    if (!started) { started = true; poll(); }
  }
  const isMedia = (el) => !!el && typeof el.play === 'function' && typeof el.volume === 'number';
  for (const ev of ['play', 'playing']) addEventListener(ev, (e) => { if (isMedia(e.target)) saw(e.target); }, true);
  addEventListener('timeupdate', (e) => { if (isMedia(e.target) && !media.includes(e.target)) saw(e.target); }, true);

  const on = (el) => !el.paused && !el.ended;
  function active() {
    const now = media.filter(on).reverse();
    return now.find((el) => !el.muted && el.volume) || now[0] || media[media.length - 1];
  }
  const scPlaying = () => { const b = $('.playControls__play'); return !!b && /(^|\s)(playing|sc-button-pause)(\s|$)/.test(b.className); };
  // while an audio ad plays, SoundCloud opens its ad panel above the player, with "Ad" and a Skip button ("Ad 1 of 2"
  // only when there are more); after it, that panel can stay a while with a banner and Dismiss instead: that's no ad.
  // It also marks the player's badge (is-adPlaying), though not always
  const scAd = () => !!($('.playControlsPanel.is-active .playControlsPanel__skipButton') || $('.playbackSoundBadge.is-adPlaying'));

  // YouTube's player, in the page: it answers on <html data-musicviz-yt>, to what's asked on data-musicviz-ask
  const PAGE = '(' + function () {
    const d = document.documentElement;
    const player = () => {
      const all = [...document.querySelectorAll('#movie_player, #shorts-player')].filter((p) => p.getVolume);
      return all.find((x) => x.getPlayerState && x.getPlayerState() === 1) || all[0];
    };
    document.addEventListener('musicviz-ask', () => {
      let out = '';
      try {
        const said = d.getAttribute('data-musicviz-ask') || '', p = player();
        const m = /^vol:(\d{1,3})$/.exec(said), k = /^seek:(\d{1,9})$/.exec(said);
        if (p) {
          if (m) { p.setVolume(+m[1]); if (+m[1] && p.isMuted()) p.unMute(); }
          if (k && p.seekTo) p.seekTo(+k[1] / 1000, true);
          const v = p.getVideoData && p.getVideoData();
          out = JSON.stringify({ vol: p.getVolume(), muted: p.isMuted(), id: (v && v.video_id) || '' });
        }
      } catch (e) {}
      d.setAttribute('data-musicviz-yt', out);
    });
    d.setAttribute('data-musicviz-page', '1');
  } + ')();';
  let tried = false;
  function inject() {                                // with the page's nonce and a Trusted Types policy: YouTube asks for both
    const n = $('script[nonce]');
    if (tried || !n) return;
    tried = true;
    try {
      const s = document.createElement('script');
      const nonce = n.nonce || n.getAttribute('nonce') || '';
      s.setAttribute('nonce', nonce); s.nonce = nonce;
      let code = PAGE;
      if (window.trustedTypes && trustedTypes.createPolicy) code = trustedTypes.createPolicy('music-viz', { createScript: (x) => x }).createScript(PAGE);
      s.textContent = code;
      (document.head || document.documentElement).appendChild(s); s.remove();
    } catch (e) {}
  }
  function ask(what) {                               // YouTube's player's {vol, muted, id}, or null without the page's script
    if (YT) inject();
    const d = document.documentElement;
    if (d.getAttribute('data-musicviz-page') !== '1') return null;
    d.setAttribute('data-musicviz-ask', what); d.removeAttribute('data-musicviz-yt');
    document.dispatchEvent(new Event('musicviz-ask'));
    try { return JSON.parse(d.getAttribute('data-musicviz-yt') || 'null'); } catch (e) { return null; }
  }
  const ytVideo = () => $('#movie_player video') || $('#shorts-player video');

  // sites whose own volume control is not simply the player element's volume
  const sites = [
    [/(^|\.)youtube(-nocookie)?\.com$/, () => {
      if (ask('get')) return { get: () => { const s = ask('get') || {}; return [s.vol, s.muted]; }, set: (v) => ask('vol:' + v) };
      const el = ytVideo(), bar = $('.ytp-volume-panel');      // without it: the slider says what it's at
      return el && { get: () => [bar && bar.getAttribute('aria-valuenow') !== null ? +bar.getAttribute('aria-valuenow') : el.volume * 100, el.muted],
        set: (v) => { el.volume = v / 100; if (v) el.muted = false; } };
    }],
    [/(^|\.)soundcloud\.com$/, () => {
      const w = $('.volume__sliderWrapper'), bg = $('.volume__sliderBackground'), box = $('.volume');
      return w && bg && box && {
        get: () => [w.getAttribute('aria-valuenow') * 100, box.classList.contains('muted')],
        set: (v) => {                                // a drag on the slider (whole pixels: exact to 1%)
          box.classList.add('expanded', 'hover');
          const r = bg.getBoundingClientRect(), at = { bubbles: true, cancelable: true, button: 0,
            clientX: Math.round(r.left + r.width / 2), clientY: Math.round(r.bottom - r.height * v / 100 + 4) };
          w.dispatchEvent(new MouseEvent('mousedown', { ...at, buttons: 1 }));
          document.dispatchEvent(new MouseEvent('mousemove', { ...at, buttons: 1 }));
          document.dispatchEvent(new MouseEvent('mouseup', { ...at, buttons: 0 }));
          box.classList.remove('expanded', 'hover');
        } };
    }],
  ];
  // (YouTube seeks with its player's seekTo, in the page: see PAGE)
  // SoundCloud: seeks with its own progress bar, a click where ms of len falls. Seeking its audio itself (as macOS does)
  // goes behind its player's back: the sound stops and lags behind, while the page carries on
  function scSeek(ms, len) {
    const bar = $('.playbackTimeline__progressWrapper');
    if (!bar) return;
    if (!(len > 0)) {                                // the length the page shows, as m:ss or h:mm:ss
      const t = $('.playbackTimeline__duration span[aria-hidden]') || $('.playbackTimeline__duration');
      len = t ? t.textContent.trim().split(':').reduce((a, x) => a * 60 + +x, 0) * 1000 : 0;
    }
    if (!(len > 0)) return;
    const r = bar.getBoundingClientRect(), part = Math.max(0, Math.min(1, ms / len));
    const at = { bubbles: true, cancelable: true, button: 0, clientX: r.left + r.width * part, clientY: r.top + r.height / 2 };
    bar.dispatchEvent(new MouseEvent('mousedown', { ...at, buttons: 1 }));
    document.dispatchEvent(new MouseEvent('mousemove', { ...at, buttons: 1 }));
    bar.dispatchEvent(new MouseEvent('mouseup', { ...at, buttons: 0 }));
    document.dispatchEvent(new MouseEvent('mouseup', { ...at, buttons: 0 }));
  }

  function control() {
    for (const [host, find] of sites) if (host.test(here)) { const c = find(); if (c) return c; }
    const el = active();
    return el && { get: () => [el.volume * 100, el.muted], set: (v) => { el.volume = v / 100; if (v) el.muted = false; } };
  }

  // the playlist being played from: [path of the set (SoundCloud) or list id (YouTube), name if the page shows it]
  function playlist() {
    if (SC) {                                        // the song's link in the player says so
      const a = $('a.playbackSoundBadge__titleLink'), q = a ? new URL(a.href).searchParams : null;
      const set = q && q.get('in'), own = q && q.get('in_system_playlist');
      return [set ? '/' + set : own ? '/discover/sets/' + own : '', ''];
    }
    if (YT) {
      const list = new URLSearchParams(location.search).get('list') || '';
      if (!/^[\w-]{2,64}$/.test(list)) return ['', ''];
      const bar = 'ytd-playlist-panel-renderer ', mix = list.startsWith('RD') ? `, ${bar}h3 .title` : '';   // mixes have no link
      const a = [...document.querySelectorAll(`${bar}a[href^="/playlist?list=${list}"]${mix}`)].find((e) => e.textContent.trim());
      return [list, a ? a.textContent.trim() : ''];
    }
    return ['', ''];
  }
  // m:ss or h:mm:ss at the end of an element's text, in seconds (SoundCloud's player bar; "-" for what's left)
  const clock = (el) => {
    const m = el && /(-?)(?:(\d+):)?(\d{1,2}):(\d{2})\s*$/.exec(el.textContent || '');
    return m ? [m[1] === '-', ((+(m[2] || 0)) * 60 + +m[3]) * 60 + +m[4]] : null;
  };
  // how far the song is: [seconds, length, video id (YouTube) or the song's link (SoundCloud)]
  function time() {
    if (SC) {                                        // the song in the player bar
      if (scAd()) return null;                       // (the time of the ad, then)
      const a = clock($('.playbackTimeline__timePassed')), b = clock($('.playbackTimeline__duration'));
      const link = $('a.playbackSoundBadge__titleLink');
      if (!a || !b || !link) return null;
      const d = b[0] ? a[1] + b[1] : b[1];          // (clicked, it shows what's left of the song)
      return d > 0 ? [a[1], d, new URL(link.href).pathname] : null;
    }
    if (!YT || $('.ad-showing')) return null;
    const el = ytVideo(), s = ask('get');
    const v = (s && s.id) || new URLSearchParams(location.search).get('v') || (/^\/shorts\/([\w-]{11})/.exec(location.pathname) || [])[1];
    return el && v && isFinite(el.duration) && el.duration > 0 ? [el.currentTime, el.duration, v] : null;
  }
  let told = '', toldAt = 0;
  function tell() {                                  // on its own, so that it can't get in the way of the volume
    let f = ['', '']; try { f = playlist(); } catch (e) {}
    const s = f.join('\n');
    if (s === told && Date.now() - toldAt < 5000) return;
    told = s; toldAt = Date.now();
    get(`http://127.0.0.1:8974/src?id=${id}&from=${encodeURIComponent(f[0])}&fname=${encodeURIComponent(f[1])}`, 2000, { 'X-Music-Viz': '1' }).catch(() => {});
  }

  const id = Math.random().toString(36).slice(2, 12);
  let top = '';                                      // embedded player: the site it is embedded in
  if (window !== window.top) try { top = new URL(document.referrer).hostname; } catch (e) {}
  function poll() {
    let c, v, muted, playing;
    try { c = control(); if (c) { [v, muted] = c.get(); playing = media.some(on) || scPlaying(); } } catch (e) { c = null; }
    if (!c || !isFinite(v)) return void setTimeout(poll, 1000);
    v = Math.max(0, Math.min(100, Math.round(v)));
    let t = null; try { t = time(); } catch (e) {}
    const at = t ? `&t=${Math.round(t[0] * 1000)}&d=${Math.round(t[1] * 1000)}&v=${encodeURIComponent(t[2])}` : '';
    get(`http://127.0.0.1:8974/page?id=${id}&host=${here}&top=${top}&vol=${v}&muted=${muted ? 1 : 0}&playing=${playing ? 1 : 0}&f=1&w=0${SC || YT && ask('get') ? '&s=1' : ''}${at}`, 2000).then(
      () => { if (!listening) { listening = true; listen(); } if (window === window.top) tell(); setTimeout(poll, playing ? 400 : 1000); },
      () => setTimeout(poll, 5000));
  }
  // the relay answers as soon as the panel changes the volume, so scrolling there moves the slider here smoothly
  let listening = false;
  function listen() {
    get(`http://127.0.0.1:8974/want?id=${id}`, 10000).then((r) => {
      const said = r.trim(), m = /^vol:(\d{1,3})$/.exec(said), k = /^seek:(\d{1,9}):(\d{1,9})$/.exec(said);
      if (m) try { const c = control(); if (c) c.set(Math.min(100, +m[1])); } catch (e) {}
      if (k) try { if (SC) scSeek(+k[1], +k[2]); else if (YT) ask('seek:' + k[1]); } catch (e) {}
      const skip = SC && { next: '.playControls__next', previous: '.playControls__prev' }[said];      // its own buttons: macOS doesn't always have them
      if (skip) try { const b = $(skip); if (b) b.click(); } catch (e) {}
      if (m || k || skip || said === 'focus') listen(); else setTimeout(listen, 300);      // (Safari can't switch to a tab from here)
    }, (why) => setTimeout(listen, why === 'timeout' ? 1000 : 3000));
  }
  // SoundCloud: the panel's links open in this tab, the way SoundCloud's own links do, so the music keeps playing;
  // and it says when an ad plays (it waits for the player bar, which comes after the page has loaded)
  if (SC && window === window.top) (function () {
    const links = {
      track:  () => $('.playbackSoundBadge__titleLink'),
      artist: () => $('.playbackSoundBadge__lightLink'),
    };
    const adPlayingSimple = () => {
      if (scAd()) return true;
      const c = $('.playControls');
      return !!c && /(^|\n)\s*Ad\s+\d+\s+of\s+\d+/.test(c.innerText || '');
    };
    // In-app navigation to any soundcloud.com path: a real link click, routed by SoundCloud itself
    function go(path) {
      const a = document.createElement('a');
      a.href = path; a.className = 'sc-link-primary'; a.style.display = 'none';
      ($('.playbackSoundBadge') || document.body).appendChild(a);
      a.click(); a.remove();
    }
    function poll() {
      if (!$('.playbackSoundBadge') || !links.track()) return setTimeout(poll, 1000);
      let ad = false; try { ad = adPlayingSimple(); } catch (e) {}
      get('http://127.0.0.1:8974/pop?ch=sc&ad=' + (ad ? 1 : 0), 2000).then((r) => {
        const cmd = r.trim();
        if (cmd.startsWith('go:/')) go(cmd.slice(3));
        else { const a = links[cmd] && links[cmd](); if (a) a.click(); }
        setTimeout(poll, 400);
      }, () => setTimeout(poll, 3000));
    }
    poll();
  })();
  // SoundCloud's player may already be running by the time this script is, and is never put into the page
  if (SC) setInterval(() => { if (!started && scPlaying()) { started = true; poll(); } }, 1000);
})();
