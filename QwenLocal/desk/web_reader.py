"""Read user-supplied public HTTPS URLs without browser or proxy state."""

import codecs
import http.client
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
import unicodedata
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit


_TEXT_LIMIT = 2 * 1024**2
_PDF_LIMIT = 8 * 1024**2
_OUTPUT_LIMIT = 160_000
_MAX_REDIRECTS = 4
_NETWORK_SECONDS = 20
_DNS_SECONDS = 5
_ADDRESS_LIMIT = 6
_DNS_SLOTS = threading.BoundedSemaphore(4)
_TLS = ssl.create_default_context()
_V6_PUBLIC = ipaddress.ip_network("2000::/3")
_REDIRECTS = {301, 302, 303, 307, 308}
_TEXT_TYPES = {"text/plain", "text/html", "application/xhtml+xml"}
_SUPPORTED_TYPES = _TEXT_TYPES | {"application/pdf"}
_TEXT_CHARSETS = {
    "ascii", "utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le",
    "utf-32-be", "koi8-r", "koi8-u", "cp866", "cp874", "mac-roman", "shift_jis", "cp932",
    "euc_jp", "euc_kr", "iso2022_jp", "gb18030", "gbk", "gb2312", "big5", "big5hkscs",
}
_LOCAL_SUFFIXES = (
    ".localhost", ".local", ".internal", ".test", ".invalid", ".example", ".onion", ".home.arpa",
)


def _invalid_url_characters(value):
    return (
        len(value) > 4096
        or "\\" in value
        or any(ch.isspace() or unicodedata.category(ch).startswith("C") for ch in value)
    )


def _normalize_url(url):
    if not isinstance(url, str) or not url or _invalid_url_characters(url):
        raise ValueError("Укажите корректную ссылку HTTPS.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise ValueError("Укажите корректную ссылку HTTPS.") from exc
    if parts.scheme != "https" or not host:
        raise ValueError("Укажите общедоступную ссылку HTTPS.")
    if "@" in parts.netloc:
        raise ValueError("Ссылки с логином или паролем не поддерживаются.")
    if port not in (None, 443) or parts.netloc.endswith(":"):
        raise ValueError("Для чтения страниц доступен только HTTPS на порту 443.")
    if "%" in host or ("[" in parts.netloc and not re.fullmatch(r"\[[^\[\]]+\](?::443)?", parts.netloc)):
        raise ValueError("Недопустимый адрес сайта.")

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        try:
            host = host.encode("idna").decode("ascii").lower().removesuffix(".")
        except UnicodeError as exc:
            raise ValueError("Недопустимый адрес сайта.") from exc
        if not (
            1 <= len(host) <= 253
            and "." in host
            and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split("."))
        ):
            raise ValueError("Укажите публичное доменное имя или IP-адрес.")
        if host.endswith(_LOCAL_SUFFIXES):
            raise ValueError("Чтение локальных адресов отключено.")
        origin = host
    else:
        host = str(literal)
        origin = f"[{host}]" if literal.version == 6 else host

    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
    query = quote(parts.query, safe="/?%:@!$&'()*+,;=-._~")
    normalized = urlunsplit(("https", origin, path, query, ""))
    return normalized, host, urlunsplit(("", "", path, query, ""))


def _public_address(ip):
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 6:
        return ip in _V6_PUBLIC and ip.scope_id is None and ip.sixtofour is None and ip.teredo is None
    return True


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _resolve_public(host, deadline):
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [literal]
    else:
        result = queue.Queue(maxsize=1)
        if not _DNS_SLOTS.acquire(blocking=False):
            raise ValueError("Проверка адресов сайтов занята. Повторите попытку позже.")

        def resolve():
            try:
                records = socket.getaddrinfo(host + ".", 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
                result.put([
                    ipaddress.ip_address(record[4][0])
                    for record in records
                    if record[0] in (socket.AF_INET, socket.AF_INET6)
                ])
            except (OSError, ValueError):
                result.put([])
            finally:
                _DNS_SLOTS.release()

        resolver = threading.Thread(target=resolve, daemon=True)
        try:
            resolver.start()
        except RuntimeError:
            _DNS_SLOTS.release()
            raise ValueError("Не удалось запустить проверку адреса сайта.") from None
        try:
            addresses = result.get(timeout=min(_remaining(deadline), _DNS_SECONDS))
        except queue.Empty as exc:
            raise ValueError("Сайт не ответил при проверке DNS.") from exc

    if not addresses:
        raise ValueError("Не удалось найти адрес сайта.")
    if any(not _public_address(ip) for ip in addresses):
        raise ValueError("Чтение локальных и служебных адресов отключено.")
    return list(dict.fromkeys(addresses))[:_ADDRESS_LIMIT]


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host, addresses, deadline):
        super().__init__(host, port=443, context=_TLS)
        self._addresses = addresses
        self._deadline = deadline

    def connect(self):
        last_error = None
        for ip in self._addresses:
            ipv6 = ip.version == 6
            raw = None
            try:
                raw = socket.socket(socket.AF_INET6 if ipv6 else socket.AF_INET, socket.SOCK_STREAM)
                raw.settimeout(min(4, _remaining(self._deadline)))
                raw.connect((str(ip), 443, 0, 0) if ipv6 else (str(ip), 443))
                raw.settimeout(min(5, _remaining(self._deadline)))
                self.sock = _TLS.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as exc:
                if raw is not None:
                    raw.close()
                last_error = exc
        if last_error is not None:
            raise last_error
        raise OSError("No public address available")


def _disconnect(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _fetch(normalized, host, target, deadline):
    connection = _PinnedConnection(host, _resolve_public(host, deadline), deadline)
    response = None
    timer = None
    try:
        connection.connect()
        sock = connection.sock
        sock.settimeout(min(8, _remaining(deadline)))
        timer = threading.Timer(_remaining(deadline), _disconnect, args=(sock,))
        timer.daemon = True
        timer.start()
        connection.request("GET", target, headers={
            "Accept": "text/html, application/xhtml+xml, text/plain, application/pdf",
            "Accept-Encoding": "identity",
            "Connection": "close",
            "User-Agent": "QwenLocal-Reader/1.0",
        })
        response = connection.getresponse()
        if response.status in _REDIRECTS:
            location = response.getheader("Location")
            if not location or _invalid_url_characters(location):
                raise ValueError("Сайт вернул некорректную ссылку переадресации.")
            try:
                redirect = urljoin(normalized, location)
            except ValueError as exc:
                raise ValueError("Сайт вернул некорректную ссылку переадресации.") from exc
            return redirect, None, None, b""
        if response.status != 200:
            raise ValueError(f"Сайт вернул HTTP {response.status}.")

        mime = response.headers.get_content_type() if response.getheader("Content-Type") else ""
        if mime not in _SUPPORTED_TYPES:
            raise ValueError("Поддерживаются страницы HTML, обычный текст и PDF.")
        encoding = response.getheader("Content-Encoding", "identity").strip().lower()
        if encoding not in ("", "identity"):
            raise ValueError("Сайт отправил данные в неподдерживаемом формате сжатия.")
        limit = _PDF_LIMIT if mime == "application/pdf" else _TEXT_LIMIT
        byte_limit = "8 МиБ для PDF" if mime == "application/pdf" else "2 МиБ для страницы"
        length_header = response.getheader("Content-Length")
        length = None
        if length_header is not None:
            if not re.fullmatch(r"[0-9]{1,19}", length_header.strip()):
                raise ValueError("Сайт указал некорректный размер файла.")
            length = int(length_header)
        if length is not None and length > limit:
            raise ValueError(f"Размер превышает лимит в {byte_limit}.")
        body = response.read(limit + 1)
        _remaining(deadline)
        if len(body) > limit:
            raise ValueError(f"Размер превышает лимит в {byte_limit}.")
        if length is not None and len(body) != length:
            raise ValueError("Соединение завершилось до получения всех данных.")
        return None, mime, response.headers.get_content_charset(), body
    finally:
        if timer is not None:
            timer.cancel()
        if response is not None:
            response.close()
        connection.close()


_IGNORED_TAGS = {"script", "style", "noscript", "template", "svg", "canvas", "iframe"}
_BLOCK_TAGS = {
    "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "p", "pre", "section",
    "table", "tbody", "th", "thead", "tr", "ul", "ol",
}


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._ignored = []
        self._in_head = False
        self._in_title = False
        self.title = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in _IGNORED_TAGS:
            self._ignored.append(tag)
        if self._ignored:
            return
        if tag == "head":
            self._in_head = True
        elif tag == "body":
            self._in_head = False
        elif tag == "title":
            self._in_title = True
        elif not self._in_head:
            if tag in _BLOCK_TAGS:
                self.parts.append("\n")
            elif tag == "td":
                self.parts.append("\t")

    def handle_endtag(self, tag):
        if self._ignored:
            if self._ignored[-1] == tag:
                self._ignored.pop()
            return
        if tag == "head":
            self._in_head = False
        elif tag == "title":
            self._in_title = False
        elif not self._in_head and tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._ignored:
            return
        if self._in_title:
            self.title.append(data)
        elif not self._in_head:
            self.parts.append(data)


def _decode(body, charset, html):
    if body.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return body.decode("utf-32", errors="replace")
    if body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return body.decode("utf-16", errors="replace")
    if body.startswith(codecs.BOM_UTF8):
        return body.decode("utf-8-sig", errors="replace")
    if html and not charset:
        match = re.search(rb"""<meta\b[^>]{0,512}?\bcharset\s*=\s*['"]?\s*([a-z0-9._-]+)""", body[:8192], re.I)
        if match:
            charset = match.group(1).decode("ascii")
    if charset:
        try:
            canonical = codecs.lookup(charset).name
            if canonical in _TEXT_CHARSETS or re.fullmatch(r"(?:cp125[0-8]|iso8859-\d{1,2})", canonical):
                return body.decode(canonical, errors="replace")
        except (LookupError, UnicodeError):
            pass
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("windows-1252", errors="replace")


def _title(value):
    cleaned = "".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in value)
    return " ".join(cleaned.split())[:160]


def read_public(url):
    """Return the final URL, display title, MIME type and bounded response bytes."""
    if isinstance(url, str):
        url = url.strip(" ")
    deadline = time.monotonic() + _NETWORK_SECONDS
    visited = set()
    try:
        for step in range(_MAX_REDIRECTS + 1):
            final_url, host, target = _normalize_url(url)
            if final_url in visited:
                raise ValueError("Сайт зациклил переадресацию.")
            visited.add(final_url)
            redirect, mime, charset, body = _fetch(final_url, host, target, deadline)
            if redirect is None:
                break
            if step == _MAX_REDIRECTS:
                raise ValueError("Сайт вернул слишком много переадресаций.")
            url = redirect
    except ssl.SSLCertVerificationError as exc:
        raise ValueError("Не удалось проверить сертификат сайта.") from exc
    except TimeoutError as exc:
        raise ValueError("Сайт слишком долго передавал данные.") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("Не удалось получить данные с сайта по HTTPS.") from exc

    parts = urlsplit(final_url)
    name = _title(unquote(parts.path.rstrip("/").rsplit("/", 1)[-1])) or parts.hostname
    if mime == "application/pdf":
        if not body.startswith(b"%PDF-"):
            raise ValueError("Ответ сайта не содержит корректный заголовок PDF.")
        return final_url, name, mime, body

    is_html = mime != "text/plain"
    content = _decode(body, charset, is_html)
    if is_html:
        parser = _PageText()
        try:
            parser.feed(content)
            parser.close()
        except (AssertionError, ValueError) as exc:
            raise ValueError("Не удалось извлечь текст со страницы HTML.") from exc
        name = _title("".join(parser.title)) or name
        lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
        content = "\n".join(line for line in lines if line)
    content = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", content)
    if not content.strip():
        raise ValueError("Страница не содержит текста для чтения.")
    if len(content) > _OUTPUT_LIMIT:
        content = content[:_OUTPUT_LIMIT] + "\n[Длинная страница сокращена.]"
    return final_url, name, "text/plain", content.encode("utf-8")
