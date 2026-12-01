# Strateji Keşif Motoru

## İlke
Klasik indikatör kombinasyonları (RSI/MACD/EMA kesişimi) ana yaklaşım **değildir**. Motor fiyat davranışı ve
istatistiksel özelliklerden **yanlışlanabilir hipotezler** üretir; bir hipotezin anlamlı çıkması strateji kârlıdır
demek değildir — yalnızca aramayı yönlendirir.

## Hipotez testleri (`research/hypothesis_generator.py`, yalnızca eğitim dilimi)
| Tür | Test | Önerdiği aile |
|---|---|---|
| Getiri otokorelasyonu | lag-1 ρ, z=ρ√n | momentum / mean reversion, sweep |
| Varyans oranı VR(4), VR(16) | Lo–MacKinlay, heteroskedastisiteye dayanıklı z | momentum / mean reversion / rejim |
| Volatilite kümelenmesi | |r| otokorelasyonu | volatility expansion |
| Sıkışma → genişleme | Welch t (örtüşmeyen olaylar) | volatility expansion |
| Likidite süpürme | 6-bar ileri getiri t-testi (n=20,50) | liquidity sweep |
| Saat anomalisi | 24 saat × t-testi | time anomaly |
| Dağılım kuyrukları | >%95 hareket sonrası 3-bar devam/dönüş | distribution tail |
| Üst zaman dilimi bağımlılığı | tamamlanmış 4× TF trendiyle hizalanma | multi-timeframe |
| Rejim kalıcılığı | trend t-istatistiği ↔ 12-bar ileri getiri (Spearman) | regime dependent |
| Lead-lag | lider piyasa getirisinin 1 bar sonraki korelasyonu | lead-lag |
| Eşbütünleşme benzeri | Dickey–Fuller t (kritik −2.86) | stat-arb (tek bacak) |

Tüm p-değerleri **Benjamini–Hochberg** ile birlikte düzeltilir. İleri pencereli testler örtüşmeyen olaylar kullanır
(t-istatistiği şişirilmez). Saf rastgele yürüyüşte anlamlı hipotez sayısının ≤2 kaldığı test edilir.

## Strateji aileleri (`engine/strategy_engine.py`)
volatility_expansion, mean_reversion, momentum_persistence, liquidity_sweep, time_anomaly, regime_dependent,
multi_timeframe, distribution_tail, lead_lag, stat_arb (tek bacaklı yaklaşım — açıkça belirtilir),
**event_driven: devre dışı** (ekonomik takvim sağlayıcısı yok; uydurma olay üretilmez).

Sinyaller nedenseldir: `signal[t]` yalnızca `≤ t` verisini kullanır, emir `t+gecikme` açılışında dolar.
`tests/test_lookahead.py` her özelliği ve her aileyi "gelecek barlar silinince geçmiş değer değişmemeli" kuralıyla test eder.

## Genetik arama (`research/genetic_search.py`)
Popülasyon (hipotez tohumları + keşif amaçlı tohumlar), turnuva seçimi, aile içi uniform çaprazlama, parametre
mutasyonu, elitizm, göçmenler, **fitness paylaşımı** (aynı DNA nişindeki bireylerin fitness'ı bölünür),
**bilinen başarısızlık cezası**, durgunlukta erken durma, değerlendirme ve süre bütçesi. Fitness = eğitim
diliminde R-beklentisinin t-benzeri istatistiği − az işlem cezası − drawdown cezası.

## Strategy DNA
`dna_vector`: ailenin tüm parametrelerinin [0,1] normalize vektörü; `dna_hash`: aile + 5 kovaya nicelenmiş
vektörün SHA-1'i. Benzerlik = 1 − ortalama mutlak fark (farklı aile → 0). Reddedilen stratejilere %95+ benzeyen
adaylar doğrulamaya alınmaz (araştırma özetinde `skipped_known_failures`).

## Doğrulama ve kabul (`research/scoring.py`)
Kronolojik 60/20/20 bölme + 24 bar embargo. Kapılar: ≥30 OOS işlem, OOS beklenti ≥ 0.05R (maliyet sonrası),
PF ≥ 1.1, DD ≤ %15, walk-forward katlarının ≥ %50'si kârlı, MC zarar olasılığı ≤ %35, parametre komşularının
≥ %50'si kârlı, deflated Sharpe ≥ 0.80, 2× spread/slippage altında beklenti > 0, validation dilimi pozitif.
OOS işlem < 30 ise sonuç **inconclusive**'dir (ne kabul ne ret). Puan ağırlıkları yapılandırılabilir; win rate
bilinçli olarak puan bileşeni değildir.

## Strategy Autopsy
Başarısız stratejide: en kötü rejim, stop yoğunlaştığı saatler/yön, gap'li stop oranı, maliyet öncesi/sonrası
K/Z (maliyet kenarı yok etti mi?), ilk başarısız walk-forward dönemi, işaret değiştiren kırılgan parametreler,
neden sınıfı (istatistiksel / veri / maliyet / performans).

## Adaptif motor
Her (strateji, rejim) için kanıt = OOS backtest işlemleri + canlı paper işlemleri. Beklenti, 20 sahte sıfır-getirili
işlemlik şüpheci önsel ile sıfıra büzülür; alt güven sınırı (LCB) en yüksek, `P(beklenti>0) ≥ 0.6` ve rejimde
≥10 işlemi olan **validated/paper** strateji seçilir. Her karar; rejim, güven, kullanılan veri, seçilmeyen
alternatiflerin nedenleri ve riskleriyle kaydedilir. Bozulma (canlı beklentinin OOS'a göre t < −2, PF düşüşü,
DD artışı, getiri dağılımı KS kayması) → strateji **review**'a alınır. Rejim modeli drift'i → güven katsayısı
azaltılır, önceki model sürümüne geri dönülebilir. Adaptif motorun risk ayarlarına yazma yolu yoktur.

## Research Autopilot
Kural tabanlı Türkçe/İngilizce ayrıştırıcı: sembol, zaman dilimi, rejim, aile, hedef (ör. düşük drawdown).
Anlaşılmayan kısımlar raporlanır. Bütçe limitleri: ≤2000 değerlendirme, ≤3600 sn.
