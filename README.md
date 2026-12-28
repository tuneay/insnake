# Insnake

Instagram bağlantısını alıp videoyu MP4 olarak indiren, parolalı küçük bir web uygulaması.
Yalnızca girişsiz görülebilen gönderilerde çalışır. Hazırlanan dosyalar sunucuda yaklaşık 15 dakika
tutulur, sonraki indirmede silinir. Yalnızca indirme hakkınız olan videolar için kullanın.

## Render'da yayınlama

1. Bu klasörü bir GitHub deposuna gönderin.
2. render.com'da **New > Blueprint** ile depoyu seçin; ayarlar `render.yaml` dosyasından gelir.
3. Kurulum bitince servisin **Environment** sayfasında `APP_PASSWORD` değerini görün. Giriş parolanız odur.

İndirme bir gün bozulursa önce **Manual Deploy > Clear build cache & deploy** deneyin; yt-dlp'nin son sürümünü kurar.

## Yerelde çalıştırma

    pip install -r requirements.txt   # ffmpeg de kurulu olmalı
    APP_PASSWORD=deneme gunicorn app:app --workers 1 --threads 8 --timeout 300
