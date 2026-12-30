// 訪問者のおおよその都市を IPinfo に問い合わせ、GA4 に送る。IPアドレス自体は送らない
// ・時間帯の設定が日本の人だけ（海外の人の IP アドレスを外部のサービスに渡さないため）
// ・3秒以上見た人だけ、1回の訪問につき1回
(() => {
    if (window.isBot) return;
    if (Intl.DateTimeFormat().resolvedOptions().timeZone !== 'Asia/Tokyo') return;
    const KEY = 'place-sent';
    try { if (sessionStorage.getItem(KEY)) return; } catch { return; }
    setTimeout(async () => {
        if (document.hidden) return;
        try {
            sessionStorage.setItem(KEY, '1');
            const r = await fetch('https://ipinfo.io/json', { signal: AbortSignal.timeout(5000), referrerPolicy: 'no-referrer' });
            if (!r.ok) return;
            const p = await r.json();
            if (p.city) gtag('event', 'visitor_place', { ip_city: p.city, ip_region: p.region, ip_country: p.country });
        } catch { /* 広告ブロックなどで取れないときは何もしない */ }
    }, 3000);
})();
