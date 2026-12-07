# Demo videosu çekim senaryosu (8–10 dakika)

Şartname: 8–10 dakika, yalnızca slayt değil, yazılımın gerçek bir senaryoda
çalıştığı gösterilmeli. Ekran kaydı için Windows'ta **Win + Alt + R** (Xbox Game
Bar) ya da OBS Studio kullanılabilir; VirtualBox penceresini tam ekran yapın
(sağ Ctrl + F). Sesli anlatımı kayıt sırasında ya da sonradan ekleyebilirsiniz.

**Çekimden önce hazırlık:**

1. Kalkan kurulu ve çalışıyor olsun (`systemctl status pardus-kalkan`).
2. Eski test klasörü ve testlerden kalan olay geçmişi silinmiş olsun (Sahne 7'de
   olay geçmişinde yalnızca videodaki saldırılar görünsün):
   ```
   sudo rm -rf ~/Belgeler/kalkan-test /var/lib/pardus-kalkan/olaylar /var/lib/pardus-kalkan/karantina
   sudo systemctl restart pardus-kalkan
   ```
   Panelde yeşil kalkan yoksa: `pardus-kalkan-gui &`.
3. İki Uçbirim penceresi açın: solda "kullanıcı", sağda "gözlemci".
4. Yazı boyutunu büyütün: Uçbirim'de Ctrl + "+".

Her sahnede **ne gösterileceği** ve **ne söyleneceği** yazılı. Süreler yaklaşıktır.

---

## Sahne 1 — Problem (0:00–1:00)

**Ekran:** Pardus masaüstü; bir slayt ya da README'nin başı.

**Anlatım:** "Pardus Kalkan, BİL461 projemiz. Fidye yazılımı kullanıcının
dosyalarını şifrelemek için root yetkisine ihtiyaç duymaz: bir e-posta ekindeki
betik, Belgeler klasörünüzdeki her şeyi şifreleyebilir. İmza tabanlı
antivirüsler yeni bir betiği tanımaz. Kalkan ise davranışa bakar: kısa sürede çok
sayıda dosyayı rastgele görünen veriyle değiştiren süreci yakalar, dondurur, size
sorar ve dosyalarınızı geri getirir."

## Sahne 2 — Mimari (1:00–2:15)

**Ekran:** Rapordaki mimari şema (Şekil 1).

**Anlatım:** Dört parça:
- Çekirdekte eBPF izleyici, dosya sistem çağrılarını görür.
- Root olarak çalışan karar servisi puanlar ve dondurur.
- Yalnızca root'un yazabildiği yedekler.
- Kullanıcı oturumunda GTK arayüzü; servisle D-Bus üzerinden konuşur.

"Fidye yazılımı kullanıcı haklarıyla çalışır; servise ve yedeklere dokunamaz."

## Sahne 3 — Kurulum (2:15–3:15)

**Ekran:**
```
sudo apt install ./pardus-kalkan_0.1.0_all.deb
systemctl status pardus-kalkan
kalkan-ctl durum
```
Paneldeki yeşil kalkan simgesi → **Durum** penceresi.

**Anlatım:** "Tek bir .deb paketiyle kuruluyor; systemd servisi açılışta
kendiliğinden başlıyor. Korunan klasörler Belgeler, Masaüstü ve Resimler. İlk
yedek alındı ve tuzak dosyalar yerleştirildi."

## Sahne 4 — Saldırı ve dondurma (3:15–5:00)

**Ekran (kullanıcı uçbirimi):**
```
python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py olustur ~/Belgeler/kalkan-test --adet 200
sudo kalkan-ctl yedek-al
```
Dosya yöneticisinde (Thunar) klasörü açın, birkaç belgeyi açıp içeriğini gösterin.
```
python3 /usr/share/pardus-kalkan/tools/sahte_fidye.py ~/Belgeler/kalkan-test --mod uzanti --gizlileri-atla
```
**Gözlemci uçbirimi:**
```
ps -o pid,stat,cmd -C python3
```

**Anlatım:** "Bu bizim yazdığımız zararsız sahte fidye yazılımı. Belgeleri
şifreleyip uzantılarını .kilitli yapıyor. Birkaç dosyadan sonra durdu. ps
çıktısında durumu T: SIGSTOP ile dondurulmuş, öldürülmemiş. Ekranda Türkçe uyarı
çıktı: program adı, nedeni (şüphe puanı) ve dokunduğu dosyalar."

## Sahne 5 — Geri getirme (5:00–6:15)

**Ekran:**
- Uyarı penceresinde **Sonlandır ve dosyaları geri getir** → bildirim.
- Thunar'da `.kilitli` dosyaların kaybolduğunu gösterin; bir belgeyi açın.
```
python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py dogrula ~/Belgeler/kalkan-test
```

**Anlatım:** "Süreç SIGKILL ile sonlandırıldı. Yalnızca bu sürecin dokunduğu
dosyalar, saldırıdan önceki yedekten geri yüklendi; şifreli kopyalar karantinaya
taşındı. SHA-256 özetleri öncesiyle aynı: 200 belgenin 200'ü sağlam."

## Sahne 6 — Yavaş fidye yazılımı ve tuzak dosya (6:15–7:30)

**Ekran:**
```
sudo rm -rf ~/Belgeler/kalkan-test
python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py olustur ~/Belgeler/kalkan-test
sudo kalkan-ctl yedek-al
ls -a ~/Belgeler/kalkan-test | head
python3 /usr/share/pardus-kalkan/tools/sahte_fidye.py ~/Belgeler/kalkan-test --mod yavas
```

**Anlatım:** "Bu tür her dosyadan sonra 2 saniye bekliyor, 5 saniyelik pencerede
puan eşiğine ulaşmıyor (60 saniyelik uzun pencere onu ancak 10. dosyada yakalardı). Ama klasörde gizli tuzak dosyalar var; ls -a ile görünüyorlar. Hiçbir
meşru programın bunlara yazması için neden yok. Fidye yazılımı ilk dosyada
tuzağa dokundu ve hemen donduruldu." Pencerede neden olarak "Tuzak dosyaya
dokunuldu" yazdığını gösterin. **Sonlandır**'a basın.

## Sahne 7 — Yanlış alarm yok (7:30–8:30)

**Ekran:**
```
cd ~/Belgeler && zip -qr arsiv.zip kalkan-test && cp -r kalkan-test kopya
```
LibreOffice Writer'da bir belge açıp kaydedin.
```
kalkan-ctl olaylar
```
Panel simgesi → **Olay geçmişi**.

**Anlatım:** "Sıkıştırma, kopyalama ve belge kaydetme gibi günlük işler uyarı
üretmiyor; çünkü puan yalnızca mevcut dosyaları bozan işlemlere veriliyor, yeni
dosya oluşturmaya değil. Olay geçmişinde yalnızca iki saldırı var. Her olayın
JSON raporu bilgi işlem birimine iletilebilir."

## Sahne 8 — Test sonuçları ve kapanış (8:30–9:30)

**Ekran:** Rapordaki test tabloları (7. bölüm).

**Anlatım:**
- Dört tür × 10 = 40 çalıştırmanın hepsi durduruldu, geri yüklemeden sonra hiç dosya
  kaybolmadı; ortanca etkilenen dosya 5 / 7 / 3 / 0. Günlük işlerde (zip, tar,
  LibreOffice, kopyalama, git clone, apt upgrade) hiç yanlış alarm çıkmadı. Ek yük:
  küçük dosyalarda %4, büyük ardışık yazmada ~%12 yavaşlama; boşta CPU %0.
- Kod incelemesi: önerideki türlerin dışındaki yöntemlerle (atomik değiştirme,
  tuzakları atlayan yavaş tür, pwrite/writev, parolalı zip, fidye yazılımının
  kendine "izin" vermesi) 7 açık bulundu ve düzeltildi; sonrasında 60/60 durdurma,
  kaçış testi 5/5, hepsinde 0 kayıp. "İzin ver" artık yönetici parolası istiyor.
- Bilinen kısıtlar: son yedekten sonraki değişiklikler kurtarılamaz, root yetkili
  fidye yazılımı kapsam dışı, bellek kullanımı ~178 MB (hedef 100 MB'tı).
- Kim neyi geliştirdi.
- "Teşekkürler."

---

**İpucu:** Her sahneyi ayrı kaydedip sonra birleştirmek, tek seferde 10 dakika
kesintisiz çekmekten çok daha kolaydır. Hata olursa yalnızca o sahneyi yeniden
çekersiniz. Sahne 4 ve 6'dan önce `sudo rm -rf ~/Belgeler/kalkan-test` ile
temizleyin.
