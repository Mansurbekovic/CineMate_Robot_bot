# 🎬 CineMate_Robot — O'rnatish Yo'riqnomasi

## ⚡ Tezkor boshlash

### 1. API kalitlarini oling

**Telegram Bot Token:**
1. `@BotFather` ga yozing → `/newbot`
2. Token: `1234567890:AAF...` ko'rinishda

**TMDB API (BEPUL):**
1. https://www.themoviedb.org → ro'yxatdan o'ting
2. Settings → API → Create → Developer → API Key (v3) oling

---

### 2. Lokal o'rnatish

```bash
git clone https://github.com/YOUR_USERNAME/CineMate_Robot.git
cd CineMate_Robot

# .env fayl yarating
cp config/.env.example config/.env
nano config/.env   # tokenlarni yozing

# O'rnating va ishga tushiring
pip install -r requirements.txt
python src/bot.py
```

---

### 3. Render'ga deploy (MUHIM!)

#### A) GitHub'ga push qiling:
```bash
git init
git add .
git commit -m "CineMate Bot"
git remote add origin https://github.com/YOUR/REPO.git
git push -u origin main
```

#### B) Render.com sozlamalari:
1. https://render.com → **New** → **Web Service**
2. GitHub repo'ni ulang
3. Sozlamalar:
   - **Environment**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python bot.py`

#### C) ⚠️ Environment Variables — ENG MUHIM QADAM!
Render Dashboard → **Environment** bo'limiga quyidagilarni kiriting:

| Key | Value |
|-----|-------|
| `BOT_TOKEN` | BotFather'dan olingan token |
| `TMDB_API_KEY` | TMDB'dan olingan key |
| `WEBHOOK_URL` | `https://YOUR-APP.onrender.com` |
| `WEBHOOK_SECRET` | Istalgan 32 belgili maxfiy so'z |

> **Agar bu o'zgaruvchilar kiritilmasa — bot ishlamaydi! ("Exited with status 3" xatosi)**

#### D) Deploy tugagach:
- Render Logs'da `CineMate Robot v2.0.0 started` ko'rsangiz — muvaffaqiyat!
- Telegram'da `/start` yuboring

---

### 4. Bot buyruqlari

| Buyruq | Vazifa |
|--------|--------|
| `/start` | Bosh menyu |
| `/trending` | Haftalik trendlar |
| `/top` | Eng baholangan |
| `/new` | Kinolarda hozir |
| `/series` | Seriallar |
| `/anime` | Animeler |
| `/top10` | Top 10 |
| `/watchlist` | Ko'rish ro'yxati |
| `/favorites` | Sevimlilar |
| `/history` | Qidiruv tarixi |

### Inline rejim:
`@YourBot_Bot Avengers` — istalgan chatda!

---

### 5. Muammolar

| Xato | Sabab | Hal yo'li |
|------|-------|-----------|
| `Exited with status 3` | BOT_TOKEN yoki TMDB_API_KEY yo'q | Render Environment Variables'ga kiriting |
| `Invalid token` | Noto'g'ri token | @BotFather'dan yangi token oling |
| `Bot javob bermaydi` | WEBHOOK_URL noto'g'ri | Render URL'ni to'g'ri kiriting |
| `Movie not found` | TMDB key xato | TMDB key'ni tekshiring |
