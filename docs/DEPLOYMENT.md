# 🚀 CineMate_Robot — GitHub va Render'ga Deploy Qilish

## 📋 Oldindan o'rnatish kerak

- ✅ Git (`git --version` tekshiring)
- ✅ GitHub akkaunt
- ✅ Render akkaunt (bepul: https://render.com)
- ✅ Telegram Bot Token (@BotFather dan)
- ✅ TMDB API Key (bepul: https://www.themoviedb.org/settings/api)

---

## 🔐 1-QADAM: Xavfsizlik Sozlamasi

### ⚠️ DIQQAT! API Kalit va Bot Token Himoyasi
Sizning `.env` faylida yashiringan ma'lumotlar bor. `.gitignore` fayldan sotgan token va API key GitHub'ga **HECH QACHON** push qilinmaydi.

✅ Tekshiring: `.gitignore` faylida `.env` mavjud
```
.env     ← Bu yerda bo'lishi kerak
.env.log
*.log
```

---

## 📤 2-QADAM: GitHub'ga Push Qilish

### A) Git Commit va Push
```bash
# Papkaga kirish
cd /path/to/game_claude

# Barcha fayllarni staging'ga qo'shish
git add .

# Commit yaratish
git commit -m "CineMate Bot - Render uchun tayyorlangan versiya"

# GitHub'ga push qilish (main branchiga)
git push origin main
```

### B) Agar yangi repo bo'lsa:
```bash
# GitHub'da yangi repo yarating (bo'sh, hech narsa qo'shmasdan)

# Remote urlni qo'shish
git remote add origin https://github.com/YOUR_USERNAME/cinemate-robot.git
git branch -M main
git push -u origin main
```

---

## 🌐 3-QADAM: Render'ga Deploy Qilish

### A) Render.com'da Akkaunt Yarating
1. https://render.com ga kiring
2. **Sign up** tugmasini bosing
3. GitHub akkauntingiz bilan bog'laning (2-bosqichda foydalanish uchun)

### B) Yangi Web Service Yaratish
1. Dashboard'da **New +** → **Web Service** bosing
2. **GitHub** ro'yxatidan o'zingizning `cinemate-robot` reposini tanlang
3. Quyidagi sozlamalarni kiriting:

| Sozlama | Qiymat |
|---------|--------|
| **Name** | `cinemate-robot` |
| **Environment** | `Python 3` |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `python bot.py` |
| **Plan** | `Free` |

### C) Environment Variables Qo'shish
1. **Environment** bo'limiga o'ting
2. **Add Environment Variable** bosing
3. Quyidagilarni qo'shish:

```
BOT_TOKEN = sizning_telegram_bot_tokeningiz
TMDB_API_KEY = sizning_tmdb_api_key_ingiz
```

**⚠️ Diqqat:** `.env` faylidan **NUSXALAB** qiymatlarni oling!

### D) Deploy Qilish
1. **Create Web Service** tugmasini bosing
2. Render o'zining taomiga kirishadi — **3-5 daqiqa kutib turing**
3. ✅ Deploy muvaffaqiyatli bo'lsa, **https://cinemate-robot.onrender.com** addressida bot ishlaydi

---

## ✅ 4-QADAM: Bot Ishlayotganini Tekshirish

### Telegram'da Tekshirish:
1. @BotFather'dan olingan bot nomi'ni qidirib toping
2. `/start` buyrug'ini yuboring
3. Bot javob bersa — 🎉 **Hammasiga tayyor!**

### Render Logs'ni Ko'rish:
1. Render dashboard'dan `cinemate-robot` serviceingizni ochng
2. **Logs** bo'limiga o'ting
3. Xatoliklar bo'lsa ularni ko'rasiz

---

## 🔄 5-QADAM: Code'ni Update Qilish

Agar botingizni o'zgartirsangiz:

```bash
# O'zgarishlrni staging'ga qo'shish
git add bot.py render.yaml (yoki sizni fayllaringiz)

# Commit qilish
git commit -m "Bot xususiyatini yangilash: [o'zgarish nomi]"

# GitHub'ga push qilish
git push origin main
```

**Render AVTOMATIK** o'zgarishlrni yangilaydi va botingizni qayta ishga tushiradi.

---

## 🛠️ Tez Savollar (FAQ)

### Q: Bot 24/7 ishlab turadi dimi?
✅ **HA!** Render serverlarida botingiz hech qachon to'xtamaydi (free plan uchun ham).

### Q: Nima uchun laptop'ni yopsa ham bot ishlaydi?
✅ Bot **Render serverlarida** ishlaydi, sizning kompyuteringizda emas.

### Q: API key va token GitHub'ga uchrashadi dimi?
✅ **YO'Q!** `.gitignore` `.env` ni himoya qiladi.

### Q: Botni to'xtatish kerak bo'lsa?
1. Render dashboard'da serviceingizni tanlang
2. **Suspend** tugmasini bosing

### Q: Logs ko'rish uchun?
1. Render dashboard → `cinemate-robot`
2. **Logs** bo'limini bosing

---

## 📞 Muammoga Duch Kelish Paytida

| Muammo | Hal Qilish |
|--------|-----------|
| **Bot javob bermaydi** | Render logs'ni tekshiring |
| **"Invalid token" xatosi** | BOT_TOKEN berilganini tekshiring |
| **"API key" xatosi** | TMDB_API_KEY'ni tekshiring |
| **"Build failed" xatosi** | `requirements.txt'ni tekshiring |

---

**✨ Tayo'rligingiz uchun tabriklayman! Bot 24/7 ishlaydi!** 🚀
