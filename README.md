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
