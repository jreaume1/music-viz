pkgname=music-viz-git
pkgver=r32.21a35ac
pkgrel=1
pkgdesc="Now-playing terminal panel with a spinning record, controls and cava"
arch=('any')
url='https://github.com/jreaume1/music-viz'
license=('MIT')
makedepends=('git')
provides=('music-viz')
conflicts=('music-viz')
depends=('bash' 'kitty' 'cava' 'playerctl' 'imagemagick' 'ffmpeg' 'python' 'curl' 'libpulse' 'util-linux' 'procps-ng' 'systemd' 'xdg-utils' 'otf-font-awesome')
optdepends=('libkscreen: --pin on KDE Plasma'
            'ttf-firacode-nerd: font used by the original'
            'qt6-tools: raise app windows on KDE Plasma'
            'pipewire-pulse: audio capture and volume on PipeWire'
            'firefox: the browser buttons (any other browser works too: browser in the config)'
            'elisa: Elisa button'
            'dolphin: show local files')
source=("music-viz-src::git+$url.git")
sha256sums=('SKIP')

pkgver() {
  cd music-viz-src
  printf "r%s.%s" "$(git rev-list --count HEAD)" "$(git rev-parse --short HEAD)"
}

package() {
  cd music-viz-src
  local share="$pkgdir/usr/share/music-viz"
  install -Dm755 music-viz "$pkgdir/usr/bin/music-viz"
  install -d "$share"
  install -m755 ./*.sh ./*.py "$share/"
  install -m644 ./*.js ./*.html cava.conf session.conf config.example "$share/"
  install -Dm644 -t "$share/themes" themes/*.theme
  install -Dm644 -t "$share/sources" sources/*.source
  install -Dm644 -t "$share/sources/optional" sources/optional/*.source
  install -Dm644 music-viz.desktop "$pkgdir/usr/share/applications/music-viz.desktop"
  install -Dm644 README.md "$pkgdir/usr/share/doc/music-viz/README.md"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
