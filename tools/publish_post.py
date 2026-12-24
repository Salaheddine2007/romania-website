"""Publish one blog post on romaniaiptv.tv (same process as the Dutch sites).

  python3 tools/publish_post.py --next                      # next keyword + 3 recent posts + remaining
  python3 tools/publish_post.py --check-slug iptv-xyz       # EXISTS / FREE
  python3 tools/publish_post.py --keyword "..." --slug s --title "H1" --meta-title "..." \
        --meta-desc "..." --article article.html            # builds blog/<slug>/index.html

The article file is ONLY the body HTML (intro, TOC, h2/h3 sections, FAQ with <h2>FAQ..</h2> + <h3> questions, CTA).
The script adds: head/SEO tags, JSON-LD (BlogPosting + BreadcrumbList + FAQPage), nav/hero/footer, the early
pricing CTA box after the first paragraph, sitemap entry, tools/posts.json, queue update, IndexNow ping.
"""
import argparse, html, json, os, re, sys, urllib.request
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
MONTHS = ["ianuarie","februarie","martie","aprilie","mai","iunie","iulie","august","septembrie","octombrie","noiembrie","decembrie"]

def load(n):
    p = os.path.join(TOOLS, n)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
def save(n, d):
    json.dump(d, open(os.path.join(TOOLS, n), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
def page(slug): return os.path.join(REPO, "blog", slug, "index.html")
def text(h): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()

def faq_pairs(article):
    m = re.search(r"<h2[^>]*>[^<]*(FAQ|Intrebari|Întrebări)[^<]*</h2>(.*?)(?=<h2|\Z)", article, re.I | re.S)
    out = []
    if m:
        for q, a in re.findall(r"<h3[^>]*>(.*?)</h3>(.*?)(?=<h3|\Z)", m.group(2), re.S):
            q, a = text(q), text(a)
            if q and a: out.append((q, a))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--next", action="store_true"); ap.add_argument("--check-slug")
    ap.add_argument("--keyword"); ap.add_argument("--slug"); ap.add_argument("--title")
    ap.add_argument("--meta-title"); ap.add_argument("--meta-desc"); ap.add_argument("--article", default="article.html")
    a = ap.parse_args()
    site, posts, queue = load("site.json"), load("posts.json"), load("keywords.json")

    if a.check_slug:
        print("EXISTS" if os.path.exists(page(a.check_slug)) else "FREE"); return
    if a.next:
        pend = [q for q in queue if q.get("status", "pending") == "pending"]
        if not pend: print("QUEUE EMPTY - stop, do not commit anything."); return
        print("NEXT:", json.dumps(pend[0], ensure_ascii=False)); print("REMAINING:", len(pend))
        print("FOLLOWING:", [q["keyword"] for q in pend[1:4]])
        print("RECENT POSTS (link to these 3 inside the article):")
        for p in posts[-3:][::-1]: print(" -", p["url"], "|", p["title"])
        return

    if os.path.exists(page(a.slug)): sys.exit(f"ERROR: /blog/{a.slug}/ already exists - mark it done in keywords.json and take the next keyword")
    article = open(a.article, encoding="utf-8").read().strip()
    words = len(text(article).split())
    if words < site["min_words"]:
        sys.exit(f"ERROR: article has {words} words, minimum is {site['min_words']}. Expand it (more depth per section, longer FAQ answers) and run again.")
    if re.search(r"<h1\b", article): sys.exit("ERROR: article must not contain <h1> (the template adds it)")
    for bad in (r"99[.,]9\s?%", r"\b8K\b", r"24\s?/\s?7", r"live chat", r"garantat"):
        if re.search(bad, article, re.I): sys.exit(f"ERROR: unverifiable claim found in article ({bad}) - remove it")

    url = f"{site['base']}/blog/{a.slug}/"
    now = datetime.now(timezone.utc).replace(microsecond=0)
    iso = now.isoformat(); nice = f"{now.day} {MONTHS[now.month-1]} {now.year}"
    mt, md = html.escape(a.meta_title, quote=True), html.escape(a.meta_desc, quote=True)

    qa = faq_pairs(article)
    org = {"@type": "Organization", "@id": site["base"] + "/#organization", "name": site["name"], "url": site["base"], "logo": {"@type": "ImageObject", "url": site["logo"]}}
    graph = [org,
      {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Acasa", "item": site["base"] + "/"},
        {"@type": "ListItem", "position": 2, "name": "Blog", "item": site["base"] + "/blog/"},
        {"@type": "ListItem", "position": 3, "name": a.title, "item": url}]},
      {"@type": "BlogPosting", "headline": a.title, "description": a.meta_desc, "datePublished": iso, "dateModified": iso,
       "author": {"@id": site["base"] + "/#organization"}, "publisher": {"@id": site["base"] + "/#organization"},
       "mainEntityOfPage": url, "inLanguage": "ro", "wordCount": words, "image": site["base"] + "/assets/og-image.png"}]
    if qa:
        graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": x}} for q, x in qa]})
    schema = '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False) + "</script>"

    cta = open(os.path.join(TOOLS, "early_cta.html"), encoding="utf-8").read()
    if "ro-early-cta" not in article:
        i = article.find("</p>")
        article = article[: i + 4] + "\n" + cta + article[i + 4:] if i != -1 else cta + article

    doc = open(os.path.join(TOOLS, "post_template.html"), encoding="utf-8").read()
    rep = {"{{META_TITLE}}": mt, "{{META_DESC}}": md, "{{URL}}": url, "{{SCHEMA}}": schema, "{{CRUMB}}": html.escape(a.title),
           "{{H1}}": html.escape(a.title), "{{DATE}}": nice, "{{READ}}": str(max(3, round(words / 220)))}
    for k, v in rep.items(): doc = doc.replace(k, v)
    doc = doc.replace("{{ARTICLE}}", article)
    os.makedirs(os.path.dirname(page(a.slug)), exist_ok=True)
    open(page(a.slug), "w", encoding="utf-8").write(doc)

    sm_p = os.path.join(REPO, "sitemap.xml"); sm = open(sm_p, encoding="utf-8").read()
    if url not in sm:
        sm = sm.replace("</urlset>", f"  <url><loc>{url}</loc><lastmod>{iso[:10]}</lastmod><changefreq>monthly</changefreq><priority>0.8</priority></url>\n</urlset>")
        open(sm_p, "w", encoding="utf-8").write(sm)
    posts.append({"slug": a.slug, "url": url, "title": a.title, "keyword": a.keyword, "date": iso[:10]}); save("posts.json", posts)
    for q in queue:
        if q["keyword"] == a.keyword: q["status"] = "done"; q["url"] = url; q["date"] = iso[:10]
    save("keywords.json", queue)
    try:
        body = json.dumps({"host": "romaniaiptv.tv", "key": site["indexnow_key"], "keyLocation": f"{site['base']}/{site['indexnow_key']}.txt", "urlList": [url]}).encode()
        r = urllib.request.urlopen(urllib.request.Request("https://api.indexnow.org/indexnow", body, {"Content-Type": "application/json"}), timeout=15)
        ix = r.status
    except Exception as e: ix = f"skipped ({e})"
    print(f"PUBLISHED {url} | words={words} | faq={len(qa)} | indexnow={ix}")

if __name__ == "__main__": main()
