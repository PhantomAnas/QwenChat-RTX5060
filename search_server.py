"""Qwen Chat web tools: a tiny MCP server over HTTP (standard library only) for llama.cpp's Llama Chat UI.

Tools:
  web_search(query, max_results, time_range)  -> titles/URLs/snippets from the local SearXNG (127.0.0.1:8889)
  read_page(url, max_chars)                    -> readable text of a web page (to read a search result)

Runs on http://127.0.0.1:8899/mcp (Streamable HTTP, JSON responses, CORS open for the chat page).
Started and stopped by qwenchat.py; starts SearXNG itself if it is not running.
"""
import html, html.parser, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('QWENCHAT_TOOLS_PORT', '8899'))
SEARX = os.environ.get('QWENCHAT_SEARXNG_URL', 'http://127.0.0.1:8889')
SX_PY = os.path.join(HERE, 'searxng-venv', 'Scripts', 'python.exe')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36'

TOOLS = [
    {'name': 'web_search',
     'description': ('Search the web (Google, Bing, DuckDuckGo, Brave, Wikipedia... via local SearXNG). Returns titles, '
                     'URLs and snippets. Use it for current facts, news, prices, versions, docs and error messages. '
                     'Then call read_page on the best 1-3 URLs to read them before answering; cite the URLs.'),
     'inputSchema': {'type': 'object', 'properties': {
         'query': {'type': 'string', 'description': 'Search query'},
         'max_results': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'default': 6},
         'time_range': {'type': 'string', 'enum': ['day', 'week', 'month', 'year'], 'description': 'Only recent results (optional)'}},
         'required': ['query']}},
    {'name': 'read_page',
     'description': 'Download a web page and return its readable text (scripts, menus and styling removed).',
     'inputSchema': {'type': 'object', 'properties': {
         'url': {'type': 'string', 'description': 'http(s) URL'},
         'max_chars': {'type': 'integer', 'minimum': 1000, 'maximum': 40000, 'default': 12000}},
         'required': ['url']}},
]


# ---------------------------------------------------------------- SearXNG
def searx_up():
    try:
        urllib.request.urlopen(SEARX + '/healthz', timeout=2).read(); return True
    except Exception:
        return False


def start_searxng():
    if searx_up(): return
    if not os.path.exists(SX_PY): raise RuntimeError('SearXNG is not installed in ' + HERE)
    env = dict(os.environ, SEARXNG_SETTINGS_PATH=os.path.join(HERE, 'searxng-settings.yml'), PYTHONIOENCODING='utf-8')
    log = open(os.path.join(HERE, 'logs', 'searxng.log'), 'ab')
    subprocess.Popen([SX_PY, '-m', 'searx.webapp'], cwd=os.path.join(HERE, 'searxng'), env=env,
                     stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=0x08000000)  # no window
    for _ in range(60):
        time.sleep(0.5)
        if searx_up(): return
    raise RuntimeError('SearXNG did not start in 30 s (see logs\\searxng.log)')


def web_search(query, max_results=6, time_range=None):
    start_searxng()
    q = {'q': query, 'format': 'json', 'safesearch': 0}
    if time_range: q['time_range'] = time_range
    data = json.loads(urllib.request.urlopen(SEARX + '/search?' + urllib.parse.urlencode(q), timeout=25).read())
    out = []
    for a in data.get('answers', [])[:1]:
        out.append('Answer: ' + str(a if isinstance(a, str) else a.get('answer', ''))[:300])
    for i, r in enumerate(data.get('results', [])[:max(1, min(int(max_results or 6), 10))], 1):
        snip = ' '.join((r.get('content') or '').split())[:300]
        out.append(f"{i}. {(r.get('title') or '').strip()}\n   {r.get('url', '')}\n   {snip}")
    return '\n'.join(out) if out else 'No results.'


# ---------------------------------------------------------------- page reader
class _Text(html.parser.HTMLParser):
    SKIP = {'script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header', 'form', 'button', 'iframe', 'aside'}
    BLOCK = {'p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'section', 'article', 'table', 'blockquote'}

    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts, self.skip, self.title, self.in_title = [], 0, '', False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        if tag == 'title': self.in_title = True
        if tag in self.BLOCK: self.parts.append('\n')
        if tag in ('h1', 'h2', 'h3') and not self.skip: self.parts.append('## ')
        if tag == 'li' and not self.skip: self.parts.append('- ')

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip: self.skip -= 1
        if tag == 'title': self.in_title = False
        if tag in self.BLOCK: self.parts.append('\n')

    def handle_data(self, data):
        if self.in_title: self.title += data
        elif not self.skip: self.parts.append(data)


def read_page(url, max_chars=12000):
    if not re.match(r'^https?://', url or ''): return 'Only http(s) URLs are supported.'
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html,text/plain;q=0.9,*/*;q=0.5'})
    with urllib.request.urlopen(req, timeout=20) as r:
        ctype = r.headers.get('Content-Type', '')
        raw = r.read(3_000_000)
        charset = r.headers.get_content_charset() or 'utf-8'
    text = raw.decode(charset, 'replace')
    if 'html' in ctype or text.lstrip()[:15].lower().startswith(('<!doctype', '<html')):
        p = _Text(); p.feed(text)
        title = ' '.join(p.title.split())
        body = re.sub(r'[ \t\r\f\v]+', ' ', ''.join(p.parts))
        body = re.sub(r'\n\s*\n+', '\n\n', body).strip()
        text = (f'Title: {title}\n\n' if title else '') + body
    elif not ctype.startswith('text') and 'json' not in ctype:
        return f'Not a text page ({ctype}).'
    max_chars = max(1000, min(int(max_chars or 12000), 40000))
    if len(text) > max_chars: text = text[:max_chars] + f'\n\n[... cut at {max_chars} of {len(text)} characters]'
    return f'URL: {url}\n{text}'


# ---------------------------------------------------------------- MCP over HTTP
def handle_rpc(req):
    method, id_, p = req.get('method'), req.get('id'), req.get('params') or {}
    if id_ is None: return None  # notification
    if method == 'initialize':
        result = {'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}},
                  'serverInfo': {'name': 'qwenchat-web', 'version': '1.0'},
                  'instructions': 'Web tools. Search first, then read_page the best results, then answer with sources.'}
    elif method == 'tools/list':
        result = {'tools': TOOLS}
    elif method == 'tools/call':
        name, args = p.get('name'), p.get('arguments') or {}
        try:
            if name == 'web_search': text = web_search(args.get('query', ''), args.get('max_results', 6), args.get('time_range'))
            elif name == 'read_page': text = read_page(args.get('url', ''), args.get('max_chars', 12000))
            else: return {'jsonrpc': '2.0', 'id': id_, 'error': {'code': -32602, 'message': f'unknown tool {name}'}}
            result = {'content': [{'type': 'text', 'text': text}], 'isError': False}
        except Exception as e:
            result = {'content': [{'type': 'text', 'text': f'{name} failed: {e}'}], 'isError': True}
    elif method == 'ping':
        result = {}
    else:
        return {'jsonrpc': '2.0', 'id': id_, 'error': {'code': -32601, 'message': f'method not found: {method}'}}
    return {'jsonrpc': '2.0', 'id': id_, 'result': result}


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, GET, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Expose-Headers', 'Mcp-Session-Id, Mcp-Protocol-Version')

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_GET(self):
        if self.path.startswith('/health'):
            body = b'ok'; self.send_response(200); self._cors()
            self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
        self.send_response(405); self._cors(); self.send_header('Content-Length', '0'); self.end_headers()  # no SSE stream

    def do_DELETE(self):
        self.send_response(200); self._cors(); self.send_header('Content-Length', '0'); self.end_headers()

    def do_POST(self):
        try:
            msg = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'null')
        except ValueError:
            self.send_response(400); self._cors(); self.send_header('Content-Length', '0'); self.end_headers(); return
        replies = [r for r in (handle_rpc(m) for m in (msg if isinstance(msg, list) else [msg])) if r]
        if not replies:
            self.send_response(202); self._cors(); self.send_header('Content-Length', '0'); self.end_headers(); return
        body = json.dumps(replies if isinstance(msg, list) else replies[0]).encode()
        self.send_response(200); self._cors()
        self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body)))
        if (msg if isinstance(msg, dict) else {}).get('method') == 'initialize':
            self.send_header('Mcp-Session-Id', 'qwenchat')
        self.end_headers(); self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (time.strftime('%H:%M:%S'), fmt % args))


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'logs'), exist_ok=True)
    import threading  # warm up SearXNG in the background so the first search is quick
    threading.Thread(target=lambda: (start_searxng() if os.path.exists(SX_PY) else None), daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
