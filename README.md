# http-lab

An HTTP/1.1 server + client toolkit built from scratch using **only the
Python standard library** (`socket`, `socketserver`, `threading`,
`urllib.parse`, …). No third-party packages — if you have Python 3.10+,
everything here runs.

It is a learning-grade but fully working implementation: real request
parsing, a pattern router, static file serving, persistent
(keep-alive) connections, and a client that follows redirects.

## Quick start

```bash
# Start the demo server (routes: /, /api/time, /api/echo,
# /api/users/{id}, /redirect, /static/*)
python3 -m http_lab serve --port 8000

# In another terminal:
curl http://127.0.0.1:8000/api/time
curl -X POST http://127.0.0.1:8000/api/echo -H 'Content-Type: application/json' -d '{"msg":"halo"}'
curl http://127.0.0.1:8000/api/users/42
curl http://127.0.0.1:8000/static/hello.txt

# Or use the built-in client:
python3 -m http_lab get http://127.0.0.1:8000/api/time
python3 -m http_lab post http://127.0.0.1:8000/api/echo --json '{"msg":"halo"}'
python3 -m http_lab post http://127.0.0.1:8000/api/echo --data 'raw text'
python3 -m http_lab get http://127.0.0.1:8000/redirect          # follows the 302
python3 -m http_lab get http://127.0.0.1:8000/redirect --no-redirect
```

## Using it as a library

```python
from http_lab import HttpServer, Router, json_response

router = Router()

@router.get("/users/{id}")
def user(request):
    return json_response({"id": request.params["id"],
                          "verbose": request.query_param("verbose")})

@router.route("/api/echo", methods=("POST",))
def echo(request):
    return json_response({"echo": request.json()})

with HttpServer(router, port=0) as server:   # port 0 = free ephemeral port
    print(server.base_url)
```

Client side:

```python
from http_lab import get, post

resp = get("http://127.0.0.1:8000/api/time")
print(resp.status, resp.json())

resp = post("http://127.0.0.1:8000/api/echo", json_data={"a": 1})
```

## Architecture

| Module | Responsibility |
| --- | --- |
| `http_lab/parser.py` | Request-line/header/body parsing, query-string & percent decoding, keep-alive decision, stream reader (`read_request`) |
| `http_lab/router.py` | Path patterns (`/users/{id}`, `/files/{path:path}`), method matching, 404 / 405 (+`Allow`) handling, HEAD→GET fallback |
| `http_lab/response.py` | `Response` object + JSON/text/HTML helpers, wire serialisation with correct `Content-Length` framing |
| `http_lab/static_files.py` | Static serving, MIME mapping, directory `index.html`, path-traversal protection |
| `http_lab/server.py` | Thread-per-connection server on `socketserver.ThreadingTCPServer`; keep-alive loop per connection |
| `http_lab/client.py` | GET/POST client, response parsing (Content-Length, chunked, close-delimited), redirect following (301/302/303/307/308) |
| `http_lab/app.py` | Demo application wiring the pieces together |
| `http_lab/__main__.py` | CLI: `serve`, `get`, `post` |

## Design notes (HTTP/1.1 details)

- **Framing.** Every response carries an explicit `Content-Length`
  (except `204 No Content`, which must not have a body). That is what
  lets a client find the end of one message and the start of the next
  on a persistent connection. Request bodies are read the same way:
  exactly `Content-Length` bytes. Chunked *request* bodies are
  rejected with `501`; chunked *responses* are fully decoded by the
  client (including trailers).
- **Keep-alive.** Per RFC 9112 §9.3, HTTP/1.1 connections persist by
  default, HTTP/1.0 connections close by default, and the
  `Connection` header overrides both. The server handler loops while
  the request allows persistence; idle connections time out after
  30 s. `HEAD` runs the GET handler but strips the body while keeping
  its `Content-Length`.
- **Headers** are case-insensitive and stored lower-cased; repeated
  fields are combined with `", "` per RFC 9110 §5.2. Header block and
  request line sizes are capped; malformed input gets `400`.
- **Routing.** Patterns compile to regexes once at registration.
  `{name}` captures one segment, `{name:path}` (last segment only)
  captures the rest including slashes. A path that matches under other
  methods yields `405` with an `Allow` header. Captured values are
  percent-decoded.
- **Static files.** The requested path is percent-decoded, resolved
  (symlinks included), and must stay inside the resolved static root —
  `../`, encoded dots, and symlink escapes all get `403`.
- **Redirects.** The client follows 301/302/303/307/308 up to 5 hops
  (configurable). 303 always switches to GET; 301/302 switch POST to
  GET (historical browser behaviour); 307/308 preserve method and body.
- **Errors.** Handler exceptions become `500` without killing the
  connection thread pool; parse errors become `400`; unsupported
  transfer encodings become `501`.

## Tests

Stdlib `unittest` only — no test dependencies:

```bash
python3 -m unittest discover -s tests -v
```

The suite covers request parsing (headers, query strings, bodies,
keep-alive rules), router parameter extraction plus 404/405, response
serialisation, static-file traversal rejection, client response
parsing (including chunked bodies), and end-to-end tests that start
the real server on port 0 and issue real client requests — including
two sequential requests over one keep-alive connection.

## Limitations

Plain HTTP only (no TLS), no HTTP/2, no chunked request bodies, no
request pipelining beyond sequential keep-alive handling, and no
streaming responses (bodies are buffered in memory). For production
use, reach for a battle-tested server — this project exists to show
how the protocol actually works under the hood.

## License

MIT — see [LICENSE](LICENSE).
