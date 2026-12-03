# music-viz

**A now-playing panel for your Linux desktop.** Your album art spins on a vinyl record, the track info and controls are clickable, and a visualizer moves along underneath: [cava](https://github.com/karlstav/cava), or one of 16 others. It all runs inside a [kitty](https://sw.kovidgoyal.net/kitty/) terminal window called **Needle Drop**.

![The panel with nothing playing](screenshots/idle.png)

## What it does

- **Follows your music.** Works with MPRIS players such as Spotify, Firefox, Chromium, Elisa and VLC, including SoundCloud and YouTube in the browser.
- **Spins a record** made from the cover art, and stops it when you pause. When the browser doesn't send a cover, it uses the one from Plasma Browser Integration, SoundCloud's artwork or the YouTube thumbnail.
- **Scratches like a turntable.** Grab the record and turn it: the song plays at the speed of your hand, forwards or backwards, and carries on from where you let go.
- **Spins back** like a DJ: the round arrow throws the record back to the start of the song.
- **Gives you controls:** previous, play/pause, next, a seek bar and a volume slider.
- **Switches visualizers** with a click. See [Visualizers](#visualizers).
- **Takes you there:** click the title, artist, album or source to open its page or jump to the app that's playing.
- **Shows the playlist** you're playing from on Spotify, SoundCloud or YouTube, with a link to it. See [Playlists](#playlists).
- **Remembers what played last.** Pausing keeps that app on the panel for 15 seconds, even if other players are paused too. Then it shows "Nothing playing".
- **Pops out** on KDE Plasma, so you can keep it above your other windows. See [Pop it out](#pop-it-out).
- **Reads local files,** including their tags and embedded covers.
- **Stays useful when nothing is playing,** with an empty record and buttons for Spotify, SoundCloud, YouTube, Elisa and Firefox. The first three switch to a tab that's already open, if they can. See [Switching to open tabs](#switching-to-open-tabs).
- **Recognizes ads** where it can, and dims skip and seek while they play.

## Screenshots

| Spotify | SoundCloud |
|---|---|
| ![Karma Police by Radiohead on Spotify](screenshots/spotify.png) | ![Jimmy Cooks by Drake feat. 21 Savage on SoundCloud](screenshots/soundcloud.png) |

| YouTube | Elisa (local FLAC file) |
|---|---|
| ![morning routine house mix pt.3 by gesus8 on YouTube](screenshots/youtube.png) | ![Unspoken Thoughts by Rad&Co in Elisa](screenshots/elisa.png) |

These show the author's desktop, with the window at 1008x550 and the bars closer to the bottom edge than the package's default. The background is the wallpaper showing through. They show an older layout. Now the text is centered in line with the buttons, with the record to its left. The progress bar runs across the panel with the time on its left and the length on its right, and the volume is right of the buttons. [Pictures of the visualizers](#pictures) show the current one.

## Compatibility

music-viz is built for **KDE Plasma on Wayland**. The panel itself should run elsewhere, but pinning it, popping it out and raising app windows need Plasma.

It was developed on one computer:

| | |
|---|---|
| **OS** | Fedora Linux 45 (KDE Plasma Desktop Edition), kernel 7.3.6 |
| **Desktop** | KDE Plasma 6.8.3 on Wayland, Qt 6.11.2, KDE Frameworks 6.32.0 |
| **Display** | One monitor, 2560x1440 at 100% scale |
| **Hardware** | Intel Core i7-12700KF, NVIDIA GeForce RTX 3060 |
| **Terminal and visualizer** | kitty 0.48.2, cava 0.10.2 |
| **Audio and media** | PipeWire 1.6.12, playerctl 2.4.1, FFmpeg 9.0.2, ImageMagick 7.1.2 |
| **Apps** | Firefox 161.0, Spotify 1.2.95 (Flatpak), Spicetify 2.46.7 |
| **Scripting** | Bash 5.3.15, Python 3.15.2 |

**Compatibility is unknown for:**

- **Older Plasma versions.** `--pin` tries to handle their window-rule format, but that hasn't been tested. Popping out needs Plasma 6.
- **Scaled displays** (anything other than 100%). `--pin` may choose the wrong position or size.
- **Multiple monitors.** `--pin` uses the primary screen, and there's no option to choose another.
- **Other desktops,** such as GNOME, Hyprland and Sway.
- **Clicking a playlist line.** Spotify, SoundCloud and YouTube playlists have all been detected while playing, but the links haven't been clicked.
- **Switching to open tabs** with the browser script or Plasma Integration. Both have only been checked with simulated tabs. Switching through the browser itself has been run once, with YouTube in Firefox.
- **Scratching on plain PulseAudio.** It was made on PipeWire, and has had its scripted checks mostly on Spotify.
- **The package's close icon, and opening apps over the fullscreen panel.** The author uses a separate version of these two. The package's haven't been run.
- **macOS.** See [Install on macOS](#install-on-macos).
- **The Arch package.** It hasn't been built or run on Arch by the author.

The panel was developed and used on this computer, but some parts are newer. `--pin`, `--unpin` and popping out have been checked with a plain kitty window in a separate KWin 6.8 session, and the config file with a stand-in for kitty. If you try any of this, please [open an issue](https://github.com/jreaume1/music-viz/issues) and say how it went.

## Install on Arch

```sh
sudo pacman -S --needed git base-devel
git clone https://github.com/jreaume1/music-viz
cd music-viz
makepkg -si
```

Recommended extras, for icons, window raising on Plasma and PipeWire audio:

```sh
sudo pacman -S --needed ttf-firacode-nerd qt6-tools pipewire-pulse
```

Now play something and run `music-viz`, or open **Music Viz** from your app menu.

That's all you need. The two add-ons below are optional.

## Install on macOS

**Experimental:** it hasn't been compiled or run on a Mac by the author. It's on the `macos` branch.

You need [Homebrew](https://brew.sh), which also installs Apple's command line tools. The visualizer, and scratching the song, need macOS 14.4 or later.

1. In Terminal, get it and install it:

   ```sh
   git clone -b macos https://github.com/jreaume1/music-viz
   cd music-viz
   mac/install.sh
   ```

   The script installs what the panel uses with Homebrew, including kitty and the font, and builds a small helper for sound. Keep the folder: the panel runs from it. Its path can't have spaces in it.

2. Play something and run `music-viz`. You can close Terminal after that. Close the panel's window to stop it.

3. Allow what macOS asks for the first time: **music-viz** to record your Mac's audio (for the visualizer and scratching), and **Terminal** to control Spotify, Music or your browser (to see what plays and control it).

   If the visualizer stays flat, open **System Settings > Privacy & Security > Screen & System Audio Recording**. Under **System Audio Recording Only**, click **+** and choose `mac/build/music-viz.app` in the folder you cloned. Then restart the panel.

4. For your own [settings](#customize), copy `config.example` from that folder to `~/.config/music-viz/config`.

Spotify and Music can do everything, including the volume. Other apps show up one at a time, as in macOS's own Now Playing. [YouTube and SoundCloud](#soundcloud-and-youtube) need the browser scripts for their volume. You can [pin it](#pin-it-to-your-desktop) to a corner or the middle of your desktop.

To update, run `git pull` and `mac/install.sh` in that folder. If something doesn't work, play a song, run `music-viz --check` and [open an issue](https://github.com/jreaume1/music-viz/issues) with what it prints. Look through it first: it shows what's playing, and its paths can have your user name in them.

[MACOS.md](MACOS.md) has the details: permissions, players, what's missing and how to uninstall.

## Optional add-ons

### SoundCloud and YouTube

These browser scripts let the panel control the volume on YouTube, YouTube Music and SoundCloud pages, show the [playlist](#playlists) you're playing from, and [switch to their tabs](#switching-to-open-tabs). From version 1.5 on, Page volume and playlists also tells how far a YouTube video is, for when Firefox doesn't. On SoundCloud, they also open track, artist and album pages without stopping the music.

1. Install Violentmonkey for [Firefox](https://addons.mozilla.org/firefox/addon/violentmonkey/) or [another browser](https://violentmonkey.github.io/get-it/).
2. Start `music-viz` and leave it running. It serves the scripts from your own computer.
3. Open each link and click **Install**:
   - [Page volume and playlists](http://127.0.0.1:8974/page-volume.user.js)
   - [SoundCloud links and ad detection](http://127.0.0.1:8974/soundcloud-nav.user.js)
4. Reload any open YouTube and SoundCloud tabs. If Violentmonkey asks to allow requests to `127.0.0.1`, allow them.

After updating music-viz, restart it, then open the links again, confirm the reinstall and reload the tabs.

### Spotify

Normally, clicking a Spotify track, artist or album opens your browser. With [Spicetify](https://spicetify.app/), it opens in the Spotify app and your music keeps playing. The panel also shows the playlist (or Liked Songs) you're playing from.

**1. Install Spicetify** from the AUR:

```sh
yay -S spicetify-cli
```

**2. Let it edit Spotify.** Use the commands for your version.

Spotify from the AUR:

```sh
sudo chmod a+wr /opt/spotify
sudo chmod a+wr /opt/spotify/Apps -R
```

Spotify from Flatpak (system install):

```sh
SPOTIFY=/var/lib/flatpak/app/com.spotify.Client/x86_64/stable/active/files/extra/share/spotify
spicetify config spotify_path "$SPOTIFY"
spicetify config prefs_path "$HOME/.var/app/com.spotify.Client/config/spotify/prefs"
sudo chmod a+wr "$SPOTIFY"
sudo chmod a+wr -R "$SPOTIFY/Apps"
```

**3. Add the extension.** Open Spotify, log in once and close it. Then run:

```sh
mkdir -p ~/.config/spicetify/Extensions
cp /usr/share/music-viz/musicviz-nav.js ~/.config/spicetify/Extensions/
spicetify config extensions musicviz-nav.js
spicetify backup apply
```

If you already use Spicetify, finish with `spicetify apply` instead. Do the same after updating music-viz: copy `musicviz-nav.js` again and run `spicetify apply`, which restarts Spotify. After a Spotify update, run `spicetify backup apply` again. For other setups, see the [Spicetify docs](https://spicetify.app/docs/getting-started).

## Playlists

When a song plays from a playlist, the panel shows its name above the source line.

| Source | What it needs | Clicking the playlist |
|---|---|---|
| Spotify | The [Spotify add-on](#spotify) | Opens it in the Spotify app |
| SoundCloud, in Firefox | The [Page volume and playlists](#soundcloud-and-youtube) script | Opens it in the playing tab with the SoundCloud links script, otherwise in a new tab |
| YouTube, in Firefox | Nothing; the same script adds more names | Opens it in a new tab. Mixes jump to the playing tab |

- **Spotify:** playlists and Liked Songs. Albums have their own line.
- **SoundCloud:** sets and playlists. Albums and EPs are shown on the album line instead. A private set shows the name from its address, and a personal mix shows as "SoundCloud playlist".
- **YouTube:** playlists, albums, mixes, Watch later and Liked videos. Public names are looked up on YouTube. Private playlists and mixes get their name from the page through the script; without it they show as "Playlist" or "Mix".

## Switching to open tabs

The Spotify, SoundCloud and YouTube buttons look for a tab of that site before they open a new one or just bring up the browser. With several sites open in one browser, they can tell them apart. They try, in this order:

| Way | Finds | Needs |
|---|---|---|
| The [Page volume and playlists](#soundcloud-and-youtube) script, 1.4 or newer | SoundCloud, YouTube and YouTube Music tabs that have played something | Violentmonkey |
| The browser itself | The tab its media keys control | Nothing |
| [Plasma Integration](https://community.kde.org/Plasma/Browser_Integration) | Any open tab of the three, including Spotify's web player | KDE Plasma and the browser add-on |

The Spotify button goes to the Spotify app first if it's running. If no tab is found, the buttons open the app or a new tab.

## Customize

Copy the example config, edit it and restart `music-viz`:

```sh
mkdir -p ~/.config/music-viz
cp /usr/share/music-viz/config.example ~/.config/music-viz/config
```

| Setting | Default | What it changes |
|---|---|---|
| `width`, `height` | `1008`, `490` | Window size in pixels |
| `font`, `font_size` | `FiraCode Nerd Font`, `12` | Text |
| `opacity` | `0.6` | Background opacity, from 0 to 1 |
| `background` | `#202020` | Background color |
| `main_color` | `#ff5ef1` | Title, progress bar and volume bar |
| `accent_color` | `#5ef1ff` | Artist and buttons |
| `dim_color` | `#78788c` | Other text |
| `bar_colors` | Six colors | Visualizer, from bottom to top |

Invalid values are reported in the terminal and replaced by the default. Package updates leave your config alone.

If the window is too short for the full layout, the record shrinks and the lowest text lines are left out, so the controls stay usable. When it's about as big as the screen (150 columns or more, and 18 rows for the panel), the record goes above the text.

## Pin it to your desktop

The panel opens as a normal window. On Plasma and macOS, you can pin it to a corner or the middle of your primary screen:

```sh
music-viz --pin bottom-right    # or bottom-left, top-left, top-right, center
music-viz --unpin               # a running panel becomes a normal window again
```

A pinned panel stays below other windows, shows on every desktop, and has no titlebar or taskbar entry. It doesn't take the keyboard focus when it starts, only when you click it.

- **Changed the size in your config?** Run `--pin` again.
- **Nothing happened?** Log out and back in.
- **Want another position?** Edit the rule in **System Settings > Window Management > Window Rules**.
- **Need your old rules?** They're saved in `~/.config/kwinrulesrc.bak-music-viz`, as they were before the latest change.

**On macOS,** the pinned panel is a kitty panel on the desktop: below other windows, without a titlebar, inside the menu bar and the Dock. The place is kept in `~/.config/music-viz/pin`, and the panel starts there every time. `--pin` and `--unpin` restart a running panel, and it uses the size in your config whenever it starts. It takes the keyboard focus for a moment when it starts, then gives it back to the app you were in. To close it, use the cross at its top right.

On other desktops, use your window manager's own rules with the window class or app ID `pinned-music` (the title is Needle Drop).

### Pop it out

On Plasma, the icon at the top right of the panel keeps it in view. It works whether or not the panel is pinned. On macOS, it's there while the panel is pinned, and makes it an ordinary window in the middle of the screen, with a titlebar: move it, resize it, or use the green button for fullscreen. Other windows can go over it. Click it again to put it back.

| Panel | Click the icon | Click it again |
|---|---|---|
| Normal window (how it starts) | Stays above other windows, on every desktop | Becomes an ordinary window again |
| Pinned with `--pin` | Moves to the middle of the screen, above other windows, with a titlebar. You can move and resize it | Goes back to its corner, size and place below other windows |

- **Fullscreen with nothing playing?** The app you open from the panel goes over it. The panel is above other windows again when you leave fullscreen.
- **Panel covered?** Right-click music-viz in the application launcher and choose **Pop out / put back**, or run `music-viz --pop`.
- **Closed it while popped out?** It's put back whenever it closes or starts.

## Controls

| Where | Click or drag | Scroll | With Shift |
|---|---|---|---|
| Record | Drag to scratch | 1/8 turn | 5/8 turn, and dragging turns it 5 times as far |
| Progress bar | Seek | 2 seconds | 10 seconds |
| Volume bar | Change the volume | 1% | 5% |
| Title, artist, album, playlist, source | Click to open the page or jump to the playing app | | |
| Previous, play/pause, next | Click to control playback | | |
| Icon at the top right (Plasma, pinned on macOS) | Click to [pop the panel out](#pop-it-out) or put it back | | |
| Cross at the top right (while pinned) | Click to close the panel | | |
| Visualizer | Left click for the one before, right click for the next one | The next one or the one before (not on macOS) | |
| Arrows and menu button under the visualizer | Click to cycle or open the menu | | |
| Corners under the visualizer | Click to show only the visualizer, or both again | | |
| Crossed-out eye under the visualizer | Click to hide the visualizer | | |
| Chart at the top right | Click to hide the visualizer or show it again | | |

Scrolling up goes forward or louder. A title, artist, album or playlist that doesn't fit slides back and forth.

### Scratching

Grabbing the record stops the music. Turning it plays the song at your hand's speed, and letting go spins it back up. One turn is 1.8 seconds of music, as on a 33 1/3 rpm record. When you pause, the record stops at the angle it's at, and it goes on from there.

Players can't play backwards or at other speeds, so the panel plays back audio it heard from them. That has limits:

- **Backwards:** real audio for what you've heard of the song since you last skipped around in it, up to 90 seconds. Further back, nearby audio is mirrored.
- **Forwards,** past where you grabbed it: mirrored audio for streams, because the rest hasn't arrived yet. Local files use the real audio.
- **Browsers** may land up to a second off. If a site keeps sounding after the pause, its stream is muted while you hold the record.
- **Several tabs playing:** the panel listens to the one with the song's title in its name, otherwise to one that makes a sound. A quiet song in an unnamed tab can get mixed up with another.
- **Ads,** and anything else that can't seek, can't be scratched.

With nothing playing, the empty record can be scratched too, just for fun. It plays a made-up voice and changes nothing in your players.

## Visualizers

The bar under the visualizer has arrows to cycle and a button for the menu, which lists them all. The two buttons after that show only the visualizer, or hide it. The panel starts with both. The panel remembers your choice.

With the keyboard, click the panel first so it has the focus:

| Keys | Player or visualizer | Menu |
|---|---|---|
| Right, Left | Next visualizer, the one before | Move |
| Up, Down | Next group (Spectrum, Waveform, Oscilloscope, Plots), the one before | Move |
| Enter | Open the menu | Pick |
| Space | Play or pause | Play or pause |
| Escape | | Close |

A panel pinned with an older version can't take the focus: run `music-viz --pin` again. The menu's arrow keys and Enter, Space, and the new pin rule haven't been tested by the author.

After cava come:

- **Spectrum:** linear, dB, left/right balance, spectrogram
- **Waveform:** short, long, envelope
- **Oscilloscope:** stereo (X/Y), vectorscope, polar, stereo polar
- **Plots:** recurrence, Poincaré, delay embedding, histogram, Chladni plate

These are live versions of the visualizers in [LSaO](https://github.com/aaronfbianchi/LSaO-visualizer) (Linear Spectrum and Oscilloscope Visualizer) by Aaron F. Bianchi, which can also export videos. They were written from its description and use none of its code, so they look different. They use `bar_colors`.

### Pictures

The menu:

![The visualizer menu, over Babydoll by Jamie Miller](screenshots/visualizers/menu.png)

The visualizers, each with a song from Spotify's Today's Top Hits (December 2, 2026):

| **cava** | **Linear spectrum** |
|---|---|
| ![cava: BbY WOW by KAROL G](screenshots/visualizers/cava.png) | ![Linear spectrum: Flower In A Hurricane by Justice](screenshots/visualizers/linear-spectrum.png) |

| **Spectrum (dB)** | **Spectral balance** |
|---|---|
| ![Spectrum (dB): Nicole Kidman by ADÉLA](screenshots/visualizers/spectrum-db.png) | ![Spectral balance: Housewife by Tate McRae](screenshots/visualizers/spectral-balance.png) |

| **Spectrogram** | **Short waveform** |
|---|---|
| ![Spectrogram: Earrings by Malcolm Todd](screenshots/visualizers/spectrogram.png) | ![Short waveform: Stop The Wedding! by Ashe](screenshots/visualizers/short-waveform.png) |

| **Long waveform** | **Envelope** |
|---|---|
| ![Long waveform: the cure by Olivia Rodrigo](screenshots/visualizers/long-waveform.png) | ![Envelope: Great Expectation by SIENNA SPIRO](screenshots/visualizers/envelope.png) |

| **Oscilloscope** | **Vectorscope** |
|---|---|
| ![Oscilloscope: Loser by Tame Impala](screenshots/visualizers/oscilloscope.png) | ![Vectorscope: hate that i made you love me by Ariana Grande](screenshots/visualizers/vectorscope.png) |

| **Polar oscilloscope** | **Stereo polar oscilloscope** |
|---|---|
| ![Polar oscilloscope: Go Easy (from GTAVI: The Album) by Dua Lipa](screenshots/visualizers/polar-oscilloscope.png) | ![Stereo polar oscilloscope: Coming Up Roses by Harry Styles](screenshots/visualizers/stereo-polar-oscilloscope.png) |

| **Recurrence plot** | **Poincaré plot** |
|---|---|
| ![Recurrence plot: Choosin' Texas by Ella Langley](screenshots/visualizers/recurrence-plot.png) | ![Poincaré plot: Man I Need by Olivia Dean](screenshots/visualizers/poincare-plot.png) |

| **Delay embedding** | **Histogram** |
|---|---|
| ![Delay embedding: Self Aware by Temper City](screenshots/visualizers/delay-embedding.png) | ![Histogram: Patient Zero by Taylor Swift](screenshots/visualizers/histogram.png) |

| **Chladni plate** |
|---|
| ![Chladni plate: Dai Dai by Shakira](screenshots/visualizers/chladni-plate.png) |

These were taken at 1008x490 with the default colors and an opaque background. Since then, the two spectrums grow both ways from the middle, and the panel has buttons to show only one half.

## Troubleshooting

| Problem | Try this |
|---|---|
| Boxes instead of icons | Install a Nerd Font, such as `ttf-firacode-nerd` |
| The visualizer is flat | Check that sound is playing on your default output |
| Clicking doesn't raise the app | This needs KDE Plasma and `qt6-tools` |
| A visualizer drops back to cava | Look in `~/.cache/music-viz/visualizer.log` |
| Clicking does nothing | Look in `~/.cache/music-viz/click.log` and `mouse.log` |
| Spotify links open the browser | Check that the Spicetify extension is applied and `music-viz` is running |

## Privacy

The visualizers other than cava keep the last second of what your default output plays in memory. They're set not to switch to another source such as a microphone, and never save it.

While music plays, the panel keeps up to about 90 seconds of the playing app's audio in memory, for scratching. It records only that app's stream, is set not to switch to another source such as a microphone, and never saves the audio to disk.

The buttons that show only one half of the panel use kitty's remote control, through a socket in your own runtime directory. Programs in the window can't use it by printing text.

The relay for the add-ons only accepts connections from your own computer (`127.0.0.1:8974`). To find links, playlist names and cover art, the panel contacts Spotify, SoundCloud, YouTube and the servers hosting the art, which can reveal what you're playing. The Spotify add-on and the page volume script tell the relay which playlist is playing. The relay takes that only from the Spotify app, or with a header other websites can't send, and websites can't read it.

## For developers

| File | Purpose |
|---|---|
| `music-viz` | Launcher: reads the config, then starts the relay and kitty |
| `nowplaying.sh` | Draws the panel |
| `panel-mouse.py` | Handles clicks, drags and scrolling |
| `musicviz-url.sh`, `focus-app.sh`, `spotify-open.sh` | Act on clicked links |
| `focus-tab.py` | Switches to a site's tab that's already open |
| `volume.sh` | Reads and sets the volume |
| `scratch.py` | Turntable: keeps recent audio and plays it at the record's speed |
| `make-record.sh`, `make-volbar.py`, `make-seekbar.py` | Draw the record and the bars |
| `uploader.sh` | Looks up YouTube and SoundCloud pages, playlist names and SoundCloud cover art |
| `spotify-nav-server.py` | Relay between the panel and the add-ons |
| `*.user.js`, `musicviz-nav.js` | Browser scripts and Spicetify extension |
| `cava-loop.sh`, `cava.conf`, `visualizer.py` | Visualizers |
| `pin.py`, `mac/pin.py`, `mac/popout.py` | `--pin`, `--unpin` and popping out (Plasma, macOS) |
| `config.example` | Settings and their defaults |

## License

[MIT](LICENSE)
