# Gifty operatori uchun yo‘riqnoma

[Admin paneli va mahalliy sinov](studio.md) · [Audit natijasi](Gifty-Rent-Audit-v5.2.md) · [Marketapp va hisobni solishtirish](marketapp-v5.md)

Admin panelida vaqtincha yopish ikkita usulda bajariladi. Texnik rejim foydalanuvchiga maxsus xabar beradi. Savdo pauzasi katalogni ochiq qoldiradi. Ikkalasi ham yangi buyurtma va yangi to‘lovni to‘xtatadi. Boshlangan to‘lovlar va amaldagi ijara bo‘yicha majburiyatlar saqlanadi. Sozlamalarni orqaga qaytarish uchun eski qiymatlarni qayta kiriting va tarixni tekshiring. Operator tranzaksiyani tayyorlash jarayonida uzilib qolsa, aynan shu buyurtma bo‘yicha 20 daqiqalik himoya muddati bor. Hali natijasi noma’lum imzoni takrorlamang.


## Buyurtma holatlari

| Holat | Nima qilish kerak |
|---|---|
| `reserved` | Hisob 10 daqiqa ochiq. Xaridor bekor qilishi mumkin. Bu faqat Gifty ichidagi band. |
| `checkout` | To‘lov boshlandi. Click yoki Stars uchun 15 daqiqa, Payme uchun tranzaksiya yaratilganidan 12 soatgacha tasdiq kutiladi. |
| `paid` | Tizim so‘m yoki Stars to‘lovini tasdiqladi. Operator Marketapp taklifini tekshiradi. Taklif yo‘qolgan bo‘lsa tranzaksiya tayyorlamay to‘lovni qaytaradi. |
| `signing` | Provayder tranzaksiya shakllantirdi. Bu mablag‘ sarflanganini bildirmaydi. Panelda to‘lovning ochiq tranzaksiya hashini yuboring va Marketapp ijara holatini tekshiring. Ikkinchi marta imzolamang. |
| `active` | TonAPI orqali tranzaksiya tekshirildi va Marketapp ijarasi mos keldi. Mijoz profilni ulashi mumkin. Ijara vaqti shu paytda allaqachon boshlangan bo‘lishi mumkin. |
| `displaying`, `shown` | Ulanish so‘rovi bajarilmoqda yoki provayder uni tasdiqlagan. Foydalanuvchi Telegram’da tekshiradi. |
| `review` | Vaqt, narx, profilga ulash natijasi yoki boshqa ma’lumot noaniq. Buyurtma qulflanadi. Markaziy yordam xizmati va provayder orqali tekshiruv kerak. |
| `refunding`, `refunded` | Qaytarish yuborildi yoki qaytarish qayd etildi. Aloqa uzilsa tranzaksiyalar tarixini tekshirmasdan takrorlamang. |
| `expired`, `cancelled`, `finished` | Band vaqti o‘tgan, mijoz bekor qilgan yoki ijara tugagan. |

## So‘m to‘lovlarini boshqarish

Mustaqil saytda Click va Payme ro‘yxatga olinganidan keyin [ulash ko‘rsatmalari](renter-api.md) bo‘yicha callback manzillarini sozlang. `ENABLE_SALES=no` yangi xaridlarni yopadi. Boshlangan hisoblarning yakuniy xabarlari qayta ishlanadi. Mavjud `checkout` yozuvlari tugamaguncha servislarni ishlating va amaldagi rekvizitlarni saqlang.

1. `paid` holati yangi UZS buyurtmasini operator navbatiga qo‘shadi. Ishchi jarayon Telegram’da operatorni xabardor qiladi. Xabar kelmasa ham navbatni tekshiring. Tarmoq uzilsa xabar takrorlanishi mumkin.
2. Buyurtmaning to‘liq ID’si, provayder tranzaksiyasi, summa va to‘lov holatini merchant kabineti bilan solishtiring. To‘lov miqdori `orders.total` da butun so‘m, `payments.amount` da tiyin. Pul qaytarilgan yoki bahsli bo‘lsa hamyonni imzolamang.
3. Xizmat bajarilmasa, so‘mdagi pulni provayder orqali qaytaring. Stars tugmasi faqat Stars buyurtmasida ishlaydi. Payme CancelTransaction tasdiqlangan, hali imzolashga o‘tmagan buyurtmani `refunded` qiladi. Imzolash boshlanganidan keyin avtomatik bekor qilish yopiladi. Avval Marketapp va hamyon tarixini tekshiring.
4. Click’ning yakunlangan to‘lovi va murakkab holatlar uchun avtomatik qaytarish mavjud emas. Bunday holatda savdoni yoping. Operatsiyani kabinet orqali qaytaring, tasdiqni yozib oling va bazadagi holatni vakolatli mutaxassis bilan solishtiring. Qaytarilgan buyurtmani navbatdan qayta imzolamang. Ishchi savdodan oldin ushbu tartibni sinovdan o‘tkazing.

## Muammoli operatsiyalar

- Telegram javobi takror kelsa bitta charge bir marta qayd etiladi. Kechikkan, summa yoki foydalanuvchi mos bo‘lmagan to‘lovlar `exceptions` jadvaliga yoziladi. Operatorga xabar yuborishga harakat qilinadi. Tasdiqlanmagan kirimni `GET /v1/operator/exceptions` orqali toping. Ortiqcha Stars kirimini qaytarish uchun `POST /v1/operator/exceptions/{ref}/refund` ishlatiladi. Qaytarish operator tasdig‘iga bog‘liq. Telegram’dagi tranzaksiyalar tarixini taqqoslang. Zarur bo‘lsa vakolatli operator rasmiy [refundStarPayment](https://core.telegram.org/bots/api#refundstarpayment) orqali aynan shu to‘lovni qaytaradi.
- Operator imzo oynasidan chiqqanida buyurtma `signing` holatida qoladi. Telegram yoki brauzerning qaytish oynasi to‘lov dalili bo‘la olmaydi. TonAPI dalili bo‘lmaguncha ijara ochilmaydi. Tranzaksiya muddati tugab, yana besh daqiqa o‘tgach, ijara topilmasa qaytarish imkoniyati paydo bo‘ladi. Avval hamyon tarixini va provayder yozuvlarini mustaqil tekshiring. Shubha bo‘lsa kuting.
- Faol ijara bo‘la turib profilga ulash ishlamasa, Marketapp javobidagi kutish muddatini hurmat qiling. Boshqa Telegram ID qaytsa, yordam menyusidan ulanishni uzing va to‘lovchi akkaunt bilan tasdiqlang. Telegram login havolasini boshqa odamga yubormang.
- `review`, uzoq qolgan `displaying`, `refunding` yoki `exceptions` uchun pilot versiyada avtomatik yakunlash mavjud emas. Mijozdan faqat buyurtma identifikatorini so‘rang. Provayder va Telegram yozuvlarini tekshirib, qaror hamda dalilni qayd qiling. Noma’lum operatsiyani qayta yubormang.
- Yangi to‘lovni to‘xtatish uchun `ENABLE_SALES=no` qiling va API hamda botni yangi sozlama bilan qayta ishga tushiring. Qabul qilingan buyurtmalarni kuzatishda davom eting.
- `/health` faqat dastur ishlayotganini bildiradi. Bot uchun monitoring, disk bo‘sh joyi, navbatdagi eng eski buyurtma va zaxira nusxasini alohida kuzating.

## Ma’lumotlar va zaxira

Baza Telegram ID, buyurtma, xizmat narxi, provayder manzili, Telegram to‘lov raqami va holatni saqlaydi. Login ma’lumoti va maxfiy kalitlarni jurnallarga chiqarmang. Alohida xizmat uchun alohida hamyon va API tokeni ishlating. Marketapp’ga OAuth ulanishi, uning saqlanishi va uzish usulini xaridorga oldindan tushuntiring.

SQLite fayli barcha jarayonlar uchun bir diskda bo‘lishi kerak. Konteynerlar ishga tushganidan keyin quyidagi usul bilan nusxa yarating. So‘ng nusxani serverdan alohida himoyalangan saqlash joyiga ko‘chiring.

```sh
docker compose exec -T api python - <<'PY'
import sqlite3, os, datetime
source=sqlite3.connect(os.environ["DB_FILE"])
name="data/backup-"+datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%S")+".sqlite3"
target=sqlite3.connect(name)
source.backup(target)
assert target.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
target.close()
source.close()
print(name)
PY
```

Tiklashda savdoni yoping va uch jarayonni to‘xtating. Amaldagi bazani asrang. Nusxani yangi manzilga tiklab, yaxlitligini tekshiring va `DB_FILE` ni shu manzilga yo‘naltiring. Avvalgi nusxadan keyingi Click, Payme va Telegram to‘lovlari, bekor qilishlar, qaytarishlar va Marketapp ijaralarini solishtiring. Eskirgan polling offset yoki buyurtma holatidan qayta mablag‘ sarflamang.

## API chegaralari

Mini App `POST /v1/auth/telegram` uchun bir martalik `X-Telegram-Init-Data` yuboradi. Keyin Bearer sessiya va har bir himoyalangan POST uchun yangi `X-Request-ID` kerak. [Kirish, vakolat va webhook tartibi](security.md) bilan tanishing. Buyurtma yaratishda `Idempotency-Key` sarlavhasi va `item`, `days`, `total` maydonlari kerak. `total` xaridor ko‘rgan yakuniy butun so‘m yoki Stars summasi. `method` orqali to‘lov usuli beriladi. Mustaqil sayt Telegram Login sessiyasi bilan ishlaydi. Server mustaqil hisoblab, mos kelmasa rad etadi. Bir xil amalni tarmoq xatosidan so‘ng takrorlashda avvalgi kalitni saqlang.

Operator yo‘llari faqat `ADMIN_ID` uchun. Hamkorlarga alohida vakolat berish, ularga balans yuritish, keng miqyosdagi yuklama va uzluksiz ishlash bu dastlabki versiyada sinovdan o‘tmagan. Rasm manzili sovg‘a nomi va raqamidan tuziladi. Fragment rasmi ochilmasa, o‘rnida sovg‘a belgisi chiqadi.
