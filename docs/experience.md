# Gifty 5.3 — Seasonal, smooth Mini App

## Dizayn

- Qurilmaning mahalliy sana-vaqti ishlatiladi. Shimoliy yarim shar, jumladan O‘zbekiston uchun qish dekabr–fevral; bahor mart–may; yoz iyun–avgust; kuz sentabr–noyabr. Geolokatsiya va alohida server so‘rovi yo‘q. Soat 06:00, 10:00, 17:00 va 19:00 chegaralarida rang ohangi o‘zgaradi; yorug‘ matn kontrasti saqlanadi. Ochiq ilova har daqiqa va qayta fokusda mavsumni tekshiradi.
- Mavsumiy gradientlar, iOS glass-inspired yuzalar, birinchi oltita kartaning 310 ms yumshoq kirishi, tugma bosilishi va dialog ochilishi. Har bir karta ustida og‘ir jonli backdrop blur ishlatilmaydi. Qidiruv 220 ms debounced; eski javob yangi sahifaga yozilmaydi. Rasmlar lazy va asinxron decode qilinadi.
- Original animatsiya: `app/web/loading.mp4`, H.264, 288×288, 48 kadr, 24 fps, taxminan 2 soniya, 41,116 bayt, ovozsiz. `loading.webp` — 5,980 bayt fallback. Video faqat kutish 180 ms dan oshganda ulanadi; so‘rov tugashi bilan to‘xtaydi va dekoder bo‘shatiladi. MVP darajasidagi animatsiya, iOS autoplay yoki codec ishlamasa poster va mazmunli holat matni qoladi. Reduced-motion va Data Saver video yuklamaydi. Sun’iy kutish qo‘shilmagan.
- Telegram SDK va web login SDK tartiblangan defer bilan chaqiriladi. CSS, shrift va mahalliy JS alohida versiyalangan. Shrift preload; TonConnect faqat kerak bo‘lganda yuklanadi.

## Keshlash chegarasi

| Ma’lumot | Siyosat |
|---|---|
| `/v1/ton/nfts?...` | Faqat joriy tab RAM, 45 s absolute TTL, 12 sahifa LRU, tartiblangan query kaliti, bir xil parallel so‘rov birlashtiriladi |
| Marketapp ijara taklifi, tekshiruv, quote, buyurtma, to‘lov, admin, autentifikatsiya | HTTP no-store, frontend cache yo‘q; muvaffaqiyatsiz yoki ruxsat rad etilgan javoblar keshlanmaydi |
| UI fayllari, `?v=5.3.0` | Faqat nomi aniq allowlistdagi ommaviy assetlar; 1 yil immutable, ETag, 304 va video range 206 |
| Versiyasiz UI va mahalliy ommaviy NFT rasmlari | 1 soat, must-revalidate |
| HTML va qolgan javoblar | no-store |

Qo‘lda qayta urinish, sessiya almashishi, logout yoki 401/403 keshni bo‘shatadi.
In-flight so‘rov eski avlodga tegishli bo‘lsa keshga keyin yozilmaydi.
Service Worker, sessiya/quote uchun disk keshi va offline buyurtma rejimi qo‘shilmagan.
Keyingi asset relizida **barcha** `5.3.0` versiya querylari, `experience.VERSION` va backend allowlist versiyasini birga oshiring. Kod mazmuni o‘zgarsa immutable URL qayta ishlatilmasin.

## Sinov

Mavjud Python/Node muhitida, loyiha ildizidan:

```sh
python -m unittest discover -s tests -v
node tests/ui.cjs
node tests/experience.cjs
ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate,nb_frames:format=duration,size -of json app/web/loading.mp4
```

Brauzer uchun alohida optional sandbox skripti:

```sh
python tests/studio.py 8791
# Ikkinchi terminalda, Playwright va haqiqiy Chromium oldindan mavjud bo‘lsa:
python tests/browser53.py --port 8791 --chromium /path/to/chromium --screenshots /tmp/gifty-screens
```

Skript faqat localhost orqali ishlaydi; tashqi resurslar bloklanadi. Joriy muhitda Chromium wrapper bor, lekin binary yo‘q; shu sababli brauzer skripti ishga tushmadi. Telegram iOS/Android WebView autoplay, real FPS va cold/warm load tezligi hali real qurilmada o‘lchanmagan. Mock va media decode natijalarini real qurilma kafolati sifatida qabul qilmang.

## Video yaratish

Video Blender va FFmpeg bilan mutlaqo mahalliy original 3D sovg‘a sahnasidan render qilindi. Runtime uchun Blender yoki FFmpeg talab qilinmaydi; tayyor media repo ichida. Qayta yaratish (oldindan mavjud Blender + FFmpeg):

```sh
blender -b -t 6 --factory-startup -P scripts/render_loader.py -- /tmp/gifty-frames-hq
mkdir -p /tmp/gifty-frames-loop
python - <<'PY'
from pathlib import Path
frames = sorted(Path('/tmp/gifty-frames-hq').glob('frame-*.png'))
assert len(frames) == 16
for i, src in enumerate(frames + frames[:2]):
    dest = Path('/tmp/gifty-frames-loop') / f'{i:02d}.png'
    dest.unlink(missing_ok=True)
    dest.symlink_to(src)
PY
ffmpeg -y -framerate 8 -i /tmp/gifty-frames-loop/%02d.png \
  -vf "hqdn3d=4:3:7:5,minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,trim=duration=2,setpts=PTS-STARTPTS" \
  -c:v libx264 -profile:v baseline -level 3.0 -crf 24 -pix_fmt yuv420p -movflags +faststart -an app/web/loading.mp4
ffmpeg -y -i app/web/loading.mp4 -frames:v 1 -c:v libwebp -quality 86 app/web/loading.webp
```

## Saqlangan xavfsizlik

Marketapp va TON katalogi ajratilgan; sotilishi mumkin bo‘lgan takliflar uchun avvalgi rozilik va qayta tekshiruvlar o‘zgarmagan. Telegram bot/Mini App ichida digital ijara faqat Stars. Username/number aktivatsiyasi yopiq; haqiqiy ijara, transfer, to‘lov yoki production deploy bajarilmagan.

### 5.3 tekshiruv qaydi (2026-12-26)

- Python HTTP/mock suite: **128/128** muvaffaqiyatli, shu jumladan asset ETag, 304, 206 va API/root no-store.
- Mini App mock DOM: **15/15** muvaffaqiyatli; yangi tekshiruvlar haqiqiy JS’da cache hit/refresh, eski javob race va ijara takliflariga har safar serverdan murojaatni qamradi.
- Experience tests: **4/4** guruh; 12 oy, 10 vaqt chegarasi, kesh TTL/LRU, ikki instance, retry, private endpointlar, sekin/tez yuklanish, reduced-motion, Data Saver, autoplay rad etilishi.
- MP4 decode: FFmpeg xatosiz; H.264, 48 kadr, audio kanal yo‘q.
- Chromium smoke: **bloklangan**, vizual layout, haqiqiy autoplay va real qurilmada performance tasdiqlanmagan.
