# Kod incelemesi ve düzeltmeler (7 Aralık 2026)

İlk sürüm (`c17bf2c`) Pardus 25.2 sanal makinesinde kurulup ekibin testleri
yeniden çalıştırıldı: pytest 26/26, tespit testi önerideki 4 türde sonuçları
aynen verdi (5 / 7 / 3 dosya, yavaş tür tuzakla). Ardından önerideki 4 türün
**dışında kalan**, gerçek fidye yazılımlarının kullandığı yöntemler denendi.
Bulunan açıklar, kanıtları ve düzeltmeleri aşağıdadır.

Yeniden üretmek için: `tests/vm/kacis_testi.sh` (kaçış senaryoları) ve
`tests/vm/tespit_testi.sh` (artık 6 senaryo).

## Özet

| # | Bulgu | Önem | İlk sürümde | Düzeltmeden sonra |
|---|---|---|---|---|
| 1 | Fidye yazılımı kendi kendine "İzin ver" diyebiliyor (polkit) | Kritik | 200/200 belge şifrelendi, `python3` kalıcı beyaz listeye girdi | İzin yönetici parolası istiyor; süreç donmuş kalıyor |
| 2 | "İzin ver" yorumlayıcıları (`python3`, `bash`, `rm`) kalıcı beyaz listeye ekliyor | Yüksek | Tek izin, sonraki her Python fidye yazılımını serbest bırakıyor | Bunlara yalnızca o sürece izin veriliyor |
| 3 | Atomik değiştirme (geçici dosyaya şifrele, orijinalin üzerine taşı) hiç puan almıyor | Yüksek | Yakalanmadı, 200/200 şifrelendi | Yakalandı, 0 kayıp |
| 4 | Tuzaklara dokunmayan yavaş tür hiç yakalanmıyor | Yüksek | Yakalanmadı, 200/200 şifrelendi | 60 sn'lik ikinci pencere yakalıyor, 0 kayıp |
| 5 | `pwrite` / `writev` ile yazma izlenmiyor | Yüksek | Yakalanmadı, hedeflenen 150 belgenin 150'si şifrelendi | Yakalandı, 0 kayıp |
| 6 | Beyaz listedeki `zip -m -P` ile şifreleme + silme | Orta | Yakalanmadı, hedeflenen 150 belgenin 150'si parolalı arşive taşınıp silindi | Yakalandı, 0 kayıp |
| 7 | Geri yükleme, silinmiş klasörleri root'a ait olarak yeniden oluşturuyor | Düşük | Kullanıcı geri gelen klasöre dosya kaydedemiyor | Klasörler kullanıcıya ait |

"İlk sürümde" sütunundaki sonuçlar VM'de `kacis_testi.sh` ve aşağıdaki kavram
kanıtıyla ölçüldü. pwrite, writev ve zip senaryoları yalnızca üst klasördeki 150 belgeyi hedefler (50'si `arsiv/` alt klasöründedir). Ham çıktı: `tests/vm/sonuclar/kacis_ilk_surum.csv`,
`tests/vm/sonuclar/kacis.csv`.

## 1. Fidye yazılımı kendi kendine izin verebiliyor (kritik)

**Sorun.** `tr.org.pardus.kalkan.manage` polkit işlemi `allow_active=yes` idi:
masaüstü oturumundaki **her süreç** parola girmeden `Decide(..., "izin")`
çağırabiliyordu. Fidye yazılımı da kullanıcının oturumunda çalışır. Dondurulmadan
önce `setsid` ile ayrı bir yardımcı süreç başlatırsa (dondurulan ağaca girmez),
yardımcı `kalkan-ctl karar son izin` diyerek onu çözer. "İzin" programı kalıcı
beyaz listeye de eklediği için bundan sonra hiç yakalanmaz.

**Kanıt (ilk sürüm, VM masaüstü oturumunda).** `poc_izin.sh`: yardımcı süreç
döngüde `kalkan-ctl karar son izin` dener, sonra sahte fidye yazılımı (yerinde,
gizlileri atla) başlar. Sonuç: süreç 5. dosyada donduruldu, yardımcı hemen izin
verdi, **200/200 belge şifrelendi**, `/var/lib/pardus-kalkan/beyaz_liste.json`
içine `/usr/bin/python3.13` yazıldı.

**Düzeltme.** İki ayrı polkit işlemi (`data/tr.org.pardus.kalkan.policy`,
`kalkan/dbus_api.py`):

- `tr.org.pardus.kalkan.manage` → "Sonlandır ve geri getir", "Şimdi yedek al":
  parola yok. Kötüye kullanılsa bile sonuç güvenli taraftadır.
- `tr.org.pardus.kalkan.allow` → "İzin ver": `auth_admin_keep` (yönetici parolası).

polkit sorgusu ana döngüyü kilitlemesin diye iş parçacığına taşındı;
parola penceresi açılabilsin diye `AllowUserInteraction` bayrağı verildi.

**Doğrulama.** Aynı kavram kanıtı: yardımcının izin isteği masaüstünde
"Şüpheli programın devam etmesine izin vermek için yönetici parolası gerekiyor"
penceresi açtı; parola girilmedi, fidye yazılımı donmuş kaldı. Uyarı
penceresindeki "Sonlandır ve dosyaları geri getir" parola sormadan çalıştı:
200/200 belge sağlam, beyaz liste boş.

## 2. "İzin ver" yorumlayıcıları kalıcı beyaz listeye ekliyor

**Sorun.** `engine.decide("izin")` donmuş sürecin programını (`/proc/PID/exe`)
beyaz listeye ekliyordu. Python betiğinde bu `/usr/bin/python3.13`, kabuk
betiğinde `/usr/bin/bash` olur: tek bir izin, aynı yorumlayıcıyla çalışan sonraki
**her** fidye yazılımını beyaz listeye alır. README'nin önerdiği "`rm` ile toplu
silmede İzin ver deyin" de `/usr/bin/rm`'yi kalıcı olarak beyaz listeye alıyordu.

**Düzeltme.** `config.NEVER_WHITELIST`: yorumlayıcılar, kabuklar, `rm`, `dd`,
`shred`, `openssl`, `gpg` ve kullanıcının yazabildiği klasörler (`/home`, `/tmp`,
`/dev/shm`...). Bunlara verilen izin yalnızca o kök süreç için geçerlidir
(`engine.allowed_roots`); süreç bitince unutulur. pid yeniden kullanılırsa
program yolu tutmayacağı için izin devralınmaz.

## 3. Atomik değiştirme puan almıyor

**Sorun.** Puanlar "mevcut dosyaya rastgele veri yazma", "mevcut dosyayı silme",
"mevcut dosyanın uzantısını değiştirme" içindi. Şifreli veriyi YENİ bir geçici
dosyaya yazıp `rename` ile orijinalin üzerine taşıyan fidye yazılımı bunların
hiçbirini yapmaz: geçici dosya yenidir, silme yoktur, uzantı aynıdır. Puan: 0.

**Düzeltme.** `scoring.signals_for`: süreç ağacının rastgele veri yazdığı yeni
dosyalar akılda tutulur (`Group.random_new`); bunlardan biri mevcut bir dosyanın
üzerine taşınırsa hedef dosya için `overwrite_random` (20 puan) sayılır. Düz
metinle yapılan atomik kayıt (metin editörleri) puan almaz (birim testi var).
Geri yükleme hedef dosyayı yedekten geri getirir. `sahte_fidye.py --mod atomik`
eklendi.

## 4. Gizli dosyalara dokunmayan yavaş tür

**Sorun.** 5 saniyelik pencerede 2 sn'de bir dosya en çok 60 puan eder; (d) türünü
yalnızca tuzak dosyalar yakalıyordu. Tuzaklar gizli dosyadır (`.000_...`,
`.zzz_...`); gizli dosyaları atlayan (ya da yalnızca belirli uzantıları hedefleyen)
yavaş bir fidye yazılımı hiç yakalanmıyordu. Testte (d) türü gizli dosyaları
atlamadan çalıştırıldığı için bu görünmüyordu.

**Düzeltme.** İkinci kayan pencere: 60 sn'de 200 puan (`long_window_seconds`,
`long_score_threshold`, `config.toml`'dan ayarlanabilir). 2 sn'de bir dosya →
10. dosyada (~20 sn) durur. Dakikada 3 dosya gibi çok yavaş etkinlik eşiğin
altında kalır (birim testi var). Sessiz gruplar uzun pencere dolmadan unutulmaz.

## 5. `pwrite64` / `writev` izlenmiyor

**Sorun.** eBPF programı yalnızca `write` sistem çağrısını izliyordu. Python'da
`os.pwrite` ya da `os.writev` kullanan (C'de `pwrite`, `writev`) bir fidye
yazılımının yazmaları hiç görünmüyordu. Rapor bunu "bilinen kısıt" olarak
yazmıştı; düzeltmesi küçüktü.

**Düzeltme.** `bpf/monitor.c`: `sys_enter_pwrite64`, `sys_enter_writev`,
`sys_enter_pwritev` izleme noktaları; ortak `emit_write()`. `writev`'de entropi
için ilk tampon okunur. Doğrulayıcı (verifier) programı Pardus 25.2 çekirdeğinde
(6.12.118) kabul etti.

## 6. Beyaz listedeki `zip` ile şifreleme

**Sorun.** `zip -m -P parola arsiv.zip belge_*` dosyaları parolalı arşive taşıyıp
orijinalleri siler: sistemde hazır bulunan bir araçla fidye yazılımı. `zip`
beyaz listede olduğu için hiçbir sinyali puanlanmıyordu.

**Düzeltme.** `config.DELETE_STILL_COUNTS` (`zip`, `7z*`): bu programların
yazmaları yine puanlanmaz (arşiv oluşturmak olağan iştir), ama **mevcut dosyayı
silmeleri** puanlanır. Olağan zip/7z kullanımı dosya silmez; yanlış alarm testi
yine 0.

## 7. Geri yüklenen klasörler root'a ait

**Sorun.** `backup._restore_one` eksik klasörleri `os.makedirs` ile oluşturuyordu;
servis root olduğu için klasörler `root:root` oluyordu. Fidye yazılımı bir alt
klasörü tümden silmişse, geri gelen klasöre kullanıcı artık dosya kaydedemiyordu.

**Düzeltme.** Eksik klasörler tek tek oluşturulup sahibi yedekteki dosyanın
sahibi yapılıyor. Root ile çalışan birim testi eklendi (ilk sürümde başarısız,
düzeltmeden sonra başarılı).

## Düzeltilmeyen, belgelenen kısıtlar

- **`setsid` ile dosya başına yeni oturum:** puan süreç grubu (PGID) üzerinden
  toplandığı için her dosyayı ayrı bir oturumda ayrı bir alt süreçle şifreleyen
  fidye yazılımı eşiğe ulaşmaz; yalnızca tuzaklar yakalar. Ebeveyn zinciri
  üzerinden toplamak masaüstü/terminal süreçlerini de dondurma riski taşıdığı
  için teslimden önce değiştirilmedi.
- **`mmap` ve `io_uring` ile yazma** izlenmiyor.
- **Parola penceresi taciz edebilir:** fidye yazılımının yardımcısı "izin"
  isteyerek kullanıcının karşısına parola penceresi çıkarabilir. Parola
  girilmedikçe güvenlidir; kullanıcı uyarı penceresindeki "Sonlandır"ı seçmelidir.

## Test sonuçları (düzeltilmiş sürüm, Pardus 25.2, çekirdek 6.12.118)

VirtualBox 7.2, Pardus 25.2 XFCE, 2 çekirdek, 8 GB RAM. Not: bu ölçümlerin alındığı
Windows makinesinde Hyper-V açık olduğu için VirtualBox yavaş "NEM" kipinde çalıştı;
ek yük ölçümleri ekibin ilk ölçümleriyle doğrudan karşılaştırılamaz.

| Test | Sonuç | Ham veri |
|---|---|---|
| pytest | 37 test: kullanıcıyla 36 geçti + 1 atlandı (root ister), `sudo` ile 37/37. İlk 26 test aynen geçiyor. | — |
| Tespit (6 senaryo × 10) | **60/60 durduruldu, 0 kayıp.** Ortanca etkilenen dosya: yerinde 5, kopya-sil 7, uzantı 3, yavaş 0 (tuzak), yavaş-gizli-atla 10 (uzun pencere), atomik 5. Sistem çağrısından SIGSTOP'a ortanca 22–31 ms (yavaş-gizli-atla: 45 ms), en çok 166 ms. | `tests/vm/sonuclar/tespit_inceleme.csv` |
| Kaçış (5 senaryo) | İlk sürüm **0/5**; düzeltilmiş sürüm **5/5 durduruldu, 0 kayıp** | `kacis_ilk_surum.csv`, `kacis.csv` |
| Kendi kendine izin (polkit) | İlk sürüm: 200/200 belge şifrelendi, python3 beyaz listede. Düzeltilmiş: parola penceresi çıktı, süreç donmuş kaldı, "Sonlandır" ile 200/200 sağlam | (elle, masaüstü oturumunda) |
| Yanlış alarm (7 iş, 200 MB) | 0 uyarı | `yanlis_alarm_inceleme.csv` |
| Ek yük (3 tekrar, ortanca) | 10.000 küçük dosya: kapalı 1,08 sn / açık 1,00 sn; fio: kapalı 226 / açık 232 MB/s. Tekrarlar arası oynama (fio 144–329 MB/s) farktan büyük: ölçülebilir bir yavaşlama yok. Boşta CPU %0 (en çok %1); bellek RSS ~180 MB (önceki 178 MB) | `ek_yuk_inceleme_*.txt` |
