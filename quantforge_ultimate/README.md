# QUANTFORGE ULTIMATE AI — V1.0

**Paper trading only · Native Android (Kotlin/Compose) + Python backend on Termux · XAUUSD + Forex + Kripto**

QuantForge Ultimate AI; kendi strateji hipotezlerini gerçek piyasa verisi üzerinde istatistiksel olarak test eden,
genetik arama ile strateji adayları üreten, bunları örneklem dışı / walk-forward / Monte Carlo / overfitting
kontrollerinden geçiren, piyasa rejimine göre adaptif seçim yapan ve **yalnızca simülasyon hesabında** işlem
yapan bir araştırma ve paper-trading platformudur.

> Bu proje depodaki diğer projelerden (kök dizindeki TypeScript "QuantForge AI" botu) **tamamen bağımsızdır**;
> kendi backend'i, veritabanı, betikleri ve Android uygulaması `quantforge_ultimate/` altındadır.

## Dürüstlük notları (önce bunları okuyun)

* **Canlı işlem yoktur.** V1'de borsaya/aracı kuruma emir gönderen tek satır kod veya uç nokta yoktur (testle doğrulanır).
* **Kâr garantisi yoktur.** Gerçek XAU/USD 1h verisinde (Mayıs–Aralık 2026, 4.999 mum) yapılan ilk keşifte 40 hipotez
  test edildi, 2'si çoklu-test düzeltmesinden sonra anlamlı çıktı, 4 strateji adayının **4'ü de reddedildi**
  (walk-forward / deflated Sharpe / OOS kapıları). Sistem bunu olduğu gibi gösterir; "boş görünmesin" diye
  hiçbir strateji doğrulanmış ilan edilmez.
* **Sahte veri yoktur.** Veri yoksa API `503 data_unavailable` döner ve uygulama "Veri yok" gösterir. Demo modu
  isteğe bağlıdır; sentetik veriler her yerde **DEMO** olarak etiketlenir ve gerçek veriyle karıştırılmaz.
* **Termux gerçek cihazda bu oturumda doğrulanamadı** (bulut ortamında Android cihaz/emülatör yok). Kurulum
  betikleri Linux'ta uçtan uca çalıştırıldı; Termux'a özgü adımlar dokümante edildi ama cihazda test edilmedi.
  Ayrıntılar: [docs/HEALTH_REPORT.md](docs/HEALTH_REPORT.md).

## Hızlı başlangıç (Termux)

```bash
pkg install -y git
git clone <bu depo> && cd <depo>/quantforge_ultimate
./scripts/install.sh                  # paketler, venv, bağımlılıklar, veritabanı, sağlık kontrolü
echo "TWELVE_DATA_KEY" | ./scripts/set-key.sh   # opsiyonel: XAU/USD + Forex için (şifreli saklanır)
./scripts/start.sh                    # backend'i süpervizör ile başlatır (çökerse yeniden başlatır)
./scripts/pair.sh                     # uygulamaya girilecek tek kullanımlık eşleştirme kodu
```

Ardından APK'yı kurun (`dist/QuantForge-1.0.0-debug.apk`), kurulum sihirbazını izleyin.

Diğer komutlar: `./scripts/stop.sh`, `./scripts/update.sh`, `./scripts/backup.sh [list|restore FILE]`,
`./scripts/healthcheck.sh`, `./scripts/test.sh`.

## Ne çalışıyor?

| Modül | Durum |
|---|---|
| Veri motoru (Twelve Data XAU/FX, Binance public kripto, CCXT opsiyonel, ECB çapraz kontrol, CSV içe aktarma) | ✅ gerçek veriyle test edildi |
| Veri kalitesi / Data Integrity Monitor (eksik mum, takvim-duyarlı boşluk, OHLC, sıçrama, gecikme, güvenilirlik) | ✅ |
| Rejim motoru (9 rejim, güven skoru, örneklem dışı doğruluk + permütasyon tabanı, versiyonlama, geri alma) | ✅ |
| Strateji keşfi (11 hipotez ailesi, BH düzeltmesi, özellik keşfi, genetik arama, çeşitlilik, araştırma hafızası) | ✅ |
| Strategy DNA, Autopsy, Competition Arena, What-If, Research Autopilot | ✅ |
| Event-driven backtest (spread, komisyon, slippage, gecikme, gap, aynı-mum belirsizliği, kısmi dolum, takvim) | ✅ |
| Walk-forward, Monte Carlo, deflated Sharpe, parametre/maliyet hassasiyeti | ✅ |
| Adaptif AI (şüpheci önselli LCB bandit, açıklanabilir kararlar, bozulma & drift izleme) | ✅ |
| Paper broker (market/limit/stop, SL/TP, marjin, equity) + bağımsız risk motoru + portföy | ✅ |
| Backtest Takvimi (tekrar, öncelik, kuyruk, CPU/bellek koruması, kaçırılan görev kurtarma) | ✅ |
| Android uygulaması (12 ekran, 5 sekme, WebSocket, Room önbellek, WorkManager bildirimleri) | ✅ derlendi + JVM UI testleri |
| Event-driven strateji ailesi (ekonomik takvim) | ❌ veri sağlayıcı yok — bilinçli olarak devre dışı |
| Canlı işlem | ❌ V1'de yok (bilinçli) |

## Dizin yapısı

```
quantforge_ultimate/
├── backend/            FastAPI + quant engine (Python 3.11+)
│   ├── app/            core, api, engine, research, backtesting, providers, paper, scheduler, models, ai
│   ├── migrations/     Alembic
│   └── tests/          88 pytest testi
├── android/QuantForge/ Kotlin + Jetpack Compose uygulaması (17 JVM testi)
├── scripts/            install / start / stop / update / backup / healthcheck / test / pair
├── docs/               mimari, kurulum, API, strateji motoru, backtest, güvenlik, sorun giderme, sağlık raporu
└── dist/               APK'lar (derleme çıktısı)
```

Belgeler: [Mimari](docs/ARCHITECTURE.md) · [Kurulum](docs/INSTALLATION.md) · [API](docs/API.md) ·
[Strateji motoru](docs/STRATEGY_ENGINE.md) · [Backtest](docs/BACKTESTING.md) · [Güvenlik](docs/SECURITY.md) ·
[Sorun giderme](docs/TROUBLESHOOTING.md) · [Sağlık raporu](docs/HEALTH_REPORT.md) · [İlerleme manifestosu](docs/PROGRESS.md)

*Bu yazılım yatırım tavsiyesi değildir. Paper trading sonuçları gerçek işlem sonuçlarını garanti etmez.*
