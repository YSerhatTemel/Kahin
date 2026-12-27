# Kâhin

**Bir match-3 bölümünün oyuncular için ne kadar zor olacağını, bölümü önce yapay oyunculara oynatarak tahmin etmek.**

Kâhin, oyun yapay zekâsı ve bölüm tasarımı üzerine bir yan proje. Bir match-3 bulmaca
oyununu bir bölüm tasarım aracıyla birleştiriyor: her bölümü güçleri farklı yapay oyuncular
yüzlerce kez oynuyor, sonuçlar da insan oyuncular için tahmini bir geçme oranına çevriliyor.

İngilizce ayrıntılar ve kaynaklar: [README.md](README.md).

## İçinde ne var

- **Belirlenimci kural çekirdeği:** C# ile, Unity 6'da derlenecek şekilde yazıldı
  (netstandard2.1, C# 9). Aynı kuralların Python referansı ve tarayıcı için JavaScript
  sürümü de var. C# testleri, Python'un ürettiği altın dosyaları birebir yeniden oynatıyor.
- **Yapay oyuncular:** rastgele, greedy (bir adım ileriye bakan) ve MCTS (yineleme bütçesi
  beceri düzeyini belirliyor).
- **Toplu koşucu ve analiz araçları:** Kristensen ve arkadaşlarının "en iyi %5 denemede
  kullanılan hamle" ölçütü dahil.
- **30 örnek bölüm:** [docs/LEVELS.md](docs/LEVELS.md).
- **Tarayıcıda iki sayfa:** Kâhin Lab (oyna, bölüm çiz, bölümü yapay oyunculara oynat) ve
  onay ekranlı insan oyun testi ([docs/TELEMETRY.md](docs/TELEMETRY.md)). Oyun testinin
  kayıtları Python'da birebir yeniden oynanıyor.

## İlk sonuçlar (yalnızca yapay oyuncular)

| Yapay oyuncu | Ortalama kazanma | Bölümler arası aralık | MCTS-200 ile Spearman ρ |
| --- | ---: | ---: | ---: |
| rastgele | %4 | %0–26 | 0,46 |
| greedy | %61 | %21–98 | 0,92 |
| MCTS-50 | %69 | %23–99 | 0,92 |
| MCTS-200 | %85 | %59–100 | 1 |
| MCTS-1000 (bölüm başına 20 oyun) | %89 | %50–100 | 0,89 |

Greedy ile MCTS-200 bölümleri neredeyse aynı sırayla diziyor. Bu uyumun bir kısmı yöntemden
geliyor, çünkü hamle limitleri greedy oyunla ayarlandı. Henüz oyuncu verisi yok.

## Çalıştırmak

C# (.NET 8 SDK):

```
dotnet test csharp/Kahin.sln
dotnet run -c Release --project csharp/Kahin.Runner -- --agents random,greedy,mcts200 --runs 100
```

Python 3.10+ (numpy, scipy, matplotlib, pytest):

```
cd python
python -m pytest -q
python -m kahin.runner --agents random,greedy,mcts50 --runs 100 --out ../results/py
```

Tarayıcı sayfaları `web/dist/index.html` (Kâhin Lab) ve `web/dist/playtest.html` (oyun
testi). Kaynakları değiştirdikten sonra `python web/build.py` ile yeniden oluştur.

## Yol haritası

1. Çekirdeğin üzerine Unity 6 oyunu (WebGL ve Android).
2. Unity Editor'da bölüm aracı: ızgarayı boya, hedefleri ve hamleleri ayarla, bölümü tek
   tıkla yapay oyunculara oynat.
3. 30–40 oyuncuyla oyun testi, ardından yapay oyuncularla karşılaştırma (Spearman ρ hedefi
   en az 0,6).
4. MCTS ve oyuncu hamlelerinden öğrenen bir ajan; hedef zorlukta bölüm üreten bir araç.

## Nasıl yapıldı

Bu depodaki kodun çoğu (üç dildeki kural çekirdeği, yapay oyuncular, araçlar ve L13–L30
bölümleri) Claude (Anthropic'in yapay zekâ modeli) ile birlikte yazıldı.
