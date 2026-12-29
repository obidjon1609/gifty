# Gifty 5.3 · NFT Renter API va Telegram Gifts ijarasi

O‘zbekcha Telegram bot, iOS Glass uslubidagi Mini App, mustaqil veb-sayt va FastAPI servisi. Ijara manbasi [Marketapp](https://api.marketapp.org/docs/). Umumiy TON katalogini API orqali o‘qish mumkin. Ijara faqat Marketapp taklifi bo‘lgan Telegram sovg‘alariga tegishli. Profilga ko‘rsatish huquqi vaqtinchalik. Loyiha NFT’ni foydalanuvchi hamyoniga ko‘chirmaydi.

[5.2 kirish tartibi va webhook](docs/security.md) · [Marketapp qamrovi va sinov dalillari](docs/Gifty-Rent-Audit-v5.2.md)

**5.3 Mini App** · To‘rt fasl, mahalliy soatga mos glass uslubi, original 2 soniyali 3D yuklanish videosi, qidiruv katalogi uchun qisqa RAM cache va versiyalangan ommaviy assetlar. Ijara/to‘lov ma’lumotlari cache qilinmaydi. [Dizayn, xavfsiz caching va sinov dalillari](docs/experience.md).

**5.2 qamrovi** · `/rent` orqali sovg‘alar, `/usernames` va `/numbers` orqali faqat ko‘rish uchun takliflar ochiladi. Mini App’da «Marketapp ijarasi» bo‘limida tur tanlanadi. Username va raqamlar uchun buyurtma, to‘lov va aktivatsiya yopiq. Raqamning faqat oxirgi uchta raqami ko‘rsatiladi. Fragment va egasi nomidan e’lon berish faqat mockda tekshiriladi. Hozircha mijozga muddat eslatmasi yuborilmaydi.

**Muhim o‘zgarish** · Mini App va API birga yangilanadi. Imzolangan kirish ma’lumoti bir marta almashiladi. Keyingi so‘rovlarga sessiya, himoyalangan POST amallariga yangi so‘rov ID’si kerak. Eski v5 klienti 5.2 API bilan ishlamaydi.

**Holat** · Mahalliy sinov nusxasi. Jonli savdo bu auditda yoqilmadi. Bot va provayder bilan jonli ijara tasdiqlanmagan. Serverga hamyon kaliti, tiklash iborasi, Telegram tasdiqlash kodi yoki akkaunt sessiyasi kiritilmaydi.

[Marketapp, hisob va hodisalar](docs/marketapp-v5.md) · [Telegram test serveri](docs/telegram-test-server.md) · [Sinov natijalari](docs/test-results.txt)

[TonAPI katalogi va import](docs/tonapi.md) · [Ijara API qo‘llanmasi](docs/renter-api.md) · [OpenAPI](docs/openapi.json) · [Operator yo‘riqnomasi](docs/operations.md)

Mustaqil saytda birinchi to‘lov usuli Click, ikkinchisi Payme. Telegram ichida Stars ishlaydi. Lokal demoda uchtasini ham sinash mumkin. Jonli to‘lov tizimlari, Telegram Login, Marketapp va TON hamyoniga haqiqiy ulanish operator sozlamalarini talab qiladi. Testlar tashqi servislar javoblarini sun’iy yaratadi.

## TON katalogi

Bosh sahifada TonAPI’dan olingan 33 024 ta noyob NFT, 124 ta Telegram sovg‘asi kolleksiyasi bor. Qidiruv barcha sahifalarni qamrab oladi. Boshqa TON kolleksiyalarini ham olish va bazaga qo‘shish uchun [import bo‘limini](docs/tonapi.md) ko‘ring. Katalogga kirish ijaradan alohida. Sinov ijarasi bo‘limida to‘lovsiz sinab ko‘rish uchun 12 misol saqlangan.

## Mahalliy sinov

Avval [audit natijasi](docs/Gifty-Rent-Audit-v5.2.md) va [bot hamda admin paneli qo‘llanmasi](docs/studio.md) bilan tanishing. Mavjud Python 3.12 muhitida loyiha papkasidan ishga tushiring. Yangi dastur, maxfiy kalit yoki haqiqiy akkaunt talab qilinmaydi. Python kutubxonalari requirements.txt ro‘yxatiga mos bo‘lishi kerak.

```sh
python tests/studio.py
```

[Bot simulyatori](http://127.0.0.1:8791/sandbox) · [Mini App](http://127.0.0.1:8791/) · [Admin](http://127.0.0.1:8791/?admin=1&panel=1)

Shu manzillar faqat o‘z kompyuteringizda server ishlayotganida ochiladi. Simulyatordagi rollar sun’iy. Server boshqa qurilmalarga ochilmasin. Mijoz sifatida ikki kunlik ijara tanlang. Simulyatordagi «2 kunlik bandni faollashtirish» tugmasi to‘lov va provayder tasdig‘ini taqlid qiladi.

Loyihadagi testlar uchun alohida terminaldan foydalaning. Node.js sinovi vaqtincha 8792-portda o‘z serverini ochadi. Brauzer va tashqi xizmatga ulanmaydi.

```sh
python -m unittest discover -s tests -v
node tests/ui.cjs
```

Oddiy demo uchun tashqi xizmat sozlamalari berilmagan muhitda `MODE=demo APP_ENV=local python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers` ishlatiladi. Demo `X-Demo-ID` bilan sinov foydalanuvchisini tanlaydi. Bunda 12 namuna mavjud va admin paneli yopiq. [API misollari](docs/renter-api.md) 8000-port uchun yozilgan.

## Ishlash tartibi

1. Botda `/start` menyuni ochadi. `/find`, `/rent`, `/days`, `/orders` orqali chatning o‘zida ijara tanlanadi. `/admin` vakolatni tekshiradi. Bot hamda API bitta SQLite bazasi bilan ishlaydi.
2. Server Telegram `initData` imzosini, sanasini va foydalanuvchi raqamini tekshiradi. Odatiy sozlamada ijara paytida sotish yopiq. Sotilishi mumkin bo‘lgan sovg‘a uchun operator ruxsati va xaridorning alohida roziligi talab qilinadi. Ijara takliflari ichidagi matn bo‘yicha qidiruv yuklangan sahifalar bilan ishlaydi. TON katalogidagi qidiruv butun indeksni ko‘radi.
3. Server narx va muddatni tekshirib, sovg‘ani o‘z bazasida 10 daqiqaga band qiladi. Marketapp’dagi boshqa xaridor hali ham uni ijaraga olishi mumkin. Bir foydalanuvchi uchta to‘lanmagan buyurtma ushlashi mumkin.
4. Xaridor mustaqil saytda so‘mda yoki Telegram’da Stars orqali to‘laydi. Server Click Complete, Payme PerformTransaction yoki Telegram `successful_payment` xabarini tekshiradi. Brauzer javobi to‘lovni tasdiqlamaydi.
5. Operator Mini App’dagi `Admin` bo‘limida Marketapp kalitiga bog‘langan hamyonni TON Connect orqali ulaydi. Kerak bo‘lsa, hamyonni ulagach tasdiqlash tugmasini qayta bosadi. Provayder qaytargan summani, manzil va amalni mustaqil tekshirib, hamyonda imzolaydi. Xabar baytlari mosligi tekshiriladi. Smart-kontrakt amallari ma’nosini operator baholashi kerak.
6. Operator ochiq tranzaksiya hashini panel orqali yuboradi. Server TonAPI trace yozuvini tekshiradi. Keyin Marketapp’dagi `my-rented` yozuvi ham mos kelganda ijara faollashadi. Ishchi jarayon ijara holatini har 20 soniyada tekshiradi va alohida oqimda hodisalar kursorini saqlab boradi.
7. Xaridor `Profilga ulash` ni bosadi. Marketapp bergan Telegram havolasini xaridorning o‘zi ochib tasdiqlaydi. Server profil ID’sini tekshiradi va aynan shu sovg‘ani joylashga rozilikdan keyin `display` so‘rovini yuboradi. Marketapp hisob bog‘lanishini saqlaydi. Yordam menyusida uni uzish mumkin. Uzish allaqachon ko‘rsatilgan sovg‘ani darhol yashirmaydi.
8. Ijara muddati Marketapp’dagi `end_time` bo‘yicha tugaydi. Blockchain va Telegram’da ko‘rsatishni yakunlash provayder zimmasida. Haqiqiy profilga ulanish va keyinchalik o‘chishi pilotda tekshiriladi.

## Railway’da API’ni tekshirish

1. Repo ildizidagi `Dockerfile` `app.serve` orqali API’ni, `MODE=live` bo‘lsa worker’ni va polling rejimida botni ishga tushiradi. Railway’da `Start Command` bo‘sh qolsin. Konteyner `PORT` ni o‘qiydi, u berilmasa `8000` ni ishlatadi. Domenning target porti shu portga mos bo‘lsin.
2. `MODE=live`, `APP_ENV=production`, `ENABLE_SALES=no` va quyidagi jadvaldagi ishchi qiymatlarni kiriting. `APP_URL` uchun Mini App domenini, masalan `https://my-app.up.railway.app` ni ishlating. Alohida sayt bo‘lmasa `WEB_URL` bo‘sh qoladi. Yangi savdo yopiq bo‘lsa ham API haqiqiy xizmatlarga ulanishi mumkin.
3. `Healthcheck Path` uchun `/health` ni tanlang. Ishga tushishda `GIFTY_CONFIG` chiqsa, shu satrda ko‘rsatilgan maydonlarni tekshiring. Qiymatlarni yoki tokenlarni chatga yubormang.
4. `/health` ishlasa-yu, bosh sahifa 403 qaytarsa, `APP_URL` ni va ishonchli HTTPS proksi sozlamasini tekshiring. Uvicorn `FORWARDED_ALLOW_IPS` orqali qaysi proksilarga ishonishni belgilaydi. [Proksi va kirish talablari](docs/security.md).

Hamma jarayon bitta konteynerdagi bitta SQLite faylidan foydalanadi, shuning uchun replica soni 1 bo‘lsin. Buyurtmalar deploy’dan keyin saqlanishi uchun doimiy, yozish mumkin bo‘lgan disk zarur. [Railway portlari](https://docs.railway.com/deployments/healthchecks) · [Doimiy disk](https://docs.railway.com/volumes)

### Telegram bot javob bermasa

`/health` API holatini ko‘rsatadi. `BOT_TRANSPORT=polling` bo‘lsa, Deploy Logs ichidan `GIFTY_BOT` satrlarini qidiring. `getUpdates OK` Telegram yangilanishlarni olish so‘roviga javob berganini bildiradi. Botga shaxsiy chatda `/start` yuborib, javobni tekshiring.

| Log | Tekshiruv |
| --- | --- |
| `401` yoki `404` | `BOT_TOKEN` maydoniga BotFather bergan tokenning o‘zini kiriting. Uni chatga yoki logga yozmang. |
| `Webhook faol` | Bot hozir webhook’ga ulangan. Poller kutadi va manzilni o‘zgartirmaydi. [Qabul rejimini tekshiring](docs/security.md). |
| `getUpdates` va `409` | Bitta token uchun bitta polling jarayoni qolsin. Boshqa server yoki mahalliy nusxani ham tekshiring. |
| `429` yoki ulanish xatosi | Bot Telegram belgilagan kutish vaqtiga amal qiladi va qayta ulanadi. |
| `GIFTY_SERVE` va `exit=` | Jarayon yopilgan. Oldingi xato satri va chiqish kodini tekshiring. |

## Docker Compose orqali joylash

Quyidagi joylash va jonli sinov amallari audit doirasida bajarilmadi. Lokal sinov uchun ular kerak emas.

`Dockerfile`, `compose.yaml` va `Caddyfile.example` kiritilgan. Bitta Linux serveri va doimiy lokal disk tanlang. Compose v2.24 yoki yangiroq mos keladi. Konteynerda demo o‘chiq. Avval TLS va ishonchli proksi sozlamalarini ajratilgan muhitda tekshiring.

1. [BotFather](https://t.me/BotFather) orqali alohida bot oching. Polling rejimida faol webhook ulangan botdan foydalanmang. Bot tokenini serverning maxfiy sozlamalarida saqlang.
2. [Marketapp API tokeni](https://marketapp.org/api-token) uchun alohida operatsion hamyon ishlating. Katalog, ijara, faol ijaralar va mijoz profiliga ko‘rsatish ruxsatlarini provayderdan aniqlang. Tarif va foydalanish shartlarini tekshiring. Bu loyiha provayder obunasini xarid qilmaydi.
3. Domenni serverga yo‘naltiring. HTTPS sozlang. Caddy namunasi domen ildizini lokal API’ga uzatadi. Bot uchun ommaviy HTTPS manzil kerak. ChatGPT’dagi shaxsiy demo faqat ko‘rib chiqish uchun xizmat qiladi.
4. `.env.example` nusxasini `.env` deb saqlang. Faqat serverda to‘ldiring. Faylga kirishni xizmat egasi bilan cheklang. Docker Compose faylni o‘qiydi. Oddiy Python jarayonlari uchun o‘zgaruvchilarni xizmat boshqaruvchisi orqali tashqi muhitga bering.
5. `MODE=live`, `ENABLE_SALES=no` va yangi `DB_FILE=data/gifty-live.sqlite3` bilan boshlang. `APP_ENV=production` ishlating. Sinov va jonli ma’lumotlarni bitta bazaga joylash bloklangan.

| Sozlama | Qiymat |
|---|---|
| `TONAPI_TOKEN` | Ixtiyoriy TonAPI kaliti, faqat serverda |
| `BOT_TOKEN`, `MARKETAPP_TOKEN` | Tegishli xizmatlarning maxfiy kalitlari. Marketapp tokeni prefikssiz |
| `APP_URL` | `https://gifts.example.org` shaklidagi o‘z domeningiz |
| `ADMIN_ID` | Operatorning raqamli Telegram ID’si |
| `SUPPORT_USERNAME` | Yordam akkaunti, masalan `@my_support` yoki `my_support`. Nom 5–32 ta lotin harfi, raqam yoki pastki chiziqdan iborat |
| `OPERATOR_WALLET` | Kalitga bog‘langan hamyonning ommaviy raw manzili, `0:` va 64 ta hex belgi |
| `CUSTOMER_PREFIX` | Bot uchun noyob, o‘zgarmas qisqa nom. Marketapp mijoz raqami shu nom va tasdiqlangan Telegram ID’dan tuziladi |
| `WEB_URL` | Mustaqil sayt uchun `https://shop.example.org` shaklidagi alohida domen. Bo‘sh bo‘lsa sayt orqali so‘mda savdo o‘chadi |
| `TELEGRAM_CLIENT_ID` | Telegram Login uchun BotFather bergan raqamli identifikator |
| `CLICK_MERCHANT_ID`, `CLICK_SERVICE_ID`, `CLICK_SECRET` | Click SHOP sozlamalari |
| `PAYME_MERCHANT_ID`, `PAYME_LOGIN`, `PAYME_KEY` | Payme Merchant API sozlamalari |
| `UZS_PER_TON` | Jonli rejimda majburiy bo‘lgan musbat butun sotuv kursi, so‘mda. Avtomatik yangilanmaydi |
| `FEE_UZS` | Har bir so‘m buyurtmasi uchun qat’iy xizmat haqi, odatda 0 |
| `STARS_PER_TON` | Operator belgilaydigan musbat butun sotuv kursi. Avtomatik yangilanmaydi |
| `FEE_STARS` | Har bir buyurtma uchun manfiy bo‘lmagan, alohida ko‘rsatiladigan Stars xizmat haqi |
| `MAX_RENT_NANO` | Bitta ijara uchun eng yuqori asosiy xarajat, nanoTON |
| `MAX_EXTRA_NANO` | Asosiy xarajat ustiga tranzaksiyada ruxsat etiladigan maksimal qo‘shimcha miqdor, nanoTON |
| `PILOT_IDS` | Bo‘sh bo‘lsa faqat operator, keyin vergul bilan ajratilgan raqamli ID’lar. `*` barcha xaridorlarga ruxsat beradi |
| `ALLOW_SELLABLE` | Odatiy qiymat `no`. Erta tugash va mablag‘ qaytishini tekshirmaguncha o‘chiq qoldiring |
| `TELEGRAM_TEST` | `no`. Test serveri uchun faqat alohida klient ishlatiladi |
| `ENABLE_SALES` | `no` holatida yangi savdo yopiq. `yes` bo‘lganda ham pilot ro‘yxati qo‘llanadi |

Chegirma 16–25 kun uchun 15%, 26–50 kun uchun 20%, 51 kundan boshlab 25%. Butun ijara summasiga eng yuqori mos stavka bir marta qo‘llanadi. Xizmat haqi keyin qo‘shiladi. [Hisob misollari va merchant sozlamalari](docs/renter-api.md) bilan tanishing. Avvalgi versiyadan yangilashda servislarni to‘xtating, bazani zaxiralang va yangi kursni sozlang. Avval yaratilgan buyurtmalar o‘z narxi va to‘lov usulini saqlaydi. Yangi savdoni yoqishdan avval katalogni yangilang.

```sh
docker compose build
docker compose run --rm --no-deps api python -m app.check
docker compose --profile live up -d
docker compose ps
```

`app.check` bot identifikatori, webhook holati va katalogni o‘qiydi. U to‘lov yaratmaydi. Oddiy Python’da bir xil muhit o‘zgaruvchilari bilan `python -m uvicorn app.main:create_app --factory --no-access-log`, `python -m app.bot` va `python -m app.worker` alohida ishlaydi. Bu polling rejimi uchun misol. Bitta polling jarayoni ishlaydi. Webhook rejimida faqat API va worker kerak. [Kirish va qabul qilish qoidalari](docs/security.md) bilan tanishing.

## Birinchi haqiqiy sinov

Avval katalog va hamyon ma’lumotlarini tekshiring. To‘lov va qaytarish shartlari, javob berish muddati, maxfiylik matni, xizmat haqi va qo‘llab-quvvatlashni tasdiqlang. Operator ham `/start` yuborishi kerak. Faqat o‘zingiz tasdiqlagan kichik pilot uchun savdoni yoqing va xizmatlarni qayta ishga tushiring. Haqiqiy so‘m, Stars va hamyon mablag‘i sarflanishi mumkin. Click va Payme uchun alohida merchant sinovlari va qaytarish jarayoni tekshirilishi kerak.

- Bitta arzon sovg‘a bilan to‘lov, imzo, Marketapp tasdig‘i va aynan to‘lovchi profilida ko‘rinishni tekshiring.
- Muddatdan keyin sovg‘a haqiqiy profildan ketganini tekshiring. Ulanishni uzish va qayta ulashni sinang.
- Imzolanmagan alohida buyurtmada Stars qaytarilishi va xaridorga yetib borishini tekshiring.
- Profilga kirish cheklovlari, servis javob bermasligi va bekor qilingan imzo uchun [operator yo‘riqnomasini](docs/operations.md) ko‘ring.

Ishlayotgan API tavsifi [OpenAPI](docs/openapi.json) faylida berilgan. `python -m docs.export` shu faylni jonli kalitlarsiz qayta yaratadi. Hozir API o‘z botiga bog‘langan. Keyingi botlarga alohida ruxsatlar, limitlar va mijozlar bo‘yicha hisob kerak bo‘ladi. Ularga hozirgi tokenlarni bermang.

## Manbalar va litsenziyalar

- [Marketapp OpenAPI](https://api.marketapp.org/docs/openapi.json) va [Swagger](https://api.marketapp.org/docs/)
- [Telegram profilidagi sovg‘alar](https://core.telegram.org/api/gifts), [Mini App ma’lumotini tekshirish](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app)
- [Stars orqali raqamli xizmatlar](https://core.telegram.org/bots/payments-stars), [Bot API](https://core.telegram.org/bots/api), [TON Connect](https://docs.ton.org/applications/ton-connect/overview)
- `@tonconnect/ui` 6.2.2 va `@fontsource-variable/manrope` 5.3.2 fayllari o‘z litsenziyalari bilan `app/web` ichida.


- Namunalardagi [Plush Pepe #22](https://t.me/nft/PlushPepe-22) va boshqa sovg‘alar manzili `app/web/gifts.json` ichidagi `telegram_url` maydonlarida. Rasm, rang va naqshlar uchun [GiftChanges](https://t.me/GiftChanges) xizmatiga rahmat. Namuna rasmlari faqat demo uchun ishlatiladi. Tijoriy qo‘llashdan oldin ulardan foydalanish huquqini tekshiring.
