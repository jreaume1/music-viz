// musicviz-nav: lets the pinned music window open track/album/artist/playlist pages
// in the app (navigation only, never touches playback), and tells it which playlist is playing.
(function musicvizNav() {
  if (!window.Spicetify?.Platform?.History) { setTimeout(musicvizNav, 500); return; }
  const RELAY = "http://127.0.0.1:8974";
  const OK = /^\/((track|album|artist|playlist)\/[A-Za-z0-9]+|collection\/tracks)$/;
  const names = {};
  // [page, name] of the playlist being played from, or ["", ""]
  const playlist = async () => {
    const d = Spicetify.Player?.data;
    const uri = d?.context?.uri || d?.context_uri || "";
    if (/^spotify:(user:[^:]+:)?collection(:tracks)?$/.test(uri)) return ["/collection/tracks", "Liked Songs"];
    const id = /^spotify:(?:user:[^:]+:)?playlist:([A-Za-z0-9]+)$/.exec(uri)?.[1];
    if (!id) return ["", ""];
    if (!names[id]) {
      let n = d.context?.metadata?.context_description || d.context_metadata?.context_description;
      try { n = (await Spicetify.Platform.PlaylistAPI.getMetadata("spotify:playlist:" + id))?.name || n; } catch (e) { /* not available */ }
      if (n) names[id] = n;
    }
    return ["/playlist/" + id, names[id] || "Playlist"];
  };
  let last = "", when = 0;
  const report = async () => {
    const [path, name] = await playlist(), key = path + "\n" + name;
    if (key === last && Date.now() - when < 4000) return;
    await fetch(`${RELAY}/ctx?path=${encodeURIComponent(path)}&name=${encodeURIComponent(name)}`, { cache: "no-store" });
    last = key; when = Date.now();
  };
  const poll = async () => {
    try {
      const r = await fetch(RELAY + "/pop", { cache: "no-store" });
      const p = (await r.text()).trim();
      if (OK.test(p)) Spicetify.Platform.History.push(p);
    } catch (e) { /* relay not running */ }
    setTimeout(poll, 400);
  };
  const tell = async () => { try { await report(); } catch (e) { /* relay not running */ } setTimeout(tell, 1000); };
  poll(); tell();
})();
