#!/bin/bash
# Ek yük testi (öneri bölüm 5, "Ek yük" satırı).
#
#   1. 10.000 küçük dosya yazma süresi: Kalkan kapalı ve açıkken
#   2. fio ile ardışık yazma hızı: Kalkan kapalı ve açıkken (fio kuruluysa)
#   3. Servisin boştaki CPU ve bellek kullanımı (30 saniye)
# Hedef: %10'dan az yavaşlama; boşta %5'ten az CPU, 100 MB'tan az bellek.
#
#   bash ek_yuk_testi.sh
# Sonuç: ~/kalkan-sonuclar/ek_yuk.txt

set -u
DIR="$HOME/Belgeler/ek-yuk"
OUT="$HOME/kalkan-sonuclar/ek_yuk.txt"
mkdir -p "$(dirname "$OUT")"
: > "$OUT"

kucuk_dosyalar() {
    sudo rm -rf "$DIR"; mkdir -p "$DIR"
    python3 - "$DIR" <<'EOF'
import os, sys, time
d = sys.argv[1]
start = time.perf_counter()
for i in range(10000):
    with open(os.path.join(d, f"f{i}.txt"), "w") as f:
        f.write("pardus kalkan ek yuk testi\n" * 20)
print(f"{time.perf_counter() - start:.2f}")
EOF
}

fio_hizi() {
    command -v fio > /dev/null || { echo "fio-yok"; return; }
    sudo rm -rf "$DIR"; mkdir -p "$DIR"
    fio --name=kalkan --directory="$DIR" --rw=write --bs=4k --size=128M --end_fsync=1 \
        --output-format=terse 2>/dev/null | awk -F';' '{print $48 " KB/s"}'
}

for DURUM in kapali acik; do
    if [ $DURUM = kapali ]; then sudo systemctl stop pardus-kalkan; else sudo systemctl start pardus-kalkan; sleep 5; fi
    echo "Kalkan $DURUM: 10.000 dosya = $(kucuk_dosyalar) sn" | tee -a "$OUT"
    echo "Kalkan $DURUM: fio yazma = $(fio_hizi)" | tee -a "$OUT"
done
sudo rm -rf "$DIR"

PID=$(systemctl show -p MainPID --value pardus-kalkan)
echo "Boşta ölçüm (30 sn), servis pid=$PID" | tee -a "$OUT"
# ps'in %cpu değeri sürecin ömür boyu ortalamasıdır; biz son 5 saniyeyi
# ölçüyoruz: /proc/PID/stat içindeki CPU tikleri (utime+stime) farkı / geçen süre.
tik() { awk '{print $14 + $15}' "/proc/$PID/stat"; }
HZ=$(getconf CLK_TCK)
for _ in $(seq 1 6); do
    T1=$(tik); sleep 5; T2=$(tik)
    RSS=$(awk '/VmRSS/ {print $2}' "/proc/$PID/status")
    awk -v d=$((T2 - T1)) -v hz="$HZ" -v rss="$RSS" \
        'BEGIN {printf "  CPU %%%.2f  bellek %.1f MB\n", d / hz / 5 * 100, rss / 1024}' | tee -a "$OUT"
done
echo "Sonuçlar: $OUT"
