# alacran-claude-gpt-gemini

[English](README.md)

Tek komut, üç yapay zekâ aboneliği. `ork`, verdiğin kod işini ChatGPT (Codex CLI), Gemini (Antigravity CLI) ve Claude (Claude Code) arasında bölüştüren, sonucu test edip projene uygulayan küçük bir Python programıdır.

| Model | Görevi |
| --- | --- |
| Gemini 4 Neon | Plan yapar, test ve belge yazar, araştırır |
| GPT-6.3 Astra | Kodu yazar ve düzeltir |
| Claude Opus 5.5 | Yalnızca kritik mimari kararlarda ya da diğer ikisi takılınca çağrılır |
| Python | Kalan her şeyi yürütür: sıra, kontroller, yeniden deneme, birleştirme |

- Süreci Python yönettiği için Claude kotası az harcanır.
- Astra ya da Neon'un kotası bitince işi diğeri devralır. İkisi de bittiyse çalışma bekler ve sonra sürdürülebilir.
- Kodun çoğunu yazan model kendi işini incelemez.
- Plan önce ortak arayüzü belirler, kod ve testler aynı anda yazılır.
- API anahtarı değişkenleri silinir, araçlar abonelik oturumlarınla çalışır.

Aynı istek (komut satırı, HTML raporu ve testleri olan bir harcama takipçisi) görevler sırayla yapılınca 530, aynı anda yapılınca 263 saniye sürdü. Her biri tek denemedir, süre işe göre değişir.

Yalnızca Windows 11'de denendi. macOS ve Linux için kod var ama denenmedi.

## Kurulum

Claude Code'a şunu yaz:

```text
https://github.com/alacran-8/alacran-claude-gpt-gemini linkini kur
```

Sonrasında `ork` yazman gerekmez. Hangi kod işinin ork'a gideceğine Claude Code kendisi karar verir.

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

- Genel `CLAUDE.md` dosyana (`~/.claude` ya da `CLAUDE_CONFIG_DIR`) işaretli bir blok ekler. Blok, Claude Code'a çok dosyalı işlerde, yeni özelliklerde ve testlerde `ork`u kendiliğinden kullanmasını söyler. Dosyanın kalanı değişmez, ilk çalıştırmada `CLAUDE.md.ork-yedek` adıyla kopyası alınır.
- `bin` dizinini kullanıcı PATH'ine ekler. macOS ve Linux'ta bunun yerine eklenecek satırı yazar.
- `codex` ya da `agy` eksikse chatgpt.com veya antigravity.google'daki resmi kurulum betiğini çalıştırır. Claude Code'u yalnızca denetler.

`--pathsiz` PATH adımını, `--aracsiz` araç kurulumunu atlar. `python install.py --kaldir` bloğu ve PATH kaydını siler, araçlara ve çalışma geçmişine dokunmaz.

## Kullanım

Proje dizininde elle de çalıştırabilirsin:

```text
ork init
ork kontrol
ork "İçe aktarmada boş satırları atla ve test ekle"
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
- `devam` bekleyen veya başarısız çalışmayı kayıtlı aşamadan sürdürür. Başarısız çalışmada deneme hakları yenilenir ve tamamlanan görevler korunur.
- `skill` model çağırmadan adayları ve puanlarını gösterir. ork, `~/.claude` altındaki kişisel becerileri, etkin eklentileri ve eşitlenen becerileri okur. Kaynak dizini `ORK_CLAUDE_HOME` ile, dışlama kalıplarını `skills_exclude` listesiyle değiştirebilirsiniz. `--skill` tekrarlanabilir. `--skillsiz` aktarımı kapatır. Seçilen beceriler yalnızca görev ve düzeltme sırasında geçici çalışma ağacına kopyalanır.
- Çıkış kodları 0 başarı, 1 hata, 3 bekleme, 4 çakışma anlamına gelir. Kota açılınca `devam` ile sürdürün. Çakışmada önce yerel düzenlemelerinizi yedekleyin. Dosyaları başlangıç veya sonuç sürümüne getirdikten sonra `uygula` komutunu yineleyin.
- Sonuç Git indeksine eklenmez. Geri alma, sonradan düzenlenmiş dosyaları korur. Başlangıç ve sonuç sürümleri `refs/ork/<kimlik>/base` ve `refs/ork/<kimlik>/result` altında tutulur.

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

Yalnızca güvendiğiniz projelerde çalıştırın. Proje kontrolleri ve paket kurulum betikleri kullanıcı yetkilerinizle çalışır. Bağımlılık dizinleri bağlantılar üzerinden paylaşılabilir. Git'in izlediği hassas dosyalar, model günlükleri ve yerel çalışma kayıtları gizli bilgi içerebilir. Bunları paylaşmadan önce gözden geçirin.

Sınama için bu depoda `python -m unittest discover -v` çalıştırın. Testler geçici Git depoları ve sahte model komutları kullanır.

## Lisans

[MIT](LICENSE). Bağımsız bir projedir. Anthropic, OpenAI veya Google ile bağlantısı yoktur.
