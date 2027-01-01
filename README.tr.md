# Kâhin

[![CI](https://github.com/YSerhatTemel/Kahin/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YSerhatTemel/Kahin/actions/workflows/ci.yml)

**Bir match-3 bölümünün oyuncular için ne kadar zor olacağını, bölümü önce yapay oyunculara oynatarak tahmin etmek.**

**🔗 Canlı demo:** https://yserhattemel.github.io/Kahin/?lang=tr · Ayrıntılar ve kaynaklar İngilizce: [README.md](README.md)

Kâhin, oyun yapay zekâsı ve bölüm tasarımı üzerine bir yan proje. Bir match-3 bulmaca
oyununu bir bölüm tasarım aracıyla birleştiriyor: her bölümü güçleri farklı yapay oyuncular
yüzlerce kez oynuyor, sonuçlar da bölümlerin birbirine göre ne kadar zor olduğunu gösteriyor.
Amaç, bu sonuçlardan bir bölümü insan oyuncuların ne kadarının geçeceğini tahmin etmek. Bunun
için oyuncu verisi gerekiyor, o da henüz toplanmadı.

**Şimdiye kadar:** 30 örnek bölümde, yalnızca bir hamle ileriye bakan greedy oyuncu bölümleri,
yaklaşık 60 kat uzun süren bir ağaç aramasıyla (MCTS-200) neredeyse aynı sıraya diziyor
(Spearman ρ = 0,92). Bu uyumun bir kısmı yöntemden geliyor.

[![Tarayıcıda Kâhin Lab: greedy oyuncu L05 bölümünü oynuyor, bölümün kopyasına bir sıra kasa ekleniyor, yapay oyuncular onu deniyor ve daha sıkı bir hamle limiti bölümü kolaydan zora çeviriyor](docs/media/kahin-lab.gif)](https://yserhattemel.github.io/Kahin/?lang=tr)

*Canlı demo, Kâhin Lab. Açmak için görsele tıkla.*

## İçinde ne var

- **Belirlenimci kural çekirdeği:** C# ile, Unity 6'da derlenecek şekilde yazıldı
  (netstandard2.1, C# 9). Aynı kuralların Python referansı ve tarayıcı için JavaScript
  sürümü de var. C# testleri, Python'un ürettiği altın dosyaları birebir yeniden oynatıyor.
- **Yapay oyuncular:** rastgele, greedy (bir adım ileriye bakan) ve MCTS (yineleme bütçesi
  beceri düzeyini belirliyor).
- **Toplu koşucu ve analiz araçları:** Kristensen ve arkadaşlarının "en iyi %5 denemede
  kullanılan hamle" ölçütü dahil.
- **30 örnek bölüm:** [docs/LEVELS.md](docs/LEVELS.md).
- **[Kâhin Lab](https://yserhattemel.github.io/Kahin/?lang=tr):** tarayıcıda açılan tek sayfalık
  bölüm tasarım aracı. Bölümleri oyna ya da bir yapay oyuncuyu izle; kendi bölümünü çiz,
  örnek bir bölümün kopyasından başla, geri al, dosyaya kaydet; sonra yapay oyunculara oynatıp 30 örnek bölümün yanında nerede durduğunu ve
  hedeflediğin kazanma oranı için kaç hamle gerektiğini gör.
- **İnsan oyun testi sayfası:** onay ekranlı, telefonda da çalışıyor; hiçbir yere veri
  göndermiyor ([docs/TELEMETRY.md](docs/TELEMETRY.md)). Çalışma başlamadığı için canlı
  demoda yok. Kayıtları Python'da birebir yeniden oynanıyor.

## İlk sonuçlar (yalnızca yapay oyuncular)

| Yapay oyuncu | Ortalama kazanma | Bölümler arası aralık | MCTS-200 ile Spearman ρ (%95 aralık) |
| --- | ---: | ---: | ---: |
| rastgele | %4 | %0–26 | 0,46 (0,10–0,71) |
| greedy | %61 | %21–98 | 0,92 (0,81–0,97) |
| MCTS-50 | %69 | %23–99 | 0,92 (0,82–0,97) |
| MCTS-200 | %85 | %59–100 | 1 |
| MCTS-1000 (bölüm başına 20 oyun) | %89 | %50–100 | 0,89 (0,74–0,95) |

Greedy ile MCTS-200 bölümleri neredeyse aynı sırayla diziyor. Bu uyumun bir kısmı yöntemden
geliyor, çünkü hamle limitleri greedy oyunla ayarlandı. Henüz oyuncu verisi yok.

## Çalıştırmak

C# (.NET 8 SDK):

```
dotnet test csharp/Kahin.sln
dotnet run -c Release --project csharp/Kahin.Runner -- --agents random,greedy,mcts200 --runs 100
```

Python 3.10+ (koşucunun başka bir şeye ihtiyacı yok; araçların ve testlerin paketleri
`python/requirements.txt` dosyasında):

```
cd python
pip install -r requirements.txt
python -m pytest -q
python -m kahin.runner --agents random,greedy,mcts50 --runs 100
```

Sonuçlar `results/my-runs.csv` ve `results/my-summary.csv` dosyalarına yazılır;
yayımlanmış `results/py-*.csv` dosyaları değişmez.

Tarayıcı sayfaları `web/dist/index.html` (Kâhin Lab) ve `web/dist/playtest.html` (oyun
testi). Kaynakları değiştirdikten sonra `python web/build.py` ile yeniden oluştur. Sayfa
testleri bilgisayardaki Chrome'u Playwright ile kullanır:

```
npm install --no-save playwright
node web/test-ui.js
node web/test-playtest.js
```

**Bölüm eklemek:** bölümü Lab'de çiz, kendine ait bir kimlik ver, dosyayı `levels/`
klasörüne kaydet, sonra bölümlerden üretilen dosyaları yenile:

```
python python/tools/make_golden.py
python web/build.py
```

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

## Lisans

Kâhin, [MIT lisansı](LICENSE) ile yayımlanıyor.
