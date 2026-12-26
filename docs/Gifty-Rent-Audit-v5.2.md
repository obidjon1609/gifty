# Gifty 5.2 · Marketapp ijarasi auditi

**26-dekabr, 2026 · Mahalliy sinov.** Gifty 5.1 asosida tayyorlandi. 127 ta Python testi va 13 ta Mini App DOM tekshiruvi o‘tdi. Haqiqiy ijara, egani tasdiqlash, profilga joylash yoki pul harakati sinovdan o‘tkazilmadi.

## Foydalanuvchi ko‘radigan imkoniyatlar

| Tur | Bot va API | Muddat | Hozirgi holat |
|---|---|---:|---|
| Gift | `/rent` · `GET /v1/rent/gifts` | 1–180 kun | Taklif, band, Stars, zanjir dalili va alohida rozilik bilan Telegram display oqimi mockda o‘tdi |
| Username | `/usernames` · `GET /v1/rent/usernames` | 1–180 kun | Ko‘rish va qayta tekshirish. Buyurtma, to‘lov, Fragment va aktivatsiya yopiq |
| Raqam | `/numbers` · `GET /v1/rent/numbers` | 34–180 kun | Oxirgi uch raqam ko‘rinadi. Ko‘rish va qayta tekshirish. Buyurtma, to‘lov va aktivatsiya yopiq |

Mini App’da «Marketapp ijarasi» ostida uch tur alohida ochiladi. E’lonning o‘z chegaralari va gift uchun operator limiti muddatni qisqartirishi mumkin. 5.1 konfiguratsiyasidagi yuqoriroq limit o‘qilganda 180 kunga cheklanadi. Yangi sozlamada 181 kun rad etiladi. TON katalogidagi NFT soni ijara takliflari sonini bildirmaydi. Jonli katalog hajmi tekshirilmadi.

## Rasmiy hujjat va adapter

[Marketapp Swagger](https://api.marketapp.org/docs/) va [ochiq OpenAPI 1.0.0](https://api.marketapp.org/docs/openapi.json) tekshirildi. `docs/marketapp-contract.json` ilovadagi tanlangan 20 yo‘l va 25 sxemani tavsiflaydi. `docs/check_marketapp.py` ularni saqlangan rasmiy faylga solishtirdi. Natija va SHA-256 qiymati sinov jurnalida. Hujjatdagi yo‘lning mavjudligi uning loyihada jonli ochilganligini bildirmaydi.

- **Listing.** Uchala ro‘yxat uchun `cursor`, `sort_by` va `limit` bor. Standart limit 10, chegaralar 1–100. Sovg‘ada kolleksiya, model, fon va naqsh filtrlari ishlatiladi. `include_sellable` gift va username uchun odatda o‘chiq. Raqamga bu parametr yuborilmaydi, hatto `false` bilan kelgan so‘rov ham mahalliy API’da 422 oladi.
- **Sahifalash.** Dastlab kursor yuborilmaydi. Server provayder kursorini aynan qaytaradi. Mijoz 15 daqiqalik alohida identifikator oladi. Uni boshqa foydalanuvchi, tur yoki boshqa filtrlar bilan ishlatish rad etiladi.
- **Hodisalar.** Har bir tur o‘z snapshotini tugatgach `/v1/rent/events/` ni tegishli `category` bilan kursorsiz boshlaydi. `put_on_rent`, `rented` va `cancel` kelgan tartibda qo‘llanadi. Bir xil vaqtdagi hodisalar ham qayta saralanmaydi. Sahifa va kursor bir tranzaksiyada saqlanadi. Bo‘sh sahifa kursorni saqlaydi. Uzilishda eski kursordan davom etiladi. Kursor aylansa, rad etilsa yoki 24 soat siljimasa, shu tur qaytadan olinadi. 24 soat mahalliy ehtiyot chegarasi. Provayder faqat «bir necha kun» deb ko‘rsatgan.
- **Yangilik.** Birinchi snapshotgacha bevosita ro‘yxat so‘raladi. Sinxronlash boshlanganida replay tugaguncha va oxirgi yangilanish 180 soniyadan eski bo‘lsa taklif tasdiqlanmaydi. Username va raqam uchun `POST /v1/rent/{category}/check` mijozning `item`, `revision` va `days` qiymatlarini 5 daqiqalik yozuv hamda yangi sahifalar bilan solishtiradi. 5 soniya yoki 1 000 sahifada tasdiq olinmasa amal yopiq qoladi. Gift buyurtma, pre-checkout va `/pay/` oldidan tekshiriladi.
- **Tugash.** `GET /v1/operator/feed?category=numbers` kabi so‘rovda `expired`, `ended_early`, `check_gram_return` va `notice_due` ko‘rinadi. Bular oxirgi saqlangan bozor hodisalari bo‘yicha hisoblangan ko‘rsatkichlar. Shaxsiy mijozlar ro‘yxati va to‘liq tarixni anglatmaydi. Uzayish hodisasi tugash vaqtini yangilaydi. Raqamda muddat tugashi hisobga kirish imkonini yo‘qotishi mumkin. Uch kun oldingi belgi mahalliy tanlov. Eslatma yuborish va yetkazilganini tekshirish hali yo‘q.

## E’lonni egasi nomidan tayyorlash

`POST /v1/operator/listings/{category}/preview` faqat operator sessiyasi bilan ochiladi. `action` maydoni `rent-out` yoki `update-settings` bo‘ladi. Har bir loyihada 1–30 ta takrorlanmagan manzil qabul qilinadi. Bu tekshiruvda `submitted=false` va `owner_verified=false`. Hamyon yoki provayderga jo‘natish yo‘li ochilmagan.

| Shart | Gift va username | Raqam |
|---|---|---|
| Soniyadagi muddat | 86 400 ga bo‘linadi, 1–180 kun | 86 400 ga bo‘linadi, 34–180 kun |
| `price_per_day` | 0,001–1 000 000 GRAM. Eng qisqa ijara kamida 0,01 GRAM | 1–1 000 000 GRAM |
| Qo‘shimcha maydonlar | `is_auto_relist`, `discount_pd` 0–50%, qadam 0,1%. `sale_price` va `sale_during_rent` ixtiyoriy | Qayta e’lon, chegirma va sotish maydonlari rad etiladi |
| Faol ijara shartlari | Odatda keyingi ijara yoki uzayishda. Sotish narxi va o‘chirish darhol amal qiladi. Faol ijara davomida sotishni yoqish bloklanadi | O‘zgarish uzaytirilganda amal qiladi |

`agent_address` ixtiyoriy. Agent nomidan o‘zgartirish oqimi ochilmagan. Sotish qiymati eng uzun ijara va komissiyani qoplashi kerak. Mahalliy tekshiruv narxni baholaydi, yakuniy komissiya provayderda tasdiqlanmagan. Listingdagi GRAM soni bilan ro‘yxat hamda `/pay/` dagi nanogram satri farq qiladi. `/extend/`, `/cancel/` va tarix endpointlari orqali jonli amal bajarilmaydi. Uzayish va bekor bo‘lish hodisa orqali kuzatiladi.

## Fragment, profil va xavfsizlik

1. Marketapp `/v1/rent/{nft_address}/tonconnect/` yo‘lini ijaradagi gift va username uchun hujjatlashtirgan. Raqam uchun qo‘llanmaydi. Tranzaksiya API tokenini olgan hamyondan yuborilishi shart. `/pay/` tasdig‘i Fragment tranzaksiyasining dalili bo‘la olmaydi.
2. `app/contracts.py` ichidagi Fragment sinovi faqat `httpx.MockTransport` va o‘zgarmas sun’iy URL bilan bajariladi. Operator, mijoz, rozilik, faol gift, tarmoq, oldingi ijara dalili va hamyon mosligi tekshiriladi. Rasmiy javob sxemasi erkin obyekt. Hatto ijobiy mock javob ham `transaction_verified=false`, `activation=false` va `displayed=false` holatini saqlaydi. Jonli Fragment mijoz yo‘li yo‘q.
3. Gift Telegram display alohida ishlaydi. Egasi, faollik, amal muddati, oldingi to‘lov dalili, profil ID’si, rozilik va limitlar tekshiriladi. Boshqa turdagi yozuv profilni ulay olmaydi. Username va raqam uchun hisob yaratish, to‘lov, display va faollashtirish yopiq. Raqam login kodini so‘rash, saqlash yoki uzatish uchun funksiya yo‘q. Telegram ichida faqat Stars taklif qilinadi.

## Erta tugash va qaytim

Gift yoki username sotilsa ijara erta tugashi mumkin. Marketapp bunday sotuvda provayderdagi ijarachiga to‘langan GRAM to‘liq qaytishini bildiradi. Bu modelda ijarachi operator hamyonidir. `cancel` oddiy bekor qilishni ham anglatadi. U bir o‘zi sotuvni yoki pul qaytganini tasdiqlamaydi. Raqam uchun sotuv asosidagi qaytim qo‘llanmaydi.

- **To‘langan, bajarilmagan gift.** `cancel` kelgach tayyorlash 409 berdi. `/pay/` chaqirilmadi. Mijozning operator amali 403, birinchi operator qaytimi 200, ikkinchisi 409 berdi. `refundStarPayment` bir marta chaqirildi. Mijoz qoldig‘i 0 XTR, operatorning GRAM kirimi qayd etilmadi.
- **Faol gift erta sotilgan ssenariy.** Ikkita `cancel` dan keyin holat `review` bo‘ldi. Noto‘g‘ri manba yoki qisman kirim rad etildi. 200 000 000 nanogram kirim mos kelganidan keyin ham mijoz hisobi 22 XTR qoldi. Faol ijara yo‘qligi tekshirilib, operatorning alohida qaytimidan keyingina 0 XTR bo‘ldi. Murakkab, chegirmali yoki qisman GRAM qaytimlari alohida tekshiruv talab qiladi.
- **Oddiy tugash.** Display yopildi. Muddatning o‘zi avtomatik refundga sabab bo‘lmadi. Username va raqam hodisalari bir xil manzildagi gift buyurtmasiga tegmadi.

## Sinov dalillari va fayllar

| Fayl | Nima tekshirildi |
|---|---|
| `app/categories.py`, `app/browse.py`, `app/provider.py` | Turlar, muddat, ro‘yxat, niqob, filtr va yangilik |
| `app/feed.py`, `app/worker.py`, `app/store.py` | Turlar bo‘yicha kursor, replay, tiklash, muddat va 5.1 jadvalini ko‘chirish |
| `app/main.py`, `app/access.py`, `app/profiles.py`, `app/rental.py` | HTTP vakolati, buyurtma, to‘lov va display himoyasi |
| `app/dialog.py`, `app/web/` | Bot buyruqlari va Mini App bo‘limlari |
| `tests/test_categories52.py` | 18 ta yangi test. Ikki mijoz, ID va tur almashtirish, sahifalar, xato va eskirgan taklif, expiry, qaytim, kontraktlar |
| `tests/test_market5.py`, `tests/test_profiles5.py`, `tests/test_auth51.py` | Stars va GRAM, Telegram roziligi, sessiya, webhook va 13 ta operator yo‘li |
| `tests/ui.cjs`, `docs/test-results.txt` | 13 ta DOM tekshiruvi va umumiy sinov jurnali |

Mavjud muhitda loyiha ildizidan takrorlash uchun quyidagi buyruqlar ishlatiladi.

```sh
python -m unittest discover -s tests -v
node tests/ui.cjs
python -m docs.check_marketapp /path/to/public-marketapp-openapi.json
```

Oxirgi buyruq uchun yuqoridagi rasmiy OpenAPI faylining aynan tekshirilgan nusxasi kerak. Sxema almashsa yoki fayl baytlari o‘zgarsa tekshiruv xabar beradi. Oddiy testlarga tashqi OpenAPI fayli kerak emas.

**Jonli ishga tushirish bloklari.** Real javoblar, token egasining hamyoni, alohida Fragment tranzaksiyasi va uni zanjirda tasdiqlash, haqiqiy Telegram klienti, sotuv va murakkab qaytimlar tekshirilmagan. Username aktivatsiyasi uchun mijozga xavfsiz biriktirish va qaytarish, raqamlar uchun kodsiz xavfsiz foydalanish, muddat ogohlantirishi, kirishni tugatish hamda mijoz izolyatsiyasi mustaqil isbotlanishi kerak. SQLite ko‘chirish sun’iy jadvalda tekshirildi. Yangi dastur o‘rnatilmadi, haqiqiy sirlar, to‘lov, NFT transferi yoki deploy ishlatilmadi.
