# Telegram test serveri · Stars

## Sinov chegarasi

V5 sinovlarida Telegram’ning tashqi serveriga ulanish bo‘lmadi. `tests/test_market5.py` dagi `test_test_server_prefix_without_network` HTTP yo‘li `/test/getMe` bilan tugashini MockTransport orqali tekshiradi. Test serverida haqiqiy Telegram klienti va sinov Stars bilan ishlash alohida bosqich.

## Alohida test muhitini sozlash

1. [Telegram’ning sinov muhiti](https://core.telegram.org/bots/features#creating-a-bot-in-the-test-environment) bo‘limiga rioya qiling. Telegram Desktop’da Settings oynasida Shift va Alt bosilgan holda Add Account ustiga sichqonchaning o‘ng tugmasi bilan bosing va Test Server tanlang. iOS’da Settings belgisini o‘n marta bosib, Accounts → Login to another account → Test yo‘lidan o‘ting.
2. Test serverida alohida akkaunt va o‘sha muhitdagi BotFather orqali alohida bot yaratiladi. Telegram hisobini tasdiqlash faqat rasmiy klientning o‘zida bajariladi. Bot, API, chat yoki logga telefon kodi, parol, sessiya, seed yoki token yozilmaydi.
3. Test bot uchun tashqi maxfiy sozlamalar omboridan foydalaning. Ishchi botning tokeni, bazasi, webhook’i, hamyoni va API kalitlaridan foydalanmang. Sinov uchun yangi vaqtinchalik SQLite bazasi ajrating. Loglarda to‘liq Bot API URL va autentifikatsiya sarlavhalari bo‘lmasin.
4. Telegram test serverining manzil shakli `https://api.telegram.org/bot<token>/test/METHOD_NAME`. Bu yerda `<token>` joy tutuvchi. `app.telegram.Telegram` adapteriga beriladigan alohida sozlamada `telegram_test=True` qo‘llanadi. Ajratilgan test klienti uchun `TELEGRAM_TEST=yes` shu qiymatni belgilaydi. Faqat test akkauntiga tegishli `getMe` natijasini tekshiring. Botni ishchi jarayondagi token yoki yangi webhook bilan almashtirmang.
5. Sinov klienti alohida integratsiya muhitida ishlatiladi. `app.bot`, `app.worker` va API’ning ishchi konfiguratsiyasi test serveri bilan ishlashni rad etadi. Shu sababli ishchi xizmatda bitta bayroqni yoqish yetarli emas. Mahalliy misol `tests/fixture.py` da. Sinov uchun Telegram transportini almashtirishdan oldin Marketapp va TonAPI transportlari mock holida qolishi, TON Connect imzo yuborish funksiyasi yopiq bo‘lishi kerak. Test serveriga ulanadigan doimiy poller ushbu paketda ishga tushirilmagan.
6. Sinov xabarlari uchun `getUpdates` yoki faqat testga tegishli webhook’dan bittasini tanlang. `message`, `callback_query` va `pre_checkout_query` yangilanishlarini qabul qiling. Telegram mijozining test ID’si sun’iy `381` bilan bir xil bo‘lishi shart emas. Test provayderi o‘zining ruxsat etilgan test ID’sini qaytarsin. Ishchi ID bilan aralashtirmang.
7. [Stars qo‘llanmasi](https://core.telegram.org/bots/payments-stars) asosida `currency=XTR`, bo‘sh `provider_token`, bitta butun Stars summasi va yagona buyurtma identifikatorini tekshiring. Telegram ichida muqobil to‘lov havolasi ko‘rsatilmaydi.
8. [Pre-checkout qoidasi](https://core.telegram.org/bots/api#answerprecheckoutquery) uchun so‘rov qabul qilingan va javob Telegramga kelgan paytlarni alohida o‘lchang. Telegram javobni 10 soniya ichida olishi kerak. Narx o‘zgarishi, noto‘g‘ri foydalanuvchi, muddat tugashi yoki sekin provayder uchun rad javobini kuting. Faqat `successful_payment` kelib, buyurtma, foydalanuvchi, summa, valyuta va noyob to‘lov identifikatori mos tushganda `paid` holatiga o‘ting.
9. Bir xil yangilanishni takrorlash, bir buyurtmaga ikki xil kirim, xizmat bajarilmasligi, `refundStarPayment`, qaytarish javobi uzilishi hamda `refunded_payment` orqali aniqlashtirishni tekshiring. Testdagi natijalarni haqiqiy pul oqimi sifatida qabul qilmang.

## Internetga ulanmay qayta tekshirish

Mavjud Python muhitida loyiha ildizidan ishga tushiriladi.

```sh
python -m unittest discover -s tests -p test_market5.py -v
python -m unittest discover -s tests -p test_profiles5.py -v
node tests/ui.cjs
```

Sinov muvaffaqiyat mezonlari — Telegram kanalida faqat Stars, muddati o‘tgan yoki noaniq so‘rovga rad javobi, bitta kvitansiya uchun bitta xizmat, ortiqcha kirimning alohida qaytarilishi va bir mijoz roziligining boshqa profilga o‘tmasligi.
