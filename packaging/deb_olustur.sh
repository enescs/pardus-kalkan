#!/bin/bash
# Pardus'a kurulabilir .deb paketini oluşturur.
#
# Bir .deb paketi aslında iki arşivden oluşur:
#   - dosyalar: kurulunca diske nereye konacaklarsa o klasör yapısıyla
#   - DEBIAN/ : paketin adı, sürümü, bağımlılıkları (control) ve kurulum
#               sırasında çalışan betikler (postinst, prerm)
# Bu betik o klasör yapısını derleme/ altında kurar ve dpkg-deb ile paketler.
#
# Kullanım (proje kök klasöründe, Pardus'ta):  bash packaging/deb_olustur.sh
# Kurulum:                                     sudo apt install ./pardus-kalkan_0.1.0_all.deb

set -eu
cd "$(dirname "$0")/.."
VERSION=$(python3 -c 'import kalkan; print(kalkan.__version__)')
ROOT=derleme/pardus-kalkan
rm -rf derleme
mkdir -p "$ROOT"

# --- program dosyaları ---
install -d "$ROOT/usr/lib/pardus-kalkan"
cp -r kalkan gui "$ROOT/usr/lib/pardus-kalkan/"
find "$ROOT" -name __pycache__ -prune -exec rm -rf {} +
install -d "$ROOT/usr/share/pardus-kalkan/tools"
install -m 755 tools/*.py tools/*.sh "$ROOT/usr/share/pardus-kalkan/tools/"
install -d "$ROOT/usr/share/pardus-kalkan/tests"
install -m 755 tests/vm/*.sh "$ROOT/usr/share/pardus-kalkan/tests/"

# --- komutlar (/usr/bin altındaki küçük başlatıcılar) ---
install -d "$ROOT/usr/bin"
yaz_baslatici() {  # yaz_baslatici <komut adı> <python modülü>
    printf '#!/bin/sh\nexport PYTHONPATH=/usr/lib/pardus-kalkan\nexec python3 -m %s "$@"\n' "$2" > "$ROOT/usr/bin/$1"
    chmod 755 "$ROOT/usr/bin/$1"
}
yaz_baslatici pardus-kalkan-daemon kalkan.daemon
yaz_baslatici kalkan-ctl kalkan.cli
yaz_baslatici pardus-kalkan-gui gui.kalkan_gui
touch "$ROOT/usr/lib/pardus-kalkan/gui/__init__.py"
# Windows'ta düzenlenen dosyalar CRLF satır sonuyla gelebilir; bash betikleri o zaman
# çalışmaz ("$'\r': komut yok"). Paketlenen metin dosyalarını LF'ye çeviririz.
find "$ROOT" -type f \( -name '*.py' -o -name '*.sh' -o -name '*.c' \) -exec sed -i 's/\r$//' {} +

# --- sistem entegrasyonu ---
install -D -m 644 data/pardus-kalkan.service      "$ROOT/lib/systemd/system/pardus-kalkan.service"
install -D -m 644 data/tr.org.pardus.Kalkan.conf  "$ROOT/usr/share/dbus-1/system.d/tr.org.pardus.Kalkan.conf"
install -D -m 644 data/tr.org.pardus.kalkan.policy "$ROOT/usr/share/polkit-1/actions/tr.org.pardus.kalkan.policy"
install -D -m 644 data/pardus-kalkan-gui.desktop  "$ROOT/etc/xdg/autostart/pardus-kalkan-gui.desktop"
install -D -m 644 data/pardus-kalkan-gui.desktop  "$ROOT/usr/share/applications/pardus-kalkan-gui.desktop"
install -D -m 644 data/config.toml                "$ROOT/etc/pardus-kalkan/config.toml"
install -d "$ROOT/usr/share/icons/hicolor/scalable/status"
install -m 644 data/icons/*.svg                   "$ROOT/usr/share/icons/hicolor/scalable/status/"

# --- DEBIAN/ denetim dosyaları ---
install -d "$ROOT/DEBIAN"
cat > "$ROOT/DEBIAN/control" <<EOF
Package: pardus-kalkan
Version: $VERSION
Architecture: all
Maintainer: Yigit Eren Yilmaz, Enes Kerem Goksu
Section: admin
Priority: optional
Depends: python3 (>= 3.11), python3-bpfcc, bpfcc-tools, linux-headers-amd64, python3-gi, gir1.2-gtk-3.0, gir1.2-notify-0.7, gir1.2-ayatanaappindicator3-0.1, polkitd | policykit-1, dbus
Description: Davranis tabanli fidye yazilimi korumasi
 Pardus Kalkan, fidye yazilimini dosyalari sifrelerken eBPF ile yakalar,
 sureci dondurur, kullaniciya Turkce bir pencereyle sorar ve etkilenen
 dosyalari yedekten geri getirir.
EOF

# Ayar dosyası "conffile": güncellemede kullanıcının değişiklikleri ezilmez.
echo "/etc/pardus-kalkan/config.toml" > "$ROOT/DEBIAN/conffiles"

cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
# Kurulumdan sonra: D-Bus kuralını yeniden oku, servisi aç ve başlat.
set -e
if [ "$1" = configure ]; then
    systemctl reload dbus 2>/dev/null || true
    gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
    systemctl daemon-reload
    systemctl enable --now pardus-kalkan.service
fi
EOF

cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/bin/sh
# Kaldırmadan önce: servisi durdur ve kapat.
set -e
systemctl disable --now pardus-kalkan.service 2>/dev/null || true
EOF

cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
# "purge" ile tamamen kaldırılırsa yedekleri ve olay kayıtlarını da sil.
set -e
if [ "$1" = purge ]; then
    rm -rf /var/lib/pardus-kalkan
fi
EOF
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm" "$ROOT/DEBIAN/postrm"

dpkg-deb --root-owner-group --build "$ROOT" "pardus-kalkan_${VERSION}_all.deb"
echo "Hazır: pardus-kalkan_${VERSION}_all.deb"
