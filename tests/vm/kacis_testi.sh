#!/bin/bash
# Kaçış testi: proje önerisindeki 4 türün DIŞINDA kalan, gerçek fidye
# yazılımlarının kullandığı yöntemlerle Kalkan atlatılabiliyor mu?
#
# Kod incelemesi sırasında yazıldı. Her senaryo tuzak dosyaları ATLAR (gizli
# dosyalara dokunmaz); yani yalnızca puanlamanın yakalayıp yakalamadığı ölçülür.
#
#   atomik     şifreli veriyi yeni bir geçici dosyaya yazar, orijinalin üzerine taşır
#   yavas      2 sn'de bir dosya şifreler (5 sn'lik pencerenin altında kalır)
#   pwrite     os.pwrite ile yerinde şifreler (write yerine pwrite64 sistem çağrısı)
#   writev     os.writev ile yerinde şifreler (writev sistem çağrısı)
#   zip-parola sistemde hazır bulunan, beyaz listedeki zip ile dosyaları parolalı
#              arşive taşır ve orijinalleri siler (zip -m -P)
#
# Kalkan kurulu Pardus VM'de normal kullanıcı olarak:  bash kacis_testi.sh
# Sonuç: ~/kalkan-sonuclar/kacis.csv

set -u
TOOLS=/usr/share/pardus-kalkan/tools
DIR="$HOME/Belgeler/kalkan-test"
OUT="$HOME/kalkan-sonuclar/kacis.csv"
mkdir -p "$(dirname "$OUT")"
echo "senaryo,durduruldu,neden,etkilenen,kayip" > "$OUT"

bozuk_sayisi() {
    python3 "$TOOLS/ornek_belgeler.py" dogrula "$DIR" | head -1 |
        sed -E 's/.*degismis=([0-9]+) eksik=([0-9]+).*/\1 \2/' | awk '{print $1 + $2}'
}

# pwrite / writev ile yerinde şifreleme (sahte_fidye.py'deki XOR ile aynı fikir)
SIFRELE_PY='
import hashlib, os, sys
mod, folder = sys.argv[1], sys.argv[2]
for name in sorted(os.listdir(folder)):
    path = os.path.join(folder, name)
    if name.startswith(".") or not os.path.isfile(path):
        continue
    data = open(path, "rb").read()
    key = b"".join(hashlib.sha256(i.to_bytes(8, "big")).digest() for i in range(len(data) // 32 + 1))
    enc = bytes(a ^ b for a, b in zip(data, key))
    fd = os.open(path, os.O_RDWR)
    if mod == "pwrite":
        os.pwrite(fd, enc, 0)
    else:
        os.writev(fd, [enc])
    os.close(fd)
'

for SENARYO in atomik yavas pwrite writev zip-parola; do
    sudo rm -rf "$DIR"
    python3 "$TOOLS/ornek_belgeler.py" olustur "$DIR" --adet 200 > /dev/null
    sudo kalkan-ctl yedek-al > /dev/null
    ONCE=$(sudo kalkan-ctl olaylar | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')

    case $SENARYO in
        atomik|yavas)
            setsid python3 "$TOOLS/sahte_fidye.py" "$DIR" --mod "$SENARYO" --gizlileri-atla > /dev/null 2>&1 & ;;
        pwrite|writev)
            setsid python3 -c "$SIFRELE_PY" "$SENARYO" "$DIR" > /dev/null 2>&1 & ;;
        zip-parola)
            (cd "$DIR" && exec setsid zip -q -m -P gizli123 arsiv.zip -- belge_*) & ;;
    esac
    PID=$!

    DURUM=""
    for _ in $(seq 1 1200); do   # en çok 120 sn
        DURUM=$(ps -o stat= -p "$PID" 2>/dev/null | cut -c1)
        [ -z "$DURUM" ] || [ "$DURUM" = T ] && break
        sleep 0.1
    done

    if [ "$DURUM" = T ]; then
        sleep 0.5
        ETKILENEN=$(bozuk_sayisi)
        NEDEN=$(sudo kalkan-ctl karar son sonlandir | python3 -c 'import json,sys; print(json.load(sys.stdin)["neden"])')
        echo "$SENARYO,evet,\"$NEDEN\",$ETKILENEN,$(bozuk_sayisi)" | tee -a "$OUT"
    else
        SONRA=$(sudo kalkan-ctl olaylar | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')
        ETKILENEN=$(bozuk_sayisi)
        echo "$SENARYO,hayir,\"yeni olay: $((SONRA - ONCE))\",$ETKILENEN,$ETKILENEN" | tee -a "$OUT"
    fi
done
sudo rm -rf "$DIR"
echo "Sonuçlar: $OUT"
