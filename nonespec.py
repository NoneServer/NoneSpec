# -*- coding: utf-8 -*-
"""
NoneSpec - Kasayı açmadan donanımı gösterir, test eder ve ne kadar yükseltilebileceğini söyler.
Bir noneserver ürünüdür: https://noneserver.com

Çalıştırma : python nonespec.py
Rapor      : python nonespec.py --rapor cikti.html   (arayüz açmadan)
EXE        : build_exe.bat
Ek kütüphane gerekmez. Windows 7/8/8.1/10/11, 32 ve 64 bit.
"""
import ctypes
import html
import os
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import webbrowser
from tkinter import filedialog, ttk

import donanim_okuyucu as okuyucu
import testler

SURUM = "1.2.0"
AD = "NoneSpec"
SITE, DEPO = "https://noneserver.com", "https://github.com/NoneServer/NoneSpec"


def varlik(ad):
    """Paketteki dosyanın yolu (EXE içinde geçici klasör, kaynaktan çalışırken proje klasörü)."""
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "varlik", ad)


# noneserver ürün ailesi: koyu nötr zemin, marka kırmızısı yalnızca seçili öğe ve ana düğmede
ZEMIN, YAN, PANEL, PANEL2 = "#15151B", "#0F0F14", "#1E1E26", "#2A2A34"
CIZGI, METIN, SOLUK, VURGU, MARKA = "#3A3A47", "#F1F1F4", "#A3A3B2", "#C9C9D6", "#D4141C"
RENK = {"iyi": "#7CCB93", "dikkat": "#E8B85C", "kotu": "#FF7B72", "bilgi": "#8DB7E8"}
YUKSELTME = {"acik": ("BOŞ YER VAR", "iyi"), "degisim": ("DEĞİŞTİRİLEBİLİR", "bilgi"), "sinirli": ("SINIRLI", "dikkat"),
             "sinirda": ("SON SINIRDA", "dikkat"), "sabit": ("SABİT", "kotu"), "bilinmiyor": ("BİLİNMİYOR", "dikkat")}
SEVIYE = {"iyi": "İYİ", "dikkat": "DİKKAT", "kotu": "SORUN", "bilgi": "BİLGİ"}
SAYFALAR = [("ozet", "Özet"), ("yukseltme", "Yükseltme rehberi"), ("ram", "RAM"), ("anakart", "Anakart ve BIOS"),
            ("parca", "Anakart parçaları"), ("islemci", "İşlemci"),
            ("grafik", "Ekran kartı ve ekran"), ("disk", "Diskler"), ("yuva", "Yuvalar ve bağlantılar"),
            ("cevre", "Ağ, ses, pil"), ("test", "Testler"), ("hakkinda", "Hakkında")]
BOS_MESAJ = {
    "ram": "BIOS, RAM yuvası bilgisi vermiyor. Sanal makinelerde ve bazı eski BIOS'larda görülür.",
    "yuva": "BIOS, genişleme yuvası bilgisi vermiyor. Laptoplarda sık görülür.",
}


class Uygulama(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.olcek = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.title(AD + "  |  noneserver.com")
        try:
            self.iconbitmap(default=varlik("nonespec.ico"))
        except tk.TclError:
            pass
        self.logo = tk.PhotoImage(file=varlik("nonespec-%d.png" % (64 if self.olcek >= 1.75 else 32)))
        self.logo_b = tk.PhotoImage(file=varlik("nonespec-%d.png" % (128 if self.olcek >= 1.75 else 64)))
        self.configure(bg=ZEMIN)
        en, boy = min(self.px(1120), self.winfo_screenwidth() - 40), min(self.px(760), self.winfo_screenheight() - 90)
        self.geometry("%dx%d+%d+%d" % (en, boy, (self.winfo_screenwidth() - en) // 2, max(0, (self.winfo_screenheight() - boy) // 2 - 20)))
        self.minsize(min(self.px(860), en), min(self.px(520), boy))
        self.V, self.sayfa, self.gorev, self.sonuclar = None, "ozet", None, []
        self.kuyruk, self.sira, self.gpu_pencere = queue.Queue(), [], None
        self.canli = {}
        self._stil()
        self._yan_menu()
        self._govde()
        self.protocol("WM_DELETE_WINDOW", self.kapat)
        self.after(80, self._kuyruk_isle)
        self.yenile()
        threading.Thread(target=self._izle, daemon=True).start()

    # ---------------------------------------------------------------- temel
    def px(self, n):
        return int(n * self.olcek)

    def _stil(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=ZEMIN, bordercolor=ZEMIN, arrowcolor=SOLUK,
                    lightcolor=PANEL2, darkcolor=PANEL2)
        s.map("Vertical.TScrollbar", background=[("active", CIZGI), ("disabled", ZEMIN)])
        s.configure("TProgressbar", background=MARKA, troughcolor=PANEL2, bordercolor=PANEL2, lightcolor=MARKA, darkcolor=MARKA)
        s.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=METIN, arrowcolor=METIN, bordercolor=CIZGI,
                    lightcolor=PANEL2, darkcolor=PANEL2)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", METIN)],
              selectbackground=[("readonly", PANEL2)], selectforeground=[("readonly", METIN)])
        for a, d in (("background", PANEL2), ("foreground", METIN), ("selectBackground", CIZGI), ("selectForeground", METIN)):
            self.option_add("*TCombobox*Listbox." + a, d)

    def yazi(self, ust, metin, boy=10, renk=METIN, kalin=False, **k):
        yer = k.pop("bg", ust["bg"])
        return tk.Label(ust, text=metin, bg=yer, fg=renk, font=("Segoe UI Semibold" if kalin else "Segoe UI", boy),
                        anchor="w", justify="left", **k)

    def dugme(self, ust, metin, komut, ana=False):
        z, y = (MARKA, "#FFFFFF") if ana else (PANEL2, METIN)
        d = tk.Button(ust, text=metin, command=komut, bg=z, fg=y, activebackground="#A80E15" if ana else CIZGI, activeforeground=y,
                      disabledforeground="#667885", relief="flat", bd=0, padx=self.px(14), pady=self.px(6), cursor="hand2",
                      font=("Segoe UI Semibold", 10), highlightthickness=self.px(2), highlightbackground=ust["bg"], highlightcolor=METIN)
        return d

    def baglanti(self, ust, metin, adres):
        e = tk.Label(ust, text=metin, bg=ust["bg"], fg=SOLUK, cursor="hand2", font=("Segoe UI", 10, "underline"))
        e.bind("<Button-1>", lambda _: webbrowser.open(adres))
        e.bind("<Enter>", lambda _: e.configure(fg=METIN))
        e.bind("<Leave>", lambda _: e.configure(fg=SOLUK))
        return e

    def _yan_menu(self):
        y = tk.Frame(self, bg=YAN, width=self.px(220))
        y.pack(side="left", fill="y")
        y.pack_propagate(False)
        b = tk.Frame(y, bg=YAN)
        b.pack(fill="x", padx=self.px(18), pady=(self.px(18), self.px(14)))
        tk.Label(b, image=self.logo, bg=YAN).pack(side="left", padx=(0, self.px(10)))
        self.yazi(b, AD, 15, kalin=True).pack(side="left")
        self.menu = {}
        for k, ad in SAYFALAR:
            b = tk.Button(y, text=ad, command=lambda k=k: self.goster(k), relief="flat", bd=0, anchor="w", padx=self.px(18),
                          pady=self.px(6), font=("Segoe UI", 10), cursor="hand2", activebackground=PANEL2, activeforeground=METIN)
            b.pack(fill="x")
            self.menu[k] = b
        alt = tk.Frame(y, bg=YAN)
        alt.pack(side="bottom", fill="x", padx=self.px(14), pady=self.px(14))
        self.dugme(alt, "Raporu kaydet", self.rapor_kaydet).pack(fill="x", pady=(0, self.px(6)))
        self.dugme(alt, "Bilgileri yenile", self.yenile).pack(fill="x", pady=(0, self.px(6)))
        if not okuyucu.yonetici_mi():
            self.dugme(alt, "Yönetici olarak aç", self.yonetici_ac).pack(fill="x", pady=(0, self.px(6)))
        self.baglanti(alt, "noneserver.com", SITE).pack(pady=(self.px(4), 0))

    def _govde(self):
        d = tk.Frame(self, bg=ZEMIN)
        d.pack(side="left", fill="both", expand=True)
        self.tuval = tk.Canvas(d, bg=ZEMIN, highlightthickness=0)
        cub = ttk.Scrollbar(d, command=self.tuval.yview)
        cub.pack(side="right", fill="y")
        self.tuval.pack(side="left", fill="both", expand=True)
        self.tuval.configure(yscrollcommand=cub.set)
        self.ic = tk.Frame(self.tuval, bg=ZEMIN)
        no = self.tuval.create_window(0, 0, window=self.ic, anchor="nw")
        self.ic.bind("<Configure>", lambda e: self.tuval.configure(scrollregion=(0, 0, e.width, e.height)))
        self.tuval.bind("<Configure>", lambda e: self.tuval.itemconfigure(no, width=e.width))
        self.bind_all("<MouseWheel>", self._tekerlek)

    def _tekerlek(self, e):
        if isinstance(e.widget, (tk.Text, str)) or self.ic.winfo_height() <= self.tuval.winfo_height():
            return
        self.tuval.yview_scroll(int(-e.delta / 60) or (-1 if e.delta > 0 else 1), "units")

    def goster(self, k):
        self.sayfa = k
        for a, b in self.menu.items():
            b.configure(bg=PANEL2 if a == k else YAN, fg=METIN if a == k else SOLUK)
        for c in self.ic.winfo_children():
            c.destroy()
        self.canli = {}
        self.tuval.yview_moveto(0)
        s = tk.Frame(self.ic, bg=ZEMIN)
        s.pack(fill="both", expand=True, padx=self.px(28), pady=self.px(22))
        if k == "hakkinda":
            return self._hakkinda(s)
        if self.V is None:
            self.yazi(s, "Donanım okunuyor...", 16, kalin=True).pack(fill="x")
            self.yazi(s, "İlk okuma yaklaşık 5-30 saniye sürer.", 10, SOLUK).pack(fill="x", pady=self.px(6))
            return
        if k == "ozet":
            self._ozet(s)
        elif k == "test":
            self._test_sayfasi(s)
        else:
            self.yazi(s, dict(SAYFALAR)[k], 18, kalin=True).pack(fill="x", pady=(0, self.px(14)))
            if k == "ram":
                self._ram_gorsel(s)
            elif k == "yukseltme":
                self._yukseltme(s)
            g = self.V["bolumler"].get(k) or []
            if not g:
                self.yazi(s, BOS_MESAJ.get(k, "Windows bu bölüm için bilgi vermedi."), 11, SOLUK, wraplength=self.px(700)).pack(fill="x")
            for b, satirlar in g:
                self._grup(s, b, satirlar)

    def _grup(self, ust, baslik, satirlar):
        self.yazi(ust, baslik, 11, VURGU, kalin=True, wraplength=self.px(760)).pack(fill="x", pady=(self.px(10), self.px(5)))
        p = tk.Frame(ust, bg=PANEL)
        p.pack(fill="x", pady=(0, self.px(8)))
        p.columnconfigure(1, weight=1)
        for i, (a, d) in enumerate(satirlar):
            if i:
                tk.Frame(p, bg=PANEL2, height=1).grid(row=2 * i - 1, column=0, columnspan=2, sticky="ew", padx=self.px(14))
            self.yazi(p, a, 10, SOLUK, wraplength=self.px(250)).grid(row=2 * i, column=0, sticky="nw", padx=self.px(14), pady=self.px(6))
            # Salt okunur kutu: değer fareyle seçilip kopyalanabilir.
            e = tk.Entry(p, bg=PANEL, fg=METIN, readonlybackground=PANEL, relief="flat", bd=0, highlightthickness=0,
                         font=("Segoe UI", 10), selectbackground=CIZGI, selectforeground=METIN)
            e.insert(0, d)
            e.configure(state="readonly")
            e.grid(row=2 * i, column=1, sticky="ew", padx=(0, self.px(14)), pady=self.px(6))
        p.columnconfigure(0, minsize=self.px(270))

    # ---------------------------------------------------------------- yükseltme ve hakkında
    def _yukseltme(self, s):
        for ad, durum, simdi, hedef, notlar in self.V["yukseltme"]["satirlar"]:
            et, renk = YUKSELTME[durum]
            p = tk.Frame(s, bg=PANEL)
            p.pack(fill="x", pady=(0, self.px(8)))
            u = tk.Frame(p, bg=PANEL)
            u.pack(fill="x", padx=self.px(16), pady=(self.px(12), self.px(4)))
            self.yazi(u, ad, 12, kalin=True).pack(side="left")
            self.yazi(u, et, 9, RENK[renk], kalin=True).pack(side="right")
            o = tk.Frame(p, bg=PANEL)
            o.pack(fill="x", padx=self.px(16))
            for i, (b, d) in enumerate((("Şu an", simdi), ("En fazla", hedef))):
                o.columnconfigure(i, weight=1, uniform="a")
                h = tk.Frame(o, bg=PANEL)
                h.grid(row=0, column=i, sticky="new")
                self.yazi(h, b, 9, SOLUK).pack(anchor="w")
                self.yazi(h, d, 12, kalin=True, wraplength=self.px(370)).pack(anchor="w")
            for n in notlar:
                self.yazi(p, n, 10, SOLUK, wraplength=self.px(770)).pack(fill="x", padx=self.px(16), pady=(self.px(4), 0))
            tk.Frame(p, bg=PANEL, height=self.px(12)).pack()
        f = tk.Frame(s, bg=ZEMIN)
        f.pack(fill="x", pady=self.px(4))
        self.dugme(f, "Anakartın destek sayfasını ara", lambda: self.ara(self.kart_adi() + " support CPU memory QVL")).pack(side="left")

    def _hakkinda(self, s):
        f = tk.Frame(s, bg=ZEMIN)
        f.pack(fill="x", pady=(0, self.px(14)))
        tk.Label(f, image=self.logo_b, bg=ZEMIN).pack(side="left", padx=(0, self.px(16)))
        y = tk.Frame(f, bg=ZEMIN)
        y.pack(side="left")
        self.yazi(y, "NoneSpec " + SURUM, 18, kalin=True).pack(anchor="w")
        self.yazi(y, "Bir noneserver ürünüdür. Ücretsiz ve açık kaynak (AGPL-3.0).", 10, SOLUK).pack(anchor="w")
        self.yazi(s, "Kasayı veya laptopu sökmeden donanımı gösterir, gerçek yükle test eder ve ne kadar yükseltilebileceğini söyler. "
                     "Hiçbir bilgiyi internete göndermez; yalnızca bastığınız arama ve bağlantı düğmeleri tarayıcınızı açar.",
                  11, wraplength=self.px(740)).pack(fill="x", pady=(0, self.px(14)))
        for ad, adres in (("noneserver.com", SITE), ("Diğer noneserver ürünleri", SITE + "/urunler"),
                          ("Kaynak kod: github.com/NoneServer/NoneSpec", DEPO), ("Hata bildir veya özellik iste", DEPO + "/issues")):
            self.baglanti(s, ad, adres).pack(anchor="w", pady=self.px(4))
        self.yazi(s, "Yükseltme bilgileri platform sınırlarına dayanır. Parça almadan önce anakart üreticisinin destek listesini kontrol edin.",
                  10, SOLUK, wraplength=self.px(740)).pack(fill="x", pady=(self.px(16), 0))

    def kart_adi(self):
        return self.V["model"] if self.V["laptop"] else (self.V["kart"] or self.V["model"])

    # ---------------------------------------------------------------- özet ve RAM
    def _ozet(self, s):
        V, r = self.V, self.V["ram"]
        self.yazi(s, V["model"], 18, kalin=True, wraplength=self.px(800)).pack(fill="x")
        self.yazi(s, V["cpu"], 11, SOLUK, wraplength=self.px(800)).pack(fill="x", pady=(self.px(2), self.px(14)))
        self._ram_gorsel(s)
        canli = tk.Frame(s, bg=ZEMIN)
        canli.pack(fill="x", pady=(self.px(4), self.px(8)))
        self._canli_kur(canli)
        self.yazi(s, "Tespitler", 11, VURGU, kalin=True).pack(fill="x", pady=(self.px(8), self.px(5)))
        p = tk.Frame(s, bg=PANEL)
        p.pack(fill="x")
        for sev, m in V["bulgular"] or [("iyi", "Dikkat gerektiren bir şey bulunmadı.")]:
            f = tk.Frame(p, bg=PANEL)
            f.pack(fill="x", padx=self.px(14), pady=self.px(6))
            self.yazi(f, SEVIYE[sev], 9, RENK[sev], kalin=True, width=9).pack(side="left", anchor="n", pady=self.px(1))
            self.yazi(f, m, 10, wraplength=self.px(660)).pack(side="left", fill="x")
        satir = [("Ekran kartı", ", ".join(V["gpu"]))] + [
            ("Disk %d" % d["no"], "%s  -  %s %s" % (d["ad"], okuyucu.boyut(d["bayt"], True), d["tur"])) for d in V["diskler"]]
        satir = [("Anakart", V["kart"])] + satir + [(a, d) for b, x in V["bolumler"]["anakart"] if b == "Windows" for a, d in x if a in ("Sürüm", "Mimari")]
        satir = [x for x in satir if x[1]]
        if satir:
            self._grup(s, "Kısa liste", satir)

    def _ram_gorsel(self, s):
        """Yuvaları anakarttaki gibi çizer: dolu yuvalar dolgulu, boşlar kesik çizgili."""
        r = self.V["ram"]
        if not r["yuva"]:
            return
        p = tk.Frame(s, bg=PANEL)
        p.pack(fill="x", pady=(0, self.px(12)))
        ust = tk.Frame(p, bg=PANEL)
        ust.pack(fill="x", padx=self.px(18), pady=(self.px(14), self.px(8)))
        for a, d in (("Takılı RAM", okuyucu.boyut(r["takili"])), ("Azami destek", "Belirsiz" if r["azami_supheli"] or not r["azami"] else okuyucu.boyut(r["azami"])),
                     ("Yuva", "%d / %d dolu" % (r["dolu"], r["yuva"])),
                     ("Çalışan hız", "%d MHz" % r["calisan"] if r["calisan"] else "Bilinmiyor"), ("Tip", r["tip"] or "Bilinmiyor")):
            f = tk.Frame(ust, bg=PANEL)
            f.pack(side="left", padx=(0, self.px(30)))
            self.yazi(f, a, 9, SOLUK).pack(anchor="w")
            self.yazi(f, d, 15, kalin=True).pack(anchor="w")
        h, sat = self.px(30), self.px(38)
        mod = r["moduller"]
        c = tk.Canvas(p, bg=PANEL, highlightthickness=0, height=sat * len(mod) + self.px(8))
        c.pack(fill="x", padx=self.px(18), pady=(0, self.px(10)))

        def ciz(_=None):
            c.delete("all")
            x0, x1 = self.px(170), c.winfo_width() - 2
            for i, m in enumerate(mod):
                y = i * sat + self.px(2)
                c.create_text(0, y + h / 2, text=m["yuva"][:24], anchor="w", fill=SOLUK, font=("Segoe UI", 10))
                if m["bayt"]:
                    c.create_rectangle(x0, y, x1, y + h, fill=PANEL2, outline=SOLUK)
                    # Altın temas uçları; ortadaki çentik gerçek modüldeki gibi boş bırakılır.
                    for x in range(x0 + self.px(6), x1 - self.px(4), self.px(7)):
                        if abs((x - x0) / float(x1 - x0) - .56) > .012:
                            c.create_rectangle(x, y + h - self.px(5), x + self.px(4), y + h, fill="#B99A55", outline="")
                    hiz = m["calisan"] or m["hiz"]
                    t = "   ".join(z for z in (okuyucu.boyut(m["bayt"]), m["tip"], "%d MHz" % hiz if hiz else "", m["uretici"],
                                               m["parca"], "lehimli" if m["lehimli"] else "") if z)
                    c.create_text(x0 + self.px(12), y + h / 2 - self.px(3), text=t, anchor="w", fill=METIN, font=("Segoe UI Semibold", 10))
                else:
                    c.create_rectangle(x0, y, x1, y + h, outline=SOLUK, dash=(4, 4))
                    ek = "en fazla %s takılabilir" % okuyucu.boyut(r["yuva_azami"]) if r["yuva_azami"] and not r["azami_supheli"] else ""
                    c.create_text(x0 + self.px(12), y + h / 2, text="Boş" + ("   " + ek if ek else ""), anchor="w", fill=SOLUK, font=("Segoe UI", 10))
        c.bind("<Configure>", ciz)
        alt = tk.Frame(p, bg=PANEL)
        alt.pack(fill="x", padx=self.px(16), pady=(0, self.px(14)))
        self.dugme(alt, "Anakartın azami RAM hızını ara", lambda: self.ara(self.kart_adi() + " specifications maximum memory speed MHz supported")).pack(side="left", padx=(0, self.px(8)))
        self.dugme(alt, "İşlemcinin RAM desteğini ara", lambda: self.ara(self.V["cpu"].split("@")[0] + " specifications memory types max memory size speed")).pack(side="left")

    def ara(self, q):
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(q))

    # ---------------------------------------------------------------- canlı değerler
    CANLI = (("cpu", "İşlemci yükü", "%%%d"), ("mhz", "İşlemci frekansı", "%d MHz"), ("cpu_isi", "Kasa/CPU (ACPI)", "%d °C"),
             ("ram", "RAM kullanımı", "%%%d"), ("gpu", "Ekran kartı yükü", "%%%d"), ("gpu_isi", "Ekran kartı", "%d °C"))

    def _canli_kur(self, ust):
        for k, ad, _ in self.CANLI:
            f = tk.Frame(ust, bg=PANEL)
            f.pack(side="left", fill="x", expand=True, padx=(0, 0 if k == "gpu_isi" else self.px(8)))
            self.yazi(f, ad, 9, SOLUK).pack(anchor="w", padx=self.px(10), pady=(self.px(8), 0))
            e = self.yazi(f, "-", 12, kalin=True)
            e.pack(anchor="w", padx=self.px(10), pady=(0, self.px(8)))
            self.canli[k] = e

    def _izle(self):
        izleyici = None
        while True:
            try:
                if izleyici is None:
                    izleyici = testler.Izleyici(okuyucu.kayit(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "~MHz") or 0)
                self.son = izleyici.oku()
                self.kuyruk.put(("canli", self.son))
            except Exception as e:  # izleme bozulsa da program çalışmaya devam etsin
                self.kuyruk.put(("canli_hata", str(e)))
                return
            time.sleep(1)

    son = {}

    def _kuyruk_isle(self):
        try:
            while True:
                tur, v = self.kuyruk.get_nowait()
                if tur == "canli":
                    for k, _, b in self.CANLI:
                        if k in self.canli:
                            self.canli[k].configure(text=b % v[k] if v.get(k) is not None else "Yok")
                elif tur == "veri":
                    self.V = v
                    self.goster(self.sayfa)
                elif tur == "hata":
                    self.pencere("Okuma hatası", v)
                elif tur == "yaz":
                    self._log(v)
                elif tur == "ilerle":
                    self._ilerleme(*v)
                elif tur == "bitti":
                    self._test_bitti(*v)
        except queue.Empty:
            pass
        self.after(80, self._kuyruk_isle)

    def yenile(self):
        if self.gorev:
            return self.pencere("Test sürüyor", "Bilgileri yenilemek için önce testin bitmesini bekleyin.")
        self.V = None
        self.goster(self.sayfa)

        def is_():
            try:
                self.kuyruk.put(("veri", okuyucu.topla()))
            except Exception as e:
                self.kuyruk.put(("hata", "Donanım bilgisi okunamadı: %r" % e))
        threading.Thread(target=is_, daemon=True).start()

    # ---------------------------------------------------------------- testler
    def _test_sayfasi(self, s):
        self.yazi(s, "Testler", 18, kalin=True).pack(fill="x")
        self.yazi(s, "Testler gerçek yük bindirir. Laptopu prize takın, açık işlerinizi kaydedin. Aynı anda tek test çalışır.",
                  10, SOLUK, wraplength=self.px(780)).pack(fill="x", pady=(self.px(2), self.px(12)))
        self.dugmeler = []

        def satir(ad, aciklama, secenekler, baslat):
            f = tk.Frame(s, bg=PANEL)
            f.pack(fill="x", pady=(0, self.px(6)))
            b = self.dugme(f, "Başlat", None)
            b.pack(side="right", padx=self.px(14), pady=self.px(10))
            self.dugmeler.append(b)
            kutular = []
            for liste, vars_, gen in reversed(secenekler):
                k = ttk.Combobox(f, values=liste, state="readonly", width=gen, font=("Segoe UI", 10))
                k.current(vars_)
                k.pack(side="right", padx=(self.px(6), 0))
                kutular.insert(0, k)
            y = tk.Frame(f, bg=PANEL)
            y.pack(side="left", fill="x", padx=self.px(14), pady=self.px(8))
            self.yazi(y, ad, 11, kalin=True).pack(anchor="w")
            self.yazi(y, aciklama, 9, SOLUK, wraplength=self.px(400)).pack(anchor="w")
            b.configure(command=lambda: baslat(*[k.current() for k in kutular]))
        izle = lambda: self.son
        dk = ["1 dakika", "5 dakika", "15 dakika", "60 dakika"]
        sn = [60, 300, 900, 3600]
        suruculer = [b["DeviceID"] + "\\" for b in self.V["wmi"].get("birim", []) if okuyucu.sayi(b.get("Size"))] or [os.environ.get("SystemDrive", "C:") + "\\"]
        satir("İşlemci", "Bütün çekirdekleri yükler, her hesabı doğrular, ısınınca yavaşlamayı yakalar.", [(dk, 0, 11)],
              lambda i: self.baslat("İşlemci", lambda g: testler.cpu_testi(g, sn[i], izle)))
        satir("RAM", "Boş RAM'i 6 desenle yazıp geri okur, hatalı bayt arar.",
              [(["%50", "%75", "%90"], 1, 6), (["1 tur", "3 tur", "10 tur"], 0, 7)],
              lambda y, t: self.baslat("RAM", lambda g: testler.ram_testi(g, (50, 75, 90)[y], (1, 3, 10)[t])))
        satir("Ekran kartı", "OpenGL ile 3B gölgelendirici çizer, kareleri piksel piksel doğrular.", [(dk, 0, 11)],
              lambda i: self.gpu_baslat(sn[i]))
        satir("Disk hızı", "Geçici dosyayla yazma, okuma ve 4K ölçer. Dosyalarınıza dokunmaz.",
              [(suruculer, 0, 6), (["512 MB", "1 GB", "4 GB"], 1, 8)],
              lambda d, b: self.baslat("Disk hızı", lambda g: testler.disk_testi(g, suruculer[d], (512, 1024, 4096)[b])))
        diskler = self.V["diskler"]
        if diskler:
            satir("Disk yüzeyi", "Diski sadece okuyarak bozuk bölge arar. Yönetici izni ister.",
                  [(["%d: %s" % (d["no"], d["ad"]) for d in diskler], 0, 20), (["Hızlı", "Tam"], 0, 6)],
                  lambda d, t: self.baslat("Disk yüzeyi", lambda g: testler.yuzey_testi(g, diskler[d]["no"], t == 1)))
        satir("Ekran paneli", "Tam ekran düz renkler: ölü piksel, leke ve ışık sızması gözle aranır.", [], self.piksel_testi)
        f = tk.Frame(s, bg=ZEMIN)
        f.pack(fill="x", pady=self.px(8))
        b = self.dugme(f, "Hepsini sırayla çalıştır (yaklaşık 5 dk)", lambda: self.hepsi(suruculer[0]), ana=True)
        b.pack(side="left")
        self.dugmeler.append(b)
        self.dur_d = self.dugme(f, "Durdur", self.durdur_sor)
        self.dur_d.pack(side="left", padx=self.px(8))
        c = tk.Frame(s, bg=ZEMIN)
        c.pack(fill="x", pady=(0, self.px(10)))
        self._canli_kur(c)
        self.cubuk = ttk.Progressbar(s, maximum=1.0)
        self.cubuk.pack(fill="x", pady=(self.px(4), self.px(2)))
        self.durum = self.yazi(s, "Hazır", 9, SOLUK)
        self.durum.pack(fill="x")
        self.log = tk.Text(s, bg=YAN, fg=METIN, height=12, relief="flat", font=("Consolas", 10), wrap="word", padx=self.px(12),
                           pady=self.px(10), highlightthickness=0, state="disabled")
        self.log.pack(fill="both", expand=True, pady=(self.px(8), 0))
        for a, r in RENK.items():
            self.log.tag_configure(a, foreground=r)
        for m, sev in self.gunluk:
            self._log_bas(m, sev)
        self._dugme_durum()

    gunluk = []

    def _log(self, m, sev=None):
        self.gunluk = (self.gunluk + [(m, sev)])[-400:]
        if self.sayfa == "test" and self.V:
            self._log_bas(m, sev)

    def _log_bas(self, m, sev):
        self.log.configure(state="normal")
        self.log.insert("end", m + "\n", sev or ())
        self.log.configure(state="disabled")
        self.log.see("end")

    def _ilerleme(self, oran, metin):
        if self.sayfa == "test" and self.V:
            self.cubuk["value"] = max(0, min(1, oran))
            self.durum.configure(text=metin)

    def _dugme_durum(self):
        if self.sayfa == "test" and self.V:
            for d in self.dugmeler:
                d.configure(state="disabled" if self.gorev else "normal")
            self.dur_d.configure(state="normal" if self.gorev else "disabled")

    def _basla(self, ad):
        self.gorev = testler.Gorev(lambda m: self.kuyruk.put(("yaz", m)), lambda o, m: self.kuyruk.put(("ilerle", (o, m))))
        self.gorev.ad = ad
        # Test sürerken bilgisayar uykuya geçmesin, ekran kapanmasın.
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000003))
        self._log("[%s] %s testi başladı" % (time.strftime("%H:%M:%S"), ad), "bilgi")
        self._dugme_durum()
        if self.sayfa == "test":
            self.tuval.yview_moveto(1)  # ilerleme ve günlük görünsün
        return self.gorev

    def baslat(self, ad, is_):
        if self.gorev:
            return
        g = self._basla(ad)

        def sar():
            try:
                s = is_(g)
            except Exception as e:
                s = ("dikkat", "Test tamamlanamadı: %r" % e)
            self.kuyruk.put(("bitti", (ad, s)))
        threading.Thread(target=sar, daemon=True).start()

    def _test_bitti(self, ad, s):
        durduruldu = self.gorev.dur.is_set()
        self.gorev = None
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000000))
        self.sonuclar.append((time.strftime("%d.%m.%Y %H:%M"), ad, s[0], s[1]))
        self._log("%s: %s" % (SEVIYE[s[0]], s[1]), s[0])
        self._ilerleme(0, "Hazır")
        self._dugme_durum()
        if durduruldu:
            self.sira = []
        if self.sira:
            self.after(1500, self.sira.pop(0))

    def hepsi(self, surucu):
        self.sira = [
            lambda: self.baslat("RAM", lambda g: testler.ram_testi(g, 75, 1)),
            lambda: self.baslat("Disk hızı", lambda g: testler.disk_testi(g, surucu, 1024)),
            lambda: self.gpu_baslat(60)]
        self.baslat("İşlemci", lambda g: testler.cpu_testi(g, 60, lambda: self.son))

    def durdur_sor(self):
        def evet():
            if self.gorev:
                self.gorev.dur.set()
        self.pencere("Testi durdur", "%s testi durdurulsun mu? O ana kadarki sonuç kaydedilir." % self.gorev.ad, [("Durdur", evet, True), ("Devam et", None, False)])

    def gpu_baslat(self, saniye):
        """OpenGL penceresi arayüz iş parçacığında çalışmak zorunda; kareler after() ile çizilir."""
        if self.gorev:
            return
        g = self._basla("Ekran kartı")
        p = self.gpu_pencere = tk.Toplevel(self, bg="black")
        p.title("Ekran kartı testi - kapatmak için Esc")
        w, h = 960, 540
        p.geometry("%dx%d+%d+%d" % (w, h, max(0, (self.winfo_screenwidth() - w) // 2), max(0, (self.winfo_screenheight() - h) // 2 - 30)))
        p.resizable(False, False)
        f = tk.Frame(p, bg="", width=w, height=h)  # bg="": tk zemini boyamasın, OpenGL görüntüsünü silmesin
        f.pack()
        p.update()
        p.bind("<Escape>", lambda e: g.dur.set())
        p.protocol("WM_DELETE_WINDOW", g.dur.set)
        p.focus_force()

        def bitir(s, t=None):
            if t:
                t.kapat()
            self.gpu_pencere = None
            p.destroy()
            self._test_bitti("Ekran kartı", s)
        try:
            t = testler.GpuTesti(f.winfo_id(), w, h)
        except Exception as e:
            return bitir(("dikkat", "Ekran kartı testi açılamadı: %s" % e))
        self._log("Çizen kart: %s, OpenGL %s" % (t.kart, t.surum))
        if len(self.V["gpu"]) > 1:
            self._log("Birden çok ekran kartı var. Diğerini test etmek için Windows Ayarlar > Ekran > Grafik bölümünden bu programa yüksek performans seçin.")
        bas = time.perf_counter()
        son = {"dogrula": 0.0, "yaz": bas}

        def don():
            try:
                simdi = time.perf_counter()
                gec = simdi - bas
                if g.dur.is_set() or gec >= saniye:
                    return bitir(t.sonuc(g.dur.is_set()), t)
                t.kare(gec, olc=gec > 3)  # ilk 3 saniye ısınma ve yük ayarı, puana girmez
                if simdi - son["dogrula"] > 2:
                    son["dogrula"] = simdi
                    t.dogrula()
                    self._ilerleme(gec / saniye, "%d / %d sn, %.2f milyar adım/sn" % (gec, saniye, t.anlik))
                if simdi - son["yaz"] > 15:
                    son["yaz"] = simdi
                    isi = self.son.get("gpu_isi")
                    self._log("%4d sn: %.2f milyar adım/sn%s, hata %d" % (gec, t.anlik, ", %d °C" % isi if isi else "", t.hata))
            except Exception as e:
                return bitir(("dikkat", "Ekran kartı testi yarıda kaldı: %r" % e), t)
            self.after(1, don)
        don()

    def piksel_testi(self):
        renkler = ["#FFFFFF", "#000000", "#FF0000", "#00FF00", "#0000FF", "#808080"]
        p = tk.Toplevel(self, bg=renkler[0], cursor="none")
        p.attributes("-fullscreen", True)
        p.attributes("-topmost", True)
        n = tk.Label(p, text="Tıklayın veya boşluğa basın: sonraki renk.  Esc: çıkış.", bg="#FFFFFF", fg="#444444", font=("Segoe UI", 13))
        n.place(relx=.5, rely=.93, anchor="center")
        no = [0]

        def sonraki(_=None):
            n.place_forget()
            no[0] += 1
            if no[0] >= len(renkler):
                p.destroy()
            else:
                p.configure(bg=renkler[no[0]])
        p.bind("<Button-1>", sonraki)
        p.bind("<space>", sonraki)
        p.bind("<Escape>", lambda e: p.destroy())
        p.focus_force()

    # ---------------------------------------------------------------- pencere, rapor, yönetici
    def pencere(self, baslik, metin, dugmeler=None):
        p = tk.Toplevel(self, bg=PANEL)
        p.withdraw()
        p.title(baslik)
        p.transient(self)
        p.resizable(False, False)
        self.yazi(p, baslik, 13, kalin=True).pack(fill="x", padx=self.px(22), pady=(self.px(18), self.px(6)))
        self.yazi(p, metin, 10, wraplength=self.px(420)).pack(fill="x", padx=self.px(22))
        f = tk.Frame(p, bg=PANEL)
        f.pack(anchor="e", padx=self.px(20), pady=self.px(16))
        for ad, is_, ana in dugmeler or [("Tamam", None, True)]:
            def bas(is_=is_):
                p.destroy()
                if is_:
                    is_()
            self.dugme(f, ad, bas, ana).pack(side="left", padx=(self.px(8), 0))
        p.update_idletasks()
        p.geometry("+%d+%d" % (self.winfo_rootx() + (self.winfo_width() - p.winfo_reqwidth()) // 2,
                               self.winfo_rooty() + (self.winfo_height() - p.winfo_reqheight()) // 3))
        p.deiconify()
        p.bind("<Escape>", lambda e: p.destroy())
        p.grab_set()
        p.focus_force()

    def rapor_kaydet(self):
        if self.V is None:
            return self.pencere("Henüz hazır değil", "Donanım okunuyor, birkaç saniye sonra yeniden deneyin.")
        yol = filedialog.asksaveasfilename(parent=self, defaultextension=".html", filetypes=[("HTML raporu", "*.html")],
                                           initialfile="NoneSpec_raporu_%s.html" % time.strftime("%Y-%m-%d"))
        if not yol:
            return
        try:
            with open(yol, "w", encoding="utf-8") as f:
                f.write(rapor_html(self.V, self.sonuclar))
        except OSError as e:
            return self.pencere("Rapor kaydedilemedi", str(e))
        self.pencere("Rapor kaydedildi", yol + "\n\nRaporda seri numaraları, IP ve MAC adresleri bulunur; paylaşırken dikkat edin.",
                     [("Raporu aç", lambda: os.startfile(yol), True), ("Kapat", None, False)])

    def yonetici_ac(self):
        if self.gorev:
            return self.pencere("Test sürüyor", "Önce çalışan testi durdurun.")
        exe, arg = sys.executable, ""
        if not getattr(sys, "frozen", False):
            arg = '"%s"' % os.path.abspath(sys.argv[0])
        f = ctypes.windll.shell32.ShellExecuteW
        f.restype = ctypes.c_void_p
        if (f(None, "runas", exe, arg, None, 1) or 0) > 32:
            self.destroy()

    def kapat(self):
        def cik():
            if self.gorev:
                self.gorev.dur.set()
            self.destroy()
        if self.gorev:
            return self.pencere("Test sürüyor", "Program kapatılırsa test yarıda kalır.", [("Kapat", cik, True), ("Vazgeç", None, False)])
        cik()


def rapor_html(V, sonuclar):
    e = lambda x: html.escape(str(x))
    o = ["<!DOCTYPE html><html lang=tr><meta charset=utf-8><title>Donanım raporu - %s</title><style>"
         "body{font:15px/1.5 'Segoe UI',sans-serif;max-width:900px;margin:32px auto;padding:0 20px;color:#1c262d}"
         "h1{margin:0}h2{margin:32px 0 4px;border-bottom:2px solid #c50f17;padding-bottom:4px}h3{margin:16px 0 4px}a{color:#c50f17}"
         "table{width:100%%;border-collapse:collapse}td{padding:5px 8px;border-bottom:1px solid #dde4e8;vertical-align:top}"
         "td:first-child{width:36%%;color:#586873}.iyi{color:#24713a}.dikkat{color:#8a5c00}.kotu{color:#b3261e}.bilgi{color:#2b7087}</style>"
         % e(V["model"]), "<h1>%s</h1><p>%s<br><a href='%s'>NoneSpec</a> %s, noneserver.com, %s</p>" % (e(V["model"]), e(V["cpu"]), SITE, SURUM, time.strftime("%d.%m.%Y %H:%M"))]
    satir = lambda a, b: "<tr><td>%s<td>%s" % (a, b)
    im = lambda s: "<b class=%s>%s</b>" % (s, SEVIYE[s])
    if V["bulgular"]:
        o.append("<h2>Tespitler</h2><table>" + "".join(satir(im(s), e(m)) for s, m in V["bulgular"]) + "</table>")
    if sonuclar:
        o.append("<h2>Test sonuçları</h2><table>" + "".join(
            satir("%s<br>%s" % (e(ad), z), im(s) + " " + e(m)) for z, ad, s, m in sonuclar) + "</table>")
    if V["yukseltme"]["satirlar"]:
        o.append("<h2>Yükseltme rehberi</h2><table>" + "".join(
            satir("<b>%s</b><br>%s" % (e(a), YUKSELTME[d][0]), "Şu an: %s<br>En fazla: <b>%s</b><br>%s" % (e(x), e(h), e(" ".join(n))))
            for a, d, x, h, n in V["yukseltme"]["satirlar"]) + "</table>")
    for k, ad in SAYFALAR:
        g = V["bolumler"].get(k)
        if g:
            o.append("<h2>%s</h2>" % e(ad))
            for b, ss in g:
                o.append("<h3>%s</h3><table>%s</table>" % (e(b), "".join(satir(e(a), e(d)) for a, d in ss)))
    return "\n".join(o)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--rapor":
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            f.write(rapor_html(okuyucu.topla(), []))
        return
    try:
        ctypes.windll.user32.SetProcessDPIAware()  # yüksek çözünürlüklü ekranda bulanık görünmesin
    except (AttributeError, OSError):
        pass
    Uygulama().mainloop()


if __name__ == "__main__":
    main()
