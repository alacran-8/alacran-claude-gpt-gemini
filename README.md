![You tell Claude what you want. Claude leads as the main architect and hands the work to Gemini, which plans and tests, and ChatGPT, which writes the code. The checked change lands in your project.](docs/cover-en.svg)

# alacran-claude-gpt-gemini

**English** | [Türkçe](#türkçe)

[![License: MIT](https://img.shields.io/badge/license-MIT-2f7d5b)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-2f5f9e)
![Windows 11](https://img.shields.io/badge/tested%20on-Windows%2011-5a6470)

You pay for Claude, ChatGPT and Gemini, but they do not work together. `ork` makes them one team, and Claude leads it. You tell Claude what you want and the rest is automatic. Claude looks at the job, decides on its own whether it needs the team, and starts `ork` itself. Claude is the main architect: it sets the direction and makes the critical decisions. Gemini plans the tasks and writes tests, ChatGPT writes the code. A Python program runs everything in between.

The project has two goals: to use the three AIs together, and to run the work between them [with Python](#why-python-sits-in-the-middle) instead of a chat.

```text
You:     Add CSV import and export screens with tests
Claude:  (decides on its own and runs)
         ork "Add CSV import and export screens with tests"
```

[Install](#install) · [Why Python](#why-python-sits-in-the-middle) · [How it works](#how-it-works) · [A real run](#a-real-run) · [Commands](#commands) · [Questions](#questions)

## Why use it

- **Claude decides and runs it automatically.** You do not type commands or say "use the team". Claude gives the team medium and large code work. It handles questions and small work itself, even across several files, because starting the team costs quota. If it is unsure, it does the work itself.
- **One lead for the whole job.** Claude decides the architecture, hands out the work and tells you the result. You talk to one model, not three.
- **Your Claude quota lasts longer.** Claude spends tokens on decisions, not on typing code or waiting. Python watches the process. Our [estimate](#estimated-saving) is about 70-90% fewer Claude tokens on a medium job.
- **Work goes on when a quota runs out.** If ChatGPT is out, Gemini takes over, and the other way round. If both are out, the run waits and you can resume it.
- **A second model checks the work.** The model that wrote most of the code does not review it, unless the other one is unavailable. The report says so when that happens.
- **Tasks run at the same time.** The plan fixes how the parts fit together first, so code and tests can be written in parallel.
- **Your files stay safe.** Models work in separate copies of the project (Git worktrees). If you edited the same files meanwhile, nothing is applied.
- **No API bill.** API key variables are removed before the tools start, so they use your subscription logins.

## Why Python sits in the middle

The three AIs could also talk to each other directly. Then every message, every wait and every "is it done yet?" would use up your subscription quota, and you would have to take a model's word that the tests pass. In `ork` the models do not chat with each other. Python gives each one its task, takes the result and starts the next step.

| | If the models talked to each other | With Python in the middle |
| --- | --- | --- |
| **Quota** | Waiting and messaging cost tokens too | Waiting, running tests and merging files cost no tokens |
| **Tests** | A model can say "tests pass" and be wrong | Python runs the tests, and work that fails them does not enter your project |
| **Rules** | Can be forgotten in a long chat | Written in code and applied the same way in every run |
| **Files** | Models can overwrite each other's work in the same file | Each task works in its own copy, and Python merges them |
| **Quota runs out** | The chat stops halfway | Python switches to the other model or waits |
| **Interrupted** | You explain again where things were | Every stage is saved on disk, and `ork devam` resumes it |

In short, AI does the work that needs thinking, and Python does the work that has exact rules. Python cannot tell whether code is good. The tests and the second model's review are there for that. If your project has no tests, that safety net is weaker.

### Estimated saving

These numbers are a rough calculation, not a measurement. They compare `ork` with Claude directing ChatGPT and Gemini itself through chat.

| Job | Estimated change in Claude tokens |
| --- | --- |
| Medium code job | About 70-90% fewer |
| Small job or question | No saving, so Claude does it without `ork` |

Claude reads the conversation again on every turn. The estimate assumes about 40,000 tokens per turn:

| Who directs the job | Claude turns | Tokens Claude reads |
| --- | --- | --- |
| Claude, through chat | 15-30 | 600,000-1,200,000 |
| `ork` | 3-4 | 120,000-160,000 |

Most of that repeated reading comes from the cache, which is cheaper, so your quota may shrink by less than the token count suggests. Do not expect a clear saving on the ChatGPT and Gemini side: planning, tests and review use their quota.

## How it works

```mermaid
flowchart TD
    A["You tell Claude what you want"] --> K(["Claude decides on its own: does this need the team?"])
    K -- No --> S["Small edit or question: Claude does it itself"]
    K -- Yes --> L["Claude sets the architecture and starts ork automatically"]
    L --> B["Gemini splits it into tasks"]
    B --> C["ChatGPT writes the code"]
    B --> D["Gemini writes tests and docs"]
    C --> E(["Do the project checks pass?"])
    D --> E
    E -- No --> F["The models fix it"]
    F --> E
    E -- Yes --> G(["Does the review find a real problem?"])
    G -- Yes --> F
    G -- No --> H["The change is in your project, not committed"]
    H --> R["Claude reads the report and tells you the result"]
    F -. Still stuck .-> I["Claude decides"]
    I -.-> F
    classDef gemini fill:#dbe8ff,stroke:#3f78c9,color:#14181d
    classDef gpt fill:#d5f2e3,stroke:#2f8a5f,color:#14181d
    classDef claude fill:#fde3d6,stroke:#c4623a,color:#14181d
    class B,D gemini
    class C gpt
    class K,S,L,I,R claude
```

| Who | Job |
| --- | --- |
| **Claude Opus 5.5, lead and main architect** | Takes your request, decides on its own whether it needs the team, sets the architecture, starts `ork` automatically, has the final say when the other two are stuck, reports to you |
| GPT-6.3 Astra (ChatGPT) | Writes and fixes the code |
| Gemini 4 Neon | Splits the work into tasks, writes tests and docs, does research |
| Python | Runs everything else: task order, checks, retries, merging |

The automatic part comes from the rule that the installer adds to Claude Code. If you type `ork` yourself in a terminal, the run starts at Gemini's plan and Claude is called only for critical decisions.

Changes of 15 lines or fewer skip the review. A run that cannot pass its checks ends as failed and is not applied.

## A real run

The request was an expense tracker with a command line, an HTML report and tests. The other two never got stuck, so ork did not have to call Claude during the run.

![Timeline of the run: Gemini plans for 37 seconds, three tasks run at the same time for about 102 seconds, ChatGPT reviews and fixes, the result is applied after 263 seconds. Claude was not called.](docs/timeline-en.svg)

The first review found problems, ChatGPT fixed them, and the second review passed. All 18 tests passed at the end. ChatGPT did the review because Gemini had written most of the lines in this run.

The same request took 530 seconds when the tasks ran one after another. That is one run each, so expect different numbers.

<details>
<summary>The report that ork printed (in Turkish, shortened)</summary>

```text
Durum: basarili (3c529fb4d727, Bitti)
Yapılanlar: SQLite veritabanı ve CLI komutlarını geliştir, Mobil uyumlu tek dosyalık HTML rapor üreticisini oluştur, Birim ve CLI testlerini unittest ile yaz
Modeller (çağrı, giriş/önbellek/çıkış): astra: 5, 600995/477694/8762, neon: 2, 57139/108166/20144
Testler: geçti
Kalan sorunlar: yok
```

It lists the status, the finished tasks, the calls and tokens per model, the test result and the open problems.

</details>

## Install

Tell Claude Code:

```text
Install https://github.com/alacran-8/alacran-claude-gpt-gemini
```

After that you do not type `ork` yourself. Claude Code decides when a coding request should go through it. Small edits and questions stay in Claude Code.

You need Windows 11, Python 3.11+, Git, [Claude Code](https://claude.com/claude-code), and your own Claude, ChatGPT and Google subscriptions. There are no Python packages to install.

### Steps for the assistant (or by hand)

1. Clone into a permanent folder in the user's home directory, not a temporary one. The installed rule points to this folder.

   ```text
   git clone https://github.com/alacran-8/alacran-claude-gpt-gemini
   ```

2. Tell the user what the installer changes (listed below). Then run it in the clone and report any missing tools it prints:

   ```text
   python install.py
   ```

3. Ask the user to open a new terminal and sign in with their own accounts: `codex login`, `agy`, `claude`. Do not handle their passwords or codes.
4. Run `ork kontrol` in a new terminal and fix what it reports.
5. Ask the user to start a new Claude Code session, so that it reads the new rule.

### What the installer changes

- It adds a marked block to your global `CLAUDE.md` (`~/.claude`, or `CLAUDE_CONFIG_DIR`). The block tells Claude Code to use `ork` on its own for medium and large code work only. The rest of the file stays as it is, and the first run saves a copy as `CLAUDE.md.ork-yedek`.
- It adds the `bin` folder to your user PATH. On macOS and Linux it prints the line to add instead.
- If `codex` or `agy` is missing, it runs the official install script from chatgpt.com or antigravity.google. Claude Code is only checked.

`--pathsiz` skips the PATH change and `--aracsiz` skips the tool installs. `python install.py --kaldir` removes the block and the PATH entry. It keeps the CLIs and your run history.

## Commands

| Command | Meaning |
| --- | --- |
| `ork "request"` | Plan, write, test, review, apply |
| `ork durum` | Status |
| `ork rapor [id]` | Report of a run |
| `ork devam [id]` | Resume a waiting or failed run |
| `ork uygula <id>` | Apply a run that stopped on a conflict |
| `ork geri-al <id>` | Undo an applied run |
| `ork kontrol [--canli]` | Check the setup. `--canli` sends each model a short real request |

Commands and messages are in Turkish. You can write requests in any language the models understand.

Exit codes: 0 success, 1 failure, 3 waiting for quota, 4 conflict. All options and settings are in the [Turkish section](#ayarlar-ve-güvenlik), the design is in [SPEC.md](SPEC.md).

## Questions

**Do I have to say when to use it?** No. Claude decides for each request and starts `ork` automatically when the job needs it. You can still say "use ork for this" or "do not use ork".

**Does it cost extra?** No API is used. Runs count against the limits of the subscriptions you already have.

**Where does my code go?** To the model providers you use. ork keeps untracked files such as `.env` and `*.pem` out, but files tracked by Git are included.

**Does it commit or push?** No. The change is left uncommitted in your project so that you can look at it first.

**What if I do not like the result?** `ork geri-al <id>` undoes the run. Files you edited afterwards are kept.

**Can I use other models?** Yes. Names are set in `ork/config.py` and can be changed in `ork.json`. Your plan must give access to them.

**Does it run on macOS or Linux?** There is code for both, but it has only been tested on Windows 11.

**Is it safe in any project?** Use it only in projects you trust. Project checks and package install scripts run with your user rights.

## Development

```text
python -m unittest discover -v
```

The tests use fake model commands and spend no quota.

## License

[MIT](LICENSE). This is an independent project, not affiliated with Anthropic, OpenAI or Google.

---

# Türkçe

[English](#alacran-claude-gpt-gemini) | **Türkçe**

![Ne istediğini Claude'a söylersin. Claude ana mimar olarak işi yönetir, planı ve testleri Gemini'ye, kodu ChatGPT'ye yaptırır. Kontrol edilmiş değişiklik projene uygulanır.](docs/cover-tr.svg)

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
- `devam` bekleyen veya başarısız çalışmayı kayıtlı aşamadan sürdürür. Başarısız çalışmada deneme hakları yenilenir ve tamamlanan görevler korunur.
- `skill` model çağırmadan adayları ve puanlarını gösterir. ork, `~/.claude` altındaki kişisel becerileri, etkin eklentileri ve eşitlenen becerileri okur. Kaynak dizini `ORK_CLAUDE_HOME` ile, dışlama kalıplarını `skills_exclude` listesiyle değiştirebilirsin. `--skill` tekrarlanabilir. `--skillsiz` aktarımı kapatır. Seçilen beceriler yalnızca görev ve düzeltme sırasında geçici çalışma ağacına kopyalanır.
- Çıkış kodları 0 başarı, 1 hata, 3 bekleme, 4 çakışma anlamına gelir. Kota açılınca `devam` ile sürdür. Çakışmada önce yerel düzenlemelerini yedekle. Dosyaları başlangıç veya sonuç sürümüne getirdikten sonra `uygula` komutunu yinele.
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

Yalnızca güvendiğin projelerde çalıştır. Proje kontrolleri ve paket kurulum betikleri kullanıcı yetkilerinle çalışır. Bağımlılık dizinleri bağlantılar üzerinden paylaşılabilir. Git'in izlediği hassas dosyalar, model günlükleri ve yerel çalışma kayıtları gizli bilgi içerebilir. Bunları paylaşmadan önce gözden geçir.

## Sorular

**Ne zaman çalışacağını ben mi söylerim?** Hayır. Her istekte Claude kendisi karar verir ve gerekirse `ork`u otomatik başlatır. İstersen "bunu ork ile yap" ya da "ork kullanma" diyebilirsin.

**Ek ücret çıkar mı?** API kullanılmaz. Çalışmalar, zaten ödediğin aboneliklerin kotasından düşer.

**Kodum nereye gider?** Kullandığın modellerin sağlayıcılarına. ork, Git'in izlemediği `.env` ve `*.pem` gibi dosyaları dışarıda tutar ama Git'in izlediği dosyalar gönderilir.

**Commit ya da push yapar mı?** Hayır. Önce bakabilmen için değişiklik projende commit edilmemiş halde kalır.

**Sonucu beğenmezsem?** `ork geri-al <kimlik>` çalışmayı geri alır. Sonradan değiştirdiğin dosyalar korunur.

**Başka model kullanabilir miyim?** Evet. Adlar `ork/config.py` içindedir, `ork.json` ile değiştirilir. Aboneliğin o modele erişebilmelidir.

**macOS ya da Linux'ta çalışır mı?** İkisi için de kod var ama yalnızca Windows 11'de denendi.

## Geliştirme

```text
python -m unittest discover -v
```

Testler geçici Git depoları ve sahte model komutları kullanır, kota harcamaz.

## Lisans

[MIT](LICENSE). Bağımsız bir projedir. Anthropic, OpenAI veya Google ile bağlantısı yoktur.
