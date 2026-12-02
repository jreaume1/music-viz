# music-viz

A now-playing panel for your Linux desktop: a spinning vinyl record with the album art on its label, clickable track info and controls, and a [cava](https://github.com/karlstav/cava) visualizer, all inside a [kitty](https://sw.kovidgoyal.net/kitty/) window.

![Karma Police by Radiohead, playing on Spotify](screenshots/spotify.png)

## Features

- **Any MPRIS player:** Spotify, Firefox and Chromium (YouTube, SoundCloud), Elisa, VLC and more. It follows whatever is playing.
- **Spinning record** made from the cover art. It stops when you pause.
- **Clickable everything:** title, artist, album, source, previous/play/next and the progress bar.
- **Volume slider:** click, drag or scroll. It changes the app's own volume, or the web page's with the userscript below.
- **Local files:** reads tags and embedded covers.
- **Idle screen** with buttons for Spotify, SoundCloud, YouTube, Elisa and Firefox.
- **Ad handling:** skip and seek are dimmed during ads it can recognize.

## Install (Arch)

```sh
sudo pacman -S --needed git base-devel
git clone https://github.com/jreaume1/music-viz
cd music-viz
makepkg -si
```

Recommended extras:

```sh
sudo pacman -S --needed ttf-firacode-nerd qt6-tools pipewire-pulse
```

Then start it with `music-viz`, or **Music Viz** in your app menu. It opens at 1008x490, like the screenshot; see [Customize](#customize).

The steps below are optional. Without them you still get track info, controls, the record and the visualizer.

## Browser userscripts (SoundCloud and YouTube)

They let the panel control the page's own volume on YouTube, YouTube Music and SoundCloud, and open SoundCloud track, artist and album pages without stopping the music.

1. Install Violentmonkey: [Firefox](https://addons.mozilla.org/firefox/addon/violentmonkey/) or [other browsers](https://violentmonkey.github.io/get-it/).
2. Start `music-viz` and leave it running.
3. Open each link and click **Install**:
   - <http://127.0.0.1:8974/page-volume.user.js> (volume)
   - <http://127.0.0.1:8974/soundcloud-nav.user.js> (SoundCloud links and ad detection)
4. Reload any open YouTube and SoundCloud tabs. If Violentmonkey asks whether to allow requests to `127.0.0.1`, allow it.

These links come from the panel's own relay on your computer, so they only work while it is running.

## Spicetify (Spotify)

Without it, clicking a Spotify track, artist or album opens your browser. With it, the page opens in the Spotify app and playback carries on.

1. Install Spicetify (AUR):

   ```sh
   yay -S spicetify-cli
   ```

2. Let Spicetify edit Spotify.

   **Spotify from the AUR:**

   ```sh
   sudo chmod a+wr /opt/spotify
   sudo chmod a+wr /opt/spotify/Apps -R
   ```

   **Spotify from Flatpak (system install):**

   ```sh
   SPOTIFY=/var/lib/flatpak/app/com.spotify.Client/x86_64/stable/active/files/extra/share/spotify
   spicetify config spotify_path "$SPOTIFY"
   spicetify config prefs_path "$HOME/.var/app/com.spotify.Client/config/spotify/prefs"
   sudo chmod a+wr "$SPOTIFY"
   sudo chmod a+wr -R "$SPOTIFY/Apps"
   ```

3. Open Spotify and log in once, close it, then add the extension:

   ```sh
   mkdir -p ~/.config/spicetify/Extensions
   cp /usr/share/music-viz/musicviz-nav.js ~/.config/spicetify/Extensions/
   spicetify config extensions musicviz-nav.js
   spicetify backup apply
   ```

Already use Spicetify? Run `spicetify apply` instead of `spicetify backup apply`. After a Spotify update, run `spicetify backup apply` again. See the [Spicetify docs](https://spicetify.app/docs/getting-started) for other setups.

## Customize

```sh
mkdir -p ~/.config/music-viz
cp /usr/share/music-viz/config.example ~/.config/music-viz/config
```

Edit that file, then restart `music-viz`. Package updates don't touch it.

| Setting | Default |
|---|---|
| `width`, `height` | `1008`, `490` (pixels) |
| `font`, `font_size` | `FiraCode Nerd Font`, `12` |
| `opacity` | `0.6` (0 to 1) |
| `background` | `#202020` |
| `main_color` | `#ff5ef1` (title and bars) |
| `accent_color` | `#5ef1ff` (artist and buttons) |
| `dim_color` | `#78788c` (other text) |
| `bar_colors` | six colors, bottom of the visualizer to the top |

An invalid value is reported in the terminal and the default is used.

## Pin it to the desktop

By default it opens as a normal window that you can move and resize. On KDE Plasma, pin it to a corner of your primary screen:

```sh
music-viz --pin bottom-right   # or top-left, top-right, bottom-left
music-viz --unpin
```

Pinned means fixed in place, below other windows, on all desktops, with no titlebar or taskbar entry. It uses `width` and `height` from your config; run `--pin` again after changing them. Your previous window rules are saved as `~/.config/kwinrulesrc.bak-music-viz`. If it doesn't take effect, log out and back in. For any other position, edit the rule in System Settings > Window Management > Window Rules.

On other desktops, use your window manager's own rules with the window class / app ID `pinned-music`.

## Controls

| Where | What it does |
|---|---|
| Title, artist, album, source | Click to open the page, or jump to the playing app |
| Previous, play/pause, next | Click |
| Progress bar | Click or drag to seek |
| Volume bar | Click, drag or scroll (1% per notch) |

## Troubleshooting

- **Boxes instead of icons:** install a Nerd Font, such as `ttf-firacode-nerd`.
- **Clicking a title doesn't raise the window:** that needs KDE Plasma and `qt6-tools`.
- **Nothing happens on click:** look in `~/.cache/music-viz/click.log` and `mouse.log`.
- **Visualizer is flat:** it listens to the default output, so make sure sound is playing there.
- **Spotify links open the browser:** check that the Spicetify extension is applied and `music-viz` is running.

## What's in here

| File | Purpose |
|---|---|
| `music-viz` | Reads the config, starts the relay and the kitty window |
| `pin.py` | `--pin` and `--unpin` |
| `cava-loop.sh` | Keeps the visualizer running |
| `config.example` | Settings and their defaults |
| `nowplaying.sh` | Draws the panel |
| `panel-mouse.py` | Mouse clicks, drags and scrolling |
| `musicviz-url.sh`, `focus-app.sh`, `spotify-open.sh` | Act on clicked links |
| `volume.sh` | Reads and sets volume |
| `make-record.sh`, `make-volbar.py` | Draw the record and volume bar |
| `uploader.sh` | Looks up YouTube and SoundCloud pages |
| `spotify-nav-server.py` | Relay on `127.0.0.1:8974` for the add-ons |
| `*.user.js`, `musicviz-nav.js` | Browser userscripts and Spicetify extension |

## Privacy

The relay only listens on `127.0.0.1`. To find links and covers, the panel contacts Spotify, SoundCloud and YouTube about the track that's playing. Nothing else is sent.

## License

[MIT](LICENSE)
