#!/usr/bin/env python3
"""Password-protect the published site.

Encrypts every content page (AES-GCM, key from PBKDF2-SHA256 of the
password) into protected/<page>. GitHub Pages (Jekyll) publishes those
in place of the plain pages, which _config.yml excludes. Each protected
page shows the site header, the homepage intro and a password field; the right password
decrypts the page in the browser and is remembered on that device.

Run after any change to a page, CSS or JS (after tools/stamp-assets.py):

    PORTFOLIO_PASSWORD='...' python3 tools/protect.py

The password is never stored. tools/protect.json holds the salt and a
check value so a mistyped password is refused. To change the password,
delete tools/protect.json and run again.
"""
import base64, getpass, glob, hashlib, json, os, re, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.join(ROOT, "tools", "protect.json")
OUT = os.path.join(ROOT, "protected")
ITER = 600_000
# About and Contact stay public (not listed here, and not excluded in _config.yml)
PAGES = ["index.html", "accessibility.html", "design-system.html"] + sorted(
    os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, "work", "*.html")))

# Scroll to #fragment links once the page is unlocked
AFTER = ('<script>addEventListener("load",function(){var h=location.hash.slice(1);'
         'if(h){var t=document.getElementById(decodeURIComponent(h));if(t)t.scrollIntoView()}})</script>')

b64 = lambda b: base64.b64encode(b).decode()


def main():
    pw = os.environ.get("PORTFOLIO_PASSWORD") or getpass.getpass("Password: ")
    if os.path.exists(CONF):
        conf = json.load(open(CONF))
        salt = base64.b64decode(conf["salt"])
    else:
        salt = os.urandom(16)
        conf = {"salt": b64(salt), "iterations": ITER}
    key = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, conf["iterations"])
    aes = AESGCM(key)
    if "check" in conf:
        try:
            aes.decrypt(base64.b64decode(conf["check"]["iv"]), base64.b64decode(conf["check"]["ct"]), None)
        except Exception:
            sys.exit("Wrong password: it doesn't match tools/protect.json.")
    else:
        iv = os.urandom(12)
        conf["check"] = {"iv": b64(iv), "ct": b64(aes.encrypt(iv, b"ok", None))}
        json.dump(conf, open(CONF, "w"), indent=2)

    index = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    styles = "\n".join("  " + l.strip().replace('="assets/', '="/assets/')
                       for l in index.splitlines()
                       if 'rel="stylesheet"' in l or "<script src=" in l)
    # The top navigation stays usable on the password page
    header = re.search(r'  <a class="skip-link".*?</header>', index, re.S).group(0)
    header = (header.replace('href="./"', 'href="/"').replace('href="#work"', 'href="/#work"')
              .replace('href="about.html"', 'href="/about.html"').replace('href="contact.html"', 'href="/contact.html"')
              .replace(' aria-current="page"', ''))
    hero = re.search(r'( *)<section class="hero hero--home">.*?</section>', index, re.S).group(0)
    hero = re.sub(r'\s*<!--.*?-->', '', hero)
    hero = re.sub(r'\s*<p class="hero__actions">.*?</p>', '', hero, flags=re.S)
    hero = hero.replace('="assets/', '="/assets/').replace(' assets/', ' /assets/')
    hero = hero.replace(' loading="lazy"', '')
    form = '''
          <form class="gate form" id="gate-form" novalidate>
            <p class="gate__intro">This portfolio is password protected. Enter the password to view my work.</p>
            <div class="field">
              <label class="field__label" for="gate-password">Password</label>
              <p class="field__error" id="gate-error" hidden></p>
              <input class="input" id="gate-password" name="password" type="password" autocomplete="current-password" required>
            </div>
            <button class="btn btn--primary" type="submit">Unlock portfolio</button>
            <noscript><p class="field__error">JavaScript is needed to unlock this portfolio.</p></noscript>
          </form>'''
    hero = re.sub(r'(</div>)(\s*<div class="hero__media">)', form.replace('\\', '\\\\') + r'\n        \1\2', hero, count=1)
    template = open(os.path.join(ROOT, "tools", "gate-template.html"), encoding="utf-8").read()
    template = template.replace("__STYLES__", styles).replace("__HERO__", hero).replace("__HEADER__", header)
    template = template.replace("__SALT__", conf["salt"]).replace("__ITER__", str(conf["iterations"]))

    for page in PAGES:
        html = open(os.path.join(ROOT, page), encoding="utf-8").read()
        html = html.replace("</body>", AFTER + "\n</body>", 1)
        iv = os.urandom(12)
        ct = aes.encrypt(iv, html.encode("utf-8"), None)
        url = "/" if page == "index.html" else "/" + page
        out = os.path.join(OUT, page)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        body = template.replace("__IV__", b64(iv)).replace("__CT__", b64(ct))
        with open(out, "w", encoding="utf-8") as f:
            f.write("---\npermalink: %s\n---\n{%% raw %%}%s{%% endraw %%}\n" % (url, body))
    print("protected %d page(s)" % len(PAGES))


if __name__ == "__main__":
    main()
