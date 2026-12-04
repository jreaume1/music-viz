// ==UserScript==
// @name         music-viz
// @namespace    music-viz.local
// @version      2.3
// @description  Connects the music-viz panel to YouTube, YouTube Music and SoundCloud: its volume bar becomes the page's own volume, SoundCloud pages it links to open in the playing tab without stopping the music, and it shows how far a YouTube video or SoundCloud song is, the playlist you play from and when a SoundCloud ad plays. Idle until something plays; only talks to this computer.
// @match        https://www.youtube.com/*
// @match        https://music.youtube.com/*
// @match        https://soundcloud.com/*
// @grant        GM_xmlhttpRequest
// @grant        unsafeWindow
// @grant        window.focus
// @connect      127.0.0.1
// @run-at       document-start
// ==/UserScript==
// One script for what were two (1.x): "page volume" and "SoundCloud in-tab navigation". Remove those if you have them.
(function () {
  'use strict';
  const W = unsafeWindow, here = location.hostname, $ = (s) => document.querySelector(s);
  if (!here) return;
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
  // players that are never put into the page (new Audio()) only show up when they are started
  const proto = W.HTMLMediaElement.prototype, play = proto.play;
  const hook = function () { try { saw(this); } catch (e) {} return play.apply(this, arguments); };
  proto.play = typeof exportFunction === 'function' ? exportFunction(hook, W) : hook;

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
  // sites whose own volume control is not simply the player element's volume
  const sites = [
    [/(^|\.)youtube(-nocookie)?\.com$/, () => {
      const all = [...document.querySelectorAll('#movie_player, #shorts-player')].map((e) => e.wrappedJSObject || e).filter((p) => p.getVolume);
      const p = all.find((x) => x.getPlayerState && x.getPlayerState() === 1) || all[0];
      return p && { get: () => [p.getVolume(), p.isMuted()], set: (v) => { p.setVolume(v); if (v && p.isMuted()) p.unMute(); } };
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
  function control() {
    for (const [host, find] of sites) if (host.test(here)) { const c = find(); if (c) return c; }
    const el = active();
    return el && { get: () => [el.volume * 100, el.muted], set: (v) => { el.volume = v / 100; if (v) el.muted = false; } };
  }

  // the playlist being played from: [path of the set (SoundCloud) or list id (YouTube), name if the page shows it]
  function playlist() {
    if (/(^|\.)soundcloud\.com$/.test(here)) {       // the song's link in the player says so
      const a = $('a.playbackSoundBadge__titleLink'), q = a ? new URL(a.href).searchParams : null;
      const set = q && q.get('in'), own = q && q.get('in_system_playlist');
      return [set ? '/' + set : own ? '/discover/sets/' + own : '', ''];
    }
    if (/(^|\.)youtube\.com$/.test(here)) {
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
  // how far the song is (Firefox doesn't always tell YouTube's, never SoundCloud's): [seconds, length, id]
  function time() {
    if (/(^|\.)soundcloud\.com$/.test(here)) {       // the song in the player bar: its link is its id
      if (scAd()) return null;                       // (the time of the ad, then)
      const a = clock($('.playbackTimeline__timePassed')), b = clock($('.playbackTimeline__duration'));
      const link = $('a.playbackSoundBadge__titleLink');
      if (!a || !b || !link) return null;
      const d = b[0] ? a[1] + b[1] : b[1];          // (clicked, it shows what's left of the song)
      return d > 0 ? [a[1], d, new URL(link.href).pathname] : null;
    }
    if (!/(^|\.)youtube\.com$/.test(here) || $('.ad-showing')) return null;
    const p = $('#movie_player'), w = p && (p.wrappedJSObject || p), el = p && p.querySelector('video');
    const v = w && w.getVideoData && w.getVideoData().video_id;
    return el && v && isFinite(el.duration) && el.duration > 0 ? [el.currentTime, el.duration, v] : null;
  }
  let told = '', toldAt = 0;
  function tell() {                                  // on its own, so that it can't get in the way of the volume
    let f = ['', '']; try { f = playlist(); } catch (e) {}
    const s = f.join('\n');
    if (s === told && Date.now() - toldAt < 5000) return;
    told = s; toldAt = Date.now();
    GM_xmlhttpRequest({
      method: 'GET', timeout: 2000, headers: { 'X-Music-Viz': '1' },
      url: `http://127.0.0.1:8974/src?id=${id}&from=${encodeURIComponent(f[0])}&fname=${encodeURIComponent(f[1])}`,
      onerror: () => {}, ontimeout: () => {},
    });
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
    GM_xmlhttpRequest({
      method: 'GET', timeout: 2000,
      url: `http://127.0.0.1:8974/page?id=${id}&host=${here}&top=${top}&vol=${v}&muted=${muted ? 1 : 0}&playing=${playing ? 1 : 0}&f=1&w=0${at}`,
      onload: () => { if (!listening) { listening = true; listen(); } if (window === window.top) tell(); setTimeout(poll, playing ? 400 : 1000); },
      onerror: () => setTimeout(poll, 5000),
      ontimeout: () => setTimeout(poll, 5000),
    });
  }
  // the relay answers as soon as the panel changes the volume, so scrolling there moves the slider here smoothly
  let listening = false;
  function listen() {
    GM_xmlhttpRequest({
      method: 'GET', timeout: 10000, url: `http://127.0.0.1:8974/want?id=${id}`,
      onload: (r) => {
        const said = (r.responseText || '').trim(), m = /^vol:(\d{1,3})$/.exec(said);
        if (said === 'focus') try { window.focus(); } catch (e) {}      // (the grant makes it switch to this tab)
        if (m) try { const c = control(); if (c) c.set(Math.min(100, +m[1])); } catch (e) {}
        if (m || said === 'focus') listen(); else setTimeout(listen, 300);
      },
      onerror: () => setTimeout(listen, 3000),
      ontimeout: () => setTimeout(listen, 1000),
    });
  }
  // SoundCloud: the panel's links open in this tab, the way SoundCloud's own links do, so the music keeps playing;
  // and it says when an ad plays (it waits for the player bar, which comes after the page has loaded)
  if (/(^|\.)soundcloud\.com$/.test(here) && window === window.top) (function () {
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
      toTop(a); a.click(); a.remove();
    }
    // a link to the page that's already open changes nothing there: to its top instead. At once, not smoothly (a tab
    // still in the background doesn't animate), and again after SoundCloud has handled the click
    function toTop(a) {
      const bare = (p) => decodeURI(p).replace(/\/+$/, '').toLowerCase();
      if (bare(a.pathname) !== bare(location.pathname)) return;
      const up = () => { document.documentElement.scrollTop = 0; document.body.scrollTop = 0; };
      for (const ms of [0, 300, 1000]) setTimeout(up, ms);
    }
    function poll() {
      if (!$('.playbackSoundBadge') || !links.track()) return setTimeout(poll, 1000);
      let ad = false; try { ad = adPlayingSimple(); } catch (e) {}
      GM_xmlhttpRequest({
        method: 'GET', url: 'http://127.0.0.1:8974/pop?ch=sc&ad=' + (ad ? 1 : 0), timeout: 2000,
        onload: (r) => {
          const cmd = (r.responseText || '').trim();
          if (cmd.startsWith('go:/')) go(cmd.slice(3));
          else { const a = links[cmd] && links[cmd](); if (a) { toTop(a); a.click(); } }
          setTimeout(poll, 400);
        },
        onerror: () => setTimeout(poll, 3000),
        ontimeout: () => setTimeout(poll, 3000),
      });
    }
    poll();
  })();
  // SoundCloud's player may already be running by the time this script is
  if (/(^|\.)soundcloud\.com$/.test(here)) setInterval(() => { if (!started && scPlaying()) { started = true; poll(); } }, 1000);
})();
