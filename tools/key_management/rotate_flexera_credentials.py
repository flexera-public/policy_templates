#!/usr/bin/env python3
"""Flexera Automation Credential Key Rotation Wizard.

Walks the user through replacing the key (refresh token) stored in their
Flexera automation credentials (those tagged provider=flexera) with a newly
generated one. Uses only the Python standard library.
"""

import datetime
import getpass
import json
import os
import queue
import re
import shutil
import socket
import ssl
import sys
import textwrap
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from http.client import HTTPException

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

ZONES = [
    {
        "name": "North America",
        "login": "login.flexera.com",
        "api": "api.flexera.com",
        "app": "app.flexera.com",
    },
    {
        "name": "Europe",
        "login": "login.flexera.eu",
        "api": "api.flexera.eu",
        "app": "app.flexera.eu",
    },
    {
        "name": "Asia Pacific",
        "login": "login.flexera.au",
        "api": "api.flexera.au",
        "app": "app.flexera.au",
    },
]

REQUEST_TIMEOUT = 30
MAX_RETRIES = 3
TOKEN_DOC_URL = (
    "https://docs.flexera.com/flexera-one/flexera-api/"
    "working-with-the-flexera-one-api/generating-a-refresh-token"
)

# ----------------------------------------------------------------------------
# Terminal styling
# ----------------------------------------------------------------------------


def _supports_color():
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # Enables ANSI escape processing on Windows 10+
    return os.environ.get("TERM") != "dumb"


def _supports_unicode():
    try:
        "\u2554\u2550\u2713\u2717\u25cf".encode(sys.stdout.encoding or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


USE_COLOR = _supports_color()
USE_UNICODE = _supports_unicode()

if USE_UNICODE:
    BOX = {"tl": "\u2554", "tr": "\u2557", "bl": "\u255a", "br": "\u255d",
           "h": "\u2550", "v": "\u2551"}
    SYM = {"ok": "\u2713", "fail": "\u2717", "warn": "\u26a0", "dot": "\u25cf",
           "arrow": "\u25b6", "skip": "\u2013", "work": "\u2026",
           "full": "\u2588", "empty": "\u2591"}
else:
    BOX = {"tl": "+", "tr": "+", "bl": "+", "br": "+", "h": "=", "v": "|"}
    SYM = {"ok": "OK", "fail": "X", "warn": "!", "dot": "*",
           "arrow": ">", "skip": "-", "work": "...",
           "full": "#", "empty": "-"}

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _c(code):
    return "\033[%sm" % code if USE_COLOR else ""


RESET = _c("0")
BOLD = _c("1")
DIM = _c("2")
RED = _c("91")
GREEN = _c("92")
YELLOW = _c("93")
BLUE = _c("94")
MAGENTA = _c("95")
CYAN = _c("96")
WHITE = _c("97")


def style(text, *codes):
    return "".join(codes) + str(text) + RESET if USE_COLOR else str(text)


def display_width(text):
    """Number of terminal columns the text occupies (wide characters count 2)."""
    total = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def visible_len(text):
    return display_width(ANSI_RE.sub("", text))


def pad(text, size):
    """Left-justify text to the given number of terminal columns."""
    return text + " " * max(0, size - visible_len(text))


def truncate(text, limit):
    """Shorten plain text to at most `limit` terminal columns."""
    text = str(text or "")
    if display_width(text) <= limit:
        return text
    ellipsis = "\u2026" if USE_UNICODE else "..."
    out = ""
    for ch in text:
        if display_width(out + ch + ellipsis) > limit:
            break
        out += ch
    return out + ellipsis


def width():
    cols = shutil.get_terminal_size((80, 24)).columns
    return max(60, min(cols - 2, 78))


def wrap(text, w, indent=""):
    return textwrap.wrap(text, w, initial_indent=indent,
                         subsequent_indent=indent,
                         break_on_hyphens=False) or [""]


def box(lines, color=CYAN, title=None, center=False):
    """Print lines (possibly pre-styled) inside a double-line box."""
    w = width()
    inner = w - 4
    h = BOX["h"]
    if title:
        label = " %s " % title
        top = BOX["tl"] + h * 2 + style(label, BOLD, color) + color
        top += h * (w - 2 - 2 - len(label)) + BOX["tr"]
        print(color + top + RESET)
    else:
        print(color + BOX["tl"] + h * (w - 2) + BOX["tr"] + RESET)
    for line in lines:
        if visible_len(line) > inner:  # Never let a long line break the frame
            line = truncate(ANSI_RE.sub("", line), inner)
        gap = max(0, inner - visible_len(line))
        if center:
            left = gap // 2
            body = " " * left + line + " " * (gap - left)
        else:
            body = line + " " * gap
        print(color + BOX["v"] + RESET + " " + body + " " + color + BOX["v"] + RESET)
    print(color + BOX["bl"] + h * (w - 2) + BOX["br"] + RESET)


def paragraph(text):
    return wrap(text, width() - 4)


def blank():
    print()


def step_header(number, total, text):
    blank()
    bar = style("STEP %d OF %d" % (number, total), BOLD, WHITE, _c("44"))
    print(" %s  %s" % (bar, style(text, BOLD, CYAN)))
    print(style(" " + BOX["h"] * (width() - 2), DIM))


def info(text):
    for line in wrap(text, width() - 4):
        print("  " + line)


def _message(symbol, text, color):
    lines = wrap(text, width() - 6)
    print("  %s %s" % (style(symbol, BOLD, color), style(lines[0], color)))
    for line in lines[1:]:
        print("    " + style(line, color))


def good(text):
    _message(SYM["ok"], text, GREEN)


def bad(text):
    _message(SYM["fail"], text, RED)


def warn(text):
    _message(SYM["warn"], text, YELLOW)


def working(text):
    _message(SYM["work"], text, MAGENTA)


class UserQuit(Exception):
    pass


def ask(prompt, secret=False):
    label = "  %s %s " % (style(SYM["arrow"], BOLD, MAGENTA), style(prompt, BOLD))
    try:
        if secret:
            return getpass.getpass(label)
        return input(label)
    except (EOFError, KeyboardInterrupt):
        print()
        raise UserQuit()


def confirm(prompt, default=True):
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        answer = ask("%s %s" % (prompt, style(hint, DIM))).strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        warn("Please type y for yes or n for no.")


# ----------------------------------------------------------------------------
# HTTP / API helpers
# ----------------------------------------------------------------------------


class ApiError(Exception):
    def __init__(self, status, message):
        Exception.__init__(self, message)
        self.status = status
        self.message = message


def parallel(func, items, workers=6):
    """Run func(item) on worker threads, yielding (item, result, error).

    Workers are daemon threads and stop picking up work if the consumer stops
    early (for example on Ctrl+C), so the program can always exit promptly.
    """
    items = list(items)
    jobs = queue.Queue()
    results = queue.Queue()
    stop = threading.Event()
    for item in items:
        jobs.put(item)

    def worker():
        while not stop.is_set():
            try:
                item = jobs.get_nowait()
            except queue.Empty:
                return
            try:
                results.put((item, func(item), None))
            except Exception as exc:  # Reported to the caller, not raised
                results.put((item, None, exc))

    for _ in range(min(workers, len(items))):
        threading.Thread(target=worker, daemon=True).start()
    try:
        for _ in items:
            while True:
                try:
                    entry = results.get(timeout=0.2)
                except queue.Empty:
                    continue
                break
            yield entry
    finally:
        stop.set()


def _error_message(body):
    try:
        data = json.loads(body)
        if isinstance(data, dict):
            for key in ("message", "error_description", "error", "detail"):
                if data.get(key):
                    return str(data[key])
    except ValueError:
        pass
    return (body or "").strip()[:200]


def describe_network_error(reason):
    text = str(reason)
    if isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in text:
        return ("Your computer could not verify Flexera's security "
                "certificate. This often happens on company networks that "
                "inspect secure traffic. Please ask your IT team for help, "
                "or try again from a different network.")
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in text:
        return ("The connection to Flexera timed out. Please check your "
                "internet connection and try again.")
    return ("Could not connect to Flexera (%s). Please check your internet "
            "connection and any proxy settings, then try again." % text)


def http(method, url, headers=None, data=None):
    """Perform an HTTP request, retrying on throttling and transient errors.

    Returns (status, parsed_json_or_None).
    """
    headers = dict(headers or {})
    headers.setdefault("Accept", "application/json")
    headers.setdefault("User-Agent", "flexera-credential-key-rotation/1.0")
    payload = None
    if data is not None:
        if isinstance(data, bytes):
            payload = data
        else:
            payload = json.dumps(data).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")

    for attempt in range(1, MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=payload, headers=headers,
                                     method=method)
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                body = resp.read().decode("utf-8", "replace")
                return resp.status, (json.loads(body) if body.strip() else None)
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", "replace")
            if err.code in (429, 502, 503, 504) and attempt < MAX_RETRIES:
                try:
                    delay = float(err.headers.get("Retry-After", ""))
                except ValueError:
                    delay = 2 * attempt
                time.sleep(min(delay, 30))
                continue
            raise ApiError(err.code, _error_message(body))
        except ValueError:
            raise ApiError(0, "Received an unreadable response from Flexera")
        except (OSError, HTTPException) as err:
            # Covers refused/reset connections, timeouts, and SSL problems
            reason = getattr(err, "reason", err)
            retryable = "CERTIFICATE_VERIFY_FAILED" not in str(reason)
            if retryable and attempt < MAX_RETRIES:
                time.sleep(2 * attempt)
                continue
            raise ApiError(0, describe_network_error(reason))
    raise ApiError(0, "Request failed")


class Flexera:
    def __init__(self, zone):
        self.zone = zone
        self.refresh_token = None
        self.access_token = None
        self._lock = threading.Lock()

    def exchange_refresh_token(self, refresh_token):
        form = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }).encode("utf-8")
        _, body = http(
            "POST", "https://%s/oidc/token" % self.zone["login"],
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=form)
        if not body or not body.get("access_token"):
            raise ApiError(0, "Flexera did not return an access token")
        self.refresh_token = refresh_token
        self.access_token = body["access_token"]

    def _send(self, method, path, query, data, access_token):
        url = "https://%s%s" % (self.zone["api"], path)
        if query:
            url += "?" + urllib.parse.urlencode(query)
        return http(method, url,
                    headers={"Authorization": "Bearer %s" % access_token},
                    data=data)[1]

    def call(self, method, path, query=None, data=None):
        used = self.access_token
        try:
            return self._send(method, path, query, data, used)
        except ApiError as err:
            # Access tokens only last an hour; quietly get a fresh one once.
            if err.status != 401 or not self.refresh_token:
                raise
        with self._lock:
            if self.access_token == used:  # Another thread may have renewed it
                self.exchange_refresh_token(self.refresh_token)
        return self._send(method, path, query, data, self.access_token)

    def my_orgs(self):
        me = self.call("GET", "/iam/v1/users/me")
        orgs = self.call("GET", "/iam/v1/users/%s/orgs" % me["id"])
        return (orgs or {}).get("values", [])

    def org_projects(self, org_id):
        result = self.call("GET", "/iam/v1/orgs/%s/projects" % org_id) or []
        if isinstance(result, dict):
            result = result.get("values") or result.get("items") or []
        return result

    # Automation credentials live at the project level; org-level and global
    # credentials are intentionally never used.
    def project_credentials(self, project_id):
        path = "/cred/v2/projects/%s/credentials" % project_id
        try:
            result = self.call("GET", path,
                               query={"filter": "tags.provider eq 'flexera'"})
        except ApiError as err:
            if err.status != 400:
                raise
            result = self.call("GET", path)  # Filter rejected; filter locally
        creds = (result or {}).get("values", [])
        return [c for c in creds if has_flexera_tag(c)]

    def credential_details(self, project_id, cred_id):
        return self.call("GET", "/cred/v2/projects/%s/credentials/oauth2/%s"
                         % (project_id, urllib.parse.quote(cred_id, safe="")))

    def update_refresh_token(self, project_id, cred_id, details, new_token):
        params = {"token": new_token}
        old = details.get("refreshTokenParams") or {}
        for key in ("scopes", "additionalHeaders"):
            if old.get(key):
                params[key] = old[key]
        # Name, description, tags, and token URL are left out of the body on
        # purpose so that they remain exactly as they are.
        body = {"grantType": "refresh_token", "refreshTokenParams": params}
        self.call("PATCH", "/cred/v2/projects/%s/credentials/oauth2/%s"
                  % (project_id, urllib.parse.quote(cred_id, safe="")),
                  data=body)


def has_flexera_tag(cred):
    for tag in cred.get("tags") or []:
        if tag.get("key") == "provider" and tag.get("value") == "flexera":
            return True
    return False


def friendly_error(err):
    if err.status == 0:
        return err.message
    hints = {
        401: "Flexera did not accept the token (it may be wrong or expired).",
        403: "Your user does not have permission to do this.",
        404: "Flexera could not find what we asked for.",
        429: "Flexera is asking us to slow down. Please try again in a minute.",
    }
    text = hints.get(err.status, "Flexera reported a problem.")
    if err.message:
        text += " (%s: %s)" % (err.status, err.message)
    else:
        text += " (error %s)" % err.status
    return text


# ----------------------------------------------------------------------------
# Wizard screens
# ----------------------------------------------------------------------------

TOTAL_STEPS = 4


def banner():
    blank()
    box([
        "",
        style("FLEXERA AUTOMATION", BOLD, CYAN),
        style("Credential Key Rotation Wizard", BOLD, WHITE),
        "",
        style("Safely replace the key in your Flexera credentials", DIM),
        "",
    ], color=CYAN, center=True)
    blank()
    box(paragraph(
        "This wizard replaces the key used by your Flexera automation "
        "credentials with a new one. Only the key changes - names, "
        "descriptions, tags, and every other setting stay exactly as they "
        "are. Nothing is changed until you confirm. You can press Ctrl+C at "
        "any time to exit."), color=BLUE, title="Welcome")


def show_token_instructions():
    step_header(1, TOTAL_STEPS, "Create a new refresh token")
    steps = [
        "Sign in to Flexera One using the address you normally use:",
        "Click your profile/user menu and open %s." % style("API Credentials", BOLD),
        "Choose %s." % style("Generate Refresh Token", BOLD),
        "Copy the token that is shown. %s"
        % style("It is only displayed once!", YELLOW),
    ]
    lines = []
    for i, text in enumerate(steps, 1):
        lines.append("%s  %s" % (style(" %d " % i, BOLD, WHITE, _c("45")), text))
        if i == 1:
            for zone in ZONES:
                lines.append("       %s %s" % (
                    pad(zone["name"] + ":", 15),
                    style("https://%s" % zone["app"], CYAN)))
        lines.append("")
    for line in wrap("Detailed guide: " + TOKEN_DOC_URL, width() - 4):
        lines.append(style(line, DIM))
    box(lines, color=MAGENTA, title="How to generate a token")
    blank()
    info("Flexera calls this a \"refresh token\". It is not the same as the "
         "short-lived \"access token\" that Flexera uses behind the scenes, "
         "so please generate a new refresh token as described above.")
    blank()
    info("This token will be used to sign in for this session AND saved as "
         "the new key in each credential you choose. Keep it safe, and do "
         "not delete it from Flexera afterwards or those credentials will "
         "stop working.")


def looks_like_access_token(token):
    return token.startswith("eyJ") and token.count(".") == 2


def detect_zone(token):
    """Try the token against every Flexera region; return the one that works."""
    def attempt(zone):
        flexera = Flexera(zone)
        flexera.exchange_refresh_token(token)
        return flexera

    outcomes = {}
    for zone, flexera, err in parallel(attempt, ZONES, workers=len(ZONES)):
        outcomes[zone["name"]] = (flexera, err)
    for zone in ZONES:  # Prefer regions in a stable order
        flexera, _ = outcomes[zone["name"]]
        if flexera:
            return flexera
    errors = [err for _, err in outcomes.values()]
    for err in errors:  # A connection problem is more useful than "invalid"
        if isinstance(err, ApiError) and err.status == 0:
            raise err
    for err in errors:
        if isinstance(err, ApiError):
            raise err
    raise errors[0]


def read_token():
    blank()
    info("Paste your token below. For your security, nothing will appear "
         "on screen as you paste - that is normal. Press Enter when done.")
    blank()
    while True:
        token = ask("New token:", secret=True).strip()
        if not token:
            warn("Nothing was entered. Please paste the token and press Enter.")
            continue
        if re.search(r"\s", token):
            warn("That does not look like a single token (it contains spaces "
                 "or line breaks). Please copy it again.")
            continue
        good("Token received (ending in %s, %d characters)"
             % (token[-4:] if len(token) > 12 else "****", len(token)))
        working("Checking the token with Flexera%s" % SYM["work"])
        try:
            flexera = detect_zone(token)
        except ApiError as err:
            bad("That token did not work. " + friendly_error(err))
            if err.status in (400, 401):
                if looks_like_access_token(token):
                    info("This looks like an access token. The wizard needs "
                         "a refresh token instead - please follow the "
                         "steps above to generate one.")
                else:
                    info("Please check that you copied the whole token and "
                         "that it was generated in the last step above.")
                info("You can try again below, or press Ctrl+C to exit.")
            blank()
            continue
        good("Token accepted - you are signed in to the %s region!"
             % flexera.zone["name"])
        return flexera, token


def choose_org(orgs):
    """Pick an organization; long lists can be searched by name or ID."""
    page = 20
    shown = orgs
    while True:
        blank()
        for i, org in enumerate(shown[:page], 1):
            print("   %s  %s  %s" % (
                style(("[%d]" % i).ljust(5), BOLD, YELLOW),
                style(truncate(org.get("name"), width() - 24), BOLD),
                style("(ID %s)" % org["id"], DIM)))
        if len(shown) > page:
            blank()
            info("Showing the first %d of %d. Type part of the name to "
                 "narrow the list." % (page, len(shown)))
        blank()
        if len(orgs) > page:
            hint = ("Type a number to choose, part of a name to search, or "
                    "id: followed by an ID (for example id:6).")
        else:
            hint = "Type the number of your organization."
        info(hint)
        answer = ask("Organization:").strip()
        low = answer.lower()
        if low in ("q", "quit", "exit"):
            raise UserQuit()
        if not answer:
            shown = orgs
            continue
        if answer.isdigit():
            if 1 <= int(answer) <= min(page, len(shown)):
                return shown[int(answer) - 1]
            warn("Please type a number from the list (1-%d), or part of an "
                 "organization name to search." % min(page, len(shown)))
            continue
        if low.startswith("id:") or low.startswith("id "):
            wanted = low[3:].strip()
            matches = [o for o in orgs if str(o["id"]) == wanted]
        else:
            matches = [o for o in orgs if low in str(o.get("name", "")).lower()]
        if not matches:
            warn("No organizations matched '%s'. Press Enter to see the "
                 "full list again." % answer)
            continue
        shown = matches


def pick_org(flexera):
    step_header(2, TOTAL_STEPS, "Your Flexera organization")
    working("Looking up your Flexera organizations%s" % SYM["work"])
    orgs = flexera.my_orgs()
    if not orgs:
        raise ApiError(0, "Your user does not belong to any organizations in "
                          "this region. Please check that the token was "
                          "generated for the right Flexera account.")
    orgs.sort(key=lambda o: str(o.get("name", "")).lower())
    if len(orgs) == 1:
        org = orgs[0]
        good("You have access to one organization, so that is the one that "
             "will be updated:")
        box([style(truncate(org.get("name"), width() - 8), BOLD, WHITE),
             style("Organization ID: %s" % org["id"], DIM)],
            color=GREEN, title="Organization", center=True)
        return org
    info("You have access to %d organizations. Which one would you like to "
         "update?" % len(orgs))
    org = choose_org(orgs)
    good("Organization: %s (ID %s)" % (org.get("name"), org["id"]))
    return org


def short_date(timestamp):
    return (timestamp or "").replace("T", " ").rstrip("Z")[:16] or "-"


def show_credentials(items):
    w = width()
    proj_w = 22
    date_w = 16
    num_w = 4
    name_w = (w - 4) - num_w - proj_w - date_w - 6
    head = "%s  %s  %s  %s" % ("#".rjust(num_w), pad("Credential", name_w),
                              pad("Project", proj_w),
                              pad("Last updated", date_w))
    lines = [style(head, BOLD, WHITE), style(BOX["h"] * (w - 4), DIM)]
    for i, item in enumerate(items, 1):
        lines.append("%s  %s  %s  %s" % (
            style(str(i).rjust(num_w), BOLD, YELLOW),
            style(pad(truncate(item["cred"].get("name"), name_w), name_w), BOLD),
            style(pad(truncate(item["project"].get("name"), proj_w), proj_w), DIM),
            pad(short_date(item["cred"].get("updatedAt")), date_w)))
    box(lines, color=GREEN,
        title="Flexera credentials found (%d)" % len(items))


def parse_selection(text, count):
    """Parse input like 'all', '1,3', '2-4' into a sorted list of indexes."""
    text = text.strip().lower()
    if text in ("a", "all", "*"):
        return list(range(count))
    chosen = set()
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        m = re.match(r"^(\d+)-(\d+)$", part)
        if m:
            low, high = int(m.group(1)), int(m.group(2))
            if low > high:
                low, high = high, low
            numbers = range(low, high + 1)
        elif part.isdigit():
            numbers = [int(part)]
        else:
            raise ValueError("'%s' is not a number or a range." % part)
        for n in numbers:
            if not 1 <= n <= count:
                raise ValueError("%d is not in the list (choose 1-%d)." % (n, count))
            chosen.add(n - 1)
    if not chosen:
        raise ValueError("Nothing was selected.")
    return sorted(chosen)


def can_rotate(details):
    """Only plain refresh-token credentials can be safely rotated here."""
    if (details or {}).get("grantType") != "refresh_token":
        return False
    # A client user implies a client password, which the API never returns,
    # so updating such a credential could silently lose it.
    return not (details.get("refreshTokenParams") or {}).get("clientUser")


def scan_project(flexera, project):
    found = {"items": [], "hidden": 0, "no_access": False, "error": None}
    try:
        creds = flexera.project_credentials(project["id"])
    except ApiError as err:
        if err.status in (403, 404):
            found["no_access"] = True
        else:
            found["error"] = friendly_error(err)
        return found
    for cred in creds:
        if cred.get("scheme") != "oauth2":
            found["hidden"] += 1
            continue
        try:
            details = flexera.credential_details(project["id"], cred["id"])
        except ApiError as err:
            found["error"] = friendly_error(err)
            continue
        if can_rotate(details):
            found["items"].append({"project": project, "cred": cred})
        else:
            found["hidden"] += 1
    return found


def progress_bar(done, total):
    if not sys.stdout.isatty():
        return
    size = 30
    filled = int(size * done / float(total)) if total else size
    bar = (style(SYM["full"] * filled, GREEN) +
           style(SYM["empty"] * (size - filled), DIM))
    sys.stdout.write("\r  %s %s" % (bar, style("%d of %d projects" % (done, total), DIM)))
    sys.stdout.flush()


def find_credentials(flexera, org):
    """Scan every project in the org for rotatable Flexera credentials."""
    projects = flexera.org_projects(org["id"])
    projects.sort(key=lambda p: str(p.get("name", "")).lower())
    stats = {"no_access": 0, "hidden": 0, "errors": []}
    items = []
    if not projects:
        return items, stats
    working("Checking %d project(s) for Flexera credentials%s"
            % (len(projects), SYM["work"]))
    progress_bar(0, len(projects))
    done = 0
    try:
        for project, found, exc in parallel(
                lambda p: scan_project(flexera, p), projects):
            done += 1
            progress_bar(done, len(projects))
            if exc is not None:
                stats["errors"].append("%s: %s" % (
                    project.get("name"),
                    friendly_error(exc) if isinstance(exc, ApiError) else str(exc)))
                continue
            items.extend(found["items"])
            stats["hidden"] += found["hidden"]
            stats["no_access"] += 1 if found["no_access"] else 0
            if found["error"]:
                stats["errors"].append(
                    "%s: %s" % (project.get("name"), found["error"]))
    except KeyboardInterrupt:
        raise UserQuit()
    if sys.stdout.isatty():
        print()
    items.sort(key=lambda i: (str(i["project"].get("name", "")).lower(),
                              str(i["cred"].get("name", "")).lower()))
    return items, stats


def explain_scan(stats):
    if stats["no_access"]:
        info("%d project(s) were skipped because your user does not have "
             "access to their credentials." % stats["no_access"])
    if stats["hidden"]:
        info("%d other Flexera credential(s) are not shown because they are "
             "not refresh-token credentials (for example, service account "
             "credentials), so this wizard cannot rotate them."
             % stats["hidden"])
    for message in stats["errors"]:
        warn("Some credentials could not be checked - " + message)


def select_credentials(flexera, org):
    step_header(3, TOTAL_STEPS, "Choose which credentials to update")
    items, stats = find_credentials(flexera, org)
    blank()
    if not items:
        box(paragraph(
            "No updatable credentials with the tag provider=flexera were "
            "found in any project of organization '%s'. Nothing to do!"
            % org.get("name")), color=YELLOW, title="Nothing to update")
        blank()
        explain_scan(stats)
        return []
    show_credentials(items)
    blank()
    explain_scan(stats)
    if stats["no_access"] or stats["hidden"] or stats["errors"]:
        blank()
    info("Type %s to update everything, or list the numbers you want "
         "(for example %s or %s). Type %s to exit."
         % (style("all", BOLD, YELLOW), style("1,3", BOLD, YELLOW),
            style("2-4", BOLD, YELLOW), style("q", BOLD, YELLOW)))
    blank()
    while True:
        answer = ask("Credentials to update:")
        if answer.strip().lower() in ("q", "quit", "exit"):
            raise UserQuit()
        try:
            return [items[i] for i in parse_selection(answer, len(items))]
        except ValueError as err:
            warn(str(err) + " Please try again.")


def settings_snapshot(details):
    """Everything about a credential except the key itself."""
    details = details or {}
    params = dict(details.get("refreshTokenParams") or {})
    params.pop("token", None)
    tags = sorted((t.get("key"), t.get("value")) for t in details.get("tags") or [])
    return {
        "name": details.get("name"),
        "description": details.get("description"),
        "grantType": details.get("grantType"),
        "tokenUrl": details.get("tokenUrl"),
        "tags": tags,
        "params": params,
    }


def rotate_one(flexera, item, token):
    """Replace the key in one credential and verify nothing else changed.

    Returns (status, note) where status is updated, check, skipped, or failed.
    """
    pid, cid = item["project"]["id"], item["cred"]["id"]
    try:
        before = flexera.credential_details(pid, cid)
    except ApiError as err:
        return "failed", "Could not read the credential: " + friendly_error(err)
    if not can_rotate(before):
        return "skipped", "It changed since it was listed and can no longer be rotated here"
    try:
        flexera.update_refresh_token(pid, cid, before, token)
    except ApiError as err:
        return "failed", "Could not update: " + friendly_error(err)
    try:
        after = flexera.credential_details(pid, cid)
    except ApiError as err:
        return "check", ("The update was sent but could not be double-checked (%s). "
                         "Please verify it in Flexera One." % friendly_error(err))
    if settings_snapshot(before) != settings_snapshot(after):
        return "check", ("The key was replaced, but some other settings look "
                         "different afterwards. Please review it in Flexera One.")
    if before.get("updatedAt") and before.get("updatedAt") == after.get("updatedAt"):
        return "check", ("Flexera did not report a new update time. Please "
                         "verify the credential in Flexera One.")
    return "updated", ""


def write_log(path, flexera, org, item, status, note):
    """Append one line to the run log. Never records the token."""
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("%s | region=%s | org=%s (%s) | project=%s (%s) | "
                         "credential=%s (%s) | %s%s\n" % (
                             datetime.datetime.now().isoformat(timespec="seconds"),
                             flexera.zone["name"], org.get("name"), org["id"],
                             item["project"].get("name"), item["project"]["id"],
                             item["cred"].get("name"), item["cred"]["id"],
                             status, (" | " + note) if note else ""))
        return True
    except (OSError, ValueError):
        return False


def run_updates(flexera, org, selected, token):
    step_header(4, TOTAL_STEPS, "Review and update")
    inner = width() - 12
    lines = [style("The key will be replaced in:", BOLD), ""]
    for item in selected:
        lines.append("  %s %s" % (style(SYM["dot"], GREEN),
                                   style(truncate(item["cred"].get("name"), inner), BOLD)))
        lines.append("      %s" % style(
            truncate("Project: %s" % item["project"].get("name"), inner), DIM))
    lines.append("")
    lines.append(style(truncate("Organization: %s" % org.get("name"), inner), DIM))
    box(lines, color=YELLOW, title="Please confirm")
    blank()
    if not confirm("Go ahead and update these %d credential(s)?" % len(selected),
                   default=False):
        raise UserQuit()
    blank()

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = os.path.join(os.path.expanduser("~"),
                            "flexera-key-rotation-%s.log" % stamp)
    log_ok = True
    results = []
    for i, item in enumerate(selected, 1):
        cred = item["cred"]
        label = "%s (%s)" % (cred.get("name"), item["project"].get("name"))
        print("  %s %s" % (style("[%d/%d]" % (i, len(selected)), BOLD, CYAN),
                           style(truncate(label, width() - 14), BOLD)))
        try:
            status, note = rotate_one(flexera, item, token)
        except Exception as exc:  # Keep going with the remaining credentials
            status, note = "failed", "Unexpected problem: %s" % exc
        if status == "updated":
            good("Key replaced and verified")
        elif status == "check":
            warn(note)
        elif status == "skipped":
            warn("Skipped: " + note)
        else:
            bad(note)
        log_ok = write_log(log_path, flexera, org, item, status, note) and log_ok
        results.append((label, status, note))
    return results, (log_path if log_ok else None)


def show_summary(results, log_path):
    blank()
    count = {}
    for _, status, _ in results:
        count[status] = count.get(status, 0) + 1
    marks = {
        "updated": style(SYM["ok"], BOLD, GREEN),
        "check": style(SYM["warn"], BOLD, YELLOW),
        "skipped": style(SYM["warn"], BOLD, YELLOW),
        "failed": style(SYM["fail"], BOLD, RED),
    }
    lines = []
    for label, status, _ in results:
        lines.append("%s %s %s" % (marks[status], truncate(label, width() - 20),
                                   style(status, DIM)))
    lines.append("")
    lines.append("   ".join([
        style("%d updated" % count.get("updated", 0), BOLD, GREEN),
        style("%d to check" % (count.get("check", 0) + count.get("skipped", 0)),
              BOLD, YELLOW),
        style("%d failed" % count.get("failed", 0), BOLD, RED)]))
    problem = count.get("failed") or count.get("check") or count.get("skipped")
    box(lines, color=RED if count.get("failed") else (YELLOW if problem else GREEN),
        title="Summary")
    blank()
    if count.get("updated") or count.get("check"):
        info("Remember: do NOT delete the token you just generated, as those "
             "credentials now depend on it. Once you are satisfied that "
             "everything works, you may delete your previous token in "
             "Flexera One.")
    if count.get("failed") or count.get("skipped"):
        blank()
        info("Credentials that failed or were skipped still use their "
             "previous key. You can run this wizard again to retry them.")
    if log_path:
        blank()
        info("A record of what was done (without any keys) was saved to: %s"
             % log_path)
    blank()


def pause_before_exit():
    """Keep a double-clicked terminal window open until the user is done."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            input(style("  Press Enter to close this window...", DIM))
        except (EOFError, KeyboardInterrupt):
            pass


def main():
    code = 0
    try:
        banner()
        show_token_instructions()
        flexera, token = read_token()
        org = pick_org(flexera)
        selected = select_credentials(flexera, org)
        if selected:
            results, log_path = run_updates(flexera, org, selected, token)
            show_summary(results, log_path)
            if any(r[1] == "failed" for r in results):
                code = 1
    except (UserQuit, KeyboardInterrupt):
        blank()
        box(paragraph("No problem - the wizard was closed and nothing further "
                      "was changed. Run it again whenever you are ready."),
            color=BLUE, title="Goodbye")
    except ApiError as err:
        blank()
        bad(friendly_error(err))
        code = 1
    except Exception as exc:  # Last resort: never show a raw traceback
        blank()
        bad("Something unexpected went wrong: %s" % exc)
        info("Nothing further was changed. Please try again, and contact the "
             "person who gave you this tool if it keeps happening.")
        if "--debug" in sys.argv:
            traceback.print_exc()
        code = 1
    pause_before_exit()
    return code


if __name__ == "__main__":
    sys.exit(main())
