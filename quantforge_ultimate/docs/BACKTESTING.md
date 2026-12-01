# Backtest Motoru

## Zaman çizelgesi
* `t`: sinyal bar `t` **kapanışında** hesaplanır.
* `e = t + latency` (≥1): piyasa emri bar `e` **açılışında** dolar — alışta ask (mid + yarım spread), satışta bid,
  artı slippage (sabit tick + ATR oranı).
* Stop/target `e`'den itibaren her barda kontrol edilir.
* `max_hold` dolunca bir sonraki barın açılışında piyasa çıkışı.
* Son barın sinyali hiçbir zaman işlenmez.

## Bar içi belirsizlik
Mumlar mid fiyat kabul edilir. Açılış stop'un ötesindeyse (gap) dolum **açılıştan** olur (stop'tan değil).
Aynı barda hem stop hem hedef değmişse sıra bilinemez: **muhafazakâr** olarak stop varsayılır ve işlem
`ambiguous` olarak işaretlenir; raporda belirsiz işlem oranı gösterilir.

## Maliyetler
`CostModel`: spread (fiyat birimi, çarpan), komisyon oranı (nominal), lot başı komisyon, slippage, gecikme.
Varsayılanlar `utils/instruments.py`'de enstrüman başına ve API'de görünür. Kripto için Binance spot
`exchangeInfo` değerleri (tick 0.01, lot adımı, min 5 USDT nominal, %0.1 taker) kullanılır.

## Pozisyon büyüklüğü
`size_position`: `lot = (özsermaye × risk%) / ((stop mesafesi + yarım spread + slippage) × kontrat + 2× komisyon)`,
lot adımına aşağı yuvarlanır, kaldıraç/marjin ile sınırlanır; minimum lotun altındaysa işlem **atlanır** ve
nedeni raporlanır. USDJPY gibi USD-bazlı paritelerde K/Z fiyata bölünerek USD'ye çevrilir; dönüşüm yolu olmayan
enstrümanlar reddedilir.

## Kısmi dolum
Hacim biliniyorsa (kripto) dolum bar hacminin `participation_rate` (varsayılan %5) kadarıyla sınırlanır.
Spot FX/altında merkezi hacim olmadığı için uygulanmaz.

## Piyasa takvimleri
Kripto 7/24. FX/altın: Pazar ~22:00 – Cuma ~22:00 UTC; DST/tatil sınırları "belirsiz" sayılır ve eksik mum
olarak cezalandırılmaz. Kalite kontrolü yalnızca piyasanın kesin açık olduğu saatlerde eksik barı sayar.

## Test yöntemleri
Train/validation/test (embargo), walk-forward (katlarda yeniden optimizasyon + sabit parametre tutarlılığı),
rolling window, Monte Carlo (karıştırma ve bootstrap, R-çarpanları), parametre hassasiyeti (komşular),
maliyet stresi, deflated Sharpe.

## Metrikler
Net/brüt kâr-zarar, win rate, PF, beklenti ($ ve R), ortalama R, maks DD (% ve $), Sharpe, Sortino (günlük
getirilerden, kripto 365 / FX 252 gün), Calmar, recovery factor, işlem sayısı, ortalama tutma süresi, ardışık
kazanç/kayıp, long/short ayrımı, aylık getiriler, çıkış nedenleri, toplam komisyon/spread, belirsiz işlem oranı.
**30'dan az işlemde** `reliable=false` ve uyarı metni döner; arayüz bunu açıkça gösterir.

## Karşılaştırma araçları
* `POST /backtests/compare` — kayıtlı koşuların eğrileri, aylık getiriler, rejim performansı.
* `POST /backtests/arena` — aynı dönem, sermaye, risk ve maliyetlerle sıralama (önce güvenilir örneklemler,
  sonra getiri/DD).
* `POST /backtests/what-if` — risk %, stop, spread çarpanı, zaman dilimi veya başka strateji senaryoları.

## Doğrulanan finansal testler (`tests/test_backtest.py`, `tests/test_lookahead.py`)
Elle hesaplanmış K/Z, spread+komisyon, aynı-mum belirsizliği, gap stop, zaman çıkışı, son bar, min lot,
kısmi dolum, USDJPY dönüşümü, bilinmeyen enstrüman, DD hesabı, küçük örneklem uyarısı, look-ahead.
