# BIST Sığ Tahta Radarı

**Araştırma ve uyarı; emir, PAPER onayı veya LIVE yok.** GitHub Actions seans içinde periyodik örnek alır; gerçek zamanlı akış veya tüm BIST evreni değildir. [Son rapor ve durum](../../tree/research-state). Güncel kapsam yoksa alarm yayımlanmaz.

| Gözlem | Mantık |
|---|---|
| EARLY_PRESSURE | Geçmiş aynı saat dilimine göre düşük TL likidite vekili; hızlanan TL işlem tutarı, önceki mumda süreklilik ve sınırlı fiyat hareketi. |
| BREAKOUT | Sığlık vekili + tutar genişlemesi + yakın aralık kırılımı. |
| SOURCE_PARTIAL_OR_STALE | Fiyat/karşılaştırma verisi eksik veya güncel değil; o turda sinyal yok. |

Yahoo 15 dakikalık **fiyat/hacim vekili** ve BIST 100 kullanılır. Hacim × kapanış yaklaşık TL işlem tutarıdır; işlem yönü, net para girişi, kademe, makas, borsa devre kesici durumu ve doldurulabilirlik **bilinmez**. Gelecekte lisanslı kademe/işlem adaptörü ayrı sürüm olmalı; eski vekil verisi gerçek emir defteri olarak yeniden etiketlenmemeli. [BIST veri ürünleri](https://borsaistanbul.com/veriler/veri-yayini/veri-yayin-urunleri). Sağlayıcı erişim koşulları ve gecikmeler geçerlidir; GitHub'a ham fiyat/hacim serisi yazılmaz. Evren belirli sembollerin başlangıç listesi; evrensel veya point-in-time üye listesi değildir. Açılış/kapanış civarı ve kesintili pencereler dışlanır.

## Araştırma

1. İki yapı ailesinde hacim oranı, likidite aralığı, süreklilik, fiyat, mum kapanış konumu ve tutma ufku değişir. Bir tur en çok 24 özgün kombinasyon; sıralı tekilleştirme ve kalıcı imleç. Tarandı ≠ giriş ve ölçüm oluştu; ikisi ayrı sayılır. Aynı kurallar taze test gibi tekrar sayılmaz.
2. En son beş uygun seans ayrı tarihsel kontrol dilimidir; art arda keşifler bu veri üzerinde seçim yanlılığı yaratabilir. Bu aşama yalnız keşif. Onay veya bağımsız ileri kanıt değil.
3. En fazla 16 aktif aday. Kaydolduğu anda kural, veri konvansiyonu, 35/70 baz puan gidiş-dönüş maliyeti ve ileri ölçütler sabitlenir. Sadece kayıttan sonraki sinyal; fiilî gözlemden sonraki ilk uygun açılış, veri boşluğunda sonucunu bekle/reddet. Aynı hisse için örtüşen pencereler engellenir. Nakit ve aynı pencere BIST 100 ile kıyas; hisse sonuçları aynı gün birlikte ortalanır.
4. Üç ayrı 30 günlük blokta, her blok en az 10 gün, 20 sonuç, %90 veri kapsamı, maliyet stresi altında pozitif sonuç ve kıyas farkı; ayrıca günlerin en az %60'ı her ikisinde de pozitif. Sonuç `DURABLE_CANDIDATE_RESEARCH_ONLY` olabilir: istatistiksel ispat veya kârlılık garantisi değil. Olgunlaşmış örnek koşulları tutmazsa ileri araştırma onaylanmaz. Keşif döngüsü, bir adayın kabulünü beklemeden başka kuralları dener. Katalog tükenirse tarama ve ileri ölçüm sürer; sahte yenilik veya sonsuz kombinasyon iddiası yok. Yeni hipotez ailesi ayrı sürüm ve izleme kaydı gerektirir.

`research-state` yalnız türetilmiş özetler ve araştırma kayıtları. Yeni ölçüm/kayda özgü makbuzlar eklenir; aktif özetler günlük toplamlarla sınırlıdır. Geçici çıktı ve erişim parametreleri komitlenmez. Eski BIST Orderflow'un seans/tazelik koruma ilkesi ve Temel İşlem'in erken/kalıcı ayrımı uyarlandı. Eski emir, portföy ve pozisyon kodu taşınmadı.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scanner.py --history-only --budget 4  # salt okunur sağlayıcı ve geçmiş yoklaması
python scanner.py                            # yalnız uygun gerçek seans; out dizini
```

GitHub Actions cron gecikebilir. Sistem uygun seans dışında kendi kendine kayıt üretmez; manuel çalışma da emri veya geriye dönük giriş oluşturmaz.

## Geniş evren ve olay araştırması

- `universe.txt`: eski BIST Orderflow'un sahip yedeğindeki tarihli anlık listelerin 565 kodluk birleşimi (son gözlem tarihi 1 Aralık 2026). Bu sayı aktif veya fiyatı doğrulanmış hisse sayısı değildir. Her tur en çok **24 hisse** + BIST 100. İlk 16 sıra adil dönüşümlüdür; kalan yerler sonuçlanacak gözlemlere, yetkili kaynakla doğrulanmış olaylara ve hacim/işlem tutarı düşük olan hisselere ayrılır. Aynı 565 hisse bir anda sorgulanmaz. Rapor `universe_candidates`, `asked_this_cycle`, `fresh_symbols`, `fresh_today_distinct` ve `ever_fresh_symbols` değerlerini ayrı gösterir.
- **Fiyat olayı**: seans içi açılış boşluğu veya aynı saat dilimine göre TL işlem tutarı şoku, yalnız sığlık vekiline uyan hisselerde dondurulur. Fiyat örüntüsünün nedeni bilinmiyor. **Açıklama olayı** yalnızca izinli, zaman damgalı veri verilince ayrı sınıfta işlenir; fiyat örüntüsü KAP verisi değildir.
- Olaydan sonra görülen ilk uygun sonraki açılış ile aynı seanstaki 60 dakika sonrası ölçülür; aynı zamanlı BIST 100 ve 35/70 baz puan model maliyeti kullanılır. Eksik mum veya endeks, başarısız işlem veya sıfır getiri diye yazılmaz. Sonuç simülasyon/işlem izni değil, olay sonrası gözlemdir; nedensellik göstermez.
- Varsayılan KAP durumu `AUTHORIZED_FEED_NOT_CONFIGURED`; otomatik, izinsiz toplama yapılmaz. [KAP entegrasyon koşulları](https://www.kap.org.tr/tr/api/about/content-file/8a019492945fbe080194b26d8bed4873). Yetkili kurum/veri sağlayıcısı varsa `--authorized-disclosures` ile yerel JSON dizi veya Actions için isteğe bağlı `BIST_DISCLOSURES_JSON` secret. Her satır: `ticker` (.IS), `event_id`, `category`, timezone'lu `published_at` ve `first_seen`, doğrulanmış KAP `source_url`. Ham bildirim, kaynak bağlantısı, kategori ve yetki girdisi yayınlanmaz; yalnız ayrı türetilmiş yakalama/sonuç kanıtı saklanır. Tarih ve kimlik çelişkisi varsa giriş reddedilir, fiyat taraması sürebilir.

## FSI — Endeks geneli temel olay / fiyat şoku laboratuvarı

Yeni bağımsız araştırma hattı: [FSI durum ve sonuçları](../../tree/fsi-state).
Mevcut 15 dakikalık radar ve research-state kanıtları değişmedi. FSI işlemleri
yapmaz; sonuçları hisseye özel kural olarak optimize etmez.

- Günlük BIST evreni, sabit 40 kodluk adil dönüşüm + 10 temel veri + sınırlı
  bekleyen olay/karşılaştırma grubu. Mevcut 565 adayın tamamı sıraya girer.
  İlk tam fiyat turu teorik 15 çalışma, temel tur 57 çalışma; veri hataları ve
  cron gecikmesi süreyi uzatır. Aday sayısı aktif borsa üyeliği demek değildir.
- Sabit başlangıç tarihi itibarıyla yaklaşık iki takvim yılı tarihsel
  günlük fiyat araştırması; asgari 60 seanslık geriye bakan likidite/robust MAD
  ölçümleri, aynı kohortun alt %35 medyan işlem tutarı. Gerçek kademe değil,
  BIST100 farkı beta kontrollü nedensellik tahmini değil. Yahoo düzeltilmiş
  fiyatları geriye dönük revizyon içerebilir. Yetersiz geçmiş ayrı bekleme durumu.
- 60 ortak tarihsel kural: şok, işlem tutarı, sınırlı fiyat tepkisi; iki eşik,
  iki yön, 1/3/5/10/20 seans. Aynı gün sonuçlar eşit ağırlıkla birleştirilir.
  Ayrı zaman ve deterministik ihraççı holdout; holdout'ta hisse özel parametre
  optimizasyonu yok. 15 farklı ihraççı, 30 farklı seans, 60 ölçüm, %90
  kapsam, en fazla %20 tek ihraççı yoğunlaşması ve 150 baz puan maliyet stresi
  altındaki pozitiflik gereklidir. Bunlar keşif ekranlarıdır, istatistiksel ispat değil.
- Finansal gözlem: çeyreklik satış, net kâr, faaliyet kârı, FAVÖK, borç,
  nakit, özkaynak ve serbest nakit akışı; QoQ/YoY, yeni dönem ve revizyon.
  İlk snapshot temel ölçümdür; finansal dönem tarihi açıklama tarihi değildir.
  Hisse adedi/float ve fiyat bağımlı değerleme değişimleri ayrı kaynak sınıfı.
  Yahoo haberleri ve sınırlı GDELT yedeği yalnız kimliği eşleşen haber adayı;
  haberdeki iddia otomatik olarak doğrulanmış şirket olayı sayılmaz.
  USDTRY/altın/petrol günlük fiyat farkları bağlamdır, makro veri sürprizi değildir.
- KAP için mevcut isteğe bağlı yetkili girdi kullanılır; izinsiz toplama yok.
  Ücretsiz kaynakla tam KAP geçmişi, yayın saati, emir derinliği garanti değil.
  Finansal tarihi açıklama tarihi gibi kullanarak geriye dönük yapay işlem yapılmaz.
- Olay önce → sonraki gerçek seans açılışı → pozitif/negatif 1/3/5/10/20
  seans sonucu; BIST100, 35/70/150 bp maliyet ve aynı kohorttan benzer önceki
  likiditeye sahip en çok üç karşılaştırma hissesi. Bu hisselerde olay olmadığı
  kesin değildir. Fiyat şoku → daha önce gözlenen olay adayları / sonra bulunan
  haber izleri / neden bilinmiyor; günlük mumda aynı seans içi sıralama kanıtlanamaz.
- Olay aileleri kaynak güven sınıfı, maddi büyüklük eşikleri, düşük likidite
  ve işlem tutarı genişlemesiyle ortak kurallar oluşturur. Üç olgun 30 günlük
  blokta geniş örnek ve eşleştirilmiş kontrol sonucu pozitif olmadıkça ileri
  aday listesine alınmaz. Pozitif sonuç PAPER/LIVE izni değildir.
- Kalıcı ayrı state ve değişmez makbuzlar: güncel kapsama, bekleyen sonuçlara,
  yeniden denenecek sağlayıcılara ve ay bazlı kanıta erişilir. Eski bloklar
  özetlenir; kapasite sınırı aşılırsa açık hata, eski checkpoint korunur.
  GitHub Actions dört hafta içi tur planlar. Durum boşsa ilk çalışma beklenir.

```sh
python -m unittest discover -s tests -v
python fsi.py                       # ayrı out/fsi dizini
python fsi.py --authorized-disclosures /local/authorized.json
```

**Sınırlar:** Gerçek tarihsel temel olay/şok eşleşmesi, zaman damgalı
yetkili arşiv olmadan eksiksiz üretilemez. Bu sürüm finansal olayları gerçek
gözlem anından itibaren toplar; tarihsel fiyat taraması temel olay
backtest'i değildir. Şirket bazında ISR/ISIN geçmişi, lisanslı emir
defteri, doğrulanmış sözleşme tutarları, kapsamlı makro sürprizleri ve
istatistiksel çoklu test düzeltmeleri hâlen ayrı kanıt gerektirir.

Yetkili arşiv girdisindeki eski olaylar ayrıca `ARCHIVAL_ASSOCIATION_ONLY`
olarak incelenir. Varsa `amount`, `denominator`, `amount_currency`,
`denominator_currency` alanları aynı para birimli maddi büyüklük ölçümü
için kullanılır. Açıklamanın ekonomik içeriği ve tutar doğruluğu sağlayıcının
sorumluluğundadır. Önceki 20 seanstaki şoklar dönüşüm sırasında yakalanır;
sonradan bulunan haber ile önceden gözlenen olay ayrı tutulur.
