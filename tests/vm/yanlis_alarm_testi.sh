#!/bin/bash
# Yanlış alarm testi (öneri bölüm 5, "Yanlış alarm" satırı).
#
# Günlük işleri korunan klasörlerde yapar ve her birinden sonra yeni olay
# (uyarı) oluşup oluşmadığına bakar. Hedef: 0 yanlış alarm.
#
#   bash yanlis_alarm_testi.sh [VERI_MB]   (varsayılan 200 MB; öneri 1024 MB der,
#                                           dizüstü bilgisayarı yormamak için küçük başlıyoruz)
# Firefox ile 30 dakika gezinme otomatikleştirilmedi; elle yapılır.
# Sonuç: ~/kalkan-sonuclar/yanlis_alarm.csv

set -u
VERI_MB=${1:-200}
B="$HOME/Belgeler"
VERI="$B/yanlis-alarm-veri"
OUT="$HOME/kalkan-sonuclar/yanlis_alarm.csv"
mkdir -p "$(dirname "$OUT")" "$HOME/Resimler"
echo "is,yeni_olay" > "$OUT"

olay_sayisi() { sudo kalkan-ctl olaylar | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'; }

dene() {  # dene "ad" komut...
    local AD=$1; shift
    local ONCE=$(olay_sayisi)
    "$@" > /dev/null 2>&1
    sleep 1
    local YENI=$(( $(olay_sayisi) - ONCE ))
    echo "$AD,$YENI" | tee -a "$OUT"
    [ "$YENI" -gt 0 ] && sudo kalkan-ctl karar son izin > /dev/null   # testi sürdür
}

echo "Test verisi hazırlanıyor ($VERI_MB MB)..."
sudo rm -rf "$VERI" "$B/arsiv.zip" "$B/arsiv.tar.gz" "$B/lo-cikti" "$B/click" "$HOME/Resimler/kopya"
mkdir -p "$VERI/belgeler" "$VERI/fotograflar"
python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py olustur "$VERI/belgeler/metin" --adet 50 > /dev/null
# Fotoğraflar sıkıştırılmış veridir (yüksek entropi): rastgele baytla taklit ediyoruz.
ADET=$(( VERI_MB / 2 ))
for i in $(seq 1 "$ADET"); do head -c 2M /dev/urandom > "$VERI/fotograflar/IMG_$i.jpg"; done
sudo kalkan-ctl yedek-al > /dev/null   # veriler artık "mevcut dosya"

dene "zip ile sikistirma"        zip -qr "$B/arsiv.zip" "$VERI"
dene "tar.gz ile sikistirma"     tar czf "$B/arsiv.tar.gz" "$VERI"
dene "LibreOffice 50 belge kaydetme" soffice --headless --convert-to odt --outdir "$B/lo-cikti" "$VERI"/belgeler/metin/*.*
dene "LibreOffice ayni belgeleri yeniden kaydetme" soffice --headless --convert-to odt --outdir "$B/lo-cikti" "$VERI"/belgeler/metin/*.*
dene "fotograf klasoru kopyalama" cp -r "$VERI/fotograflar" "$HOME/Resimler/kopya"
dene "git clone"                 git clone -q https://github.com/pallets/click.git "$B/click"
dene "apt upgrade"               sudo apt-get -y -qq upgrade

sudo rm -rf "$VERI" "$B/arsiv.zip" "$B/arsiv.tar.gz" "$B/lo-cikti" "$B/click" "$HOME/Resimler/kopya"
echo "Sonuçlar: $OUT"
