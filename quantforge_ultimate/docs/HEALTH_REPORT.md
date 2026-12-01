# Sistem Sağlık Raporu ve Nihai Kalite Raporu — V1.0 (2026-12-01)

Ortam: bulut Linux konteyneri (x86_64, 4 çekirdek, Python 3.13, OpenJDK 21, Android SDK 35). **Fiziksel Android
cihaz, Termux ve emülatör (KVM yok) bu ortamda mevcut değildi.** Aşağıda "doğrulandı" yalnızca gerçekten
çalıştırılan şeyler için kullanılmıştır.

## Test sonuçları

| Paket | Sonuç | Komut |
|---|---|---|
| Backend (pytest) | **88 / 88 geçti** (~15 sn, çevrimdışı) | `./scripts/test.sh` |
| Android JVM birim + Compose UI (Robolectric) | **16 / 16 geçti** | `./gradlew testDebugUnitTest` |
| Android veri katmanı ↔ **gerçek** Python backend | **1 / 1 geçti** (eşleştirme, dashboard, piyasalar, strateji, risk, araştırma, takvim, paper hesap) | `./scripts/android_integration.sh` |
| Android lint (debug) | **0 hata, 0 uyarı** | `./gradlew lintDebug` |
| Debug APK | derlendi (62 MB, küçültülmemiş) | `./gradlew assembleDebug` |
| Release APK (R8 + kaynak küçültme) | derlendi, **imzasız** (3.5 MB) | `./gradlew assembleRelease` |
| Linux'ta `install.sh` | uçtan uca başarılı (venv, bağımlılıklar, Alembic, healthcheck) | |
| `start/stop/healthcheck/backup/restore` | çalıştırıldı; `kill -9` sonrası süpervizör 2 sn'de yeniden başlattı | |

Backend testlerinin kapsadığı finansal doğruluk konuları: look-ahead (tüm özellikler ve aileler), veri sızıntısı
(eğitimde kalibre edilen rejim/hipotezler), overfitting (gürültüde 0 doğrulanmış strateji, DSR deneme cezası),
pozisyon boyutu (XAU, USDJPY dönüşümü, min lot, min nominal), spread/komisyon, slippage, aynı-mum belirsizliği,
gap stop, zaman/son bar çıkışı, kısmi dolum, takvim-duyarlı eksik veri, duplicate verinin birleştirilmesi,
oluşan mumun atılması, demo/gerçek veri ayrımı, risk sınırları ve aktör yetkisi, acil durdurma, bayat fiyat,
takvim tekrarları, kuyruk önceliği, kaynak koruması, çökme kurtarma, kaçırılan görevler, API yetkilendirmesi
(tüm GET rotaları), eşleştirme tek kullanım + hız sınırı, sürüm 426, WebSocket yetkisi, şifreli anahtar,
log maskeleme, yedekleme/geri yükleme.

## Gerçek veriyle çalıştırma (bu oturumda)

| Kaynak | Sonuç |
|---|---|
| Twelve Data XAU/USD 1h | 4.999 mum, kalite 99.1, gecikme ~0.7 sn |
| Twelve Data EUR/USD, USD/JPY 1h | 4.999'ar mum, kalite 98.5 / 95.5 |
| Binance public BTCUSDT, ETHUSDT 1h | 5.000'er mum (sayfalı), kalite 98.8 / 98.2 |
| ECB referans (Frankfurter) | erişilebilir, yalnızca çapraz kontrol |
| XAUUSD 1h keşif (gerçek veri) | 40 hipotez, 2 anlamlı (BH), 119 GA değerlendirmesi, **4 aday → 4 reddedildi**, ~5 sn |

Performans (sunucu): backend RSS ~122 MB; dashboard ~165 ms, piyasalar ~230 ms, diğer uç noktalar < 15 ms;
4.000 mumda tek backtest ~20 ms. Telefon CPU'larında 3–10 kat yavaşlık beklenir; ölçülmedi.

## 28. Son kabul testi

| Kontrol | Durum | Not |
|---|---|---|
| Backend Termux üzerinde başlıyor | ⚠️ **doğrulanmadı** | Termux/cihaz yok. Linux'ta başlıyor; Termux yolu (pkg numpy/cryptography, rust ile pydantic-core) dokümante edildi. |
| Android APK başarıyla derleniyor | ✅ | debug + imzasız release |
| Android uygulaması backend'e bağlanıyor | ✅ (JVM) / ⚠️ cihaz | Uygulamanın Retrofit/OkHttp/Room katmanı gerçek backend'e karşı test edildi; fiziksel cihazda çalıştırılmadı. |
| Gerçek veri sağlayıcısı çalışıyor | ✅ | Twelve Data + Binance public |
| Veri yokken açıkça bildiriliyor | ✅ | 503 `data_unavailable` + UI "Veri yok" (testli) |
| XAUUSD veri akışı | ✅ | |
| Forex veri akışı | ✅ | |
| Kripto veri akışı | ✅ | |
| Strateji keşif motoru | ✅ | gerçek ve sentetik veride |
| Strateji hafızası | ✅ | başarısızlar silinmez, DNA ile tekrarlar elenir |
| Backtest motoru | ✅ | |
| Maliyet simülasyonu | ✅ | |
| Walk-forward | ✅ | |
| Monte Carlo | ✅ | |
| Adaptive AI | ✅ | seçim, açıklama, izleme, drift, geri alma |
| Paper broker | ✅ | market/limit/stop, SL/TP, marjin |
| Risk motoru | ✅ | |
| Backtest takvimi | ✅ | ay/hafta/gün UI + backend |
| Zamanlanmış görevler kaydediliyor | ✅ | |
| Görev kurtarma | ✅ | gerçek `kill -9` ile doğrulandı |
| Android bildirimleri | ✅ (Robolectric) / ⚠️ cihaz | WorkManager işçisi + kanal testleri; cihazda görülmedi |
| Veritabanı kalıcı | ✅ | Alembic, yeniden başlatmada korunuyor |
| Yedekleme ve geri yükleme | ✅ | test + betik |
| Güvenlik testleri | ✅ | |
| Backend testleri | ✅ 88/88 | |
| Android testleri | ✅ 17/17 | JVM/Robolectric; enstrümantasyon (cihaz) testi yok |
| Temel akışlar çökmeden | ✅ (JVM UI) / ⚠️ | Release (R8) APK çalışma zamanında test edilmedi |

## Bilinen kısıtlamalar
1. Termux kurulumu ve uygulamanın fiziksel cihazdaki davranışı (pil optimizasyonu, arka plan sonlandırma,
   gerçek bildirim gösterimi) bu ortamda doğrulanamadı.
2. Release APK imzasızdır (anahtar kullanıcıya aittir) ve R8 küçültülmüş sürüm cihazda çalıştırılmadı; sorun
   olursa önce debug APK kullanın.
3. Ekonomik takvim sağlayıcısı olmadığı için event-driven strateji ailesi devre dışıdır.
4. `stat_arb` ailesi tek bacaklıdır (piyasa-nötr çift işlem değil); belgelerde ve UI'da belirtilir.
5. Paper dolumlar kapanmış mumun kapanışı ± modellenmiş spread/slippage ile yapılır (tick verisi yok).
6. Intrabar veri yoktur; aynı-mum stop/hedef muhafazakâr çözülür ve işaretlenir.
7. FX/altın seans sınırları DST/tatil için yaklaşık modellenir ("belirsiz" pencereler).
8. Twelve Data ücretsiz plan kotası (8/dk, 800/gün) büyük geri doldurmaları yavaşlatır.
9. Debug APK 62 MB'tır (küçültülmemiş Compose + Material ikonları); release 3.5 MB.
10. pandas / scikit-learn / TensorFlow kullanılmadı (Termux yükü); numpy + isteğe bağlı scipy/optuna yeterli.
