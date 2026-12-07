#!/bin/bash
# Tespit ve kayıp testi (öneri bölüm 5, "Tespit" ve "Kayıp" satırları).
#
# Sahte fidye yazılımının türlerini 200 belgelik test klasöründe TEKRAR kez
# çalıştırır: öneriden 4 tür (yerinde, kopya-sil, uzanti, yavas) ve inceleme
# sırasında eklenen 2 senaryo:
#   yavas-gizli-atla : yavaş tür tuzaklara dokunmaz -> 60 sn'lik uzun pencere yakalamalı
#   atomik           : geçici dosyaya şifreleyip orijinalin üzerine taşır
# Yalnızca bazı türleri çalıştırmak için: MODLAR="atomik yavas" bash tespit_testi.sh 3
# Her çalıştırmada:
#   1. temiz belgeler oluştur, yedek al
#   2. sahte fidye yazılımını başlat, dondurulmasını bekle (en çok 120 sn)
#   3. kaç belgenin bozulduğunu say (etkilenen)
#   4. "sonlandır ve geri getir" kararını ver
#   5. kaç belgenin hâlâ bozuk olduğunu say (kayıp)
#
# Kalkan kurulu Pardus VM'de normal kullanıcı olarak çalıştırın:
#   bash tespit_testi.sh [TEKRAR]        (varsayılan 10 -> 60 çalıştırma)
# Sonuç: ~/kalkan-sonuclar/tespit.csv

set -u
TEKRAR=${1:-10}
TOOLS=/usr/share/pardus-kalkan/tools
DIR="$HOME/Belgeler/kalkan-test"
OUT="$HOME/kalkan-sonuclar/tespit.csv"
mkdir -p "$(dirname "$OUT")"
# tepki_ms: olayın işlenmeye başlamasından dondurmaya kadar geçen süre.
# gercek_gecikme_ms: sistem çağrısının çekirdekte olduğu andan dondurmaya kadar
#                    (olayın halka tamponda beklediği süre dâhil).
echo "mod,tekrar,durduruldu,yakalayan,tepki_ms,gercek_gecikme_ms,etkilenen,kayip" > "$OUT"

bozuk_sayisi() {  # dogrula çıktısından değişmiş + eksik belge sayısı
    python3 "$TOOLS/ornek_belgeler.py" dogrula "$DIR" | head -1 |
        sed -E 's/.*degismis=([0-9]+) eksik=([0-9]+).*/\1 \2/' | awk '{print $1 + $2}'
}

for MOD in ${MODLAR:-yerinde kopya-sil uzanti yavas yavas-gizli-atla atomik}; do
    for i in $(seq 1 "$TEKRAR"); do
        sudo rm -rf "$DIR"
        python3 "$TOOLS/ornek_belgeler.py" olustur "$DIR" --adet 200 > /dev/null
        sudo kalkan-ctl yedek-al > /dev/null   # tuzakları yerleştirir + yedek alır

        # Tuzakları atlatıp PUANLAMAYI ölçeriz; yalnızca "yavas" türünü tuzak yakalamalı.
        EK="--gizlileri-atla"
        [ "$MOD" = yavas ] && EK=""
        ARAC_MOD=${MOD%-gizli-atla}
        # setsid: fidye yazılımı kendi oturumunda çalışsın ki dondurulan ağaç
        # yalnızca o olsun, bu test betiği değil.
        setsid python3 "$TOOLS/sahte_fidye.py" "$DIR" --mod "$ARAC_MOD" $EK > /tmp/sahte_fidye.log 2>&1 &
        PID=$!

        DURUM=""
        for _ in $(seq 1 1200); do
            DURUM=$(ps -o stat= -p "$PID" 2>/dev/null | cut -c1)
            [ -z "$DURUM" ] || [ "$DURUM" = T ] && break
            sleep 0.1
        done

        if [ "$DURUM" = T ]; then
            sleep 0.5   # halka tamponda bekleyen son olaylar işlensin
            ETKILENEN=$(bozuk_sayisi)
            sudo kalkan-ctl karar son sonlandir > /tmp/karar.json
            BILGI=$(python3 -c '
import json, sys
d = json.load(open("/tmp/karar.json"))
print("tuzak" if d["neden"].startswith("Tuzak") else "puan", d["tepki_ms"],
      d.get("gercek_gecikme_ms"), sep=",")')
            KAYIP=$(bozuk_sayisi)
            echo "$MOD,$i,evet,$BILGI,$ETKILENEN,$KAYIP" | tee -a "$OUT"
        else
            kill -9 "$PID" 2>/dev/null
            echo "$MOD,$i,hayir,,,,$(bozuk_sayisi)," | tee -a "$OUT"
        fi
    done
done
sudo rm -rf "$DIR"
echo "Sonuçlar: $OUT"
