# Serverga joylash (6-bosqich)

Bu qo'llanma boshlovchi uchun: server olishdan tortib backup'dan tiklashgacha.
Natija: `https://DOMENINGIZ` da login bilan himoyalangan dashboard, kechayu kunduz ishlaydigan
yangilash, Telegram bot va kunlik backup.

## Nima ishga tushadi

| Servis | Vazifasi | Tashqaridan ko'rinadimi |
|---|---|---|
| `db` | PostgreSQL 16 | yo'q |
| `migrate` | sxemani yaratadi/yangilaydi va chiqadi | yo'q |
| `api` | FastAPI | faqat Caddy orqali, login bilan (`/api/...`) |
| `worker` | rejalashtiruvchi: yangilash, ogohlantirishlar, Telegram bot, yangiliklar, ML, tungi backfill | yo'q |
| `dashboard` | Next.js | faqat Caddy orqali, login bilan |
| `caddy` | HTTPS (Let's Encrypt), login | 80, 443 |
| `backup` | har kuni `pg_dump`, 14 kun saqlaydi | yo'q |
| `ollama` | ixtiyoriy mahalliy LLM (`--profile llm`) | yo'q |

Bot, yangiliklar yig'uvchi va tahlilchi alohida konteyner emas, `worker` ichida ishlaydi. Sabab:
openinfo'ga bir vaqtda faqat bitta so'rov ketishi kerak (fair use), bitta jarayon buni kafolatlaydi.

## 1. Server tanlash

* Kamida: **2 vCPU, 4 GB RAM, 40 GB disk**, Ubuntu 24.04. Ollama ishlatsangiz 8 GB RAM.
* Variantlar: O'zbekistondagi VPS (Ahost, UZINFOCOM va boshqalar) yoki Hetzner/DigitalOcean/Contabo.
* **Avval tekshiring**: openinfo xorijiy IP'larni cheklashi mumkin. Server olgach birinchi ish:

  ```bash
  curl -s -o /dev/null -w "%{http_code}\n" "https://new-api.openinfo.uz/api/v2/iuzse/trade-results/?page_size=1"
  ```

  `200` chiqishi kerak. `000`, `403` yoki timeout bo'lsa, O'zbekistondagi VPS oling.

## 2. Domen

Domen panelida **A yozuvi** qo'shing: `bozor.sizningdomen.uz` → server IP. Tekshirish:
`nslookup bozor.sizningdomen.uz` server IP'sini ko'rsatsin. HTTPS sertifikati Caddy tomonidan
avtomatik olinadi, buning uchun 80 va 443 portlar ochiq bo'lishi kerak.

## 3. Serverni tayyorlash (bir marta)

Kompyuteringizda SSH kalit (yo'q bo'lsa): `ssh-keygen -t ed25519`, keyin `ssh-copy-id root@SERVER_IP`
(Windows'da: `type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh root@SERVER_IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"`).

Serverda:

```bash
apt update && apt -y upgrade
# Docker (rasmiy skript)
curl -fsSL https://get.docker.com | sh
# Faqat kalit bilan kirish (avval kalit bilan kira olishingizni tekshiring!)
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
systemctl restart ssh
# Firewall: faqat 22, 80, 443
apt -y install ufw fail2ban
ufw default deny incoming && ufw default allow outgoing
ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp
ufw --force enable
systemctl enable --now fail2ban
```

Eslatma: Docker o'zi ochgan portlar `ufw` ni chetlab o'tadi. Shuning uchun `docker-compose.yml` da
faqat Caddy port ochadi; `db` va `api` portlari tashqariga chiqarilmagan.

## 4. Loyihani joylash

Loyiha papkasini serverga ko'chiring (`/opt/uzma`). Git bo'lsa `git clone`, bo'lmasa Windows'dan:

```powershell
# loyiha papkasida; .venv, node_modules, data kerak emas
tar --exclude=.venv --exclude=frontend/node_modules --exclude=frontend/.next --exclude=data -czf uzma.tgz .
scp uzma.tgz root@SERVER_IP:/opt/
ssh root@SERVER_IP "mkdir -p /opt/uzma && tar -xzf /opt/uzma.tgz -C /opt/uzma"
```

## 5. `.env` ni to'ldirish

```bash
cd /opt/uzma
cp .env.example .env
openssl rand -hex 24          # -> POSTGRES_PASSWORD
docker run --rm caddy:2-alpine caddy hash-password --plaintext 'KUCHLI_PAROL'   # -> UZMA_AUTH_HASH
nano .env
chmod 600 .env
```

To'ldirish shart:

```ini
POSTGRES_PASSWORD=...          # faqat harf/raqam
UZMA_DOMAIN=bozor.sizningdomen.uz
UZMA_AUTH_USER=admin
UZMA_AUTH_HASH='$2a$14$...'    # bitta tirnoq ichida! ($ belgilari uchun)
UZMA_CONTACT=email@yoki.sayt   # openinfo fair use talabi
UZMA_TELEGRAM_BOT_TOKEN=...    # ixtiyoriy
UZMA_TELEGRAM_ALLOWED_CHAT_IDS=...
```

`.env` dagi `UZMA_DATABASE_URL=sqlite...` qatoriga tegmang: compose uni Postgres manzili bilan almashtiradi.

## 6. Mavjud ma'lumotni ko'chirish (tavsiya)

Kompyuteringizda yig'ilgan tarixni (2023-yildan beri ~2,5 mln savdo) ko'chirsangiz, server openinfo'dan
hammasini qayta yuklamaydi.

**Kompyuterda:** barcha `uzma` jarayonlarini (worker, api, backfill) to'xtating. `data\uzma.db-wal` fayli
yo'qolgan yoki 0 bayt bo'lsin. Keyin:

```powershell
.venv\Scripts\uzma copy-db --check     # "Muammo yo'q" chiqishi kerak
scp data\uzma.db root@SERVER_IP:/opt/uzma/import/uzma.db
```

**Serverda** (worker hali ishga tushmagan bo'lishi kerak, aks holda baza bo'sh bo'lmaydi):

```bash
cd /opt/uzma
docker compose build
docker compose up -d db
docker compose run --rm --user root -v /opt/uzma/import:/import migrate \
  sh -c 'uzma copy-db --from sqlite:////import/uzma.db --to "$UZMA_DATABASE_URL"'
```

(`--user root` faqat shu bir martalik buyruq uchun: SQLite import papkasiga yordamchi fayllar yozadi.)

Oxirida `Tayyor: ... qator` chiqadi. Buyruq maqsad baza bo'sh bo'lmasa ishlamaydi: ma'lumot ustiga
yozilmaydi. ML hisobotini darhol ko'rish uchun 7-qadamdan keyin: `docker compose exec worker uzma ml`.

Ko'chirmasangiz ham bo'ladi: worker har kecha 20:00–08:00 da tarixni `UZMA_HISTORY_START` dan boshlab
o'zi to'ldiradi (bir kechada `UZMA_BACKFILL_DAYS_PER_RUN` kundan). Bu bir necha hafta oladi.

## 7. Ishga tushirish

```bash
docker compose up -d --build
docker compose ps            # hammasi "running"/"healthy", migrate "exited (0)"
docker compose logs -f worker
```

Brauzerda `https://bozor.sizningdomen.uz` → login oynasi → dashboard. Sertifikat 1–2 daqiqada olinadi.
`/api/health` ham login so'raydi.

Mahalliy LLM kerak bo'lsa: `.env` da `UZMA_LLM_BACKEND=ollama`, keyin
`docker compose --profile llm up -d` va `docker compose exec ollama ollama pull qwen2.5:3b`.

## 8. Kundalik ishlar

| Nima | Buyruq |
|---|---|
| Holat | `docker compose exec worker uzma status` |
| Loglar | `docker compose logs --since 1h worker` (loglar 5×10 MB dan keyin aylanadi) |
| Excel hisobot | `docker compose exec worker uzma report`, keyin `docker compose cp worker:/app/reports ./reports` |
| Qayta ishga tushirish | `docker compose restart worker` |
| To'xtatish | `docker compose down` (ma'lumot volume'larda qoladi) |

Worker 3 marta ketma-ket yuklay olmasa yoki ma'lumot 24 soat yangilanmasa, admin Telegram'da xabar oladi.

## 9. Backup

`backup` servisi har kuni 03:00 da `/opt/uzma/backups/uzma_YYYY-MM-DD_HHMM.dump` yaratadi va 14 kundan
eskilarini o'chiradi. Darhol: `docker compose exec backup sh /backup.sh now`.

**Serverdan tashqariga nusxa** (server o'chsa backup ham yo'qolmasin). Eng oddiy usul: kompyuteringizdan
haftasiga bir marta tortib olish:

```powershell
scp "root@SERVER_IP:/opt/uzma/backups/uzma_*.dump" D:\backups\uzma\
```

Yoki S3-mos saqlash uchun serverda `rclone` sozlab, cron'ga qo'shing:
`0 4 * * * rclone copy /opt/uzma/backups remote:uzma-backups --max-age 48h`.

### Backup'dan tiklash

```bash
cd /opt/uzma
docker compose stop worker api dashboard
docker compose exec -T db dropdb -U uzma uzma
docker compose exec -T db createdb -U uzma uzma
docker compose exec -T db pg_restore -U uzma -d uzma --no-owner < backups/uzma_2026-12-20_0300.dump
docker compose up -d
```

Tiklashni oyiga bir marta sinab ko'ring: ishlamaydigan backup backup emas.

## 10. Yangilash (yangi versiya)

```bash
cd /opt/uzma
# yangi kodni oling (git pull yoki 4-qadamdagi kabi tar/scp)
docker compose up -d --build     # migrate yangi migratsiyalarni o'zi qo'llaydi
docker image prune -f
```

Yangilashdan oldin backup oling: `docker compose exec backup sh /backup.sh now`.

## 11. CI (ixtiyoriy)

`.github/workflows/ci.yml` har push'da `ruff`, `pytest`, frontend build va ikkala Docker image
build'ini tekshiradi. Avtomatik deploy uchun GitHub repo sozlamalarida `DEPLOY_HOST`, `DEPLOY_USER`,
`DEPLOY_SSH_KEY` secret'larini va `DEPLOY_ENABLED=true` o'zgaruvchisini qo'shing. Shunda `main`
branch'ga push'dan keyin serverda `git pull && docker compose up -d --build` bajariladi (serverda
loyiha `git clone` bilan olingan bo'lishi kerak).

## Muammolar

| Belgi | Sabab va yechim |
|---|---|
| `POSTGRES_PASSWORD ... yozing` | `.env` to'ldirilmagan |
| Brauzerda sertifikat xatosi | A yozuvi hali tarqalmagan yoki 80/443 yopiq: `docker compose logs caddy` |
| Login qabul qilinmaydi | `UZMA_AUTH_HASH` bitta tirnoqsiz yozilgan: `$` belgilari yo'qolgan |
| `worker` logida `ConnectError` | serverdan openinfo'ga yo'l yo'q (1-qadamdagi tekshiruv) |
| Dashboard "ma'lumot yo'q" | baza bo'sh: 6-qadam yoki tungi backfill'ni kuting |
