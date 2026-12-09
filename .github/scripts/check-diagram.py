"""Follow the infrastructure preview link and exercise the public diagram in Chrome."""

import re
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


readme = Path("README.md").read_text(encoding="utf-8")
preview = re.search(r'<a href="(https://[^"]+)"><img src="docs/loreon-pay-delyneo-architecture-diagram.png"', readme)
assert preview, "Missing infrastructure image link in README"

options = webdriver.ChromeOptions()
options.add_argument("--headless=new")
options.add_argument("--window-size=1440,1000")
with webdriver.Chrome(options=options) as browser:
    browser.get(preview.group(1))
    wait = WebDriverWait(browser, 20)
    layer = wait.until(lambda page: page.find_element(By.CSS_SELECTOR, "svg .zoom-layer"))
    assert layer.is_displayed(), "Diagram is hidden"

    def scale():
        return browser.execute_script("return arguments[0].getCTM().a", layer)

    before = scale()
    browser.find_element(By.ID, "btn-zoom-in").click()
    after = wait.until(lambda _: scale() if scale() > before * 1.1 else False)
    print(f"Zoom increased from {before} to {after}")

    browser.find_element(By.ID, "btn-search-toggle").click()
    browser.find_element(By.ID, "search-input").send_keys("jenkins")
    resource = "aws_instance.jenkins"
    match = wait.until(lambda page: page.find_element(
        By.XPATH, f"//*[@class='search-result-item' and text()='{resource}']"
    ))
    match.click()
    wait.until(lambda page: page.find_element(By.CSS_SELECTOR, "#detail-panel.open").is_displayed())
    print(f"Search found {resource} and opened its details on {browser.current_url}")
