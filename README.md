<div align="center">

<img src="varlik/nonespec.svg" width="80" height="80" alt="NoneSpec">

# NoneSpec

**Kasayı açmadan donanımı gösteren, test eden ve ne kadar yükseltilebileceğini söyleyen Windows aracı**

[![Lisans: AGPL-3.0](https://img.shields.io/badge/lisans-AGPL--3.0-E5262E)](LICENSE)
[![Son sürüm](https://img.shields.io/github/v/release/NoneServer/NoneSpec?label=s%C3%BCr%C3%BCm&color=2BB673)](https://github.com/NoneServer/NoneSpec/releases/latest)

Bir [noneserver](https://noneserver.com) ürünüdür.

<img src="docs/gorsel/yukseltme-rehberi.webp" alt="NoneSpec yükseltme rehberi" width="900">

</div>

## Ne yapar?

- **RAM yuvalarını gösterir:** kaç yuva var, hangisi boş, ne takılı, en fazla kaç GB, lehimli mi.
- **Yükseltme rehberi sunar:** takılabilecek işlemciler, resmî RAM hızı, boş M.2 yuvaları, PCIe nesli, alınacak modül tipi.
- **Anakart parçalarını listeler:** yonga seti, depolama, USB, ağ ve ses denetleyicileri, PCIe bağlantı hızları.
- **Donanımı test eder:** işlemci, RAM, disk hızı, disk yüzeyi, ekran kartı ve ekran paneli.
- **Sorunları söyler:** düşük hızda çalışan RAM, disk sağlığı, yıpranmış pil, son 30 günün donanım hataları.
- **HTML rapor kaydeder.**

## Kurulum

Kurulum yok. [Son sürümden](https://github.com/NoneServer/NoneSpec/releases/latest) indirip çalıştırın:

| Dosya | Kimler için |
|---|---|
| `NoneSpec_64bit.exe` | 64 bit Windows |
| `NoneSpec_32bit.exe` | Yalnızca 32 bit Windows |

Windows 7 SP1 ile 11 arasını hedefler. EXE imzasız olduğu için SmartScreen uyarısı çıkabilir; indirdiğiniz dosyayı yanındaki `.sha256` ile doğrulayabilirsiniz.

Disk yüzeyi taraması, TPM ve bazı disk değerleri yönetici izni ister.

## Kaynaktan çalıştırma

Ek kütüphane gerekmez:

```
python nonespec.py
python nonespec.py --rapor rapor.html
```

EXE üretmek için `build_exe.bat` dosyasını çalıştırın. Windows 7 desteği için Python 3.8 gerekir.

| Dosya | Görevi |
|---|---|
| `nonespec.py` | Arayüz ve rapor |
| `donanim_okuyucu.py` | SMBIOS, WMI ve ağ bilgisini okur |
| `yukseltme.py` | İşlemci ve yonga seti tabloları, yükseltme hesabı |
| `testler.py` | Testler ve canlı izleme |

## Sınırlar

- Yükseltme bilgileri platform sınırlarına dayanır. Parça almadan önce anakartınızın destek listesine bakın.
- Bazı BIOS'lar azami RAM'i ve yuvaları yanlış ya da eksik bildirir. Çelişki varsa program bunu yazar.
- RAM testi yalnızca boş belleği dener. Kesin sonuç için bilgisayarı MemTest86 ile başlatın.
- İşlemci sıcaklığı yalnızca bilgisayar ACPI üzerinden bildiriyorsa görünür.

## Gizlilik

NoneSpec internete veri göndermez. Kaydettiğiniz raporda seri numaraları, IP ve MAC adresleri bulunur; paylaşmadan önce kontrol edin.

## Katkı

Yeni işlemci veya yonga seti eklemek için `yukseltme.py` içindeki tablolara satır eklemek yeterlidir. Hata ve öneriler için [issue açın](https://github.com/NoneServer/NoneSpec/issues).

## Lisans

[AGPL-3.0](LICENSE)
