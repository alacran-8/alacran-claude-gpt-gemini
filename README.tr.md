![Ne istediğini Claude'a söylersin. Claude ana mimar olarak işi yönetir, planı ve testleri Gemini'ye, kodu ChatGPT'ye yaptırır. Kontrol edilmiş değişiklik projene uygulanır.](docs/cover-tr.svg)

# alacran-claude-gpt-gemini

[English](README.md) | **Türkçe**

[![License: MIT](https://img.shields.io/badge/license-MIT-2f7d5b)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-2f5f9e)
![Windows 11](https://img.shields.io/badge/denendi-Windows%2011-5a6470)

Claude, ChatGPT ve Gemini'ye para ödüyorsun ama birlikte çalışmıyorlar. `ork` üçünü tek ekip yapar, ekibi Claude yönetir. Ne istediğini Claude'a söylersin, gerisi otomatiktir. Claude işe bakar, ekibin gerekip gerekmediğine kendisi karar verir ve `ork`u kendisi başlatır. Claude ana mimardır: yönü belirler, kritik kararları verir. Gemini görevleri planlar ve test yazar, ChatGPT kodu yazar. Aradaki her şeyi bir Python programı yürütür.

Projenin iki amacı var: üç yapay zekayı birlikte kullanmak ve aralarındaki işi sohbetle değil, [Python ile yürütmek](#neden-arada-python-var).

```text
Sen:     CSV içe ve dışa aktarma ekranlarını testleriyle ekle
Claude:  (kendisi karar verir ve çalıştırır)
         ork "CSV içe ve dışa aktarma ekranlarını testleriyle ekle"
```

[Kurulum](#kurulum) · [Neden Python](#neden-arada-python-var) · [Nasıl çalışır](#nasıl-çalışır) · [Gerçek bir çalışma](#gerçek-bir-çalışma) · [Kullanım](#kullanım) · [Sorular](#sorular)

## Neden kullanılır

- **Claude kendisi karar verir ve otomatik çalıştırır.** Komut yazman ya da "ekibi kullan" demen gerekmez. Orta ve büyük kod işlerini ekibe verir. Soruları ve küçük işleri, birkaç dosyaya dokunsa bile, kendisi halleder, çünkü ekibi başlatmak kota harcar. Emin değilse işi kendisi yapar.
- **Bütün işin tek lideri var.** Mimariye Claude karar verir, işi dağıtır ve sonucu sana anlatır. Üç modelle değil, tek modelle konuşursun.
- **Claude kotan daha uzun gider.** Claude token'ı kod yazmaya ya da beklemeye değil, kararlara harcar. Süreci Python izler. [Tahminimiz](#tahmini-tasarruf), orta boy bir işte Claude tarafında yaklaşık %70-90 daha az token.
- **Kota bitince iş durmaz.** ChatGPT'nin kotası biterse Gemini devralır, tersi de geçerlidir. İkisi de bittiyse çalışma bekler ve sonra sürdürebilirsin.
- **İşi ikinci bir model denetler.** Kodun çoğunu yazan model, öbürü kullanılamaz durumda değilse kendi işini incelemez. Öyle olursa rapor bunu yazar.
- **Görevler aynı anda yürür.** Plan önce parçaların nasıl birleşeceğini belirler, kod ve testler aynı anda yazılır.
- **Dosyaların güvende kalır.** Modeller projenin ayrı kopyalarında (Git worktree) çalışır. Bu sırada aynı dosyaları sen de değiştirdiysen hiçbir şey uygulanmaz.
- **API faturası çıkmaz.** API anahtarı değişkenleri araçlar başlamadan silinir, araçlar abonelik oturumlarınla çalışır.

## Neden arada Python var

Üç yapay zeka doğrudan birbiriyle de konuşabilirdi. O zaman her mesaj, her bekleme ve her "bitti mi?" sorusu abonelik kotandan yerdi. Testlerin geçip geçmediğini de modelin sözünden öğrenirdin. `ork` içinde modeller birbiriyle sohbet etmez. Python her birine görevini verir, sonucu alır ve sıradaki adımı başlatır.

| | Modeller kendi aralarında konuşsa | Arada Python olunca |
| --- | --- | --- |
| **Kota** | Beklemek ve haberleşmek de token harcar | Beklemek, test çalıştırmak ve dosya birleştirmek token harcamaz |
| **Testler** | Model "testler geçti" diyebilir, yanılabilir | Testi Python çalıştırır, geçmeyen iş projene girmez |
| **Kurallar** | Uzun sohbette unutulabilir | Koda yazılıdır, her çalışmada aynı uygulanır |
| **Dosyalar** | Aynı dosyada birbirinin işini ezebilir | Her görev ayrı kopyada yapılır, Python birleştirir |
| **Kota bitince** | Sohbet yarıda kalır | Python öbür modele geçer ya da bekler |
| **Yarıda kesilince** | Nerede kalındığını yeniden anlatman gerekir | Her aşama diskte kayıtlıdır, `ork devam` sürdürür |

Kısacası düşünmek gereken işi yapay zeka, kesin kuralı olan işi Python yapar. Python kodun iyi olup olmadığını anlamaz. Onun için testler ve ikinci modelin incelemesi vardır. Projende hiç test yoksa güvence de zayıflar.

### Tahmini tasarruf

Bu sayılar ölçüm değil, kaba hesaptır. `ork`u, Claude'un ChatGPT ve Gemini'yi sohbetle kendisinin yönetmesiyle karşılaştırır.

| İş | Claude token'ında tahmini değişim |
| --- | --- |
| Orta boy kod işi | Yaklaşık %70-90 daha az |
| Küçük iş ya da soru | Kazanç yok, bu yüzden Claude `ork` olmadan yapar |

Claude her turda konuşmayı baştan okur. Hesap, tur başına yaklaşık 40.000 token varsayar:

| İşi kim yönetiyor | Claude'un tur sayısı | Claude'un okuduğu token |
| --- | --- | --- |
| Claude, sohbetle | 15-30 | 600.000-1.200.000 |
| `ork` | 3-4 | 120.000-160.000 |

Bu tekrar okumanın çoğu daha ucuz olan önbellekten gelir, o yüzden kotandaki kazanç token sayısındakinden düşük olabilir. ChatGPT ve Gemini tarafında belirgin bir kazanç bekleme: plan, test ve inceleme onların kotasından yer.

## Nasıl çalışır

```mermaid
flowchart TD
    A["Ne istediğini Claude'a söylersin"] --> K(["Claude kendisi karar verir: bu iş ekip ister mi?"])
    K -- Hayır --> S["Küçük iş ya da soru: Claude kendisi yapar"]
    K -- Evet --> L["Claude mimariyi belirler, ork'u otomatik başlatır"]
    L --> B["Gemini işi görevlere böler"]
    B --> C["ChatGPT kodu yazar"]
    B --> D["Gemini test ve belge yazar"]
    C --> E(["Proje kontrolleri geçti mi?"])
    D --> E
    E -- Hayır --> F["Modeller düzeltir"]
    F --> E
    E -- Evet --> G(["İnceleme gerçek bir sorun buldu mu?"])
    G -- Evet --> F
    G -- Hayır --> H["Değişiklik projende, commit edilmemiş halde"]
    H --> R["Claude raporu okur, sonucu sana anlatır"]
    F -. Hâlâ takılıyorsa .-> I["Claude karar verir"]
    I -.-> F
    classDef gemini fill:#dbe8ff,stroke:#3f78c9,color:#14181d
    classDef gpt fill:#d5f2e3,stroke:#2f8a5f,color:#14181d
    classDef claude fill:#fde3d6,stroke:#c4623a,color:#14181d
    class B,D gemini
    class C gpt
    class K,S,L,I,R claude
```

| Kim | Görevi |
| --- | --- |
| **Claude Opus 5.5, lider ve ana mimar** | İsteğini alır, işin ekip isteyip istemediğine kendisi karar verir, mimariyi belirler, `ork`u otomatik başlatır, diğer ikisi takılınca son sözü söyler, sonucu sana bildirir |
| GPT-6.3 Astra (ChatGPT) | Kodu yazar ve düzeltir |
| Gemini 4 Neon | İşi görevlere böler, test ve belge yazar, araştırır |
| Python | Kalan her şeyi yürütür: sıra, kontroller, yeniden deneme, birleştirme |

Bu otomatik düzen, kurucunun Claude Code'a eklediği kuralla çalışır. `ork` komutunu terminale kendin yazarsan çalışma Gemini'nin planıyla başlar, Claude yalnızca kritik kararlarda çağrılır.

15 satır ve altındaki değişiklikler için inceleme yapılmaz. Kontrolleri geçemeyen çalışma başarısız olarak biter ve projene uygulanmaz.

## Gerçek bir çalışma

İstek: komut satırı, HTML raporu ve testleri olan bir harcama takipçisi. Diğer ikisi takılmadığı için ork'un çalışma sırasında Claude'u çağırması gerekmedi.

![Çalışmanın zaman çizelgesi: Gemini 37 saniye plan yapar, üç görev aynı anda yaklaşık 102 saniye sürer, ChatGPT inceler ve düzeltir, sonuç 263. saniyede uygulanmış olur. Claude çağrılmadı.](docs/timeline-tr.svg)

İlk inceleme sorun buldu, ChatGPT düzeltti, ikinci inceleme geçti. Sonda 18 testin hepsi geçti. Bu çalışmada satırların çoğunu Gemini yazdığı için incelemeyi ChatGPT yaptı.

Aynı istek, görevler sırayla yapılınca 530 saniye sürdü. Her biri tek denemedir, süre işe göre değişir.

<details>
<summary>ork'un yazdığı rapor (kısaltıldı)</summary>

```text
Durum: basarili (3c529fb4d727, Bitti)
Yapılanlar: SQLite veritabanı ve CLI komutlarını geliştir, Mobil uyumlu tek dosyalık HTML rapor üreticisini oluştur, Birim ve CLI testlerini unittest ile yaz
Modeller (çağrı, giriş/önbellek/çıkış): astra: 5, 600995/477694/8762, neon: 2, 57139/108166/20144
Testler: geçti
Kalan sorunlar: yok
```

</details>

## Kurulum

Claude Code'a şunu yaz:

```text
https://github.com/alacran-8/alacran-claude-gpt-gemini linkini kur
```

Sonrasında `ork` yazman gerekmez. Hangi kod işinin ork'a gideceğine Claude Code kendisi karar verir. Küçük düzeltmeler ve sorular Claude Code'da kalır.

Windows 11, Python 3.11+, Git, [Claude Code](https://claude.com/claude-code) ve kendi Claude, ChatGPT ve Google aboneliklerin gerekir. Python paket bağımlılığı yoktur.

### Asistan için adımlar (elle de yapılabilir)

1. Depoyu kullanıcının ev dizininde kalıcı bir klasöre klonla, geçici klasör kullanma. Kurulan kural bu klasörü gösterir.

   ```text
   git clone https://github.com/alacran-8/alacran-claude-gpt-gemini
   ```

2. Kurucunun neleri değiştirdiğini (aşağıda) kullanıcıya söyle. Sonra klon klasöründe çalıştır ve yazdığı eksik araçları bildir:

   ```text
   python install.py
   ```

3. Kullanıcıdan yeni bir terminal açıp kendi hesaplarıyla oturum açmasını iste: `codex login`, `agy`, `claude`. Parola ve kodlarına dokunma.
4. Yeni bir terminalde `ork kontrol` çalıştır ve bildirdiği sorunları gider.
5. Kullanıcıdan yeni bir Claude Code oturumu başlatmasını iste. Yeni kural o zaman okunur.

### Kurucu neleri değiştirir

- Genel `CLAUDE.md` dosyana (`~/.claude` ya da `CLAUDE_CONFIG_DIR`) işaretli bir blok ekler. Blok, Claude Code'a yalnız orta ve büyük kod işlerinde `ork`u kendiliğinden kullanmasını söyler. Dosyanın kalanı değişmez, ilk çalıştırmada `CLAUDE.md.ork-yedek` adıyla kopyası alınır.
- `bin` dizinini kullanıcı PATH'ine ekler. macOS ve Linux'ta bunun yerine eklenecek satırı yazar.
- `codex` ya da `agy` eksikse chatgpt.com veya antigravity.google'daki resmi kurulum betiğini çalıştırır. Claude Code'u yalnızca denetler.

`--pathsiz` PATH adımını, `--aracsiz` araç kurulumunu atlar. `python install.py --kaldir` bloğu ve PATH kaydını siler, araçlara ve çalışma geçmişine dokunmaz.

## Kullanım

Proje dizininde elle de çalıştırabilirsin:

```text
ork init
ork kontrol
ork "CSV içe ve dışa aktarma ekranlarını testleriyle ekle"
ork "Kurulum kılavuzunu güncelle" --tur belge
ork "Geçişi uygula" --plan plan.json --incelemesiz
ork skill "Arayüz tasarımı ve animasyon"
ork "Ana sayfayı düzenle" --skill frontend-design --skill typography
ork "Yazım hatalarını düzelt" --skillsiz
ork durum
ork rapor [kimlik]
ork devam [kimlik]
ork uygula <kimlik>
ork geri-al <kimlik>
```

- `init` isteğe bağlıdır. Git deposu yoksa ork oluşturur. `kontrol --canli` her modele kısa bir gerçek istek gönderir.
- `--tur kod|test|arastirma|belge` planlamayı atlar. `--plan` için JSON biçimi SPEC.md'de tanımlıdır. Araştırma raporları `.orkestra/runs/<kimlik>/` altındadır.
- `devam` bekleyen, başarısız veya Ctrl+C ile durdurduğun çalışmayı kayıtlı aşamadan sürdürür. Başarısız çalışmada deneme hakları yenilenir ve tamamlanan görevler korunur.
- `skill` model çağırmadan adayları ve puanlarını gösterir. ork, `~/.claude` altındaki kişisel becerileri, etkin eklentileri ve eşitlenen becerileri okur. Kaynak dizini `ORK_CLAUDE_HOME` ile, dışlama kalıplarını `skills_exclude` listesiyle değiştirebilirsin. `--skill` tekrarlanabilir. `--skillsiz` aktarımı kapatır. Seçilen beceriler yalnızca görev ve düzeltme sırasında geçici çalışma ağacına kopyalanır.
- Çıkış kodları 0 başarı, 1 hata, 3 bekleme, 4 çakışma anlamına gelir. Kota açılınca `devam` ile sürdür. Çakışmada önce yerel düzenlemelerini yedekle. Dosyaları başlangıç veya sonuç sürümüne getirdikten sonra `uygula` komutunu yinele.
- Sonuç Git indeksine eklenmez. Geri alma, sonradan düzenlenmiş dosyaları korur. Başlangıç ve sonuç sürümleri `refs/ork/<kimlik>/base` ve `refs/ork/<kimlik>/result` altında tutulur.
- Tüm komut ve seçeneklerin İngilizce takma adları da çalışır (`status`, `resume`, `report`, `apply`, `undo`, `check`, `--live`, `--type`, `--no-review`, `--no-skills`, kurucuda `--no-tools`, `--no-path`, `--uninstall`); çıktı dilini seçmek için `ORK_LANG=tr` veya `ORK_LANG=en` kullanılabilir.

## Ayarlar ve güvenlik

Genel ayarlar `%USERPROFILE%\.orkestra\config.json` içindedir. `ORK_HOME` bu dizini değiştirir. Projedeki `ork.json` önceliklidir. Süreler saniye, kota bekleme sınırı dakikadır.

```json
{
  "checks": [["python", "-m", "unittest", "discover"]],
  "max_parallel": 3,
  "timeout": 1800,
  "check_timeout": 1800,
  "wait_for_quota_minutes": 330,
  "review": true
}
```

Yalnızca güvendiğin projelerde çalıştır. Proje kontrolleri ve paket kurulum betikleri kullanıcı yetkilerinle çalışır. Bağımlılık dizinleri bağlantılar üzerinden paylaşılabilir. Git'in izlediği hassas dosyalar, model günlükleri ve yerel çalışma kayıtları gizli bilgi içerebilir. Bunları paylaşmadan önce gözden geçir.

## Sorular

**Ne zaman çalışacağını ben mi söylerim?** Hayır. Her istekte Claude kendisi karar verir ve gerekirse `ork`u otomatik başlatır. İstersen "bunu ork ile yap" ya da "ork kullanma" diyebilirsin.

**Ek ücret çıkar mı?** API kullanılmaz. Çalışmalar, zaten ödediğin aboneliklerin kotasından düşer.

**Kodum nereye gider?** Kullandığın modellerin sağlayıcılarına. ork, Git'in izlemediği `.env` ve `*.pem` gibi dosyaları dışarıda tutar ama Git'in izlediği dosyalar gönderilir.

**Commit ya da push yapar mı?** Hayır. Önce bakabilmen için değişiklik projende commit edilmemiş halde kalır.

**Sonucu beğenmezsem?** `ork geri-al <kimlik>` çalışmayı geri alır. Sonradan değiştirdiğin dosyalar korunur.

**Başka model kullanabilir miyim?** Evet. Adlar `ork/config.py` içindedir, `ork.json` ile değiştirilir. Aboneliğin o modele erişebilmelidir.

**Projeme kendi dosyalarını ekler mi?** Hayır, yalnız istediğin değişikliği yapar. `AGENTS.md`, `DECISIONS.md`, `TASKS.md` gibi notları projede tutmasını istersen `ork.json` içine `"project_notes": true` yaz.

**macOS ya da Linux'ta çalışır mı?** İkisi için de kod var ama yalnızca Windows 11'de denendi.

## Geliştirme

```text
python -m unittest discover -v
```

Testler geçici Git depoları ve sahte model komutları kullanır, kota harcamaz.

## Lisans

[MIT](LICENSE). Bağımsız bir projedir. Anthropic, OpenAI veya Google ile bağlantısı yoktur.
