// 記事を最後まで読んだら1回だけ記録する。20秒より早く最後まで飛ばしたときは数えない
(() => {
    const article = document.querySelector('.article'), end = document.querySelector('.back-end');
    const start = Date.now();
    let timer = null;
    const io = new IntersectionObserver(([e]) => {
        clearTimeout(timer);
        if (!e.isIntersecting) return;
        timer = setTimeout(() => {
            io.disconnect();
            track('article_read', { article_slug: article.dataset.slug });
        }, Math.max(0, 20000 - (Date.now() - start)));
    });
    io.observe(end);
})();
