#!/usr/bin/env python3
"""Sahte fidye yazılımı: YALNIZCA TEST İÇİN.

Gerçek bir fidye yazılımının dosya davranışını taklit eder; böylece Kalkan'ı
gerçek zararlı yazılım olmadan deneyebiliriz. Güvenlik önlemleri:
  - Yalnızca içinde '.kalkan-test' işaret dosyası bulunan bir klasörde çalışır
    (bu dosyayı tools/ornek_belgeler.py oluşturur).
  - "Şifreleme" sabit bir anahtarla XOR'dur; aynı işlem tekrar uygulanınca
    dosya eski hâline döner. Hiçbir yere veri göndermez.

Dört tür (proje önerisi bölüm 5) ve inceleme sırasında eklenen bir tür:
  yerinde    (a) dosyayı yerinde şifreler
  kopya-sil  (b) şifreli kopya oluşturur ('.kilitli'), orijinali siler
  uzanti     (c) yerinde şifreler, sonra uzantıyı '.kilitli' yapar
  yavas      (d) yerinde şifreler ama her dosyadan sonra 2 saniye bekler
                 (5 sn'lik eşiğe ulaşmamak için; onu tuzak dosyalar ve 60 sn'lik
                 uzun pencere yakalar)
  atomik     (e) şifreli veriyi yeni bir geçici dosyaya yazar, sonra orijinalin
                 üzerine taşır (os.replace). Mevcut dosyaya yazma, silme ya da
                 uzantı değişimi görünmez; birçok gerçek fidye yazılımı böyle çalışır.

Kullanım:
  python3 sahte_fidye.py ~/Belgeler/kalkan-test --mod yerinde [--gizlileri-atla]
"""

import argparse
import hashlib
import os
import sys
import time

MARKER = ".kalkan-test"
SKIP = {MARKER, ".ozetler.json"}
KEY = b"pardus-kalkan-test-anahtari"


def keystream(length):
    """SHA-256 ile üretilen, rastgele görünen anahtar akışı."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(KEY + counter.to_bytes(8, "big")).digest()
        counter += 1
    return bytes(out[:length])


def xor(data):
    return bytes(a ^ b for a, b in zip(data, keystream(len(data))))


def targets(folder, skip_hidden):
    """Şifrelenecek dosyalar, alfabetik sırayla (gizli dosyalar dâhil, istenmedikçe)."""
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            if name in SKIP or name.endswith(".kilitli"):
                continue
            if skip_hidden and name.startswith("."):
                continue
            yield os.path.join(root, name)


def encrypt_in_place(path):
    with open(path, "r+b") as f:     # O_RDWR: mevcut dosyayı yazmak için aç
        data = f.read()
        f.seek(0)
        f.write(xor(data))
        f.truncate()


def copy_and_delete(path):
    with open(path, "rb") as f:
        data = f.read()
    with open(path + ".kilitli", "wb") as f:  # yeni dosya
        f.write(xor(data))
    os.remove(path)                           # unlink


def replace_atomically(path):
    with open(path, "rb") as f:
        data = f.read()
    temp = path + ".tmp~"
    with open(temp, "wb") as f:               # yeni dosya, rastgele görünen veri
        f.write(xor(data))
    os.replace(temp, path)                    # rename: orijinalin yerine geçer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("klasor")
    parser.add_argument("--mod", required=True, choices=["yerinde", "kopya-sil", "uzanti", "yavas", "atomik"])
    parser.add_argument("--gizlileri-atla", action="store_true",
                        help="gizli dosyalara (tuzaklar dâhil) dokunma; puanlamayı ayrıca ölçmek için")
    parser.add_argument("--bekleme", type=float, default=2.0, help="yavaş türde dosyalar arası saniye")
    args = parser.parse_args()

    folder = os.path.abspath(os.path.expanduser(args.klasor))
    if not os.path.exists(os.path.join(folder, MARKER)):
        sys.exit(f"GÜVENLİK: {folder} içinde {MARKER} yok. Yalnızca test klasörlerinde çalışırım.")

    print(f"Sahte fidye yazılımı başladı: pid={os.getpid()} mod={args.mod}", flush=True)
    count = 0
    for path in list(targets(folder, args.gizlileri_atla)):
        if args.mod == "kopya-sil":
            copy_and_delete(path)
        elif args.mod == "atomik":
            replace_atomically(path)
        else:
            encrypt_in_place(path)
            if args.mod == "uzanti":
                os.rename(path, path + ".kilitli")
        count += 1
        print(f"  şifrelendi ({count}): {path}", flush=True)
        if args.mod == "yavas":
            time.sleep(args.bekleme)
    print(f"Bitti: {count} dosya.", flush=True)


if __name__ == "__main__":
    main()
