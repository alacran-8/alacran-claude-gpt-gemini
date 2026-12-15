# ork

ork, bir Git projesinde isteği görevlere böler, yalıtılmış çalışma ağaçlarında yürütür ve kontrollerden sonra sonucu çalışma dizinine uygular. Windows 11, Python 3.11+ ve Git gerekir. Python paket bağımlılığı yoktur.

`bin` dizinini PATH'e ekleyin. Kullanacağınız `codex`, `agy` ve `claude` komutlarında abonelik hesabınızla oturum açın. Proje dizininde çalıştırın.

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
