# -*- coding: utf-8 -*-
"""
donanim_okuyucu.py - Donanım bilgilerini toplayan katman (arayüzden bağımsız).

Bilgi üç yerden gelir:
  1) SMBIOS tablosu : BIOS'un anakart, RAM yuvası, işlemci, PCIe/M.2 yuvası beyanı.
                      Yönetici izni gerekmez. Kasayı açmadan yuva görmenin yolu budur.
  2) WMI            : Ekran kartı, disk sağlığı, pil, ağ... (PowerShell ile okunur)
  3) Kayıt defteri  : İşlemci adı, 4 GB üstü ekran kartı belleği, Secure Boot.
"""
import base64
import ctypes
import os
import re
import struct
import subprocess
import sys

import yukseltme

WINDOWS = sys.platform == "win32"
YOK = "BIOS bildirmiyor"

# ------------------------------------------------------------------ SMBIOS kod tabloları
RAM_TIPI = {
    0x0F: "SDRAM", 0x12: "DDR", 0x13: "DDR2", 0x14: "DDR2 FB-DIMM", 0x18: "DDR3",
    0x19: "FBD2", 0x1A: "DDR4", 0x1B: "LPDDR", 0x1C: "LPDDR2", 0x1D: "LPDDR3",
    0x1E: "LPDDR4", 0x20: "HBM", 0x21: "HBM2", 0x22: "DDR5", 0x23: "LPDDR5", 0x24: "HBM3",
}
RAM_BICIM = {
    0x03: "SIMM", 0x05: "Çip (lehimli)", 0x09: "DIMM (masaüstü)", 0x0B: "Çip sırası (lehimli)",
    0x0C: "RIMM", 0x0D: "SO-DIMM (laptop)", 0x0F: "FB-DIMM", 0x10: "Die (lehimli)", 0x11: "CAMM",
}
LEHIMLI_BICIM = (0x05, 0x0B, 0x10)
ECC = {3: "Yok", 4: "Parity", 5: "Tek bit ECC", 6: "Çok bit ECC", 7: "CRC"}
KASA = {
    3: "Masaüstü", 4: "Alçak masaüstü", 5: "Pizza kutusu", 6: "Mini kule", 7: "Kule", 8: "Taşınabilir",
    9: "Laptop", 10: "Notebook", 11: "El cihazı", 13: "Hepsi bir arada", 14: "Alt notebook",
    15: "Az yer kaplayan kasa", 17: "Sunucu kasası", 23: "Raf tipi sunucu", 28: "Blade",
    30: "Tablet", 31: "Dönüştürülebilir", 32: "Ayrılabilir", 34: "Gömülü PC", 35: "Mini PC", 36: "Stick PC",
}
LAPTOP_KASA = (8, 9, 10, 14, 30, 31, 32)
JEDEC = {
    "80CE": "Samsung", "CE00": "Samsung", "80AD": "SK hynix", "AD00": "SK hynix", "802C": "Micron",
    "2C00": "Micron", "0198": "Kingston", "029E": "Corsair", "04CB": "ADATA", "04CD": "G.Skill",
    "859B": "Crucial", "830B": "Nanya",
}


def _yuva_tipleri():
    t = {
        0x05: "PCI", 0x06: "PCI", 0x0F: "AGP", 0x10: "AGP 2X", 0x11: "AGP 4X", 0x12: "PCI-X", 0x13: "AGP 8X",
        0x14: "M.2 Socket 1 (Key A/E - Wi-Fi)", 0x15: "M.2 Socket 1 (Key E - Wi-Fi)",
        0x16: "M.2 Socket 2 (Key B)", 0x17: "M.2 Socket 3 (Key M - SSD)", 0x1F: "U.2 (SFF-8639)",
        0x21: "Mini PCIe", 0x22: "Mini PCIe", 0x23: "Mini PCIe",
    }
    for i in range(0x18, 0x1F):
        t[i] = "MXM (laptop ekran kartı)"
    gen = lambda bas, ad: [(bas, ad)] + [(bas + n + 1, "%s x%d" % (ad, w)) for n, w in enumerate((1, 2, 4, 8, 16))]
    for bas, ad in ((0xA5, "PCIe"), (0xAB, "PCIe 2.0"), (0xB1, "PCIe 3.0"), (0xB8, "PCIe 4.0"), (0xBE, "PCIe 5.0")):
        t.update(gen(bas, ad))
    return t


YUVA_TIPI = _yuva_tipleri()
YUVA_GENISLIK = {8: "x1", 9: "x2", 10: "x4", 11: "x8", 12: "x12", 13: "x16", 14: "x32"}
YUVA_DURUM = {3: "Boş", 4: "Dolu", 5: "Kullanılamaz"}


# Bağlantı adına göre "bu ne işe yarar". Sıra önemli: ilk eşleşen kazanır.
BAGLANTI = [(re.compile(k, re.I), a) for k, a in (
    (r"usb.*(type.?c|_c\d*$|u32g2_c)|type.?c", "USB-C: telefon, harici disk ve yeni nesil aygıtlar"),
    (r"lan.*usb|usb.*lan|rj-?45.*usb", "Ağ kablosu girişi ve USB bağlantıları (aynı blokta)"),
    (r"(ps.?2|kbms|kb_ms|keyboard|mouse).*usb|usb.*(ps.?2|kbms|keyboard)", "Eski tip klavye/fare girişi ve USB bağlantıları"),
    (r"ps.?2|kbms|kb_ms|keyboard|mouse", "Eski tip (yuvarlak) klavye ve fare girişi"),
    (r"usb.*(3|u3|ss)", "Hızlı USB (3.x): harici disk ve USB bellek için bunu seçin"),
    (r"usb", "USB: klavye, fare, yazıcı gibi aygıtlar"),
    (r"lan|rj-?45|ethernet|network", "Ağ (ethernet) kablosu girişi"),
    (r"hdmi", "HDMI: monitör veya TV (görüntü ve ses)"),
    (r"display ?port|^dp|_dp", "DisplayPort: yüksek yenileme hızlı monitörler için"),
    (r"dvi", "DVI: eski ve orta yaş monitörler (yalnızca görüntü)"),
    (r"vga|d-?sub", "VGA: eski monitör ve projektörler (analog görüntü)"),
    (r"thunderbolt|tbt", "Thunderbolt: çok hızlı disk, dock ve harici ekran kartı"),
    (r"spdif|optical", "Dijital ses çıkışı: ses sistemi veya AV alıcı"),
    (r"aafp|f_?audio|front.*audio|hd_?audio|jaud", "Kasa önündeki kulaklık/mikrofon girişinin kablosu"),
    (r"line.?in", "Hat girişi: dışarıdan ses kaydı"), (r"mic", "Mikrofon girişi"),
    (r"audio|line.?out|speaker.*out|headphone", "Ses girişleri: hoparlör, kulaklık, mikrofon"),
    (r"m\.?2|ngff", "M.2: SSD veya Wi-Fi kartı"), (r"u\.2", "U.2: kurumsal SSD"),
    (r"sata.*exp", "SATA Express: eski hızlı disk standardı, 2 SATA diski de alır"),
    (r"sata|esata", "SATA: 2,5/3,5 inç disk, SSD veya optik sürücü"),
    (r"(cpu|cha|sys|chassis|case|pwr|rear|aio|pump|w_).*(fan|pump)|fan", "Fan: işlemci soğutucusu veya kasa fanı bağlantısı"),
    (r"e?atx.?12v|cpu.?pwr|12v|jpwr2", "İşlemcinin 4/8 pin güç kablosu"),
    (r"e?atx.?pwr|atx|jpwr1|main.*power", "Anakartın 24 pin ana güç kablosu"),
    (r"(f_?|front.?)?panel|jfp", "Kasa düğmeleri ve ışıkları: güç, reset, disk ışığı"),
    (r"tpm|spi_tpm", "TPM güvenlik modülü yuvası (Windows 11 ve BitLocker için)"),
    (r"clr|cmos|jbat", "BIOS ayarlarını sıfırlama köprüsü"),
    (r"rgb|led|argb", "RGB ışık şeridi bağlantısı"), (r"com|serial", "Seri port: yazarkasa, barkod okuyucu, endüstriyel cihaz"),
    (r"lpt|parallel|printer", "Paralel port: eski yazıcılar"), (r"speaker|spkr|buzzer", "Uyarı hoparlörü (bip sesi) bağlantısı"),
    (r"intru", "Kasa kapağı açıldı algılayıcısı"), (r"therm|t_sensor", "Harici ısı algılayıcı bağlantısı"),
)]
PORT_TURU = {0x0D: "Klavye girişi", 0x0E: "Fare girişi", 0x10: "USB aygıtları", 0x1C: "Monitör çıkışı", 0x1D: "Ses bağlantısı",
             0x1F: "Ağ kablosu girişi", 0x20: "SATA: disk, SSD veya optik sürücü", 0x21: "SAS: sunucu diski", 0x23: "Thunderbolt"}


def baglanti_aciklama(ad, tur=None):
    return next((a for k, a in BAGLANTI if k.search(ad)), PORT_TURU.get(tur, "Açıklaması yok; anakart kılavuzuna bakın"))


def yuva_aciklama(d):
    if "Key M" in d:
        return "NVMe veya SATA SSD takılır."
    if "Wi-Fi" in d or "Mini PCIe" in d:
        return "Wi-Fi/Bluetooth kartı takılır."
    if "Key B" in d:
        return "SATA SSD veya mobil modem takılır."
    if "x16" in d:
        return "Ekran kartı yuvası."
    if "x8" in d or "x4" in d:
        return "NVMe adaptörü, 10 Gbit ağ kartı, yakalama kartı."
    if "PCIe" in d:
        return "Wi-Fi, ses, USB veya ağ kartı."
    if "AGP" in d:
        return "Eski ekran kartı yuvası."
    return "Eski genişleme kartları." if "PCI" in d else ""


# ------------------------------------------------------------------ SMBIOS okuma / çözme
def smbios_ham():
    """Ham SMBIOS verisini döndürür: 8 baytlık başlık + tablo."""
    if not WINDOWS:
        return b""
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        f = k.GetSystemFirmwareTable
        f.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        f.restype = ctypes.c_uint32
        rsmb = 0x52534D42  # 'RSMB'
        n = f(rsmb, 0, None, 0)
        if n:
            tampon = ctypes.create_string_buffer(n)
            if f(rsmb, 0, tampon, n):
                return tampon.raw
    except (AttributeError, OSError):
        pass
    return kayit(r"SYSTEM\CurrentControlSet\Services\mssmbios\Data", "SMBiosData") or b""


class Yapi(object):
    """Tek bir SMBIOS kaydı. Alan yoksa hata yerine None döner (eski BIOS'lar kısa kayıt yazar)."""

    def __init__(self, tip, tutamac, veri, metinler):
        self.tip, self.tutamac, self.veri, self.metinler = tip, tutamac, veri, metinler

    def _oku(self, bicim, ofs):
        if ofs + struct.calcsize(bicim) > len(self.veri):
            return None
        return struct.unpack_from(bicim, self.veri, ofs)[0]

    def b(self, ofs):
        return self._oku("<B", ofs)

    def w(self, ofs):
        return self._oku("<H", ofs)

    def d(self, ofs):
        return self._oku("<I", ofs)

    def q(self, ofs):
        return self._oku("<Q", ofs)

    def s(self, ofs):
        no = self.b(ofs)
        if not no or no > len(self.metinler):
            return ""
        m = self.metinler[no - 1].strip()
        bos = ("to be filled by o.e.m.", "default string", "not specified", "none", "unknown", "o.e.m.",
               "system product name", "system manufacturer", "sku", "system version", "system serial number", "asset-1234567890", "not available", "n/a", "x.x", "undefined", "empty")
        return "" if m.lower() in bos or not m.strip("0 .-") else m


def smbios_coz(ham):
    if len(ham) < 12:
        return [], ""
    uzunluk = struct.unpack_from("<I", ham, 4)[0]
    tablo = ham[8:8 + uzunluk]
    surum = "%d.%d" % (ham[1], ham[2])
    yapilar, i = [], 0
    while i + 4 <= len(tablo):
        tip, boy, tutamac = struct.unpack_from("<BBH", tablo, i)
        if boy < 4:
            break
        son = tablo.find(b"\0\0", i + boy)
        if son < 0:
            son = len(tablo)
        metin = tablo[i + boy:son]
        metinler = [x.decode("utf-8", "replace") for x in metin.split(b"\0")] if metin else []
        yapilar.append(Yapi(tip, tutamac, tablo[i:i + boy], metinler))
        if tip == 127:
            break
        i = son + 2
    return yapilar, surum


# ------------------------------------------------------------------ yardımcılar
def kayit(yol, ad):
    """HKEY_LOCAL_MACHINE altından tek değer okur; yoksa None."""
    if not WINDOWS:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, yol) as a:
            return winreg.QueryValueEx(a, ad)[0]
    except OSError:
        return None


def boyut(bayt, ondalik=False):
    """ondalik=True: disk üreticilerinin kullandığı 1000'lik birim."""
    if not bayt:
        return "-"
    k, x = (1000.0 if ondalik else 1024.0), float(bayt)
    for birim in ("B", "KB", "MB", "GB", "TB", "PB"):
        if x < k or birim == "PB":
            m = "%.1f" % x
            return (m[:-2] if m.endswith(".0") else m.replace(".", ",")) + " " + birim
        x /= k


def sayi(x, varsayilan=0):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return varsayilan


def yonetici_mi():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


# ------------------------------------------------------------------ WMI (PowerShell 2.0+, Windows 7 dahil)
PS_BETIK = r"""
$ErrorActionPreference='SilentlyContinue'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
function Y($ad,$liste,$alanlar){
  foreach($o in @($liste)){ if($o -eq $null){continue}
    "@@$ad"
    foreach($p in $alanlar){ $v=$o.$p
      if($v -ne $null){ if($v -is [array]){$v=$v -join ','}; "$p=" + ("$v" -replace '[\r\n]+',' ') } } } }
$w='root\wmi'; $st='root\Microsoft\Windows\Storage'
Y 'os' (Get-WmiObject Win32_OperatingSystem) @('Caption','Version','BuildNumber','OSArchitecture','InstallDate','LastBootUpTime')
Y 'gpu' (Get-WmiObject Win32_VideoController) @('Name','AdapterRAM','DriverVersion','DriverDate','VideoProcessor','CurrentHorizontalResolution','CurrentVerticalResolution','CurrentRefreshRate','Status','PNPDeviceID')
Y 'ekran' (Get-WmiObject -Namespace $w WmiMonitorID) @('InstanceName','UserFriendlyName','ManufacturerName','YearOfManufacture')
Y 'ekranboy' (Get-WmiObject -Namespace $w WmiMonitorBasicDisplayParams) @('InstanceName','MaxHorizontalImageSize','MaxVerticalImageSize')
Y 'disk' (Get-WmiObject Win32_DiskDrive) @('Index','Model','Size','InterfaceType','SerialNumber','FirmwareRevision','Status')
Y 'fdisk' (Get-WmiObject -Namespace $st MSFT_PhysicalDisk) @('DeviceId','FriendlyName','MediaType','BusType','HealthStatus','SpindleSpeed')
foreach($f in @(Get-PhysicalDisk)){ if($f){ $r=$f|Get-StorageReliabilityCounter; if($r){ "@@guven"; "DeviceId=$($f.DeviceId)"
  foreach($p in 'Temperature','Wear','PowerOnHours','ReadErrorsUncorrected','WriteErrorsUncorrected','StartStopCycleCount'){ if($r.$p -ne $null){"$p=$($r.$p)"} } } } }
Y 'smart' (Get-WmiObject -Namespace $w MSStorageDriver_FailurePredictStatus) @('InstanceName','PredictFailure')
Y 'birim' (Get-WmiObject Win32_LogicalDisk -Filter 'DriveType=3 or DriveType=2') @('DeviceID','VolumeName','FileSystem','Size','FreeSpace')
Y 'ag' (Get-WmiObject Win32_NetworkAdapter | Where-Object {$_.PhysicalAdapter -and $_.PNPDeviceID -notlike 'ROOT*'}) @('Name','MACAddress','Speed','NetConnectionStatus','NetConnectionID','GUID')
Y 'ses' (Get-WmiObject Win32_SoundDevice) @('Name','Status','PNPDeviceID')
Y 'kamera' (Get-WmiObject Win32_PnPEntity | Where-Object {$_.ConfigManagerErrorCode -eq 0 -and ($_.ClassGuid -eq '{ca3e7ab9-b4c3-4ae6-8251-579ef933890f}' -or $_.Service -eq 'usbvideo')}) @('Name','PNPDeviceID')
Y 'yazici' (Get-WmiObject Win32_Printer | Where-Object {$_.PortName -notmatch '^(PORTPROMPT|nul|FILE|SHRFAX|XPSPort|Microsoft)' }) @('Name','PortName','Default')
Y 'parca' (Get-WmiObject Win32_PnPEntity | Where-Object {$_.PNPDeviceID -like 'PCI\*'}) @('Name','Manufacturer','PNPDeviceID','CompatibleID')
foreach($d in @(Get-PnpDevice -PresentOnly -Class Display,SCSIAdapter,Net | Where-Object {$_.InstanceId -like 'PCI\*'})){ if($d){ "@@pcie"; "Name=$($d.FriendlyName)"
  foreach($k in @(Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName 'DEVPKEY_PciDevice_CurrentLinkSpeed','DEVPKEY_PciDevice_CurrentLinkWidth','DEVPKEY_PciDevice_MaxLinkSpeed','DEVPKEY_PciDevice_MaxLinkWidth')){
    if($k -and $k.Data -ne $null){ "$($k.KeyName -replace '.*_','')=$($k.Data)" } } } }
Y 'pil' (Get-WmiObject Win32_Battery) @('Name','EstimatedChargeRemaining','BatteryStatus')
Y 'piltasarim' (Get-WmiObject -Namespace $w BatteryStaticData) @('DesignedCapacity','ManufactureName','DeviceName')
Y 'piltam' (Get-WmiObject -Namespace $w BatteryFullChargedCapacity) @('FullChargedCapacity')
Y 'pildongu' (Get-WmiObject -Namespace $w BatteryCycleCount) @('CycleCount')
Y 'tpm' (Get-WmiObject -Namespace 'root\cimv2\Security\MicrosoftTpm' Win32_Tpm) @('SpecVersion','IsEnabled_InitialValue')
Y 'sorunlu' (Get-WmiObject Win32_PnPEntity | Where-Object {$_.ConfigManagerErrorCode -ne 0 -and $_.ConfigManagerErrorCode -ne 22 -and $_.ConfigManagerErrorCode -ne 45}) @('Name','ConfigManagerErrorCode')
$g=(Get-Date).AddDays(-30)
$a=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-WHEA-Logger';Level=1,2,3;StartTime=$g}).Count
$b=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=$g}).Count
$c=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='disk';Id=7,11,51,153;StartTime=$g}).Count
"@@olay"; "whea=$a"; "guc=$b"; "disk=$c"
"@@son"
"""


def wmi_oku():
    """{'gpu': [ {alan: değer}, ... ], ...} döndürür. Hata olursa sözlük boş/eksik kalır."""
    sonuc = {}
    if not WINDOWS:
        return sonuc
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    kod = base64.b64encode(PS_BETIK.encode("utf-16-le")).decode()
    try:
        p = subprocess.Popen([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", kod],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             creationflags=0x08000000)
        try:
            cikti = p.communicate(timeout=120)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            cikti = p.communicate()[0]
    except OSError:
        return sonuc
    return wmi_coz(cikti.decode("utf-8", "replace"))


def wmi_coz(metin):
    sonuc, kayit_ = {}, None
    for satir in metin.lstrip("\ufeff").splitlines():
        if satir.startswith("@@"):
            kayit_ = {}
            sonuc.setdefault(satir[2:].strip(), []).append(kayit_)
        elif kayit_ is not None and "=" in satir:
            a, d = satir.split("=", 1)
            kayit_[a.strip()] = d.strip()
    return sonuc


# ------------------------------------------------------------------ ağ bağdaştırıcıları
def ag_kartlari():
    """Bağlantı durumunu doğrudan Windows ağ katmanından okur (GetAdaptersAddresses)."""
    if not WINDOWS:
        return []
    P, U, W = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p

    class Adres(ctypes.Structure):
        pass
    Adres._fields_ = [("boy", U), ("bayrak", U), ("sonraki", ctypes.POINTER(Adres)), ("sa", ctypes.POINTER(ctypes.c_ubyte)), ("sa_boy", ctypes.c_int)]

    class Kart(ctypes.Structure):
        pass
    Kart._fields_ = [
        ("boy", U), ("no", U), ("sonraki", ctypes.POINTER(Kart)), ("guid", ctypes.c_char_p), ("adres", ctypes.POINTER(Adres)),
        ("any", P), ("multi", P), ("dns", ctypes.POINTER(Adres)), ("sonek", W), ("aciklama", W), ("ad", W),
        ("mac", ctypes.c_ubyte * 8), ("mac_boy", U), ("bayrak", U), ("mtu", U), ("tip", U), ("durum", U), ("no6", U),
        ("bolge", U * 16), ("onek", P), ("gonder", ctypes.c_uint64), ("al", ctypes.c_uint64), ("wins", P), ("gecit", ctypes.POINTER(Adres))]

    def ip4(d):
        l = []
        while d:
            a = d.contents
            if a.sa and a.sa[0] == 2:  # AF_INET
                l.append("%d.%d.%d.%d" % tuple(a.sa[4:8]))
            d = a.sonraki
        return ", ".join(l)
    try:
        f = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
        f.argtypes = [U, U, P, P, ctypes.POINTER(U)]
        n = U(32768)
        for _ in range(4):
            t = ctypes.create_string_buffer(n.value)
            c = f(0, 0x186, None, t, ctypes.byref(n))  # ağ geçidi ve IP'ye bağlı olmayan kartlar dahil
            if c != 111:
                break
        if c:
            return []
        l, k = [], ctypes.cast(t, ctypes.POINTER(Kart))
        while k:
            x = k.contents
            l.append({"guid": x.guid.decode("ascii", "replace").upper(), "ad": x.ad or "", "aciklama": x.aciklama or "", "tip": x.tip,
                      "bagli": x.durum == 1, "hiz": x.al if x.al < 1 << 62 else 0, "ip": ip4(x.adres), "gecit": ip4(x.gecit),
                      "dns": ip4(x.dns), "mac": ":".join("%02X" % b for b in x.mac[:x.mac_boy])})
            k = x.sonraki
        return l
    except (OSError, AttributeError, ValueError):
        return []


SANAL = re.compile(r"virtual|vmware|virtualbox|hyper-v|tap-|wintun|wireguard|openvpn|bluetooth|loopback|vethernet|npcap|wan miniport", re.I)


def ag_bolumu(wmi, kartlar=None):
    kartlar = ag_kartlari() if kartlar is None else kartlar
    fiziksel = dict((a.get("GUID", "").upper(), a) for a in wmi.get("ag", []) if a.get("GUID"))
    if not kartlar:  # eski yol: yalnızca WMI
        kartlar = [{"guid": a.get("GUID", "").upper(), "ad": a.get("NetConnectionID", ""), "aciklama": a.get("Name", ""), "tip": 6,
                    "bagli": a.get("NetConnectionStatus") == "2", "hiz": sayi(a.get("Speed")), "ip": "", "gecit": "", "dns": "",
                    "mac": a.get("MACAddress", "")} for a in wmi.get("ag", [])]
    gorulen = set(k["guid"] for k in kartlar)
    for guid, a in fiziksel.items():  # Windows listesinde hiç görünmeyen gerçek kart
        if guid not in gorulen:
            kartlar = kartlar + [{"guid": guid, "ad": a.get("NetConnectionID", ""), "aciklama": a.get("Name", ""), "tip": 71 if re.search("wi-?fi|wireless|802.11", a.get("Name", ""), re.I) else 6,
                                  "bagli": a.get("NetConnectionStatus") == "2", "hiz": sayi(a.get("Speed")), "ip": "", "gecit": "", "dns": "", "mac": a.get("MACAddress", "")}]
    asil, sanal = [], []
    for k in kartlar:
        if k["tip"] not in (6, 71, 243, 244):
            continue
        gercek = not SANAL.search(k["aciklama"] + " " + k["ad"]) and (k["guid"] in fiziksel if fiziksel else bool(k["mac"]))
        (asil if gercek else sanal).append(dict(k))
    # Hyper-V/VirtualBox köprüsü gerçek kartın IP'sini ve MAC'ini sanal karta taşır.
    # MAC'i aynı olan sanal kart aslında gerçek bağlantıdır: IP bilgisini gerçek karta geri yaz.
    for k in asil:
        for v in sanal[:]:
            if v["mac"] and v["mac"] == k["mac"] and v["bagli"]:
                sanal.remove(v)
                if v["ip"] and not k["ip"]:
                    k.update(ip=v["ip"], gecit=v["gecit"], dns=v["dns"], bagli=True, uzerinden=v["ad"] or v["aciklama"])
    g = []
    for k in sorted(asil, key=lambda k: not k["bagli"]):
        tur = {71: "Wi-Fi", 6: "Ethernet"}.get(k["tip"], "Mobil geniş bant")
        durum = "Bağlı" if k["bagli"] else "Bağlı değil"
        if k["bagli"] and 0 < k["hiz"] < 1 << 62:
            m = k["hiz"] / 1e6
            durum += ", " + ("%g Gbit/sn" % (m / 1000) if m >= 1000 else "%d Mbit/sn" % m).replace(".", ",")
        g.append(("%s: %s" % (tur, k["aciklama"]), [
            ("Durum", durum), ("Bağlantı adı", k["ad"]), ("IP adresi", k["ip"]), ("Ağ geçidi", k["gecit"]), ("DNS", k["dns"]), ("MAC", k["mac"]),
            ("Sanal anahtar", "Trafik \"%s\" üzerinden geçiyor (Hyper-V köprüsü)" % k["uzerinden"] if k.get("uzerinden") else "")]))
    if not asil:
        g.append(("Ağ kartı", [("Durum", "Gerçek ağ kartı bulunamadı")]))
    sanal = [k for k in sanal if k["bagli"] and k["ip"]]  # kullanılmayan sanal bağdaştırıcılar listeyi kalabalıklaştırmasın
    if sanal:
        g.append(("Sanal ağlar (gerçek donanım değil)", [(k["ad"] or "Bağdaştırıcı", "%s, IP %s" % (k["aciklama"], k["ip"])) for k in sanal]))
    return g


# ------------------------------------------------------------------ anakart parçaları
GRUP_SIRA = ["Yonga seti", "Depolama denetleyicileri", "USB ve Thunderbolt", "Ağ", "Ekran kartı", "Ses", "Yapay zekâ ve sinyal işleme",
             "Güvenlik", "Diğer"]
PCI_URETICI = {"8086": "Intel", "1022": "AMD", "1002": "AMD", "10DE": "NVIDIA", "10EC": "Realtek", "14E4": "Broadcom", "1969": "Qualcomm Atheros",
               "168C": "Qualcomm Atheros", "17CB": "Qualcomm", "14C3": "MediaTek", "144D": "Samsung", "1B21": "ASMedia", "1B4B": "Marvell", "11AB": "Marvell",
               "1106": "VIA", "15B7": "SanDisk / WD", "1C5C": "SK hynix", "1344": "Micron", "C0A9": "Crucial", "2646": "Kingston", "1987": "Phison",
               "126F": "Silicon Motion", "1CC1": "ADATA", "1E49": "YMTC", "10B5": "PLX", "197B": "JMicron", "1217": "O2Micro", "1D6A": "Aquantia", "1912": "Renesas"}


def parcalar(wmi):
    l = []
    for x in wmi.get("parca", []):
        m = re.search(r"VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", x.get("PNPDeviceID", "").upper())
        c = re.search(r"CC_([0-9A-F]{4})", x.get("CompatibleID", "").upper())
        if not m or not x.get("Name"):
            continue
        s, ad = c.group(1) if c else "", x["Name"]
        if s == "0604" or (s == "0600" and "chipset" not in ad.lower()):
            continue  # PCI köprüleri: çok sayıda ve kullanıcıya bir şey anlatmıyor
        dusuk = ad.lower()
        grup = ("USB ve Thunderbolt" if s == "0C03" or "thunderbolt" in dusuk or "usb4" in dusuk else
                {"01": "Depolama denetleyicileri", "02": "Ağ", "03": "Ekran kartı", "04": "Ses", "06": "Yonga seti", "10": "Güvenlik",
                 "11": "Yapay zekâ ve sinyal işleme", "12": "Yapay zekâ ve sinyal işleme"}.get(s[:2], "Yonga seti" if s == "0C05" else "Diğer"))
        l.append({"ad": ad, "grup": grup, "uretici": PCI_URETICI.get(m.group(1)) or x.get("Manufacturer", "Bilinmiyor"), "kimlik": "%s:%s" % m.groups()})
    return l


# ------------------------------------------------------------------ anlamlandırma
def ram_coz(yapilar):
    """RAM yuvaları ve anakartın bildirdiği sınırlar."""
    diziler = [y for y in yapilar if y.tip == 16 and y.b(5) in (3, None)]
    tutamaclar = set(y.tutamac for y in diziler)
    azami, yuva, ecc = 0, 0, ""
    for y in diziler:
        kb = y.d(7) or 0
        azami += (y.q(0x0F) or 0) if kb == 0x80000000 else kb * 1024
        yuva += y.w(0x0D) or 0
        ecc = ECC.get(y.b(6), ecc)
    moduller = []
    for y in yapilar:
        if y.tip != 17 or (tutamaclar and y.w(4) not in tutamaclar):
            continue
        ham = y.w(0x0C) or 0
        if ham == 0x7FFF:
            bayt = ((y.d(0x1C) or 0) & 0x7FFFFFFF) << 20
        elif ham == 0xFFFF:
            bayt = 0
        else:
            bayt = (ham & 0x7FFF) << (10 if ham & 0x8000 else 20)

        def hiz(ofs, genis):
            h = y.w(ofs) or 0
            return (y.d(genis) or 0) if h == 0xFFFF else h
        uretici = y.s(0x17)
        tip = RAM_TIPI.get(y.b(0x12), "")
        volt = y.w(0x26) or 0
        moduller.append({
            "yuva": y.s(0x10) or y.s(0x11) or "Yuva %d" % (len(moduller) + 1), "banka": y.s(0x11),
            "bayt": bayt, "tip": tip, "bicim": RAM_BICIM.get(y.b(0x0E), ""),
            "lehimli": bool(bayt) and (y.b(0x0E) in LEHIMLI_BICIM or (tip.startswith("LPDDR") and y.b(0x0E) != 0x11)),
            "hiz": hiz(0x15, 0x54), "calisan": hiz(0x20, 0x58),
            "uretici": JEDEC.get(uretici.upper().replace("0X", "")[:4], uretici),
            "parca": y.s(0x1A), "seri": y.s(0x18), "volt": volt / 1000.0 if volt else 0,
            "sira": (y.b(0x1B) or 0) & 15,
        })
    dolu = [m for m in moduller if m["bayt"]]
    r = {"yuva": max(yuva, len(moduller)), "azami": azami, "ecc": ecc, "moduller": moduller, "dolu": len(dolu),
         "takili": sum(m["bayt"] for m in dolu), "lehimli": any(m["lehimli"] for m in dolu)}
    r["bos"] = r["yuva"] - r["dolu"]
    r["tip"] = next((m["tip"] for m in dolu if m["tip"]), "")
    r["bicim"] = next((m["bicim"] for m in moduller if m["bicim"]), "")
    r["yuva_azami"] = azami // r["yuva"] if azami and r["yuva"] else 0
    r["calisan"] = min([m["calisan"] for m in dolu if m["calisan"]] or [0])
    r["modul_hiz"] = min([m["hiz"] for m in dolu if m["hiz"]] or [0])
    # BIOS'un azami beyanı takılı miktarla çelişiyorsa ona güvenme.
    r["azami_supheli"] = bool(azami) and (
        r["takili"] > azami or any(m["bayt"] > r["yuva_azami"] for m in dolu))
    return r


def onbellek(y):
    def b(w, d):
        x = y.w(w)
        if x is None:
            return 0
        if x == 0xFFFF and y.d(d):
            x = y.d(d)
            return (x & 0x7FFFFFFF) * (65536 if x >> 31 else 1024)
        return (x & 0x7FFF) * (65536 if x & 0x8000 else 1024)
    return ((y.w(5) or 0) & 7) + 1, b(9, 0x17)


def komutlar():
    if not WINDOWS:
        return ""
    f = ctypes.windll.kernel32.IsProcessorFeaturePresent
    liste = ((10, "SSE2"), (13, "SSE3"), (36, "SSSE3"), (37, "SSE4.1"), (38, "SSE4.2"), (39, "AVX"),
             (40, "AVX2"), (41, "AVX-512F"))
    return ", ".join(ad for no, ad in liste if f(no))


def gpu_bellek():
    """WMI'nin AdapterRAM alanı 4 GB'ta takılır; gerçek değer kayıt defterindedir."""
    kok, s = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}", {}
    for i in range(24):
        ad = kayit(r"%s\%04d" % (kok, i), "DriverDesc")
        b = kayit(r"%s\%04d" % (kok, i), "HardwareInformation.qwMemorySize")
        if isinstance(b, bytes):
            b = int.from_bytes(b[:8], "little")
        if ad and b:
            s[ad] = b
    return s


def tarih(wmi):
    return "%s.%s.%s" % (wmi[6:8], wmi[4:6], wmi[:4]) if wmi and len(wmi) >= 8 and wmi[:8].isdigit() else ""


def topla(ham=None, wmi=None):
    """Her şeyi okur ve arayüz ile raporun ortak kullandığı yapıyı döndürür."""
    ham = smbios_ham() if ham is None else ham
    wmi = wmi_oku() if wmi is None else wmi
    yapilar, surum = smbios_coz(ham)
    tek = lambda t: next((y for y in yapilar if y.tip == t), Yapi(t, 0, b"", []))
    w1 = lambda ad: (wmi.get(ad) or [{}])[0]
    bios, sistem, kart, kasa = tek(0), tek(1), tek(2), tek(3)
    ram = ram_coz(yapilar)
    kasa_tip = (kasa.b(5) or 0) & 0x7F
    # USB'li kesintisiz güç kaynağı da "pil" görünür; kasa tipi biliniyorsa ona güven.
    laptop = kasa_tip in LAPTOP_KASA or (kasa_tip in (0, 1, 2) and bool(wmi.get("pil")))
    V = {"ram": ram, "laptop": laptop, "wmi": wmi, "smbios": bool(yapilar), "bolumler": {}}
    B = V["bolumler"]

    # --- Sistem / anakart
    kart_ad = " ".join(x for x in (kart.s(4), kart.s(5)) if x)
    model = " ".join(x for x in (sistem.s(4), sistem.s(5)) if x)
    V["kart"], V["model"] = kart_ad, model or kart_ad or "Bilinmeyen model"
    rom = bios.b(9)
    rom_b = 0
    if rom is not None:
        rom_b = (rom + 1) * 65536
        if rom == 0xFF and bios.w(0x18):
            x = bios.w(0x18)
            rom_b = (x & 0x3FFF) << (30 if x >> 14 == 1 else 20)
    sb = kayit(r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled")
    osb = w1("os")
    tpm = w1("tpm").get("SpecVersion", "").split(",")[0]
    B["anakart"] = [
        ("Bilgisayar", [("Model", model or YOK), ("Ürün ailesi", sistem.s(0x1A)), ("SKU", sistem.s(0x19)),
                        ("Kasa tipi", KASA.get(kasa_tip, "")), ("Seri no", sistem.s(7))]),
        ("Anakart", [("Üretici", kart.s(4) or YOK), ("Model", kart.s(5) or YOK), ("Revizyon", kart.s(6)),
                     ("Seri no", kart.s(7)), ("İşlemci soketi", tek(4).s(4))]),
        ("BIOS / UEFI", [("Üretici", bios.s(4)), ("Sürüm", bios.s(5)), ("Tarih (ay/gün/yıl)", bios.s(8)),
                         ("Çip boyutu", boyut(rom_b) if rom_b else ""), ("SMBIOS sürümü", surum),
                         ("Secure Boot", {1: "Açık", 0: "Kapalı"}.get(sb, "Desteklenmiyor veya eski BIOS modu")),
                         ("TPM", tpm or ("Bulunamadı" if yonetici_mi() else "Görmek için yönetici olarak açın"))]),
        ("Windows", [("Sürüm", osb.get("Caption", "")), ("Yapı", osb.get("Version", "")),
                     ("Mimari", osb.get("OSArchitecture", "")), ("Kurulum tarihi", tarih(osb.get("InstallDate")))]),
    ]

    # --- İşlemci
    islemciler = [y for y in yapilar if y.tip == 4 and (y.b(0x18) is None or y.b(0x18) & 0x40)]
    ck = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    c0 = islemciler[0] if islemciler else Yapi(4, 0, b"", [])
    cpu_ad = " ".join((kayit(ck, "ProcessorNameString") or c0.s(0x10) or "Bilinmeyen işlemci").split())
    V["cpu"], V["taban_mhz"] = cpu_ad, kayit(ck, "~MHz") or 0

    def cek(kisa, genis):
        x = c0.b(kisa) or 0
        return (c0.w(genis) or x) if x == 0xFF else x
    cekirdek, is_parca = cek(0x23, 0x2A), cek(0x25, 0x2E) or os.cpu_count()
    V["cekirdek"], V["is_parca"] = cekirdek, is_parca
    kimlik = kayit(ck, "Identifier") or ""
    V["aile"] = yukseltme.islemci_ailesi(kimlik)
    kod = V["aile"][3] if V["aile"] else None
    mik = kayit(ck, "Update Revision") or b""
    mik = [x for x in struct.unpack("<%dI" % (len(mik) // 4), mik[:len(mik) // 4 * 4]) if x] if isinstance(mik, bytes) else [mik]
    kullanilan = set(c0.w(o) for o in (0x1A, 0x1C, 0x1E))
    onb = []
    for y in yapilar:
        if y.tip == 7 and y.tutamac in kullanilan:
            sev, b = onbellek(y)
            if b:
                onb.append(("L%d önbellek" % sev, boyut(b)))
    B["islemci"] = [
        ("İşlemci", [("Model", cpu_ad), ("Kod adı", kod[0] if kod else ""), ("Üretim teknolojisi", kod[1] if kod else ""),
                     ("Aile / model / adım", "%d / %d / %d" % V["aile"][:3] if V["aile"] else ""),
                     ("Mikrokod", "0x%X" % mik[0] if mik else ""),
                     ("Resmî RAM desteği", ", ".join("%s-%d" % x for x in sorted(kod[2].items())) if kod else ""),
                     ("Soket", c0.s(4)), ("Takılı işlemci", str(len(islemciler) or 1)),
                     ("Çekirdek", str(cekirdek or "-")), ("İş parçacığı", str(is_parca)),
                     ("Taban frekans", "%d MHz" % V["taban_mhz"] if V["taban_mhz"] else ""),
                     ("BIOS'un bildirdiği azami frekans", "%d MHz" % c0.w(0x14) if c0.w(0x14) else ""),
                     ("Veri yolu saati", "%d MHz" % c0.w(0x12) if c0.w(0x12) else ""),
                     ("Komut setleri", komutlar())]),
        ("Önbellek", sorted(set(onb))),
    ]

    # --- Anakart parçaları (PCI aygıtları) ve PCIe bağlantı hızları
    V["parcalar"] = parcalar(wmi)
    V["yonga"] = yukseltme.yonga_bul(kart.s(5), *([x["ad"] for x in V["parcalar"]] + [sistem.s(5)]))
    hat = {}
    for x in wmi.get("pcie", []):
        g = lambda k: sayi(x.get(k))
        if g("CurrentLinkSpeed") and g("CurrentLinkWidth"):
            m = "PCIe %d.0 x%d" % (g("CurrentLinkSpeed"), g("CurrentLinkWidth"))
            if g("MaxLinkSpeed"):
                m += "  (en fazla %d.0 x%d)" % (g("MaxLinkSpeed"), g("MaxLinkWidth"))
            hat[x.get("Name")] = m
    sira = []
    for x in V["parcalar"]:
        if x["grup"] not in sira:
            sira.append(x["grup"])
    B["parca"] = [(g, [(x["uretici"], x["ad"] + ("   " + hat[x["ad"]] if x["ad"] in hat else "") + "   [" + x["kimlik"] + "]")
                       for x in V["parcalar"] if x["grup"] == g]) for g in sorted(sira, key=GRUP_SIRA.index)]
    dahili = [(y.s(4), "Açık" if (y.b(5) or 0) & 0x80 else "BIOS'ta kapalı") for y in yapilar if y.tip == 41 and y.s(4)]
    if dahili:
        B["parca"].append(("BIOS'un bildirdiği dahili aygıtlar", dahili))

    # --- Ekran kartı ve monitör
    vram, gruplar = gpu_bellek(), []
    V["gpu"] = []
    for g in wmi.get("gpu", []):
        ad = g.get("Name", "Ekran kartı")
        V["gpu"].append(ad)
        b = vram.get(ad) or sayi(g.get("AdapterRAM")) & 0xFFFFFFFF
        bellek = boyut(b) if ad in vram or b < 0xFFE00000 else "4 GB veya daha fazla"
        cozunurluk = ""
        if g.get("CurrentHorizontalResolution"):
            cozunurluk = "%s x %s @ %s Hz" % (g["CurrentHorizontalResolution"], g.get("CurrentVerticalResolution"),
                                              g.get("CurrentRefreshRate", "?"))
        gruplar.append((ad, [("Grafik işlemci", g.get("VideoProcessor")), ("Adanmış bellek", bellek),
                             ("Bağlantı", hat.get(ad, "").replace(")", "; boştayken düşer)")),
                             ("Sürücü sürümü", g.get("DriverVersion")), ("Sürücü tarihi", tarih(g.get("DriverDate"))),
                             ("Görüntü", cozunurluk or "Bu karta bağlı ekran yok")]))
    coz = lambda s: "".join(chr(int(x)) for x in (s or "").split(",") if x.strip().isdigit() and x.strip() != "0")
    boylar = dict((e.get("InstanceName"), e) for e in wmi.get("ekranboy", []))
    for e in wmi.get("ekran", []):
        o = boylar.get(e.get("InstanceName"), {})
        inc = ((sayi(o.get("MaxHorizontalImageSize")) ** 2 + sayi(o.get("MaxVerticalImageSize")) ** 2) ** .5) / 2.54
        gruplar.append(("Ekran: " + (coz(e.get("UserFriendlyName")) or "dahili panel"),
                        [("Üretici kodu", coz(e.get("ManufacturerName"))), ("Üretim yılı", e.get("YearOfManufacture")),
                         ("Boyut (yaklaşık)", "%.1f inç" % inc if inc > 1 else "")]))
    B["grafik"] = gruplar

    # --- Diskler
    ortam = {"3": "HDD", "4": "SSD", "5": "SCM"}
    yol = {"3": "ATA", "7": "USB", "8": "RAID", "10": "SAS", "11": "SATA", "12": "SD", "13": "MMC", "17": "NVMe"}
    saglik = {"0": "Sağlıklı", "1": "UYARI", "2": "ARIZALI"}
    fd = dict((d.get("DeviceId"), d) for d in wmi.get("fdisk", []))
    gv = dict((d.get("DeviceId"), d) for d in wmi.get("guven", []))
    V["diskler"], gruplar = [], []
    for d in sorted(wmi.get("disk", []), key=lambda x: sayi(x.get("Index"))):
        no = d.get("Index", "")
        f, r = fd.get(no, {}), gv.get(no, {})
        tur = " ".join(x for x in (yol.get(f.get("BusType"), ""), ortam.get(f.get("MediaType"), "")) if x)
        durum = saglik.get(f.get("HealthStatus"), "")
        isi, saat = sayi(r.get("Temperature")), r.get("PowerOnHours")
        V["diskler"].append({"no": sayi(no), "ad": d.get("Model", "Disk"), "bayt": sayi(d.get("Size")), "tur": tur,
                             "boy": boyut(sayi(d.get("Size")), True),
                             "saglik": durum, "asinma": sayi(r.get("Wear"), -1)})
        gruplar.append(("Disk %s: %s" % (no, d.get("Model", "")), [
            ("Kapasite", boyut(sayi(d.get("Size")), True)), ("Tür", tur or d.get("InterfaceType")), ("Sağlık", durum),
            ("Sıcaklık", "%d °C" % isi if isi else ""),
            ("Çalışma süresi", "%s saat" % saat if saat else ""),
            ("Kullanılmış ömür", "%%%s" % r["Wear"] if r.get("Wear") and "SSD" in tur else ""),
            ("Düzeltilemeyen okuma hatası", r.get("ReadErrorsUncorrected")),
            ("Dönüş hızı", "%s devir/dk" % f["SpindleSpeed"] if 0 < sayi(f.get("SpindleSpeed")) < 20000 else ""),
            ("Ürün yazılımı", d.get("FirmwareRevision")), ("Seri no", d.get("SerialNumber"))]))
    if wmi.get("birim"):
        gruplar.append(("Sürücüler", [
            ("%s %s" % (b.get("DeviceID"), b.get("VolumeName", "")), "%s boş / %s  (%s)" % (
                boyut(sayi(b.get("FreeSpace"))), boyut(sayi(b.get("Size"))), b.get("FileSystem", "?")))
            for b in wmi["birim"] if sayi(b.get("Size"))]))
    B["disk"] = gruplar

    # --- Genişleme yuvaları
    yuvalar = []
    for y in yapilar:
        if y.tip == 9:
            tip = YUVA_TIPI.get(y.b(5), "Diğer")
            gen = YUVA_GENISLIK.get(y.b(6), "")
            if gen and " x" not in tip:
                tip += " " + gen
            yuvalar.append((y.s(4) or "Adsız yuva", "%s  -  %s" % (tip, YUVA_DURUM.get(y.b(7), "Durumu bildirilmiyor"))))
    V["yuvalar"] = yuvalar
    V["sata"] = sum(1 for y in yapilar if y.tip == 8 and (y.b(8) == 0x20 or "SATA" in (y.s(4) + y.s(6)).upper()))
    V["bos_yuva"] = [a for a in yuvalar if a[1].endswith("Boş")]
    dis, ic = [], []
    for y in yapilar:
        if y.tip == 8 and (y.s(6) or y.s(4)):
            ad = y.s(6) or y.s(4)
            (dis if y.s(6) else ic).append((ad, baglanti_aciklama(ad, y.b(8))))
    B["yuva"] = [("PCIe / M.2 yuvaları", [(a, "%s. %s" % (d.replace("  -  ", ", "), yuva_aciklama(d))) for a, d in yuvalar]),
                 ("Arka paneldeki / dışarıdaki bağlantılar", dis), ("Anakart üzerindeki bağlantılar", ic)]

    # --- Ağ, ses, pil
    gruplar = ag_bolumu(wmi)
    sanal_mi = lambda x: x.get("PNPDeviceID", "").upper().startswith(("ROOT\\", "SWD\\"))
    sk = [("Ses", x.get("Name")) for x in wmi.get("ses", []) if not sanal_mi(x)] + [("Kamera", x.get("Name")) for x in wmi.get("kamera", [])]
    if sk:
        gruplar.append(("Ses ve kamera", sk))
    ss = [("Yazılım", x.get("Name")) for x in wmi.get("ses", []) if sanal_mi(x)]
    if ss:
        gruplar.append(("Sanal ses aygıtları (gerçek donanım değil)", ss))
    if wmi.get("yazici"):
        gruplar.append(("Yazıcılar", [("Varsayılan yazıcı" if x.get("Default") == "True" else "Yazıcı", x.get("Name")) for x in wmi["yazici"]]))
    V["pil_saglik"] = None
    if wmi.get("pil"):
        p, tas, tam = w1("pil"), sayi(w1("piltasarim").get("DesignedCapacity")), sayi(w1("piltam").get("FullChargedCapacity"))
        if tas and tam:
            V["pil_saglik"] = min(100, round(100.0 * tam / tas))
        dongu = w1("pildongu").get("CycleCount")
        gruplar.append(("Pil", [
            ("Model", p.get("Name")), ("Şarj", "%%%s" % p["EstimatedChargeRemaining"] if p.get("EstimatedChargeRemaining") else ""),
            ("Fabrika kapasitesi", "%d mWh" % tas if tas else ""), ("Şu anki tam kapasite", "%d mWh" % tam if tam else ""),
            ("Pil sağlığı", "%%%d" % V["pil_saglik"] if V["pil_saglik"] else ""),
            ("Şarj döngüsü", dongu if sayi(dongu) else "")]))
    elif not laptop:
        gruplar.append(("Pil", [("Durum", "Masaüstü bilgisayar, pil yok")]))
    B["cevre"] = gruplar

    V["yukseltme"] = yukseltme.hesapla(V)
    B["ram"] = ram_bolum(ram, V["yukseltme"]["resmi_hiz"])
    B["yukseltme"] = [("Platform", V["yukseltme"]["platform"])]
    V["bulgular"] = bulgular(V)
    # Boş alanları at: ekranda "-" kalabalığı olmasın.
    for ad in B:
        B[ad] = [(b, [(k, str(d)) for k, d in s if d not in (None, "")]) for b, s in B[ad]]
        B[ad] = [g for g in B[ad] if g[1]]
    return V


def ram_bolum(r, resmi=0):
    if not r["yuva"]:
        return []
    azami = boyut(r["azami"]) if r["azami"] else YOK
    g = [("Anakartın desteği", [
        ("Toplam yuva", str(r["yuva"])), ("Dolu / boş", "%d dolu, %d boş" % (r["dolu"], r["bos"])),
        ("Desteklenen azami RAM", azami), ("Yuva başına azami", boyut(r["yuva_azami"]) if r["yuva_azami"] else ""),
        ("RAM tipi", " ".join(x for x in (r["tip"], r["bicim"]) if x)), ("Hata düzeltme (ECC)", r["ecc"]),
        ("Şu an çalışan hız", "%d MT/s (MHz)" % r["calisan"] if r["calisan"] else ""),
        ("İşlemcinin resmî azami RAM hızı", "%s-%d" % (r["tip"], resmi) if resmi else "Tabloda yok; arama düğmesiyle üretici sayfasına bakın")])]
    for m in r["moduller"]:
        if not m["bayt"]:
            g.append((m["yuva"], [("Durum", "Boş"), ("Banka", m["banka"])]))
            continue
        g.append((m["yuva"], [
            ("Durum", "Lehimli, değiştirilemez" if m["lehimli"] else "Dolu"), ("Kapasite", boyut(m["bayt"])),
            ("Tip", " ".join(x for x in (m["tip"], m["bicim"]) if x)),
            ("Modülün hızı", "%d MT/s" % m["hiz"] if m["hiz"] else ""),
            ("Çalıştığı hız", "%d MT/s" % m["calisan"] if m["calisan"] else ""),
            ("Üretici", m["uretici"]), ("Parça no", m["parca"]), ("Seri no", m["seri"]),
            ("Voltaj", ("%.2f V" % m["volt"]).replace(".", ",") if m["volt"] else ""), ("Rank", str(m["sira"] or "")), ("Banka", m["banka"])]))
    return g


def bulgular(V):
    """Özet sayfasındaki yorumlar: (seviye, metin). seviye: iyi / dikkat / kotu / bilgi"""
    r, w, s = V["ram"], V["wmi"], []
    if not V["smbios"]:
        s.append(("kotu", "BIOS tablosu okunamadı; yuva ve anakart bilgileri eksik. Sanal makinelerde bu normaldir."))
    elif not r["yuva"]:
        s.append(("dikkat", "BIOS, RAM yuvası bilgisi vermedi; yuva sayısı ve azami RAM gösterilemiyor."))
    if not w.get("os"):
        s.append(("dikkat", "Windows sorgusu (PowerShell/WMI) cevap vermedi; ekran kartı, disk, pil ve olay kaydı bilgileri eksik."))
    if r["yuva"]:
        if r["bos"] > 0:
            s.append(("iyi", "%d boş RAM yuvası var. %s modül eklenebilir." % (r["bos"], " ".join(x for x in (r["tip"], r["bicim"]) if x) or "Uyumlu")))
        elif not r["lehimli"]:
            s.append(("bilgi", "Bütün RAM yuvaları dolu. Artırmak için mevcut modülleri daha büyükleriyle değiştirmek gerekir."))
        if r["lehimli"]:
            s.append(("dikkat", "RAM'in bir kısmı veya tamamı anakarta lehimli görünüyor; lehimli kısım değiştirilemez."))
        if r["dolu"] == 1 and r["yuva"] > 1 and not r["lehimli"]:
            s.append(("dikkat", "Tek modül takılı. İkinci bir eş modül çift kanala geçirir, özellikle dahili grafikte hız kazandırır."))
        hiz = V["yukseltme"]["resmi_hiz"]
        if hiz and r["calisan"] and r["calisan"] < min(hiz, r["modul_hiz"] or hiz) - 20:
            s.append(("dikkat", "RAM %d MHz çalışıyor; modül %d, işlemci %d MHz destekliyor. BIOS'taki bellek hızı (XMP/EXPO) ayarını kontrol edin." % (r["calisan"], r["modul_hiz"] or hiz, hiz)))
        elif r["modul_hiz"] and r["calisan"] and r["calisan"] < r["modul_hiz"] - 20:
            s.append(("dikkat", "RAM %d MT/s destekliyor ama %d MT/s çalışıyor. XMP/EXPO kapalı olabilir ya da işlemci/anakart sınırıdır." % (r["modul_hiz"], r["calisan"])))
        if r["azami_supheli"]:
            s.append(("dikkat", "BIOS'un azami RAM beyanı takılı RAM ile çelişiyor; gerçek sınır daha yüksek. Üretici sayfasına bakın."))
    if any(V["bos_yuva"]):
        s.append(("bilgi", "Boş genişleme yuvası: " + ", ".join(a for a, _ in V["bos_yuva"][:5])))
    for d in V["diskler"]:
        if d["saglik"] in ("UYARI", "ARIZALI"):
            s.append(("kotu", "%s sağlık durumu: %s. Hemen yedek alın." % (d["ad"], d["saglik"])))
        elif d["asinma"] >= 80:
            s.append(("dikkat", "%s ömrünün %%%d'ini kullanmış." % (d["ad"], d["asinma"])))
    if any(x.get("PredictFailure") == "True" for x in w.get("smart", [])):
        s.append(("kotu", "SMART bir disk için arıza öngörüyor. Hemen yedek alın."))
    if V["pil_saglik"] is not None and V["pil_saglik"] < 70:
        s.append(("dikkat", "Pil fabrika kapasitesinin %%%d'ine düşmüş." % V["pil_saglik"]))
    if any("Microsoft Basic" in g or "Temel Görüntü" in g for g in V["gpu"]):
        s.append(("dikkat", "Ekran kartı sürücüsü kurulu değil, Windows temel sürücüyle çalışıyor."))
    for x in w.get("sorunlu", [])[:4]:
        s.append(("dikkat", "Aygıt Yöneticisi'nde sorunlu aygıt: %s (kod %s)" % (x.get("Name", "adsız"), x.get("ConfigManagerErrorCode"))))
    o = (w.get("olay") or [{}])[0]
    if sayi(o.get("whea")):
        s.append(("kotu", "Son 30 günde %s donanım hatası (WHEA) kaydı var. İşlemci, RAM veya PCIe kaynaklı olabilir." % o["whea"]))
    if sayi(o.get("disk")):
        s.append(("kotu", "Son 30 günde %s disk hatası kaydı var. Yüzey taraması yapın." % o["disk"]))
    if sayi(o.get("guc")):
        s.append(("dikkat", "Son 30 günde %s beklenmedik kapanma var. Güç, ısınma veya donma kaynaklı olabilir." % o["guc"]))
    return s
