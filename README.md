# music-viz

**A now-playing panel for your Linux desktop.** Your album art spins on a vinyl record, the track info and controls are clickable, and a visualizer moves along underneath: [cava](https://github.com/karlstav/cava), or one of 16 others. It all runs inside a [kitty](https://sw.kovidgoyal.net/kitty/) terminal window called **Needle Drop**.

This is the Linux version, on `main`. The Mac version is on the [`macos`](https://github.com/jreaume1/music-viz/tree/macos) branch.

![The panel with nothing playing](screenshots/idle.png)

## What it does

- **Follows your music.** Works with MPRIS players such as Spotify, Firefox, Chromium, Elisa and VLC, including SoundCloud and YouTube in the browser.
- **Spins a record** made from the cover art, and stops it when you pause. When the browser doesn't send a cover, it uses the one from Plasma Browser Integration, SoundCloud's artwork or the YouTube thumbnail.
- **Scratches like a turntable.** Grab the record and turn it: the song plays at the speed of your hand, forwards or backwards, and carries on from where you let go.
- **Spins back** like a DJ: the round arrow throws the record back to the start of the song.
- **Gives you controls:** previous, play/pause, next, a seek bar and a volume slider.
- **Switches visualizers** with a click. See [Visualizers](#visualizers).
- **Comes in themes,** ten to pick from with the paintbrush under the visualizer, or your own. See [Themes](#themes).
- **Takes you there:** click the title, artist, album or source to open its page or jump to the app that's playing.
- **Shows the playlist** you're playing from on Spotify, SoundCloud or YouTube, with a link to it. See [Playlists](#playlists).
- **Remembers what played last.** Pausing keeps that app on the panel for 5 seconds, even if other players are paused too. Then it shows "Nothing playing".
- **Pins to your desktop** below your windows on KDE Plasma, and pops out to stay above them. See [Pin it to your desktop](#pin-it-to-your-desktop).
- **Reads local files,** including their tags and embedded covers.
- **Stays useful when nothing is playing,** with an empty record and buttons for Spotify, SoundCloud, YouTube, Elisa and your browser (your default one, or the one in your [config](#customize)). The first three switch to a tab that's already open, if they can. See [Switching to open tabs](#switching-to-open-tabs).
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
- **`--pin center`.** It hasn't been run on Plasma yet.
- **Other desktops,** such as GNOME, Hyprland and Sway.
- **Clicking a playlist line.** Spotify, SoundCloud and YouTube playlists have all been detected while playing, but the links haven't been clicked.
- **Switching to open tabs** with the browser script or Plasma Integration. Both have only been checked with simulated tabs. Switching through the browser itself has been run once, with YouTube in Firefox.
- **Scratching on plain PulseAudio.** It was made on PipeWire, and has had its scripted checks mostly on Spotify.
- **The package's close icon, and opening apps over the fullscreen panel.** The author uses a separate version of these two. The package's haven't been run.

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

Now play something and run `music-viz`, or open **Music Viz** from your app menu. Started from a terminal, the panel keeps running when you close that terminal; its messages go to `~/.cache/music-viz/panel.log`.

That's all you need. The two add-ons below are optional.

### Update

```sh
cd music-viz
git pull
makepkg -si
```

Then restart the panel, and reinstall the [browser script](#soundcloud-and-youtube) if it changed.

### Uninstall

```sh
music-viz --unpin      # if you pinned it: removes its window rule
sudo pacman -R music-viz-git
rm -rf ~/.cache/music-viz ~/.config/music-viz
```

## Players

- **MPRIS players,** such as Spotify, Elisa, VLC and browsers: everything, including the volume.
- **YouTube and SoundCloud:** install the [browser script](#soundcloud-and-youtube) for their volume, progress, playlists, links, ads and tabs.
- **Local files:** their tags and embedded covers are read.

## Optional add-ons

### SoundCloud and YouTube

The **music-viz script** connects the panel to your YouTube, YouTube Music and SoundCloud tabs. It runs in the free Violentmonkey extension. Without it, the panel only knows what your browser tells it. With it:

- **The volume bar is the site's own volume.** Without the script, the bar turns your whole browser up or down and the site's slider doesn't move, so the two can disagree. With it, they stay in sync both ways: drag one and the other follows.
- **SoundCloud links keep the music playing.** The song, artist, album and playlist in the panel open in the SoundCloud tab that's playing, just like a link inside SoundCloud, instead of in a new tab.
- **YouTube shows its time and progress.** Browsers often don't say how long a YouTube video is or how far in you are, so the panel shows `-:--`, an empty progress bar and a grey rewind button. The script reads the time from YouTube's player, so the progress bar, seeking and rewind work.
- **Playlist names**, even of private playlists and mixes ([Playlists](#playlists)), the [right tab](#switching-to-open-tabs) when you click a title or a button, and grey skip and seek buttons while a SoundCloud ad plays.

While YouTube or SoundCloud plays in a browser without the script, the panel shows an **ⓘ Add Violentmonkey + browser script** line under the track. Click it for a page in that browser that explains all this and installs the script. The line goes away once the script works; `hints = off` hides it for good.

1. Install Violentmonkey for [Firefox, Zen or LibreWolf](https://addons.mozilla.org/firefox/addon/violentmonkey/) or [another browser](https://violentmonkey.github.io/get-it/).
2. Start `music-viz` and leave it running. It serves the script from your own computer.
3. Open [the music-viz script](http://127.0.0.1:8974/music-viz.user.js) and click **Install**.
4. Reload any open YouTube and SoundCloud tabs. If Violentmonkey asks to allow requests to `127.0.0.1`, allow them.

**Had the two older scripts?** Before 1.3, music-viz came with two: "music-viz: page volume" and "music-viz: SoundCloud in-tab navigation". The music-viz script (2.0) does what both did: after installing it, remove those two in Violentmonkey's dashboard. To see which version you have, open the script in Violentmonkey and look at its `@version` line. After updating music-viz, restart it, open the link again, confirm the reinstall and reload the tabs.

### Spotify

Normally, clicking a Spotify track, artist or album opens Spotify's website in your browser. With [Spicetify](https://spicetify.app/) and the music-viz extension, it opens in the Spotify app and your music keeps playing. The panel also shows the playlist (or Liked Songs) you're playing from.

While Spotify plays without the extension, the panel shows an **ⓘ Add Spicetify + Spotify extension** line under the track. Click it for a page with these steps and buttons to copy each command. `hints = off` hides it.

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
| SoundCloud, in a browser | The [music-viz script](#soundcloud-and-youtube) | Opens it in the playing tab |
| YouTube, in a browser | Nothing; the script adds more names | Opens it in a new tab. Mixes jump to the playing tab |

- **Spotify:** playlists and Liked Songs. Albums have their own line.
- **SoundCloud:** sets and playlists. Albums and EPs are shown on the album line instead. A private set shows the name from its address, and a personal mix shows as "SoundCloud playlist".
- **YouTube:** playlists, albums, mixes, Watch later and Liked videos. Public names are looked up on YouTube. Private playlists and mixes get their name from the page through the script; without it they show as "Playlist" or "Mix".

## Switching to open tabs

The Spotify, SoundCloud and YouTube buttons look for a tab of that site before they open a new one or just bring up the browser. With several sites open in one browser, they can tell them apart. They try, in this order:

| Way | Finds | Needs |
|---|---|---|
| The [music-viz script](#soundcloud-and-youtube) | SoundCloud, YouTube and YouTube Music tabs that have played something | Violentmonkey |
| The browser itself | The tab its media keys control | Nothing |
| [Plasma Integration](https://community.kde.org/Plasma/Browser_Integration) | Any open tab of the three, including Spotify's web player | KDE Plasma and the browser add-on |

The Spotify button goes to the Spotify app: brought forward if it's running, started if it isn't. Only when you're using Spotify's web player (it plays, or is paused, in your browser) does it switch to that tab instead. Without the desktop app, it opens the web player. Links to Spotify pages (the title, artist, album and playlist lines) work the same way: they open in the app, which is started for them if needed, unless the web player is the one in use. If no tab is found, the other buttons open a new tab.

## Sources

The buttons under "Nothing playing" are the `sources` setting (in Settings, a list where a click adds or removes one, Enter adds, Del removes, and dragging or Shift+Up and Down reorders them): names of sources, in order, separated by spaces. The default is `spotify soundcloud youtube elisa browser` (on a Mac, `music`, the Music app, instead of `elisa`). Streaming sources go in the first row and apps in the second. An app that isn't installed is left out on its own, so Elisa doesn't show without Elisa.

Each source has a brand color, used for its button and for the source line under a playing track: green for Spotify, orange for SoundCloud, red for YouTube. `brand_colors = off` uses the theme's accent color for all of them instead.

**Web players you can add,** besides those:

| Name | Source |
|---|---|
| `spotify-web` | Spotify's web player, as a button of its own |
| `apple-music` | Apple Music on music.apple.com |
| `tidal` | TIDAL on listen.tidal.com |
| `amazon-music` | Amazon Music, including its country sites |
| `pandora` | Pandora |
| `iheartradio` | iHeartRadio |

For example, `sources = spotify youtube tidal browser`. Their button switches to the site's open tab, or opens it in your browser. While one of them plays, the source line shows its name, icon and color even without a button for it.

**Make your own,** or change a built-in one, in `~/.config/music-viz/sources/<name>.source`. Yours wins over a built-in one with the same name. The built-in ones are in `/usr/share/music-viz/sources` (and `sources/optional`), to start from. For example, `~/.config/music-viz/sources/deezer.source`:

```ini
# Deezer's web player
name = Deezer
icon = 
color = #a238ff
row = streaming
open = site https://www.deezer.com/
sites = www.deezer.com
```

| Key | What it does |
|---|---|
| `name`, `icon` | The button's text and Nerd Font icon |
| `color` | Its brand color, `#rrggbb` |
| `row` | `streaming` (first row) or `apps` (second row) |
| `open` | What the button does: `site <page>` (its tab, else the page), `app <command> [<window class>]` (start or bring forward an app; on a Mac a bundle id such as `com.apple.Music`), `command <command line>`, or one of the panel's own: `spotify`, `soundcloud`, `youtube`, `elisa`, `browser` |
| `sites` | Sites that are this source while they play, separated by spaces |
| `players` | Players that are this source, by the name `playerctl -l` gives them |

Then add its name to `sources`, and restart the panel.

## Customize

Click the **gear** at the panel's top right to open the settings screen, in the panel's own window. Every setting is listed with an explanation under it of what it does:

- **Theme, browser and font** open a box to choose from: the themes with their colors, the browsers on your computer (or **Default browser**, whichever your system uses), and your Nerd Fonts.
- **Numbers and colors** are boxes to type in. A typing mistake is explained in red, and the setting keeps its old value.
- **Colors** show the theme's own while you haven't set them. Clear one (Del, or a right click) to go back to the theme's.
- **A right click** backs out of the setting you are changing: clicked outside an open box it closes it, and it stops typing. It doesn't answer a yes or no question, which blinks until you do. It never leaves the settings; Esc or **Cancel** does that.
- **Save** saves and applies what it can right away. It asks whether to restart the panel only if you changed **Width**, **Height**, **Pin to**, **Pinned panel stays**, **Font** or **Browser** (no: those count from the next start). Closing the panel with unsaved settings asks first: save and quit, quit without saving, or cancel. **Edit the file** opens the settings file in a text editor, and brings you back when you close it. **Reset to defaults** puts every setting back (save to keep that); your own themes stay.

Use the mouse, or the arrow keys, Enter and Esc. Tab switches between the open tabs: while another tab is shown, it takes on your unsaved changes as far as it can without a restart, and the settings tab is named "settings (unsaved)".

The settings go in `~/.config/music-viz/config`, a text file with every setting explained, which you can also edit by hand. Restart `music-viz` after that. A setting left at its default is written with a `#` in front of it, so it follows the default (and for colors, the theme).

| Setting | Default | What it changes |
|---|---|---|
| `width`, `height` | `1008`, `490` | Window size in pixels |
| `pin` | `off` | KDE Plasma: `top-left`, `top-right`, `center`, `bottom-left` or `bottom-right` [pins the panel](#pin-it-to-the-desktop-kde) there, and `off` removes a pin made this way |
| `theme` | `default` | The colors, see [Themes](#themes) |
| `hints` | `on` | `off` hides the lines suggesting the [browser script](#soundcloud-and-youtube) and the [Spotify extension](#spotify) |
| `sources` | `spotify soundcloud youtube elisa browser` | The buttons under "Nothing playing", see [Sources](#sources) |
| `brand_colors` | `on` | `off` shows the sources in the theme's accent color instead of their own |
| `browser` | `default` | The browser that the browser, SoundCloud and YouTube buttons open: `default` is your system's default browser, or `firefox`, `zen`, `librewolf`, `chrome`, `chromium`, `brave`, `edge`, `vivaldi` or `opera` |
| `font`, `font_size` | `FiraCode Nerd Font`, `12` | Text |
| `opacity` | `0.6` | Background opacity, from 0 to 1 |
| `background`, `foreground` | `#202020`, `#dddddd` | Background color, plain text |
| `main_color` | `#ff5ef1` | Title, progress bar and volume bar |
| `accent_color` | `#5ef1ff` | Artist and buttons |
| `album_color`, `playlist_color` | `#5ea1ff`, `#8a6bff` | The album and playlist lines, icon and text |
| `dim_color` | `#78788c` | Other text |
| `off_color` | `#626271` | Buttons you can't use right now (grey, so you can still see them) |
| `bar_colors` | Six colors | Visualizer, from bottom to top |
| `label_colors` | `#bd5eff #5ef1ff` | The record's label when there's no cover art, top to bottom |
| `hint_color` | `#bd5eff` | The lines suggesting the browser script and the Spotify extension: both in this one color |

A color set in your config wins over the theme's, so you can change just one.

Invalid values in a file edited by hand are reported when music-viz starts, and replaced by the default. Package updates leave your config alone.

If the window is too short for the full layout, the record shrinks and the lowest text lines are left out, so the controls stay usable. When it's about as big as the screen (150 columns or more, and 18 rows for the panel), the record goes above the text.

### Themes

A theme sets the colors, and can set the font and opacity too. These come with the panel:

| Theme | Look |
|---|---|
| `default` | Needle Drop: neon pink and cyan |
| `nord` | Arctic blues with aurora accents |
| `dracula` | Pink, cyan and purple on deep grey |
| `gruvbox` | Warm retro orange, aqua and yellow |
| `catppuccin` | Catppuccin Mocha: soft pastels on dark |
| `tokyo-night` | City-light blues and violets |
| `sunset` | Violet into hot pink into gold |
| `phosphor` | Green monochrome CRT |
| `amber` | Orange monochrome CRT |
| `paper` | Light: ink colors on cream |

**Pick one from the panel:** click the paintbrush under the visualizer, then a theme (or move with the arrow keys and press Enter; Escape closes the menu). The panel changes color right away and keeps the theme next time. Like `--theme`, it wins over the colors in your config, until you edit your config after that: then the config counts again.

From the terminal:

```sh
music-viz --themes              # list them, with their colors
music-viz --theme nord          # start with one, over the colors in your config
```

Or put `theme = nord` in your config.

**Make and share your own in Settings.** Click any color to pick it. In the picker, To change the **hex code** by hand, click it (or just start typing a new one). On the buttons under it, **Up** takes you back to the colors to pick again, **Default** gives the theme's color, and **Esc**, **Del** or a right click outside the picker cancel. On a color's row in Settings, **Del** or a right click reset it to the default, the theme's. When it looks right, **Save as theme** and give it a name: it shows up in the theme menus. **Share theme** copies it to the clipboard as a short text, and **Import theme** takes in a text you copied. A theme made this way carries the colors, the font and the font size. A new font shows after a restart, and has to be installed. That text is the theme file itself, so you can also send the file. After **Save as theme** you can give it a description, shown beside it in the theme list (names take up to 24 characters, descriptions up to 80). **Right click** one of yours there (or press **Delete** on it) to rename it, edit its description or delete it.

**Or write one by hand** in `~/.config/music-viz/themes/<name>.theme`. It takes the look settings from the table above (all but `width`, `height` and `theme`), and anything it leaves out stays the default. The first comment line is its description in `--themes`. A theme of yours with the name of a built-in one replaces it. For example, `~/.config/music-viz/themes/midnight.theme`:

```ini
# Midnight: deep blue with a gold title
background = #0b1021
main_color = #f5c542
accent_color = #7aa2f7
bar_colors = #1d3b8b #2f5bd3 #4f7cff #7aa2f7 #b9c8ff #f5c542
```

Then `music-viz --theme midnight`. The built-in ones are in `/usr/share/music-viz/themes`, to start from.

## Pin it to your desktop

The panel opens as a normal window. On Plasma, you can pin it to a corner or the middle of your primary screen:

```sh
music-viz --pin center    # or top-left, top-right, bottom-left, bottom-right
music-viz --unpin         # a running panel becomes a normal window again
```

A pinned panel stays below other windows, shows on every desktop, and has no titlebar or taskbar entry. It doesn't take the keyboard focus when it starts, only when you click it.

- **Changed the size in your config?** Run `--pin` again.
- **Nothing happened?** Log out and back in.
- **Want another position?** Edit the rule in **System Settings > Window Management > Window Rules**.
- **Need your old rules?** They're saved in `~/.config/kwinrulesrc.bak-music-viz`, as they were before the latest change.

On other desktops, use your window manager's own rules with the window class or app ID `pinned-music` (the title is Needle Drop).

### Pop it out

On Plasma, the icon at the top right of the panel keeps it in view. It works whether or not the panel is pinned:

| Panel | Click the icon | Click it again |
|---|---|---|
| Normal window (how it starts) | Stays above other windows, on every desktop | Becomes an ordinary window again |
| Pinned with `--pin` | Moves to the middle of the screen, above other windows, with a titlebar. You can move and resize it | Goes back to its corner, size and place below other windows |

A window rule of your own for the panel (window class `pinned-music`, made in System Settings) counts as pinned too: popping out loosens it the same way, and putting it back restores it as you made it.

- **Fullscreen with nothing playing?** The app you open from the panel goes over it. The panel is above other windows again when you leave fullscreen.
- **Panel covered?** Right-click music-viz in the application launcher and choose **Pop out / put back**, or run `music-viz --pop`.
- **Closed it while popped out?** It's put back whenever it closes or starts.

## Controls

| Where | Click or drag | Scroll | With Shift |
|---|---|---|---|
| Record | Drag to scratch | 1/8 turn | 5/8 turn, and dragging turns it 5 times as far |
| Progress bar | Seek | 2 seconds | 10 seconds |
| Volume bar | Change the volume. Grey and full when the panel can't change it, such as a browser without the [music-viz script](#soundcloud-and-youtube). Clicking a grey bar on YouTube or SoundCloud opens a page that explains why | 1% | 5% |
| Title, artist, album, playlist, source, ⓘ hint | Click to open the page or jump to the playing app (it lights up under the mouse) | | |
| Previous, play/pause, next | Click to control playback | | |
| Terminal at the top right | Click to open a [terminal tab](#terminal-tabs) | | |
| Gear at the top right, next to the cross | Click to [edit the settings](#customize) | | |
| Icon at the top right (Plasma) | Click to [pop the panel out](#pop-it-out) or put it back | | |
| Cross at the top right (while pinned) | Click to close the panel | | |
| Arrows and the visualizer's name under it | Click the arrows to cycle, the name to open the menu | | |
| Paintbrush under the visualizer | Click to [choose a theme](#themes) | | |
| Record at the top right | Click to show only the player, or both again | | |
| Waveform at the top right | Click to show only the visualizer, or both again | | |

Scrolling up goes forward or louder. Links light up when the mouse is over them: the title, artist and album, and the apps under "Nothing playing". A title, artist, album or playlist that doesn't fit slides back and forth.

### Scratching

Grabbing the record stops the music. Turning it plays the song at your hand's speed, and letting go spins it back up. One turn is 1.8 seconds of music, as on a 33 1/3 rpm record. When you pause, the record stops at the angle it's at, and it goes on from there.

Players can't play backwards or at other speeds, so the panel plays back audio it heard from them. That has limits:

- **Backwards:** real audio for what you've heard of the song since you last skipped around in it, up to 90 seconds. Further back, nearby audio is mirrored.
- **Forwards,** past where you grabbed it: mirrored audio for streams, because the rest hasn't arrived yet. Local files use the real audio.
- **Browsers** may land up to a second off. If a site keeps sounding after the pause, its stream is muted while you hold the record.
- **Several tabs playing:** the panel listens to the one with the song's title in its name, otherwise to one that makes a sound. A quiet song in an unnamed tab can get mixed up with another.
- **Ads,** and anything else that can't seek, can't be scratched.

With nothing playing, the empty record can be scratched too, just for fun. It plays a made-up voice and changes nothing in your players.

### Terminal tabs

The panel starts on the player. With **Open terminal on startup** on in Settings (`start_terminal = on`), it starts with a terminal tab open and shown.

### See-through and stacking

Under **See-through and stacking** in Settings (or in the config): `opacity_pinned`, `opacity_popped`, `opacity_full` and `opacity_tabs` give the background another opacity while pinned, popped out (and in tabs dragged out), full screen or maximized, or showing a terminal or the settings; `same` keeps `opacity`. On an opacity's row, **Left** and **Right** or **[-] [+]** change it by 0.05. The Settings window shows an opacity as you change it, and keeps showing it until you save it (it then counts right away) or throw it away. **Ctrl+Shift+A** then **M** or **L** changes it on the spot. On KDE Plasma, `layer_pinned` and `layer_popped` keep the panel `below` other windows, `normal`, or `above` them.

The rows at the top of other tabs also have a **record** button, which goes to that window's **Needle Drop player**, or makes one there if it has none, and a **gear**, which goes to that window's settings tab, or opens one there if it has none. A window holds one player and one settings tab at most (further ones are numbered: **Needle Drop player 2**, **music-viz settings 2**; the further players have the view, pop out, terminal, settings and close buttons too), and a tab of either kind can't be dragged into a window that has one. Taking tabs out of a window with a player leaves the player shown there.

The **expand** button at the top (or **Ctrl+Shift+F11**) fills the screen with the window, and puts it back: a pinned panel goes straight there. Leaving with the same button pops it out; the pin button pins it again.

The panel's window can hold terminals too. The terminal icon at the top right, or **Ctrl+Shift+T**, opens your shell in a new tab, named **terminal**, then **terminal 2** and so on. Closing the tab you're on shows the one to its right, or else the one to its left, as a browser does. To move several at once, **Ctrl+click** tabs (**Cmd+click** on a Mac) to select them one by one, or **Shift+click** to select every tab from the one shown to that one (the player's can be among them: a range takes it in, and Ctrl+click it to add it); drag any of them and they go together, along the bar, out into one window (showing the first of a Shift+click range, or the first one Ctrl+clicked), or back (the tab that was open there stays open). Out or back, that ends the selection. With more tabs than the bar has room for, it keeps the player's and the one you're on, shows as many others as fit, and adds a **▾ more** button (a newly opened tab waits under it, and a **●** there says you're on one of those): **click** it (or press **Ctrl+Shift+M** at any time) for a list of every tab by name, to go through with the arrow keys or the mouse pick with **Enter** or a click, rename or delete tabs in (**right-click** one or press **Del**; deleting asks first, and with several selected deletes them all), and drag out of (**Ctrl+click** picks tabs there one by one, and **Shift+click** marks the first of a run and then its last; drag them, or any one, off the list and drop them as tabs dragged from the bar) (**Ctrl+Shift+Left** and **Right** go straight to the tab before or after), or **Shift+scroll** to move along them. While tabs are selected, only they are white (the tab you're on is still in bold italic). A plain click anywhere else ends the selection and leaves you on the tab you're on, and the player's tab is never part of it. **Drag** a tab along the bar to move it, or out of the panel to give it a window of its own; drag it from that window's tab bar back onto the panel to return it (the player's tab too: its pop out button there brings it back, and closing a window the first player is in closes the whole app, after asking if there are other tabs or windows; dragging every tab out at once pops the whole panel out). That window's top row has a pin button that puts the tab back where it was, a terminal button and a close button. **Right click** a tab for a menu to rename or delete it (a new name lasts until the panel restarts); a middle click deletes it, and so do `exit`, **Ctrl+D** and **Ctrl+Shift+Q** in a terminal. The **Needle Drop player** tab can be renamed but not deleted. While the panel is pinned, maximized or fullscreen, **Ctrl+Shift+N** (kitty's new window) does nothing. Click a tab, or press Ctrl+Shift+Left or Right, to change tabs: in a terminal, Tab stays the shell's. Hold **Shift** while dragging to select text. Where the panel can pop out (KDE Plasma, macOS pinned), the settings and terminal tabs have a row at their top with the pop out button, a terminal button and, while pinned, a close button, which closes just that tab (settings with unsaved changes ask first).

From a command line (the panel must be running):

```sh
music-viz --add              # a new terminal tab, in the folder you're in
music-viz --add logs         # the same, named "logs"
music-viz --remove logs      # close the terminal tabs called "logs"
```

## Visualizers

The bar under the visualizer has arrows to cycle, and clicking the name between them opens the menu, which lists them all. Right click or Escape closes it. The paintbrush after the arrows opens the [themes](#themes). The icons at the top right of the panel show only the player or only the visualizer. The panel starts with both. The panel remembers your choice.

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

- **Spectrum:** dB, spectrogram
- **Waveform:** short, long, envelope
- **Oscilloscope:** stereo (X/Y), vectorscope, polar, stereo polar
- **Plots:** recurrence, Poincaré, delay embedding, histogram, Chladni plate

These are live versions of the visualizers in [LSaO](https://github.com/aaronfbianchi/LSaO-visualizer) (Linear Spectrum and Oscilloscope Visualizer) by Aaron F. Bianchi, which can also export videos. They were written from its description and use none of its code, so they look different. They use `bar_colors`.

### Pictures

The menu:

![The visualizer menu, over Babydoll by Jamie Miller](screenshots/visualizers/menu.png)

The visualizers, each with a song from Spotify's Today's Top Hits (December 2, 2026):

| **cava** | **Spectrum (dB)** |
|---|---|
| ![cava: BbY WOW by KAROL G](screenshots/visualizers/cava.png) | ![Spectrum (dB): Nicole Kidman by ADÉLA](screenshots/visualizers/spectrum-db.png) |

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
| The SoundCloud or YouTube volume, playlists or ads don't work | Check that the music-viz script is installed and on, and reload the tab. Remove the two older scripts if you still have them |
| The link for the browser script doesn't open | Start `music-viz` first: it serves it |
| A visualizer drops back to cava | Look in `~/.cache/music-viz/visualizer.log` |
| Clicking does nothing | Look in `~/.cache/music-viz/click.log` and `mouse.log` |
| Spotify links open the browser | Check that the Spicetify extension is applied and `music-viz` is running |

### Reporting a problem

Please [open an issue](https://github.com/jreaume1/music-viz/issues) with your distribution, desktop and session (Wayland or X11), and the versions of kitty, cava and playerctl. Say which player was playing, and include what `playerctl -l` and `playerctl -p <player> metadata` print for it.

For a problem with the window itself, the last lines of `mouse.log`, `click.log` and `visualizer.log` in `~/.cache/music-viz` help too. Look through them first: they show what's playing, and their paths can have your user name in them.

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
| `music-viz.user.js`, `musicviz-nav.js` | Browser script and Spicetify extension |
| `help-browser.html`, `help-spotify.html` | The pages the panel's hints open (served at `/help` and `/help/spotify`) |
| `cava-loop.sh`, `cava.conf`, `visualizer.py` | Visualizers |
| `themes/*.theme` | Built-in themes |
| `sources.py`, `sources/*.source` | The sources: buttons, brand colors, sites (`sources/optional`: web players to add) |
| `pin.py` | `--pin`, `--unpin` and popping out |
| `music-viz --set-theme <name>` | Used by the paintbrush button: saves the choice and writes `~/.cache/music-viz/colors`, which the panel's scripts watch |
| `config.example` | Settings and their defaults |

## License

[MIT](LICENSE)
