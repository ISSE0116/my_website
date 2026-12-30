// 撮影地の地図。近い写真は1つの点にまとめ、枚数を出す。拡大すると分かれる
window.initMap = function () {
    const { id, photos, base, text } = window.MAP;
    const near = document.getElementById('near');
    const el = (tag, cls, text) => Object.assign(document.createElement(tag), cls ? { className: cls } : {}, text ? { textContent: text } : {});
    const picked = photos.find(p => p.id === location.hash.slice(1));
    const map = new google.maps.Map(document.getElementById('map'), {
        zoom: 5, center: { lat: 36.5, lng: 136 }, mapId: id, colorScheme: 'DARK',
        disableDefaultUI: true, zoomControl: true
    });
    if (picked) { map.setCenter(picked); map.setZoom(9); }
    else {
        const b = new google.maps.LatLngBounds();
        photos.forEach(p => b.extend(p));
        map.fitBounds(b, 40);
    }

    function list(group) {
        near.querySelector('h2').textContent = (group.length === 1 ? text.near1 : text.near).replace('{}', group.length);
        near.querySelector('.near-grid').replaceChildren(...group.map((p, i) => {
            const a = el('a'), img = el('img', !i && p.h > p.w ? 'tall' : '');
            a.href = base + '/list#' + p.id;
            img.alt = p.title; img.width = p.w; img.height = p.h; img.sizes = i ? '30vw' : '(max-width: 800px) 95vw, 40vw'; img.srcset = p.srcset; img.src = p.src;
            a.append(img, el('strong', '', p.title), el('span', '', p.date));
            return a;
        }));
    }

    // 緯度経度を、今の縮尺での画面上の位置(px)に直す
    const px = (p, z) => {
        const k = 256 * 2 ** z / (2 * Math.PI), s = p.lat * Math.PI / 180;
        return [k * p.lng * Math.PI / 180, -k * Math.log(Math.tan(Math.PI / 4 + s / 2))];
    };
    let pins = [], chosen = picked || photos[0], zoom = null;
    function draw() {
        const z = map.getZoom();
        if (z == null || z === zoom) return;
        zoom = z;
        pins.forEach(p => { p.mark.map = null; });
        const groups = [];
        photos.forEach(p => {
            const [x, y] = px(p, z), g = groups.find(g => Math.hypot(g.x - x, g.y - y) < 26);
            if (g) g.photos.push(p); else groups.push({ x, y, photos: [p] });
        });
        pins = groups.map(g => {
            const n = g.photos.length, pin = el('div', 'pin' + (n > 1 ? ' many' : ''));
            pin.append(el('span', '', n > 1 ? String(n) : ''));
            const mark = new google.maps.marker.AdvancedMarkerElement({
                map, position: g.photos[0], content: pin, gmpClickable: true, title: n > 1 ? text.more.replace('{t}', g.photos[0].title).replace('{}', n - 1) : g.photos[0].title
            });
            const o = { g, pin, mark };
            mark.addListener('click', () => {
                chosen = g.photos[0];
                select();
                track('map_pin', { photo_title: chosen.name.slice(0, 100), photo_count: n });
            });
            return o;
        });
        select();
    }
    function select() {
        pins.forEach(o => {
            const on = o.g.photos.includes(chosen);
            o.pin.classList.toggle('on', on);
            o.mark.zIndex = on ? 2 : 1;
            if (on) list([chosen, ...o.g.photos.filter(p => p !== chosen)]);
        });
    }
    map.addListener('idle', draw);
};
