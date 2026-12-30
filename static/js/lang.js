// 右上の言語ボタン。選んだ言語を覚え、開いている写真や地図の場所（#）も引き継ぐ
(() => {
    const a = document.querySelector('.lang');
    if (!a) return;
    a.addEventListener('click', () => {
        try { localStorage.setItem('lang', a.hreflang); } catch { /* 保存できない設定のとき */ }
        a.href = a.pathname + location.hash;
    });
})();
