# Sorun Giderme

| Belirti | Neden / Çözüm |
|---|---|
| Uygulamada "Bağlantı yok" | Termux'ta `./scripts/healthcheck.sh`. Çalışmıyorsa `./scripts/start.sh`. Adres Ayarlar'da `http://127.0.0.1:8765` olmalı. |
| "Yetkisiz: uygulamayı yeniden eşleştirin" | Token iptal edilmiş/DB geri yüklenmiş. `./scripts/pair.sh` → Ayarlar → Yeniden eşleştir. |
| "Uygulama sürümü backend için eski" (426) | APK'yı güncelleyin. |
| XAUUSD/Forex "Veri yok" | Twelve Data anahtarı yok. `echo KEY \| ./scripts/set-key.sh` veya Ayarlar → Veri sağlayıcıları. |
| "Twelve Data rate limit reached" | Ücretsiz plan 8 istek/dk, 800/gün. Senkronizasyonlar kuyrukta sırayla çalışır; bekleyin. |
| Binance HTTP 451 | `api.binance.com` bölgenizde engelli. Varsayılan `data-api.binance.vision` kullanılır; `.env` → `QF_BINANCE_HOSTS`. |
| Görev "waiting for resources" | Cihaz CPU/bellek eşiğinin üzerinde. `.env`: `QF_MAX_LOAD_PER_CORE`, `QF_MIN_FREE_MEM_MB`. |
| Görevler "missed" | Termux/Android süreci durdurmuş. Pil optimizasyonunu kapatın, Termux:Boot kurun. Kaçırılanlar kaydedilir ve bir kez telafi edilir. |
| Araştırma "Data Integrity Monitor blocked research" | Veri kalite skoru < 60. Markets → sembol → Veri bütünlüğü; yeniden senkronize edin. |
| Paper emri reddedildi | Risk motoru nedenlerini döndürür (ör. `price_freshness`, `daily_loss`, `spread`). Risk Merkezi'ne bakın. |
| `pip install` pydantic-core'da uzun sürüyor (Termux) | Rust ile derleniyor (10–20 dk). `pkg install rust` kurulu olmalı. |
| `pip install numpy` derlemeye çalışıyor (Termux) | venv `--system-site-packages` ile oluşturulmalı ve `pkg install python-numpy` kurulu olmalı. `requirements-termux.txt` numpy'ı sabitlemez. |
| `database is locked` | Aynı DB'ye iki backend bağlanmış olabilir. `./scripts/stop.sh` sonra `start.sh`. |
| Bildirim gelmiyor | Android 13+: bildirim iznini verin. WorkManager en sık 15 dk'da bir çalışır; uygulama açıkken WebSocket anlıktır. |
| Geri yükleme | `./scripts/backup.sh list` → `./scripts/backup.sh restore quantforge-....tar.gz` (backend'i kendisi durdurur/başlatır). |

## Loglar
`logs/quantforge.log` (dönen, 5×2 MB, gizli bilgiler maskeli), `logs/server.out`, `logs/supervisor.log`.
Uygulama içinden: Diğer → Geçmiş → "Hatalar/uyarılar".
