#!/bin/bash
# Sunumda canlı gösteri için adım adım demo.
#
# Her adımda önce ne yapılacağını ve komutu ekrana yazar, Enter'a basınca
# çalıştırır. Böylece sunum sırasında komut yazmak gerekmez, izleyiciler de
# çalışan komutu görür. Kararlar (Sonlandır / İzin ver) arayüzdeki uyarı
# penceresinden verilir; betik o kararı bekler.
#
# Kullanım (Kalkan kurulu Pardus'ta, normal kullanıcı olarak):
#   bash sunum_demo.sh hazirlik   # sunumdan önce: eski denemeleri temizler
#   bash sunum_demo.sh            # sunumda: gösteri
#
# Kurulu pakette: /usr/share/pardus-kalkan/tools/sunum_demo.sh

set -u
TOOLS=/usr/share/pardus-kalkan/tools
DIR="$HOME/Belgeler/kalkan-test"

KALIN=$'\e[1m'; MAVI=$'\e[1;34m'; YESIL=$'\e[1;32m'; KIRMIZI=$'\e[1;31m'; SON=$'\e[0m'

baslik() {  # baslik "<adım adı>"
    echo
    echo "${MAVI}==================== $1 ====================${SON}"
}

anlat() {  # anlat "<açıklama>"
    echo "${KALIN}$1${SON}"
}

calistir() {  # calistir "<komut>": komutu gösterir, Enter bekler, çalıştırır
    echo
    echo "${YESIL}\$ $1${SON}"
    read -r -p "  [Enter: çalıştır] " _
    bash -c "$1"
}

bekle() {  # bekle "<mesaj>"
    echo
    read -r -p "${KALIN}$1 [Enter]${SON} " _
}

saldiri_baslat() {  # saldiri_baslat <mod> [ek seçenek]: arka planda başlatır, PID'i yazar
    echo
    echo "${YESIL}\$ python3 $TOOLS/sahte_fidye.py $DIR --mod $1 ${2:-}${SON}"
    read -r -p "  [Enter: saldırıyı başlat] " _
    # setsid: fidye yazılımı kendi oturumunda çalışsın; Kalkan yalnızca onu
    # dondursun, bu betiği değil.
    setsid python3 "$TOOLS/sahte_fidye.py" "$DIR" --mod "$1" ${2:-} > /tmp/sunum_fidye.log 2>&1 &
    PID=$!
    disown "$PID"   # bash "Süreç durduruldu" iş bildirimi basmasın
}

dondurulmayi_bekle() {  # en çok 60 sn; dondurulursa 0 döner
    for i in $(seq 1 600); do
        DURUM=$(ps -o stat= -p "$PID" 2>/dev/null | cut -c1)
        if [ "$DURUM" = T ]; then
            echo "${KIRMIZI}  Fidye yazılımı başladıktan yaklaşık ${i}00 ms sonra donduruldu (PID $PID).${SON}"
            return 0
        fi
        if [ -z "$DURUM" ]; then
            echo "${KIRMIZI}  Süreç dondurulmadan bitti! Servis çalışıyor mu? (kalkan-ctl durum)${SON}"
            return 1
        fi
        sleep 0.1
    done
    echo "${KIRMIZI}  60 sn içinde dondurulmadı.${SON}"
    return 1
}

karari_bekle() {  # uyarı penceresindeki karar verilene kadar (süreç bitene kadar) bekler
    echo
    anlat "Şimdi ekrandaki uyarı penceresinde 'Sonlandır ve dosyaları geri getir' düğmesine basın."
    echo "  (Pencere çıkmazsa başka bir uçbirimde: sudo kalkan-ctl karar son sonlandir)"
    while kill -0 "$PID" 2>/dev/null; do sleep 0.5; done
    echo "${YESIL}  Karar verildi, fidye yazılımı sonlandırıldı.${SON}"
    sleep 1
}

belgeleri_hazirla() {  # belgeleri_hazirla <adet>
    calistir "sudo rm -rf $DIR && python3 $TOOLS/ornek_belgeler.py olustur $DIR --adet $1 && sudo kalkan-ctl yedek-al"
}

# ---------------------------------------------------------------- hazırlık
if [ "${1:-}" = hazirlik ]; then
    baslik "Hazırlık"
    anlat "Eski test klasörü, olay geçmişi ve karantina silinip servis yeniden başlatılıyor."
    sudo rm -rf "$DIR" /var/lib/pardus-kalkan/olaylar /var/lib/pardus-kalkan/karantina
    sudo systemctl restart pardus-kalkan
    echo -n "Servisin hazır olması bekleniyor (ilk açılışta ~1 dk)"
    for _ in $(seq 1 120); do
        if kalkan-ctl durum 2>/dev/null | grep -q koruma_acik; then
            echo; echo "${YESIL}Hazır: koruma açık, olay geçmişi boş.${SON}"
            pgrep -f "[g]ui.kalkan_gui" > /dev/null ||
                echo "${KIRMIZI}Panel simgesi çalışmıyor: pardus-kalkan-gui &${SON}"
            exit 0
        fi
        echo -n "."; sleep 2
    done
    echo; echo "${KIRMIZI}Servis 4 dk içinde hazır olmadı: systemctl status pardus-kalkan${SON}"
    exit 1
fi

# ---------------------------------------------------------------- gösteri
if ! kalkan-ctl durum 2>/dev/null | grep -q koruma_acik; then
    echo "${KIRMIZI}Koruma açık değil. Önce: bash $0 hazirlik${SON}"
    exit 1
fi

baslik "1. Korunuyoruz"
anlat "Kalkan servisi çalışıyor. Panelde yeşil kalkan -> Durum penceresi de gösterilebilir."
calistir "kalkan-ctl durum"

baslik "2. Hızlı fidye yazılımı"
anlat "Belgeler klasöründe 200 örnek belge oluşturup yedek alıyoruz."
belgeleri_hazirla 200
anlat "Bu bizim zararsız sahte fidye yazılımımız: belgeleri şifreleyip uzantılarını .kilitli yapar."
saldiri_baslat uzanti --gizlileri-atla
if dondurulmayi_bekle; then
    anlat "Süreç öldürülmedi, SIGSTOP ile donduruldu: durum sütununda 'T'."
    calistir "ps -o pid,stat,cmd -p $PID"
    anlat "Donmadan önce şifrelediği birkaç dosya:"
    calistir "ls $DIR | grep kilitli"
    karari_bekle
fi

baslik "3. Dosyalar geri geldi"
anlat "Belgelerin SHA-256 özetleri saldırıdan önceki hâliyle karşılaştırılıyor."
calistir "python3 $TOOLS/ornek_belgeler.py dogrula $DIR"

baslik "4. Yavaş fidye yazılımı ve tuzak dosya"
anlat "Bu tür her dosyadan sonra 2 saniye bekler; kısa pencerede puan eşiğine ulaşmaz."
belgeleri_hazirla 50
anlat "Ama klasörde gizli tuzak dosyalar var:"
calistir "ls -a $DIR | grep '^\\.'"
saldiri_baslat yavas
if dondurulmayi_bekle; then
    anlat "Uyarı penceresinde neden: 'Tuzak dosyaya dokunuldu'."
    karari_bekle
fi
calistir "python3 $TOOLS/ornek_belgeler.py dogrula $DIR"

baslik "5. Olay geçmişi"
anlat "İki saldırı da kayıtlı. Panelde: kalkan -> Olay geçmişi. (Tam JSON rapor: kalkan-ctl olaylar)"
calistir "kalkan-ctl olaylar | python3 -c '
import json, sys
for o in json.load(sys.stdin):
    g = o.get(\"geri_yukleme\") or {}
    print(o[\"id\"], \"|\", o[\"durum\"], \"|\", o[\"neden\"].split(\":\")[0], \"|\",
          len(g.get(\"geri_yuklenen\", [])), \"dosya geri getirildi |\", o[\"tepki_ms\"], \"ms\")
'"

bekle "Gösteri bitti. Test klasörü silinsin mi?"
sudo rm -rf "$DIR"
echo "${YESIL}Teşekkürler.${SON}"
