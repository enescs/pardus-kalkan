#!/usr/bin/env python3
"""Test için örnek belgeler oluşturur ve sonradan sağlam olup olmadıklarını denetler.

  python3 ornek_belgeler.py olustur ~/Belgeler/kalkan-test --adet 200
  python3 ornek_belgeler.py dogrula ~/Belgeler/kalkan-test

'olustur' her dosyanın SHA-256 özetini .ozetler.json dosyasına yazar ve
sahte fidye yazılımının çalışmasına izin veren .kalkan-test işaretini koyar.
'dogrula' dosyaları bu özetlerle karşılaştırır (demo adım 5: "dosya özetleri
öncesiyle karşılaştırılır").
"""

import argparse
import hashlib
import json
import os
import random
import sys

MARKER = ".kalkan-test"
MANIFEST = ".ozetler.json"
WORDS = ("belediye fatura toplantı rapor bütçe personel proje öğrenci sınav ders "
         "dilekçe tutanak karar ihale sözleşme hizmet vatandaş başvuru belge kayıt "
         "müdürlük yazı onay tarih imza tablo özet gider gelir plan").split()
EXTENSIONS = [".txt", ".md", ".csv", ".html"]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def create(folder, count, seed):
    if os.path.exists(folder):
        # Bilerek kendimiz silmiyoruz: kullanıcı haklarıyla 200 belgeyi silmek
        # Kalkan'a göre tam da fidye yazılımı davranışıdır ve dondurulurduk.
        sys.exit(f"{folder} zaten var. Önce root ile silin: sudo rm -rf '{folder}'")
    os.makedirs(os.path.join(folder, "arsiv"))
    rng = random.Random(seed)
    manifest = {}
    for i in range(count):
        sub = "arsiv" if i % 4 == 0 else ""  # bir kısmı alt klasörde
        name = f"belge_{i:03d}{rng.choice(EXTENSIONS)}"
        path = os.path.join(folder, sub, name)
        lines = [" ".join(rng.choice(WORDS) for _ in range(12)) for _ in range(rng.randint(20, 150))]
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"Belge {i}\n\n" + "\n".join(lines) + "\n")
        manifest[os.path.relpath(path, folder)] = sha256(path)
    with open(os.path.join(folder, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    open(os.path.join(folder, MARKER), "w").close()
    print(f"{count} belge oluşturuldu: {folder}")


def verify(folder):
    with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
        manifest = json.load(f)
    intact, changed, missing = [], [], []
    for rel, digest in manifest.items():
        path = os.path.join(folder, rel)
        if not os.path.exists(path):
            missing.append(rel)
        elif sha256(path) != digest:
            changed.append(rel)
        else:
            intact.append(rel)
    extra = []  # özet listesinde olmayan, görünür dosyalar (ör. *.kilitli)
    for root, _dirs, files in os.walk(folder):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), folder)
            if not name.startswith(".") and rel not in manifest:
                extra.append(rel)
    print(f"saglam={len(intact)} degismis={len(changed)} eksik={len(missing)} fazla={len(extra)}")
    for title, items in (("Değişmiş", changed), ("Eksik", missing), ("Fazla", extra)):
        for rel in items[:20]:
            print(f"  {title}: {rel}")
    return not (changed or missing or extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("komut", choices=["olustur", "dogrula"])
    parser.add_argument("klasor")
    parser.add_argument("--adet", type=int, default=200)
    parser.add_argument("--tohum", type=int, default=461)
    args = parser.parse_args()
    folder = os.path.abspath(os.path.expanduser(args.klasor))
    if args.komut == "olustur":
        create(folder, args.adet, args.tohum)
    else:
        sys.exit(0 if verify(folder) else 1)


if __name__ == "__main__":
    main()
