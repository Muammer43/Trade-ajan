# API Referansı

Temel adres: `http://127.0.0.1:8765` (yalnızca cihaz içi). Etkileşimli şema: `GET /docs` (OpenAPI).

## Kimlik doğrulama
1. Termux'ta `./scripts/pair.sh` → 8 haneli, 10 dakika geçerli, **tek kullanımlık** kod.
2. `POST /api/v1/auth/pair {"code": "...", "device_name": "..."}` → `{"token": "..."}`.
3. Diğer tüm istekler: `Authorization: Bearer <token>`. Token veritabanında yalnızca SHA-256 özeti olarak saklanır.
4. Başarısız denemeler IP başına 5 dakikada 5 ile sınırlıdır (`429`).
5. WebSocket `/api/v1/ws`: bağlandıktan sonra **ilk mesaj** `{"token": "..."}` olmalıdır (token URL'de taşınmaz).

## Sürüm uyumluluğu
İstemci `X-Client-Version` başlığı gönderir. `MIN_CLIENT_VERSION` altındaki istemciler `426 client_outdated` alır.
Her yanıtta `X-API-Version` başlığı vardır. `GET /api/v1/version` → `live_trading: false`.

## Hata biçimi
```json
{"error": "data_unavailable", "message": "No stored real data for GBPUSD 1h. ...", "details": {}}
```
| Kod | Anlam |
|---|---|
| 401 `unauthorized` | token yok/geçersiz |
| 403 `forbidden` | yönetici onayı gerekli (X-Admin-Key) |
| 409 `risk_rejected` | risk motoru pozisyon boyutlandıramadı |
| 422 `validation_failed` / `unknown_instrument` | geçersiz istek / bilinmeyen sözleşme |
| 426 `client_outdated` | uygulama sürümü eski |
| 429 `rate_limited` | çok fazla başarısız deneme |
| 503 `data_unavailable` / `provider_not_configured` | gerçek veri yok — **sahte veri döndürülmez** |

Canlı işlem, broker veya borsa emri gönderen **hiçbir uç nokta yoktur** (testle doğrulanır:
`tests/test_api.py::test_no_live_trading_routes`).

## Uç noktalar

| Metot | Yol | Yetki | Not |
|---|---|---|---|
| `GET` | `/health` | no | |
| `GET` | `/api/v1/version` | no | |
| `POST` | `/api/v1/auth/pair` | no | |
| `GET` | `/api/v1/auth/check` | Bearer | |
| `GET` | `/api/v1/auth/tokens` | Bearer | |
| `POST` | `/api/v1/auth/tokens/{token_id}/revoke` | Bearer | |
| `GET` | `/api/v1/dashboard` | Bearer | |
| `GET` | `/api/v1/markets` | Bearer | |
| `GET` | `/api/v1/markets/instruments` | Bearer | |
| `GET` | `/api/v1/markets/stored` | Bearer | |
| `GET` | `/api/v1/markets/providers` | Bearer | |
| `POST` | `/api/v1/markets/sync` | Bearer | |
| `GET` | `/api/v1/markets/{symbol}/candles` | Bearer | |
| `GET` | `/api/v1/markets/{symbol}/quality` | Bearer | |
| `GET` | `/api/v1/markets/{symbol}/crosscheck` | Bearer | |
| `GET` | `/api/v1/markets/{symbol}/regime` | Bearer | |
| `GET` | `/api/v1/markets/{symbol}/regime-timeline` | Bearer | |
| `POST` | `/api/v1/markets/import-csv` | Bearer | |
| `GET` | `/api/v1/strategies/families` | Bearer | |
| `GET` | `/api/v1/strategies` | Bearer | |
| `GET` | `/api/v1/strategies/{sid}` | Bearer | |
| `GET` | `/api/v1/strategies/{sid}/similar` | Bearer | |
| `POST` | `/api/v1/strategies/{sid}/activate` | Bearer | |
| `POST` | `/api/v1/strategies/{sid}/deactivate` | Bearer | |
| `POST` | `/api/v1/strategies/{sid}/retire` | Bearer | |
| `POST` | `/api/v1/strategies/{sid}/reinstate` | Bearer | REVIEW -> validated after the user inspected it (the monitor never does this automatically). |
| `POST` | `/api/v1/strategies/{sid}/promote-version` | Bearer | |
| `POST` | `/api/v1/strategies/compare` | Bearer | |
| `GET` | `/api/v1/strategies/{sid}/explain` | Bearer | |
| `POST` | `/api/v1/research/discover` | Bearer | |
| `POST` | `/api/v1/research/parse-goal` | Bearer | |
| `POST` | `/api/v1/research/autopilot` | Bearer | |
| `GET` | `/api/v1/research/runs` | Bearer | |
| `GET` | `/api/v1/research/runs/{run_id}` | Bearer | |
| `GET` | `/api/v1/research/hypotheses` | Bearer | |
| `GET` | `/api/v1/research/stats` | Bearer | |
| `POST` | `/api/v1/backtests` | Bearer | |
| `GET` | `/api/v1/backtests` | Bearer | |
| `GET` | `/api/v1/backtests/{bt_id}` | Bearer | |
| `POST` | `/api/v1/backtests/compare` | Bearer | |
| `POST` | `/api/v1/backtests/arena` | Bearer | |
| `POST` | `/api/v1/backtests/what-if` | Bearer | |
| `GET` | `/api/v1/calendar/task-types` | Bearer | |
| `GET` | `/api/v1/calendar/tasks` | Bearer | |
| `POST` | `/api/v1/calendar/tasks` | Bearer | |
| `PUT` | `/api/v1/calendar/tasks/{task_id}` | Bearer | |
| `DELETE` | `/api/v1/calendar/tasks/{task_id}` | Bearer | |
| `POST` | `/api/v1/calendar/tasks/{task_id}/run-now` | Bearer | |
| `GET` | `/api/v1/calendar/occurrences` | Bearer | Calendar view: future planned occurrences + past/current job runs in [start, end]. |
| `GET` | `/api/v1/calendar/jobs` | Bearer | |
| `GET` | `/api/v1/calendar/jobs/{job_id}` | Bearer | |
| `POST` | `/api/v1/calendar/jobs/{job_id}/cancel` | Bearer | |
| `GET` | `/api/v1/calendar/queue` | Bearer | |
| `GET` | `/api/v1/paper/accounts` | Bearer | |
| `POST` | `/api/v1/paper/accounts` | Bearer | |
| `PATCH` | `/api/v1/paper/accounts/{account_id}` | Bearer | |
| `GET` | `/api/v1/paper/accounts/{account_id}` | Bearer | |
| `GET` | `/api/v1/paper/accounts/{account_id}/equity` | Bearer | |
| `POST` | `/api/v1/paper/orders` | Bearer | |
| `GET` | `/api/v1/paper/orders` | Bearer | |
| `POST` | `/api/v1/paper/orders/{order_id}/cancel` | Bearer | |
| `GET` | `/api/v1/paper/positions` | Bearer | |
| `POST` | `/api/v1/paper/positions/{position_id}/close` | Bearer | |
| `POST` | `/api/v1/paper/accounts/{account_id}/process` | Bearer | Evaluate pending orders / stops on newly closed bars now (also runs automatically every minute). |
| `GET` | `/api/v1/risk` | Bearer | |
| `PUT` | `/api/v1/risk/config` | Bearer | |
| `PUT` | `/api/v1/risk/config/admin` | Bearer | |
| `POST` | `/api/v1/risk/emergency-stop` | Bearer | |
| `GET` | `/api/v1/portfolio` | Bearer | |
| `POST` | `/api/v1/portfolio/allocation` | Bearer | |
| `GET` | `/api/v1/analytics` | Bearer | |
| `GET` | `/api/v1/adaptive/status` | Bearer | |
| `POST` | `/api/v1/adaptive/select` | Bearer | |
| `POST` | `/api/v1/adaptive/monitor` | Bearer | |
| `POST` | `/api/v1/adaptive/drift` | Bearer | |
| `POST` | `/api/v1/adaptive/rollback` | Bearer | |
| `GET` | `/api/v1/history/events` | Bearer | |
| `GET` | `/api/v1/history/notifications` | Bearer | Polled by the Android WorkManager worker when the WebSocket is not connected. |
| `GET` | `/api/v1/settings` | Bearer | |
| `PUT` | `/api/v1/settings/provider-key` | Bearer | |
| `DELETE` | `/api/v1/settings/provider-key/{provider}` | Bearer | |
| `PUT` | `/api/v1/settings/demo-mode` | Bearer | |
| `POST` | `/api/v1/settings/demo-data` | Bearer | Generate synthetic candles labelled DEMO (provider 'demo', is_demo=True). Demo mode only. |
| `PUT` | `/api/v1/settings/preferences` | Bearer | |
| `POST` | `/api/v1/settings/backup` | Bearer | |
| `GET` | `/api/v1/settings/backups` | Bearer | |
| `GET` | `/api/v1/settings/time` | Bearer | |
| `WS` | `/api/v1/ws` | first WS message | First message must be {"token": "..."} (tokens never travel in URLs). |
