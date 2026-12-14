"""Take README screenshots of the running Streamlit app with a headless browser.

    streamlit run app.py            # in one terminal
    python scripts/app_screenshots.py docs/
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://localhost:8501"


def main(out_dir: str = "docs", ticker: str = "WEN", peers: str = "MCD,QSR,YUM,JACK,DPZ") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")  # uses the installed Chrome
        # Streamlit scrolls inside its own container, so use a tall viewport instead of full_page
        page = browser.new_page(viewport={"width": 1400, "height": 1250}, device_scale_factor=1)
        page.goto(URL)
        page.get_by_label("Target ticker").fill(ticker)
        page.get_by_label("Peers (comma-separated)").fill(peers)
        page.get_by_role("button", name="Run valuation").click()
        page.get_by_text("Download Excel model").wait_for(timeout=120_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "app_overview.png"), full_page=True)
        for tab in ["Comps", "DCF", "Sensitivity"]:
            page.get_by_role("tab", name=tab).click()
            page.wait_for_timeout(1500)
            page.screenshot(path=str(out / f"app_{tab.lower()}.png"), full_page=True)
        browser.close()
    print(f"Saved app screenshots to {out.resolve()}")


if __name__ == "__main__":
    main(*sys.argv[1:])
