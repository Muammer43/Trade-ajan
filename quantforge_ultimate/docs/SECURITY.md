# Güvenlik

## Tehdit modeli
Backend ve uygulama **aynı telefonda** çalışır. Backend varsayılan olarak yalnızca `127.0.0.1`'i dinler
(`QF_ALLOW_REMOTE=false` iken başka bir host verilse bile 127.0.0.1'e zorlanır), dolayısıyla ağdaki diğer cihazlar
erişemez. Ancak telefondaki **diğer uygulamalar** localhost'a erişebilir; bu yüzden:

* `/health`, `/api/v1/version`, `/api/v1/auth/pair` hariç her uç nokta bearer token ister (testle doğrulanır).
* Token yalnızca **eşleştirme** ile alınır: eşleştirme kodu yalnızca Termux kabuğunda (`./scripts/pair.sh`)
  üretilir, 10 dakika geçerlidir ve tek kullanımlıktır. Başka bir uygulama kodu bilmeden token alamaz.
* Token'lar veritabanında SHA-256 özeti olarak saklanır; iptal edilebilir (`/auth/tokens/{id}/revoke`).
* Başarısız kimlik doğrulama/eşleştirme denemeleri 5 dk'da 5 ile sınırlanır (429).
* WebSocket token'ı URL'de değil ilk mesajda alır (erişim loglarına düşmez).

## Gizli bilgiler
* API anahtarları kaynak kodda yoktur. `.env` ve `secret.key` `.gitignore`'dadır.
* Uygulama üzerinden girilen anahtarlar **Fernet** (AES-128-CBC + HMAC) ile şifrelenip veritabanında saklanır;
  anahtar dosyası `data/secret.key` 0600 izinlidir.
* Twelve Data anahtarı URL'de değil `Authorization: apikey` başlığında gönderilir.
* Loglarda `apikey=`, `Bearer ...`, `token=...` desenleri maskelenir (testle doğrulanır); `httpx` URL logları kapalıdır.
* Hata yanıtları iç ayrıntı içermez; beklenmeyen hatalar "Internal error; see backend logs." döner.
* Android tarafında gizli API anahtarı saklanmaz; yalnızca yerel backend'e erişim token'ı DataStore'da (uygulama
  sandbox'ı) tutulur. `allowBackup=false` ve veri çıkarma kuralları bulut yedeklemeyi/cihaz aktarımını engeller.
* Ağ güvenlik yapılandırması açık metin HTTP'ye **yalnızca** 127.0.0.1/localhost için izin verir.

## Risk ve yetki sınırları
* Risk limitleri kullanıcı için güvenli aralıklarla sınırlıdır; üst sınırı aşmak yönetici onayı (`X-Admin-Key` =
  `QF_ADMIN_KEY` veya admin token) ister ve mutlak üst sınırlar asla aşılamaz.
* Risk ayarlarını yalnızca `actor="user"|"admin"` değiştirebilir; adaptif motor, araştırma motoru ve LLM katmanının
  bu fonksiyona çağrı yolu yoktur (testte başka bir aktör reddedilir).
* LLM katmanı yalnızca metin üretir; broker'a, risk motoruna veya ayarlara erişimi yoktur. LLM yoksa sistem çalışır.
* V1'de canlı işlem/broker/borsa emir uç noktası **yoktur**.

## Yedekler
`data/backups` (0700), arşivler 0600. Arşiv `secret.key` içerir (geri yüklemede şifreli anahtarları çözmek için);
yedekleri cihaz dışına çıkarırken şifreli bir konumda saklayın. Geri yükleme yol-geçişi (path traversal) korumalıdır
ve bütünlük kontrolü (`PRAGMA integrity_check`) yapar; mevcut DB önce `pre-restore-*.db` olarak saklanır.

## Bilinen sınırlar
* Aynı Android kullanıcısında root yetkisine sahip bir uygulama Termux dosyalarını okuyabilir; bu V1 kapsamı dışıdır.
* `secret.key` ile veritabanı aynı cihazdadır; şifreleme kazara sızıntıya (yedek paylaşımı, log) karşı korur,
  cihazın tamamen ele geçirilmesine karşı değil.
