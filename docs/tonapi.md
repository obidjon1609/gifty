# Gifty 3.0 · TonAPI katalogi

Gifty’ning bosh sahifasi `GET /v1/ton/nfts` bilan ochiladi. Dastlabki to‘plamda 124 kolleksiyadan 33 024 ta Telegram sovg‘asi bor. `GET /v1/gifts` ijara takliflari uchun saqlangan. Demo ijara bo‘limidagi 12 yozuvda sinov narxlari bor. Ishchi rejimda bu bo‘limga Marketapp takliflari keladi.

## Ma’lumot manbasi

Manba [TonAPI mainnet](https://tonapi.io/v2/openapi.json). [Fragment Gift Minter hisobining NFT’lari](https://tonapi.io/v2/accounts/EQAVgTYjmtsV3VnfkMZB-e_TEs_rhmTyGPTD5fzp2V5sBwm6/nfts?limit=100&offset=0) bo‘yicha 34 sahifadan 34 000 yozuv o‘qilgan. 973 ta takror va 3 ta shartlarga mos kelmagan yozuv chiqarildi. Nusxa olingan vaqt `GET /v1/ton/stats` da UTC bilan ko‘rsatiladi. Bu bitta ommaviy hisobdan boshlangan to‘plam. TON bo‘yicha umumiy son yoki mavjud ijara soni shu bilan cheklanmaydi.

`app/tondata.json` ichidagi `fields` tartibi `rows` qiymatlarini tushuntiradi. Rasm va naqshlar aynan o‘sha NFT’ga tegishli. Tanlashda TonAPI’ning `verified=true` va `trust=whitelist` maydonlari, Fragment rasm manzili, nomdagi raqam, kolleksiya va NFT manzillari, model, fon va naqsh tekshiriladi. NFT manzili hamda tur va raqam juftligi takrorlanmaydi. Birinchi 24 ta rasm TonAPI bergan Tonkeeper keshidan nusxalangan. Qolganlari tashqi manzillardan yuklanadi. Rasm ishlamasa umumiy belgi chiqadi. Tijoriy tarqatishdan oldin manba va kontent huquqlarini tekshiring.

## Sinash

[Asosiy qo‘llanma](../README.md) bo‘yicha lokal serverni yoqing. Birinchi katalog so‘rovida alohida SQLite indeksi yaratiladi. Keyingi so‘rovlar undan o‘qiladi.

```sh
curl -s http://127.0.0.1:8000/v1/ton/stats
curl -sG http://127.0.0.1:8000/v1/ton/nfts \
  --data-urlencode 'gift_type=Plush Pepe' --data-urlencode 'model=Emo Boi' \
  --data-urlencode 'backdrop=Dark Lilac' --data-urlencode 'pattern=Crusader' \
  --data-urlencode 'q=1273' --data-urlencode 'facets=false'
curl -s 'http://127.0.0.1:8000/v1/ton/nfts?offset=33000&limit=24&facets=false'
```

Barcha yo‘llar `GET`. Jonli serverda mavjud [autentifikatsiya](renter-api.md) ishlatiladi. `/docs` va `/openapi.json` lokal serverda ochiladi. So‘rovlarning masofaviy qismi faqat server orqali TonAPI’ga ulanadi.

| API yo‘li | Vazifa |
|---|---|
| `/v1/ton/stats` | Indeksdagi Telegram sovg‘alarining jami, kolleksiya bo‘yicha soni, birinchi nusxa va oxirgi yangilanish |
| `/v1/ton/nfts` | Saqlangan Telegram sovg‘alarini butun indeks bo‘yicha filtrlash |
| `/v1/ton/nfts/{address}` | Indeksdagi NFT tafsiloti va Telegram hamda Tonviewer havolalari |
| `/v1/ton/nfts/{address}/offer` | Ishchi rejimda Marketapp’dagi aynan shu manzilga mos taklifni tekshirish |
| `/v1/ton/collections` | TonAPI’ning umumiy kolleksiyalar ro‘yxati, barcha turlar |
| `/v1/ton/collections/{address}/items` | Berilgan kolleksiyaning NFT’lari, TonAPI’dan jonli |
| `/v1/ton/items/{address}` | Ixtiyoriy NFT, jumladan kolleksiyasiz buyum ham, TonAPI’dan jonli |
| `/v1/ton/archive` | Mahalliy indeksdagi sovg‘alar va import qilingan boshqa TON NFT’lari. `collection_address` bilan toraytirish mumkin |

`offset` noldan boshlanadi, `limit` 1 dan 100 gacha, standart qiymati 24. `next_offset` qiymatini keyingi so‘rovga uzating. U `null` bo‘lsa, joriy tanlov yakunlangan. `/v1/ton/nfts` uchun `q`, `gift_type`, `collection_address`, `model`, `backdrop`, `pattern` yoki `symbol`, `facets` va `sort` ishlaydi. Raqamli qidiruv aniq raqamni topadi. `sort` qiymatlari `default`, `number_asc`, `number_desc` va `name`. `total` tanlangan yozuvlar, `indexed` indeksdagi barcha sovg‘alar soni. `facets=false` variantlar ro‘yxatini tashlab ketadi. Manzil uchun raw yoki asosiy tarmoqdagi URL-safe EQ/UQ formatini ishlating.

## Katalogni kengaytirish

`TONAPI_TOKEN` ixtiyoriy. Bo‘sh bo‘lsa TonAPI’ning ochiq limiti ishlatiladi. Pulli tarifni ulashdan oldin hisobdagi limit va narxni tekshiring. HTTP 429 javobida kutish muddati va `Retry-After` qaytadi. Bir xil masofaviy so‘rov 45 soniyagacha keshlanadi. Indeksning o‘zida qidirish TonAPI kvotasini ishlatmaydi.

```sh
python -m app.ton_sync --source minter --pages 10
python -m app.ton_sync --source gifts --pages 20
python -m app.ton_sync --source all --pages 50
python -m app.ton_sync --source collection --address 0:46fa0e9a864014196a5e7d66f1f83ffdb10f2859bbf2ea9baeabbf14d9ce0d50 --pages 2
```

- `minter` ommaviy minter hisobidan yangi sovg‘alarni qidiradi. `gifts` bazadagi kolleksiyalarning o‘zini birma-bir o‘qiydi, shu jumladan boshqa hamyonlardagi sovg‘alarni.
- `all` TonAPI kolleksiyalarini va ularning buyumlarini sahifalab yuradi. Kolleksiyasiz buyumlar uchun alohida manzil kerak. `collection` bitta kolleksiyani oladi. Tekshiruvdan o‘tgan sovg‘alar asosiy katalogda ko‘rinadi. Qolgan kolleksiya yozuvlari xavfsiz hajmda `archive` uchun alohida saqlanadi. Ularning nom va atributlari uchinchi tomon matni, interfeysda HTML sifatida chiqarmang.
- `--pages` bir ishga tushirishdagi so‘rovlar sonini chegaralaydi. `--size` NFT sahifasini 1–100 oralig‘ida belgilaydi. `--repeat 1800` har bir guruhdan keyin 30 daqiqa kutib davom etadi. Qo‘lda davom ettirish uchun shu buyruqni takrorlang. `--reset` tanlangan manbaning sahifa hisoblagichini boshidan boshlaydi. Indeks o‘chmaydi.
- Dastur sahifani yozish va davom etish nuqtasini bitta tranzaksiyada saqlaydi. Manba aylanib chiqilgach `finished=true` chiqadi. TonAPI tartibi so‘rovlar orasida o‘zgarishi mumkin. To‘plam yig‘ilib boradi, sotilgan yoki ko‘chirilgan NFT avtomatik o‘chmaydi. Katta import disk, vaqt va kvota talab qiladi. Bir vaqtda bitta yangilovchi ishlating.
- Docker’da `docker compose --profile catalog up -d ton-sync` minterdan davriy yangilashni yoqadi. API va yangilovchi bir xil `DB_FILE` va diskdan foydalanishi zarur. `DB_FILE` oxiriga `.ton` qo‘shilgan fayl alohida indeksdir. Yangilangan indeksni saqlash kerak bo‘lsa, ushbu faylga ham SQLite backup bajaring.
- ChatGPT’dagi yopiq demo olingan nusxani ko‘rsatadi. Serverli versiyada yangi yozuvlar API orqali chiqadi. Demo katalogini yangilash uchun unga yangi to‘plamni joylash zarur.

## Ijara chegarasi

TonAPI ma’lumoti NFT egasining ijaraga ruxsatini anglatmaydi. `offer` yo‘li Marketapp’da kolleksiya, model, fon va naqsh bo‘yicha uch sahifagacha ko‘radi va NFT manzilini solishtiradi. `listed` taklif borligini, `busy` mahalliy bandlikni, `not_listed` mos taklif topilmaganini, `incomplete` qidiruv to‘liq tugamaganini, `demo` tekshirish o‘chiqligini bildiradi. Faqat haqiqiy taklif uchun [narx va buyurtma](renter-api.md) so‘raladi. So‘m, Stars va chegirma qoidalari avvalgidek saqlangan.
