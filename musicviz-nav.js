// musicviz-nav: lets the pinned music window open track/album/artist pages
// in the app (navigation only, never touches playback).
(function musicvizNav() {
  if (!window.Spicetify?.Platform?.History) { setTimeout(musicvizNav, 500); return; }
  const OK = /^\/(track|album|artist)\/[A-Za-z0-9]+$/;
  const poll = async () => {
    try {
      const r = await fetch("http://127.0.0.1:8974/pop", { cache: "no-store" });
      const p = (await r.text()).trim();
      if (OK.test(p)) Spicetify.Platform.History.push(p);
    } catch (e) { /* relay not running */ }
    setTimeout(poll, 400);
  };
  poll();
})();
