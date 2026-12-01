# Kurulum

## A) Android telefonda (Termux) — önerilen

1. **Termux**'u F-Droid'den kurun (Play Store sürümü güncel değildir). Otomatik başlatma için **Termux:Boot**,
   wake-lock için **Termux:API** uygulamalarını da kurun.
2. Termux'ta:
   ```bash
   pkg update -y && pkg install -y git
   git clone <depo-adresi> && cd <depo>/quantforge_ultimate
   ./scripts/install.sh
   ```
   `install.sh` şunları yapar: `python python-numpy python-cryptography rust binutils clang` paketlerini kurar,
   `--system-site-packages` ile venv oluşturur (numpy/cryptography Termux'un hazır ARM64 paketlerinden gelir),
   `requirements-termux.txt`'i kurar (pydantic-core gerekirse Rust ile derlenir — telefonda 10–20 dk sürebilir),
   `backend/.env` oluşturur ve rastgele `QF_ADMIN_KEY` üretir, veritabanını Alembic ile oluşturur, sağlık
   kontrolü yapar ve `~/.termux/boot/quantforge.sh` açılış betiğini yazar.
   Opsiyonel paketler: `QF_INSTALL_OPTIONAL=1 ./scripts/install.sh` (scipy, optuna, ccxt).
3. Veri anahtarı (XAU/USD ve Forex için gerekli, kripto için gerekmez):
   ```bash
   echo "TWELVE_DATA_API_KEY" | ./scripts/set-key.sh     # Fernet ile şifreli saklanır
   ```
   Uygulamadan da girilebilir (Ayarlar → Veri sağlayıcıları; anahtar kaydedilmeden önce doğrulanır).
4. Başlatın ve eşleştirin:
   ```bash
   ./scripts/start.sh
   ./scripts/pair.sh       # 8 haneli kod, 10 dk, tek kullanımlık
   ```
5. **Pil optimizasyonu**: Ayarlar → Uygulamalar → Termux → Pil → *Kısıtlanmamış*. Android yine de Termux'u
   sonlandırabilir; bu durumda süpervizör/boot betiği yeniden başlatır ve takvim kaçırılan görevleri kaydedip
   bir kez telafi eder. Kesintisiz arka plan çalışması **garanti edilemez**.

## B) APK

`dist/QuantForge-1.0.0-debug.apk` dosyasını telefona kopyalayıp kurun (bilinmeyen kaynaklara izin verin).
Release APK imzasız teslim edilir (`dist/QuantForge-1.0.0-release-unsigned.apk`); kendi anahtarınızla imzalayın:

```bash
keytool -genkeypair -v -keystore ~/quantforge.jks -alias quantforge -keyalg RSA -keysize 4096 -validity 10000
cat > android/QuantForge/keystore.properties <<EOF
storeFile=/home/you/quantforge.jks
storePassword=...
keyAlias=quantforge
keyPassword=...
EOF
cd android/QuantForge && ./gradlew assembleRelease
```
`keystore.properties` ve `*.jks` `.gitignore`'dadır; depoda özel anahtar yoktur.

## C) APK'yı kaynaktan derlemek (Linux/macOS)

Gereken: JDK 17+ (21 ile test edildi), Android SDK (platform 35, build-tools 35.0.0).
```bash
cd android/QuantForge
echo "sdk.dir=$ANDROID_HOME" > local.properties
./gradlew assembleDebug lintDebug testDebugUnitTest
```

## D) Masaüstünde backend (geliştirme)

```bash
cd quantforge_ultimate && ./scripts/install.sh && ./scripts/start.sh
./scripts/test.sh                  # 88 backend testi (çevrimdışı)
./scripts/android_integration.sh   # Android veri katmanını gerçek backend'e karşı test eder
```

## İlk açılış sihirbazı (uygulama)
1 backend bağlantısı → 2 eşleştirme → 3 veri sağlayıcı/anahtar veya demo modu → 4 piyasalar → 5 paper sermaye →
6 risk limitlerinin gösterimi → 7 ilk veri senkronizasyonu → 8 sağlık kontrolü → 9 dashboard.
