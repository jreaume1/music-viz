# music-viz on macOS

**Experimental.** This was written without a Mac: nothing here has been compiled or run on one yet. Please report what works and what doesn't (see [Reporting a problem](#reporting-a-problem)).

It's the same panel as on Linux. macOS has no MPRIS, PulseAudio or `playerctl`, so `mac/bin` has small stand-ins for those commands.

## What you need

- macOS 14.4 or later, for the visualizer and for scratching the song. On older versions the rest of the panel should still work.
- [Homebrew](https://brew.sh). It also installs Apple's command line tools, which build a small helper.

## Install

In Terminal:

```sh
git clone -b macos https://github.com/jreaume1/music-viz
cd music-viz
mac/install.sh
```

Keep the folder: the panel runs from it. Its path can't have spaces in it. The script installs these with Homebrew, if you don't have them: `bash`, `cava`, `coreutils`, `flock`, `gnu-sed`, `imagemagick`, `media-control`, `python3`, kitty and the FiraCode Nerd Font. Then it builds the helper and adds the `music-viz` command.

On an Intel Mac, or on macOS 14, Homebrew may have to build some of these itself, which takes a while.

## Start it

Play something, then run:

```sh
music-viz
```

You can close Terminal after that: the panel stays. Close its window to stop it. The settings are the same as on Linux: copy `config.example` to `~/.config/music-viz/config`.

## Pin it

```sh
music-viz --pin center    # or top-left, top-right, bottom-left, bottom-right
music-viz --unpin
```

A pinned panel sits on the desktop below your windows, without a titlebar, and starts there every time. It's on the main screen (the one with the menu bar). Close it with the cross at its top right. See [Pin it to your desktop](README.md#pin-it-to-your-desktop).

To start it when you log in, make a launch agent in `~/Library/LaunchAgents` that runs `music-viz` (with `RunAtLoad` and `AbandonProcessGroup`), or add a login item that runs it.

## Permissions

macOS asks for these the first time. Nothing that's recorded is saved or sent anywhere.

| It asks | What for | Without it |
|---|---|---|
| **music-viz** would like to record your Mac's audio | The visualizer, and scratching | The visualizer stays flat, and scratching has only the empty record's sound |
| **Terminal** wants to control **Spotify** or **Music** | Their position, volume and covers, and the buttons | The panel uses what macOS itself says plays, without a volume |
| **Terminal** wants to control your **browser** (Safari, Chrome and such) | To find out which site plays | YouTube and SoundCloud show up as just the browser. With the browser scripts, it isn't needed |

If the first one never shows up, or the visualizer stays flat: open **System Settings > Privacy & Security > Screen & System Audio Recording**. Under **System Audio Recording Only**, click **+** and choose `mac/build/music-viz.app` in the folder you cloned. If it's still flat, add Terminal there too. Then restart the panel.

## Players

- **Spotify and Music** (Apple Music): everything, including the volume.
- **Everything else**, such as Firefox, Chrome, Safari, VLC and IINA: what macOS shows in its own Now Playing. That's one app at a time, and its buttons only work for that one.
- **YouTube and SoundCloud** in Firefox, Chrome and such: install the [browser scripts](README.md#soundcloud-and-youtube), as on Linux, for their volume, playlists and links. Violentmonkey isn't available for Safari.
- **Spicetify** should work as on Linux, see [Spotify](README.md#spotify). Copy `musicviz-nav.js` from the folder you cloned.

## Not on macOS

- Scrolling over the visualizer to change it, which a trackpad does too easily. Use the menu, the arrows or the keys, or click the visualizer.
- Moving and resizing the panel while it's popped out. Opening apps over the fullscreen panel (that's for KDE Plasma).
- A volume slider for apps that don't have one macOS can set, and for browsers without the scripts.
- Local files' own tags and folders.
- Muting a player that goes on playing while you scratch.

## Reporting a problem

Play a song, then run this and send what it prints. Look through it first: it shows what's playing, and its paths can have your user name in them.

```sh
music-viz --check
```

For a problem with the window itself, the last lines of `music-viz.log`, `mouse.log`, `visualizer.log` and `players.log` in `~/.cache/music-viz` help too.

## Update

```sh
cd music-viz
git pull
mac/install.sh
```

After the helper is built again, macOS asks once more for permission to record.

## Uninstall

```sh
rm "$(brew --prefix)/bin/music-viz"
rm -rf ~/.cache/music-viz
```

Then delete the folder. Remove **music-viz** in System Settings under **System Audio Recording Only**. The Homebrew packages stay: remove the ones you don't need with `brew uninstall`.
