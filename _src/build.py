"""Baut fuehrerscheinklar.de als statische Seiten.

_src/app.html ist die einzige Quelle. Jede Route wird im Browser gerendert und als
<pfad>/index.html ins Repo-Hauptverzeichnis geschrieben, dazu sitemap.xml und 404.html.
Aufruf: python3 _src/build.py
"""
import asyncio, datetime, http.server, os, shutil, socketserver, tempfile, threading
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / '_src' / 'app.html').read_text(encoding='utf-8')
# Ratgeber- und Zeichentexte als <template> einfügen (werden von app.html per G()/SG() gelesen)
EXTRA = ''.join((ROOT / '_src' / f).read_text(encoding='utf-8') for f in ('guides_a.html', 'guides_b.html', 'guides_c.html', 'guides_d.html', 'signs_more.html', 'signs_deep.html', 'hubs.html', 'ratgeber_data.html', 'ratgeber_a.html', 'ratgeber_b.html'))
APP = APP.replace('<template id="foot">', EXTRA + '\n<template id="foot">', 1)
SITE = 'https://fuehrerscheinklar.de'
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')


def serve(directory):
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = lambda *a, **k: H(*a, directory=directory, **k)
    srv = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


async def main():
    tmp = tempfile.mkdtemp()
    (Path(tmp) / 'index.html').write_text(APP, encoding='utf-8')
    (Path(tmp) / '404.html').write_text(APP, encoding='utf-8')
    srv = serve(tmp)
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        pg = await (await b.new_context(reduced_motion='reduce')).new_page()
        await pg.route('**/fonts.googleapis.com/**', lambda r: r.abort())
        await pg.route('**/pagead2.googlesyndication.com/**', lambda r: r.abort())
        await pg.route('**/fundingchoicesmessages.google.com/**', lambda r: r.abort())
        await pg.goto(base + '/')
        paths = await pg.evaluate('window.__PATHS')
        for path in paths:
            if path != '/' and path != '/404.html':
                d = Path(tmp) / path.strip('/')
                d.mkdir(parents=True, exist_ok=True)
                (d / 'index.html').write_text(APP, encoding='utf-8')
        out, index = {}, []
        for path in paths:
            errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(base + path)
            await pg.wait_for_timeout(120)
            if errs:
                raise SystemExit(f'{path}: {errs}')
            html = '<!DOCTYPE html>\n' + await pg.evaluate('document.documentElement.outerHTML')
            robots = await pg.evaluate("document.querySelector('meta[name=robots]').content")
            out[path] = html
            if robots.startswith('index'):
                index.append(path)
        await b.close()
    srv.shutdown()
    shutil.rmtree(tmp)

    # alte generierte Ordner entfernen, dann neu schreiben
    for path in out:
        if path not in ('/', '/404.html'):
            top = ROOT / path.strip('/').split('/')[0]
            if top.exists():
                shutil.rmtree(top)
    for path, html in out.items():
        f = ROOT / ('index.html' if path == '/' else '404.html' if path == '/404.html' else path.strip('/') + '/index.html')
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding='utf-8')

    today = datetime.date.today().isoformat()
    def prio(p):
        return '1.0' if p == '/' else '0.8' if p.count('/') == 2 else '0.6'
    urls = '\n'.join(
        f'  <url><loc>{SITE}{p}</loc><lastmod>{today}</lastmod><priority>{prio(p)}</priority></url>'
        for p in sorted(index, key=lambda p: (p.count('/'), p)))
    (ROOT / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + '\n</urlset>\n', encoding='utf-8')
    (ROOT / 'ads.txt').write_text('google.com, pub-9418029122617080, DIRECT, f08c47fec0942fa0\n', encoding='utf-8')
    print(f'{len(out)} Seiten gebaut, {len(index)} in der Sitemap')


asyncio.run(main())
