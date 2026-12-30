#!/usr/bin/env python3
"""Notion の内容から静的ページを作る。dist/ は写真のサイト、dist-blog/ は技術ブログ。

  python build.py                    Notion から取得して作る
  python build.py --local FIXTURE    手元のデータ（photos.json / articles.json / images）で作る
"""
import argparse, hashlib, io, json, os, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from PIL import Image, ImageCms, ImageOps

try:  # iPhone の HEIC 形式も読めるようにする
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent
DIST, BLOG, CACHE = ROOT / "dist", ROOT / "dist-blog", ROOT / ".cache" / "images"
FULL, MID, THUMB = (1600, 80), (1080, 76), (640, 74)   # 長辺px, WebP品質
LIMIT_MB, WARN_MB = 245, 200                 # Free プランの上限は 250MB
SLUG = re.compile(r"[A-Za-z0-9_-]+")
JST = timezone(timedelta(hours=9))
warnings = []


def warn(msg):
    warnings.append(msg)
    print(f"::warning::{msg}" if os.getenv("GITHUB_ACTIONS") else f"警告: {msg}", file=sys.stderr)


# ---------- 通信 ----------
def http(url, method="GET", headers=None, body=None, tries=5):
    data = json.dumps(body).encode() if body is not None else None
    for n in range(tries):
        try:
            req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or n == tries - 1:
                raise SystemExit(f"取得に失敗しました: HTTP {e.code} {urllib.parse.urlsplit(url).netloc}{urllib.parse.urlsplit(url).path}")
            time.sleep(float(e.headers.get("Retry-After") or 2 ** n))
        except (urllib.error.URLError, TimeoutError) as e:
            if n == tries - 1:
                raise SystemExit(f"取得に失敗しました: {type(e).__name__} {urllib.parse.urlsplit(url).netloc}")
            time.sleep(2 ** n)


class Notion:
    def __init__(self, key):
        self.h = {"Authorization": f"Bearer {key}", "Notion-Version": "2022-06-28", "Content-Type": "application/json"}

    def call(self, method, path, body=None):
        return json.loads(http(f"https://api.notion.com/v1/{path}", method, self.h, body))

    def query(self, db):
        """Published にチェックがあるページだけを、新しい順に返す"""
        body = {"filter": {"property": "Published", "checkbox": {"equals": True}},
                "sorts": [{"property": "PublishedDate", "direction": "descending"}], "page_size": 100}
        while True:
            r = self.call("POST", f"databases/{db}/query", body)
            yield from r["results"]
            if not r.get("has_more"):
                return
            body["start_cursor"] = r["next_cursor"]

    def blocks(self, block_id):
        out, cursor = [], None
        while True:
            r = self.call("GET", f"blocks/{block_id}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
            for b in r["results"]:
                if b.get("has_children") and b["type"] not in ("child_page", "child_database"):
                    b["children_blocks"] = self.blocks(b["id"])
                out.append(b)
            if not r.get("has_more"):
                return out
            cursor = r["next_cursor"]


def plain(rich):
    return "".join(t["plain_text"] for t in rich or [])


def file_url(f):
    if not f:
        return None
    return (f.get(f.get("type", "")) or f.get("file") or f.get("external") or {}).get("url")


# ---------- 画像 ----------
def to_srgb(im):
    icc = im.info.get("icc_profile")
    if icc:
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                           ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, OSError):
            pass
    return im.convert("RGB")


def make_images(key, load, sizes, folder):
    """縮小した WebP を作る。撮影場所などの付帯情報は書き出さない。戻り値は [(URL, 幅, 高さ)]"""
    CACHE.mkdir(parents=True, exist_ok=True)
    out, im = [], None
    for px, q in sizes:
        h = hashlib.sha256(f"{key}|{px}|{q}".encode()).hexdigest()[:16]
        c = CACHE / f"{h}-{px}.webp"
        if not c.exists():
            if im is None:
                src = Image.open(io.BytesIO(load()))
                im = to_srgb(ImageOps.exif_transpose(src))
            s = im.copy()
            s.thumbnail((px, px), Image.LANCZOS)
            tmp = c.with_suffix(".tmp")
            s.save(tmp, "WEBP", quality=q, method=5)
            tmp.replace(c)
        (DIST / folder).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(c, DIST / folder / c.name)
        with Image.open(c) as t:
            out.append((f"/{folder}/{c.name}", *t.size))
    return out


# ---------- 写真 ----------
DMS = re.compile(r"""(\d+)°\s*(\d+)['′’]\s*([\d.]+)["″”]\s*([NSEW])""", re.I)


def parse_location(text):
    """「35.68, 139.76」か「35°40'52.3"N 139°46'01.5"E」を (緯度, 経度) にする"""
    text = (text or "").strip()
    d = DMS.findall(text)
    if len(d) == 2:
        v = [(int(a) + int(b) / 60 + float(c) / 3600) * (-1 if h.upper() in "SW" else 1) for a, b, c, h in d]
    else:
        v = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if len(v) == 2 and abs(v[0]) <= 90 and abs(v[1]) <= 180:
        return v
    return None


def show_date(s, fmt="%Y-%m-%d %H:%M"):
    """Notion の日時を日本時間で表す。日付だけなら日付だけを返す。"""
    if not s:
        return ""
    if len(s) == 10:
        return s
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(JST).strftime(fmt)


def notion_photos(n, db):
    for p in n.query(db):
        pr = p["properties"]
        files = pr["Photo"]["files"]
        yield {"id": p["id"], "title": plain(pr["Title"]["title"]), "title_en": plain((pr.get("Title_EN") or {}).get("rich_text")),
               "title_ja": plain((pr.get("Title_JA") or {}).get("rich_text")),
               "location": plain(pr["Location"]["rich_text"]),
               "date": (pr["PublishedDate"]["date"] or {}).get("start"), "file": files[0]["name"] if files else None,
               "top": bool((pr.get("Top") or {}).get("checkbox")),
               "key": f"{p['id']}|{urllib.parse.urlsplit(file_url(files[0])).path}" if files else None,
               "load": (lambda u=file_url(files[0]): http(u)) if files else None}


def build_photos(rows):
    out = []
    for r in rows:
        name = r["title"] or r["id"]
        if not r["load"]:
            warn(f"写真が入っていないため載せません: {name}")
            continue
        try:
            full, mid, thumb = make_images(r["key"], r["load"], (FULL, MID, THUMB), "photos")
        except (OSError, Image.DecompressionBombError) as e:
            warn(f"画像として読めないため載せません: {name}（{type(e).__name__}）")
            continue
        loc = parse_location(r["location"])
        if not loc:
            warn(f"場所を読み取れないため、地図には載せません: {name}")
        # 言語ごとの題名。空欄なら元の題名を使う。name は言語によらない名前で、アクセス解析に使う
        name = split_title(r["title"])[0]
        (title, sub), (title_en, sub_en) = (split_title((r.get(k) or "").strip() or r["title"]) for k in ("title_ja", "title_en"))
        out.append({"id": "p-" + hashlib.sha256(r["id"].encode()).hexdigest()[:8], "title": title, "sub": sub, "name": name,
                    "title_en": title_en, "sub_en": sub_en, "top": r.get("top"),
                    "date": show_date(r["date"], "%Y.%m.%d").replace("-", "."), "loc": loc, "full": full[0], "fw": full[1], "fh": full[2],
                    "srcset": ", ".join(f"{u} {w}w" for u, w, _ in (thumb, mid, full)),
                    "thumb": thumb[0], "w": thumb[1], "h": thumb[2], "ar": round(thumb[1] / thumb[2], 4)})
    return out


def split_title(text):
    """「鳥取砂丘(Tottori Sand Dunes)」のような説明を、題名と補足に分ける"""
    text = (text or "").strip()
    m = re.match(r"([^\x00-\x7f][^(（.\n]*)[(（](.+?)[)）][\s.]*(.*)", text, re.S)
    if m:
        return m[1].strip(), "\n".join(x.strip() for x in (m[2], m[3]) if x.strip())
    m = re.match(r"(.+?)(?:\n|[.。!?！？]\s+|(?<=[^\x00-\x7f])\.|\s*(?=[(（]))(.+)", text, re.S)
    if m:
        sub = m[2].strip()
        return m[1].strip(), sub.strip("()（）. ") if re.fullmatch(r"[(（][^()（）]*[)）]\.?", sub) else sub
    return text, ""


def wall(photos):
    """写真を 3・2・4・3 枚の段に分ける。縦の写真は段の先頭に置く。幅は比率で決まるので、切り抜かずに高さがそろう"""
    rows, i, n = [], 0, 0
    while i < len(photos):
        k = (3, 2, 4, 3)[n % 4]
        if len(photos) - i - k == 1:             # 最後の1枚だけが大きく残らないようにする
            k += 1
        row = sorted(photos[i:i + k], key=lambda p: p["ar"] >= 1)
        total = sum(p["ar"] for p in row)
        rows.append([dict(p, vw=round(p["ar"] / total * 100)) for p in row])
        i, n = i + k, n + 1
    return rows


def pick_top(photos, today=None):
    """トップの1枚。Notion の Top にチェックした写真から、日替わりで選ぶ"""
    today = today or datetime.now(JST).date()
    tall = [p["title"] for p in photos if p["top"] and p["ar"] < 1.2]
    if tall:
        warn(f"縦長の写真はトップに使えないため飛ばします: {', '.join(tall)}")
    marked = [p for p in photos if p["top"] and p["ar"] >= 1.2]
    if marked:
        return marked[today.toordinal() % len(marked)]
    return next((p for p in photos if p["ar"] >= 1.2), photos[0])


# ---------- 記事 ----------
LANG = {"plain text": "none", "shell": "bash", "c++": "cpp", "c#": "csharp"}


def safe_url(u):
    if u and u.startswith("/"):
        u = "https://www.notion.so" + u
    return escape(u, True) if u and re.match(r"(https?|mailto):", u, re.I) else ""


def rich(items):
    out = []
    for t in items or []:
        s, a = escape(t["plain_text"], True).replace("\n", "<br>"), t.get("annotations") or {}
        for k, tag in (("bold", "strong"), ("italic", "em"), ("strikethrough", "del"), ("code", "code"), ("underline", "u")):
            if a.get(k):
                s = f"<{tag}>{s}</{tag}>"
        u = safe_url(t.get("href"))
        out.append(f'<a href="{u}" target="_blank" rel="noopener">{s}</a>' if u else s)
    return "".join(out)


class Renderer:
    """Notion のブロックを、これまでの PHP 版と同じ HTML にする"""

    def __init__(self, slug, load=None):
        self.slug, self.n, self.load, self.skipped = slug, 0, load, set()

    def image(self, b):
        d, self.n = b["image"], self.n + 1
        url = file_url(d)
        if d.get("type") == "external":
            src, size = safe_url(url), ""
        else:
            key = f"{self.slug}|{b.get('id', self.n)}|{urllib.parse.urlsplit(url).path}"
            load = (lambda i=self.n: self.load(i)) if self.load else (lambda: http(url))
            (src, w, h), = make_images(key, load, ((FULL[0], 88),), "article-images")
            size = f' width="{w}" height="{h}"'
        cap = escape(plain(d.get("caption")), True)
        return f'<figure class="article-image"><img src="{src}" alt="{cap}"{size} loading="lazy"><figcaption>{cap}</figcaption></figure>'

    def table(self, b):
        t, rows = b["table"], []
        for i, r in enumerate(x for x in b.get("children_blocks", []) if x["type"] == "table_row"):
            cells = []
            for j, c in enumerate(r["table_row"]["cells"]):
                head = t.get("has_column_header") and i == 0 or t.get("has_row_header") and j == 0
                tag = "th" if head else "td"
                cells.append(f"<{tag}>{rich(c)}</{tag}>")
            rows.append(f"<tr>{''.join(cells)}</tr>")
        return f'<div class="table-responsive"><table class="article-table"><tbody>{"".join(rows)}</tbody></table></div>'

    def html(self, blocks):
        out, open_list = [], None
        for b in blocks or []:
            t = b["type"]
            d, want = b.get(t) or {}, {"bulleted_list_item": "ul", "numbered_list_item": "ol"}.get(t)
            if open_list and want != open_list:
                out.append(f"</{open_list}>")
                open_list = None
            kids = "" if t == "table" else self.html(b.get("children_blocks"))
            nest = f'<div style="margin-left: 1.5em;">{kids}</div>' if kids else ""
            text = rich(d.get("rich_text"))
            if want:
                if not open_list:
                    out.append(f'<{want} class="article-list">')
                    open_list = want
                out.append(f"<li>{text}{kids}</li>")
            elif t == "paragraph":
                if text.strip() or kids:
                    out.append(f"<p>{text}</p>{nest}")
            elif t in ("heading_1", "heading_2", "heading_3", "heading_4"):
                h = int(t[-1]) + 1
                out.append(f"<h{h}>{text}</h{h}>{nest}")
            elif t == "code":
                lang = d.get("language") or "none"
                lang = re.sub(r"[^a-z0-9-]", "", LANG.get(lang, lang))
                out.append(f'<pre><code class="language-{lang}">{escape(plain(d.get("rich_text")))}</code></pre>{nest}')
            elif t == "quote":
                out.append(f"<blockquote>{text}{nest}</blockquote>")
            elif t == "callout":
                icon = escape((d.get("icon") or {}).get("emoji") or "💡")
                out.append(f'<div class="callout"><span class="callout-icon">{icon}</span><div>{text}{nest}</div></div>')
            elif t == "image":
                out.append(self.image(b) + nest)
            elif t == "divider":
                out.append("<hr>")
            elif t == "bookmark":
                u = safe_url(d.get("url"))
                out.append(f'<a href="{u}" class="bookmark-link" target="_blank" rel="noopener">{escape(plain(d.get("caption"))) or u}</a>')
            elif t == "table":
                out.append(self.table(b))
            elif t in ("column_list", "column", "synced_block"):
                out.append(kids)
            else:
                self.skipped.add(t)
        if open_list:
            out.append(f"</{open_list}>")
        return "".join(out)


def notion_articles(n, db):
    for p in n.query(db):
        pr = p["properties"]
        yield {"title": plain(pr["Title"]["title"]), "slug": plain(pr["Slug"]["rich_text"]).strip(),
               "description": plain(pr["Description"]["rich_text"]), "tags": [t["name"] for t in pr["Tags"]["multi_select"]],
               "published_date": (pr["PublishedDate"]["date"] or {}).get("start"), "id": p["id"],
               "cover": file_url(p.get("cover")), "cover_is_file": (p.get("cover") or {}).get("type") == "file"}


def build_articles(rows, get_blocks, get_image=None):
    out, seen = [], set()
    for a in rows:
        s = a["slug"]
        if not SLUG.fullmatch(s) or s in seen:
            warn(f"Slug が空か、使えない文字か、重複のため載せません: {a['title']}")
            continue
        seen.add(s)
        if a.get("cover_is_file"):
            load = (lambda s=s: get_image(s, "cover")) if get_image else (lambda u=a["cover"]: http(u))
            (a["cover"], _, _), = make_images(f"{s}|cover|{urllib.parse.urlsplit(a['cover']).path}", load, ((FULL[0], 84),), "article-images")
        r = Renderer(s, (lambda i, s=s: get_image(s, i)) if get_image else None)
        a["html"] = Markup(r.html(get_blocks(a)))
        if r.skipped:
            warn(f"表示に対応していない部品があります: {a['title']}（{', '.join(sorted(r.skipped))}）")
        out.append(a)
    return out


# ---------- 出力 ----------
TEXT = {
    "ja": {"nav": "メイン", "other_lang": "en", "other_name": "EN", "other_label": "Switch to English",
           "desc": "自転車の旅とフィルム写真。Issei Kikuchi の作品集", "on_map": "地図で見る", "see_all": "{}枚すべてを見る",
           "count": "{}枚", "places": "{}枚の撮影地", "list": "一覧", "map": "地図", "photo": "写真", "close": "閉じる",
           "this_map": "この場所を地図で見る", "prev": "前へ", "next": "次へ", "blog": "技術ブログはこちら",
           "js": {"near": "この近くで撮った写真　{}枚", "near1": "この近くで撮った写真　{}枚", "more": "{t} ほか{}枚"}},
    "en": {"nav": "Main", "other_lang": "ja", "other_name": "日本語", "other_label": "日本語に切り替える",
           "desc": "Bicycle journeys and film photography by Issei Kikuchi", "on_map": "View on map", "see_all": "View all {} photos",
           "count": "{} photos", "places": "Where {} photos were taken", "list": "Grid", "map": "Map", "photo": "Photo", "close": "Close",
           "this_map": "View this place on the map", "prev": "Previous", "next": "Next", "blog": "Read my tech blog (in Japanese)",
           "js": {"near": "{} photos taken near here", "near1": "1 photo taken near here", "more": "{t} and {} more"}},
}


def with_toc(html):
    """一番上の段の見出しを h2 にそろえて目次を作る。戻り値は（本文, [(id, 見出し)]）"""
    levels = [int(x) for x in re.findall(r"<h([2-5])>", html)]
    if not levels:
        return Markup(html), []
    top, toc = min(levels), []

    def one(m):
        n = int(m[1])
        if n > top:
            return f"<h{n - top + 2}>{m[2]}</h{n - top + 2}>"
        text = re.sub(r"<[^>]+>", "", m[2]).strip()
        if not text:
            return ""
        toc.append((f"s{len(toc) + 1}", Markup(text)))
        return f'<h2 id="{toc[-1][0]}">{m[2]}</h2>'
    return Markup(re.sub(r"<h([2-5])>(.*?)</h\1>", one, html, flags=re.S)), toc


def write_blog(env, articles):
    """技術ブログを dist-blog/ に作る"""
    if BLOG.exists():
        shutil.rmtree(BLOG)
    shutil.copytree(ROOT / "static-blog", BLOG)
    for f in ("article.js", "place.js"):
        shutil.copyfile(ROOT / "static" / "js" / f, BLOG / "js" / f)
    if (DIST / "article-images").exists():
        shutil.copytree(DIST / "article-images", BLOG / "article-images")
    ver = hashlib.sha256(b"".join(f.read_bytes() for d in ("css", "js") for f in sorted((BLOG / d).iterdir()))).hexdigest()[:8]
    ctx = {"articles": articles, "ver": ver}
    for name in ("index", "404"):
        (BLOG / f"{name}.html").write_text(env.get_template(f"blog/{name}.html").render(ctx), encoding="utf-8")
    (BLOG / "article").mkdir()
    for a in articles:
        body, toc = with_toc(str(a["html"]))
        (BLOG / "article" / f"{a['slug']}.html").write_text(
            env.get_template("blog/article.html").render(ctx, a=a, body=body, toc=toc), encoding="utf-8")
    conf = json.loads((ROOT / "staticwebapp.config.json").read_text("utf-8"))
    conf["routes"] = [{"route": "/project", "redirect": "/", "statusCode": 301}] + \
                     [x for x in conf["routes"] if x["route"] == "/article-images/*"]
    (BLOG / "staticwebapp.config.json").write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")


def write_site(photos, articles, maps_key, map_id, blog_url=""):
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["ymd"] = lambda s, f: datetime.fromisoformat(show_date(s, "%Y-%m-%d")).strftime(f)
    ver = hashlib.sha256(b"".join(f.read_bytes() for f in sorted((ROOT / "static").rglob("*")) if f.is_file())).hexdigest()[:8]
    top = pick_top(photos)
    base = {"ver": ver, "articles": articles, "maps_key": maps_key, "map_id": map_id, "blog_url": blog_url}
    for lang, prefix in (("ja", ""), ("en", "/en")):     # 写真のページは日本語と英語（/en/）の2つを作る
        ps = photos if lang == "ja" else [dict(x, title=x["title_en"], sub=x["sub_en"]) for x in photos]
        markers = [{"id": x["id"], "lat": x["loc"][0], "lng": x["loc"][1], "title": x["title"], "name": x["name"], "date": x["date"],
                    "src": x["thumb"], "srcset": x["srcset"], "w": x["w"], "h": x["h"]} for x in ps if x["loc"]]
        page = dict(base, lang=lang, p=prefix, t=TEXT[lang], photos=ps, wall=wall(ps), wall_new=wall(ps[:12]),
                    top=next(x for x in ps if x["id"] == top["id"]), markers=markers)
        folder = DIST / prefix.strip("/")
        folder.mkdir(exist_ok=True)
        for name in ("index", "list", "map", "about"):
            path = "" if name == "index" else f"/{name}"
            other = ("/en" if lang == "ja" else "") + (path or "/")
            (folder / f"{name}.html").write_text(env.get_template(f"{name}.html").render(page, path=path, other=other), encoding="utf-8")
    ctx = dict(base, lang="ja", p="", t=TEXT["ja"], other=None)
    for name in ("404",) + (() if blog_url else ("project",)):
        (DIST / f"{name}.html").write_text(env.get_template(f"{name}.html").render(ctx), encoding="utf-8")
    write_blog(env, articles)
    conf = json.loads((ROOT / "staticwebapp.config.json").read_text("utf-8"))
    if blog_url:   # 記事は技術ブログへ移し、古い URL から転送する
        shutil.rmtree(DIST / "article-images", ignore_errors=True)
        conf["routes"] = [x for x in conf["routes"] if x["route"] not in ("/project.php", "/article-images/*")] + \
            [{"route": x, "redirect": f"{blog_url}/", "statusCode": 301} for x in ("/project", "/project.php")] + \
            [{"route": f"/article/{a['slug']}", "redirect": f"{blog_url}/article/{a['slug']}", "statusCode": 301} for a in articles]
    else:
        (DIST / "article").mkdir()
    for a in () if blog_url else articles:
        (DIST / "article" / f"{a['slug']}.html").write_text(env.get_template("article.html").render(ctx, a=a), encoding="utf-8")
    shutil.copytree(ROOT / "static", DIST, dirs_exist_ok=True)
    (DIST / "staticwebapp.config.json").write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")


def need(name):
    v = os.getenv(name, "").strip()
    if not v:
        raise SystemExit(f"設定がありません: {name}")
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", type=Path)
    o = ap.parse_args()
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    if o.local:
        base = o.local
        rows = [dict(r, key=r["id"], load=lambda f=r["file"]: (base / "uploads" / f).read_bytes())
                for r in json.loads((base / "photos.json").read_text("utf-8"))]
        arts = json.loads((base / "articles.json").read_text("utf-8"))
        photos = build_photos(rows)
        articles = build_articles(arts, lambda a: a["content"], lambda s, i: (base / "article-images" / f"{s}-{i}").read_bytes())
        maps_key, map_id = os.getenv("GOOGLE_MAPS_API_KEY", ""), os.getenv("GOOGLE_MAP_ID", "")
    else:
        maps_key, map_id = need("GOOGLE_MAPS_API_KEY"), need("GOOGLE_MAP_ID")
        n, pdb, bdb = Notion(need("NOTION_API_KEY")), need("NOTION_PHOTO_DB"), need("NOTION_BLOG_DB")
        photos = build_photos(notion_photos(n, pdb))
        articles = build_articles(notion_articles(n, bdb), lambda a: n.blocks(a["id"]))
    if not photos or not articles:
        raise SystemExit("写真か記事が0件です。空のサイトを公開しないように中止しました")
    blog_url = os.getenv("BLOG_URL", "").strip().rstrip("/")
    if blog_url and not re.fullmatch(r"https://[a-z0-9.-]+", blog_url):
        raise SystemExit("BLOG_URL は https://blog.issei0116.com の形で入れてください")
    write_site(photos, articles, maps_key, map_id, blog_url)
    mb = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file()) / 1048576
    print(f"写真 {len(photos)}件 / 記事 {len(articles)}件 / 合計 {mb:.1f}MB / 警告 {len(warnings)}件")
    if mb > LIMIT_MB:
        raise SystemExit(f"容量が上限に近いため中止しました（{mb:.0f}MB）。画像を Blob Storage へ移してください")
    if mb > WARN_MB:
        warn(f"容量が {mb:.0f}MB です。上限は 250MB なので、画像の置き場所の移動を検討してください")


if __name__ == "__main__":
    main()
