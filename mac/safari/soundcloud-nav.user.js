// ==UserScript==
// @name         music-viz: SoundCloud in-tab navigation (Safari)
// @namespace    music-viz.local
// @version      1.2
// @description  For Safari with the Userscripts extension: lets the music panel open the playing track / artist / album page in this tab without stopping playback, and tells it when an ad is playing.
// @match        https://soundcloud.com/*
// @grant        GM.xmlHttpRequest
// @grant        GM_xmlhttpRequest
// @inject-into  content
// @run-at       document-idle
// ==/UserScript==
// The same as ../../soundcloud-nav.user.js, with the request the Userscripts extension has.
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const links = {
    track:  () => $('.playbackSoundBadge__titleLink'),
    artist: () => $('.playbackSoundBadge__lightLink'),
  };
  // GET from the relay: resolves to the reply, rejects if there's none
  function get(url, timeout) {
    return new Promise((ok, no) => {
      let done = false;
      const end = (f, v) => { if (!done) { done = true; clearTimeout(t); f(v); } };
      const t = setTimeout(() => end(no, 'timeout'), timeout + 1000);
      const d = { method: 'GET', url, timeout,
        onload: (r) => end(ok, (r && r.responseText) || ''), onerror: () => end(no, 'error'), ontimeout: () => end(no, 'timeout') };
      try {
        const x = typeof GM !== 'undefined' && GM.xmlHttpRequest ? GM.xmlHttpRequest(d) : GM_xmlhttpRequest(d);
        if (x && typeof x.then === 'function') x.then((r) => end(ok, (r && r.responseText) || ''), () => end(no, 'error'));
      } catch (e) { end(no, 'error'); }
    });
  }
  // while audio ads play, SoundCloud marks its player's badge (is-adPlaying) and shows "Ad 1 of 2", in pieces
  const adPlayingSimple = () => {
    if ($('.playbackSoundBadge.is-adPlaying')) return true;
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
