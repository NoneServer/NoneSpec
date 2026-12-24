# -*- coding: utf-8 -*-
"""
testler.py - Gerçek yük bindiren ve sonucu doğrulayan testler.

Her test bir Gorev nesnesi alır: gorev.yaz() ekrana satır basar, gorev.ilerle() çubuğu
oynatır, gorev.dur işaretlenirse test en kısa sürede çıkar.
Test fonksiyonları (seviye, özet) döndürür. seviye: iyi / dikkat / kotu / bilgi

Python yavaş bir dildir ama ağır işi C kütüphaneleri yapar (hashlib, zlib, msvcrt).
Onlar çalışırken Python kilidi (GIL) bırakılır, yani bütün çekirdekler gerçekten yüklenir.
"""
import ctypes
import hashlib
import os
import random
import struct
import threading
import time
import uuid
import zlib
from ctypes import wintypes as wt

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
crt = ctypes.CDLL("msvcrt")
MB = 1 << 20

k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
k32.VirtualLock.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
k32.GetCurrentProcess.restype = wt.HANDLE
k32.SetProcessWorkingSetSize.argtypes = [wt.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteFile.argtypes = k32.ReadFile.argtypes
k32.SetFilePointerEx.argtypes = [wt.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
crt.memcmp.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
crt.memcpy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
crt.memcpy.restype = ctypes.c_void_p
GECERSIZ = ctypes.c_void_p(-1).value


class Gorev(object):
    def __init__(self, yaz, ilerle):
        self.yaz, self.ilerle, self.dur = yaz, ilerle, threading.Event()


class BellekDurumu(ctypes.Structure):
    _fields_ = [("boy", wt.DWORD), ("yuzde", wt.DWORD)] + [
        (x, ctypes.c_ulonglong) for x in ("toplam", "bos", "sayfa_t", "sayfa_b", "sanal_t", "sanal_b", "ek")]


def bellek():
    b = BellekDurumu()
    b.boy = ctypes.sizeof(b)
    k32.GlobalMemoryStatusEx(ctypes.byref(b))
    return b


def ayir(n):
    return k32.VirtualAlloc(None, n, 0x3000, 0x04)  # COMMIT|RESERVE, okunur-yazılır


def birak(p):
    k32.VirtualFree(p, 0, 0x8000)


def paralel(n, is_):
    """is_(no) fonksiyonunu n iş parçacığında çalıştırır, hepsini bekler; hata olursa yukarı iletir."""
    hatalar = []

    def sar(no):
        try:
            is_(no)
        except Exception as e:  # iş parçacığındaki hata sessizce kaybolmasın
            hatalar.append(e)
    ts = [threading.Thread(target=sar, args=(i,), daemon=True) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    if hatalar:
        raise hatalar[0]


# ------------------------------------------------------------------ canlı izleme
class Izleyici(object):
    """İşlemci yükü, gerçek frekans, RAM ve sıcaklık. Alınamayan değer None döner."""

    def __init__(self, taban_mhz):
        self.taban, self.onceki = taban_mhz, None
        self.sorgu = self.perf = self.isi = None
        try:
            p = self.pdh = ctypes.WinDLL("pdh")
            s = ctypes.c_void_p()
            if p.PdhOpenQueryW(None, None, ctypes.byref(s)) == 0:
                self.sorgu = s
                self.perf = self._ekle(r"\Processor Information(_Total)\% Processor Performance")
                self.isi = self._ekle(r"\Thermal Zone Information(*)\Temperature")
                p.PdhCollectQueryData(s)
        except (OSError, AttributeError):
            pass
        self.nv = None
        try:
            nv = ctypes.CDLL("nvml.dll")
            h = ctypes.c_void_p()
            if nv.nvmlInit_v2() == 0 and nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) == 0:
                self.nv, self.nvh = nv, h
        except (OSError, AttributeError):
            pass

    def _ekle(self, yol):
        c = ctypes.c_void_p()
        return c if self.pdh.PdhAddEnglishCounterW(self.sorgu, ctypes.c_wchar_p(yol), None, ctypes.byref(c)) == 0 else None

    def oku(self):
        r = {"cpu": None, "mhz": None, "cpu_isi": None, "gpu": None, "gpu_isi": None, "ram": bellek().yuzde}
        z = [wt.FILETIME() for _ in range(3)]
        if k32.GetSystemTimes(*[ctypes.byref(x) for x in z]):
            bos, cek, kul = [(x.dwHighDateTime << 32) + x.dwLowDateTime for x in z]
            if self.onceki:
                top = (cek + kul) - self.onceki[1]
                if top > 0:
                    r["cpu"] = max(0, min(100, round(100.0 * (1 - (bos - self.onceki[0]) / float(top)))))
            self.onceki = (bos, cek + kul)
        if self.sorgu and self.pdh.PdhCollectQueryData(self.sorgu) == 0:
            if self.perf and self.taban:
                d = (ctypes.c_double * 2)()  # PDH_FMT_COUNTERVALUE: durum + double, 16 bayt
                if self.pdh.PdhGetFormattedCounterValue(self.perf, 0x200, None, ctypes.byref(d)) == 0 and d[1] > 0:
                    r["mhz"] = int(self.taban * d[1] / 100)
            if self.isi:
                r["cpu_isi"] = self._isi_oku()
        if self.nv:
            t, y = ctypes.c_uint(), (ctypes.c_uint * 2)()
            if self.nv.nvmlDeviceGetTemperature(self.nvh, 0, ctypes.byref(t)) == 0:
                r["gpu_isi"] = t.value
            if self.nv.nvmlDeviceGetUtilizationRates(self.nvh, ctypes.byref(y)) == 0:
                r["gpu"] = y[0]
        return r

    def _isi_oku(self):
        class Oge(ctypes.Structure):
            _fields_ = [("ad", ctypes.c_wchar_p), ("durum", ctypes.c_ulonglong), ("deger", ctypes.c_double)]
        boy, adet = wt.DWORD(0), wt.DWORD(0)
        f = self.pdh.PdhGetFormattedCounterArrayW
        f(self.isi, 0x200, ctypes.byref(boy), ctypes.byref(adet), None)
        if not boy.value:
            return None
        t = ctypes.create_string_buffer(boy.value)
        if f(self.isi, 0x200, ctypes.byref(boy), ctypes.byref(adet), t):
            return None
        c = [o.deger - 273.15 for o in ctypes.cast(t, ctypes.POINTER(Oge))[:adet.value]]
        c = [x for x in c if 5 < x < 125]
        return round(max(c)) if c else None


# ------------------------------------------------------------------ işlemci
def cpu_testi(g, saniye, izle):
    """Bilinen veriyi tekrar tekrar özetler/sıkıştırır; tek bir farklı sonuç bile hesap hatası demektir."""
    n = os.cpu_count() or 1
    veri = os.urandom(MB)
    metin = (b"%d Donanim Rontgeni " * 20000) % tuple(range(20000))
    dogru, dogru_z = hashlib.sha512(veri).digest(), zlib.crc32(zlib.compress(metin, 6))
    is_boyu = (len(veri) + len(metin)) / 1e6
    sayac, hata = [0] * n, [0] * n

    def yuk(no, bitis):
        while time.perf_counter() < bitis and not g.dur.is_set():
            if hashlib.sha512(veri).digest() != dogru or zlib.crc32(zlib.compress(metin, 6)) != dogru_z:
                hata[no] += 1
            sayac[no] += 1

    g.yaz("Tek çekirdek ölçülüyor (5 sn)")
    t0 = time.perf_counter()
    yuk(0, t0 + 5)
    tek = sayac[0] * is_boyu / (time.perf_counter() - t0)
    if g.dur.is_set():
        return "bilgi", "Durduruldu."
    g.yaz("Tek çekirdek: %.0f MB/sn. Şimdi %d iş parçacığı, %d sn tam yük." % (tek, n, saniye))
    sayac[0] = 0
    ornek, frek, t0 = [], [], time.perf_counter()
    calisan = threading.Thread(target=lambda: paralel(n, lambda no: yuk(no, t0 + saniye)), daemon=True)
    calisan.start()
    onceki, son_yazi, ot = 0, t0, t0
    while calisan.is_alive():
        calisan.join(1)
        simdi, top = time.perf_counter(), sum(sayac)
        if simdi - ot > .9:
            ornek.append((top - onceki) * is_boyu / (simdi - ot))
            onceki, ot = top, simdi
        m = izle()
        if m.get("mhz"):
            frek.append(m["mhz"])
        gecen = simdi - t0
        g.ilerle(gecen / saniye, "%d / %d sn" % (min(gecen, saniye), saniye))
        if simdi - son_yazi >= 15:
            son_yazi = simdi
            ek = ", %d MHz" % m["mhz"] if m.get("mhz") else ""
            ek += ", %d °C (ACPI)" % m["cpu_isi"] if m.get("cpu_isi") else ""
            g.yaz("%4d sn: %.0f MB/sn%s, hata %d" % (gecen, ornek[-1] if ornek else 0, ek, sum(hata)))
    cok = sum(sayac) * is_boyu / (time.perf_counter() - t0)
    ozet = "Tek çekirdek %.0f MB/sn, bütün çekirdekler %.0f MB/sn (%.1f kat)." % (tek, cok, cok / tek if tek else 0)
    if frek:
        ozet += " Yük altında frekans %d-%d MHz." % (min(frek), max(frek))
    if sum(hata):
        return "kotu", "%d HESAP HATASI. İşlemci, RAM, voltaj veya hız aşırtma kararsız. %s" % (sum(hata), ozet)
    if g.dur.is_set():
        return "bilgi", "Durduruldu, o ana kadar hata yok. " + ozet
    if len(ornek) >= 30:
        uc = len(ornek) // 5
        bas, son = sum(ornek[:uc]) / uc, sum(ornek[-uc:]) / uc
        if son < bas * .85:
            return "dikkat", "Hesap hatası yok ama performans %%%d düştü; ısınma veya güç sınırı olabilir. %s" % (100 - 100 * son / bas, ozet)
    return "iyi", "Hesap hatası yok. " + ozet


# ------------------------------------------------------------------ RAM
def ram_testi(g, yuzde, tur):
    """Boş RAM'i ayırıp altı desenle yazar, HEPSİ yazıldıktan sonra okuyup karşılaştırır."""
    PARCA = 32 * MB
    b = bellek()
    pay = max(700 * MB, b.toplam // 10)  # Windows'a bırakılan pay
    hedef = min(int(b.bos * yuzde / 100.0), max(0, b.bos - pay))
    if ctypes.sizeof(ctypes.c_void_p) == 4:
        hedef = min(hedef, 1400 * MB)
        g.yaz("32 bit sürüm en fazla yaklaşık 1,4 GB test edebilir. 64 bit Windows'ta 64 bit EXE kullanın.")
    if hedef < PARCA:
        return "dikkat", "Test için yeterli boş RAM yok. Açık programları kapatıp yeniden deneyin."
    k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), hedef + 64 * MB, hedef + 256 * MB)
    bloklar, parcalar, kilitli = [], [], True
    n = min(os.cpu_count() or 1, 8)
    kaynak = ayir(2 * MB)
    hatalar, kilit = [], threading.Lock()
    try:
        while len(parcalar) * PARCA < hedef and not g.dur.is_set():
            p = ayir(PARCA)
            if not p:
                break
            parcalar.append(p)
            kilitli = bool(k32.VirtualLock(p, PARCA)) and kilitli
            bloklar.extend(p + i * MB for i in range(PARCA // MB))
        toplam = len(bloklar)
        if not toplam:
            return "dikkat", "RAM ayrılamadı."
        g.yaz("%d MB ayrıldı, %d iş parçacığı.%s" % (
            toplam, n, "" if kilitli else " Bellek kilitlenemedi; bir kısmı disk takasına düşebilir."))
        desenler = [("0x00", b"\x00"), ("0xFF", b"\xff"), ("0xAA", b"\xaa"), ("0x55", b"\x55"),
                    ("rastgele", None), ("rastgele tersi", None)]
        rast, adim, adimlar = b"", 0, tur * len(desenler) * 2
        # Rastgele desende her blok kaynağın farklı yerinden kopyalanır; adres hatası böyle yakalanır.
        for t in range(tur):
            for ad, bayt in desenler:
                if bayt:
                    ctypes.memmove(kaynak, bayt * (2 * MB), 2 * MB)
                else:
                    if ad == "rastgele":
                        rast = os.urandom(2 * MB)
                    else:
                        rast = rast.translate(bytes(255 - i for i in range(256)))
                    ctypes.memmove(kaynak, rast, 2 * MB)
                for is_ in ("yaz", "oku"):
                    def yap(no):
                        for i in range(no, toplam, n):
                            if g.dur.is_set():
                                return
                            src, hed = kaynak + (i * 64) % MB, bloklar[i]
                            if is_ == "yaz":
                                crt.memcpy(hed, src, MB)
                            elif crt.memcmp(hed, src, MB):
                                bul = _farklar(hed, src)
                                with kilit:
                                    hatalar.append((ad, i, bul))
                            if no == 0 and i % (n * 16) == 0:
                                g.ilerle((adim + i / float(toplam)) / adimlar, "Tur %d/%d, desen %s" % (t + 1, tur, ad))
                    paralel(n, yap)
                    adim += 1
                    if g.dur.is_set():
                        s = "%d hatalı blok." % len(hatalar) if hatalar else "o ana kadar hata yok."
                        return ("kotu" if hatalar else "bilgi"), "Durduruldu, " + s
            g.yaz("Tur %d bitti, hatalı blok: %d" % (t + 1, len(hatalar)))
            for ad, i, f in hatalar[:5]:
                g.yaz("  Hata: desen %s, blok %d, %s" % (ad, i, f))
    finally:
        for p in parcalar:
            birak(p)
        birak(kaynak)
        k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)
    hiz = _ram_hizi(n)
    if hatalar:
        return "kotu", "%d MB test edildi, %d HATALI BLOK. Modülleri tek tek takıp tekrarlayın." % (toplam, len(hatalar))
    return "iyi", "%d MB, %d tur, 6 desen: hata yok. Kopyalama hızı yaklaşık %.1f GB/sn." % (toplam, tur, hiz)


def _farklar(a, b):
    x, y = ctypes.string_at(a, MB), ctypes.string_at(b, MB)
    f = [i for i in range(MB) if x[i] != y[i]]
    if not f:
        return "ikinci okumada düzeldi (geçici okuma hatası)"
    return "%d bayt farklı, ilki +0x%X: beklenen %02X, okunan %02X" % (len(f), f[0], y[f[0]], x[f[0]])


def _ram_hizi(n):
    n, boy = min(n, 4), 64 * MB
    tamp = [ayir(boy) for _ in range(n * 2)]
    try:
        if not all(tamp):
            return 0.0
        for p in tamp:
            ctypes.memset(p, 1, boy)
        t0 = time.perf_counter()
        paralel(n, lambda i: [crt.memcpy(tamp[2 * i], tamp[2 * i + 1], boy) for _ in range(12)])
        return n * 12 * boy / (time.perf_counter() - t0) / 1e9
    finally:
        for p in tamp:
            if p:
                birak(p)


# ------------------------------------------------------------------ disk
def _io(f, h, p, n):
    y = wt.DWORD()
    return bool(f(h, p, n, ctypes.byref(y), None)) and y.value == n


def _git(h, ofs):
    k32.SetFilePointerEx(h, ofs, None, 0)


def disk_testi(g, surucu, boy_mb):
    """Windows önbelleğini devre dışı bırakıp geçici dosyayla ölçer. Var olan dosyalara dokunmaz."""
    BLOK, boy = 8 * MB, boy_mb * MB
    boyutlar = [ctypes.c_ulonglong() for _ in range(3)]
    if not k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(surucu), *[ctypes.byref(x) for x in boyutlar]):
        return "kotu", "%s sürücüsüne erişilemiyor." % surucu
    if boyutlar[0].value < boy * 1.5:
        return "dikkat", "%s üzerinde yeterli boş alan yok (en az %d MB gerekli)." % (surucu, boy_mb * 1.5)
    gecici = os.environ.get("TEMP", "")
    klasor = gecici if gecici[:2].upper() == surucu[:2].upper() else surucu
    yol = os.path.join(klasor, "dr_test_%s.tmp" % uuid.uuid4().hex)
    # Önbelleksiz + doğrudan yazma + kapanınca kendini sil. CREATE_NEW: var olan dosyanın üstüne asla yazmaz.
    h = k32.CreateFileW(yol, 0xC0000000, 0, None, 1, 0x20000000 | 0x80000000 | 0x04000000, None)
    if h in (None, GECERSIZ):
        return "kotu", "%s konumuna yazılamadı (hata %d)." % (klasor, ctypes.get_last_error())
    kaynak, hedef = ayir(BLOK * 2), ayir(BLOK)
    try:
        ctypes.memmove(kaynak, os.urandom(BLOK * 2), BLOK * 2)
        adet = boy // BLOK
        src = lambda i: kaynak + (i % 2048) * 4096
        g.yaz("%s: %d MB sıralı yazma" % (surucu, boy_mb))
        t0 = time.perf_counter()
        for i in range(adet):
            if g.dur.is_set():
                return "bilgi", "Durduruldu."
            if not _io(k32.WriteFile, h, src(i), BLOK):
                return "kotu", "YAZMA HATASI: %d. MB, Windows hata kodu %d." % (i * 8, ctypes.get_last_error())
            g.ilerle(.45 * i / adet, "Sıralı yazma")
        yaz = boy / (time.perf_counter() - t0) / 1e6
        g.yaz("Sıralı okuma ve doğrulama")
        _git(h, 0)
        sure, bozuk = 0.0, 0
        for i in range(adet):
            if g.dur.is_set():
                return "bilgi", "Durduruldu."
            t0 = time.perf_counter()
            if not _io(k32.ReadFile, h, hedef, BLOK):
                return "kotu", "OKUMA HATASI: %d. MB, Windows hata kodu %d." % (i * 8, ctypes.get_last_error())
            sure += time.perf_counter() - t0
            bozuk += 1 if crt.memcmp(hedef, src(i), BLOK) else 0
            g.ilerle(.45 + .35 * i / adet, "Sıralı okuma ve doğrulama")
        oku = boy / sure / 1e6
        g.yaz("Rastgele 4K okuma ve yazma")
        iops = []
        for ad, f, bas in (("okuma", k32.ReadFile, .8), ("yazma", k32.WriteFile, .9)):
            say, t0 = 0, time.perf_counter()
            while time.perf_counter() - t0 < 4 and not g.dur.is_set():
                _git(h, random.randrange(boy // 4096) * 4096)
                if not _io(f, h, hedef, 4096):
                    return "kotu", "Rastgele %s hatası, Windows hata kodu %d." % (ad, ctypes.get_last_error())
                say += 1
                if say % 64 == 0:
                    g.ilerle(bas + .1 * (time.perf_counter() - t0) / 4, "Rastgele 4K " + ad)
            iops.append(say / (time.perf_counter() - t0))
    finally:
        k32.CloseHandle(h)
        birak(kaynak)
        birak(hedef)
    ozet = "%s sıralı yazma %.0f, okuma %.0f MB/sn. Rastgele 4K okuma %.0f, yazma %.0f IOPS." % (surucu, yaz, oku, iops[0], iops[1])
    if bozuk:
        return "kotu", "YAZILAN VERİ BOZUK OKUNDU (%d blok). Yedek alın. %s" % (bozuk, ozet)
    return "iyi", "Yazılan veri doğrulandı. " + ozet


def yuzey_testi(g, no, tam):
    """Fiziksel diski SADECE okur (yazma izni bile istemez). Bozuk ve çok yavaş bölgeleri bulur."""
    h = k32.CreateFileW(r"\\.\PhysicalDrive%d" % no, 0x80000000, 3, None, 3, 0x20000000, None)
    if h in (None, GECERSIZ):
        if ctypes.get_last_error() == 5:
            return "dikkat", "Yüzey taraması için programı yönetici olarak açın."
        return "kotu", "Disk %d açılamadı (hata %d)." % (no, ctypes.get_last_error())
    tampon = ayir(MB)
    try:
        uz, y = ctypes.c_longlong(), wt.DWORD()
        if not k32.DeviceIoControl(h, 0x7405C, None, 0, ctypes.byref(uz), 8, ctypes.byref(y), None):
            return "kotu", "Disk boyutu okunamadı."
        toplam = uz.value // MB
        if not toplam:
            return "kotu", "Disk boyutu okunamadı."
        adet = toplam if tam else min(toplam, 4000)
        g.yaz("Disk %d: %d GB, %s tarama" % (no, uz.value // 10 ** 9, "tam" if tam else "4000 noktada hızlı"))
        hatali, yavas, bas = 0, 0, time.perf_counter()
        for i in range(adet):
            if g.dur.is_set():
                break
            mb = i if tam else i * toplam // adet
            _git(h, mb * MB)
            t0 = time.perf_counter()
            iyi = _io(k32.ReadFile, h, tampon, MB)
            sure = time.perf_counter() - t0
            if not iyi:
                hatali += 1
                if hatali <= 20:
                    g.yaz("  Okunamadı: %.2f GB konumu (hata %d)" % (mb / 1024.0, ctypes.get_last_error()))
            elif sure > .5:
                yavas += 1
                if yavas <= 20:
                    g.yaz("  Yavaş bölge: %.2f GB konumu, %.0f ms" % (mb / 1024.0, sure * 1000))
            if i % 50 == 0:
                gec = time.perf_counter() - bas
                g.ilerle(i / float(adet), "%%%d, kalan ~%d dk" % (100 * i / adet, gec / (i or 1) * (adet - i) / 60))
    finally:
        k32.CloseHandle(h)
        birak(tampon)
    kapsam = "Durduruldu. " if g.dur.is_set() else ""
    if hatali:
        return "kotu", kapsam + "Disk %d: %d OKUNAMAYAN bölge, %d yavaş bölge. Hemen yedek alın." % (no, hatali, yavas)
    if yavas > 3:
        return "dikkat", kapsam + "Disk %d: okunamayan bölge yok ama %d bölge çok yavaş." % (no, yavas)
    return ("bilgi" if kapsam else "iyi"), kapsam + "Disk %d: %d MB okundu, okunamayan bölge yok." % (no, i + 1 if not kapsam else i)


# ------------------------------------------------------------------ ekran kartı (OpenGL 2.0)
KOSE = b"void main(){ gl_Position = gl_Vertex; }"
PIKSEL = b"""
uniform float t; uniform float w; uniform float h; uniform int n;
void main(){
  vec2 u = (gl_FragCoord.xy - 0.5*vec2(w,h)) / h;
  float a = t*0.15;
  vec3 p = vec3(mat2(cos(a),-sin(a),sin(a),cos(a))*u*1.6, 0.35+0.25*sin(t*0.2));
  vec3 c = vec3(0.62,0.72,0.55+0.06*sin(t*0.13));
  float s = 0.0, e = 1.0;
  for(int i=0;i<4096;i++){
    if(i>=n) break;
    p = abs(p)/max(dot(p,p),0.0001) - c;
    if(i<48){ s += exp(-7.0*abs(length(p)-0.75))*e; e *= 0.93; }
  }
  float k = 0.0001*fract(p.x+p.y);
  s = s*0.13;
  gl_FragColor = vec4(s*s*0.75+k, s*0.85, 0.12+s*0.95, 1.0);
}
"""


class PFD(ctypes.Structure):
    _fields_ = [("nSize", wt.WORD), ("nVersion", wt.WORD), ("dwFlags", wt.DWORD), ("iPixelType", ctypes.c_ubyte),
                ("cColorBits", ctypes.c_ubyte), ("ara", ctypes.c_ubyte * 13), ("cDepthBits", ctypes.c_ubyte),
                ("cStencilBits", ctypes.c_ubyte), ("cAuxBuffers", ctypes.c_ubyte), ("iLayerType", ctypes.c_ubyte),
                ("bReserved", ctypes.c_ubyte), ("m", wt.DWORD * 3)]


class GpuTesti(object):
    """Bir pencereye ağır gölgelendirici çizer. kare() arayüz iş parçacığından tekrar tekrar çağrılır."""

    def __init__(self, hwnd, w, h):
        self.w, self.h = w, h
        self.gl, self.gdi, self.u32 = ctypes.WinDLL("opengl32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
        gl, V = self.gl, ctypes.c_void_p
        self.u32.GetDC.argtypes, self.u32.GetDC.restype = [wt.HWND], V
        self.u32.ReleaseDC.argtypes = [wt.HWND, V]
        self.gdi.ChoosePixelFormat.argtypes = [V, ctypes.POINTER(PFD)]
        self.gdi.SetPixelFormat.argtypes = [V, ctypes.c_int, ctypes.POINTER(PFD)]
        self.gdi.SwapBuffers.argtypes = [V]
        gl.wglCreateContext.argtypes, gl.wglCreateContext.restype = [V], V
        gl.wglMakeCurrent.argtypes, gl.wglDeleteContext.argtypes = [V, V], [V]
        gl.wglGetProcAddress.argtypes, gl.wglGetProcAddress.restype = [ctypes.c_char_p], V
        gl.glGetString.restype = ctypes.c_char_p
        gl.glVertex2f.argtypes = [ctypes.c_float] * 2
        self.hwnd, self.dc = hwnd, self.u32.GetDC(hwnd)
        p = PFD()
        p.nSize, p.nVersion, p.dwFlags, p.cColorBits = ctypes.sizeof(p), 1, 0x25, 32  # çift tampon, OpenGL, pencere
        b = self.gdi.ChoosePixelFormat(self.dc, ctypes.byref(p))
        if not b or not self.gdi.SetPixelFormat(self.dc, b, ctypes.byref(p)):
            raise RuntimeError("OpenGL piksel biçimi ayarlanamadı.")
        self.rc = gl.wglCreateContext(self.dc)
        if not self.rc or not gl.wglMakeCurrent(self.dc, self.rc):
            raise RuntimeError("OpenGL başlatılamadı.")
        self.kart = (gl.glGetString(0x1F01) or b"?").decode("latin1")
        self.surum = (gl.glGetString(0x1F02) or b"?").decode("latin1")
        self.yazilim = any(x in self.kart.lower() for x in ("gdi generic", "llvmpipe", "softpipe", "basic render"))
        C, I, U, F = ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_float
        olustur, kaynak = self._f("glCreateShader", U, U), self._f("glShaderSource", None, U, I, V, V)
        derle, bilgi = self._f("glCompileShader", None, U), self._f("glGetShaderiv", None, U, U, V)
        gunluk = self._f("glGetShaderInfoLog", None, U, I, V, V)
        prog = self._f("glCreateProgram", U)()
        for tip, kod in ((0x8B31, KOSE), (0x8B30, PIKSEL)):
            s = olustur(tip)
            m = (C * 1)(kod)
            kaynak(s, 1, ctypes.cast(m, V), None)
            derle(s)
            ok = I()
            bilgi(s, 0x8B81, ctypes.addressof(ok))
            if not ok.value:
                g = ctypes.create_string_buffer(500)
                gunluk(s, 499, None, ctypes.addressof(g))
                raise RuntimeError("Gölgelendirici derlenemedi: " + g.value.decode("latin1"))
            self._f("glAttachShader", None, U, U)(prog, s)
        self._f("glLinkProgram", None, U)(prog)
        self._f("glUseProgram", None, U)(prog)
        yer = self._f("glGetUniformLocation", I, U, C)
        self.y = dict((a, yer(prog, a.encode())) for a in "twhn")
        self.f1, self.i1 = self._f("glUniform1f", None, I, F), self._f("glUniform1i", None, I, I)
        try:
            self._f("wglSwapIntervalEXT", I, I)(0)  # dikey eşitlemeyi kapat, yoksa 60 FPS'e takılır
        except RuntimeError:
            pass
        self.fbo = self._fbo_kur(V, U, I)
        self.n, self.tekrar, self.referans, self.hata, self.kontrol = 32, 1, None, 0, 0
        self.is_, self.sure, self.kareler, self.anlik = 0.0, 0.0, 0, 0.0

    def _f(self, ad, don, *arg):
        a = self.gl.wglGetProcAddress(ad.encode())
        if a in (None, 0, 1, 2, 3, GECERSIZ):
            raise RuntimeError("Ekran kartı/sürücü OpenGL 2.0 desteklemiyor (%s yok). Ekran kartı sürücüsünü kurun." % ad)
        return ctypes.WINFUNCTYPE(don, *arg)(a)

    def _fbo_kur(self, V, U, I):
        """Doğrulama karesi görünmeyen bir dokuya çizilir; pencerenin önüne bir şey gelmesi sonucu bozmaz."""
        try:
            self.bagla = self._f("glBindFramebuffer", None, U, U)
            t, f = U(), U()
            self.gl.glGenTextures(1, ctypes.byref(t))
            self.gl.glBindTexture(0x0DE1, t)
            self.gl.glTexParameteri(0x0DE1, 0x2801, 0x2600)
            self.gl.glTexImage2D(0x0DE1, 0, 0x8058, 256, 256, 0, 0x1908, 0x1401, None)
            self._f("glGenFramebuffers", None, I, V)(1, ctypes.addressof(f))
            self.bagla(0x8D40, f.value)
            self._f("glFramebufferTexture2D", None, U, U, U, U, I)(0x8D40, 0x8CE0, 0x0DE1, t.value, 0)
            ok = self._f("glCheckFramebufferStatus", U, U)(0x8D40) == 0x8CD5
            self.bagla(0x8D40, 0)
            return f.value if ok else 0
        except RuntimeError:
            return 0

    def _ciz(self, t, w, h, n):
        gl = self.gl
        gl.glViewport(0, 0, w, h)
        self.f1(self.y["t"], t)
        self.f1(self.y["w"], w)
        self.f1(self.y["h"], h)
        self.i1(self.y["n"], n)
        gl.glBegin(7)
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            gl.glVertex2f(x, y)
        gl.glEnd()

    def kare(self, t, olc=True):
        """Bir kare çizer; yükü kare başına ~30 ms olacak şekilde ayarlar. Kare süresini döndürür."""
        t0 = time.perf_counter()
        for _ in range(self.tekrar):
            self._ciz(t, self.w, self.h, self.n)
        self.gl.glFinish()
        s = max(time.perf_counter() - t0, 1e-6)
        self.gdi.SwapBuffers(self.dc)
        if olc:
            yuk = float(self.w) * self.h * self.n * self.tekrar
            self.is_, self.sure, self.kareler, self.anlik = self.is_ + yuk, self.sure + s, self.kareler + 1, yuk / s / 1e9
        if s < .02:
            if self.n < 2048:
                self.n = min(2048, int(self.n * 1.3) + 1)
            elif self.tekrar < 400:
                self.tekrar = int(self.tekrar * 1.3) + 1
        elif s > .045:
            if self.tekrar > 1:
                self.tekrar = max(1, int(self.tekrar * .7))
            elif self.n > 48:
                self.n = max(48, int(self.n * .7))
        return s

    def dogrula(self):
        """Aynı kareyi yeniden çizer; ilk seferkinden tek piksel farklıysa ekran kartı hata yapıyordur."""
        if not self.fbo:
            return
        self.bagla(0x8D40, self.fbo)
        self._ciz(1.0, 256, 256, 64)
        t = ctypes.create_string_buffer(256 * 256 * 4)
        self.gl.glReadPixels(0, 0, 256, 256, 0x1908, 0x1401, t)
        self.bagla(0x8D40, 0)
        ozet = zlib.crc32(t.raw)
        self.kontrol += 1
        if self.referans is None:
            self.referans = ozet
        elif ozet != self.referans:
            self.hata += 1

    def sonuc(self, durduruldu=False):
        puan = self.is_ / self.sure / 1e9 if self.sure else 0
        s = "%s: %.2f milyar adım/sn." % (self.kart, puan)
        if self.hata:
            return "kotu", "%d GÖRÜNTÜ HATASI (%d kontrolde). Isınma, bellek veya hız aşırtma sorunu olabilir. %s" % (self.hata, self.kontrol, s)
        if self.yazilim:
            return "dikkat", "Test ekran kartında değil yazılımla çalıştı; sürücü kurulu değil. " + s
        k = "%d kontrolde görüntü hatası yok. " % self.kontrol if self.fbo else "Görüntü doğrulaması bu sürücüde yok. "
        return ("bilgi" if durduruldu else "iyi"), ("Durduruldu. " if durduruldu else "") + k + s

    def kapat(self):
        self.gl.wglMakeCurrent(None, None)
        self.gl.wglDeleteContext(self.rc)
        self.u32.ReleaseDC(self.hwnd, self.dc)
