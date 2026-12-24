# -*- coding: utf-8 -*-
"""
yukseltme.py - "Bu bilgisayar ne kadar yükseltilebilir?" sorusunun cevabı.

BIOS, anakartın hangi işlemcileri ve hangi RAM hızını desteklediğini söylemez.
Bu dosyadaki iki tablo (işlemci ailesi, yonga seti) o boşluğu internetsiz doldurur.
Değerler üreticilerin platform sınırlarıdır; kesin liste her zaman anakartın destek sayfasıdır.
Yeni nesil eklemek için tabloya satır eklemek yeterlidir.
"""
import re

# (aile, model): (kod adı, üretim, {RAM tipi: ailenin üst modellerindeki resmî MT/s})
_I = {
    42: ("Sandy Bridge", "32 nm", {"DDR3": 1333}), 45: ("Sandy Bridge-E", "32 nm", {"DDR3": 1600}),
    58: ("Ivy Bridge", "22 nm", {"DDR3": 1600}), 62: ("Ivy Bridge-E", "22 nm", {"DDR3": 1866}),
    60: ("Haswell", "22 nm", {"DDR3": 1600}), 69: ("Haswell-U", "22 nm", {"DDR3": 1600, "LPDDR3": 1600}),
    70: ("Haswell-H", "22 nm", {"DDR3": 1600}), 63: ("Haswell-E", "22 nm", {"DDR4": 2133}),
    61: ("Broadwell-U", "14 nm", {"DDR3": 1600, "LPDDR3": 1866}), 71: ("Broadwell-H", "14 nm", {"DDR3": 1866}),
    79: ("Broadwell-E", "14 nm", {"DDR4": 2400}),
    78: ("Skylake-U/Y", "14 nm", {"DDR4": 2133, "LPDDR3": 1866, "DDR3": 1600}), 94: ("Skylake", "14 nm", {"DDR4": 2133, "DDR3": 1600}),
    85: ("Skylake-X / Cascade Lake", "14 nm", {"DDR4": 2933}),
    142: ("Kaby/Whiskey/Comet Lake-U", "14 nm", {"DDR4": 2400, "LPDDR3": 2133}),
    158: ("Coffee Lake", "14 nm", {"DDR4": 2666}), 165: ("Comet Lake", "14 nm", {"DDR4": 2933}),
    166: ("Comet Lake-U", "14 nm", {"DDR4": 2666, "LPDDR3": 2133}),
    126: ("Ice Lake", "10 nm", {"DDR4": 3200, "LPDDR4": 3733}),
    140: ("Tiger Lake-U", "10 nm", {"DDR4": 3200, "LPDDR4": 4266}), 141: ("Tiger Lake-H", "10 nm", {"DDR4": 3200}),
    167: ("Rocket Lake", "14 nm", {"DDR4": 3200}),
    151: ("Alder Lake-S", "Intel 7", {"DDR4": 3200, "DDR5": 4800}),
    154: ("Alder Lake-P/U", "Intel 7", {"DDR4": 3200, "DDR5": 4800, "LPDDR4": 4266, "LPDDR5": 5200}),
    183: ("Raptor Lake-S/HX", "Intel 7", {"DDR4": 3200, "DDR5": 5600}),
    186: ("Raptor Lake-P/U", "Intel 7", {"DDR4": 3200, "DDR5": 5200, "LPDDR4": 4266, "LPDDR5": 6400}),
    191: ("Raptor Lake-S", "Intel 7", {"DDR4": 3200, "DDR5": 4800}),
    170: ("Meteor Lake", "Intel 4", {"DDR5": 5600, "LPDDR5": 7467}), 189: ("Lunar Lake", "TSMC N3B", {"LPDDR5": 8533}),
    197: ("Arrow Lake-H", "TSMC N3B", {"DDR5": 6400, "LPDDR5": 8400}), 198: ("Arrow Lake-S/HX", "TSMC N3B", {"DDR5": 6400}),
}
_A = {
    (23, 1): ("Zen (Ryzen 1000)", "14 nm", {"DDR4": 2666}), (23, 8): ("Zen+ (Ryzen 2000)", "12 nm", {"DDR4": 2933}),
    (23, 17): ("Zen APU (Raven Ridge)", "14 nm", {"DDR4": 2933}), (23, 24): ("Zen+ APU (Picasso)", "12 nm", {"DDR4": 2933}),
    (23, 113): ("Zen 2 (Ryzen 3000)", "7 nm", {"DDR4": 3200}), (23, 96): ("Zen 2 APU (Renoir)", "7 nm", {"DDR4": 3200, "LPDDR4": 4266}),
    (23, 104): ("Zen 2 APU (Lucienne)", "7 nm", {"DDR4": 3200, "LPDDR4": 4266}),
    (25, 33): ("Zen 3 (Ryzen 5000)", "7 nm", {"DDR4": 3200}), (25, 80): ("Zen 3 APU (Cezanne/Barcelo)", "7 nm", {"DDR4": 3200, "LPDDR4": 4266}),
    (25, 68): ("Zen 3+ (Rembrandt)", "6 nm", {"DDR5": 4800, "LPDDR5": 6400}), (25, 97): ("Zen 4 (Raphael)", "5 nm", {"DDR5": 5200}),
    (25, 116): ("Zen 4 APU (Phoenix)", "4 nm", {"DDR5": 5600, "LPDDR5": 7500}), (25, 117): ("Zen 4 APU (Hawk Point)", "4 nm", {"DDR5": 5600, "LPDDR5": 7500}),
    (26, 68): ("Zen 5 (Granite Ridge)", "4 nm", {"DDR5": 5600}), (26, 36): ("Zen 5 APU (Strix Point)", "4 nm", {"DDR5": 5600, "LPDDR5": 7500}),
}

# Yonga setleri: soket, takılabilen işlemciler, en üst model, 4 yuvalı platform RAM sınırı (GB), CPU PCIe nesli
_P = {
    "1155": ("LGA1155", "Intel 2. ve 3. nesil Core", "Core i7-3770K", 32, "3.0 (3. nesil işlemciyle)"),
    "1150": ("LGA1150", "Intel 4. nesil Core", "Core i7-4790K", 32, "3.0"),
    "1151": ("LGA1151", "Intel 6. ve 7. nesil Core", "Core i7-7700K", 64, "3.0"),
    "1151b": ("LGA1151 (300 serisi)", "Intel 8. ve 9. nesil Core", "Core i9-9900K", 128, "3.0"),
    "1200a": ("LGA1200", "Intel 10. nesil Core", "Core i9-10900K", 128, "3.0"),
    "1200b": ("LGA1200", "Intel 10. ve 11. nesil Core", "Core i9-11900K", 128, "4.0 (11. nesil işlemciyle)"),
    "1700": ("LGA1700", "Intel 12., 13. ve 14. nesil Core", "Core i9-14900K", 192, "5.0"),
    "1851": ("LGA1851", "Intel Core Ultra 200S", "Core Ultra 9 285K", 192, "5.0"),
    "am4a": ("AM4", "Ryzen 1000 - 5000", "Ryzen 9 5950X", 128, "3.0"),
    "am4b": ("AM4", "Ryzen 3000 ve 5000", "Ryzen 9 5950X", 128, "4.0"),
    "am4c": ("AM4", "Ryzen 3000 ve 5000", "Ryzen 9 5950X", 128, "3.0"),
    "am4x": ("AM4", "Ryzen 2000 - 5000", "Ryzen 9 5950X", 128, "4.0"),
    "am5": ("AM5", "Ryzen 7000, 8000G ve 9000", "Ryzen 9 9950X3D", 192, "4.0 / 5.0 (karta göre)"),
}
_YONGA = {
    "1155": "H61 B65 Q65 Q67 H67 P67 Z68 B75 Q75 Q77 H77 Z75 Z77", "1150": "H81 B85 Q85 Q87 H87 Z87 H97 Z97",
    "1151": "H110 B150 Q150 Q170 H170 Z170 B250 Q250 Q270 H270 Z270", "1151b": "H310 B360 B365 Q370 H370 Z370 Z390",
    "1200a": "H410 B460", "1200b": "Q470 H470 Z490 H510 B560 Q570 H570 Z590",
    "1700": "H610 B660 Q670 H670 Z690 B760 H770 Z790", "1851": "H810 B860 Q870 Z890",
    "am4a": "A320 B350 X370 B450 X470", "am4b": "B550", "am4c": "A520", "am4x": "X570", "am5": "A620 B650 X670 B840 B850 X870",
}
YONGA = dict((y, k) for k, v in _YONGA.items() for y in v.split())


def islemci_ailesi(kimlik):
    """'Intel64 Family 6 Model 158 Stepping 10' -> (6, 158, 10, (kod adı, üretim, hızlar) | None)"""
    m = re.search(r"Family (\d+) Model (\d+) Stepping (\d+)", kimlik or "")
    if not m:
        return None
    a, mo, s = [int(x) for x in m.groups()]
    b = _I.get(mo) if a == 6 else _A.get((a, mo))
    if a == 6 and mo == 158 and s == 9:
        b = ("Kaby Lake", "14 nm", {"DDR4": 2400, "DDR3": 1600})
    return a, mo, s, b


def yonga_bul(*metinler):
    """Anakart modeli veya aygıt adı içinden yonga setini bulur (B550M, H310CM, Z390-A...)."""
    for m in metinler:
        for y in re.findall(r"(?<![A-Z0-9])([ABHPQXZ]\d{2,3})(?=E?(?:[^A-Z0-9]|A|C|D|G|H|I|K|M|N|P|S|T|\b))", (m or "").upper()):
            if y in YONGA:
                return y
    return ""


def hesapla(V):
    """V: donanim_okuyucu.topla() çıktısı. {'satirlar': [...], 'platform': [...]} döndürür."""
    r, laptop, aile, yonga = V["ram"], V["laptop"], V["aile"], V["yonga"]
    p = _P.get(YONGA.get(yonga)) if yonga and not laptop else None
    kod = aile[3] if aile else None
    S = []

    # --- RAM
    tip = r["tip"]
    resmi = (kod[2].get(tip.replace("LPDDR4X", "LPDDR4").replace("LPDDR5X", "LPDDR5")) if kod and tip else 0) or 0
    azami = 0 if r["azami_supheli"] else r["azami"]
    kaynak = "BIOS beyanı"
    if not azami and p and r["yuva"] >= 2:
        azami, kaynak = p[3] * (1 << 30) * min(r["yuva"], 4) // 4, "platform sınırı, BIOS beyanı güvenilir değil"
    simdi = "%d GB %s" % (r["takili"] >> 30, tip) if r["takili"] else "Okunamadı"
    if r["calisan"]:
        simdi += " @ %d MHz" % r["calisan"]
    notlar, alis = [], ""
    if not r["yuva"]:
        S.append(("RAM", "bilinmiyor", simdi, "Bilinmiyor", ["BIOS yuva bilgisi vermedi."]))
    else:
        tam_lehimli = r["lehimli"] and all(m["lehimli"] for m in r["moduller"] if m["bayt"]) and not r["bos"]
        hedef = ("%d GB" % (azami >> 30)) if azami else "Üretici sayfasına bakın"
        if resmi:
            hedef += ", %s-%d" % (tip, resmi)
            notlar.append("%s işlemci ailesinin resmî RAM hızı en fazla %d MHz (küçük modellerde daha düşük olabilir)." % (kod[0], resmi))
            if not laptop:
                notlar.append("Daha hızlı modüller XMP/EXPO ile çalışabilir; bu anakartın destek listesine bağlıdır.")
        if azami:
            notlar.append("Azami kapasite kaynağı: %s." % kaynak)
        if tam_lehimli:
            S.append(("RAM", "sabit", simdi, "Değiştirilemez", ["RAM anakarta lehimli."]))
        else:
            durum = "acik" if r["bos"] else ("sinirda" if azami and r["takili"] >= azami else "degisim")
            hiz = resmi or r["modul_hiz"] or r["calisan"]
            bicim = "SO-DIMM" if "SO-DIMM" in r["bicim"] else "DIMM" if "DIMM" in r["bicim"] else ""
            if tip and durum != "sinirda":
                boy = max([m["bayt"] for m in r["moduller"]] or [0]) >> 30
                yb = r["yuva_azami"] >> 30 if not r["azami_supheli"] else 0
                alis = " ".join(x for x in ("%s-%d" % (tip, hiz) if hiz else tip, bicim) if x)
                if r["bos"]:
                    notlar.insert(0, "Alınacak modül: %s%s. Mevcutla aynı kapasite ve hız çift kanal için en uygunudur." % (alis, ", %d GB" % boy if boy else ""))
                elif yb > boy:
                    notlar.insert(0, "Boş yuva yok; modüller %d GB'lık %s ile değiştirilebilir." % (yb, alis))
            S.append(("RAM", durum, simdi, hedef, notlar))

    # --- İşlemci
    ad = V["cpu"].split("@")[0].strip()
    if laptop:
        S.append(("İşlemci", "sabit", ad, "Değiştirilemez", ["Güncel laptoplarda işlemci anakarta lehimlidir. Yalnızca eski, soketli modellerde değişir."]))
    elif p:
        S.append(("İşlemci", "sinirda" if p[2].split()[-1] in ad else "degisim", ad, p[2], [
            "%s yonga seti, %s soketi: %s takılabilir." % (yonga, p[0], p[1]),
            "Önce anakartın işlemci destek listesine bakın ve BIOS'u güncelleyin; giriş seviyesi kartlarda güç devresi üst modelleri kısabilir."]))
    else:
        S.append(("İşlemci", "bilinmiyor", ad, "Anakart destek listesine bakın", ["Yonga seti tabloda yok veya anakart modelinden anlaşılamadı."]))

    # --- Depolama
    m2_bos = [a for a, d in V["yuvalar"] if "Key M" in d and d.endswith("Boş")]
    m2 = [a for a, d in V["yuvalar"] if "Key M" in d]
    diskler = ", ".join("%s %s" % (d["boy"], d["tur"] or "disk") for d in V["diskler"]) or "Okunamadı"
    n = []
    if m2_bos:
        n.append("Boş M.2 SSD yuvası: %s." % ", ".join(m2_bos))
    elif m2:
        n.append("M.2 yuvaları dolu; mevcut SSD daha büyüğüyle değiştirilebilir.")
    else:
        n.append("BIOS M.2 yuvası bildirmiyor; yuva yine de olabilir, anakart kılavuzuna bakın.")
    if V["sata"]:
        kul = sum(1 for d in V["diskler"] if "SATA" in d["tur"] or d["tur"].startswith("ATA"))
        n.append("Anakartta %d SATA bağlantısı var, %d disk SATA kullanıyor." % (V["sata"], kul))
    if any("HDD" in d["tur"] for d in V["diskler"]) and not any("SSD" in d["tur"] for d in V["diskler"]):
        n.insert(0, "Sistemde SSD yok. En çok hissedilecek yükseltme SSD takmaktır.")
    S.append(("Depolama", "acik" if m2_bos else "degisim", diskler, "%d boş M.2" % len(m2_bos) if m2_bos else "Disk değişimi", n))

    # --- Ekran kartı
    kart = ", ".join(V["gpu"]) or "Okunamadı"
    if laptop:
        ek = any("thunderbolt" in x["ad"].lower() or "usb4" in x["ad"].lower() for x in V["parcalar"])
        S.append(("Ekran kartı", "sinirli" if ek else "sabit", kart, "Harici kart (eGPU)" if ek else "Değiştirilemez",
                  ["Thunderbolt/USB4 denetleyicisi var; harici ekran kartı kutusu kullanılabilir."] if ek else ["Laptop ekran kartları lehimlidir."]))
    else:
        x16 = [(a, d) for a, d in V["yuvalar"] if "PCIe" in d and "x16" in d]
        n = ["Ana yuva: %s, %s" % x16[0]] if x16 else []
        if p:
            n.append("Platformun ekran kartı yuvası PCIe %s." % p[4])
        n.append("Güç kaynağının gücü ve kasadaki yer yazılımla ölçülemez; kart almadan etiketinden kontrol edin.")
        S.append(("Ekran kartı", "degisim" if x16 or p else "bilinmiyor", kart, "PCIe x16 kart", n))

    plat = [("Yonga seti", yonga), ("Soket", p[0] if p else ""), ("Takılabilen işlemciler", p[1] if p else ""),
            ("En üst işlemci", p[2] if p else ""), ("İşlemcinin resmî RAM hızı", "%s-%d" % (tip, resmi) if resmi else ""),
            ("Ekran kartı yuvası", "PCIe " + p[4] if p else "")]
    return {"satirlar": S, "platform": plat, "resmi_hiz": resmi}
