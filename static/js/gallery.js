// 一覧の写真を大きく開く。開いている写真は URL の # に残るので、そのまま共有できる
(() => {
    const shots = [...document.querySelectorAll('.shot')];
    const byId = id => shots.findIndex(s => s.dataset.id === id);
    const $ = id => document.getElementById(id);
    const box = $('viewer'), img = $('v-img');
    const base = document.documentElement.lang === 'en' ? '/en' : '';
    let now = -1;

    function show(i, from) {
        now = (i + shots.length) % shots.length;
        const s = shots[now], d = s.dataset;
        img.removeAttribute('src');
        img.width = d.w; img.height = d.h; img.alt = d.title;
        img.src = d.full;
        $('v-title').textContent = d.title;
        $('v-sub').textContent = d.sub;
        $('v-sub').hidden = !d.sub;
        $('v-date').textContent = d.date;
        $('v-map').hidden = !('map' in d);
        $('v-map').href = base + '/map#' + d.id;
        history.replaceState(null, '', '#' + d.id);
        if (!box.open) box.showModal();
        box.scrollTop = 0;
        track('photo_open', { photo_title: d.name.slice(0, 100), photo_from: from });
    }
    // ほかのページから来たときは、どこから来たかを記録する
    const origin = () => {
        const r = document.referrer && new URL(document.referrer);
        return r && r.origin === location.origin ? { '/': 'top', '/map': 'map' }[r.pathname.replace(/^\/en(?=\/)/, '')] || 'link' : 'link';
    };
    function fromUrl(e) {
        const i = byId(location.hash.slice(1));
        if (i >= 0) show(i, e ? 'link' : origin()); else if (box.open) box.close();
    }

    shots.forEach((s, i) => s.addEventListener('click', e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        show(i, 'gallery');
    }));
    $('v-prev').addEventListener('click', () => show(now - 1, 'next'));
    $('v-next').addEventListener('click', () => show(now + 1, 'next'));
    $('v-map').addEventListener('click', () => track('photo_to_map', { photo_title: shots[now].dataset.name.slice(0, 100) }));
    $('v-close').addEventListener('click', () => box.close());
    box.addEventListener('keydown', e => {
        if (e.key === 'ArrowLeft') show(now - 1, 'next');
        if (e.key === 'ArrowRight') show(now + 1, 'next');
    });
    box.addEventListener('close', () => {
        history.replaceState(null, '', location.pathname);
        if (shots[now]) { shots[now].scrollIntoView({ block: 'nearest' }); shots[now].focus({ preventScroll: true }); }
    });
    window.addEventListener('hashchange', fromUrl);
    fromUrl();
})();
