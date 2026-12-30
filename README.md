# UZ Market Analyzer

[![CI](https://github.com/codingboyuz/uz-market-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/codingboyuz/uz-market-analyzer/actions/workflows/ci.yml)

O'zbekiston fond bozori (Toshkent Respublika fond birjasi) uchun tahlil platformasi.
Ma'lumotlar **openinfo.uz** ochiq API'sidan olinadi.

> ⚠️ Bu platforma faqat ma'lumot va o'rganish uchun. Investitsiya maslahati emas. Aksiyalar narxi
> tushishi mumkin va siz pulingizning bir qismini yoki hammasini yo'qotishingiz mumkin.
> Ma'lumotlar manbasi: openinfo.uz. Qaror qabul qilishdan oldin litsenziyalangan broker yoki
> maslahatchi bilan maslahatlashing.

Holat: **6 bosqichning kodi yozilgan**: ma'lumot yig'ish, fundamental tahlil, dashboard, Telegram ogohlantirishlari,
yangiliklar agenti, ML tajriba va Docker orqali joylash ([docs/DEPLOY.md](docs/DEPLOY.md)).

## O'rnatish (Windows, PowerShell)

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env      # kerak bo'lsa UZMA_CONTACT ni to'ldiring
.venv\Scripts\uzma init-db
```

Linux/macOS: `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" && cp .env.example .env`.

Default baza: `data/uzma.db` (SQLite). Serverda PostgreSQL ishlatish uchun `.env` faylida
`UZMA_DATABASE_URL=postgresql+psycopg://...` ni yozing va `pip install -e ".[postgres]"` ni bajaring.

## Buyruqlar

| Buyruq | Nima qiladi |
|---|---|
| `uzma init-db` | Bazani yaratadi yoki yangi migratsiyalarni qo'llaydi. |
| `uzma backfill --from 2023-01-01` | Tarixiy savdolarni kunma-kun yuklaydi (kechagi kungacha). **Faqat Toshkent vaqti bilan 20:00–08:00 oralig'ida ishlaydi** (fair use). Oyna tugasa to'xtaydi; keyingi kecha qayta ishga tushirsangiz, to'xtagan joyidan davom etadi. 7 kundan qisqa oraliq istalgan vaqtda yuklanadi. |
| `uzma update` | Oxirgi 3 kunni va hali yakuniy yuklanmagan kunlarni qayta o'qiydi, qog'ozlar ro'yxatini (stock-screener) va Markaziy bank valyuta kurslarini yangilaydi. Savdo kunlari kun davomida bir necha marta ishga tushirish mumkin. |
| `uzma top -n 20` | Eng likvid aksiyalarni terminalda ko'rsatadi. |
| `uzma report` | `reports/market_YYYY-MM-DD.xlsx` hisobotini yaratadi: TOP-20, barcha aksiyalar, izohlar varag'i. `--date` bilan o'tgan sanaga. |
| `uzma status` | Yuklashlar holati va oxirgi xatolar. |
| `uzma rebuild-bars` | Kunlik narx/hajm jadvalini bazadagi savdolardan qayta quradi (API'ga murojaat qilmaydi). Hisoblash qoidasi o'zgarganda ishlatiladi. |
| `uzma api` | Dashboard uchun FastAPI serveri (127.0.0.1:8000). |
| `uzma fundamentals [--no-facts]` | Yillik hisobotlar, dividendlar, muhim faktlar, aksiyalar soni (birinchi marta ~280 so'rov, ~5 daqiqa; keyin faqat yangi hisobotlar). Haftasiga 1 marta yetarli. |
| `uzma screen -f "dy>10%" -f "liq>50000000"` | Filtrlar bo'yicha saralash. Qisqa nomlar: `dy` dividend daromadliligi, `pe`, `pb`, `roe`, `de` qarz/kapital, `liq` kunlik savdo (so'm), `share` savdo kunlari ulushi, `growth` foyda o'sishi, `cap` kapitalizatsiya. Foizlar `%` bilan yoki ulushda (0.1). API: `/api/screener?f=dy>10%`. |
| `uzma fx-history [--from 2023-01-01]` | Markaziy bank dollar kursi tarixi (haftalik, 1 so'rov/s; bazada borlari qayta so'ralmaydi). ML feature uchun. |
| `uzma ml [--horizons 5 20]` | ML tajriba (5-bosqich): walk-forward, baseline'lar, hisobot `data/ml/report.json`. ~10–60 s. |
| `uzma copy-db --to URL [--from URL]` | Bazani to'liq ko'chirish (masalan, lokal SQLite → serverdagi PostgreSQL). Avval ustun uzunliklarini tekshiradi, maqsad bo'sh bo'lmasa ishlamaydi, oxirida qatorlar sonini solishtiradi. `--check`: faqat tekshirish. |

Birinchi ishga tushirish tartibi: `init-db` → `backfill --from 2023-01-01` (bir necha kecha
davom etishi mumkin: 2023-yildan beri ~2,5 mln savdo, ~25 000 so'rov) → `update` → `report`.

## Veb-dashboard (Next.js)

Ikki qismdan iborat: **FastAPI** (`uzma api`) bazadan o'qiydi, **Next.js** (`frontend/`) ko'rsatadi.
Brauzer openinfo.uz ga to'g'ridan-to'g'ri murojaat qilmaydi.

```powershell
.venv\Scripts\uzma api                 # 1-terminal: http://127.0.0.1:8000
cd frontend; npm install; npm run dev  # 2-terminal: http://localhost:3000
```

Backend boshqa manzilda bo'lsa: `UZMA_API_URL=http://...` (frontend muhit o'zgaruvchisi).

Sahifalar:
* **Bozor**: kunlik savdo hajmi grafigi, kunning o'sgan va tushgan aksiyalari, TOP-20 likvid.
* **Aksiyalar**: qidiruv va tartiblash bilan to'liq jadval.
* **Kuzatuv**: kuzatuv ro'yxati. Telegram bot bilan umumiy (admin chat): shu yerda qo'shilgan aksiyalar bo'yicha ogohlantirishlar Telegram'ga ham keladi. Aksiya sahifasidagi "Kuzatish" tugmasi ham shu ro'yxatga qo'shadi.
* **Aksiya sahifasi**: narx grafigi (SMA 20/50) va undagi hodisa belgilari (muhim faktlar, dividend e'lonlari, muhimligi ≥4 yangiliklar; savdo bo'lmagan kunga tushsa keyingi savdo kunida), hajm, ko'rsatkichlar, bashorat oralig'i.
* **Tavsiyalar (tajriba)**: oxirgi 30 kunda bir tekis o'sayotgan likvid aksiyalar (chiziqli trend × R²),
  nisbiy kuch (1/3/6 oy), har biri uchun 20 kunlik bashorat grafigi va **shu modelning shu aksiyadagi o'tmishdagi
  aniqligi**. Avval usullarning o'zi tekshiriladi: bashorat yo'nalishi "doim oshadi" bilan solishtiriladi,
  80% oraliq haqiqatda necha foiz to'g'ri chiqqani, "o'tgan oy g'oliblari keyingi oyda" (komissiya bilan,
  2x komissiya stress-testi, median, yillar kesimi, kamida 24 oy). Bozor kengligi grafigi ham bor. Bu "sotib oling"
  ro'yxati emas: usul ishonchli bo'lmasa, shu yozib qo'yiladi.
* **Reyting va bashorat**: ochiq formula bo'yicha ball (likvidlik 35%, trend 25%,
  barqarorlik 20%, tushishga chidamlilik 20%) va har bir likvid aksiya uchun 20 savdo kunlik
  model oralig'i. **Bu tavsiya emas.**
* **Yangiliklar**, **Belgilash**: yangiliklar agenti (4.5-bosqich).
* **ML tajriba**: walk-forward natijalari, baseline'lar bilan solishtirish, kapital grafigi (5-bosqich).
  Feature'lar orasida yangiliklar ham bor: 7 kunlik soni, 30 kunlik eng yuqori muhimligi va o'rtacha ta'siri (faqat t kuni 17:00 gacha chiqqanlar; rasmiy faktlar alohida `facts_30` da). Yangiliklar yig'ila boshlagan sanadan 30 kun o'tguncha bu belgilar "noma'lum" deb olinadi.
* **O'rganish**: atamalar lug'ati. **Holat**: yuklashlar va xatolar.

### Bashorat qanday ishlaydi (tajriba)

Oxirgi yildagi savdo kunlari log-daromadlaridan lognormal model tuziladi. O'rtacha o'sish
0 ga qarab qisqartiriladi, chunki o'tgan o'sish takrorlanishi shart emas. Natija: 80% oraliq
(10–90 kvantil) va o'sish ehtimoli. Halollik uchun shu usul o'tmishda keyingi 20 kun
yo'nalishini necha foiz to'g'ri topgani ham ko'rsatiladi. Natija ~50% bo'lsa, model
tasodifiy taxmindan yaxshi emas. 60 tadan kam kuzatuv yoki past likvidlikda natija
"ishonchsiz" deb belgilanadi. Yangiliklar, hisobotlar va dividendlar hisobga olinmaydi.

## Ma'lumot qanday yig'iladi

* Manba: `https://new-api.openinfo.uz/api/v2/iuzse/trade-results/` (har bir savdo).
* Fair use: daqiqasiga ≤ 60 so'rov, bir vaqtda faqat 1 ta so'rov, 429 bo'lsa `Retry-After`ga
  amal qilinadi, xatolarda exponential backoff + jitter. `User-Agent`da `.env`dagi kontakt.
* Har bir kun to'liq o'qilgandan keyingina (API `count` bilan solishtiriladi) bazaga yoziladi:
  qayta ishga tushirish dublikat yaratmaydi.
* Kunlik narxlar (OHLC) va likvidlik faqat **asosiy savdo rejimi `G1`** (ochiq buyurtmalar
  kitobi) savdolaridan hisoblanadi. `NC`, `T1` kabi kelishilgan (blok) bitimlar `trades`
  jadvalida saqlanadi, lekin narx va likvidlikka kirmaydi. Misol: 2026-12-14 da UZNG bo'yicha
  bitta 1,09 trln so'mlik NC bitim bo'lgan; 2026-12-15 da GRBK bozorda 3 500–4 000 so'm
  turganda NC'da 100 so'mdan bitim bo'lgan.
* Kunlik narxlar (OHLC) savdolardan hisoblanadi. Savdo bo'lmagan kunlar **narx bilan
  to'ldirilmaydi**: `daily_bars.traded = false` deb belgilanadi.
* Vaqtlar bazada UTC, sanalar Toshkent bo'yicha. Pul summalari `Decimal`.

## Ko'rsatkichlar (qisqa)

* **O'zgarish**: 1 kun (oldingi *savdo* kuniga nisbatan), 1 hafta, 1 oy, 1 yil.
* **Likvidlik**: oxirgi 30 savdo sessiyasidagi o'rtacha kunlik savdo hajmi (so'm), savdo
  bo'lgan kunlar ulushi va savdolar soni.
* **Volatillik**: faqat savdo bo'lgan kunlar bo'yicha yillik standart chetlanish; 60 tadan kam
  kuzatuv bo'lsa "ishonchsiz".
* **Maksimal tushish** (1 yil), **SMA 20/50/200**, **RSI 14**: faqat ma'lumot uchun.

Batafsil izohlar Excel hisobotining "Izohlar" varag'ida.

## Fundamental ko'rsatkichlar (2-bosqich)

Manba endpointlar (hammasi tekshirilgan, 2026-12-15): `organizations/market-screener/` (ISIN → tashkilot,
openinfo market_cap/TTM foyda), `organizations/organizations/`, `reports/main/?organization_id=` +
`reports/{jsc|bank}/annual/{id}/` (yillik NSBU hisobotlari), `disclosure/dividend-calendar/`, `disclosure/facts/`.

* **Hisobot summalari ming so'mda** keladi — bazada so'mga o'girilgan (x1000). Tekshiruv: aktiv = kapital + majburiyatlar.
* AJ shakli `tnum` qator kodlari bo'yicha o'qiladi (tushum 010, sof foyda 270, aktiv 400, kapital 480,
  majburiyatlar 770); bank shakli sarlavha raqamlari bo'yicha ("14. Итого активов", "30. Итого собственного
  капитала", "11. Чистая прибыль"). Bank "tushumi" = foizli + foizsiz daromadlar. Sug'urta shakli hali qo'llanmaydi.
* **openinfo `market_cap` kompaniya bo'yicha** (oddiy va imtiyozli qatorlarda bir xil, ≈ oddiy aksiya narxi × jami
  aksiyalar). Shuning uchun jami aksiyalar soni faqat oddiy aksiya qatoridan tiklanadi, kapitalizatsiya = jami aksiyalar ×
  bizdagi oddiy aksiya oxirgi narxi. Oddiy aksiyasi savdo qilinmagan kompaniyada (masalan AGMK) P/E va P/B ko'rsatilmaydi.
* P/E: TTM foyda (openinfo, oxirgi 4 chorak), bo'lmasa oxirgi yillik sof foyda. Zarar bo'lsa P/E yo'q.
* Dividend daromadliligi: oxirgi 365 kunda to'lovi boshlangan dividendlar (aksiya turiga mos summa) / oxirgi narx.
* Makro (qo'lda, `.env`): `UZMA_CBU_POLICY_RATE=0.14` (MB asosiy stavkasi, 2025-yil martidan 14%;
  keyingi qaror 2026-12-16 — o'zgarsa yangilang), `UZMA_INFLATION_RATE`, ixtiyoriy `UZMA_BANK_DEPOSIT_RATE`.
* **Ma'lumot sifati belgilari** (`fund_flags`): hisobot 1,5 yildan eski, kapitalizatsiya tekshirilmagan,
  P/B > 30 yoki |ROE| > 100% (hisobot birligi/kapital xatosi bo'lishi mumkin), P/E > 200. Qiymatlar yashirilmaydi, belgilanadi.

## Telegram ogohlantirishlari (4-bosqich)

**Sozlash (bir marta):**
1. Telegram'da @BotFather → `/newbot` → tokenni `.env` dagi `UZMA_TELEGRAM_BOT_TOKEN=` ga yozing (gitga tushmaydi).
2. `uzma bot` ni ishga tushiring va botga `/start` yozing. Logda `Ruxsatsiz chat: chat_id=...` chiqadi —
   shu raqamni `UZMA_TELEGRAM_ALLOWED_CHAT_IDS=` ga yozing va botni qayta ishga tushiring.
   Bot ruxsat etilmagan chatlarga umuman javob bermaydi.
3. Doimiy ishlatish: `uzma worker --with-bot` (rejalashtiruvchi + bot bitta jarayonda).

| Buyruq (botda) | Nima qiladi |
|---|---|
| `/watch HMKB UZTL`, `/unwatch HMKB`, `/list` | Kuzatuv ro'yxati. Kuzatuvdagi kompaniyalarning **yangi muhim faktlari va dividend e'lonlari** avtomatik keladi |
| `/above HMKB 120`, `/below HMKB 100` | Narx darajani **kesib o'tganda** (oldingi savdo kuni narigi tomonda edi) — har kuni takrorlanmaydi |
| `/move HMKB 5` yoki `/move 5` | Kunlik o'zgarish ±5% dan oshsa (ticker'siz — butun kuzatuv ro'yxatiga) |
| `/volume HMKB 3` yoki `/volume 3` | Bugungi hajm oldingi 30 sessiya o'rtachasidan 3 barobar ko'p bo'lsa |
| `/rules`, `/del 3` | Qoidalar ro'yxati / o'chirish |
| `/stock HMKB`, `/summary` | Qisqa ko'rsatkichlar / bugungi hisobot |

Har bir voqea bir chatga **bir marta** yuboriladi (`alerts_log`). Yuborish xato bo'lsa, keyingi tekshiruvda qayta uriniladi.
Narx qoidalari faqat qog'oz shu sessiyada savdo qilingan bo'lsa ishlaydi.

**Rejalashtiruvchi** (`uzma worker`, Toshkent vaqti, barcha ishlar bitta oqimda → openinfo'ga bir vaqtda 1 so'rov):

| Qachon | Nima |
|---|---|
| du–ju 10:00–16:59, har 15 daq. | Bugungi savdolar + yangi faktlar/dividendlar (1–2 so'rov) + ogohlantirishlar |
| har kuni 08–09 va 17–22, har 30 daq. | Yangi faktlar/dividendlar + ogohlantirishlar |
| du–ju 17:15 | To'liq yangilash + kunlik hisobot (faqat savdo bo'lgan kunlarda) |
| har kuni 21:00 | To'liq yangilash |
| yakshanba 22:00 | Fundamental ma'lumotlar |

**Admin xabarlari** (`UZMA_TELEGRAM_ADMIN_CHAT_ID`, bo'sh bo'lsa birinchi ruxsat etilgan chat):
savdolarni yuklash ketma-ket 3 marta xato bo'lsa yoki ma'lumot 24 soatdan beri yangilanmagan bo'lsa.

**Tokensiz sinash:** `uzma alerts --dry-run`, `uzma summary --dry-run`, `uzma bot --chat 1 --simulate "/stock HMKB"`
(PowerShell'da; Git Bash `/stock` ni fayl yo'liga aylantirib yuboradi). Token loglarda `bot***` bo'lib yashiriladi.

## Yangiliklar agenti (4.5-bosqich)

Tashqi AI'siz ishlaydi (`UZMA_LLM_BACKEND=none` default). Oqim: yig'ish → normallashtirish
(translit, til) → takrorlar (hash + matn o'xshashligi ≥0,9, 48 soat) → qoidalar (46 fakt turi,
kalit so'zlar) → kompaniyaga bog'lash (lug'at → tiker → rapidfuzz ≥90) → ML (o'qitilgan bo'lsa) →
ixtiyoriy LLM → saqlash. Har maydon qaysi qatlamdan kelgani `sources` da yoziladi.

**Manbalar** (`uzma news sources`): openinfo faktlari (savdo kunlari 09–18 da har daqiqa, boshqa
vaqtda 10 daq), UZSE yangiliklari va press-relizlari (openinfo API, 5 daq), Kursiv, Spot, Gazeta
(ru/o'z), Daryo, UzDaily (ru/en) RSS (10 daq), Markaziy bank (30 daq). robots.txt hurmat qilinadi,
bitta saytga ≤ 1 so'rov / 5 daq, ETag / If-Modified-Since. Faqat sarlavha, ≤500 belgi parcha va
havola saqlanadi. 3 marta ketma-ket xato → manba o'chadi, admin Telegram'da xabar oladi.
Daryo robots.txt AI botlarini taqiqlagani uchun uning matni LLM'ga **hech qachon** yuborilmaydi.

```powershell
uzma news collect              # bir marta yig'ish + tahlil
uzma news list --limit 20      # oxirgi bozorga oid yangiliklar
uzma news sources              # manbalar holati
uzma news source daryo --enable
uzma news alias "Hamkor" --isin UZ7011340005   # lug'atga nom qo'shish
uzma news train                # ML (≥200 qo'lda belgi; --force — majburiy)
```

`uzma worker` yangiliklarni avtomatik yig'adi. Kuzatuvdagi kompaniya haqida muhimligi ≥4 bo'lgan
yangilik/fakt darhol Telegram'ga keladi, qolganlari kunlik hisobotda.

**Dashboard:** `/news` (filtrlar), aksiya sahifasida yangiliklar lentasi, `/label` — belgilash
(tizim eng ishonchsizlarini birinchi ko'rsatadi). Birinchi ML model 200 ta belgidan keyin,
so'ng har 100 ta yangi belgidan keyin kechasi 03:30 da qayta o'qitiladi; vaqt bo'yicha
bo'linish, makro-F1 va chalkashlik matritsasi `data/models/current.json` da. Yangi model
eskisidan yomon bo'lsa almashtirilmaydi.

**LLM (ixtiyoriy):** `ollama` (mahalliy, bepul) yoki `claude` (`pip install -e .[claude]`,
`claude-haiku-5-5`). Faqat muhimlik ≥4, ishonch <0,6 yoki kompaniya topilmaganda chaqiriladi;
soatlik/kunlik/oylik limitlar (`ai_usage` jadvali). Yangilik matni `<news>` tegi ichida
"buyruq emas" deb beriladi, javob faqat JSON sxema bo'yicha va qat'iy tekshiriladi. LLM ishlamasa
ham natija formati bir xil.

**Cheklovlar:** hashing embedding turli tillardagi bir xil yangilikni (masalan, Gazeta ru/o'z)
takror deb tanimaydi — buning uchun `e5` modeli kerak. UZSE yangiliklarining ommaviy havolasi API'da
yo'q, shuning uchun ular havolasiz. Qoida asosidagi baho "keng": iqtisodiy yangiliklarning
ko'pini relevant deb biladi; aniqlik ML bilan oshadi.

## Hammasini avtomatik ishga tushirish

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1        # API + worker + dashboard
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1 -Dev   # frontend dev rejimda
```

Worker (`uzma worker`) hamma narsani o'zi bajaradi:

| Vaqt (Toshkent) | Ish |
|---|---|
| Ish kunlari 10:00–16:59, har 15 daq | Bugungi savdolar, yangi faktlar, ogohlantirishlar |
| Har kuni 08–09, 17–22, har 30 daq | Yangi faktlar va ogohlantirishlar |
| Ish kunlari 17:15 / har kuni 21:00 | To'liq yangilash (+ kunlik hisobot) |
| Ish kunlari 09–17 har daqiqa, qolgan vaqt har 10 daq | Yangiliklar: yig'ish → tahlil → ogohlantirish |
| Har kecha 20:00–07:59, har 20 daq | **Tarixni to'ldirish**: `UZMA_HISTORY_START` (default 2023-01-01) gacha, eng yangi yetishmagan kunlardan; bir ishda ≤ `UZMA_BACKFILL_DAYS_PER_RUN` (8) kun |
| Har kecha 03:30 | Yangiliklar ML modelini qayta o'qitish (yetarli belgi bo'lsa) |
| Shanba 08:30 | Dollar kursi tarixi + **ML tajriba** |
| Yakshanba 22:00 | Fundamental ma'lumotlar |

Barcha ishlar bitta oqimda ketma-ket — openinfo'ga bir vaqtda faqat bitta so'rov.

## ML tajriba (5-bosqich)

Savol: o'tmish ma'lumotidan keyingi 5 yoki 20 savdo kunida aksiya narxi oshishini oddiy
usullardan yaxshiroq bashorat qilish mumkinmi? Dashboard: **ML tajriba** sahifasi.

* **Aksiyalar:** har kuni faqat o'tmishdan hisoblangan likvidlik filtri — oxirgi 250 sessiyaning
  ≥60% ida savdo bo'lganlar (kelajakda likvid bo'lib qolganlarni oldindan tanlash yo'q).
* **Feature'lar:** 1/5/20/60 kunlik daromad, volatillik, savdo kunlari ulushi, hajm o'zgarishi,
  RSI, SMA'dan og'ish, bozor (median) daromadi, hafta kuni/oy, dollar kursi o'zgarishi,
  faktlar soni (30 kun), dividend e'loni (90 kun), e'lon qilingan dividend daromadliligi.
  Fakt t kuni 17:00 dan keyin e'lon qilingan bo'lsa — ertangi kun feature'i. Faktlar/dividendlar
  qamrovi boshlanishidan oldin qiymat "noma'lum" (NaN), 0 emas.
* **Maqsad:** signal t kuni yopilishda, kirish t+1 yopilishda (o'sha kuni savdo bo'lmasa — bitim
  yo'q), chiqish t+1+h da. Savdo bo'lmagan kunlar narxi "o'zgarmadi" deb to'ldirilmaydi.
* **Walk-forward:** har oy model (logistik regressiya va gradient boosting) faqat o'tmish bilan
  qayta o'qitiladi; o'qitish namunasining natijasi test oyi boshlanishidan oldin to'liq ma'lum
  bo'lishi shart (embargo).
* **Baseline'lar:** hammasini teng ulushda ushlab turish, tasodifiy tanlov (50 simulyatsiya),
  "oxirgi o'zgarish takrorlanadi" (momentum).
* **Strategiya:** har h kunda model ehtimoli eng yuqori 20% aksiya, teng ulushda. Komissiya bir
  tomonga `UZMA_ML_COMMISSION_PCT` (0,3%), aylanma bo'yicha. Slippage hisobga olinmagan.
* **Metrikalar:** aniqlik, ROC-AUC, Brier, oylar bo'yicha ROC-AUC, jami/yillik natija, max
  drawdown; 20 kunlik ufqda volatillik bashorati (baseline: o'tgan volatillik).
* **Hukm:** model faqat (a) ≥6 test oyi, (b) ROC-AUC baseline'dan ≥0,02 yuqori, (c) oylarning
  ≥60% ida momentumdan yaxshi, (d) komissiyadan keyin "hammasini ushlab turish"dan va tasodifiy
  portfellar medianidan yaxshi bo'lsa "foydali" deyiladi. Aks holda hisobotda sabablari yoziladi
  va **bashoratlar ko'rsatilmaydi**. Natija hech qachon "sotib oling" ko'rinishida emas.
* **Testlar** (`tests/test_ml.py`): look-ahead yo'qligi (kesilgan va to'liq ma'lumotda
  feature'lar bir xil), embargo, komissiya/aylanma, sof shovqinda "foydali" deyilmasligi,
  yashirin signal topilishi.

## Testlar

```powershell
.venv\Scripts\python -m pytest     # internetsiz ishlaydi (tests/fixtures)
.venv\Scripts\ruff check src tests
```

## API haqida ma'lum muammolar

* `iuzse/conclusions/` ISIN filtrini e'tiborsiz qoldirib, aralash qog'ozlar ma'lumotini qaytaradi
  (2026-12-15 da tekshirildi). Shu sababli kunlik ma'lumotlar savdolardan hisoblanadi.
* `page_size` 100 dan katta bo'lsa ham API 100 tadan qaytaradi.
* `trade-results/` sahifalashi bir xil vaqtli savdolarda barqaror emas: kun bo'yicha yig'indi
  `count` dan 1 ta ko'p chiqishi kuzatildi (2026-12-01: 7779/7780). `ordering` parametri
  e'tiborsiz qoldiriladi. ≤0,1% (kamida 2 ta) farq ogohlantirish bilan qabul qilinadi
  (`ingest_runs.error` ga yoziladi), kattaroq farq xato hisoblanadi.
* API javobi sekin (~2 s/so'rov), shuning uchun 2023-yildan to'liq backfill ~12–14 soat oladi,
  ya'ni 2 kecha.
* Bir kunning ko'p savdolari bir xil vaqt, narx va miqdor bilan keladi, shuning uchun
  `dup_idx` maydoni qo'shilgan.

## Serverga joylash (6-bosqich)

Docker compose: PostgreSQL 16, FastAPI, Next.js dashboard, worker (bot + yangiliklar + rejalashtiruvchi),
Caddy (HTTPS + login), kunlik backup, ixtiyoriy Ollama. Qadam-baqadam qo'llanma (server tanlash, domen,
xavfsizlik, ma'lumotni ko'chirish, backup'dan tiklash, yangilash): **[docs/DEPLOY.md](docs/DEPLOY.md)**.

```bash
cp .env.example .env   # POSTGRES_PASSWORD, UZMA_DOMAIN, UZMA_AUTH_USER, UZMA_AUTH_HASH
docker compose up -d --build
```

