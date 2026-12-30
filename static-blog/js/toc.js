// 読んでいる見出しを目次で示す
(() => {
    const links = [...document.querySelectorAll('.toc a')];
    if (!links.length) return;
    const heads = links.map(a => document.getElementById(a.hash.slice(1)));
    let now = null;
    const mark = () => {
        let i = heads.findLastIndex(h => h.getBoundingClientRect().top < 140);
        if (i < 0) i = 0;
        if (i === now) return;
        now = i;
        links.forEach((a, n) => n === i ? a.setAttribute('aria-current', 'location') : a.removeAttribute('aria-current'));
    };
    addEventListener('scroll', () => requestAnimationFrame(mark), { passive: true });
    mark();
})();
