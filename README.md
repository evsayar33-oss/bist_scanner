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
