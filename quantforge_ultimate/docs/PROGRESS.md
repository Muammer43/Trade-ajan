# İlerleme Manifestosu

Son güncelleme: 2026-12-01 · Sürüm 1.0.0

| Aşama | Durum | Doğrulama |
|---|---|---|
| 1 Foundation (backend, DB, API, sağlayıcılar, Termux betikleri, sağlık) | tamamlandı | pytest, Linux install.sh |
| 2 Quant engine (rejim, strateji, keşif, DNA, hafıza) | tamamlandı | pytest + gerçek XAUUSD |
| 3 Backtest lab (motor, maliyet, WF, MC, overfitting, karşılaştırma) | tamamlandı | pytest |
| 4 Adaptive AI (seçim, izleme, drift, autopilot) | tamamlandı | pytest |
| 5 Paper trading (broker, portföy, risk, pozisyon, geçmiş) | tamamlandı | pytest |
| 6 Backtest calendar (UI, zamanlayıcı, kuyruk, tekrar, kurtarma, bildirim) | tamamlandı | pytest + gerçek kill -9 |
| 7 Android native (12 ekran) | tamamlandı | derleme, lint, Robolectric |
| 8 Entegrasyon (WebSocket, auth, senkronizasyon, hata yönetimi) | tamamlandı | gerçek backend entegrasyon testi |
| 9 Test | tamamlandı (cihaz testleri hariç) | 88 + 17 test |
| 10 Release (APK, betikler, belgeler, yedekleme, rapor) | tamamlandı | bu depo + ZIP |

## Doğrulanmamış (cihaz gerektiren) maddeler
- Termux'ta kurulum/başlatma, Termux:Boot ile otomatik başlatma.
- Fiziksel cihazda APK kurulumu, bildirim görünümü, release (R8) APK çalışma zamanı.
- Düşük/orta seviye cihazlarda CPU/bellek ölçümü.

## Sonraki oturum için öneriler
1. Cihazda: `./scripts/install.sh`, `./scripts/start.sh`, APK kurulumu, sihirbaz; sorunları TROUBLESHOOTING'e ekle.
2. `connectedAndroidTest` için enstrümantasyon testleri (cihaz/emülatör gerektirir).
3. Ekonomik takvim sağlayıcısı entegre edilirse event-driven ailesini etkinleştir.
4. Intrabar (1m) veri ile aynı-mum belirsizliğini çözen ikinci geçiş.
