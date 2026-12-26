# Gifty NFT Renter API 5.2

[33 024 NFT katalogi, barcha TON kolleksiyalari va sinxronlash](tonapi.md). Ushbu sahifada ijara takliflari, narx va to‘lovlar yoritilgan.

Baza yo‘li `/v1`. Javoblar JSON. [OpenAPI tavsifi](openapi.json) jonli yo‘llarni qamrab oladi. Lokal `/docs` server qaysi rejimda ishga tushsa, o‘sha rejimdagi yo‘llarni ko‘rsatadi.

## Marketapp turlari

[Qamrov va ishga tushirish cheklovlari](Gifty-Rent-Audit-v5.2.md) · [Sessiya va POST so‘rovlari](security.md)

| Mahalliy yo‘l | Qamrov |
|---|---|
| `GET /v1/rent/gifts` | `/v1/gifts` bilan bir xil. Faqat sovg‘a uchun buyurtma oqimi bor |
| `GET /v1/rent/usernames` | `limit`, `cursor`, `sort_by`, `days` hamda ruxsat bilan `include_sellable`. 1–180 kun |
| `GET /v1/rent/numbers` | `limit`, `cursor`, `sort_by`, `days`. 34–180 kun. Sotuv filtri yuborilmaydi |
| `POST /v1/rent/{category}/check` | Faqat username yoki raqam. `{"item":"<id>","revision":"<revision>","days":34}` qiymatlari o‘z ro‘yxatidan olinadi. `current=true` faqat shu tekshiruv paytidagi mavjudlikni bildiradi. `activation=false` |
| `GET /v1/operator/feed?category=numbers` | Operator uchun `gifts`, `usernames` yoki `numbers` holati. Standart tur `gifts` |
| `POST /v1/operator/listings/{category}/preview` | Operatorning `{"action":"rent-out","items":[...]}` yoki `update-settings` loyihasi. 1–30 ta yozuv. Natija yuborilmaydi |

Keyingi sahifada ayni foydalanuvchi, tur, filtr, limit va saralash kerak. Mahalliy kursor 15 daqiqaga beriladi. Username va raqam taklifi 5 daqiqa ichida qayta tekshiriladi. Boshqa mijoz yoki eskirgan nusxa 404, o‘zgargan yoki olib tashlangan e’lon 409, mos kelmagan kursor 422 beradi. Username va raqam uchun to‘lov havolasi qaytarilmaydi.

Faqat `tests/studio.py` orqali uchala tur uchun sun’iy ma’lumotni sinash mumkin. Oddiy `MODE=demo` tashqi provayderga ulanmaydi va faqat sovg‘alarni ko‘rsatadi.

## Namuna so‘rovlari

Lokal sinovda API ishga tushgach, quyidagi buyruqlarni tartib bilan bajaring. Namuna sovg‘aning modeli Emerald Plush, foni Electric Indigo, naqshi High Heels. Narx va mavjudlik namuna uchun berilgan.

```sh
curl -sG http://127.0.0.1:8000/v1/gifts \
  --data-urlencode 'gift_type=Plush Pepe' \
  --data-urlencode 'model=Emerald Plush' \
  --data-urlencode 'backdrop=Electric Indigo' \
  --data-urlencode 'pattern=High Heels' \
  --data-urlencode 'days=51'
curl -s http://127.0.0.1:8000/v1/gifts/PlushPepe-22
curl -s 'http://127.0.0.1:8000/v1/quote?currency=UZS' \
  -H 'Content-Type: application/json' \
  -d '{"item":"PlushPepe-22","days":51}'
curl -s http://127.0.0.1:8000/v1/orders \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: rental-example-0001' \
  -d '{"item":"PlushPepe-22","days":51,"method":"click","total":382500}'
curl -s http://127.0.0.1:8000/v1/orders
```

`prices.UZS` javobining namunasi

```json
{
  "currency": "UZS",
  "days": 51,
  "daily": 10000,
  "subtotal": 510000,
  "discount_percent": 25,
  "discount": 127500,
  "fee": 0,
  "total": 382500
}
```

## Katalog

`GET /v1/gifts` javobida `items`, `facets` va `cursor` mavjud. Marketapp bergan `nft_address` jonli buyum identifikatori. `gift_type` va `serial` provayderdagi nom va raqamdan ajratiladi. `attributes` ro‘yxatidan `model`, `backdrop` hamda `pattern` olinadi. Naqsh `symbol` nomi bilan ham qaytadi. Yetishmaydigan xususiyat `null` bo‘ladi. Namuna yozuvlarida `source=sample`, provayderdan olinganlarida `source=marketapp`. `busy` Gifty ichidagi bandlikni bildiradi.

| Parametr | So‘rov mazmuni |
|---|---|
| `gift_type`, `model`, `backdrop`, `pattern` | Xususiyatlar bo‘yicha aniq moslik. `symbol` bilan birga yuborilsa `pattern` bilan teng bo‘lsin |
| `q` | Nom, model, raqam, manzil, fon yoki naqshning bir qismi |
| `days` | 1–180 kun, taklifning minimal va maksimal muddatiga mos keladi |
| `min_uzs`, `max_uzs` | Kunlik narx chegaralari, butun so‘m |
| `min_xtr`, `max_xtr` | Kunlik Stars narxi chegaralari |
| `collection_address` | Marketapp’dagi TON kolleksiyasi manzili, faqat jonli katalog uchun |
| `limit` | Marketapp sahifasidagi takliflar soni 1–100, odatiy qiymat 10 |
| `include_sellable` | Odatiy qiymat `false`. `true` uchun operator ruxsati talab qilinadi |
| `sort_by` | `price_per_day`, `min_price`, `duration_asc`, `duration_desc`, `item_num_asc`, `item_num_desc`, `recently_touch` |
| `cursor` | Navbatdagi sahifa. Oldingi filtrlar saqlanadi |

Model, fon, naqsh, kolleksiya va saralash Marketapp’ga uzatiladi. Qolgan tekshiruvlar olingan sahifada bajariladi. `items` bo‘sh bo‘lib `cursor` kelsa, keyingi sahifani ham oling. `facets` shu sahifaning xususiyatlarini bildiradi. `GET /v1/gifts/{item}` va narx so‘rovi uchun avval katalogni oling. Taklif besh daqiqa saqlanadi.

## Narx va ijara

`GET /v1/me` kanal, mavjud to‘lov usullari, savdo holati, xizmat haqi va chegirma bosqichlarini beradi. `POST /v1/quote` uchun `item` va `days` yuboring. Ixtiyoriy `?currency=UZS` yoki `?currency=XTR` bitta hisobni qaytaradi. Telegram’da faqat XTR va `methods=["stars"]`, mustaqil saytda faqat UZS qaytadi. Ikkala hisob faqat Telegram’dan tashqari mahalliy demoda birga ko‘rinadi. Buyurtmada `methods` ro‘yxatidagi usulni tanlang.

| Ijara muddati | Chegirma | Kuniga 10 000 so‘m, xizmat haqi 0 |
|---|---:|---:|
| 1–15 kun | 0% | 15 kun = 150 000 so‘m |
| 16–25 kun | 15% | 16 kun = 136 000 so‘m |
| 26–50 kun | 20% | 26 kun = 208 000 so‘m |
| 51 kun va ko‘proq | 25% | 51 kun = 382 500 so‘m |

Butun muddat uchun eng yuqori mos chegirma bir marta olinadi. Shu sababli 26 kunlik jami narx 25 kunlikdan kam chiqishi mumkin. Birinchi navbatda nanoTON kunlik narxi operator kursi bilan butun so‘m yoki Stars’ga yuqoriga yaxlitlanadi. So‘ng kunlar soniga ko‘paytiriladi va chegirma hisoblanadi. Chegirmadan keyingi narx eng yaqin butun birlikka yaxlitlanadi, aynan yarim bo‘lsa yuqoriga. Alohida xizmat haqi oxirida qo‘shiladi. Marketapp o‘z chegirmasini bersa ham xaridor chegirmasi o‘zgarmaydi. Kursni, provayder xarajatlarini va eng katta chegirmadagi foydani operator nazorat qiladi.

`POST /v1/orders` so‘rovida mijoz ko‘rgan yakuniy `total`, `item` va `days` majburiy. Telegram’da `method=stars`, mustaqil saytda `click` yoki `payme` qo‘llanadi. Sotilishi mumkin bo‘lgan taklifda mijoz erta tugashga rozi bo‘lgach `accept_early_end=true` yuboring. Usul ko‘rsatilmasa server kanaldagi birinchi mavjud usulni tanlaydi. `Idempotency-Key` 12–100 belgidan iborat bo‘lsin. Bir xaridni qayta so‘raganda shu kalitni saqlang. So‘rov tarkibi o‘zgarsa yangi kalit yarating. Server narxni qayta hisoblaydi. Kelishmovchilikda `409` qaytadi.

`GET /v1/orders` o‘zining oxirgi 100 ta buyurtmasini, `GET /v1/orders/{oid}` shulardan birining tafsilotini beradi. Boshqa mijoz buyurtmasi uchun 404 qaytadi. `POST /v1/orders/{id}/cancel` faqat `reserved` holatida ishlaydi. Operator tasdig‘i va provayder tekshiruvidan keyin `active` holatida `POST /v1/profile/connect` orqali shaxsiy tasdiqni boshlang. `GET /v1/profile/status` natijasini tekshiring. Profil tasdiqlangach `POST /v1/orders/{id}/display` so‘rovini yuboring. `POST /v1/profile/disconnect` bog‘lanishni uzadi. Ulash, ko‘rsatish va uzish uchun alohida rozilik bilan `{"consent":true}` yuboriladi. [Limitlar, hodisalar va operator hisobi](marketapp-v5.md) bo‘limini ko‘ring. Sinov rejimida `POST /v1/orders/{id}/demo` to‘lovsiz namunani faollashtiradi.

## Kirish va to‘lovlarni ulash

- Demo faqat lokal sinov uchun. `X-Demo-ID` ixtiyoriy, standart raqami 1.
- Mini App `APP_URL` domenida [bir martalik kirish](security.md) orqali Bearer sessiya oladi. Himoyalangan POST uchun yangi `X-Request-ID` bering. Jonli bot va Mini App ichida raqamli ijara uchun faqat Stars. Boshqa to‘lov sahifasiga havola berilmaydi.
- Mustaqil sayt `WEB_URL` domenida ishlaydi. Ikkala domen HTTPS orqali ishlashi va farq qilishi kerak. Reverse proxy dastlabki `Host` sarlavhasini saqlaydi. BotFather’da Telegram Login ruxsatli manzillariga `WEB_URL` kiriting, RS256 tanlang va `TELEGRAM_CLIENT_ID` ni sozlang. `GET /v1/web/login` orqali olingan `nonce` bilan kirish boshlanadi. `POST /v1/web/login` orqali `id_token` tekshiriladi. Veb-sessiya bir soat amal qiladi. Brauzerning yozish so‘rovlarida saytning o‘z `Origin` qiymati talab etiladi. `POST /v1/web/logout` sessiyani yopadi.
- Click SHOP uchun `CLICK_MERCHANT_ID`, `CLICK_SERVICE_ID`, `CLICK_SECRET` kerak. Prepare va Complete so‘rovlarini `https://shop.example.org/payments/click` manziliga yo‘naltiring. `merchant_trans_id` buyurtma identifikatori. So‘rov form-urlencoded ko‘rinishida, summa so‘mda. `Prepare` bosqichidan keyin 15 daqiqalik muddat bor.
- Payme Merchant API uchun `PAYME_MERCHANT_ID`, `PAYME_LOGIN` va `PAYME_KEY` kerak. Hisob maydoni `order_id` matn bo‘lsin. JSON-RPC manzili `https://shop.example.org/payments/payme`. Summa tiyinda. CheckPerformTransaction, CreateTransaction, PerformTransaction, CancelTransaction, CheckTransaction va GetStatement qo‘llangan. Tranzaksiya yaratishdan boshlab 12 soatgacha bandlik saqlanadi.
- Misol domenlarini almashtiring. To‘lov tizimlari bilan shartnoma, tegishli xizmatga ruxsat, kassa, fiskal chek talablari va qaytarish tartibini xizmatlar bilan tekshiring. Fiskal chek chiqarish bu kodga kirmaydi. Savdo yoqilganda to‘lov havolalari xizmatlarning ishchi manzillariga olib boradi. Sandbox kalitlarini ishchi bazaga ulamang. Avval ajratilgan muhitda, haqiqiy imzo va avtomatik yuborishsiz provayder sinovlaridan o‘ting.
- Brauzer qaytish havolasi faqat buyurtmalarni ochadi. To‘lov tasdig‘i provayderdan keladi. Operator imzosi alohida qadam. [Operator qo‘llanmasi](operations.md) qaytarish va istisnolarni tushuntiradi.

[Telegram Login](https://core.telegram.org/bots/telegram-login) · [Telegram Stars](https://core.telegram.org/bots/payments-stars) · [Click](https://docs.click.uz/) · [Payme](https://developer.help.paycom.uz/) · [Marketapp](https://api.marketapp.org/docs/)


## Operator va mavjudlik

Panelning HTTP yo‘llari, tranzaksiyani tasdiqlashdan oldingi tekshiruvlar va ushbu versiyadagi cheklovlar [Studio qo‘llanmasida](studio.md) berilgan. Provayder shartnomasini jonli tasdiqlash hali kerak. Maxsus kunlik narx berilgan bo‘lsa, chegirma aynan shu narxga qo‘llanadi. Buyurtma paytida server manzil va shartlarni qayta tekshiradi. Faqat TON katalogida uchragan ID uchun hisob berilmaydi.
