// ==UserScript==
// @name         music-viz: SoundCloud in-tab navigation
// @namespace    music-viz.local
// @version      1.2
// @description  Lets the pinned music panel open the playing track / artist / album page in this tab without stopping playback, and tells it when an ad is playing.
// @match        https://soundcloud.com/*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @run-at       document-idle
// ==/UserScript==
(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const links = {
    track:  () => $('.playbackSoundBadge__titleLink'),
    artist: () => $('.playbackSoundBadge__lightLink'),
  };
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
    GM_xmlhttpRequest({
      method: 'GET', url: 'http://127.0.0.1:8974/pop?ch=sc&ad=' + (ad ? 1 : 0), timeout: 2000,
      onload: (r) => {
        const cmd = (r.responseText || '').trim();
        if (cmd.startsWith('go:/')) go(cmd.slice(3));
        else { const a = links[cmd] && links[cmd](); if (a) a.click(); }
        setTimeout(poll, 400);
      },
      onerror: () => setTimeout(poll, 3000),
      ontimeout: () => setTimeout(poll, 3000),
    });
  }
  poll();
})();
