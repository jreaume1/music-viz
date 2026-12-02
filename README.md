# music-viz
Now-playing panel (spinning record, clickable controls, volume) above a cava visualizer, in kitty.
Works with any MPRIS player. Built on KDE Plasma; elsewhere, clicking a title won't raise the app window.

Install on Arch: `git clone https://github.com/jreaume1/music-viz && cd music-viz && makepkg -si`

Run: `music-viz` (make the window about 1008x490 to match the original).

Optional, for in-app links and page volume:
- Browsers: install Violentmonkey, then, with music-viz running, open
  http://127.0.0.1:8974/soundcloud-nav.user.js and http://127.0.0.1:8974/page-volume.user.js
- Spotify: add /usr/share/music-viz/musicviz-nav.js as a Spicetify extension.

To pin it on Plasma: add a KWin window rule for window class `pinned-music`
(position, size, keep below, no titlebar, skip taskbar).

It looks up track/artist links on Spotify, SoundCloud and YouTube over the internet.

MIT licensed.
