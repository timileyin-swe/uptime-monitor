"""Render the public status page. It shows names and results, never URLs."""
from html import escape

STATES = {True: ('up', 'Up'), False: ('down', 'Down'), None: ('new', 'Waiting')}
PAGE = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="30"><title>Service status</title>
<style>
:root{color-scheme:light dark;--bg:#f6f7f5;--card:#fff;--ink:#17211b;--soft:#5b675f;
--line:#dde2dc;--up:#1f8a55;--down:#c8372d;--new:#8a938d}
@media(prefers-color-scheme:dark){:root{--bg:#121614;--card:#1b211e;--ink:#eaf0ec;
--soft:#a0aca4;--line:#2d3631;--up:#4cc38a;--down:#ff7b70;--new:#8a938d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,sans-serif}main{max-width:760px;margin:auto;padding:48px 20px}
h1{margin:0 0 4px;font-size:1.9rem;line-height:1.2}header p{margin:0 0 28px;color:var(--soft)}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:18px 20px;margin-bottom:12px}
.top{display:flex;justify-content:space-between;gap:16px}h2{margin:0;font-size:1.05rem;
overflow-wrap:anywhere}.state{font-weight:600}.up{color:var(--up)}.down{color:var(--down)}
.new{color:var(--new)}.bars{display:flex;gap:3px;height:26px;margin:14px 0 10px}
.bars i{flex:1;max-width:20px;border-radius:2px;background:currentColor}
.facts{margin:0;color:var(--soft);font-size:.9rem;font-variant-numeric:tabular-nums}
</style></head><body><main><header><h1>HEADLINE</h1>
<p>Refreshes every 30 seconds. Each bar is one check, newest on the right.</p></header>
ROWS</main></body></html>'''


def headline(rows):
    if not rows:
        return 'No monitors yet'
    down = sum(row['is_up'] is False for row in rows)
    if down:
        return f'{down} of {len(rows)} services down'
    if any(row['is_up'] is None for row in rows):
        return 'Waiting for first checks'
    return 'All services up'


def render_row(row):
    css, label = STATES[row['is_up']]
    bars = ''.join(f'<i class="{"up" if ok else "down"}"></i>' for ok in row['results'])
    failed = row['results'].count(False)
    facts = 'No checks in the last 24 hours'
    if row['uptime_percent'] is not None:
        facts = f'{row["uptime_percent"]:g}% of checks passed in 24 hours'
        if row['average_ms'] is not None:
            facts += f' &middot; {row["average_ms"]} ms average'
    return (f'<article><div class="top"><h2>{escape(row["name"])}</h2>'
            f'<span class="state {css}">{label}</span></div>'
            f'<div class="bars" role="img" aria-label="{failed} of the last '
            f'{len(row["results"])} checks failed">{bars}</div>'
            f'<p class="facts">{facts}</p></article>')


def render(rows):
    body = ''.join(render_row(row) for row in rows)
    return PAGE.replace('HEADLINE', headline(rows)).replace('ROWS', body)
