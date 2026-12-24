<div align="center">

<img src="varlik/nonespec.svg" width="96" height="96" alt="NoneSpec">

# NoneSpec

**Kasayı açmadan donanımı gösteren, test eden ve ne kadar yükseltilebileceğini söyleyen Windows aracı**

[![Lisans: AGPL-3.0](https://img.shields.io/badge/lisans-AGPL--3.0-E5262E)](LICENSE)
[![Son sürüm](https://img.shields.io/github/v/release/NoneServer/NoneSpec?label=s%C3%BCr%C3%BCm&color=2BB673)](https://github.com/NoneServer/NoneSpec/releases/latest)

Bir [@noneserver](https://noneserver.com) ürünüdür.

[İndir](https://github.com/NoneServer/NoneSpec/releases/latest) · [Özellikler](#özellikler) · [Testler](#testler) · [Rapor](#html-rapor) · [noneserver.com](https://noneserver.com)

<img src="docs/gorsel/kapak.webp" alt="NoneSpec" width="900">

</div>

## Özellikler

| Bölüm | Ne gösterir? |
|---|---|
| **RAM** | Dolu ve boş yuvalar, takılı modüller, azami kapasite, çalışan hız, lehimli olup olmadığı |
| **Yükseltme rehberi** | Takılabilecek işlemciler, resmî RAM hızı, boş M.2 yuvaları, alınacak modül tipi |
| **Anakart parçaları** | Yonga seti, depolama, USB, ağ ve ses denetleyicileri, PCIe bağlantı hızları |
| **Yuvalar ve bağlantılar** | Her yuvanın ve bağlantının ne işe yaradığı |
| **İşlemci** | Kod adı, üretim teknolojisi, mikrokod, önbellek, komut setleri |
| **Diskler ve pil** | Sağlık durumu, sıcaklık, çalışma süresi, yıpranma |
| **Tespitler** | Düşük hızda çalışan RAM, donanım hataları, beklenmedik kapanmalar |

### Bu bilgisayar ne kadar yükseltilebilir?

Her parçanın şu anki durumu ve üst sınırı yan yana:

<img src="docs/gorsel/yukseltme-rehberi.webp" alt="Yükseltme rehberi" width="900">

<table>
<tr>
<td width="50%"><img src="docs/gorsel/ozet.webp" alt="Özet sayfası"><br><b>Özet:</b> RAM yuvaları, canlı değerler ve tespitler</td>
<td width="50%"><img src="docs/gorsel/yuvalar.webp" alt="Yuvalar ve bağlantılar"><br><b>Yuvalar:</b> hangisi boş, hangisi ne işe yarar</td>
</tr>
<tr>
<td><img src="docs/gorsel/anakart-parcalari.webp" alt="Anakart parçaları"><br><b>Anakart parçaları:</b> denetleyiciler ve bağlantı hızları</td>
<td><img src="docs/gorsel/testler.webp" alt="Testler"><br><b>Testler:</b> tek tek veya sırayla</td>
</tr>
</table>

## Testler

| Test | Nasıl çalışır? |
|---|---|
| İşlemci | Bütün çekirdekleri yükler, her hesabın sonucunu doğrular, yavaşlamayı yakalar |
| RAM | Boş belleğe 6 farklı desen yazar, geri okuyup karşılaştırır |
| Disk hızı | Windows önbelleğini atlayarak ölçer, yazdığı veriyi doğrular |
| Disk yüzeyi | Diski yalnızca okuyarak bozuk bölge arar |
| Ekran kartı | OpenGL ile yük bindirir, çizilen kareleri denetler |
| Ekran paneli | Ölü piksel ve leke aramak için tam ekran düz renkler gösterir |

## HTML rapor

Tespitler, test sonuçları, yükseltme rehberi ve bütün donanım tek dosyada:

<img src="docs/gorsel/rapor.webp" alt="HTML rapor" width="760">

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

[AGPL-3.0](LICENSE). Geliştiren: [@noneserver](https://noneserver.com)
