# Gifty 5.2 · Kirish, vakolat va Telegram webhook

Bu versiya v5 mijozlari uchun API kirish tartibini o‘zgartiradi. Mini App kodi va server birga yangilanishi kerak. Audit faqat mahalliy nusxada bajarildi.

## Mini App qanday kiradi

1. `POST /v1/auth/telegram` so‘roviga `X-Telegram-Init-Data` sarlavhasida Telegram Web App bergan asl `initData` yuboriladi. URL, query, log yoki tanaga yozilmaydi. Tana bo‘sh yoki `{}`. `initDataUnsafe`, JS’dagi ID va rolga ishonilmaydi.
2. `app/telegram.py` [Telegram’ning server tekshiruvi](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app) bo‘yicha `hash` dan boshqa barcha imzolangan maydonlarni, jumladan mavjud `signature` ni kalit bo‘yicha tartiblaydi. HMAC-SHA-256 natijasi doimiy vaqtli taqqoslash bilan tekshiriladi. Takroriy parametr, yaroqsiz kodlash, noto‘g‘ri foydalanuvchi turi va bot akkaunti rad etiladi.
3. Vaqt Unix soniyalarida. Mahalliy siyosat `−30 ≤ hozir − auth_date < 300`. Server soati sinxron bo‘lishi kerak. Imzolangan ma’lumotning qayta ishlatilishini SQLite’dagi `mini_launch` jadvalining noyob belgisi to‘sadi. Kalitlar tartibini yoki URL kodlashini almashtirish ikkinchi sessiya bermaydi.
4. Javob `access_token`, `token_type` va `expires` beradi. `Authorization` sarlavhasida `Bearer` sxemasi ishlatiladi. Mijozga 60, operatorga 15 daqiqalik sessiya beriladi. Qiymat Mini App xotirasida qoladi. Server faqat sessiya belgisi, ID, rol holati va muddatini saqlaydi. `POST /v1/auth/logout` joriy sessiyani bekor qiladi. Yangi kirish uchun botdan yangi imzolangan ochilish kerak. Birinchi javob yo‘qolsa yoki ilova yangilansa, eski `initData` bilan qayta kirilmaydi.
5. Har bir himoyalangan POST so‘roviga 16–80 belgili yangi `X-Request-ID` qo‘shiladi. Ruxsat etilgan belgilar lotin harflari, raqamlar, `_` va `-`. Mini App Web Crypto orqali yaratadi. Server bir foydalanuvchi uchun bir xil identifikatorni soat davomida boshqa sessiyasida ham rad etadi. So‘rov identifikatori biznes tekshiruvlaridan oldin sarflanadi. Tarmoq uzilib, buyurtma qayta yuborilsa yangi `X-Request-ID` oling va avvalgi `Idempotency-Key` ni saqlang. Bir xil buyurtma uchun ikkinchi hisob yozilmaydi.
6. Mustaqil sayt `WEB_URL` domenida o‘z Telegram Login va HttpOnly cookie jarayonini ishlatadi. Kirishdagi bir martalik nonce va yozish so‘rovlaridagi Origin tekshiruvi saqlangan. Saytning himoyalangan xaridor POST so‘rovlari ham `X-Request-ID` talab qiladi. `/v1/web/login` va `/v1/web/logout` alohida brauzer jarayonidir. Telegram sessiyasi bilan aralashtirilmaydi.

| Holat | HTTP natijasi |
|---|---|
| Imzo, vaqt yoki sessiya xato | 401 |
| Mos kelmaydigan rol yoki kanal | 403 |
| Begona yoki yo‘q buyurtma | 404 |
| Ishlatilgan kirish, yozish identifikatori yoki eskirgan tahrir | 409 |
| Takroriy sarlavha, yo‘q so‘rov ID yoki taqiqlangan query | 400 |
| Noto‘g‘ri tana, begona identifikator yoki rozilik | 422 |
| Ulanish limiti | 429 va kutish muddati |

## Vakolat

- `GET /v1/orders`, `GET /v1/orders/{oid}`, `POST /v1/orders/{oid}/cancel` va `POST /v1/orders/{oid}/display` faqat sessiya egasiga tegishli. `owner` tekshiruvi o‘zgartiruvchi SQLite tranzaksiyasida ham bajariladi. Operator boshqa foydalanuvchi nomidan mijoz yo‘li orqali buyurtmani bekor qila olmaydi.
- Profilga ulash va joylash uchun `{"consent":true}` yuboriladi. Server `customer_id` ni tasdiqlangan UID asosida yaratadi. Marketapp’dan qaytgan profil raqami shu UID ga mos bo‘lishi kerak. Faol ijara, uning egasi, muddati va zanjir dalili qayta tekshiriladi.
- `/v1/operator/*` ostidagi barcha 13 amal uchun faqat serverda belgilangan bitta `ADMIN_ID` va amaldagi Mini App sessiyasi ishlaydi. Mustaqil sayt orqali shu ID bilan kirilganda ham operator amallari yopiq. Bir hisobdagi ikki panel parallel o‘zgartirish kiritganda versiya tekshiriladi. Rol o‘zgarsa, eski rol bilan ochilgan sessiya rad etiladi. Barcha jarayonlarda bitta konfiguratsiya bo‘lishi zarur.
- Bot tugmalari foydalanuvchi va vaqtga bog‘langan. Ulanish, uzish, bekor qilish va profilga joylash tasdiqlari bir martalik. Operator o‘zgarishlari versiya bilan himoyalangan.

## Telegram yangilanishlarini qabul qilish

Standart `BOT_TRANSPORT=polling` bo‘lganda webhook yo‘li mavjud emas. Faol tashqi webhook topilsa poller ish boshlamaydi. `BOT_TRANSPORT=webhook` bo‘lganda faqat API va worker ishlatiladi. Poller to‘xtaydi. `app.check` faqat sozlangan manzilni solishtiradi. Dastur webhook’ni avtomatik yaratmaydi, almashtirmaydi yoki o‘chirmaydi.

Alohida ruxsatli muhitda [Bot API setWebhook](https://core.telegram.org/bots/api#setwebhook) uchun manzil `APP_URL` va `/telegram/webhook` dan tuziladi. Telegram’dagi `secret_token` hamda serverning `TELEGRAM_WEBHOOK_SECRET` qiymati mos bo‘lishi kerak. Bu qiymat faqat serverning maxfiy sozlamalari orqali beriladi. Bot va provayder kalitlari qayta ishlatilmaydi. Loyiha kamida 32 belgili tasodifiy qiymat talab qiladi. Bu Telegram belgilagan minimumdan qat’iyroq mahalliy talab. Qiymatni chatga, Git’ga, URL yoki loglarga yozmang.

- HTTPS POST hamda yagona `X-Telegram-Bot-Api-Secret-Token` talab qilinadi. Server sarlavhani tanani o‘qishdan oldin tekshiradi. Tana JSON, ko‘pi bilan 65 536 bayt. Qo‘llab-quvvatlanadigan yangilanishlar `message`, `callback_query` va `pre_checkout_query`. Shaxsiy chat va jo‘natuvchi mosligi tekshiriladi. Refund kvitansiyasi shaxsiy chat egasi hamda to‘lov identifikatoriga bog‘langan.
- [update_id](https://core.telegram.org/bots/api#update) SQLite’da xabar mazmunining nazorat qiymati bilan band qilinadi. Xabarning o‘zi saqlanmaydi. Tugagan nusxa 200 bilan tan olinadi, qayta bajarilmaydi. Shu ID bilan o‘zgargan xabar 409 oladi. Bir vaqtdagi tugallanmagan ikkinchi so‘rov 503 olishi mumkin.
- Jarayon uzilsa to‘lov yoki qaytarish kvitansiyasi 90 soniyalik himoya oralig‘idan keyin qayta kelganda bir marta hisoblanadi. Tugallanmagan pre-checkout yangidan 10 soniya olmaydi. Birinchi urinishdan 10 soniya o‘tgach takroriy nusxa eskirgan sifatida yopiladi. Boshqa tugallanmagan amallar avtomatik takrorlanmaydi. `telegram_updates` jadvalidagi `done=0` uzoq qolsa operator tekshirishi kerak. Telegram qayta yubormagan kvitansiyalarni alohida solishtirish zarur.
- Rejimni o‘zgartirishdan oldin qabul qiluvchilardan faqat bittasi ishlashini tekshiring. Davom etayotgan buyurtmalarni solishtiring. `telegram_updates` bitta bot va doimiy SQLite bazasi uchun ishlangan. ID yozuvlari avtomatik o‘chirilmaydi. Baza hajmi, zaxira va saqlash siyosati uchun operator javobgar.

## Production chegaralari

`MODE` bo‘sh yoki noma’lum bo‘lsa ishga tushish rad etiladi. `APP_ENV=production`, `MODE=live` va `ENABLE_SALES=no` boshlang‘ich ishchi sozlamalar. Docker va Compose namunalarida production tanlangan. Sozlamalar yetishmasa demo ochilmaydi. `X-Demo-ID`, yasama rol sarlavhalari, admin query va ayrim dev-bypass bayroqlari rad etiladi. Lokal simulyator `tests/studio.py` ichida, Docker tasviriga kiritilmaydi. Oddiy demo `MODE=demo` bilan proxy orqali uzatilmagan loopback so‘rovlarida va tashqi rekvizitlarsiz ishlaydi.

Jonli API asl `Host` va ASGI `https` sxemasini talab qiladi. TLS proksida tugasa, faqat ishonchli proksi manzilidan uzatilgan ma’lumotni ASGI serveri qabul qilishi lozim. Internetdan backend portiga bevosita kirish yopiq bo‘lsin. `/health` umumiy texnik holatni bildiradi. HTTPS proksi, xabar navbatlari, sessiya va webhook saqlash, test serveri hamda yuklama shu auditda tashqi muhitda tekshirilmagan.

Bearer sessiya nusxasi sizib chiqsa, yangi so‘rov ID’si bilan uning amal qilish muddati tugaguncha foydalanish mumkin. So‘rov ID’si bir xil yuborishni to‘sadi, alohida qurilma isboti bermaydi. Xuddi shunday webhook himoyasi Telegram taqdim etgan umumiy maxfiy sarlavhaga tayanadi. Loglarda sarlavhalar, cookie, URL parametrlari, Telegram tanasi va kvitansiya tafsilotlarini saqlamang.
