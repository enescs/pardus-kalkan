# Pardus Kalkan

Davranış tabanlı fidye yazılımı koruması. BİL461 projesi:
Yiğit Eren Yılmaz (231101069), Enes Kerem Göksu (241101008).

Kalkan, kullanıcı haklarıyla çalışan bir fidye yazılımını dosyaları şifrelerken
yakalar, **dondurur** (SIGSTOP), kullanıcıya **Türkçe bir pencereyle sorar**, ve
"Sonlandır" seçilirse sürecin dokunduğu dosyaları **yedekten geri getirir**.

## Nasıl çalışır (tek paragraf)

Çekirdekte çalışan küçük bir eBPF programı her dosya açma, yazma, yeniden
adlandırma ve silme işlemini görür ve root olarak çalışan servise iletir. Servis
her süreç ağacı için bir **şüphe puanı** tutar: mevcut bir dosyaya yazmak,
yazılan verinin rastgele görünmesi (yüksek entropi), mevcut dosyayı silmek ve
uzantısını değiştirmek puan getirir. Son 5 saniyedeki puan 100'ü ya da son 60
saniyedeki puan 200'ü geçerse veya süreç gizli bir **tuzak dosyaya** dokunursa
ağaç dondurulur ve arayüze D-Bus ile haber verilir. Yedekler `/var/lib/pardus-kalkan` altındadır; oraya yalnızca root
yazabildiği için fidye yazılımı yedeklere ulaşamaz.

```
 fidye yazılımı (kullanıcı)          Kalkan arayüzü (kullanıcı, GTK)
        │ sistem çağrıları                  ▲ D-Bus: uyarı / karar
        ▼                                   │
 ┌──────────────┐  halka tampon   ┌──────────────────┐   ┌──────────────┐
 │ eBPF izleyici│ ──────────────► │  karar servisi   │◄─►│ yedekleme    │
 │ (çekirdek)   │                 │  (root)          │   │ (root)       │
 └──────────────┘                 └──────────────────┘   └──────────────┘
                                    │ SIGSTOP / SIGKILL / SIGCONT
                                    ▼
                               fidye yazılımı
```

## Dosya haritası

| Dosya | Ne yapar | Ders konusu |
|---|---|---|
| `kalkan/bpf/monitor.c` | openat, write/pwrite64/writev/pwritev, rename, unlink izleme noktaları; olayları halka tampona yazar | Sistem çağrıları, çekirdek/kullanıcı alanı, eBPF doğrulayıcısı |
| `kalkan/monitor.py` | eBPF programını BCC ile yükler; göreli yolları ve fd → dosya eşlemesini çözer | Dosya tanımlayıcıları, /proc |
| `kalkan/events.py` | Olayın Python karşılığı | |
| `kalkan/scoring.py` | Shannon entropisi, puan kuralları, 5 ve 60 saniyelik kayan pencereler | |
| `kalkan/decoys.py` | Tuzak dosyaları yerleştirir, tanır | |
| `kalkan/responder.py` | Kök süreci ve süreç ağacını bulur; SIGSTOP/SIGCONT/SIGKILL | Süreçler, süreç grupları, sinyaller |
| `kalkan/backup.py` | Sabit bağlantılı artımlı yedek; hedefli geri yükleme | Dosya sistemleri, inode, hard link |
| `kalkan/engine.py` | Karar motoru: olay → puan → dondur → karar | |
| `kalkan/dbus_api.py` | D-Bus arabirimi ve polkit denetimi | Süreçler arası iletişim, yetki ayrımı |
| `kalkan/daemon.py` | Hepsini bağlayan systemd servisi | |
| `kalkan/cli.py` | `kalkan-ctl` komutu | |
| `gui/kalkan_gui.py` | Panel simgesi, uyarı penceresi, olay geçmişi | |
| `tools/sahte_fidye.py` | 5 türlü zararsız sahte fidye yazılımı (yalnızca test klasöründe çalışır) | |
| `tools/ornek_belgeler.py` | 200 örnek belge oluşturur, özetleriyle doğrular | |
| `tools/sunum_demo.sh` | Sunum/video için aşağıdaki senaryoyu adım adım yürüten betik | |
| `tests/test_*.py` | Linux gerektirmeyen otomatik testler (pytest) | |
| `tests/vm/*.sh` | Pardus VM'de tespit, kaçış, yanlış alarm ve ek yük ölçümleri | |
| `packaging/deb_olustur.sh` | `.deb` paketini oluşturur | |
| `data/` | systemd birimi, D-Bus ve polkit kuralları, ayar dosyası | |

## Puan kuralları

| Sinyal | Puan | Neden |
|---|---|---|
| Mevcut bir dosyaya rastgele görünen veri yazma (entropi ≥ 6.0) | 20 | Şifreli veri rastgele görünür |
| Rastgele veri yazılmış yeni bir dosyayı mevcut bir dosyanın üzerine taşıma | 20 | "Geçici dosyaya şifrele, orijinalin yerine koy" (atomik değiştirme) |
| Mevcut bir dosyayı silme | 15 | "Şifreli kopya oluştur, orijinali sil" türü |
| Mevcut bir dosyanın uzantısını değiştirme | 20 | `.odt` → `.kilitli` |
| Tuzak dosyaya dokunma | anında | Meşru bir programın oraya yazması için neden yok |

"Mevcut dosya" = son yedekte bulunan dosya. Yeni dosya oluşturmak ve mevcut
dosyaya düz (rastgele görünmeyen) veri yazmak puan getirmez; bu yüzden zip, cp,
git clone ve belge kaydetme gibi işler alarm üretmez. Bilinen programlar
(LibreOffice, Firefox, tar, zip...) ayrıca beyaz listededir; listede programın
**adı** değil **gerçek yolu** (`/proc/PID/exe`) aranır, çünkü ad taklit edilebilir.
Tek istisna: `zip` ve `7z` beyaz listede olsa da **dosya sildiklerinde** puan alırlar,
çünkü dosyaları parolalı arşive taşıyıp orijinalleri silebilirler (`zip -m -P`).

İki pencere vardır: 5 saniyede 100 puan (hızlı saldırı) ve 60 saniyede 200 puan
(yavaş saldırı). Sahte fidye yazılımı türleri: (a) yerinde şifreleme 5., (b)
kopyala-sil 7., (c) şifrele+uzantı 3., (e) atomik değiştirme 5. dosyada durur.
(d) yavaş tür (2 sn'de bir dosya) 5 saniyelik eşiğe hiç ulaşmaz: tuzaklara
dokunuyorsa ilk dosyada tuzak yakalar (tuzak adları alfabede en başa ve en sona
düşecek şekilde seçildi), gizli dosyaları atlıyorsa 10. dosyada uzun pencere yakalar.

## Hedef sistem ve gereksinimler

| | |
|---|---|
| Hedef sürüm | Pardus 25 XFCE (Debian 13 tabanlı), amd64. Pardus 25.2 üzerinde denendi. |
| Çekirdek | eBPF halka tamponu ve izleme noktaları için Linux 5.8 veya üstü (Pardus 25: 6.12) |
| Donanım | En az 2 çekirdek, 2 GB RAM (test VM'i: 2 çekirdek, 4 GB RAM, 30 GB disk) |
| Yetki | Kurulum için `sudo`. Servis root, arayüz normal kullanıcı olarak çalışır. |
| Disk | Yedekler için korunan klasörlerin boyutu kadar boş yer (`/var/lib/pardus-kalkan`) |

Gerekli paketler (`.deb` kurulurken otomatik gelir; tamamı Pardus depolarındadır):

| Paket | Ne için |
|---|---|
| `python3` (≥ 3.11) | Servis, arayüz ve araçlar |
| `python3-bpfcc`, `bpfcc-tools` | eBPF programını derleyip yüklemek (BCC) |
| `linux-headers-amd64` (çalışan çekirdekle aynı sürüm) | BCC'nin eBPF programını derleyebilmesi |
| `python3-gi`, `gir1.2-gtk-3.0` | GTK 3 arayüzü |
| `gir1.2-notify-0.7` | Masaüstü bildirimleri (libnotify) |
| `gir1.2-ayatanaappindicator3-0.1` | Panel simgesi |
| `polkitd`, `dbus` | Yetki denetimi ve servis–arayüz iletişimi |

Kaynaktan derleme için ek bir araç gerekmez (`dpkg-deb` her Pardus'ta vardır).
Otomatik testler için: `python3-pytest`.

## Kurulum (Pardus 25)

Çekirdek başlık dosyalarının çalışan çekirdekle aynı sürümde olması gerekir.
Önce sistemi güncelleyip yeniden başlatın:

```
sudo apt update && sudo apt full-upgrade -y
sudo reboot
```

Sonra kaynak kod klasöründe paketi oluşturup kurun. Teslim zip'inde kaynak kod
`source_code/` klasöründedir; bu README'deki tüm dosya yolları o klasöre göredir:

```
unzip PardusKalkan.zip -d PardusKalkan && cd PardusKalkan/source_code
bash packaging/deb_olustur.sh
sudo apt install ./pardus-kalkan_0.1.0_all.deb
```

`apt` eksik bağımlılıkları (BCC, çekirdek başlıkları, GTK...) Pardus depolarından
kendisi indirir. Kurulum servisi başlatır. Servis her açılışta eBPF programını
derler; bu, kurulumdan sonraki ilk açılışta **~1 dakika**, sonraki açılışlarda
birkaç saniye sürer ve bu sürede koruma yoktur. Şu komut durum bilgisini
yazdırıyorsa koruma açıktır:

```
systemctl status pardus-kalkan          # "active (running)" görünmeli
kalkan-ctl durum                        # "durum": "koruma_acik"
```

Arayüz (paneldeki yeşil kalkan) bir sonraki oturum açılışında kendiliğinden
gelir; hemen görmek için `pardus-kalkan-gui &`. Uyarı penceresindeki kararlar
polkit ile denetlenir: bilgisayarın başındaki kullanıcı **Sonlandır ve dosyaları
geri getir**'i parola girmeden seçebilir; **İzin ver** ise yönetici parolası ister.
Fidye yazılımı da kullanıcının oturumunda çalışır: İzin ver parola istemeseydi,
donmuş fidye yazılımının önceden başlattığı ikinci bir süreç `kalkan-ctl karar son
izin` diyerek onu çözebilirdi. SSH gibi uzak bir oturumdan karar için
`sudo kalkan-ctl karar ...` kullanılır.

İzin verilen program kalıcı beyaz listeye eklenir. Yorumlayıcılar ve kabuklar
(`python3`, `bash`, `perl`...), `rm`, `openssl`, `gpg` ve kullanıcının yazabildiği
klasörlerdeki (`/home`, `/tmp`) programlar eklenmez; bunlarda izin yalnızca o an
donmuş olan sürece verilir. Aksi hâlde `python3`'e verilen tek bir izin, sonraki
her Python fidye yazılımını da beyaz listeye almak olurdu.

Komut satırı:

```
kalkan-ctl durum
kalkan-ctl olaylar
sudo kalkan-ctl karar son sonlandir     # ya da: izin
sudo kalkan-ctl yedek-al
journalctl -u pardus-kalkan -f          # servis günlüğü
```

Kaldırma: `sudo apt remove pardus-kalkan` (yedekleri de silmek için `purge`).

## Temel işlevlerin kullanımı

| İşlev | Nasıl |
|---|---|
| Korumanın açık olduğunu görmek | Paneldeki yeşil kalkan simgesi → **Durum**; ya da `kalkan-ctl durum` |
| Korunan klasörleri değiştirmek | `/etc/pardus-kalkan/config.toml` → `sudo systemctl restart pardus-kalkan` |
| Hemen yedek almak | Panel simgesi → **Şimdi yedek al**; ya da `sudo kalkan-ctl yedek-al` (normalde 10 dakikada bir kendiliğinden) |
| Şüpheli programa karar vermek | Açılan uyarı penceresinde **Sonlandır ve dosyaları geri getir** ya da **İzin ver** |
| Geçmiş olaylara bakmak | Panel simgesi → **Olay geçmişi**; ya da `kalkan-ctl olaylar`. Raporlar: `/var/lib/pardus-kalkan/olaylar/*.json` |
| Karantinadaki (şifreli) dosyalar | `/var/lib/pardus-kalkan/karantina/<olay_no>/` |

## Örnek senaryo (adım adım)

Bu senaryo zararsız sahte fidye yazılımıyla, yalnızca test klasöründe çalışır.

1. 200 örnek belge oluşturun ve Kalkan'ın onları yedeklemesini sağlayın:
   ```
   python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py olustur ~/Belgeler/kalkan-test --adet 200
   sudo kalkan-ctl yedek-al
   python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py dogrula ~/Belgeler/kalkan-test
   ```
   Son komut `saglam=200 degismis=0 eksik=0 fazla=0` yazmalı.

2. Sahte fidye yazılımını çalıştırın (belgeleri şifreleyip uzantılarını `.kilitli` yapar):
   ```
   python3 /usr/share/pardus-kalkan/tools/sahte_fidye.py ~/Belgeler/kalkan-test --mod uzanti --gizlileri-atla
   ```
   Birkaç dosyadan sonra çıktı durur: süreç donduruldu.

3. Başka bir uçbirimde sürecin durdurulmuş (`T`) olduğunu görün:
   ```
   ps -o pid,stat,cmd -C python3
   ```

4. Ekranda Türkçe uyarı penceresi açılır: program adı, neden ve dokunduğu dosyalar
   listelenir. **Sonlandır ve dosyaları geri getir**'e basın.

5. Belgelerin eski hâline döndüğünü özetlerle doğrulayın:
   ```
   python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py dogrula ~/Belgeler/kalkan-test
   ```
   Yine `saglam=200 ... fazla=0` yazmalı; `.kilitli` dosyalar karantinaya taşınmıştır.

6. Yavaş türü deneyin (her dosyadan sonra 2 sn bekler, 5 saniyelik eşiğe ulaşmaz):
   ```
   sudo rm -rf ~/Belgeler/kalkan-test
   python3 /usr/share/pardus-kalkan/tools/ornek_belgeler.py olustur ~/Belgeler/kalkan-test
   sudo kalkan-ctl yedek-al
   python3 /usr/share/pardus-kalkan/tools/sahte_fidye.py ~/Belgeler/kalkan-test --mod yavas
   ```
   Gizli tuzak dosyaya dokunduğu anda (ilk dosyada) yakalanır; pencerede neden
   olarak "Tuzak dosyaya dokunuldu" yazar. Aynı komuta `--gizlileri-atla` eklenirse
   tuzaklara dokunmaz; bu kez ~20 saniye sonra 10. dosyada "Yavaş saldırı" nedeniyle
   yakalanır.

Aynı senaryo sunum ya da video için tek betikle de yürütülebilir; her adımda
komutu gösterir, Enter'a basınca çalıştırır ve uyarı penceresindeki kararı bekler:
```
bash /usr/share/pardus-kalkan/tools/sunum_demo.sh hazirlik   # önce: eski denemeleri temizler
bash /usr/share/pardus-kalkan/tools/sunum_demo.sh
```

Not: test klasörünü silmek için `sudo rm -rf` kullanın. Kullanıcı haklarıyla 200
belgeyi silmek Kalkan'a göre fidye yazılımı davranışıdır ve dondurulursunuz.

## Testler

Mantık testleri (kaynak kod klasöründe; Pardus'ta `sudo apt install python3-pytest`,
Windows'ta `python -m pytest tests`). Sembolik bağlantı/FIFO güvenlik testleri
yalnızca Linux'ta çalışır, Windows'ta atlanır:

```
python3 -m pytest tests
```

Pardus VM'de (paket kuruluyken, normal kullanıcıyla):

```
bash /usr/share/pardus-kalkan/tests/tespit_testi.sh      # 6 senaryo x 10 çalıştırma
bash /usr/share/pardus-kalkan/tests/kacis_testi.sh       # atomik, yavaş, pwrite, writev, zip -m -P
bash /usr/share/pardus-kalkan/tests/yanlis_alarm_testi.sh
bash /usr/share/pardus-kalkan/tests/ek_yuk_testi.sh
```

Sonuçlar `~/kalkan-sonuclar/` altına yazılır. Test betikleri sahte fidye yazılımını
çalıştırdığı için gerçek belgelerin olduğu bir bilgisayarda değil, sanal makinede
çalıştırılmalıdır.

### Sanal makinede deneme

Testlerimiz VirtualBox 7.2'de şu ayarlarla yapıldı: Pardus 25.2 XFCE ISO'su, 2 çekirdek,
4 GB RAM, 30 GB disk, ekran kartı **VBoxSVGA** (varsayılan VMSVGA kartında Pardus 25
açılışta siyah ekranda takılıyor). Kurulumdan sonra yukarıdaki "Kurulum" adımları
aynen uygulanır. Bir şeyler ters giderse geri dönebilmek için kurulumdan hemen sonra
VirtualBox'ta anlık görüntü (snapshot) almanızı öneririz.
Ek yük testi `fio` paketini kullanır (yoksa o ölçüm atlanır): `sudo apt install fio`.

### Pardus 25.2'de alınan sonuçlar (6 Aralık 2026)

Ham veriler `tests/vm/sonuclar/` klasöründedir; ayrıntı teknik raporun 7. bölümünde.

| Test | Sonuç |
|---|---|
| pytest | Pardus'ta 26/26 başarılı (Windows'ta 22 başarılı, 4 Linux'a özgü test atlanır) |
| Tespit (4 tür × 10) | 40/40 durduruldu, geri yüklemeden sonra 0 kayıp; ortanca etkilenen dosya: yerinde 5, kopyala-sil 7, uzantı 3, yavaş 0 (tuzak); sistem çağrısından dondurmaya ortanca ~25 ms, en çok 49 ms |
| Temiz kurulum | Paket kaldırılıp teslim zip'inden bu README'deki adımlarla kuruldu; örnek senaryo adım adım çalıştı (200/200 belge geri geldi) |
| Yanlış alarm (200 MB veri, 7 iş) | 0 uyarı |
| Ek yük (7 tekrarın ortancası) | 10.000 küçük dosya +%4; fio ardışık yazma −%12 (VM'de gürültü yüksek); boşta CPU %0; bellek RSS ~178 MB (~80 MB'ı LLVM/clang kitaplıkları) |

### Kod incelemesinden sonra (7 Aralık 2026)

İnceleme sırasında bulunan 7 açık ve düzeltmeleri `docs/INCELEME.md` içindedir.
Düzeltilmiş sürümle bütün testler Pardus 25.2'de (çekirdek 6.12.118) yeniden çalıştırıldı:

| Test | Sonuç |
|---|---|
| pytest | 37 test: 36 başarılı + 1 atlandı (root ister); `sudo` ile 37/37 |
| Tespit (6 senaryo × 10) | 60/60 durduruldu, 0 kayıp; ortanca etkilenen dosya: yerinde 5, kopyala-sil 7, uzantı 3, yavaş 0 (tuzak), yavaş + gizlileri atla 10 (uzun pencere), atomik 5 |
| Kaçış (atomik, yavaş, pwrite, writev, zip -m -P) | İlk sürüm 0/5 yakaladı; düzeltilmiş sürüm 5/5, 0 kayıp |
| Yanlış alarm (200 MB veri, 7 iş) | 0 uyarı |
| Ek yük (3 tekrar) | Ölçüm gürültüsü içinde fark yok; bellek RSS ~180 MB |

## Bilinen sınırlar

- Son yedekten sonra oluşturulup şifrelenen dosyalar kurtarılamaz (karantinaya
  alınır). Yedek aralığı `config.toml` içinden kısaltılabilir.
- Kullanıcının kendi belgelerini `rm` ile toplu silmesi de şüpheli sayılır;
  pencerede "İzin ver" denerek (yönetici parolasıyla) geçilebilir.
- Root yetkisiyle çalışan fidye yazılımı kapsam dışıdır.
- eBPF tarafı `write`, `pwrite64`, `writev` ve `pwritev` çağrılarını izler; `mmap`
  ile ve `io_uring` ile yazma izlenmez. Ek yükü azaltmak için her açık dosyada
  yalnızca ilk 4 yazmaya bakar.
- Puan süreç grubu (PGID) üzerinden toplanır. Her dosya için `setsid` ile YENİ bir
  oturumda ayrı bir alt süreç başlatan fidye yazılımında her alt süreç ayrı
  sayılır ve hızlı pencerenin eşiğine ulaşmaz (tuzak dosyalar yine yakalar).
- BCC, eBPF programını servis her açıldığında derler: bu sürede (kurulumdan sonra
  ilk açılışta ~50 sn, sonra 2–20 sn) koruma yoktur. LLVM kitaplıkları yüzünden
  bellek kullanımı ~178 MB'tır.
- Servis olayları bir kuyruktan (halka tampon) işler. İşleme geride kalırsa (ör.
  servis yeni açılmışken) süreç tespitten sonra birkaç dosya daha şifreleyebilir;
  bunlar da yedekten geri getirilir.
- Yalnızca x86_64 (amd64) için denenmiştir.

## Kullanılan bileşenler

eBPF (Linux çekirdeği, GPL-2.0), BCC / python3-bpfcc (Apache-2.0), PyGObject /
GTK 3 ve libnotify (LGPL-2.1+), Ayatana AppIndicator. Karşılaştırılan projelerin
(Talus, ebpfangel, Linux SecureGuard) kodu kullanılmamıştır.
