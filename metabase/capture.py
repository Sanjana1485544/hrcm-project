"""Take real screenshots of the running Metabase dashboard and Django app.

Run after provision.py. Saves PNGs in docs/images and links them in README.md.

    pip install playwright && playwright install chromium
    python metabase/capture.py
"""
import json
import os
from datetime import date
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from client import STATE_FILE, Metabase, load_env_file
from provision import CARDS, DASHBOARD_NAME

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs" / "images"
QUESTIONS = ["monthly_revenue", "approval_by_preauth", "prediction_bands"]
START, END = "<!-- metabase:start -->", "<!-- metabase:end -->"


def settle(page, title):
    """Wait for the named page to load and its queries to finish."""
    page.wait_for_function("title => document.title.includes(title)", arg=title, timeout=60000)
    try:
        page.wait_for_load_state("networkidle", timeout=30000)
    except PlaywrightTimeout:
        pass  # background polling can keep the network busy
    page.wait_for_function("!document.querySelector('[data-testid=\"loading-indicator\"]')", timeout=60000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(3000)  # let chart animations finish


def dismiss_welcome(metabase):
    """New users get a pop-up over their first saved question; mark it as seen."""
    try:
        user = metabase.call("GET", "/api/user/current")
        metabase.call("PUT", f"/api/user/{user['id']}/modal/qbnewb")
    except (RuntimeError, KeyError, TypeError) as error:
        print(f"Could not dismiss the welcome pop-up: {error}")


def capture_metabase(browser, metabase, state, shots):
    context = browser.new_context(viewport={"width": 1440, "height": 1640})
    context.add_cookies([{"name": "metabase.SESSION", "value": metabase.session, "url": metabase.url}])
    page = context.new_page()
    titles = {query: title for query, title, *_ in CARDS}
    page.goto(f"{metabase.url}/dashboard/{state['dashboard']}")
    settle(page, DASHBOARD_NAME)
    page.screenshot(path=IMAGES / "metabase_dashboard.png")
    shots.append(("metabase_dashboard.png", "Metabase dashboard"))
    page.set_viewport_size({"width": 1440, "height": 900})
    for query in QUESTIONS:
        page.goto(f"{metabase.url}/question/{state['cards'][query]}")
        settle(page, titles[query])
        page.screenshot(path=IMAGES / f"metabase_{query}.png")
        shots.append((f"metabase_{query}.png", f"Metabase question: {titles[query]}"))
    context.close()


def capture_app(browser):
    """The two screens that read the live API. Fails if they fell back to the saved copy."""
    url = os.environ.get("DJANGO_URL", "http://localhost:8000")
    page = browser.new_page(viewport={"width": 1360, "height": 900}, color_scheme="light")
    page.goto(f"{url}/demo/")
    page.wait_for_function("document.getElementById('source').textContent.startsWith('Live from PostgreSQL')", timeout=30000)
    page.screenshot(path=IMAGES / "app_home.png")
    page.click('#worst [data-bill="830"]')
    page.wait_for_function("document.getElementById('billsource').textContent.startsWith('Live from PostgreSQL')", timeout=30000)
    page.screenshot(path=IMAGES / "app_bill.png")
    page.close()


def capture_django(browser, shots):
    password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
    if not password:
        print("DJANGO_SUPERUSER_PASSWORD is not set; skipping the Django screenshots.")
        return
    url = os.environ.get("DJANGO_URL", "http://localhost:8000")
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(f"{url}/admin/login/?next=/admin/medical_records/insuranceclaim/")
    page.fill("#id_username", os.environ.get("DJANGO_SUPERUSER_USERNAME", "admin"))
    page.fill("#id_password", password)
    page.click("input[type=submit]")
    page.wait_for_selector("#result_list", timeout=30000)
    page.screenshot(path=IMAGES / "django_admin_claims.png")
    shots.append(("django_admin_claims.png", "Django admin: insurance claims"))
    page.goto(f"{url}/api/analytics/approval_by_insurer/")
    page.wait_for_selector(".response-info")
    page.screenshot(path=IMAGES / "django_api_analytics.png")
    shots.append(("django_api_analytics.png", "REST API: approval rate by insurer"))
    page.goto(f"{url}/api/docs/")
    page.wait_for_selector(".opblock", timeout=60000)
    page.wait_for_timeout(1000)
    page.screenshot(path=IMAGES / "api_docs.png")
    shots.append(("api_docs.png", "Interactive API documentation"))
    page.close()


def update_readme(shots):
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    before, rest = text.split(START)
    _, after = rest.split(END)
    body = "\n\n".join(f"**{caption}**\n\n![{caption}](docs/images/{name})" for name, caption in shots)
    readme.write_text(
        f"{before}{START}\nCaptured from the running containers on {date.today().isoformat()} "
        f"by `metabase/capture.py`.\n\n{body}\n{END}{after}", encoding="utf-8")


def main():
    load_env_file()
    if not STATE_FILE.exists():
        raise SystemExit("Run python metabase/provision.py first.")
    state = json.loads(STATE_FILE.read_text())
    metabase = Metabase()
    metabase.wait_until_ready()
    metabase.sign_in()
    dismiss_welcome(metabase)
    IMAGES.mkdir(parents=True, exist_ok=True)
    shots = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        capture_metabase(browser, metabase, state, shots)
        capture_app(browser)
        capture_django(browser, shots)
        browser.close()
    update_readme(shots)
    print("Saved: " + ", ".join(name for name, _ in shots))


if __name__ == "__main__":
    main()
