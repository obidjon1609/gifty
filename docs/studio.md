# Gifty Studio · Bot va boshqaruv

## Mahalliy sinov muhiti

`python tests/studio.py` simulyator, Mini App va panelni bitta vaqtinchalik SQLite bazasiga ulaydi. Bot API hamda Marketapp so‘rovlari `httpx.MockTransport` orqali ushbu jarayon ichida qoladi. Telegram SDK o‘rnida mahalliy sinov obyekti ishlaydi. Tashqi rasm, havola va hamyon skripti yopilgan. Simulyator faqat `127.0.0.1` manzilini tinglaydi. Sinov rollari va buyurtma faollashtirish yo‘llari faqat `tests` papkasida, asosiy servisga qo‘shilmagan. Server qayta ishga tushsa, avvalgi sinov holati o‘chadi.

1. [Bot simulyatorida](http://127.0.0.1:8791/sandbox) mijoz rolini tanlang. `/catalog` bilan TON yozuvlarini, `/rent` bilan sun’iy Marketapp javobini oching. «Oddiy xabar» kaliti Telegram ikkita boyitilgan formatni rad etishini taqlid qiladi. Simulyator custom emoji o‘rnida uning Unicode belgisini ko‘rsatadi.
2. Star Box #12 taklifini tanlang. `/days 16`, `/days 26` yoki `/days 51` bilan hisobni ko‘ring. Faollashtirish uchun `/days 2` ni yuboring, «Band qilish» va «2 kunlik bandni faollashtirish» tugmalarini bosing. Bu bitta 2 kunlik senariy uchun mahalliy tasdiq. Boshqa muddatlarda narxni tekshirish va bandni bekor qilish mumkin.
3. `/orders` orqali buyurtmani oching. «Profilga ulash», «Holatni tekshirish» va «Profilga joylash» ketma-ketligini sinang. Tasdiq faqat lokal bazaga tushadi.
4. [Mini App](http://127.0.0.1:8791/) va [admin paneli](http://127.0.0.1:8791/?admin=1&panel=1) bir xil sinov ma’lumotini ko‘radi. `?admin=1` faqat simulyatorning test rolini tanlaydi. Asosiy servis bu parametrdan vakolat olmaydi. Eski klientni sinash uchun [to‘lov SDK’siz rejimni](http://127.0.0.1:8791/?rent=1&legacy=1) oching.
5. Admin sifatida narx yoki bannerga tahrir kiriting. Taqqoslashni ko‘rib «Saqlash»ni bosing. Mijoz oynasini yangilang. Texnik rejimda yangi band yopiladi. Avval yaratilgan buyurtma narxi o‘zgarmaydi.

## Telegram

| Buyruq | Amal |
|---|---|
| `/start` | Faol ijara soni, e’lon, menyu va Mini App |
| `/catalog` va `/find Plush Pepe` | Indeksdagi sovg‘alar, atributlar, aniq manzil bo‘yicha Marketapp taklifini tekshirish |
| `/rent` va `/days 26` | Mavjud taklif, tanlangan muddat, chegirma, xizmat haqi va Stars hisobi |
| `/usernames` va `/numbers` | Faqat ko‘rish, narx va muddat, raqam niqobi va xavf eslatmasi. Mini App’da «Mavjudlikni tekshirish» buyurtma ochmaydi |
| `/orders` | Holatni yangilash, bandni bekor qilish, to‘lash va rozilik bilan ulash |
| `/disconnect` | Bog‘lanishni uzish uchun alohida tasdiq, faol ijarani bekor qilmaydi |
| `/discounts`, `/terms`, `/help`, `/paysupport` | Narxlash, shartlar va yordam |
| `/admin`, `/set fee 2`, `/set welcome Xush kelibsiz!` | Operator uchun ko‘rib chiqish va tasdiqlash |

[Telegram Bot API](https://core.telegram.org/bots/api#sendrichmessage) bo‘yicha xabar `sendRichMessage` orqali HTML shaklida yuboriladi. [Tugma uslublari va emoji](https://core.telegram.org/bots/api#inlinekeyboardbutton) uchun bot egasining Premium obunasi yoki bot uchun Fragment’dan olingan qo‘shimcha foydalanuvchi nomi kerak bo‘lishi mumkin. `emoji_id` boshlang‘ich qiymati [rasmiy HTML misolidagi](https://core.telegram.org/bots/api#html-style) 👍 belgisi. Bot egasining amaldagi huquqlari tekshirilmagan. ID o‘chirilsa, odatiy emojilar qoladi.

Emoji aniq rad etilganda boyitilgan xabar emojisiz qayta yuboriladi. Format aniq rad etilsa oddiy HTML, keyingi rad etishda sodda matn va Web App tugmasisiz menyu yuboriladi. Taymaut, 429 va 5xx javobida takror xabar yuborilmaydi. Klient boyitilgan xabarni qanday chizganini Bot API kafolatlamaydi. `/help` oddiy formatni ishlatadi. Operator `/set rich off` bilan boyitilgan xabarlarni o‘chira oladi.

## Vakolat va tariflar

Server bitta `ADMIN_ID` bilan ishlaydi. Operatorning [Mini App sessiyasi](security.md) 15 daqiqa amal qiladi. Mini App’da Telegram imzosi va vaqt tekshiruvi, botda shaxsiy chat hamda yuboruvchi ID’si talab qilinadi. Mustaqil sayt, demo, boshqa Telegram foydalanuvchisi va eskirgan initData panelga kira olmaydi. Tugma ma’lumoti besh daqiqa amal qiladi va boshqa foydalanuvchida ishlamaydi. Bir xil band tugmasi qayta bosilganda o‘sha buyurtma topiladi.

| Bo‘lim | Boshqaruv |
|---|---|
| Navbat | To‘lov, imzo, operator tekshiruvi va qaytarish holati bo‘yicha saralash |
| Narxlar | `rate` va `uzs_rate`, `fee` va `fee_uzs`, `max_days` |
| Takliflar | Oxirgi 5 daqiqada yuklangan 100 tagacha taklif va avval sozlangan buyumlar. Manzil bo‘yicha kunlik so‘m yoki Stars narxi, vaqtincha yashirish. Bo‘sh maydon umumiy kursga qaytaradi |
| Matnlar | `welcome`, `help_text`, `banner`, `maintenance_text`, `emoji_id`. Botda e’lon yoki emoji ID’sini bo‘shatish uchun qiymatga `-` yoziladi |
| Rejim | `maintenance`, `paused`, `rich`. Botda `on` yoki `off` |
| Tarix | Oxirgi 30 o‘zgarish, operator ID’si, vaqti va tahrirdan oldingi hamda keyingi qiymatlar |

`GET /v1/operator/panel` amaldagi `version` va `settings` qiymatlarini beradi. `POST /v1/operator/settings` uchun `version` bilan 13 ta maydonning hammasini o‘z ichiga olgan `settings` yuboriladi. `POST /v1/operator/listing` uchun `version`, `item`, `hidden`, `daily_xtr` va `daily_uzs` ishlatiladi. Ikkala narx ham `null` va `hidden=false` bo‘lsa, maxsus sozlama olib tashlanadi. Eskirgan tahrir 409 javobini oladi. Sozlamani yangilang va farqni qayta ko‘ring. Mijoz uchun ochiq javobda operator tarixi yoki maxfiy ma’lumot bo‘lmaydi.

Birinchi tahrirgacha kurs va xizmat haqi server sozlamalaridan olinadi. Saqlangach, bazadagi tarif ishlatiladi. Panel serverdagi `ENABLE_SALES`, pilot ro‘yxati, operator ID’si, hamyon, tokenlar va xarajat chegarasini o‘zgartirmaydi. Savdo ochiq indikatori umumiy rejimga tegishli. Foydalanuvchi uchun yakuniy ruxsat `/v1/me` va buyurtma paytida aniqlanadi.

## Ijara tasdig‘i va cheklovlar

`/v1/ton/nfts` saqlangan TON katalogi uchun ishlaydi. `/v1/gifts` Marketapp takliflarini yoki alohida demo rejimida `source=sample` misollarini qaytaradi. Katalogdagi ID xarid huquqini bermaydi. Model, fon va naqsh kelmasa, maydonlar bo‘sh qoladi. Narx yoki shartlar noma’lum bo‘lsa, yangi buyurtma rad etiladi.

«Hisob va zanjir dalili» bo‘limida ochiq tranzaksiya hashini tekshiring. Operator `GET /v1/operator/{oid}/statement` orqali hisobni oladi, `POST /v1/operator/{oid}/proof` orqali to‘lov va qaytim dalillarini beradi. Har biriga alohida hash kerak. `GET /v1/operator/exceptions` noto‘g‘ri yoki ortiqcha kirimlar uchun ishlaydi. Vakolatsiz so‘rovlar rad etiladi.

[Marketapp yo‘riqnomasi](marketapp-v5.md) hamyon, tasdiqlash, qaytarish va limitlarni tushuntiradi. [Telegram test serveri](telegram-test-server.md) uchun alohida muhit kerak. Jonli moslik tekshirilmagan.
