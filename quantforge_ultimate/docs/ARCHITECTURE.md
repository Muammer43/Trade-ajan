# Mimari

```
Android (Kotlin/Compose)  ──REST + WebSocket (127.0.0.1)──►  FastAPI (uvicorn, tek süreç)
  Room önbellek, DataStore,                                    │
  WorkManager bildirim işçisi                                  ├─ API katmanı (app/api/*)        Bearer token, sürüm kontrolü
                                                               ├─ Quant engine (app/engine/*)    veri, rejim, strateji, keşif, adaptif,
                                                               │                                 risk, paper yürütme, portföy, backtest servisi
                                                               ├─ Research (app/research/*)      hipotez, özellik keşfi, GA, optimizer,
                                                               │                                 doğrulama, WF, MC, overfitting, puanlama, otopsi
                                                               ├─ Backtesting (app/backtesting/*) motor, maliyet, slippage, emir simülatörü
                                                               ├─ Paper (app/paper/*)            hesap, emir, pozisyon, broker
                                                               ├─ Scheduler (app/scheduler/*)    takvim tekrarları, kalıcı iş kuyruğu, işçi
                                                               ├─ Providers (app/providers/*)    Twelve Data, Binance, CCXT, ECB, CSV, Demo
                                                               └─ SQLite (WAL) + Alembic
```

## Süreçler ve iş parçacıkları
* **uvicorn** (1 worker) — API + WebSocket.
* **qf-worker** — iş kuyruğunu *tek tek* çalıştıran iş parçacığı (iki ağır backtest asla aynı anda çalışmaz).
  Başlamadan önce `os.getloadavg()/cpu` ve `/proc/meminfo` kontrol edilir; cihaz meşgulse iş "waiting for resources"
  mesajıyla kuyrukta kalır.
* **APScheduler** — 30 sn'de bir takvim tiki (vadesi gelen görevleri kuyruğa alır), 60 sn'de bir paper tiki
  (bekleyen emirler, SL/TP, otomatik işlem).
* **supervise.sh** — uvicorn çökerse üstel geri çekilmeyle yeniden başlatır.

## Veri akışı (strateji yaşam döngüsü)
1. Veri toplanır (`sync_symbol`) — yalnızca **kapanmış** mumlar saklanır; oluşmakta olan mum atılır.
2. Kalite kontrolü (`quality_check`) — skor < 60 veya OHLC ihlali > %1 ise araştırma/işlem engellenir.
3. Rejim modeli **yalnızca eğitim** dilimi üzerinde kalibre edilir.
4. Hipotezler eğitim diliminde test edilir (BH çoklu test düzeltmesi).
5. GA aday üretir (fitness = eğitim dilimi).
6. Parametre optimizasyonu (Optuna TPE / yerel rastgele arama) walk-forward katları içinde.
7–8. Backtest + maliyetler.
9. Örneklem dışı (validation + test, embargo ile ayrılmış).
10. Walk-forward (katlarda yeniden optimizasyon).
11. Monte Carlo (karıştırma + bootstrap).
12. Overfitting: deflated Sharpe (deneme sayısı = GA değerlendirme sayısı), IS→OOS bozulma, parametre komşuluğu.
13. Çok boyutlu puan + kabul kapısı → `validated / rejected / inconclusive`.
14. Kullanıcı doğrulanmış stratejiyi paper'da aktifleştirir (`paper`).
15. Paper performansı izlenir; 16. bozulma → `review` (silinmez); 17. adaptif motor her yeni mumda yeniden seçer.

## Kalıcılık
SQLite (WAL, `busy_timeout`), şema Alembic ile yönetilir (`backend/migrations`). Uygulama güncellemesi
`update.sh` → önce yedek, sonra `alembic upgrade head`; mevcut veriler silinmez. Mum tablosunda
`(symbol, provider, timeframe, ts)` benzersiz indeks + arama indeksi vardır.

## Uzun işlemler ve kilitler
SQLite tek yazar kabul eder. Uzun süren araştırma işleri ilerleme bildirdikçe **kendi oturumlarını commit eder**;
böylece dakikalarca süren hesaplamalar yazma kilidini tutmaz (bu hata geliştirme sırasında gerçek çalıştırmada
yakalanıp düzeltildi).

## Android
* Tek modül (`app`), paketler `core/` (tema, UI bileşenleri, grafikler, yardımcılar), `data/` (Retrofit, OkHttp
  WebSocket, Room, DataStore, WorkManager), `domain/` (ekran durum makinesi), `feature/` (ekranlar), `navigation/`.
  Çok modüllü Gradle yapısı yerine paket ayrımı seçildi: telefonda/CI'da derleme süresi ve karmaşıklık düşük kalır.
* DI: manuel `AppContainer` (Hilt'in annotation processing yükü olmadan).
* Grafikler: Compose `Canvas` ile çizilir (ek kütüphane yok) ve yalnızca backend'den gelen gerçek noktaları çizer.
* Her ekran aynı `ScreenViewModel` durum makinesini kullanır: Loading / Ready (taze veya ÖNBELLEK etiketli) / Failed.
